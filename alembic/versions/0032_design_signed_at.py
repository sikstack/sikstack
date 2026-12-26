"""a design build's sign-off mark

Revision ID: 0032_design_signed_at
Revises: 0031_design_round_metadata
Create Date: 2026-12-25 00:00:00

``design_builds.signed_at`` (``timestamptz``, nullable): when the operator's sign-off marked the build.
Retention keeps a marked build and does not count it (``server.design.store.prunable``). Every build
stored before this one is ``NULL``: not signed. The copy of the API that still serves during the deploy
never names the column.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0032_design_signed_at"
down_revision: str | None = "0031_design_round_metadata"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    """Add the nullable ``design_builds.signed_at`` when missing."""

    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("design_builds")}
    if "signed_at" not in columns:
        op.add_column("design_builds", sa.Column("signed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    """Drop ``design_builds.signed_at``: which builds were signed is lost."""

    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("design_builds")}
    if "signed_at" in columns:
        op.drop_column("design_builds", "signed_at")
