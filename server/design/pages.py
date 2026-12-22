"""Which file of a build answers a path: the one lookup the design host and the upload share.

**A path** is a request's raw target (the ASGI ``raw_path``, the bytes the client
sent), or a manifest entry, read the same way: its query (from ``?``) and fragment
(from ``#``) dropped, then percent-decoded once, as UTF-8 (``decode``). A file whose
name holds a literal ``?``, ``#`` or ``%`` answers at ``%3F``, ``%23`` or ``%25``; ``+``
stays ``+``; ``%2F`` is a ``/``. A malformed escape (``%`` not followed by two hex
digits), bytes that are not UTF-8, a NUL, or a decoded path over ``MAX_URL_PATH``
characters (``MAX_PATH_CHARS``, the longest name a build may hold, plus
``/index.html``; counted in code points) is no file, answered before any filesystem
call, so a request's cost is bounded whatever its length.

**The order**, as Next's static-export guide lists it for nginx (``$uri $uri.html
$uri/``), so a page answers at its clean address however the export wrote it
(``brands.html`` or ``brands/index.html``):

1. the path as a file (not when it is empty or ends in ``/``);
2. ``<path>.html`` (likewise: ``/brands/`` never becomes ``brands.html``);
3. ``<path>/index.html``.

That is all: ``/brands/`` answers only ``brands/index.html``, else the build's
``404.html`` with a 404 (nginx's own answer for a folder with no index differs, a
403, and is not modelled). Each candidate is resolved, links followed, and must land
inside the build's folder and be a regular file; a name the filesystem refuses, or
anything else, is nothing. ``find`` returns the file or ``None``; the caller answers a
miss (the host with the build's ``404.html``). ``web/design/scripts/serve.mjs``
(``design:serve``) reads a path and follows the order the same way, and
``web/design/scripts/serve-cases.json`` pins both.

**The host's own paths** (``reserved``): the design host answers ``/_pages`` (the
build's page list), ``/_open`` (a member's ticket), ``/_share/<token>`` (a share link),
every path under ``/_review/`` (the review frame and its reads) and ``/_healthz``
itself, before any file of the build, on the decoded path (so ``/%5Fpages`` is
``/_pages``). No file ever answers there; ``/_pages/``, ``/_share`` and ``/_review`` are
not the host's, and the build's own files answer them. ``server.design_serve`` routes
by these same names.

``unreachable`` reads a manifest's ``pages[].entry`` and ``options.entry`` and lists
the ones the build would not answer (no file, or a path the host answers itself), and
``options.directions[].entry`` for the host's own paths only; ``refusal`` is the one
line the upload is refused with. Imports no database code (``server.design.unpack``
calls it).

The upload's check makes no filesystem call. A path's lookup costs about the square
of its segments (resolving walks every prefix, and each prefix walks again), and a
2 MB manifest can name a hundred thousand entries, so the check matches each entry
against the names ``unpack`` wrote instead (``answers``): the same candidates in the
same order (``_candidates``), each normalized as resolving would
(``posixpath.normpath``). That is exactly what ``find`` answers in an unpacked build,
which holds only regular files and folders (no link to follow), on a case- and
byte-exact filesystem like production's, except an address that leaves the folder
and climbs back in (a miss here). Its work is linear in the manifest's bytes, which
``MAX_MANIFEST_BYTES`` caps: a set look-up per candidate, three candidates per entry,
each entry checked once.
"""

from __future__ import annotations

import os
import posixpath
import re
import stat
from collections.abc import Set as AbstractSet
from pathlib import Path
from typing import Any
from urllib.parse import unquote_to_bytes

from server.design.settings import MAX_PATH_CHARS

#: The refusal's first words: the fix, inside the 300 characters an engine's relay prints.
FIX = 'the build\'s pages must sit at <route>.html or <route>/index.html (Next: output "export"; trailingSlash optional)'
#: The paths the design host answers itself, ahead of any file (``reserved``).
HEALTHZ = "/_healthz"
OPEN = "/_open"
LIST = "/_pages"
SHARE = "/_share/"  # a prefix: the token follows
REVIEW = "/_review/"  # a prefix: the review frame's files and its reads (``server.design.review``)
#: A refusal naming an entry at one of them leads with this instead.
RESERVED_FIX = (
    "the design host answers /_pages, /_open, /_share/..., /_review/... and /_healthz itself: move those pages"
)
_SHOWN = 3
_ENTRY_CHARS = 48
#: The longest decoded path that may name a file: the longest name a build holds, plus "/index.html".
MAX_URL_PATH = MAX_PATH_CHARS + len("/index.html")
_MALFORMED = re.compile(rb"%(?![0-9A-Fa-f]{2})")


def decode(raw: bytes) -> str | None:
    """The path a raw target names: query and fragment dropped, percent-decoded once as UTF-8.

    ``None`` for a malformed escape or bytes that are not UTF-8 (no file answers it).
    """

    raw = raw.split(b"?", 1)[0].split(b"#", 1)[0]
    if _MALFORMED.search(raw):
        return None
    try:
        return unquote_to_bytes(raw).decode("utf-8")
    except UnicodeDecodeError:
        return None


