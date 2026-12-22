"""sikstack installs: registration, link and Library sign-in from the machine, the connect page's calls, install Feedback.

The sikstack plugin works with no account. ``/sikstack:link`` claims the machine (an
*install*) for an account and links the repo through a short code the person confirms
on the web, in the shape of a device authorization (RFC 8628's flow, not its wire
format); the start registers an install it has not seen, so ``/sikstack:setup`` is no
longer its prerequisite. ``sikstack library login`` signs the same machine in to the
Library through the same code and page (the ``library`` kind): its approval picks an
org, never a project, and its key is an org-level ``full`` key, the key the Library
routes take (a link's ``workspace`` key reaches none of them). Every org the account is
a member of is offered, approved into and minted for: the key records its maker
(``made_by``, the code's approver, as every key the poll mints does), it lives only
while that maker is a member of the org (``server.api_auth``), and every owner-only act
through it (making an item Public, the Listen runner API, deleting feedback) needs its
maker to own the org (``server.sharing.org_key_acts_as_owner``), so a member's Library
key reaches what the member's session reaches. The member revokes it on the org Keys
page (``DELETE /app/credentials/{id}`` takes a key its caller made). Routes:

- ``POST /api/installs {install_id, email?, plugin_version}`` (no auth): setup's
  pre-user row. Idempotent per install id: a second call updates the version, the
  last-seen time and the email when one is sent (an absent or null email never clears
  a stored one); nothing else is stored. ``200 {"status": "registered"}``.
- ``POST /api/installs/sign-in {install_id, repo, plugin_version, kind?, project_id?,
  release?}`` (no auth): start. An install id never seen is registered here, with no
  email, in the transaction that makes the code. ``kind`` is the command, ``link``
  (the default), ``design`` or ``library``; ``project_id`` is the project the command's
  address named, stored as the code's target unchecked (the start never tells whether a
  project exists; the connect page reads an unknown or foreign one as ``no-access``). A
  ``library`` code has no project: its ``project_id`` is checked for shape, never
  stored. For a ``library`` code ``repo`` names the machine (its key is named after it).
  Answers ``{code, url, poll_token, expires_in, interval}``: the code is 8 characters
  in two groups of four (``KQ4M-7TZP``) from an alphabet without look-alikes, the url
  is the web's ``/connect?code=…`` (``KB_PUBLIC_BASE_URL``), the poll token is the
  plugin's to keep (only its sha256 is stored), the code lives ``CODE_TTL`` (15
  minutes) and the plugin polls every ``POLL_INTERVAL_S`` seconds. ``release: true``
  (``/sikstack:link release``) also frees the install, in the transaction that makes
  the code: its claim (``claimed_by``, ``claimed_at``) is cleared and its other
  pending codes end (they read ``expired``), so the next Connect claims it for the
  account that approves; projects, keys and decided codes stay. The answer then
  carries ``released`` (whether a claim was cleared) and never names the previous
  account: the install id is the only credential, the trust a start already gives it.
  ``release`` absent or ``false`` is a plain start; any other value is a 400.
- ``POST /api/installs/sign-in/poll {poll_token}`` (the token is the auth):
  ``{"status": "pending" | "denied" | "expired" | "approved"}``. A poll sooner than
  the interval after the last one is a 429 (``slow_down``). The first poll after an
  approval mints the project's ``workspace`` key, named ``sikstack link (<repo>)`` or
  ``sikstack design-link (<repo>)`` by the code's kind, its maker the approver, and
  carries it, with
  ``org_id``, ``project_id``, ``project_name`` and ``web_url``; every later poll
  answers ``approved`` without it. The key is minted when the machine collects it, so
  its plaintext never rests on the server. A ``library`` code's first approved poll
  mints an org-level (``project_id NULL``) ``full`` key named ``sikstack library
  (<repo>)``, its maker the approver, and answers ``{status, key, org_id, org_name,
  email, web_url}`` (the approver's email; ``web_url`` is the web's ``/library``); later
  polls answer the same without ``key``. A code whose approver is no longer ``approved``
  (suspended, ``server.suspend``) answers ``expired`` and mints nothing, of either kind,
  and so does one whose approver is no longer a member of the code's org (removed, or
  left, after approving). Minting a library key revokes the same install's earlier
  library key of the same org (one live library key per machine and org: a machine
  signed in to a second org keeps the first org's key). No column ties a key to an
  install, so such a key is found by its name, its org and its ``created_at``, which
  equals the earlier code's ``delivered_at`` (both are set from one clock reading in one
  transaction); link, design-link and Keys-page keys are never revoked here. A library
  poll whose org is gone answers ``expired`` and mints nothing.
- ``GET /app/connect/{code}`` (a session, or none): what the connect page draws. Every
  answer carries ``state``, ``code`` and ``kind``. ``state`` is ``out`` (signed out,
  the code pending: the install's facts, never the code's target), ``ready`` (signed
  in, the code pending: the facts, the account and either the code's ``target`` or,
  with none, the account's orgs, each with its projects, whether each has synced, and
  the name of the new project a Connect there makes), ``no-access`` (signed in, the
  code pending, its target unknown or outside the account's orgs), ``already`` (this
  account approved this code), ``other`` (the install belongs to another account, or
  another approved the code), ``declined`` (this account declined this code) or
  ``expired`` (unknown, expired, or used, and every signed-out read of a used code).
  Signed out it is rate-limited per client address, since it shows the setup email.
  A ``library`` code's ``ready`` lists every org the account is a member of, each as
  ``{id, name}`` (no projects, no new name), with ``target`` null; it is ``no-access``
  when the account is in none, and its ``already`` carries ``org: {id, name}``, not
  ``project``.
- ``POST /app/connect/{code}/approve {org_id?, project_id? | new_name?}`` (a session):
  claim. The install becomes this account's (its row records the claimer and the time;
  an install another account claimed is a 403, the page's ``other``, and only that) and
  the code is approved into a project: the code's target; else the project picked
  (``project_id``, joined as it is, workspace and all: a second checkout rejoins); else
  a new one named ``new_name`` (a name the org has is a 409 ``reason: name``, never
  joined); else a new one named after the repo's folder, made unique in the org
  (``app``, then ``app-2``), in the picked org or the account's only one. An org,
  project or target that is not this account's is a 404 (the page's ``no-access``). An
  expired or unknown code is a 410 and changes nothing. A ``library`` code takes
  ``org_id`` alone (none when the account is in exactly one org), refuses
  ``project_id`` and ``new_name`` with a 400, claims the install as a link does, makes
  no project and answers ``{state: "connected", org_id, org: {id, name}}``; an org the
  account is not a member of is a 404.
- ``POST /app/connect/{code}/decline`` (a session): the code is denied; nothing else
  changes.
- ``POST /api/installs/feedback {install_id, message, plugin_version}`` (the install
  id is the key): ``/sikstack:feedback``'s report, from an install that need not be
  signed in. It lands in the project ``KB_INSTALL_FEEDBACK_PROJECT_ID`` names (the
  route is dormant, 404, without it), tagged ``sikstack`` and ``install:<id>``; a
  claimed install's report carries its account. Limited per client address (the
  Feedback capture limit) and per install (``KB_INSTALL_FEEDBACK_RATE_LIMIT``, 30
  per install window).

An install is claimed only by a signed-in account's approval of one of its codes:
the setup email is shown on the connect page and stored, and never matched to an
account. Every route answers 404 without ``DATABASE_URL``, as Feedback does. Bodies
are read under ``MAX_BODY_BYTES`` (the report: the Feedback cap) and parsed by hand.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from server import config, project_names
from server.accounts.auth import AuthContext, optional_user, require_user
from server.accounts.security import generate_opaque_token, sha256_hex
from server.accounts.service import get_accounts_service
from server.accounts.types import CREDENTIAL_SCOPE_WORKSPACE, USER_APPROVED
from server.api_auth import get_tenant_one_id
from server.auth_api import _client_ip
from server.feedback.notify import notify_feedback_captured
from server.feedback.service import FeedbackPersistenceError, get_feedback_service
from server.feedback.types import CreateFeedbackEvent
from server.persistence.engine import get_session_maker
from server.persistence.models import (
    InstallModel,
    InstallSignInModel,
    ProjectCredentialModel,
    ProjectModel,
    TenantMemberModel,
    TenantModel,
    UserModel,
    WorkspaceModel,
    utc_now,
)

logger = logging.getLogger(__name__)

router = APIRouter()

#: 29 characters, none that reads as another: no 0/O, 1/I/L or U/V.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTWXYZ23456789"
CODE_LENGTH = 8
CODE_TTL = timedelta(minutes=15)
POLL_INTERVAL_S = 5
#: A poll this much sooner than the interval still counts as on time (clock and network jitter).
POLL_SLACK_S = 1.0
MAX_BODY_BYTES = 4096
MAX_REPORT_CHARS = 4000

STATE_PENDING = "pending"
STATE_APPROVED = "approved"
STATE_DENIED = "denied"

#: A code's command: ``/sikstack:link``, ``sikstack design-link`` or ``sikstack library login`` (app-side
#: values, no CHECK).
KIND_LINK = "link"
KIND_DESIGN = "design"
KIND_LIBRARY = "library"
KINDS = (KIND_LINK, KIND_DESIGN, KIND_LIBRARY)
#: The minted key's name per kind: a workspace key for link and design-link, an org-level full key for library.
_KEY_NAMES = {KIND_LINK: "sikstack link", KIND_DESIGN: "sikstack design-link", KIND_LIBRARY: "sikstack library"}

_INSTALL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+_-]{0,49}")
_NOT_REGISTERED = "this install is not registered: run /sikstack:link"


# --- small helpers ------------------------------------------------------------


def _require_accounts_plane() -> None:
    if config.database_url() is None:
        raise HTTPException(status_code=404, detail="Not Found")


def _bad(message: str) -> HTTPException:
    return HTTPException(status_code=400, detail=message)


# key -> (window_start_monotonic, count). One uvicorn worker (server/main.py), so an
# in-process counter is coherent, like the /auth/* and Feedback limiters.
_rate_windows: dict[str, tuple[float, int]] = {}
_RATE_MAX_KEYS = 20_000


def _take(bucket: str, limit: int, window_s: int) -> None:
    """Count one request in ``bucket``; 429 past ``limit`` in the fixed window."""

    if limit <= 0:
        return
    now = time.monotonic()
    if len(_rate_windows) >= _RATE_MAX_KEYS:
        for key in [k for k, (start, _) in _rate_windows.items() if now - start >= window_s]:
            del _rate_windows[key]
        if len(_rate_windows) >= _RATE_MAX_KEYS:
            for key in sorted(_rate_windows, key=lambda k: _rate_windows[k][0])[: _RATE_MAX_KEYS // 2]:
                del _rate_windows[key]
    start, count = _rate_windows.get(bucket, (now, 0))
    if now - start >= window_s:
        start, count = now, 0
    count += 1
    _rate_windows[bucket] = (start, count)
    if count > limit:
        raise HTTPException(
            status_code=429,
            detail="too many requests — please retry later",
            headers={"Retry-After": str(max(1, int(window_s - (now - start))))},
        )


def _take_address(request: Request, route: str) -> None:
    _take(f"{route}:ip:{_client_ip(request)}", config.install_rate_limit(), config.install_rate_window_s())


async def _json_body(request: Request, max_bytes: int = MAX_BODY_BYTES) -> dict[str, Any]:
    """The JSON object sent, read under ``max_bytes`` (413 past it, 400 when malformed)."""

    too_large = HTTPException(status_code=413, detail=f"request body must not exceed {max_bytes} bytes")
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            if int(declared) > max_bytes:
                raise too_large
        except ValueError:
            raise _bad("invalid Content-Length") from None
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise too_large
        chunks.append(chunk)
    try:
        body = json.loads(b"".join(chunks) or b"null")
    except ValueError:
        raise _bad("request body must be valid JSON") from None
    if not isinstance(body, dict):
        raise _bad("request body must be a JSON object")
    return body


def _text(body: dict[str, Any], name: str, pattern: re.Pattern[str] | None = None, max_len: int = 200) -> str:
    value = body.get(name)
    if not isinstance(value, str) or not value.strip():
        raise _bad(f"{name} is required")
    value = value.strip()
    if len(value) > max_len or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise _bad(f"{name} is not valid")
    if pattern is not None and not pattern.fullmatch(value):
        raise _bad(f"{name} is not valid")
    return value


def _email(body: dict[str, Any]) -> str:
    value = _text(body, "email", max_len=320).lower()
    local, _, domain = value.partition("@")
    if not local or "." not in domain or any(ch.isspace() for ch in value) or "@" in domain:
        raise _bad("email is not valid")
    return value


def _optional_uuid(body: dict[str, Any], name: str) -> UUID | None:
    """``body[name]`` as a UUID; None when absent or null; a 400 ``<name> is not valid`` otherwise."""

    value = body.get(name)
    if value is None:
        return None
    if not isinstance(value, str):
        raise _bad(f"{name} is not valid")
    try:
        return UUID(value.strip())
    except ValueError:
        raise _bad(f"{name} is not valid") from None


def shown_code(code: str) -> str:
    """``KQ4M7TZP`` as people read it, ``KQ4M-7TZP``."""

    return f"{code[:4]}-{code[4:]}"


def normalize_code(raw: str) -> str | None:
    """The stored form of a code as typed or carried (case, hyphen and spaces ignored), or None."""

    code = re.sub(r"[\s-]+", "", raw or "").upper()
    if len(code) != CODE_LENGTH or any(ch not in CODE_ALPHABET for ch in code):
        return None
    return code


def _new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def _expired(row: InstallSignInModel, now: datetime) -> bool:
    return row.state == STATE_PENDING and row.expires_at <= now


def shown_install_id(install_id: str) -> str:
    """An install id as the connect page shows it: its first four, an ellipsis, its last four."""

    return install_id if len(install_id) <= 9 else f"{install_id[:4]}…{install_id[-4:]}"


def _web_url(path: str) -> str:
    return f"{config.public_base_url()}{path}"


async def _free_project_name(session, org: UUID, repo: str) -> str:
    """The name a Connect in ``org`` gives the repo's new project: the folder's name, or the
    first of ``<name>-2``, ``<name>-3``, ... that no project in the org has.

    Every name stays inside the shared rule (``project_names.PROJECT_NAME_MAX``): the
    folder's name is cut to make room for the suffix. In tenant #1 a tracked ``docs/``
    folder's name counts as taken (``project_names.reserved_for_tenant_one``), so the
    repo ``assets`` connects as ``assets-2`` there."""

    taken = set((await session.execute(select(ProjectModel.name).where(ProjectModel.tenant_id == org))).scalars())
    tenant_one = org == await get_tenant_one_id()

    def free(name: str) -> bool:
        return name not in taken and not (tenant_one and project_names.reserved_for_tenant_one(name))

    limit = project_names.PROJECT_NAME_MAX
    if free(repo[:limit]):
        return repo[:limit]
    n = 2
    while True:
        suffix = f"-{n}"
        name = f"{repo[: limit - len(suffix)]}{suffix}"
        if free(name):
            return name
        n += 1


# --- registration ---------------------------------------------------------------


@router.post("/api/installs")
async def register_install(request: Request) -> dict[str, str]:
    """Keep the pre-user row: exactly the install id, the email (or none) and the plugin version (plus times)."""

    _require_accounts_plane()
    _take_address(request, "installs")
    body = await _json_body(request)
    install_id = _text(body, "install_id", _INSTALL_ID, 100)
    email = None if body.get("email") is None else _email(body)
    version = _text(body, "plugin_version", _VERSION, 50)
    now = utc_now()
    statement = pg_insert(InstallModel).values(
        install_id=install_id, email=email, plugin_version=version, created_at=now, last_seen_at=now
    )
    statement = statement.on_conflict_do_update(
        index_elements=[InstallModel.install_id],
        # No email sent keeps the stored one: a register never clears a setup email.
        set_={
            "email": func.coalesce(statement.excluded.email, InstallModel.email),
            "plugin_version": version,
            "last_seen_at": now,
        },
    )
    async with get_session_maker()() as session, session.begin():
        await session.execute(statement)
    return {"status": "registered"}


# --- sign-in from the machine ---------------------------------------------------


@router.post("/api/installs/sign-in")
async def start_sign_in(request: Request) -> dict[str, object]:
    """Start a link for an install (registering one never seen): a code to confirm on the web and a token to poll with."""

    _require_accounts_plane()
    _take_address(request, "sign-in")
    body = await _json_body(request)
    install_id = _text(body, "install_id", _INSTALL_ID, 100)
    repo = _text(body, "repo", max_len=1000)
    if len(repo) > project_names.PROJECT_NAME_MAX:  # the repo's name becomes its project's
        raise _bad(project_names.PROJECT_NAME_LENGTH_ERROR)
    version = _text(body, "plugin_version", _VERSION, 50)
    release = body.get("release", False)
    if not isinstance(release, bool):
        raise _bad("release is not valid")
    kind = body.get("kind")
    if kind is None:
        kind = KIND_LINK
    elif kind not in KINDS:
        raise _bad("kind is not valid")
    # The project the command's address named, stored unchecked: the start never says whether it exists.
    # A Library sign-in names no project: its project_id is checked for shape, then dropped.
    target = _optional_uuid(body, "project_id")
    if kind == KIND_LIBRARY:
        target = None
    poll_token = generate_opaque_token()
    now = utc_now()
    released: bool | None = None
    async with get_session_maker()() as session, session.begin():
        install = (
            await session.execute(select(InstallModel).where(InstallModel.install_id == install_id))
        ).scalar_one_or_none()
        if install is None:
            # A link registers the install itself, with no email; a start racing it for the same id inserts nothing.
            await session.execute(
                pg_insert(InstallModel)
                .values(install_id=install_id, email=None, plugin_version=version, created_at=now, last_seen_at=now)
                .on_conflict_do_nothing(index_elements=[InstallModel.install_id])
            )
            install = (
                await session.execute(select(InstallModel).where(InstallModel.install_id == install_id))
            ).scalar_one()
        if release:
            # Lock in an approval's order (its code, then the install), so the two never deadlock:
            # an approval that commits first is cleared here; one that waits reads the time only once it
            # holds the code, after this commit, so it finds its code ended.
            pending = (
                await session.execute(
                    select(InstallSignInModel)
                    .where(InstallSignInModel.install_id == install.id, InstallSignInModel.state == STATE_PENDING)
                    .with_for_update()
                )
            ).scalars()
            for row in pending:
                if row.expires_at > now:
                    row.expires_at = now
            install = (
                await session.execute(
                    select(InstallModel)
                    .where(InstallModel.id == install.id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).scalar_one()
            released = install.claimed_by is not None
            install.claimed_by = None
            install.claimed_at = None
        install.last_seen_at = now
        install.plugin_version = version
        for _ in range(8):
            code = _new_code()
            taken = (
                await session.execute(select(InstallSignInModel.id).where(InstallSignInModel.code == code))
            ).first()
            if taken is None:
                break
        else:  # pragma: no cover - 30^8 codes
            raise HTTPException(status_code=503, detail="no code is free right now — please retry")
        session.add(
            InstallSignInModel(
                install_id=install.id,
                code=code,
                poll_token_hash=sha256_hex(poll_token),
                repo_name=repo,
                plugin_version=version,
                state=STATE_PENDING,
                created_at=now,
                expires_at=now + CODE_TTL,
                kind=kind,
                target_project_id=target,
            )
        )
    answer: dict[str, object] = {
        "code": shown_code(code),
        "url": _web_url(f"/connect?code={shown_code(code)}"),
        "poll_token": poll_token,
        "expires_in": int(CODE_TTL.total_seconds()),
        "interval": POLL_INTERVAL_S,
    }
    if released is not None:
        answer["released"] = released
    return answer


@router.post("/api/installs/sign-in/poll")
async def poll_sign_in(request: Request) -> JSONResponse:
    """The sign-in's state for the plugin; the first poll after an approval carries the workspace key, once."""

    _require_accounts_plane()
    body = await _json_body(request)
    token = _text(body, "poll_token", max_len=200)
    now = utc_now()
    async with get_session_maker()() as session, session.begin():
        row = (
            await session.execute(
                select(InstallSignInModel)
                .where(InstallSignInModel.poll_token_hash == sha256_hex(token))
                .with_for_update()
            )
        ).scalar_one_or_none()
        if row is None:
            return JSONResponse({"status": "expired"}, status_code=404)
        last = row.last_poll_at
        if last is not None and (now - last).total_seconds() < POLL_INTERVAL_S - POLL_SLACK_S:
            return JSONResponse(
                {"status": "slow_down", "detail": f"poll at most every {POLL_INTERVAL_S} seconds"},
                status_code=429,
                headers={"Retry-After": str(POLL_INTERVAL_S)},
            )
        row.last_poll_at = now
        if _expired(row, now):
            return JSONResponse({"status": "expired"})
        if row.state == STATE_DENIED:
            return JSONResponse({"status": "denied"})
        if row.state != STATE_APPROVED:
            return JSONResponse({"status": "pending"})
        if not await _approver_approved(session, row):
            # The account that approved it is suspended (or gone): it mints nothing, ever.
            return JSONResponse({"status": "expired"})
        if row.kind == KIND_LIBRARY:
            return JSONResponse(await _library_poll(session, row, now))
        project = await session.get(ProjectModel, row.project_id) if row.project_id else None
        if project is None:  # the project was deleted after the approval: nothing to link
            return JSONResponse({"status": "expired"})
        if not await _is_member(session, project.tenant_id, row.decided_by):
            # The approver left the org, or was removed, after approving: its key would never resolve.
            return JSONResponse({"status": "expired"})
        answer: dict[str, object] = {
            "status": "approved",
            "org_id": str(project.tenant_id),
            "project_id": str(project.id),
            "project_name": project.name,
            "web_url": _web_url(f"/projects/{project.id}/workspace"),
        }
        if row.delivered_at is None:
            row.delivered_at = now
            key = f"vk_{generate_opaque_token()}"
            session.add(
                ProjectCredentialModel(
                    tenant_id=project.tenant_id,
                    project_id=project.id,
                    name=f"{_KEY_NAMES.get(row.kind, _KEY_NAMES[KIND_LINK])} ({row.repo_name})"[:200],
                    token_prefix=key[:12],
                    token_hash=sha256_hex(key),
                    scope=CREDENTIAL_SCOPE_WORKSPACE,
                    created_at=now,
                    made_by=row.decided_by,
                )
            )
            answer["key"] = key
    return JSONResponse(answer)


