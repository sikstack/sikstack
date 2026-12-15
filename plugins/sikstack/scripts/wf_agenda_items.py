"""An agenda's items (add, show, resolve, change), the split, the merge and `agenda-fold`."""
from __future__ import annotations

import json
import re
import shutil

from wf_store import shown, WORKFLOW_CMD
from wf_model import (
    AGENDA, AGENDA_SHOWN, AGENDA_TITLE_MAX, ID_TOKEN_PATTERN, now_iso, PHASE_ID_RE, read_json, SLICE_ID_RE, WORKS,
)
from wf_stamp import engine_mutation, write_json
from wf_ids import agenda_folder_ids, all_active_phases, append_event, id_sort_key, mint_id
from wf_select import current_stream, resolve_id_ref
from wf_section import rebuild_index_and_state

from wf_agenda import (
    agenda_entries, agenda_item_links, agenda_items, _agenda_link_holders, _agenda_link_shown, _agenda_link_value,
    agenda_links, _agenda_named, _agenda_proposed, agenda_shown_status, _agenda_status, _agenda_str,
    _agenda_value_text, ENTRY_AUTHOR_FORM, ENTRY_AUTHOR_RE, ENTRY_KINDS, ENTRY_NAME_RE, entry_ref, ENTRY_SOURCE_FORM,
    ENTRY_SOURCE_RE, entry_state, ENTRY_STATES, entry_tail, _entry_value, _entry_write, ITEM_DROPPED_REASON,
    ITEM_REF_FORM, ITEM_SOLVED_OUTCOME, _plural,
)
from wf_agenda_links import _agenda_elsewhere_fix, agenda_phase_elsewhere, _agenda_set_link, DEFERRED, _fold_elsewhere
from wf_agenda_cmds import (
    _agenda_day, agenda_item_exists, _agenda_new, _agenda_parked_order, _agenda_record, _agenda_renumbered_line,
    agenda_title, _agenda_unusable_status, _agenda_view, _agenda_write,
)


def item_add(aid: str, kind: str, raw_author, raw_source, raw_body) -> str:
    """Add one open item to the agenda `aid` (a stored id), in any status: exactly one new file under its entries/,
    and nothing else (agenda.json is never rewritten, so two writers on one agenda never touch one path, and a closed
    agenda stays closed: the listing shows its open item). Checks the author, the source and the body first (one
    line each, nothing written); writes the item and its event, rebuilds, prints one line and returns the file's
    name. The one path every item is added through: agenda-item add, agenda-entry and any later engine caller."""
    if kind not in ENTRY_KINDS:
        raise SystemExit(f"--kind must be one of {', '.join(ENTRY_KINDS)}, got {_agenda_value_text(kind)}")
    author = _entry_value(raw_author, ENTRY_AUTHOR_RE, ENTRY_AUTHOR_FORM, "--author")
    source = _entry_value(raw_source, ENTRY_SOURCE_RE, ENTRY_SOURCE_FORM, "--source")
    body = raw_body.strip() if isinstance(raw_body, str) else ""
    if not body:
        raise SystemExit("--body must be non-empty text")
    name = _entry_write(aid, kind, author, source, body, now_iso())
    append_event("agenda_entry", agenda=aid, entry=name, kind=kind, author=author)
    rebuild_index_and_state()
    print(f"added item {entry_ref(aid, name)} ({name}): {kind} by {author} ({source})")
    return name


def agenda_item_add(args: argparse.Namespace) -> None:
    """agenda-item add, and its older name agenda-entry (`item_add`)."""
    (item,), _every = _agenda_named(args.agenda_ids)
    item_add(item["id"], args.kind, args.author, args.source, args.body)


agenda_entry = agenda_item_add


def _item_line(aid: str, name: str, data) -> str:
    """agenda-show's line for one item: its reference, state, kind, author, day and source, and who closed it."""
    if data is None:
        return f"- {entry_ref(aid, name)}  {name}: not a readable JSON object (check names it)"
    state = entry_state(data)
    closed = (f"  [{state} by {data.get('state_by')} on {_agenda_day(data.get('state_at'))}]"
              if state != "open" and data.get("state_by") else "")
    return (f"- {entry_ref(aid, name)}  {state}  {data.get('kind')}  by {data.get('author')}  "
            f"{_agenda_day(data.get('created_at'))}  ({data.get('source')}){closed}")


