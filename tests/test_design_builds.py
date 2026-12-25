"""Design builds: publish, list and delete with a workspace key; members' reads and the
share switch; the design origin's tickets, cookies and share links.

Postgres-gated like its neighbours: runs only with a disposable Postgres via
``KB_TEST_DATABASE_URL`` and skips otherwise. Each rule has its
test: the upload cap (declared and streamed), refusals that store nothing, every
publish kept newest first with its facts, a private build's share refused, delete
removing the row and the files and its host answering 404; on the design origin, a
member only through a ticket for that build and that member, used once and within
its minute; a non-member never; a share link opening that one build while on, and
neither the link nor an open tab after it is off; ``frame-ancestors`` on every answer.
Every answer about a build names its viewer on the app, and every refusal on a build's
host links there. What the retired notes left behind (their read with a key, their tables,
a share cookie that names a writer) breaks nothing.
"""

from __future__ import annotations

import io
import json
import os
import tarfile
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.pool import NullPool

_RAW_DSN = os.environ.get("KB_TEST_DATABASE_URL")
_SECRET = "test-design-secret-0123456789abcdef"
_APP = "https://app.example"
_KEY_HEADERS = {"X-Sikstack-Checkout": "test-checkout"}

MANIFEST = {
    "$design": "sikstack-design-build",
    "source": {"repo": "platform", "commit": "c0ffee1234", "branch": "feat/design", "dirty": True},
    "recording": {"file": "design/data/sample/recording.json", "name": "sample"},
    "pages": [{"name": "Home", "entry": "/", "order": 1}, {"name": "System", "entry": "/system/", "order": 2}],
}


def numbered(manifest: dict) -> dict:
    """The manifest with its pages, and each page's states, numbered by their place."""

    def by_place(items: list[dict]) -> list[dict]:
        return [{**item, "order": n} for n, item in enumerate(items, 1)]

    pages = [{**p, "states": by_place(p["states"])} if "states" in p else p for p in manifest["pages"]]
    return {**manifest, "pages": by_place(pages)}


def _url(raw: str) -> str:
    return make_url(raw).set(drivername="postgresql+psycopg").render_as_string(hide_password=False)


@pytest.fixture
def db(tmp_path, monkeypatch):
    if not _RAW_DSN:
        pytest.skip("set KB_TEST_DATABASE_URL to a disposable Postgres to run the design tests")
    url = _url(_RAW_DSN)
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
    monkeypatch.setenv("KB_DESIGN_BUILDS_DIR", str(tmp_path / "builds"))
    monkeypatch.setenv("KB_DESIGN_PAGES_ORIGIN", "http://{label}.pages.test")
    monkeypatch.setenv("KB_DESIGN_LEGACY_ORIGIN", "http://{build}.design.test")
    monkeypatch.setenv("KB_DESIGN_APP_ORIGIN", _APP)
    monkeypatch.setenv("KB_DESIGN_SECRET", _SECRET)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("KB_AUTH_RATE_LIMIT", "0")

    import server.api_auth as api_auth
    import server.persistence.engine as engine_mod
    from sqlalchemy.ext.asyncio import create_async_engine

    # Two apps (the API and the design origin) run on separate event loops in one
    # test: a pool-less engine opens each connection on the loop that uses it.
    engine_mod._engine = create_async_engine(url, poolclass=NullPool)
    engine_mod._session_maker = None
    api_auth._tenant_one_cache = None

    from server.main import app

    try:
        with TestClient(app) as client:
            yield client, sync_engine, tmp_path
    finally:
        api_auth._tenant_one_cache = None
        engine_mod._engine = None
        engine_mod._session_maker = None
        sync_engine.dispose()


def store_as(engine, build_id: str, manifest) -> None:
    """Put this manifest on a stored build's row, as a server that asked less of a manifest stored it."""

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE design_builds SET manifest = CAST(:m AS jsonb) WHERE id = :i"),
            {"m": json.dumps(manifest), "i": build_id},
        )


def _account(client: TestClient) -> dict:
    res = client.post(
        "/auth/signup", json={"email": f"acct-{uuid4().hex}@example.com", "password": "hunter2pass"}
    )
    assert res.status_code == 201, res.text
    body = res.json()
    session = {"Authorization": f"Bearer {body['token']}"}
    project = client.post("/app/projects", json={"name": f"p{uuid4().hex[:8]}"}, headers=session)
    assert project.status_code == 201, project.text
    pid = project.json()["project"]["id"]
    key = client.post(
        f"/app/projects/{pid}/credentials", json={"name": "ws", "scope": "workspace"}, headers=session
    )
    assert key.status_code == 201, key.text
    me = client.get("/auth/me", headers=session).json()
    return {
        "session": session,
        "project": pid,
        "key": {"Authorization": f"Bearer {key.json()['key']}", **_KEY_HEADERS},
        "user": me["user"]["id"],
    }


def _tar(manifest: dict | None = MANIFEST, extra: dict[str, bytes] | None = None) -> bytes:
    files = {
        "index.html": b"<!doctype html><title>home</title>",
        "system/index.html": b"<!doctype html><title>system</title>",
        "_next/static/app.js": b"console.log('build')",
        "404.html": b"<!doctype html><title>missing</title>",
        **(extra or {}),
    }
    if manifest is not None:
        files["manifest.json"] = json.dumps(manifest).encode()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _publish(client: TestClient, account: dict, body: bytes | None = None, **kwargs):
    return client.post(
        f"/api/design/{account['project']}/builds",
        content=_tar(**kwargs) if body is None else body,
        headers={**account["key"], "Content-Type": "application/gzip"},
    )


def _name(build_id: str) -> str | None:
    """A build's friendly name, read from its row."""

    engine = create_engine(_url(_RAW_DSN))
    try:
        with engine.connect() as conn:
            return conn.execute(text("SELECT name FROM design_builds WHERE id = :i"), {"i": build_id}).scalar()
    finally:
        engine.dispose()


