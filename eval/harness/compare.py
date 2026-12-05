"""Compares two eval runs under the Phase 2b decision rule (`docs/designs/phase2b.md` S1, C2).

Unlike `eval/gold_build/compare.py`, which compares the model labeler with the human labels, this
compares a candidate eval run with a reference run. It reads saved outputs only and never calls a
model.
"""

import argparse
import json
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from eval.harness.context import load_context, prompt_hit
from eval.harness.data_dir import data_dir, outputs_dir
from eval.harness.gold import (
    DEFAULT_GOLD_DIR,
    SEARCH_SET_SIZE,
    load_extraction_gold,
    load_screening_gold,
)
from eval.harness.ollama_models import identity
from eval.harness.records import ExtractionOutput, RetrievedChunk, RunProvenance
from eval.harness.scoring import (
    BUDGET_SCREENING_PAPERS,
    field_found,
    load_screening_run,
    model_decision,
    retrieval_hit,
    score,
)

EVAL_DIR = Path(__file__).resolve().parents[1]
REFERENCE_FILE = EVAL_DIR / "reference.json"
JUDGE_FILE = EVAL_DIR / "judge.json"
NET_THRESHOLD = 2
MIN_WIN_PAPERS = 2
GUARD_METRICS = (
    "screening_include",
    "screening_exclude",
    "search_precision",
    "prompt_recall",
    "extraction_found",
    "faithfulness",
    "correctness",
)
TARGET_METRICS = (*GUARD_METRICS, "complete")
REPORT_ONLY_METRICS = ("retrieval_recall", "complete")
NO_LIVE_SEARCH = "no live search.json"
SEARCH_ONLY_RUN = "search-only run"
SKIPPED_FORMAT_FAILURE = "judge format failure"
MAX_UNCERTAIN_INCLUDES = 3
MISSED = {"exclude", "failed"}
# Targets that change only search or screening: extraction is untouched, `correctness` only drifts.
PURE_SELECTION_TARGETS = {"screening_include", "screening_exclude", "search_precision"}
EXTRACTION_PROVENANCE_PREFIX = "extraction"

Verdict = Literal["keep", "reject", "no change", "accept fix"]


class Reference(BaseModel):
    """The committed `eval/reference.json`: the last accepted run, latency budget and keep bar."""

    model_config = ConfigDict(extra="forbid")

    reference_run: str
    latency_budget_s: float | None = None
    keep_threshold: int = NET_THRESHOLD
    latency_runs: list[str] = Field(default_factory=list)


class JudgedValue(BaseModel):
    """One stored judgment as the comparison reads it; `verdict` is None on a format failure."""

    paper_key: str
    field: str
    verdict: dict[str, str] | None
    flags: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class MetricResult:
    """Wins and losses of the candidate on one metric; `note` says why a metric is not measured."""

    wins: int = 0
    losses: int = 0
    measured: bool = True
    note: str = ""
    win_papers: tuple[str, ...] = ()
    win_fields: tuple[tuple[str, str], ...] = ()
    loss_fields: tuple[tuple[str, str], ...] = ()

    @property
    def net(self) -> int:
        """Wins minus losses."""
        return self.wins - self.losses

    @property
    def worse(self) -> bool:
        """Whether the candidate lost at least `NET_THRESHOLD` more than it won."""
        return self.measured and -self.net >= NET_THRESHOLD


@dataclass(frozen=True)
class GateResult:
    """Whether one gate passed, with the numbers behind it; `report_only` never rejects."""

    passed: bool
    detail: str
    report_only: bool = False


@dataclass(frozen=True)
class Comparison:
    """The outcome of comparing a candidate run with the reference run."""

    base_run: str
    cand_run: str
    target: str | None
    metrics: dict[str, MetricResult]
    gates: dict[str, GateResult]
    verdict: Verdict
    warnings: list[str] = field(default_factory=list)
    fix: bool = False
    report_only: tuple[str, ...] = ()


def load_reference(path: Path = REFERENCE_FILE) -> Reference:
    """Read `eval/reference.json`; fails clearly when it is missing or malformed."""
    if not path.is_file():
        raise ValueError(f"{path} does not exist; it names the reference run")
    return Reference.model_validate_json(path.read_text(encoding="utf-8"))


