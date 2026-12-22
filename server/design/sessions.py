"""The members' viewer's frame sessions: a cookie-less way into a build from another site.

The viewer lives on the app (sikstack.com) and a build on the user-pages domain
(sikstack.page), so a framed build is cross-site and its own cookie is a third-party one,
which WebKit refuses. A frame session needs none: the API mints one for one member and one
build (``POST /app/projects/{project}/design/builds/{build}/frame``), and its id is the whole
first label of its own host, ``s-<sid>.<pages domain>``. The viewer frames
``<that origin>/<page>`` directly; the build's absolute ``/_next/`` paths and its relative
links all stay on that host.

The host is a bearer capability for that one build and member until it ends
(``TTL_S``, 8 hours, as the top-level cookie lives), like a stolen cookie would be:

- only the sha256 of the id is stored (``design_frame_sessions.sid_hash``), so a read of
  the table opens no frame;
- every request re-checks, against the database, that the session is known and not ended,
  that its build still exists (a deleted build's sessions go with it, ``CASCADE``) and that
  its member is still an approved member of the build's org;
- the design origin's ``Referrer-Policy: same-origin`` keeps the host out of other sites'
  referrers, and its ``frame-ancestors`` lets only the app frame it.

A session id is ``SID_CHARS`` characters of base32 (130 bits); its label ``s-<sid>`` has one
hyphen, and a friendly name two (``server.design.names``), so the shapes never meet.
"""

from __future__ import annotations

import hashlib
import re
import secrets

TTL_S = 8 * 60 * 60
SID_CHARS = 26
PREFIX = "s-"
_ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"
_LABEL = re.compile(r"s-[a-z2-7]{26}")


def new_sid() -> str:
    """A fresh session id: 26 base32 characters."""

    return "".join(secrets.choice(_ALPHABET) for _ in range(SID_CHARS))


def label(sid: str) -> str:
    """The session's host label, ``s-<sid>``."""

    return PREFIX + sid


def is_label(value: str) -> bool:
    """Whether a host label is a frame session's (``s-`` and 26 base32 characters)."""

    return _LABEL.fullmatch(value) is not None


def digest(sid: str) -> str:
    """The stored key of a session: the sha256 of its id, hex."""

    return hashlib.sha256(sid.encode("ascii")).hexdigest()
