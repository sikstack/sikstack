"""The one reading of a build's ``manifest.json``: what sikstack can open of it, and what is wrong with it.

Pure: no database, no file. ``read`` keeps the pages, the options page and the round that the design host's list
(``server.design.share_list``), the review frame's read (``server.design.review``), the app's viewer
(``GET …/design/builds/{build}``, by ``as_json``) and a version's changes (``server.design.changes``) all take, so
they agree. It never raises, whatever a stored manifest holds.

**What is kept.** A page whose ``entry`` is a path on the build's host (``pages.is_host_path``) that the host does not
answer itself (``pages.reserved``); a state with a string ``key`` and ``label``; the options page by the same rule as a
page, a direction with a string ``key`` and ``label`` and such an ``entry``; of the round, the entries and state keys
the kept pages (or the options page) have. A page without a name takes its entry.

**The order** is ``order``, a whole number from 1, on each page (among the pages) and on each state (among its page's
states). A list where every kept item has one is in that order; any other list keeps its place in the file, as every
build stored before the numbers were required. ``check.mjs`` orders by the same rule. The round's pages keep the round's
own order, the one ``design-publish --page`` gave.

**What the upload refuses** (``refusal``, called by ``server.design.unpack`` with the build's file names): everything
the reading drops, and what it still opens for a build stored earlier but no new one may hold. That is an ``order``
missing, not a whole number from 1 or used twice; a ``?`` or ``#`` in a page's entry (a direction's
``?direction=`` is right); a ``.`` or ``..`` part, which a browser rewrites, or a space at the end, which it drops; two
pages the review frame reads as one address; a direction at a page's address; a state's ``key`` used twice; a blank
``key`` or ``label``; an address over ``pages.MAX_NEXT`` characters (below); an entry no file of the build answers; an
options page without directions; and, anywhere in the file, what the database cannot hold (a NUL, half a surrogate pair,
a number that is not finite, nesting over ``MAX_DEPTH``). It is one line under 300 characters: the first thing wrong,
what to write where, and how many more.

**Too long** is counted where the address is used. A page: the review frame's address on it (``pages.frame_href``) in its
longest state and at the width with the longest name, which a step to another version carries whole. The options page and
each direction: the ``entry`` itself, as the app opens it. An entry may be written percent-encoded (``/my%20page/``) or
plain (``/my page/``): both are taken, and the frame and the layout check compare addresses decoded.

A manifest with no pages at all is no fault: it opens as a build that lists none.
"""

from __future__ import annotations

import math
import re
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from typing import Any

from server.design import pages as host

#: Containers inside containers: a manifest is about five deep, and neither JSON nor the database takes any depth.
MAX_DEPTH = 64
#: The longest number a browser reads exactly (``Number.MAX_SAFE_INTEGER``).
_MAX_ORDER = 2**53 - 1
#: The longest width the review frame's address may end in (``review.WIDTHS``).
_WIDTH = "&width=tablet"
_UNSTORABLE = re.compile("[\x00\ud800-\udfff]")
_SHOWN = 44
_NUMBERS = 'write "order", a whole number from 1, beside each page\'s "entry" and each state\'s "key", in the order to look at them'


@dataclass(frozen=True, slots=True)
class State:
    key: str
    label: str


@dataclass(frozen=True, slots=True)
class Page:
    entry: str
    name: str
    route: str | None
    states: tuple[State, ...]


@dataclass(frozen=True, slots=True)
class Direction:
    key: str
    label: str
    entry: str


@dataclass(frozen=True, slots=True)
class Options:
    entry: str
    name: str | None
    directions: tuple[Direction, ...]


@dataclass(frozen=True, slots=True)
class Round:
    """The entries a round names, in its own order (the options page's among them when it is named), and by entry the
    states it names of those pages."""

    pages: tuple[str, ...]
    states: dict[str, tuple[str, ...]]


