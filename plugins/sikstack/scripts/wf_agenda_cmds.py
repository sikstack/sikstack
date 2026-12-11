"""The agenda's generated views, `validate_agenda`, and `agenda-add`, `-edit`, `-move`, the status verbs and `-accept`."""
from __future__ import annotations

import json
import re

from wf_store import ROOT, shown, WORKFLOW_CMD
from wf_model import (
    AGENDA, AGENDA_ID_RE, AGENDA_KEYS, AGENDA_SHOWN, AGENDA_TITLE_MAX, AGENDA_TITLE_REFUSAL, AGENDA_WRITTEN, now_iso,
    read_json, RETIRED_GENERATED_FILES, WORKS,
)
from wf_stamp import engine_mutation, write_json, write_text
from wf_ids import agenda_folder_ids, all_active_phases, append_event, clean_cell, mint_id
from wf_select import current_stream
from wf_section import rebuild_index_and_state

from wf_agenda import (
    agenda_counts_line, agenda_entries, _agenda_instant, agenda_item_links, agenda_items, _agenda_link_holders,
    agenda_links, _agenda_named, _agenda_order, _agenda_order_stored, _agenda_proposed, agenda_read_all,
    agenda_shown_status, agenda_sorted, _agenda_stamp_problem, _agenda_status, _agenda_status_read, _agenda_str,
    agenda_thread_summary, _agenda_value_text, ENTRY_AUTHOR_FORM, ENTRY_AUTHOR_RE, _entry_problems, _entry_value,
)
from wf_agenda_links import _agenda_elsewhere_fix, agenda_phase_elsewhere, _validate_unfolded


# The agenda's generated views (P66 D2, D8): `works/agenda.md` beside works/backlog.md (0.8.0; at the root in 0.6.0) and
# works/index.json's `agenda_counts` and `agenda`, both built at every rebuild from `agenda_index` -- the one answer
# the sync and the web read. Each is a pure function of the agenda, item and phase files (no rebuild time in either),
# so a rebuild with nothing changed rewrites the same bytes. An agenda of an unknown stored status is left out of both
# (validate reports it); an older stored `deferred` is given as Proposed, so neither names Deferred.
def agenda_index(items: list, links: dict) -> tuple:
    """`(counts, rows)` for works/index.json: `counts` the five shown statuses (AGENDA_SHOWN's keys) each a number,
    and one row per agenda in the listing order: id, title, status (as stored, an older `deferred` read `open`),
    shown_status (the signed word), order, created_at, changed_at, outcome, reason, proposed (who proposed it and
    when, or null), phases, phases_done, entries (how many items it holds), items_open (how many of them are open)
    and latest_entry (its newest item's created_at, or null); never the note."""
    counts = {key: 0 for key in AGENDA_SHOWN}
    rows = []
    for item in items:
        if _agenda_status(item) is None:
            continue
        own = agenda_item_links(item, links)
        shown_word = agenda_shown_status(item, links)
        entries, latest, opened = agenda_thread_summary(item["id"])
        counts[next(key for key, word in AGENDA_SHOWN.items() if word == shown_word)] += 1
        proposed = item.get("proposed") if _agenda_proposed(item) else None
        rows.append({"id": item["id"], "title": _agenda_str(item, "title"), "status": _agenda_status_read(item),
                     "shown_status": shown_word, "order": _agenda_order_stored(item),
                     "created_at": _agenda_str(item, "created_at"), "changed_at": _agenda_str(item, "changed_at"),
                     "outcome": _agenda_str(item, "outcome"), "reason": _agenda_str(item, "reason"),
                     "proposed": proposed if isinstance(proposed, dict) else None,
                     "phases": [phase["id"] for phase in own["phases"]],
                     "phases_done": sum(1 for phase in own["phases"] if phase["status"] == "done"),
                     "entries": entries, "items_open": opened, "latest_entry": latest})
    return counts, rows


def _agenda_day(stamp) -> str:
    """The day of an ISO stamp as stored (`2026-11-17`), never converted, so the dashboard stays byte-stable."""
    text = str(stamp or "")
    return text[:10] if re.match(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text) else clean_cell(stamp)


