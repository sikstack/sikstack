"""Open sign-up, safely: the verification mail, the invite gate, the mail caps and the
daily job. Postgres-gated.

- Sign-up (the waitlist off) mails one verification link; the link marks the account
  verified once, and a used, expired or wrong code gets one plain refusal.
- An unverified account's invite is a 403 ``unverified``; a verified one invites, at most
  ``INVITES_PER_HOUR`` an hour and ``INVITES_PER_DAY`` a day. Resends are capped a day.
- Feedback alerts: the first ``FEEDBACK_ALERTS_PER_DAY`` per org a day go at once, the rest
  in one digest from the daily job.
- ``notify.send_message`` keeps one UTC-day budget: past ``BUDGET_SOFT`` only priority
  mails go, at ``BUDGET_HARD`` none.
- ``python -m server.waitlist approve --all``; the daily sign-up count mail.
- Migration ``0023`` upgrades and downgrades on a scratch database.

Runs only with ``KB_TEST_DATABASE_URL`` set. ``smtplib`` is never
reached: ``send_message`` is faked, or its delivery step (``notify._deliver``) is.
"""

from __future__ import annotations

import logging
import os
import random
import re
from datetime import UTC, date, datetime, time, timedelta
from email.message import EmailMessage
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text

_RAW_DSN = os.environ.get("KB_TEST_DATABASE_URL")
SMTP_ENV = ("KB_SMTP_HOST", "KB_SMTP_PORT", "KB_SMTP_USER", "KB_SMTP_PASSWORD", "KB_SMTP_FROM")
PASSWORD = "hunter2pass"
VERIFY_LINK = re.compile(r"https://kb\.example\.com/verify\?code=(\S+)")
OPERATOR = "ops@example.org"


@pytest.fixture
def kb(tmp_path, monkeypatch):
    """A TestClient on a Postgres accounts plane, SMTP configured but faked."""

    if not _RAW_DSN:
        pytest.skip("set KB_TEST_DATABASE_URL to a disposable Postgres")
    url = (
        make_url(_RAW_DSN)
        .set(drivername="postgresql+psycopg")
        .render_as_string(hide_password=False)
    )
    sync_engine = create_engine(url)
    try:
        with sync_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - environment dependent
        sync_engine.dispose()
        pytest.skip(f"Postgres at the test DSN is unreachable: {exc}")

    from server.persistence import models  # noqa: F401 - registers the tables
    from server.persistence.base import Base

    Base.metadata.create_all(sync_engine, checkfirst=True)

    (tmp_path / "docs").mkdir()
    monkeypatch.setenv("KB_ROOT", str(tmp_path))
    monkeypatch.setenv("KB_DB_PATH", str(tmp_path / "data" / "kb.sqlite3"))
    monkeypatch.setenv("KB_FEEDBACK_ATTACHMENTS_DIR", str(tmp_path / "attachments"))
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("KB_AUTH_RATE_LIMIT", "0")
    monkeypatch.setenv("KB_DAILY_MAIL_INTERVAL_S", "0")  # the tests run the job by hand
    monkeypatch.delenv("KB_SIGNUP_WAITLIST", raising=False)
    for name in SMTP_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("KB_SMTP_HOST", "smtp.invalid")
    monkeypatch.setenv("KB_SMTP_FROM", "hi@example.com")
    monkeypatch.setenv("KB_OPERATOR_MAIL_TO", OPERATOR)
    monkeypatch.setenv("KB_PUBLIC_BASE_URL", "https://kb.example.com")

    import server.api_auth as api_auth
    import server.feedback.notify as notify
    import server.persistence.engine as engine_mod

    sent: list = []
    real_send = notify.send_message
    monkeypatch.setattr(notify, "send_message", lambda message: sent.append(message))
    engine_mod._engine = None
    engine_mod._session_maker = None
    api_auth._tenant_one_cache = None

    from server.main import app

    with TestClient(app) as client:
        client.sent = sent  # type: ignore[attr-defined]
        client.db = sync_engine  # type: ignore[attr-defined]
        client.real_send = real_send  # type: ignore[attr-defined]
        yield client

    api_auth._tenant_one_cache = None
    engine_mod._engine = None
    engine_mod._session_maker = None
    sync_engine.dispose()


