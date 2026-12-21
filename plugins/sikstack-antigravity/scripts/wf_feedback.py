"""The feedback part (0.6.0): `agenda-feedback list | file | dismiss`, the linked project's users' feedback brought onto
the agenda, with its feedback sources' (0.22.0: the other projects of the org whose feedback the org's owner lets this
workspace read, added on the project's settings page; sikstack names each piece's project and marks a sikstack install's
own report). Imports the store's modules and wf_agenda; the verbs import wf_cloud_lease when they run, for the link, the key and the
transport (wf_cloud_lease.api_link and api_call, the link the design verbs use too).

sikstack keeps what became of each piece of feedback (the triage routes, /api/feedback/<project>/triage, under the
checkout's workspace key): untriaged, filed on an agenda, or dismissed. The server's stored triage row decides Filed:
the web's "file on the agenda", this command's mark and the server's own sync of an item naming the piece by its source
(`feedback:<id>`) each store one; nothing reads filed by derivation, here or there. `list` and
`dismiss` touch no workspace truth, so they run outside the cloud boundary (workflow.run reads FEEDBACK_API_COMMANDS);
`file` writes an item, so it runs inside it like any agenda command, and records the mark on sikstack last: a failed
record leaves the item and one line saying to run it again, which then only records. Only the workspace that filed a
piece moves it (0.22.0): `file` reads who holds it from its GET and refuses a piece another project's workspace filed
before writing anything, naming that project and its agenda; a mark refused with a 409 after the read takes back what
this run wrote."""
from __future__ import annotations

import argparse
import json
import re
import shlex

from wf_model import (  # noqa: E402
    AGENDA,
)
from wf_stamp import (  # noqa: E402
    engine_mutation,
)
from wf_ids import (  # noqa: E402
    append_event,
)
from wf_section import (  # noqa: E402
    rebuild_index_and_state,
)
from wf_card import (  # noqa: E402
    _one_line_usage_errors,
)
from wf_agenda import (  # noqa: E402
    _entry_value, agenda_entries, agenda_items, entry_ref, ENTRY_AUTHOR_FORM, ENTRY_AUTHOR_RE,
)
from wf_agenda_links import (  # noqa: E402
    agenda_delete,
)
from wf_agenda_cmds import (  # noqa: E402
    agenda_create, agenda_require_item, agenda_title, AGENDA_ID_HELP,
)
from wf_agenda_items import (  # noqa: E402
    item_add,
)

FEEDBACK_API_COMMANDS = ("agenda-feedback list", "agenda-feedback dismiss")
FEEDBACK_ID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
FEEDBACK_SOURCE = "feedback:"
FEEDBACK_LIMIT = (1, 100, 50)  # the server's bounds and default for one list
FEEDBACK_BODY_MAX = 20_000  # an item's text, as the web files one (the message cut to leave room for its link)
FEEDBACK_SHOWN = 160  # characters of a message (or comment) on its list line


def _feedback_id(raw, prog: str, nothing: str) -> str:
    """A feedback id as sikstack names it (a UUID, lower-cased), or one line."""
    text = raw.strip().lower() if isinstance(raw, str) else ""
    if not FEEDBACK_ID_RE.fullmatch(text):
        raise SystemExit(f"{prog}: {raw!r} is not a feedback id (agenda-feedback list prints them) ({nothing})")
    return text


def _feedback_route(link, fid: str = "") -> str:
    from urllib.parse import quote
    return f"/api/feedback/{quote(link.project, safe='')}/triage" + (f"/{fid}" if fid else "")


def _feedback_line(text, width: int = FEEDBACK_SHOWN) -> str:
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= width else flat[: width - 1].rstrip() + "…"


FEEDBACK_TOKEN_QUOTED = set('"\\,')  # besides whitespace and unprintables: a quote, a backslash, a list's comma


def _feedback_token(value) -> str:
    """A value sikstack sent (a project's name, an id, a time, a channel, a URL), as one key=value token of a list
    line: its whitespace flattened like a message's, bare when it is one plain word, else JSON-quoted
    (`project="marketing site"`). So no value breaks the line, starts a line of its own or blurs the split."""
    flat = " ".join(str(value).split())
    if flat and not any(c.isspace() or c in FEEDBACK_TOKEN_QUOTED or not c.isprintable() for c in flat):
        return flat
    return json.dumps(flat, ensure_ascii=False)


FEEDBACK_SOURCES_HINT = ("another project's feedback lists here too once the org's owner adds it under Feedback "
                         "sources on this project's settings page on sikstack")


