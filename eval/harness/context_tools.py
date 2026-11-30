"""Context tools (Block C, C1): backfill `context.json` for older runs, and compare contexts.

`python -m eval.harness.context_tools backfill <run_id> [<run_id> ...]`
`python -m eval.harness.context_tools compare <run_id> [--base <run_id>]`
"""

import argparse
from dataclasses import dataclass
from pathlib import Path

from pydantic import TypeAdapter

from eval.harness.adapters.phase1 import Phase1Adapter
from eval.harness.compare import REFERENCE_FILE, load_reference
from eval.harness.context import CONTEXT_FILE, CONTEXT_TYPE, prompt_hit, require_context
from eval.harness.data_dir import data_dir, outputs_dir
from eval.harness.gold import (
    DEFAULT_GOLD_DIR,
    load_extraction_gold,
    load_pool,
)
from eval.harness.records import (
    SCORED_FIELDS,
    ContextBlock,
    PaperContext,
    RetrievedChunk,
    RunProvenance,
)
from eval.harness.run import paper_info
from eval.harness.tokens import DEFAULT_TOKENIZER, tokenizer_prompt_tokens
from eval.harness.topics import TOPICS_DIR, load_topic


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


def v1_blocks_from_retrieval(
    chunks: list[RetrievedChunk], top_k: int | None = None
) -> list[ContextBlock]:
    """Arrange a paper's `retrieval.json` chunks into v1 `ContextBlock` order."""
    field_order = {name: position for position, name in enumerate(SCORED_FIELDS)}
    kept = [chunk for chunk in chunks if top_k is None or chunk.rank <= top_k]
    ordered = sorted(kept, key=lambda chunk: (field_order[chunk.field], chunk.rank))
    return [
        ContextBlock(
            block_id=f"B{number}",
            section=chunk.field,
            rank=chunk.rank,
            page=chunk.page,
            ordinal=chunk.ordinal,
            text=chunk.text,
        )
        for number, chunk in enumerate(ordered, start=1)
    ]


def backfill_run(
    run_dir: Path,
    *,
    gold_dir: Path = DEFAULT_GOLD_DIR,
    topics_dir: Path = TOPICS_DIR,
    tokenizer_id: str = DEFAULT_TOKENIZER,
) -> dict[str, PaperContext]:
    """Write `context.json` for a v1 run by applying the v1 layout to its `retrieval.json`."""
    provenance = RunProvenance.model_validate_json(
        (run_dir / "provenance.json").read_text(encoding="utf-8")
    )
    retrieval = TypeAdapter(dict[str, list[RetrievedChunk]]).validate_json(
        (run_dir / "retrieval.json").read_text(encoding="utf-8")
    )
    gold_by_key = {paper.paper_key: paper for paper in load_extraction_gold(gold_dir)}
    topic_ids = sorted({paper.topic_id for paper in gold_by_key.values()})
    topics = {topic_id: load_topic(topic_id, topics_dir) for topic_id in topic_ids}
    pools = {
        paper.paper_key: paper for topic_id in topic_ids for paper in load_pool(gold_dir, topic_id)
    }
    adapter = Phase1Adapter()
    prompt_version = provenance.prompt_versions["extraction"]
    contexts: dict[str, PaperContext] = {}
    for paper_key, chunks in retrieval.items():
        blocks = v1_blocks_from_retrieval(chunks, top_k=provenance.retrieval_top_k)
        gold = gold_by_key[paper_key]
        messages = adapter.messages(
            paper_info(pools[paper_key]), blocks, topics[gold.topic_id], mode="fields"
        )
        contexts[paper_key] = PaperContext(
            mode="fields",
            prompt_version=prompt_version,
            blocks=blocks,
            prompt_chars=sum(len(message["content"]) for message in messages),
            prompt_tokens=tokenizer_prompt_tokens(messages, tokenizer_id),
        )
    payload = CONTEXT_TYPE.dump_json(contexts, indent=2)
    (run_dir / CONTEXT_FILE).write_bytes(payload + b"\n")
    return contexts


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
    """Command line entry point for `backfill` and `compare`."""
    parser = argparse.ArgumentParser(description="Backfill or compare `context.json` files.")
    sub = parser.add_subparsers(dest="command", required=True)

    backfill_cmd = sub.add_parser("backfill", help="write context.json from retrieval.json")
    backfill_cmd.add_argument("run_ids", nargs="+")

    compare_cmd = sub.add_parser("compare", help="compare context.json against a reference")
    compare_cmd.add_argument("cand_id")
    compare_cmd.add_argument("--base", help="reference run id (default: eval/reference.json)")

    args = parser.parse_args(argv)
    try:
        root = data_dir()
        if args.command == "backfill":
            for run_id in args.run_ids:
                contexts = backfill_run(outputs_dir(root, run_id))
                print(f"backfilled {run_id}: {len(contexts)} papers")
        else:
            base_id = args.base or load_reference(REFERENCE_FILE).reference_run
            result = compare_contexts(outputs_dir(root, base_id), outputs_dir(root, args.cand_id))
            print(render_context_comparison(result), end="")
    except (ValueError, RuntimeError, OSError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
