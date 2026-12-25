"""The design origin: each published design build served on the user-pages domain.

A small ASGI app in the API's image, on its own port
(``uvicorn server.design_serve:app``, one worker: the ticket ledger is in memory, so
during a rolling deploy's overlap each copy keeps its own; ``tokens.TicketLedger``
bounds what that allows). It
answers three kinds of ``Host`` (``server.design.settings``):

- **A build's friendly name** on the user-pages domain (``KB_DESIGN_PAGES_ORIGIN``,
  ``{label}`` = ``quiet-harbor-4k7m2x``, ``server.design.names``): the build's top-level
  address, admitted by its own first-party cookie.
- **A frame session** there (``{label}`` = ``s-<sid>``, ``server.design.sessions``): the
  members' viewer's frame, admitted by the host alone, with no cookie (on another site
  from the app a framed cookie is third-party, which WebKit refuses).
- **An old host** (``KB_DESIGN_LEGACY_ORIGIN``, ``d-{build}.sikstack.com``): a ``301`` to the
  build's friendly address with the path and query kept (an old ``/_open`` ticket goes to
  the build's viewer instead), and no byte of a build; only for a build published before
  the cutover (``settings.legacy_cutover``, 2026-12-01T03:32:08Z): a later build's old host
  is a 404 with no ``Location``.

Any other host, an unknown name or session, or a deleted build is a 404. One origin per
build keeps one build's script, ``localStorage`` and cookie off every other build, and the
export's absolute ``/_next/`` paths work as they do on ``design:serve``.

How a browser gets in at the friendly name, by a host-only cookie (``sikstack_design``;
on https ``__Host-sikstack_design``, so a sibling host can never plant one: ``HttpOnly``,
``SameSite=Lax``, ``Path=/``, ``Secure``), always by a top-level navigation, so the cookie
is first-party:

- ``GET /_open?t=<ticket>&next=<path>``: a member's ticket, minted by the API from
  their session for this build and this member (the web's ``/api/design/open``
  redirects here, "Open in new tab"). It must be unexpired, for this build, and unspent
  (each works once), and its member must still belong to the build's org.
- ``GET /_share/<token>?next=<path>``: the build's share link, while sharing is on.

Each lands in the build's review frame when the host serves one (``KB_DESIGN_FRAME_DIR``,
below), by ``server.design.review.landing``: at ``next`` when it names one of the frame's
pages (its ``state`` kept), else, with no ``next``, at the frame's first page. Without a
frame, or for a ``next`` the frame does not list, each lands on ``next`` when it is a path
on this host; else a member's open lands on ``/`` and a share link on ``/_pages``, the
build's page list.

**The review frame** (``/_review/...``): sikstack's own chrome around one page of the build
(``web/review``, a static export with ``basePath`` ``/_review``, served from
``KB_DESIGN_FRAME_DIR`` outside the repo's bind mount), on the build's own host, so it frames
the build's pages same-origin and reads them (``frame-ancestors 'self'``, below). It is
answered after the admission every path gets, never on a frame session's host (a 404), and
before any file of the build: ``GET /_review/api/build`` is the frame's one read
(``review.build_read``: the pages, the round, the title, the design's versions);
``GET /_review/api/version?build=<id>`` steps to another version of the design
(``review.version_target``: a 303 to that build's host with a member's fresh ticket or a
visitor's share link of that build). Another ``/_review/api/...`` path is a 404; every other
path under the prefix is a file of the export, resolved as a build's are (its own ``404.html``
for a miss). With no export configured, the whole prefix is a 404. A top-level ``GET`` (``Sec-Fetch-Dest:
document``) of one of the frame's pages answers a 303 into the frame (``review.framed``), so
an old link lands framed; the frame's own load of it (``iframe``) is served as the page.

``GET /_pages`` (exactly that path) is that list, which the host writes from the manifest
on the build's row (``server.design.share_list``): a build with a round lists the round's
pages, as the members' viewer does (it reads no query: an old ``/_pages?all=1`` answers the
same round list); a build with no round, every page; each page with its states, and the
options page's directions, each a link on this host (a page's and a state's into the frame
when the host serves one). It is answered after the admission every other path gets and
before the file lookup, so a build's own ``_pages`` file is never served (a Next export
writes none: a ``_`` folder is private in the app router). The host's own paths
(``/_pages``, ``/_open``, ``/_share/...``, ``/_review/...``, ``/_healthz``) are named once,
in ``server.design.pages`` (``pages.reserved``), whose upload check refuses a manifest page
at any of them. A frame session's host answers ``/_pages`` too (its links the build's own
pages), but never ``/_open``, ``/_share/...`` or ``/_review/...`` (a 404).

Every other request is re-checked against the database: the build still exists; a
member's cookie or frame session, that they are still an approved member of the build's
org (and the session has not ended); a share cookie, that sharing is still on with the
same link. So turning sharing off, or deleting the build, closes tabs and frames already
open. Only ``GET`` and ``HEAD``, on every path: any other method is a 405.

A refusal on an existing build's host (no cookie, a spent or stale ticket, a non-member,
a share link that is off, a frame session that ended) is a 403 page with no part of the
build, whose one link is the build's viewer on the app, through the app's own page
(``way_back_url``: the app's session cookie is ``SameSite=Strict``, and this is another
site): a member signed in there opens it, a signed-out browser is asked to sign in there
first, and anyone else is refused there as on any other project page. Nobody is told to
sign in with no way forward. A frame session's refusal shows inside the viewer's frame,
whose sandbox bars every top navigation, so a link there would do nothing: it says to
reload the page instead (``RELOAD``), which mints the viewer a new frame session, and has
no link (``_framed_refused``). A frame session's host opened at top level
(``Sec-Fetch-Dest: document``) gets the link as every other refusal does.

Files resolve as ``design:serve`` does (``server.design.pages``): the request's
raw path (the ASGI ``raw_path``, never Starlette's ``request.url``, which is rebuilt
from the decoded path and so cuts it at a decoded ``?`` or ``#``) with its query and
fragment dropped, percent-decoded once as UTF-8; then the path as a file, then
``<path>.html`` (a non-empty path not ending in ``/``), then ``<path>/index.html``,
each inside the build's folder and a regular file. ``/brands/`` is only
``brands/index.html``. Anything else (a malformed escape, a path over
``pages.MAX_URL_PATH``, which is answered before any filesystem call) is the build's
own ``404.html`` with a 404. A server that sends no ``raw_path`` (it is optional in
ASGI) is read by its decoded ``path``.

Every response, refusals and redirects included, carries ``Content-Security-Policy:
frame-ancestors <app origin>`` (the app, ``KB_DESIGN_APP_ORIGIN``, else ``KB_PUBLIC_BASE_URL``,
frames a frame session's host), and only where the frame is served, every answer on a build's
friendly name while ``KB_DESIGN_FRAME_DIR`` holds the export, ``frame-ancestors 'self'
<app origin>`` (``'self'``: the build's own host, which is one build's alone, so its review frame
frames its pages and nothing else of the user-pages domain does; a deleted build's 404 and the
store's 503 there included, so a frame left open shows them; a frame session's host, an old
host, a host whose label is no friendly name and a host with no export keep the app alone),
``Cross-Origin-Resource-Policy: same-origin`` (no
other site, a sibling build included, loads its files), ``X-Content-Type-Options:
nosniff``, ``Referrer-Policy: same-origin`` (a frame session's host never leaves as a
referrer), ``Cache-Control: no-store, no-transform`` (no cache keeps, and no proxy
rewrites, a build) and ``X-Robots-Tag: noindex`` (user pages are never indexed).
``GET /_healthz`` answers ``ok`` on any host.
"""

