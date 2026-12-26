"""The review frame on the design host: which pages it moves between, where a way in lands, and its read.

Pure: a manifest (as stored on the build's row) and the build's facts (its versions too) in; no database, no file.
``server.design_serve`` serves the frame's static export (``web/review``, ``KB_DESIGN_FRAME_DIR``)
under ``/_review/`` on a build's friendly name, after the admission every path gets, and answers
``GET /_review/api/build`` from ``build_read``.

**The frame's pages** are the build viewer's and the page list's (``manifest.Reading.shown_pages``):
the round's pages in review order when the build has a round, else every kept page by its ``order``. The frame computes the same from the read's ``pages`` and
``round`` (``framePages`` in ``web/src/sikstack/design/review-model.ts``).

**Where a way in lands** (``landing``): ``/_open`` and ``/_share/<token>`` land on the frame, at
``/_review/?page=<entry>[&state=<key>]`` (``pages.frame_href``): their ``next`` when it names
one of the frame's pages with no query but its ``state`` (a state the page does not have is
dropped: the frame opens the page's first), else, with no ``next``, the first of the frame's
pages; ``next`` ``/`` (the build's front, what a member's open asks for when it names no page)
lands there too unless ``/`` is itself one of the frame's pages. A ``next`` that names anything
else (a path the frame does not list, a query of its own, ``/_review/...`` itself) lands where it
says, as before the frame; a build whose round lists no page (the options alone) has no frame
page, and lands as before too.

**A top-level visit to a frame page** (``framed``): the host answers a ``GET`` whose
``Sec-Fetch-Dest`` is ``document`` (a top-level navigation; Fetch Metadata, sent only to a
potentially trustworthy URL) with a 303 into the frame, by the same rule, so an old link or a
page opened in a new tab lands framed. The frame's own load of the page (``iframe``), a browser
that sends no ``Sec-Fetch-Dest``, and every other path are served as before.

**The read** (``build_read``): the build's title, its kept pages with their states (by their
``order``), its round's entries (review order, or ``null``), its kept options (``null`` when none),
whether it is shared (sharing on, a link, not private), and who is looking: a member as
``{"kind": "member", "name": <the address before "@">, "account": <the address>}``, a share-link
visitor as ``{"kind": "guest", "name": null}``. The build's own script shares the frame's origin,
so it can read this too: the build is its org's own, and the read names only the person looking.
The read also answers the design's versions (``versions_read``): each build of its chain
(``store.chain``: what it revises back to the first, and its next versions), oldest first, with its
number, id, when it was published, how many notes it got, whether it is signed off (``signed``: true
or false alone, for a visitor too; never when or by whom) and the frame's address on it from here
(``frame``): ``/_review/`` for this build; ``/_review/api/version?build=<id>`` for another, which
the frame completes with ``&page=<entry>[&state=<key>][&width=<width>]``; ``null`` for a version the
person looking cannot open (a share-link visitor, on a version whose share link is off). ``open`` is this build's
number. A build that is not the last of its chain is an earlier version: the host's writes refuse it.

**Stepping to another version** (``GET /_review/api/version?build=<id>&page=&state=&width=``,
``version_target``): the host moves the browser to that build's own host, with the way in this
browser may take there: a member gets a fresh ticket (``/_open``), a share-link visitor that
build's share link while it is on (``/_share/``); either lands in its frame at the same page and
state when that build has them, else at its first page (the frame's own ``openFrom``). The width
the page is laid out at goes along when it is one of ``WIDTHS``; any other is dropped, and the frame
opens at the window's own. Only a build of this build's chain is answered; anything else is a 404.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl

from server.design import manifest as manifests
from server.design import pages as host_pages
from server.design.manifest import Page
from server.design.pages import address, frame_href

if TYPE_CHECKING:  # the versions' facts, read from the database by ``server.design.store.versions``
    from server.design.store import Version

PREFIX = host_pages.REVIEW
#: The frame's one read: the build's pages, round, title, sharing and viewer.
BUILD = PREFIX + "api/build"
#: Reviewers' notes (``server.design.notes``): ``GET`` the build's notes and the pins they mention,
#: ``POST`` a note with the pins it carries (the build numbers them); ``DELETE`` ``NOTES + "/<id>"`` removes one
#: (a member's).
NOTES = PREFIX + "api/notes"
#: ``GET`` to step to another version of the design (``version_target``).
VERSION = PREFIX + "api/version"
#: The widths the frame's address may name (``DEVICES`` in ``review-model.ts``); without one, the window's own.
WIDTHS = ("tablet", "phone")
#: What every other path under the frame's API answers: nothing.
API = PREFIX + "api/"


def _page_at(manifest: Any, url_path: str | None) -> Page | None:
    """The frame's page at a decoded path, or ``None``."""

    at = address(url_path)
    if at is None:
        return None
    for page in manifests.read(manifest).shown_pages:
        if address(host_pages.decode_entry(page.entry)) == at:
            return page
    return None


def _target(page: Page, query: str) -> str | None:
    """The frame's address for a page and a query holding nothing but its ``state``, else ``None``."""

    pairs = parse_qsl(query, keep_blank_values=True)
    if any(name != "state" for name, _ in pairs) or len(pairs) > 1:
        return None
    asked = pairs[0][1] if pairs else None
    state = asked if asked is not None and any(s.key == asked for s in page.states) else None
    return frame_href(page.entry, state)


