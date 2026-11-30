"""Context builder: chooses the ordered blocks the extraction model reads for one paper."""

from dataclasses import dataclass
from typing import Any

from src.db.records import StoredChunk
from src.db.repository import Repository
from src.llm.prompts.extraction import PROMPT_VERSION, ContextBlock, ContextMode
from src.pipeline.retrieval.embedding import embed_texts
from src.pipeline.retrieval.queries import FIELD_ORDER, FIELD_QUERIES

RETRIEVAL_TOP_K = 5


@dataclass(frozen=True)
class BuiltContext:
    """Ordered prompt blocks, per-field ranking and mode produced for one paper."""

    blocks: list[ContextBlock]
    ranking: dict[str, list[StoredChunk]]
    mode: ContextMode
    prompt_version: str


def context_settings() -> dict[str, Any]:
    """The active context builder settings recorded in run provenance."""
    return {}


def _dedup_by_text(chunks: list[StoredChunk]) -> list[StoredChunk]:
    """Drop a chunk whose text equals one already kept for this field, preserving order."""
    seen: set[str] = set()
    kept: list[StoredChunk] = []
    for chunk in chunks:
        if chunk.text not in seen:
            seen.add(chunk.text)
            kept.append(chunk)
    return kept


def build_context(repository: Repository, paper_id: int) -> BuiltContext:
    """Build the extraction context blocks and per-field ranking for one paper (blocking)."""
    ranking: dict[str, list[StoredChunk]] = {}
    blocks: list[ContextBlock] = []
    for field_name in FIELD_ORDER:
        query_embedding = embed_texts([FIELD_QUERIES[field_name]])[0]
        ranked = _dedup_by_text(repository.rank_chunks(paper_id, query_embedding, RETRIEVAL_TOP_K))
        ranking[field_name] = ranked
        for rank, chunk in enumerate(ranked, start=1):
            blocks.append(
                ContextBlock(
                    block_id=f"B{len(blocks) + 1}",
                    section=field_name,
                    rank=rank,
                    page=chunk.page,
                    ordinal=chunk.ordinal,
                    text=chunk.text,
                )
            )
    return BuiltContext(
        blocks=blocks,
        ranking=ranking,
        mode="fields",
        prompt_version=PROMPT_VERSION,
    )