def _host(build_id: str) -> str:
    """The build's friendly host (an unknown build: a well-formed name nobody has)."""

    return f"{_name(build_id) or 'no-such-build000'}.pages.test"


def _at(host: str) -> TestClient:
    from server.design_serve import app as design_app

    return TestClient(design_app, base_url=f"http://{host}", follow_redirects=False)


def _origin(build_id: str) -> TestClient:
    """A browser at the build's friendly address."""

    return _at(_host(build_id))


def _ticket_url(client: TestClient, account: dict, build_id: str, path: str | None = None, *, exact: bool = False) -> str:
    payload: dict = {}
    if path:
        payload["path"] = path
    if exact:
        payload["exact"] = True
    res = client.post(
        f"/app/projects/{account['project']}/design/builds/{build_id}/open",
        json=payload,
        headers=account["session"],
    )
    assert res.status_code == 200, res.text
    return res.json()["url"]


def _enter(origin: TestClient, url: str):
    parts = urlsplit(url)
    return origin.get(f"{parts.path}?{parts.query}")


def _builds_on_disk(tmp_path) -> list[str]:
    root = tmp_path / "builds"
    return sorted(p.name for p in root.iterdir() if not p.name.startswith(".")) if root.exists() else []


def _staging_empty(tmp_path) -> bool:
    staging = tmp_path / "builds" / ".staging"
    return not staging.exists() or not any(staging.iterdir())


# --- publish, list, delete ----------------------------------------------------------


def test_an_upload_over_the_cap_is_refused_naming_its_size_and_the_cap(db, monkeypatch):
    client, engine, tmp_path = db
    owner = _account(client)
    import server.design.settings as design_settings

    body = _tar(extra={"pad.bin": os.urandom(4096)})
    monkeypatch.setattr(design_settings, "MAX_UPLOAD_BYTES", len(body) - 1)
    declared = _publish(client, owner, body)
    assert declared.status_code == 413
    assert declared.json()["detail"] == (
        f"the upload is {len(body):,} bytes (0.0 MB): the cap is 0.0 MB compressed"
    )

    def chunks():
        yield body[:1000]
        yield body[1000:]

    streamed = client.post(
        f"/api/design/{owner['project']}/builds", content=chunks(), headers=owner["key"]
    )
    # Read whole (and dropped) up to the drain limit, so the line names its real size.
    assert streamed.status_code == 413 and streamed.json()["detail"] == declared.json()["detail"]
    assert _builds_on_disk(tmp_path) == [] and _staging_empty(tmp_path)
    with engine.connect() as conn:
        assert conn.execute(
            text("SELECT count(*) FROM design_builds WHERE project_id = :p"), {"p": owner["project"]}
        ).scalar_one() == 0


def test_a_refused_archive_stores_nothing(db):
    client, engine, tmp_path = db
    owner = _account(client)
    link = io.BytesIO()
    with tarfile.open(fileobj=link, mode="w:gz") as archive:
        data = json.dumps(MANIFEST).encode()
        info = tarfile.TarInfo("manifest.json")
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
        sym = tarfile.TarInfo("index.html")
        sym.type = tarfile.SYMTYPE
        sym.linkname = "/etc/passwd"
        archive.addfile(sym)
    for body, said in [
        (_tar({**MANIFEST, "pages": [{"name": "Home", "entry": "/"}]}), 'the page / has no "order"'),
        (link.getvalue(), "a symbolic link"),
        (_tar(manifest=None), "no manifest.json"),
        (_tar(manifest={"$design": "nope"}), "not marked $design: sikstack-design-build"),
        (b"not a tarball", "not a readable tar.gz"),
    ]:
        res = _publish(client, owner, body)
        assert res.status_code == 400 and said in res.json()["detail"], res.text
    listed = client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"])
    assert listed.json() == {"builds": []}
    assert _builds_on_disk(tmp_path) == [] and _staging_empty(tmp_path)


def test_a_build_whose_pages_the_host_would_not_find_is_refused_and_a_next_export_opens(db):
    client, _engine, tmp_path = db
    owner = _account(client)
    pages = [{"name": "Brands", "entry": "/brands"}, {"name": "Brand", "entry": "/brands/lantern"}]
    broken = _publish(client, owner, manifest=numbered({**MANIFEST, "pages": MANIFEST["pages"] + pages}))
    assert broken.status_code == 400
    detail = broken.json()["detail"]
    assert detail.startswith("the page /brands has no file in the build: a page's file sits at <route>.html or")
    assert detail.endswith(" (+1 more)") and len(detail) < 300
    assert client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]).json() == {"builds": []}
    assert _builds_on_disk(tmp_path) == [] and _staging_empty(tmp_path)

    exported = {"brands.html": b"<title>brands</title>", "brands/lantern.html": b"<title>brand</title>"}
    good = _publish(client, owner, manifest=numbered({**MANIFEST, "pages": MANIFEST["pages"] + pages}), extra=exported)
    assert good.status_code == 201, good.text
    build_id = good.json()["build"]["id"]
    origin = _origin(build_id)
    _enter(origin, _ticket_url(client, owner, build_id, "/brands"))
    for path, title in [("/brands", b"brands"), ("/brands/lantern", b"brand"), ("/system/", b"system")]:
        res = origin.get(path)
        assert res.status_code == 200 and b"<title>" + title + b"</title>" in res.content, (path, res.status_code)
    assert origin.get("/brands/").status_code == 404


