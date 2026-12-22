"""One API copy's side of a two-copy test (``tests/test_two_copies.py``), as its own process.

A rolling deploy runs the new API copy beside the old one on one content root and one
SQLite index; these tests stand in for "the other copy" with a separate interpreter,
never a thread. Run as ``python tests/two_copies.py <mode> ...`` with ``KB_ROOT`` and
``KB_DB_PATH`` set. It talks over its pipes: one line out per step, and it waits for a
line in where a test must decide when it goes on.

Modes:

* ``hold``: take ``WRITE_LOCK``, say ``held``, wait for a line, release, say ``released``.
* ``hold-audio``: the same with the Listen part store's lock (``server.listen``).
* ``try <seconds>``: say ``trying``, wait for ``WRITE_LOCK`` at most that long, then say
  ``acquired`` (and release) or ``busy``.
* ``delete <folder>``: a project delete in flight: under ``WRITE_LOCK`` stage the folder
  as ``server.deletion`` does, say ``staged``, wait for a line ("the commit happened"),
  finish the entry, say ``deleted``.
* ``publish <prefix> <count> <boots>``: boot the app ``boots`` times (``KB_STARTUP_REINDEX``
  decides whether each boot runs the start-up reindex) and publish ``count`` documents
  in all, slugs ``<prefix>-<n>``, spread over the boots; one ``ok <rel_path>`` or
  ``fail <status>`` line per publish, then ``done``.
"""

from __future__ import annotations

import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def say(line: str) -> None:
    print(line, flush=True)


def wait_for_line() -> None:
    sys.stdin.readline()


def main(argv: list[str]) -> int:
    mode = argv[0]
    if mode == "hold":
        from server.write_lock import WRITE_LOCK

        with WRITE_LOCK:
            say("held")
            wait_for_line()
        say("released")
        return 0
    if mode == "hold-audio":
        from server.listen import _STORE_LOCK

        with _STORE_LOCK:
            say("held")
            wait_for_line()
        say("released")
        return 0
    if mode == "try":
        from server.write_lock import WRITE_LOCK

        say("trying")
        if WRITE_LOCK.acquire(timeout=float(argv[1])):
            WRITE_LOCK.release()
            say("acquired")
        else:
            say("busy")
        return 0
    if mode == "delete":
        from server import deletion
        from server.write_lock import WRITE_LOCK

        with WRITE_LOCK:
            staged = deletion.stage(
                deletion.KIND_PROJECT, uuid4(), [Path(argv[1])], builds=[], attachments=[]
            )
            deletion.ready(staged)
            say("staged")
            wait_for_line()
            deletion.finish(staged)
        say("deleted")
        return 0
    if mode == "publish":
        from fastapi.testclient import TestClient

        from server.main import app

        prefix, count, boots = argv[1], int(argv[2]), int(argv[3])
        per_boot = -(-count // boots)
        n = 0
        for _ in range(boots):
            with TestClient(app) as client:
                for _ in range(per_boot):
                    if n >= count:
                        break
                    slug = f"{prefix}-{n}"
                    res = client.post(
                        "/api/documents",
                        json={
                            "title": f"Race {slug}",
                            "markdown": f"# Race {slug}\n\nBody of {slug}, written once.\n",
                            "project": "race",
                            "tags": ["race", "overlap"],
                            "source_repo": "race",
                            "date": "2026-12-03",
                            "slug": slug,
                        },
                    )
                    say(f"ok {res.json()['rel_path']}" if res.status_code == 201 else f"fail {res.status_code} {res.text[:200]}")
                    n += 1
        say("done")
        return 0
    raise SystemExit(f"unknown mode {mode!r}")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