from __future__ import annotations

import hmac
import logging
import mimetypes
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from html import escape
from pathlib import Path
from urllib.parse import quote, unquote
from uuid import UUID

from starlette.applications import Starlette
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from server.design import names, pages, review, sessions, settings, share_list, store, tokens
from server.design.store import DesignStoreError, ServedBuild
from server.persistence.engine import dispose_engine

logger = logging.getLogger(__name__)

COOKIE = "sikstack_design"
#: The cookie's name on https: a ``__Host-`` cookie is host-only, ``Secure`` and ``Path=/``, so
#: no sibling host on the user-pages domain can set one for this host.
SECURE_COOKIE = "__Host-" + COOKIE
_LEDGER = tokens.TicketLedger()
_MAX_NEXT = 2048
_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
}


def _text(status: int, line: str) -> PlainTextResponse:
    return PlainTextResponse(line + "\n", status_code=status)


def viewer_url(project_id: UUID | str, build_id: str) -> str:
    """The build's viewer on the app (``<app origin>/projects/<project>/design/<build>``): the
    address a person opens a build at; it frames the build through a frame session."""

    return f"{settings.app_origin()}/projects/{project_id}/design/{build_id}"


def way_back_url(project_id: UUID | str, build_id: str) -> str:
    """The refusal page's link to the viewer, through the app's own page
    (``<app origin>/api/design/viewer?project=…&build=…``): the app's session cookie is
    ``SameSite=Strict``, so a link from this other site straight to the viewer would arrive
    signed out; the app's page moves on to the viewer by a navigation of its own, which the
    session rides."""

    return f"{settings.app_origin()}/api/design/viewer?project={project_id}&build={build_id}"


