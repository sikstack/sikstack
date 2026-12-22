"""Two API copies side by side on one content root and one SQLite index.

A rolling deploy starts the new copy beside the old one, and for up to about a minute
both serve. Every "other copy" here is a separate interpreter (``tests/two_copies.py``),
because a thread shares the very memory the overlap does not:

* ``WRITE_LOCK`` holds across processes: a second copy waits for the holder, then goes
  on; its wait is bounded; a killed holder frees it.
* The start-up deletion recovery waits for a delete the other copy is still running, so
  it never moves that delete's staged folders back.
* Two copies publishing while one of them boots (and runs the start-up reindex) leave
  every document once on disk, once in ``documents`` and once in the full-text index.
"""

from __future__ import annotations

import asyncio
import os
import queue
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

_HELPER = Path(__file__).with_name("two_copies.py")
_PLATFORM = _HELPER.parents[1]


class Copy:
    """One helper process; its stdout lines arrive on a queue."""

    def __init__(self, env: dict[str, str], *args: str) -> None:
        self.proc = subprocess.Popen(
            [sys.executable, str(_HELPER), *args],
            cwd=_PLATFORM,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.lines: queue.Queue[str] = queue.Queue()
        self.seen: list[str] = []
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.put(line.rstrip("\n"))
        self.lines.put("<eof>")

    def expect(self, want: str, timeout: float = 30.0) -> str:
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise AssertionError(f"no {want!r} within {timeout} s; saw {self.seen[-20:]}")
            try:
                line = self.lines.get(timeout=left)
            except queue.Empty:
                continue
            self.seen.append(line)
            if line == "<eof>":
                raise AssertionError(f"exited before {want!r}; saw {self.seen[-20:]}")
            if line == want or line.startswith(want + " "):
                return line

    def quiet_for(self, seconds: float) -> bool:
        """``True`` when nothing came out for ``seconds``."""

        try:
            line = self.lines.get(timeout=seconds)
        except queue.Empty:
            return True
        self.seen.append(line)
        return False

    def tell(self) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write("go\n")
        self.proc.stdin.flush()

    def finish(self, timeout: float = 60.0) -> list[str]:
        self.proc.wait(timeout=timeout)
        while True:
            try:
                line = self.lines.get(timeout=5)
            except queue.Empty:
                break
            if line == "<eof>":
                break
            self.seen.append(line)
        return self.seen

    def stop(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=10)


@pytest.fixture
def copies(tmp_path, monkeypatch):
    """The env both copies share (one content root, one index), and a reaper."""

    (tmp_path / "docs").mkdir()
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"DATABASE_URL", "KB_TEST_DATABASE_URL", "KB_API_TOKEN",
                     "GOOGLE_API_KEY", "GEMINI_API_KEY", "KB_WRITE_LOCK_TIMEOUT_S"}
    }
    env.update(
        KB_ROOT=str(tmp_path),
        KB_DB_PATH=str(tmp_path / "data" / "kb.sqlite3"),
        KB_DESIGN_BUILDS_DIR=str(tmp_path / "builds"),
        KB_STARTUP_REINDEX="0",
        PYTHONUNBUFFERED="1",
    )
    for key in ("KB_ROOT", "KB_DB_PATH", "KB_DESIGN_BUILDS_DIR"):
        monkeypatch.setenv(key, env[key])
    started: list[Copy] = []

    def spawn(*args: str, **extra: str) -> Copy:
        copy = Copy({**env, **extra}, *args)
        started.append(copy)
        return copy

    yield spawn, tmp_path
    for copy in started:
        copy.stop()


# --- the lock -------------------------------------------------------------------------


def test_a_second_copy_waits_for_the_holder_then_goes_on(copies):
    spawn, _ = copies
    holder = spawn("hold")
    holder.expect("held")
    waiter = spawn("try", "30")
    waiter.expect("trying")
    assert waiter.quiet_for(1.5), f"the second copy did not wait: {waiter.seen}"
    holder.tell()
    holder.expect("released")
    waiter.expect("acquired", timeout=10)


