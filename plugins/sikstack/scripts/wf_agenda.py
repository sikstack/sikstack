"""The agenda (agenda, agenda-*): agendas, each agenda's items (0.6.0: an entry file is an item, open, done or
dismissed), Proposed, the split and the merge, the dashboard beside backlog.md in works/, and agenda-fold, the one carry of an
older install's deferred jobs onto the agenda (retired in 0.3.0). This module is its base: the accessors, the stamp
rule, read and sort, the links and the entries. The rest sits in flat siblings, each importing of the agenda only the
siblings below it (wf_agenda lowest; then wf_agenda_links, wf_agenda_cmds, wf_agenda_items, wf_agenda_parsers).
Imports only the store's modules and wf_cold."""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timedelta, timezone

from wf_store import shown
from wf_model import AGENDA, AGENDA_SHOWN, AGENDA_STATUSES, ARCHIVED, ID_TOKEN_ALPHABET, ID_TOKEN_PATTERN, read_json
from wf_stamp import write_json
from wf_ids import agenda_folder_ids, id_sort_key, phase_dirs
from wf_cold import archived_phase_files as cold_archived_phase_files


# The agenda's read side (P66 F4): agenda.json, its entries, and the `agenda` key of a phase.json, are hand-
# editable, so any JSON value can sit in any field (a half-resolved merge, a sync, a person). Every reader takes a
# field through one of the accessors below, which never raise and read a value of the wrong type as absent (None):
# a list or an object is unhashable, an int past the float range overflows `float()`, a bool is an int. They never
# rewrite the file; validate (validate_agenda) is what names each wrong value.
def _agenda_order(item):
    """An item's `order` as a finite float, or None (unset, a bool, not a number, NaN, an infinity, or an int too
    large for a float)."""
    value = item.get("order")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        value = float(value)
    except OverflowError:
        return None
    return value if value == value and abs(value) != float("inf") else None


def _agenda_status(item):
    """An item's stored status when it is one of AGENDA_STATUSES, else None (never the raw value)."""
    value = item.get("status")
    return value if isinstance(value, str) and value in AGENDA_STATUSES else None


def _agenda_str(item, key):
    """A text field (`title`, `note`, `outcome`, `reason`, `created_at`, `changed_at`, `id`) when it is a string,
    else None."""
    value = item.get(key)
    return value if isinstance(value, str) else None


def _agenda_link_value(data):
    """A phase's agenda link: the item id when `agenda` holds a non-empty string, else None."""
    value = data.get("agenda")
    return value if isinstance(value, str) and value else None


def _agenda_link_shown(value) -> str:
    """A stored link for a one-line refusal (P66 F8): as stored when it is a short one-line string (every id), else
    bounded and escaped (`_agenda_value_text`), so a hand-edited value never breaks or floods the line."""
    if isinstance(value, str) and value and len(value) <= 80 and len(value.splitlines()) == 1:
        return value
    return _agenda_value_text(value)


def _agenda_order_stored(item):
    """`order` as stored, for a generated view: the stored number when `_agenda_order` reads one, else None."""
    return item.get("order") if _agenda_order(item) is not None else None


# The agenda's one stamp rule (P66 F7): `created_at` and `changed_at` are written by the engine (now_iso) and,
# next, by the web and the sync (JavaScript's toISOString writes `...Z`), so the forms a stamp may take are the
# engine's rule, parsed here by the engine itself -- never `datetime.fromisoformat`, whose accepted forms widened
# at Python 3.11 (3.9 and 3.10 refuse `Z`). The form: a real date and time, an optional fraction of 1-9 digits
# (past microseconds dropped, never rounded up), and a REQUIRED offset, `Z` or `+HH:MM`/`-HH:MM` (at most 23:59).
# A stamp with no offset is refused: the instant it names would depend on the reading machine's zone. ASCII digits
# only (`\d` would take any Unicode digit). Validate (validate_agenda) and the listing order (agenda_sorted) both
# read through `_agenda_instant`, so their answer is the same on every Python and in every zone and locale.
AGENDA_STAMP_FORM = "YYYY-MM-DDTHH:MM:SS, an optional .fraction, then Z or +HH:MM/-HH:MM (2026-11-17T10:00:00Z)"
AGENDA_STAMP_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})"
                             r"(?:\.([0-9]{1,9}))?(Z|[+-][0-9]{2}:[0-9]{2})?")
_AGENDA_EPOCH = datetime(1970, 1, 1)


