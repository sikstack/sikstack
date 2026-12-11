"""The web's agenda inbox: its entries' tokens, the applier (with its undo) and the begin step's inbox step. The parser
it re-runs an entry with is a seam bound by the entry (workflow.build_parser); the item kinds come from wf_agenda."""
from __future__ import annotations

import shlex
from pathlib import Path

import wf_stamp
from wf_store import ROOT
from wf_model import AGENDA, AGENDA_ID_RE
from wf_stamp import engine_verdict
from wf_select import normalize_id_args
from wf_section import rebuild_index_and_state
from wf_agenda import ENTRY_NAME_RE

from wf_cloud import _cloud_remove, cloud_scan, _cloud_write_bytes, CloudConflict, CloudError, CloudLock


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "workflow": (
        'build_parser',
    ),
}


# The web's agenda inbox. The web never writes a truth file: each change is a pending entry
# {id, created_at, kind, items, fields, minted_id}, and a linked engine applies it at sync and next
# by running the very agenda command in-process (never main(), whose boundary would begin and commit again).
# Exit 0 is `applied`; 1 (a refusal) or 2 (a usage error) is `refused`, its one line the reason, verbatim; any
# other end (a crash, another exit) sends no result, so the entry stays pending, and the tree is put back as the
# command found it. Each entry's result travels in a batch of its own with exactly the files its command wrote,
# so sikstack's 409 for an entry no longer pending (another checkout applied it) voids only that entry: its files
# are dropped here and sikstack's copy pulled, never applied twice.
CLOUD_INBOX_AT = ("next",)  # besides sync, the commands whose begin step applies the inbox
# `entry` and `accept` (P72) wait for the server to send them: an entry's fields are its `kind`, `body`, and
# optionally `author` and `source`; an add's, an entry's (an item's), a propose's, an item change's and a split's
# author is the web's writer, `person:web` unless the entry names one, so a web add or split is Open at once.
# 0.6.0: `propose` takes the retired `defer`'s place (no fields). The item kinds -- item-done, item-dismiss,
# item-reopen, item-delete -- hold the one agenda id in `items` and its items' full file names in `fields.entries`
# (never a brief tail: the web reads the names, so they are never ambiguous). `split` holds the agenda it splits in
# `items`, the items it moves in `fields.entries`, the new agenda's title in `fields.title` and its id, minted as an
# add's is, in `minted_id`. An old pending `defer` is refused with one line and never run.
CLOUD_INBOX_COMMANDS = {"add": "agenda-add", "edit": "agenda-edit", "move": "agenda-move", "propose": "agenda-propose",
                        "solve": "agenda-solve", "drop": "agenda-drop", "reopen": "agenda-reopen",
                        "delete": "agenda-delete", "entry": "agenda-item add", "accept": "agenda-accept",
                        "item-done": "agenda-item done", "item-dismiss": "agenda-item dismiss",
                        "item-reopen": "agenda-item reopen", "item-delete": "agenda-item delete", "split": "agenda-split"}
CLOUD_INBOX_RETIRED = {"defer": "Deferred is gone since 0.6.0, so propose the agenda back instead (kind propose)"}
CLOUD_INBOX_ITEM_KINDS = ("item-done", "item-dismiss", "item-reopen", "item-delete")
CLOUD_INBOX_AUTHOR = "person:web"
CLOUD_INBOX_MAX = 500  # entries tried in one step (a bound: the rest wait for the next sync)


def _cloud_inbox_id_shown(raw) -> str:
    return raw if isinstance(raw, str) and len(raw) <= 40 and raw.isprintable() else "that value"


