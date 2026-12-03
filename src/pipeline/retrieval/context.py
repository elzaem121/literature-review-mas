"""Context builder: chooses the ordered blocks the extraction model reads for one paper."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from src.db.records import StoredChunk
from src.db.repository import Repository
from src.llm.prompts.extraction import (
    FULL_PROMPT_VERSION,
    PROMPT_VERSION,
    ContextBlock,
    ContextMode,
    ContextSection,
)
from src.llm.settings import get_settings
from src.pipeline.retrieval.embedding import embed_texts
from src.pipeline.retrieval.queries import FIELD_ORDER, FIELD_QUERIES

RETRIEVAL_TOP_K = 5
ContextTier = Literal["no_refs", "body_only", "fields"]
EXCLUDED_TIER1_ROLES: tuple[str, ...] = ("references", "acknowledgements")
EXCLUDED_TIER2_ROLES: tuple[str, ...] = ("references", "acknowledgements", "appendix")


@dataclass(frozen=True)
class BuiltContext:
    """Ordered prompt blocks, per-field ranking, mode and tier produced for one paper."""

    blocks: list[ContextBlock]
    ranking: dict[str, list[StoredChunk]]
    mode: ContextMode
    prompt_version: str
    tier: ContextTier = "fields"


def context_settings() -> dict[str, Any]:
    """The non-default active context/extraction settings recorded in run provenance."""
    settings = get_settings()
    active: dict[str, Any] = {}
    if settings.context_full_body:
        active["context_full_body"] = True
        active["full_body_max_tokens"] = settings.full_body_max_tokens
        active["full_body_chars_per_token"] = settings.full_body_chars_per_token
    if settings.retrieval_exclude_references:
        active["retrieval_exclude_references"] = True
    if settings.extraction_prompt_version != "v2":
        active["extraction_prompt_version"] = settings.extraction_prompt_version
    if settings.extraction_reasoning_effort is not None:
        active["extraction_reasoning_effort"] = settings.extraction_reasoning_effort
    if settings.extraction_thinking is not None:
        active["extraction_thinking"] = settings.extraction_thinking
    if settings.extraction_max_tokens is not None:
        active["extraction_max_tokens"] = settings.extraction_max_tokens
    return active


def select_full_body_tier(
    chunks: Sequence[StoredChunk],
    *,
    max_tokens: int,
    chars_per_token: float,
) -> tuple[ContextTier, list[StoredChunk]]:
    """Select the richest subtractive tier that fits the 32k char-based token budget."""
    tier1 = [c for c in chunks if c.section_role not in EXCLUDED_TIER1_ROLES]
    if tier1 and sum(len(c.text) for c in tier1) / chars_per_token <= max_tokens:
        return "no_refs", tier1
    tier2 = [c for c in chunks if c.section_role not in EXCLUDED_TIER2_ROLES]
    if tier2 and sum(len(c.text) for c in tier2) / chars_per_token <= max_tokens:
        return "body_only", tier2
    return "fields", []


def _dedup_by_text(chunks: list[StoredChunk]) -> list[StoredChunk]:
    """Drop a chunk whose text equals one already kept for this field, preserving order."""
    seen: set[str] = set()
    kept: list[StoredChunk] = []
    for chunk in chunks:
        if chunk.text not in seen:
            seen.add(chunk.text)
            kept.append(chunk)
    return kept


def _make_block(
    block_id: str, section: ContextSection, rank: int | None, chunk: StoredChunk
) -> ContextBlock:
    """Create a `ContextBlock` dict, carrying section metadata when present."""
    block: ContextBlock = {
        "block_id": block_id,
        "section": section,
        "rank": rank,
        "page": chunk.page,
        "ordinal": chunk.ordinal,
        "text": chunk.text,
    }
    if chunk.section_title is not None:
        block["section_title"] = chunk.section_title
    if chunk.section_role is not None:
        block["section_role"] = chunk.section_role
    return block


def build_context(repository: Repository, paper_id: int) -> BuiltContext:
    """Build the extraction context blocks and per-field ranking for one paper (blocking)."""
    settings = get_settings()
    if settings.context_full_body:
        all_chunks = repository.list_chunks(paper_id)
        tier, selected = select_full_body_tier(
            all_chunks,
            max_tokens=settings.full_body_max_tokens,
            chars_per_token=settings.full_body_chars_per_token,
        )
        if tier != "fields":
            blocks = [
                _make_block(f"B{number}", "full", None, chunk)
                for number, chunk in enumerate(selected, start=1)
            ]
            return BuiltContext(
                blocks=blocks,
                ranking={},
                mode="full",
                prompt_version=FULL_PROMPT_VERSION,
                tier=tier,
            )

    # CR-R1: exclude references/acknowledgements when explicitly requested or on Tier-3 fallback
    # (keeping default `fields` mode untouched for the B3 S1 isolation gate until CX-M+FB).
    exclude_roles = (
        EXCLUDED_TIER1_ROLES
        if (settings.retrieval_exclude_references or settings.context_full_body)
        else ()
    )
    ranking: dict[str, list[StoredChunk]] = {}
    blocks = []
    for field_name in FIELD_ORDER:
        query_embedding = embed_texts([FIELD_QUERIES[field_name]])[0]
        ranked = _dedup_by_text(
            repository.rank_chunks(
                paper_id, query_embedding, RETRIEVAL_TOP_K, exclude_roles=exclude_roles
            )
        )
        ranking[field_name] = ranked
        for rank, chunk in enumerate(ranked, start=1):
            blocks.append(_make_block(f"B{len(blocks) + 1}", field_name, rank, chunk))
    return BuiltContext(
        blocks=blocks,
        ranking=ranking,
        mode="fields",
        prompt_version=PROMPT_VERSION,
        tier="fields",
    )