def _agenda_thread_cell(row: dict) -> str:
    """A dashboard row's items: `2 of 3 open (2026-11-24)`, how many of its items are open and the newest one's
    day, or `-`."""
    return f"{row['items_open']} of {row['entries']} open ({_agenda_day(row['latest_entry'])})" if row["entries"] else "-"


def rebuild_agenda_dashboard(counts: dict, rows: list, links: dict) -> None:
    """works/agenda.md beside works/backlog.md (0.8.0), written on every rebuild, with no agenda too (the installer
    relies on `rebuild` for it); the root agenda.md and backlog.md an older engine left are removed
    (RETIRED_GENERATED_FILES). The signed parts
    and order (D2, D3; P72): Summary (the five counts), Proposed (by id, waiting for an accept or a drop), Open (Open
    and In progress, in the operator's order), Solved and dropped (newest first); every row with its items (how many
    are open, of how many, and the newest one's day). The note and the items' text are not shown: the detail is the
    agenda's folder (`agenda-show`)."""
    def table(head: str, picked: list, cells) -> list:
        out = [head, "|" + "---|" * head.count(" | ") + "---|"]
        out += [cells(position, row) for position, row in enumerate(picked, 1)] or ["|" + " - |" * (head.count(" | ") + 1)]
        return out

    def links_cell(row: dict) -> str:
        return clean_cell(agenda_counts_line(agenda_item_links(row, links)))

    def proposed_by(row: dict) -> str:
        return clean_cell(row["proposed"].get("by") if isinstance(row["proposed"], dict) else "-")

    pick = lambda test: [row for row in rows if test(row)]  # noqa: E731
    proposed_word = AGENDA_SHOWN["proposed"]
    lines = [
        "# Agenda", "", "> Generated dashboard. Do not put detailed agenda context here; edit each `works/agenda/<AID>/` folder instead.", "",
        "## Summary", "", *(f"- {word}: `{counts.get(key, 0)}`" for key, word in AGENDA_SHOWN.items()), "",
        "## Proposed", "", *table("| ID | Title | Proposed by | Items |", pick(lambda r: r["shown_status"] == proposed_word), lambda i, r:
            f"| `{clean_cell(r['id'])}` | {clean_cell(r['title'])} | {proposed_by(r)} | {_agenda_thread_cell(r)} |"), "",
        "## Open", "", *table("| # | ID | Status | Title | Links | Items |", pick(lambda r: r["status"] == "open" and r["shown_status"] != proposed_word), lambda i, r:
            f"| {i} | `{clean_cell(r['id'])}` | {r['shown_status']} | {clean_cell(r['title'])} | {links_cell(r)} | {_agenda_thread_cell(r)} |"), "",
        "## Solved and dropped", "", *table("| ID | Status | Title | Outcome or reason | Changed | Items |", pick(lambda r: r["status"] in ("solved", "dropped")), lambda i, r:
            f"| `{clean_cell(r['id'])}` | {r['shown_status']} | {clean_cell(r['title'])} | {clean_cell(r['outcome'] if r['status'] == 'solved' else r['reason'])} | {_agenda_day(r['changed_at'])} | {_agenda_thread_cell(r)} |"),
        "",
    ]
    write_text(WORKS / "agenda.md", "\n".join(lines))
    for rel in RETIRED_GENERATED_FILES:
        try:
            if (ROOT / rel).exists():
                engine_mutation(ROOT / rel)
            (ROOT / rel).unlink()
        except FileNotFoundError:
            pass


