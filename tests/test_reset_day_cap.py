"""Resets to known addresses cannot spend the day's mail: an account gets at most
``password_reset.MAIL_DAY_LIMIT`` reset mails in a UTC day, beside ``MAIL_LIMIT`` an hour.

- (a) Requests spread across hours, so the hourly cap never bites, still mail an account
  at most the day's cap; the request past it answers the same 202, makes no code and
  sends nothing.
- (b) With K verified accounts' addresses known, each asked well past its day's cap, on
  a day strangers already filled to the sign-up share's ceiling, the operator's error
  mail and the daily count still go (K's bound is worked out at the test).
- (c) The hourly cap works as before (and ``tests/test_password_reset.py`` is unchanged).
- (d) The cap ends with the UTC day: the next day, the account gets a reset again.
- (e) ``render_reset_message``'s docstring states the sign-up share rule: a reset to an account that
  never verified is in the sign-up share, not every reset a priority mail.
- (f) The operator's reserve: verification and reset mail stop at
  ``notify.BUDGET_PRIORITY`` (93), operator mail goes to 95. With K = 10 known verified
  addresses each asked to its day's cap on a day sign-ups filled their share, the
  operator's error mail and the daily count still go; the excess resets are dropped
  and logged. The floor no longer depends on K.

Postgres-gated like ``tests/test_mail_shares.py`` (its ``budget`` fixture), except (e)
and (f)'s no-database case.
The reset's clock is ``password_reset.utc_now``, fixed per request; the budget's day is
the fixture's far day, the same day. ``smtplib`` is never reached.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time, timedelta

from server import alerts, daily_mail, password_reset
from server.feedback import notify
from tests.test_mail_shares import (  # noqa: F401 - the fixtures
    _count,
    _flood,
    _to,
    _verified_victim,
    budget,
)
from tests.test_signup_mail import (  # noqa: F401 - the fixtures
    OPERATOR,
    _email,
    _run,
    _signup,
    _sql,
    kb,
)

#: The day's reset cap (``password_reset.MAIL_DAY_LIMIT``).
DAY_CAP = 4
#: The hourly cap (``password_reset.MAIL_LIMIT``), unchanged.
HOUR_CAP = 3
#: The sign-up share's numbers (``notify.BUDGET_SIGNUP``, ``notify.BUDGET_HARD``) and
#: the ceiling for every priority mail but the operator's (``notify.BUDGET_PRIORITY``).
SHARE_CEILING = 85
HARD = 95
PRIORITY_CEILING = 93


def _at(monkeypatch, day: date, hour: int, minute: int = 0, second: int = 0) -> None:
    """Fix the reset's clock at ``day`` ``hour``:``minute``:``second`` UTC."""

    moment = datetime.combine(day, time(hour, minute, second), tzinfo=UTC)
    monkeypatch.setattr(password_reset, "utc_now", lambda: moment)


def _forgot(client, email: str) -> None:
    res = client.post("/auth/password/forgot", json={"email": email})
    assert res.status_code == 202, res.text
    assert res.json() == {"status": "sent"}


def _codes(client, email: str) -> int:
    row = _sql(
        client,
        "SELECT count(*) FROM password_resets r JOIN users u ON u.id = r.user_id "
        "WHERE u.email = :e",
        e=email,
    ).first()
    return int(row[0])


# --- (a) ---------------------------------------------------------------------------------


def test_a_an_account_gets_at_most_the_days_cap_across_hours(budget, monkeypatch):
    me = _signup(budget)
    budget.delivered.clear()
    # One request every two hours, all day: never more than one in any hour.
    for hour in range(0, 24, 2):
        _at(monkeypatch, budget.day, hour, 30)
        _forgot(budget, me["email"])
    _at(monkeypatch, budget.day, 23, 59, 59)
    _forgot(budget, me["email"])  # the day's last second: still the same day
    assert len(_to(budget, me["email"])) == DAY_CAP, (
        f"{len(_to(budget, me['email']))} reset mails in one UTC day"
    )
    assert _codes(budget, me["email"]) == DAY_CAP  # past the cap, no code is made


