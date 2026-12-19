"""`sync` (status, diff, keep, the run) and `add_cloud_parsers`."""
from __future__ import annotations

import argparse
import difflib
import sys
from datetime import datetime

from wf_store import ROOT
from wf_stamp import engine_judge_held, engine_refuse_stale, engine_verdict, ENGINE_STAMP_REL
from wf_card import _one_line_usage_errors
from wf_net import SIGNIN_WAIT

from wf_cloud import (
    cloud_cold, cloud_kind, cloud_linked, _cloud_remove, cloud_scan, cloud_stop_line, cloud_truth_rel,
    _cloud_write_bytes, CloudError, CloudLock, _sha,
)
from wf_cloud_lease import _cloud_count, cloud_rebuild
from wf_cloud_inbox import cloud_inbox_step
from wf_cloud_session import CloudSession
from wf_cloud_link import cloud_link
from wf_cloud_unlink import cloud_keep_check, cloud_rel_arg, cloud_sign_in, cloud_unlink


def cloud_differences(session: CloudSession, running: bool) -> list:
    """[(state, rel, here's facts, sikstack's facts)] for every path that differs between the disk, base.json and
    sikstack. States: differs, here only, cloud only, deleted here, deleted in sikstack, interrupted (a change on
    disk left by a command that stopped midway)."""
    manifest = session._ask("GET", f"manifest?since={session.base['head']}")
    changes = {c["path"]: c for c in manifest.get("changes") or [] if isinstance(c, dict) and cloud_truth_rel(c.get("path"))}
    disk, files, rows = cloud_scan(session.cache), session.base["files"], []
    for rel in sorted(set(files) | set(disk) | set(changes)):
        b, here, c = files.get(rel), disk.get(rel), changes.get(rel)
        if here is None and cloud_cold(rel):
            continue  # cold: held in sikstack, never on this disk until fetched (evicted, or never pulled)
        if cloud_kind(rel) == "append":
            c = None  # sikstack's lines are never pulled here: only this disk's unsent lines can differ
        bsha = (b or {}).get("sha256")
        csha = bsha if c is None else (None if c.get("deleted") else c.get("sha256"))
        here_changed, cloud_changed = here != bsha, csha != bsha
        if (not here_changed and not cloud_changed) or here == csha:
            continue  # unchanged, or both sides agree (the next command fixes the base)
        if here_changed and cloud_changed:
            state = "deleted here" if here is None else ("deleted in sikstack" if csha is None else "differs")
        elif here_changed:
            state = "interrupted" if running else "here only"
        else:
            state = "cloud only"
        since = f"r{b.get('rev')}" if b else "the link"
        if here is None:
            here_fact = f"deleted since {since}" if b else "absent"
        else:
            mtime = datetime.fromtimestamp((ROOT / rel).stat().st_mtime).astimezone().replace(microsecond=0).isoformat()
            here_fact = (f"changed since {since}" if b else "new") if here_changed else f"unchanged since {since}"
            here_fact += f" ({mtime})"
        if c is None:
            cloud_fact = f"r{b.get('rev')} (unchanged)" if b else "no record"
        else:
            cloud_fact = f"r{c.get('rev')}" + (" deleted" if c.get("deleted") else "")
        rows.append((state, rel, here_fact, cloud_fact))
    session.cloud_head = manifest.get("head")
    return rows


