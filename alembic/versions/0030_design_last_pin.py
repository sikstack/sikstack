"""design last pin: a build keeps the last pin number it gave

Revision ID: 0030_design_last_pin
Revises: 0029_design_revises
Create Date: 2026-12-10 00:00:00

Pins travel with their note (``server.design.notes``): the host gives a note's pins their numbers
when it stores the note, under the build row's lock, next after the build's last. One column on
``design_builds``: ``last_pin`` (integer, not null, default 0), the last pin number given on the
build, so a number is never given again after the note that held it is removed. Backfilled from
each build's highest pin (``design_pins.n``), 0 for a build with none.

An earlier ``0028`` added this column itself, so a database that ran it already has the column, with
values set: the column is added only when missing, and the backfill keeps the greater of the stored value
and the build's highest pin.

A column with a server default and an ``UPDATE``: the old code never names it. Downgrade drops it.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0030_design_last_pin"
down_revision: str | None = "0029_design_revises"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    """Add ``design_builds.last_pin`` when missing; raise it to each build's highest pin number."""

    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("design_builds")}
    if "last_pin" not in columns:
        op.add_column(
            "design_builds", sa.Column("last_pin", sa.Integer(), nullable=False, server_default=sa.text("0"))
        )
    op.execute(
        "UPDATE design_builds AS b SET last_pin = p.top "
        "FROM (SELECT build_id, max(n) AS top FROM design_pins GROUP BY build_id) AS p "
        "WHERE p.build_id = b.id AND p.top > b.last_pin"
    )


def downgrade() -> None:
    """Drop ``design_builds.last_pin``."""

    op.drop_column("design_builds", "last_pin")
