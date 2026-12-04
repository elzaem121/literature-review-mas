"""Unit tests for Claude Sonnet faithfulness confirmation (`eval/harness/confirm.py`, C7 / CG7)."""

import json
import shutil
from pathlib import Path
from typing import Any

from eval.harness.confirm import SONNET_MODEL, confirm_run, render_confirmation
from eval.harness.judge import FAITHFULNESS_FILE, JUDGMENTS_DIR, load_judgments, save_judgments
from eval.harness.judge_prompts import FaithfulnessVerdict
from eval.harness.records import (
    ContextBlock,
    ExtractionOutput,
    FieldRecord,
    Judgment,
    PaperContext,
)

FIXTURE_RUN = Path("tests/fixtures/eval/runs/complete")


def _setup_run(tmp_path: Path) -> tuple[Path, Path]:
    run_dir = tmp_path / "outputs" / "sample-run"
    shutil.copytree(FIXTURE_RUN, run_dir)

    context = {
        "P1": PaperContext(
            mode="full",
            prompt_version="v2-full",
            blocks=[
                ContextBlock(
                    block_id="B1",
                    section="full",
                    rank=None,
                    page=1,
                    ordinal=0,
                    text="We ran a randomized survey of 200 students on social media.",
                )
            ],
            prompt_chars=100,
            prompt_tokens=25,
            tier="no_refs",
        )
    }
    (run_dir / "context.json").write_text(
        json.dumps({k: v.model_dump(mode="json") for k, v in context.items()}, indent=2),
        encoding="utf-8",
    )

    extraction = {
        "P1": ExtractionOutput(
            fields=[
                FieldRecord(
                    paper_key="P1", field="method", status="found", value="randomized survey"
                ),
                FieldRecord(paper_key="P1", field="dataset", status="found", value="200 students"),
                FieldRecord(paper_key="P1", field="task", status="found", value="social media"),
                FieldRecord(
                    paper_key="P1",
                    field="main_findings",
                    status="found",
                    value="hallucinated claim",
                ),
                FieldRecord(
                    paper_key="P1", field="limitations", status="found", value="omitted by sonnet"
                ),
            ]
        )
    }
    (run_dir / "extraction.json").write_text(
        json.dumps({k: v.model_dump(mode="json") for k, v in extraction.items()}, indent=2),
        encoding="utf-8",
    )

    judge_dir = run_dir / JUDGMENTS_DIR / "selected-judge"
    save_judgments(
        judge_dir / FAITHFULNESS_FILE,
        {
            "k1": Judgment(
                key="k1",
                paper_key="P1",
                field="method",
                value="randomized survey",
                verdict=FaithfulnessVerdict(
                    verdict="supported", support_quote="randomized survey", reason="ok"
                ),
            ),
            "k2": Judgment(
                key="k2",
                paper_key="P1",
                field="dataset",
                value="200 students",
                verdict=FaithfulnessVerdict(
                    verdict="supported", support_quote="200 students", reason="ok"
                ),
            ),
            "k3": Judgment(
                key="k3",
                paper_key="P1",
                field="task",
                value="social media",
                verdict=FaithfulnessVerdict(
                    verdict="supported", support_quote="social media", reason="ok"
                ),
            ),
            "k4": Judgment(
                key="k4",
                paper_key="P1",
                field="main_findings",
                value="hallucinated claim",
                verdict=FaithfulnessVerdict(verdict="unsupported", support_quote="", reason="bad"),
            ),
            "k5": Judgment(
                key="k5",
                paper_key="P1",
                field="limitations",
                value="omitted by sonnet",
                verdict=FaithfulnessVerdict(verdict="unsupported", support_quote="", reason="bad"),
            ),
        },
    )

    judge_file = tmp_path / "judge.json"
    judge_file.write_text(json.dumps({"judge_id": "selected-judge"}), encoding="utf-8")
    return run_dir, judge_file


def test_confirm_run_caches_handles_omission_and_checks_bar(tmp_path: Path) -> None:
    run_dir, judge_file = _setup_run(tmp_path)
    calls: list[dict[str, Any]] = []

    def stub_runner(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        return {
            "total_cost_usd": 0.0123,
            "structured_output": {
                "verdicts": [
                    {
                        "field": "method",
                        "verdict": "supported",
                        "support_quote": "randomized survey",
                        "reason": "verbatim",
                    },
                    {
                        "field": "dataset",
                        "verdict": "supported",
                        "support_quote": "200 students",
                        "reason": "verbatim",
                    },
                    {
                        "field": "task",
                        "verdict": "supported",
                        "support_quote": "social media",
                        "reason": "verbatim",
                    },
                    {
                        "field": "main_findings",
                        "verdict": "unsupported",
                        "support_quote": "",
                        "reason": "not in chunk",
                    },
                    # `limitations` intentionally omitted -> counts as disagreement
                ]
            },
        }

    summary = confirm_run(run_dir, judge_file=judge_file, runner=stub_runner)
    assert len(calls) == 1
    assert summary.n == 5
    assert summary.agree == 4
    assert summary.omitted == 1
    assert summary.both_faithful == 3
    assert summary.both_unfaithful == 1
    assert summary.confirmed is True
    assert len(summary.disagreements) == 1
    assert summary.disagreements[0].field == "limitations"
    assert summary.disagreements[0].sonnet_omitted is True

    saved = load_judgments(run_dir / JUDGMENTS_DIR / SONNET_MODEL / FAITHFULNESS_FILE)
    assert len(saved) == 5

    # Second call uses cache and makes 0 CLI calls.
    second = confirm_run(run_dir, judge_file=judge_file, runner=stub_runner)
    assert second.calls_made == 0
    assert second.agree == 4
    assert "CONFIRMED" in render_confirmation(second)
