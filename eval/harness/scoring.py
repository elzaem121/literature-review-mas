"""Metrics: reads the saved outputs of one run and the gold set. Never calls a model or `src`."""

import json
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from statistics import mean
from typing import Any, get_args

from pydantic import TypeAdapter

from eval.harness.context import load_context, prompt_hit
from eval.harness.gold import (
    DEFAULT_GOLD_DIR,
    SEARCH_SET_SIZE,
    ExtractionFieldGold,
    ExtractionGold,
    ScreeningGold,
    SearchSnapshot,
    load_extraction_gold,
    load_pool,
    load_screening_gold,
    load_search_snapshot,
    resolve_search_set,
)
from eval.harness.records import (
    SCORED_FIELDS,
    CorrectnessVerdict,
    ExtractionOutput,
    FaithfulnessVerdict,
    GoldDecision,
    Judgment,
    ModelDecision,
    PaperContext,
    RetrievedChunk,
    RunProvenance,
    ScreeningRecord,
    Timings,
)
from eval.harness.search_live import (
    gold_index,
    load_live_search,
    load_search_judgments,
    resolve_topic,
)
from eval.harness.text import joined_runs, quote_on_page

RESULTS_DIR = Path(__file__).resolve().parents[1] / "results"
JUDGE_FILE = Path(__file__).resolve().parents[1] / "judge.json"
JUDGMENTS_DIR = "judgments"
RECALL_K = 5
BUDGET_SCREENING_PAPERS = 25
BUDGET_EXTRACTION_PAPERS = 10
GOLD_DECISIONS: tuple[str, ...] = get_args(GoldDecision)
MODEL_DECISIONS: tuple[str, ...] = get_args(ModelDecision)


def score(
    outputs_dir: Path,
    gold_dir: Path = DEFAULT_GOLD_DIR,
    *,
    search_size: int = SEARCH_SET_SIZE,
    judge_file: Path = JUDGE_FILE,
    judge_id: str | None = None,
) -> dict[str, Any]:
    """Score one run's saved outputs against the gold set; refuses a run marked incomplete."""
    provenance = RunProvenance.model_validate_json(_read(outputs_dir / "provenance.json"))
    if provenance.status == "unseen":
        return _score_unseen(outputs_dir, provenance, judge_file=judge_file, judge_id=judge_id)
    if provenance.status == "search_only":
        return _score_search_only(outputs_dir, provenance, gold_dir, search_size)
    if provenance.status != "complete":
        reason = f" ({provenance.incomplete_reason})" if provenance.incomplete_reason else ""
        raise ValueError(f"run {outputs_dir.name} is {provenance.status}{reason}; not scored")
    all_gold = load_screening_gold(gold_dir)
    screening_gold = [r for r in all_gold if r.in_screening_set]
    extraction_gold = load_extraction_gold(gold_dir)
    first = load_screening_run(outputs_dir / "screening_1.json")
    second = load_screening_run(outputs_dir / "screening_2.json")
    retrieval = TypeAdapter(dict[str, list[RetrievedChunk]]).validate_json(
        _read(outputs_dir / "retrieval.json")
    )
    extraction = TypeAdapter(dict[str, ExtractionOutput]).validate_json(
        _read(outputs_dir / "extraction.json")
    )
    timings = Timings.model_validate_json(_read(outputs_dir / "timings.json"))
    snapshots = {
        topic_id: load_search_snapshot(gold_dir, topic_id)
        for topic_id in sorted({r.topic_id for r in all_gold})
    }
    results = {
        "run_id": outputs_dir.name,
        "status": provenance.status,
        "provenance": provenance.model_dump(exclude_unset=True),
        "screening": _screening_section(screening_gold, first),
        "noise": _noise(screening_gold, first, second),
        "search": _search_section(gold_dir, all_gold, snapshots, search_size, outputs_dir),
        "retrieval": _retrieval_section(extraction_gold, retrieval),
        "extraction": _extraction_section(extraction_gold, extraction, provenance),
        "failures": {
            "screening_1": _count_failed(first),
            "screening_2": _count_failed(second),
            "extraction": sum(1 for output in extraction.values() if output.error),
        },
        "timings": _timings_section(timings, extraction_gold),
        "latency_budget_s": _latency_budget(timings, extraction_gold, snapshots),
    }
    results.update(
        _judgment_sections(outputs_dir, judge_file, extraction_gold, extraction, judge_id=judge_id)
    )
    context = load_context(outputs_dir)
    if context is not None:
        results["context"] = _context_section(extraction_gold, context)
    return results