def _email(domain: str = "example.com") -> str:
    return f"signup-{uuid4().hex}@{domain}"


def _signup(client, email: str | None = None) -> dict:
    email = email or _email()
    res = client.post("/auth/signup", json={"email": email, "password": PASSWORD})
    assert res.status_code == 201, res.text
    body = res.json()
    return {
        "email": email,
        "h": {"Authorization": f"Bearer {body['token']}"},
        "org": body["tenant"]["id"],
    }


def _codes(client, email: str) -> list[str]:
    """The verification codes mailed to ``email`` so far, oldest first."""

    return [
        VERIFY_LINK.search(m.get_content()).group(1)
        for m in client.sent
        if m["To"] == email and VERIFY_LINK.search(m.get_content())
    ]


def _verify(client, who: dict) -> None:
    (code,) = _codes(client, who["email"])[-1:]
    res = client.post("/auth/verify", json={"code": code})
    assert res.status_code == 200, res.text


def _sql(client, sql: str, **params):
    with client.db.begin() as conn:
        return conn.execute(text(sql), params)


def _far_day() -> date:
    """A UTC day no other test (or earlier run) used: the daily markers are per day."""

    return date(2200, 1, 1) + timedelta(days=random.randrange(0, 200_000))


def _run(client, coro):
    return client.portal.call(lambda: coro)


# --- 1-2: the verification mail and its link ------------------------------------------


def test_signup_mails_one_verification_link_and_reads_unverified(kb):
    me = _signup(kb)
    mails = [m for m in kb.sent if m["To"] == me["email"]]
    assert len(mails) == 1 and len(kb.sent) == 1
    assert mails[0]["Subject"] == "Verify your sikstack email"
    assert len(_codes(kb, me["email"])) == 1
    me_now = kb.get("/auth/me", headers=me["h"]).json()
    assert me_now["user"]["email_verified"] is False


def test_without_smtp_the_link_is_logged(kb, monkeypatch, caplog):
    monkeypatch.delenv("KB_SMTP_HOST")
    with caplog.at_level(logging.WARNING, logger="server.verification"):
        me = _signup(kb)
    assert kb.sent == []
    lines = [r.getMessage() for r in caplog.records if me["email"] in r.getMessage()]
    assert len(lines) == 1 and VERIFY_LINK.search(lines[0]), lines


def test_the_link_verifies_once_and_a_used_expired_or_wrong_code_is_refused(kb):
    me = _signup(kb)
    (code,) = _codes(kb, me["email"])
    ok = kb.post("/auth/verify", json={"code": code})
    assert ok.status_code == 200 and ok.json() == {"status": "verified", "email": me["email"]}
    assert kb.get("/auth/me", headers=me["h"]).json()["user"]["email_verified"] is True

    used = kb.post("/auth/verify", json={"code": code})
    wrong = kb.post("/auth/verify", json={"code": "evc_" + "x" * 43})
    other = _signup(kb)
    (late,) = _codes(kb, other["email"])
    _sql(
        kb,
        "UPDATE email_verifications SET expires_at = now() - interval '1 minute' "
        "WHERE user_id = (SELECT id FROM users WHERE email = :e)",
        e=other["email"],
    )
    expired = kb.post("/auth/verify", json={"code": late})
    for answer in (used, wrong, expired):
        assert answer.status_code == 410, answer.text
        assert answer.json() == {"detail": "this link no longer works", "state": "invalid"}
    assert kb.get("/auth/me", headers=other["h"]).json()["user"]["email_verified"] is False


