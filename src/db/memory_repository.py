"""In-memory repository for the unit tests: the same methods as `PostgresRepository`, no database.

Retrieval is brute-force cosine similarity. Payloads go through a JSON round trip, as they do in a
JSONB column, so values that Postgres would reject fail here too.
"""

import json
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import numpy as np

from src.db.models import (
    EXTRACTION_FIELDS,
    EXTRACTION_STATUSES,
    INGESTION_STATUSES,
    SCREENING_DECISIONS,
    Chunk,
    Extraction,
    Paper,
    Review,
    Run,
    Screening,
)
from src.db.records import (
    RUN_INITIAL_MESSAGE,
    RUN_INITIAL_STEP,
    UNFINISHED_STATUSES,
    NewChunk,
    NewExtraction,
    NewScreening,
    StoredChunk,
    StoredExtraction,
    StoredScreening,
    first_known,
    merge_order,
    normalize_doi,
)

LOCAL_USER_ID = 1  # the seeded `local` user of migration 0002


def _json_round_trip(value: Any) -> Any:
    return json.loads(json.dumps(value))


class InMemoryRepository:
    """Run lifecycle and library access held in Python dicts; state lives as long as the object."""

    def __init__(self) -> None:
        self._reviews: dict[int, Review] = {}
        self._runs: dict[uuid.UUID, Run] = {}
        self._papers: dict[int, Paper] = {}
        self._last_paper_id = 0
        self._chunks: dict[int, list[Chunk]] = {}
        self._screenings: list[Screening] = []
        self._extractions: list[Extraction] = []

    def create_run(
        self, question: str, criteria: dict[str, Any], provenance: dict[str, Any]
    ) -> uuid.UUID:
        """Store a review and its `pending` run."""
        review_id = len(self._reviews) + 1
        self._reviews[review_id] = Review(
            id=review_id,
            user_id=LOCAL_USER_ID,
            question=question,
            criteria=_json_round_trip(criteria),
        )
        run = Run(
            id=uuid.uuid4(),
            user_id=LOCAL_USER_ID,
            review_id=review_id,
            status="pending",
            current_step=RUN_INITIAL_STEP,
            status_message=RUN_INITIAL_MESSAGE,
            result={"provenance": _json_round_trip(provenance)},
        )
        self._runs[run.id] = run
        return run.id

    def start_run(self, run_id: uuid.UUID) -> None:
        """Flip a run from `pending` to `running`."""
        self._runs[run_id].status = "running"

    def update_run_step(
        self, run_id: uuid.UUID, current_step: str, status_message: str, payload: dict[str, Any]
    ) -> None:
        """Store the latest step, message and payload fields; payload keys overwrite in `result`."""
        run = self._runs[run_id]
        run.current_step = current_step
        run.status_message = status_message
        run.result = {**run.result, **_json_round_trip(payload)}

    def finish_run(self, run_id: uuid.UUID, status: str, status_message: str) -> None:
        """Mark a run `completed` or `failed` with its final message."""
        run = self._runs[run_id]
        run.status = status
        run.status_message = status_message
        run.finished_at = datetime.now(UTC)

    def get_run(self, run_id: uuid.UUID) -> Run | None:
        """Return a run by id, or None if it does not exist."""
        return self._runs.get(run_id)

    def mark_unfinished_interrupted(self) -> None:
        """Mark every `pending` or `running` run `interrupted`."""
        for run in self._runs.values():
            if run.status in UNFINISHED_STATUSES:
                run.status = "interrupted"

    def upsert_paper(
        self,
        *,
        openalex_id: str,
        doi: str | None,
        title: str,
        year: int | None,
        authors: list[str],
        venue: str | None,
        pdf_url: str | None,
    ) -> int:
        """Insert a paper or merge it into the one with the same OpenAlex id or DOI; return its id.

        The first-seen `openalex_id` wins; DOI, year, venue and PDF URL fill in when first known.
        """
        normalized_doi = normalize_doi(doi)
        matches = [
            paper
            for paper in self._papers.values()
            if paper.openalex_id == openalex_id or (normalized_doi and paper.doi == normalized_doi)
        ]
        if not matches:
            self._last_paper_id += 1
            paper = Paper(
                id=self._last_paper_id,
                openalex_id=openalex_id,
                doi=normalized_doi,
                title=title,
                year=year,
                authors=list(authors),
                venue=venue,
                pdf_url=pdf_url,
                ingestion_status="pending",
            )
            self._papers[paper.id] = paper
            return paper.id
        paper, *duplicates = sorted(matches, key=merge_order)
        inherited = [self._absorb_duplicate(paper, dup) for dup in duplicates]
        for fields in (*inherited, {"doi": normalized_doi}):
            paper.doi = paper.doi or fields["doi"]
        paper.year = first_known(paper.year, *(f["year"] for f in inherited), year)
        paper.venue = first_known(paper.venue, *(f["venue"] for f in inherited), venue)
        paper.pdf_url = first_known(paper.pdf_url, *(f["pdf_url"] for f in inherited), pdf_url)
        return paper.id

    def _absorb_duplicate(self, survivor: Paper, duplicate: Paper) -> dict[str, Any]:
        """Re-point the duplicate's screenings and extractions to `survivor`, delete it, and return
        its fields so the survivor can fill gaps (its chunks go with it: `chunked` sorts first)."""
        for row in (*self._screenings, *self._extractions):
            if row.paper_id == duplicate.id:
                row.paper_id = survivor.id
        inherited = {name: getattr(duplicate, name) for name in ("doi", "year", "venue", "pdf_url")}
        del self._papers[duplicate.id]
        self._chunks.pop(duplicate.id, None)
        return inherited

    def get_paper(self, paper_id: int) -> Paper | None:
        """Return a paper by id, or None if it does not exist."""
        return self._papers.get(paper_id)

    def set_paper_status(self, paper_id: int, status: str, last_error: str | None = None) -> None:
        """Set a paper's ingestion status and the error that explains it (None clears it)."""
        if status not in INGESTION_STATUSES:
            raise ValueError(f"Unknown ingestion status '{status}'; expected {INGESTION_STATUSES}")
        paper = self._papers[paper_id]
        paper.ingestion_status = status
        paper.last_error = last_error

    def is_chunked(self, paper_id: int, embedding_model: str, chunker_version: str) -> bool:
        """True if the paper is `chunked` with chunks of this embedding model and chunker."""
        return self._papers[paper_id].ingestion_status == "chunked" and any(
            chunk.embedding_model == embedding_model and chunk.chunker_version == chunker_version
            for chunk in self._chunks.get(paper_id, [])
        )

    def replace_chunks(
        self,
        paper_id: int,
        chunks: Sequence[NewChunk],
        embedding_model: str,
        chunker_version: str,
    ) -> None:
        """Replace a paper's chunks and mark it `chunked`."""
        self._chunks[paper_id] = [
            Chunk(
                paper_id=paper_id,
                page=chunk.page,
                ordinal=chunk.ordinal,
                text=chunk.text,
                embedding=list(chunk.embedding),
                embedding_model=embedding_model,
                chunker_version=chunker_version,
                section_title=chunk.section_title,
                section_role=chunk.section_role,
            )
            for chunk in chunks
        ]
        self.set_paper_status(paper_id, "chunked")

    def list_chunks(self, paper_id: int) -> list[StoredChunk]:
        """Return every chunk of a paper in reading order."""
        ordered = sorted(self._chunks.get(paper_id, []), key=lambda c: c.ordinal)
        return [
            StoredChunk(c.page, c.ordinal, c.text, c.section_title, c.section_role) for c in ordered
        ]

    def rank_chunks(
        self,
        paper_id: int,
        query_embedding: list[float],
        limit: int,
        *,
        exclude_roles: Sequence[str] = (),
    ) -> list[StoredChunk]:
        """Return a paper's `limit` chunks closest to the query by cosine distance."""
        query = np.asarray(query_embedding, dtype=float)

        def distance(chunk: Chunk) -> float:
            vector = np.asarray(chunk.embedding, dtype=float)
            return 1.0 - float(vector @ query / (np.linalg.norm(vector) * np.linalg.norm(query)))

        candidates = self._chunks.get(paper_id, [])
        if exclude_roles:
            excluded = set(exclude_roles)
            candidates = [
                c for c in candidates if c.section_role is None or c.section_role not in excluded
            ]
        ranked = sorted(candidates, key=lambda c: (distance(c), c.ordinal))
        return [
            StoredChunk(c.page, c.ordinal, c.text, c.section_title, c.section_role)
            for c in ranked[:limit]
        ]

    def add_screenings(self, review_id: int, screenings: Sequence[NewScreening]) -> None:
        """Append screening rows for a review, owned by the review's user; never overwrites."""
        review = self._reviews.get(review_id)
        if review is None:
            raise ValueError(f"Review {review_id} does not exist; cannot store screenings.")
        for item in screenings:
            if item.decision not in SCREENING_DECISIONS:
                raise ValueError(f"Unknown screening decision '{item.decision}'")
            self._screenings.append(
                Screening(
                    id=len(self._screenings) + 1,
                    user_id=review.user_id,
                    review_id=review_id,
                    paper_id=item.paper_id,
                    decision=item.decision,
                    reason=item.reason,
                    criterion_checks=_json_round_trip(item.criterion_checks),
                    model=item.model,
                    prompt_version=item.prompt_version,
                    created_at=datetime.now(UTC),
                )
            )

    def _review_screenings(self, review_id: int) -> list[Screening]:
        review = self._reviews.get(review_id)
        if review is None:
            return []
        return [
            row
            for row in self._screenings
            if row.review_id == review_id and row.user_id == review.user_id
        ]

    def list_screened_paper_keys(self, review_id: int) -> tuple[set[str], set[str]]:
        """Return the OpenAlex ids and DOIs of the review's screened (not failed) papers."""
        papers = [
            self._papers[row.paper_id]
            for row in self._review_screenings(review_id)
            if row.decision != "failed"
        ]
        return {paper.openalex_id for paper in papers}, {paper.doi for paper in papers if paper.doi}

    def list_latest_screenings(self, review_id: int) -> list[StoredScreening]:
        """Return the current (latest) screening row of each paper of a review."""
        latest: dict[int, Screening] = {}
        for row in sorted(self._review_screenings(review_id), key=lambda r: (r.created_at, r.id)):
            latest[row.paper_id] = row
        return [
            StoredScreening(
                id=row.id,
                paper_id=row.paper_id,
                decision=row.decision,
                reason=row.reason,
                criterion_checks=row.criterion_checks,
                model=row.model,
                prompt_version=row.prompt_version,
                created_at=row.created_at,
            )
            for _, row in sorted(latest.items())
        ]

    def add_extractions(self, paper_id: int, extractions: Sequence[NewExtraction]) -> None:
        """Append extraction rows for a paper; never overwrites."""
        for item in extractions:
            if item.field not in EXTRACTION_FIELDS:
                raise ValueError(f"Unknown extraction field '{item.field}'")
            if item.status not in EXTRACTION_STATUSES:
                raise ValueError(f"Unknown extraction status '{item.status}'")
            self._extractions.append(
                Extraction(
                    id=len(self._extractions) + 1,
                    paper_id=paper_id,
                    field=item.field,
                    status=item.status,
                    value=item.value,
                    evidence_quote=item.evidence_quote,
                    evidence_page=item.evidence_page,
                    evidence_ordinal=item.evidence_ordinal,
                    chunker_version=item.chunker_version,
                    model=item.model,
                    prompt_version=item.prompt_version,
                    created_at=datetime.now(UTC),
                )
            )

    def list_latest_extractions(self, paper_id: int) -> list[StoredExtraction]:
        """Return the current (latest) extraction row of each field of a paper."""
        latest: dict[str, Extraction] = {}
        rows = [row for row in self._extractions if row.paper_id == paper_id]
        for row in sorted(rows, key=lambda r: (r.created_at, r.id)):
            latest[row.field] = row
        return [
            StoredExtraction(
                id=row.id,
                paper_id=row.paper_id,
                field=row.field,
                status=row.status,
                value=row.value,
                evidence_quote=row.evidence_quote,
                evidence_page=row.evidence_page,
                evidence_ordinal=row.evidence_ordinal,
                chunker_version=row.chunker_version,
                model=row.model,
                prompt_version=row.prompt_version,
                created_at=row.created_at,
            )
            for _, row in sorted(latest.items())
        ]
