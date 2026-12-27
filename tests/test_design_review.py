"""The review frame on the design host: ``/_review/`` on a build's friendly name.

Postgres-gated like ``test_design_builds`` (whose fixture and helpers it uses). The frame's
export (``KB_DESIGN_FRAME_DIR``, a stand-in folder here) is served under ``/_review/`` after the
admission every path gets (a member's or a share cookie; nobody else, never a frame session's
host); ``/_review/api/build`` is its read (pages, round, title, sharing, who looks); the ways in
land on the frame, the page list links into it, and a top-level visit to a frame page moves into
it. Every answer of a build's friendly name, the frame's included, carries ``frame-ancestors 'self'
<app>`` while the frame is served; every other answer (no export, a frame session's host, an old
host, a host that names no build) carries ``frame-ancestors <app>``. Without an export the host
answers as before the frame.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest

from server.design import manifest as manifests
from server.design import pages, review
from tests.test_design_builds import (  # noqa: F401 - the fixture
    _APP,
    LIST_MANIFEST,
    MANIFEST,
    _account,
    _at,
    _enter,
    _origin,
    _publish,
    _tar,
    _ticket_url,
    db,
    numbered,
    store_as,
)

CSP = f"frame-ancestors 'self' {_APP}"
#: Every answer where no frame is served: the app alone may frame it.
BASE_CSP = f"frame-ancestors {_APP}"
FRAME_HTML = b"<!doctype html><title>review frame</title>"

#: A round of two pages named against the manifest's order (the review order), one with states.
ROUND_MANIFEST = numbered({
    **MANIFEST,
    "pages": [
        {"name": "All pages", "entry": "/"},
        {"name": "System", "route": "/system", "entry": "/system/", "states": [
            {"key": "empty", "label": "Empty"}, {"key": "full", "label": "Full"},
        ]},
        {"name": "Feedback", "entry": "/feedback/"},
    ],
    "options": {
        "name": "Header",
        "entry": "/options/",
        "directions": [{"key": "a", "label": "Calm", "entry": "/options/?direction=a"}],
    },
    "round": {"pages": ["/feedback/", "/system/"]},
})
ROUND_FILES = {"feedback/index.html": b"<title>feedback</title>", "options/index.html": b"<title>options</title>"}


@pytest.fixture
def frame(tmp_path, monkeypatch):
    """A stand-in for the frame's export: its index, its own 404 and one asset."""

    folder = tmp_path / "frame-export"
    (folder / "_next" / "static").mkdir(parents=True)
    (folder / "index.html").write_bytes(FRAME_HTML)
    (folder / "404.html").write_bytes(b"<!doctype html><title>frame missing</title>")
    (folder / "_next" / "static" / "frame.js").write_bytes(b"console.log('frame')")
    monkeypatch.setenv("KB_DESIGN_FRAME_DIR", str(folder))
    return folder


def _shared(client, owner, build_id: str) -> str:
    switch = f"/app/projects/{owner['project']}/design/builds/{build_id}/share"
    on = client.post(switch, json={"on": True}, headers=owner["session"])
    assert on.status_code == 200, on.text
    return urlsplit(on.json()["build"]["share"]["url"]).path


def _member(client, owner, build_id: str, *, exact: bool = False):
    origin = _origin(build_id)
    assert _enter(origin, _ticket_url(client, owner, build_id, exact=exact)).status_code == 303
    return origin


def _round_build(client, owner) -> str:
    res = _publish(client, owner, manifest=ROUND_MANIFEST, extra=ROUND_FILES)
    assert res.status_code == 201, res.text
    return res.json()["build"]["id"]


def _framed_at(location: str) -> tuple[str, dict[str, list[str]]]:
    parts = urlsplit(location)
    return parts.path, parse_qs(parts.query)


# -- 1. the frame's files: after admission, on the friendly name only ---------------------------