def agenda_show(args: argparse.Namespace) -> None:
    """Print one agenda and its items, oldest first, each with the reference agenda-item takes. Writes nothing."""
    (item,), _every = _agenda_named(args.agenda_ids)
    own, entries = agenda_item_links(item), agenda_entries(item["id"])
    aid = item["id"]
    if args.json:
        print(json.dumps({**_agenda_view(item), "shown_status": agenda_shown_status(item),
                          "phases": [phase["id"] for phase in own["phases"]],
                          "entries": [{"name": name, "ref": entry_ref(aid, name), **(data or {}),
                                       "state": entry_state(data)} for name, data in entries]},
                         ensure_ascii=False, indent=2))
        return
    print(f"{aid}  {agenda_shown_status(item)}  {_agenda_str(item, 'title') or ''}")
    proposed = item.get("proposed") if _agenda_proposed(item) else None
    if isinstance(proposed, dict):
        print(f"proposed by {proposed.get('by')} on {_agenda_day(proposed.get('at'))}: {WORKFLOW_CMD} agenda-accept {aid}, or agenda-drop it with a reason")
    elif _agenda_proposed(item):
        print(f"proposed: {WORKFLOW_CMD} agenda-accept {aid}, or agenda-drop it with a reason")
    for key in ("note", "outcome", "reason"):
        if _agenda_str(item, key):
            print(f"{key}: {item[key]}")
    if own["phases"]:
        print("phases: " + ", ".join(f"{phase['id']} ({phase['status']})" for phase in own["phases"]))
    states = [entry_state(data) for _name, data in entries]
    print(f"items: {len(entries)}" + (f" ({', '.join(f'{states.count(s)} {s}' for s in ENTRY_STATES)})" if entries else ""))
    for name, data in entries:
        print(_item_line(aid, name, data))
        for line in str((data or {}).get("body") or "").splitlines():
            print(f"  {line}" if line else "")


def _item_in(aid: str, part: str, raw) -> str:
    """The one item file of agenda `aid` that `part` names (a 4-symbol tail, any case, or a full file name with or
    without `.json`), or the one-line refusal: no such item, or a tail two items share (after a merge), with both
    names."""
    text = part.strip()
    names = [name for name, _data in agenda_entries(aid)]
    full = text if text.endswith(".json") else f"{text}.json"
    if ENTRY_NAME_RE.fullmatch(full) or full in names:
        if full not in names:
            raise SystemExit(f"{_agenda_link_shown(raw)} names no item of {aid}")
        return full
    tail = text.lower()
    if not re.fullmatch(ID_TOKEN_PATTERN, tail):
        raise SystemExit(f"{_agenda_link_shown(raw)} is not an item reference: write {ITEM_REF_FORM}")
    found = [name for name in names if entry_tail(name) == tail]
    if not found:
        raise SystemExit(f"{_agenda_link_shown(raw)} names no item of {aid}")
    if len(found) > 1:
        raise SystemExit(f"{_agenda_link_shown(raw)} names {len(found)} items of {aid}: {', '.join(found)}; type the full "
                         f"name ({aid}/{found[0]})")
    return found[0]


def item_resolve(raw) -> tuple:
    """`(agenda id, item file name)` for one typed item reference (ITEM_REF_FORM), or the one-line refusal. The
    agenda part is split off before it is resolved (`resolve_id_ref` refuses a whole `A7-m3/hnj0`); a full file
    name alone is looked up in every agenda."""
    text = raw.strip() if isinstance(raw, str) else ""
    head, slash, part = text.partition("/")
    if slash:
        if not head or not part:
            raise SystemExit(f"{_agenda_link_shown(raw)} is not an item reference: write {ITEM_REF_FORM}")
        aid = resolve_id_ref("A", head)
        if not agenda_item_exists(aid):
            raise SystemExit(f"{aid} names no agenda")
        return aid, _item_in(aid, part, raw)
    full = text if text.endswith(".json") else f"{text}.json"
    if not ENTRY_NAME_RE.fullmatch(full):
        raise SystemExit(f"{_agenda_link_shown(raw)} is not an item reference: write {ITEM_REF_FORM}")
    found = [aid for aid in sorted(agenda_folder_ids()) if (AGENDA / aid / "entries" / full).is_file()]
    if not found:
        raise SystemExit(f"{_agenda_link_shown(raw)} names no item")
    if len(found) > 1:
        raise SystemExit(f"{_agenda_link_shown(raw)} names an item in {len(found)} agendas: {', '.join(found)}; type "
                         f"<agenda>/<name> ({found[0]}/{full})")
    return found[0], full


