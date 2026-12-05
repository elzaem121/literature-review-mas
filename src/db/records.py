"""Values and helpers shared by the Postgres and in-memory repositories."""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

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


@dataclass(frozen=True)
class NewScreening:
    """A screening decision to store for one paper of a review."""

    paper_id: int
    decision: str
    reason: str
    criterion_checks: dict[str, Any] | None
    model: str
    prompt_version: str


@dataclass(frozen=True)
class StoredScreening:
    """One screening row read from the library."""

    id: int
    paper_id: int
    decision: str
    reason: str
    criterion_checks: dict[str, Any] | None
    model: str
    prompt_version: str
    created_at: datetime


@dataclass(frozen=True)
class NewExtraction:
    """One extracted field to store for a paper, with its evidence pointer and provenance."""

    field: str
    status: str
    value: str | None
    evidence_quote: str | None
    evidence_page: int | None
    evidence_ordinal: int | None
    chunker_version: str
    model: str
    prompt_version: str


@dataclass(frozen=True)
class StoredExtraction:
    """One extraction row read from the library."""

    id: int
    paper_id: int
    field: str
    status: str
    value: str | None
    evidence_quote: str | None
    evidence_page: int | None
    evidence_ordinal: int | None
    chunker_version: str
    model: str
    prompt_version: str
    created_at: datetime


def merge_order(paper: Any) -> tuple[bool, int]:
    """Sort key for the survivor of duplicate papers: a `chunked` one first, then the oldest."""
    return (paper.ingestion_status != "chunked", paper.id)


def first_known(*values: Any) -> Any:
    """Return the first value that is not None, or None."""
    return next((value for value in values if value is not None), None)


def normalize_doi(doi: str | None) -> str | None:
    """Lowercase a DOI and strip its resolver URL prefix; empty values become None."""
    if not doi:
        return None
    return DOI_PREFIX.sub("", doi.strip().lower()) or None
