"""Design round title normalization and deterministic per-version change computation.

Pure module: zero database, filesystem, or HTML I/O.

- ``normalize_title`` trims and collapses whitespace/linebreaks into single spaces, rejects
  non-strings, disallowed control characters, lone surrogates, and titles over ``MAX_TITLE_CHARS``
  (120) with ``ChangeRefused`` (mapped to HTTP 422 before storing files or rows). Blank strings
  return ``None`` so revising builds inherit their parent's title.
- ``resolve_title`` applies the publish precedence: ``?title=`` query parameter >
  ``manifest.round.title`` > ``parent_title`` > ``None``.
- ``validate_explicit_changes`` validates ``manifest.round.changes`` against the manifest's kept
  pages (``pages[].entry`` and ``options.entry``) and each page's ``states`` keys, raising
  ``ChangeRefused`` on malformed shapes or unknown entries/states.
- ``inherit_round`` gives a revision that names no round its parent's (pages and states still drawn),
  plus the pages it adds and the pages its explicit changes name outside it.
- ``compute_changes`` returns ``None`` on v1 (``parent_manifest is None``). On v2+, it unions
  validated explicit flags with a deterministic structural diff of ``manifest.json`` (added pages,
  added or relabeled states on existing pages, added options page or added/relabeled options
  directions — zero raw HTML byte hashing). It reads the new build's round against everything the
  parent drew, so a page that only enters or leaves the round is no change. Returns ``None`` when
  the union is empty.
"""

from __future__ import annotations

import re
from typing import Any

from server.design import share_list

MAX_TITLE_CHARS = 120

_BAD_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_WHITESPACE = re.compile(r"[\s\u2028\u2029]+")
_ALLOWED_CHANGE_KEYS = frozenset({"pages", "states"})


class ChangeRefused(ValueError):
    """Raised when a build's title or explicit change metadata violates the publish contract (422)."""


def normalize_title(raw: Any) -> str | None:
    """Validate and normalize a round title, or return ``None`` when absent/blank."""

    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ChangeRefused("title must be a string")
    if _BAD_CONTROL.search(raw):
        raise ChangeRefused("title must not contain control characters")
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in raw):
        raise ChangeRefused("title contains invalid Unicode characters")
    collapsed = _WHITESPACE.sub(" ", raw).strip()
    if not collapsed:
        return None
    if len(collapsed) > MAX_TITLE_CHARS:
        raise ChangeRefused(f"title must be at most {MAX_TITLE_CHARS} characters")
    return collapsed


def resolve_title(query_title: Any, manifest: Any, parent_title: str | None) -> str | None:
    """Resolve a publish's title: ``?title=`` > ``manifest.round.title`` > ``parent_title`` > ``None``."""

    from_query = normalize_title(query_title)
    round_ = manifest.get("round") if isinstance(manifest, dict) else None
    raw_round_title = round_.get("title") if isinstance(round_, dict) else None
    from_manifest = normalize_title(raw_round_title)
    if from_query is not None:
        return from_query
    if from_manifest is not None:
        return from_manifest
    return parent_title


def _effective_scope(manifest: Any) -> tuple[list[dict[str, Any]], dict[str, Any] | None, bool]:
    """Return ``(pages, options, is_round)`` for a build's effective displayed scope.

    When a valid round is present (``share_list.round_pages(manifest) is not None``), scopes
    to the round's kept pages (in review order) and ``options`` only when ``options["entry"]``
    is named by ``manifest.round.pages``. Otherwise returns all kept manifest pages and options.
    """

    pages, options, round_names = share_list.listed(manifest)
    r_pages = share_list.round_pages(manifest)
    if r_pages is not None:
        eff_options = (
            options
            if (options is not None and round_names is not None and options["entry"] in round_names)
            else None
        )
        return r_pages, eff_options, True
    return pages, options, False


