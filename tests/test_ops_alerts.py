"""The API's error signal (``server/alerts.py``): an unhandled 500 mails the operator once an hour.

Through the real app: a route whose dependency raises answers a plain 500, the first one
sends one mail in the operator class, a second within the hour sends none, and the next
one after the hour sends one that counts the held-back error. A fake ``send_message``
and a fixed clock; no database.
"""

from __future__ import annotations

from email.message import EmailMessage

import pytest
from fastapi.testclient import TestClient

from server import alerts
from server import main as main_mod
from server.feedback import notify


@pytest.fixture
def sent(monkeypatch):
    mails: list[tuple[str, EmailMessage]] = []

    def fake_send(message: EmailMessage) -> bool:
        mails.append((notify.mail_class(message), message))
        return True

    monkeypatch.setattr(notify, "send_message", fake_send)
    monkeypatch.setenv("KB_SMTP_HOST", "smtp.example")
    monkeypatch.setenv("KB_SMTP_FROM", "alerts@example.com")
    monkeypatch.setenv("KB_OPERATOR_MAIL_TO", "operator@example.com")
    alerts.reset()
    yield mails
    alerts.reset()


@pytest.fixture
def broken_client():
    def boom():
        raise RuntimeError("the content database is gone")

    main_mod.app.dependency_overrides[main_mod.get_conn] = boom
    try:
        yield TestClient(main_mod.app, raise_server_exceptions=False)
    finally:
        main_mod.app.dependency_overrides.pop(main_mod.get_conn, None)


def test_an_unhandled_500_mails_the_operator_once_an_hour(sent, broken_client, monkeypatch):
    clock = {"now": 1_000_000.0}
    monkeypatch.setattr(alerts, "_now", lambda: clock["now"])

    first = broken_client.get("/healthz?token=secret")
    assert first.status_code == 500
    assert first.text == "Internal Server Error"
    assert len(sent) == 1
    kind, mail = sent[0]
    assert kind == notify.MAIL_OPERATOR
    assert mail["To"] == "operator@example.com"
    assert mail["Subject"] == "sikstack: an unhandled error (500) on GET /healthz"
    body = mail.get_content()
    assert "RuntimeError: the content database is gone" in body
    assert "secret" not in body  # the query string is never mailed

    clock["now"] += 3599
    second = broken_client.get("/healthz")
    assert second.status_code == 500
    assert len(sent) == 1  # within the hour: no second mail

    clock["now"] += 2
    third = broken_client.get("/healthz")
    assert third.status_code == 500
    assert len(sent) == 2
    assert "1 more unhandled error" in sent[1][1].get_content()


def test_without_smtp_the_500_is_only_logged(sent, broken_client, monkeypatch):
    monkeypatch.delenv("KB_SMTP_HOST")
    assert broken_client.get("/healthz").status_code == 500
    assert sent == []


def test_the_disk_pool_mail_goes_in_the_operator_class(monkeypatch):
    import anyio

    from server import limits

    monkeypatch.setenv("KB_OPERATOR_MAIL_TO", "operator@example.com")
    got: list[EmailMessage] = []
    limits.reset_pool_mail()
    try:
        assert anyio.run(lambda: limits.note_pool("design builds", 90, 100, send=got.append))
    finally:
        limits.reset_pool_mail()
    assert [notify.mail_class(m) for m in got] == [notify.MAIL_OPERATOR]
    assert got[0]["To"] == "operator@example.com"