def test_a_build_with_a_page_at_a_path_the_host_answers_itself_is_refused(db):
    # The host answers /_pages (the page list), /_open, /_share/<token> and /_healthz before any file,
    # so a page there is one nobody reaches: refused at publish, naming it, with nothing stored.
    client, _engine, tmp_path = db
    owner = _account(client)
    files = {"_pages.html": b"<title>mine</title>", "_open.html": b"o", "_share/x.html": b"s", "_healthz.html": b"h"}
    for entry in ("/_pages", "/%5Fpages", "/_open", "/_share/x", "/_healthz"):
        for manifest in (
            numbered({**MANIFEST, "pages": MANIFEST["pages"] + [{"name": "Mine", "entry": entry}]}),
            {**MANIFEST, "options": {"name": "O", "entry": "/", "directions": [{"key": "a", "label": "A", "entry": entry}]}},
        ):
            res = _publish(client, owner, manifest=manifest, extra=files)
            assert res.status_code == 400, (entry, res.text)
            detail = res.json()["detail"]
            assert entry in detail and "\n" not in detail and len(detail) < 300, detail
    assert client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]).json() == {"builds": []}
    assert _builds_on_disk(tmp_path) == [] and _staging_empty(tmp_path)
    beside = numbered({**MANIFEST, "pages": MANIFEST["pages"] + [{"name": "Beside", "entry": "/_pages/"}]})
    good = _publish(client, owner, manifest=beside, extra={"_pages/index.html": b"<title>beside</title>"})
    assert good.status_code == 201, good.text


#: Manifests a server that asked less of one stored with a 201: every reader still opens the build.
STORED_BEFORE = {
    "no numbers": {"pages": [{"name": "System", "entry": "/system/"}, {"name": "Home", "entry": "/"}]},
    "an entry that is a number": {"pages": [{"name": "Home", "entry": "/"}, {"name": "Odd", "entry": 5}]},
    "a null page": {"pages": [None, {"name": "Home", "entry": "/"}]},
    "pages as an object": {"pages": {"home": {"entry": "/"}}},
    "states as an object": {"pages": [{"name": "Home", "entry": "/", "states": {"a": "A"}}]},
    "states as strings": {"pages": [{"name": "Home", "entry": "/", "states": ["a", "b"]}]},
    "a state without a label": {"pages": [{"name": "Home", "entry": "/", "states": [{"key": "a"}]}]},
    "two pages at one address": {"pages": [{"name": "Home", "entry": "/"}, {"name": "Again", "entry": "/"}]},
    "a query in an entry": {"pages": [{"name": "Home", "entry": "/"}, {"name": "Calm", "entry": "/system/?direction=a"}]},
    "a fragment in an entry": {"pages": [{"name": "Home", "entry": "/"}, {"name": "Top", "entry": "/system/#top"}]},
    "two slashes": {"pages": [{"name": "Home", "entry": "/"}, {"name": "Odd", "entry": "//system/"}]},
    "names that are no text": {"pages": [{"name": {"en": "Home"}, "route": 5, "entry": "/"}]},
    "options without directions": {"pages": [{"name": "Home", "entry": "/"}], "options": {"entry": "/options/"}},
    "directions without a file or a label": {
        "pages": [{"name": "Home", "entry": "/"}],
        "options": {"entry": "/options/", "directions": [{"key": "a", "entry": "/nope/"}, {"key": "b", "label": "B", "entry": "/nope/"}]},
    },
    "a round of nothing": {"pages": [{"name": "Home", "entry": "/"}], "round": {"pages": ["/gone/"], "states": "x", "changes": 3}},
    "no manifest at all": [],
}


@pytest.mark.parametrize("shape", STORED_BEFORE)
def test_a_build_stored_before_the_rule_still_opens_everywhere(db, monkeypatch, shape):
    client, engine, tmp_path = db
    owner = _account(client)
    export = tmp_path / "frame-export"
    export.mkdir()
    (export / "index.html").write_text("<title>frame</title>")
    monkeypatch.setenv("KB_DESIGN_FRAME_DIR", str(export))
    a = _publish(client, owner).json()["build"]["id"]
    store_as(engine, a, STORED_BEFORE[shape])

    one = client.get(f"/app/projects/{owner['project']}/design/builds/{a}", headers=owner["session"])
    assert one.status_code == 200, one.text
    shown = one.json()["manifest"]
    # What the app's viewer reads without a check of its own: lists, with text where it draws text.
    for page in shown["pages"]:
        assert page["entry"].startswith("/") and isinstance(page["name"], str), page
        assert all(isinstance(s["key"], str) and isinstance(s["label"], str) for s in page["states"]), page
    if "options" in shown:
        assert all(isinstance(d[k], str) for d in shown["options"]["directions"] for k in ("key", "label", "entry"))

    member = _origin(a)
    assert _enter(member, _ticket_url(client, owner, a)).status_code == 303
    listed = member.get("/_pages")
    read = member.get("/_review/api/build")
    assert listed.status_code == 200 and read.status_code == 200
    assert read.json()["pages"] == shown["pages"]
    assert [p["entry"] for p in shown["pages"]] == {
        "no numbers": ["/system/", "/"],
        "pages as an object": [],
        "two pages at one address": ["/", "/"],
        "a query in an entry": ["/", "/system/?direction=a"],
        "a fragment in an entry": ["/", "/system/#top"],
        "no manifest at all": [],
    }.get(shape, ["/"])
    # Its next version is published against it, and the lists still answer.
    second = client.post(
        f"/api/design/{owner['project']}/builds?revises={a}", content=_tar(),
        headers={**owner["key"], "Content-Type": "application/gzip"},
    )
    assert second.status_code == 201, second.text
    listed = client.get(f"/app/projects/{owner['project']}/design/builds", headers=owner["session"])
    assert [b["id"] for b in listed.json()["builds"]] == [second.json()["build"]["id"], a]