def compare(
    base_dir: Path,
    cand_dir: Path,
    gold_dir: Path,
    target: str | None,
    judge_id: str | None,
    *,
    fix: bool = False,
    reference_file: Path = REFERENCE_FILE,
    judge_file: Path = JUDGE_FILE,
    search_size: int = SEARCH_SET_SIZE,
) -> Comparison:
    """Apply S1 (with Block C amendments a–i) to a candidate run against the reference run."""
    _check_mode(target, fix)
    base_provenance, cand_provenance = _read_provenance(base_dir), _read_provenance(cand_dir)
    _check_comparable(base_dir, base_provenance, cand_dir, cand_provenance)
    base_scores = score(base_dir, gold_dir, search_size=search_size, judge_file=judge_file)
    cand_scores = score(cand_dir, gold_dir, search_size=search_size, judge_file=judge_file)
    metrics = _metrics(
        base_dir, cand_dir, gold_dir, judge_id, base_scores, cand_scores, cand_provenance
    )
    if target is not None and not metrics[target].measured:
        raise ValueError(f"target {target} is not measured: {metrics[target].note}")
    reference = load_reference(reference_file)
    gates = _gates(
        base_dir,
        cand_dir,
        gold_dir,
        base_provenance,
        cand_provenance,
        base_scores,
        cand_scores,
        reference,
    )
    report_only = _report_only_guards(target, fix, base_provenance, cand_provenance)
    warnings = _warnings(base_provenance, cand_provenance, metrics)
    repeat_diff = _judge_repeat_diff(judge_file, judge_id)
    verdict = _verdict(
        metrics,
        gates,
        target,
        fix=fix,
        keep_threshold=reference.keep_threshold,
        repeat_diff=repeat_diff,
        report_only=report_only,
    )
    return Comparison(
        base_run=base_dir.name,
        cand_run=cand_dir.name,
        target=target,
        metrics=metrics,
        gates=gates,
        verdict=verdict,
        warnings=warnings,
        fix=fix,
        report_only=report_only,
    )


def render(comparison: Comparison) -> str:
    """The Markdown block pasted into the experiment's row in `docs/experiments_2b.md`."""
    lines = [
        f"**eval-compare** candidate `{comparison.cand_run}` "
        f"against reference `{comparison.base_run}`",
        "",
        "| Metric | Wins | Losses | Net | Worse |",
        "| --- | --- | --- | --- | --- |",
    ]
    lines += [
        _metric_row(name, result, comparison.target, comparison.report_only)
        for name, result in comparison.metrics.items()
    ]
    lines += ["", "| Gate | Result | Detail |", "| --- | --- | --- |"]
    lines += [
        f"| {name} | {_gate_status(gate)} | {gate.detail} |"
        for name, gate in comparison.gates.items()
    ]
    scope = "fix" if comparison.fix else f"target `{comparison.target}`"
    lines += ["", f"Verdict: **{comparison.verdict}** ({scope})"]
    if comparison.target is not None and comparison.target != "search_precision":
        win_papers = comparison.metrics[comparison.target].win_papers
        papers = ", ".join(win_papers) if win_papers else "none"
        lines.append(f"Target win papers: {papers}")
    correctness = comparison.metrics.get("correctness")
    if (
        correctness
        and correctness.measured
        and (comparison.target == "correctness" or correctness.worse)
        and (correctness.win_fields or correctness.loss_fields)
    ):
        wins = ", ".join(f"{p}:{f}" for p, f in correctness.win_fields) or "none"
        losses = ", ".join(f"{p}:{f}" for p, f in correctness.loss_fields) or "none"
        lines.append(f"Correctness flipped fields (owner review): wins={wins}; losses={losses}")
    complete = comparison.metrics.get("complete")
    if (
        complete
        and complete.measured
        and comparison.target == "complete"
        and (complete.win_fields or complete.loss_fields)
    ):
        wins = ", ".join(f"{p}:{f}" for p, f in complete.win_fields) or "none"
        losses = ", ".join(f"{p}:{f}" for p, f in complete.loss_fields) or "none"
        lines.append(f"Complete flipped fields (owner review): wins={wins}; losses={losses}")
    lines += [f"\nWarning: {warning}" for warning in comparison.warnings]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Command line entry point; prints the Markdown block."""
    parser = argparse.ArgumentParser(description="Compare a candidate eval run with the reference.")
    parser.add_argument("--cand", required=True, help="run ID of the candidate")
    parser.add_argument("--target", choices=TARGET_METRICS, help="the target metric")
    parser.add_argument(
        "--fix", action="store_true", help="guarded fix mode (no target; accept fix or reject)"
    )
    parser.add_argument("--base", help="run ID of the reference (default: eval/reference.json)")
    parser.add_argument(
        "--judge", help="judge ID to read judgments from (default: eval/judge.json)"
    )
    args = parser.parse_args(argv)
    try:
        root = data_dir()
        base_id = args.base or load_reference().reference_run
        comparison = compare(
            outputs_dir(root, base_id),
            outputs_dir(root, args.cand),
            DEFAULT_GOLD_DIR,
            args.target,
            args.judge or _selected_judge_id(),
            fix=args.fix,
        )
    except (ValueError, RuntimeError, OSError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print(render(comparison), end="")
    return 0


def _selected_judge_id(path: Path = JUDGE_FILE) -> str | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))["judge_id"]


def _judge_repeat_diff(path: Path, judge_id: str | None) -> int:
    """The selected judge's recorded repeat-run difference, or 0 when absent or another judge."""
    if judge_id is None or not path.is_file():
        return 0
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("judge_id") != judge_id:
        return 0
    return int((data.get("calibration") or {}).get("repeat_diff") or 0)


