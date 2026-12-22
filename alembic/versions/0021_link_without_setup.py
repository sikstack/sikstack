"""link without setup: an install with no email, a sign-in's kind and target

Revision ID: 0021_link_without_setup
Revises: 0020_feedback_states
Create Date: 2026-11-30 00:00:00

``/sikstack:link`` registers the install itself (``server.installs_api``), so:

* ``installs.email`` becomes nullable: an install a link registered has no setup email.
* ``install_sign_ins.kind`` (text, not null, default ``'link'``): the command that
  started the code, ``link`` or ``design`` (an app-layer check, the repo's convention;
  no CHECK, as ``state``).
* ``install_sign_ins.target_project_id`` (uuid, null): the project the command's
  address named. No foreign key on purpose: a start is unauthenticated and must not
  tell its caller whether a project exists, so any well-formed id is stored, and an
  unknown or later-deleted one reads ``no-access`` on the connect page.

Downgrade drops the two columns and makes ``installs.email`` not null again, first
filling every null email with ``''`` (the old code shows an empty setup email), so a
rollback never refuses on installs a link registered.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0021_link_without_setup"
down_revision: str | None = "0020_feedback_states"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    """Nullable ``installs.email``; ``install_sign_ins.kind`` and ``target_project_id``."""

    op.alter_column("installs", "email", existing_type=sa.Text(), nullable=True)
    op.add_column(
        "install_sign_ins",
        sa.Column("kind", sa.Text(), nullable=False, server_default=sa.text("'link'")),
    )
    op.add_column(
        "install_sign_ins",
        sa.Column("target_project_id", sa.UUID(), nullable=True),
    )


def downgrade() -> None:
    """Drop the two columns; fill null emails with ``''`` and make the column not null."""

    op.drop_column("install_sign_ins", "target_project_id")
    op.drop_column("install_sign_ins", "kind")
    op.execute(sa.text("UPDATE installs SET email = '' WHERE email IS NULL"))
    op.alter_column("installs", "email", existing_type=sa.Text(), nullable=False)
