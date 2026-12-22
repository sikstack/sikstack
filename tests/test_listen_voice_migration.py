"""``0027_listen_voice`` on a database that holds listening positions already. Postgres-gated.

The revision adds ``listen_positions.voice``, nullable: a row written before it reads
null there (the default pick) and keeps its speed and place. Downgrade drops the column
and keeps every row; upgrading again adds it back, null.

Runs on a scratch database (the fixture of ``test_verification_backfill``), brought to
``0026`` and seeded with a raw row as the code before the revision writes it.
"""

from __future__ import annotations

from sqlalchemy import text

from tests.test_verification_backfill import Db, db  # noqa: F401 - the fixture

BEFORE = "0026_key_made_by"


def _columns(dbx: Db) -> set[str]:
    with dbx.engine.connect() as conn:
        return set(conn.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'listen_positions'"
        )).scalars())


def test_voice_is_added_null_and_dropped_keeping_the_rows(db: Db):
    db.upgrade(BEFORE)
    seeded = db.seed("active")
    with db.engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO listen_positions (user_id, tenant_id, kind, project, item, from_chapter, "
                "lang, seconds, speed, follow, kept) "
                "VALUES (:u, :t, 'doc', 'lab', '2026-01-01-talk', '', 'en', 12, 1.5, true, false)"
            ),
            {"u": seeded.user_id, "t": seeded.org_id},
        )
    assert "voice" not in _columns(db)

    db.upgrade()
    assert "voice" in _columns(db)
    with db.engine.connect() as conn:
        row = conn.execute(text(
            "SELECT voice, speed, seconds FROM listen_positions WHERE user_id = :u"),
            {"u": seeded.user_id}).one()
    assert (row.voice, row.speed, row.seconds) == (None, 1.5, 12)
    with db.engine.begin() as conn:
        conn.execute(text("UPDATE listen_positions SET voice = 'libra-sam' WHERE user_id = :u"),
                     {"u": seeded.user_id})

    db.downgrade(BEFORE)
    assert "voice" not in _columns(db)
    with db.engine.connect() as conn:
        assert conn.execute(text(
            "SELECT count(*) FROM listen_positions WHERE user_id = :u"), {"u": seeded.user_id}
        ).scalar_one() == 1

    db.upgrade()
    with db.engine.connect() as conn:
        assert conn.execute(text(
            "SELECT voice FROM listen_positions WHERE user_id = :u"), {"u": seeded.user_id}
        ).scalar_one() is None
