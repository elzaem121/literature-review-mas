"""Offline evidence enforcement (`docs/designs/phase2b.md` C6, CX7).

`python -m eval.harness.enforce <run_id>` builds a derived run `<run_id>-enforced` from `<run_id>`'s
saved outputs: every `found` field with `evidence is None` becomes `not_found` (leaving `raw`
untouched), `provenance.context_settings["evidence_enforcement"]` is set to `True`, and the
selected judge's stored judgments are filtered to the surviving `found` fields with verdicts
unchanged. Never calls a model.
"""

import argparse
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from eval.harness.data_dir import data_dir, outputs_dir
from eval.harness.judge import (
    CORRECTNESS_FILE,
    FAITHFULNESS_FILE,
    JUDGE_FILE,
    JUDGMENTS_DIR,
    load_judgments,
    save_judgments,
)
from eval.harness.records import (
    ExtractionOutput,
    FaithfulnessVerdict,
    FieldRecord,
    Judgment,
    RunProvenance,
)

COPIED_FILES = (
    "screening_1.json",
    "screening_2.json",
    "retrieval.json",
    "context.json",
    "timings.json",
)
EXTRACTION_TYPE = TypeAdapter(dict[str, ExtractionOutput])
MIN_NET_BASE = 2
MIN_UNFAITHFUL_PAPERS = 2


@dataclass(frozen=True)
class PaperDropSummary:
    """Dropped fields for one paper, split by the reference judge's faithfulness verdict."""

    paper_key: str
    dropped_unfaithful: tuple[str, ...]
    dropped_faithful: tuple[str, ...]
    dropped_unjudged: tuple[str, ...]


@dataclass(frozen=True)
class EnforceSummary:
    """Outcome of building `<run>-enforced` and counting dropped faithful/unfaithful fields."""

    source_run: str
    enforced_run: str
    enforced_dir: Path
    judge_id: str
    repeat_diff: int
    papers: tuple[PaperDropSummary, ...]

    @property
    def dropped_unfaithful(self) -> int:
        """Total dropped fields the reference judge rated unfaithful."""
        return sum(len(paper.dropped_unfaithful) for paper in self.papers)

    @property
    def dropped_faithful(self) -> int:
        """Total dropped fields the reference judge rated faithful."""
        return sum(len(paper.dropped_faithful) for paper in self.papers)

    @property
    def unfaithful_papers(self) -> int:
        """Number of distinct papers with at least one dropped unfaithful field."""
        return sum(1 for paper in self.papers if paper.dropped_unfaithful)

    @property
    def c6_bar(self) -> int:
        """Minimum `dropped_unfaithful - dropped_faithful` required by C6 (2 + repeat_diff)."""
        return MIN_NET_BASE + self.repeat_diff

    @property
    def passes_c6_count_rule(self) -> bool:
        """Whether dropped-unfaithful minus dropped-faithful meets C6 across >= 2 papers."""
        return (
            self.dropped_unfaithful - self.dropped_faithful >= self.c6_bar
            and self.unfaithful_papers >= MIN_UNFAITHFUL_PAPERS
        )


def _is_faithful(judgment: Judgment) -> bool:
    verdict = judgment.verdict
    return (
        isinstance(verdict, FaithfulnessVerdict)
        and verdict.verdict == "supported"
        and not judgment.flags
    )


def _judge_meta(judge_file: Path, judge_id: str | None) -> tuple[str, int]:
    """Read `(judge_id, repeat_diff)` from `eval/judge.json` (or override `judge_id`)."""
    if not judge_file.is_file():
        if judge_id is None:
            raise ValueError(f"{judge_file} does not exist; pass --judge or calibrate a judge")
        return judge_id, 0
    raw = json.loads(judge_file.read_text(encoding="utf-8"))
    resolved_id = judge_id or raw["judge_id"]
    repeat_diff = int(raw.get("calibration", {}).get("repeat_diff") or 0)
    return resolved_id, repeat_diff


def _enforced_field(record: FieldRecord) -> FieldRecord:
    """Turn a `found` record without verified evidence into `not_found`."""
    if record.status == "found" and record.evidence is None:
        return FieldRecord(
            paper_key=record.paper_key,
            field=record.field,
            status="not_found",
            value="",
            block_id=None,
            quote=None,
            evidence=None,
        )
    return record