def cloud_sync(args: argparse.Namespace) -> int:
    """sync: pull clean sikstack changes, push clean local ones, apply the agenda inbox, list what remains (exit 1
    while anything differs). --diff <path>, --keep local|cloud <path>..., --status. Never resolves a mismatch on
    its own."""
    if not cloud_linked():
        raise SystemExit("this checkout is not linked (no [cloud] table in config.toml): sync is for a linked checkout")
    if sum(bool(x) for x in (args.diff is not None, args.keep is not None, args.status)) > 1:
        raise SystemExit("sync takes one of --diff, --keep and --status at a time")
    if args.keep is not None and not args.paths:
        raise SystemExit("sync --keep needs at least one path: it never resolves everything at once "
                         "(sync lists them; nothing was changed)")
    if args.keep is None and args.paths:
        raise SystemExit("sync takes paths only with --keep local|cloud (nothing was changed)")
    paths = list(dict.fromkeys(cloud_rel_arg(p) for p in args.paths))
    try:
        if args.status:
            return cloud_sync_status(CloudSession(["sync", "--status"]))
        if args.diff is not None:
            return cloud_sync_diff(CloudSession(["sync", "--diff"]), cloud_rel_arg(args.diff))
        with CloudLock():
            tokens = ["sync"] + (["--keep", args.keep] + paths if args.keep else [])
            return cloud_sync_run(CloudSession(tokens), args.keep, paths)
    except Exception as exc:  # noqa: BLE001 - a CloudError's line, or any other failure named in one
        raise SystemExit(cloud_stop_line(exc, "sync"))


def _cloud_sync_head(session: CloudSession) -> dict:
    info = session._ask("GET", "head")
    if str(info.get("project_id")) != session.link.project:
        raise CloudError(f"sikstack answered for project {info.get('project_id')}, not {session.link.project}: "
                         "this checkout's link is broken, and nothing was changed")
    session.inbox_pending = info.get("inbox_pending")
    session.feedback_untriaged = _cloud_count(info.get("feedback_untriaged"))
    raw_caps = info.get("capabilities")
    session.server_capabilities = frozenset(c for c in raw_caps if isinstance(c, str)) if isinstance(raw_caps, list) else frozenset()
    return info


def cloud_sync_status(session: CloudSession) -> int:
    info = _cloud_sync_head(session)
    entry = session.journal()
    rows = cloud_differences(session, bool(entry and entry.get("state") == "running"))
    here = sum(1 for r in rows if r[0] in ("here only", "interrupted"))
    differ = sum(1 for r in rows if r[0] in ("differs", "deleted here", "deleted in sikstack"))
    print(f"store=cloud server={session.link.server} project={session.link.project} head=r{info.get('head')} "
          f"base=r{session.base['head']} here={here} differ={differ} inbox={info.get('inbox_pending', 0)}"
          + (f" journal={entry.get('state')}" if entry else ""))
    return 0


def cloud_sync_diff(session: CloudSession, rel: str) -> int:
    _cloud_sync_head(session)
    item, cloud = session.fetch([rel]).get(rel, (None, b""))
    path = ROOT / rel
    here = path.read_bytes() if path.is_file() else b""
    if item is not None and here == cloud and path.is_file():
        print(f"no difference: {rel} (r{item.get('rev')})")
        return 0
    left = f"sikstack/{rel} " + (f"(r{item.get('rev')})" if item is not None else "(no record)")
    right = f"here/{rel}" + ("" if path.is_file() else " (absent)")
    try:
        a, b = cloud.decode("utf-8").splitlines(keepends=True), here.decode("utf-8").splitlines(keepends=True)
    except UnicodeDecodeError:
        print(f"binary content differs: {left} {len(cloud)} bytes, {right} {len(here)} bytes")
        return 0
    for line in difflib.unified_diff(a, b, left, right):
        sys.stdout.write(line if line.endswith("\n") else line + "\n")
    return 0