def validate_explicit_changes(raw: Any, manifest: Any) -> dict[str, Any] | None:
    """Validate ``manifest.round.changes`` against the build's effective displayed scope.

    When a valid round is present, only entries in the round's pages (and ``options.entry`` when
    named by the round) are accepted; out-of-round entries raise ``ChangeRefused``.
    Returns a normalized ``{"pages": [...], "states": {...}}`` dict when non-empty, or ``None``
    when absent/empty. Raises ``ChangeRefused`` on malformed shapes or unknown/out-of-round entries/states.
    """

    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ChangeRefused("round.changes must be an object")
    unknown_keys = sorted(str(k) for k in raw if k not in _ALLOWED_CHANGE_KEYS)
    if unknown_keys:
        raise ChangeRefused(f"round.changes has unknown key(s): {', '.join(unknown_keys)}")

    pages, options, is_round = _effective_scope(manifest)
    page_states: dict[str, set[str]] = {p["entry"]: {key for key, _ in p["states"]} for p in pages}
    known_entries: set[str] = set(page_states)
    if options is not None:
        known_entries.add(options["entry"])

    all_pages, all_options, _ = share_list.listed(manifest) if is_round else (pages, options, None)
    all_page_entries: set[str] = {p["entry"] for p in all_pages}
    all_entries: set[str] = set(all_page_entries)
    if all_options is not None:
        all_entries.add(all_options["entry"])

    pages_out: list[str] = []
    seen_pages: set[str] = set()
    raw_pages = raw.get("pages")
    if raw_pages is not None:
        if not isinstance(raw_pages, list) or not all(isinstance(e, str) for e in raw_pages):
            raise ChangeRefused("round.changes.pages must be a list of page entries")
        for entry in raw_pages:
            if entry not in known_entries:
                if is_round and entry in all_entries:
                    raise ChangeRefused(f"round.changes.pages names a page outside this round: {entry}")
                raise ChangeRefused(f"round.changes.pages names an unknown page: {entry}")
            if entry not in seen_pages:
                seen_pages.add(entry)
                pages_out.append(entry)

    states_out: dict[str, list[str]] = {}
    raw_states = raw.get("states")
    if raw_states is not None:
        if not isinstance(raw_states, dict):
            raise ChangeRefused("round.changes.states must be an object mapping page entries to state keys")
        for entry, keys in raw_states.items():
            if not isinstance(entry, str) or entry not in page_states:
                if is_round and isinstance(entry, str) and entry in all_page_entries:
                    raise ChangeRefused(f"round.changes.states names a page outside this round: {entry}")
                raise ChangeRefused(f"round.changes.states names an unknown page: {entry}")
            if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
                raise ChangeRefused(f"round.changes.states[{entry!r}] must be a list of state keys")
            deduped: list[str] = []
            seen_keys: set[str] = set()
            valid_keys = page_states[entry]
            for key in keys:
                if key not in valid_keys:
                    raise ChangeRefused(f"round.changes.states[{entry!r}] names an unknown state: {key}")
                if key not in seen_keys:
                    seen_keys.add(key)
                    deduped.append(key)
            if deduped:
                states_out[entry] = deduped
                if entry not in seen_pages:
                    seen_pages.add(entry)
                    pages_out.append(entry)

    if not pages_out and not states_out:
        return None
    return {"pages": pages_out, "states": states_out}


def inherit_round(manifest: Any, parent_manifest: Any | None) -> Any:
    """``manifest`` with its parent's round when it names none of its own, else ``manifest`` itself.

    The inherited pages keep the parent's review order and drop what the new build no longer draws;
    pages that ``round.changes`` names outside them, then pages the parent never drew, follow, the
    options page last: what a version adds is never left out unseen. A page whose states
    the parent's round named keeps those it still has, then takes the ones this version adds or names
    changed, so the next version's round holds them too. The build's own ``round.title`` and
    ``round.changes`` stay. A malformed ``round.changes`` is left for ``validate_explicit_changes`` to
    refuse.
    """

    if parent_manifest is None or not isinstance(manifest, dict):
        return manifest
    pages, options, names = share_list.listed(manifest)
    if names is not None or share_list.round_pages(parent_manifest) is None:
        return manifest
    states_of = {p["entry"]: [key for key, _ in p["states"]] for p in pages}
    drawn = set(states_of) | ({options["entry"]} if options is not None else set())
    kept = [e for e in share_list.listed(parent_manifest)[2] or [] if e in drawn]
    if not kept:
        return manifest

    own = manifest.get("round") if isinstance(manifest.get("round"), dict) else {}
    changes = own.get("changes") if isinstance(own.get("changes"), dict) else {}
    changed_states = changes["states"] if isinstance(changes.get("states"), dict) else {}
    named = [*(changes["pages"] if isinstance(changes.get("pages"), list) else []), *changed_states]
    old_pages, old_options, _ = share_list.listed(parent_manifest)
    had = {p["entry"]: {key for key, _ in p["states"]} for p in old_pages}
    added = [e for e in states_of if e not in had]
    if options is not None and old_options is None:
        added.append(options["entry"])
    entries = list(dict.fromkeys([*kept, *(e for e in named if isinstance(e, str) and e in drawn), *added]))
    if options is not None and options["entry"] in entries:
        entries.remove(options["entry"])
        entries.append(options["entry"])

    parent_states = parent_manifest["round"].get("states")
    states: dict[str, list[str]] = {}
    for e, raw in (parent_states if isinstance(parent_states, dict) else {}).items():
        if e not in kept or e not in states_of or not isinstance(raw, list):
            continue
        flagged = changed_states.get(e)
        fresh = [k for k in states_of[e] if k not in had.get(e, ())]
        keys = [
            k
            for k in dict.fromkeys(
                k for k in [*raw, *(flagged if isinstance(flagged, list) else []), *fresh] if isinstance(k, str)
            )
            if k in states_of[e]
        ]
        if keys:
            states[e] = keys
    round_ = {k: v for k, v in own.items() if k != "states"}
    return {**manifest, "round": {**round_, "pages": entries, **({"states": states} if states else {})}}


