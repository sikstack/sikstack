"""Which of the caller's orgs holds a thing: ``GET /app/locate/...`` (session only).

A link a member opens may point into another of their orgs: every read is scoped to
the active org, so the page would say "not found". The web asks here on such a miss,
and switches the active org when the answer names another of the caller's orgs.

    GET /app/locate/project/{project_id}             a project (uuid)
    GET /app/locate/feedback/{feedback_id}           a feedback item (uuid)
    GET /app/locate/document/{doc_id}                a document by id (int)
    GET /app/locate/document/{org}/{project}/{slug}  a document by its pretty address
    GET /app/locate/book/{org}/{project}/{book}      a book (org by slug or tenant id)
    GET /app/locate/chapter/{org}/{project}/{book}/{chapter}
                                                     a chapter of a book (one with a live variant)

**200** ``{"tenant": {"id", "name", "slug"}}`` only when the thing exists and its org
is one of the caller's memberships (the active one included). **Every** other case
(a missing thing, a malformed or unknown reference, another org's thing, legacy mode)
is the one 404 below, byte for byte, with nothing echoed back: the route is no oracle
for anything outside the caller's orgs. It never answers 403: the session's own
``X-Sikstack-Org`` header is ignored here (a stale org cookie must not refuse the
very lookup that repairs it), and membership is read from the user's tenants.

It reads only the thing's owner, and changes nothing (the session resolve stamps the
token's ``last_used_at``, as on every session call). Without a session it is the
shared generic 401.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from server import config, db
from server.accounts.auth import require_user
from server.accounts.service import get_accounts_service
from server.accounts.types import TenantRecord

router = APIRouter()

#: The one answer for everything the caller may not learn about: the body FastAPI gives
#: an unmatched path, so even an unknown kind or a malformed address reads the same.
NOT_FOUND_BODY = b'{"detail":"Not Found"}'

def _not_found() -> Response:
    return Response(content=NOT_FOUND_BODY, status_code=404, media_type="application/json")


def _found(tenant: TenantRecord) -> JSONResponse:
    return JSONResponse(
        {"tenant": {"id": str(tenant.id), "name": tenant.name, "slug": tenant.slug}}
    )


def _bearer_only(request: Request) -> Request:
    """The same request carrying only its ``Authorization`` header, all the session resolve
    needs: no org header (``X-Sikstack-Org`` or its older spelling) reaches ``require_user``,
    so it never picks an active org and never 403s."""

    scope = dict(request.scope)
    scope["headers"] = [
        (name, value)
        for name, value in request.scope.get("headers", [])
        if name.lower() == b"authorization"
    ]
    return Request(scope)


async def _memberships(request: Request) -> dict[UUID, TenantRecord]:
    """The caller's orgs by id (``require_user``'s resolve; a session miss is its 401)."""

    ctx = await require_user(_bearer_only(request))
    tenants = await get_accounts_service().list_tenants_for_user(ctx.user.id)
    return {tenant.id: tenant for tenant in tenants}


def _uuid(raw: str) -> UUID | None:
    try:
        return UUID(raw)
    except ValueError:
        return None


async def _project_tenant(project_id: UUID | None) -> UUID | None:
    if project_id is None:
        return None
    project = await get_accounts_service().get_project(project_id)
    return project.tenant_id if project is not None else None


def _owner_of_doc(doc: dict | None) -> UUID | None:
    if doc is None or not doc.get("tenant_id"):
        return None  # a missing row, or the legacy '' sentinel: no org holds it
    return _uuid(str(doc["tenant_id"]))


def _answer(owner: UUID | None, orgs: dict[UUID, TenantRecord]) -> Response:
    tenant = orgs.get(owner) if owner is not None else None
    return _found(tenant) if tenant is not None else _not_found()


@router.get("/app/locate/project/{project_id}")
async def locate_project(project_id: str, request: Request) -> Response:
    orgs = await _memberships(request)
    if config.database_url() is None:
        return _not_found()
    return _answer(await _project_tenant(_uuid(project_id)), orgs)


@router.get("/app/locate/feedback/{feedback_id}")
async def locate_feedback(feedback_id: str, request: Request) -> Response:
    orgs = await _memberships(request)
    if config.database_url() is None:
        return _not_found()
    wanted = _uuid(feedback_id)
    if wanted is None:
        return _not_found()
    from server.feedback.service import get_feedback_service

    record = await get_feedback_service().get_feedback_event(wanted)
    # A record in no project is read by no session (``_scope_project_ids``): no org holds it.
    owner = await _project_tenant(record.project_id) if record is not None else None
    return _answer(owner, orgs)


@router.get("/app/locate/document/{doc_id}")
async def locate_document(doc_id: str, request: Request) -> Response:
    orgs = await _memberships(request)
    if config.database_url() is None:
        return _not_found()
    # Ids are positive integers in their plain decimal spelling (as the web's address check has them).
    if not (doc_id.isascii() and doc_id.isdigit()) or doc_id.startswith("0"):
        return _not_found()
    conn = db.connect()
    try:
        doc = db.get_document(conn, int(doc_id))
    finally:
        conn.close()
    return _answer(_owner_of_doc(doc), orgs)


@router.get("/app/locate/document/{org}/{project}/{slug}")
async def locate_document_at(org: str, project: str, slug: str, request: Request) -> Response:
    orgs = await _memberships(request)
    if config.database_url() is None:
        return _not_found()
    tenant = await get_accounts_service().get_tenant_by_slug(org)
    # Not one of the caller's orgs: answered before the document is looked for.
    if tenant is None or tenant.id not in orgs:
        return _not_found()
    conn = db.connect()
    try:
        doc = db.find_latest_document_by_slug(conn, project, slug, tenant_id=str(tenant.id))
    finally:
        conn.close()
    return _answer(tenant.id if doc is not None else None, orgs)


async def _member_org(org: str, orgs: dict[UUID, TenantRecord]) -> UUID | None:
    """``org`` (a tenant id or an org slug, as a book's address allows either) when it is one of
    the caller's orgs, else ``None``: anything else is answered before a book is looked for."""

    wanted = _uuid(org)
    if wanted is None:
        tenant = await get_accounts_service().get_tenant_by_slug(org)
        wanted = tenant.id if tenant is not None else None
    return wanted if wanted is not None and wanted in orgs else None


def _book_in(tenant_id: UUID, project: str, book: str) -> dict | None:
    conn = db.connect()
    try:
        return db.get_book(conn, project=project, slug=book, tenant_id=str(tenant_id))
    finally:
        conn.close()


@router.get("/app/locate/book/{org}/{project}/{book}")
async def locate_book(org: str, project: str, book: str, request: Request) -> Response:
    orgs = await _memberships(request)
    if config.database_url() is None:
        return _not_found()
    tenant_id = await _member_org(org, orgs)
    if tenant_id is None:
        return _not_found()
    found = _book_in(tenant_id, project, book)
    return _answer(tenant_id if found is not None else None, orgs)


@router.get("/app/locate/chapter/{org}/{project}/{book}/{chapter}")
async def locate_chapter(
    org: str, project: str, book: str, chapter: str, request: Request
) -> Response:
    orgs = await _memberships(request)
    if config.database_url() is None:
        return _not_found()
    tenant_id = await _member_org(org, orgs)
    if tenant_id is None:
        return _not_found()
    found = _book_in(tenant_id, project, book)
    # The chapter route reads only a chapter with a live variant; a bare manifest entry is a miss.
    live = found is not None and any(
        c["key"] == chapter and c["variants"] for c in found["chapters"]
    )
    return _answer(tenant_id if live else None, orgs)
