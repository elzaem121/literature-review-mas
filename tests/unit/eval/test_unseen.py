"""Unit tests for unseen-paper scoring and judging (`PAPERS=unseen`, C7)."""

import json
from pathlib import Path

from eval.harness.judge import FAITHFULNESS_FILE, JUDGMENTS_DIR, save_judgments
from eval.harness.judge_prompts import FaithfulnessVerdict
from eval.harness.records import (
    ContextBlock,
    EvidenceRecord,
    ExtractionOutput,
    FieldRecord,
    Judgment,
    PaperContext,
    RunProvenance,
    Timings,
)
from eval.harness.scoring import score


def _write_unseen_run(tmp_path: Path) -> tuple[Path, Path]:
    run_dir = tmp_path / "outputs" / "unseen-run"
    run_dir.mkdir(parents=True)
    prov = RunProvenance(
        status="unseen",
        adapter="phase1",
        git_commit="abc1234",
        started_at="2026-12-04T16:00:00Z",
        models={"extraction": "qwen3.6:35b-a3b-ctx32k"},
        ollama_digests={"qwen3.6:35b-a3b-ctx32k": "deadbeef"},
        prompt_versions={"extraction": "v2", "extraction_full": "v2-full"},
        context_length=32768,
        embedding_model="sentence-transformers/all-MiniLM-L6-v2",
        chunker_version="v2",
        retrieval_top_k=5,
        concurrency=1,
        gold_version="v0",
        snapshot_retrieved_at={},
    )
    (run_dir / "provenance.json").write_text(prov.model_dump_json(indent=2), encoding="utf-8")

    extraction = {
        "U1": ExtractionOutput(
            fields=[
                FieldRecord(
                    paper_key="U1",
                    field="method",
                    status="found",
                    value="survey",
                    block_id="B1",
                    quote="survey",
                    evidence=EvidenceRecord(block_id="B1", quote="survey", page=1, ordinal=0),
                ),
                FieldRecord(
                    paper_key="U1",
                    field="dataset",
                    status="not_found",
                    value="",
                ),
            ]
        )
    }
    (run_dir / "extraction.json").write_text(
        json.dumps({k: v.model_dump(mode="json") for k, v in extraction.items()}, indent=2),
        encoding="utf-8",
    )
    context = {
        "U1": PaperContext(
            mode="full",
            prompt_version="v2-full",
            blocks=[
                ContextBlock(
                    block_id="B1", section="full", page=1, ordinal=0, text="survey of students"
                )
            ],
            prompt_chars=50,
            prompt_tokens=15,
            tier="no_refs",
        )
    }
    (run_dir / "context.json").write_text(
        json.dumps({k: v.model_dump(mode="json") for k, v in context.items()}, indent=2),
        encoding="utf-8",
    )
    timings = Timings(retrieval_s={"U1": 0.4}, extraction_s={"U1": 12.5})
    (run_dir / "timings.json").write_text(timings.model_dump_json(indent=2), encoding="utf-8")

    judge_dir = run_dir / JUDGMENTS_DIR / "test-judge"
    save_judgments(
        judge_dir / FAITHFULNESS_FILE,
        {
            "k1": Judgment(
                key="k1",
                paper_key="U1",
                field="method",
                value="survey",
                verdict=FaithfulnessVerdict(
                    verdict="supported", support_quote="survey", reason="ok"
                ),
            )
        },
    )
    judge_file = tmp_path / "judge.json"
    judge_file.write_text(json.dumps({"judge_id": "test-judge"}), encoding="utf-8")
    return run_dir, judge_file


def test_score_unseen_needs_no_screening_and_reports_tier_and_faithfulness(tmp_path: Path) -> None:
    run_dir, judge_file = _write_unseen_run(tmp_path)

    results = score(run_dir, judge_file=judge_file)

    assert results["status"] == "unseen"
    assert "screening" not in results
    assert results["extraction"]["found"]["pooled"] == {"k": 1, "n": 5, "rate": 0.2}
    assert results["extraction"]["evidence"]["pooled"] == {"k": 1, "n": 1, "rate": 1.0}
    assert results["context"]["tiers"] == {"U1": "no_refs"}
    assert results["context"]["prompt_tokens"] == {"U1": 15}
    assert results["timings"]["extraction_per_paper_s"] == 12.5
    assert results["faithfulness"]["pooled"] == {"k": 1, "n": 1, "rate": 1.0}
    assert "correctness" not in results
