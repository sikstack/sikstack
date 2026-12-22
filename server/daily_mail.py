"""The daily mail job: the operator's sign-up count and the Feedback digests.

An in-process timer in the app's lifespan (:func:`start_daily_job`), shaped like the
Feedback unlinked sweep: the API runs one uvicorn worker, so it runs once. It wakes
every ``KB_DAILY_MAIL_INTERVAL_S`` seconds (600; 0 turns it off), the first time one
interval after start-up, and
sends what the last UTC day still owes (:func:`run_once`):

- **The sign-up count** (``job:signups``): one mail to the operator
  (``config.operator_mail_to``) with the day's new accounts, how many of them are on
  the waitlist, how many wait in all, and the ``approve --all`` command. It replaces the
  per-sign-up alert. A priority mail (``notify.MAIL_OPERATOR``).
- **The Feedback digests** (``job:digest``): each org with Feedback events held past its
  daily alert cap (``mail_held``, ``server.feedback.notify``) gets one mail to its first
  owner listing them; the rows go with it. An ordinary mail.

Each kind is claimed for its day before anything is sent (a ``mail_counts`` row, scope
``job:<kind>``), so a restart or a second wake never sends a day twice: at most once,
and a crash mid-send loses that day's mail rather than repeat it. Without SMTP each mail
is a logged WARNING line instead. Every failure is logged; the next wake still comes.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from email.message import EmailMessage
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from server import config
from server.email_address import is_plain_address
from server.feedback import notify
from server.persistence.engine import get_session_maker
from server.persistence.models import (
    FeedbackEventModel,
    MailCountModel,
    MailHeldModel,
    UserModel,
)

logger = logging.getLogger(__name__)

JOB_SIGNUPS = "signups"
JOB_DIGEST = "digest"

SIGNUPS_SUBJECT = "sikstack sign-ups on {day}: {count}"
SIGNUPS_BODY = """\
{count} new account{s} on {day} (UTC), {waiting_day} on the waitlist.

On the waitlist now, in all: {waiting}. Approve them all on the box:

    docker compose exec api python -m server.waitlist approve --all

sikstack
"""

DIGEST_SUBJECT = "Feedback digest: {count} more event{s}"
DIGEST_HEAD = """\
{count} more Feedback event{s} came in after the day's first {cap} alerts. Read them all in Feedback on sikstack.
"""
#: A digest names at most this many events, then a count of the rest.
DIGEST_MAX_EVENTS = 50
EXCERPT = 200


def _plural(count: int) -> str:
    return "" if count == 1 else "s"


def _bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time(0, 0), tzinfo=UTC)
    return start, start + timedelta(days=1)


async def claim(kind: str, day: date) -> bool:
    """Take the day's marker for ``kind``; True only for the first taker."""

    async with get_session_maker()() as session, session.begin():
        row = (
            await session.execute(
                pg_insert(MailCountModel)
                .values(scope=f"job:{kind}", day=day, count=1)
                .on_conflict_do_nothing(index_elements=["scope", "day"])
                .returning(MailCountModel.scope)
            )
        ).first()
    return row is not None


def _message(subject: str, body: str, to_email: str, kind: str) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = config.smtp_from() or ""
    message["To"] = to_email
    message.set_content(body)
    return notify.mark(message, kind)


async def _send(message: EmailMessage, what: str) -> None:
    if not config.smtp_configured():
        logger.warning(
            "SMTP is not configured; no %s mail to %s. %s\n%s",
            what,
            message["To"],
            message["Subject"],
            message.get_content(),
        )
        return
    try:
        await asyncio.to_thread(notify.send_message, message)
    except Exception:  # noqa: BLE001 - logged; the day is claimed already
        logger.exception("The %s mail to %s failed; dropped", what, message["To"])


async def signup_counts(day: date) -> tuple[int, int, int]:
    """(the day's new accounts, how many of them wait, how many wait in all)."""

    from server.accounts.types import USER_WAITLISTED

    start, end = _bounds(day)
    in_day = (UserModel.created_at >= start, UserModel.created_at < end)
    async with get_session_maker()() as session:
        made = (await session.execute(select(func.count()).where(*in_day))).scalar_one()
        waiting_day = (
            await session.execute(
                select(func.count()).where(*in_day, UserModel.status == USER_WAITLISTED)
            )
        ).scalar_one()
        waiting = (
            await session.execute(
                select(func.count()).where(UserModel.status == USER_WAITLISTED)
            )
        ).scalar_one()
    return int(made), int(waiting_day), int(waiting)


def render_signup_count(day: date, made: int, waiting_day: int, waiting: int, to_email: str):
    """The operator's one mail for the day's sign-ups."""

    body = SIGNUPS_BODY.format(
        count=made, s=_plural(made), day=day.isoformat(), waiting_day=waiting_day, waiting=waiting
    )
    subject = SIGNUPS_SUBJECT.format(day=day.isoformat(), count=made)
    return _message(subject, body, to_email, notify.MAIL_OPERATOR)