@dataclass(frozen=True, slots=True)
class Reading:
    """What is kept of a manifest: every page, the options page, and the round (``None`` when it names none of them)."""

    pages: tuple[Page, ...] = ()
    options: Options | None = None
    round: Round | None = None

    @property
    def shown_pages(self) -> tuple[Page, ...]:
        """The pages a reviewer is given: the round's in its order (none for a round of the options alone), else all."""

        if self.round is None:
            return self.pages
        at = {entry: n for n, entry in enumerate(self.round.pages)}
        return tuple(sorted((p for p in self.pages if p.entry in at), key=lambda p: at[p.entry]))

    @property
    def shown_options(self) -> Options | None:
        """The options page when a reviewer is given it: named by the round, or there is no round."""

        if self.options is None or self.round is None or self.options.entry in self.round.pages:
            return self.options
        return None


@dataclass(slots=True)
class _Faults:
    """The first fault's line, and how many there are (a manifest may hold a hundred thousand)."""

    first: str | None = None
    count: int = 0

    def add(self, line: str) -> None:
        if self.first is None:
            self.first = line
        self.count += 1


@dataclass(slots=True)
class _Read:
    """One pass over a manifest. ``files``: the build's file names (``pages.answers``) when it is an upload's; without
    them an entry's file is not asked for."""

    files: AbstractSet[str] | None = None
    faults: _Faults = field(default_factory=_Faults)

    # -- pages -----------------------------------------------------------------------------------

    def pages(self, raw: Any) -> tuple[Page, ...]:
        if raw is None:
            return ()
        if not isinstance(raw, list):
            self.faults.add('"pages" in manifest.json is not a list: write [{"name", "route", "entry", "order", "states"}, ...]')
            return ()
        kept: list[tuple[Page, Any]] = []
        addresses: dict[str, str] = {}
        numbers: dict[int, str] = {}
        for n, item in enumerate(raw):
            at = f"pages[{n}] in manifest.json"
            if not isinstance(item, dict):
                self.faults.add(f'{at} is not an object: write {{"name", "route", "entry", "order", "states"}} there')
                continue
            entry = item.get("entry")
            if not isinstance(entry, str) or not entry:
                self.faults.add(f'{at} has no "entry": write the page\'s address there, as "/" or "/orders/"')
                continue
            what = f"the page {shown(entry)}"
            if not self._entry(what, entry, page=True):
                continue
            address = host.address(host.decode_entry(entry))
            if address is not None and address in addresses:
                self.faults.add(
                    f"the pages {shown(addresses[address])} and {shown(entry)} are one address: keep one, or give the other "
                    "a path of its own"
                )
            elif address is not None:
                addresses[address] = entry
            self._words(what, item, "name")
            self._words(what, item, "route")
            self._order(what, item.get("order"), entry, numbers, 'the pages {} and {} have the same "order"')
            states = self._states(what, item.get("states"))
            if self.files is not None:
                longest = max((len(host.component(s.key)) + len("&state=") for s in states), default=0)
                if len(host.frame_href(entry)) + longest + len(_WIDTH) > host.MAX_NEXT:
                    self.faults.add(
                        f"{what} is over {host.MAX_NEXT:,} characters as the review frame's address, with its longest state "
                        'and a width: shorten its "entry", or its states\' "key"'
                    )
            name, route = item.get("name"), item.get("route")
            page = Page(
                entry=entry,
                name=name if isinstance(name, str) and name else entry,
                route=route if isinstance(route, str) else None,
                states=states,
            )
            kept.append((page, item.get("order")))
        return _ordered(kept)

    def _states(self, page: str, raw: Any) -> tuple[State, ...]:
        if raw is None:
            return ()
        if not isinstance(raw, list):
            self.faults.add(f'"states" of {page} is not a list: write [{{"key", "label", "order"}}, ...], or leave it out')
            return ()
        kept: list[tuple[State, Any]] = []
        keys: set[str] = set()
        numbers: dict[int, str] = {}
        for n, item in enumerate(raw):
            at = f"states[{n}] of {page}"
            if not isinstance(item, dict):
                self.faults.add(f'{at} is not an object: write {{"key", "label", "order"}} there')
                continue
            key, label = item.get("key"), item.get("label")
            if not isinstance(key, str) or not key:
                self.faults.add(f'{at} has no "key": write the word its address ends in (?state=<key>)')
                if not isinstance(key, str):
                    continue
            what = f"the state {shown(key)} of {page}" if key else at
            if not isinstance(label, str) or not label.strip():
                self.faults.add(f'{what} has no "label": write there what a reviewer reads in the list of states')
                if not isinstance(label, str):
                    continue
            if key and key in keys:
                self.faults.add(f"{page} has the state {shown(key)} twice: give each state its own \"key\"")
            keys.add(key)
            self._order(what, item.get("order"), key, numbers, f'the states {{}} and {{}} of {page} have the same "order"')
            kept.append((State(key=key, label=label), item.get("order")))
        return _ordered(kept)

    def _order(self, what: str, raw: Any, name: str, numbers: dict[int, str], twice: str) -> None:
        if raw is None:
            self.faults.add(f'{what} has no "order": {_NUMBERS}')
            return
        number = order_of(raw)
        if number is None:
            self.faults.add(f'the "order" of {what} is no whole number from 1: {_NUMBERS}')
        elif number in numbers:
            self.faults.add(f"{twice.format(shown(numbers[number]), shown(name))}, {number}: give each its own number")
        else:
            numbers[number] = name

    def _entry(self, what: str, entry: str, *, page: bool) -> bool:
        """Whether ``entry`` is kept; its faults noted. ``page``: a page's or the options page's, which takes no query."""

        if not host.is_host_path(entry):
            self.faults.add(
                f'{what}: its "entry" is no path on the build\'s host: start it with one "/", with no "\\" and no '
                'control character, as "/orders/"'
            )
            return False
        decoded = host.decode_entry(entry)
        if host.reserved(decoded):
            self.faults.add(f"{what} is at an address the design host answers itself ({host.OWN}): move the page to another path")
            return False
        bare = re.split(r"[?#]", entry, maxsplit=1)[0]
        if page and bare != entry:
            self.faults.add(
                f'{what} has a "?" or a "#" in its "entry": write its path alone, {shown(bare)}, and give what the rest '
                "opens as a state, or as a page at a path of its own"
            )
        elif decoded is not None and any(part in (".", "..") for part in decoded.split("/")):
            self.faults.add(f'{what} has a "." or ".." part in its "entry", which a browser rewrites: write the path it leads to')
        elif entry.endswith(" "):
            self.faults.add(f'{what} has a space at the end of its "entry", which a browser drops: write it as %20, or take it out')
        elif self.files is not None and (decoded is None or not host.answers(self.files, decoded)):
            self.faults.add(f"{what} has no file in the build: {host.FIX}")
        return True

    def _length(self, what: str, entry: str) -> None:
        """The options page's or a direction's entry against what the app opens, counted as the browser counts (UTF-16)."""

        long = len(entry) + sum(c > "\uffff" for c in entry)
        if long > host.MAX_NEXT:
            self.faults.add(f'{what} has an "entry" of {long:,} characters, over the {host.MAX_NEXT:,} an address may have: shorten it')

    def _words(self, what: str, item: dict[str, Any], key: str) -> None:
        if item.get(key) is not None and not isinstance(item[key], str):
            self.faults.add(f'the "{key}" of {what} is not text: write it as a string, or leave it out')

    # -- the options page --------------------------------------------------------------------------

    def options(self, raw: Any, pages: tuple[Page, ...]) -> Options | None:
        if raw is None:
            return None
        if not isinstance(raw, dict):
            self.faults.add('"options" in manifest.json is not an object: write {"name", "entry", "directions"}, or leave it out')
            return None
        entry = raw.get("entry")
        if not isinstance(entry, str) or not entry:
            self.faults.add('"options" in manifest.json has no "entry": write the options page\'s address there, as "/options/"')
            return None
        what = f"the options page {shown(entry)}"
        if not self._entry(what, entry, page=True):
            return None
        self._length(what, entry)
        self._words(what, raw, "name")
        own = host.address(host.decode_entry(entry))
        taken = {host.address(host.decode_entry(p.entry)): p.entry for p in pages}
        kept: list[Direction] = []
        keys: set[str] = set()
        directions = raw.get("directions")
        if not isinstance(directions, list) or not directions:
            self.faults.add(f'{what} has no "directions": write [{{"key", "label", "entry"}}, ...], one for each choice')
        for n, item in enumerate(directions if isinstance(directions, list) else []):
            at = f"directions[{n}] of {what}"
            if not isinstance(item, dict):
                self.faults.add(f'{at} is not an object: write {{"key", "label", "entry"}} there')
                continue
            key, label, target = item.get("key"), item.get("label"), item.get("entry")
            lacks = [k for k, v in (("key", key), ("label", label), ("entry", target)) if not isinstance(v, str) or not v.strip()]
            if lacks:
                self.faults.add(f'{at} has no "{lacks[0]}": each direction needs its "key", "label" and "entry"')
                if not all(isinstance(v, str) for v in (key, label, target)) or not target:
                    continue
            named = f"the direction {shown(target)}"
            if not self._entry(named, target, page=False):
                continue
            self._length(named, target)
            address = host.address(host.decode_entry(target))
            if address is not None and address != own and address in taken:
                self.faults.add(
                    f'{named} is also the page {shown(taken[address])}: keep it in "pages" when it has states of its own, '
                    'else in "directions" alone'
                )
            if key in keys:
                self.faults.add(f'{what} has the direction {shown(key)} twice: give each its own "key"')
            keys.add(key)
            kept.append(Direction(key=key, label=label, entry=target))
        name = raw.get("name")
        return Options(entry=entry, name=name if isinstance(name, str) and name else None, directions=tuple(kept))

    # -- the round -----------------------------------------------------------------------------------

    def round(self, raw: Any, pages: tuple[Page, ...], options: Options | None) -> Round | None:
        if raw is None:
            return None
        if not isinstance(raw, dict):
            self.faults.add('"round" in manifest.json is not an object: design-publish writes it, so leave it out')
            return None
        at: dict[str, Page] = {}
        for page in pages:
            at.setdefault(page.entry, page)
        known = {*at, *([options.entry] if options is not None else [])}
        named = raw.get("pages")
        if named is not None and not isinstance(named, list):
            self.faults.add('the round\'s "pages" is not a list: write the "entry" of each of its pages')
        kept: dict[str, None] = {}
        for entry in named if isinstance(named, list) else []:
            if isinstance(entry, str) and entry in known:
                kept[entry] = None
            else:
                what = shown(entry) if isinstance(entry, str) else "something that is not text"
                self.faults.add(f'the round names {what}, which is no page of the build: name a page by its "entry"')
        states: dict[str, tuple[str, ...]] = {}
        stated = raw.get("states")
        if stated is not None and not isinstance(stated, dict):
            self.faults.add('the round\'s "states" is not an object: write {"<entry>": ["<key>", ...]}')
        for entry, keys in (stated if isinstance(stated, dict) else {}).items():
            page = at.get(entry) if entry in kept else None
            if page is None or not isinstance(keys, list):
                self.faults.add(f'the round\'s "states" of {shown(entry)} are no list of keys of one of its pages')
                continue
            has = {s.key for s in page.states}
            for key in keys:
                if not isinstance(key, str) or key not in has:
                    word = shown(key) if isinstance(key, str) else "something that is not text"
                    self.faults.add(f"the round names the state {word} of the page {shown(entry)}, which has no such state")
            of_page = tuple(dict.fromkeys(k for k in keys if isinstance(k, str) and k in has))
            if of_page:
                states[entry] = of_page
        return Round(pages=tuple(kept), states=states) if kept else None

    def all(self, manifest: Any) -> Reading:
        data = manifest if isinstance(manifest, dict) else {}
        pages = self.pages(data.get("pages"))
        options = self.options(data.get("options"), pages)
        return Reading(pages=pages, options=options, round=self.round(data.get("round"), pages, options))


