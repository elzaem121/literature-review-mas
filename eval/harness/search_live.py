"""Live search results: which top-10 papers are relevant. Pure file logic; never calls a model.

A live search returns papers the frozen gold set may not know. Each one is matched to the gold pool
(its gold label is reused) or, when it is new, read from the run's `search_judgments.json`.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, TypeAdapter

from eval.harness.gold import (
    SEARCH_SET_SIZE,
    PoolPaper,
    ScreeningGold,
    SearchSnapshot,
    load_pool,
    load_screening_gold,
)
from eval.harness.records import GoldDecision
from eval.harness.text import base_doi, normalize_doi, normalize_title

SEARCH_FILE = "search.json"
JUDGMENTS_FILE = "search_judgments.json"
SNAPSHOTS_TYPE = TypeAdapter(dict[str, SearchSnapshot])


class SearchJudgment(BaseModel):
    """The decision for one new search paper and where it came from."""

    decision: GoldDecision
    source: str
    answers: dict[str, str] = Field(default_factory=dict)
    reasons: dict[str, str] = Field(default_factory=dict)
    prompt_tokens: int = 0
    completion_tokens: int = 0


class SearchJudgments(BaseModel):
    """`search_judgments.json`: judgments per topic and paper key, with call totals."""

    topics: dict[str, dict[str, SearchJudgment]]
    totals: dict[str, int] = Field(default_factory=dict)


@dataclass(frozen=True)
class GoldIndex:
    """One topic's pool papers by every identifier a search result may carry."""

    pool_key: dict[tuple[str, str], str]
    decision: dict[str, str]

    def match(self, paper: dict[str, Any]) -> str | None:
        """The pool key of the gold paper this search result is, or None for a new paper."""
        for identifier in _identifiers(paper):
            if identifier in self.pool_key:
                return self.pool_key[identifier]
        return None


@dataclass(frozen=True)
class LiveResult:
    """One top-10 search result: its decision and whether it counts as a relevant slot."""

    key: str
    title: str
    decision: str
    source: str
    relevant: bool
    duplicate: bool


def paper_key(paper: dict[str, Any]) -> str:
    """The key of a search result: OpenAlex id, else normalized DOI, else normalized title."""
    return (
        paper.get("openalex_id")
        or normalize_doi(paper.get("doi"))
        or normalize_title(paper.get("title") or "")
    )


def _identifiers(paper: dict[str, Any]) -> list[tuple[str, str]]:
    """Every identifier a paper can be matched by, strongest first."""
    found = []
    if paper.get("openalex_id"):
        found.append(("id", paper["openalex_id"]))
    doi = normalize_doi(paper.get("doi"))
    if doi:
        found.append(("doi", doi))
    title = normalize_title(paper.get("title") or "")
    if title:
        found.append(("title", title))
    return found


def _pool_identifiers(paper: PoolPaper) -> list[tuple[str, str]]:
    found = _identifiers({"openalex_id": paper.openalex_id, "doi": paper.doi, "title": paper.title})
    found.append(("id", paper.paper_key))
    found += [("id", alias) for alias in paper.aliases]
    return found


def gold_index(gold_dir: Path, topic_id: str, gold: list[ScreeningGold] | None = None) -> GoldIndex:
    """Index one topic's pool and its labels; `gold` skips reading `screening.json` again."""
    labels = gold if gold is not None else load_screening_gold(gold_dir)
    decision = {g.paper_key: g.decision for g in labels if g.topic_id == topic_id}
    pool_key: dict[tuple[str, str], str] = {}
    for paper in load_pool(gold_dir, topic_id):
        for identifier in _pool_identifiers(paper):
            pool_key.setdefault(identifier, paper.paper_key)
    return GoldIndex(pool_key=pool_key, decision=decision)


def load_live_search(outputs_dir: Path) -> dict[str, SearchSnapshot] | None:
    """The run's live `search.json` (topic id -> snapshot), or None without live search."""
    path = outputs_dir / SEARCH_FILE
    if not path.is_file():
        return None
    return SNAPSHOTS_TYPE.validate_json(path.read_text(encoding="utf-8"))


def load_search_judgments(outputs_dir: Path) -> SearchJudgments | None:
    """The run's `search_judgments.json`, or None when it has none yet."""
    path = outputs_dir / JUDGMENTS_FILE
    if not path.is_file():
        return None
    return SearchJudgments.model_validate_json(path.read_text(encoding="utf-8"))


def new_papers(
    papers: list[dict[str, Any]], index: GoldIndex, size: int = SEARCH_SET_SIZE
) -> list[dict[str, Any]]:
    """The top-`size` papers that are not in the gold pool, once each."""
    seen: set[str] = set()
    fresh = []
    for paper in papers[:size]:
        key = paper_key(paper)
        if index.match(paper) is None and key not in seen:
            seen.add(key)
            fresh.append(paper)
    return fresh


def resolve_topic(
    topic_id: str,
    papers: list[dict[str, Any]],
    index: GoldIndex,
    judgments: SearchJudgments | None,
    size: int = SEARCH_SET_SIZE,
) -> list[LiveResult]:
    """Decide each top-`size` paper; a second copy of a study is not relevant (as in Phase 2a).

    Fails when a new paper has no judgment, so an unjudged paper is never scored as not relevant.
    """
    judged = judgments.topics.get(topic_id, {}) if judgments else {}
    seen: set[tuple[str, str]] = set()
    results = []
    for paper in papers[:size]:
        pool_key = index.match(paper)
        key = paper_key(paper)
        if pool_key is not None:
            decision, source, key = index.decision[pool_key], "gold", pool_key
        elif key in judged:
            decision, source = judged[key].decision, judged[key].source
        else:
            raise ValueError(
                f"{topic_id}: search result '{paper.get('title')}' is not in the gold pool and "
                "has no search judgment; run `make eval-search-judge` on this run"
            )
        identity = _study_identifiers(paper, pool_key)
        duplicate = any(i in seen for i in identity)
        seen.update(identity)
        results.append(
            LiveResult(
                key=key,
                title=paper.get("title") or "",
                decision=decision,
                source=source,
                relevant=decision == "include" and not duplicate,
                duplicate=duplicate,
            )
        )
    return results


def _study_identifiers(paper: dict[str, Any], pool_key: str | None) -> list[tuple[str, str]]:
    """What makes two results the same study: gold pool key, DOI without version, title."""
    found = []
    if pool_key is not None:
        found.append(("pool", pool_key))
    doi = base_doi(paper.get("doi"))
    if doi:
        found.append(("doi", doi))
    title = normalize_title(paper.get("title") or "")
    if title:
        found.append(("title", title))
    return found
