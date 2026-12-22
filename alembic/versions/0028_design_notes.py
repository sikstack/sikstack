"""design notes: reviewers' pins and plain-text notes on a design build

Revision ID: 0028_design_notes
Revises: 0027_listen_voice
Create Date: 2026-12-10 00:00:00

Two new tables, both ``CASCADE`` with their build (``server.design.notes``):

* ``design_pins``: one row per pin a reviewer placed on a build, keyed by ``(build_id, n)``:
  ``n`` is the pin's number, the build's own and given by the server when the pin is placed
  (``@N`` in a note), so two reviewers pinning at once never share one; the page ``entry`` and
  ``state`` (null on a page without states) it was placed on; the element it marks
  (``anchor``, JSONB: a CSS path and, optionally, the element's opening words); who placed it
  (``writer``); when.
* ``design_notes``: one row per note: a random id; the build; the author, a member
  (``author_user_id``, ``users``, ``SET NULL`` so a deleted account's notes stay with their
  name) or a share-link visitor (``guest`` true, no user); ``author_name`` (the member's short
  name, or the name the visitor typed); ``writer`` (``u:<user>`` or ``g:<random>``, whose the
  note is); the plain ``text``; when. Indexed by build and time (the read).

Only new tables: the old code never names them. Downgrade drops both.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0028_design_notes"
down_revision: str | None = "0027_listen_voice"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    """Create ``design_pins`` and ``design_notes``."""

    op.create_table(
        "design_pins",
        sa.Column("build_id", sa.Text(), nullable=False),
        sa.Column("n", sa.Integer(), nullable=False),
        sa.Column("entry", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=True),
        sa.Column("anchor", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("writer", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.PrimaryKeyConstraint("build_id", "n", name=op.f("pk_design_pins")),
        sa.ForeignKeyConstraint(
            ["build_id"],
            ["design_builds.id"],
            name=op.f("fk_design_pins_build_id_design_builds"),
            ondelete="CASCADE",
        ),
    )
    op.create_table(
        "design_notes",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("build_id", sa.Text(), nullable=False),
        sa.Column("author_user_id", sa.UUID(), nullable=True),
        sa.Column("author_name", sa.Text(), nullable=False),
        sa.Column("guest", sa.Boolean(), nullable=False),
        sa.Column("writer", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_design_notes")),
        sa.ForeignKeyConstraint(
            ["build_id"],
            ["design_builds.id"],
            name=op.f("fk_design_notes_build_id_design_builds"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["author_user_id"],
            ["users.id"],
            name=op.f("fk_design_notes_author_user_id_users"),
            ondelete="SET NULL",
        ),
    )
    op.create_index("ix_design_notes_build_id_created_at", "design_notes", ["build_id", "created_at"])


def downgrade() -> None:
    """Drop ``design_notes`` and ``design_pins``."""

    op.drop_index("ix_design_notes_build_id_created_at", table_name="design_notes")
    op.drop_table("design_notes")
    op.drop_table("design_pins")
