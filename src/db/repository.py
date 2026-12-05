"""All database access of the application; SQL lives here and nowhere else."""

import uuid
from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from sqlalchemy import cast, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session, sessionmaker

from src.db.memory_repository import InMemoryRepository
from src.db.models import Chunk, Extraction, Paper, Review, Run, Screening, User
from src.db.records import (
    LOCAL_USER_EMAIL,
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
from src.db.session import create_session_factory
from src.llm.settings import get_settings


class PostgresRepository:
    """Run lifecycle and library access on Postgres; every method is blocking (sync engine)."""

    def __init__(self, sessions: sessionmaker[Session]):
        self._sessions = sessions

    def create_run(
        self, question: str, criteria: dict[str, Any], provenance: dict[str, Any]
    ) -> uuid.UUID:
        """Insert a review and its `pending` run for the local user in one transaction."""
        with self._sessions.begin() as session:
            user_id = session.scalar(select(User.id).where(User.email == LOCAL_USER_EMAIL))
            if user_id is None:
                raise RuntimeError(
                    f"User '{LOCAL_USER_EMAIL}' is missing; run the migrations (`make migrate`)."
                )
            review = Review(user_id=user_id, question=question, criteria=criteria)
            session.add(review)
            session.flush()
            run = Run(
                user_id=user_id,
                review_id=review.id,
                status="pending",
                current_step=RUN_INITIAL_STEP,
                status_message=RUN_INITIAL_MESSAGE,
                result={"provenance": provenance},
            )
            session.add(run)
            session.flush()
            return run.id

    def start_run(self, run_id: uuid.UUID) -> None:
        """Flip a run from `pending` to `running`."""
        with self._sessions.begin() as session:
            session.execute(update(Run).where(Run.id == run_id).values(status="running"))

    def update_run_step(
        self, run_id: uuid.UUID, current_step: str, status_message: str, payload: dict[str, Any]
    ) -> None:
        """Store the latest step, message and payload fields; payload keys overwrite in `result`."""
        with self._sessions.begin() as session:
            session.execute(
                update(Run)
                .where(Run.id == run_id)
                .values(
                    current_step=current_step,
                    status_message=status_message,
                    result=Run.result.op("||")(cast(payload, JSONB)),
                )
            )

    def finish_run(self, run_id: uuid.UUID, status: str, status_message: str) -> None:
        """Mark a run `completed` or `failed` with its final message."""
        with self._sessions.begin() as session:
            session.execute(
                update(Run)
                .where(Run.id == run_id)
                .values(status=status, status_message=status_message, finished_at=func.now())
            )

    def get_run(self, run_id: uuid.UUID) -> Run | None:
        """Return a run by id, or None if it does not exist."""
        with self._sessions() as session:
            return session.get(Run, run_id)

    def mark_unfinished_interrupted(self) -> None:
        """Mark every `pending` or `running` run `interrupted` (called once at API start)."""
        with self._sessions.begin() as session:
            session.execute(
                update(Run).where(Run.status.in_(UNFINISHED_STATUSES)).values(status="interrupted")
            )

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
        keys = [Paper.openalex_id == openalex_id]
        if normalized_doi:
            keys.append(Paper.doi == normalized_doi)
        with self._sessions.begin() as session:
            matches = session.scalars(select(Paper).where(or_(*keys)).order_by(Paper.id)).all()
            if not matches:
                paper = Paper(
                    openalex_id=openalex_id,
                    doi=normalized_doi,
                    title=title,
                    year=year,
                    authors=authors,
                    venue=venue,
                    pdf_url=pdf_url,
                )
                session.add(paper)
                session.flush()
                return paper.id
            paper, *duplicates = sorted(matches, key=merge_order)
            inherited = [self._absorb_duplicate(session, paper, dup) for dup in duplicates]
            session.flush()  # the duplicate's DOI must be free before it is written onto `paper`
            for fields in (*inherited, {"doi": normalized_doi}):
                paper.doi = paper.doi or fields["doi"]
            paper.year = first_known(paper.year, *(f["year"] for f in inherited), year)
            paper.venue = first_known(paper.venue, *(f["venue"] for f in inherited), venue)
            paper.pdf_url = first_known(paper.pdf_url, *(f["pdf_url"] for f in inherited), pdf_url)
            return paper.id

    @staticmethod
    def _absorb_duplicate(session: Session, survivor: Paper, duplicate: Paper) -> dict[str, Any]:
        """Re-point the duplicate's screenings and extractions to `survivor`, delete it, and return
        its fields so the survivor can fill gaps (its chunks go with it: `chunked` sorts first)."""
        for table in (Screening, Extraction):
            session.execute(
                update(table).where(table.paper_id == duplicate.id).values(paper_id=survivor.id)
            )
        inherited = {name: getattr(duplicate, name) for name in ("doi", "year", "venue", "pdf_url")}
        session.delete(duplicate)
        return inherited

    def get_paper(self, paper_id: int) -> Paper | None:
        """Return a paper by id, or None if it does not exist."""
        with self._sessions() as session:
            return session.get(Paper, paper_id)

    def set_paper_status(self, paper_id: int, status: str, last_error: str | None = None) -> None:
        """Set a paper's ingestion status and the error that explains it (None clears it)."""
        with self._sessions.begin() as session:
            session.execute(
                update(Paper)
                .where(Paper.id == paper_id)
                .values(ingestion_status=status, last_error=last_error)
            )

    def is_chunked(self, paper_id: int, embedding_model: str, chunker_version: str) -> bool:
        """True if the paper is `chunked` with chunks of this embedding model and chunker version.

        Chunks are replaced as a set, so one chunk row speaks for all of them.
        """
        with self._sessions() as session:
            return (
                session.scalar(
                    select(Chunk.id)
                    .join(Paper, Paper.id == Chunk.paper_id)
                    .where(
                        Chunk.paper_id == paper_id,
                        Paper.ingestion_status == "chunked",
                        Chunk.embedding_model == embedding_model,
                        Chunk.chunker_version == chunker_version,
                    )
                    .limit(1)
                )
                is not None
            )

    def replace_chunks(
        self,
        paper_id: int,
        chunks: Sequence[NewChunk],
        embedding_model: str,
        chunker_version: str,
    ) -> None:
        """Replace a paper's chunks and mark it `chunked` in one transaction."""
        with self._sessions.begin() as session:
            session.execute(delete(Chunk).where(Chunk.paper_id == paper_id))
            session.add_all(
                Chunk(
                    paper_id=paper_id,
                    page=chunk.page,
                    ordinal=chunk.ordinal,
                    text=chunk.text,
                    embedding=chunk.embedding,
                    embedding_model=embedding_model,
                    chunker_version=chunker_version,
                    section_title=chunk.section_title,
                    section_role=chunk.section_role,
                )
                for chunk in chunks
            )
            session.execute(
                update(Paper)
                .where(Paper.id == paper_id)
                .values(ingestion_status="chunked", last_error=None)
            )

    def list_chunks(self, paper_id: int) -> list[StoredChunk]:
        """Return every chunk of a paper in reading order."""
        with self._sessions() as session:
            rows = session.execute(
                select(
                    Chunk.page,
                    Chunk.ordinal,
                    Chunk.text,
                    Chunk.section_title,
                    Chunk.section_role,
                )
                .where(Chunk.paper_id == paper_id)
                .order_by(Chunk.ordinal)
            )
            return [
                StoredChunk(page, ordinal, text, section_title, section_role)
                for page, ordinal, text, section_title, section_role in rows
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
        stmt = select(
            Chunk.page,
            Chunk.ordinal,
            Chunk.text,
            Chunk.section_title,
            Chunk.section_role,
        ).where(Chunk.paper_id == paper_id)
        if exclude_roles:
            stmt = stmt.where(
                or_(Chunk.section_role.is_(None), Chunk.section_role.notin_(exclude_roles))
            )
        stmt = stmt.order_by(Chunk.embedding.cosine_distance(query_embedding), Chunk.ordinal).limit(
            limit
        )
        with self._sessions() as session:
            rows = session.execute(stmt)
            return [
                StoredChunk(page, ordinal, text, section_title, section_role)
                for page, ordinal, text, section_title, section_role in rows
            ]

    def add_screenings(self, review_id: int, screenings: Sequence[NewScreening]) -> None:
        """Append screening rows for a review, owned by the review's user; never overwrites."""
        with self._sessions.begin() as session:
            user_id = session.scalar(select(Review.user_id).where(Review.id == review_id))
            if user_id is None:
                raise ValueError(f"Review {review_id} does not exist; cannot store screenings.")
            session.add_all(
                Screening(
                    user_id=user_id,
                    review_id=review_id,
                    paper_id=item.paper_id,
                    decision=item.decision,
                    reason=item.reason,
                    criterion_checks=item.criterion_checks,
                    model=item.model,
                    prompt_version=item.prompt_version,
                )
                for item in screenings
            )

    def list_screened_paper_keys(self, review_id: int) -> tuple[set[str], set[str]]:
        """Return the OpenAlex ids and DOIs of the review's screened (not failed) papers."""
        with self._sessions() as session:
            rows = session.execute(
                select(Paper.openalex_id, Paper.doi)
                .join(Screening, Screening.paper_id == Paper.id)
                .join(Review, Review.id == Screening.review_id)
                .where(
                    Screening.review_id == review_id,
                    Screening.user_id == Review.user_id,
                    Screening.decision != "failed",
                )
            )
            pairs = list(rows)
        return {openalex_id for openalex_id, _ in pairs}, {doi for _, doi in pairs if doi}

    def list_latest_screenings(self, review_id: int) -> list[StoredScreening]:
        """Return the current (latest) screening row of each paper of a review."""
        with self._sessions() as session:
            rows = session.scalars(
                select(Screening)
                .join(Review, Review.id == Screening.review_id)
                .where(Screening.review_id == review_id, Screening.user_id == Review.user_id)
                .distinct(Screening.paper_id)
                .order_by(Screening.paper_id, Screening.created_at.desc(), Screening.id.desc())
            ).all()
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
                for row in rows
            ]

    def add_extractions(self, paper_id: int, extractions: Sequence[NewExtraction]) -> None:
        """Append extraction rows for a paper; never overwrites."""
        with self._sessions.begin() as session:
            session.add_all(
                Extraction(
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
                )
                for item in extractions
            )

    def list_latest_extractions(self, paper_id: int) -> list[StoredExtraction]:
        """Return the current (latest) extraction row of each field of a paper."""
        with self._sessions() as session:
            rows = session.scalars(
                select(Extraction)
                .where(Extraction.paper_id == paper_id)
                .distinct(Extraction.field)
                .order_by(Extraction.field, Extraction.created_at.desc(), Extraction.id.desc())
            ).all()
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
                for row in rows
            ]


Repository = PostgresRepository | InMemoryRepository


@lru_cache
def get_repository() -> Repository:
    """Return the repository chosen by `REPOSITORY_BACKEND` (the single data-access seam)."""
    settings = get_settings()
    if settings.repository_backend == "memory":
        return InMemoryRepository()
    return PostgresRepository(create_session_factory(settings.database_url))