async def _approver_approved(session, row: InstallSignInModel) -> bool:
    """Whether the account that approved the code may still be handed a key: it exists and is ``approved``.

    A suspended approver's code (``server.suspend``) answers ``expired`` and mints nothing, whether or not
    the suspension's takedown has reached the code yet. Read after the poll's row lock, so a suspension that
    committed first is seen."""

    if row.decided_by is None:
        return False
    status = (
        await session.execute(select(UserModel.status).where(UserModel.id == row.decided_by))
    ).scalar_one_or_none()
    return status == USER_APPROVED


def _library_key_name(repo: str) -> str:
    return f"{_KEY_NAMES[KIND_LIBRARY]} ({repo})"[:200]


async def _is_member(session, org: UUID, user: UUID | None) -> bool:
    """Whether ``user`` is a member of ``org`` (either role): whom a key made in ``org`` may name as its maker and
    still resolve (``server.api_auth``). The membership row is held ``FOR SHARE`` until the poll commits, so a
    removal or a leave racing the mint waits, then revokes the new key with the account's others."""

    if user is None:
        return False
    found = (
        await session.execute(
            select(TenantMemberModel.id)
            .where(TenantMemberModel.tenant_id == org, TenantMemberModel.user_id == user)
            .with_for_update(read=True)
        )
    ).first()
    return found is not None