def _score_search_only(
    outputs_dir: Path, provenance: RunProvenance, gold_dir: Path, search_size: int
) -> dict[str, Any]:
    """Score a search-only run: `precision@10` of its live search, nothing else is measured."""
    if load_live_search(outputs_dir) is None:
        raise ValueError(f"run {outputs_dir.name} is search_only but has no search.json")
    all_gold = load_screening_gold(gold_dir)
    snapshots = {
        topic_id: load_search_snapshot(gold_dir, topic_id)
        for topic_id in sorted({r.topic_id for r in all_gold})
    }
    return {
        "run_id": outputs_dir.name,
        "status": provenance.status,
        "provenance": provenance.model_dump(exclude_unset=True),
        "search": _search_section(gold_dir, all_gold, snapshots, search_size, outputs_dir),
    }


def _score_unseen(
    outputs_dir: Path,
    provenance: RunProvenance,
    *,
    judge_file: Path = JUDGE_FILE,
    judge_id: str | None = None,
) -> dict[str, Any]:
    """Score an unseen-papers run without screening or gold: found, evidence, faithfulness."""
    extraction = TypeAdapter(dict[str, ExtractionOutput]).validate_json(
        _read(outputs_dir / "extraction.json")
    )
    paper_keys = sorted(extraction)
    found_per_paper = {
        key: ratio(
            sum(r.status == "found" for r in extraction[key].fields),
            len(SCORED_FIELDS),
        )
        for key in paper_keys
    }
    found_records = [
        record
        for key in paper_keys
        for record in extraction[key].fields
        if record.status == "found"
    ]
    evidence: Any = (
        {
            "pooled": ratio(sum(r.evidence is not None for r in found_records), len(found_records)),
            "fields": {
                name: ratio(
                    sum(r.evidence is not None for r in found_records if r.field == name),
                    sum(1 for r in found_records if r.field == name),
                )
                for name in SCORED_FIELDS
            },
        }
        if _has_evidence_recording(provenance)
        else "not measured"
    )
    results: dict[str, Any] = {
        "run_id": outputs_dir.name,
        "status": provenance.status,
        "provenance": provenance.model_dump(exclude_unset=True),
        "extraction": {
            "found": {
                "pooled": ratio(len(found_records), len(paper_keys) * len(SCORED_FIELDS)),
                "papers": found_per_paper,
            },
            "evidence": evidence,
        },
        "failures": {
            "extraction": sum(1 for output in extraction.values() if output.error),
        },
    }
    context = load_context(outputs_dir)
    if context is not None:
        results["context"] = {
            "prompt_tokens": {
                key: context[key].prompt_tokens for key in paper_keys if key in context
            },
            "tiers": {key: context[key].tier for key in paper_keys if key in context},
        }
    timings_path = outputs_dir / "timings.json"
    if timings_path.is_file():
        timings = Timings.model_validate_json(_read(timings_path))
        results["timings"] = {
            "retrieval_s": {
                key: timings.retrieval_s[key] for key in paper_keys if key in timings.retrieval_s
            },
            "extraction_s": {
                key: timings.extraction_s[key] for key in paper_keys if key in timings.extraction_s
            },
            "extraction_per_paper_s": mean(
                timings.extraction_s[key] for key in paper_keys if key in timings.extraction_s
            )
            if timings.extraction_s
            else 0.0,
        }
    results.update(_judgment_sections(outputs_dir, judge_file, [], extraction, judge_id=judge_id))
    return results


def ratio(k: int, n: int) -> dict[str, Any]:
    """A count out of a total, with its rate; the rate is None when the total is zero."""
    return {"k": k, "n": n, "rate": k / n if n else None}


def write_results(results: dict[str, Any], results_dir: Path = RESULTS_DIR) -> Path:
    """Write a results structure to `<results_dir>/<run_id>.json` and return the path."""
    path = results_dir / f"{results['run_id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def retrieval_hit(chunks: list[RetrievedChunk], field: ExtractionFieldGold) -> bool:
    """Whether the gold quote is in the field's top-`RECALL_K` chunks, neighbours joined."""
    top = [chunk for chunk in chunks if chunk.field == field.field and chunk.rank <= RECALL_K]
    return any(quote_on_page(field.quote, text) for text in joined_runs(top))


def field_found(output: ExtractionOutput, field: ExtractionFieldGold) -> bool:
    """Whether the extractor reported the gold field as found."""
    return any(r.field == field.field and r.status == "found" for r in output.fields)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_screening_run(path: Path) -> dict[str, ScreeningRecord]:
    """Read a `screening_*.json` file into its records by paper key."""
    records = TypeAdapter(list[ScreeningRecord]).validate_json(_read(path))
    return {record.paper_key: record for record in records}


