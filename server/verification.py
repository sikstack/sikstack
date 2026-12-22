"""Email verification: the link sign-up mails, its check, and the resend.

An account's address is verified once it opens a link mailed to it. Verification gates
only invites (``server.orgs_api``: an unverified account's invite is a 403
``unverified``); it never gates sign-in or any session. The state lives in its own
table (``email_verifications``, revision ``0023``): one row per code mailed, holding
the code's sha256 (the code itself, ``evc_`` and a high-entropy URL-safe token, goes
only into the mail, as ``<KB_PUBLIC_BASE_URL>/verify?code=<code>``), why it went
(``signup`` or ``resend``), and when it was made, stops working (``VERIFY_TTL``, 7 days
on) and was used. An account is verified when one of its rows is used.

- Sign-up (an approved account, the waitlist off) mails one code after its response
  (:func:`send_signup_mail`). A sign-up or sign-in that joins an org through its invite
  is verified at once, with no mail (the invite's own mail proved the address).
- ``POST /auth/verify {code}`` (public): ``200 {"status": "verified", "email"}`` once;
  the account's every open code is used with it. A code that is unknown, used or
  expired gets one answer, ``410 {"detail": "this link no longer works", "state":
  "invalid"}``. Limited per client (the sign-in limiter).
- ``POST /auth/verify/resend`` (a session): ``202 {"status": "sent"}`` and one new mail
  after the response; ``200 {"status": "verified"}`` (no mail) for a verified account;
  ``429 {"reason": "limit"}`` once the account asked ``RESENDS_PER_DAY`` times in the
  last day.

The mail is a priority mail for the day's budget (``notify.MAIL_VERIFY``) inside its
sign-up share (``notify.SIGNUP_SHARE`` a day, none once the day's count reaches
``notify.BUDGET_SIGNUP``), since anyone can make one by signing up. A mail the share
drops is logged; the sign-up still answers 201, and the account resends later. Without
SMTP configured (a local stack, the verify stack) the link is logged at WARNING
instead, as the invite and reset links are; with SMTP it never is. Every route answers
404 without ``DATABASE_URL``.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from email.message import EmailMessage
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from server import config
from server.accounts.auth import AuthContext, require_user
from server.accounts.security import generate_opaque_token, sha256_hex
from server.email_address import is_plain_address
from server.feedback import notify
from server.persistence.engine import get_session_maker
from server.persistence.models import EmailVerificationModel, UserModel, utc_now
from server.waitlist import _message

logger = logging.getLogger(__name__)

router = APIRouter()

VERIFY_TTL = timedelta(days=7)
CODE_PREFIX = "evc_"
MAX_CODE_CHARS = 200
#: Resends one account may ask for in a day (the sign-up mail is not one).
RESENDS_PER_DAY = 3
DAY = timedelta(days=1)

REASON_SIGNUP = "signup"
REASON_RESEND = "resend"

VERIFY_SUBJECT = "Verify your sikstack email"
VERIFY_BODY = """\
Hi,

Confirm that {email} is your address on sikstack: {url}

The link works for 7 days. You need it before you invite anyone to an org; everything else works already. If you did not make this account, ignore this mail.

sikstack
"""

LINK_REFUSED = "this link no longer works"


def new_code() -> str:
    """A new verification code: ``evc_`` and 43 URL-safe characters."""

    return CODE_PREFIX + generate_opaque_token()


def verify_url(code: str) -> str:
    """The link: the web's ``/verify`` page on the public origin."""

    return f"{config.public_base_url()}/verify?code={code}"


def render_verify_message(to_email: str, code: str) -> EmailMessage:
    """The verification mail, marked a priority mail for the budget."""

    body = VERIFY_BODY.format(email=to_email, url=verify_url(code))
    return notify.mark(_message(VERIFY_SUBJECT, body, to_email), notify.MAIL_VERIFY)


def _require_accounts_plane() -> None:
    if config.database_url() is None:
        raise HTTPException(status_code=404, detail="not found")


async def is_verified(user_id: UUID) -> bool:
    """True once one of the account's codes was used."""

    async with get_session_maker()() as session:
        row = (
            await session.execute(
                select(EmailVerificationModel.id)
                .where(
                    EmailVerificationModel.user_id == user_id,
                    EmailVerificationModel.used_at.is_not(None),
                )
                .limit(1)
            )
        ).first()
    return row is not None


