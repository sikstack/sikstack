"""listen voice: the listener's pick of voice, beside speed

Revision ID: 0027_listen_voice
Revises: 0026_key_made_by
Create Date: 2026-12-04 00:00:00

One nullable column on ``listen_positions``:

* ``voice``: the voice the listener picked (``server.config.listen_voices``), riding on
  every position row as ``speed`` and ``follow`` do; the newest row is the listener's
  preference (``server/listen_api.py``). Null until a pick is saved, and null reads as
  the default pick, so every existing row keeps working unchanged and the old code,
  which never names the column, inserts as before.

Downgrade drops the column; every listener reads the default pick again.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0027_listen_voice"
down_revision: str | None = "0026_key_made_by"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    """Add ``listen_positions.voice`` (nullable: null is the default pick)."""

    op.add_column("listen_positions", sa.Column("voice", sa.Text(), nullable=True))


def downgrade() -> None:
    """Drop ``listen_positions.voice``."""

    op.drop_column("listen_positions", "voice")