def _agenda_instant(value):
    """A stored agenda stamp as a POSIX time (float seconds), or None when it is not in AGENDA_STAMP_FORM: not a
    string, no offset, a date or time that does not exist, an offset past 23:59. Pure arithmetic on the parsed
    fields (no platform time call), and one division of a whole number of microseconds, so two spellings of one
    instant give the same float."""
    match = AGENDA_STAMP_RE.fullmatch(value) if isinstance(value, str) else None
    if match is None or match.group(8) is None:
        return None
    year, month, day, hour, minute, second = (int(part) for part in match.group(1, 2, 3, 4, 5, 6))
    micro = int((match.group(7) or "").ljust(6, "0")[:6])
    zone = match.group(8)
    offset = 0
    if zone != "Z":
        hours, minutes = int(zone[1:3]), int(zone[4:6])
        if hours > 23 or minutes > 59:
            return None
        offset = (hours * 60 + minutes) * (-1 if zone[0] == "-" else 1)
    try:
        local = datetime(year, month, day, hour, minute, second, micro)
    except ValueError:
        return None  # month 13, February 30, hour 24, second 60, year 0
    return ((local - _AGENDA_EPOCH) - timedelta(minutes=offset)).total_seconds()


def _agenda_stamp_problem(value):
    """Why a stored `created_at`/`changed_at` value is not an agenda stamp (the text after the key in validate's
    line), or None when `_agenda_instant` reads it."""
    if _agenda_instant(value) is not None:
        return None
    got = _agenda_value_text(value)
    if isinstance(value, str) and _agenda_instant(value + "Z") is not None:
        return f"has no UTC offset, so the instant it names depends on the reading machine's time zone: write {AGENDA_STAMP_FORM}, got {got}"
    return f"must be a date-time string {AGENDA_STAMP_FORM}, got {got}"


def _agenda_changed(item) -> tuple:
    """An item's `changed_at` as a sort key, newest last: `(True, POSIX time)` when `_agenda_instant` reads it, so
    stamps of different offsets compare by the instant they name, else `(False, 0.0)`, which a newest-first
    (reverse) sort puts after every readable stamp, whatever its year."""
    instant = _agenda_instant(_agenda_str(item, "changed_at"))
    return (False, 0.0) if instant is None else (True, instant)


def _agenda_proposed(item) -> bool:
    """True when the agenda reads Proposed: stored `open` and carrying a `proposed` value (an agent opened it, or
    someone proposed it back, and no one has accepted it yet), or stored `deferred` by an older engine (0.6.0 retired
    Deferred; such a record reads Proposed and is never rewritten by a read). Its `order` is kept a number only so an
    older engine's validate still passes."""
    status = _agenda_status(item)
    return status == "deferred" or (status == "open" and item.get("proposed") is not None)


def _agenda_status_read(item):
    """The stored status as the views give it: an older `deferred` reads `open` (with shown_status Proposed), so no
    generated file and no listing names Deferred; any other value as `_agenda_status` reads it."""
    status = _agenda_status(item)
    return "open" if status == "deferred" else status


def agenda_sorted(items) -> list:
    """The ONE listing order of agendas: Proposed first (an older stored `deferred` too), by id; then the open part
    (stored `open`, so In progress too) by `order`, a tie broken by id (`id_sort_key`); then Solved and Dropped
    together, newest first by `changed_at`, a tie by id. An agenda whose order is unset sorts after the ordered open
    ones, and one of an unknown status last, by id."""
    by_id = sorted(items, key=lambda d: id_sort_key(d.get("id")))
    inf = float("inf")
    proposed = [d for d in by_id if _agenda_proposed(d)]
    open_part = sorted((d for d in by_id if _agenda_status(d) == "open" and not _agenda_proposed(d)),
                       key=lambda d: inf if _agenda_order(d) is None else _agenda_order(d))
    # reverse=True keeps a stable sort stable: agendas of one changed_at stay in id order
    ended = sorted((d for d in by_id if _agenda_status(d) in ("solved", "dropped")), key=_agenda_changed, reverse=True)
    return proposed + open_part + ended + [d for d in by_id if _agenda_status(d) is None]