def _items_tally(aid: str) -> dict:
    """`{"count", "open", "done", "dismissed"}` of an agenda's items as they are on disk now."""
    states = [entry_state(data) for _name, data in agenda_entries(aid)]
    return {"count": len(states), **{state: states.count(state) for state in ENTRY_STATES}}


def _agenda_auto_close(item: dict, stamp: str):
    """The auto-close (0.6.0), run on an agenda whose items an item command just changed or took away: an agenda that
    reads Open, Proposed or In progress (stored `open`, or an older `deferred`) and holds no open item closes in the
    same command, Solved when any of its items is done (ITEM_SOLVED_OUTCOME), else Dropped (ITEM_DROPPED_REASON). The
    caller runs it only on an agenda that held items before the command, so one with no items never closes by
    itself. Writes agenda.json and one event; returns the line to print, or None when it stays."""
    if _agenda_status(item) not in ("open", "deferred"):
        return None
    tally = _items_tally(item["id"])
    if tally["open"]:
        return None
    if tally["done"]:
        to, outcome, reason = "solved", ITEM_SOLVED_OUTCOME.format(**tally), None
    else:
        to, outcome, reason = "dropped", None, ITEM_DROPPED_REASON
    item.update(status=to, order=None, outcome=outcome, reason=reason)
    item.pop("proposed", None)
    _agenda_write(item, stamp)
    append_event(f"agenda_{to}", agenda=item["id"], auto=True, **({"outcome": outcome} if outcome else {"reason": reason}))
    return f"{item['id']} is {AGENDA_SHOWN[to]}: {outcome or reason}"


ITEM_VERBS = {"done": ("done", "agenda_item_done"), "dismiss": ("dismissed", "agenda_item_dismissed"),
              "reopen": ("open", "agenda_item_reopened"), "delete": (None, "agenda_item_deleted")}


def agenda_item_change(args: argparse.Namespace) -> None:
    """agenda-item done | dismiss | reopen | delete: every named item, or none. Each reference is resolved and each
    change checked before the first write; then each item's file alone is rewritten (`state`, `state_by`, `state_at`)
    or removed, one event each, and every agenda that held items and is left with none open closes itself
    (`_agenda_auto_close`). done and dismiss take an open item; reopen a done or dismissed one; delete any. Reopening
    an item never reopens its agenda."""
    verb = args.item_verb
    to_state, event = ITEM_VERBS[verb]
    author = _entry_value(args.author, ENTRY_AUTHOR_RE, ENTRY_AUTHOR_FORM, "--author")
    every = {item["id"]: item for item in agenda_items()}  # strict: an unreadable agenda.json refuses here
    targets, seen = [], set()
    for raw in args.item_refs:
        aid, name = item_resolve(raw)
        if (aid, name) in seen:
            continue
        seen.add((aid, name))
        path = AGENDA / aid / "entries" / name
        try:
            data = read_json(path)
        except (OSError, ValueError):
            data = None
        ref = entry_ref(aid, name)
        if verb != "delete":
            if not isinstance(data, dict):
                raise SystemExit(f"{ref} is not a readable JSON object: fix it by hand, or {WORKFLOW_CMD} agenda-item delete {ref}")
            now = entry_state(data)
            if verb == "reopen" and now == "open":
                raise SystemExit(f"{ref} is open already")
            if verb != "reopen" and now == to_state:
                raise SystemExit(f"{ref} is {now} already")
            if verb != "reopen" and now != "open":
                raise SystemExit(f"{ref} is {now}: reopen it first ({WORKFLOW_CMD} agenda-item reopen {ref})")
        targets.append((aid, name, ref, data))
    stamp = now_iso()
    had_items = {aid: _items_tally(aid)["count"] for aid in dict.fromkeys(aid for aid, *_rest in targets)}
    for aid, name, ref, data in targets:
        path = AGENDA / aid / "entries" / name
        if verb == "delete":
            engine_mutation(path)
            path.unlink()
        else:
            data.update(state=to_state, state_by=author, state_at=stamp)
            write_json(path, data)
    for aid in had_items:
        folder = AGENDA / aid / "entries"
        if folder.is_dir() and not any(folder.iterdir()):
            engine_mutation(folder)
            folder.rmdir()
    for aid, name, ref, data in targets:
        extra = {"kind": data.get("kind")} if verb == "delete" and isinstance(data, dict) else {}
        append_event(event, agenda=aid, entry=name, author=author, **extra)
    closed = []
    if verb != "reopen":
        for aid, count in had_items.items():
            if count and aid in every:
                line = _agenda_auto_close(every[aid], stamp)
                if line:
                    closed.append(line)
    rebuild_index_and_state()
    word = {"done": "done", "dismiss": "dismissed", "reopen": "reopened", "delete": "deleted"}[verb]
    for aid, name, ref, data in targets:
        print(f"{word} {ref}")
    for line in closed:
        print(line)