def read(manifest: Any) -> Reading:
    """What sikstack opens of a manifest, in order. Never raises: anything it cannot use is left out."""

    return _Read().all(manifest)


def refusal(manifest: Any, files: AbstractSet[str]) -> str | None:
    """The one line an upload is refused with, or ``None`` when all of its manifest can be opened. ``files``: the
    names of the build's files, as ``pages.answers`` reads them."""

    unstorable = _unstorable(manifest)
    if unstorable is not None:
        return unstorable
    reader = _Read(files=files)
    reader.all(manifest)
    faults = reader.faults
    if faults.first is None:
        return None
    return faults.first if faults.count == 1 else f"{faults.first} (+{faults.count - 1:,} more)"


def as_json(reading: Reading) -> dict[str, Any]:
    """The reading as the app's viewer takes a manifest: ``pages`` with their ``states``, ``options`` and ``round`` when
    there are any."""

    out: dict[str, Any] = {"pages": [page_json(p) for p in reading.pages]}
    if reading.options is not None:
        o = reading.options
        out["options"] = {
            "name": o.name,
            "entry": o.entry,
            "directions": [{"key": d.key, "label": d.label, "entry": d.entry} for d in o.directions],
        }
    if reading.round is not None:
        out["round"] = round_json(reading.round)
    return out