def agenda_read_all(strict: bool = False) -> tuple:
    """`(items, problems)`: every readable agenda item, `works/agenda/<AID>/agenda.json`, as dicts in the listing
    order (`agenda_sorted`), its `id` set from the folder name (the folder name is the item's id); and one
    `(folder, why)` per folder holding no readable item (no agenda.json, not readable JSON, not a JSON object), in
    folder order. Lenient by default: a rebuild runs inside almost every command, so one bad item never stops it
    (validate reports it). `strict` (the agenda commands) refuses an unreadable agenda.json in one line instead."""
    items, problems = [], []
    for aid in sorted(agenda_folder_ids()):
        path = AGENDA / aid / "agenda.json"
        if not path.is_file():
            problems.append((AGENDA / aid, "has no agenda.json"))
            continue
        try:
            data = read_json(path)
        except (OSError, ValueError) as exc:
            if strict:
                raise SystemExit(f"{shown(path)} is not readable JSON ({exc.__class__.__name__}): {_agenda_unreadable_fix(aid)}")
            problems.append((AGENDA / aid, f"agenda.json is not readable JSON ({exc.__class__.__name__})"))
            continue
        if not isinstance(data, dict):
            if strict:
                raise SystemExit(f"{shown(path)} is not a JSON object: {_agenda_unreadable_fix(aid)}")
            problems.append((AGENDA / aid, "agenda.json is not a JSON object"))
            continue
        data["id"] = aid
        items.append(data)
    return agenda_sorted(items), problems


def _agenda_unreadable_fix(aid: str) -> str:
    """The fix in the strict read's refusal (P66 F8): every agenda command reads every item first, agenda-delete
    included, so the way out is a hand edit or removing the folder, never another agenda command."""
    return f"fix it by hand, or remove its folder {shown(AGENDA / aid)} (every agenda command, agenda-delete too, reads it first)"


def agenda_items() -> list:
    """Every agenda item for the agenda commands (`agenda_read_all`, strict): a folder without agenda.json is
    skipped; one whose agenda.json is not a JSON object is refused in one line."""
    return agenda_read_all(strict=True)[0]


def _archived_status(data: dict) -> str:
    """How an archived phase reads on its agenda: "done" only after a review passed; one archived without (`phase archive
    --force`) reads as what it was, and never "done"."""
    review = data.get("review")
    if isinstance(review, dict) and review.get("status") == "pass":
        return "done"
    return "archived while still planned" if data.get("status") == "planned" else "archived, not finished"


# Agenda links (P66 D4): a phase's phase.json may hold ONE item id, `"agenda": "<AID>"`. The key is present only
# while linked (an unlinked phase has none, and unlinking removes it), so a phase made without --agenda is written
# exactly as before. An item's phases are never stored on the item: `agenda_links` derives them. Writers of a
# link: phase new --agenda, agenda-link, agenda-unlink, agenda-merge (moves), agenda-delete (clears).
def _agenda_link_holders(skipped=None) -> list:
    """Every phase that can hold an agenda link, one dict each: `kind` ("phase"), `id`, `path` (its phase.json),
    `place` ("active" | "archived"), `status` (an archived phase's by `_archived_status`), `agenda` (the link,
    `_agenda_link_value`: None unless a non-empty string), `value` (the raw `.get("agenda")`, for validate only)
    and `linked` (the key is present, whatever its value). Active phases in selection order (`phase_dirs`, the
    backlog's), then archived ones in archive order (the folder name starts with the archive stamp). An archived
    phase.json that does not read as a JSON object is skipped, never fatal; its path goes into `skipped` when the
    caller passes a list (validate reports it). A linked checkout's evicted archive is read through the cache
    (wf_cold), so its link still counts; its `path` stays the file's own place."""
    holders = []
    for pdir in phase_dirs():
        data = read_json(pdir / "phase.json")
        holders.append({"kind": "phase", "id": pdir.name, "path": pdir / "phase.json", "place": "active",
                        "status": data.get("status"), "agenda": _agenda_link_value(data), "value": data.get("agenda"),
                        "linked": "agenda" in data})
    for name, readable in cold_archived_phase_files():
        adir = ARCHIVED / name
        try:
            data = read_json(readable) if readable is not None else None
        except (OSError, ValueError):
            data = None
        if isinstance(data, dict):
            holders.append({"kind": "phase", "id": str(data.get("id") or adir.name), "path": adir / "phase.json",
                            "place": "archived", "status": _archived_status(data), "agenda": _agenda_link_value(data),
                            "value": data.get("agenda"), "linked": "agenda" in data})
        elif skipped is not None and readable is not None:
            skipped.append(adir / "phase.json")
    return holders