def _check_mode(target: str | None, fix: bool) -> None:
    if fix:
        if target is not None:
            raise ValueError("--fix takes no --target")
        return
    if target is None:
        raise ValueError("a target metric is required unless --fix is set")
    if target not in TARGET_METRICS:
        raise ValueError(f"target must be one of {', '.join(TARGET_METRICS)}; got {target}")


def _read_provenance(run_dir: Path) -> RunProvenance:
    path = run_dir / "provenance.json"
    if not path.is_file():
        raise ValueError(f"run {run_dir.name} has no provenance.json at {path}")
    return RunProvenance.model_validate_json(path.read_text(encoding="utf-8"))


def _check_comparable(
    base_dir: Path, base: RunProvenance, cand_dir: Path, cand: RunProvenance
) -> None:
    for run_dir, provenance in ((base_dir, base), (cand_dir, cand)):
        # A search-only candidate is compared on `search_precision` alone.
        if provenance.status == "search_only" and run_dir == cand_dir:
            continue
        if provenance.status != "complete":
            reason = f" ({provenance.incomplete_reason})" if provenance.incomplete_reason else ""
            raise ValueError(
                f"run {run_dir.name} is {provenance.status}{reason}; "
                "re-run it instead of comparing it"
            )
    if base.gold_version != cand.gold_version:
        raise ValueError(
            f"gold_version differs: {base_dir.name} has {base.gold_version}, "
            f"{cand_dir.name} has {cand.gold_version}"
        )


def _tally(items: Iterable[tuple[str, str | None, bool, bool]]) -> MetricResult:
    """Count wins, losses, winning papers and flipped fields over (paper, field, ref, cand)."""
    wins = losses = 0
    win_papers: set[str] = set()
    win_fields: list[tuple[str, str]] = []
    loss_fields: list[tuple[str, str]] = []
    for paper_key, field_name, ref_good, cand_good in items:
        if cand_good and not ref_good:
            wins += 1
            win_papers.add(paper_key)
            if field_name is not None:
                win_fields.append((paper_key, field_name))
        elif ref_good and not cand_good:
            losses += 1
            if field_name is not None:
                loss_fields.append((paper_key, field_name))
    return MetricResult(
        wins=wins,
        losses=losses,
        win_papers=tuple(sorted(win_papers)),
        win_fields=tuple(win_fields),
        loss_fields=tuple(loss_fields),
    )