_REFUSAL_PAGE = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Open this design build in sikstack</title></head>
<body>
<p>{line}</p>
<p>{next}</p>
</body>
</html>
"""

#: A frame session's refusal, and its unknown or swept session's 404: what the viewer's frame shows.
ENDED = "This view of the build has ended."
#: The way back from inside the viewer's frame: a reload of the viewer mints a new frame session.
RELOAD = "Reload the page to open it again."


def _refused(
    served: ServedBuild,
    line: str = "This design build opens from sikstack, on its project's Design page.",
    action: str = "Open it in sikstack",
) -> HTMLResponse:
    """A 403 with none of the build, whose one link is the build's viewer on the app."""

    viewer = way_back_url(served.build.project_id, served.build.id)
    link = f'<a href="{escape(viewer, quote=True)}" target="_top">{escape(action)}</a>'
    return HTMLResponse(_REFUSAL_PAGE.format(line=escape(line), next=link), status_code=403)


def _framed_refused(request: Request, served: ServedBuild) -> HTMLResponse:
    """A frame session's 403 (it ended, or its member left the build's org), with none of the build.

    In the viewer's frame (``sandbox="allow-scripts allow-same-origin"``) a link cannot leave the
    frame: top navigation needs ``allow-top-navigation``, which the viewer never grants (it would let
    a build's script move the app's tab). So the page says to reload, and has no link: the viewer's
    reload mints a new session, and a member who left is refused by the app as on any project page.
    Only a top-level visit (``Sec-Fetch-Dest: document``) gets the link to the viewer.
    """

    if request.headers.get("sec-fetch-dest") == "document":
        return _refused(served, ENDED, "Open the build again in sikstack")
    return HTMLResponse(_REFUSAL_PAGE.format(line=escape(ENDED), next=escape(RELOAD)), status_code=403)


def _safe_next(value: str | None, fallback: str = "/") -> str:
    if (
        not value
        or not value.startswith("/")
        or value.startswith("//")
        or "\\" in value
        or len(value) > _MAX_NEXT
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in value)
    ):
        return fallback
    return value


def cookie_name() -> str:
    """``__Host-sikstack_design`` on an https user-pages domain, else ``sikstack_design``."""

    return SECURE_COOKIE if settings.secure_cookies() else COOKIE


def _cookie_values(request: Request) -> list[str]:
    """Every value of this host's cookie the browser sent (a sibling may have added more)."""

    wanted = cookie_name()
    values = []
    for part in request.headers.get("cookie", "").split(";"):
        name, sep, value = part.strip().partition("=")
        if sep and name == wanted and value:
            values.append(unquote(value))
    return values


def _enter(target: str, value: str) -> Response:
    response = RedirectResponse(target, status_code=303)
    response.set_cookie(
        cookie_name(),
        value,
        max_age=tokens.COOKIE_TTL_S,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.secure_cookies(),
    )
    return response


