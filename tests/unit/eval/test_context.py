"""Unit tests for `eval/harness/context.py` and `eval/harness/context_tools.py`."""

import json
import shutil
from pathlib import Path

import pytest

from eval.harness import context_tools
from eval.harness.context import load_context, prompt_hit, require_context
from eval.harness.context_tools import (
    backfill_run,
    compare_contexts,
    render_context_comparison,
    v1_blocks_from_retrieval,
)
from eval.harness.records import ContextBlock

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
EVAL_FIXTURES = FIXTURES / "eval"


def _block(
    block_id: str, page: int, ordinal: int, text: str, section: str = "method"
) -> ContextBlock:
    return ContextBlock(
        block_id=block_id,
        section=section,  # type: ignore[arg-type]
        rank=1,
        page=page,
        ordinal=ordinal,
        text=text,
    )


def test_prompt_hit_finds_a_quote_across_any_section_and_joins_consecutive_ordinals():
    blocks = [
        _block("B1", page=2, ordinal=3, text="The study relies on ", section="dataset"),
        _block("B2", page=2, ordinal=4, text="self-reported accounts.", section="limitations"),
        _block("B3", page=2, ordinal=3, text="The study relies on ", section="method"),
    ]

    assert prompt_hit(blocks, "relies on self-reported accounts.")
    assert not prompt_hit(blocks, "not present anywhere")


def test_prompt_hit_does_not_join_across_pages_or_ordinal_gaps():
    across_pages = [
        _block("B1", page=1, ordinal=2, text="end of page "),
        _block("B2", page=2, ordinal=3, text="start of next"),
    ]
    across_gap = [
        _block("B1", page=1, ordinal=1, text="first "),
        _block("B2", page=1, ordinal=3, text="third"),
    ]

    assert not prompt_hit(across_pages, "end of page start of next")
    assert not prompt_hit(across_gap, "first third")


def test_load_context_returns_none_when_absent_and_require_context_fails_clearly(tmp_path: Path):
    run_dir = tmp_path / "r1"
    run_dir.mkdir()

    assert load_context(run_dir) is None
    with pytest.raises(ValueError, match="has no context.json.*backfill r1"):
        require_context(run_dir)


def test_backfill_of_the_fixture_run_matches_the_captured_v1_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    run_dir = tmp_path / "complete"
    shutil.copytree(EVAL_FIXTURES / "runs" / "complete", run_dir)
    (run_dir / "context.json").unlink()
    monkeypatch.setattr(
        context_tools,
        "tokenizer_prompt_tokens",
        lambda messages, tokenizer_id="": sum(len(m["content"]) for m in messages) // 4,
    )

    contexts = backfill_run(
        run_dir, gold_dir=EVAL_FIXTURES / "gold", topics_dir=EVAL_FIXTURES / "topics"
    )

    expected = json.loads((FIXTURES / "v1_context.json").read_text("utf-8"))
    actual = {paper_key: [b.text for b in ctx.blocks] for paper_key, ctx in contexts.items()}
    assert actual == expected
    assert contexts["WA1"].mode == "fields"
    assert contexts["WA1"].prompt_version == "v1"
    assert [b.block_id for b in contexts["WA1"].blocks] == ["B1", "B2", "B3", "B4", "B5", "B6"]
    assert contexts["WA1"].prompt_chars > 0 and contexts["WA1"].prompt_tokens > 0
    assert load_context(run_dir) == contexts


def test_v1_blocks_respects_top_k_and_renumbers_sequentially():
    from pydantic import TypeAdapter

    from eval.harness.records import RetrievedChunk

    retrieval = TypeAdapter(dict[str, list[RetrievedChunk]]).validate_json(
        (EVAL_FIXTURES / "runs" / "complete" / "retrieval.json").read_text("utf-8")
    )

    blocks = v1_blocks_from_retrieval(retrieval["WA1"], top_k=1)

    assert all(b.rank == 1 for b in blocks)
    assert [b.block_id for b in blocks] == [f"B{i}" for i in range(1, len(blocks) + 1)]


def test_compare_contexts_reports_wins_losses_win_papers_equal_blocks_and_tokens(tmp_path: Path):
    base = tmp_path / "base"
    cand = tmp_path / "cand"
    shutil.copytree(EVAL_FIXTURES / "runs" / "complete", base)
    shutil.copytree(EVAL_FIXTURES / "runs" / "complete", cand)

    same = compare_contexts(base, cand, gold_dir=EVAL_FIXTURES / "gold")
    assert (same.base_hits, same.cand_hits, same.total) == (5, 5, 7)
    assert (same.wins, same.losses, same.win_papers) == (0, 0, ())
    assert (same.equal_blocks, same.paper_count) == (2, 2)

    data = json.loads((cand / "context.json").read_text("utf-8"))
    data["WB1"]["blocks"].append(
        {
            "block_id": "B3",
            "section": "main_findings",
            "rank": 2,
            "page": 2,
            "ordinal": 1,
            "text": "The framework implies that moderation practices shape wellbeing outcomes.",
        }
    )
    data["WB1"]["prompt_tokens"] += 50
    (cand / "context.json").write_text(json.dumps(data), encoding="utf-8")

    diff = compare_contexts(base, cand, gold_dir=EVAL_FIXTURES / "gold")
    assert (diff.base_hits, diff.cand_hits, diff.wins, diff.losses) == (5, 6, 1, 0)
    assert diff.win_papers == ("WB1",)
    assert (diff.equal_blocks, diff.paper_count) == (1, 2)
    rendered = render_context_comparison(diff)
    assert "prompt_recall: 5/7 -> 6/7 (wins 1, losses 0, net +1)" in rendered
    assert "win papers: WB1" in rendered
    assert "equal blocks: 1/2" in rendered
    assert "(+50)" in rendered