def _feedback_projects(answer: dict, link) -> list:
    """The projects the list read, as sikstack names them ({id, name, source}), this checkout's project first; an older
    sikstack names none, so the linked project alone (its id for its name)."""
    rows = answer.get("projects")
    rows = [r for r in rows if isinstance(r, dict) and r.get("id")] if isinstance(rows, list) else []
    return rows or [{"id": link.project, "name": None, "source": False}]


def _feedback_project_name(row: dict) -> str:
    """A piece's project as a list token (its name, else its id); "" when sikstack named none."""
    project = row.get("project")
    if isinstance(project, dict) and (project.get("name") or project.get("id")):
        return _feedback_token(project.get("name") or project.get("id"))
    return ""


def feedback_list(args: argparse.Namespace) -> None:
    """The untriaged feedback of the linked project and of its feedback sources, newest first: one line per project
    read, then one line per piece led by its id, naming its project and marking a sikstack install's report. Writes
    nothing."""
    import wf_cloud_lease
    prog, nothing = "agenda-feedback list", "nothing was read"
    low, high, _default = FEEDBACK_LIMIT
    if not low <= args.limit <= high:
        raise SystemExit(f"{prog}: --limit must be between {low} and {high}, got {args.limit} ({nothing})")
    link = wf_cloud_lease.api_link(prog, nothing)
    answer = wf_cloud_lease.api_call(link, prog, nothing, "GET", _feedback_route(link) + f"?limit={args.limit}")
    rows = answer.get("feedback")
    rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    more = bool(answer.get("more"))
    projects = _feedback_projects(answer, link)
    if args.json:
        print(json.dumps({"project": link.project, "projects": projects, "feedback": rows, "more": more},
                         ensure_ascii=False, indent=2))
        return
    print(f"untriaged={len(rows)} more={'yes' if more else 'no'} project={link.project}")
    token = _feedback_token  # every value sikstack sent, on one line (a message or comment: _feedback_line)
    for p in projects:
        print(f"project={token(p.get('name') or p.get('id'))} ({token(p.get('id'))}) "
              + ("source" if p.get("source") else "own"))
    if not any(p.get("source") for p in projects):
        print(f"sources=none ({FEEDBACK_SOURCES_HINT})")
    if not rows:
        print("nothing untriaged in " + ", ".join(token(p.get("name") or p.get("id")) for p in projects))
    for r in rows:
        comment = f" | comment: {_feedback_line(r.get('comment'))}" if r.get("comment") else ""
        where = _feedback_project_name(r)
        value = r.get("value")
        print(f"{token(r.get('id'))} at={token(r.get('at'))}" + (f" project={where}" if where else "")
              + (" via=plugin" if r.get("plugin") else "")
              + f" channel={token(r.get('channel') or 'none')} "
              f"value={'none' if value is None else token(value)} url={token(r.get('url'))} "
              f"-- {_feedback_line(r.get('message'))}{comment}")
    if more:
        print(f"more: the {len(rows)} newest are shown; triage them, or run agenda-feedback list --limit {high}")


def _feedback_held(source: str) -> list:
    """The agendas of this checkout with an item whose source is `source`, in listing order."""
    held = []
    for item in agenda_items():
        aid = item.get("id")
        if isinstance(aid, str) and any(isinstance(data, dict) and data.get("source") == source
                                        for _name, data in agenda_entries(aid)):
            held.append(aid)
    return held


def _feedback_body(feedback: dict) -> str:
    """The item's text: the message (cut to leave room), then the way back to it on sikstack."""
    url = str(feedback.get("url") or "").strip()
    message = str(feedback.get("message") or "").strip()
    room = FEEDBACK_BODY_MAX - len(url) - 2
    if len(message) > room:
        message = message[: room - 1] + "…"
    return f"{message}\n\n{url}" if message and url else (message or url)