def cloud_keep(session: CloudSession, side: str, paths: list, running) -> None:
    """sync --keep local|cloud <path>...: the operator's choice, path by path. local pushes the disk's copy
    over sikstack's current revision (a deliberate overwrite, recorded with this command); cloud writes sikstack's
    copy over the disk."""
    got, files = session.fetch(paths), session.base["files"]
    if side == "cloud":
        done = 0
        try:
            for rel in paths:
                if rel in got:
                    item, data = got[rel]
                    _cloud_write_bytes(ROOT / rel, data)
                    entry = {"rev": item.get("rev"), "sha256": item.get("sha256"), "kind": cloud_kind(rel)}
                    if entry["kind"] == "append":
                        entry["offset"] = len(data)
                    files[rel] = entry
                else:
                    _cloud_remove(rel)
                    files.pop(rel, None)
                done += 1
        except OSError as exc:  # the paths kept before it are recorded; this one and the rest are as they were
            session.save_base()
            raise CloudError(f"{paths[done]} could not be written here ({exc.__class__.__name__}: {exc.strerror or exc}): "
                             f"{done} path(s) before it are kept; fix it, then run sync --keep cloud again")
        session.save_base()
        cloud_rebuild(paths)
        print(f"kept sikstack's copy of {len(paths)} path(s): the disk holds it now")
        return
    planned, session.pre = [], {}
    for rel in paths:
        path, cloud = ROOT / rel, got.get(rel)
        rev = cloud[0].get("rev") if cloud else None
        if path.is_file():
            data = path.read_bytes()
            if cloud and cloud[0].get("sha256") == _sha(data):
                entry = {"rev": rev, "sha256": cloud[0].get("sha256"), "kind": cloud_kind(rel)}
                if entry["kind"] == "append":
                    entry["offset"] = len(data)
                files[rel] = entry
                continue
            if cloud_kind(rel) == "append":  # its unsent lines, never a put over sikstack's whole log
                session.settle_appends()
                data, b = path.read_bytes(), files.get(rel) or {}
                offset = b.get("offset") if b.get("kind") == "append" and isinstance(b.get("offset"), int) else 0
                op = session._append_op(rel, data, offset if _sha(data[:offset]) == b.get("sha256") else 0,
                                        b.get("rev"), _sha(data))
                if op:
                    planned.append(op)
                continue
            planned.append(session._put_op(rel, data, rev, _sha(data)))
        elif cloud:
            planned.append(({"op": "delete", "path": rel, "base_rev": rev, "origin": "command"}, None, rel))
        else:
            files.pop(rel, None)
    session.save_base()
    if planned:
        session.send(planned, resume=running)
    print(f"kept this checkout's copy of {len(paths)} path(s): sikstack holds it now")


def cloud_sync_run(session: CloudSession, keep, paths: list) -> int:
    """sync's run under the lock. A stale process (an older engine than the stamp) refuses --keep before anything is
    sent or written, judging this disk's stamp and the one sikstack holds; a plain sync pulls, then judges, and then
    sends nothing and applies no inbox entry: it lists what differs, read-only. The resend of a journaled batch is an
    earlier command's push, finished as that command composed it."""
    _cloud_sync_head(session)
    if keep:
        engine_judge_held((session.fetch([ENGINE_STAMP_REL]).get(ENGINE_STAMP_REL) or (None, None))[1],
                          f"{ENGINE_STAMP_REL} in sikstack")
        engine_refuse_stale()
        cloud_keep_check(session, paths, keep)
    notes = []
    entry = session.journal()
    if entry and entry.get("state") == "pushing" and isinstance(entry.get("batches"), list):
        try:  # the last command's push, resent with its batch ids (sikstack applies each once)
            session._push([str(b) for b in entry["batches"]])
        except CloudError as exc:
            notes.append(str(exc))
        entry = session.journal()
    running = entry if entry and entry.get("state") == "running" else None
    if keep:
        cloud_keep(session, keep, paths, running)
        entry = session.journal()
        running = entry if entry and entry.get("state") == "running" else None
        session._pull(cloud_scan(session.cache), strict=False)  # sikstack's clean changes, so the base catches up
    else:
        mismatch = session._pull(cloud_scan(session.cache), strict=False)
        if engine_verdict()["stale"]:  # judged after the pull: read-only, nothing sent and the inbox left pending
            pass
        elif running is None:  # an interrupted command's changes wait for the operator's --keep
            session.pre = cloud_scan(session.cache)
            try:
                session.read_leases(session.pre)  # a phase leased elsewhere: its folder's divergences are put back first
                if session.put_back_leased(session.pre):
                    session.pre = cloud_scan(session.cache)
                session.commit(skip=mismatch)
            except CloudError as exc:
                notes.append(str(exc).replace(": run sync", ""))
            cloud_inbox_step(session)  # an interrupted command's files wait for --keep, and so does the inbox
        elif session.inbox_pending:
            notes.append(f"the agenda inbox waits ({session.inbox_pending} change(s)): it is applied once the "
                         "interrupted command's files are resolved")
    session.say_put_back()
    rows = cloud_differences(session, running is not None)
    session.save_cache()
    if running is not None and not any(r[0] == "interrupted" for r in rows):
        session.clear_journal()
        notes.append(f"the interrupted command ({running.get('command') or 'unknown'}) is resolved: its journal is cleared")
    for note in notes:
        print(note)
    for state, rel, here_fact, cloud_fact in rows:
        print(f"{state}  {rel}  here: {here_fact}  sikstack: {cloud_fact}")
    if rows:
        print(f"{len(rows)} path(s) differ between this checkout and sikstack: sync --diff <path> shows one, "
              "sync --keep local|cloud <path>... resolves it")
        return 1
    print(f"in sync: head=r{session.cloud_head} base=r{session.base['head']}")
    return 1 if any(n.startswith("this change is on disk") for n in notes) else 0