async def _member_orgs(session, user: UUID) -> list[TenantModel]:
    """The orgs ``user`` is a member of, in the order the account joined them (``list_tenants_for_user``'s)."""

    return list(
        (
            await session.execute(
                select(TenantModel)
                .join(TenantMemberModel, TenantMemberModel.tenant_id == TenantModel.id)
                .where(TenantMemberModel.user_id == user)
                .order_by(TenantMemberModel.created_at, TenantModel.created_at, TenantModel.id)
            )
        ).scalars()
    )


async def _library_poll(session, row: InstallSignInModel, now: datetime) -> dict[str, object]:
    """An approved library code's poll: the org, the approver's email and, the first time, a new org-level full key,
    its maker the approver.

    The org must still exist and the approver still be a member of it, or the answer is ``expired`` and nothing is
    minted. Minting revokes the install's earlier library key of the same org (each one's ``created_at`` is its
    code's ``delivered_at``); a key of another org stays, so one machine holds one live key per org.
    """

    org = await session.get(TenantModel, row.tenant_id) if row.tenant_id else None
    user = await session.get(UserModel, row.decided_by) if row.decided_by else None
    if org is None or user is None or not await _is_member(session, org.id, user.id):
        return {"status": "expired"}
    answer: dict[str, object] = {
        "status": "approved",
        "org_id": str(org.id),
        "org_name": org.name,
        "email": user.email,
        "web_url": _web_url("/library"),
    }
    if row.delivered_at is not None:
        return answer
    # The install, held until this commits: two library codes of one machine and org collected at once mint in turn,
    # so the second revokes the first.
    await session.execute(select(InstallModel.id).where(InstallModel.id == row.install_id).with_for_update())
    earlier = (
        await session.execute(
            select(InstallSignInModel.tenant_id, InstallSignInModel.repo_name, InstallSignInModel.delivered_at).where(
                InstallSignInModel.install_id == row.install_id,
                InstallSignInModel.kind == KIND_LIBRARY,
                InstallSignInModel.delivered_at.is_not(None),
                InstallSignInModel.tenant_id == org.id,
                InstallSignInModel.id != row.id,
            )
        )
    ).all()
    for tenant_id, repo_name, delivered_at in earlier:
        await session.execute(
            update(ProjectCredentialModel)
            .where(
                ProjectCredentialModel.tenant_id == tenant_id,
                ProjectCredentialModel.project_id.is_(None),
                ProjectCredentialModel.scope == "full",
                ProjectCredentialModel.name == _library_key_name(repo_name),
                ProjectCredentialModel.created_at == delivered_at,
                ProjectCredentialModel.revoked_at.is_(None),
            )
            .values(revoked_at=now)
            .execution_options(synchronize_session=False)
        )
    row.delivered_at = now
    key = f"vk_{generate_opaque_token()}"
    session.add(
        ProjectCredentialModel(
            tenant_id=org.id,
            project_id=None,
            name=_library_key_name(row.repo_name),
            token_prefix=key[:12],
            token_hash=sha256_hex(key),
            scope="full",
            created_at=now,
            made_by=user.id,
        )
    )
    answer["key"] = key
    return answer