def validate_agenda(errors: list, warnings: list) -> None:
    """The agenda's checks (P66). ERRORS, each naming the agenda's folder: no readable agenda.json, an `id` other
    than the folder name, a folder name not shaped `A<n>-<tail>`, a missing AGENDA_KEYS key, a stored status
    outside the four it may hold (an older `deferred` passes: it reads Proposed), a title not 1-200 characters on
    one line, `order` not a number on an Open agenda or not null on any other, an outcome off Solved, a reason off
    Dropped, a `proposed` that is not `{by, at}` or sits off an Open agenda; each of its items that is malformed
    (`_entry_problems`: its file name, a missing key, its kind, author, source, stamp, an empty body, or a state,
    state_by or state_at off its form), one line each, and a folder inside `entries/`; an `agenda` value
    on a phase that is not an agenda id (a non-empty string); and open deferred jobs left under works/deferred/,
    which name agenda-fold. WARNINGS (validation still passes): a link naming no agenda (a merge can leave one
    honestly: an agenda deleted on one stream while another stream's phase linked it), with what clears it, an
    archived phase.json too unreadable for agenda-delete to clear a link in, and a works/deferred/ (or deferred.md)
    holding no open job. Every key's TYPE is checked too (P66 F4): `note`, `outcome` and `reason` a string or
    null, `created_at` and `changed_at` stamps `_agenda_instant` reads (AGENDA_STAMP_FORM, an offset required; P66
    F7), `order` a finite number (a bool is not one)."""
    _validate_unfolded(errors, warnings)
    _items, problems = agenda_read_all()
    for folder, why in problems:
        errors.append(f"agenda {shown(folder)}: {why}")
    for aid in sorted(agenda_folder_ids()):
        folder, path = AGENDA / aid, AGENDA / aid / "agenda.json"
        try:
            data = read_json(path)
        except (OSError, ValueError):
            continue  # reported above
        if not isinstance(data, dict):
            continue
        where = f"agenda {shown(folder)}"
        if not AGENDA_ID_RE.fullmatch(aid):
            errors.append(f"{where}: the folder name {aid!r} is not an agenda id shaped A<n>-<tail> (A7-m3)")
        if "id" in data and data.get("id") != aid:
            errors.append(f"{where}: id {_agenda_value_text(data.get('id'))} is not its folder name {aid!r}")
        missing = [key for key in AGENDA_KEYS if key not in data]
        if missing:
            errors.append(f"{where}: missing key{'s' if len(missing) != 1 else ''} {', '.join(missing)}")
        raw_status, status = data.get("status"), _agenda_status(data)
        if status is None:
            errors.append(f"{where}: status {_agenda_value_text(raw_status)} is not one of {', '.join(AGENDA_WRITTEN)}")
        title = data.get("title")
        if not isinstance(title, str) or not title.strip() or len(title) > AGENDA_TITLE_MAX or len(title.splitlines()) != 1:
            errors.append(f"{where}: title must be 1-{AGENDA_TITLE_MAX} characters on one line, got {clean_cell(_agenda_value_text(title, json_form=True))}")
        for key in ("note", "outcome", "reason"):
            if data.get(key) is not None and not isinstance(data.get(key), str):
                errors.append(f"{where}: {key} must be a string or null, got {_agenda_value_text(data.get(key))}")
        for key in ("created_at", "changed_at"):
            problem = _agenda_stamp_problem(data.get(key)) if key in data else None
            if problem:
                errors.append(f"{where}: {key} {problem}")
        if status == "open" and _agenda_order(data) is None:
            errors.append(f"{where}: an Open agenda's order must be a number, got {_agenda_value_text(data.get('order'))}")
        if status != "open" and data.get("order") is not None:
            word = agenda_shown_status(data, {}) if status is not None else "non-Open"
            errors.append(f"{where}: order must be null on a {word} agenda, got {_agenda_value_text(data.get('order'))}")
        if data.get("outcome") is not None and status != "solved":
            errors.append(f"{where}: outcome is set but the agenda is not Solved")
        if data.get("reason") is not None and status != "dropped":
            errors.append(f"{where}: reason is set but the agenda is not Dropped")
        proposed = data.get("proposed")
        if proposed is not None:
            if not (isinstance(proposed, dict) and isinstance(proposed.get("by"), str) and ENTRY_AUTHOR_RE.fullmatch(proposed["by"])
                    and _agenda_instant(proposed.get("at")) is not None):
                errors.append(f"{where}: proposed must be {{\"by\": <{ENTRY_AUTHOR_FORM}>, \"at\": <a stamp>}} or null, got {_agenda_value_text(proposed, json_form=True)}")
            if status != "open":
                errors.append(f"{where}: proposed is set but the agenda is not Open (accept clears it, and so does every status change)")
        entries = folder / "entries"
        if entries.exists() and not entries.is_dir():
            errors.append(f"{where}: entries is a file, not the folder of its items")
        for sub in (sorted(p for p in entries.iterdir() if p.is_dir()) if entries.is_dir() else []):
            errors.append(f"{where}: entries/{sub.name} is a folder; an agenda holds item files only")
        for name, entry in agenda_entries(aid):
            errors.extend(f"{where}: item {name} {problem}" if problem.startswith("is ") else f"{where}: item {name}: {problem}"
                          for problem in _entry_problems(name, entry))
    skipped = []
    holders = _agenda_link_holders(skipped)
    for path in skipped:
        warnings.append(f"{shown(path)} is not readable as a JSON object: an agenda link in it can be neither read nor cleared (agenda-delete skips it)")
    stream = "unset"
    for holder in holders:
        if not holder["linked"]:
            continue
        aid, hid = holder["agenda"], holder["id"]
        label = f"phase {hid} ({shown(holder['path'])})"
        if aid is None:  # linked, but not a non-empty string (`_agenda_link_value`)
            errors.append(f"{label}: `agenda` is {_agenda_value_text(holder['value'], json_form=True)}, not an agenda id (a string); remove the key or set an agenda's id")
            continue
        if agenda_item_exists(aid):
            continue
        if holder["place"] == "archived":
            fix = f"an archived phase takes no agenda-unlink: remove the `agenda` key from {shown(holder['path'])} by hand"
        else:
            if stream == "unset":
                stream = current_stream(all_active_phases())
            elsewhere = agenda_phase_elsewhere(hid, read_json(holder["path"]), stream)
            fix = (f"{WORKFLOW_CMD} agenda-unlink --phase {hid}" if elsewhere is None
                   else _agenda_elsewhere_fix(hid, elsewhere, f"agenda-unlink --phase {hid}"))
            if elsewhere is not None and elsewhere.get("since"):  # P66 F6: nothing to run there, so no "clear it"
                warnings.append(f"{label} links agenda {aid}, which does not exist (a merge can leave such a link); {fix}")
                continue
        warnings.append(f"{label} links agenda {aid}, which does not exist (a merge can leave such a link); clear it: {fix}")