def test_a_the_cap_holds_for_a_verified_account_too(budget, monkeypatch):
    victim = _verified_victim(budget)
    for hour in range(1, 24, 2):
        _at(monkeypatch, budget.day, hour)
        _forgot(budget, victim["email"])
    assert len(_to(budget, victim["email"])) == DAY_CAP


# --- (b) ---------------------------------------------------------------------------------


def test_b_k_known_verified_accounts_leave_the_operator_mail_and_the_count(budget, monkeypatch):
    """How many known verified addresses get every reset they are asked, from the numbers:

    - The sign-up share stops at 85 and ordinary mail at 80, so strangers' sign-ups,
      their own accounts' resets and ordinary mail together reach at most 85.
    - A verified account's reset goes past 85 up to the priority ceiling (93), the last
      2 places to 95 being the operator's (the reserve, (f)): 93 - 85 = 8 places.
    - Each account gets at most ``DAY_CAP`` (4) a UTC day, so K <= 8 // 4 = 2 known
      verified addresses each get all 4, whatever the strangers ask, and in any order
      (a reset sent before the flood only stops the share sooner). Past K = 2, resets
      are dropped, never the operator's mail ((f)).
    """

    k = (PRIORITY_CEILING - SHARE_CEILING) // DAY_CAP
    assert k == 2

    victims = [_verified_victim(budget) for _ in range(k)]
    _sql(budget, "INSERT INTO mail_counts (scope, day, count) VALUES ('all', :d, 80)", d=budget.day)
    _flood(budget, monkeypatch, 10, addresses=2)
    assert _count(budget) == SHARE_CEILING  # strangers filled the day to 85

    # Every known address asked three times an hour, every hour of the day.
    for hour in range(24):
        _at(monkeypatch, budget.day, hour, 10)
        for _ in range(HOUR_CAP):
            for victim in victims:
                _forgot(budget, victim["email"])
    flooded = _count(budget)

    alerts.reset()
    try:
        assert alerts.note_error("GET", "/x", RuntimeError("boom")) is True, (
            f"the operator's error mail was dropped; {flooded} mails before it"
        )
    finally:
        alerts.reset()
    morning = datetime.combine(budget.day + timedelta(days=1), time(0, 5), tzinfo=UTC)
    before = len(_to(budget, OPERATOR))
    _run(budget, daily_mail.run_once(morning))
    counts = [m for m in _to(budget, OPERATOR)[before:] if "sign-ups on" in m["Subject"]]
    assert len(counts) == 1, [m["Subject"] for m in _to(budget, OPERATOR)]

    for victim in victims:
        assert len(_to(budget, victim["email"])) == DAY_CAP
    assert flooded == SHARE_CEILING + k * DAY_CAP == PRIORITY_CEILING


# --- (c) ---------------------------------------------------------------------------------


def test_c_the_hourly_cap_works_as_before(budget, monkeypatch):
    me = _signup(budget)
    budget.delivered.clear()
    for minute in (0, 10, 20, 30, 40):
        _at(monkeypatch, budget.day, 10, minute)
        _forgot(budget, me["email"])
    assert len(_to(budget, me["email"])) == HOUR_CAP
    _at(monkeypatch, budget.day, 11, 1)  # an hour after the first: one place again
    _forgot(budget, me["email"])
    assert len(_to(budget, me["email"])) == HOUR_CAP + 1


def test_c_the_hourly_cap_still_spans_midnight(budget, monkeypatch):
    me = _signup(budget)
    budget.delivered.clear()
    for minute in (30, 35, 40):
        _at(monkeypatch, budget.day, 23, minute)
        _forgot(budget, me["email"])
    tomorrow = budget.day + timedelta(days=1)
    monkeypatch.setattr(notify, "utc_today", lambda: tomorrow)
    _at(monkeypatch, tomorrow, 0, 10)  # a new day, but the same hour: still capped
    _forgot(budget, me["email"])
    assert len(_to(budget, me["email"])) == HOUR_CAP
    _at(monkeypatch, tomorrow, 0, 31)
    _forgot(budget, me["email"])
    assert len(_to(budget, me["email"])) == HOUR_CAP + 1


# --- (d) ---------------------------------------------------------------------------------


