"""Context tools (Block C, C1): offline comparison of two runs' `context.json` files.

`python -m eval.harness.context_tools compare <run_id> [--base <run_id>]`
"""

import argparse
from dataclasses import dataclass
from pathlib import Path

from eval.harness.compare import REFERENCE_FILE, load_reference
from eval.harness.context import prompt_hit, require_context
from eval.harness.data_dir import data_dir, outputs_dir
from eval.harness.gold import DEFAULT_GOLD_DIR, load_extraction_gold


@dataclass(frozen=True)
class ContextComparison:
    """Offline comparison of two runs' `context.json` files."""

    base_run: str
    cand_run: str
    base_hits: int
    cand_hits: int
    total: int
    wins: int
    losses: int
    win_papers: tuple[str, ...]
    equal_blocks: int
    paper_count: int
    base_tokens: dict[str, int]
    cand_tokens: dict[str, int]


def compare_contexts(
    base_dir: Path, cand_dir: Path, *, gold_dir: Path = DEFAULT_GOLD_DIR
) -> ContextComparison:
    """Compare `prompt_recall`, block equality and prompt tokens between two runs."""
    base = require_context(base_dir)
    cand = require_context(cand_dir)
    gold = load_extraction_gold(gold_dir)
    base_hits = cand_hits = total = wins = losses = 0
    win_papers: set[str] = set()
    for paper in gold:
        base_blocks = base[paper.paper_key].blocks
        cand_blocks = cand[paper.paper_key].blocks
        for field in paper.fields:
            total += 1
            in_base = prompt_hit(base_blocks, field.quote)
            in_cand = prompt_hit(cand_blocks, field.quote)
            base_hits += in_base
            cand_hits += in_cand
            if in_cand and not in_base:
                wins += 1
                win_papers.add(paper.paper_key)
            elif in_base and not in_cand:
                losses += 1
    keys = [paper.paper_key for paper in gold]
    equal_blocks = sum(cand[key].blocks == base[key].blocks for key in keys)
    return ContextComparison(
        base_run=base_dir.name,
        cand_run=cand_dir.name,
        base_hits=base_hits,
        cand_hits=cand_hits,
        total=total,
        wins=wins,
        losses=losses,
        win_papers=tuple(sorted(win_papers)),
        equal_blocks=equal_blocks,
        paper_count=len(keys),
        base_tokens={key: base[key].prompt_tokens for key in keys},
        cand_tokens={key: cand[key].prompt_tokens for key in keys},
    )


def render_context_comparison(result: ContextComparison) -> str:
    """Format a context comparison for the command line."""
    net = result.wins - result.losses
    papers = ", ".join(result.win_papers) if result.win_papers else "none"
    lines = [
        f"context compare: `{result.cand_run}` against `{result.base_run}`",
        (
            f"prompt_recall: {result.base_hits}/{result.total} -> "
            f"{result.cand_hits}/{result.total} "
            f"(wins {result.wins}, losses {result.losses}, net {net:+d})"
        ),
        f"win papers: {papers}",
        f"equal blocks: {result.equal_blocks}/{result.paper_count}",
        "prompt tokens per paper:",
    ]
    for key in result.base_tokens:
        base_t = result.base_tokens[key]
        cand_t = result.cand_tokens[key]
        lines.append(f"  {key}: {base_t} -> {cand_t} ({cand_t - base_t:+d})")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Command line entry point for `compare`."""
    parser = argparse.ArgumentParser(description="Compare `context.json` files between two runs.")
    sub = parser.add_subparsers(dest="command", required=True)

    compare_cmd = sub.add_parser("compare", help="compare context.json against a reference")
    compare_cmd.add_argument("cand_id")
    compare_cmd.add_argument("--base", help="reference run id (default: eval/reference.json)")

    args = parser.parse_args(argv)
    try:
        root = data_dir()
        base_id = args.base or load_reference(REFERENCE_FILE).reference_run
        result = compare_contexts(outputs_dir(root, base_id), outputs_dir(root, args.cand_id))
        print(render_context_comparison(result), end="")
    except (ValueError, RuntimeError, OSError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
