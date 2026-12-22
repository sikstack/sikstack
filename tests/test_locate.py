"""The cross-org lookup, ``GET /app/locate/...``: Postgres-gated.

A member of two orgs learns which of them holds a project, a feedback item or a
document, whichever org is active. Anyone else, for a thing in an org they are not
in, gets exactly the answer a thing that does not exist gets: the same status, body
and headers (no existence oracle), and never a 403. The route sets no cookie and
moves no active org.

Like its neighbours this runs only with a disposable Postgres via
``KB_TEST_DATABASE_URL`` and skips otherwise.
"""

from __future__ import annotations

import os
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text

_RAW_DSN = os.environ.get("KB_TEST_DATABASE_URL")


@pytest.fixture
def lc(tmp_path, monkeypatch):
    """A TestClient wired to a Postgres accounts plane + an on-disk KB root, or skip."""

    if not _RAW_DSN:
        pytest.skip(
            "set KB_TEST_DATABASE_URL to a disposable Postgres to "
            "run the locate tests"
        )
    url = (
        make_url(_RAW_DSN)
        .set(drivername="postgresql+psycopg")
        .render_as_string(hide_password=False)
    )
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
    monkeypatch.setenv("KB_FEEDBACK_ATTACHMENTS_DIR", str(tmp_path / "attachments"))
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("KB_AUTH_RATE_LIMIT", "0")
    import server.api_auth as api_auth
    import server.feedback_api as feedback_api
    import server.persistence.engine as engine_mod

    engine_mod._engine = None
    engine_mod._session_maker = None
    api_auth._tenant_one_cache = None
    feedback_api._rate_windows.clear()

    from server.main import app

    with TestClient(app) as client:
        yield client

    feedback_api._rate_windows.clear()
    api_auth._tenant_one_cache = None
    engine_mod._engine = None
    engine_mod._session_maker = None
    sync_engine.dispose()