def enforce_run(
    run_dir: Path,
    *,
    judge_file: Path = JUDGE_FILE,
    judge_id: str | None = None,
) -> EnforceSummary:
    """Write `<run_dir>-enforced` and return per-paper dropped unfaithful/faithful counts."""
    resolved_judge, repeat_diff = _judge_meta(judge_file, judge_id)
    enforced_name = f"{run_dir.name}-enforced"
    enforced_dir = run_dir.parent / enforced_name

    provenance = RunProvenance.model_validate_json(
        (run_dir / "provenance.json").read_text(encoding="utf-8")
    )
    settings_dict: dict[str, Any] = dict(provenance.context_settings or {})
    settings_dict["evidence_enforcement"] = True
    enforced_prov = provenance.model_copy(update={"context_settings": settings_dict})

    extraction = EXTRACTION_TYPE.validate_json(
        (run_dir / "extraction.json").read_text(encoding="utf-8")
    )
    faith_src = run_dir / JUDGMENTS_DIR / resolved_judge / FAITHFULNESS_FILE
    corr_src = run_dir / JUDGMENTS_DIR / resolved_judge / CORRECTNESS_FILE
    faith_judgments = load_judgments(faith_src)
    corr_judgments = load_judgments(corr_src)
    faith_by_key = {(j.paper_key, j.field): j for j in faith_judgments.values()}

    enforced_extraction: dict[str, ExtractionOutput] = {}
    surviving: set[tuple[str, str]] = set()
    paper_summaries: list[PaperDropSummary] = []

    for paper_key, output in extraction.items():
        dropped_unfaithful: list[str] = []
        dropped_faithful: list[str] = []
        dropped_unjudged: list[str] = []
        new_fields: list[FieldRecord] = []
        for record in output.fields:
            updated = _enforced_field(record)
            new_fields.append(updated)
            if updated.status == "found":
                surviving.add((paper_key, updated.field))
            elif record.status == "found":
                judgment = faith_by_key.get((paper_key, record.field))
                if judgment is None or judgment.verdict is None:
                    dropped_unjudged.append(record.field)
                elif _is_faithful(judgment):
                    dropped_faithful.append(record.field)
                else:
                    dropped_unfaithful.append(record.field)
        enforced_extraction[paper_key] = output.model_copy(update={"fields": new_fields})
        paper_summaries.append(
            PaperDropSummary(
                paper_key=paper_key,
                dropped_unfaithful=tuple(dropped_unfaithful),
                dropped_faithful=tuple(dropped_faithful),
                dropped_unjudged=tuple(dropped_unjudged),
            )
        )

    if enforced_dir.exists():
        shutil.rmtree(enforced_dir)
    enforced_dir.mkdir(parents=True)
    for name in COPIED_FILES:
        src_path = run_dir / name
        if src_path.is_file():
            shutil.copy2(src_path, enforced_dir / name)

    (enforced_dir / "provenance.json").write_bytes(
        enforced_prov.model_dump_json(indent=2).encode("utf-8") + b"\n"
    )
    (enforced_dir / "extraction.json").write_bytes(
        EXTRACTION_TYPE.dump_json(enforced_extraction, indent=2) + b"\n"
    )

    judgments_dst = enforced_dir / JUDGMENTS_DIR / resolved_judge
    if faith_judgments:
        save_judgments(
            judgments_dst / FAITHFULNESS_FILE,
            {k: j for k, j in faith_judgments.items() if (j.paper_key, j.field) in surviving},
        )
    if corr_judgments:
        save_judgments(
            judgments_dst / CORRECTNESS_FILE,
            {k: j for k, j in corr_judgments.items() if (j.paper_key, j.field) in surviving},
        )

    return EnforceSummary(
        source_run=run_dir.name,
        enforced_run=enforced_name,
        enforced_dir=enforced_dir,
        judge_id=resolved_judge,
        repeat_diff=repeat_diff,
        papers=tuple(paper_summaries),
    )


def render_summary(summary: EnforceSummary) -> str:
    """Format the per-paper dropped counts and C6 rule check for the terminal."""
    lines = [
        f"Derived run: {summary.enforced_run} "
        f"(judge: {summary.judge_id}, repeat_diff={summary.repeat_diff})",
        "",
        "| Paper | Dropped unfaithful | Dropped faithful | Dropped unjudged |",
        "| --- | --- | --- | --- |",
    ]
    for paper in summary.papers:
        unfaith = ", ".join(paper.dropped_unfaithful) or "-"
        faith = ", ".join(paper.dropped_faithful) or "-"
        unjudged = ", ".join(paper.dropped_unjudged) or "-"
        lines.append(
            f"| {paper.paper_key} | {len(paper.dropped_unfaithful)} ({unfaith}) "
            f"| {len(paper.dropped_faithful)} ({faith}) "
            f"| {len(paper.dropped_unjudged)} ({unjudged}) |"
        )
    net = summary.dropped_unfaithful - summary.dropped_faithful
    verdict = "PASS" if summary.passes_c6_count_rule else "FAIL"
    lines += [
        "",
        f"Totals: dropped_unfaithful={summary.dropped_unfaithful} "
        f"(papers={summary.unfaithful_papers}), "
        f"dropped_faithful={summary.dropped_faithful}, net={net:+d}, "
        f"C6 bar=+{summary.c6_bar} across >={MIN_UNFAITHFUL_PAPERS} papers -> {verdict}",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Command line entry point."""
    parser = argparse.ArgumentParser(
        description="Build an offline evidence-enforced derived run (C6 / CX7)."
    )
    parser.add_argument("run_id", help="Reference run id under EVAL_DATA_DIR/outputs/")
    parser.add_argument(
        "--judge", default=None, help="Judge id override (defaults to eval/judge.json)"
    )
    args = parser.parse_args(argv)
    try:
        summary = enforce_run(outputs_dir(data_dir(), args.run_id), judge_id=args.judge)
    except (ValueError, RuntimeError, OSError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print(render_summary(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