# The agenda's commands (P66). Each either applies and prints one line per agenda or item changed, or exits
# non-zero with exactly one line and writes nothing: every id and item reference is resolved and every transition
# checked before the first write, so a bulk call is all or none (its refusal names the first one that fails). That
# line is what the web shows as its "Change refused" text. After a write: one event per agenda or item, then one
# rebuild. Nothing here touches `next` or the pointer. A phase is written only for its `agenda` link (agenda-link,
# agenda-unlink, agenda-merge, which moves the links of the agendas it merges, and agenda-delete, which clears
# every link to the agendas it deletes); nothing else on it changes.
AGENDA_ID_HELP = ("an agenda, in any brief form: 7, A7 or a7 (its number), 7-m3 or A7-m3 (the tail, typed only"
                  " when two agendas share the number)")


def agenda_title(raw) -> str:
    """A title as stored: stripped, one line, 1 to 200 characters; else the signed field error."""
    title = raw.strip() if isinstance(raw, str) else ""
    if not title or len(title) > AGENDA_TITLE_MAX or len(title.splitlines()) != 1:
        raise SystemExit(AGENDA_TITLE_REFUSAL)
    return title


def _agenda_text(raw):
    """An optional line (note, outcome, reason) as stored: stripped, and None when unset or empty."""
    text = raw.strip() if isinstance(raw, str) else ""
    return text or None


def _agenda_record(item: dict) -> dict:
    """agenda.json's content: AGENDA_KEYS in their order, then any other key the item holds."""
    record = {key: item.get(key) for key in AGENDA_KEYS}
    record.update({key: value for key, value in item.items() if key not in AGENDA_KEYS})
    return record


def _agenda_write(item: dict, stamp: str) -> None:
    item["changed_at"] = stamp
    write_json(AGENDA / item["id"] / "agenda.json", _agenda_record(item))


def agenda_item_exists(aid) -> bool:
    """True when `aid` is an agenda item's folder holding its agenda.json (a stored id, never a path). Never raises:
    a hand-edited link too long for a file name (ENAMETOOLONG) names no item."""
    if not (isinstance(aid, str) and re.fullmatch(r"[A-Za-z0-9._-]+", aid) and aid not in (".", "..")):
        return False
    try:
        return (AGENDA / aid / "agenda.json").is_file()
    except OSError:
        return False


