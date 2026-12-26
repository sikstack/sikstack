"""The Design service's API: publish, list and delete builds; members' reads, share and open.

**Engine-facing**, with the project's ``workspace`` key as the bearer
(``resolve_api_workspace``: another project's key 404, any other caller 403, no or a
revoked key 401), like ``/api/workspace``:

- ``POST /api/design/{project_id}/builds``: the body is one ``tar.gz`` of the build
  folder (``design/out/``: ``manifest.json`` at its root). Over ``MAX_UPLOAD_BYTES``
  (32 MB) is a 413 before or while it is read; it is unpacked under the caps
  (``server.design.unpack``: files and folders only, clean relative names, 100 MB
  unpacked, 10,000 files, a 413 or 400 naming the size and the cap; a name the
  filesystem refuses is a 400 naming the entry) and must hold a marked
  ``manifest.json`` whose pages, states, options and round the viewer can open, each page
  and state with its ``order`` (``server.design.manifest``), else a 400 whose one line names
  the first thing wrong, the fix and how many more; nothing is stored. A fault of the server's
  own (a full disk) is a logged 500 that says so. No org's builds together are capped (the design
  pool only mails the operator, ``limits.note_pool``), and a project keeps its newest 10 and every
  signed one: a publish past that removes the oldest builds that are neither signed nor shared,
  rows and files, once its own build is stored (never the build it revises).
  ``201 {build, viewer, url}``; every publish is a new build. A
  build whose manifest's ``recording.file`` is under ``design/data/local/`` is
  private. An ``X-Sikstack-Checkout`` header, when sent, is kept as where it came from.
  ``?revises=<build>`` names the build this one is the next version of (the engine sends its
  slice's last publish): it must be a build of the same project, else a 422 and nothing is
  stored; deleting that build later leaves ``revises`` null (``0029``).
- ``GET /api/design/{project_id}/builds`` → ``{builds}``, newest first.
- ``DELETE /api/design/{project_id}/builds/{build}`` → ``{deleted}``: the row, then
  the files; the build's host answers 404 from then on. 404 for a build the project
  does not hold. A signed build goes too: this is the deliberate way.
- ``POST /api/design/{project_id}/builds/{build}/sign`` → ``{build, signed_at}``: marks the build the
  operator signed off (``sikstack design-sign``), so no later publish removes it. The words stay in the
  workspace. Marking it again answers the first time. 404 for a build the project does not hold.
- ``GET /api/design/{project_id}/builds/{build}/notes`` → ``{build, notes}``: reviewers' notes
  on the build, oldest first, each ``{id, author, guest, at, text, pins}`` with the pins it
  mentions (``{n, entry, state, anchor}``, ``server.design.notes``); what the stop's pull reads.

**Members**, session-only like every ``/app/`` route (another org's project, or a
build it does not hold, is a 404):

- ``GET /app/projects/{project_id}/design/builds`` → ``{builds}``, newest first.
- ``GET /app/projects/{project_id}/design/builds/{build}`` → ``{build, manifest, versions}``; ``manifest``
  is what the reading keeps of it (``server.design.manifest.as_json``): pages, options, round. ``versions``
  is the design's chain, oldest first, each with ``signed``, true or false.
- ``GET …/builds/{build}/notes`` → the same answer as the key's read above.
- ``POST …/builds/{build}/share {on}`` → ``{build}``: the share link on (a new link
  each time) or off. A private build is a 409 with one line.
- ``POST …/builds/{build}/open {path?}`` → ``{url}``: a ticket for this build and this
  member, good for a minute and once, on the build's friendly address
  (``<name origin>/_open?t=…&next=<path>``). The web's ``/api/design/open`` redirects there
  ("Open in new tab", top level). 503 when the server has no user-pages domain or secret.
- ``POST …/builds/{build}/frame`` → ``{origin, expires_at}``: a frame session for this build
  and this member (``server.design.sessions``), the origin of its own cookie-less host
  (``https://s-<sid>.sikstack.page``) the viewer frames the build's pages from. 503 when the
  server has no user-pages domain.

A build's JSON: ``{id, name, viewer, url, commit, branch, dirty, recording,
recording_name, private, size, files, pages, options, published_at, published_from,
revises, signed_at, share: {on, url?}}`` (the share link's ``url`` only for members). ``viewer`` is the
address a person opens: the build's viewer on the app
(``<app origin>/projects/<project>/design/<build>``, the app's origin from
``KB_DESIGN_APP_ORIGIN``, else ``KB_PUBLIC_BASE_URL``), which frames the build
through a frame session. ``url`` is the build's friendly address on the user-pages domain
(``KB_DESIGN_PAGES_ORIGIN`` with its ``name``), which admits only a ticket, a cookie it
traded for, or a share link while on. Every route answers 404 without
``DATABASE_URL``.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
from datetime import UTC
from typing import Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from server import config, limits
from server.accounts.auth import AuthContext, require_user, sikstack_header
from server.api_auth import ApiAuthContext, resolve_api_workspace
from server.app_api import _load_scoped_project
from server.design import changes as design_changes
from server.design import manifest as manifests
from server.design import pages as host_pages
from server.design import notes, sessions, settings, store, tokens
from server.design.store import BuildRecord, BuildSummary, DesignStoreError, VersionSummary
from server.design.unpack import BuildRefused, facts, mb, unpack
from server.design_serve import viewer_url
from server.usage.metering import stamp_credential_used

logger = logging.getLogger(__name__)

router = APIRouter()

_NO_PROJECT = UUID(int=0)
_CHECKOUT = re.compile(r"[^\x00-\x1f\x7f]{1,200}")


def _dormant() -> None:
    if config.database_url() is None:
        raise HTTPException(status_code=404, detail="Not Found")


def _unavailable() -> HTTPException:
    return HTTPException(status_code=503, detail="the design builds store is unavailable")


def _no_build() -> HTTPException:
    return HTTPException(status_code=404, detail="build not found")


def _iso(value: Any) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _build_json(
    build: BuildRecord | BuildSummary,
    *,
    member: bool,
    version: VersionSummary | None = None,
) -> dict[str, Any]:
    origin = settings.page_origin(build.name)
    if isinstance(build, BuildSummary):
        recording_name = build.recording_name
        page_count = build.page_count
        has_options = build.has_options
        ver = version or build.version
    else:
        manifest = build.manifest if isinstance(build.manifest, dict) else {}
        recording = manifest.get("recording") if isinstance(manifest.get("recording"), dict) else {}
        pages = manifest.get("pages") if isinstance(manifest.get("pages"), list) else []
        recording_name = recording.get("name") if isinstance(recording.get("name"), str) else None
        page_count = len(pages)
        has_options = isinstance(manifest.get("options"), dict)
        ver = version
    if ver is None:
        ver = VersionSummary(n=1, total=1, latest_id=build.id)
    changes = None if (build.revises is None or ver.n <= 1) else build.changes
    share: dict[str, Any] = {"on": build.share_on}
    if member:
        share["url"] = (
            f"{origin}/_share/{build.share_token}" if build.share_on and build.share_token and origin else None
        )
    return {
        "id": build.id,
        "name": build.name,
        "title": build.title,
        "viewer": viewer_url(build.project_id, build.id),
        "url": f"{origin}/" if origin else None,
        "commit": build.source_commit,
        "branch": build.source_branch,
        "dirty": build.source_dirty,
        "recording": build.recording_file,
        "recording_name": recording_name,
        "private": build.private,
        "size": build.size_bytes,
        "files": build.file_count,
        "pages": page_count,
        "options": has_options,
        "published_at": _iso(build.published_at),
        "published_from": build.published_from,
        "revises": build.revises,
        "signed_at": _iso(build.signed_at) if build.signed_at is not None else None,
        "version": {"n": ver.n, "total": ver.total, "latest_id": ver.latest_id},
        "changes": changes,
        "share": share,
    }


async def _key_caller(request: Request, project_id: str, background_tasks: BackgroundTasks):
    _dormant()
    try:
        pid = UUID(project_id)
    except ValueError:
        pid = _NO_PROJECT
    ctx = await resolve_api_workspace(request, pid)
    background_tasks.add_task(stamp_credential_used, ctx.credential_id)
    return ctx


# -- engine-facing ----------------------------------------------------------------------


def _too_large(size: int, *, at_least: bool) -> HTTPException:
    what = f"at least {size:,}" if at_least else f"{size:,}"
    return HTTPException(
        status_code=413,
        detail=(
            f"the upload is {what} bytes ({mb(size)}): the cap is {mb(settings.MAX_UPLOAD_BYTES)} "
            "compressed"
        ),
    )


#: An over-cap body is still read (and dropped) up to this size, so a client that sends it
#: whole (most do not wait for ``100 Continue``) reads the 413's line instead of a broken pipe.
DRAIN_LIMIT_BYTES = 64 * 1024 * 1024


async def _drain(stream: Any, read: int, limit: int) -> int:
    async for chunk in stream:
        read += len(chunk)
        if read > limit:
            break
    return read


async def _receive(request: Request, folder) -> Any:
    """Stream the body into a file beside the staging folder, under the upload cap."""

    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            length = int(declared)
        except ValueError:
            raise HTTPException(status_code=400, detail="invalid Content-Length") from None
        if length > settings.MAX_UPLOAD_BYTES:
            if length <= DRAIN_LIMIT_BYTES:
                await _drain(request.stream(), 0, DRAIN_LIMIT_BYTES)
            raise _too_large(length, at_least=False)
    path = folder.with_name(folder.name + ".tar.gz")
    total = 0
    stream = request.stream()
    with open(path, "wb") as out:
        async for chunk in stream:
            total += len(chunk)
            if total > settings.MAX_UPLOAD_BYTES:
                total = await _drain(stream, total, DRAIN_LIMIT_BYTES)
                raise _too_large(total, at_least=total > DRAIN_LIMIT_BYTES)
            out.write(chunk)
    if total == 0:
        raise HTTPException(status_code=400, detail="the body must be the build folder as one tar.gz")
    return path


def _unpack_file(path, folder):
    with open(path, "rb") as stream:
        return unpack(stream, folder)


async def _revises(project_id: UUID, value: str | None) -> BuildRecord | None:
    """The upload's ``revises`` parent: ``None`` when not sent (or empty), else that build of this
    project, or a 422."""

    if value is None or value == "":
        return None
    try:
        parent = await store.get(project_id, value) if store.is_build_id(value) else None
    except DesignStoreError as exc:
        raise _unavailable() from exc
    if parent is None:
        shown = value if len(value) <= 64 else value[:64] + "…"
        raise HTTPException(
            status_code=422,
            detail=f"revises={shown} is no build of this project: a build revises only a build of its own project",
        )
    return parent


async def _prunable(project_id: UUID, *, revises: str | None = None) -> list[store.PrunableRow]:
    """The builds this publish prunes: the project keeps its newest
    ``limits.design_keep_builds()`` builds and every signed one (``store.prunable``: the oldest that are
    neither signed nor shared go once the new one is stored, deprioritizing the active chain and never
    pruning ``revises``)."""

    try:
        rows = await store.prunable_rows(project_id)
    except DesignStoreError as exc:
        raise _unavailable() from exc
    active = (
        set(store.chain([(r.id, r.revises, r.published_at) for r in rows], revises))
        if revises is not None
        else None
    )
    return store.prunable(rows, limits.design_keep_builds(), active_chain=active, keep_id=revises)


async def _note_pool() -> None:
    """One operator mail a day once every org's builds near the design pool's ceiling."""

    try:
        used = await store.pool_bytes()
    except DesignStoreError:
        return
    await limits.note_pool("design builds", used, limits.design_pool_max_bytes())


@router.post("/api/design/{project_id}/builds", status_code=201)
async def publish_build(
    project_id: str, request: Request, background_tasks: BackgroundTasks
) -> JSONResponse:
    ctx = await _key_caller(request, project_id, background_tasks)
    assert ctx.project_id is not None
    try:
        return await _store_upload(ctx, request)
    except OSError as exc:
        # The build's own faults are refused by name (``BuildRefused``); what is left is this server's: a full
        # disk, no file handle left, a folder it may not write.
        logger.exception("design: an upload could not be stored")
        raise HTTPException(
            status_code=500,
            detail="the server could not store the build: a fault of its own, not the build's. Publish it again later",
        ) from exc


async def _store_upload(ctx: ApiAuthContext, request: Request) -> JSONResponse:
    assert ctx.project_id is not None
    folder = store.staging_folder()
    archive = None
    placed = False
    try:
        archive = await _receive(request, folder)
        parent = await _revises(ctx.project_id, request.query_params.get("revises"))
        revises = parent.id if parent is not None else None
        try:
            unpacked = await run_in_threadpool(_unpack_file, archive, folder)
        except BuildRefused as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from None
        manifest = design_changes.inherit_round(
            unpacked.manifest, parent.manifest if parent is not None else None
        )
        try:
            title = design_changes.resolve_title(
                request.query_params.get("title"),
                manifest,
                parent.title if parent is not None else None,
            )
            round_ = manifest.get("round") if isinstance(manifest, dict) else None
            raw_changes = round_.get("changes") if isinstance(round_, dict) else None
            explicit = design_changes.validate_explicit_changes(raw_changes, manifest)
        except design_changes.ChangeRefused as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        computed_changes = design_changes.compute_changes(
            manifest,
            parent.manifest if parent is not None else None,
            explicit,
        )
        about = facts(unpacked.manifest)
        # The build this one revises is never pruned by its own next version's publish.
        drop = await _prunable(ctx.project_id, revises=revises)
        checkout = (sikstack_header(request, "Checkout") or "").strip()
        build_id = store.new_build_id()
        store.place(folder, build_id)
        placed = True
        try:
            build = await store.create(
                build_id=build_id,
                project_id=ctx.project_id,
                commit=about.commit,
                branch=about.branch,
                dirty=about.dirty,
                recording=about.recording,
                size=unpacked.size,
                files=unpacked.files,
                manifest=manifest,
                published_by=ctx.credential_id,
                published_from=checkout if _CHECKOUT.fullmatch(checkout) else None,
                private=about.private,
                revises=revises,
                title=title,
                changes=computed_changes,
            )
        except DesignStoreError as exc:
            store.remove_folder(store.root() / build_id)
            raise _unavailable() from exc
    finally:
        if archive is not None:
            with contextlib.suppress(OSError):
                os.unlink(archive)
        else:
            with contextlib.suppress(OSError):
                os.unlink(folder.with_name(folder.name + ".tar.gz"))
        if not placed:
            store.remove_folder(folder)
    await store.prune(ctx.project_id, drop)
    await _note_pool()
    try:
        ver = await store.version_summary(ctx.project_id, build.id)
    except DesignStoreError:
        ver = None
    body = _build_json(build, member=False, version=ver)
    # The round as stored (a revision may have inherited it), for the publisher's own record.
    stored = manifests.read(build.manifest).round
    round_pages = list(stored.pages) if stored is not None else []
    return JSONResponse(
        {"build": body, "viewer": body["viewer"], "url": body["url"], "round": round_pages}, status_code=201
    )


@router.get("/api/design/{project_id}/builds")
async def list_builds_by_key(
    project_id: str, request: Request, background_tasks: BackgroundTasks
) -> dict[str, Any]:
    ctx = await _key_caller(request, project_id, background_tasks)
    assert ctx.project_id is not None
    try:
        builds = await store.list_summaries(ctx.project_id)
    except DesignStoreError as exc:
        raise _unavailable() from exc
    return {"builds": [_build_json(b, member=False) for b in builds]}


@router.delete("/api/design/{project_id}/builds/{build_id}")
async def delete_build_by_key(
    project_id: str, build_id: str, request: Request, background_tasks: BackgroundTasks
) -> dict[str, Any]:
    ctx = await _key_caller(request, project_id, background_tasks)
    assert ctx.project_id is not None
    try:
        gone = await store.delete_build(ctx.project_id, build_id)
    except DesignStoreError as exc:
        raise _unavailable() from exc
    if not gone:
        raise _no_build()
    return {"deleted": build_id}


@router.post("/api/design/{project_id}/builds/{build_id}/sign")
async def sign_build_by_key(
    project_id: str, build_id: str, request: Request, background_tasks: BackgroundTasks
) -> dict[str, Any]:
    ctx = await _key_caller(request, project_id, background_tasks)
    assert ctx.project_id is not None
    try:
        signed_at = await store.sign(ctx.project_id, build_id)
    except DesignStoreError as exc:
        raise _unavailable() from exc
    if signed_at is None:
        raise _no_build()
    return {"build": build_id, "signed_at": _iso(signed_at)}


# -- members ----------------------------------------------------------------------------


async def _member_build(project_id: UUID, build_id: str, ctx: AuthContext) -> BuildRecord:
    project = await _load_scoped_project(project_id, ctx)
    try:
        build = await store.get(project.id, build_id)
    except DesignStoreError as exc:
        raise _unavailable() from exc
    if build is None:
        raise _no_build()
    return build


@router.get("/app/projects/{project_id}/design/builds")
async def list_builds(project_id: UUID, ctx: AuthContext = Depends(require_user)) -> dict[str, Any]:
    _dormant()
    project = await _load_scoped_project(project_id, ctx)
    try:
        builds = await store.list_summaries(project.id)
    except DesignStoreError as exc:
        raise _unavailable() from exc
    return {"builds": [_build_json(b, member=True) for b in builds]}


@router.get("/app/projects/{project_id}/design/builds/{build_id}")
async def get_build(
    project_id: UUID, build_id: str, ctx: AuthContext = Depends(require_user)
) -> dict[str, Any]:
    _dormant()
    build = await _member_build(project_id, build_id, ctx)
    try:
        vers = await store.versions(build.project_id, build.id)
    except DesignStoreError as exc:
        raise _unavailable() from exc
    open_n = next((v.n for v in vers if v.id == build.id), 1)
    ver_summary = VersionSummary(
        n=open_n,
        total=len(vers) or 1,
        latest_id=vers[-1].id if vers else build.id,
    )
    versions_json = [
        {
            "n": v.n,
            "id": v.id,
            "at": _iso(v.published_at),
            "title": v.title,
            "notes": v.notes,
            "changes": None if v.n <= 1 else v.changes,
            "signed": v.signed,
        }
        for v in vers
    ]
    return {
        "build": _build_json(build, member=True, version=ver_summary),
        "manifest": manifests.as_json(manifests.read(build.manifest)),
        "versions": versions_json,
    }


@router.post("/app/projects/{project_id}/design/builds/{build_id}/share")
async def share_build(
    project_id: UUID,
    build_id: str,
    on: bool = Body(..., embed=True),
    ctx: AuthContext = Depends(require_user),
) -> dict[str, Any]:
    _dormant()
    build = await _member_build(project_id, build_id, ctx)
    if build.private:
        raise HTTPException(
            status_code=409,
            detail=(
                f"this build was made from a private recording ({build.recording_file}) "
                "and cannot be shared"
            ),
        )
    try:
        updated = await store.set_share(build.project_id, build.id, on)
    except DesignStoreError as exc:
        raise _unavailable() from exc
    if updated is None:
        raise _no_build()
    try:
        ver = await store.version_summary(updated.project_id, updated.id)
    except DesignStoreError:
        ver = None
    return {"build": _build_json(updated, member=True, version=ver)}


def _next_path(value: Any) -> str:
    if value is None:
        return "/"
    if not host_pages.is_host_path(value) or len(value) > host_pages.MAX_NEXT:
        raise HTTPException(status_code=422, detail="path must be a path on the build's host, starting with /")
    return value


@router.post("/app/projects/{project_id}/design/builds/{build_id}/open")
async def open_build(
    project_id: UUID,
    build_id: str,
    path: str | None = Body(default=None, embed=True),
    exact: bool = Body(default=False, embed=True),
    ctx: AuthContext = Depends(require_user),
) -> dict[str, Any]:
    _dormant()
    target = _next_path(path)
    build = await _member_build(project_id, build_id, ctx)
    origin = settings.page_origin(build.name)
    secret = settings.secret()
    if origin is None or secret is None:
        raise HTTPException(status_code=503, detail="this server does not serve design builds")
    ticket = tokens.mint_ticket(secret, build.id, str(ctx.user.id))
    suffix = "&exact=1" if exact else ""
    return {"url": f"{origin}/_open?t={quote(ticket, safe='')}&next={quote(target, safe='/')}{suffix}"}


@router.post("/app/projects/{project_id}/design/builds/{build_id}/frame")
async def frame_build(
    project_id: UUID, build_id: str, ctx: AuthContext = Depends(require_user)
) -> dict[str, Any]:
    _dormant()
    build = await _member_build(project_id, build_id, ctx)
    if settings.pages_pattern() is None:
        raise HTTPException(status_code=503, detail="this server does not serve design builds")
    try:
        sid, ends = await store.open_frame_session(build.id, ctx.user.id)
    except DesignStoreError as exc:
        raise _unavailable() from exc
    return {"origin": settings.page_origin(sessions.label(sid)), "expires_at": _iso(ends)}


# -- reviewers' notes (``server.design.notes``) -----------------------------------------


async def _notes_of(build: BuildRecord) -> dict[str, Any]:
    try:
        got = await notes.read_for_api(build.id)
    except DesignStoreError as exc:
        raise _unavailable() from exc
    return {"build": build.id, **got}


@router.get("/api/design/{project_id}/builds/{build_id}/notes")
async def build_notes_by_key(
    project_id: str, build_id: str, request: Request, background_tasks: BackgroundTasks
) -> dict[str, Any]:
    ctx = await _key_caller(request, project_id, background_tasks)
    assert ctx.project_id is not None
    try:
        build = await store.get(ctx.project_id, build_id)
    except DesignStoreError as exc:
        raise _unavailable() from exc
    if build is None:
        raise _no_build()
    return await _notes_of(build)


@router.get("/app/projects/{project_id}/design/builds/{build_id}/notes")
async def build_notes(
    project_id: UUID, build_id: str, ctx: AuthContext = Depends(require_user)
) -> dict[str, Any]:
    _dormant()
    return await _notes_of(await _member_build(project_id, build_id, ctx))
