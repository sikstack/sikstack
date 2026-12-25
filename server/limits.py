"""Abuse limits: what one address or one account may take of the box and the wallet.

No org has a plan or a cap on what it holds: an org owns any number of projects,
members, documents, builds and attachments, publishes as often as it likes, and every
publish is embedded. What stays bounds floods, mail and the box's shared disk.

Every number here is read from the environment at call time through ``server.config``'s
helpers, so a test or the verify stack can lower it; a non-positive or unparseable value
falls back to the default unless the setting says ``0`` turns it off.

- **Anonymous reads** (``anonymous_read``, a route dependency): a fixed-window bucket
  per client address on the reads served without a session (a document by id or by its
  pretty path, its versions and assets, a book, an org's library, a shared link, the
  sitemap). A signed-in read is never counted. The address is the one the edge set
  (``X-Real-IP``): the edge (``deploy/sikstack.conf``) sets it on every request it
  proxies, overwriting a client's, and the API has no public port. The web's server-side
  anonymous reads pass on the visitor's address the edge set (``web/src/lib/knowledge/
  client.ts``: ``getJson`` through ``visitorHeader``, ``sendJson`` and ``getRaw`` when
  the caller gives one), so each visitor of a public page is counted in its own bucket.
  A request without it came from inside the network and is not counted: the web's
  sitemap read (``web/src/lib/knowledge/sitemap.ts``), which sends none because Next's
  data cache keys on headers, and a web read outside any request. Counting those by the
  peer address would put them all in the web container's one bucket.
  The edge forbids ``limit_req_zone`` (``deploy/sikstack.conf``), so the bucket is
  in-process, like the sign-in one (``server/auth_api.py``); the API runs one worker.
- **The sitemap's cache** (``sitemap_ttl_s``): ``GET /app/sitemap`` answers from memory
  for this long after a scan.
- **Embeddings**: the publish worker cuts a per-publish embed at ``embed_timeout_s``
  (``server.publish``).
- **The rate rows** (an account's): ``orgs_per_day`` (``ORGS_PER_DAY``
  orgs made with ``POST /app/orgs`` a day), ``invites_per_hour`` and ``invites_per_day``
  (``INVITES_PER_HOUR`` / ``INVITES_PER_DAY`` invite mails), read by ``server.orgs_api``.
  Past one, :func:`refuse` answers 429 (never 403: the plugin, ``wf_library.refusal``,
  reads a non-scope 403 as "the key's maker may not do this") with
  ``{"detail", "reason": "cap", "cap": {"name", "used", "limit", "unit"}}``, after
  writing one ``usage_events`` row ``cap.hit:<name>`` (the table has no metadata column,
  so the name rides the type); a failed write is logged and never stops the refusal.
  Per-address limits (sign-in, installs, anonymous reads, the Feedback rate, an
  address's invites) are no rate row and are never counted.
- **Disk pools**: the last ``design_keep_builds`` builds per project (older ones,
  neither shared nor signed, are pruned with their files), and one operator mail (to ``config.operator_mail_to``,
  like every operator mail) a day per pool (design builds, Feedback attachments, the
  Library) once a pool passes ``pool_alert_ratio`` of its ceiling (``note_pool``). The
  Library pool (every org's ``tenants/`` together) is walked at most once a
  ``POOL_TTL_S`` (:func:`note_library_pool`), after a write that grows it. The Feedback
  attachments' own ceilings (503, 507) live in ``server.feedback_api``.

Worst publish (gemini-embedding-2 text at $0.20 per 1M tokens): a publish embeds at most
its 512 KB body as sections plus 20,000 characters (at most 60 KB) for the document
vector, about 290k tokens at one token per two bytes, so about $0.06; an ordinary 30 KB
document costs well under a cent. sikstack is invite-only, so who publishes is bounded
by who is let in.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from email.message import EmailMessage
from pathlib import Path
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from server import config
from server.accounts.auth import AuthContext, optional_user

logger = logging.getLogger(__name__)

MB = 1024 * 1024


def _positive(name: str, default: int) -> int:
    value = config._env_int(name, default)
    return value if value > 0 else default


def _float(name: str, default: float) -> float:
    raw = config._env(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


# -- settings ---------------------------------------------------------------------------


def anonymous_read_limit() -> int:
    """Anonymous reads one address may make in a window (``KB_ANON_READ_LIMIT``, 120); 0 = off."""

    value = config._env_int("KB_ANON_READ_LIMIT", 120)
    return value if value >= 0 else 120


def anonymous_read_window_s() -> float:
    """The anonymous read bucket's window (``KB_ANON_READ_WINDOW_S``, 60 s)."""

    value = _float("KB_ANON_READ_WINDOW_S", 60.0)
    return value if value > 0 else 60.0