async def _admits(entry: tokens.Entry, served: ServedBuild) -> bool:
    build = served.build
    if entry.build_id != build.id:
        return False
    if entry.kind == "member" and entry.user_id:
        try:
            user = UUID(entry.user_id)
        except ValueError:
            return False
        return await store.is_member(served.tenant_id, user)
    if entry.kind == "share" and entry.share:
        return (
            build.share_on
            and not build.private
            and build.share_token is not None
            and hmac.compare_digest(tokens.share_digest(build.share_token), entry.share)
        )
    return False


def _path(scope: Scope) -> str | None:
    """The request's path as ``server.design.pages`` reads one (``pages.decode``), or ``None``."""

    raw = scope.get("raw_path")
    if raw is None:
        return scope["path"]  # already decoded once by the server
    return pages.decode(raw)


def _file(folder: Path, url_path: str | None) -> Response:
    root = folder.resolve()
    found = pages.find(root, url_path) if url_path is not None else None
    status = 200
    if found is None:
        status = 404
        found = pages.find(root, "/404.html")
        if found is None:
            return _text(404, "Not found in this build.")
    media = _TYPES.get(found.suffix.lower()) or mimetypes.guess_type(found.name)[0] or "application/octet-stream"
    return FileResponse(found, status_code=status, media_type=media)


def _page_list(served: ServedBuild, frame: bool = False) -> HTMLResponse:
    build = served.build
    fallback = share_list.build_title(build.source_commit, build.id)
    title = build.title or fallback
    subtitle = fallback if build.title else None
    return HTMLResponse(share_list.render(build.manifest, title=title, subtitle=subtitle, frame=frame))


def _effective_changes(build: store.BuildRecord, version_n: int | None = None) -> dict | None:
    """Per-version changes for a build: always ``None`` on a root/v1 build."""

    if build.revises is None or (version_n is not None and version_n <= 1):
        return None
    return build.changes


def _land(served: ServedBuild, value: str | None, fallback: str, *, version_n: int | None = None) -> str:
    """Where ``/_open`` or ``/_share/`` lands: in the review frame when the host serves one and
    ``review.landing`` places ``next`` there; else ``next`` when safe, else ``fallback``."""

    target = _safe_next(value, "")
    if settings.frame_dir() is not None:
        framed = review.landing(
            served.build.manifest,
            target or None,
            changes=_effective_changes(served.build, version_n),
        )
        if framed is not None:
            return framed
    return target or fallback


async def _forward_next(target: store.Version, raw_next: str | None) -> str:
    """The ``next`` path to forward onto a newer version's ``/_open`` or ``/_share/``, or ``""`` to omit it.

    Omitting ``next`` lets the target build land on its own default (its first changed page in ``/_review/``,
    or ``/`` / ``/_pages`` without a frame page). When ``next`` names a specific path on the host, keep it only
    when it still resolves on ``target``: ``/_pages`` always resolves; while the host serves the review frame,
    framed round pages (via ``review.landing``) and shown options / direction entries (via ``review.options_target``
    backed by an existing build file) resolve; without a frame, any existing build file resolves. Removed,
    renamed, or out-of-round page paths are dropped so redirecting across versions never 404s or drops a reviewer
    onto raw unframed HTML.
    """

    safe_next = _safe_next(raw_next, "")
    if not safe_next:
        return ""
    raw_path = safe_next.split("?", 1)[0].split("#", 1)[0]
    decoded = pages.decode_entry(raw_path)
    if decoded == share_list.PATH:
        return safe_next
    if settings.frame_dir() is not None:
        if safe_next == "/":
            return ""
        target_served = await store.served_by_name(target.name)
        if target_served is None:
            return ""
        if review.landing(target_served.build.manifest, safe_next) is not None:
            return safe_next
        if not review.options_target(target_served.build.manifest, safe_next):
            return ""
    folder = store.build_folder(target.id)
    if folder is None or decoded is None or pages.find(folder.resolve(), decoded) is None:
        return ""
    return safe_next


def _api_refusal(status: int, line: str) -> JSONResponse:
    return JSONResponse({"detail": line}, status_code=status)