def agenda_require_item(aid) -> None:
    """Refuse a link to an item that does not exist (`phase new --agenda`), in the item commands' words, before
    anything is written."""
    if not agenda_item_exists(aid):
        raise SystemExit(f"{aid} names no agenda")


def _agenda_open(items) -> list:
    """The open part, in its order (In progress is stored `open`); a Proposed item is outside it."""
    return [item for item in agenda_sorted(items) if _agenda_status(item) == "open" and not _agenda_proposed(item)]


def _agenda_parked_order(items) -> float:
    """The `order` a Proposed item is stored with: one past every stored Open item's. Nothing reads it while the
    item is Proposed (agenda-accept places it); it is a number only because an older engine's validate requires
    one on every item stored `open`."""
    orders = [order for order in (_agenda_order(item) for item in items if _agenda_status(item) == "open") if order is not None]
    return max(orders) + 1.0 if orders else 1.0


def _agenda_place(others: list, item: dict, index: int) -> tuple:
    """Give `item` the `order` that puts it at `index` among the Open items `others` (in order, without it): the
    midpoint of its two neighbours, one below the first, one above the last, 1.0 alone. When no float lies
    strictly between the neighbours (a tie, or no room left between two orders), or the open part would hold two
    equal orders, renumber the whole open part 1, 2, 3... in its new order instead. Returns `(the items whose
    order changed, renumbered)`; it writes nothing."""
    placed = others[:index] + [item] + others[index:]
    prev = others[index - 1] if index > 0 else None
    nxt = others[index] if index < len(others) else None
    low = _agenda_order(prev) if prev else None
    high = _agenda_order(nxt) if nxt else None
    if (prev and low is None) or (nxt and high is None):
        candidate = None
    elif low is None and high is None:
        candidate = 1.0
    elif low is None:
        candidate = high - 1.0
    elif high is None:
        candidate = low + 1.0
    else:
        candidate = (low + high) / 2
    fits = (candidate is not None and abs(candidate) != float("inf") and (low is None or low < candidate)
            and (high is None or candidate < high))
    if fits:
        orders = [candidate if other is item else _agenda_order(other) for other in placed]
        if None not in orders and len(set(orders)) == len(orders):
            item["order"] = candidate
            return [item], False
    for number, other in enumerate(placed, 1):
        other["order"] = float(number)
    return placed, True


def _agenda_renumbered_line(count: int) -> str:
    return f"renumbered the open order 1-{count}: no room was left between two orders"


def _agenda_unusable_status(item: dict):
    """The one line refusing a command that needs an agenda's status when its stored `status` is not one it may
    hold (P66 F8; `_agenda_status` reads it as None), else None. Checked before any transition wording, which
    would read the value as a state the operator chose and advise a command that refuses too (reopen, for an
    agenda that is not Solved or Dropped either). It names the file, the key, the words the engine writes and the
    two ways out (a hand edit, or agenda-delete, which needs no status); the stored value is shown bounded and
    escaped (`_agenda_value_text`), so the line stays one line."""
    if _agenda_status(item) is not None:
        return None
    aid = item["id"]
    got = (f"'s stored status {_agenda_value_text(item['status'])} is not" if "status" in item
           else " has no stored status, which must be")
    return (f"{aid}{got} one of {', '.join(AGENDA_WRITTEN)}: set \"status\" in {shown(AGENDA / aid / 'agenda.json')} "
            f"to one of them by hand (then check), or remove the agenda: {WORKFLOW_CMD} agenda-delete {aid}")


def _agenda_refusal(item: dict, to_status: str) -> str:
    """The one line refusing a status change: the item and its shown status, then why."""
    aid, word = item["id"], agenda_shown_status(item)
    if _agenda_status(item) == to_status and word == AGENDA_SHOWN.get(to_status):  # In progress is not "Open already"
        return f"{aid} is {word} already"
    if to_status == "open":
        if _agenda_proposed(item):
            return f"{aid} is {word}: accept it instead ({WORKFLOW_CMD} agenda-accept {aid}); only a Solved or Dropped agenda reopens"
        return f"{aid} is {word}: only a Solved or Dropped agenda reopens"
    return f"{aid} is {word}: reopen it first"


