"""How the design origin answers a path from a build's files, through its real request path.

One case table, ``web/design/scripts/serve-cases.json``, pins both this host and the
local ``design:serve`` (``web/tests/design-serve.test.ts``): the raw target's query and
fragment dropped, percent-decoded once as UTF-8 (a malformed escape, bytes that are not
UTF-8, a NUL or a path over the cap is no file), then the path as a file, then
``<path>.html``, then ``<path>/index.html``, else the build's ``404.html`` with a 404;
nothing outside the build's folder ever answers (traversal, an encoded traversal, a
folder named ``x.html``, a link out of the folder). No database needed.

Each row's ``path`` is sent as is, on a socket, to ``server.design_serve:app`` under a
real uvicorn (h11, as production runs it), with the build's row and a share cookie
standing in for the database: what the app answers is what ``serve`` makes of the
server's ``raw_path``, not a call to ``_file`` with a path the test decoded itself.
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
import uvicorn

from server.design import pages, settings, store, tokens
from server.design.store import BuildRecord, ServedBuild

CASES = json.loads(
    (Path(__file__).resolve().parents[1] / "web" / "design" / "scripts" / "serve-cases.json").read_text("utf-8")
)
_SECRET = "test-design-secret-0123456789abcdef"
_SHARE = "share-token-for-the-path-tests"
_BUILDS = {"withfour": True, "nofour": False}


def _build(tmp_path: Path, *, with_404: bool = True) -> Path:
    root = tmp_path / "build"
    for name in CASES["files"]:
        if name == "404.html" and not with_404:
            continue
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(name, encoding="utf-8")
    for name in CASES["outside"]:
        target = tmp_path / "outside" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"outside:{name}", encoding="utf-8")
    for name, target in CASES["symlinks"].items():
        os.symlink(target, root / name)
    return root


#: Each build's friendly name: the label its host is reached at (``server.design.names``' shape).
_NAMES = {"withfour": "with-four-aaaaaa", "nofour": "no-four-bbbbbb"}


def _served(build_id: str) -> ServedBuild:
    record = BuildRecord(
        id=build_id, name=_NAMES[build_id], project_id=uuid4(), source_commit=None, source_branch=None, source_dirty=None,
        recording_file=None, size_bytes=0, file_count=0, manifest={}, published_by=None, published_from=None,
        published_at=datetime.now(UTC), private=False, share_token=_SHARE, share_on=True,
    )
    return ServedBuild(build=record, tenant_id=uuid4())


@pytest.fixture(scope="module")
def host(tmp_path_factory) -> Iterator[dict[str, Path | int]]:
    """``server.design_serve:app`` on a free loopback port, serving one build per ``_BUILDS`` id."""

    folders = {bid: _build(tmp_path_factory.mktemp(bid), with_404=w) for bid, w in _BUILDS.items()}

    async def served_by_name(name: str) -> ServedBuild | None:
        found = [bid for bid, n in _NAMES.items() if n == name and bid in folders]
        return _served(found[0]) if found else None

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("KB_DESIGN_PAGES_ORIGIN", "http://{label}.pages.test")
        mp.setenv("KB_DESIGN_SECRET", _SECRET)
        mp.setenv("KB_DESIGN_APP_ORIGIN", "https://app.example")
        mp.setattr(store, "served_by_name", served_by_name)
        mp.setattr(store, "build_folder", lambda build_id: folders.get(build_id))
        from server.design_serve import app

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, http="h11", ws="none", lifespan="off", log_level="warning")
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started:
            assert thread.is_alive() and time.monotonic() < deadline, "uvicorn did not start"
            time.sleep(0.02)
        try:
            yield {"port": port, **folders}
        finally:
            server.should_exit = True
            thread.join(10)


def _get(host: dict, build_id: str, raw: str) -> tuple[int, bytes]:
    """Send ``GET <raw>`` byte for byte, with the build's share cookie; the status and body."""

    cookie = tokens.share_cookie(_SECRET.encode(), build_id, _SHARE)
    conn = http.client.HTTPConnection("127.0.0.1", int(host["port"]), timeout=10)
    try:
        conn.putrequest("GET", raw, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", f"{_NAMES[build_id]}.pages.test")
        conn.putheader("Cookie", f"sikstack_design={cookie}")
        conn.endheaders()
        res = conn.getresponse()
        return res.status, res.read()
    finally:
        conn.close()


def _row_id(row: dict) -> str:
    return row["path"] if len(row["path"]) < 60 else row["path"][:40] + "..."


@pytest.mark.parametrize("row", CASES["cases"], ids=_row_id)
def test_a_path_answers_as_the_case_table_says(host, row):
    status, body = _get(host, "withfour", row["path"])
    assert not body.startswith(b"outside:"), f"{row['path']}: served a file outside the build"
    assert (status, body.decode("utf-8")) == (row["status"], row["file"])


@pytest.mark.parametrize("row", CASES["without404"]["cases"], ids=_row_id)
def test_with_no_404_html_a_miss_is_the_plain_text_404(host, row):
    status, body = _get(host, "nofour", row["path"])
    assert (status, body.decode("utf-8")) == (row["status"], row.get("file", CASES["without404"]["body"]))


@pytest.mark.parametrize("row", CASES["cases"], ids=_row_id)
def test_the_upload_accepts_an_entry_exactly_when_the_host_serves_it(host, row):
    # A manifest entry is the address a browser sends: the upload check reads it as the host
    # reads that request (a literal ? or # in a file's name is written %3F or %23), so an entry
    # it passes is a page the host serves, and an entry the host would 404 is refused.
    names = set(CASES["files"])
    accepted = not pages.unreachable(names, {"pages": [{"entry": row["path"]}]})
    status, _ = _get(host, "withfour", row["path"])
    assert accepted is (status == 200), f"{row['path']}: upload {'accepts' if accepted else 'refuses'}, host {status}"


def test_a_path_over_the_cap_is_no_file_before_any_filesystem_call(tmp_path, monkeypatch):
    # The lookup resolves each candidate (a walk of every prefix), so its cost grows with the
    # square of the path; a build never holds a name over MAX_PATH_CHARS, so a decoded path
    # longer than that plus "/index.html" is answered without touching the disk.
    root, names = _plain_build(tmp_path)
    cap = settings.MAX_PATH_CHARS + len("/index.html")
    at_cap = "/" + "./" * ((cap - 1 - len("brands")) // 2) + "brands"
    assert len(at_cap) == cap and pages.find(root, at_cap) is not None and pages.answers(names, at_cap)

    def walked(*_args):
        raise AssertionError("the lookup touched the filesystem")

    monkeypatch.setattr(pages, "_regular", walked)
    for over in ("/" + at_cap, "/" + "a/" * 8_000, "/" + "a/" * 32_000):
        assert pages.find(root, over) is None
        assert pages.answers(names, over) is False


# The upload's check (``pages.answers``) reads the names ``unpack`` wrote instead of the disk.
# In a build of only regular files and folders it must say what ``pages.find`` says, for every
# path of the case table and for the spellings resolving folds (``..``, ``.``, ``//``, a file
# used as a folder, a name too long for the filesystem, a path past PATH_MAX).
_FOLDED = [
    "/nope/../brands", "/brands.html/../brands", "/index.html/..", "/index.html/../",
    "/system/./", "/system/.", "//brands", "/./brands", "/brands/./lantern",
    "/brands/lantern/..", "/brands/..", "/brands/../", "/..", "/../", "/.", "/./",
    "/brands.html/x", "/index.html/", "/folder.html/inner.txt/..",
    "/" + "x" * 300 + "/../brands", "/" + "a/" * 3000 + "../" * 3000 + "brands", "/" + "a/" * 3000 + "b",
]


@pytest.mark.parametrize(
    "path",
    [p for p in (pages.decode(row["path"].encode()) for row in CASES["cases"]) if p is not None] + _FOLDED,
    ids=lambda p: p if len(p) < 60 else p[:40] + "...",
)
def test_the_upload_check_answers_as_find_does_in_an_unpacked_build(tmp_path, path):
    root, names = _plain_build(tmp_path)
    assert pages.answers(names, path) is (pages.find(root, path) is not None)


@pytest.mark.parametrize("path", ["/../build/brands", "/system/../../build/brands", "/../build/"])
def test_an_address_that_leaves_the_folder_and_climbs_back_in_is_a_miss_for_the_upload(tmp_path, path):
    # The one deliberate difference: find follows it, but the upload's folder is renamed once
    # stored (``.staging/<random>`` to the build's own), so the address would not last.
    root, names = _plain_build(tmp_path)
    assert pages.find(root, path) is not None
    assert pages.answers(names, path) is False


def _plain_build(tmp_path: Path) -> tuple[Path, set[str]]:
    root = tmp_path / "build"
    for name in CASES["files"]:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(name, encoding="utf-8")
    return root, {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


# -- the paths the host answers itself: a page there is one nobody reaches ---------------------
# The design host answers ``/_pages`` (the build's page list), ``/_open``, ``/_share/<token>``, every
# path under ``/_review/`` (the review frame) and ``/_healthz`` before any file of the build, on the path it decodes (``/%5Fpages`` is ``/_pages``).
# A manifest entry at one of them is unreachable, so the upload refuses it, whatever file the build
# holds there; ``/_pages/``, ``/_share`` and ``/_review`` are not the host's, and the build's file answers there.

_RESERVED_FILES = [
    "_pages.html", "_open.html", "_share/x.html", "_healthz.html", "_pages/index.html", "_share.html",
    "_review/index.html", "_review/x.html", "_review.html",
]
_RESERVED = [
    "/_pages", "/%5Fpages", "/%5fpages", "/_pages?x=1", "/_pages#top", "/_open", "/_share/x", "/_healthz",
    "/_review/", "/_review/x", "/%5Freview/x", "/_review/?page=%2F",
]


@pytest.mark.parametrize("entry", _RESERVED)
def test_an_entry_the_host_answers_itself_is_refused_naming_it(entry):
    names = {"index.html", *_RESERVED_FILES}
    path = entry.split("#", 1)[0].split("?", 1)[0]
    for manifest in (
        {"pages": [{"entry": "/"}, {"entry": entry}]},
        {"pages": [{"entry": "/"}], "options": {"entry": entry, "directions": []}},
        {"pages": [{"entry": "/"}], "options": {"entry": "/", "directions": [{"key": "a", "label": "A", "entry": entry}]}},
    ):
        missing = pages.unreachable(names, manifest)
        assert missing == [path], manifest
        line = pages.refusal(missing)
        assert path in line and "\n" not in line and len(line) < 300, line
        assert "not found" not in line, line


@pytest.mark.parametrize("entry", ["/_pages/", "/_share", "/_pagesx", "/x/_pages", "/_open/", "/_review", "/x/_review/"])
def test_a_path_beside_the_hosts_own_is_the_builds(entry):
    names = {"index.html", *_RESERVED_FILES, "_pagesx.html", "x/_pages.html", "_open/index.html", "x/_review/index.html"}
    assert pages.unreachable(names, {"pages": [{"entry": entry}]}) == []
    assert not pages.reserved(pages.decode_entry(entry))


def test_reserved_and_missing_entries_together_stay_one_line_under_300_characters():
    entries = [f"/_share/{'t' * 200}{n}" for n in range(40)] + [f"/gone/{'x' * 200}{n}" for n in range(40)]
    missing = pages.unreachable({"index.html"}, {"pages": [{"entry": e} for e in entries]})
    assert len(missing) == 80
    line = pages.refusal(missing)
    assert line.startswith(pages.RESERVED_FIX) and "+37 more" in line and "40 more not found" in line
    assert len(line) < 300 and "\n" not in line


@pytest.mark.parametrize("entry", ["/_pages", "/%5Fpages", "/_open", "/_share/x", "/_healthz", "/_review/", "/_review/x"])
def test_the_host_never_serves_a_builds_file_at_its_own_paths(host, entry):
    # The upload refuses these entries because the host answers them itself, ahead of any file.
    folder = Path(host["withfour"])
    for name in _RESERVED_FILES:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(f"build:{name}", encoding="utf-8")
    assert pages.reserved(pages.decode_entry(entry))
    _status, body = _get(host, "withfour", entry)
    assert not body.startswith(b"build:"), f"{entry}: the build's file answered"