def _metrics(
    base_dir: Path,
    cand_dir: Path,
    gold_dir: Path,
    judge_id: str | None,
    base_scores: dict,
    cand_scores: dict,
    cand_provenance: RunProvenance,
) -> dict[str, MetricResult]:
    search = _search_precision_metric(base_scores, cand_scores)
    if cand_provenance.status == "search_only":
        skipped = MetricResult(measured=False, note=SEARCH_ONLY_RUN)
        return {name: search if name == "search_precision" else skipped for name in TARGET_METRICS}
    results = {
        "screening_include": _screening_metric(base_dir, cand_dir, gold_dir, "include"),
        "screening_exclude": _screening_metric(base_dir, cand_dir, gold_dir, "exclude"),
        "search_precision": search,
        "retrieval_recall": _retrieval_metric(base_dir, cand_dir, gold_dir),
        "prompt_recall": _prompt_recall_metric(base_dir, cand_dir, gold_dir),
        "extraction_found": _extraction_metric(base_dir, cand_dir, gold_dir, judge_id),
    }
    results["faithfulness"] = _judged_metric(
        base_dir, cand_dir, gold_dir, judge_id, "faithfulness", gold_only=False
    )
    results["correctness"] = _judged_metric(
        base_dir, cand_dir, gold_dir, judge_id, "correctness", gold_only=True
    )
    results["complete"] = _judged_metric(
        base_dir, cand_dir, gold_dir, judge_id, "correctness", gold_only=True, complete_only=True
    )
    return results


def _search_precision_metric(base_scores: dict, cand_scores: dict) -> MetricResult:
    """Unpaired pooled relevant top-10 slots (S1, Block B); only a run with a live search counts."""
    if not cand_scores["search"]["live"]:
        return MetricResult(measured=False, note=NO_LIVE_SEARCH)
    base_k = base_scores["search"]["precision_at_10"]["pooled"]["k"]
    cand_k = cand_scores["search"]["precision_at_10"]["pooled"]["k"]
    return MetricResult(wins=max(cand_k - base_k, 0), losses=max(base_k - cand_k, 0))


def _screening_metric(
    base_dir: Path, cand_dir: Path, gold_dir: Path, decision: str
) -> MetricResult:
    base = load_screening_run(base_dir / "screening_1.json")
    cand = load_screening_run(cand_dir / "screening_1.json")
    papers = [
        record.paper_key
        for record in load_screening_gold(gold_dir)
        if record.in_screening_set and record.decision == decision
    ]

    def good(run: dict, key: str) -> bool:
        outcome = model_decision(run, key, "screening_1.json")
        # Amendment j: `uncertain` papers go downstream, so on a gold include it is not a loss;
        # on a gold exclude it is not a win.
        return outcome in {"include", "uncertain"} if decision == "include" else outcome == decision

    return _tally((key, None, good(base, key), good(cand, key)) for key in papers)


def _retrieval_metric(base_dir: Path, cand_dir: Path, gold_dir: Path) -> MetricResult:
    adapter = TypeAdapter(dict[str, list[RetrievedChunk]])
    base = adapter.validate_json((base_dir / "retrieval.json").read_text(encoding="utf-8"))
    cand = adapter.validate_json((cand_dir / "retrieval.json").read_text(encoding="utf-8"))
    return _tally(
        (
            paper.paper_key,
            gold.field,
            retrieval_hit(base[paper.paper_key], gold),
            retrieval_hit(cand[paper.paper_key], gold),
        )
        for paper in load_extraction_gold(gold_dir)
        for gold in paper.fields
    )


def _prompt_recall_metric(base_dir: Path, cand_dir: Path, gold_dir: Path) -> MetricResult:
    base, cand = load_context(base_dir), load_context(cand_dir)
    if base is None or cand is None:
        return MetricResult(measured=False, note="no context.json")
    return _tally(
        (
            paper.paper_key,
            gold.field,
            prompt_hit(base[paper.paper_key].blocks, gold.quote),
            prompt_hit(cand[paper.paper_key].blocks, gold.quote),
        )
        for paper in load_extraction_gold(gold_dir)
        for gold in paper.fields
    )