def agenda_links(holders=None) -> dict:
    """The derived side of every item's links, at once: `{AID: {"phases": [holder...]}}` (`_agenda_link_holders`'
    dicts, in its order). An item no phase names is absent. Keyed by the id the link holds, so a link to a
    deleted item shows here too (validate's to report)."""
    links = {}
    for holder in _agenda_link_holders() if holders is None else holders:
        aid = holder["agenda"]
        if isinstance(aid, str) and aid:
            links.setdefault(aid, {"phases": []})["phases"].append(holder)
    return links


def agenda_item_links(item, links=None) -> dict:
    """One item's `{"phases": [...]}` from `links` (`agenda_links`; read now when None)."""
    links = agenda_links() if links is None else links
    return links.get(item.get("id"), {"phases": []})


def agenda_shown_status(item, links=None) -> str:
    """The signed word for an agenda's status (AGENDA_SHOWN). Open, Solved and Dropped map to their words; Proposed
    and In progress are derived: Proposed while it carries `proposed` or is an older stored `deferred`
    (`_agenda_proposed`), else In progress (D2; frame F37, F301) for a stored `open` with at least one linked active
    phase that is not `done` (a `planned` one counts; an archived one, finished or not, runs no more). Solved and
    Dropped never read either.
    `links` is `agenda_links()` when the caller holds it (a listing); else it is read for this one agenda."""
    status = _agenda_status(item)
    if status is None:  # an unusable stored value: shown as it is, for validate and the operator to fix
        return str(item.get("status"))
    if _agenda_proposed(item):
        status = "proposed"
    elif status == "open" and any(phase["place"] == "active" and phase["status"] != "done"
                                  for phase in agenda_item_links(item, links)["phases"]):
        status = "in_progress"
    return AGENDA_SHOWN[status]


def agenda_counts_line(item_links: dict, thread=(0, None, 0)) -> str:
    """The signed row's counts (frame F43's end cell): `1 of 4 phases done, 3 items, 2 open`, either part alone, or
    "" when the agenda has neither. `thread` is `agenda_thread_summary`'s `(count, latest, open)`."""
    phases, parts = item_links["phases"], []
    if phases:
        done = sum(1 for phase in phases if phase["status"] == "done")
        parts.append(f"{done} of {len(phases)} phase{'s' if len(phases) != 1 else ''} done")
    if thread[0]:
        parts.append(f"{_plural(thread[0], 'item')}, {thread[2]} open")
    return ", ".join(parts)


# An agenda's items (P72's thread; items since 0.6.0): one JSON file per item under works/agenda/<AID>/entries/,
# written whole when it is added (agenda-item add, agenda-fold), moved whole (agenda-merge, agenda-split), rewritten
# only by an item command naming it (its state) and removed only by agenda-item delete: two writers adding to one
# agenda never touch one path, so git merges them clean and the store never conflicts (each put is its own path).
# Adding an item never rewrites agenda.json either, whose changed_at would collide again; a view derives the
# agenda's latest activity from its newest item. The file name is the item's id and time, so name order is time
# order: `<YYYYMMDD>T<HHMMSS>.<micro>Z-<4 symbols>.json`: the UTC second of its `created_at` (which, like every
# engine stamp, keeps no fraction), the microsecond it was written in that second, and a random tail (v73's
# alphabet) that keeps two writers in one microsecond apart and that no other item of its agenda holds. Its keys
# (ENTRY_KEYS) are all required; any other key is kept (the fold's `job`, an object; the state keys below).
ENTRY_KINDS = ("note", "issue", "feedback", "question", "decision", "task")
ENTRY_KEYS = ("kind", "author", "source", "created_at", "body")
ENTRY_NAME_RE = re.compile(rf"([0-9]{{8}}T[0-9]{{6}})\.[0-9]{{6}}Z-{ID_TOKEN_PATTERN}\.json")
ENTRY_NAME_FORM = "<YYYYMMDD>T<HHMMSS>.<6 digits>Z-<4 symbols>.json, the UTC second of its created_at"
# An author or a source is one line by `str.splitlines()`, as a title is: ENTRY_ONE_LINE leaves out every character
# it breaks on, not only \r and \n. The author's lookahead holds its whole length to 120.
ENTRY_ONE_LINE = r"[^\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]"
ENTRY_AUTHOR_RE = re.compile(rf"(?=.{{1,120}}\Z)(?:person|agent):[^\s:]{ENTRY_ONE_LINE}*", re.DOTALL)
ENTRY_AUTHOR_FORM = "person:<name> or agent:<name> (agent:claude-opus-5-5), one line of at most 120 characters"
ENTRY_SOURCE_RE = re.compile(rf"[a-z][a-z0-9-]{{0,19}}:[^\s]{ENTRY_ONE_LINE}{{0,298}}")
ENTRY_SOURCE_FORM = ("<kind>:<ref> (phase:P7-k2, slice:P7-k2.S1, feedback:<id>, pr:<url>), one line of at most 320"
                     " characters")
