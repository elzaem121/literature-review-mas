"""Text helpers shared by gold validation and scoring."""

import re
from collections.abc import Sequence
from typing import Protocol

# Whitespace and every hyphen-like character: PDF text breaks words as "capabil-\nities" and a judge
# may copy the break as "capabil- ities" or close the word up.
IGNORED_IN_QUOTE_MATCH = re.compile(r"[\s\-\u00ad\u2010\u2011]+")
DOI_PREFIX = re.compile(r"^https?://(dx\.)?doi\.org/")
DOI_VERSION_SUFFIX = re.compile(r"(?:_v|/v|\.v)\d+$")


class _LocatedChunk(Protocol):
    page: int
    ordinal: int
    text: str


def normalize_ws(text: str) -> str:
    """Collapse all whitespace to single spaces and trim."""
    return " ".join(text.split())


def normalize_title(title: str) -> str:
    """Lowercase a title and drop everything that is not a letter or a digit."""
    return "".join(char for char in title.lower() if char.isalnum())


def normalize_doi(doi: str | None) -> str | None:
    """Lowercase a DOI and strip its resolver URL prefix; empty values become None."""
    if not doi:
        return None
    return DOI_PREFIX.sub("", doi.strip().lower()) or None


def base_doi(doi: str | None) -> str | None:
    """The normalized DOI without a version suffix, so preprint versions of a study match."""
    normalized = normalize_doi(doi)
    return DOI_VERSION_SUFFIX.sub("", normalized) if normalized else None


def quote_on_page(quote: str, page_text: str) -> bool:
    """Whether the quote is in the text after whitespace normalization; an empty quote never is."""
    normalized = normalize_ws(quote)
    return bool(normalized) and normalized in normalize_ws(page_text)


def squash(text: str) -> str:
    """The text without whitespace and hyphens, for matching a quote across line breaks."""
    return IGNORED_IN_QUOTE_MATCH.sub("", text)


def joined_runs(chunks: Sequence[_LocatedChunk]) -> list[str]:
    """Join chunks of one page with consecutive ordinals into one text per run, in reading order.

    The chunker cuts at fixed offsets without overlap, so neighbouring chunks are joined with no
    separator; a run never crosses a page.
    """
    unique = {(chunk.page, chunk.ordinal): chunk for chunk in chunks}
    runs: list[list[_LocatedChunk]] = []
    for key in sorted(unique):
        chunk = unique[key]
        previous = runs[-1][-1] if runs else None
        if previous and previous.page == chunk.page and previous.ordinal + 1 == chunk.ordinal:
            runs[-1].append(chunk)
        else:
            runs.append([chunk])
    return ["".join(chunk.text for chunk in run) for run in runs]