# --- the connect page (through the web's BFF) ----------------------------------


async def _sign_in_by_code(session, code: str | None, *, lock: bool = False):
    if code is None:
        return None, None
    query = select(InstallSignInModel).where(InstallSignInModel.code == code)
    if lock:
        query = query.with_for_update()
    row = (await session.execute(query)).scalar_one_or_none()
    if row is None:
        return None, None
    query = select(InstallModel).where(InstallModel.id == row.install_id)
    if lock:
        query = query.with_for_update()
    install = (await session.execute(query)).scalar_one()
    return row, install


def _install_facts(install: InstallModel, row: InstallSignInModel) -> dict[str, object]:
    return {
        "id": shown_install_id(install.install_id),
        "version": install.plugin_version,
        "set_up": install.created_at.isoformat(),
        "email": install.email,
        "repo": row.repo_name,
    }


def _kind(row: InstallSignInModel | None) -> str:
    """The code's command as the page reads it; ``link`` for an unknown code."""

    return row.kind if row is not None and row.kind in KINDS else KIND_LINK


async def _org_choices(session, tenants, repo: str) -> list[dict[str, object]]:
    """Each of the account's orgs with its projects by name (each saying whether its workspace has synced: a
    ``workspaces`` row with ``head > 0``) and the free name a new project there takes."""

    ids = [t.id for t in tenants]
    if not ids:
        return []
    projects = (
        await session.execute(
            select(ProjectModel).where(ProjectModel.tenant_id.in_(ids)).order_by(ProjectModel.name, ProjectModel.id)
        )
    ).scalars().all()
    synced: set[UUID] = set()
    if projects:
        synced = set(
            (
                await session.execute(
                    select(WorkspaceModel.project_id).where(
                        WorkspaceModel.project_id.in_([p.id for p in projects]), WorkspaceModel.head > 0
                    )
                )
            ).scalars()
        )
    by_org: dict[UUID, list[dict[str, object]]] = {}
    for project in projects:
        by_org.setdefault(project.tenant_id, []).append(
            {"id": str(project.id), "name": project.name, "synced": project.id in synced}
        )
    return [
        {
            "id": str(t.id),
            "name": t.name,
            "new_name": await _free_project_name(session, t.id, repo),
            "projects": by_org.get(t.id, []),
        }
        for t in tenants
    ]