def _step(request: Request, entry: tokens.Entry, versions: list[store.Version]) -> Response:
    """``GET /_review/api/version?build=<id>&page=&state=``: a 303 to another version of this build's
    design, on that build's own host, with the way in this browser may take there (``review``'s
    module text): a member's fresh ticket, or a visitor's share link of that build while it is on.
    A build outside the chain, or one this visitor cannot open, is a 404."""

    query = (request.scope.get("query_string") or b"").decode("latin-1")
    found = review.version_target(versions, request.query_params.get("build"), query)
    secret = settings.secret()
    if found is None or secret is None:
        return _api_refusal(404, "This design has no such version.")
    version, frame = found
    origin = settings.page_origin(version.name)
    if origin is None:
        return _api_refusal(404, "This design has no such version.")
    if entry.kind == "member" and entry.user_id:
        ticket = tokens.mint_ticket(secret, version.id, entry.user_id)
        target = f"{origin}{pages.OPEN}?t={quote(ticket, safe='')}&next={quote(frame, safe='/')}&exact=1"
    elif version.share_token is not None:
        target = f"{origin}{pages.SHARE}{quote(version.share_token, safe='')}?next={quote(frame, safe='/')}&exact=1"
    else:
        return _api_refusal(404, "This version of the design is not shared.")
    # The ticket or the share link rides only this redirect to another host: ``Referrer-Policy:
    # same-origin`` (every answer's) sends no referrer there.
    return RedirectResponse(target, status_code=303)


async def _review(request: Request, served: ServedBuild, entry: tokens.Entry, path: str) -> Response:
    """The review frame's paths on an admitted build's host: its reads, else a file of its export."""

    frame = settings.frame_dir()
    if frame is None:
        return _not_here("This server does not serve the review frame.")
    if path == review.BUILD or path == review.VERSION:
        build = served.build
        try:
            versions = await store.versions(build.project_id, build.id)
        except DesignStoreError:
            logger.warning("design: the builds store is unavailable", exc_info=True)
            return _api_refusal(503, "The design builds store is unavailable.")
        if path == review.VERSION:
            return _step(request, entry, versions)
        versions_payload = review.versions_read(versions, build.id, member=entry.kind == "member")
        return JSONResponse(
            review.build_read(
                build.manifest,
                title=build.title or share_list.build_title(build.source_commit, build.id),
                title_fallback=not bool(build.title),
                versions=versions_payload,
                changes=_effective_changes(build, versions_payload["open"]),
            )
        )
    if path.startswith(review.API):
        return JSONResponse({"detail": "Not found."}, status_code=404)
    return _file(frame, "/" + path[len(review.PREFIX):])


def _not_here(line: str = "No design build is served at this address.") -> PlainTextResponse:
    return _text(404, line)


def _legacy_target(scope: Scope, served: ServedBuild, path: str | None) -> str | None:
    """Where an old host's request goes: the friendly address with the raw path and query kept,
    or, for an old ``/_open`` ticket, the build's viewer on the app."""

    if path == pages.OPEN:
        return viewer_url(served.build.project_id, served.build.id)
    origin = settings.page_origin(served.build.name)
    if origin is None:
        return None
    raw = scope.get("raw_path")
    target = raw.decode("latin-1") if isinstance(raw, bytes) else quote(scope.get("path") or "/", safe="/%")
    if not target.startswith("/"):
        target = "/" + target
    query = scope.get("query_string") or b""
    if query:
        target += "?" + query.decode("latin-1")
    return origin + target


async def _legacy(request: Request, build_id: str, path: str | None) -> Response:
    """An old ``d-<build>`` host: a 301 to the build's friendly address, never a byte of the build."""

    try:
        served = await store.served(build_id)
    except DesignStoreError:
        logger.warning("design: the builds store is unavailable", exc_info=True)
        return _text(503, "The design builds store is unavailable.")
    if served is None:
        return _not_here("This design build does not exist, or was deleted.")
    if served.build.published_at >= settings.legacy_cutover():
        # Published since builds moved to the user-pages domain: it never had this address, so
        # the old domain sends no one to it (a 404 with no ``Location``).
        return _not_here()
    target = _legacy_target(request.scope, served, path)
    if target is None:
        return _not_here()
    return RedirectResponse(target, status_code=301)


