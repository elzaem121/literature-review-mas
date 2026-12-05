"""The search judge (`docs/designs/phase2b.md` B1): decides new papers a live search returns.

`python -m eval.harness.search_judge validate` runs the judge over the 60 gold screening papers and
writes `eval/calibration/search_judge/<judge_id>.json`; `python -m eval.harness.search_judge run
<run_id>` judges the new top-10 papers of a live search run, but only for a judge that passed.
The judge sees what the gold labeler saw: the topic's labeling prompt, a title and an abstract.
"""

import argparse
import asyncio
import hashlib
import json
import math
import tempfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, Field, create_model, model_validator

from eval.gold_build.claude_cli import claude_version, run_claude
from eval.gold_build.files import load_topics, write_json
from eval.harness.data_dir import data_dir, outputs_dir
from eval.harness.families import check_judge_family
from eval.harness.gold import (
    DEFAULT_GOLD_DIR,
    SEARCH_SET_SIZE,
    PoolPaper,
    ScreeningGold,
    load_pool,
    load_screening_gold,
)
from eval.harness.judge_clients import CLUSTER_JUDGES, OllamaJudge
from eval.harness.records import CheckAnswer, RunProvenance
from eval.harness.search_live import (
    JUDGMENTS_FILE,
    GoldIndex,
    SearchJudgment,
    SearchJudgments,
    gold_index,
    load_live_search,
    new_papers,
    paper_key,
)
from eval.harness.topics import (
    TOPICS_DIR,
    Topic,
    derive_decision,
    labeling_json_schema,
    paper_input_text,
    render_labeling_prompt,
)
from src.llm.settings import get_settings

DEFAULT_JUDGE = "gpt-oss-20b-ctx32k"
CLAUDE_JUDGE = "claude"
CLAUDE_MODEL = "claude-opus-5-5"
PROMPT_VERSION = "v1"
CALIBRATION_DIR = Path(__file__).resolve().parents[1] / "calibration" / "search_judge"
CACHE_DIR = "search_judgments"
# The validation gate: 3-way agreement (48/60), no format failures, bounded include bias, binary
# include agreement (52/60); the shares scale to the number of papers judged.
MIN_AGREE_SHARE = Fraction(4, 5)
MIN_INCLUDE_AGREE_SHARE = Fraction(13, 15)
MAX_INCLUDE_BIAS = 2
DECISIONS = ("include", "exclude", "uncertain", "failed")


class SearchJudgeAnswer(BaseModel):
    """One check's answer with its one-line reason."""

    check: str
    answer: CheckAnswer
    reason: str


@dataclass(frozen=True)
class Outcome:
    """One judged paper: the answers per check (None on a format failure) and the tokens used."""

    answers: dict[str, str] | None
    reasons: dict[str, str]
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def decision(self) -> str:
        """The derived decision, or `failed` for a format failure."""
        return derive_decision(self.answers) if self.answers else "failed"


class SearchJudgeBackend(Protocol):
    """A search judge: its ID and identity, and one call per paper."""

    judge_id: str
    identity: str

    async def judge_paper(self, topic: Topic, title: str, abstract: str) -> Outcome:
        """Label one paper from its title and abstract."""
        ...


class SearchJudgeValidation(BaseModel):
    """`eval/calibration/search_judge/<judge_id>.json`: the judge's agreement with the gold."""

    judge_id: str
    identity: str
    prompt_sha: str
    agree_k: int
    agree_n: int
    include_agree_k: int
    judge_includes: int
    gold_includes: int
    format_failures: int
    confusion_matrix: dict[str, dict[str, int]]
    prompt_tokens: int
    completion_tokens: int
    passed: bool
    disagreements: list[dict[str, str]] = Field(default_factory=list)


def response_model(topic: Topic) -> type[BaseModel]:
    """The judge's answer schema: exactly one answer for each of the topic's check IDs."""
    expected = sorted(check.id for check in topic.checks)

    def check_ids(self: BaseModel) -> BaseModel:
        given = sorted(answer.check for answer in self.answers)  # type: ignore[attr-defined]
        if given != expected:
            raise ValueError(f"answers must cover exactly the checks {expected}, got {given}")
        return self

    return create_model(
        f"SearchJudgeAnswers_{topic.topic_id}",
        answers=(list[SearchJudgeAnswer], ...),
        __validators__={"check_ids": model_validator(mode="after")(check_ids)},
    )