def _signup(client: TestClient) -> dict:
    res = client.post(
        "/auth/signup",
        json={"email": f"p92s2-{uuid4().hex}@example.com", "password": "hunter2pass"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    body["session"] = {"Authorization": f"Bearer {body['token']}"}
    return body


def _world(client: TestClient) -> dict:
    """A member of orgs A (first) and B, an outsider in an org of their own, and one
    of each thing in B: a project, a feedback item in it, a document with a pretty path."""

    from server.accounts.service import get_accounts_service

    member = _signup(client)
    outsider = _signup(client)
    org_a = member["tenant"]["id"]
    tenant_b, _ = client.portal.call(
        get_accounts_service().create_tenant_with_owner, UUID(member["user"]["id"]), "second"
    )
    org_b = str(tenant_b.id)
    in_b = {**member["session"], "X-Sikstack-Org": org_b}

    made = client.post("/app/projects", json={"name": "far"}, headers=in_b)
    assert made.status_code == 201, made.text
    project_b = made.json()["project"]["id"]

    key = client.post(
        f"/app/projects/{project_b}/credentials", json={"scope": "capture"}, headers=in_b
    )
    assert key.status_code == 201, key.text
    captured = client.post(
        "/api/feedback",
        json={"message": "far away", "source": {"product": "app-x"}, "user_id": "u-1"},
        headers={"Authorization": f"Bearer {key.json()['key']}"},
    )
    assert captured.status_code == 202, captured.text
    feedback_b = captured.json()["request_id"]

    slug_b = f"far-{uuid4().hex[:8]}"
    assert client.patch("/app/tenant", json={"slug": slug_b}, headers=in_b).status_code == 200
    wrote = client.post(
        "/api/documents",
        json={
            "title": "Far Note",
            "markdown": "# Far Note\n\nBody.\n",
            "project": "far",
            "tags": ["testing", "locate"],
            "source_repo": "locate-test",
            "commit": False,
        },
        headers=in_b,
    )
    assert wrote.status_code == 201, wrote.text
    doc = wrote.json()
    # A book in B with one chapter bound to that document (by slug or tenant id, as its address allows).
    book = client.put(
        "/api/books/far/far-book",
        json={
            "title": "Far Book",
            "kind": "codebase",
            "commit": False,
            "chapters": [{"key": "map", "position": 1, "variants": {"en": doc["rel_path"]}}],
        },
        headers=in_b,
    )
    assert book.status_code in (200, 201), book.text

    return {
        "member": member,
        "outsider": outsider,
        "org_a": org_a,
        "org_b": org_b,
        "slug_b": slug_b,
        "refs": {
            "project": f"project/{project_b}",
            "feedback": f"feedback/{feedback_b}",
            "document": f"document/{doc['id']}",
            "document-at": f"document/{slug_b}/far/{doc['slug']}",
            "book": f"book/{slug_b}/far/far-book",
            "book-by-id": f"book/{org_b}/far/far-book",
            "chapter": f"chapter/{slug_b}/far/far-book/map",
            "chapter-by-id": f"chapter/{org_b}/far/far-book/map",
        },
        "missing": {
            "project": f"project/{uuid4()}",
            "feedback": f"feedback/{uuid4()}",
            "document": "document/987654321",
            "document-at": f"document/{slug_b}/far/no-such-note",
            "book": f"book/{slug_b}/far/no-such-book",
            "book-by-id": f"book/{org_b}/far/no-such-book",
            "chapter": f"chapter/{slug_b}/far/far-book/no-such-chapter",
            "chapter-by-id": f"chapter/{org_b}/far/no-such-book/map",
        },
    }


MALFORMED = (
    "project/not-a-uuid",
    "feedback/not-a-uuid",
    "document/abc",
    "document/-1",
    "document/0",
    "document/007",
    "document/@nobody/far/x",
    "document/nobody-at-all/far/x",
    "book/nobody-at-all/far/x",
    "book/@nobody/far/x",
    "chapter/nobody-at-all/far/x/y",
    "chapter/00000000-0000-0000-0000-000000000000/far/far-book/map",
    "workspace/anything",  # no such kind
)


def _get(client: TestClient, ref: str, headers: dict):
    return client.get(f"/app/locate/{ref}", headers=headers)


def _shape(res) -> tuple:
    """Everything an answer says: status, every header, the body's bytes."""

    return res.status_code, sorted(res.headers.items()), res.content


def test_a_member_of_both_orgs_learns_the_org_whichever_is_active(lc):
    w = _world(lc)
    session = w["member"]["session"]
    for active in (None, w["org_a"], w["org_b"]):
        headers = {**session, **({"X-Sikstack-Org": active} if active else {})}
        for kind, ref in w["refs"].items():
            res = _get(lc, ref, headers)
            assert res.status_code == 200, (kind, active, res.text)
            tenant = res.json()["tenant"]
            assert tenant == {"id": w["org_b"], "name": "second", "slug": w["slug_b"]}, kind


def test_another_orgs_thing_reads_exactly_as_a_missing_one(lc):
    w = _world(lc)
    outsider = w["outsider"]["session"]
    member = w["member"]["session"]
    # The reference answer: a thing that exists nowhere, asked by the member.
    reference = _shape(_get(lc, w["missing"]["project"], member))
    assert reference[0] == 404 and reference[2] == b'{"detail":"Not Found"}'
    for kind in w["refs"]:
        foreign = _shape(_get(lc, w["refs"][kind], outsider))
        missing_for_outsider = _shape(_get(lc, w["missing"][kind], outsider))
        missing_for_member = _shape(_get(lc, w["missing"][kind], member))
        assert foreign == missing_for_outsider == missing_for_member == reference, kind
    for ref in MALFORMED:
        assert _shape(_get(lc, ref, outsider)) == reference, ref
        assert _shape(_get(lc, ref, member)) == reference, ref


def test_it_never_answers_403_and_ignores_the_org_header(lc):
    w = _world(lc)
    foreign_org = w["outsider"]["tenant"]["id"]
    refs = [*w["refs"].values(), *w["missing"].values(), *MALFORMED]
    for who, expect_found in ((w["member"], True), (w["outsider"], False)):
        for header in (foreign_org, str(uuid4()), "not-a-uuid", ""):
            headers = {**who["session"], "X-Sikstack-Org": header}
            for ref in refs:
                res = _get(lc, ref, headers)
                assert res.status_code != 403, (ref, header)
                found = ref in w["refs"].values() and expect_found
                assert res.status_code == (200 if found else 404), (ref, header, res.text)


def test_it_changes_nothing(lc):
    w = _world(lc)
    session = w["member"]["session"]
    before = lc.get("/auth/me", headers=session).json()
    for ref in [*w["refs"].values(), *w["missing"].values()]:
        res = _get(lc, ref, {**session, "X-Sikstack-Org": w["org_b"]})
        assert "set-cookie" not in res.headers, ref
    after = lc.get("/auth/me", headers=session).json()
    # The header-less session still acts in its first org; memberships are unchanged.
    assert after["active_tenant_id"] == before["active_tenant_id"] == w["org_a"]
    assert after["tenants"] == before["tenants"]
    # The things still read in B as before.
    in_b = {**session, "X-Sikstack-Org": w["org_b"]}
    project_id = w["refs"]["project"].split("/", 1)[1]
    assert lc.get(f"/app/projects/{project_id}", headers=in_b).status_code == 200
    feedback_id = w["refs"]["feedback"].split("/", 1)[1]
    assert lc.get(f"/app/feedback/{feedback_id}", headers=in_b).status_code == 200


def test_no_session_is_the_generic_401(lc):
    w = _world(lc)
    for ref in (w["refs"]["project"], w["missing"]["project"], "document/abc"):
        assert _get(lc, ref, {}).status_code == 401
        assert _get(lc, ref, {"Authorization": "Bearer nope"}).status_code == 401
    # A bad session's 401 does not depend on the reference either.
    assert _shape(_get(lc, w["refs"]["project"], {})) == _shape(_get(lc, w["missing"]["project"], {}))


def test_a_book_read_by_an_outsider_is_the_missing_books_404(lc):
    """The book page's own read answers a non-member exactly as it answers a book that does not
    exist (by slug and by tenant id), so the miss page's sentence is all they learn."""

    w = _world(lc)
    outsider = w["outsider"]["session"]
    for org in (w["slug_b"], w["org_b"]):
        foreign = lc.get(f"/app/orgs/{org}/far/books/far-book", headers=outsider)
        missing = lc.get(f"/app/orgs/{org}/far/books/no-such-book", headers=outsider)
        assert foreign.status_code == 404, foreign.text
        assert (foreign.status_code, foreign.content) == (missing.status_code, missing.content)
    # The member reads it in B, and misses it from A (the miss the web follows from).
    member = w["member"]["session"]
    in_b = {**member, "X-Sikstack-Org": w["org_b"]}
    in_a = {**member, "X-Sikstack-Org": w["org_a"]}
    assert lc.get(f"/app/orgs/{w['org_b']}/far/books/far-book", headers=in_b).status_code == 200
    assert lc.get(f"/app/orgs/{w['org_b']}/far/books/far-book", headers=in_a).status_code == 404
