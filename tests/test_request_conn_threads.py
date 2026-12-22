"""The per-request SQLite connection survives concurrent requests.

``server.main.get_conn`` is a sync generator dependency used by sync ``def`` routes.
FastAPI runs the dependency's setup, the route and the teardown as separate threadpool
calls, so under concurrency one request's connection is opened, used and closed on
different worker threads. With SQLite's default ``check_same_thread=True`` that raised
``sqlite3.ProgrammingError`` (a 500) on ``/healthz`` and the document reads.
"""
import asyncio
from pathlib import Path

import httpx
import pytest

from server import reindex

_DOC = (
    '---\ntitle: "Thread probe"\ndate: 2026-07-02\ntags:\n  - probe\n'
    'source:\n  project: probe\n  repo: /tmp/probe\n---\n\n# Thread probe\n\nBody.\n'
)


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("KB_ROOT", str(tmp_path))
    monkeypatch.setenv("KB_DB_PATH", str(tmp_path / "data" / "kb.sqlite3"))
    p = tmp_path / "docs" / "probe" / "2026-07-02-thread-probe.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(_DOC, encoding="utf-8")
    reindex.reindex()
    from server.main import app as the_app

    return the_app


async def _fire(app, paths, rounds):
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        results = await asyncio.gather(
            *(client.get(path) for _ in range(rounds) for path in paths)
        )
    return [(r.request.url.path, r.status_code) for r in results]


def test_concurrent_sync_conn_routes_never_500(app):
    paths = ["/healthz", "/api/documents", "/api/tags", "/api/projects"]
    for _ in range(5):
        results = asyncio.run(_fire(app, paths, rounds=50))
        bad = [r for r in results if r[1] != 200]
        assert not bad, f"{len(bad)} of {len(results)} failed: {bad[:5]}"