async def _framed(request: Request, sid: str, path: str | None) -> Response:
    """A frame session's host: the build's files for its member while the session lasts, with no cookie."""

    try:
        frame = await store.frame_session(sid)
    except DesignStoreError:
        logger.warning("design: the builds store is unavailable", exc_info=True)
        return _text(503, "The design builds store is unavailable.")
    if frame is None:
        return _not_here(f"{ENDED} {RELOAD}")
    served = frame.served
    folder = store.build_folder(served.build.id)
    if folder is None:
        return _not_here("This design build does not exist, or was deleted.")
    if path == pages.OPEN or (path is not None and path.startswith((pages.SHARE, pages.REVIEW))):
        return _not_here("Not found in this build.")
    if frame.ended():
        return _framed_refused(request, served)
    try:
        member = await store.is_member(served.tenant_id, frame.user_id)
    except DesignStoreError:
        return _text(503, "The design builds store is unavailable.")
    if not member:
        return _framed_refused(request, served)
    if path == pages.LIST:
        return _page_list(served)
    return _file(folder, path)


async def _named(request: Request, name: str, path: str | None) -> Response:
    """A build's friendly name: its ticket, its share link, and its first-party cookie."""

    if settings.frame_dir() is not None:
        # The frame is served here, and frames this build's pages from this host: every answer of it says 'self',
        # from the first, so a frame left open on a build that is then deleted, or during a store outage, shows the
        # host's line rather than the browser's refusal. Nothing is widened: such an answer holds no build.
        request.scope[_FRAMES_ITSELF] = True
    try:
        served = await store.served_by_name(name)
    except DesignStoreError:
        logger.warning("design: the builds store is unavailable", exc_info=True)
        return _text(503, "The design builds store is unavailable.")
    folder = store.build_folder(served.build.id) if served is not None else None
    if served is None or folder is None:
        return _not_here("This design build does not exist, or was deleted.")
    build_id = served.build.id
    secret = settings.secret()
    if secret is None:
        return _refused(served)

    if path == pages.OPEN:
        ticket = tokens.open_ticket(secret, request.query_params.get("t"))
        if ticket is None or ticket.build_id != build_id or not _LEDGER.spend(ticket):
            return _refused(served, "This link has expired or was already used.", "Open the build again in sikstack")
        try:
            member = await store.is_member(served.tenant_id, UUID(ticket.user_id))
        except (ValueError, DesignStoreError):
            member = False
        if not member:
            return _refused(served)
        version_n: int | None = None
        if request.query_params.get("exact") != "1":
            try:
                versions = await store.versions(served.build.project_id, build_id)
            except DesignStoreError:
                logger.warning("design: the builds store is unavailable", exc_info=True)
                return _text(503, "The design builds store is unavailable.")
            version_n = next((v.n for v in versions if v.id == build_id), None)
            if versions and versions[-1].id != build_id:
                latest = versions[-1]
                latest_origin = settings.page_origin(latest.name)
                if latest_origin is not None:
                    try:
                        forwarded = await _forward_next(latest, request.query_params.get("next"))
                    except DesignStoreError:
                        logger.warning("design: the builds store is unavailable", exc_info=True)
                        return _text(503, "The design builds store is unavailable.")
                    fresh = tokens.mint_ticket(secret, latest.id, ticket.user_id)
                    next_query = f"&next={quote(forwarded, safe='/')}" if forwarded else ""
                    return RedirectResponse(
                        f"{latest_origin}{pages.OPEN}?t={quote(fresh, safe='')}{next_query}",
                        status_code=303,
                    )
        target = _land(served, request.query_params.get("next"), "/", version_n=version_n)
        return _enter(target, tokens.member_cookie(secret, build_id, ticket.user_id))

    if path is not None and path.startswith(pages.SHARE):
        token = path[len(pages.SHARE):]
        build = served.build
        if not (
            build.share_on
            and not build.private
            and build.share_token
            and hmac.compare_digest(token.encode("utf-8"), build.share_token.encode("utf-8"))
        ):
            return _refused(served, "This share link is off.", "Members open it in sikstack")
        version_n = None
        if request.query_params.get("exact") != "1":
            try:
                versions = await store.versions(build.project_id, build_id)
            except DesignStoreError:
                logger.warning("design: the builds store is unavailable", exc_info=True)
                return _text(503, "The design builds store is unavailable.")
            idx = next((i for i, v in enumerate(versions) if v.id == build_id), None)
            if idx is not None:
                version_n = versions[idx].n
                newer_shared = [v for v in versions[idx + 1:] if v.share_token is not None]
                if newer_shared:
                    newest = newer_shared[-1]
                    newest_origin = settings.page_origin(newest.name)
                    if newest_origin is not None and newest.share_token is not None:
                        try:
                            forwarded = await _forward_next(newest, request.query_params.get("next"))
                        except DesignStoreError:
                            logger.warning("design: the builds store is unavailable", exc_info=True)
                            return _text(503, "The design builds store is unavailable.")
                        query = f"?next={quote(forwarded, safe='/')}" if forwarded else ""
                        return RedirectResponse(
                            f"{newest_origin}{pages.SHARE}{quote(newest.share_token, safe='')}{query}",
                            status_code=303,
                        )
        target = _land(served, request.query_params.get("next"), share_list.PATH, version_n=version_n)
        return _enter(target, tokens.share_cookie(secret, build_id, build.share_token))

    for value in _cookie_values(request):
        entry = tokens.open_cookie(secret, value)
        if entry is None:
            continue
        try:
            if await _admits(entry, served):
                return await _admitted(request, served, folder, entry, path)
        except DesignStoreError:
            return _text(503, "The design builds store is unavailable.")
    return _refused(served)