@router.get("/app/connect/{code}")
async def read_connect(code: str, request: Request, ctx: AuthContext | None = Depends(optional_user)) -> dict[str, object]:
    """What the connect page shows for ``code`` and this session (see the module docstring)."""

    _require_accounts_plane()
    if ctx is None:
        _take_address(request, "connect-read")
    else:
        _take(f"connect-read:user:{ctx.user.id}", config.install_rate_limit(), config.install_rate_window_s())
    stored = normalize_code(code)
    now = utc_now()
    async with get_session_maker()() as session:
        row, install = await _sign_in_by_code(session, stored)
    shown = shown_code(stored) if stored else code[:20]
    head: dict[str, object] = {"code": shown, "kind": _kind(row)}
    gone: dict[str, object] = {"state": "expired", **head}
    if row is None or _expired(row, now):
        return gone
    if ctx is None:
        if row.state != STATE_PENDING:
            return gone
        # Never the code's target: a signed-out reader is not told which project the address named.
        return {"state": "out", **head, "install": _install_facts(install, row)}
    me = ctx.user.id
    if install.claimed_by is not None and install.claimed_by != me:
        return {"state": "other", **head}
    if row.state == STATE_APPROVED:
        if row.decided_by != me:
            return {"state": "other", **head}
        if row.kind == KIND_LIBRARY:
            async with get_session_maker()() as session:
                org = await session.get(TenantModel, row.tenant_id) if row.tenant_id else None
            if org is None:
                return gone
            return {"state": "already", **head, "org": {"id": str(org.id), "name": org.name}}
        async with get_session_maker()() as session:
            made = await session.get(ProjectModel, row.project_id) if row.project_id else None
        project = {"id": str(made.id), "name": made.name} if made else {"id": None, "name": row.repo_name}
        return {"state": "already", **head, "project": project}
    if row.state == STATE_DENIED:
        return {"state": "declined", **head} if row.decided_by == me else gone
    if row.kind == KIND_LIBRARY:
        # Orgs only, every one this account is in: the key lives while its maker is a member, and makes an item
        # Public only while its maker owns the org.
        async with get_session_maker()() as session:
            orgs = await _member_orgs(session, me)
        if not orgs:
            return {"state": "no-access", **head, "account": {"email": ctx.user.email}}
        return {
            "state": "ready",
            **head,
            "install": _install_facts(install, row),
            "account": {"email": ctx.user.email, "orgs": [{"id": str(t.id), "name": t.name} for t in orgs]},
            "target": None,
        }
    tenants = await get_accounts_service().list_tenants_for_user(me)
    target: dict[str, object] | None = None
    orgs: list[dict[str, object]] = []
    async with get_session_maker()() as session:
        if row.target_project_id is not None:
            by_id = {t.id: t for t in tenants}
            project = await session.get(ProjectModel, row.target_project_id)
            if project is None or project.tenant_id not in by_id:
                return {"state": "no-access", **head, "account": {"email": ctx.user.email}}
            target = {"id": str(project.id), "name": project.name, "org": by_id[project.tenant_id].name}
        else:
            orgs = await _org_choices(session, tenants, row.repo_name)
    return {
        "state": "ready",
        **head,
        "install": _install_facts(install, row),
        "account": {"email": ctx.user.email, "orgs": orgs},
        "target": target,
    }