def _first_page(pages: tuple[Page, ...], changes: dict[str, Any] | None) -> Page | None:
    """The default page to land on: the first page marked changed in ``changes`` (in review order),
    else the first page in ``pages``."""

    if not pages:
        return None
    if isinstance(changes, dict):
        changed_pages: set[str] = {e for e in (changes.get("pages") or []) if isinstance(e, str)}
        raw_states = changes.get("states")
        if isinstance(raw_states, dict):
            for entry, keys in raw_states.items():
                if isinstance(entry, str) and isinstance(keys, list) and keys:
                    changed_pages.add(entry)
        for page in pages:
            if page.entry in changed_pages:
                return page
    return pages[0]


def landing(
    manifest: Any,
    target: str | None,
    changes: dict[str, Any] | None = None,
) -> str | None:
    """Where ``/_open`` or ``/_share/`` lands in the frame, or ``None`` to land as before the frame.

    ``target``: a safe ``next`` (a path on this host, query kept), or ``None`` when there is none.
    When ``target`` is ``None`` or ``"/"`` and ``changes`` marks one of the frame's pages,
    lands on the first changed page in review order; otherwise on the first page.
    """

    if target is None or target == "/":
        first = _first_page(manifests.read(manifest).shown_pages, changes)
        return frame_href(first.entry) if first is not None else None
    path, _, query = target.partition("?")
    page = _page_at(manifest, host_pages.decode_entry(path.split("#", 1)[0]))
    if page is None:
        return None
    return _target(page, query)


def _matches_entry(target: str, entry: str) -> bool:
    """Whether ``target`` (a host path with optional query/fragment) matches manifest ``entry``."""

    t_path_raw, _, t_query = target.split("#", 1)[0].partition("?")
    e_path_raw, _, e_query = entry.split("#", 1)[0].partition("?")
    t_path = address(host_pages.decode_entry(t_path_raw))
    e_path = address(host_pages.decode_entry(e_path_raw))
    if t_path is None or e_path is None or t_path != e_path:
        return False
    return parse_qsl(t_query, keep_blank_values=True) == parse_qsl(e_query, keep_blank_values=True)


def options_target(manifest: Any, target: str) -> bool:
    """Whether ``target`` names the build's shown options page or one of its directions."""

    options = manifests.read(manifest).shown_options
    if options is None:
        return False
    return any(_matches_entry(target, entry) for entry in (options.entry, *(d.entry for d in options.directions)))


def framed(manifest: Any, url_path: str | None, query: str) -> str | None:
    """The frame's address for a top-level visit to one of its pages (``url_path`` decoded), else ``None``."""

    page = _page_at(manifest, url_path)
    return _target(page, query) if page is not None else None


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def versions_read(versions: list[Version], build_id: str, *, member: bool) -> dict[str, Any]:
    """The design's versions as the frame reads them: ``{open, list}`` (see the module's read)."""

    rows = []
    open_n = 1
    for v in versions:
        if v.id == build_id:
            open_n = v.n
            frame: str | None = PREFIX
        elif member or v.share_token is not None:
            frame = f"{VERSION}?build={v.id}"
        else:
            frame = None
        rows.append(
            {
                "n": v.n,
                "build": v.id,
                "at": _iso(v.published_at),
                "title": v.title,
                "notes": v.notes,
                "changes": None if v.n <= 1 else v.changes,
                "signed": v.signed,
                "frame": frame,
            }
        )
    return {"open": open_n, "list": rows}


def version_target(
    versions: list[Version], asked: str | None, query: str
) -> tuple[Version, str] | None:
    """The version ``asked`` (a build id of this chain) and the frame's address to land on there,
    ``/_review/?page=<entry>[&state=<key>][&width=<width>]`` from this request's, or ``None``."""

    found = next((v for v in versions if v.id == asked), None)
    if found is None:
        return None
    pairs = dict(parse_qsl(query, keep_blank_values=True))
    page = pairs.get("page")
    if not page or not page.startswith("/") or page.startswith("//") or len(page) > 2048:
        return found, PREFIX
    width = pairs.get("width")
    return found, frame_href(page, pairs.get("state") or None) + (f"&width={width}" if width in WIDTHS else "")


def build_read(
    manifest: Any,
    *,
    title: str,
    title_fallback: bool = True,
    shared: bool,
    member: str | None,
    versions: dict[str, Any] | None = None,
    changes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The frame's read: ``member`` is the member's address, or ``None`` for a share-link visitor;
    ``versions`` is ``versions_read``'s answer (``None``: the build alone)."""

    kept = manifests.read(manifest)
    options = kept.options
    viewer: dict[str, Any] = (
        {"kind": "member", "name": member.split("@", 1)[0], "account": member}
        if member is not None
        else {"kind": "guest", "name": None}
    )
    effective_changes = None if (versions is None or versions.get("open", 1) <= 1) else changes
    return {
        "title": title,
        "titleFallback": title_fallback,
        "pages": [manifests.page_json(p) for p in kept.pages],
        "round": manifests.round_json(kept.round) if kept.round is not None else None,
        "changes": effective_changes,
        "options": (
            {
                "name": options.name or "Options",
                "entry": options.entry,
                "directions": [{"label": d.label, "entry": d.entry} for d in options.directions],
            }
            if options is not None
            else None
        ),
        "shared": shared,
        "viewer": viewer,
        "versions": versions,
    }