def test_signup_through_an_invite_is_verified_without_a_mail(kb):
    owner = _signup(kb)
    _verify(kb, owner)
    guest = _email()
    kb.sent.clear()
    res = kb.post("/app/invites", json={"email": guest}, headers={**owner["h"], "X-Sikstack-Org": owner["org"]})
    assert res.status_code == 201, res.text
    code = re.search(r"/invite\?code=(\S+)", kb.sent[0].get_content()).group(1)
    kb.sent.clear()
    res = kb.post("/auth/signup", json={"email": guest, "password": PASSWORD, "invite": code})
    assert res.status_code == 201, res.text
    assert kb.sent == []  # the invite's own mail proved the address
    h = {"Authorization": f"Bearer {res.json()['token']}"}
    assert kb.get("/auth/me", headers=h).json()["user"]["email_verified"] is True


# --- 3-5: the invite gate, resends and the invite numbers ------------------------------


def test_an_unverified_account_cannot_invite_and_a_verified_one_can(kb):
    me = _signup(kb)
    h = {**me["h"], "X-Sikstack-Org": me["org"]}
    guest = _email()
    kb.sent.clear()
    refused = kb.post("/app/invites", json={"email": guest}, headers=h)
    assert refused.status_code == 403, refused.text
    assert refused.json() == {"detail": "verify your email first", "reason": "unverified"}
    assert kb.sent == []

    resent = kb.post("/auth/verify/resend", headers=me["h"])
    assert resent.status_code == 202 and resent.json() == {"status": "sent"}
    _verify(kb, me)
    kb.sent.clear()
    sent = kb.post("/app/invites", json={"email": guest}, headers=h)
    assert sent.status_code == 201, sent.text
    assert [m["To"] for m in kb.sent] == [guest]
    # Verified, a resend sends nothing.
    again = kb.post("/auth/verify/resend", headers=me["h"])
    assert again.status_code == 200 and again.json() == {"status": "verified"}


def test_resends_are_capped_at_3_a_day(kb):
    me = _signup(kb)
    kb.sent.clear()
    answers = [kb.post("/auth/verify/resend", headers=me["h"]) for _ in range(4)]
    assert [a.status_code for a in answers] == [202, 202, 202, 429]
    assert answers[-1].json()["reason"] == "limit"
    assert len(kb.sent) == 3
    # A day on, one more.
    _sql(
        kb,
        "UPDATE email_verifications SET created_at = created_at - interval '1 day' "
        "WHERE user_id = (SELECT id FROM users WHERE email = :e)",
        e=me["email"],
    )
    assert kb.post("/auth/verify/resend", headers=me["h"]).status_code == 202
    assert kb.post("/auth/verify/resend", headers=None).status_code == 401


def _age_invites(client, email: str, interval: str) -> None:
    _sql(
        client,
        "UPDATE org_invites SET created_at = created_at - CAST(:i AS interval) "
        "WHERE invited_by = (SELECT id FROM users WHERE email = :e)",
        i=interval,
        e=email,
    )


def test_a_verified_account_sends_3_invites_an_hour_and_5_a_day(kb):
    me = _signup(kb)
    _verify(kb, me)
    h = {**me["h"], "X-Sikstack-Org": me["org"]}

    def send(n: int) -> list[int]:
        return [kb.post("/app/invites", json={"email": _email()}, headers=h).status_code for _ in range(n)]

    assert send(4) == [201, 201, 201, 429]
    over = kb.post("/app/invites", json={"email": _email()}, headers=h)
    assert over.json() == {
        "detail": "you sent 3 invites in the last hour, the most an hour allows: try later",
        "reason": "cap",
        "cap": {"name": "invites_per_hour", "used": 3, "limit": 3, "unit": "count"},
    }
    _age_invites(kb, me["email"], "61 minutes")
    assert send(3) == [201, 201, 429]  # the day's 5 are spent
    _age_invites(kb, me["email"], "1 day")
    assert send(1) == [201]


