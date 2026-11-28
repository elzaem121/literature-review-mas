"""Compares two eval runs under the Phase 2b decision rule (`docs/designs/phase2b.md` S1).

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
GUARD_METRICS = (
    "screening_include",
    "screening_exclude",
    "search_precision",
    "retrieval_recall",
    "extraction_found",
    "faithfulness",
)
REPORT_ONLY_METRICS = ("correctness",)
NOT_MEASURED_TILL_BLOCK_B = "not measured until Block B"
SKIPPED_FORMAT_FAILURE = "judge format failure"

Verdict = Literal["keep", "reject", "no change"]


class Reference(BaseModel):
    """The committed `eval/reference.json`: the last accepted run and the latency budget."""

    model_config = ConfigDict(extra="forbid")

    reference_run: str
    latency_budget_s: float | None = None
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
    """Whether one gate passed, with the numbers behind it."""

    passed: bool
    detail: str


@dataclass(frozen=True)
class Comparison:
    """The outcome of comparing a candidate run with the reference run."""

    base_run: str
    cand_run: str
    target: str
    metrics: dict[str, MetricResult]
    gates: dict[str, GateResult]
    verdict: Verdict
    warnings: list[str] = field(default_factory=list)


def load_reference(path: Path = REFERENCE_FILE) -> Reference:
    """Read `eval/reference.json`; fails clearly when it is missing or malformed."""
    if not path.is_file():
        raise ValueError(f"{path} does not exist; it names the reference run")
    return Reference.model_validate_json(path.read_text(encoding="utf-8"))


def compare(
    base_dir: Path,
    cand_dir: Path,
    gold_dir: Path,
    target: str,
    judge_id: str | None,
    *,
    reference_file: Path = REFERENCE_FILE,
    search_size: int = SEARCH_SET_SIZE,
) -> Comparison:
    """Apply S1 to a candidate run (`cand_dir`) against the reference run (`base_dir`)."""
    _check_target(target)
    base_provenance, cand_provenance = _read_provenance(base_dir), _read_provenance(cand_dir)
    _check_comparable(base_dir, base_provenance, cand_dir, cand_provenance)
    base_scores = score(base_dir, gold_dir, search_size=search_size)
    cand_scores = score(cand_dir, gold_dir, search_size=search_size)
    metrics = _metrics(base_dir, cand_dir, gold_dir, judge_id)
    if not metrics[target].measured:
        raise ValueError(f"target {target} is not measured: {metrics[target].note}")
    gates = _gates(metrics, base_scores, cand_scores, load_reference(reference_file))
    warnings = _warnings(base_provenance, cand_provenance, metrics)
    return Comparison(
        base_run=base_dir.name,
        cand_run=cand_dir.name,
        target=target,
        metrics=metrics,
        gates=gates,
        verdict=_verdict(metrics, gates, target),
        warnings=warnings,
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
        _metric_row(name, result, comparison.target) for name, result in comparison.metrics.items()
    ]
    lines += ["", "| Gate | Result | Detail |", "| --- | --- | --- |"]
    lines += [
        f"| {name} | {'pass' if gate.passed else 'FAIL'} | {gate.detail} |"
        for name, gate in comparison.gates.items()
    ]
    lines += ["", f"Verdict: **{comparison.verdict}** (target `{comparison.target}`)"]
    lines += [f"\nWarning: {warning}" for warning in comparison.warnings]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Command line entry point; prints the Markdown block."""
    parser = argparse.ArgumentParser(description="Compare a candidate eval run with the reference.")
    parser.add_argument("--cand", required=True, help="run ID of the candidate")
    parser.add_argument("--target", required=True, choices=GUARD_METRICS, help="the target metric")
    parser.add_argument("--base", help="run ID of the reference (default: eval/reference.json)")
    args = parser.parse_args(argv)
    try:
        root = data_dir()
        base_id = args.base or load_reference().reference_run
        comparison = compare(
            outputs_dir(root, base_id),
            outputs_dir(root, args.cand),
            DEFAULT_GOLD_DIR,
            args.target,
            _selected_judge_id(),
        )
    except (ValueError, RuntimeError, OSError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print(render(comparison), end="")
    return 0


def _selected_judge_id(path: Path = JUDGE_FILE) -> str | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))["judge_id"]


def _check_target(target: str) -> None:
    if target not in GUARD_METRICS:
        raise ValueError(f"target must be one of {', '.join(GUARD_METRICS)}; got {target}")
    if target == "search_precision":
        raise ValueError(f"target search_precision is {NOT_MEASURED_TILL_BLOCK_B}")


def _read_provenance(run_dir: Path) -> RunProvenance:
    path = run_dir / "provenance.json"
    if not path.is_file():
        raise ValueError(f"run {run_dir.name} has no provenance.json at {path}")
    return RunProvenance.model_validate_json(path.read_text(encoding="utf-8"))


def _check_comparable(
    base_dir: Path, base: RunProvenance, cand_dir: Path, cand: RunProvenance
) -> None:
    for run_dir, provenance in ((base_dir, base), (cand_dir, cand)):
        if provenance.status != "complete":
            raise ValueError(
                f"run {run_dir.name} is incomplete ({provenance.incomplete_reason}); "
                "re-run it instead of comparing it"
            )
    if base.gold_version != cand.gold_version:
        raise ValueError(
            f"gold_version differs: {base_dir.name} has {base.gold_version}, "
            f"{cand_dir.name} has {cand.gold_version}"
        )


