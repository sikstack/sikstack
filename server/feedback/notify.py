"""The one send path every mail takes, with the day's budget, and the Feedback owner
alert: one plain-text email per captured event (ported from vocky's
``notifications.py``), at most ``FEEDBACK_ALERTS_PER_DAY`` per org a day.

**The day's budget** (Resend Free sends 100 mails a day). :func:`send_message` keeps one
count per UTC day (``mail_counts``, scope ``all``; in process without ``DATABASE_URL``,
or when the database cannot be reached): an ordinary mail goes only while the day's
count is under ``BUDGET_SOFT`` (80), a verification or reset mail while it is under
``BUDGET_PRIORITY`` (93), and an operator mail while it is under ``BUDGET_HARD`` (95).
So the day's last 2 places are the operator's reserve: no mail a stranger can trigger
(a sign-up, a reset for any address it knows) ever takes them, and the operator's error
mail and the daily count always find room. A mail past its ceiling is
dropped and logged (WARNING), and :func:`send_message` answers False; a sent one counts
before it goes, so a failed send still counts (Resend may have counted it too). The
count lives in Postgres, so a restart never resets it. A sender names its mail's class
with :func:`mark` (an ``X-Sikstack-Mail`` header, taken off before the mail leaves);
an unmarked mail is ordinary.

**The sign-up share.** Anyone can make the site mail an address nobody has proved yet:
a sign-up mails a verification link, and a reset can be asked for any account, the
ones a stranger just made included. So that mail (every verification mail, and a reset
mail to an account that never verified) has its own share of the day: it goes only
while fewer than ``SIGNUP_SHARE`` (30) such mails went today (``mail_counts`` scope
``signup``) and the day's count is under ``BUDGET_SIGNUP`` (85). However many accounts
strangers make, a verified account's reset keeps 85 to 93 (each account gets at most
``password_reset.MAIL_DAY_LIMIT`` a day), and the operator's mail 93 to 95. A
verification mail the share drops is logged like any other; the account asks for a new link (``POST /auth/verify/resend``) on another day.

**The Feedback cap.** An org's first ``FEEDBACK_ALERTS_PER_DAY`` alerts of a UTC day
(``mail_counts`` scope ``feedback:<org id>``) go at once; each one after is held
(``mail_held``) and goes in the owner's one digest the next day (``server.daily_mail``).

Stdlib ``smtplib`` only. ``POST /api/feedback`` schedules :func:`notify_feedback_captured`
as a FastAPI background task, so it runs **after** the 202 is sent and can never
delay or change it. Best-effort: every failure (recipient lookup, SMTP) is logged
and dropped; there is no retry. Off unless ``server.config.smtp_configured()`` (a
host and a From address). The recipient is the owner of the org that owns the
event's project. The blocking send runs in a worker thread so the single uvicorn
event loop is never blocked.
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
import threading
from datetime import UTC, date, datetime
from email.message import EmailMessage

from server import config
from server.feedback.types import FeedbackEventRecord

logger = logging.getLogger(__name__)

# --- mail classes and the day's budget ------------------------------------------------

#: The header naming a mail's class; never sent (``send_message`` takes it off).
CLASS_HEADER = "X-Sikstack-Mail"
#: A verification link (``server.verification``).
MAIL_VERIFY = "verify"
#: A password reset link (``server.password_reset``).
MAIL_RESET = "reset"
#: A mail to this install's operator (the daily sign-up count, a ceiling or error alert).
MAIL_OPERATOR = "operator"
#: Every other mail: invites, the waitlist's, Feedback alerts and digests.
MAIL_ORDINARY = "ordinary"
#: The classes that still go once the day's count passes ``BUDGET_SOFT``.
PRIORITY = frozenset({MAIL_VERIFY, MAIL_RESET, MAIL_OPERATOR})

#: Past this many mails in a UTC day only priority mails go.
BUDGET_SOFT = 80
#: At this many mails in a UTC day only operator mail goes (the operator's reserve).
BUDGET_PRIORITY = 93
#: At this many mails in a UTC day nothing goes.
BUDGET_HARD = 95
#: Mails to an address nobody has proved yet (the sign-up share) that go in a UTC day.
SIGNUP_SHARE = 30
#: At this many mails in a UTC day no mail of the sign-up share goes.
BUDGET_SIGNUP = 85
#: ``mail_counts``' scope for the sign-up share.
SIGNUP_SCOPE = "signup"
# The ceilings, from the bottom (Resend Free sends 100 a day):
#   0-80   ordinary mail (invites, the waitlist's, Feedback alerts and digests);
#   80-85  the sign-up share's mail may still go (at most SIGNUP_SHARE = 30 in the day);
#   85-93  a verified account's reset: 93 - 85 = 8 places no stranger's sign-up can take;
#   93-95  operator mail only: 95 - 93 = 2 places, the daily count and an error mail, that
#          no stranger's reset, however many verified addresses it knows, can take.
#: The org's Feedback alerts sent at once in a UTC day; the rest wait for the digest.
FEEDBACK_ALERTS_PER_DAY = 3

#: The day's count when there is no database (or it failed): day -> count.
_local_counts: dict[date, int] = {}
#: The same for the sign-up share: day -> count.
_local_shares: dict[date, int] = {}
_local_lock = threading.Lock()


def utc_today() -> date:
    """Today's UTC day (a seam: the tests fix the clock here)."""

    return datetime.now(UTC).date()