def test_the_frame_is_served_to_a_member_and_a_share_cookie_and_nobody_else(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)

    bare = _origin(a)
    for path in ("/_review/", "/_review/_next/static/frame.js", "/_review/api/build"):
        res = bare.get(path)
        # The same refusal as any other path: a 403 with none of the frame or the build.
        assert res.status_code == 403 and b"review frame" not in res.content and b"console.log" not in res.content
        assert "/api/design/viewer?" in res.text, path
    assert bare.get("/").status_code == 403

    member = _member(client, owner, a)
    page = member.get("/_review/", params={"page": "/system/"})
    assert page.status_code == 200 and page.content == FRAME_HTML
    assert page.headers["content-type"].startswith("text/html")
    asset = member.get("/_review/_next/static/frame.js")
    assert asset.status_code == 200 and asset.text == "console.log('frame')"
    assert asset.headers["content-type"].startswith("text/javascript")
    missing = member.get("/_review/nowhere/")
    assert missing.status_code == 404 and b"frame missing" in missing.content  # the frame's own 404, not the build's
    # Nothing outside the export answers under the prefix: not the build's files, not the folder's neighbours.
    for escape in ("/_review/%2e%2e%2fmanifest.json", "/_review/%2e%2e/%2e%2e/index.html", "/_review/system/"):
        got = member.get(escape)
        assert got.status_code == 404 and b"frame missing" in got.content, escape
    assert member.get("/_review/api/other").status_code == 404
    assert member.head("/_review/").status_code == 200
    assert member.post("/_review/api/build").status_code == 405

    link = _shared(client, owner, a)
    guest = _origin(a)
    assert guest.get(link).status_code == 303
    assert guest.get("/_review/").content == FRAME_HTML
    # Sharing off closes the frame for the open tab, as every other path.
    client.post(f"/app/projects/{owner['project']}/design/builds/{a}/share", json={"on": False}, headers=owner["session"])
    assert guest.get("/_review/").status_code == 403
    assert guest.get("/_review/api/build").status_code == 403


