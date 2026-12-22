"""The /app/documents + /app/search routes: shapes, tenant isolation, the project
UUID->name bridge, unmetered-ness (P12.S5), and the member delete (P21.S1).

Follows the P12.S3 accounts test pattern (see ``tests/test_dashboard_api.py``): the
accounts plane is Postgres-only, so this suite runs **only when a disposable Postgres
is provided** via ``KB_TEST_DATABASE_URL`` and skips
cleanly otherwise. It seeds the accounts plane through the real HTTP surface (signup /
create-project) and the content plane by writing documents straight into the throwaway
SQLite (``db.upsert_document``, ``tenant_id`` = the signed-up tenant's uuid), then
drives the routes with the repo's usual sync ``TestClient``. Seed emails are
uuid-unique and every assertion is scoped to the caller's own tenant, so a shared DB
never interferes.
"""

from __future__ import annotations

import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text

from server import db

_RAW_DSN = os.environ.get("KB_TEST_DATABASE_URL")


def _url(raw: str) -> str:
    """Return the psycopg SQLAlchemy URL for a raw DSN (async + sync share it)."""

    return (
        make_url(raw)
        .set(drivername="postgresql+psycopg")
        .render_as_string(hide_password=False)
    )


@pytest.fixture
def documents_client(tmp_path, monkeypatch):
    """A TestClient over a Postgres accounts plane + throwaway SQLite, or skip."""

    if not _RAW_DSN:
        pytest.skip(
            "set KB_TEST_DATABASE_URL to a disposable Postgres to "
            "run the /app/documents route test"
        )

    url = _url(_RAW_DSN)

    sync_engine = create_engine(url)
    try:
        with sync_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - environment dependent
        sync_engine.dispose()
        pytest.skip(f"Postgres at the test DSN is unreachable: {exc}")

    from server.persistence.base import Base
    from server.persistence import models  # noqa: F401 - registers the tables

    Base.metadata.create_all(sync_engine, checkfirst=True)

    # Content plane on a throwaway SQLite path; accounts plane on the test DSN with a
    # fresh async engine in the TestClient loop (KB_STARTUP_REINDEX=0 comes from the
    # autouse conftest fixture, so no boot reindex touches the real docs/ tree).
    monkeypatch.setenv("KB_DB_PATH", str(tmp_path / "data" / "kb.sqlite3"))
    monkeypatch.setenv("DATABASE_URL", url)
    # The /auth throttle counts per (IP, path) in a PROCESS-global dict, so every
    # seed signup in this file (and in the suites that reuse this fixture) shares one
    # 20-per-15-min window across the whole pytest session — past ~20 the later suites
    # start 429ing on setup. No pytest test asserts on throttling, so disable it here.
    monkeypatch.setenv("KB_AUTH_RATE_LIMIT", "0")
    import server.persistence.engine as engine_mod

    engine_mod._engine = None
    engine_mod._session_maker = None

    from server.main import app

    with TestClient(app) as client:
        yield client, sync_engine

    engine_mod._engine = None
    engine_mod._session_maker = None
    sync_engine.dispose()


def _signup(client: TestClient, email: str) -> tuple[dict[str, str], str]:
    res = client.post("/auth/signup", json={"email": email, "password": "hunter2pass"})
    assert res.status_code == 201, res.text
    body = res.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["tenant"]["id"]


