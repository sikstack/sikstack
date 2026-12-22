"""Abuse limits (``server/limits.py``): one address cannot exhaust the box or the wallet.

Proved here, each against the real routes where one exists:

* an anonymous client from the edge past its bucket gets 429 on a public document, an org's
  public library and the sitemap; a signed-in read from that address, another address, and an
  in-network read (no ``X-Real-IP``: the web's server-side fetch) are not limited;
* the sitemap is scanned once per TTL, and a new Public item shows after it;
* a document over the size cap is a 422 that writes nothing;
* a hanging embed is cut at its timeout and the next queued publish completes;
* a project keeps its newest builds (the oldest unshared one goes with its files);
* a pool past its alert share mails the operator once a day, never per upload.

Postgres-gated like its neighbours (``KB_TEST_DATABASE_URL``), except the worker and mail ones.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import anyio.to_thread
import pytest

from server import books_api, limits, publish
from tests.test_design_builds import _account, _builds_on_disk, _publish, db  # noqa: F401
from tests.test_documents_api import _project, _signup, documents_client  # noqa: F401
from tests.test_feedback_api import PNG, _h, _key, _upload, fb  # noqa: F401
from tests.test_feedback_api import _signup as _fb_signup
from tests.test_public_read import _set_slug


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset_anonymous_reads()
    limits.reset_pool_mail()
    books_api.reset_sitemap_cache()
    yield
    limits.reset_anonymous_reads()
    limits.reset_pool_mail()
    books_api.reset_sitemap_cache()


def _public_doc(client, *, slug: str = "open-doc") -> tuple[str, int, dict]:
    """A fresh org with a slug holding one Public document: ``(org, doc id, session)``."""

    headers, _tenant = _signup(client, f"limits-{uuid4()}@example.com")
    org = _set_slug(client, headers)
    _project(client, headers, "lab")
    key = {"Authorization": f"Bearer {client.post('/app/credentials', headers=headers).json()['key']}"}
    made = client.post(
        "/api/documents",
        headers=key,
        json={"title": f"Open {slug}", "markdown": f"# {slug}\n\nBody.\n", "project": "lab",
              "tags": ["t", "u"], "source_repo": "lab", "date": "2026-03-01", "slug": slug},
    )
    assert made.status_code == 201, made.text
    doc_id = made.json()["id"]
    shared = client.put(f"/app/documents/{doc_id}/share", json={"state": "public"}, headers=headers)
    assert shared.status_code == 200, shared.text
    return org, doc_id, headers


# -- claim 1: the anonymous buckets ------------------------------------------------------


def test_an_anonymous_address_past_its_bucket_gets_429(documents_client, monkeypatch):
    client, _ = documents_client
    org, doc_id, session = _public_doc(client)
    monkeypatch.setenv("KB_ANON_READ_LIMIT", "3")

    routes = {
        "document": f"/app/documents/{doc_id}",
        "pretty document": f"/app/orgs/{org}/lab/open-doc",
        "org library": f"/app/orgs/{org}/library",
        "sitemap": "/app/sitemap",
    }
    for n, (what, path) in enumerate(routes.items()):
        edge = {"X-Real-IP": f"203.0.113.{10 + n}"}
        for _ in range(3):
            assert client.get(path, headers=edge).status_code == 200, what
        refused = client.get(path, headers=edge)
        assert refused.status_code == 429, what
        assert int(refused.headers["Retry-After"]) >= 1
        # The same address signed in is not counted, however often it reads.
        for _ in range(5):
            assert client.get(path, headers={**edge, **session}).status_code == 200, what
        # Another visitor has a budget of its own.
        assert client.get(path, headers={"X-Real-IP": "198.51.100.200"}).status_code == 200, what
        limits.reset_anonymous_reads()

    # An in-network read (the web's server-side fetch sends no X-Real-IP) is not bucketed:
    # counting it would put every visitor of the reader in the web container's one bucket.
    for _ in range(10):
        assert client.get(routes["document"]).status_code == 200


# -- claim 2: the sitemap's cache --------------------------------------------------------


def test_the_sitemap_is_scanned_once_per_ttl(documents_client, monkeypatch):
    client, _ = documents_client
    org, _doc_id, headers = _public_doc(client, slug="first")
    monkeypatch.setenv("KB_SITEMAP_TTL_S", "300")

    scans = []
    real_scan = books_api._scan_sitemap

    async def counting(conn):
        scans.append(1)
        return await real_scan(conn)

    monkeypatch.setattr(books_api, "_scan_sitemap", counting)
    clock = [1000.0]
    monkeypatch.setattr(books_api.time, "monotonic", lambda: clock[0])

    def slugs():
        body = client.get("/app/sitemap").json()
        return sorted(i["slug"] for i in body["items"] if i["org"] == org)

    assert slugs() == ["first"]
    assert slugs() == ["first"]
    assert len(scans) == 1

    # A new Public item, inside the TTL: still the cached list.
    key = {"Authorization": f"Bearer {client.post('/app/credentials', headers=headers).json()['key']}"}
    made = client.post("/api/documents", headers=key, json={
        "title": "Second", "markdown": "# second\n\nBody.\n", "project": "lab", "tags": ["t", "u"],
        "source_repo": "lab", "date": "2026-03-01", "slug": "second"})
    assert made.status_code == 201, made.text
    assert client.put(f"/app/documents/{made.json()['id']}/share", json={"state": "public"},
                      headers=headers).status_code == 200
    clock[0] += 299
    assert slugs() == ["first"]
    assert len(scans) == 1

    # After the TTL: one more scan, and the new item is listed.
    clock[0] += 2
    assert slugs() == ["first", "second"]
    assert len(scans) == 2


# -- claim 3: the size cap ---------------------------------------------------------------


def test_a_document_over_the_size_cap_is_a_422_that_writes_nothing(documents_client):
    client, _ = documents_client
    headers, _tenant = _signup(client, f"limits-{uuid4()}@example.com")
    _project(client, headers, "lab")
    key = {"Authorization": f"Bearer {client.post('/app/credentials', headers=headers).json()['key']}"}
    huge = "# big\n\n" + ("word " * 110_000)  # about 550 KB, past the 512 KB md body cap
    res = client.post("/api/documents", headers=key, json={
        "title": "Big", "markdown": huge, "project": "lab", "tags": ["t", "u"], "source_repo": "lab",
        "date": "2026-03-01", "slug": "big"})
    assert res.status_code == 422, res.text
    assert "body-too-large" in res.text
    listed = client.get("/app/documents", headers=headers).json()
    assert listed["total"] == 0


# -- claim 4: the embed timeout ----------------------------------------------------------


def test_a_hanging_embed_is_cut_and_the_next_publish_completes(monkeypatch):
    from server import embeddings

    monkeypatch.setenv("KB_EMBED_TIMEOUT_S", "0.5")
    release = threading.Event()
    stored: list[str] = []

    def fake_embed(texts, *, kind, retries=0):
        text_ = list(texts)[0]
        if text_.startswith("hang"):
            release.wait(30)  # a provider call that never answers
        return [[1.0, 0.0]]

    monkeypatch.setattr(embeddings, "embed_texts", fake_embed)

    def task(title: str):
        def _task() -> None:
            embeddings.embed_texts([embeddings.document_input(title, "body")], kind="document")
            stored.append(title)
        return _task

    publish.reset_last_error()
    started = time.monotonic()
    publish.submit("embed stalled.md", task("hang"))
    publish.submit("embed next.md", task("next"))
    try:
        assert publish.drain(timeout=10)
        assert time.monotonic() - started < 5
        assert stored == ["next"]
        assert "embed stalled.md" in (publish.last_error() or "")
        assert "cut after" in (publish.last_error() or "")
    finally:
        release.set()
        publish.reset_last_error()


# -- claim 5: design retention --------------------------------------------------------


def _share(client, account, build_id: str) -> None:
    res = client.post(
        f"/app/projects/{account['project']}/design/builds/{build_id}/share",
        json={"on": True}, headers=account["session"],
    )
    assert res.status_code == 200, res.text


def test_a_project_keeps_its_newest_builds_and_never_a_shared_one_goes(db, monkeypatch):  # noqa: F811
    client, _sync, tmp_path = db
    monkeypatch.setenv("KB_DESIGN_KEEP_BUILDS", "2")
    account = _account(client)
    ids = []
    for _ in range(2):
        res = _publish(client, account)
        assert res.status_code == 201, res.text
        ids.append(res.json()["build"]["id"])
    _share(client, account, ids[0])  # the oldest is shared: it stays

    third = _publish(client, account)
    assert third.status_code == 201, third.text
    ids.append(third.json()["build"]["id"])
    listed = [b["id"] for b in client.get(f"/app/projects/{account['project']}/design/builds",
                                          headers=account["session"]).json()["builds"]]
    # The oldest unshared one (the second) went, row and files; the shared first stayed.
    assert listed == [ids[2], ids[0]]
    assert ids[1] not in _builds_on_disk(tmp_path)
    assert {ids[0], ids[2]} <= set(_builds_on_disk(tmp_path))


# -- claim 6: the operator's daily pool mail ---------------------------------------------


def test_a_pool_past_its_alert_share_mails_once_a_day():
    sent = []
    day = datetime(2026, 12, 2, 9, tzinfo=UTC)

    def note(used: int, at: datetime) -> bool:
        return anyio.run(lambda: limits.note_pool("design builds", used, 100, now=at, send=sent.append))

    assert note(79, day) is False  # under 80%: no mail
    assert note(80, day) is True
    assert note(95, day + timedelta(hours=1)) is False  # the same UTC day: no second mail
    assert note(99, day + timedelta(hours=14)) is False
    assert note(90, day + timedelta(days=1)) is True  # the next day: one more
    assert len(sent) == 2
    assert "design builds" in sent[0]["Subject"] and "80%" in sent[0]["Subject"]


def test_attachment_uploads_past_the_alert_share_mail_the_operator_once(fb, monkeypatch):  # noqa: F811
    monkeypatch.setenv("KB_SMTP_HOST", "smtp.example")
    monkeypatch.setenv("KB_SMTP_FROM", "alerts@example.com")
    monkeypatch.setenv("KB_OPERATOR_MAIL_TO", f"operator-{uuid4().hex}@example.com")
    monkeypatch.setenv("KB_POOL_ALERT_RATIO", "0.01")
    owner = _fb_signup(fb)
    key = _key(fb, owner, scope="capture")
    from server.feedback.service import get_feedback_service

    stored = fb.portal.call(get_feedback_service().attachment_bytes)
    monkeypatch.setenv("KB_FEEDBACK_ATTACHMENTS_TOTAL_MAX_BYTES", str(stored + 5 * len(PNG)))

    for _ in range(3):
        assert _upload(fb, _h(key)).status_code == 201
    mails = [m for m in fb.sent if "Feedback attachments pool" in m["Subject"]]
    assert len(mails) == 1
    assert mails[0]["To"].startswith("operator-")
