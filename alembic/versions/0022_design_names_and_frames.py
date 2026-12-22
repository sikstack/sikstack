"""design names and frames: a build's friendly name, the viewer's frame sessions

Revision ID: 0022_design_names_and_frames
Revises: 0021_link_without_setup
Create Date: 2026-12-01 00:00:00

Design builds move to the user-pages domain (``KB_DESIGN_PAGES_ORIGIN``), where each is
reached at a friendly name and framed in the members' viewer through a cookie-less host:

* ``design_builds.name`` (text, not null, unique ``uq_design_builds_name``): the build's
  one label there, ``<word>-<word>-<6 [a-z0-9]>`` (``server.design.names``). Every
  existing build is given one here, each distinct, before the column turns not null.
* ``design_frame_sessions``: one row per frame session (``server.design.sessions``): the
  sha256 of its id (``sid_hash``, the key; the id itself is only in the frame's host), the
  build (``CASCADE``) and member (``users``, ``CASCADE``) it was minted for, when it was
  minted and when it ends. Indexed by build (the cascade) and by end (the sweep).

Downgrade drops the table, then the constraint and the column (the old code addresses a
build by its id).
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from server.design import names

# revision identifiers, used by Alembic.
revision: str = "0022_design_names_and_frames"
down_revision: str | None = "0021_link_without_setup"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    """Add and fill ``design_builds.name``; create ``design_frame_sessions``."""

    op.add_column("design_builds", sa.Column("name", sa.Text(), nullable=True))
    bind = op.get_bind()
    ids = bind.execute(sa.text("SELECT id FROM design_builds ORDER BY id")).scalars().all()
    given: set[str] = set()
    for build_id in ids:
        name = names.new_name()
        while name in given:
            name = names.new_name()
        given.add(name)
        bind.execute(
            sa.text("UPDATE design_builds SET name = :name WHERE id = :id"), {"name": name, "id": build_id}
        )
    op.alter_column("design_builds", "name", existing_type=sa.Text(), nullable=False)
    op.create_unique_constraint(op.f("uq_design_builds_name"), "design_builds", ["name"])

    op.create_table(
        "design_frame_sessions",
        sa.Column("sid_hash", sa.Text(), nullable=False),
        sa.Column("build_id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("sid_hash", name=op.f("pk_design_frame_sessions")),
        sa.ForeignKeyConstraint(
            ["build_id"],
            ["design_builds.id"],
            name=op.f("fk_design_frame_sessions_build_id_design_builds"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_design_frame_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_design_frame_sessions_build_id", "design_frame_sessions", ["build_id"])
    op.create_index("ix_design_frame_sessions_expires_at", "design_frame_sessions", ["expires_at"])


def downgrade() -> None:
    """Drop ``design_frame_sessions``, then ``design_builds.name``."""

    op.drop_index("ix_design_frame_sessions_expires_at", table_name="design_frame_sessions")
    op.drop_index("ix_design_frame_sessions_build_id", table_name="design_frame_sessions")
    op.drop_table("design_frame_sessions")
    op.drop_constraint(op.f("uq_design_builds_name"), "design_builds", type_="unique")
    op.drop_column("design_builds", "name")