def cloud_inbox_tokens(entry: dict, prog: str) -> tuple:
    """(argv, None) for an entry's agenda command, or (None, its usage line) when it is refused unrun: a retired
    kind (`defer`), an unknown kind, any id (items, add's and split's minted id, move's --before/--after) that does
    not fullmatch AGENDA_ID_PATTERN, or, for an item kind or a split, not exactly one agenda in `items` or an entry
    name in `fields.entries` off the item file name form. Brief forms are never resolved here: numbers are reused (no
    tombstone), so a brief id could name a re-minted agenda. Texts go as --flag=value, so a value starting with a
    dash stays a value."""
    kind = entry.get("kind")
    if isinstance(kind, str) and kind in CLOUD_INBOX_RETIRED:
        return None, (f"{prog}: error: the inbox entry's kind {kind} is retired: {CLOUD_INBOX_RETIRED[kind]}; nothing ran")
    cmd = CLOUD_INBOX_COMMANDS.get(kind) if isinstance(kind, str) else None
    if cmd is None:
        return None, (f"{prog}: error: the inbox entry's kind {_cloud_inbox_id_shown(kind)} is not an agenda change "
                      f"(one of {', '.join(CLOUD_INBOX_COMMANDS)}): nothing ran")
    fields = entry.get("fields") if isinstance(entry.get("fields"), dict) else {}
    items = entry.get("items") if isinstance(entry.get("items"), list) else []
    ids = [entry.get("minted_id")] if kind == "add" else list(items)
    if kind == "move":
        ids += [fields[k] for k in ("before", "after") if fields.get(k) is not None]
    if kind == "split":
        ids.append(entry.get("minted_id"))
    for raw in ids:
        if not (isinstance(raw, str) and AGENDA_ID_RE.fullmatch(raw)):
            return None, (f"{prog} {cmd}: error: {_cloud_inbox_id_shown(raw)} is not a full agenda id (like A7-m3): "
                          "the inbox applies full ids only, so nothing ran")
    names = []
    if kind in CLOUD_INBOX_ITEM_KINDS or kind == "split":
        if len(items) != 1:
            return None, (f"{prog} {cmd}: error: an inbox {kind} names exactly one agenda in items, got {len(items)}: "
                          "nothing ran")
        names = fields.get("entries") if isinstance(fields.get("entries"), list) else []
        if not names:
            return None, f"{prog} {cmd}: error: an inbox {kind} names its items in fields.entries, got none: nothing ran"
        for raw in names:
            if not (isinstance(raw, str) and ENTRY_NAME_RE.fullmatch(raw)):
                return None, (f"{prog} {cmd}: error: {_cloud_inbox_id_shown(raw)} is not an item's full file name "
                              "(like 20261125T010203.000004Z-hnj0.json): the inbox applies full names only, so nothing ran")

    def text(flag: str, key: str) -> list:
        value = fields.get(key)
        return [f"--{flag}={value}"] if isinstance(value, str) else []

    author = [f"--author={fields['author'] if isinstance(fields.get('author'), str) else CLOUD_INBOX_AUTHOR}"]
    words = cmd.split()
    if kind == "add":
        return words + [f"--id={entry['minted_id']}"] + author + text("title", "title") + text("note", "note"), None
    if kind == "entry":
        source = [f"--source={fields['source'] if isinstance(fields.get('source'), str) else 'web:inbox'}"]
        return words + items + author + source + text("kind", "kind") + text("body", "body"), None
    if kind in CLOUD_INBOX_ITEM_KINDS:
        return words + [f"{items[0]}/{name}" for name in names] + author, None
    if kind == "split":
        return words + items + names + author + text("title", "title") + [f"--id={entry['minted_id']}"], None
    if kind == "propose":
        return words + items + author, None
    if kind == "edit":
        return words + items + text("title", "title") + text("note", "note"), None
    if kind == "move":
        place = [f"--{k}" for k in ("first", "last") if fields.get(k) is True]
        place += [f"--{k}={fields[k]}" for k in ("before", "after") if isinstance(fields.get(k), str)]
        return words + items + place, None
    extra = text("outcome", "outcome") if kind == "solve" else text("reason", "reason") if kind == "drop" else []
    return words + items + extra, None