def page_json(page: Page) -> dict[str, Any]:
    return {
        "name": page.name,
        **({"route": page.route} if page.route is not None else {}),
        "entry": page.entry,
        "states": [{"key": s.key, "label": s.label} for s in page.states],
    }


def round_json(round_: Round) -> dict[str, Any]:
    states = {entry: list(keys) for entry, keys in round_.states.items()}
    return {"pages": list(round_.pages), **({"states": states} if states else {})}


def order_of(raw: Any) -> int | None:
    """An item's ``order`` when it is a whole number from 1 (``3.0`` is 3, as a browser reads it), else ``None``."""

    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not 1 <= raw <= _MAX_ORDER:
        return None
    return int(raw) if raw == int(raw) else None


def _ordered(items: list[tuple[Any, Any]]) -> tuple[Any, ...]:
    """The items by their numbers when every one has a number, else as they stand."""

    numbers = [order_of(raw) for _, raw in items]
    if None in numbers:
        return tuple(item for item, _ in items)
    return tuple(items[n][0] for n in sorted(range(len(items)), key=lambda n: numbers[n]))


def shown(text: str) -> str:
    """A manifest's own words inside a refusal: on one line, escaped and cut."""

    line = repr(text[: _SHOWN * 2])[1:-1]
    return line if len(line) <= _SHOWN else line[: _SHOWN - 3] + "..."


