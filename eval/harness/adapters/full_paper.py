"""Full-paper diagnostic adapter (D-D, eval-only).

Sends every chunk of a paper in reading order when it fits in 32k (`chars / 3 <= 28,000`) with no
retrieval, and falls back to the normal `phase1` retrieved blocks when a paper does not fit.
Thinking stays ON with the same moderate `THINK_MAX_TOKENS` cap as D-C. Never moves the reference.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from eval.harness.adapters.oracle import THINK_MAX_TOKENS, extract_with_options
from eval.harness.adapters.phase1 import Phase1Adapter
from eval.harness.records import ContextBlock, ContextMode, ExtractionOutput, Retrieval
from eval.harness.topics import Topic
from src.llm.prompts.extraction import FULL_PROMPT_VERSION
from src.pipeline.ingestion.chunking import PageChunk, chunk_pages

FULL_PAPER_MAX_TOKENS = 28_000
CHARS_PER_TOKEN_ESTIMATE = 3


def paper_fits_full(chunks: Sequence[PageChunk], max_tokens: int = FULL_PAPER_MAX_TOKENS) -> bool:
    """Whether a paper's chunks fit in the 32k full-paper budget (`chars / 3 <= max_tokens`)."""
    return sum(len(chunk.text) for chunk in chunks) / CHARS_PER_TOKEN_ESTIMATE <= max_tokens


class FullPaperThinkAdapter(Phase1Adapter):
    """Eval-only diagnostic D-D: full paper where it fits at 32k, fallback to normal blocks."""

    name = "full-think"

    def retrieve(
        self, paper_key: str, pages: list[str], *, pdf_path: Path | None = None
    ) -> Retrieval:
        """Return all chunks in reading order when it fits, else fall back to normal blocks."""
        chunks = chunk_pages(pages)
        if not chunks:
            raise ValueError(f"paper {paper_key} has no extractable text")
        if not paper_fits_full(chunks):
            return super().retrieve(paper_key, pages, pdf_path=pdf_path)
        blocks = [
            ContextBlock(
                block_id=f"B{number}",
                section="full",
                rank=None,
                page=chunk.page,
                ordinal=chunk.ordinal,
                text=chunk.text,
            )
            for number, chunk in enumerate(chunks, start=1)
        ]
        return Retrieval(
            blocks=blocks,
            ranking=[],
            mode="full",
            prompt_version=FULL_PROMPT_VERSION,
        )

    async def extract(
        self,
        paper: dict[str, Any],
        blocks: list[ContextBlock],
        topic: Topic,
        *,
        mode: ContextMode = "fields",
    ) -> ExtractionOutput:
        """Extract with thinking enabled capped at `THINK_MAX_TOKENS`."""
        messages = self.messages(paper, blocks, topic, mode=mode)
        return await extract_with_options(paper, blocks, messages, max_tokens=THINK_MAX_TOKENS)

    def provenance(self) -> dict[str, Any]:
        """Record full-paper budget and thinking cap in provenance."""
        base = super().provenance()
        base["prompt_versions"] = {
            **base["prompt_versions"],
            "extraction_full": FULL_PROMPT_VERSION,
        }
        base["context_settings"] = {
            "full_paper": True,
            "full_paper_max_tokens": FULL_PAPER_MAX_TOKENS,
            "thinking": True,
            "max_tokens": THINK_MAX_TOKENS,
        }
        return base
