"""Unit tests for `eval/harness/context.py` and `eval/harness/context_tools.py`."""

import json
import shutil
from pathlib import Path

import pytest

from eval.harness.context import load_context, prompt_hit, require_context
from eval.harness.context_tools import (
    compare_contexts,
    render_context_comparison,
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
    with pytest.raises(ValueError, match="run r1 has no context.json"):
        require_context(run_dir)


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
