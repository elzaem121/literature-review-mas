"""Oracle diagnostic adapter (CD1, `docs/designs/phase2b.md` Part 3, C3).

Eval-only: injects the chunk(s) holding each missing gold quote into that field's section so the
diagnostic separates extraction errors from retrieval errors at 16k. Never moves the reference.
"""

from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path
from typing import Any

from eval.harness.adapters.phase1 import EXTRACTION_ERRORS, Phase1Adapter, _block_dicts
from eval.harness.context import prompt_hit
from eval.harness.gold import DEFAULT_GOLD_DIR, ExtractionFieldGold, load_extraction_gold
from eval.harness.records import (
    SCORED_FIELDS,
    ContextBlock,
    ContextMode,
    ContextSection,
    EvidenceRecord,
    ExtractionOutput,
    FieldRecord,
    Retrieval,
)
from eval.harness.text import quote_on_page
from eval.harness.topics import Topic
from src.llm.client import get_llm
from src.llm.settings import get_settings
from src.pipeline.extraction.node import _verify_evidence
from src.pipeline.extraction.schemas import ExtractedPaperInfo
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


def _place_gold_at_rank_1(
    section_blocks: list[ContextBlock],
    section: ContextSection,
    gold_chunks: Sequence[PageChunk],
    *,
    already_present: bool,
) -> list[ContextBlock]:
    """Put `gold_chunks` at rank 1; drop rank-5 only when injecting a missing quote."""
    gold_coords = {(chunk.page, chunk.ordinal) for chunk in gold_chunks}
    if already_present:
        kept = [b for b in section_blocks if (b.page, b.ordinal) not in gold_coords]
    else:
        base = (
            section_blocks[: RETRIEVAL_TOP_K - 1]
            if len(section_blocks) >= RETRIEVAL_TOP_K
            else list(section_blocks)
        )
        kept = [b for b in base if (b.page, b.ordinal) not in gold_coords]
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
    combined = injected + kept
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

    def _update_section(
        self,
        section: ContextSection,
        section_blocks: list[ContextBlock],
        gold: ExtractionFieldGold,
        chunks: Sequence[PageChunk],
    ) -> list[ContextBlock]:
        """Inject missing gold chunk(s) at rank 5 (or append when fewer than 5 blocks)."""
        if prompt_hit(section_blocks, gold.quote):
            return section_blocks
        gold_chunks = find_gold_chunks(chunks, gold.quote, gold.page)
        if gold_chunks is None:
            return section_blocks
        return _replace_section_blocks(section_blocks, section, gold_chunks)

    def retrieve(
        self, paper_key: str, pages: list[str], *, pdf_path: Path | None = None
    ) -> Retrieval:
        """Run v1 retrieval, then place gold chunks into their field sections."""
        full = super().retrieve(paper_key, pages, pdf_path=pdf_path)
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
            if gold is not None:
                section_blocks = self._update_section(section, section_blocks, gold, chunks)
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
            tier=full.tier,
        )


class OracleRank1Adapter(OracleAdapter):
    """Eval-only diagnostic D-A: places every gold chunk at rank 1 of its field section."""

    name = "oracle-r1"

    def _update_section(
        self,
        section: ContextSection,
        section_blocks: list[ContextBlock],
        gold: ExtractionFieldGold,
        chunks: Sequence[PageChunk],
    ) -> list[ContextBlock]:
        """Put gold chunk(s) at rank 1 (promote if present, replace rank-5 if missing)."""
        gold_chunks = find_gold_chunks(chunks, gold.quote, gold.page)
        if gold_chunks is None:
            return section_blocks
        already_present = prompt_hit(section_blocks, gold.quote)
        return _place_gold_at_rank_1(
            section_blocks, section, gold_chunks, already_present=already_present
        )


THINK_MAX_TOKENS = 6144


async def extract_with_options(
    paper: dict[str, Any],
    blocks: list[ContextBlock],
    messages: list[dict[str, str]],
    **options: Any,
) -> ExtractionOutput:
    """Run one extraction LLM call with explicit kwargs and verify per-field evidence."""
    paper_key = paper["openalex_id"]
    block_dicts = _block_dicts(blocks)
    try:
        result = await get_llm("extraction").chat.completions.create(
            model=get_settings().extraction_model,
            response_model=ExtractedPaperInfo,
            messages=messages,
            temperature=0,
            **options,
        )
    except EXTRACTION_ERRORS as exc:
        return ExtractionOutput(error=f"{type(exc).__name__}: {exc}")
    raw = result.model_dump()
    evidence_by_field = _verify_evidence(result, block_dicts)
    fields = [
        FieldRecord(
            paper_key=paper_key,
            field=name,
            status=raw[name]["status"],
            value=raw[name]["value"] or "",
            block_id=raw[name]["block_id"],
            quote=raw[name]["quote"],
            evidence=(
                EvidenceRecord.model_validate(evidence_by_field[name])
                if evidence_by_field[name] is not None
                else None
            ),
        )
        for name in SCORED_FIELDS
    ]
    return ExtractionOutput(fields=fields, raw=raw)


class OracleNoThinkAdapter(OracleAdapter):
    """Eval-only diagnostic D-B: CD1 rank-5 oracle with `reasoning_effort='none'` (thinking off)."""

    name = "oracle-nothink"

    async def extract(
        self,
        paper: dict[str, Any],
        blocks: list[ContextBlock],
        topic: Topic,
        *,
        mode: ContextMode = "fields",
    ) -> ExtractionOutput:
        """Extract with thinking disabled via `reasoning_effort='none'`; same schema & evidence."""
        messages = self.messages(paper, blocks, topic, mode=mode)
        return await extract_with_options(paper, blocks, messages, reasoning_effort="none")


class OracleThinkAdapter(OracleAdapter):
    """Eval-only diagnostic D-C: CD1 rank-5 oracle with thinking ON and a moderate token cap."""

    name = "oracle-think"

    async def extract(
        self,
        paper: dict[str, Any],
        blocks: list[ContextBlock],
        topic: Topic,
        *,
        mode: ContextMode = "fields",
    ) -> ExtractionOutput:
        """Extract with thinking enabled (model default) capped at `THINK_MAX_TOKENS`."""
        messages = self.messages(paper, blocks, topic, mode=mode)
        return await extract_with_options(paper, blocks, messages, max_tokens=THINK_MAX_TOKENS)

    def provenance(self) -> dict[str, Any]:
        """Record the thinking cap in `context_settings` for provenance."""
        base = super().provenance()
        base["context_settings"] = {"thinking": True, "max_tokens": THINK_MAX_TOKENS}
        return base
