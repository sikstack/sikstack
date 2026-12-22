"""Accounts that exist when ``0023`` runs keep their invites. Postgres-gated.

Invites are gated on a verified address (``server.verification``, ``server.orgs_api``),
and ``0023_signup_mail`` creates ``email_verifications``. An account that is
``approved`` when it runs counts as verified, with no mail: it gets one used row
(reason ``migration``), the shape ``verification.mark_verified`` writes. Nothing else
is backfilled:

- a ``waitlisted`` account stays unverified: it verifies once approved, from Members
  (its sign-up sent no link, and approval sends none);
- a ``suspended`` account stays unverified: it could not invite at the upgrade (no
  session at all), and invites mail strangers, so once unsuspended it proves its
  address by a resend link first;
- an account made after the upgrade still needs its link.

Each test seeds a scratch database at ``0022`` with raw rows (a pre-0023 database:
accounts, their orgs and their memberships), upgrades it to head, and asks the API.

Runs only with ``KB_TEST_DATABASE_URL`` set, like the other
accounts suites; ``smtplib`` is never reached (the send is monkeypatched).
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text

_RAW_DSN = os.environ.get("KB_TEST_DATABASE_URL")
SMTP_ENV = ("KB_SMTP_HOST", "KB_SMTP_PORT", "KB_SMTP_USER", "KB_SMTP_PASSWORD", "KB_SMTP_FROM")
PASSWORD = "hunter2pass"
BEFORE = "0022_design_names_and_frames"
# The revision under the backfill (0024): downgrading to it takes back only the backfill,
# whatever revisions come after.
UNDER_BACKFILL = "0023_signup_mail"
VERIFY_LINK = re.compile(r"https://kb\.example\.com/verify\?code=(\S+)")
INVITE_LINK = re.compile(r"https://kb\.example\.com/invite\?code=(\S+)")


@dataclass
class Seeded:
    email: str
    user_id: UUID
    org_id: UUID


@dataclass
class Db:
    url: str
    engine: object
    cfg: object

    def upgrade(self, rev: str = "head") -> None:
        from alembic import command

        command.upgrade(self.cfg, rev)

    def downgrade(self, rev: str) -> None:
        from alembic import command

        command.downgrade(self.cfg, rev)

    def seed(self, status: str) -> Seeded:
        """One account in ``status`` that owns one org, written as raw rows at ``0022``."""

        from server.accounts.security import hash_password

        user_id, org_id = uuid4(), uuid4()
        email = f"upgrade-{status}-{uuid4().hex}@example.com"
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, email, password_hash, status) "
                    "VALUES (:id, :e, :p, :s)"
                ),
                {"id": user_id, "e": email, "p": hash_password(PASSWORD), "s": status},
            )
            conn.execute(
                text("INSERT INTO tenants (id, name) VALUES (:id, 'Before')"), {"id": org_id}
            )
            conn.execute(
                text(
                    "INSERT INTO tenant_members (id, tenant_id, user_id, role) "
                    "VALUES (:id, :t, :u, 'owner')"
                ),
                {"id": uuid4(), "t": org_id, "u": user_id},
            )
            conn.execute(
                text("INSERT INTO projects (id, tenant_id, name) VALUES (:id, :t, 'default')"),
                {"id": uuid4(), "t": org_id},
            )
        return Seeded(email=email, user_id=user_id, org_id=org_id)

    def rows(self, user_id: UUID) -> list[tuple[str, bool]]:
        """The account's verification rows: ``(reason, used)``."""

        with self.engine.connect() as conn:
            return [
                (reason, used)
                for reason, used in conn.execute(
                    text(
                        "SELECT reason, used_at IS NOT NULL FROM email_verifications "
                        "WHERE user_id = :u ORDER BY created_at"
                    ),
                    {"u": user_id},
                )
            ]