def _agenda_view(item: dict) -> dict:
    """agenda.json's content as the listings give it: the stored fields, the status as `_agenda_status_read` reads
    it (an older `deferred` reads `open`), so no listing names Deferred."""
    record = _agenda_record(item)
    if _agenda_status(item) == "deferred":
        record["status"] = "open"
    return record


def agenda_list(args: argparse.Namespace) -> None:
    items = agenda_items()
    links = agenda_links()  # read once: every agenda's phases, and so its derived In progress
    if args.json:
        rows = []
        for item in items:
            own, (entries, latest, opened) = agenda_item_links(item, links), agenda_thread_summary(item["id"])
            rows.append({**_agenda_view(item), "phases": [phase["id"] for phase in own["phases"]],
                         "phases_done": sum(1 for phase in own["phases"] if phase["status"] == "done"),
                         "entries": entries, "items_open": opened, "latest_entry": latest,
                         "shown_status": agenda_shown_status(item, links)})
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    if not items:
        print("no agendas")
        return
    width = max(len(item["id"]) for item in items)
    status_width = max(len(word) for word in AGENDA_SHOWN.values())
    for item in items:
        counts = agenda_counts_line(agenda_item_links(item, links), agenda_thread_summary(item["id"]))
        print(f"{item['id']:<{width}}  {agenda_shown_status(item, links):<{status_width}}  {_agenda_str(item, 'title') or ''}"
              + (f"  ({counts})" if counts else ""))


def _agenda_new(args: argparse.Namespace, title: str, author: str, every: list) -> tuple:
    """A new agenda's record and the agendas to write for it, `(item, writes, renumbered, proposed)`, by agenda-add's
    rule (P72): a person's (`person:...`) is Open at once, first in the open order; an agent's (`agent:...`) is
    Proposed, outside the open order, until agenda-accept or agenda-drop. `--id` (minted elsewhere: the web) is
    checked here; without it the engine mints one. Writes nothing."""
    if args.id is not None:
        aid = args.id
        if not AGENDA_ID_RE.fullmatch(aid):
            raise SystemExit(f"agenda id must look like A13-n1 (a number and a two-symbol tail with a letter), got"
                             f" {getattr(args, 'id_typed', aid)!r}: omit --id and the engine mints one")
        if (AGENDA / aid).exists():
            raise SystemExit(f"agenda {aid} already exists")
    else:
        aid = mint_id("A")
    stamp = now_iso()
    item = {"id": aid, "title": title, "note": _agenda_text(getattr(args, "note", None)), "status": "open", "order": None,
            "created_at": stamp, "changed_at": stamp, "outcome": None, "reason": None}
    proposed = author.startswith("agent:")
    if proposed:
        item.update(order=_agenda_parked_order(every), proposed={"by": author, "at": stamp})
        return item, [item], False, True
    writes, renumbered = _agenda_place(_agenda_open(every), item, 0)  # a new agenda goes first (F79)
    return item, writes, renumbered, False


def agenda_add(args: argparse.Namespace) -> None:
    """Add an agenda. Who opens it decides where it lands (P72): a person's (`--author person:...`) is Open at once,
    first in the open order; an agent's (`agent:...`) is Proposed, outside the open order, until the operator's
    agenda-accept or agenda-drop. `--author` is required, so no agenda is anonymous."""
    title = agenda_title(args.title)
    author = _entry_value(args.author, ENTRY_AUTHOR_RE, ENTRY_AUTHOR_FORM, "--author")
    agenda_create(args, title, author)


def agenda_create(args: argparse.Namespace, title: str, author: str) -> str:
    """agenda-add's write, for it and any later engine caller (agenda-feedback file --new): the new agenda by
    `_agenda_new`'s rule, its event, a rebuild and its one line (two when the open part was renumbered); returns its
    id. `title` and `author` are checked already; `args` carries `id` and `note` (either may be None)."""
    item, writes, renumbered, proposed = _agenda_new(args, title, author, agenda_items())
    aid, stamp = item["id"], item["created_at"]
    for each in writes:
        _agenda_write(each, stamp)
    append_event("agenda_added", agenda=aid, author=author, **({"proposed": True} if proposed else {}),
                 **({"renumbered": True} if renumbered else {}))
    rebuild_index_and_state()
    print(f"added {aid}: {title}" + (" (Proposed: agenda-accept or agenda-drop it)" if proposed else ""))
    if renumbered:
        print(_agenda_renumbered_line(len(writes)))
    return aid


