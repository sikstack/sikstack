"""sign-up mail: email verifications, the day's mail counters, held Feedback alerts

Revision ID: 0023_signup_mail
Revises: 0022_design_names_and_frames
Create Date: 2026-12-02 00:00:00

Three tables for open sign-up (``server.verification``, ``server.feedback.notify``,
``server.daily_mail``):

* ``email_verifications``: one row per verification code mailed to an account
  (``CASCADE``): the sha256 of its code (unique), why it was sent (``signup`` or
  ``resend``), when it was made, when it stops working and when it was used. An account
  is verified once one of its rows is used. Indexed by account.
* ``mail_counts``: one counter per scope and UTC day (key ``(scope, day)``): the day's
  mail budget (``all``), each org's Feedback alerts (``feedback:<org id>``) and the daily
  job's markers (``job:<kind>``).
* ``mail_held``: one row per Feedback event past its org's daily alert cap, keyed by the
  event (``CASCADE``), with its org (``CASCADE``) and day, until the daily digest mails it.

No CHECK constraints: value checks are app-layer, the repo's convention.

Downgrade drops the three tables.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0023_signup_mail"
down_revision: str | None = "0022_design_names_and_frames"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def _now() -> sa.Column:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("CURRENT_TIMESTAMP"),
    )


def upgrade() -> None:
    """Create ``email_verifications``, ``mail_counts`` and ``mail_held``."""

    op.create_table(
        "email_verifications",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        _now(),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_verifications")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_email_verifications_token_hash")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_email_verifications_user_id_users"),
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_email_verifications_user_id", "email_verifications", ["user_id"])

    op.create_table(
        "mail_counts",
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.PrimaryKeyConstraint("scope", "day", name=op.f("pk_mail_counts")),
    )

    op.create_table(
        "mail_held",
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        _now(),
        sa.PrimaryKeyConstraint("event_id", name=op.f("pk_mail_held")),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["feedback_events.id"],
            name=op.f("fk_mail_held_event_id_feedback_events"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_mail_held_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_mail_held_day", "mail_held", ["day"])


def downgrade() -> None:
    """Drop the three tables."""

    op.drop_index("ix_mail_held_day", table_name="mail_held")
    op.drop_table("mail_held")
    op.drop_table("mail_counts")
    op.drop_index("ix_email_verifications_user_id", table_name="email_verifications")
    op.drop_table("email_verifications")