def _project(client: TestClient, headers: dict[str, str], name: str) -> str:
    res = client.post("/app/projects", json={"name": name}, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()["project"]["id"]


def _seed_doc(
    tenant_id: str,
    project: str,
    *,
    slug: str,
    title: str,
    markdown: str,
    date: str = "2026-01-01",
    tags: list[str] | None = None,
    version: int = 1,
) -> int:
    """Write one document straight into the throwaway SQLite (scoped to tenant_id)."""

    conn = db.connect()
    try:
        return db.upsert_document(
            conn,
            project=project,
            slug=slug,
            date=date,
            title=title,
            tags=tags or [],
            source_repo="acme/repo",
            rel_path=f"{project}/{date}-{slug}.md",
            markdown=markdown,
            related=[],
            version=version,
            tenant_id=tenant_id,
        )
    finally:
        conn.close()


def _seed_version(
    tenant_id: str,
    rel_path: str,
    version: int,
    *,
    markdown: str,
    fmt: str = "md",
    raw_html: str | None = None,
) -> None:
    """Archive one superseded version of ``rel_path`` (P23.S2 read-route fixtures).

    Writes the ``document_versions`` row the write path would have written; the
    ``.versions/<project>/<date>-<slug>/vNNNN.<ext>`` archive file it mirrors is not
    needed here — these routes read the DB, and reindex is covered elsewhere.
    """

    conn = db.connect()
    try:
        db.upsert_document_version(
            conn,
            rel_path=rel_path,
            version=version,
            archive_path=f".versions/{rel_path.rsplit('.', 1)[0]}/v{version:04d}.{fmt}",
            title=f"Version {version}",
            date="2026-01-01",
            tags=[],
            format=fmt,
            markdown=markdown,
            raw_html=raw_html,
            tenant_id=tenant_id,
        )
    finally:
        conn.close()


# The exact /app list projection. `format` (html-explainer phase), `version`
# (P23.S1) and `lang`/`subject`/`translated_from` (P30.S2, the optional header
# fields) are additive columns that ride along on every read shape — this set is
# the assertion that nothing INTERNAL (markdown/tags_text/tenant_id/raw_html) ever
# joins them, so it must be kept in step with the documents table.
_LIST_KEYS = {
    "id",
    "project",
    "slug",
    "date",
    "title",
    "tags",
    "rel_path",
    "source_repo",
    "related",
    "format",
    "version",
    "lang",
    "subject",
    "translated_from",
    "created_at",
    "updated_at",
}


def test_documents_list_detail_and_project_bridge(documents_client):
    client, _ = documents_client
    headers, tenant_id = _signup(client, f"owner-{uuid4()}@example.com")
    alpha = _project(client, headers, "alpha")
    _project(client, headers, "beta")

    # Two alpha docs on different dates (newest-first check) + one beta doc.
    _seed_doc(tenant_id, "alpha", slug="old", title="Old alpha", markdown="# old\nbody", date="2026-01-01")
    newest = _seed_doc(tenant_id, "alpha", slug="new", title="New alpha", markdown="# new\nbody", date="2026-03-01", tags=["ml"])
    _seed_doc(tenant_id, "beta", slug="b1", title="Beta one", markdown="# beta\nbody", date="2026-02-01")

    res = client.get("/app/documents", headers=headers)
    assert res.status_code == 200, res.text
    page = res.json()
    assert page["total"] == 3
    titles = [item["title"] for item in page["items"]]
    assert titles[0] == "New alpha"  # date DESC, newest first
    # Projector: list items carry no markdown / tags_text / tenant_id.
    item = page["items"][0]
    assert set(item) == _LIST_KEYS
    assert "markdown" not in item and "tags_text" not in item and "tenant_id" not in item

    # The project UUID -> name bridge: filtering by alpha's control-plane UUID returns
    # only alpha's two docs (documents key off the project NAME, resolved from the id).
    res = client.get("/app/documents", params={"project": alpha}, headers=headers)
    assert res.status_code == 200, res.text
    filtered = res.json()
    assert filtered["total"] == 2
    assert {item["project"] for item in filtered["items"]} == {"alpha"}

    # Detail carries markdown, still no tags_text / tenant_id.
    res = client.get(f"/app/documents/{newest}", headers=headers)
    assert res.status_code == 200, res.text
    doc = res.json()
    assert doc["markdown"].startswith("# new")
    assert "tags_text" not in doc and "tenant_id" not in doc
    assert doc["tags"] == ["ml"]


def test_documents_tenant_isolation(documents_client):
    client, _ = documents_client
    a_headers, a_tenant = _signup(client, f"a-{uuid4()}@example.com")
    b_headers, b_tenant = _signup(client, f"b-{uuid4()}@example.com")
    a_project = _project(client, a_headers, "shared")
    b_project = _project(client, b_headers, "shared")  # same name, other tenant

    _seed_doc(a_tenant, "shared", slug="a", title="Tenant A note", markdown="alpine kubernetes")
    b_doc = _seed_doc(b_tenant, "shared", slug="b", title="Tenant B note", markdown="alpine kubernetes")

    # A's list never contains B's doc, even with the same project name.
    page = client.get("/app/documents", headers=a_headers).json()
    assert page["total"] == 1
    assert page["items"][0]["title"] == "Tenant A note"

    # B's doc id -> 404 for A (cross-tenant id never leaks: 404, not 403).
    assert client.get(f"/app/documents/{b_doc}", headers=a_headers).status_code == 404
    # B's project UUID -> 404 for A (the bridge is tenant-scoped).
    assert (
        client.get("/app/documents", params={"project": b_project}, headers=a_headers).status_code
        == 404
    )
    # A genuinely random UUID -> 404 too.
    assert (
        client.get("/app/documents", params={"project": str(uuid4())}, headers=a_headers).status_code
        == 404
    )

    # Search is tenant-scoped as well: A's own project's UUID resolves; B's doc never
    # surfaces even though both docs share the term.
    results = client.get(
        "/app/search", params={"q": "kubernetes", "project": a_project}, headers=a_headers
    ).json()
    assert {r["title"] for r in results["results"]} == {"Tenant A note"}


def test_documents_search_shape(documents_client):
    client, tenant = documents_client[0], None
    headers, tenant = _signup(client, f"search-{uuid4()}@example.com")
    _project(client, headers, "alpha")
    _seed_doc(tenant, "alpha", slug="k8s", title="Running Kubernetes", markdown="deploy on kubernetes clusters")

    res = client.get("/app/search", params={"q": "kubernetes"}, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body) >= {"query", "mode", "total", "limit", "offset", "results"}
    assert body["query"] == "kubernetes"
    assert body["total"] == 1
    hit = body["results"][0]
    assert hit["title"] == "Running Kubernetes"
    assert "snippet" in hit and "score" in hit
    assert "markdown" not in hit and "tenant_id" not in hit

    # A term that matches nothing -> empty result set, not an error.
    empty = client.get("/app/search", params={"q": "zzznomatchxyz"}, headers=headers).json()
    assert empty["total"] == 0 and empty["results"] == []


def test_documents_are_unmetered(documents_client):
    client, sync_engine = documents_client
    headers, tenant = _signup(client, f"meter-{uuid4()}@example.com")
    _project(client, headers, "alpha")
    doc = _seed_doc(tenant, "alpha", slug="m", title="Metered?", markdown="searchterm body")

    def _event_count() -> int:
        with sync_engine.connect() as conn:
            return conn.execute(
                text("SELECT count(*) FROM usage_events WHERE CAST(tenant_id AS text) = :t"), {"t": tenant}
            ).scalar_one()

    before = _event_count()
    assert client.get("/app/documents", headers=headers).status_code == 200
    assert client.get(f"/app/documents/{doc}", headers=headers).status_code == 200
    assert client.get("/app/search", params={"q": "searchterm"}, headers=headers).status_code == 200
    # Web-UI browse/search records no usage event (unlike the metered /api/search).
    assert _event_count() == before


def test_document_version_history(documents_client):
    """P23.S2 /app reads for a member: body-less list + ``current_version``, one
    archived version with its markdown, and the 404s (current version, unknown
    version, unknown doc, another tenant's doc — never a 403)."""

    client, _ = documents_client
    headers, tenant = _signup(client, f"ver-{uuid4()}@example.com")
    _project(client, headers, "alpha")
    rel = "alpha/2026-01-01-hist.md"
    doc = _seed_doc(tenant, "alpha", slug="hist", title="History", markdown="v2 body", version=2)
    _seed_version(tenant, rel, 1, markdown="v1 body")

    page = client.get(f"/app/documents/{doc}/versions", headers=headers).json()
    assert (page["rel_path"], page["current_version"], page["total"]) == (rel, 2, 1)
    row = page["versions"][0]
    assert row["version"] == 1 and row["archive_path"].endswith("/v0001.md")
    assert not {"markdown", "raw_html", "id", "tenant_id"} & set(row)

    one = client.get(f"/app/documents/{doc}/versions/1", headers=headers)
    assert one.status_code == 200, one.text
    assert one.json()["markdown"] == "v1 body" and "tenant_id" not in one.json()

    # The current version is the document itself, so it is not addressable here.
    assert client.get(f"/app/documents/{doc}/versions/2", headers=headers).status_code == 404
    assert client.get("/app/documents/99999999/versions", headers=headers).status_code == 404
    other_headers, _ = _signup(client, f"vernosee-{uuid4()}@example.com")
    assert client.get(f"/app/documents/{doc}/versions", headers=other_headers).status_code == 404

    # An unversioned document answers an empty history, never a 404.
    plain = _seed_doc(tenant, "alpha", slug="plain", title="Plain", markdown="only body")
    empty = client.get(f"/app/documents/{plain}/versions", headers=headers).json()
    assert (empty["current_version"], empty["total"], empty["versions"]) == (1, 0, [])


def _seeded_file(tmp_path, tenant: str, rel: str):
    """Materialize a seeded doc's file under the tenant's own (non-public) root."""

    path = tmp_path / "tenants" / tenant / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("body", encoding="utf-8")
    return path


def test_delete_document_removes_file_row_and_index(documents_client, tmp_path, monkeypatch):
    client, _ = documents_client
    # Own KB_ROOT (the file lives on disk) and no operator email -> the caller is not
    # tenant #1, so the delete stays in tenants/<uuid>/ and never touches docs/ or git.
    monkeypatch.setenv("KB_ROOT", str(tmp_path))
    monkeypatch.delenv("KB_OPERATOR_EMAIL", raising=False)
    headers, tenant = _signup(client, f"del-{uuid4()}@example.com")
    _project(client, headers, "alpha")
    doc = _seed_doc(tenant, "alpha", slug="gone", title="Delete me", markdown="deleteterm body")
    path = _seeded_file(tmp_path, tenant, "alpha/2026-01-01-gone.md")

    assert client.delete(f"/app/documents/{doc}", headers=headers).status_code == 204
    assert not path.exists()  # file unlinked from the tenant's root
    assert client.get(f"/app/documents/{doc}", headers=headers).status_code == 404
    # DB row gone -> the FTS trigger dropped its index row too.
    assert client.get("/app/search", params={"q": "deleteterm"}, headers=headers).json()["total"] == 0


def test_delete_document_tenant_isolation(documents_client):
    client, _ = documents_client
    a_headers, _ = _signup(client, f"dela-{uuid4()}@example.com")
    b_headers, b_tenant = _signup(client, f"delb-{uuid4()}@example.com")
    b_doc = _seed_doc(b_tenant, "shared", slug="b", title="Tenant B note", markdown="body")

    # No public fallback on delete: another tenant's id is an ordinary 404 (never 403),
    # and the document survives untouched.
    assert client.delete(f"/app/documents/{b_doc}", headers=a_headers).status_code == 404
    assert client.get(f"/app/documents/{b_doc}", headers=b_headers).status_code == 200


def test_delete_document_is_unmetered(documents_client, tmp_path, monkeypatch):
    client, sync_engine = documents_client
    monkeypatch.setenv("KB_ROOT", str(tmp_path))
    headers, tenant = _signup(client, f"delmeter-{uuid4()}@example.com")
    doc = _seed_doc(tenant, "alpha", slug="m", title="Metered?", markdown="body")

    def _event_count() -> int:
        with sync_engine.connect() as conn:
            return conn.execute(
                text("SELECT count(*) FROM usage_events WHERE CAST(tenant_id AS text) = :t"), {"t": tenant}
            ).scalar_one()

    before = _event_count()
    assert client.delete(f"/app/documents/{doc}", headers=headers).status_code == 204
    # Unlike the metered DELETE /api/documents/{id}, the web plane bills nothing.
    assert _event_count() == before


def test_documents_require_auth(documents_client):
    client, _ = documents_client
    # The list + search routes stay session-only -> 401 unauthenticated.
    assert client.get("/app/documents").status_code == 401
    assert client.get("/app/search", params={"q": "x"}).status_code == 401
    # The single-doc read became optional-identity in P19.S2 (anonymous-capable for
    # public-project docs), so an unauthenticated request for a non-public / missing
    # id is now an indistinguishable 404, not a 401 (404-never-403).
    assert client.get("/app/documents/1").status_code == 404
    # Delete stays session-only (require_user, no optional-identity fallback) -> 401.
    assert client.delete("/app/documents/1").status_code == 401


def test_the_library_text_reads(documents_client):
    """``/app/search/text`` and ``/app/search/snippets`` (P63): the Library's table reads
    its search's text matches and its page's excerpts, tenant-scoped and session-only."""
    client, _ = documents_client
    headers, tenant = _signup(client, f"text-{uuid4()}@example.com")
    _, other = _signup(client, f"text-other-{uuid4()}@example.com")
    _project(client, headers, "alpha")
    mine = _seed_doc(tenant, "alpha", slug="a", title="A note", markdown="a lantern here")
    _seed_doc(tenant, "alpha", slug="b", title="lantern", markdown="nothing to see")
    theirs = _seed_doc(other, "alpha", slug="c", title="C note", markdown="a lantern there")

    res = client.get("/app/search/text", params={"q": "lantern"}, headers=headers)
    assert res.status_code == 200, res.text
    assert res.json() == {"query": "lantern", "total": 1, "ids": [mine]}

    res = client.get(
        "/app/search/snippets", params={"q": "lantern", "ids": [mine, theirs]}, headers=headers
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["query"] == "lantern" and set(body["snippets"]) == {str(mine)}
    assert "<mark>lantern</mark>" in body["snippets"][str(mine)]

    # One page of the table at most; ids are required.
    many = {"q": "lantern", "ids": list(range(1, 52))}
    assert client.get("/app/search/snippets", params=many, headers=headers).status_code == 422
    assert client.get("/app/search/snippets", params={"q": "x"}, headers=headers).status_code == 422
    # Session-only, like /app/search.
    assert client.get("/app/search/text", params={"q": "x"}).status_code == 401
    assert client.get("/app/search/snippets", params={"q": "x", "ids": [1]}).status_code == 401