def test_a_wait_for_a_held_lock_is_bounded(copies, monkeypatch):
    spawn, _ = copies
    holder = spawn("hold")
    holder.expect("held")
    waiter = spawn("try", "0.5")
    waiter.expect("trying")
    waiter.expect("busy", timeout=10)

    # In this process too: past KB_WRITE_LOCK_TIMEOUT_S, ``with WRITE_LOCK`` raises
    # (the API answers it as a 503) instead of hanging.
    from server.write_lock import WRITE_LOCK, WriteLockTimeout

    monkeypatch.setenv("KB_WRITE_LOCK_TIMEOUT_S", "0.3")
    started = time.monotonic()
    with pytest.raises(WriteLockTimeout):
        with WRITE_LOCK:
            pass
    assert time.monotonic() - started < 5
    assert not WRITE_LOCK.locked()
    holder.tell()
    holder.expect("released")
    with WRITE_LOCK:
        pass


def test_a_publish_that_waits_out_the_bound_answers_503_and_writes_nothing(copies, monkeypatch):
    from fastapi.testclient import TestClient

    spawn, root = copies
    holder = spawn("hold")
    holder.expect("held")
    monkeypatch.setenv("KB_WRITE_LOCK_TIMEOUT_S", "0.3")
    from server.main import app

    with TestClient(app) as client:
        res = client.post(
            "/api/documents",
            json={
                "title": "Busy", "markdown": "# Busy\n\nBody.\n", "project": "race",
                "tags": ["race", "overlap"], "source_repo": "race", "date": "2026-12-03",
                "slug": "busy",
            },
        )
    assert res.status_code == 503, res.text
    assert res.headers["retry-after"] == "5"
    assert not (root / "docs" / "race").exists()
    holder.tell()
    holder.expect("released")


def test_a_killed_holder_frees_the_lock(copies):
    spawn, _ = copies
    holder = spawn("hold")
    holder.expect("held")
    holder.proc.kill()
    holder.proc.wait(timeout=10)
    waiter = spawn("try", "10")
    waiter.expect("trying")
    waiter.expect("acquired", timeout=10)


def test_a_listen_part_store_waits_for_the_other_copy(copies):
    from server import listen

    spawn, root = copies
    holder = spawn("hold-audio")
    holder.expect("held")
    key = "a" * 64
    result: dict = {}

    def store() -> None:
        result["stored"] = listen.store_part(root / "docs", key, "m4a", b"part bytes")

    storing = threading.Thread(target=store, daemon=True)
    storing.start()
    storing.join(1.5)
    assert storing.is_alive(), f"the store did not wait: {result}"
    assert listen.find_part_file(root / "docs", key) is None
    holder.tell()
    holder.expect("released")
    storing.join(30)
    assert result == {"stored": (f"{key}.m4a", True)}


# --- the design upload staging sweep --------------------------------------------------


def test_the_staging_sweep_keeps_an_upload_older_than_this_process(tmp_path):
    """The other copy's upload in flight is older than this process, not dead."""

    from server.design import unpack

    staging = tmp_path / ".staging"
    staging.mkdir()
    now = time.time()
    for stem, age in (("a" * 24, 30 * 60), ("b" * 24, 2 * 60 * 60)):
        (staging / stem).mkdir()
        (staging / f"{stem}.tar.gz").write_bytes(b"x")
        for path in (staging / stem, staging / f"{stem}.tar.gz"):
            os.utime(path, (now - age, now - age))
    swept = unpack.sweep_staging(staging)
    assert sorted(swept) == ["b" * 24, "b" * 24 + ".tar.gz"]
    assert (staging / ("a" * 24)).is_dir() and (staging / ("a" * 24 + ".tar.gz")).is_file()


# --- the start-up deletion recovery ---------------------------------------------------


