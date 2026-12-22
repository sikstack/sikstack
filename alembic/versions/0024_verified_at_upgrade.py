"""verified at upgrade: accounts approved when sign-up mail arrives count as verified

Revision ID: 0024_verified_at_upgrade
Revises: 0023_signup_mail
Create Date: 2026-12-03 00:00:00

Invites are gated on a verified address (``server.verification``, ``server.orgs_api``),
and ``0023`` made ``email_verifications`` empty. So every account that could invite the
moment before would get a 403 ``unverified`` after. This revision gives each account that
is ``approved`` when it runs one used row, with no mail: the shape
``verification.mark_verified`` writes (a random ``token_hash`` no code maps to,
``created_at = expires_at = used_at = now``), with reason ``migration``. An account that
already holds a used row gets none.

Not backfilled:

* ``waitlisted``: its sign-up sent no link; once approved it verifies from Members by a
  resend link.
* ``suspended``: it could not invite at the upgrade (no session at all), and invites mail
  strangers, so once unsuspended it proves its address by a resend link first.

Downgrade deletes the rows this revision wrote (reason ``migration``); an upgrade again
backfills whatever is ``approved`` and unverified then.
"""

import hashlib
import secrets
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0024_verified_at_upgrade"
down_revision: str | None = "0023_signup_mail"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

REASON = "migration"


def upgrade() -> None:
    """One used ``email_verifications`` row for each approved, unverified account."""

    bind = op.get_bind()
    ids = (
        bind.execute(
            sa.text(
                "SELECT u.id FROM users u WHERE u.status = 'approved' AND NOT EXISTS ("
                "SELECT 1 FROM email_verifications v "
                "WHERE v.user_id = u.id AND v.used_at IS NOT NULL) ORDER BY u.id"
            )
        )
        .scalars()
        .all()
    )
    now = datetime.now(UTC)
    insert = sa.text(
        "INSERT INTO email_verifications "
        "(id, user_id, token_hash, reason, created_at, expires_at, used_at) "
        "VALUES (:id, :user_id, :token_hash, :reason, :now, :now, :now)"
    )
    for user_id in ids:
        bind.execute(
            insert,
            {
                "id": uuid4(),
                "user_id": user_id,
                "token_hash": hashlib.sha256(secrets.token_urlsafe(32).encode()).hexdigest(),
                "reason": REASON,
                "now": now,
            },
        )
    print(f"0024: {len(ids)} approved account(s) counted as verified", flush=True)


def downgrade() -> None:
    """Delete the rows the upgrade wrote."""

    op.execute(sa.text(f"DELETE FROM email_verifications WHERE reason = '{REASON}'"))