def test_the_numbers_order_the_apps_page_the_hosts_list_and_the_frame(db, monkeypatch):
    client, _engine, tmp_path = db
    owner = _account(client)
    export = tmp_path / "frame-export"
    export.mkdir()
    (export / "index.html").write_text("<title>frame</title>")
    monkeypatch.setenv("KB_DESIGN_FRAME_DIR", str(export))
    states = [{"key": "full", "label": "Full", "order": 9}, {"key": "usual", "label": "Usual", "order": 2}]
    pages = [{"name": "System", "entry": "/system/", "order": 20, "states": states}, {"name": "Home", "entry": "/", "order": 4}]
    a = _publish(client, owner, manifest={**MANIFEST, "pages": pages}).json()["build"]["id"]

    app = client.get(f"/app/projects/{owner['project']}/design/builds/{a}", headers=owner["session"]).json()["manifest"]
    member = _origin(a)
    entered = _enter(member, _ticket_url(client, owner, a))
    assert entered.headers["location"] == "/_review/?page=%2F"  # the first page by number
    for read in (app, member.get("/_review/api/build").json()):
        assert [p["name"] for p in read["pages"]] == ["Home", "System"]
        assert [s["key"] for s in read["pages"][1]["states"]] == ["usual", "full"]
    listed = member.get("/_pages").text
    assert listed.index(">Home<") < listed.index(">System<") < listed.index(">Usual<") < listed.index(">Full<")


def test_a_fault_of_the_servers_own_is_a_logged_500_that_says_so(db, monkeypatch, caplog):
    import errno
    from server.design import store

    client, _engine, tmp_path = db
    owner = _account(client)

    def full(*_args):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(store, "place", full)
    res = _publish(client, owner)
    assert res.status_code == 500
    assert res.json()["detail"] == (
        "the server could not store the build: a fault of its own, not the build's. Publish it again later"
    )
    assert any("No space left on device" in str(r.exc_info) for r in caplog.records if r.exc_info)
    assert _builds_on_disk(tmp_path) == [] and _staging_empty(tmp_path)
    assert client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]).json() == {"builds": []}


def test_every_publish_is_kept_newest_first_with_its_facts(db):
    client, _engine, tmp_path = db
    owner = _account(client)
    first = _publish(client, owner)
    assert first.status_code == 201, first.text
    second = _publish(client, owner)
    assert second.status_code == 201
    a, b = first.json()["build"], second.json()["build"]
    assert a["id"] != b["id"] and a["id"].startswith("b") and len(a["id"]) == 26
    assert first.json()["url"] == f"http://{a['name']}.pages.test/" and a["name"] == _name(a["id"])
    assert a["name"] != b["name"]
    for field, value in {
        "commit": "c0ffee1234", "branch": "feat/design", "dirty": True, "private": False,
        "recording": "design/data/sample/recording.json", "recording_name": "sample",
        "files": 5, "pages": 2, "options": False, "published_from": "test-checkout",
        "share": {"on": False}, "signed_at": None,
    }.items():
        assert a[field] == value, field
    assert a["size"] == sum(len(x) for x in [
        b"<!doctype html><title>home</title>", b"<!doctype html><title>system</title>",
        b"console.log('build')", b"<!doctype html><title>missing</title>", json.dumps(MANIFEST).encode(),
    ])
    by_key = client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]).json()["builds"]
    assert [x["id"] for x in by_key] == [b["id"], a["id"]]
    assert by_key[0]["published_at"] >= by_key[1]["published_at"]
    by_member = client.get(
        f"/app/projects/{owner['project']}/design/builds", headers=owner["session"]
    ).json()["builds"]
    assert [x["id"] for x in by_member] == [b["id"], a["id"]]
    assert by_member[0]["share"] == {"on": False, "url": None}
    one = client.get(
        f"/app/projects/{owner['project']}/design/builds/{a['id']}", headers=owner["session"]
    ).json()
    assert one["build"]["id"] == a["id"]
    assert one["manifest"] == {
        "pages": [{"name": "Home", "entry": "/", "states": []}, {"name": "System", "entry": "/system/", "states": []}]
    }
    assert _builds_on_disk(tmp_path) == sorted([a["id"], b["id"]])


def test_every_build_answer_leads_with_its_viewer_on_the_app(db):
    """The URL a member opens is the build's viewer on the app; its own host needs a ticket."""
    client, _engine, _tmp = db
    owner = _account(client)
    published = _publish(client, owner).json()
    a = published["build"]["id"]
    viewer = f"{_APP}/projects/{owner['project']}/design/{a}"
    assert published["viewer"] == viewer and published["build"]["viewer"] == viewer
    assert published["url"] == f"http://{_host(a)}/"
    by_key = client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]).json()["builds"]
    assert [b["viewer"] for b in by_key] == [viewer]
    base = f"/app/projects/{owner['project']}/design/builds"
    assert client.get(base, headers=owner["session"]).json()["builds"][0]["viewer"] == viewer
    assert client.get(f"{base}/{a}", headers=owner["session"]).json()["build"]["viewer"] == viewer


def test_only_the_projects_workspace_key_reaches_the_engine_routes(db):
    client, _engine, _tmp = db
    owner, other = _account(client), _account(client)
    base = f"/api/design/{owner['project']}/builds"
    assert client.get(base).status_code == 401
    assert client.get(base, headers=other["key"]).status_code == 404
    assert client.get(base, headers=owner["session"]).status_code == 403
    assert client.post(base, content=_tar(), headers=other["key"]).status_code == 404