async def _session_body(request: Request) -> dict[str, Any]:
    if not request.headers.get("content-length") and request.headers.get("transfer-encoding") is None:
        return {}
    return await _json_body(request)


class _NameTaken(Exception):
    """A named new project's name is one the org has: the approval rolls back and answers 409."""


async def _project_to_join(session, project_id: UUID) -> ProjectModel | None:
    """The project, held ``FOR KEY SHARE`` until the approval commits, so it is not deleted under the code
    that names it (a delete waits, then its ``SET NULL`` reaches the approved code)."""

    return (
        await session.execute(
            select(ProjectModel).where(ProjectModel.id == project_id).with_for_update(read=True, key_share=True)
        )
    ).scalar_one_or_none()


@router.post("/app/connect/{code}/approve", response_model=None)
async def approve_connect(
    code: str, request: Request, ctx: AuthContext = Depends(require_user)
) -> dict[str, object] | JSONResponse:
    """Claim the install for this account and approve the code into its target, the project picked, a new one
    by the name given, or a new one by the free name (see the module docstring)."""

    _require_accounts_plane()
    body = await _session_body(request)
    picks = {name for name in ("org_id", "project_id", "new_name") if body.get(name) is not None}
    if {"project_id", "new_name"} <= picks:
        raise _bad("send project_id or new_name, not both")
    wanted = _optional_uuid(body, "org_id")
    picked = _optional_uuid(body, "project_id")
    new_name: str | None = None
    if "new_name" in picks:
        raw = body["new_name"]
        if not isinstance(raw, str):
            raise _bad("new_name is not valid")
        try:
            project_names.check_project_name(raw)
        except ValueError as exc:
            raise _bad(str(exc)) from None
        new_name = raw.strip()
    tenants = await get_accounts_service().list_tenants_for_user(ctx.user.id)
    mine = {t.id for t in tenants}
    org = wanted if wanted is not None else (tenants[0].id if len(tenants) == 1 else None)
    if (
        new_name is not None
        and org is not None
        and project_names.reserved_for_tenant_one(new_name)
        and org == await get_tenant_one_id()
    ):
        raise _bad(project_names.PROJECT_NAME_RESERVED_ERROR)
    stored = normalize_code(code)
    try:
        async with get_session_maker()() as session, session.begin():
            row, install = await _sign_in_by_code(session, stored, lock=True)
            if row is not None and row.kind == KIND_LIBRARY:
                return await _approve_library(session, row, install, ctx, picks, wanted)
            target = row.target_project_id if row is not None else None
            if target is not None and picks:
                raise _bad("this code names its project: send no org_id, project_id or new_name")
            if target is None and org is None:
                raise _bad("pick the org to connect this install to (org_id)")
            # The time is read once the code and the install are held: a release this waited on ended the code at
            # its own earlier reading, so the code reads as ended here.
            now = utc_now()
            if row is None or row.state != STATE_PENDING or _expired(row, now):
                raise HTTPException(status_code=410, detail="this code no longer works")
            if install.claimed_by is not None and install.claimed_by != ctx.user.id:
                raise HTTPException(status_code=403, detail="this install is connected to another account")
            # Anything not this account's is a 404 (the page's no-access); 403 is only another account's install.
            if target is not None:
                project = await _project_to_join(session, target)
                if project is None or project.tenant_id not in mine:
                    raise HTTPException(status_code=404, detail="this code's project is not one of yours")
                org = project.tenant_id
            elif org not in mine:
                raise HTTPException(status_code=404, detail="that org is not one of yours")
            elif picked is not None:
                project = await _project_to_join(session, picked)
                if project is None or project.tenant_id != org:
                    raise HTTPException(status_code=404, detail="that org has no such project")
            elif new_name is not None:
                # Exactly this name or nothing: a name says nothing about which repo it is, so it is never joined.
                project_id = (
                    await session.execute(
                        pg_insert(ProjectModel)
                        .values(tenant_id=org, name=new_name, created_at=now)
                        .on_conflict_do_nothing(index_elements=[ProjectModel.tenant_id, ProjectModel.name])
                        .returning(ProjectModel.id)
                    )
                ).scalar_one_or_none()
                if project_id is None:
                    raise _NameTaken()
                project = await session.get(ProjectModel, project_id)
            else:
                # A new project by the free name: a name another approval took meanwhile is skipped, never joined.
                project_id = None
                for _ in range(8):
                    name = await _free_project_name(session, org, row.repo_name)
                    project_id = (
                        await session.execute(
                            pg_insert(ProjectModel)
                            .values(tenant_id=org, name=name, created_at=now)
                            .on_conflict_do_nothing(index_elements=[ProjectModel.tenant_id, ProjectModel.name])
                            .returning(ProjectModel.id)
                        )
                    ).scalar_one_or_none()
                    if project_id is not None:
                        break
                else:  # pragma: no cover - eight approvals racing for one name
                    raise HTTPException(status_code=503, detail="could not make the project right now — please retry")
                project = await session.get(ProjectModel, project_id)
            if install.claimed_by is None:
                install.claimed_by = ctx.user.id
                install.claimed_at = now
            install.last_seen_at = now
            row.state = STATE_APPROVED
            row.decided_by = ctx.user.id
            row.decided_at = now
            row.tenant_id = org
            row.project_id = project.id
            answer = {"state": "connected", "org_id": str(org), "project": {"id": str(project.id), "name": project.name}}
    except _NameTaken:
        return JSONResponse(
            {"detail": "a project in that org already has this name", "reason": "name"}, status_code=409
        )
    return answer