def _tally(pairs: Iterable[tuple[bool, bool]]) -> MetricResult:
    """Count wins and losses over (reference good, candidate good) pairs."""
    wins = losses = 0
    for ref_good, cand_good in pairs:
        wins += cand_good and not ref_good
        losses += ref_good and not cand_good
    return MetricResult(wins=wins, losses=losses)


def _metrics(
    base_dir: Path, cand_dir: Path, gold_dir: Path, judge_id: str | None
) -> dict[str, MetricResult]:
    results = {
        "screening_include": _screening_metric(base_dir, cand_dir, gold_dir, "include"),
        "screening_exclude": _screening_metric(base_dir, cand_dir, gold_dir, "exclude"),
        "search_precision": MetricResult(measured=False, note=NOT_MEASURED_TILL_BLOCK_B),
        "retrieval_recall": _retrieval_metric(base_dir, cand_dir, gold_dir),
        "extraction_found": _extraction_metric(base_dir, cand_dir, gold_dir),
    }
    results["faithfulness"] = _judged_metric(
        base_dir, cand_dir, gold_dir, judge_id, "faithfulness", gold_only=False
    )
    results["correctness"] = _judged_metric(
        base_dir, cand_dir, gold_dir, judge_id, "correctness", gold_only=True
    )
    return results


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
    return _tally(
        (
            model_decision(base, key, "screening_1.json") == decision,
            model_decision(cand, key, "screening_1.json") == decision,
        )
        for key in papers
    )


def _retrieval_metric(base_dir: Path, cand_dir: Path, gold_dir: Path) -> MetricResult:
    adapter = TypeAdapter(dict[str, list[RetrievedChunk]])
    base = adapter.validate_json((base_dir / "retrieval.json").read_text(encoding="utf-8"))
    cand = adapter.validate_json((cand_dir / "retrieval.json").read_text(encoding="utf-8"))
    return _tally(
        (retrieval_hit(base[paper.paper_key], gold), retrieval_hit(cand[paper.paper_key], gold))
        for paper in load_extraction_gold(gold_dir)
        for gold in paper.fields
    )


def _extraction_metric(base_dir: Path, cand_dir: Path, gold_dir: Path) -> MetricResult:
    base, cand = _load_extraction(base_dir), _load_extraction(cand_dir)
    return _tally(
        (field_found(base[paper.paper_key], gold), field_found(cand[paper.paper_key], gold))
        for paper in load_extraction_gold(gold_dir)
        for gold in paper.fields
    )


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
    pairs: list[tuple[bool, bool]] = []
    skipped = 0
    for paper_key in sorted(gold_fields):
        both_found = _found_fields(base[paper_key]) & _found_fields(cand[paper_key])
        for field_name in sorted(both_found & gold_fields[paper_key] if gold_only else both_found):
            ref = _judgment(base_judged, base_dir, paper_key, field_name, name)
            new = _judgment(cand_judged, cand_dir, paper_key, field_name, name)
            if ref.verdict is None or new.verdict is None:
                skipped += 1
                continue
            pairs.append((_is_good(ref, name), _is_good(new, name)))
    note = f"{skipped} values skipped ({SKIPPED_FORMAT_FAILURE})" if skipped else ""
    return replace(_tally(pairs), note=note)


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


def _is_good(judged: JudgedValue, name: str) -> bool:
    if judged.verdict is None:
        raise ValueError(f"a {name} judgment without a verdict cannot be counted")
    if name == "faithfulness":
        return (
            judged.verdict["verdict"] == "supported" and "quote_not_in_context" not in judged.flags
        )
    return judged.verdict["correct"] == "yes"


def _gates(
    metrics: dict[str, MetricResult],
    base_scores: dict,
    cand_scores: dict,
    reference: Reference,
) -> dict[str, GateResult]:
    missed = metrics["screening_include"].losses
    base_failed = _failed_calls(base_scores)
    cand_failed = _failed_calls(cand_scores)
    return {
        "include gate": GateResult(missed == 0, f"{missed} gold includes newly missed (0 allowed)"),
        "failed-calls gate": GateResult(
            cand_failed <= base_failed, f"candidate {cand_failed}, reference {base_failed}"
        ),
        "latency gate": _latency_gate(cand_scores["latency_budget_s"], reference.latency_budget_s),
    }


def _failed_calls(scores: dict) -> int:
    return scores["failures"]["screening_1"] + scores["failures"]["extraction"]


def _latency_gate(estimate_s: float, budget_s: float | None) -> GateResult:
    if budget_s is None:
        return GateResult(True, f"no budget; candidate estimate {estimate_s:.0f} s")
    return GateResult(
        estimate_s <= budget_s, f"candidate {estimate_s:.0f} s, budget {budget_s:.0f} s"
    )


def _verdict(
    metrics: dict[str, MetricResult], gates: dict[str, GateResult], target: str
) -> Verdict:
    guards = [name for name in GUARD_METRICS if name != target]
    if not all(gate.passed for gate in gates.values()) or any(metrics[g].worse for g in guards):
        return "reject"
    if metrics[target].net >= NET_THRESHOLD:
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


def _metric_row(name: str, result: MetricResult, target: str) -> str:
    label = f"`{name}`" + (" (target)" if name == target else "")
    if name in REPORT_ONLY_METRICS:
        label += " (report only)"
    if not result.measured:
        return f"| {label} | not measured | | | {result.note} |"
    worse = "yes" if result.worse else "no"
    return f"| {label} | {result.wins} | {result.losses} | {result.net:+d} | {worse} |"


if __name__ == "__main__":
    raise SystemExit(main())