# --- 6: Feedback alerts per org, and the digest ----------------------------------------


def _capture_key(client, who: dict) -> dict:
    made = client.post("/app/projects", json={"name": "default"}, headers=who["h"])
    assert made.status_code == 201, made.text
    res = client.post("/app/credentials", json={"scope": "full"}, headers=who["h"])
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['key']}"}


def test_feedback_alerts_go_3_a_day_per_org_and_the_rest_in_one_digest(kb, monkeypatch):
    import server.daily_mail as daily_mail
    import server.feedback.notify as notify

    day = _far_day()
    monkeypatch.setattr(notify, "utc_today", lambda: day)
    owner = _signup(kb)
    key = _capture_key(kb, owner)
    kb.sent.clear()
    for n in range(5):
        res = kb.post(
            "/api/feedback",
            json={"message": f"note {n}", "source": {"product": "app-x"}, "user_id": "u"},
            headers=key,
        )
        assert res.status_code == 202, res.text
    alerts = [m for m in kb.sent if m["To"] == owner["email"]]
    assert [m.get_content().splitlines()[0] for m in alerts] == [
        "Message: note 0",
        "Message: note 1",
        "Message: note 2",
    ]
    kb.sent.clear()

    # Another org's alerts are its own.
    other = _signup(kb)
    other_key = _capture_key(kb, other)
    kb.sent.clear()
    kb.post("/api/feedback", json={"message": "x", "source": {"product": "p"}, "user_id": "u"}, headers=other_key)
    assert [m["To"] for m in kb.sent] == [other["email"]]
    kb.sent.clear()

    # The day after, the job mails the rest as one digest; a second run sends nothing more.
    morning = datetime.combine(day + timedelta(days=1), time(0, 5), tzinfo=UTC)
    _run(kb, daily_mail.run_once(morning))
    digests = [m for m in kb.sent if m["To"] == owner["email"]]
    assert len(digests) == 1, [m["Subject"] for m in kb.sent]
    body = digests[0].get_content()
    assert digests[0]["Subject"] == "Feedback digest: 2 more events"
    assert "note 3" in body and "note 4" in body and "note 0" not in body
    kb.sent.clear()
    _run(kb, daily_mail.run_once(morning + timedelta(hours=3)))
    assert [m for m in kb.sent if m["To"] == owner["email"]] == []


# --- 7: the day's budget in send_message -----------------------------------------------


def _mail(to: str, kind: str | None = None) -> EmailMessage:
    import server.feedback.notify as notify

    message = EmailMessage()
    message["Subject"] = "s"
    message["From"] = "hi@example.com"
    message["To"] = to
    message.set_content("x")
    if kind is not None:
        notify.mark(message, kind)
    return message


def test_the_days_budget_drops_ordinary_mail_past_80_and_everything_at_95(kb, monkeypatch, caplog):
    import server.feedback.notify as notify

    day = _far_day()
    monkeypatch.setattr(notify, "utc_today", lambda: day)
    delivered: list = []
    monkeypatch.setattr(notify, "_deliver", lambda message: delivered.append(message))
    send = kb.real_send

    assert send(_mail("a@example.com")) is True
    _sql(kb, "UPDATE mail_counts SET count = 80 WHERE scope = 'all' AND day = :d", d=day)
    with caplog.at_level(logging.WARNING, logger="server.feedback.notify"):
        assert send(_mail("b@example.com")) is False
        assert send(_mail("c@example.com", notify.MAIL_VERIFY)) is True
        assert send(_mail("d@example.com", notify.MAIL_RESET)) is True
        assert send(_mail("e@example.com", notify.MAIL_OPERATOR)) is True
    assert [m["To"] for m in delivered] == ["a@example.com", "c@example.com", "d@example.com", "e@example.com"]
    assert all("X-Sikstack-Mail" not in m for m in delivered)  # the class never leaves the box
    assert any("dropped" in r.getMessage() and "b@example.com" in r.getMessage() for r in caplog.records)

    _sql(kb, "UPDATE mail_counts SET count = 95 WHERE scope = 'all' AND day = :d", d=day)
    delivered.clear()
    assert send(_mail("f@example.com")) is False
    assert send(_mail("g@example.com", notify.MAIL_VERIFY)) is False
    assert delivered == []
    count = _sql(kb, "SELECT count FROM mail_counts WHERE scope = 'all' AND day = :d", d=day).scalar_one()
    assert count == 95
    # The next UTC day starts again.
    monkeypatch.setattr(notify, "utc_today", lambda: day + timedelta(days=1))
    assert send(_mail("h@example.com")) is True


