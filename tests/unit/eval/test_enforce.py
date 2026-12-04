"""Unit tests for offline evidence enforcement (`eval/harness/enforce.py`, C6 / CX7)."""

import json
import shutil
from pathlib import Path

from eval.harness.enforce import enforce_run, render_summary
from eval.harness.judge import (
    CORRECTNESS_FILE,
    FAITHFULNESS_FILE,
    JUDGMENTS_DIR,
    load_judgments,
    save_judgments,
)
from eval.harness.judge_prompts import CorrectnessVerdict, FaithfulnessVerdict
from eval.harness.records import (
    EvidenceRecord,
    ExtractionOutput,
    FieldRecord,
    Judgment,
    RunProvenance,
)

FIXTURE_RUN = Path("tests/fixtures/eval/runs/complete")


def _make_run_with_evidence(tmp_path: Path) -> tuple[Path, Path]:
    """Copy the complete fixture run, populate v2 evidence, and add judgments."""
    run_dir = tmp_path / "outputs" / "ref-run"
    shutil.copytree(FIXTURE_RUN, run_dir)

    extraction = {
        "P1": ExtractionOutput(
            fields=[
                FieldRecord(
                    paper_key="P1",
                    field="method",
                    status="found",
                    value="survey",
                    block_id="B1",
                    quote="survey",
                    evidence=EvidenceRecord(block_id="B1", quote="survey", page=1, ordinal=0),
                ),
                FieldRecord(
                    paper_key="P1",
                    field="dataset",
                    status="found",
                    value="hallucinated data",
                    block_id="B1",
                    quote="bad quote",
                    evidence=None,
                ),
                FieldRecord(
                    paper_key="P1",
                    field="task",
                    status="found",
                    value="true task without strict quote",
                    block_id="B1",
                    quote="spliced",
                    evidence=None,
                ),
            ],
            raw={"method": {"value": "survey"}, "dataset": {"value": "hallucinated data"}},
        ),
        "P2": ExtractionOutput(
            fields=[
                FieldRecord(
                    paper_key="P2",
                    field="method",
                    status="found",
                    value="unfaithful method",
                    block_id="B2",
                    quote="missing",
                    evidence=None,
                ),
            ],
            raw={"method": {"value": "unfaithful method"}},
        ),
    }
    (run_dir / "extraction.json").write_text(
        json.dumps({k: v.model_dump(mode="json") for k, v in extraction.items()}, indent=2),
        encoding="utf-8",
    )

    judge_dir = run_dir / JUDGMENTS_DIR / "test-judge"
    save_judgments(
        judge_dir / FAITHFULNESS_FILE,
        {
            "k1": Judgment(
                key="k1",
                paper_key="P1",
                field="method",
                value="survey",
                verdict=FaithfulnessVerdict(
                    verdict="supported", support_quote="survey", reason="ok"
                ),
            ),
            "k2": Judgment(
                key="k2",
                paper_key="P1",
                field="dataset",
                value="hallucinated data",
                verdict=FaithfulnessVerdict(verdict="unsupported", support_quote="", reason="nope"),
            ),
            "k3": Judgment(
                key="k3",
                paper_key="P1",
                field="task",
                value="true task without strict quote",
                verdict=FaithfulnessVerdict(verdict="supported", support_quote="task", reason="ok"),
            ),
            "k4": Judgment(
                key="k4",
                paper_key="P2",
                field="method",
                value="unfaithful method",
                verdict=FaithfulnessVerdict(
                    verdict="supported", support_quote="bad", reason="qnic"
                ),
                flags=["quote_not_in_context"],
            ),
        },
    )
    save_judgments(
        judge_dir / CORRECTNESS_FILE,
        {
            "c1": Judgment(
                key="c1",
                paper_key="P1",
                field="method",
                value="survey",
                verdict=CorrectnessVerdict(correct="yes", reason="ok"),
            ),
            "c2": Judgment(
                key="c2",
                paper_key="P1",
                field="dataset",
                value="hallucinated data",
                verdict=CorrectnessVerdict(correct="no", reason="wrong"),
            ),
        },
    )

    judge_file = tmp_path / "judge.json"
    judge_file.write_text(
        json.dumps({"judge_id": "test-judge", "calibration": {"repeat_diff": 1}}),
        encoding="utf-8",
    )
    return run_dir, judge_file


def test_enforce_run_filters_fields_judgments_and_counts(tmp_path: Path) -> None:
    run_dir, judge_file = _make_run_with_evidence(tmp_path)

    summary = enforce_run(run_dir, judge_file=judge_file)

    assert summary.enforced_run == "ref-run-enforced"
    assert summary.dropped_unfaithful == 2
    assert summary.dropped_faithful == 1
    assert summary.unfaithful_papers == 2
    assert summary.c6_bar == 3
    assert not summary.passes_c6_count_rule

    prov = RunProvenance.model_validate_json(
        (summary.enforced_dir / "provenance.json").read_text(encoding="utf-8")
    )
    assert prov.context_settings == {"evidence_enforcement": True}

    extraction = json.loads((summary.enforced_dir / "extraction.json").read_text(encoding="utf-8"))
    p1_fields = {f["field"]: f for f in extraction["P1"]["fields"]}
    assert p1_fields["method"]["status"] == "found"
    assert p1_fields["dataset"]["status"] == "not_found"
    assert p1_fields["dataset"]["value"] == ""
    assert p1_fields["task"]["status"] == "not_found"
    # Raw output is preserved untouched.
    assert extraction["P1"]["raw"]["dataset"]["value"] == "hallucinated data"

    faith = load_judgments(summary.enforced_dir / JUDGMENTS_DIR / "test-judge" / FAITHFULNESS_FILE)
    corr = load_judgments(summary.enforced_dir / JUDGMENTS_DIR / "test-judge" / CORRECTNESS_FILE)
    assert set(faith) == {"k1"}
    assert set(corr) == {"c1"}

    rendered = render_summary(summary)
    assert "ref-run-enforced" in rendered
    assert "FAIL" in rendered