def _extraction_metric(
    base_dir: Path, cand_dir: Path, gold_dir: Path, judge_id: str | None
) -> MetricResult:
    base, cand = _load_extraction(base_dir), _load_extraction(cand_dir)
    base_faith = _load_judgments(base_dir, judge_id, "faithfulness") if judge_id else None
    items: list[tuple[str, str | None, bool, bool]] = []
    for paper in load_extraction_gold(gold_dir):
        for gold in paper.fields:
            ref_found = field_found(base[paper.paper_key], gold)
            cand_found = field_found(cand[paper.paper_key], gold)
            # Amendment b: dropping a reference value judged unfaithful is not a loss.
            if (
                ref_found
                and not cand_found
                and _is_unfaithful(base_faith, paper.paper_key, gold.field)
            ):
                ref_found = False
            items.append((paper.paper_key, gold.field, ref_found, cand_found))
    return _tally(items)


def _is_unfaithful(
    judgments: dict[tuple[str, str], JudgedValue] | None, paper_key: str, field_name: str
) -> bool:
    """Whether the stored faithfulness judgment rates (paper, field) as unfaithful."""
    if judgments is None or (paper_key, field_name) not in judgments:
        return False
    judged = judgments[(paper_key, field_name)]
    return judged.verdict is not None and not _is_good(judged, "faithfulness")


def _load_extraction(run_dir: Path) -> dict[str, ExtractionOutput]:
    text = (run_dir / "extraction.json").read_text(encoding="utf-8")
    return TypeAdapter(dict[str, ExtractionOutput]).validate_json(text)


def _judged_metric(
    base_dir: Path,
    cand_dir: Path,
    gold_dir: Path,
    judge_id: str | None,
    name: Literal["faithfulness", "correctness"],
    *,
    gold_only: bool,
    complete_only: bool = False,
) -> MetricResult:
    """Wins and losses over the values both runs report found, from the stored judgments."""
    if judge_id is None:
        return MetricResult(measured=False, note="no judge selected")
    base_judged = _load_judgments(base_dir, judge_id, name)
    cand_judged = _load_judgments(cand_dir, judge_id, name)
    if base_judged is None or cand_judged is None:
        return MetricResult(measured=False, note=f"no {name} judgments for judge {judge_id}")
    base, cand = _load_extraction(base_dir), _load_extraction(cand_dir)
    gold_fields = {
        paper.paper_key: {gold.field for gold in paper.fields}
        for paper in load_extraction_gold(gold_dir)
    }
    items: list[tuple[str, str | None, bool, bool]] = []
    skipped = 0
    for paper_key in sorted(gold_fields):
        both_found = _found_fields(base[paper_key]) & _found_fields(cand[paper_key])
        for field_name in sorted(both_found & gold_fields[paper_key] if gold_only else both_found):
            ref = _judgment(base_judged, base_dir, paper_key, field_name, name)
            new = _judgment(cand_judged, cand_dir, paper_key, field_name, name)
            if ref.verdict is None or new.verdict is None:
                skipped += 1
                continue
            items.append(
                (
                    paper_key,
                    field_name,
                    _is_good(ref, name, complete_only=complete_only),
                    _is_good(new, name, complete_only=complete_only),
                )
            )
    note = f"{skipped} values skipped ({SKIPPED_FORMAT_FAILURE})" if skipped else ""
    return replace(_tally(items), note=note)


def _found_fields(output: ExtractionOutput) -> set[str]:
    return {record.field for record in output.fields if record.status == "found"}


def _load_judgments(
    run_dir: Path, judge_id: str, name: str
) -> dict[tuple[str, str], JudgedValue] | None:
    path = run_dir / "judgments" / judge_id / f"{name}.json"
    if not path.is_file():
        return None
    stored = TypeAdapter(dict[str, JudgedValue]).validate_json(path.read_text(encoding="utf-8"))
    return {(value.paper_key, value.field): value for value in stored.values()}


def _judgment(
    judged: dict[tuple[str, str], JudgedValue],
    run_dir: Path,
    paper_key: str,
    field_name: str,
    name: str,
) -> JudgedValue:
    if (paper_key, field_name) not in judged:
        raise ValueError(
            f"run {run_dir.name} has no {name} judgment for {paper_key} {field_name}; "
            "run make eval-judge on it again"
        )
    return judged[(paper_key, field_name)]


