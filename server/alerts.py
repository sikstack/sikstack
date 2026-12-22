"""The API's own error signal: an unhandled error mails the operator, at most once an hour.

``unhandled_error_handler`` is the app's handler for ``Exception`` (``server.main``):
Starlette calls it for an error no route or handler caught, sends the 500 it returns,
then raises the error on, so the server still logs its traceback. The handler hands the
error to ``note_error``, which mails this install's operator (``config.operator_mail_to``)
in the mail budget's operator class (``notify.MAIL_OPERATOR``, so it still goes once the
day's ordinary mail has run out) and keeps quiet for ``error_mail_interval_s`` after it:
a burst of errors is one mail, which counts the ones it held back. In-process, like the
other limits: the API runs one worker. Without SMTP or an operator address the error is
only logged.

The outside view (is the site up at all) is the scheduled uptime probe, a GitHub
Actions workflow whose failed run mails the operator (``.github/workflows/uptime.yml``).
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import traceback
from email.message import EmailMessage

from fastapi import Request
from fastapi.responses import PlainTextResponse

from server import config

logger = logging.getLogger(__name__)

#: How much of the traceback a mail carries (its end, where the error is).
_TRACE_CHARS = 6000

_lock = threading.Lock()
#: When the last mail went (``_now()`` seconds), ``None`` before the first.
_last_mail: float | None = None
#: Errors since the last mail that did not get one of their own.
_held = 0


def error_mail_interval_s() -> int:
    """The quiet time after an error mail (``KB_ERROR_MAIL_INTERVAL_S``, 3600 s)."""

    value = config._env_int("KB_ERROR_MAIL_INTERVAL_S", 3600)
    return value if value > 0 else 3600


def _now() -> float:
    """Wall-clock seconds (a seam: the tests fix the clock here)."""

    return time.time()


def _message(method: str, path: str, exc: BaseException, held: int, to_email: str) -> EmailMessage:
    from server.feedback import notify

    trace = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    if len(trace) > _TRACE_CHARS:
        trace = "...\n" + trace[-_TRACE_CHARS:]
    message = EmailMessage()
    notify.mark(message, notify.MAIL_OPERATOR)
    message["Subject"] = f"sikstack: an unhandled error (500) on {method} {path}"
    message["From"] = config.smtp_from() or ""
    message["To"] = to_email
    lines = [
        f"Request: {method} {path}",
        f"Error: {type(exc).__name__}: {str(exc)[:500]}",
    ]
    if held:
        lines.append(f"Held back since the last mail: {held} more unhandled error(s).")
    lines += [
        "",
        f"At most one of these mails goes out every {error_mail_interval_s() // 60} minutes; "
        "the server log holds every error.",
        "",
        trace,
    ]
    message.set_content("\n".join(lines))
    return message


def note_error(method: str, path: str, exc: BaseException) -> bool:
    """Mail the operator about ``exc`` unless one went in the last interval; ``True`` if sent.

    Blocking (SMTP); never raises. The query string is never included: it may hold a
    token."""

    global _last_mail, _held
    with _lock:
        now = _now()
        if _last_mail is not None and now - _last_mail < error_mail_interval_s():
            _held += 1
            return False
        _last_mail = now
        held, _held = _held, 0
    to_email = (config.operator_mail_to() or "").strip()
    if not to_email or not config.smtp_configured():
        logger.error("unhandled error on %s %s (no operator mail configured)", method, path)
        return False
    from server.feedback import notify

    try:
        sent = notify.send_message(_message(method, path, exc, held, to_email))
    except Exception:  # noqa: BLE001 - an alert never adds a second failure
        logger.exception("the error mail for %s %s failed", method, path)
        return False
    return bool(sent)


async def unhandled_error_handler(request: Request, exc: Exception) -> PlainTextResponse:
    """The app's handler for an uncaught error: note it (off the loop), answer a plain 500."""

    try:
        await asyncio.to_thread(note_error, request.method, request.url.path, exc)
    except Exception:  # noqa: BLE001 - the 500 goes out whatever the alert did
        logger.exception("noting an unhandled error failed")
    return PlainTextResponse("Internal Server Error", status_code=500)


def reset() -> None:
    """Forget the last mail and the held count (tests)."""

    global _last_mail, _held
    with _lock:
        _last_mail = None
        _held = 0