def sitemap_ttl_s() -> float:
    """How long a sitemap scan is served from memory (``KB_SITEMAP_TTL_S``, 300 s); 0 = no cache."""

    value = _float("KB_SITEMAP_TTL_S", 300.0)
    return value if value >= 0 else 300.0


def embed_timeout_s() -> float:
    """How long the publish worker waits on one publish's embed (``KB_EMBED_TIMEOUT_S``, 180 s)."""

    value = _float("KB_EMBED_TIMEOUT_S", 180.0)
    return value if value > 0 else 180.0


def embed_request_timeout_ms() -> int:
    """One embedding request's HTTP timeout (``KB_EMBED_REQUEST_TIMEOUT_MS``, 30,000 ms)."""

    return _positive("KB_EMBED_REQUEST_TIMEOUT_MS", 30_000)


def design_keep_builds() -> int:
    """Builds kept per project (``KB_DESIGN_KEEP_BUILDS``, 10); older ones neither signed nor shared are pruned."""

    return _positive("KB_DESIGN_KEEP_BUILDS", 10)


def design_pool_max_bytes() -> int:
    """Every org's builds together, the design pool's ceiling (``KB_DESIGN_POOL_MAX_BYTES``, 2 GB).

    Only the operator mail reads it (``note_pool``): no publish is refused for it."""

    return _positive("KB_DESIGN_POOL_MAX_BYTES", 2 * 1024 * MB)


def library_pool_max_bytes() -> int:
    """Every org's Library content roots together (``KB_LIBRARY_POOL_MAX_BYTES``, 2 GB).

    Only the operator mail reads it (``note_library_pool``): no write is refused for it."""

    return _positive("KB_LIBRARY_POOL_MAX_BYTES", 2 * 1024 * MB)


def pool_alert_ratio() -> float:
    """The share of a pool's ceiling that mails the operator (``KB_POOL_ALERT_RATIO``, 0.8)."""

    value = _float("KB_POOL_ALERT_RATIO", 0.8)
    return value if 0 < value <= 1 else 0.8


# -- anonymous reads --------------------------------------------------------------------

# address -> (window start, count in the window)
_read_windows: dict[str, tuple[float, int]] = {}
#: A memory bound, as in the sign-in limiter: a flood of distinct addresses cannot grow it.
_READ_MAX_KEYS = 20_000


def edge_address(request: Request) -> str | None:
    """The client address the edge set (``X-Real-IP``), or ``None`` for an in-network caller.

    ``X-Forwarded-For`` is never read: a client can append to it and pick its bucket."""

    real_ip = request.headers.get("X-Real-IP")
    if real_ip and real_ip.strip():
        return real_ip.strip()
    return None


