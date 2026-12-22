"""design round metadata: human-readable round title and per-version change summary

Revision ID: 0031_design_round_metadata
Revises: 0030_design_last_pin
Create Date: 2026-12-18 00:00:00

Two nullable columns on ``design_builds``:

- ``title`` (``Text``, nullable): human-readable display title for the design round (trimmed,
  single-line, at most 120 characters; ``NULL`` for legacy or untitled builds).
- ``changes`` (``JSONB``, nullable): per-version changed pages and states relative to the parent
  build this one revises (``{"pages": [...], "states": {...}}``; ``NULL`` on v1 or when no diff
  exists).

Both columns are nullable and checked for existence before adding for idempotency. Legacy rows
preserve ``NULL`` values. Downgrade drops both columns cleanly back to ``0030_design_last_pin``.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0031_design_round_metadata"
down_revision: str | None = "0030_design_last_pin"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    """Add nullable ``design_builds.title`` and ``design_builds.changes`` when missing."""

    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("design_builds")}
    if "title" not in columns:
        op.add_column("design_builds", sa.Column("title", sa.Text(), nullable=True))
    if "changes" not in columns:
        op.add_column(
            "design_builds",
            sa.Column("changes", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        )


def downgrade() -> None:
    """Drop ``design_builds.changes`` and ``design_builds.title``."""

    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("design_builds")}
    if "changes" in columns:
        op.drop_column("design_builds", "changes")
    if "title" in columns:
        op.drop_column("design_builds", "title")