def feedback_file(args: argparse.Namespace) -> None:
    """File one piece of feedback on an agenda: a `feedback` item (source `feedback:<id>`) on --agenda, or on a new
    agenda (--new --title, by agenda-add's rule), then the mark `filed` on sikstack. An item that already holds it
    is not written again: only the mark is recorded (the way a failed record is finished)."""
    import wf_cloud_lease
    prog, nothing = "agenda-feedback file", "nothing was filed"
    fid = _feedback_id(args.feedback, prog, nothing)
    if args.new and args.title is None:
        raise SystemExit(f"{prog}: --new needs --title, the new agenda's title ({nothing})")
    if not args.new and args.title is not None:
        raise SystemExit(f"{prog}: --title goes with --new only; --agenda files on an agenda as it is ({nothing})")
    title = agenda_title(args.title) if args.new else None
    author = _entry_value(args.author, ENTRY_AUTHOR_RE, ENTRY_AUTHOR_FORM, "--author")
    if not args.new:
        agenda_require_item(args.agenda_ids[0])
    link = wf_cloud_lease.api_link(prog, nothing)
    feedback = wf_cloud_lease.api_call(link, prog, nothing, "GET", _feedback_route(link, fid)).get("feedback")
    if not isinstance(feedback, dict):
        raise SystemExit(f"{prog}: sikstack answered no feedback for {fid} ({nothing})")
    held_by = _feedback_held_elsewhere(feedback.get("triage"), link)
    if held_by:  # another project's workspace filed it: only that one moves it, so nothing is written here
        raise SystemExit(f"{prog}: {fid} is filed on another project's agenda: {held_by}; only that project's "
                         f"workspace moves it ({nothing})")
    source = FEEDBACK_SOURCE + fid
    held = _feedback_held(source)
    opened = None
    if args.new:
        aid = held[0] if held else None
        if aid is None:
            aid = opened = agenda_create(argparse.Namespace(id=None, note=None), title, author)
    else:
        aid = args.agenda_ids[0]
    if aid in held:
        print(f"already on {aid}: an item there holds {source}, so only the mark is recorded")
        written = None
    else:
        written = item_add(aid, "feedback", author, source, _feedback_body(feedback))
    try:  # the server's record last: the item stays whatever happens here, except on a 409 (filed elsewhere)
        wf_cloud_lease.api_call(link, prog, "not recorded", "POST", _feedback_route(link, fid),
                                body={"state": "filed", "agenda": aid, "by": author})
    except SystemExit as stop:
        if FEEDBACK_HELD_REFUSAL not in str(stop.code):
            raise SystemExit(f"{stop.code}; the item stays on {aid}: run sikstack agenda-feedback file {fid} --agenda "
                             f"{aid} --author {shlex.quote(author)} again to record it")
        # another workspace filed it between the read and the mark: what this run wrote is taken back
        if opened is not None:
            _feedback_take_back_agenda(opened)
            raise SystemExit(f"{stop.code}; the item it wrote and the agenda {opened} it opened are taken back, so "
                             f"nothing was filed")
        if written is not None:
            _feedback_take_back_item(aid, written, author)
            raise SystemExit(f"{stop.code}; the item it wrote on {aid} is taken back, so nothing was filed")
        ref = next((entry_ref(aid, name) for name, data in agenda_entries(aid)
                    if isinstance(data, dict) and data.get("source") == source), aid)
        raise SystemExit(f"{stop.code}; {ref} holds it from an earlier run: take it back with sikstack agenda-item "
                         f"delete {ref} --author {shlex.quote(author)}")
    print(f"filed={fid} agenda={aid}")


FEEDBACK_HELD_REFUSAL = "sikstack refused (HTTP 409)"  # wf_cloud_lease.api_call's line for the mark's 409


def _feedback_held_elsewhere(triage, link) -> str:
    """Who holds a piece another project's workspace filed, as one list-style fragment (`project="marketing site"
    (<id>) agenda=A3-k5`), from the GET's `triage` (`state`, `agenda`, and `project`: the project whose workspace
    filed it); "" when it is not Filed, Filed by this checkout's project, or sikstack named no holder (an older one:
    the mark's 409 then says it, and what this run wrote is taken back)."""
    if not isinstance(triage, dict) or triage.get("state") != "filed":
        return ""
    holder = triage.get("project")
    pid = holder.get("id") if isinstance(holder, dict) else None
    if not pid or str(pid) == str(link.project):
        return ""
    name = holder.get("name")
    who = f"project={_feedback_token(name)} ({_feedback_token(pid)})" if name else f"project={_feedback_token(pid)}"
    agenda = triage.get("agenda")
    return who + (f" agenda={_feedback_token(agenda)}" if agenda else "")


def _feedback_take_back_item(aid: str, name: str, author: str) -> None:
    """Remove the one item file this run wrote (agenda-item delete's write without its auto-close: the agenda's
    status stays as it was), with its event and a rebuild."""
    path = AGENDA / aid / "entries" / name
    engine_mutation(path)
    path.unlink(missing_ok=True)
    folder = path.parent
    if folder.is_dir() and not any(folder.iterdir()):
        engine_mutation(folder)
        folder.rmdir()
    append_event("agenda_item_deleted", agenda=aid, entry=name, author=author, kind="feedback")
    rebuild_index_and_state()