def cloud_inbox_run(parser: argparse.ArgumentParser, tokens: list) -> tuple:
    """(exit, line) of one agenda command run in-process: parsed by `parser`, its ids normalized, its function
    called, stdout and stderr captured. The line: a refusal's message, a usage error's one line, or an applied
    command's first output line. An exception other than SystemExit propagates (the caller undoes it)."""
    import contextlib
    import io
    out, err, cmd = io.StringIO(), io.StringIO(), " ".join(tokens[:2]) if tokens[0] == "agenda-item" else tokens[0]
    saved = parser.error
    parser.error = lambda message: parser.exit(2, f"{parser.prog} {cmd}: error: {message}\n")
    code, line = 0, None
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            args = parser.parse_args(tokens)
            normalize_id_args(args)
            result = args.func(args)
        code = 0 if result is None or isinstance(result, tuple) else int(result or 0)
    except SystemExit as stop:
        if stop.code is None:
            code = 0
        elif isinstance(stop.code, int):
            code = stop.code
        else:
            code, line = 1, str(stop.code)
    finally:
        parser.error = saved
    if line is None:
        shown_lines = [l for l in (err.getvalue() if code else out.getvalue() or err.getvalue()).splitlines() if l.strip()]
        line = (shown_lines[-1] if code else shown_lines[0]) if shown_lines else ""
    return code, line.strip() or f"{cmd} exited {code} with no message"


def _cloud_agenda_snapshot() -> dict:
    """{path: bytes} of every file under works/agenda/ (an item folder is removed whole by agenda-delete)."""
    snap = {}
    if AGENDA.is_dir():
        for path in AGENDA.rglob("*"):
            if path.is_file():
                try:
                    snap[str(path)] = path.read_bytes()
                except OSError:
                    pass
    return snap


def _cloud_inbox_undo(undo: dict, snap: dict, pre: dict, cache: dict) -> int:
    """Put the tree back as one entry's command found it: every file it wrote (noted before the write) and the
    agenda folders, then the generated files rebuilt. Returns how many truth-set paths still differ."""
    def remove(path: Path) -> None:
        try:
            path.unlink()
        except FileNotFoundError:
            return
        try:
            rel = path.relative_to(ROOT).as_posix()
        except ValueError:
            return
        _cloud_remove(rel)
    for key, data in undo.items():
        path = Path(key)
        if data is None:
            remove(path)
        elif data is not False:
            _cloud_write_bytes(path, data)
    for key, data in snap.items():
        path = Path(key)
        try:
            same = path.is_file() and path.read_bytes() == data
        except OSError:
            same = False
        if not same:
            _cloud_write_bytes(path, data)
    if AGENDA.is_dir():
        for path in sorted(AGENDA.rglob("*"), reverse=True):
            if path.is_file() and str(path) not in snap:
                remove(path)
    rebuild_index_and_state()
    post = cloud_scan(cache)
    return sum(1 for rel in set(pre) | set(post) if pre.get(rel) != post.get(rel))


