"""Design builds on the user-pages domain: frame sessions, friendly names and the old hosts.

Postgres-gated like ``test_design_builds`` (whose fixture and helpers it uses). A frame
session's host admits its one member to its one build with no cookie, re-checked on every
request, and never hands out a ticket or a share entry; it ends, it dies with its build,
and its id is never stored. An old ``<build>`` host answers only a 301 to the friendly
address, path and query kept, an old ticket going to the viewer. On https the cookie is
``__Host-`` and a plain one a sibling could plant opens nothing.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from sqlalchemy import text

from tests.test_design_builds import (  # noqa: F401 - the fixture
    _APP,
    LIST_MANIFEST,
    _account,
    _at,
    _enter,
    _host,
    _origin,
    _publish,
    _ticket_url,
    db,
)

_SESSION_HOST = re.compile(r"s-[a-z2-7]{26}\.pages\.test")


def _frame(client, account: dict, build_id: str) -> str:
    res = client.post(
        f"/app/projects/{account['project']}/design/builds/{build_id}/frame", headers=account["session"]
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["expires_at"].endswith("Z")
    return urlsplit(body["origin"]).netloc


def test_a_frame_session_opens_its_build_with_no_cookie(db):
    client, _engine, _tmp = db
    owner = _account(client)
    published = _publish(client, owner, manifest=LIST_MANIFEST, extra={"options/index.html": b"<title>options</title>"})
    assert published.status_code == 201, published.text
    a = published.json()["build"]["id"]
    host = _frame(client, owner, a)
    assert _SESSION_HOST.fullmatch(host), host
    frame = _at(host)
    for path, part in [
        ("/", b"home"),
        ("/system/", b"system"),
        ("/options/?direction=a", b"options"),
        ("/_next/static/app.js", b"console.log"),
    ]:
        res = frame.get(path)
        assert res.status_code == 200 and part in res.content, (path, res.status_code)
        assert "set-cookie" not in res.headers
        assert res.headers["content-security-policy"] == f"frame-ancestors {_APP}"
        assert res.headers["referrer-policy"] == "same-origin"
    assert frame.get("/nowhere/").status_code == 404
    listed = frame.get("/_pages")
    assert listed.status_code == 200 and 'href="/system/"' in listed.text and ">This round<" in listed.text
    assert 'href="/"' not in listed.text  # the round's pages only: no whole design
    assert frame.get("/_pages", params={"all": "1"}).text == listed.text  # an old every-page address: the round
    # The host's ways in are the friendly name's, never a frame's.
    assert frame.get("/_open?t=x").status_code == 404
    assert frame.get("/_share/x").status_code == 404
    assert frame.post("/").status_code == 405
    # The friendly host itself still admits nobody without its cookie.
    assert _origin(a).get("/").status_code == 403


def test_a_frame_session_is_one_members_and_one_builds(db):
    client, engine, _tmp = db
    owner, stranger = _account(client), _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    b = _publish(client, owner, extra={"only-b.html": b"<title>only b</title>"}).json()["build"]["id"]
    # A stranger cannot mint one.
    refused = client.post(f"/app/projects/{owner['project']}/design/builds/{a}/frame", headers=stranger["session"])
    assert refused.status_code == 404
    host = _frame(client, owner, a)
    frame = _at(host)
    # Another build's path is not this build's: a's 404, none of b.
    other = frame.get("/only-b")
    assert other.status_code == 404 and b"only b" not in other.content
    assert _at(_frame(client, owner, b)).get("/only-b").status_code == 200
    # The id is never stored: only its digest.
    sid = host.split(".")[0][2:]
    with engine.connect() as conn:
        stored = conn.execute(text("SELECT sid_hash FROM design_frame_sessions")).scalars().all()
    assert stored and all(sid not in h for h in stored)
    # Leaving the org closes the frame on its next request: the refusal page, none of the build.
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM tenant_members WHERE user_id = :u"), {"u": owner["user"]}
        )
    gone = frame.get("/", headers={"Sec-Fetch-Dest": "iframe"})
    _framed_refusal(gone)
    # Opened at top level, the frame's host links the way back to the viewer.
    top = frame.get("/", headers={"Sec-Fetch-Dest": "document"})
    assert top.status_code == 403 and b"home" not in top.content
    assert f'/api/design/viewer?project={owner["project"]}&amp;build={a}"' in top.text


def _framed_refusal(res) -> None:
    """A frame session's refusal in the viewer's frame: none of the build, the reload line, and no
    link (the frame's sandbox bars the top navigation a link would need)."""

    assert res.status_code == 403 and b"home" not in res.content, res.status_code
    assert "has ended" in res.text and "Reload the page" in res.text
    assert "<a " not in res.text and "/api/design/viewer" not in res.text


def test_an_ended_unknown_or_deleted_frame_opens_nothing(db):
    client, engine, _tmp = db
    owner = _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    host = _frame(client, owner, a)
    frame = _at(host)
    assert frame.get("/").status_code == 200
    with engine.begin() as conn:
        conn.execute(text("UPDATE design_frame_sessions SET expires_at = now() - interval '1 second'"))
    _framed_refusal(frame.get("/"))
    _framed_refusal(frame.get("/system/", headers={"Sec-Fetch-Dest": "iframe"}))
    assert frame.get("/_next/static/app.js").status_code == 403
    top = frame.get("/", headers={"Sec-Fetch-Dest": "document"})
    assert top.status_code == 403 and "/api/design/viewer?" in top.text
    # Once a mint sweeps it, the session is unknown: a 404 that still says to reload.
    _frame(client, owner, a)
    swept = frame.get("/")
    assert swept.status_code == 404 and "Reload the page" in swept.text and b"home" not in swept.content
    # An unknown session, a malformed one, and a name-shaped label nobody has: 404.
    for unknown in ("s-" + "a" * 26, "s-" + "a" * 25, "s-AAAAAAAAAAAAAAAAAAAAAAAAAA", "no-such-build000"):
        assert _at(f"{unknown}.pages.test").get("/").status_code == 404, unknown
    # A fresh session, then the build deleted: its sessions go with it.
    fresh = _at(_frame(client, owner, a))
    assert fresh.get("/").status_code == 200
    assert client.delete(f"/api/design/{owner['project']}/builds/{a}", headers=owner["key"]).status_code == 200
    assert fresh.get("/").status_code == 404
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM design_frame_sessions WHERE build_id = :b"), {"b": a}).scalar_one() == 0


def test_minting_sweeps_ended_sessions(db):
    client, engine, _tmp = db
    owner = _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    _frame(client, owner, a)
    with engine.begin() as conn:
        conn.execute(text("UPDATE design_frame_sessions SET expires_at = now() - interval '1 second' WHERE build_id = :b"), {"b": a})
    _frame(client, owner, a)
    with engine.connect() as conn:
        left = conn.execute(text("SELECT count(*) FROM design_frame_sessions WHERE build_id = :b"), {"b": a}).scalar_one()
    assert left == 1


def test_an_old_host_redirects_to_the_friendly_address_and_serves_nothing(db, monkeypatch):
    client, _engine, _tmp = db
    # Only a build published before the cutover has an old host (``test_design_builds``'s cutover
    # test); this one is made now, so the cutover moves past it.
    monkeypatch.setenv("KB_DESIGN_LEGACY_CUTOVER", "2999-01-01T00:00:00Z")
    owner = _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    friendly = f"http://{_host(a)}"
    old = _at(f"{a}.design.test")
    for path, target in [
        ("/", "/"),
        ("/system/?state=empty", "/system/?state=empty"),
        ("/_share/tok-123?next=%2Fsystem%2F", "/_share/tok-123?next=%2Fsystem%2F"),
        ("/a%20b/", "/a%20b/"),
        ("/_next/static/app.js", "/_next/static/app.js"),
    ]:
        res = old.get(path)
        assert res.status_code == 301 and res.headers["location"] == friendly + target, (path, res.headers)
        assert b"home" not in res.content and b"console.log" not in res.content
        assert "set-cookie" not in res.headers
        assert res.headers["cache-control"] == "no-store, no-transform"
    assert old.head("/").status_code == 301
    # An old ticket address goes to the build's viewer, never into the build.
    ticket = old.get("/_open?t=abc&next=%2F")
    assert ticket.status_code == 301 and ticket.headers["location"] == f"{_APP}/projects/{owner['project']}/design/{a}"
    # The cookie from an old tab means nothing there either.
    entered = _origin(a)
    _enter(entered, _ticket_url(client, owner, a))
    old.cookies.set("sikstack_design", entered.cookies.get("sikstack_design"))
    assert old.get("/").status_code == 301
    # No such build, or a host neither pattern names: 404.
    assert _at("bnosuchbuildaaaaaaaaaaaaaaa.design.test").get("/").status_code == 404
    assert _at("elsewhere.test").get("/").status_code == 404


def test_an_https_pages_domain_sets_a_host_cookie_a_sibling_cannot_plant(db, monkeypatch):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    monkeypatch.setenv("KB_DESIGN_PAGES_ORIGIN", "https://{label}.pages.test")
    url = _ticket_url(client, owner, a)
    assert url.startswith(f"https://{_host(a)}/_open?t=")
    from server.design_serve import app as design_app
    from fastapi.testclient import TestClient

    browser = TestClient(design_app, base_url=f"https://{_host(a)}", follow_redirects=False)
    parts = urlsplit(url)
    entered = browser.get(f"{parts.path}?{parts.query}")
    assert entered.status_code == 303
    cookie = entered.headers["set-cookie"]
    assert cookie.startswith("__Host-sikstack_design=") and "Secure" in cookie and "Path=/" in cookie
    assert "Domain" not in cookie
    value = browser.cookies.get("__Host-sikstack_design")
    assert browser.get("/").status_code == 200
    # The same value under the plain name (what a sibling host could set for the whole domain): refused.
    planted = TestClient(design_app, base_url=f"https://{_host(a)}", follow_redirects=False)
    planted.cookies.set("sikstack_design", value)
    assert planted.get("/").status_code == 403