def model_decision(run: dict[str, ScreeningRecord], paper_key: str, run_name: str) -> str:
    """The screener's decision for a paper; fails if the run has no record for it."""
    if paper_key not in run:
        raise ValueError(f"{run_name} has no screening record for paper {paper_key}")
    return run[paper_key].decision


def _count_failed(run: dict[str, ScreeningRecord]) -> int:
    return sum(1 for record in run.values() if record.decision == "failed")


def _by_topic(records: list[ScreeningGold]) -> dict[str, list[ScreeningGold]]:
    grouped: dict[str, list[ScreeningGold]] = defaultdict(list)
    for record in records:
        grouped[record.topic_id].append(record)
    return dict(sorted(grouped.items()))


def _screening_section(
    gold: list[ScreeningGold], run: dict[str, ScreeningRecord]
) -> dict[str, Any]:
    return {
        "topics": {
            topic_id: _screening_metrics(records, run)
            for topic_id, records in _by_topic(gold).items()
        },
        "pooled": _screening_metrics(gold, run),
    }


def _screening_metrics(
    gold: list[ScreeningGold], run: dict[str, ScreeningRecord]
) -> dict[str, Any]:
    table = {g: dict.fromkeys(MODEL_DECISIONS, 0) for g in GOLD_DECISIONS}
    for record in gold:
        table[record.decision][model_decision(run, record.paper_key, "screening_1.json")] += 1
    n_include = sum(table["include"].values())
    n_exclude = sum(table["exclude"].values())
    return {
        "table": table,
        "include_recall": ratio(table["include"]["include"], n_include),
        "exclude_recall": ratio(table["exclude"]["exclude"], n_exclude),
        "hard_errors": ratio(
            table["include"]["exclude"] + table["exclude"]["include"], n_include + n_exclude
        ),
        "failed": sum(row["failed"] for row in table.values()),
        "gold_uncertain_outcomes": dict(table["uncertain"]),
    }


def _noise(
    gold: list[ScreeningGold],
    first: dict[str, ScreeningRecord],
    second: dict[str, ScreeningRecord],
) -> dict[str, int]:
    flipped = [
        record
        for record in gold
        if model_decision(first, record.paper_key, "screening_1.json")
        != model_decision(second, record.paper_key, "screening_2.json")
    ]
    return {
        "flips_total": len(flipped),
        "flips_gold_include": sum(1 for record in flipped if record.decision == "include"),
    }


def _search_section(
    gold_dir: Path,
    gold: list[ScreeningGold],
    snapshots: dict[str, SearchSnapshot],
    size: int,
    outputs_dir: Path | None = None,
) -> dict[str, Any]:
    """`precision@10` of the run's live search when it has one, else of the frozen snapshots."""
    live = load_live_search(outputs_dir) if outputs_dir is not None else None
    if live is not None:
        assert outputs_dir is not None
        return _live_search_section(outputs_dir, gold_dir, gold, live, size)
    topics = {
        topic_id: _precision(
            {r.paper_key: r.decision for r in gold if r.topic_id == topic_id},
            resolve_search_set(snapshot, load_pool(gold_dir, topic_id), size),
            size,
            topic_id,
        )
        for topic_id, snapshot in snapshots.items()
    }
    return {"live": False, "precision_at_10": _pooled_precision(topics)}


def _pooled_precision(topics: dict[str, dict[str, Any]]) -> dict[str, Any]:
    pooled = ratio(sum(t["k"] for t in topics.values()), sum(t["n"] for t in topics.values()))
    return {"topics": topics, "pooled": pooled}


def _live_search_section(
    outputs_dir: Path,
    gold_dir: Path,
    gold: list[ScreeningGold],
    live: dict[str, SearchSnapshot],
    size: int,
) -> dict[str, Any]:
    """Relevant top-10 slots of a live search; new papers need the run's search judgments."""
    judgments = load_search_judgments(outputs_dir)
    topics = {}
    for topic_id in sorted({record.topic_id for record in gold}):
        if topic_id not in live:
            raise ValueError(f"{outputs_dir.name} search.json has no search for {topic_id}")
        results = resolve_topic(
            topic_id, live[topic_id].papers, gold_index(gold_dir, topic_id, gold), judgments, size
        )
        topics[topic_id] = ratio(sum(result.relevant for result in results), size)
    section: dict[str, Any] = {"live": True, "precision_at_10": _pooled_precision(topics)}
    if judgments is not None:
        section["judge_tokens"] = {
            "prompt": judgments.totals.get("prompt_tokens", 0),
            "completion": judgments.totals.get("completion_tokens", 0),
        }
    return section


