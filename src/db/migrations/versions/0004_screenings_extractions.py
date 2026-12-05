"""Add the append-only `screenings` (private) and `extractions` (shared) tables.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "screenings",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "review_id",
            sa.Integer(),
            sa.ForeignKey("reviews.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "paper_id",
            sa.Integer(),
            sa.ForeignKey("papers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("criterion_checks", postgresql.JSONB(), nullable=True),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "decision IN ('include', 'exclude', 'uncertain', 'failed')",
            name="ck_screenings_decision",
        ),
    )
    op.create_index(
        "ix_screenings_review_paper_latest",
        "screenings",
        ["review_id", "paper_id", sa.text("created_at DESC"), sa.text("id DESC")],
    )
    op.create_table(
        "extractions",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column(
            "paper_id",
            sa.Integer(),
            sa.ForeignKey("papers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("field", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=True),
        sa.Column("evidence_quote", sa.Text(), nullable=True),
        sa.Column("evidence_page", sa.Integer(), nullable=True),
        sa.Column("evidence_ordinal", sa.Integer(), nullable=True),
        sa.Column("chunker_version", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "field IN ('paper_type', 'method', 'dataset', 'task', 'main_findings', 'limitations')",
            name="ck_extractions_field",
        ),
        sa.CheckConstraint(
            "status IN ('found', 'not_reported', 'missing')", name="ck_extractions_status"
        ),
    )
    op.create_index(
        "ix_extractions_paper_field_latest",
        "extractions",
        ["paper_id", "field", sa.text("created_at DESC"), sa.text("id DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_extractions_paper_field_latest", table_name="extractions")
    op.drop_table("extractions")
    op.drop_index("ix_screenings_review_paper_latest", table_name="screenings")
    op.drop_table("screenings")
