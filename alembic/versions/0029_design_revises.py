"""design revises: a design build names the build it is the next version of

Revision ID: 0029_design_revises
Revises: 0028_design_notes
Create Date: 2026-12-10 00:00:00

One nullable column on ``design_builds``: ``revises``, the id of the build this one revises (the
publish after feedback is the next version of the build it names), or null for a first version.
A foreign key to ``design_builds.id`` with ``ON DELETE SET NULL``: deleting an earlier build (by
hand, or pruned by retention) leaves its next version without one, never a dangling id. The same
project is the upload's rule (``server.design_api``: a ``revises`` that is no build of the
publishing project is refused), since a build's project never changes. Indexed, so a build's
next version (``WHERE revises = <id>``) and the delete's ``SET NULL`` read an index.

Only a nullable column and an index: the old code never names them. Downgrade drops both.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0029_design_revises"
down_revision: str | None = "0028_design_notes"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    """Add ``design_builds.revises`` with its foreign key and index."""

    op.add_column("design_builds", sa.Column("revises", sa.Text(), nullable=True))
    op.create_foreign_key(
        op.f("fk_design_builds_revises_design_builds"),
        "design_builds",
        "design_builds",
        ["revises"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_design_builds_revises", "design_builds", ["revises"])


def downgrade() -> None:
    """Drop ``design_builds.revises``, its index and its foreign key."""

    op.drop_index("ix_design_builds_revises", table_name="design_builds")
    op.drop_constraint(op.f("fk_design_builds_revises_design_builds"), "design_builds", type_="foreignkey")
    op.drop_column("design_builds", "revises")