ENTRY_UNFOLDED = "agenda-fold"  # the command validate names while works/deferred/ is left


# An agenda's items (0.6.0): each entry file is an item, open until someone deals with it. Its state is three
# optional keys on the file itself -- `state` (ENTRY_STATES), `state_by` (an author) and `state_at` (a stamp) --
# absent meaning open, so every file an older engine wrote reads open and is never rewritten by a read or by
# `check`. An item command rewrites only the files it names (an older engine's validate keeps unknown keys).
# An item is typed as `<agenda>/<tail>`: the agenda in any brief form and the 4 symbols that end its file name
# (`A7-m3/hnj0`, as agenda-show prints it), or its full file name. A new item takes a tail its agenda does not
# hold, so a tail names one item until a merge brings two; then the full name is asked for.
ENTRY_STATES = ("open", "done", "dismissed")
ITEM_REF_FORM = ("<agenda>/<tail> (A7-m3/hnj0, the agenda in any brief form and the 4 symbols agenda-show prints) or the"
                 " item's full file name")
ITEM_SOLVED_OUTCOME = "all items dealt with: {done} done, {dismissed} dismissed"
ITEM_DROPPED_REASON = "every item dismissed or deleted"


def entry_state(data) -> str:
    """An item's state: its stored `state` when it is one of ENTRY_STATES, else open (absent, an unreadable file,
    or a value validate names): an item is closed only by a state the engine reads."""
    value = data.get("state") if isinstance(data, dict) else None
    return value if isinstance(value, str) and value in ENTRY_STATES else "open"


def entry_tail(name: str):
    """The 4 symbols that end an entry file name (`hnj0`), or None for a name off ENTRY_NAME_RE."""
    return name[-9:-5] if ENTRY_NAME_RE.fullmatch(name) else None


def entry_ref(aid: str, name: str) -> str:
    """The reference an item is typed by: `<agenda>/<tail>`, or `<agenda>/<file name>` for a name off the form."""
    tail = entry_tail(name)
    return f"{aid}/{tail}" if tail else f"{aid}/{name}"


def _entry_value(raw, pattern, form: str, flag: str) -> str:
    """`--author` or `--source` as stored (stripped), or the one-line refusal naming its form."""
    text = raw.strip() if isinstance(raw, str) else ""
    if not pattern.fullmatch(text):
        raise SystemExit(f"{flag} must be {form}, got {_agenda_value_text(raw)}")
    return text


def agenda_entries(aid: str) -> list:
    """`[(name, data)]`: the agenda's item files in name (so time) order, `data` None when the file is not a
    readable JSON object. Hidden files (a write's temporary) and folders are skipped here; validate names the
    folders."""
    folder = AGENDA / aid / "entries"
    found = []
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        if path.name.startswith(".") or not path.is_file():
            continue
        try:
            data = read_json(path)
        except (OSError, ValueError):
            data = None
        found.append((path.name, data if isinstance(data, dict) else None))
    return found


def agenda_thread_summary(aid: str) -> tuple:
    """`(count, latest, open)`: how many items the agenda holds, its newest readable item's `created_at` as stored
    (None when it has none), and how many of them are open (`entry_state`)."""
    entries = agenda_entries(aid)
    latest = next((data.get("created_at") for _name, data in reversed(entries)
                   if data is not None and _agenda_instant(data.get("created_at")) is not None), None)
    return len(entries), latest, sum(1 for _name, data in entries if entry_state(data) == "open")