async def send_signup_count(day: date) -> None:
    made, waiting_day, waiting = await signup_counts(day)
    to_email = config.operator_mail_to()
    if not to_email:
        logger.warning(
            "No operator address (KB_OPERATOR_MAIL_TO, KB_WAITLIST_ALERT_TO, KB_SMTP_FROM); "
            "%d sign-up(s) on %s, %d on the waitlist",
            made,
            day,
            waiting_day,
        )
        return
    await _send(render_signup_count(day, made, waiting_day, waiting, to_email), "sign-up count")


def render_digest(events: list[FeedbackEventModel], to_email: str) -> EmailMessage:
    """One owner's digest: each held event on its own lines, oldest first."""

    count = len(events)
    lines = [
        DIGEST_HEAD.format(count=count, s=_plural(count), cap=notify.FEEDBACK_ALERTS_PER_DAY)
    ]
    for event in events[:DIGEST_MAX_EVENTS]:
        text = " ".join(event.message.split())
        if len(text) > EXCERPT:
            text = text[: EXCERPT - 1] + "…"
        value = f" ({event.feedback_value})" if event.feedback_value is not None else ""
        lines.append(
            f"- {event.ingested_at.isoformat()} {event.source_product}{value}: {text}\n"
            f"  Event id: {event.id}"
        )
    if count > DIGEST_MAX_EVENTS:
        lines.append(f"... and {count - DIGEST_MAX_EVENTS} more.")
    lines.append("\nsikstack")
    subject = DIGEST_SUBJECT.format(count=count, s=_plural(count))
    return _message(subject, "\n".join(lines) + "\n", to_email, notify.MAIL_ORDINARY)


async def send_digests(up_to: date) -> int:
    """Mail every org's held events up to ``up_to`` as one digest each; the mails sent."""

    from server.accounts.service import get_accounts_service

    async with get_session_maker()() as session, session.begin():
        held = (
            await session.execute(
                delete(MailHeldModel)
                .where(MailHeldModel.day <= up_to)
                .returning(MailHeldModel.event_id, MailHeldModel.tenant_id)
            )
        ).all()
        by_org: dict[UUID, list[UUID]] = defaultdict(list)
        for event_id, tenant_id in held:
            by_org[tenant_id].append(event_id)
        events = {
            e.id: e
            for e in (
                await session.execute(
                    select(FeedbackEventModel).where(
                        FeedbackEventModel.id.in_([event_id for event_id, _ in held])
                    )
                )
            ).scalars()
        } if held else {}
        for event in events.values():
            session.expunge(event)
    if not by_org:
        return 0
    owners = await get_accounts_service().first_owner_emails(list(by_org))
    sent = 0
    for tenant_id, ids in by_org.items():
        to_email = owners.get(tenant_id)
        rows = sorted((events[i] for i in ids if i in events), key=lambda e: (e.ingested_at, str(e.id)))
        if not rows:
            continue
        if not to_email or not is_plain_address(to_email):
            logger.warning("No owner address for org %s; its Feedback digest is dropped", tenant_id)
            continue
        await _send(render_digest(rows, to_email), "Feedback digest")
        sent += 1
    return sent


async def run_once(now: datetime | None = None) -> None:
    """Send what the UTC day before ``now`` still owes, each kind once per day."""

    now = now or datetime.now(UTC)
    day = now.astimezone(UTC).date() - timedelta(days=1)
    if await claim(JOB_SIGNUPS, day):
        await send_signup_count(day)
    if await claim(JOB_DIGEST, day):
        await send_digests(day)


#: The timer's task while the app runs (``start_daily_job``), else None.
_task: asyncio.Task | None = None


async def run_daily(interval_s: float) -> None:
    """Every ``interval_s`` seconds, until cancelled; the first wake one interval after
    start-up, so a short-lived process (a test's app, a crash loop) sends nothing."""

    while True:
        await asyncio.sleep(interval_s)
        try:
            await run_once()
        except Exception:  # noqa: BLE001 - one bad run never ends the timer
            logger.exception("the daily mail job failed; the next wake runs on time")


def start_daily_job() -> asyncio.Task | None:
    """Start the timer in the running loop (the lifespan): only with ``DATABASE_URL``
    and ``KB_DAILY_MAIL_INTERVAL_S`` above 0."""

    global _task
    interval = config.daily_mail_interval_s()
    if config.database_url() is None or interval <= 0:
        return None
    _task = asyncio.create_task(run_daily(interval), name="daily-mail")
    return _task


async def stop_daily_job() -> None:
    """Cancel the timer and wait for it to end (the lifespan's shutdown)."""

    global _task
    task, _task = _task, None
    if task is None:
        return
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