def test_delete_removes_the_row_and_the_files_and_the_host_answers_404(db):
    client, engine, tmp_path = db
    owner = _account(client)
    build = _publish(client, owner).json()["build"]
    origin = _origin(build["id"])
    assert _enter(origin, _ticket_url(client, owner, build["id"])).status_code == 303
    assert origin.get("/").status_code == 200

    other = _account(client)
    assert client.delete(f"/api/design/{owner['project']}/builds/{build['id']}", headers=other["key"]).status_code == 404
    gone = client.delete(f"/api/design/{owner['project']}/builds/{build['id']}", headers=owner["key"])
    assert gone.status_code == 200 and gone.json() == {"deleted": build["id"]}
    with engine.connect() as conn:
        assert conn.execute(
            text("SELECT count(*) FROM design_builds WHERE id = :i"), {"i": build["id"]}
        ).scalar_one() == 0
    assert _builds_on_disk(tmp_path) == []
    assert client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]).json() == {"builds": []}
    for path in ("/", "/system/", "/_share/x", "/_open?t=x"):
        assert origin.get(path).status_code == 404, path
    assert client.delete(
        f"/api/design/{owner['project']}/builds/{build['id']}", headers=owner["key"]
    ).status_code == 404


# --- private builds and the share switch ---------------------------------------------


def test_a_build_from_a_local_recording_is_private_and_its_share_is_refused(db):
    client, _engine, _tmp = db
    owner = _account(client)
    manifest = {**MANIFEST, "recording": {"file": "design/data/local/acme.json", "name": "acme"}}
    build = _publish(client, owner, manifest=manifest).json()["build"]
    assert build["private"] is True
    res = client.post(
        f"/app/projects/{owner['project']}/design/builds/{build['id']}/share",
        json={"on": True},
        headers=owner["session"],
    )
    assert res.status_code == 409
    assert res.json()["detail"] == (
        "this build was made from a private recording (design/data/local/acme.json) and cannot be shared"
    )
    assert "\n" not in res.json()["detail"]
    listed = client.get(f"/app/projects/{owner['project']}/design/builds", headers=owner["session"]).json()
    assert listed["builds"][0]["share"] == {"on": False, "url": None}


# --- the design origin -----------------------------------------------------------------


def test_a_member_enters_only_by_a_fresh_ticket_for_that_build(db):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    b = _publish(client, owner).json()["build"]["id"]
    origin_a = _origin(a)

    assert origin_a.get("/").status_code == 403  # no cookie, no page
    url = _ticket_url(client, owner, a, "/system/")
    assert urlsplit(url).netloc == _host(a)
    entered = _enter(origin_a, url)
    assert entered.status_code == 303 and entered.headers["location"] == "/system/"
    cookie = entered.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/" in cookie
    assert "Domain" not in cookie and "Secure" not in cookie
    page = origin_a.get("/system/")
    assert page.status_code == 200 and b"system" in page.content
    assert origin_a.get("/_next/static/app.js").text == "console.log('build')"
    missing = origin_a.get("/nowhere/")
    assert missing.status_code == 404 and b"missing" in missing.content

    # The same ticket again, in a fresh browser: spent.
    assert _enter(_origin(a), url).status_code == 403
    # A ticket for build a, on build b's host: refused, and a's cookie opens nothing on b.
    origin_b = _origin(b)
    assert _enter(origin_b, _ticket_url(client, owner, a)).status_code == 403
    origin_b.cookies.set("sikstack_design", origin_a.cookies.get("sikstack_design"))
    assert origin_b.get("/").status_code == 403
    # An expired ticket (minted two minutes ago) is refused.
    from server.design import tokens

    stale = tokens.mint_ticket(_SECRET.encode(), a, owner["user"], now=time.time() - 120)
    assert _origin(a).get(f"/_open?t={stale}").status_code == 403
    # A forged one (another secret) too.
    forged = tokens.mint_ticket(b"another-secret-0123456789", a, owner["user"])
    assert _origin(a).get(f"/_open?t={forged}").status_code == 403


def test_a_non_member_gets_no_ticket_and_no_page(db):
    client, _engine, _tmp = db
    owner, stranger = _account(client), _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    base = f"/app/projects/{owner['project']}/design/builds"
    assert client.get(base, headers=stranger["session"]).status_code == 404
    assert client.get(f"{base}/{a}", headers=stranger["session"]).status_code == 404
    assert client.post(f"{base}/{a}/open", json={}, headers=stranger["session"]).status_code == 404
    assert client.post(f"{base}/{a}/share", json={"on": True}, headers=stranger["session"]).status_code == 404
    # Even a validly signed ticket naming the stranger is refused: membership is checked.
    from server.design import tokens

    theirs = tokens.mint_ticket(_SECRET.encode(), a, stranger["user"])
    origin = _origin(a)
    assert origin.get(f"/_open?t={theirs}").status_code == 403
    assert origin.get("/").status_code == 403
    # And a member cookie naming the stranger opens nothing either.
    origin.cookies.set("sikstack_design", tokens.member_cookie(_SECRET.encode(), a, stranger["user"]))
    assert origin.get("/").status_code == 403


def test_the_share_link_opens_that_build_only_while_on(db):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    b = _publish(client, owner).json()["build"]["id"]
    switch = f"/app/projects/{owner['project']}/design/builds/{a}/share"
    on = client.post(switch, json={"on": True}, headers=owner["session"])
    assert on.status_code == 200 and on.json()["build"]["share"]["on"] is True
    link = on.json()["build"]["share"]["url"]
    assert link.startswith(f"http://{_host(a)}/_share/")

    signed_out = _origin(a)
    entered = signed_out.get(urlsplit(link).path)
    assert entered.status_code == 303 and entered.headers["location"] == "/_pages"
    assert signed_out.get("/_pages").status_code == 200
    assert signed_out.get("/").status_code == 200
    # The same cookie on another build's host, and the link's token there: nothing.
    other = _origin(b)
    other.cookies.set("sikstack_design", signed_out.cookies.get("sikstack_design"))
    assert other.get("/").status_code == 403
    assert other.get(urlsplit(link).path).status_code == 403

    off = client.post(switch, json={"on": False}, headers=owner["session"])
    assert off.status_code == 200 and off.json()["build"]["share"] == {"on": False, "url": None}
    assert signed_out.get("/").status_code == 403  # the open tab
    assert signed_out.get("/system/").status_code == 403
    assert _origin(a).get(urlsplit(link).path).status_code == 403  # the link

    again = client.post(switch, json={"on": True}, headers=owner["session"]).json()["build"]["share"]["url"]
    assert again != link
    assert _origin(a).get(urlsplit(link).path).status_code == 403  # the old link stays closed
    assert signed_out.get("/").status_code == 403  # and so does the old tab
    fresh = _origin(a)
    assert fresh.get(urlsplit(again).path).status_code == 303 and fresh.get("/").status_code == 200


