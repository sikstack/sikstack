"""The design builds' settings, read from the environment at call time, and the caps.

- ``KB_DESIGN_BUILDS_DIR``: where the builds' files live (a named volume in
  production), else ``KB_ROOT/data/design-builds``.
- ``KB_DESIGN_PAGES_ORIGIN``: the pattern of the user-pages domain's hosts, with ``{label}``
  as the host's whole first label: ``https://{label}.sikstack.page`` in production,
  ``http://{label}.sikstackpage.localhost:<port>`` on loopback (a different site from the
  app's ``sikstack.localhost``, as sikstack.page is from sikstack.com). A label is a build's
  friendly name (``server.design.names``: ``quiet-harbor-4k7m2x``), its top-level address,
  or a frame session's ``s-<sid>`` (``server.design.sessions``), the members' viewer's
  cookie-less way in. Unset: builds are stored and listed, but have no address and nothing
  serves them.
- ``KB_DESIGN_LEGACY_ORIGIN``: the old hosts' pattern, with ``{build}`` where the build id
  goes (``https://d-{build}.sikstack.com``; ``http://{build}.design.sikstack.localhost:<port>``
  on loopback). The design origin answers it only with a 301 to the build's friendly
  address, never a byte of a build, and only for a build published before the cutover
  (``legacy_cutover``): a newer build never had an old host, so its old host answers 404
  with no ``Location``, and the old domain sends no one to a build made since. Unset:
  those hosts answer 404.
- ``KB_DESIGN_LEGACY_CUTOVER``: an ISO 8601 instant that moves the old hosts' cutover
  (``LEGACY_CUTOVER``), for the verify stack, whose builds are all newer than the real
  one. Unset, blank or unreadable: ``LEGACY_CUTOVER``.
- ``KB_DESIGN_APP_ORIGIN``: the app's origin, which may frame a build (``frame-ancestors``,
  beside the build's own host), else ``KB_PUBLIC_BASE_URL``.
- ``KB_DESIGN_FRAME_DIR``: the review frame's static export (``web/review``, built into the
  image outside the bind mount, ``/opt/design-frame``), which the design host serves under
  ``/_review/`` on every build's host. Unset, or a folder with no ``index.html``: no frame;
  ``/_review/`` answers 404 and a way in lands on the build's pages as before the frame.
- ``KB_DESIGN_SECRET``: the key the API signs tickets with and the design origin
  signs its cookies with (both processes need the same value). Unset: no ticket is
  minted and the design origin admits no one.

The caps are about 7x a full build of today's design folder (14 MB unpacked, 5 MB
compressed, under 900 files). The compressed one stays under the edge's body cap for
this route (``deploy/sikstack.conf``: 40m) and Cloudflare's 100 MB request cap. They
are module constants so a test can lower them.
"""

from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from server import config

BUILDS_DIR_ENV = "KB_DESIGN_BUILDS_DIR"
PAGES_ORIGIN_ENV = "KB_DESIGN_PAGES_ORIGIN"
LEGACY_ORIGIN_ENV = "KB_DESIGN_LEGACY_ORIGIN"
APP_ORIGIN_ENV = "KB_DESIGN_APP_ORIGIN"
SECRET_ENV = "KB_DESIGN_SECRET"
FRAME_DIR_ENV = "KB_DESIGN_FRAME_DIR"
LEGACY_CUTOVER_ENV = "KB_DESIGN_LEGACY_CUTOVER"

#: The move of design builds to the user-pages domain: the finish of the Production Deploy
#: that shipped it (run 46568854429, PR #45, merge ``32bb3f9f``). Only a build published
#: before it ever had a ``d-<build>.sikstack.com`` address, so only such a build's old host
#: still redirects.
LEGACY_CUTOVER = datetime(2026, 12, 1, 3, 32, 8, tzinfo=UTC)

#: The compressed upload, the unpacked files, and the file count.
MAX_UPLOAD_BYTES = 32 * 1024 * 1024
MAX_UNPACKED_BYTES = 100 * 1024 * 1024
MAX_FILES = 10_000
#: Folders and other headers count too, so a stream of empty entries is bounded.
MAX_ENTRIES = 20_000
MAX_PATH_CHARS = 1024
MAX_MANIFEST_BYTES = 2 * 1024 * 1024

#: The manifest's mark (``web/design/lib/mark.ts``) and the private recordings' folder.
MANIFEST_MARK = "sikstack-design-build"
PRIVATE_RECORDINGS = "design/data/local/"

_BUILD = "{build}"
_LABEL = "{label}"
#: One DNS label: what ``{label}`` or ``{build}`` may stand for in a Host header.
_ONE_LABEL = "[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"