def agenda_split(args: argparse.Namespace) -> None:
    """Split an agenda (0.6.0): a new agenda holding the named items of `<A>`, each file moved whole with its state,
    the rest left on `<A>`. The new agenda lands as agenda-add's would (`_agenda_new`: Open first for a person,
    Proposed for an agent; `--id` minted elsewhere, or by the engine). Refused, nothing written: an unknown item or
    none named. Every item named prints advice and splits. `<A>` keeps its status; when items stay on it and none is
    open it closes itself (`_agenda_auto_close`), as after an item command; emptied, it stays as it was."""
    title = agenda_title(args.title)
    author = _entry_value(args.author, ENTRY_AUTHOR_RE, ENTRY_AUTHOR_FORM, "--author")
    (source,), every = _agenda_named(args.agenda_ids)
    aid = source["id"]
    unusable = _agenda_unusable_status(source)
    if unusable:
        raise SystemExit(unusable)
    names = []
    for raw in args.item_refs:
        text = raw.strip() if isinstance(raw, str) else ""
        head, slash, part = text.partition("/")
        if slash:  # a whole reference: its agenda must be this one
            other, name = item_resolve(text)
            if other != aid:
                raise SystemExit(f"{_agenda_link_shown(raw)} is an item of {other}, not of {aid}")
        else:
            name = _item_in(aid, text, raw)
        if name not in names:
            names.append(name)
    held = [name for name, _data in agenda_entries(aid)]
    if not names:
        raise SystemExit(f"agenda-split takes at least one item of {aid}")
    took_all = len(names) == len(held)  # it splits; the emptied agenda stays as it was (it held items, none closed)
    if took_all:
        print(f"advice: agenda-split takes every item of {aid}, which stays with none (agenda-drop it if done); "
              f"a rename keeps items in place: {WORKFLOW_CMD} agenda-edit {aid} --title ...")
    item, writes, renumbered, proposed = _agenda_new(args, title, author, every)
    new, stamp = item["id"], item["created_at"]
    for each in writes:
        _agenda_write(each, stamp)
    engine_mutation(AGENDA / new / "entries")
    (AGENDA / new / "entries").mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.move(str(AGENDA / aid / "entries" / name), str(AGENDA / new / "entries" / name))
    append_event("agenda_added", agenda=new, author=author, split_from=aid, **({"proposed": True} if proposed else {}),
                 **({"renumbered": True} if renumbered else {}))
    append_event("agenda_split", agenda=aid, into=new, entries=names, author=author)
    closed = None if took_all else _agenda_auto_close(source, stamp)
    rebuild_index_and_state()
    print(f"split {_plural(len(names), 'item')} of {aid} into {new}: {title}"
          + (" (Proposed: agenda-accept or agenda-drop it)" if proposed else ""))
    if renumbered:
        print(_agenda_renumbered_line(len(writes)))
    if closed:
        print(closed)


