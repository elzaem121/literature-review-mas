"""Full-paper diagnostic adapter (D-D, eval-only).

Sends every chunk of a paper in reading order when it fits in 32k (`chars / 3 <= 28,000`) with no
retrieval, and falls back to the normal `phase1` retrieved blocks when a paper does not fit.
Thinking stays ON with the same moderate `THINK_MAX_TOKENS` cap as D-C. Never moves the reference.
"""

from collections.abc import Sequence
from typing import Any

from eval.harness.adapters.oracle import THINK_MAX_TOKENS, extract_with_options
from eval.harness.adapters.phase1 import Phase1Adapter, _block_dicts
from eval.harness.records import ContextBlock, ContextMode, ExtractionOutput, Retrieval
from eval.harness.topics import Topic
from src.llm.prompts import extraction as extraction_prompt
from src.pipeline.ingestion.chunking import PageChunk, chunk_pages

FULL_PAPER_MAX_TOKENS = 28_000
CHARS_PER_TOKEN_ESTIMATE = 3
FULL_PROMPT_VERSION = "v2-full"
FULL_CHUNK_SEPARATOR = "\n\n--- PAPER CHUNK ---\n\n"

FULL_USER_PROMPT_TEMPLATE = """\
Research question:
{research_question}

Paper title:
{title}

Paper blocks (each starts with `[block_id page]`, in reading order):

{full_context}

Return JSON with EXACTLY these keys and structure:

{{
  "paper_type": "...",
  "method": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "dataset": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "task": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "main_findings": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "limitations": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "relevance_to_research_question": "...",
  "confidence": "medium"
}}

Rules:
- Use ONLY the provided blocks above; never invent facts or copy from the title alone.
- For each of `method`, `dataset`, `task`, `main_findings`, and `limitations`:
  - `status` must be `"found"` or `"not_found"`.
  - When `"found"`, `value` must be one string (not a list), `block_id` must be the exact block ID \
(e.g. `"B3"`), and `quote` must be copied word for word from that block.
  - When `"not_found"`, set `"value": ""`, `"block_id": null`, and `"quote": null`.
- `confidence` must be `"high"`, `"medium"`, or `"low"`."""


def paper_fits_full(chunks: Sequence[PageChunk], max_tokens: int = FULL_PAPER_MAX_TOKENS) -> bool:
    """Whether a paper's chunks fit in the 32k full-paper budget (`chars / 3 <= max_tokens`)."""
    return sum(len(chunk.text) for chunk in chunks) / CHARS_PER_TOKEN_ESTIMATE <= max_tokens


class FullPaperThinkAdapter(Phase1Adapter):
    """Eval-only diagnostic D-D: full paper where it fits at 32k, fallback to normal blocks."""

    name = "full-think"

    def retrieve(self, paper_key: str, pages: list[str]) -> Retrieval:
        """Return all chunks in reading order when it fits, else fall back to normal blocks."""
        chunks = chunk_pages(pages)
        if not chunks:
            raise ValueError(f"paper {paper_key} has no extractable text")
        if not paper_fits_full(chunks):
            return super().retrieve(paper_key, pages)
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

    def messages(
        self,
        paper: dict[str, Any],
        blocks: list[ContextBlock],
        topic: Topic,
        *,
        mode: ContextMode = "fields",
    ) -> list[dict[str, str]]:
        """Render the `v2-full` prompt for `full` mode, else the standard `v2` field prompt."""
        if mode != "full":
            return super().messages(paper, blocks, topic, mode=mode)
        rendered = FULL_CHUNK_SEPARATOR.join(
            extraction_prompt.format_block(block) for block in _block_dicts(blocks)
        )
        user_prompt = FULL_USER_PROMPT_TEMPLATE.format(
            research_question=topic.research_question,
            title=paper.get("title"),
            full_context=rendered,
        )
        return [
            {"role": "system", "content": extraction_prompt.SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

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