def test_a_share_link_with_next_lands_on_that_page_and_an_unsafe_next_on_the_list(db):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    switch = f"/app/projects/{owner['project']}/design/builds/{a}/share"
    link = urlsplit(client.post(switch, json={"on": True}, headers=owner["session"]).json()["build"]["share"]["url"]).path

    deep = _origin(a)
    entered = deep.get(link, params={"next": "/system/?state=empty"})
    assert entered.status_code == 303 and entered.headers["location"] == "/system/?state=empty"
    assert deep.cookies.get("sikstack_design")
    assert deep.get("/system/").status_code == 200
    for unsafe in (None, "", "https://evil.example/", "//evil.example/", "/\\evil", "\\\\evil", "/a\x01b", "system/"):
        origin = _origin(a)
        res = origin.get(link, params={} if unsafe is None else {"next": unsafe})
        assert res.status_code == 303 and res.headers["location"] == "/_pages", unsafe
        assert origin.get("/_pages").status_code == 200, unsafe

    client.post(switch, json={"on": False}, headers=owner["session"])
    for params in ({}, {"next": "/system/"}):
        refused = _origin(a).get(link, params=params)
        assert refused.status_code == 403 and "location" not in refused.headers, params


LIST_MANIFEST = numbered({
    **MANIFEST,
    "pages": [
        {"name": "All pages", "entry": "/"},
        {"name": "System", "route": "/system", "entry": "/system/", "states": [{"key": "empty", "label": "Empty"}]},
    ],
    "options": {
        "name": "Header",
        "entry": "/options/",
        "directions": [{"key": "a", "label": "Calm", "entry": "/options/?direction=a"}],
    },
    "round": {"pages": ["/system/"]},
})


def test_the_page_list_answers_any_admitted_cookie_and_nobody_else(db):
    """``/_pages``: the round's pages only, with their states, and ``/_pages?all=1`` (an old every-page address) the
    same round list, for a share cookie and a member cookie; the 403 page with no part of the build for no cookie,
    and once sharing is off. A build with no round lists every manifest page and the options' directions."""
    client, _engine, _tmp = db
    owner = _account(client)
    published = _publish(client, owner, manifest=LIST_MANIFEST, extra={"options/index.html": b"<title>options</title>"})
    assert published.status_code == 201, published.text
    a = published.json()["build"]["id"]
    viewer = f"{_APP}/projects/{owner['project']}/design/{a}"

    bare = _origin(a).get("/_pages")
    assert _links_to_viewer(bare, viewer) and "System" not in bare.text and "/system/" not in bare.text

    member = _origin(a)
    assert _enter(member, _ticket_url(client, owner, a)).headers["location"] == "/"  # members' open is unchanged
    round_ = member.get("/_pages", params={"anything": "1"})
    assert round_.status_code == 200 and round_.headers["content-type"].startswith("text/html")
    assert round_.headers["content-security-policy"] == f"frame-ancestors {_APP}"
    for part in ('href="/system/"', 'href="/system/?state=empty"', ">This round<", "1 page<", "Build c0ffee1"):
        assert part in round_.text, part
    for part in ('href="/"', "Calm", "_pages", "whole design", "Every page"):
        assert part not in round_.text, part  # the round names neither / nor the options, and no other list
    assert member.get("/_pages", params={"all": "1"}).text == round_.text  # an old every-page address: the round
    assert member.head("/_pages").status_code == 200

    no_round = {k: v for k, v in LIST_MANIFEST.items() if k != "round"}
    b = _publish(client, owner, manifest=no_round, extra={"options/index.html": b"<title>options</title>"})
    assert b.status_code == 201, b.text
    b = b.json()["build"]["id"]
    every = _origin(b)
    _enter(every, _ticket_url(client, owner, b))
    listed = every.get("/_pages")
    for part in ('href="/"', 'href="/system/"', 'href="/system/?state=empty"', 'href="/options/?direction=a"',
                 ">Calm<", ">All pages<", "2 pages", ">Pages<"):
        assert part in listed.text, part
    assert listed.text.index('href="/"') < listed.text.index('href="/system/"')
    assert every.get("/_pages", params={"all": "1"}).text == listed.text

    switch = f"/app/projects/{owner['project']}/design/builds/{a}/share"
    link = urlsplit(client.post(switch, json={"on": True}, headers=owner["session"]).json()["build"]["share"]["url"]).path
    guest = _origin(a)
    assert guest.get(link).headers["location"] == "/_pages"
    shared = guest.get("/_pages")
    assert shared.status_code == 200 and shared.text == round_.text  # the recipient opens the round
    assert guest.get("/_pages", params={"all": "1"}).text == round_.text
    client.post(switch, json={"on": False}, headers=owner["session"])
    closed = guest.get("/_pages")  # the open tab
    assert _links_to_viewer(closed, viewer) and "/system/" not in closed.text
    assert _origin(a).get(link).status_code == 403  # and the link


def test_a_members_open_with_no_or_an_unsafe_next_still_lands_on_home(db):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    from server.design import tokens

    for unsafe in (None, "", "//evil.example/", "/\\evil", "system/"):
        ticket = tokens.mint_ticket(_SECRET.encode(), a, owner["user"])
        params = {"t": ticket} if unsafe is None else {"t": ticket, "next": unsafe}
        res = _origin(a).get("/_open", params=params)
        assert res.status_code == 303 and res.headers["location"] == "/", unsafe