def agenda_merge(args: argparse.Namespace) -> None:
    """Merge agendas into one, all or none: every item and every phase link of each from-agenda moves onto the
    target, then each from-agenda is Dropped with the reason `merged into <target>` (its title and note stay on it).
    A from-agenda is Open, Proposed or In progress (a Solved or Dropped one is reopened first); the target is any
    agenda. Refused, nothing written: an id twice, an unusable status, an active phase of another stream linked to a
    from-agenda (link it from its own stream), or a phase whose stream this checkout cannot tell."""
    ids = list(args.agenda_ids)
    if len(ids) < 2:
        raise SystemExit("agenda-merge needs the agenda to merge into, then one or more agendas to merge from")
    twice = next((aid for aid in ids if ids.count(aid) > 1), None)
    if twice:
        raise SystemExit(f"agenda-merge names {twice} twice: an agenda merges once, and never into itself")
    named, _every = _agenda_named(ids)
    into, froms = named[0], named[1:]
    for item in named:
        unusable = _agenda_unusable_status(item)
        if unusable:
            raise SystemExit(unusable)
    for item in froms:
        if _agenda_status(item) not in ("open", "deferred"):
            raise SystemExit(f"{item['id']} is {agenda_shown_status(item)}: only an Open or Proposed agenda merges into another; reopen it first")
    target_names = {name for name, _data in agenda_entries(into["id"])}
    moves = {}
    for item in froms:
        moves[item["id"]] = [name for name, _data in agenda_entries(item["id"])]
        clash = next((name for name in moves[item["id"]] if name in target_names), None)
        if clash:
            raise SystemExit(f"agenda-merge refused, nothing was written: {into['id']} already holds an item named {clash}")
        target_names.update(moves[item["id"]])
    from_ids = {item["id"] for item in froms}
    holders = [holder for holder in _agenda_link_holders() if holder["agenda"] in from_ids]
    stream = current_stream(all_active_phases()) if any(h["place"] == "active" for h in holders) else None
    for holder in holders:
        if holder["place"] == "active":
            where = agenda_phase_elsewhere(holder["id"], read_json(holder["path"]), stream)
            if where is not None:
                raise SystemExit(f"agenda-merge refused, nothing was written: {holder['id']} links {holder['agenda']}: "
                                 + _agenda_elsewhere_fix(holder["id"], where, f"agenda-link {into['id']} --phase {holder['id']}"))
    for holder in holders:
        _agenda_set_link(holder, into["id"])
    for aid, names in moves.items():
        for name in names:
            engine_mutation(AGENDA / into["id"] / "entries")
            (AGENDA / into["id"] / "entries").mkdir(parents=True, exist_ok=True)
            shutil.move(str(AGENDA / aid / "entries" / name), str(AGENDA / into["id"] / "entries" / name))
        if (AGENDA / aid / "entries").is_dir() and not any((AGENDA / aid / "entries").iterdir()):
            engine_mutation(AGENDA / aid / "entries")
            (AGENDA / aid / "entries").rmdir()
    stamp = now_iso()
    for item in froms:
        item.update(status="dropped", order=None, outcome=None, reason=f"merged into {into['id']}")
        item.pop("proposed", None)
        _agenda_write(item, stamp)
    for item in froms:
        phases = [holder["id"] for holder in holders if holder["agenda"] == item["id"]]
        append_event("agenda_merged", agenda=item["id"], into=into["id"], entries=len(moves[item["id"]]),
                     **({"phases": phases} if phases else {}))
    rebuild_index_and_state()
    for item in froms:
        phases = sum(1 for holder in holders if holder["agenda"] == item["id"])
        count = len(moves[item["id"]])
        print(f"merged {item['id']} into {into['id']}: {_plural(count, 'item')} and "
              f"{_plural(phases, 'phase link')} moved; {item['id']} is Dropped (merged into {into['id']})")
DEFERRED_PLACES = ("open", "promoted", "dropped")
DEFERRED_BRIEF = "# Deferred: __DEFERRED_ID__ __TITLE__\n\n## Context\n\n## Why Deferred\n\n## Trigger to Promote\n\n## Notes\n\n"
FOLD_AUTHOR = "agent:fold"