async def mark_verified(user_id: UUID) -> None:
    """Verify the account without a mail (it joined through an invite to its address)."""

    now = utc_now()
    async with get_session_maker()() as session, session.begin():
        session.add(
            EmailVerificationModel(
                user_id=user_id,
                token_hash=sha256_hex(new_code()),
                reason="invite",
                created_at=now,
                expires_at=now,
                used_at=now,
            )
        )


async def _store_code(session, user_id: UUID, reason: str) -> str:
    code = new_code()
    now = utc_now()
    session.add(
        EmailVerificationModel(
            user_id=user_id,
            token_hash=sha256_hex(code),
            reason=reason,
            created_at=now,
            expires_at=now + VERIFY_TTL,
        )
    )
    return code


async def _mail(email: str, code: str) -> None:
    """Mail (or, without SMTP, log) one code; never raises."""

    if not config.smtp_configured():
        logger.warning(
            "SMTP is not configured; no verification mail to %s. The verification link: %s",
            email,
            verify_url(code),
        )
        return
    try:
        await asyncio.to_thread(notify.send_message, render_verify_message(email, code))
    except Exception:  # best-effort: a mail never fails the request it follows
        logger.exception("Verification mail to %s failed; dropped", email)


async def send_signup_mail(user_id: UUID, email: str) -> None:
    """Make the sign-up's code and mail it; scheduled after sign-up's response, never raises."""

    if not is_plain_address(email):
        logger.warning("No verification mail: the stored address is not one plain address")
        return
    try:
        async with get_session_maker()() as session, session.begin():
            code = await _store_code(session, user_id, REASON_SIGNUP)
    except Exception:  # noqa: BLE001
        logger.exception("Verification code for %s could not be stored; no mail", email)
        return
    await _mail(email, code)


class CodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=MAX_CODE_CHARS)


def _refused() -> JSONResponse:
    return JSONResponse({"detail": LINK_REFUSED, "state": "invalid"}, status_code=410)


@router.post("/auth/verify", response_model=None)
async def verify(payload: CodeIn, request: Request) -> dict[str, str] | JSONResponse:
    """Verify the account a code names (see the module docstring)."""

    from server import auth_api

    _require_accounts_plane()
    auth_api._enforce_rate_limit(request)
    now = utc_now()
    async with get_session_maker()() as session, session.begin():
        row = (
            await session.execute(
                select(EmailVerificationModel)
                .where(EmailVerificationModel.token_hash == sha256_hex(payload.code))
                .with_for_update()
            )
        ).scalar_one_or_none()
        if row is None or row.used_at is not None or row.expires_at <= now:
            return _refused()
        user = await session.get(UserModel, row.user_id)
        if user is None:  # pragma: no cover - the row cascades with its user
            return _refused()
        await session.execute(
            update(EmailVerificationModel)
            .where(
                EmailVerificationModel.user_id == row.user_id,
                EmailVerificationModel.used_at.is_(None),
            )
            .values(used_at=now)
            .execution_options(synchronize_session=False)
        )
        email = user.email
    return {"status": "verified", "email": email}


@router.post("/auth/verify/resend", response_model=None)
async def resend(
    background_tasks: BackgroundTasks, ctx: AuthContext = Depends(require_user)
) -> dict[str, str] | JSONResponse:
    """Mail the signed-in account a new link, at most ``RESENDS_PER_DAY`` a day."""

    _require_accounts_plane()
    if await is_verified(ctx.user.id):
        return JSONResponse({"status": "verified"}, status_code=200)
    if not is_plain_address(ctx.user.email):
        return JSONResponse(
            {"detail": "this account's address cannot be mailed", "reason": "address"},
            status_code=422,
        )
    now = utc_now()
    async with get_session_maker()() as session, session.begin():
        # The account's row lock: two resends at once never both pass the cap.
        await session.get(UserModel, ctx.user.id, with_for_update=True)
        asked = (
            await session.execute(
                select(func.count())
                .select_from(EmailVerificationModel)
                .where(
                    EmailVerificationModel.user_id == ctx.user.id,
                    EmailVerificationModel.reason == REASON_RESEND,
                    EmailVerificationModel.created_at > now - DAY,
                )
            )
        ).scalar_one()
        if asked >= RESENDS_PER_DAY:
            return JSONResponse(
                {"detail": "you asked for as many links as you may today", "reason": "limit"},
                status_code=429,
            )
        code = await _store_code(session, ctx.user.id, REASON_RESEND)
    background_tasks.add_task(_mail, ctx.user.email, code)
    return JSONResponse({"status": "sent"}, status_code=202)