def _env(name: str) -> str | None:
    value = os.environ.get(name)
    return value.strip() if value and value.strip() else None


def builds_dir() -> Path:
    """``KB_DESIGN_BUILDS_DIR``, else ``KB_ROOT/data/design-builds``."""

    override = _env(BUILDS_DIR_ENV)
    if override:
        return Path(override)
    return config.kb_root() / "data" / "design-builds"


def _pattern(name: str, placeholder: str, *, first_label: bool) -> str | None:
    """``scheme://host-with-placeholder[:port]`` from the environment, else ``None``.

    The placeholder appears once, in the host; with ``first_label`` it must be the host's whole first
    label (``{label}.rest``), so the hosts it names are exactly one wildcard (``*.rest``) of a CSP.
    """

    raw = _env(name)
    if not raw:
        return None
    raw = raw.rstrip("/")
    parts = urlsplit(raw.replace(placeholder, "b0"))
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.path or parts.query or parts.fragment:
        return None
    if raw.count(placeholder) != 1 or placeholder not in urlsplit(raw).netloc:
        return None
    if parts.username or parts.password:
        return None
    if first_label and not urlsplit(raw).netloc.startswith(placeholder + "."):
        return None
    return raw


def pages_pattern() -> str | None:
    """``KB_DESIGN_PAGES_ORIGIN`` when it is ``scheme://{label}.<domain>[:port]``, else ``None``."""

    return _pattern(PAGES_ORIGIN_ENV, _LABEL, first_label=True)


def legacy_pattern() -> str | None:
    """``KB_DESIGN_LEGACY_ORIGIN`` when it is ``scheme://host-with-{build}[:port]``, else ``None``."""

    return _pattern(LEGACY_ORIGIN_ENV, _BUILD, first_label=False)


def page_origin(label: str) -> str | None:
    """The origin of one user-pages host (no trailing slash), or ``None`` when unset."""

    pattern = pages_pattern()
    return pattern.replace(_LABEL, label) if pattern else None


def secure_cookies() -> bool:
    """Whether the design origin's cookies carry ``Secure`` (an ``https`` user-pages pattern)."""

    pattern = pages_pattern()
    return bool(pattern and pattern.startswith("https://"))


def _matcher(pattern: str | None, placeholder: str) -> re.Pattern[str] | None:
    if not pattern:
        return None
    netloc = urlsplit(pattern).netloc.lower()
    before, _, after = netloc.partition(placeholder)
    if ":" not in after and ":" not in before:
        # No port in the pattern: a Host header may still carry the default one.
        default = "443" if pattern.startswith("https://") else "80"
        return re.compile(f"{re.escape(before)}({_ONE_LABEL}){re.escape(after)}(?::{default})?")
    return re.compile(f"{re.escape(before)}({_ONE_LABEL}){re.escape(after)}")


def pages_matcher() -> re.Pattern[str] | None:
    """A regex over a request's ``Host`` whose one group is the user-pages label."""

    return _matcher(pages_pattern(), _LABEL)


def legacy_matcher() -> re.Pattern[str] | None:
    """A regex over a request's ``Host`` whose one group is an old host's build id."""

    return _matcher(legacy_pattern(), _BUILD)


def legacy_cutover() -> datetime:
    """``KB_DESIGN_LEGACY_CUTOVER`` (ISO 8601; a naive value reads as UTC), else ``LEGACY_CUTOVER``."""

    raw = _env(LEGACY_CUTOVER_ENV)
    if not raw:
        return LEGACY_CUTOVER
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00") if raw.endswith("Z") else raw)
    except ValueError:
        return LEGACY_CUTOVER
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def frame_dir() -> Path | None:
    """``KB_DESIGN_FRAME_DIR`` when it holds the review frame's ``index.html``, else ``None``."""

    raw = _env(FRAME_DIR_ENV)
    if not raw:
        return None
    folder = Path(raw)
    try:
        return folder if (folder / "index.html").is_file() else None
    except OSError:
        return None


def app_origin() -> str:
    """``KB_DESIGN_APP_ORIGIN``, else ``KB_PUBLIC_BASE_URL``: the app, the one other origin that may frame a build."""

    return (_env(APP_ORIGIN_ENV) or config.public_base_url()).rstrip("/")


def secret() -> bytes | None:
    """``KB_DESIGN_SECRET`` as bytes, or ``None`` (then no ticket and no cookie is honoured)."""

    raw = _env(SECRET_ENV)
    if not raw or len(raw) < 16:
        return None
    return raw.encode("utf-8")