def test_the_startup_recovery_never_settles_a_delete_the_other_copy_is_running(
    copies, monkeypatch
):
    from server import deletion

    spawn, root = copies
    project = root / "docs" / "doomed"
    project.mkdir()
    (project / "2026-12-03-a.md").write_text("# A\n", encoding="utf-8")

    # The old copy is mid-delete: the folder is staged, the commit has not happened,
    # so the project's row still exists.
    old = spawn("delete", str(project))
    old.expect("staged")
    assert not project.exists()

    async def row_still_there(kind, target_id):
        return True

    monkeypatch.setattr(deletion, "row_exists", row_still_there)
    result: dict = {}

    def boot_recovery() -> None:
        result["settled"] = asyncio.run(deletion.recover_staged())

    recovery = threading.Thread(target=boot_recovery, daemon=True)
    recovery.start()
    recovery.join(1.5)
    # The new copy's recovery waits for the delete; it has not moved the folder back.
    assert recovery.is_alive(), f"the recovery did not wait: {result}"
    assert not project.exists()

    old.tell()  # the commit happened; the old copy finishes its delete
    old.expect("deleted")
    recovery.join(30)
    assert not recovery.is_alive()
    assert result == {"settled": 0}
    assert not project.exists()  # the deleted project's files never came back
    assert deletion.pending() == []


# --- the reindex in pieces ------------------------------------------------------------

_DOC = (
    '---\ntitle: "Between pieces"\ndate: 2026-12-03\n{version}tags:\n  - race\n  - overlap\n'
    'source:\n  project: proj\n  repo: proj\n---\n\n# Between pieces\n\nBody.\n'
)


def test_a_write_landing_between_the_reindex_pieces_keeps_its_rows(tmp_path, monkeypatch):
    """The reindex releases WRITE_LOCK between its pieces, so the other copy's write may
    land after the walk saw the root and before the cleanup: its document and version
    rows stay (their files are on disk), and rows whose files are gone still go."""

    from server import db, reindex

    monkeypatch.setenv("KB_ROOT", str(tmp_path))
    monkeypatch.setenv("KB_DB_PATH", str(tmp_path / "data" / "kb.sqlite3"))
    docs = tmp_path / "docs"
    (docs / "proj").mkdir(parents=True)
    gone = "proj/2026-12-03-gone.md"
    conn = db.connect()
    (docs / gone).write_text(_DOC.format(version=""), encoding="utf-8")
    assert reindex._index_file(conn, docs, docs / gone, gone, "")[0]
    (docs / gone).unlink()  # a row whose file is gone: the cleanup drops it

    rel = "proj/2026-12-03-between.md"
    arch = ".versions/proj/2026-12-03-between/v0001.md"
    real_books = reindex._rebuild_books

    def other_copy_writes_then_books(conn_, roots, books_by_tenant):
        # What the other copy's write leaves, between the walk and the last piece: the
        # file and its rows, a new version over an archived first one.
        (docs / arch).parent.mkdir(parents=True, exist_ok=True)
        (docs / arch).write_text(_DOC.format(version="version: 1\n"), encoding="utf-8")
        (docs / rel).write_text(_DOC.format(version="version: 2\n"), encoding="utf-8")
        assert reindex._index_file(conn_, docs, docs / rel, rel, "")[0]
        assert reindex._index_version_file(conn_, docs, docs / arch, arch, "", {db.rel_path_stem(rel): {rel}})[0]
        return real_books(conn_, roots, books_by_tenant)

    monkeypatch.setattr(reindex, "_rebuild_books", other_copy_writes_then_books)
    report = reindex.reindex(conn=conn, embed=False)
    assert report["removed"] == 1 and report["versions_removed"] == 0
    assert db.get_document_by_path(conn, gone) is None
    assert db.get_document_by_path(conn, rel) is not None
    assert [v["archive_path"] for v in db.list_document_versions(conn, rel)] == [arch]
    conn.close()


