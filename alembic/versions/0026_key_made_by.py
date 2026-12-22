"""key made_by: the account that made each API key

Revision ID: 0026_key_made_by
Revises: 0025_feedback_sources
Create Date: 2026-12-03 00:00:00

One nullable column on ``project_credentials``:

* ``made_by``: the account that made the key (the Keys pages' caller, or the approver of
  the connect-page code whose poll minted it). A key with a maker resolves only while its
  maker is a member of the key's org (``server.api_auth``); a removal or a leave revokes
  the leaver's keys in that org (``server.orgs_api``). ``SET NULL`` when the account is
  deleted (``server.account_deletion`` revokes its keys first). Indexed: a leave, a
  removal and an account's delete each find one account's keys.

The backfill sets ``made_by`` on each key a connect-page code minted, from the code's
``install_sign_ins.decided_by``: the key of a delivered code is the one with the code's
key name (``sikstack link (<repo>)``, ``sikstack design-link (<repo>)`` or ``sikstack
library (<repo>)``, cut to 200 characters), the code's project (link and design-link,
``workspace`` scope) or its org with no project (library, ``full`` scope), and a
``created_at`` equal to the code's ``delivered_at`` (both are set from one clock reading
in the poll's transaction; ``server.installs_api``, ``server.suspend`` match keys the
same way). Keys made on a Keys page before this revision left no record of who made
them and stay NULL: they read as made before makers were recorded, resolve as before,
and an owner can revoke them.

Before this revision a leave revoked nothing, so a backfilled key's approver may have
left the key's org already. The same upgrade revokes each such key (``revoked_at``, the
upgrade's time), as a leave from now on does: it reads Revoked on the Keys pages and a
re-invite of that account never revives it. A key whose approver is still a member stays
live.

Downgrade drops the column; a key revoked here stays revoked, and upgrading again
backfills the same keys again.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0026_key_made_by"
down_revision: str | None = "0025_feedback_sources"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    """Add ``project_credentials.made_by``, backfill it for connect-page keys, and revoke
    the backfilled keys whose maker had already left the key's org."""

    op.add_column("project_credentials", sa.Column("made_by", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_project_credentials_made_by_users"),
        "project_credentials",
        "users",
        ["made_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_project_credentials_made_by", "project_credentials", ["made_by"], unique=False
    )
    bind = op.get_bind()
    workspace = bind.execute(
        sa.text(
            """
            UPDATE project_credentials c
            SET made_by = s.decided_by
            FROM install_sign_ins s
            WHERE s.kind IN ('link', 'design')
              AND s.decided_by IS NOT NULL
              AND s.delivered_at IS NOT NULL
              AND s.project_id IS NOT NULL
              AND c.made_by IS NULL
              AND c.project_id = s.project_id
              AND c.scope = 'workspace'
              AND c.created_at = s.delivered_at
              AND c.name = LEFT(
                  CASE s.kind WHEN 'design' THEN 'sikstack design-link' ELSE 'sikstack link' END
                  || ' (' || s.repo_name || ')',
                  200
              )
            """
        )
    ).rowcount
    library = bind.execute(
        sa.text(
            """
            UPDATE project_credentials c
            SET made_by = s.decided_by
            FROM install_sign_ins s
            WHERE s.kind = 'library'
              AND s.decided_by IS NOT NULL
              AND s.delivered_at IS NOT NULL
              AND s.tenant_id IS NOT NULL
              AND c.made_by IS NULL
              AND c.tenant_id = s.tenant_id
              AND c.project_id IS NULL
              AND c.scope = 'full'
              AND c.created_at = s.delivered_at
              AND c.name = LEFT('sikstack library (' || s.repo_name || ')', 200)
            """
        )
    ).rowcount
    # Only backfilled keys have a maker yet; revoke each whose maker is out of its org.
    departed = bind.execute(
        sa.text(
            """
            UPDATE project_credentials c
            SET revoked_at = now()
            WHERE c.made_by IS NOT NULL
              AND c.revoked_at IS NULL
              AND NOT EXISTS (
                  SELECT 1 FROM tenant_members m
                  WHERE m.tenant_id = c.tenant_id AND m.user_id = c.made_by
              )
            """
        )
    ).rowcount
    print(
        f"0026: {workspace} link/design-link key(s) and {library} library key(s) given their maker; "
        f"{departed} of them revoked, their maker no longer in the key's org",
        flush=True,
    )


def downgrade() -> None:
    """Drop ``project_credentials.made_by``."""

    op.drop_index("ix_project_credentials_made_by", table_name="project_credentials")
    op.drop_constraint(
        op.f("fk_project_credentials_made_by_users"), "project_credentials", type_="foreignkey"
    )
    op.drop_column("project_credentials", "made_by")