def mark(message: EmailMessage, kind: str) -> EmailMessage:
    """Name ``message``'s class (``MAIL_*``) for the budget; returns the message."""

    del message[CLASS_HEADER]
    message[CLASS_HEADER] = kind
    return message


def mail_class(message: EmailMessage) -> str:
    """The class :func:`mark` gave ``message``, else ``MAIL_ORDINARY``."""

    return str(message.get(CLASS_HEADER) or MAIL_ORDINARY)


def _plain_dsn(url: str) -> str:
    from sqlalchemy import make_url

    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def _bump_under(conn, scope: str, day: date, ceiling: int) -> int | None:
    """Add one to ``scope``'s count for ``day`` if it is under ``ceiling``; the new count."""

    row = conn.execute(
        "INSERT INTO mail_counts (scope, day, count) VALUES (%(scope)s, %(day)s, 1) "
        "ON CONFLICT (scope, day) DO UPDATE SET count = mail_counts.count + 1 "
        "WHERE mail_counts.count < %(ceiling)s RETURNING count",
        {"scope": scope, "day": day, "ceiling": ceiling},
    ).fetchone()
    return int(row[0]) if row is not None else None


def _reserve_in_db(url: str, day: date, ceiling: int, share: int | None) -> tuple[bool, int]:
    """Count one mail for ``day`` when the day's count is under ``ceiling`` and, with
    ``share``, the sign-up share's count under it: both counts or neither (one
    transaction; the share's row is always locked before the day's). (sent?, count)."""

    import psycopg

    result: tuple[bool, int] = (False, ceiling)
    with psycopg.connect(_plain_dsn(url), connect_timeout=5, autocommit=True) as conn:
        with conn.transaction():
            fits = share is None or _bump_under(conn, SIGNUP_SCOPE, day, share) is not None
            count = _bump_under(conn, "all", day, ceiling) if fits else None
            if count is not None:
                return True, count
            held = conn.execute(
                "SELECT count FROM mail_counts WHERE scope = 'all' AND day = %(day)s",
                {"day": day},
            ).fetchone()
            result = (False, int(held[0]) if held else 0)
            raise psycopg.Rollback()  # the share's count, if it was taken, goes back
    return result


def _reserve_locally(day: date, ceiling: int, share: int | None) -> tuple[bool, int]:
    with _local_lock:
        for counts in (_local_counts, _local_shares):
            for old in [d for d in counts if d != day]:
                del counts[old]
        count = _local_counts.get(day, 0)
        if count >= ceiling or (share is not None and _local_shares.get(day, 0) >= share):
            return False, count
        _local_counts[day] = count + 1
        if share is not None:
            _local_shares[day] = _local_shares.get(day, 0) + 1
        return True, count + 1


def reserve(kind: str, *, unproven: bool | None = None) -> tuple[bool, int]:
    """Count one mail of class ``kind`` against today's budget, if it fits.

    ``unproven`` puts it in the sign-up share (the module docstring); left out, only a
    verification mail is. ``(True, count)`` when it may go (counted already),
    ``(False, count)`` when it is over its ceiling. The database's count when
    ``DATABASE_URL`` is set and answers, else this process's own.
    """

    if unproven is None:
        unproven = kind == MAIL_VERIFY
    if unproven:
        ceiling, share = BUDGET_SIGNUP, SIGNUP_SHARE
    elif kind == MAIL_OPERATOR:
        ceiling, share = BUDGET_HARD, None
    else:
        ceiling, share = (BUDGET_PRIORITY if kind in PRIORITY else BUDGET_SOFT), None
    day = utc_today()
    url = config.database_url()
    if url:
        try:
            return _reserve_in_db(url, day, ceiling, share)
        except Exception:  # noqa: BLE001 - the budget still holds, in this process
            logger.exception("the mail budget's count could not be read; counting in process")
    return _reserve_locally(day, ceiling, share)


def _recipient_verified(message: EmailMessage) -> bool:
    """True when the account ``message`` goes to has verified its address.

    Without ``DATABASE_URL`` there are no accounts (and no resets), so True. A read that
    fails counts the mail in the sign-up share (logged): the budget never trusts what it
    could not read."""

    url = config.database_url()
    if not url:
        return True
    to_email = str(message.get("To", "")).strip()
    try:
        import psycopg

        with psycopg.connect(_plain_dsn(url), connect_timeout=5, autocommit=True) as conn:
            row = conn.execute(
                "SELECT EXISTS (SELECT 1 FROM users u JOIN email_verifications v "
                "ON v.user_id = u.id WHERE u.email = %(email)s AND v.used_at IS NOT NULL)",
                {"email": to_email},
            ).fetchone()
        return bool(row and row[0])
    except Exception:  # noqa: BLE001
        logger.exception("whether %s is verified could not be read; its mail is in the sign-up share", to_email)
        return False