def _is_good(judged: JudgedValue, name: str, *, complete_only: bool = False) -> bool:
    if judged.verdict is None:
        raise ValueError(f"a {name} judgment without a verdict cannot be counted")
    if name == "faithfulness":
        return (
            judged.verdict["verdict"] == "supported" and "quote_not_in_context" not in judged.flags
        )
    if complete_only:
        return judged.verdict["correct"] == "yes"
    return judged.verdict["correct"] in {"yes", "partial"}


def _gates(
    base_dir: Path,
    cand_dir: Path,
    gold_dir: Path,
    base_provenance: RunProvenance,
    cand_provenance: RunProvenance,
    base_scores: dict,
    cand_scores: dict,
    reference: Reference,
) -> dict[str, GateResult]:
    if cand_provenance.status == "search_only":
        not_measured = GateResult(True, SEARCH_ONLY_RUN, report_only=True)
        return {
            "include gate": not_measured,
            "failed-calls gate": not_measured,
            "latency gate": not_measured,
        }
    base_failed = _failed_calls(base_scores)
    cand_failed = _failed_calls(cand_scores)
    return {
        "include gate": _include_gate(base_dir, cand_dir, gold_dir),
        "failed-calls gate": GateResult(
            cand_failed <= base_failed, f"candidate {cand_failed}, reference {base_failed}"
        ),
        "latency gate": _latency_gate(
            base_provenance,
            cand_provenance,
            base_scores,
            cand_scores,
            reference.latency_budget_s,
        ),
    }


def _include_gate(base_dir: Path, cand_dir: Path, gold_dir: Path) -> GateResult:
    """Amendment j: no gold include newly excluded or failed, and at most 3 left `uncertain`."""
    base = load_screening_run(base_dir / "screening_1.json")
    cand = load_screening_run(cand_dir / "screening_1.json")
    includes = [
        record.paper_key
        for record in load_screening_gold(gold_dir)
        if record.in_screening_set and record.decision == "include"
    ]
    outcomes = {key: model_decision(cand, key, "screening_1.json") for key in includes}
    missed = sum(
        model_decision(base, key, "screening_1.json") not in MISSED and outcomes[key] in MISSED
        for key in includes
    )
    uncertain = sum(outcome == "uncertain" for outcome in outcomes.values())
    return GateResult(
        missed == 0 and uncertain <= MAX_UNCERTAIN_INCLUDES,
        f"{missed} gold includes newly excluded or failed (0 allowed); "
        f"{uncertain} gold includes uncertain (<= {MAX_UNCERTAIN_INCLUDES} allowed)",
    )


def _report_only_guards(
    target: str | None, fix: bool, base: RunProvenance, cand: RunProvenance
) -> tuple[str, ...]:
    """`correctness` is report-only for a pure search or screening change (amendment k)."""
    if fix or target not in PURE_SELECTION_TARGETS or _extraction_changed(base, cand):
        return ()
    return ("correctness",)


def _extraction_changed(base: RunProvenance, cand: RunProvenance) -> bool:
    """Whether anything that shapes extraction differs between the two runs' provenance."""

    def shaping(provenance: RunProvenance) -> tuple:
        versions = {
            role: version
            for role, version in provenance.prompt_versions.items()
            if role.startswith(EXTRACTION_PROVENANCE_PREFIX)
        }
        return (
            provenance.models.get("extraction"),
            versions,
            provenance.chunker_version,
            provenance.embedding_model,
            provenance.context_settings,
        )

    return shaping(base) != shaping(cand)


def _failed_calls(scores: dict) -> int:
    return scores["failures"]["screening_1"] + scores["failures"]["extraction"]


def _latency_gate(
    base_provenance: RunProvenance,
    cand_provenance: RunProvenance,
    base_scores: dict,
    cand_scores: dict,
    budget_s: float | None,
) -> GateResult:
    # Amendment e: when screening is unchanged, reuse the reference's screening time.
    screening_unchanged = base_provenance.models.get("screening") == cand_provenance.models.get(
        "screening"
    ) and base_provenance.prompt_versions.get("screening") == cand_provenance.prompt_versions.get(
        "screening"
    )
    if screening_unchanged:
        estimate_s = (
            cand_scores["latency_budget_s"]
            - BUDGET_SCREENING_PAPERS * cand_scores["timings"]["screening_per_paper_s"]
            + BUDGET_SCREENING_PAPERS * base_scores["timings"]["screening_per_paper_s"]
        )
        suffix = " (ref screening time)"
    else:
        estimate_s = cand_scores["latency_budget_s"]
        suffix = ""
    if budget_s is None:
        return GateResult(
            True, f"no budget; candidate estimate {estimate_s:.0f} s{suffix}", report_only=True
        )
    return GateResult(
        True, f"candidate {estimate_s:.0f} s, budget {budget_s:.0f} s{suffix}", report_only=True
    )