def _unstorable(manifest: Any) -> str | None:
    """The first thing in the manifest, at any depth, that the database cannot hold, as one line; else ``None``."""

    stack: list[tuple[Any, Any, int]] = [(manifest, None, 1)]
    while stack:
        value, at, depth = stack.pop()
        if isinstance(value, str):
            if _UNSTORABLE.search(value):
                return f"manifest.json holds a NUL or half a surrogate pair at {_place(at)}: take the character out"
        elif isinstance(value, float):
            if not math.isfinite(value):
                return f"manifest.json holds a number that is not finite at {_place(at)}: write a plain number"
        elif isinstance(value, (dict, list)):
            if depth > MAX_DEPTH:
                return f"manifest.json is nested over {MAX_DEPTH} deep at {_place(at)}: write it flatter"
            items = value.items() if isinstance(value, dict) else enumerate(value)
            for key, inner in items:
                if isinstance(key, str) and _UNSTORABLE.search(key):
                    return f"manifest.json holds a NUL or half a surrogate pair in a name at {_place((key, at))}: take the character out"
                if isinstance(inner, (str, float, dict, list)):
                    stack.append((inner, (key, at), depth + 1))
    return None


def _place(at: Any) -> str:
    """Where a value sits, as ``recording.name`` or ``pages[2].name``: its last parts when that is long."""

    parts: list[str] = []
    while at is not None:
        key, at = at
        parts.append(f"[{key}]" if isinstance(key, int) else f".{repr(key[:40])[1:-1]}")
    path = "".join(reversed(parts)).lstrip(".") or "its top"
    return path if len(path) <= 100 else "..." + path[-97:]