def test_a_private_builds_share_link_is_refused_even_with_next(db):
    client, engine, _tmp = db
    owner = _account(client)
    manifest = {**MANIFEST, "recording": {"file": "design/data/local/acme.json", "name": "acme"}}
    a = _publish(client, owner, manifest=manifest).json()["build"]["id"]
    # Force the row into the state the API refuses to make: a private build with sharing on.
    token = f"forced-{uuid4().hex}"
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE design_builds SET share_on = true, share_token = :token WHERE id = :id"), {"token": token, "id": a}
        )
    for params in ({}, {"next": "/system/"}):
        assert _origin(a).get(f"/_share/{token}", params=params).status_code == 403, params


def _way_back(viewer: str) -> str:
    """The refusal page's link to a viewer: the app's own page that moves on to it (the session is ``Strict``)."""

    project, build = viewer.rsplit("/projects/", 1)[1].split("/design/")
    return f"{_APP}/api/design/viewer?project={project}&amp;build={build}"


def _links_to_viewer(res, viewer: str) -> bool:
    return (
        res.status_code == 403
        and res.headers["content-type"].startswith("text/html")
        and f'href="{_way_back(viewer)}"' in res.text
        and "sign in and open" not in res.text
    )


def test_every_refusal_on_a_builds_host_links_to_its_viewer(db):
    """No ticket, a spent or stale ticket, a stranger's cookie, a share link that is off: each is
    still a 403 with no page, and each links to the build's viewer on the app, never a dead end."""
    client, _engine, _tmp = db
    owner, stranger = _account(client), _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    viewer = f"{_APP}/projects/{owner['project']}/design/{a}"
    from server.design import tokens

    bare = _origin(a)
    for path in ("/", "/system/", "/_next/static/app.js"):
        res = bare.get(path)
        assert _links_to_viewer(res, viewer), (path, res.text)
        assert b"home" not in res.content and b"console.log" not in res.content

    url = _ticket_url(client, owner, a)
    assert _enter(_origin(a), url).status_code == 303
    assert _links_to_viewer(_enter(_origin(a), url), viewer)  # spent
    stale = tokens.mint_ticket(_SECRET.encode(), a, owner["user"], now=time.time() - 120)
    assert _links_to_viewer(_origin(a).get(f"/_open?t={stale}"), viewer)
    theirs = tokens.mint_ticket(_SECRET.encode(), a, stranger["user"])
    assert _links_to_viewer(_origin(a).get(f"/_open?t={theirs}"), viewer)
    strangers = _origin(a)
    strangers.cookies.set("sikstack_design", tokens.member_cookie(_SECRET.encode(), a, stranger["user"]))
    assert _links_to_viewer(strangers.get("/"), viewer)

    switch = f"/app/projects/{owner['project']}/design/builds/{a}/share"
    link = urlsplit(client.post(switch, json={"on": True}, headers=owner["session"]).json()["build"]["share"]["url"]).path
    guest = _origin(a)
    assert guest.get(link).status_code == 303 and guest.get("/").status_code == 200
    client.post(switch, json={"on": False}, headers=owner["session"])
    off = _origin(a).get(link)
    assert _links_to_viewer(off, viewer) and "This share link is off." in off.text
    assert _links_to_viewer(guest.get("/system/"), viewer)  # the open tab


def test_every_design_origin_answer_carries_frame_ancestors_for_itself_and_the_app(db):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    origin = _origin(a)
    answers = [
        origin.get("/"),  # 403
        _enter(origin, _ticket_url(client, owner, a)),  # 303
        origin.get("/"),  # 200
        origin.get("/nowhere/"),  # 404 from the build
        origin.post("/"),  # 405
        _origin("bnosuchbuildaaaaaaaaaaaaaaa").get("/"),  # 404, no such build
        _at("bnosuchbuildaaaaaaaaaaaaaaa.design.test").get("/"),  # 404, no such build at an old host
        TestClient(__import__("server.design_serve", fromlist=["app"]).app, base_url="http://elsewhere.test").get("/"),
    ]
    assert [r.status_code for r in answers] == [403, 303, 200, 404, 405, 404, 404, 404]
    for res in answers:
        assert res.headers["content-security-policy"] == f"frame-ancestors {_APP}"
        assert res.headers["cross-origin-resource-policy"] == "same-origin"
        assert res.headers["x-content-type-options"] == "nosniff"
        assert res.headers["cache-control"] == "no-store, no-transform"
        assert res.headers["x-robots-tag"] == "noindex"


def test_open_refuses_an_off_host_path_and_a_server_without_a_secret(db, monkeypatch):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    base = f"/app/projects/{owner['project']}/design/builds/{a}/open"
    for bad in ("//evil.example/", "https://evil.example/", "\\\\evil", "system"):
        assert client.post(base, json={"path": bad}, headers=owner["session"]).status_code == 422, bad
    url = _ticket_url(client, owner, a, "/system/?state=empty")
    assert parse_qs(urlsplit(url).query)["next"] == ["/system/?state=empty"]
    monkeypatch.delenv("KB_DESIGN_SECRET")
    assert client.post(base, json={}, headers=owner["session"]).status_code == 503