def _deliver(message: EmailMessage) -> None:
    """Blocking SMTP send: ``SMTP_SSL`` on port 465, else ``SMTP`` + ``starttls()``.
    AUTH only when ``KB_SMTP_USER`` is set.

    Both TLS paths use ``ssl.create_default_context()``: the server's certificate
    must chain to a trusted CA and match ``KB_SMTP_HOST``. One that does not raises
    ``ssl.SSLCertVerificationError`` before AUTH, so the password never reaches it
    (the caller logs and drops it like every alert failure)."""

    host = config.smtp_host() or ""
    port = config.smtp_port()
    user = (config.smtp_user() or "").strip()
    context = ssl.create_default_context()
    implicit_tls = port == 465
    if implicit_tls:
        client = smtplib.SMTP_SSL(host, port, timeout=10, context=context)
    else:
        client = smtplib.SMTP(host, port, timeout=10)
    with client:
        if not implicit_tls:
            client.starttls(context=context)
        if user:
            client.login(user, config.smtp_password() or "")
        client.send_message(message)


def render_message(record: FeedbackEventRecord, to_email: str) -> EmailMessage:
    """Render the plain-text alert email for one captured feedback event."""

    subject = f"Feedback: {record.source_product}"
    if record.feedback_value is not None:
        subject = f"{subject} ({record.feedback_value})"

    lines = [
        f"Message: {record.message}",
        f"Feedback value: {record.feedback_value}",
        f"Comment: {record.comment}",
        f"Channel: {record.channel}",
        f"Source product: {record.source_product}",
        f"Event at: {record.event_at}",
        f"Ingested at: {record.ingested_at}",
        f"Event id: {record.id}",
        f"Project id: {record.project_id}",
    ]

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = config.smtp_from() or ""
    message["To"] = to_email
    message.set_content("\n".join(lines))
    return message


def send_message(message: EmailMessage) -> bool:
    """Send ``message`` within the day's budget (the module docstring); blocking.

    A verification mail is in the sign-up share, and so is a reset mail unless its
    account verified. True when it went to SMTP, False when the budget dropped it
    (logged). An SMTP failure raises, as before, for the caller to log and drop.
    """

    kind = mail_class(message)
    del message[CLASS_HEADER]
    unproven = kind == MAIL_VERIFY or (kind == MAIL_RESET and not _recipient_verified(message))
    allowed, count = reserve(kind, unproven=unproven)
    if not allowed:
        logger.warning(
            "mail budget: dropped a %s mail to %s (%r)%s; %d sent today, UTC",
            kind,
            message.get("To", ""),
            message.get("Subject", ""),
            f" in the sign-up share ({SIGNUP_SHARE} a day, none from {BUDGET_SIGNUP} on)"
            if unproven
            else "",
            count,
        )
        return False
    _deliver(message)
    return True


# --- the Feedback alert ---------------------------------------------------------------


async def bump(session, scope: str, day: date) -> int:
    """Add one to ``scope``'s count for ``day`` in ``session``'s transaction; the new count."""

    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from server.persistence.models import MailCountModel

    statement = (
        pg_insert(MailCountModel)
        .values(scope=scope, day=day, count=1)
        .on_conflict_do_update(
            index_elements=["scope", "day"], set_={"count": MailCountModel.count + 1}
        )
        .returning(MailCountModel.count)
    )
    return int((await session.execute(statement)).scalar_one())


async def _hold_or_send(record: FeedbackEventRecord) -> bool:
    """Count this alert against its org's day; True to send it now, False once held."""

    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from server.accounts.service import get_accounts_service
    from server.persistence.engine import get_session_maker
    from server.persistence.models import MailHeldModel

    project = await get_accounts_service().get_project(record.project_id)
    if project is None:
        return True
    day = utc_today()
    async with get_session_maker()() as session, session.begin():
        count = await bump(session, f"feedback:{project.tenant_id}", day)
        if count <= FEEDBACK_ALERTS_PER_DAY:
            return True
        await session.execute(
            pg_insert(MailHeldModel)
            .values(event_id=record.id, tenant_id=project.tenant_id, day=day)
            .on_conflict_do_nothing(index_elements=["event_id"])
        )
    logger.info(
        "Feedback alert for event %s held for the digest (org %s, alert %d today)",
        record.id,
        project.tenant_id,
        count,
    )
    return False


async def notify_feedback_captured(record: FeedbackEventRecord) -> None:
    """Mail the owner of the event's org about one captured event; never raises."""

    if record.project_id is None or not config.smtp_configured():
        return
    try:
        from server.accounts.service import get_accounts_service

        to_email = await get_accounts_service().get_owner_email_for_project(
            record.project_id
        )
        if to_email is None:
            logger.warning(
                "No owner email for project %s; skipping feedback alert", record.project_id
            )
            return
        if not await _hold_or_send(record):
            return
        message = render_message(record, to_email)
        await asyncio.to_thread(send_message, message)
    except Exception:  # best-effort: an alert never fails or re-runs a capture
        logger.exception("Feedback alert for event %s failed; dropped", record.id)