def _add_link_args(p) -> None:
    """link's arguments (sign-in, its old name, takes the same)."""
    p.add_argument("address", nargs="?", default=None,
                   help="the project's page address, <server>/projects/<project-id> (none: the connect page's pick, or a "
                        "linked checkout's own project)")
    p.add_argument("--data-dir", default=None, dest="data_dir",
                   help="the plugin's data folder (default: $CLAUDE_PLUGIN_DATA, else "
                        "${CLAUDE_CONFIG_DIR:-~/.claude}/plugins/data/sikstack-sikstack)")
    p.add_argument("--paste-key", action="store_true", dest="paste_key",
                   help="read a workspace key at a prompt (one stdin line when not a terminal) instead of the connect "
                        "page; needs the address")
    p.add_argument("--release", action="store_true", dest="release",
                   help="first release this install from the account that claimed it (a wrong account), then go on: "
                        "always a new code, never a pending one")
    p.add_argument("--no-browser", action="store_true", dest="no_browser", help="print the connect page's address without opening it")
    p.add_argument("--wait", type=int, default=SIGNIN_WAIT, help=f"seconds to wait in this run (default {SIGNIN_WAIT})")
    p.add_argument("--phase-join", action="store_true", dest="phase_join", help=argparse.SUPPRESS)  # worktree start's step