async def _approve_library(
    session, row: InstallSignInModel, install: InstallModel, ctx: AuthContext, picks: set[str], wanted: UUID | None
) -> dict[str, object]:
    """A library code's approval, inside the approve's transaction (the code and the install held): an org the
    account is a member of, no project; the install claimed as a link claims it."""

    if picks - {"org_id"}:
        raise _bad("a Library sign-in picks an org only: send org_id alone")
    mine = {t.id: t for t in await _member_orgs(session, ctx.user.id)}
    org_id = wanted
    if org_id is None:
        if len(mine) > 1:
            raise _bad("pick the org to sign this machine in to (org_id)")
        org_id = next(iter(mine), None)
    # The time is read once the code and the install are held, as the approve's (a release ends codes first).
    now = utc_now()
    if row.state != STATE_PENDING or _expired(row, now):
        raise HTTPException(status_code=410, detail="this code no longer works")
    if install.claimed_by is not None and install.claimed_by != ctx.user.id:
        raise HTTPException(status_code=403, detail="this install is connected to another account")
    if org_id is None or org_id not in mine:
        raise HTTPException(status_code=404, detail="that org is not one of yours")
    if install.claimed_by is None:
        install.claimed_by = ctx.user.id
        install.claimed_at = now
    install.last_seen_at = now
    row.state = STATE_APPROVED
    row.decided_by = ctx.user.id
    row.decided_at = now
    row.tenant_id = org_id
    row.project_id = None
    org = mine[org_id]
    return {"state": "connected", "org_id": str(org.id), "org": {"id": str(org.id), "name": org.name}}


