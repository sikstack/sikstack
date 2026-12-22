"""The review frame on the design host: which pages it moves between, where a way in lands, and its read.

Pure: a manifest (as stored on the build's row) and the build's facts (its versions too) in; no database, no file.
``server.design_serve`` serves the frame's static export (``web/review``, ``KB_DESIGN_FRAME_DIR``)
under ``/_review/`` on a build's friendly name, after the admission every path gets, and answers
``GET /_review/api/build`` from ``build_read``.

**The frame's pages** (``frame_pages``) are the build viewer's and the page list's: the round's
pages in review order when the build has a round (``share_list.round_pages``), else every kept
manifest page in the manifest's order. The frame computes the same from the read's ``pages`` and
``round`` (``framePages`` in ``web/src/sikstack/design/review-model.ts``).

**Where a way in lands** (``landing``): ``/_open`` and ``/_share/<token>`` land on the frame, at
``/_review/?page=<entry>[&state=<key>]`` (``share_list.frame_href``): their ``next`` when it names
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

**The read** (``build_read``): the build's title, its kept pages with their states (manifest
order), its round's entries (review order, or ``null``), its kept options (``null`` when none),
whether it is shared (sharing on, a link, not private), and who is looking: a member as
``{"kind": "member", "name": <the address before "@">, "account": <the address>}``, a share-link
visitor as ``{"kind": "guest", "name": null}``. The build's own script shares the frame's origin,
so it can read this too: the build is its org's own, and the read names only the person looking.
The read also answers the design's versions (``versions_read``): each build of its chain
(``store.chain``: what it revises back to the first, and its next versions), oldest first, with its
number, id, when it was published, how many notes it got and the frame's address on it from here
(``frame``): ``/_review/`` for this build; ``/_review/api/version?build=<id>`` for another, which
the frame completes with ``&page=<entry>[&state=<key>]``; ``null`` for a version the person looking
cannot open (a share-link visitor, on a version whose share link is off). ``open`` is this build's
number. A build that is not the last of its chain is an earlier version: the host's writes refuse it.

**Stepping to another version** (``GET /_review/api/version?build=<id>&page=&state=``,
``version_target``): the host moves the browser to that build's own host, with the way in this
browser may take there: a member gets a fresh ticket (``/_open``), a share-link visitor that
build's share link while it is on (``/_share/``); either lands in its frame at the same page and
state when that build has them, else at its first page (the frame's own ``openFrom``). Only a
build of this build's chain is answered; anything else is a 404.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl

from server.design import pages as host_pages
from server.design import share_list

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
#: What every other path under the frame's API answers: nothing.
API = PREFIX + "api/"


def _key(path: str | None) -> str | None:
    """A decoded path as the frame compares one (``pathKey``): no slash at its end."""

    if path is None:
        return None
    return path.rstrip("/") or "/"


def frame_pages(manifest: Any) -> list[dict[str, Any]]:
    """The pages the frame moves between: the round's in review order, else every kept page."""

    round_ = share_list.round_pages(manifest)
    if round_ is not None:
        return round_
    return share_list.listed(manifest)[0]


def _page_at(manifest: Any, url_path: str | None) -> dict[str, Any] | None:
    """The frame's page at a decoded path, or ``None``."""

    key = _key(url_path)
    if key is None:
        return None
    for page in frame_pages(manifest):
        if _key(host_pages.decode_entry(page["entry"])) == key:
            return page
    return None


def _target(page: dict[str, Any], query: str) -> str | None:
    """The frame's address for a page and a query holding nothing but its ``state``, else ``None``."""

    pairs = parse_qsl(query, keep_blank_values=True)
    if any(name != "state" for name, _ in pairs) or len(pairs) > 1:
        return None
    asked = pairs[0][1] if pairs else None
    state = asked if asked is not None and any(key == asked for key, _ in page["states"]) else None
    return share_list.frame_href(page["entry"], state)


def _first_page(pages: list[dict[str, Any]], changes: dict[str, Any] | None) -> dict[str, Any] | None:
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
            if page["entry"] in changed_pages:
                return page
    return pages[0]


