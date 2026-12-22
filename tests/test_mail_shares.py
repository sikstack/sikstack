"""The day's mail budget against strangers: mail to an address nobody has proved yet has
its own share, so anonymous sign-ups (and resets they then ask for) can never spend the
room password resets, operator mail and the daily count need.

- (a) After any number of sign-ups in a day, from one address or from several, a verified
  account's reset still goes, and so do an operator mail and the daily count; the same
  once ordinary mail has filled its 80, and once strangers ask resets for the accounts
  they made.
- (b) A verification mail past the share is dropped and logged; the sign-up still answers
  201, and the account's resend goes the next day.
- (c) Ordinary mail stops at 80, the share's mail at 85, everything at 95, with and
  without a database.
- (d) With only ``KB_OPERATOR_MAIL_TO`` set, a pool past its alert share mails it.
- (e) ``server/limits.py``'s docstring says what ``web/src/lib/knowledge/client.ts`` does.

Postgres-gated like ``tests/test_signup_mail.py`` (its ``kb`` fixture), except (c)'s
no-database case, (d) and (e). ``smtplib`` is never reached: ``notify._deliver`` is faked.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, time, timedelta
from email.message import EmailMessage
from pathlib import Path

import anyio
import pytest

from server import alerts, auth_api, daily_mail, limits
from server.feedback import notify
from tests.test_signup_mail import (  # noqa: F401 - the fixtures
    OPERATOR,
    PASSWORD,
    _email,
    _far_day,
    _mail,
    _run,
    _signup,
    _sql,
    _verify,
    kb,
)

ROOT = Path(__file__).resolve().parents[1]
#: The share's numbers (``notify.SIGNUP_SHARE``, ``notify.BUDGET_SIGNUP``).
SHARE = 30
SHARE_CEILING = 85


@pytest.fixture
def budget(kb, monkeypatch):
    """The real ``send_message`` on a UTC day no other test used; ``delivered`` collects."""

    day = _far_day()
    monkeypatch.setattr(notify, "utc_today", lambda: day)
    delivered: list[EmailMessage] = []
    monkeypatch.setattr(notify, "_deliver", lambda message: delivered.append(message))
    monkeypatch.setattr(notify, "send_message", kb.real_send)
    kb.day = day  # type: ignore[attr-defined]
    kb.delivered = delivered  # type: ignore[attr-defined]
    return kb


def _to(client, email: str) -> list[EmailMessage]:
    return [m for m in client.delivered if m["To"] == email]


def _count(client, scope: str = "all") -> int:
    row = _sql(
        client, "SELECT count FROM mail_counts WHERE scope = :s AND day = :d", s=scope, d=client.day
    ).first()
    return int(row[0]) if row else 0


def _verified_victim(client) -> dict:
    """A real user who proved their address: made and verified before the flood."""

    sent: list = []
    real = notify.send_message
    notify.send_message = sent.append  # the fixture's fake: this account costs the day nothing
    try:
        client.sent = sent
        me = _signup(client)
        _verify(client, me)
    finally:
        notify.send_message = real
    return me


def _flood(client, monkeypatch, n: int, *, addresses: int) -> None:
    """``n`` sign-ups under the real per-address limit (20 per window), from ``addresses``
    addresses; a full window rolls over (the limiter forgets it) before the next 20."""

    monkeypatch.setenv("KB_AUTH_RATE_LIMIT", "20")
    for i in range(n):
        ip = f"203.0.113.{i % addresses + 1}"
        res = client.post(
            "/auth/signup",
            json={"email": _email(), "password": PASSWORD},
            headers={"X-Real-IP": ip},
        )
        if res.status_code == 429:  # the window is spent: the next one opens
            auth_api._rate_windows.clear()
            res = client.post(
                "/auth/signup",
                json={"email": _email(), "password": PASSWORD},
                headers={"X-Real-IP": ip},
            )
        assert res.status_code == 201, res.text
    monkeypatch.setenv("KB_AUTH_RATE_LIMIT", "0")
    auth_api._rate_windows.clear()


def _forgot(client, email: str) -> None:
    res = client.post("/auth/password/forgot", json={"email": email})
    assert res.status_code == 202, res.text


def _priority_mail_still_goes(client, monkeypatch, victim: dict) -> None:
    """A reset for ``victim``, an operator error mail and the daily count all go."""

    _forgot(client, victim["email"])
    assert len(_to(client, victim["email"])) == 1, (
        f"the reset was dropped; {_count(client)} mails today"
    )

    alerts.reset()
    try:
        assert alerts.note_error("GET", "/x", RuntimeError("boom")) is True
    finally:
        alerts.reset()

    morning = datetime.combine(client.day + timedelta(days=1), time(0, 5), tzinfo=UTC)
    before = len(_to(client, OPERATOR))
    _run(client, daily_mail.run_once(morning))
    counts = [m for m in _to(client, OPERATOR)[before:] if "sign-ups on" in m["Subject"]]
    assert len(counts) == 1, [m["Subject"] for m in _to(client, OPERATOR)]


# --- (a) ---------------------------------------------------------------------------------


@pytest.mark.parametrize("addresses", [1, 7], ids=["one-address", "several-addresses"])
def test_a_any_number_of_signups_leave_resets_operator_mail_and_the_count(budget, monkeypatch, addresses):
    victim = _verified_victim(budget)
    _flood(budget, monkeypatch, 100, addresses=addresses)

    verify_mails = [m for m in budget.delivered if "Verify your sikstack email" in m["Subject"]]
    _priority_mail_still_goes(budget, monkeypatch, victim)
    assert len(verify_mails) == SHARE  # the rest were dropped


def test_a_signups_after_ordinary_mail_filled_its_80_still_leave_room(budget, monkeypatch):
    victim = _verified_victim(budget)
    _sql(
        budget,
        "INSERT INTO mail_counts (scope, day, count) VALUES ('all', :d, 80)",
        d=budget.day,
    )
    _flood(budget, monkeypatch, 40, addresses=3)
    flooded = _count(budget)
    _priority_mail_still_goes(budget, monkeypatch, victim)
    assert flooded == SHARE_CEILING  # verification mails stop at 85


def test_a_resets_strangers_ask_for_the_accounts_they_made_count_in_the_share(budget, monkeypatch):
    victim = _verified_victim(budget)
    made = [_email() for _ in range(40)]
    for email in made:
        assert budget.post("/auth/signup", json={"email": email, "password": PASSWORD}).status_code == 201
    for _ in range(3):  # the most an account gets in an hour
        for email in made:
            _forgot(budget, email)
    share, flooded = _count(budget, "signup"), _count(budget)
    _priority_mail_still_goes(budget, monkeypatch, victim)
    assert (share, flooded) == (SHARE, SHARE)


# --- (b) ---------------------------------------------------------------------------------


def test_b_a_verification_mail_past_the_share_is_dropped_logged_and_resent_later(
    budget, monkeypatch, caplog
):
    for _ in range(SHARE):
        _signup(budget)
    assert len(budget.delivered) == SHARE
    with caplog.at_level(logging.WARNING, logger="server.feedback.notify"):
        late = _signup(budget)  # still a 201 with a session
    assert _to(budget, late["email"]) == []
    assert any(
        "dropped" in r.getMessage() and late["email"] in r.getMessage() for r in caplog.records
    ), [r.getMessage() for r in caplog.records]

    me = budget.get("/auth/me", headers=late["h"])
    assert me.status_code == 200 and me.json()["user"]["email_verified"] is False
    monkeypatch.setattr(notify, "utc_today", lambda: budget.day + timedelta(days=1))
    res = budget.post("/auth/verify/resend", headers=late["h"])
    assert res.status_code == 202, res.text
    (mail,) = _to(budget, late["email"])
    code = mail.get_content().split("/verify?code=")[1].split()[0]
    assert budget.post("/auth/verify", json={"code": code}).status_code == 200


# --- (c) ---------------------------------------------------------------------------------


def test_c_ordinary_stops_at_80_the_share_at_85_and_everything_at_95(budget):
    send = budget.real_send
    assert send(_mail("a@example.com")) is True
    _sql(budget, "UPDATE mail_counts SET count = 80 WHERE scope = 'all' AND day = :d", d=budget.day)
    assert send(_mail("b@example.com")) is False
    assert send(_mail("c@example.com", notify.MAIL_VERIFY)) is True
    _sql(budget, "UPDATE mail_counts SET count = 85 WHERE scope = 'all' AND day = :d", d=budget.day)
    assert send(_mail("d@example.com", notify.MAIL_VERIFY)) is False
    assert send(_mail("e@example.com", notify.MAIL_OPERATOR)) is True
    _sql(budget, "UPDATE mail_counts SET count = 95 WHERE scope = 'all' AND day = :d", d=budget.day)
    assert send(_mail("f@example.com", notify.MAIL_OPERATOR)) is False
    assert [m["To"] for m in budget.delivered] == ["a@example.com", "c@example.com", "e@example.com"]
    # A dropped share mail is not counted in the share either.
    assert _count(budget, "signup") == 1


def test_c_without_a_database_the_share_holds_too(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    day = _far_day()
    monkeypatch.setattr(notify, "utc_today", lambda: day)
    delivered: list = []
    monkeypatch.setattr(notify, "_deliver", lambda message: delivered.append(message))
    notify._local_counts.clear()
    for i in range(SHARE + 5):
        notify.send_message(_mail(f"v{i}@example.com", notify.MAIL_VERIFY))
    assert len(delivered) == SHARE
    assert notify.send_message(_mail("r@example.com", notify.MAIL_RESET)) is True
    assert notify.send_message(_mail("o@example.com", notify.MAIL_OPERATOR)) is True


# --- (d) ---------------------------------------------------------------------------------


def test_d_a_pool_mail_goes_to_kb_operator_mail_to(monkeypatch):
    for name in ("KB_OPERATOR_EMAIL", "KB_WAITLIST_ALERT_TO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("KB_SMTP_HOST", "smtp.example")
    monkeypatch.setenv("KB_SMTP_FROM", "alerts@example.com")
    monkeypatch.setenv("KB_OPERATOR_MAIL_TO", "ops-only@example.org")
    got: list[EmailMessage] = []
    monkeypatch.setattr(notify, "send_message", lambda message: got.append(message) or True)
    limits.reset_pool_mail()
    try:
        assert anyio.run(lambda: limits.note_pool("design builds", 90, 100)) is True
    finally:
        limits.reset_pool_mail()
    assert [m["To"] for m in got] == ["ops-only@example.org"]
    assert notify.mail_class(got[0]) == notify.MAIL_OPERATOR


# --- (e) ---------------------------------------------------------------------------------


def test_e_the_limits_docstring_matches_the_webs_reads():
    client_ts = (ROOT / "web/src/lib/knowledge/client.ts").read_text()
    assert '"X-Real-IP": address' in client_ts  # getJson forwards the visitor's address
    doc = " ".join((limits.__doc__ or "").split())
    assert "send no `X-Real-IP`" not in doc and "send no ``X-Real-IP``" not in doc
    assert "visitorHeader" in doc
    assert "sitemap" in doc.split("visitorHeader", 1)[1]  # and the one read that sends none
