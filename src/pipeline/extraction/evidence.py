"""Evidence matcher for extracted fields (`docs/designs/phase2b.md` C5)."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from src.llm.prompts.extraction import ContextBlock

# Whitespace and hyphen-like characters ignored when matching quotes across line breaks.
IGNORED_IN_QUOTE_MATCH = re.compile(r"[\s\-\u00ad\u2010\u2011]+")
# Split only at ellipses (not sentence ends): evidence is one passage.
ELLIPSIS_BREAK = re.compile(r"\[\s*(?:\.\.\.|\u2026)\s*\]|\.\.\.|\u2026")


@dataclass(frozen=True)
class Evidence:
    """Verified evidence linking a field value to one sent context block."""

    block_id: str
    quote: str
    page: int
    ordinal: int

    def to_dict(self) -> dict[str, Any]:
        """Return a plain JSON-serializable dict for pipeline state."""
        return {
            "block_id": self.block_id,
            "quote": self.quote,
            "page": self.page,
            "ordinal": self.ordinal,
        }


def _squash(text: str) -> str:
    """Remove whitespace and hyphen-like characters for line-break-tolerant matching."""
    return IGNORED_IN_QUOTE_MATCH.sub("", text)


def _next_sent_block(blocks: Sequence[ContextBlock], cited: ContextBlock) -> ContextBlock | None:
    """Return the sent block with the next ordinal on the same page, if present."""
    target_page = cited["page"]
    target_ordinal = cited["ordinal"] + 1
    for block in blocks:
        if block["page"] == target_page and block["ordinal"] == target_ordinal:
            return block
    return None


def _span_in_cited(span: str, cited_sq: str, combined_sq: str) -> bool:
    """Whether `span` is in `cited_sq` or starts in `cited_sq` and runs into the next block."""
    index = combined_sq.find(span)
    return 0 <= index < len(cited_sq)


def has_evidence(
    blocks: Sequence[ContextBlock], block_id: str | None, quote: str | None
) -> Evidence | None:
    """Verify that `block_id` names a sent block and `quote` appears in it (or into its neighbour).

    The quote is split at ellipses only; each non-empty span must appear in the cited block or
    start in it and run into the next sent block on the same page, ignoring whitespace and
    line-break hyphens. Returns `Evidence` on a match, or `None` otherwise.
    """
    if not block_id or not quote:
        return None
    cleaned_id = block_id.strip()
    cleaned_quote = quote.strip()
    if not cleaned_id or not cleaned_quote:
        return None
    cited = next((block for block in blocks if block["block_id"] == cleaned_id), None)
    if cited is None:
        return None
    spans = [_squash(part) for part in ELLIPSIS_BREAK.split(cleaned_quote)]
    non_empty = [span for span in spans if span]
    if not non_empty:
        return None
    cited_sq = _squash(cited["text"])
    next_block = _next_sent_block(blocks, cited)
    combined_sq = cited_sq + (_squash(next_block["text"]) if next_block is not None else "")
    if not all(_span_in_cited(span, cited_sq, combined_sq) for span in non_empty):
        return None
    return Evidence(
        block_id=cited["block_id"],
        quote=cleaned_quote,
        page=cited["page"],
        ordinal=cited["ordinal"],
    )