def test_the_budget_holds_without_a_database(monkeypatch):
    import server.feedback.notify as notify

    monkeypatch.delenv("DATABASE_URL", raising=False)
    day = _far_day()
    monkeypatch.setattr(notify, "utc_today", lambda: day)
    delivered: list = []
    monkeypatch.setattr(notify, "_deliver", lambda message: delivered.append(message))
    notify._local_counts.clear()
    notify._local_counts[day] = 80
    assert notify.send_message(_mail("a@example.com")) is False
    assert notify.send_message(_mail("b@example.com", notify.MAIL_RESET)) is True
    notify._local_counts[day] = 95
    assert notify.send_message(_mail("c@example.com", notify.MAIL_RESET)) is False
    assert [m["To"] for m in delivered] == ["b@example.com"]


# --- 8: approve --all ------------------------------------------------------------------


def test_approve_all_approves_every_waitlisted_account_once(kb, monkeypatch, capsys):
    import server.waitlist as waitlist

    # Rows an earlier suite left waitlisted go first (an unmailable one, which approve
    # refuses, stays and is named on every run: then the exit code is 1).
    _run(kb, waitlist.approve_all())
    capsys.readouterr()
    leftovers = _sql(kb, "SELECT count(*) FROM users WHERE status = 'waitlisted'").scalar_one()

    monkeypatch.setenv("KB_SIGNUP_WAITLIST", "on")
    emails = [_email(), _email()]
    for email in emails:
        assert kb.post("/auth/signup", json={"email": email, "password": PASSWORD}).status_code == 202
    monkeypatch.delenv("KB_SIGNUP_WAITLIST")
    kb.sent.clear()

    assert _run(kb, waitlist.approve_all()) == (0 if leftovers == 0 else 1)
    out = capsys.readouterr().out
    for email in emails:
        assert f"approved {email}" in out
        status = _sql(kb, "SELECT status FROM users WHERE email = :e", e=email).scalar_one()
        assert status == "approved"
    approvals = [m for m in kb.sent if m["To"] in emails]
    assert sorted(m["To"] for m in approvals) == sorted(emails)
    assert all(m["Subject"] == "Your sikstack account is open" for m in approvals)

    kb.sent.clear()
    again = _run(kb, waitlist.approve_all())
    out = capsys.readouterr().out
    assert all(email not in out for email in emails)
    assert kb.sent == []
    if leftovers == 0:
        assert again == 0 and "no waitlisted accounts" in out


def test_the_approve_command_takes_all(monkeypatch):
    import server.waitlist as waitlist

    called: list = []

    async def fake_all():
        called.append("all")
        return 0

    async def fake_one(email):
        called.append(email)
        return 0

    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@127.0.0.1:1/x")
    monkeypatch.setattr(waitlist, "approve_all", fake_all)
    monkeypatch.setattr(waitlist, "approve", fake_one)

    async def no_dispose():
        return None

    import server.persistence.engine as engine_mod

    monkeypatch.setattr(engine_mod, "dispose_engine", no_dispose)
    assert waitlist.main(["approve", "--all"]) == 0
    assert waitlist.main(["approve", "a@example.com"]) == 0
    assert called == ["all", "a@example.com"]
    with pytest.raises(SystemExit):
        waitlist.main(["approve"])


