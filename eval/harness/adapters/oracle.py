"""Oracle diagnostic adapter (CD1, `docs/designs/phase2b.md` Part 3, C3).

Eval-only: injects the chunk(s) holding each missing gold quote into that field's section so the
diagnostic separates extraction errors from retrieval errors at 16k. Never moves the reference.
"""

from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path

from eval.harness.adapters.phase1 import Phase1Adapter
from eval.harness.context import prompt_hit
from eval.harness.gold import DEFAULT_GOLD_DIR, ExtractionFieldGold, load_extraction_gold
from eval.harness.records import ContextBlock, ContextSection, Retrieval
from eval.harness.text import quote_on_page
from src.pipeline.ingestion.chunking import PageChunk, chunk_pages
from src.pipeline.retrieval.context import RETRIEVAL_TOP_K
from src.pipeline.retrieval.queries import FIELD_ORDER


def find_gold_chunks(chunks: Sequence[PageChunk], quote: str, page: int) -> list[PageChunk] | None:
    """Return the one chunk or two consecutive chunks on `page` holding `quote`, or None.

    A quote that crosses a page break (or cannot be covered by one or two consecutive chunks on
    `page`) returns None and is counted as a boundary miss rather than swapped.
    """
    on_page = [chunk for chunk in chunks if chunk.page == page]
    for chunk in on_page:
        if quote_on_page(quote, chunk.text):
            return [chunk]
    for first, second in pairwise(on_page):
        if second.ordinal == first.ordinal + 1 and quote_on_page(quote, first.text + second.text):
            return [first, second]
    return None


def _replace_section_blocks(
    section_blocks: list[ContextBlock],
    section: ContextSection,
    gold_chunks: Sequence[PageChunk],
) -> list[ContextBlock]:
    """Replace rank-5 (or append when fewer than 5 blocks) with `gold_chunks` and renumber rank."""
    kept = (
        section_blocks[: RETRIEVAL_TOP_K - 1]
        if len(section_blocks) >= RETRIEVAL_TOP_K
        else list(section_blocks)
    )
    injected = [
        ContextBlock(
            block_id="",
            section=section,
            rank=None,
            page=chunk.page,
            ordinal=chunk.ordinal,
            text=chunk.text,
        )
        for chunk in gold_chunks
    ]
    combined = kept + injected
    return [block.model_copy(update={"rank": rank}) for rank, block in enumerate(combined, start=1)]


class OracleAdapter(Phase1Adapter):
    """Eval-only diagnostic adapter that puts each missing gold quote into its field section."""

    name = "oracle"

    def __init__(self, gold_dir: Path = DEFAULT_GOLD_DIR) -> None:
        """Load the extraction gold once so `retrieve` can inject missing gold chunks."""
        self._gold_by_paper: dict[str, dict[str, ExtractionFieldGold]] = {
            paper.paper_key: {field.field: field for field in paper.fields}
            for paper in load_extraction_gold(gold_dir)
        }

    def retrieve(self, paper_key: str, pages: list[str]) -> Retrieval:
        """Run v1 retrieval, then inject missing gold chunks into their field sections."""
        full = super().retrieve(paper_key, pages)
        gold_fields = self._gold_by_paper.get(paper_key)
        if not gold_fields:
            return full
        chunks = chunk_pages(pages)
        by_section: dict[ContextSection, list[ContextBlock]] = {
            field_name: []  # type: ignore[misc]
            for field_name in FIELD_ORDER
        }
        for block in full.blocks:
            by_section.setdefault(block.section, []).append(block)

        updated: list[ContextBlock] = []
        for section, section_blocks in by_section.items():
            gold = gold_fields.get(section)
            if gold is not None and not prompt_hit(section_blocks, gold.quote):
                gold_chunks = find_gold_chunks(chunks, gold.quote, gold.page)
                if gold_chunks is not None:
                    section_blocks = _replace_section_blocks(section_blocks, section, gold_chunks)
            updated.extend(section_blocks)

        renumbered = [
            block.model_copy(update={"block_id": f"B{number}"})
            for number, block in enumerate(updated, start=1)
        ]
        return Retrieval(
            blocks=renumbered,
            ranking=full.ranking,
            mode=full.mode,
            prompt_version=full.prompt_version,
        )