def test_the_reindex_still_clears_rows_outside_its_walk(tmp_path, monkeypatch):
    """The between-pieces keep is only for paths the walk indexes: a row for a reserved
    dir, a top-level file or an archive the version walk rejects goes, though its file
    is on disk (as before the reindex ran in pieces)."""

    from server import db, reindex

    monkeypatch.setenv("KB_ROOT", str(tmp_path))
    monkeypatch.setenv("KB_DB_PATH", str(tmp_path / "data" / "kb.sqlite3"))
    docs = tmp_path / "docs"
    (docs / "proj").mkdir(parents=True)
    conn = db.connect()
    # a. a reserved dir; b. a top-level file. Each a valid document with its row.
    outside = ["current/2026-12-03-reserved.md", "2026-12-03-top-level.md"]
    for rel in outside:
        (docs / rel).parent.mkdir(parents=True, exist_ok=True)
        (docs / rel).write_text(_DOC.format(version=""), encoding="utf-8")
        assert reindex._index_file(conn, docs, docs / rel, rel, "")[0]
    # b. archive rows the version walk rejects, each file on disk: a path that is not
    # an archive path, and a well-formed archive path whose body has no frontmatter.
    rejected = [".versions/proj/2026-12-03-x/notes.md", ".versions/proj/2026-12-03-y/v0001.md"]
    (docs / rejected[0]).parent.mkdir(parents=True)
    (docs / rejected[0]).write_text(_DOC.format(version=""), encoding="utf-8")
    (docs / rejected[1]).parent.mkdir(parents=True)
    (docs / rejected[1]).write_text("no frontmatter\n", encoding="utf-8")
    for n, arch in enumerate(rejected, start=1):
        conn.execute(
            "INSERT INTO document_versions (tenant_id, rel_path, version, archive_path,"
            " title, date, markdown, created_at) VALUES ('', ?, 1, ?, 't', '2026-12-03',"
            " 'b', '2026-12-03T00:00:00')",
            (f"proj/2026-12-03-r{n}.md", arch),
        )
    conn.commit()

    report = reindex.reindex(conn=conn, embed=False)
    assert (report["removed"], report["versions_removed"]) == (2, 2)
    for rel in outside:
        assert db.get_document_by_path(conn, rel) is None, rel
    assert conn.execute("SELECT COUNT(*) FROM document_versions").fetchone()[0] == 0
    conn.close()


# --- publishing while the other copy boots --------------------------------------------


def _ok_paths(lines: list[str]) -> list[str]:
    fails = [line for line in lines if line.startswith("fail")]
    assert not fails, fails[:5]
    return [line.split(" ", 1)[1] for line in lines if line.startswith("ok ")]


def test_two_copies_publishing_while_one_boots_leave_each_document_once(copies):
    spawn, root = copies
    # A corpus, so each start-up reindex walk takes a while.
    seed = spawn("publish", "seed", "300", "1")
    seeded = _ok_paths(seed.finish(timeout=300))

    # The new copy boots three times (each boot runs the start-up reindex) and publishes;
    # the old copy publishes all the while.
    new = spawn("publish", "new", "30", "3", KB_STARTUP_REINDEX="1")
    old = spawn("publish", "old", "150", "1")
    written = seeded + _ok_paths(new.finish(timeout=300)) + _ok_paths(old.finish(timeout=300))
    assert len(written) == 480 and len(set(written)) == 480

    docs = root / "docs"
    on_disk = sorted(p.relative_to(docs).as_posix() for p in (docs / "race").glob("*.md"))
    assert on_disk == sorted(written)
    conn = sqlite3.connect(root / "data" / "kb.sqlite3")
    try:
        rows = conn.execute(
            "SELECT rel_path, COUNT(*) FROM documents GROUP BY rel_path ORDER BY rel_path"
        ).fetchall()
        missing = sorted(set(written) - {rel for rel, _ in rows})
        assert not missing, f"{len(missing)} written document(s) missing from the index: {missing[:5]}"
        assert [n for _, n in rows if n != 1] == []
        assert [rel for rel, _ in rows] == on_disk
        # The full-text index matches its content table, row for row.
        conn.execute("INSERT INTO documents_fts(documents_fts) VALUES ('integrity-check')")
    finally:
        conn.close()