# --- 9: the daily sign-up count --------------------------------------------------------


def test_signups_send_no_alert_and_the_job_mails_the_days_count_once(kb, monkeypatch):
    import server.daily_mail as daily_mail

    monkeypatch.setenv("KB_SIGNUP_WAITLIST", "on")
    waiting = _email()
    assert kb.post("/auth/signup", json={"email": waiting, "password": PASSWORD}).status_code == 202
    monkeypatch.delenv("KB_SIGNUP_WAITLIST")
    open_ones = [_signup(kb)["email"], _signup(kb)["email"]]
    # No per-sign-up alert to the operator: only each account's own mail.
    assert all(m["To"] != OPERATOR for m in kb.sent)
    assert sorted(m["To"] for m in kb.sent) == sorted([waiting, *open_ones])

    day = _far_day()
    for email in [waiting, *open_ones]:
        _sql(
            kb,
            "UPDATE users SET created_at = CAST(:t AS timestamptz) WHERE email = :e",
            t=datetime.combine(day, time(12, 0), tzinfo=UTC).isoformat(),
            e=email,
        )
    kb.sent.clear()
    morning = datetime.combine(day + timedelta(days=1), time(0, 5), tzinfo=UTC)
    _run(kb, daily_mail.run_once(morning))
    counts = [m for m in kb.sent if m["To"] == OPERATOR]
    assert len(counts) == 1, [m["Subject"] for m in kb.sent]
    assert counts[0]["Subject"] == f"sikstack sign-ups on {day.isoformat()}: 3"
    body = counts[0].get_content()
    assert "3 new accounts" in body and "1 on the waitlist" in body
    assert "python -m server.waitlist approve --all" in body
    import server.feedback.notify as notify

    assert notify.mail_class(counts[0]) == notify.MAIL_OPERATOR
    kb.sent.clear()
    _run(kb, daily_mail.run_once(morning + timedelta(hours=5)))  # a restart mid-day
    assert [m for m in kb.sent if m["To"] == OPERATOR] == []


# --- 11: the sign-up address rule ------------------------------------------------------


def test_signup_refuses_an_encoded_word_and_takes_a_dotless_domain(kb):
    from server.email_address import is_plain_address

    refused = kb.post("/auth/signup", json={"email": f"a{uuid4().hex[:6]}=?b@x.invalid", "password": PASSWORD})
    assert refused.status_code == 422, refused.text
    assert is_plain_address("admin@localhost")
    assert not is_plain_address("a=?b@x.invalid")
    me = _signup(kb, _email("localhost"))
    assert kb.get("/auth/me", headers=me["h"]).status_code == 200


# --- 12: the migration -----------------------------------------------------------------


def test_the_0023_migration_upgrades_and_downgrades(monkeypatch):
    if not _RAW_DSN:
        pytest.skip("set KB_TEST_DATABASE_URL to a disposable Postgres to run the migration test")
    ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    from alembic import command
    from alembic.config import Config

    base = make_url(_RAW_DSN).set(drivername="postgresql+psycopg")
    name = f"kb_s9_{uuid4().hex[:10]}"
    admin = create_engine(base.render_as_string(hide_password=False), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    url = base.set(database=name).render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", url)
    cfg = Config(str(ini))
    engine = create_engine(url)
    tables = text(
        "SELECT table_name FROM information_schema.tables WHERE table_name IN "
        "('email_verifications', 'mail_counts', 'mail_held') ORDER BY table_name"
    )
    try:
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert conn.execute(tables).scalars().all() == [
                "email_verifications",
                "mail_counts",
                "mail_held",
            ]
        command.downgrade(cfg, "0022_design_names_and_frames")
        with engine.connect() as conn:
            assert conn.execute(tables).scalars().all() == []
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert len(conn.execute(tables).scalars().all()) == 3
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()