def landing(
    manifest: Any,
    target: str | None,
    changes: dict[str, Any] | None = None,
) -> str | None:
    """Where ``/_open`` or ``/_share/`` lands in the frame, or ``None`` to land as before the frame.

    ``target``: a safe ``next`` (a path on this host, query kept), or ``None`` when there is none.
    When ``target`` is ``None`` or ``"/"`` and ``changes`` marks a page in ``frame_pages(manifest)``,
    lands on the first changed page in review order; otherwise keeps ``pages[0]``.
    """

    pages = frame_pages(manifest)
    first_page = _first_page(pages, changes)
    first = share_list.frame_href(first_page["entry"]) if first_page is not None else None
    if target is None or target == "/":
        return first
    path, _, query = target.partition("?")
    page = _page_at(manifest, host_pages.decode_entry(path.split("#", 1)[0]))
    if page is None:
        return None
    return _target(page, query)


def _shown_options(manifest: Any) -> dict[str, Any] | None:
    """The manifest's options when the build shows them (named by its round, or no valid round)."""

    _, options, names = share_list.listed(manifest)
    if options is None:
        return None
    if share_list.round_pages(manifest) is not None:
        return options if names is not None and options["entry"] in names else None
    return options


def _matches_entry(target: str, entry: str) -> bool:
    """Whether ``target`` (a host path with optional query/fragment) matches manifest ``entry``."""

    t_path_raw, _, t_query = target.split("#", 1)[0].partition("?")
    e_path_raw, _, e_query = entry.split("#", 1)[0].partition("?")
    t_path = _key(host_pages.decode_entry(t_path_raw))
    e_path = _key(host_pages.decode_entry(e_path_raw))
    if t_path is None or e_path is None or t_path != e_path:
        return False
    return parse_qsl(t_query, keep_blank_values=True) == parse_qsl(e_query, keep_blank_values=True)


def options_target(manifest: Any, target: str) -> bool:
    """Whether ``target`` names the build's shown options page or one of its directions."""

    options = _shown_options(manifest)
    if options is None:
        return False
    if _matches_entry(target, options["entry"]):
        return True
    return any(_matches_entry(target, entry) for _, entry in options["directions"])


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
                "frame": frame,
            }
        )
    return {"open": open_n, "list": rows}


def version_target(
    versions: list[Version], asked: str | None, query: str
) -> tuple[Version, str] | None:
    """The version ``asked`` (a build id of this chain) and the frame's address to land on there,
    ``/_review/?page=<entry>[&state=<key>]`` from this request's ``page`` and ``state``, or ``None``."""

    found = next((v for v in versions if v.id == asked), None)
    if found is None:
        return None
    pairs = dict(parse_qsl(query, keep_blank_values=True))
    page = pairs.get("page")
    if not page or not page.startswith("/") or page.startswith("//") or len(page) > 2048:
        return found, PREFIX
    return found, share_list.frame_href(page, pairs.get("state") or None)


def round_states(manifest: Any, names: list[str] | None) -> dict[str, list[str]] | None:
    """The states the round names, by page entry (``manifest.round.states``, as ``sikstack design-publish --state``
    packs it), kept only in that shape: an object whose keys are entries the round names (``names``) and whose values
    are lists of strings. Any other shape, or no round, is ``None``: the frame then lists a page's states as one list.
    The frame drops a key its page lacks; this read keeps the publisher's data as data."""

    if names is None or not isinstance(manifest, dict):
        return None
    round_ = manifest.get("round")
    states = round_.get("states") if isinstance(round_, dict) else None
    if not isinstance(states, dict) or not states:
        return None
    for entry, keys in states.items():
        if not isinstance(entry, str) or entry not in names:
            return None
        if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
            return None
    return {entry: list(keys) for entry, keys in states.items()}


def _round_read(names: list[str] | None, states: dict[str, list[str]] | None) -> dict[str, Any] | None:
    if names is None:
        return None
    return {"pages": names, **({"states": states} if states is not None else {})}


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

    pages, options, names = share_list.listed(manifest)
    viewer: dict[str, Any] = (
        {"kind": "member", "name": member.split("@", 1)[0], "account": member}
        if member is not None
        else {"kind": "guest", "name": None}
    )
    effective_changes = None if (versions is None or versions.get("open", 1) <= 1) else changes
    return {
        "title": title,
        "titleFallback": title_fallback,
        "pages": [
            {
                "name": p["name"],
                **({"route": p["route"]} if p["route"] is not None else {}),
                "entry": p["entry"],
                "states": [{"key": key, "label": label} for key, label in p["states"]],
            }
            for p in pages
        ],
        "round": _round_read(names, round_states(manifest, names)),
        "changes": effective_changes,
        "options": (
            {
                "name": options["name"],
                "entry": options["entry"],
                "directions": [{"label": label, "entry": entry} for label, entry in options["directions"]],
            }
            if options is not None
            else None
        ),
        "shared": shared,
        "viewer": viewer,
        "versions": versions,
    }