@pytest.fixture
def db(monkeypatch) -> Iterator[Db]:
    """A fresh scratch database at ``0022``, dropped after the test."""

    if not _RAW_DSN:
        pytest.skip("set KB_TEST_DATABASE_URL to a disposable Postgres to run the migration test")
    ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    if not ini.is_file():
        pytest.skip("no alembic/ here (the plugin template ships none)")
    from alembic.config import Config

    base = make_url(_RAW_DSN).set(drivername="postgresql+psycopg")
    name = f"kb_vbf_{uuid4().hex[:10]}"
    admin = create_engine(base.render_as_string(hide_password=False), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    except Exception as exc:  # pragma: no cover - environment dependent
        admin.dispose()
        pytest.skip(f"cannot create a scratch database: {exc}")
    url = base.set(database=name).render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", url)
    engine = create_engine(url)
    found = Db(url=url, engine=engine, cfg=Config(str(ini)))
    try:
        found.upgrade(BEFORE)
        yield found
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def api(db, tmp_path, monkeypatch):
    """A factory: a TestClient on the scratch database, SMTP configured but faked."""

    (tmp_path / "docs").mkdir()
    monkeypatch.setenv("KB_ROOT", str(tmp_path))
    monkeypatch.setenv("KB_DB_PATH", str(tmp_path / "data" / "kb.sqlite3"))
    monkeypatch.setenv("KB_AUTH_RATE_LIMIT", "0")
    monkeypatch.delenv("KB_SIGNUP_WAITLIST", raising=False)
    monkeypatch.delenv("KB_OPERATOR_EMAIL", raising=False)
    for name in SMTP_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("KB_SMTP_HOST", "smtp.invalid")
    monkeypatch.setenv("KB_SMTP_FROM", "hi@example.com")
    monkeypatch.setenv("KB_PUBLIC_BASE_URL", "https://kb.example.com")

    import server.api_auth as api_auth
    import server.feedback.notify as notify
    import server.persistence.engine as engine_mod

    sent: list = []
    monkeypatch.setattr(notify, "send_message", lambda message: sent.append(message))

    clients: list[TestClient] = []

    def stop() -> None:
        while clients:
            clients.pop().__exit__(None, None, None)

    def start() -> TestClient:
        """Start the API, stopping the one before (a restart)."""

        stop()
        engine_mod._engine = None
        engine_mod._session_maker = None
        api_auth._tenant_one_cache = None
        from server.main import app

        client = TestClient(app)
        client.__enter__()
        client.sent = sent  # type: ignore[attr-defined]
        clients.append(client)
        return client

    yield start

    stop()
    api_auth._tenant_one_cache = None
    engine_mod._engine = None
    engine_mod._session_maker = None


def _login(client, email: str) -> dict:
    res = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _verified(client, headers: dict) -> bool:
    res = client.get("/auth/me", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["user"]["email_verified"]


def _invite(client, headers: dict, org_id) -> object:
    return client.post(
        "/app/invites",
        json={"email": f"upgrade-guest-{uuid4().hex}@example.com"},
        headers={**headers, "X-Sikstack-Org": str(org_id)},
    )


def _verify_mails(client) -> list:
    return [m for m in client.sent if VERIFY_LINK.search(m.get_content())]


def test_a_an_approved_account_at_the_upgrade_invites_with_no_mail(db, api):
    """(a) Approved before ``0023``: verified after it, and its invite goes, no link mailed."""

    owner = db.seed("approved")
    db.upgrade()

    client = api()
    h = _login(client, owner.email)
    res = _invite(client, h, owner.org_id)
    assert res.status_code == 201, res.text
    assert _verified(client, h) is True
    assert db.rows(owner.user_id) == [("migration", True)]
    assert _verify_mails(client) == []
    assert len(client.sent) == 1 and INVITE_LINK.search(client.sent[0].get_content())
    # Already verified: a resend mails nothing.
    again = client.post("/auth/verify/resend", headers=h)
    assert again.status_code == 200 and again.json() == {"status": "verified"}
    assert _verify_mails(client) == []


def test_b_a_waitlisted_account_at_the_upgrade_stays_unverified(db, api):
    """(b) Waitlisted at ``0023``: no row; once approved it signs in unverified, its
    invite is refused, and it verifies from Members by a resend link once approved."""

    from server import waitlist

    waiting = db.seed("waitlisted")
    approved = db.seed("approved")
    db.upgrade()
    assert db.rows(waiting.user_id) == []
    assert db.rows(approved.user_id) == [("migration", True)]

    client = api()
    assert client.portal.call(waitlist.approve, waiting.email) == 0
    h = _login(client, waiting.email)
    assert _verified(client, h) is False
    refused = _invite(client, h, waiting.org_id)
    assert refused.status_code == 403 and refused.json()["reason"] == "unverified"

    client.sent.clear()
    assert client.post("/auth/verify/resend", headers=h).status_code == 202
    (mail,) = _verify_mails(client)
    code = VERIFY_LINK.search(mail.get_content()).group(1)
    assert client.post("/auth/verify", json={"code": code}).status_code == 200
    assert _verified(client, h) is True
    assert _invite(client, h, waiting.org_id).status_code == 201


def _tables(db: Db) -> int:
    with db.engine.connect() as conn:
        return conn.execute(
            text("SELECT count(*) FROM pg_tables WHERE tablename = 'email_verifications'")
        ).scalar_one()


def test_c_downgrade_then_upgrade_is_clean(db, api):
    """(c) ``downgrade 0023_signup_mail`` takes back only the backfill's rows; ``upgrade head`` again
    backfills the same accounts, one row each. The same down to ``0022`` (the table goes,
    the accounts stay) and up. An account verified by its link keeps its own row and
    gets none from the backfill. The approved account invites after it all."""

    owner = db.seed("approved")
    waiting = db.seed("waitlisted")
    db.upgrade()
    assert db.rows(owner.user_id) == [("migration", True)]

    db.downgrade(UNDER_BACKFILL)
    assert _tables(db) == 1
    assert db.rows(owner.user_id) == []
    db.upgrade()
    assert db.rows(owner.user_id) == [("migration", True)]
    assert db.rows(waiting.user_id) == []

    db.downgrade(BEFORE)
    assert _tables(db) == 0
    with db.engine.connect() as conn:
        assert conn.execute(
            text("SELECT count(*) FROM users WHERE id IN (:a, :b)"),
            {"a": owner.user_id, "b": waiting.user_id},
        ).scalar_one() == 2
    db.upgrade()
    assert db.rows(owner.user_id) == [("migration", True)]
    assert db.rows(waiting.user_id) == []

    # An account that opened its link before a re-run keeps its row, and only it.
    client = api()
    email = f"upgrade-linked-{uuid4().hex}@example.com"
    res = client.post("/auth/signup", json={"email": email, "password": PASSWORD})
    assert res.status_code == 201, res.text
    (mail,) = [m for m in _verify_mails(client) if m["To"] == email]
    code = VERIFY_LINK.search(mail.get_content()).group(1)
    assert client.post("/auth/verify", json={"code": code}).status_code == 200
    linked = UUID(client.get("/auth/me", headers={
        "Authorization": f"Bearer {res.json()['token']}"}).json()["user"]["id"])
    db.downgrade(UNDER_BACKFILL)
    db.upgrade()
    assert db.rows(linked) == [("signup", True)]
    assert db.rows(owner.user_id) == [("migration", True)]

    h = _login(client, owner.email)
    assert _verified(client, h) is True
    assert _invite(client, h, owner.org_id).status_code == 201


def test_d_an_account_made_after_the_upgrade_needs_its_link(db, api):
    """(d) Signed up after ``0023``: unverified and refused until it opens its link."""

    db.seed("approved")
    db.upgrade()

    client = api()
    email = f"upgrade-new-{uuid4().hex}@example.com"
    res = client.post("/auth/signup", json={"email": email, "password": PASSWORD})
    assert res.status_code == 201, res.text
    h = {"Authorization": f"Bearer {res.json()['token']}"}
    org_id = res.json()["tenant"]["id"]
    assert _verified(client, h) is False
    refused = _invite(client, h, org_id)
    assert refused.status_code == 403 and refused.json()["reason"] == "unverified"
    # A restart grants nothing: the backfill ran once, in the migration.
    client = api()
    assert _verified(client, h) is False
    refused = _invite(client, h, org_id)
    assert refused.status_code == 403 and refused.json()["reason"] == "unverified"

    (mail,) = [m for m in _verify_mails(client) if m["To"] == email]
    code = VERIFY_LINK.search(mail.get_content()).group(1)
    assert client.post("/auth/verify", json={"code": code}).status_code == 200
    assert _verified(client, h) is True
    assert _invite(client, h, org_id).status_code == 201


def test_e_a_suspended_account_at_the_upgrade_stays_unverified(db, api):
    """(e) Suspended at ``0023``: no row. Unsuspended, it signs in unverified and its
    invite is refused until it opens a resend link."""

    from server import suspend

    gone = db.seed("suspended")
    db.upgrade()
    assert db.rows(gone.user_id) == []

    client = api()
    assert client.portal.call(suspend.unsuspend, gone.email) == 0
    h = _login(client, gone.email)
    assert _verified(client, h) is False
    refused = _invite(client, h, gone.org_id)
    assert refused.status_code == 403 and refused.json()["reason"] == "unverified"
