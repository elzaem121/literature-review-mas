"""Values and helpers shared by the Postgres and in-memory repositories."""

import re
from dataclasses import dataclass

LOCAL_USER_EMAIL = "local@localhost"
RUN_INITIAL_STEP = "initialized"
RUN_INITIAL_MESSAGE = "Pipeline initialized, adding to background tasks..."
UNFINISHED_STATUSES = ("pending", "running")
DOI_PREFIX = re.compile(r"^https?://(dx\.)?doi\.org/")


@dataclass(frozen=True)
class NewChunk:
    """A chunk to store: one text window of a page with its embedding and optional section."""

    page: int
    ordinal: int
    text: str
    embedding: list[float]
    section_title: str | None = None
    section_role: str | None = None


@dataclass(frozen=True)
class StoredChunk:
    """One chunk read from the library: page, reading-order ordinal, text, and optional section."""

    page: int
    ordinal: int
    text: str
    section_title: str | None = None
    section_role: str | None = None


def normalize_doi(doi: str | None) -> str | None:
    """Lowercase a DOI and strip its resolver URL prefix; empty values become None."""
    if not doi:
        return None
    return DOI_PREFIX.sub("", doi.strip().lower()) or None