def _fold_read(path):
    """`(text, why)`: a text file the fold reads, `(None, None)` when it is absent, or `(None, why)` when it cannot
    be read as UTF-8 text, so the fold refuses before its first write."""
    if not path.is_file():
        return None, None
    try:
        return path.read_text(encoding="utf-8"), None
    except UnicodeDecodeError:
        return None, "is not UTF-8 text"
    except OSError as exc:
        return None, f"is not readable ({exc.__class__.__name__})"


def _deferred_left() -> tuple:
    """`(jobs, problems)`: every job folder under works/deferred/<place>/, as `{place, id, path, data, brief}` in
    id order (open first), and `(path, why)` for a folder whose deferred.json is missing or not a JSON object, or
    whose brief.md is not UTF-8 text, and for a works/templates/deferred_brief.md that is not."""
    jobs, problems = [], []
    for place in DEFERRED_PLACES:
        base = DEFERRED / place
        for ddir in (sorted(d for d in base.iterdir() if d.is_dir()) if base.is_dir() else []):
            try:
                data = read_json(ddir / "deferred.json")
            except (OSError, ValueError) as exc:
                problems.append((ddir / "deferred.json", f"is not readable JSON ({exc.__class__.__name__})"))
                continue
            if not isinstance(data, dict):
                problems.append((ddir / "deferred.json", "is not a JSON object"))
                continue
            brief, why = _fold_read(ddir / "brief.md")
            if why:
                problems.append((ddir / "brief.md", why))
                continue
            jobs.append({"place": place, "id": ddir.name, "path": ddir, "data": data, "brief": brief})
    _template, why = _fold_read(WORKS / "templates" / "deferred_brief.md")
    if why:
        problems.append((WORKS / "templates" / "deferred_brief.md", why))
    order = {place: i for i, place in enumerate(DEFERRED_PLACES)}
    jobs.sort(key=lambda job: (order[job["place"]], id_sort_key(job["id"], job["data"].get("created_at"))))
    return jobs, problems


def _fold_text(value) -> str:
    return value.strip() if isinstance(value, str) else "" if value is None else json.dumps(value, ensure_ascii=False)


def _fold_brief(job: dict):
    """The job's brief when someone edited it (it differs from what the old engine wrote, from the plugin's template
    or the workspace's own works/templates/deferred_brief.md), else None."""
    brief, data = job["brief"], job["data"]
    if brief is None or not brief.strip():
        return None
    own = WORKS / "templates" / "deferred_brief.md"
    for template in (DEFERRED_BRIEF, _fold_read(own)[0]):  # _deferred_left refused an unreadable one
        if template is None:
            continue
        text = template.replace("__DEFERRED_ID__", job["id"]).replace("__TITLE__", str(data.get("title")))
        text = text.replace("## Why Deferred\n", f"## Why Deferred\n\n{data.get('reason')}\n")
        if brief == text.replace("## Trigger to Promote\n", f"## Trigger to Promote\n\n{data.get('trigger')}\n"):
            return None
    return brief.rstrip()


def _fold_entry(job: dict, was=None) -> tuple:
    """`(source, body, job)`: the fold's first entry for an open job; `was` is `(link, word)` when the job was linked
    to an agenda it does not land on (Solved, Dropped, or no such agenda), named in the body and kept in `job.agenda`."""
    data, did = job["data"], job["id"]
    raw = _fold_text(data.get("source"))
    source = (f"slice:{raw}" if SLICE_ID_RE.fullmatch(raw) else f"phase:{raw}" if PHASE_ID_RE.fullmatch(raw)
              else f"deferred:{did}")
    carried = {key: data.get(key) for key in ("title", "source", "reason", "trigger", "created_at")}
    if was is not None:
        carried["agenda"] = was[0]
    linked = f"; it was linked to {_agenda_link_shown(was[0])} ({was[1]})" if was is not None else ""
    lines = [f"Folded from deferred job {did}, created {_fold_text(data.get('created_at')) or 'at an unrecorded time'}{linked}.",
             f"Title: {_fold_text(data.get('title'))}", f"Source: {raw}", f"Reason: {_fold_text(data.get('reason'))}",
             f"Trigger: {_fold_text(data.get('trigger'))}"]
    brief = _fold_brief(job)
    if brief:
        lines += ["", "Brief:", "", brief]
    return source, "\n".join(lines), {"id": did, **carried}