def _feedback_take_back_agenda(aid: str) -> None:
    """Remove the agenda this run opened, with the item in it: agenda-delete's write, its own lines unprinted."""
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        agenda_delete(argparse.Namespace(agenda_ids=[aid]))


def feedback_dismiss(args: argparse.Namespace) -> None:
    """Dismiss one piece of feedback on sikstack, with an optional one-line reason. Writes nothing here."""
    import wf_cloud_lease
    prog, nothing = "agenda-feedback dismiss", "nothing was dismissed"
    fid = _feedback_id(args.feedback, prog, nothing)
    author = _entry_value(args.author, ENTRY_AUTHOR_RE, ENTRY_AUTHOR_FORM, "--author")
    reason = args.reason.strip() if isinstance(args.reason, str) else ""
    if "\n" in reason or "\r" in reason:
        raise SystemExit(f"{prog}: --reason must be one line ({nothing})")
    link = wf_cloud_lease.api_link(prog, nothing)
    wf_cloud_lease.api_call(link, prog, nothing, "POST", _feedback_route(link, fid),
                            body={"state": "dismissed", "reason": reason or None, "by": author})
    print(f"dismissed={fid}" + (f" reason={reason}" if reason else ""))


def add_feedback_parsers(sub) -> None:
    """agenda-feedback and its three verbs: registered by the entry's build_parser after the agenda's."""
    p = sub.add_parser("agenda-feedback", help="Triage the linked project's feedback (and its feedback sources', the "
                       "other projects of the org whose feedback the org's owner lets this workspace read) onto the "
                       "agenda: list the pieces "
                       "neither filed nor dismissed, file one as a feedback item (source feedback:<id>) on an agenda or "
                       "a new one, or dismiss one; sikstack keeps the mark, so a triaged piece never lists again, on "
                       "any checkout. Needs a linked checkout (/sikstack:link)")
    _one_line_usage_errors(p)
    verbs = p.add_subparsers(dest="verb", required=True, metavar="{list,file,dismiss}")
    q = verbs.add_parser("list", help="The untriaged feedback, newest first: a line per project read (project=<name> "
                         "(<id>) own|source), then one line per piece, its id first, then when, its project, via=plugin "
                         "for a sikstack install's /sikstack:feedback report, channel, value, its page on sikstack "
                         "(url=) and the message; a value sikstack sent with a space in it is JSON-quoted "
                         "(project=\"marketing site\"). Writes nothing")
    q.add_argument("--json", action="store_true", help="the same list as JSON: the projects read, and each piece's id, "
                   "at, product, integration, plugin, channel, value, message, comment, target, url and project")
    q.add_argument("--limit", type=int, default=FEEDBACK_LIMIT[2],
                   help=f"how many, {FEEDBACK_LIMIT[0]} to {FEEDBACK_LIMIT[1]} (default {FEEDBACK_LIMIT[2]})")
    _one_line_usage_errors(q)
    q.set_defaults(func=feedback_list)
    q = verbs.add_parser("file", help="File one piece: a feedback item (its message and its page on sikstack, source "
                         "feedback:<id>) on --agenda, or on a new agenda (--new --title: Open for a person, Proposed for "
                         "an agent, as agenda-add), then the mark filed on sikstack. A failed mark leaves the item and "
                         "one line; run it again and it only records the mark. A piece another project's workspace "
                         "filed is refused before anything is written, naming that project and its agenda")
    q.add_argument("feedback", help="the feedback's id, as agenda-feedback list prints it")
    where = q.add_mutually_exclusive_group(required=True)
    where.add_argument("--agenda", dest="agenda_ids", nargs=1, metavar="AGENDA", help="the agenda it belongs on; "
                       + AGENDA_ID_HELP)
    where.add_argument("--new", action="store_true", help="a new agenda holding it (needs --title)")
    q.add_argument("--title", help="with --new: the new agenda's title, one line of 1 to 200 characters")
    q.add_argument("--author", required=True, help="who files it: " + ENTRY_AUTHOR_FORM)
    _one_line_usage_errors(q)
    q.set_defaults(func=feedback_file)
    q = verbs.add_parser("dismiss", help="Dismiss one piece on sikstack, with an optional reason; it never lists again. "
                         "Writes nothing here")
    q.add_argument("feedback", help="the feedback's id, as agenda-feedback list prints it")
    q.add_argument("--reason", help="one optional line: why")
    q.add_argument("--author", required=True, help="who dismisses it: " + ENTRY_AUTHOR_FORM)
    _one_line_usage_errors(q)
    q.set_defaults(func=feedback_dismiss)