def add_cloud_parsers(sub) -> None:
    """Link, sign-in (link's old name), unlink, sync: this part's commands, registered by the entry's build_parser in
    their place."""
    p = sub.add_parser("link", help="Link this checkout to sikstack (cloud mode): sikstack becomes the truth for works/ and docs/, and every command syncs at its boundary (the /sikstack:link skill runs it). With the project's page address, <server>/projects/<project-id> (a trailing section such as /workspace is the same project), a workspace key already saved for that project is tried first; with none, or one sikstack refuses, it goes through the connect page for that project. With no address it goes through the connect page, where you pick the org and an existing or a new project; in a linked checkout whose key is gone, it gives the [cloud] table's own project a new key there and changes nothing else. The connect page: it prints a short code and the page's address (and opens it, unless --no-browser), then waits while you confirm the code there, at most --wait seconds a run (exit 3: run it again to go on with the same code); a declined or expired code ends with one line. No setup is needed: the install id is made in the plugin's data folder when it holds none (--data-dir, else $CLAUDE_PLUGIN_DATA, else ${CLAUDE_CONFIG_DIR:-~/.claude}/plugins/data/sikstack-sikstack), and the server (the address's, else SIKSTACK_SERVER, else setup's, else https://sikstack.com) registers it. On approval the key is kept first, in $XDG_CONFIG_HOME/sikstack/workspace-keys.json (folder 0700, file 0600, never printed; a key the pre-plugin engine kept in $XDG_CONFIG_HOME/hi2vi/workspace-keys.json is still read), so a probe that fails after it names sikstack link <server>/projects/<project-id>, which then links with no page. --paste-key (with the address) reads the key at a prompt instead (one stdin line when not a terminal), never on the command line. --release first frees the install from the account that claimed it (a wrong account), always with a new code. The link itself is the [cloud] table of .sikstack/config.toml. An empty project in sikstack gets this checkout's files; one that already holds files is joined only from an unused install or an equal set (a cold file absent here counts as equal), else the differences are listed. Once sikstack holds them, the cold set leaves the disk: archived phases, docs/versions, docs/reference, docs/index.json and the event log's sent lines (a join never takes them); every command after a landed push does the same. Run in a phase's worktree of an unlinked host, it links the default checkout, which takes that phase in flight. Refused, nothing written: at root, with a phase in flight on a stream that it cannot take or another worktree, with uncommitted changes in the workflow repo (the generated files aside), when already linked (a key here), http:// to a non-local host, a key file open to group or others. Prints store=cloud server= project= head=")
    _add_link_args(p)
    p.set_defaults(func=cloud_link)
    _one_line_usage_errors(p)

    p = sub.add_parser("sign-in", help="Kept for 0.13.x: link under its old name (the old sign-in skill became /sikstack:link). Prints one line saying so, then runs link with the same arguments")
    _add_link_args(p)
    p.set_defaults(func=cloud_sign_in)
    _one_line_usage_errors(p)

    p = sub.add_parser("unlink", help="Return a linked checkout to local mode: pull to sikstack's head (refused on a mismatch: sync first), push what is here, bring every cold file back from sikstack (archived phases, doc versions, docs/reference, docs/index.json, checked by sha; the whole event log), remove .hi2vi/; then commit the workflow repo once. Any cold file sikstack cannot give back refuses, still linked. The key stays in user config (revoke it on the project's page). --from-disk: offline, keep the disk as it is plus every cold file this checkout's cache holds at sikstack's bytes (written back to its own path), keep each archived folder it cannot fill by its archive name with HELD_IN_SIKSTACK.md naming the files only sikstack holds (its phase id stays spent), and say what it cannot hold, the cold files by prefix")
    p.add_argument("--from-disk", action="store_true", dest="from_disk", help="the offline way back: no request; the disk becomes the truth as it is")
    p.set_defaults(func=cloud_unlink)
    _one_line_usage_errors(p)

    p = sub.add_parser("sync", help="A linked checkout's mismatch tool: pull clean sikstack changes, push clean local ones, apply the web's pending agenda changes (each as its agenda command, one line each; next applies them too), then list what remains, one line per path (differs, here only, cloud only, deleted here, deleted in sikstack, interrupted), exit 1 while anything differs. --diff PATH: a unified diff of sikstack's copy against the disk. --keep local|cloud PATH...: resolve those paths only (local pushes the disk's copy over sikstack's revision, cloud writes sikstack's copy over the disk); never without a path. --status: one line, store=cloud server= project= head= base= here= differ= inbox=")
    p.add_argument("--diff", metavar="PATH", help="show sikstack's copy against the disk for one path")
    p.add_argument("--keep", choices=("local", "cloud"), help="resolve the named paths with this side's copy")
    p.add_argument("--status", action="store_true", help="one line: the head, the base and the counts")
    p.add_argument("paths", nargs="*", help="--keep only: the paths to resolve")
    p.set_defaults(func=cloud_sync)
    _one_line_usage_errors(p)
