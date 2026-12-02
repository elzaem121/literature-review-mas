"""Add nullable `section_title` and `section_role` columns to `chunks` for v2 chunking.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chunks", sa.Column("section_title", sa.Text(), nullable=True))
    op.add_column("chunks", sa.Column("section_role", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("chunks", "section_role")
    op.drop_column("chunks", "section_title")