def _precision(
    decisions: dict[str, str], resolved: list[str | None], size: int, topic_id: str
) -> dict[str, Any]:
    """Gold includes among the search results; a second copy of a study is not relevant."""
    seen: set[str] = set()
    relevant = 0
    for rank, key in enumerate(resolved, start=1):
        if key is None:
            raise ValueError(f"{topic_id}: search result {rank} is not in the gold pool")
        if key not in seen and decisions[key] == "include":
            relevant += 1
        seen.add(key)
    return ratio(relevant, size)


def _retrieval_section(
    gold: list[ExtractionGold], retrieval: dict[str, list[RetrievedChunk]]
) -> dict[str, Any]:
    def hit(paper: ExtractionGold, field: ExtractionFieldGold) -> bool:
        return retrieval_hit(_for_paper(retrieval, paper.paper_key, "retrieval.json"), field)

    return {"recall_at_5": _field_ratios(gold, hit)}


def _context_section(
    gold: list[ExtractionGold], context: dict[str, PaperContext]
) -> dict[str, Any]:
    def hit(paper: ExtractionGold, field: ExtractionFieldGold) -> bool:
        return prompt_hit(_for_paper(context, paper.paper_key, "context.json").blocks, field.quote)

    return {
        "prompt_recall": _field_ratios(gold, hit),
        "prompt_tokens": {
            paper.paper_key: _for_paper(context, paper.paper_key, "context.json").prompt_tokens
            for paper in gold
        },
    }


def _has_evidence_recording(provenance: RunProvenance) -> bool:
    """Whether the run's extraction prompt records per-field evidence (v2 and later)."""
    version = provenance.prompt_versions.get("extraction", "v1")
    return version != "v1" and not version.startswith("v1-")


def _evidence_section(
    gold: list[ExtractionGold], extraction: dict[str, ExtractionOutput]
) -> dict[str, Any]:
    """Share of reported `found` values with verified evidence, pooled and per field."""
    found_records = [
        record
        for paper in gold
        for record in _for_paper(extraction, paper.paper_key, "extraction.json").fields
        if record.status == "found"
    ]
    return {
        "pooled": ratio(sum(r.evidence is not None for r in found_records), len(found_records)),
        "fields": {
            name: ratio(
                sum(r.evidence is not None for r in found_records if r.field == name),
                sum(1 for r in found_records if r.field == name),
            )
            for name in SCORED_FIELDS
        },
    }


def _extraction_section(
    gold: list[ExtractionGold],
    extraction: dict[str, ExtractionOutput],
    provenance: RunProvenance,
) -> dict[str, Any]:
    def found(paper: ExtractionGold, field: ExtractionFieldGold) -> bool:
        return field_found(_for_paper(extraction, paper.paper_key, "extraction.json"), field)

    evidence: Any = (
        _evidence_section(gold, extraction)
        if _has_evidence_recording(provenance)
        else "not measured"
    )
    return {"found": _field_ratios(gold, found), "evidence": evidence}


def _for_paper[T](by_paper: dict[str, T], paper_key: str, file_name: str) -> T:
    if paper_key not in by_paper:
        raise ValueError(f"{file_name} has no entry for extraction-gold paper {paper_key}")
    return by_paper[paper_key]


def _field_ratios(
    gold: list[ExtractionGold], is_hit: Callable[[ExtractionGold, ExtractionFieldGold], bool]
) -> dict[str, Any]:
    """Count the gold fields for which `is_hit(paper, field)` holds, per field and pooled."""
    hits = dict.fromkeys(SCORED_FIELDS, 0)
    totals = dict.fromkeys(SCORED_FIELDS, 0)
    for paper in gold:
        for field in paper.fields:
            totals[field.field] += 1
            hits[field.field] += is_hit(paper, field)
    return {
        "fields": {name: ratio(hits[name], totals[name]) for name in SCORED_FIELDS},
        "pooled": ratio(sum(hits.values()), sum(totals.values())),
    }


def _timings_section(timings: Timings, gold: list[ExtractionGold]) -> dict[str, Any]:
    keys = [paper.paper_key for paper in gold]
    return {
        "screening_pass_s": timings.screening_pass_s,
        "screening_per_paper_s": _screening_per_paper(timings),
        "retrieval_per_paper_s": mean(timings.retrieval_s[key] for key in keys),
        "extraction_per_paper_s": mean(timings.extraction_s[key] for key in keys),
        "retrieval_extraction_per_paper_s": _extraction_per_paper(timings, keys),
    }