def _option_directions(manifest: Any) -> dict[str, tuple[str, str]]:
    """Map kept option direction ``key`` → ``(label, entry)`` using the same rules as ``share_list``."""

    if not isinstance(manifest, dict):
        return {}
    options = manifest.get("options")
    if not isinstance(options, dict) or not share_list._listed(options.get("entry")):
        return {}
    raw = options.get("directions")
    out: dict[str, tuple[str, str]] = {}
    for d in raw if isinstance(raw, list) else []:
        if (
            isinstance(d, dict)
            and isinstance(d.get("key"), str)
            and isinstance(d.get("label"), str)
            and share_list._listed(d.get("entry"))
        ):
            out[d["key"]] = (d["label"], d["entry"])
    return out


def compute_changes(
    new_manifest: Any,
    parent_manifest: Any | None,
    explicit: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Compute per-version ``DesignChanges`` for a publish.

    Always returns ``None`` on v1 (``parent_manifest is None``). On v2+, unions validated
    ``explicit`` flags with deterministic ``manifest.json`` structural diff of the new build's
    effective scope against every page the parent drew, inside its round or not:
    1. Added pages (present in ``new_manifest``, absent in ``parent_manifest``).
    2. Added or relabeled states on pages present in both manifests; a page flagged with no state
       of its own changed whole, so none is named for it.
    3. Added options page or added/relabeled options directions.

    Returns ``None`` when the resulting change set is empty.
    """

    if parent_manifest is None:
        return None

    new_pages, new_options, _ = _effective_scope(new_manifest)
    old_pages, old_options, _ = share_list.listed(parent_manifest)

    old_by_entry = {p["entry"]: p for p in old_pages}
    new_page_entries = {p["entry"] for p in new_pages}
    new_options_entry = new_options["entry"] if new_options is not None else None

    changed_pages: set[str] = set()
    changed_states: dict[str, list[str]] = {}

    def _add_state(entry: str, key: str) -> None:
        changed_pages.add(entry)
        bucket = changed_states.setdefault(entry, [])
        if key not in bucket:
            bucket.append(key)

    # 1. Explicit flags (already validated against new_manifest's effective scope).
    whole: set[str] = set()
    if isinstance(explicit, dict):
        named = explicit.get("states") or {}
        whole = {entry for entry in explicit.get("pages") or [] if not named.get(entry)}
        for entry in explicit.get("pages") or []:
            if entry in new_page_entries or entry == new_options_entry:
                changed_pages.add(entry)
        for entry, keys in (explicit.get("states") or {}).items():
            if entry in new_page_entries and keys:
                for key in keys:
                    _add_state(entry, key)

    # 2. Structural diff on effective pages and their states.
    for page in new_pages:
        entry = page["entry"]
        old_page = old_by_entry.get(entry)
        if old_page is None:
            changed_pages.add(entry)
            continue
        if entry in whole:
            continue
        old_states = {key: label for key, label in old_page["states"]}
        for key, label in page["states"]:
            if key not in old_states or old_states[key] != label:
                _add_state(entry, key)

    # 3. Structural diff on effective options and directions.
    if new_options is not None:
        if old_options is None or old_options["entry"] != new_options["entry"]:
            changed_pages.add(new_options["entry"])
        else:
            old_dirs = _option_directions(parent_manifest)
            new_dirs = _option_directions(new_manifest)
            for key, pair in new_dirs.items():
                if key not in old_dirs or old_dirs[key] != pair:
                    changed_pages.add(new_options["entry"])
                    break

    if not changed_pages:
        return None

    # Canonical ordering: effective pages (review order for rounds, manifest order otherwise), options last.
    order: list[str] = []
    seen: set[str] = set()
    for page in new_pages:
        entry = page["entry"]
        if entry != new_options_entry and entry not in seen:
            seen.add(entry)
            order.append(entry)
    if new_options_entry is not None and new_options_entry not in seen:
        seen.add(new_options_entry)
        order.append(new_options_entry)

    ordered_pages = [entry for entry in order if entry in changed_pages]
    if not ordered_pages:
        return None

    ordered_states = {
        entry: changed_states[entry]
        for entry in ordered_pages
        if entry in changed_states and changed_states[entry]
    }
    return {"pages": ordered_pages, "states": ordered_states}