def _prune(now: float, window: float) -> None:
    if len(_read_windows) < _READ_MAX_KEYS:
        return
    for key in [k for k, (start, _) in _read_windows.items() if now - start >= window]:
        del _read_windows[key]
    if len(_read_windows) >= _READ_MAX_KEYS:
        oldest = sorted(_read_windows, key=lambda k: _read_windows[k][0])
        for key in oldest[: _READ_MAX_KEYS // 2]:
            del _read_windows[key]


def count_anonymous_read(address: str) -> None:
    """Count one anonymous read for ``address``; a 429 with ``Retry-After`` past the limit.

    No ``await``: under the one worker's event loop it runs whole, so no lock is needed."""

    limit = anonymous_read_limit()
    if limit <= 0:
        return
    window = anonymous_read_window_s()
    now = time.monotonic()
    _prune(now, window)
    start, count = _read_windows.get(address, (now, 0))
    if now - start >= window:
        start, count = now, 0
    count += 1
    _read_windows[address] = (start, count)
    if count > limit:
        retry_after = max(1, int(window - (now - start)))
        raise HTTPException(
            status_code=429,
            detail="too many requests: sign in, or try again shortly",
            headers={"Retry-After": str(retry_after)},
        )


async def anonymous_read(
    request: Request, ctx: AuthContext | None = Depends(optional_user)
) -> None:
    """Route dependency: count an anonymous read from the edge; a signed-in read never counts.

    It shares the route's own ``optional_user`` (FastAPI resolves it once per request)."""

    if ctx is not None:
        return
    address = edge_address(request)
    if address is None:
        return
    count_anonymous_read(address)


def reset_anonymous_reads() -> None:
    """Forget every bucket (tests)."""

    _read_windows.clear()


# -- the rate rows ----------------------------------------------------------------------

#: Orgs one account may make a day with ``POST /app/orgs`` (``tenants.made_by``).
ORGS_PER_DAY = 10
#: Invite mails one account may send: an hour, and a day.
INVITES_PER_HOUR = 3
INVITES_PER_DAY = 5

#: The ``usage_events.event_type`` prefix of a rate row's hit: ``cap.hit:<row name>``.
from server.usage.types import EVENT_CAP_HIT_PREFIX as CAP_HIT_PREFIX  # noqa: E402


def count_of(count: int, word: str) -> str:
    """``1 org``, ``2 orgs``: a count with its noun in the right number."""

    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _detail(name: str, used: int) -> str:
    """The refusal's words: the row, the number it compared and when to try again."""

    if name == "orgs_per_day":
        return f"you made {count_of(used, 'org')} today, the most a day allows: try tomorrow"
    if name == "invites_per_hour":
        return f"you sent {count_of(used, 'invite')} in the last hour, the most an hour allows: try later"
    if name == "invites_per_day":
        return f"you sent {count_of(used, 'invite')} today, the most a day allows: try tomorrow"
    return f"too many {name}: try again later"


class CapRefused(HTTPException):
    """A rate row's refusal: 429, never 403.

    An ``HTTPException`` so any handler that knows only those still answers its status
    and ``detail``; the app's own handler (:func:`cap_refused_handler`) adds ``reason``
    and ``cap``."""

    def __init__(self, name: str, used: int, limit: int, *, detail: str | None = None) -> None:
        super().__init__(status_code=429, detail=detail or _detail(name, used))
        self.cap = {"name": name, "used": used, "limit": limit, "unit": "count"}

    def body(self) -> dict[str, object]:
        return {"detail": self.detail, "reason": "cap", "cap": dict(self.cap)}


async def cap_refused_handler(request: Request, exc: CapRefused) -> JSONResponse:
    return JSONResponse(exc.body(), status_code=exc.status_code)


async def record_hit(tenant_id: UUID | None, name: str) -> None:
    """One ``cap.hit:<name>`` row for the org; never raises (a failed write is logged)."""

    if tenant_id is None:
        return
    try:
        from server.usage import RecordUsageEvent, get_usage_service

        await get_usage_service().record_event(
            RecordUsageEvent(tenant_id=tenant_id, event_type=CAP_HIT_PREFIX + name)
        )
    except Exception:  # noqa: BLE001 - a count never blocks the refusal it counts
        logger.warning("could not count a %s hit for org %s", name, tenant_id, exc_info=True)


async def refuse(
    tenant_id: UUID | None, name: str, used: int, limit: int, *, detail: str | None = None
) -> None:
    """Count the hit, then raise the row's refusal (:class:`CapRefused`)."""

    await record_hit(tenant_id, name)
    raise CapRefused(name, used, limit, detail=detail)


async def account_hit_org(user_id: UUID, active: UUID) -> UUID:
    """The org an account row's hit (``orgs_per_day``) lands on: the active org when the
    account owns it, else the oldest org it owns; the active org only when it owns none.
    The hit count is read per org, so it never lands on another owner's org the account
    merely belongs to."""

    from sqlalchemy import select

    from server.accounts.types import ROLE_OWNER
    from server.persistence.engine import get_session_maker
    from server.persistence.models import TenantMemberModel

    async with get_session_maker()() as session:
        owned = (
            await session.execute(
                select(TenantMemberModel.tenant_id)
                .where(TenantMemberModel.user_id == user_id, TenantMemberModel.role == ROLE_OWNER)
                .order_by(TenantMemberModel.created_at, TenantMemberModel.tenant_id)
            )
        ).scalars().all()
    if active in owned or not owned:
        return active
    return owned[0]


# -- disk pools: the operator's daily mail ----------------------------------------------

#: pool -> the UTC day its mail went out (one mail a day per pool; the API runs one worker).
_pool_mailed: dict[str, date] = {}


def _pool_message(pool: str, used: int, ceiling: int, to_email: str) -> EmailMessage:
    """The operator's pool mail, in the mail budget's operator class (``notify.MAIL_OPERATOR``)."""

    from server.feedback import notify

    share = used / ceiling if ceiling else 1.0
    message = EmailMessage()
    notify.mark(message, notify.MAIL_OPERATOR)
    message["Subject"] = f"sikstack: the {pool} pool is at {share:.0%} of its ceiling"
    message["From"] = config.smtp_from() or ""
    message["To"] = to_email
    message.set_content(
        "\n".join(
            [
                f"Pool: {pool}",
                f"Used: {used:,} bytes ({used / MB:.1f} MB)",
                f"Ceiling: {ceiling:,} bytes ({ceiling / MB:.1f} MB)",
                f"Alert at: {pool_alert_ratio():.0%}",
                "",
                "This mail goes out at most once a day per pool.",
            ]
        )
    )
    return message


def _default_sender(message: EmailMessage) -> None:
    from server.feedback.notify import send_message

    send_message(message)


async def note_pool(
    pool: str,
    used: int,
    ceiling: int,
    *,
    now: datetime | None = None,
    send: Callable[[EmailMessage], None] | None = None,
) -> bool:
    """Mail the operator when ``used`` passes the alert share of ``ceiling``, once a UTC day.

    ``True`` when a mail was sent. Never raises: a failed send is logged and the day is
    not marked, so the next upload tries again. Without SMTP or an operator address it
    logs the crossing once a day instead."""

    if ceiling <= 0 or used < ceiling * pool_alert_ratio():
        return False
    today = (now or datetime.now(UTC)).astimezone(UTC).date()
    if _pool_mailed.get(pool) == today:
        return False
    to_email = (config.operator_mail_to() or "").strip()
    if send is None and (not to_email or not config.smtp_configured()):
        logger.warning("the %s pool is at %d of %d bytes (no operator mail configured)", pool, used, ceiling)
        _pool_mailed[pool] = today
        return False
    _pool_mailed[pool] = today
    try:
        await asyncio.to_thread(send or _default_sender, _pool_message(pool, used, ceiling, to_email))
    except Exception:  # noqa: BLE001 - an alert never fails the upload that tripped it
        logger.exception("the %s pool's operator mail failed; the next upload retries", pool)
        _pool_mailed.pop(pool, None)
        return False
    logger.warning("the %s pool is at %d of %d bytes; the operator was mailed", pool, used, ceiling)
    return True


#: How often the Library pool (every org's ``tenants/``) is walked for the operator mail.
POOL_TTL_S = 600.0

_pool_walked: list[float] = []


def walk_bytes(root: Path) -> int:
    """The bytes of every file under ``root`` (links not followed; a missing root is 0)."""

    total = 0
    for folder, _dirs, files in os.walk(root):
        for file in files:
            try:
                total += os.lstat(os.path.join(folder, file)).st_size
            except OSError:
                continue
    return total


async def note_library_pool() -> None:
    """Walk every org's ``tenants/`` at most once a ``POOL_TTL_S`` and mail past the alert share.

    Never raises: a pool alert never fails the write that tripped it."""

    now = time.monotonic()
    if _pool_walked and now - _pool_walked[0] < POOL_TTL_S:
        return
    _pool_walked[:] = [now]
    try:
        used = await asyncio.to_thread(walk_bytes, config.kb_root() / "tenants")
        await note_pool("Library", used, library_pool_max_bytes())
    except Exception:  # noqa: BLE001 - a pool alert never fails the write that tripped it
        logger.warning("could not measure the Library pool", exc_info=True)


def reset_pool_mail() -> None:
    """Forget which pools were mailed today and when the Library pool was walked (tests)."""

    _pool_mailed.clear()
    _pool_walked.clear()