def decode_entry(entry: str) -> str | None:
    """A manifest entry's path, read as the host reads a request for it (``decode``)."""

    try:
        return decode(entry.encode("utf-8"))
    except UnicodeEncodeError:  # a lone surrogate from the JSON: no browser sends it
        return None


def reserved(url_path: str | None) -> bool:
    """Whether the host answers a decoded path (``decode``'s) itself, so no file of a build ever does."""

    return url_path is not None and (
        url_path in (HEALTHZ, OPEN, LIST) or url_path.startswith(SHARE) or url_path.startswith(REVIEW)
    )


def _reserved_entry(entry: str) -> bool:
    return reserved(decode_entry(entry))


def _regular(root: Path, rel: str) -> Path | None:
    try:
        target = (root / rel).resolve()
        if target == root or not target.is_relative_to(root):
            return None
        return target if stat.S_ISREG(os.stat(target).st_mode) else None
    except (OSError, ValueError, RuntimeError):
        return None


def _candidates(url_path: str) -> tuple[str, ...]:
    """The names that may answer a decoded path, in order; none for a NUL or a path over ``MAX_URL_PATH``."""

    if "\x00" in url_path or len(url_path) > MAX_URL_PATH:
        return ()
    rel = url_path.lstrip("/")
    if not rel or rel.endswith("/"):
        return (f"{rel}index.html",)
    return (rel, f"{rel}.html", f"{rel}/index.html")


def find(root: Path, url_path: str) -> Path | None:
    """The file of the build at ``root`` that answers ``url_path`` (``decode``'s), or ``None``."""

    names = _candidates(url_path)
    if not names:
        return None
    try:
        base = root.resolve()
    except (OSError, RuntimeError):
        return None
    for name in names:
        found = _regular(base, name)
        if found is not None:
            return found
    return None


def answers(names: AbstractSet[str], url_path: str) -> bool:
    """Whether ``find`` answers ``url_path`` in a build of only regular files and folders whose files are ``names``.

    ``names`` are the files' relative names as ``unpack`` wrote them (``a/b.html``: no
    ``./``, ``..`` or empty part). Without a link to follow, resolving a candidate is
    normalizing it, and a regular file inside the folder is one of ``names``. A
    candidate that leaves the folder normalizes to ``..`` or ``../...``, never a name,
    so it is a miss even when it climbs back in (``/../<folder>/x``, which ``find``
    follows): the upload's folder is renamed once stored, and that address would not
    last. No filesystem call: the work is linear in the path's length.
    """

    return any(posixpath.normpath(name) in names for name in _candidates(url_path))


def _entries(manifest: dict[str, Any]) -> list[str]:
    found: list[str] = []
    pages = manifest.get("pages")
    for page in pages if isinstance(pages, list) else []:
        if isinstance(page, dict) and isinstance(page.get("entry"), str):
            found.append(page["entry"])
    options = manifest.get("options")
    if isinstance(options, dict) and isinstance(options.get("entry"), str):
        found.append(options["entry"])
    return found


def _direction_entries(manifest: dict[str, Any]) -> list[str]:
    options = manifest.get("options")
    directions = options.get("directions") if isinstance(options, dict) else None
    return [
        d["entry"]
        for d in (directions if isinstance(directions, list) else [])
        if isinstance(d, dict) and isinstance(d.get("entry"), str)
    ]


def unreachable(names: AbstractSet[str], manifest: dict[str, Any]) -> list[str]:
    """The manifest's entries (their path part, once each, in order) the build would not answer.

    A page or the options entry when no file answers it or the host answers its path
    itself (``reserved``); a direction's entry only for the latter. ``names``: the
    build's files, as ``answers`` reads them. Each distinct path is checked once (a
    set, so a repeated entry costs one look-up).
    """

    seen: set[str] = set()
    missing: list[str] = []
    for entry, filed in [(e, True) for e in _entries(manifest)] + [(e, False) for e in _direction_entries(manifest)]:
        path = entry.split("#", 1)[0].split("?", 1)[0]
        if path in seen:
            continue
        decoded = decode_entry(path)
        if reserved(decoded):
            seen.add(path)
            missing.append(path)
        elif filed:
            seen.add(path)
            if decoded is None or not answers(names, decoded):
                missing.append(path)
    return missing


def _named(entries: list[str]) -> str:
    escaped = [repr(e)[1:-1] for e in entries[:_SHOWN]]  # one line: control characters escaped
    shown = [e if len(e) <= _ENTRY_CHARS else e[: _ENTRY_CHARS - 3] + "..." for e in escaped]
    more = f" +{len(entries) - _SHOWN} more" if len(entries) > _SHOWN else ""
    return f"{', '.join(shown)}{more}"


def refusal(missing: list[str]) -> str:
    """One line, the fix first, naming a few missing entries and how many more.

    Entries at the host's own paths (``reserved``) lead, with their own fix, and the
    entries no file answers are then only counted, so the line stays under 300
    characters.
    """

    taken: list[str] = []
    absent: list[str] = []
    for entry in missing:
        (taken if _reserved_entry(entry) else absent).append(entry)
    if not taken:
        return f"{FIX}; not found: {_named(absent)}"
    tail = f"; {len(absent)} more not found" if absent else ""
    return f"{RESERVED_FIX}; at: {_named(taken)}{tail}"
