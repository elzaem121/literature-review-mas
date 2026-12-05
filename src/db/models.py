"""SQLAlchemy models for the library, from users and reviews to screenings and extractions."""

import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMBEDDING_DIMENSIONS = 384
RUN_STATUSES = ("pending", "running", "completed", "failed", "interrupted")
INGESTION_STATUSES = ("pending", "downloaded", "chunked", "pdf_unavailable", "failed")
SCREENING_DECISIONS = ("include", "exclude", "uncertain", "failed")
EXTRACTION_FIELDS = ("paper_type", "method", "dataset", "task", "main_findings", "limitations")
EXTRACTION_STATUSES = ("found", "not_reported", "missing")


def _in_list_check(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


class Base(DeclarativeBase):
    """Declarative base of all library tables."""


class User(Base):
    """A library user; one seeded `local` user until authentication exists."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(Text, unique=True)


class Review(Base):
    """A research question with its criteria."""

    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    question: Mapped[str] = mapped_column(Text)
    criteria: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Run(Base):
    """One pipeline run; `id` is the job id returned to the UI."""

    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint(_in_list_check("status", RUN_STATUSES), name="ck_runs_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(Text)
    current_step: Mapped[str] = mapped_column(Text)
    status_message: Mapped[str] = mapped_column(Text)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Paper(Base):
    """A paper, stored once and shared across reviews."""

    __tablename__ = "papers"
    __table_args__ = (
        CheckConstraint(
            _in_list_check("ingestion_status", INGESTION_STATUSES),
            name="ck_papers_ingestion_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    openalex_id: Mapped[str] = mapped_column(Text, unique=True)
    doi: Mapped[str | None] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    year: Mapped[int | None] = mapped_column(Integer)
    authors: Mapped[list[str]] = mapped_column(JSONB)
    venue: Mapped[str | None] = mapped_column(Text)
    pdf_url: Mapped[str | None] = mapped_column(Text)
    ingestion_status: Mapped[str] = mapped_column(Text, server_default="pending")
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Chunk(Base):
    """A page-aware text chunk of a paper with its embedding."""

    __tablename__ = "chunks"
    __table_args__ = (UniqueConstraint("paper_id", "ordinal", name="uq_chunks_paper_id_ordinal"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"))
    page: Mapped[int] = mapped_column(Integer)
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    embedding_model: Mapped[str] = mapped_column(Text)
    chunker_version: Mapped[str] = mapped_column(Text)
    section_title: Mapped[str | None] = mapped_column(Text)
    section_role: Mapped[str | None] = mapped_column(Text)


class Screening(Base):
    """One screening decision of a review for a paper; private to the user, append-only."""

    __tablename__ = "screenings"
    __table_args__ = (
        CheckConstraint(
            _in_list_check("decision", SCREENING_DECISIONS), name="ck_screenings_decision"
        ),
        Index(
            "ix_screenings_review_paper_latest",
            "review_id",
            "paper_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"))
    paper_id: Mapped[int] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"))
    decision: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    criterion_checks: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Extraction(Base):
    """One extracted field of a paper, shared across reviews and append-only."""

    __tablename__ = "extractions"
    __table_args__ = (
        CheckConstraint(_in_list_check("field", EXTRACTION_FIELDS), name="ck_extractions_field"),
        CheckConstraint(
            _in_list_check("status", EXTRACTION_STATUSES), name="ck_extractions_status"
        ),
        Index(
            "ix_extractions_paper_field_latest",
            "paper_id",
            "field",
            text("created_at DESC"),
            text("id DESC"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"))
    field: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    value: Mapped[str | None] = mapped_column(Text)
    evidence_quote: Mapped[str | None] = mapped_column(Text)
    evidence_page: Mapped[int | None] = mapped_column(Integer)
    evidence_ordinal: Mapped[int | None] = mapped_column(Integer)
    chunker_version: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