def test_an_old_host_redirects_only_a_build_published_before_the_cutover(db, monkeypatch):
    """The old ``d-<build>`` host: a 301 to the friendly address for a build published before the move
    (``KB_DESIGN_LEGACY_CUTOVER``, else 2026-12-01T03:32:08Z), a 404 with no ``Location`` for any later one."""

    from datetime import UTC, datetime, timedelta

    client, engine, _tmp = db
    owner = _account(client)
    older = _publish(client, owner).json()["build"]
    time.sleep(0.05)
    newer = _publish(client, owner).json()["build"]
    with engine.connect() as conn:
        stamps = dict(conn.execute(
            text("SELECT id, published_at FROM design_builds WHERE id IN (:a, :b)"),
            {"a": older["id"], "b": newer["id"]},
        ).all())
    assert stamps[older["id"]] < stamps[newer["id"]]

    def old_host(build_id: str):
        return _at(f"{build_id}.design.test").get("/system/?state=empty")

    # The real cutover: every build made here is newer, so neither old host redirects.
    monkeypatch.delenv("KB_DESIGN_LEGACY_CUTOVER", raising=False)
    for build in (older, newer):
        res = old_host(build["id"])
        assert res.status_code == 404 and "location" not in res.headers, res.headers
        assert b"home" not in res.content and b"system" not in res.content

    # The cutover between the two: the older one's old host answers 301, the newer one's 404.
    between = stamps[older["id"]] + (stamps[newer["id"]] - stamps[older["id"]]) / 2
    monkeypatch.setenv("KB_DESIGN_LEGACY_CUTOVER", between.astimezone(UTC).isoformat())
    hit = old_host(older["id"])
    assert hit.status_code == 301 and hit.headers["location"] == f"http://{_host(older['id'])}/system/?state=empty"
    miss = old_host(newer["id"])
    assert miss.status_code == 404 and "location" not in miss.headers
    # Exactly at the cutover is not before it.
    monkeypatch.setenv("KB_DESIGN_LEGACY_CUTOVER", stamps[older["id"]].astimezone(UTC).isoformat())
    assert old_host(older["id"]).status_code == 404
    # A cutover after both: both redirect.
    monkeypatch.setenv("KB_DESIGN_LEGACY_CUTOVER", (datetime.now(UTC) + timedelta(days=1)).isoformat())
    assert [old_host(b["id"]).status_code for b in (older, newer)] == [301, 301]


# --- what the retired notes left behind ----------------------------------------------


def test_the_keys_notes_read_answers_an_empty_list_and_the_members_is_gone(db):
    client, _engine, _tmp = db
    owner, other = _account(client), _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    read = f"/api/design/{owner['project']}/builds/{a}/notes"
    answer = client.get(read, headers=owner["key"])
    assert answer.status_code == 200 and answer.json() == {"build": a, "notes": []}
    assert client.get(read).status_code == 401
    assert client.get(read, headers=other["key"]).status_code == 404
    assert client.get(read.replace(a, "b" + "a" * 25), headers=owner["key"]).status_code == 404
    assert client.get(
        f"/app/projects/{owner['project']}/design/builds/{a}/notes", headers=owner["session"]
    ).status_code == 404


def test_a_share_cookie_that_names_a_writer_still_opens_its_build(db):
    from server.design import tokens

    client, _engine, _tmp = db
    owner = _account(client)
    a = _publish(client, owner).json()["build"]["id"]
    switch = f"/app/projects/{owner['project']}/design/builds/{a}/share"
    link = client.post(switch, json={"on": True}, headers=owner["session"]).json()["build"]["share"]["url"]
    old = tokens._sign(
        tokens._COOKIE,
        _SECRET.encode(),
        {
            "b": a,
            "k": "s",
            "t": tokens.share_digest(link.rsplit("/", 1)[1]),
            "w": "a-writer-id",
            "x": int(time.time()) + 3600,
        },
    )
    visitor = _origin(a)
    visitor.cookies.set("sikstack_design", old)
    assert visitor.get("/").status_code == 200


@pytest.fixture
def migrated(monkeypatch):
    """A scratch database at the migrations' head, which ``db`` then uses: it holds the tables no model maps."""

    if not _RAW_DSN:
        pytest.skip("set KB_TEST_DATABASE_URL to a disposable Postgres to run the design tests")
    from alembic import command
    from alembic.config import Config

    name = f"kb_design_{uuid4().hex[:10]}"
    admin = create_engine(_url(_RAW_DSN), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    dsn = make_url(_RAW_DSN).set(database=name).render_as_string(hide_password=False)
    monkeypatch.setitem(globals(), "_RAW_DSN", dsn)
    monkeypatch.setenv("DATABASE_URL", _url(dsn))
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
    yield
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def test_a_build_and_an_account_with_stored_notes_are_still_deleted(migrated, db):
    client, engine, _tmp = db
    owner, writer = _account(client), _account(client)
    build = _publish(client, owner).json()["build"]["id"]
    email = client.get("/auth/me", headers=writer["session"]).json()["user"]["email"]
    with engine.begin() as conn:
        conn.execute(text("UPDATE design_builds SET last_pin = 1 WHERE id = :b"), {"b": build})
        conn.execute(
            text("INSERT INTO design_pins (build_id, n, entry, anchor, writer) VALUES (:b, 1, '/', '{}', :w)"),
            {"b": build, "w": f"u:{writer['user']}"},
        )
        conn.execute(
            text(
                "INSERT INTO design_notes (id, build_id, author_user_id, author_name, guest, writer, text) "
                "VALUES (gen_random_uuid(), :b, :u, 'M', false, :w, '@1 smaller')"
            ),
            {"b": build, "u": writer["user"], "w": f"u:{writer['user']}"},
        )

    def held() -> list[tuple]:
        with engine.connect() as conn:
            return [tuple(r) for r in conn.execute(text("SELECT build_id, author_user_id FROM design_notes")).all()]

    gone = client.request(
        "DELETE", "/app/account", json={"email": email, "password": "hunter2pass"}, headers=writer["session"]
    )
    assert gone.status_code == 200, gone.text
    assert held() == [(build, None)]
    row = f"/api/design/{owner['project']}/builds"
    assert [b["id"] for b in client.get(row, headers=owner["key"]).json()["builds"]] == [build]
    assert client.delete(f"{row}/{build}", headers=owner["key"]).status_code == 200
    assert held() == []