def cloud_inbox_apply(session: CloudSession, parser: argparse.ArgumentParser, entry: dict) -> tuple:
    """Apply one entry and report it: (outcome, line). Outcomes: applied, refused, pending (no result sent:
    the entry stays pending) and conflict (sikstack refused the batch with 409: this checkout's change dropped,
    sikstack's copy pulled). A network error mid-push propagates: the batch stays journaled and is resent."""
    eid, kind = entry["id"], entry.get("kind")
    tokens, unrun = cloud_inbox_tokens(entry, parser.prog)
    items = entry.get("items") if isinstance(entry.get("items"), list) else []
    named = [entry.get("minted_id")] if kind == "add" else items + ([entry.get("minted_id")] if kind == "split" else [])
    what = " ".join([CLOUD_INBOX_COMMANDS.get(kind, "agenda") if isinstance(kind, str) else "agenda"]
                    + [_cloud_inbox_id_shown(x) for x in named][:5] + (["..."] if len(named) > 5 else []))
    undo, snap, pre = {}, {}, {}
    if tokens is None:
        code, line = 2, unrun
    else:
        pre, snap = cloud_scan(session.cache), _cloud_agenda_snapshot()
        crash, wf_stamp._CLOUD_UNDO = None, {}
        try:
            code, line = cloud_inbox_run(parser, tokens)
        except BaseException as exc:  # noqa: BLE001 - any crash leaves the entry pending, the tree as it was
            crash = exc
        finally:
            undo, wf_stamp._CLOUD_UNDO = wf_stamp._CLOUD_UNDO, None
        if crash is not None or code not in (0, 1, 2):
            left = _cloud_inbox_undo(undo, snap, pre, session.cache)
            if crash is not None and not isinstance(crash, Exception):
                raise crash
            why = f"{crash.__class__.__name__} inside the command" if crash is not None else f"the command exited {code}"
            return "pending", (f"inbox {eid}: left pending ({what}): {why}; "
                               + (f"{left} file(s) could not be put back: run sync" if left else "its changes were undone"))
    planned = []
    if code == 0:
        post = cloud_scan(session.cache)
        changed = {rel for rel in set(pre) | set(post) if pre.get(rel) != post.get(rel)}
        session.pre = pre
        planned = session._diff(post, skip=(set(session.base["files"]) | set(post)) - changed)
        result = {"id": eid, "state": "applied", "exit": 0}
    else:
        if undo:  # a refusal writes nothing; anything one left is undone, so its result carries no file
            _cloud_inbox_undo(undo, snap, pre, session.cache)
        result = {"id": eid, "state": "refused", "reason": line, "exit": code}
    try:
        session.send(planned, inbox=[result], command=shlex.join(tokens) if tokens else f"inbox {eid}")
    except CloudConflict as exc:
        if code == 0:
            _cloud_inbox_undo(undo, snap, pre, session.cache)
            session._pull(cloud_scan(session.cache), strict=False)
        gone = [c for c in exc.conflicts if isinstance(c, dict) and c.get("inbox") == eid]
        why = (f"sikstack holds it {gone[0].get('state') or 'resolved'} already (another checkout)" if gone
               else f"sikstack refused its batch ({len(exc.conflicts)} conflict(s): run sync)")
        return "conflict", (f"inbox {eid}: not applied here ({what}): {why}; "
                            + ("this checkout's change was dropped and sikstack's copy pulled" if code == 0 else "nothing was sent"))
    except CloudError as exc:
        if session.journal() is not None:  # sent, or about to be: the journal resends it at the next command
            raise
        if code == 0:
            _cloud_inbox_undo(undo, snap, pre, session.cache)
        return "pending", f"inbox {eid}: left pending ({what}): {exc}"
    if code == 0:
        return "applied", f"inbox {eid}: applied ({what}): {line}"
    return "refused", f"inbox {eid}: refused, exit {code} ({what}): {line}"


def cloud_inbox_step(session: CloudSession) -> bool:
    """The web's agenda inbox, applied by a linked engine inside its lock: entries oldest first, each as its
    agenda command, each result in a batch of its own with the files that command wrote; one line printed per
    entry. Skipped while a journal is open (a push to resend, an interrupted command), and when P1 counted
    nothing pending. After a 409 the inbox is read again, so an entry another checkout took is not tried. A stale
    process (judged after the pull) applies and answers nothing: an older engine's refusal is never sikstack's final
    answer, so every entry stays pending for a current engine. True when an entry was tried (the disk may have
    changed: the caller scans again)."""
    if session.inbox_pending == 0 or session.journal() is not None:
        return False
    if engine_verdict()["stale"]:
        return False
    with CloudLock():
        parser, tried = None, set()
        while len(tried) < CLOUD_INBOX_MAX:
            entries = session._ask("GET", "inbox").get("entries")
            todo = [e for e in (entries if isinstance(entries, list) else [])
                    if isinstance(e, dict) and isinstance(e.get("id"), str) and e["id"] not in tried]
            if not todo:
                return bool(tried)
            parser = parser or build_parser()
            again = False
            for entry in todo[:CLOUD_INBOX_MAX - len(tried)]:
                tried.add(entry["id"])
                outcome, line = cloud_inbox_apply(session, parser, entry)
                print(line)
                if outcome == "conflict":
                    again = True
                    break
            if not again:
                return True
    return bool(tried)