async def _admitted(request: Request, served: ServedBuild, folder: Path, entry: tokens.Entry, path: str | None) -> Response:
    """An admitted request on a build's friendly name: the frame, the page list, a frame page's top-level
    visit moved into the frame, or a file of the build."""

    framing = settings.frame_dir() is not None
    if path is not None and path.startswith(pages.REVIEW):
        return await _review(request, served, entry, path)
    if path == pages.LIST:
        return _page_list(served, frame=framing)
    if framing and request.method == "GET" and request.headers.get("sec-fetch-dest") == "document":
        query = request.scope.get("query_string") or b""
        target = review.framed(served.build.manifest, path, query.decode("latin-1"))
        if target is not None:
            return RedirectResponse(target, status_code=303)
    return _file(folder, path)


async def serve(request: Request) -> Response:
    path = _path(request.scope)
    if path == pages.HEALTHZ:
        return _text(200, "ok")
    if request.method not in ("GET", "HEAD"):
        return _text(405, "A design build answers GET and HEAD only.")
    host = request.headers.get("host", "").lower()
    matcher = settings.pages_matcher()
    match = matcher.fullmatch(host) if matcher else None
    if match is not None:
        label = match.group(1)
        if sessions.is_label(label):
            return await _framed(request, label[len(sessions.PREFIX):], path)
        if names.is_name(label):
            return await _named(request, label, path)
        return _not_here()
    legacy = settings.legacy_matcher()
    old = legacy.fullmatch(host) if legacy else None
    if old is not None:
        return await _legacy(request, old.group(1), path)
    return _not_here()


#: Set on a request's scope by ``_named`` when it answers a build's friendly name while the frame is served:
#: that answer's ``frame-ancestors`` adds ``'self'``.
_FRAMES_ITSELF = "sikstack.design.frames_itself"


class _EveryResponse:
    """Sets the design origin's headers on every response, refusals and errors included."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                ancestors = settings.app_origin()
                if scope.get(_FRAMES_ITSELF):
                    ancestors = f"'self' {ancestors}"
                headers["Content-Security-Policy"] = f"frame-ancestors {ancestors}"
                headers["Cross-Origin-Resource-Policy"] = "same-origin"
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "same-origin"
                headers["Cache-Control"] = "no-store, no-transform"
                headers["X-Robots-Tag"] = "noindex"
            await send(message)

        await self.app(scope, receive, send_with_headers)


@asynccontextmanager
async def _lifespan(_app: Starlette) -> AsyncIterator[None]:
    yield
    await dispose_engine()


_routes = [
    Route(
        "/{path:path}",
        serve,
        methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    )
]
app = _EveryResponse(Starlette(routes=_routes, lifespan=_lifespan))