def _fold_title(job: dict) -> str:
    """The new agenda's title: the job's, first line, cut to 200 characters (the whole of it is in the item)."""
    lines = _fold_text(job["data"].get("title")).splitlines()
    title = lines[0].strip() if lines and lines[0].strip() else job["id"]
    return title if len(title) <= AGENDA_TITLE_MAX else title[:AGENDA_TITLE_MAX - 1] + "…"


def agenda_fold(args: argparse.Namespace) -> None:
    left_page = WORKS / "deferred.md"
    if not DEFERRED.exists() and not left_page.exists():
        print("nothing to fold: works/deferred/ is gone")
        return
    elsewhere = _fold_elsewhere()
    if elsewhere is not None:
        raise SystemExit(f"agenda-fold refused, nothing was written: {elsewhere[0]}; the fold runs once, on "
                         f"{elsewhere[1]}, and this checkout drops works/deferred/ when it merges the default branch")
    jobs, problems = _deferred_left()
    if problems:
        path, why = problems[0]
        raise SystemExit(f"agenda-fold refused, nothing was written: {shown(path)} {why}: fix it by hand, or remove its "
                         f"folder, then fold again")
    every = agenda_items()  # strict: an unreadable agenda.json refuses here, before any write
    by_id, links = {item["id"]: item for item in every}, agenda_links()
    stamp, order = now_iso(), _agenda_parked_order(every)
    folded = []
    for job in (job for job in jobs if job["place"] == "open"):
        linked, was = _agenda_link_value(job["data"]), None
        target = by_id.get(linked) if linked is not None else None
        if target is not None and _agenda_status(target) in ("open", "deferred"):  # an active view: Open/In progress/Proposed
            aid, new, word = linked, False, agenda_shown_status(target, links)
        else:
            if linked is not None:  # Solved, Dropped, an unusable status, or no such item: lands as Proposed, naming it
                was = (linked, agenda_shown_status(target, links) if _agenda_status(target or {}) else
                       f"status {_agenda_value_text(target.get('status'))}" if target is not None else "no such agenda")
            word = None
            aid, new = mint_id("A"), True
            write_json(AGENDA / aid / "agenda.json", _agenda_record(
                {"id": aid, "title": _fold_title(job), "note": None, "status": "open", "order": order,
                 "created_at": stamp, "changed_at": stamp, "outcome": None, "reason": None,
                 "proposed": {"by": FOLD_AUTHOR, "at": stamp}}))
            order += 1.0
        source, body, carried = _fold_entry(job, was)
        name = _entry_write(aid, "issue", FOLD_AUTHOR, source, body, stamp, {"job": carried})
        append_event("deferred_folded", deferred=job["id"], end="agenda", agenda=aid, entry=name,
                     **({"was_linked": was[0]} if was is not None else {}))
        folded.append((job["id"], aid, new, word, was))
    for job in (job for job in jobs if job["place"] != "open"):
        data = job["data"]
        end = ({"promoted_to": data.get("promoted_to")} if job["place"] == "promoted"
               else {"reason": data.get("dropped_reason")})
        append_event("deferred_folded", deferred=job["id"], end=job["place"], title=data.get("title"), **end)
    if DEFERRED.exists():
        engine_mutation(DEFERRED)
        shutil.rmtree(DEFERRED)
    if left_page.exists():
        engine_mutation(left_page)
        left_page.unlink()
    rebuild_index_and_state()
    closed = len(jobs) - len(folded)
    made, onto = sum(1 for f in folded if f[2]), sum(1 for f in folded if not f[2])
    print(f"folded {_plural(len(folded), 'open job')} into the agenda ({made} new Proposed agenda{'s' if made != 1 else ''}, "
          f"{_plural(onto, 'item')} on linked agendas); {_plural(closed, 'closed job')} left with a "
          f"deferred_folded event; works/deferred/ removed")
    for did, aid, new, word, was in folded:
        print(f"{did} -> {aid} " + (f"(its linked agenda, {word})" if not new else
                                     f"(Proposed; was linked to {_agenda_link_shown(was[0])} ({was[1]}))" if was else "(Proposed)"))
