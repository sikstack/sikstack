"""Deleting an account: the signed-in account's own route and the operator's.

Both run ``server.account_deletion.delete_account`` (what goes, what stays, the order
and the refusals are that module's docstring). Routes:

- ``DELETE /app/account {email, password}`` (a session): the account's email typed
  again (any case) and its password. ``200 {"deleted": {...}}`` once the account is
  gone (the session with it; the web clears its cookie). Refusals, each with a
  ``reason`` and a ``detail`` that says what to do, and nothing deleted: 409 ``email``
  (not this account's), 403 ``password``, 409 ``only_owner`` (the only owner of an org
  with another member), 409 ``tenant_one`` and 409 ``install_feedback``; a 401
  ``suspended`` for an account the operator suspended once its session was checked (the
  session is over, as everywhere for a suspended account). Limited per
  account like the password change (the sign-in limiter's numbers; 429). A failure is a
  503 with its ``reason`` (``account_deletion``'s exits past the fence): ``failed``
  (before the fence: nothing changed and the session stands; try again), ``restored``
  (past the fence: the account was given back and its sessions ended; sign in again,
  then try again) or ``incomplete`` (past the fence: the account is kept fenced and
  cannot sign in, its orgs may be deleted; the operator command finishes it, on a mail
  to info@sikstack.com).
- ``POST /operator/account-deletion {email, dry_run}``: the operator command's
  (``python -m server.account_deletion``), from the API's own host only (a loopback
  client: the command runs in the API's container, so the edge and the web, which
  reach the API over the network, never get through), with the master bearer
  ``KB_API_TOKEN`` when one is set. No password. ``dry_run`` answers ``200 {"plan"}``
  (what would go, and any refusal) and changes nothing; else ``200 {"deleted"}`` or
  the refusal's 409, or the 503s above. An address no account has is a 404 ``unknown``.

Every route answers 404 without ``DATABASE_URL``.
"""

from __future__ import annotations

import hmac
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from server import account_deletion, auth_api, config, deletion, password_reset
from server.accounts.auth import AuthContext, require_user
from server.accounts.security import verify_password
from server.installs_api import _require_accounts_plane
from server.persistence.engine import get_session_maker
from server.persistence.models import UserModel

logger = logging.getLogger(__name__)

router = APIRouter()

#: The client addresses the operator route answers: the API's own host.
LOOPBACK = frozenset({"127.0.0.1", "::1"})


class DeleteAccountIn(BaseModel):
    email: str = Field(max_length=1000)
    password: str = Field(max_length=1024)


class OperatorDeleteIn(BaseModel):
    email: str = Field(max_length=1000)
    dry_run: bool = False


def _refused(refusal: deletion.Refusal) -> JSONResponse:
    status = 403 if refusal.reason == account_deletion.PASSWORD.reason else 409
    if refusal.reason == account_deletion.SUSPENDED.reason:
        status = 401  # a suspended account's session is over, as every resolver answers it
    return JSONResponse({"detail": refusal.detail, "reason": refusal.reason}, status_code=status)


#: The 503s: a failure's ``reason`` and what to do (the web shows its own copy per reason).
FAILED = {
    "failed": "could not delete the account; nothing changed: try again",
    account_deletion.RESTORED: (
        "could not finish deleting the account; it was given back and signed out, and the"
        " orgs only it was in may already be deleted: sign in again, then try again"
    ),
    account_deletion.INCOMPLETE: (
        "could not finish deleting the account; it can no longer sign in, and its orgs may"
        " already be deleted: write to info@sikstack.com to have the delete finished"
    ),
}


def _failed(reason: str) -> JSONResponse:
    return JSONResponse({"detail": FAILED[reason], "reason": reason}, status_code=503)


async def _delete(user_id, verified_hash: str | None = None) -> dict[str, object] | JSONResponse:
    try:
        outcome = await account_deletion.delete_account(user_id, verified_hash=verified_hash)
    except Exception:  # before the fence (past it, the delete answers an outcome)
        logger.error("account delete failed", exc_info=True)
        return _failed("failed")
    return _answer(outcome)


def _answer(outcome: account_deletion.Outcome) -> dict[str, object] | JSONResponse:
    if isinstance(outcome, deletion.Refusal):
        return _refused(outcome)
    if isinstance(outcome, account_deletion.Deleted):
        return {"deleted": outcome.as_json()}
    if outcome in (account_deletion.RESTORED, account_deletion.INCOMPLETE):
        return _failed(outcome)
    raise HTTPException(status_code=404, detail="account not found")


@router.delete("/app/account", response_model=None)
async def delete_my_account(
    payload: DeleteAccountIn, ctx: AuthContext = Depends(require_user)
) -> dict[str, object] | JSONResponse:
    """Delete the signed-in account for good, given its email and password."""

    _require_accounts_plane()
    password_reset._count(
        auth_api._rate_windows,
        f"account-delete:user:{ctx.user.id}",
        config.auth_rate_limit(),
        float(config.auth_rate_window_s()),
    )
    if not account_deletion.email_matches(payload.email, ctx.user.email):
        return _refused(account_deletion.EMAIL)
    async with get_session_maker()() as session:
        user = await session.get(UserModel, ctx.user.id)
    if user is None or not verify_password(user.password_hash, payload.password):
        return _refused(account_deletion.PASSWORD)
    return await _delete(ctx.user.id, user.password_hash)


def _require_operator(request: Request, authorization: str | None) -> None:
    client = request.client.host if request.client else ""
    if client not in LOOPBACK:
        raise HTTPException(status_code=403, detail="the operator route answers the API's own host only")
    token = config.api_token()
    if token is not None and not hmac.compare_digest(
        (authorization or "").encode(), f"Bearer {token}".encode()
    ):
        raise HTTPException(status_code=401, detail="missing or invalid bearer token")


@router.post("/operator/account-deletion", response_model=None)
async def operator_delete_account(
    payload: OperatorDeleteIn,
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, object] | JSONResponse:
    """The operator's delete (or dry run) of the account with ``email``."""

    _require_accounts_plane()
    _require_operator(request, authorization)
    user = await account_deletion.find_user(payload.email)
    if user is None:
        return JSONResponse(
            {"detail": "no account has that address", "reason": "unknown"}, status_code=404
        )
    if payload.dry_run:
        plan = await account_deletion.read_plan(user.id)
        if plan is None:
            return JSONResponse(
                {"detail": "no account has that address", "reason": "unknown"}, status_code=404
            )
        return {"plan": plan.as_json()}
    logger.info("operator account delete: %s", user.id)
    return await _delete(user.id)