def agenda_edit(args: argparse.Namespace) -> None:
    if args.title is None and args.note is None:
        raise SystemExit("agenda-edit needs --title, --note or both")
    (item,), _every = _agenda_named(args.agenda_ids)
    title = agenda_title(args.title) if args.title is not None else None
    if title is not None:
        item["title"] = title
    if args.note is not None:
        item["note"] = _agenda_text(args.note)  # --note "" clears it
    _agenda_write(item, now_iso())
    append_event("agenda_edited", agenda=item["id"])
    rebuild_index_and_state()
    print(f"edited {item['id']}")


def agenda_move(args: argparse.Namespace) -> None:
    given = [flag for flag, on in (("--first", args.first), ("--last", args.last),
                                   ("--before", args.before_id is not None), ("--after", args.after_id is not None)) if on]
    if len(given) != 1:
        raise SystemExit("agenda-move needs exactly one position: --first, --last, --before <agenda> or --after <agenda>"
                         + (f" (got {', '.join(given)})" if given else ""))
    target_id = args.before_id if args.before_id is not None else args.after_id
    (item,), every = _agenda_named(args.agenda_ids)
    aid = item["id"]
    if _agenda_unusable_status(item):  # P66 F8: "reopen it first" would be refused too
        raise SystemExit(_agenda_unusable_status(item))
    if _agenda_proposed(item):
        raise SystemExit(f"{aid} is Proposed: it has no place in the open order until {WORKFLOW_CMD} agenda-accept {aid}")
    if _agenda_status(item) != "open":
        raise SystemExit(f"{aid} is {agenda_shown_status(item)}: only an Open agenda moves; reopen it first")
    open_now = _agenda_open(every)
    others = [other for other in open_now if other["id"] != aid]
    if target_id is not None:
        if target_id == aid:
            raise SystemExit(f"{aid} cannot move beside itself")
        target = next((other for other in every if other["id"] == target_id), None)
        if target is None:
            raise SystemExit(f"{target_id} names no agenda")
        if _agenda_unusable_status(target):
            raise SystemExit(_agenda_unusable_status(target))
        if _agenda_status(target) != "open" or _agenda_proposed(target):
            raise SystemExit(f"{target_id} is {agenda_shown_status(target)}: an agenda moves only beside an Open agenda")
        index = others.index(target) + (1 if args.after_id is not None else 0)
        where = f"{'after' if args.after_id is not None else 'before'} {target_id}"
    else:
        index = 0 if args.first else len(others)
        where = "first" if args.first else "last"
    if open_now.index(item) == index and len({_agenda_order(o) for o in open_now}) == len(open_now) \
            and None not in {_agenda_order(o) for o in open_now}:
        print(f"{aid} is {where} already; nothing changed")
        return
    writes, renumbered = _agenda_place(others, item, index)
    stamp = now_iso()
    for each in writes:
        _agenda_write(each, stamp)
    append_event("agenda_moved", agenda=aid, **({"renumbered": True} if renumbered else {}))
    rebuild_index_and_state()
    print(f"moved {aid}: {where}")
    if renumbered:
        print(_agenda_renumbered_line(len(writes)))


def _agenda_change_status(args: argparse.Namespace, to_status: str, allowed: set, event: str, verb: str) -> None:
    """Solve, drop or reopen every named agenda, or none: every transition is checked first. An older stored
    `deferred` (read Proposed) solves and drops like a Proposed agenda."""
    items, every = _agenda_named(args.agenda_ids)
    for item in items:  # an unusable stored status first (P66 F8): no transition wording fits it
        unusable = _agenda_unusable_status(item)
        if unusable:
            raise SystemExit(unusable)
    for item in items:
        if _agenda_status(item) not in allowed:
            raise SystemExit(_agenda_refusal(item, to_status))
    outcome = _agenda_text(getattr(args, "outcome", None)) if to_status == "solved" else None
    reason = _agenda_text(getattr(args, "reason", None)) if to_status == "dropped" else None
    writes, renumbered = {}, False
    open_now = _agenda_open(every)
    for item in items:
        item.update(status=to_status, outcome=outcome, reason=reason)  # reopen clears both (F81)
        item.pop("proposed", None)  # a status change ends Proposed: drop is its other way out
        if to_status == "open":  # a reopened agenda goes last in the open order (F303), in the order typed
            changed, again = _agenda_place(open_now, item, len(open_now))
            open_now = open_now + [item]
            renumbered = renumbered or again
            writes.update({each["id"]: each for each in changed})
        else:
            item["order"] = None
        writes[item["id"]] = item
    stamp = now_iso()
    for each in writes.values():
        _agenda_write(each, stamp)
    for item in items:
        append_event(event, agenda=item["id"])
    rebuild_index_and_state()
    for item in items:
        print(f"{verb} {item['id']}" + (" (last in the open order)" if to_status == "open" else ""))
    if renumbered:
        print(_agenda_renumbered_line(len(open_now)))