@router.post("/app/connect/{code}/decline")
async def decline_connect(code: str, ctx: AuthContext = Depends(require_user)) -> dict[str, str]:
    """Deny the code; the install and every project stay as they were."""

    _require_accounts_plane()
    stored = normalize_code(code)
    async with get_session_maker()() as session, session.begin():
        row, install = await _sign_in_by_code(session, stored, lock=True)
        # The time is read once the code and the install are held: a release this waited on ended the code at
        # its own earlier reading, so the code reads as ended here.
        now = utc_now()
        if row is None or row.state != STATE_PENDING or _expired(row, now):
            raise HTTPException(status_code=410, detail="this code no longer works")
        if install.claimed_by is not None and install.claimed_by != ctx.user.id:
            raise HTTPException(status_code=403, detail="this install is connected to another account")
        row.state = STATE_DENIED
        row.decided_by = ctx.user.id
        row.decided_at = now
    return {"state": "declined"}


# --- an install's Feedback ------------------------------------------------------


@router.post("/api/installs/feedback")
async def install_feedback(request: Request, background_tasks: BackgroundTasks) -> JSONResponse:
    """Take ``/sikstack:feedback``'s report from a registered install into the configured project."""

    _require_accounts_plane()
    destination = config.install_feedback_project_id()
    if destination is None:
        raise HTTPException(status_code=404, detail="Not Found")
    _take(f"install-feedback:ip:{_client_ip(request)}", config.feedback_rate_limit(), config.feedback_rate_window_s())
    body = await _json_body(request, config.feedback_max_body_bytes())
    install_id = _text(body, "install_id", _INSTALL_ID, 100)
    version = _text(body, "plugin_version", _VERSION, 50)
    message = body.get("message")
    if not isinstance(message, str) or not message.strip():
        raise _bad("message is required")
    message = message.strip()
    if len(message) > MAX_REPORT_CHARS:
        raise _bad(f"message must not exceed {MAX_REPORT_CHARS} characters")
    _take(
        f"install-feedback:install:{install_id}",
        config.install_feedback_rate_limit(),
        config.install_rate_window_s(),
    )
    try:
        project_id = UUID(destination)
    except ValueError:
        logger.error("KB_INSTALL_FEEDBACK_PROJECT_ID is not a project id")
        raise HTTPException(status_code=404, detail="Not Found") from None
    async with get_session_maker()() as session, session.begin():
        install = (
            await session.execute(select(InstallModel).where(InstallModel.install_id == install_id))
        ).scalar_one_or_none()
        if install is None:
            raise HTTPException(status_code=404, detail=_NOT_REGISTERED)
        project = await session.get(ProjectModel, project_id)
        await session.execute(
            update(InstallModel).where(InstallModel.id == install.id).values(last_seen_at=utc_now())
        )
        claimed_by = install.claimed_by
    if project is None:
        logger.error("KB_INSTALL_FEEDBACK_PROJECT_ID names no project")
        raise HTTPException(status_code=404, detail="Not Found")
    attributes: dict[str, Any] = {"install_id": install_id, "plugin_version": version}
    user_id = None
    if claimed_by is not None:
        account = await get_accounts_service().get_user_by_id(claimed_by)
        user_id = str(claimed_by)
        if account is not None:
            attributes["account_email"] = account.email
    event = CreateFeedbackEvent(
        message=message,
        source_product="sikstack",
        source_integration="plugin",
        project_id=project_id,
        recorded_by="agent",
        user_id=user_id,
        tags=("sikstack", f"install:{install_id}"),
        attributes=attributes,
    )
    try:
        record = await get_feedback_service().create_feedback_event_with_attachments(event)
    except FeedbackPersistenceError:
        logger.exception("Failed to persist an install's feedback")
        raise HTTPException(status_code=500, detail="storage write failed") from None
    background_tasks.add_task(notify_feedback_captured, record)
    accepted = record.ingested_at.astimezone(UTC).isoformat() if isinstance(record.ingested_at, datetime) else None
    return JSONResponse({"request_id": str(record.id), "accepted_at": accepted, "status": "accepted"}, status_code=202)