def _entry_problems(name: str, data) -> list:
    """What is wrong with one entry file (each a validate line's tail), or []."""
    problems = []
    match = ENTRY_NAME_RE.fullmatch(name)
    if match is None:
        problems.append(f"its file name is not {ENTRY_NAME_FORM}")
    if data is None:
        return problems + ["is not a readable JSON object"]
    missing = [key for key in ENTRY_KEYS if key not in data]
    if missing:
        problems.append(f"missing key{'s' if len(missing) != 1 else ''} {', '.join(missing)}")
    if "kind" in data and data["kind"] not in ENTRY_KINDS:
        problems.append(f"kind {_agenda_value_text(data['kind'])} is not one of {', '.join(ENTRY_KINDS)}")
    for key, pattern, form in (("author", ENTRY_AUTHOR_RE, ENTRY_AUTHOR_FORM), ("source", ENTRY_SOURCE_RE, ENTRY_SOURCE_FORM)):
        value = data.get(key)
        if key in data and not (isinstance(value, str) and value == value.strip() and pattern.fullmatch(value)):
            problems.append(f"{key} must be {form}, got {_agenda_value_text(value)}")
    if "created_at" in data:
        stamp_problem = _agenda_stamp_problem(data["created_at"])
        if stamp_problem:
            problems.append(f"created_at {stamp_problem}")
        elif _entry_second(data["created_at"]) is None:
            problems.append(f"created_at {data['created_at']} names an instant outside the years 0001-9999 in UTC, so no "
                            "entry file name can hold its second")
        elif match is not None and _entry_second(data["created_at"]) != match.group(1):
            problems.append(f"its file name's second {match.group(1)} is not its created_at {data['created_at']} in UTC, "
                            "so name order would not be time order")
    if "body" in data and not (isinstance(data["body"], str) and data["body"].strip()):
        problems.append(f"body must be a non-empty string, got {_agenda_value_text(data['body'])}")
    if data.get("job") is not None and not isinstance(data.get("job"), dict):
        problems.append(f"job must be an object, got {_agenda_value_text(data.get('job'))}")
    state = data.get("state")
    if "state" in data and not (isinstance(state, str) and state in ENTRY_STATES):
        problems.append(f"state {_agenda_value_text(state)} is not one of {', '.join(ENTRY_STATES)}")
    if "state_by" in data and not (isinstance(data["state_by"], str) and ENTRY_AUTHOR_RE.fullmatch(data["state_by"])):
        problems.append(f"state_by must be {ENTRY_AUTHOR_FORM}, got {_agenda_value_text(data['state_by'])}")
    if "state_at" in data and _agenda_stamp_problem(data["state_at"]):
        problems.append(f"state_at {_agenda_stamp_problem(data['state_at'])}")
    if "state" in data and not ("state_by" in data and "state_at" in data):
        problems.append("state is set without state_by and state_at (who changed it, and when)")
    return problems


def _entry_second(stamp: str):
    """The UTC second of a stamp `_agenda_instant` reads, as an entry name's time (`20261124T011500`), or None when
    that second falls outside the years 0001-9999 (`9999-12-31T23:59:59-01:00`): pure arithmetic, never raising."""
    try:
        return (_AGENDA_EPOCH + timedelta(seconds=int(_agenda_instant(stamp) // 1))).strftime("%Y%m%dT%H%M%S")
    except (OverflowError, ValueError):
        return None


def _entry_write(aid: str, kind: str, author: str, source: str, body: str, stamp: str, extra=None) -> str:
    """Write one new item file into the agenda and return its name; nothing else is written. `stamp` is its
    created_at (now_iso, taken by the caller); the name's microsecond is the clock's now when it is still in that
    second, else the second's last one; its tail is one no item of the agenda holds, so `<agenda>/<tail>` names it."""
    folder, second, now = AGENDA / aid / "entries", _entry_second(stamp), datetime.now(timezone.utc)
    micro = now.microsecond if now.strftime("%Y%m%dT%H%M%S") == second else 999999
    held = {entry_tail(name) for name, _data in agenda_entries(aid)}
    while True:
        tail = "".join(secrets.choice(ID_TOKEN_ALPHABET) for _ in range(4))
        name = f"{second}.{micro:06d}Z-{tail}.json"
        if tail not in held and not (folder / name).exists():
            break
    write_json(folder / name, {"kind": kind, "author": author, "source": source, "created_at": stamp, "body": body,
                               **(extra or {})})
    return name


def _agenda_value_text(value, json_form: bool = False) -> str:
    """A stored value for a validate line, at most 80 characters: its repr (its JSON with `json_form`)."""
    try:
        text = json.dumps(value, ensure_ascii=False) if json_form else repr(value)
    except (TypeError, ValueError):
        text = object.__repr__(value)
    return text if len(text) <= 80 else text[:77] + "..."


def _agenda_named(ids) -> tuple:
    """`(named, all)`: the agendas `ids` names, once each in the order typed, and every agenda (listing order).
    Refused at the first id that names no agenda."""
    every = agenda_items()
    by_id = {item["id"]: item for item in every}
    named = []
    for aid in dict.fromkeys(ids):
        if aid not in by_id:
            raise SystemExit(f"{aid} names no agenda")
        named.append(by_id[aid])
    return named, every


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"