def test_a_frame_sessions_host_never_serves_the_frame(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    res = client.post(f"/app/projects/{owner['project']}/design/builds/{a}/frame", headers=owner["session"])
    assert res.status_code == 200, res.text
    session = _at(urlsplit(res.json()["origin"]).netloc)
    assert session.get("/system/").status_code == 200  # the build, as before
    for path in ("/_review/", "/_review/api/build", "/_review/_next/static/frame.js"):
        got = session.get(path)
        assert got.status_code == 404 and b"review frame" not in got.content, path
    # Its page list keeps the build's own links: the viewer frames pages directly.
    listed = session.get("/_pages")
    assert 'href="/system/"' in listed.text and "/_review/" not in listed.text


def test_without_an_export_the_frame_is_a_404_and_the_ways_in_land_as_before(db, monkeypatch):
    client, _engine, tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    member = _origin(a)
    assert _enter(member, _ticket_url(client, owner, a)).headers["location"] == "/"
    assert member.get("/_review/").status_code == 404
    assert member.get("/_review/api/build").status_code == 404
    assert member.get("/system/", headers={"Sec-Fetch-Dest": "document"}).status_code == 200
    # A folder with no index.html is no export either.
    (tmp / "empty-export").mkdir()
    monkeypatch.setenv("KB_DESIGN_FRAME_DIR", str(tmp / "empty-export"))
    assert member.get("/_review/").status_code == 404
    link = _shared(client, owner, a)
    assert _origin(a).get(link).headers["location"] == "/_pages"


# -- 2. frame-ancestors 'self' <app> only where the frame is served --------------------------------


def test_frame_ancestors_self_only_where_the_frame_is_served(db, frame, monkeypatch):
    """Each host kind, frame set and unset: 'self' joins the app only on a build's friendly name while
    ``KB_DESIGN_FRAME_DIR`` serves the frame; every other answer is the app alone (as before the frame)."""

    from datetime import UTC, datetime, timedelta

    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    session = client.post(f"/app/projects/{owner['project']}/design/builds/{a}/frame", headers=owner["session"])
    frame_host = _at(urlsplit(session.json()["origin"]).netloc)
    monkeypatch.setenv("KB_DESIGN_LEGACY_CUTOVER", (datetime.now(UTC) + timedelta(days=1)).isoformat())
    elsewhere = _at("elsewhere.test")

    def answers(member):
        return {
            "named refused": _origin(a).get("/system/"),
            "named page": member.get("/system/", headers={"Sec-Fetch-Dest": "iframe"}),
            "named list": member.get("/_pages"),
            "named frame": member.get("/_review/"),
            "session page": frame_host.get("/system/", headers={"Sec-Fetch-Dest": "iframe"}),
            "session document": frame_host.get("/system/", headers={"Sec-Fetch-Dest": "document"}),
            "session 404": frame_host.get("/_review/"),
            "old host 301": _at(f"{a}.design.test").get("/system/"),
            "old host 404": _at("bnosuchbuildaaaaaaaaaaaaaaa.design.test").get("/"),
            "no build": _origin("bnosuchbuildaaaaaaaaaaaaaaa").get("/"),
            "unknown host": elsewhere.get("/"),
        }

    framed = answers(_member(client, owner, a))
    assert {k: r.status_code for k, r in framed.items()} == {
        "named refused": 403, "named page": 200, "named list": 200, "named frame": 200, "session page": 200,
        "session document": 200, "session 404": 404, "old host 301": 301, "old host 404": 404, "no build": 404,
        "unknown host": 404,
    }
    for kind, res in framed.items():
        assert res.headers["content-security-policy"] == (CSP if kind.startswith("named") else BASE_CSP), kind

    monkeypatch.delenv("KB_DESIGN_FRAME_DIR")
    unframed = answers(_member(client, owner, a))
    assert unframed["named page"].status_code == 200 and unframed["named frame"].status_code == 404
    for kind, res in unframed.items():
        assert res.headers["content-security-policy"] == BASE_CSP, kind


def test_a_friendly_names_refusals_before_its_build_is_found_say_self_while_the_frame_is_served(db, frame, monkeypatch):
    """A frame open on a build keeps loading pages from its host: once the build is deleted, or while the store is
    down, those answers render inside the frame (``'self'``) instead of the browser's own "refused to connect"."""

    from server.design import store
    from server.design_serve import DesignStoreError

    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    member = _member(client, owner, a)
    session = client.post(f"/app/projects/{owner['project']}/design/builds/{a}/frame", headers=owner["session"])
    frame_host = _at(urlsplit(session.json()["origin"]).netloc)
    assert member.get("/system/", headers={"Sec-Fetch-Dest": "iframe"}).headers["content-security-policy"] == CSP

    real_served_by_name = store.served_by_name
    real_frame_session = store.frame_session

    async def down(*_args, **_kwargs):
        raise DesignStoreError("down")

    def answers():
        got = {}
        monkeypatch.setattr(store, "served_by_name", down)
        monkeypatch.setattr(store, "frame_session", down)
        got["named 503 page"] = member.get("/system/", headers={"Sec-Fetch-Dest": "iframe"})
        got["named 503 frame read"] = member.get("/_review/api/build")
        got["session 503"] = frame_host.get("/system/", headers={"Sec-Fetch-Dest": "iframe"})
        monkeypatch.setattr(store, "served_by_name", real_served_by_name)
        monkeypatch.setattr(store, "frame_session", real_frame_session)
        # A friendly name's shape that no build holds reads as a deleted one (the host cannot tell them apart).
        got["never-named 404"] = _at("quiet-harbor-zz0000.pages.test").get("/system/")
        got["unknown host 404"] = _at("elsewhere.test").get("/")
        got["not a name 404"] = _at("no-such-build000.pages.test").get("/")
        return got

    def deleted():
        return {
            "named deleted page": member.get("/system/", headers={"Sec-Fetch-Dest": "iframe"}),
            "named deleted frame": member.get("/_review/"),
            "named deleted note": member.post("/_review/api/notes", json={"body": "x"}),
            "session deleted": frame_host.get("/system/", headers={"Sec-Fetch-Dest": "iframe"}),
        }

    framed = answers()
    assert {k: r.status_code for k, r in framed.items()} == {
        "named 503 page": 503, "named 503 frame read": 503, "session 503": 503, "never-named 404": 404,
        "unknown host 404": 404, "not a name 404": 404,
    }
    self_too = {"named 503 page", "named 503 frame read", "never-named 404"}
    for kind, res in framed.items():
        assert res.headers["content-security-policy"] == (CSP if kind in self_too else BASE_CSP), kind

    monkeypatch.delenv("KB_DESIGN_FRAME_DIR")
    for kind, res in answers().items():
        assert res.headers["content-security-policy"] == BASE_CSP, kind
    monkeypatch.setenv("KB_DESIGN_FRAME_DIR", str(frame))

    gone = client.delete(f"/api/design/{owner['project']}/builds/{a}", headers=owner["key"])
    assert gone.status_code in (200, 204), gone.text
    after = deleted()
    assert {k: r.status_code for k, r in after.items()} == {
        "named deleted page": 404, "named deleted frame": 404, "named deleted note": 404, "session deleted": 404,
    }
    assert b"does not exist, or was deleted" in after["named deleted page"].content
    for kind, res in after.items():
        assert res.headers["content-security-policy"] == (BASE_CSP if kind.startswith("session") else CSP), kind
    # Nothing else in the header set changes on these refusals.
    for kind, res in {**framed, **after}.items():
        assert res.headers["cross-origin-resource-policy"] == "same-origin", kind
        assert res.headers["cache-control"] == "no-store, no-transform", kind

    monkeypatch.delenv("KB_DESIGN_FRAME_DIR")
    for kind, res in deleted().items():
        assert res.headers["content-security-policy"] == BASE_CSP, kind


def test_every_answer_carries_the_design_origins_headers(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    origin = _origin(a)
    session = client.post(f"/app/projects/{owner['project']}/design/builds/{a}/frame", headers=owner["session"])
    frame_host = _at(urlsplit(session.json()["origin"]).netloc)
    answers = {
        "refused": origin.get("/_review/"),
        "open 303": _enter(origin, _ticket_url(client, owner, a)),
        "frame": origin.get("/_review/"),
        "frame read": origin.get("/_review/api/build"),
        "frame asset": origin.get("/_review/_next/static/frame.js"),
        "frame 404": origin.get("/_review/nowhere/"),
        "top-level 303": origin.get("/system/", headers={"Sec-Fetch-Dest": "document"}),
        "page": origin.get("/system/", headers={"Sec-Fetch-Dest": "iframe"}),
        "list": origin.get("/_pages"),
        "405": origin.post("/"),
        "session 404": frame_host.get("/_review/"),
        "session page": frame_host.get("/system/"),
        "no build": _origin("bnosuchbuildaaaaaaaaaaaaaaa").get("/_review/"),
        "old host": _at("bnosuchbuildaaaaaaaaaaaaaaa.design.test").get("/"),
        "healthz": origin.get("/_healthz"),
    }
    statuses = {k: r.status_code for k, r in answers.items()}
    assert statuses == {
        "refused": 403, "open 303": 303, "frame": 200, "frame read": 200, "frame asset": 200, "frame 404": 404,
        "top-level 303": 303, "page": 200, "list": 200, "405": 405, "session 404": 404, "session page": 200,
        "no build": 404, "old host": 404, "healthz": 200,
    }
    # 'self' only where the frame is served: a build's friendly name, once the build is found, while the host serves
    # the frame. A frame session's host never serves it, a host that names no build serves nothing, and a write
    # outside the frame's API and the health check are answered before any build is looked up.
    base = {"session 404", "session page", "no build", "old host", "healthz", "405"}
    for kind, res in answers.items():
        assert res.headers["content-security-policy"] == (BASE_CSP if kind in base else CSP), kind
        # Nothing else in the header set changes.
        assert res.headers["cross-origin-resource-policy"] == "same-origin", kind
        assert res.headers["x-content-type-options"] == "nosniff", kind
        assert res.headers["referrer-policy"] == "same-origin", kind
        assert res.headers["cache-control"] == "no-store, no-transform", kind
        assert res.headers["x-robots-tag"] == "noindex", kind
        assert "x-frame-options" not in res.headers, kind


# -- 3. the prefix is the host's: the upload refuses a page under it -----------------------------


def test_the_upload_refuses_a_manifest_page_under_the_frames_prefix(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    for entry in ("/_review/", "/_review/x/", "/%5Freview/x/"):
        manifest = numbered({**MANIFEST, "pages": [{"name": "Home", "entry": "/"}, {"name": "Mine", "entry": entry}]})
        res = _publish(
            client, owner, manifest=manifest,
            extra={"_review/index.html": b"<title>mine</title>", "_review/x/index.html": b"<title>mine</title>"},
        )
        assert res.status_code == 400, (entry, res.status_code, res.text)
        assert "/_review/..." in res.text and entry in res.text, res.text
    # A path beside the prefix is the build's own.
    beside = numbered({**MANIFEST, "pages": [{"name": "Home", "entry": "/"}, {"name": "Beside", "entry": "/_review"}]})
    res = _publish(client, owner, manifest=beside, extra={"_review.html": b"<title>beside</title>"})
    assert res.status_code == 201, res.text


# -- 4. the ways in land on the frame; the list and old links lead into it ------------------------


def test_open_and_share_land_on_the_frame_at_next_or_the_first_page(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)

    def opened(next_path: str | None) -> str:
        res = _enter(_origin(a), _ticket_url(client, owner, a, next_path))
        assert res.status_code == 303, res.text
        return res.headers["location"]

    # No next (the API's ticket then names ``/``, the build's front): the frame's first page, the round's first in
    # review order (not the manifest's first).
    assert opened(None) == "/_review/?page=%2Ffeedback%2F"
    assert opened("/") == "/_review/?page=%2Ffeedback%2F"
    assert opened("/system/") == "/_review/?page=%2Fsystem%2F"
    assert opened("/system") == "/_review/?page=%2Fsystem%2F"  # compared as the frame does: no slash at the end
    assert opened("/system/?state=full") == "/_review/?page=%2Fsystem%2F&state=full"
    assert opened("/system/?state=nope") == "/_review/?page=%2Fsystem%2F"  # a state it lacks: the frame picks
    # What the frame does not list lands where it says, as before.
    assert opened("/nowhere/") == "/nowhere/"
    assert opened("/options/?direction=a") == "/options/?direction=a"
    assert opened("/system/?state=full&x=1") == "/system/?state=full&x=1"  # a query of its own
    assert opened("/_review/?page=%2Fsystem%2F") == "/_review/?page=%2Fsystem%2F"

    link = _shared(client, owner, a)
    for params, want in [
        ({}, "/_review/?page=%2Ffeedback%2F"),
        ({"next": "/system/?state=empty"}, "/_review/?page=%2Fsystem%2F&state=empty"),
        ({"next": "//evil.example/"}, "/_review/?page=%2Ffeedback%2F"),  # unsafe: as if none
        ({"next": "/nowhere/"}, "/nowhere/"),
    ]:
        res = _origin(a).get(link, params=params)
        assert res.status_code == 303 and res.headers["location"] == want, (params, res.headers.get("location"))

    # A build with no round: every page is the frame's, the manifest's first first.
    no_round = {k: v for k, v in ROUND_MANIFEST.items() if k != "round"}
    b = _publish(client, owner, manifest=no_round, extra=ROUND_FILES).json()["build"]["id"]
    assert _enter(_origin(b), _ticket_url(client, owner, b)).headers["location"] == "/_review/?page=%2F"
    # A round of the options alone has no frame page: the ways in land as before.
    options_only = {**ROUND_MANIFEST, "round": {"pages": ["/options/"]}}
    c = _publish(client, owner, manifest=options_only, extra=ROUND_FILES).json()["build"]["id"]
    assert _enter(_origin(c), _ticket_url(client, owner, c)).headers["location"] == "/"
    assert _origin(c).get(_shared(client, owner, c)).headers["location"] == "/_pages"


def test_the_page_list_links_each_page_and_state_into_the_frame(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    listed = _member(client, owner, a).get("/_pages")
    assert listed.status_code == 200
    for part in (
        'href="/_review/?page=%2Ffeedback%2F"',
        'href="/_review/?page=%2Fsystem%2F"',
        'href="/_review/?page=%2Fsystem%2F&amp;state=empty"',
        'href="/_review/?page=%2Fsystem%2F&amp;state=full"',
    ):
        assert part in listed.text, part
    assert 'href="/system/"' not in listed.text and 'href="/feedback/"' not in listed.text
    # Review order: Feedback before System, as the round names them.
    assert listed.text.index("%2Ffeedback%2F") < listed.text.index("%2Fsystem%2F")
    # A build with no round keeps its directions as links to the build's own pages.
    no_round = {k: v for k, v in ROUND_MANIFEST.items() if k != "round"}
    b = _publish(client, owner, manifest=no_round, extra=ROUND_FILES).json()["build"]["id"]
    every = _member(client, owner, b).get("/_pages")
    assert 'href="/options/?direction=a"' in every.text and 'href="/_review/?page=%2F"' in every.text


def test_a_top_level_visit_to_a_frame_page_moves_into_the_frame(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    member = _member(client, owner, a)
    top = {"Sec-Fetch-Dest": "document"}
    for path, want in [
        ("/system/", "/_review/?page=%2Fsystem%2F"),
        ("/system", "/_review/?page=%2Fsystem%2F"),
        ("/system/?state=full", "/_review/?page=%2Fsystem%2F&state=full"),
        ("/feedback/", "/_review/?page=%2Ffeedback%2F"),
    ]:
        res = member.get(path, headers=top)
        assert res.status_code == 303 and res.headers["location"] == want, (path, res.headers.get("location"))
    # The frame's own load (an iframe), no Sec-Fetch-Dest, a HEAD, a page outside the round, a query of its own,
    # an asset and a page the build lacks: served as before.
    assert member.get("/system/", headers={"Sec-Fetch-Dest": "iframe"}).status_code == 200
    assert member.get("/system/").status_code == 200
    assert member.head("/system/", headers=top).status_code == 200
    assert member.get("/", headers=top).status_code == 200
    assert member.get("/system/?state=full&x=1", headers=top).status_code == 200
    assert member.get("/options/?direction=a", headers=top).status_code == 200
    assert member.get("/_next/static/app.js", headers=top).status_code == 200
    assert member.get("/nowhere/", headers=top).status_code == 404
    # Never before admission: a signed-out visit is the refusal, not a way into the frame.
    assert _origin(a).get("/system/", headers=top).status_code == 403


# -- 5. the frame's read --------------------------------------------------------------------------


def test_the_frames_read_names_the_pages_round_title_sharing_and_viewer(db, frame):
    client, engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    member = _member(client, owner, a)
    read = member.get("/_review/api/build")
    assert read.status_code == 200 and read.headers["content-type"] == "application/json"
    body = read.json()
    email = client.get("/auth/me", headers=owner["session"]).json()["user"]["email"]
    # A build published once is its design's one version (``test_design_versions`` has the chain).
    versions = body.pop("versions")
    assert versions["open"] == 1 and [(v["n"], v["build"], v["notes"], v["frame"]) for v in versions["list"]] == [
        (1, a, 0, "/_review/")
    ]
    assert body == {
        "title": "Build c0ffee1",
        "titleFallback": True,
        "pages": [
            {"name": "All pages", "entry": "/", "states": []},
            {"name": "System", "route": "/system", "entry": "/system/",
             "states": [{"key": "empty", "label": "Empty"}, {"key": "full", "label": "Full"}]},
            {"name": "Feedback", "entry": "/feedback/", "states": []},
        ],
        "round": {"pages": ["/feedback/", "/system/"]},
        "changes": None,
        "options": {"name": "Header", "entry": "/options/", "directions": [{"label": "Calm", "entry": "/options/?direction=a"}]},
        "shared": False,
        "viewer": {"kind": "member", "name": email.split("@")[0], "account": email},
    }

    link = _shared(client, owner, a)
    assert member.get("/_review/api/build").json()["shared"] is True
    guest = _origin(a)
    guest.get(link)
    read = guest.get("/_review/api/build").json()
    assert read["viewer"] == {"kind": "guest", "name": None} and read["shared"] is True
    assert email not in str(read)

    # A manifest stored before the upload read it strictly: its junk is left out, as in the page list.
    junk = {
        **MANIFEST,
        "pages": [
            {"name": "Home", "entry": "/", "states": [{"key": "a", "label": "A"}, {"key": 1}, "x"]},
            {"name": "<b>", "entry": "/system/"},
        ],
        "round": "nope",
    }
    b = _publish(client, owner).json()["build"]["id"]
    store_as(engine, b, junk)
    read = _member(client, owner, b).get("/_review/api/build").json()
    assert read["pages"] == [
        {"name": "Home", "entry": "/", "states": [{"key": "a", "label": "A"}]},
        {"name": "<b>", "entry": "/system/", "states": []},
    ]
    assert read["round"] is None and read["options"] is None


def test_the_frames_read_hands_the_rounds_states_through(db, frame):
    client, engine, _tmp = db
    owner = _account(client)
    # A round that names its states: the read keeps them, by entry, in the round's order.
    named = {**ROUND_MANIFEST, "round": {"pages": ["/feedback/", "/system/"], "states": {"/system/": ["full", "empty"]}}}
    a = _publish(client, owner, manifest=named, extra=ROUND_FILES).json()["build"]["id"]
    read = _member(client, owner, a).get("/_review/api/build").json()
    assert read["round"] == {"pages": ["/feedback/", "/system/"], "states": {"/system/": ["full", "empty"]}}
    # Another shape, in a build stored before the upload refused it, is read as no states: the round's pages alone.
    odd = {**ROUND_MANIFEST, "round": {"pages": ["/feedback/", "/system/"], "states": {"/system/": "full"}}}
    b = _round_build(client, owner)
    store_as(engine, b, odd)
    read = _member(client, owner, b).get("/_review/api/build").json()
    assert read["round"] == {"pages": ["/feedback/", "/system/"]}


def test_the_rounds_states_are_kept_only_where_its_pages_have_them():
    from server.design.manifest import read

    pages = ROUND_MANIFEST["pages"]

    def states(round_states, names=("/feedback/", "/system/")):
        kept = read({"pages": pages, "round": {"pages": list(names), "states": round_states}}).round
        return {entry: list(keys) for entry, keys in kept.states.items()}

    assert states({"/system/": ["full", "empty"], "/feedback/": []}) == {"/system/": ["full", "empty"]}
    # Not an object, an empty one, a value that is not a list, a list with something that is no state of the page, an
    # entry the round does not name: only what a page has is kept, and nothing raises.
    for odd in (["full"], {}, {"/system/": "full"}, {"/system/": {"full": 1}}, {"/system/": [2, "gone"]}, {"/other/": ["full"]}, None):
        assert states(odd) == {}, odd
    assert states({"/system/": ["full", 2, "gone", "full"]}) == {"/system/": ["full"]}
    assert states({"/system/": ["full"]}, names=["/feedback/"]) == {}


def test_a_member_who_left_reads_nothing(db, frame):
    client, engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    member = _member(client, owner, a)
    assert member.get("/_review/api/build").status_code == 200
    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(text("DELETE FROM tenant_members WHERE user_id = :u"), {"u": owner["user"]})
    assert member.get("/_review/api/build").status_code == 403
    assert member.get("/_review/").status_code == 403


def test_list_manifest_round_lands_on_its_one_page(db, frame):
    """``test_design_builds``' round build: its round names one page with a state."""

    client, _engine, _tmp = db
    owner = _account(client)
    res = _publish(client, owner, manifest=LIST_MANIFEST, extra={"options/index.html": b"<title>options</title>"})
    a = res.json()["build"]["id"]
    path, query = _framed_at(_enter(_origin(a), _ticket_url(client, owner, a)).headers["location"])
    assert path == "/_review/" and query == {"page": ["/system/"]}


def _long_state(entry: str, over: int = 0) -> dict:
    """A manifest whose one page, in its longest state at the longest width, is ``over`` past the limit as an address."""

    widest = max(len(f"&width={w}") for w in review.WIDTHS)
    key = "k" * (pages.MAX_NEXT - len(pages.frame_href(entry, "")) - widest + over)
    states = [{"key": "a", "label": "A", "order": 1}, {"key": key, "label": "Long", "order": 2}]
    return {**MANIFEST, "pages": [{"name": "Long", "entry": entry, "order": 1, "states": states}]}


@pytest.mark.parametrize("entry", ["/system/", "/my%20page/", "/한글/"])
def test_a_page_and_state_are_refused_when_their_address_at_a_width_is_over_the_limit(entry):
    files = {"system/index.html", "my page/index.html", "한글/index.html"}
    assert manifests.refusal(_long_state(entry), files) is None
    line = manifests.refusal(_long_state(entry, 1), files)
    assert line == (
        f"the page {entry} is over 2,048 characters as the review frame's address, with its longest state and a width: "
        'shorten its "entry", or its states\' "key"'
    )
    assert manifests.read(_long_state(entry, 1)).pages[0].states[1].label == "Long"  # stored before: it still opens


def test_a_version_step_lands_on_the_longest_page_and_state_the_upload_takes(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    long = _long_state("/my%20page/")
    key = long["pages"][0]["states"][1]["key"]
    extra = {"my page/index.html": b"<title>long</title>"}
    a = _publish(client, owner, manifest=long, extra=extra).json()["build"]["id"]
    b = client.post(
        f"/api/design/{owner['project']}/builds?revises={a}", content=_tar(manifest=long, extra=extra),
        headers={**owner["key"], "Content-Type": "application/gzip"},
    ).json()["build"]["id"]
    for width in review.WIDTHS:
        asked = f"/_review/api/version?build={a}&page=%2Fmy%2520page%2F&state={key}&width={width}"
        step = _member(client, owner, b).get(asked)
        assert step.status_code == 303, step.text
        landed = _enter(_origin(a), step.headers["location"]).headers["location"]
        assert _framed_at(landed) == ("/_review/", {"page": ["/my%20page/"], "state": [key], "width": [width]})


def test_build_read_suppresses_changes_on_solo_and_v1_builds():
    from server.design.review import build_read

    stale = {"pages": ["/feedback/"], "states": {}}
    v2_changes = {"pages": ["/system/"], "states": {"/system/": ["full"]}}

    solo = build_read(ROUND_MANIFEST, title="Solo Build", shared=False, member="alice@example.com", versions=None, changes=stale)
    assert solo["changes"] is None

    v1 = build_read(
        ROUND_MANIFEST,
        title="Round 1",
        shared=False,
        member="alice@example.com",
        versions={"open": 1, "list": [{"n": 1, "id": "baaaaaaaaaaaaaaaaaaaaaaaaa", "current": True}]},
        changes=stale,
    )
    assert v1["changes"] is None

    v2 = build_read(
        ROUND_MANIFEST,
        title="Round 2",
        shared=False,
        member="alice@example.com",
        versions={"open": 2, "list": [{"n": 1, "id": "baaaaaaaaaaaaaaaaaaaaaaaaa"}, {"n": 2, "id": "bbbbbbbbbbbbbbbbbbbbbbbbbb", "current": True}]},
        changes=v2_changes,
    )
    assert v2["changes"] == v2_changes