def test_d_the_next_utc_day_the_account_gets_a_reset_again(budget, monkeypatch):
    me = _signup(budget)
    budget.delivered.clear()
    for hour in (2, 6, 10, 14, 18, 22):
        _at(monkeypatch, budget.day, hour)
        _forgot(budget, me["email"])
    assert len(_to(budget, me["email"])) == DAY_CAP  # the day's cap is reached

    _at(monkeypatch, budget.day + timedelta(days=1), 0, 0, 1)
    monkeypatch.setattr(notify, "utc_today", lambda: budget.day + timedelta(days=1))
    _forgot(budget, me["email"])
    assert len(_to(budget, me["email"])) == DAY_CAP + 1
    code = _to(budget, me["email"])[-1].get_content().split("/reset?code=")[1].split()[0]
    assert budget.post("/auth/password/reset/check", json={"code": code}).status_code == 200


# --- (e) ---------------------------------------------------------------------------------


def test_e_render_reset_messages_docstring_matches_the_sign_up_share():
    doc = " ".join((password_reset.render_reset_message.__doc__ or "").split())
    assert "a priority mail for the day's budget" not in doc
    assert "sign-up share" in doc
    assert "verified" in doc


# --- (f) ---------------------------------------------------------------------------------


def test_f_ten_known_verified_addresses_never_crowd_out_the_operators_mail(
    budget, monkeypatch, caplog
):
    k = 10
    victims = [_verified_victim(budget) for _ in range(k)]
    _sql(budget, "INSERT INTO mail_counts (scope, day, count) VALUES ('all', :d, 80)", d=budget.day)
    _flood(budget, monkeypatch, 10, addresses=2)
    assert _count(budget) == SHARE_CEILING  # sign-ups filled their share: the day is at 85

    # Each address asked to its day's cap: an hour's three, then one more an hour on.
    with caplog.at_level(logging.WARNING, logger="server.feedback.notify"):
        for hour, times in ((1, HOUR_CAP), (2, DAY_CAP - HOUR_CAP)):
            _at(monkeypatch, budget.day, hour)
            for _ in range(times):
                for victim in victims:
                    _forgot(budget, victim["email"])
    flooded = _count(budget)

    alerts.reset()
    try:
        assert alerts.note_error("GET", "/x", RuntimeError("boom")) is True, (
            f"the operator's error mail was dropped; {flooded} mails before it"
        )
    finally:
        alerts.reset()
    morning = datetime.combine(budget.day + timedelta(days=1), time(0, 5), tzinfo=UTC)
    before = len(_to(budget, OPERATOR))
    _run(budget, daily_mail.run_once(morning))
    counts = [m for m in _to(budget, OPERATOR)[before:] if "sign-ups on" in m["Subject"]]
    assert len(counts) == 1, [m["Subject"] for m in _to(budget, OPERATOR)]
    assert _count(budget) == HARD

    sent = sum(len(_to(budget, v["email"])) for v in victims)
    assert flooded == PRIORITY_CEILING
    assert sent == PRIORITY_CEILING - SHARE_CEILING  # 8 went
    dropped = [
        r.getMessage()
        for r in caplog.records
        if "dropped a reset mail" in r.getMessage()
        and any(v["email"] in r.getMessage() for v in victims)
    ]
    assert len(dropped) == k * DAY_CAP - sent  # the other 32, each logged


def test_f_without_a_database_the_reserve_holds_too(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    day = date(2200, 1, 1)
    monkeypatch.setattr(notify, "utc_today", lambda: day)
    delivered: list = []
    monkeypatch.setattr(notify, "_deliver", lambda message: delivered.append(message))
    monkeypatch.setattr(notify, "_local_counts", {day: PRIORITY_CEILING})
    monkeypatch.setattr(notify, "_local_shares", {})

    def mail(to: str, kind: str):
        from email.message import EmailMessage

        message = EmailMessage()
        message["To"] = to
        message["Subject"] = "x"
        message.set_content("x")
        return notify.mark(message, kind)

    assert notify.send_message(mail("r@example.com", notify.MAIL_RESET)) is False
    assert notify.send_message(mail("o@example.com", notify.MAIL_OPERATOR)) is True
    assert notify.send_message(mail("p@example.com", notify.MAIL_OPERATOR)) is True
    assert notify.send_message(mail("q@example.com", notify.MAIL_OPERATOR)) is False
    assert [m["To"] for m in delivered] == ["o@example.com", "p@example.com"]