def _screening_per_paper(timings: Timings) -> float:
    return mean(seconds / timings.screening_papers for seconds in timings.screening_pass_s)


def _extraction_per_paper(timings: Timings, keys: list[str]) -> float:
    return mean(timings.retrieval_s[key] + timings.extraction_s[key] for key in keys)


def _latency_budget(
    timings: Timings, gold: list[ExtractionGold], snapshots: dict[str, SearchSnapshot]
) -> float:
    """Search time plus the per-paper agent times; a live search replaces the frozen search time."""
    search_s = (
        mean(timings.search_s.values())
        if timings.search_s
        else mean(snapshot.duration_s for snapshot in snapshots.values())
    )
    keys = [paper.paper_key for paper in gold]
    return (
        search_s
        + BUDGET_SCREENING_PAPERS * _screening_per_paper(timings)
        + BUDGET_EXTRACTION_PAPERS * _extraction_per_paper(timings, keys)
    )


def _judgment_sections(
    outputs_dir: Path,
    judge_file: Path,
    gold: list[ExtractionGold],
    extraction: dict[str, ExtractionOutput],
    *,
    judge_id: str | None = None,
) -> dict[str, Any]:
    """The faithfulness and correctness sections, when a judge is selected and the run is judged."""
    if judge_id is None:
        if not judge_file.is_file():
            return {}
        judge_id = json.loads(judge_file.read_text(encoding="utf-8"))["judge_id"]
    base = outputs_dir / JUDGMENTS_DIR / judge_id
    faith_path = base / "faithfulness.json"
    corr_path = base / "correctness.json"
    if not faith_path.is_file() and not corr_path.is_file():
        return {}
    found = {
        (key, record.field)
        for key, output in extraction.items()
        for record in output.fields
        if record.status == "found"
    }
    sections: dict[str, Any] = {}
    if faith_path.is_file():
        faithfulness = _read_judgments(faith_path)
        _require_coverage(faithfulness, found, "faithfulness.json")
        sections["faithfulness"] = _judged_ratios(faithfulness, _is_faithful) | {
            "judge_id": judge_id,
            "quote_not_in_context": sum("quote_not_in_context" in j.flags for j in faithfulness),
        }
    if corr_path.is_file():
        correctness = _read_judgments(corr_path)
        gold_found = {
            (paper.paper_key, field.field)
            for paper in gold
            for field in paper.fields
            if (paper.paper_key, field.field) in found
        }
        _require_coverage(correctness, gold_found, "correctness.json")
        complete = _judged_ratios(correctness, _is_complete)
        sections["correctness"] = _judged_ratios(correctness, _is_correct) | {
            "complete": {"pooled": complete["pooled"], "fields": complete["fields"]},
            "judge_id": judge_id,
            "calibrated": False,
        }
    return sections


def _read_judgments(path: Path) -> list[Judgment]:
    return list(TypeAdapter(dict[str, Judgment]).validate_json(_read(path)).values())


def _require_coverage(judgments: list[Judgment], expected: set[tuple[str, str]], name: str) -> None:
    """Fail when the judgments do not cover exactly the values that were to be judged."""
    covered = {(j.paper_key, j.field) for j in judgments}
    if covered != expected:
        raise ValueError(f"{name} is out of date: run `make eval-judge` again for this run")


def _is_faithful(judgment: Judgment) -> bool:
    verdict = judgment.verdict
    return (
        isinstance(verdict, FaithfulnessVerdict)
        and verdict.verdict == "supported"
        and not judgment.flags
    )


def _is_correct(judgment: Judgment) -> bool:
    verdict = judgment.verdict
    return isinstance(verdict, CorrectnessVerdict) and verdict.correct in {"yes", "partial"}


def _is_complete(judgment: Judgment) -> bool:
    verdict = judgment.verdict
    return isinstance(verdict, CorrectnessVerdict) and verdict.correct == "yes"


def _judged_ratios(
    judgments: list[Judgment], is_good: Callable[[Judgment], bool]
) -> dict[str, Any]:
    """The share of judged values that are good, pooled and per field, without format failures."""
    judged = [j for j in judgments if j.verdict is not None]
    return {
        "pooled": ratio(sum(is_good(j) for j in judged), len(judged)),
        "fields": {
            name: ratio(
                sum(is_good(j) for j in judged if j.field == name),
                sum(1 for j in judged if j.field == name),
            )
            for name in SCORED_FIELDS
        },
        "format_failures": len(judgments) - len(judged),
    }