def _keep_bar(target: str, keep_threshold: int, repeat_diff: int) -> int:
    """The required net wins on `target` for a keep verdict (amendments c and h)."""
    if target in {"correctness", "complete"}:
        return keep_threshold
    if target == "faithfulness":
        return NET_THRESHOLD + repeat_diff
    return NET_THRESHOLD


def _verdict(
    metrics: dict[str, MetricResult],
    gates: dict[str, GateResult],
    target: str | None,
    *,
    fix: bool,
    keep_threshold: int,
    repeat_diff: int,
    report_only: tuple[str, ...] = (),
) -> Verdict:
    guards = [name for name in GUARD_METRICS if (fix or name != target) and name not in report_only]
    active_gates = [gate for gate in gates.values() if not gate.report_only]
    if not all(gate.passed for gate in active_gates) or any(metrics[g].worse for g in guards):
        return "reject"
    if fix:
        return "accept fix"
    assert target is not None
    result = metrics[target]
    # `search_precision` is unpaired (top-10 slots, not papers): there are no winning papers.
    enough_papers = target == "search_precision" or len(result.win_papers) >= MIN_WIN_PAPERS
    if result.net >= _keep_bar(target, keep_threshold, repeat_diff) and enough_papers:
        return "keep"
    return "no change"


def _warnings(
    base: RunProvenance, cand: RunProvenance, metrics: dict[str, MetricResult]
) -> list[str]:
    warnings = []
    differences = _identity_differences(base, cand)
    if differences:
        warnings.append("runs differ in " + "; ".join(differences))
    warnings += [
        f"{name}: {result.note}"
        for name, result in metrics.items()
        if result.measured and result.note
    ]
    return warnings


def _identity_differences(base: RunProvenance, cand: RunProvenance) -> list[str]:
    differences = []
    for role in sorted(set(base.models) | set(cand.models)):
        base_identity, cand_identity = _role_identity(base, role), _role_identity(cand, role)
        if base_identity[0] != cand_identity[0]:
            differences.append(
                f"{role} model identity {_describe(base_identity)} vs {_describe(cand_identity)}"
            )
    if base.ollama_version != cand.ollama_version:
        differences.append(
            f"Ollama version {base.ollama_version or 'unrecorded'} vs "
            f"{cand.ollama_version or 'unrecorded'}"
        )
    return differences


def _role_identity(provenance: RunProvenance, role: str) -> tuple[str, bool]:
    """A role model's identity and whether it was computed now (assumed) or recorded by the run."""
    tag = provenance.models.get(role)
    if tag is None:
        return "none", False
    recorded = (provenance.model_identities or {}).get(tag)
    if recorded is not None:
        return recorded, False
    try:
        return identity(tag, provenance.ollama_digests), True
    except KeyError:
        return "unrecorded", False


def _describe(role_identity: tuple[str, bool]) -> str:
    value, assumed = role_identity
    return f"{value} (assumed)" if assumed else value


def _gate_status(gate: GateResult) -> str:
    if gate.report_only:
        return "report only"
    return "pass" if gate.passed else "FAIL"


def _metric_row(
    name: str, result: MetricResult, target: str | None, report_only: tuple[str, ...] = ()
) -> str:
    label = f"`{name}`" + (" (target)" if name == target else "")
    if (name in REPORT_ONLY_METRICS or name in report_only) and name != target:
        label += " (report only)"
    if not result.measured:
        return f"| {label} | not measured | | | {result.note} |"
    worse = "yes" if result.worse else "no"
    return f"| {label} | {result.wins} | {result.losses} | {result.net:+d} | {worse} |"


if __name__ == "__main__":
    raise SystemExit(main())
