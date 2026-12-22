"""feedback sources: a workspace also reads another project's feedback, by the owner's act

Revision ID: 0025_feedback_sources
Revises: 0024_verified_at_upgrade
Create Date: 2026-12-03 00:00:00

One table, ``feedback_sources``: one row per (project, source project) pair, read by
``server.feedback_sources``:

* ``project_id``: the project whose workspace reads (``CASCADE``).
* ``source_project_id``: the project whose feedback it also reads (``CASCADE``).
* ``added_by``: the owner who added it (``SET NULL`` when the account goes).
* ``created_at``.

Both projects are one org's, and only that org's owner adds or removes a row (an app-layer
check, the repo's convention). No row: a workspace reads its own project's feedback only,
as before this revision. Nothing is backfilled.

One column on ``feedback_triage``, ``agenda_project_id`` (``SET NULL``, indexed): the
project whose workspace filed the piece, so that only that workspace's sync moves or
resolves its Filed row (a source's piece can be named by two workspaces). NULL reads the
piece's own project, which every row before this revision is, so nothing is backfilled.

Downgrade drops the column and the table (every source is gone; each workspace reads its
own project only, and its own project's workspace owns every row again).
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0025_feedback_sources"
down_revision: str | None = "0024_verified_at_upgrade"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    """Create ``feedback_sources`` and add ``feedback_triage.agenda_project_id``."""

    op.create_table(
        "feedback_sources",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("source_project_id", sa.UUID(), nullable=False),
        sa.Column("added_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_feedback_sources_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_project_id"],
            ["projects.id"],
            name=op.f("fk_feedback_sources_source_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["added_by"],
            ["users.id"],
            name=op.f("fk_feedback_sources_added_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint(
            "project_id", "source_project_id", name=op.f("pk_feedback_sources")
        ),
    )
    op.create_index(
        "ix_feedback_sources_source_project_id", "feedback_sources", ["source_project_id"]
    )
    op.add_column("feedback_triage", sa.Column("agenda_project_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_feedback_triage_agenda_project_id_projects"),
        "feedback_triage",
        "projects",
        ["agenda_project_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_feedback_triage_agenda_project_id", "feedback_triage", ["agenda_project_id"]
    )


def downgrade() -> None:
    """Drop ``feedback_triage.agenda_project_id`` and ``feedback_sources``."""

    op.drop_index("ix_feedback_triage_agenda_project_id", table_name="feedback_triage")
    op.drop_constraint(
        op.f("fk_feedback_triage_agenda_project_id_projects"),
        "feedback_triage",
        type_="foreignkey",
    )
    op.drop_column("feedback_triage", "agenda_project_id")
    op.drop_index("ix_feedback_sources_source_project_id", table_name="feedback_sources")
    op.drop_table("feedback_sources")