def prompt_sha(topics: dict[str, Topic]) -> str:
    """SHA-256 of what shapes a judge call besides the paper: the prompts and the input format."""
    canonical = json.dumps(
        {
            "version": PROMPT_VERSION,
            "prompts": {
                tid: render_labeling_prompt(topic) for tid, topic in sorted(topics.items())
            },
            "input": paper_input_text("{title}", "{abstract}"),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class OllamaSearchBackend:
    """The cluster judge: a non-Qwen model on Ollama, at temperature 0 and low reasoning effort."""

    def __init__(self, judge_id: str, base_url: str, run_models: list[str]) -> None:
        if judge_id not in CLUSTER_JUDGES:
            raise ValueError(
                f"unknown search judge '{judge_id}'; expected {sorted(CLUSTER_JUDGES)}"
            )
        self.judge_id = judge_id
        check_judge_family(CLUSTER_JUDGES[judge_id], run_models)
        self._judge = OllamaJudge(CLUSTER_JUDGES[judge_id], base_url)
        self._judge.check()
        self.identity = self._judge.identity

    async def judge_paper(self, topic: Topic, title: str, abstract: str) -> Outcome:
        """Label one paper; an answer that fails the schema is a format failure."""
        verdict, prompt_tokens, completion_tokens = await self._judge.judge_with_usage(
            render_labeling_prompt(topic), paper_input_text(title, abstract), response_model(topic)
        )
        if verdict is None:
            return Outcome(None, {}, prompt_tokens, completion_tokens)
        answers = {a.check: a.answer for a in verdict.answers}  # type: ignore[attr-defined]
        reasons = {a.check: a.reason for a in verdict.answers}  # type: ignore[attr-defined]
        return Outcome(answers, reasons, prompt_tokens, completion_tokens)


class ClaudeSearchBackend:
    """The optional Claude judge through the `claude` CLI, run outside this repository."""

    judge_id = CLAUDE_MODEL

    def __init__(self) -> None:
        self.identity = f"{CLAUDE_MODEL}+{claude_version()}"
        self._cwd = Path(tempfile.mkdtemp(prefix="search-judge-"))

    async def judge_paper(self, topic: Topic, title: str, abstract: str) -> Outcome:
        """Label one paper with one headless call; the CLI's usage gives the token counts."""
        output = await asyncio.to_thread(
            run_claude,
            model=CLAUDE_MODEL,
            system_prompt=render_labeling_prompt(topic),
            schema=labeling_json_schema(topic),
            text=paper_input_text(title, abstract),
            cwd=self._cwd,
        )
        rows = output["structured_output"]["answers"]
        usage = output["modelUsage"][CLAUDE_MODEL]
        return Outcome(
            {row["check"]: row["answer"] for row in rows},
            {row["check"]: row["reason"] for row in rows},
            usage["inputTokens"],
            usage["outputTokens"],
        )


def _screening_papers(
    gold: list[ScreeningGold], pools: dict[str, list[PoolPaper]]
) -> list[tuple[ScreeningGold, PoolPaper]]:
    """The gold screening-set papers with their pool records, in gold order."""
    by_key = {
        (topic_id, paper.paper_key): paper for topic_id, pool in pools.items() for paper in pool
    }
    return [(g, by_key[(g.topic_id, g.paper_key)]) for g in gold if g.in_screening_set]


async def validate(
    backend: SearchJudgeBackend,
    *,
    gold_dir: Path = DEFAULT_GOLD_DIR,
    topics_dir: Path = TOPICS_DIR,
    out_dir: Path = CALIBRATION_DIR,
    progress: Callable[[str], None] = print,
) -> SearchJudgeValidation:
    """Judge the gold screening papers, apply the gate and write the validation file."""
    gold = load_screening_gold(gold_dir)
    topics = load_topics(topics_dir)
    pools = {topic_id: load_pool(gold_dir, topic_id) for topic_id in topics}
    papers = _screening_papers(gold, pools)
    matrix = {g: dict.fromkeys(DECISIONS, 0) for g in ("include", "exclude", "uncertain")}
    disagreements: list[dict[str, str]] = []
    tokens = Counter[str]()
    for number, (label, paper) in enumerate(papers, start=1):
        outcome = await backend.judge_paper(topics[label.topic_id], paper.title, paper.abstract)
        tokens["prompt"] += outcome.prompt_tokens
        tokens["completion"] += outcome.completion_tokens
        matrix[label.decision][outcome.decision] += 1
        if outcome.decision != label.decision:
            disagreements.append(
                {
                    "topic": label.topic_id,
                    "paper_key": label.paper_key,
                    "title": paper.title,
                    "gold": label.decision,
                    "judge": outcome.decision,
                    "reasons": "; ".join(
                        f"{check} {outcome.answers[check]} ({reason})"
                        for check, reason in outcome.reasons.items()
                    )
                    if outcome.answers
                    else "format failure",
                }
            )
        progress(
            f"validation {number}/{len(papers)}: {label.paper_key} gold {label.decision}, "
            f"judge {outcome.decision}"
        )
    result = _summarize(backend, topics, matrix, disagreements, tokens, len(papers))
    write_json(out_dir / f"{backend.judge_id}.json", result.model_dump(mode="json"))
    return result


def _summarize(
    backend: SearchJudgeBackend,
    topics: dict[str, Topic],
    matrix: dict[str, dict[str, int]],
    disagreements: list[dict[str, str]],
    tokens: Counter[str],
    total: int,
) -> SearchJudgeValidation:
    agree = sum(matrix[d][d] for d in matrix)
    judge_includes = sum(row["include"] for row in matrix.values())
    gold_includes = sum(matrix["include"].values())
    both_include = matrix["include"]["include"]
    false_negatives = gold_includes - both_include
    false_positives = judge_includes - both_include
    include_agree = total - false_negatives - false_positives
    failures = sum(row["failed"] for row in matrix.values())
    passed = (
        agree >= min_agree(total)
        and failures == 0
        and abs(judge_includes - gold_includes) <= MAX_INCLUDE_BIAS
        and include_agree >= min_include_agree(total)
    )
    return SearchJudgeValidation(
        judge_id=backend.judge_id,
        identity=backend.identity,
        prompt_sha=prompt_sha(topics),
        agree_k=agree,
        agree_n=total,
        include_agree_k=include_agree,
        judge_includes=judge_includes,
        gold_includes=gold_includes,
        format_failures=failures,
        confusion_matrix=matrix,
        prompt_tokens=tokens["prompt"],
        completion_tokens=tokens["completion"],
        passed=passed,
        disagreements=disagreements,
    )


def min_agree(total: int) -> int:
    """The papers the judge must agree with the gold on: 48 of 60."""
    return math.ceil(total * MIN_AGREE_SHARE)


def min_include_agree(total: int) -> int:
    """The papers the judge must agree with on include versus not include: 52 of 60."""
    return math.ceil(total * MIN_INCLUDE_AGREE_SHARE)


def render_validation(result: SearchJudgeValidation) -> str:
    """Every gate bar with its number, the confusion matrix and the disagreeing papers."""

    def bar(ok: bool) -> str:
        return "pass" if ok else "FAIL"

    bias = abs(result.judge_includes - result.gold_includes)
    lines = [
        f"search judge {result.judge_id} ({result.identity}), prompt {result.prompt_sha[:12]}",
        f"  agree_k            {result.agree_k}/{result.agree_n} "
        f"(>= {min_agree(result.agree_n)}): {bar(result.agree_k >= min_agree(result.agree_n))}",
        f"  format failures    {result.format_failures} (== 0): {bar(result.format_failures == 0)}",
        f"  judge includes     {result.judge_includes} vs gold includes {result.gold_includes}, "
        f"difference {bias} (<= {MAX_INCLUDE_BIAS}): {bar(bias <= MAX_INCLUDE_BIAS)}",
        f"  include agreement  {result.include_agree_k}/{result.agree_n} "
        f"(>= {min_include_agree(result.agree_n)}): "
        f"{bar(result.include_agree_k >= min_include_agree(result.agree_n))}",
        f"  tokens             {result.prompt_tokens} prompt, "
        f"{result.completion_tokens} completion",
        "  confusion matrix (rows gold, columns judge: " + ", ".join(DECISIONS) + ")",
    ]
    lines += [
        f"    {gold:<10}" + "".join(f"{row[d]:>10}" for d in DECISIONS)
        for gold, row in result.confusion_matrix.items()
    ]
    lines.append(f"  RESULT: {'PASSED' if result.passed else 'FAILED'}")
    if result.disagreements:
        lines.append(f"  disagreements ({len(result.disagreements)}):")
        lines += [
            f"    {d['topic']} {d['paper_key']} gold {d['gold']}, judge {d['judge']}: "
            f"{d['title']}\n      {d['reasons']}"
            for d in result.disagreements
        ]
    return "\n".join(lines)


def require_validated(
    backend: SearchJudgeBackend, topics: dict[str, Topic], calibration_dir: Path = CALIBRATION_DIR
) -> None:
    """Refuse an unvalidated judge: a passed file must match the judge's identity and prompt."""
    path = calibration_dir / f"{backend.judge_id}.json"
    if not path.is_file():
        raise ValueError(f"no validation file {path}; run `make eval-search-judge-validate` first")
    stored = SearchJudgeValidation.model_validate_json(path.read_text(encoding="utf-8"))
    if not stored.passed:
        raise ValueError(f"search judge {backend.judge_id} did not pass its validation ({path})")
    if stored.identity != backend.identity or stored.prompt_sha != prompt_sha(topics):
        raise ValueError(
            f"{path} was validated for another model identity or prompt; validate the judge again"
        )


def cache_key(
    backend: SearchJudgeBackend, sha: str, topic_id: str, title: str, abstract: str
) -> str:
    """SHA-256 of the canonical JSON of the judge, its prompt and the paper's text."""
    canonical = json.dumps(
        {
            "judge_id": backend.judge_id,
            "identity": backend.identity,
            "prompt_sha": sha,
            "topic_id": topic_id,
            "title": title,
            "abstract": abstract,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _cached(path: Path) -> SearchJudgment | None:
    if not path.is_file():
        return None
    return SearchJudgment.model_validate_json(path.read_text(encoding="utf-8"))


async def _judge_new_paper(
    backend: SearchJudgeBackend,
    topic: Topic,
    paper: dict[str, Any],
    sha: str,
    cache: Path,
    totals: Counter[str],
) -> SearchJudgment:
    """The judgment of one new paper: from the cache, else one judge call that is then cached."""
    title, abstract = paper.get("title") or "", paper.get("abstract") or ""
    path = (
        cache / topic.topic_id / f"{cache_key(backend, sha, topic.topic_id, title, abstract)}.json"
    )
    stored = _cached(path)
    if stored is not None:
        totals["cache_hits"] += 1
        return stored
    outcome = await backend.judge_paper(topic, title, abstract)
    if outcome.answers is None:
        raise ValueError(
            f"{topic.topic_id}: the search judge gave no valid answer for '{title}'; "
            "a paper is never scored as not relevant without a judgment"
        )
    judgment = SearchJudgment(
        decision=outcome.decision,  # type: ignore[arg-type]
        source="judge",
        answers=outcome.answers,
        reasons=outcome.reasons,
        prompt_tokens=outcome.prompt_tokens,
        completion_tokens=outcome.completion_tokens,
    )
    write_json(path, judgment.model_dump(mode="json"))
    totals["new_papers_judged"] += 1
    totals["prompt_tokens"] += outcome.prompt_tokens
    totals["completion_tokens"] += outcome.completion_tokens
    return judgment


async def judge_run(
    backend: SearchJudgeBackend,
    run_dir: Path,
    data_root: Path,
    *,
    gold_dir: Path = DEFAULT_GOLD_DIR,
    topics_dir: Path = TOPICS_DIR,
    calibration_dir: Path = CALIBRATION_DIR,
    size: int = SEARCH_SET_SIZE,
) -> tuple[SearchJudgments, list[tuple[str, dict[str, Any], SearchJudgment]]]:
    """Judge a live search run's new top-`size` papers and write `search_judgments.json`.

    Returns the judgments and the newly judged papers (topic, paper, judgment) for the spot-check.
    """
    topics = load_topics(topics_dir)
    require_validated(backend, topics, calibration_dir)
    snapshots = load_live_search(run_dir)
    if snapshots is None:
        raise ValueError(f"run {run_dir.name} has no live search.json; run with RUN_SEARCH=1")
    gold = load_screening_gold(gold_dir)
    sha = prompt_sha(topics)
    cache = data_root / CACHE_DIR / backend.judge_id
    totals: Counter[str] = Counter()
    by_topic: dict[str, dict[str, SearchJudgment]] = {}
    fresh: list[tuple[str, dict[str, Any], SearchJudgment]] = []
    for topic_id, snapshot in sorted(snapshots.items()):
        index = gold_index(gold_dir, topic_id, gold)
        by_topic[topic_id] = _gold_entries(snapshot.papers[:size], index)
        before = totals["new_papers_judged"] + totals["cache_hits"]
        for paper in new_papers(snapshot.papers, index, size):
            judgment = await _judge_new_paper(backend, topics[topic_id], paper, sha, cache, totals)
            by_topic[topic_id][paper_key(paper)] = judgment
            fresh.append((topic_id, paper, judgment))
        print(
            f"{topic_id}: {totals['new_papers_judged'] + totals['cache_hits'] - before} new papers"
        )
    judgments = SearchJudgments(topics=by_topic, totals=dict(totals))
    write_json(run_dir / JUDGMENTS_FILE, judgments.model_dump(mode="json"))
    return judgments, fresh


def _gold_entries(papers: list[dict[str, Any]], index: GoldIndex) -> dict[str, SearchJudgment]:
    """The top-10 papers that are in the gold pool, with their gold label (no judge call)."""
    entries = {}
    for paper in papers:
        pool_key = index.match(paper)
        if pool_key is not None:
            entries[pool_key] = SearchJudgment(decision=index.decision[pool_key], source="gold")
    return entries


def render_spot_check(
    fresh: list[tuple[str, dict[str, Any], SearchJudgment]], judgments: SearchJudgments
) -> str:
    """The newly judged papers with their non-yes reasons, for the owner's spot-check (#43)."""
    totals = judgments.totals
    lines = [
        f"newly judged {totals.get('new_papers_judged', 0)}, cache hits "
        f"{totals.get('cache_hits', 0)}, tokens {totals.get('prompt_tokens', 0)} prompt / "
        f"{totals.get('completion_tokens', 0)} completion",
        "",
        "| Topic | Decision | Title | Why |",
        "| --- | --- | --- | --- |",
    ]
    for topic_id, paper, judgment in fresh:
        why = "; ".join(
            f"{check} {answer}: {judgment.reasons.get(check, '')}"
            for check, answer in judgment.answers.items()
            if answer != "yes"
        )
        lines.append(
            f"| {topic_id} | {judgment.decision} | {paper.get('title')} | {why or 'all yes'} |"
        )
    return "\n".join(lines)


def _backend(name: str, run_models: list[str]) -> SearchJudgeBackend:
    if name == CLAUDE_JUDGE:
        return ClaudeSearchBackend()
    return OllamaSearchBackend(name, get_settings().ollama_base_url, run_models)


def main(argv: list[str] | None = None) -> int:
    """Command line entry point: `validate` or `run <run_id>`."""
    parser = argparse.ArgumentParser(description="The search judge: validate it, or judge a run.")
    parser.add_argument("--judge", default=DEFAULT_JUDGE, help="a cluster judge ID, or 'claude'")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    run_parser = commands.add_parser("run")
    run_parser.add_argument("run_id")
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            result = asyncio.run(validate(_backend(args.judge, [])))
            print(render_validation(result))
            return 0 if result.passed else 1
        run_dir = outputs_dir(data_dir(), args.run_id)
        provenance = RunProvenance.model_validate_json(
            (run_dir / "provenance.json").read_text(encoding="utf-8")
        )
        backend = _backend(args.judge, list(provenance.models.values()))
        judgments, fresh = asyncio.run(judge_run(backend, run_dir, data_dir()))
    except (ValueError, RuntimeError, OSError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print(render_spot_check(fresh, judgments))
    print(f"wrote {run_dir / JUDGMENTS_FILE}; next: make eval-score RUN={args.run_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