def agenda_solve(args: argparse.Namespace) -> None:
    _agenda_change_status(args, "solved", {"open", "deferred"}, "agenda_solved", "solved")


def agenda_drop(args: argparse.Namespace) -> None:
    _agenda_change_status(args, "dropped", {"open", "deferred"}, "agenda_dropped", "dropped")


def agenda_reopen(args: argparse.Namespace) -> None:
    _agenda_change_status(args, "open", {"solved", "dropped"}, "agenda_reopened", "reopened")


def agenda_propose(args: argparse.Namespace) -> None:
    """Propose Open agendas back (0.6.0; agenda-defer's place): each leaves the open order and reads Proposed --
    stored `open` with `proposed: {by, at}` and a parked `order`, the shape an agent's new agenda has -- until
    agenda-accept puts it back (first in the open order) or agenda-drop drops it. All or none; refused on a Proposed
    agenda (already) and on a Solved or Dropped one (reopen it first)."""
    author = _entry_value(args.author, ENTRY_AUTHOR_RE, ENTRY_AUTHOR_FORM, "--author")
    items, every = _agenda_named(args.agenda_ids)
    for item in items:
        unusable = _agenda_unusable_status(item)
        if unusable:
            raise SystemExit(unusable)
        if _agenda_proposed(item):
            raise SystemExit(f"{item['id']} is Proposed already")
        if _agenda_status(item) != "open":
            raise SystemExit(f"{item['id']} is {agenda_shown_status(item)}: reopen it first")
    stamp, order = now_iso(), _agenda_parked_order(every)
    for index, item in enumerate(items):
        item.update(order=order + index, proposed={"by": author, "at": stamp})
        _agenda_write(item, stamp)
    for item in items:
        append_event("agenda_proposed", agenda=item["id"], author=author)
    rebuild_index_and_state()
    for item in items:
        print(f"proposed {item['id']}: Proposed, out of the open order ({WORKFLOW_CMD} agenda-accept {item['id']} puts it back)")


def agenda_accept(args: argparse.Namespace) -> None:
    """Accept Proposed agendas, all or none: each leaves Proposed (its `proposed` key is removed; an older stored
    `deferred` becomes `open`) and takes its place in the open order, first, the first typed first, the way a
    person's new agenda lands."""
    items, every = _agenda_named(args.agenda_ids)
    for item in items:
        unusable = _agenda_unusable_status(item)
        if unusable:
            raise SystemExit(unusable)
        if not _agenda_proposed(item):
            raise SystemExit(f"{item['id']} is {agenda_shown_status(item)}: only a Proposed agenda is accepted")
    open_now, writes, renumbered = _agenda_open(every), {}, False
    for index, item in enumerate(items):
        item.pop("proposed", None)
        item["status"] = "open"
        changed, again = _agenda_place(open_now, item, index)
        open_now.insert(index, item)
        renumbered = renumbered or again
        writes.update({each["id"]: each for each in changed})
        writes[item["id"]] = item
    stamp = now_iso()
    for each in writes.values():
        _agenda_write(each, stamp)
    for item in items:
        append_event("agenda_accepted", agenda=item["id"])
    rebuild_index_and_state()
    for index, item in enumerate(items, 1):
        print(f"accepted {item['id']}: Open, {index} in the open order")
    if renumbered:
        print(_agenda_renumbered_line(len(open_now)))
