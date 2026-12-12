"""The link the engine's API verbs share (`api_link`, `api_call`), the settled pull, this checkout's id, the phase
leases and their reads, the post-pull rebuild."""
from __future__ import annotations

import hashlib
import json
import os
import re

from wf_store import ROOT
from wf_model import read_json
from wf_stamp import engine_verdict
from wf_ids import all_active_phases, phase_dirs, phase_execution
from wf_select import current_stream
from wf_section import rebuild_index_and_state
from wf_net import _CloudWire, _cloud_handlers

from wf_cloud import (
    cloud_kind, cloud_linked, cloud_note_refused, cloud_refused_line, cloud_scan, cloud_truth_rel, CloudError,
    CloudKeyRefused, CloudLink, CloudUnreachable, _sha,
)


CLOUD_ACTIVE_PHASE_FILE = re.compile(r"works/phases/active/([^/]+)/.+")
CLOUD_PUT_BACK = "put-back"  # .hi2vi/put-back/<path>: this disk's copy of a file the begin step put back (never synced)


def cloud_phase_checkout() -> bool:
    """True when this linked checkout is a worktree phase's own (its workflow branch is a stamped phase's stream)."""
    return current_stream(all_active_phases()) is not None


def _cloud_count(raw):
    """A count sikstack named (a non-negative int), else None."""
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0 else None


def cloud_rebuild(rels) -> None:
    """The generated files after the disk took files from sikstack. The engine stamp's verdict is taken here first,
    so a stamp the pull just brought is the one judged (an older engine than it rebuilds nothing)."""
    engine_verdict()
    rebuild_index_and_state()


# The link the engine's other API verbs share (the design verbs, agenda-feedback): this checkout's [cloud] link and its
# workspace key, over this module's transport, with one line for every way a request can fail. They touch no workspace
# truth by themselves, so they never cross the cloud boundary on their own account.
API_SIGNIN_LINE = ("this checkout is not linked to sikstack (no [cloud] table in config.toml): run /sikstack:link "
                   "(or sikstack link <server>/projects/<project-id>) first")


def api_link(prog: str, nothing: str) -> CloudLink:
    """The linked checkout's CloudLink (server, project, key), or one line: the link line when unlinked."""
    if not cloud_linked():
        raise SystemExit(f"{prog}: {API_SIGNIN_LINE} ({nothing})")
    try:
        return CloudLink()
    except CloudError as exc:
        raise SystemExit(f"{prog}: {exc}")


def api_call(link: CloudLink, prog: str, nothing: str, method: str, path: str, body=None,
             content_type: str = "application/json", fallback: bool = False, idle=None, unsure=None) -> dict:
    """One request to `<server><path>` with the workspace key as the Bearer; the 2xx answer's JSON, else one line
    (the server's own words with their status, a block in front of it, or sikstack unreachable), the key never in it.
    `idle` is the request's own idle limit once connected, from sending the body through to the answer (the connect,
    with the TLS handshake, keeps CLOUD_TIMEOUT; None: CLOUD_TIMEOUT throughout). `unsure`, when given, ends the
    unreachable line instead of `nothing` once the whole request has been handed to the socket (_CloudWire.asked): a
    connection lost or silent after that may have delivered it; one before it (a refusal, a stalled set-up, a failure
    partway through the send) keeps `nothing`. An HTTP error answer keeps its own line.
    A dict or list `body` is sent as JSON; bytes as they are, under `content_type`. `fallback`: sikstack's own 401 or
    403 raises CloudKeyRefused instead (link trying a saved key). In a linked checkout, sikstack's own 401, or its
    scope 403, reads as the begin step's and a push's do (cloud_refused_line: the key refused, link and unlink
    --from-disk named), and is remembered so `link` re-keys; an old [design] table's link keeps the Keys-page hint."""
    import urllib.request
    import wf_setup

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    headers = {"Authorization": "Bearer " + link._key, "Accept": "application/json",
               "X-Sikstack-Checkout": link.checkout, "X-Sikstack-Engine": link.engine,
               "User-Agent": wf_setup.user_agent()}
    if isinstance(body, (dict, list)):
        body = json.dumps(body, ensure_ascii=False).encode("utf-8")
    if body is not None:
        headers["Content-Type"] = content_type
    wire = _CloudWire(idle=idle)
    handlers = [NoRedirect()] + _cloud_handlers(wire) + ([urllib.request.ProxyHandler({})] if link.local else [])
    request = urllib.request.Request(f"{link.server}{path}", data=body, method=method, headers=headers)
    try:
        status, raw, kind = link._exchange(urllib.request.build_opener(*handlers), request, wire)
    except CloudUnreachable as exc:
        raise SystemExit(f"{prog}: sikstack is not reachable at {link.server} ({exc}): "
                         f"{unsure if unsure and wire.asked else nothing}")
    blocked = wf_setup.block_line(status, raw, kind, link._key)
    if blocked:
        raise SystemExit(f"{prog}: the request to {link.server} was {blocked}, by something in front of it ({nothing})")
    try:
        payload = json.loads(raw.decode("utf-8")) if raw else {}
    except (UnicodeDecodeError, ValueError):
        payload = {}
    payload = payload if isinstance(payload, dict) else {}
    if 200 <= status < 300:
        return payload
    detail = payload.get("detail") if payload.get("detail") is not None else payload.get("error")
    if isinstance(detail, list) and detail and isinstance(detail[0], dict):
        detail = detail[0].get("msg")
    detail = " ".join(str(detail).split())[:300] if detail else f"HTTP {status}"
    if fallback and status in (401, 403):
        raise CloudKeyRefused(f"sikstack refused (HTTP {status})", status)
    refused = status == 401 or (status == 403 and re.search(r"\bscope\b", detail) is not None)
    if refused and cloud_linked():
        cloud_note_refused(link._key, status)
        line = f"{prog}: {cloud_refused_line(link.server, status, nothing)}"
        raise SystemExit(line.replace(link._key, "<key>") if link._key else line)
    hint = {401: "; make a workspace key under Keys on the project's page and link again",
            403: "; this is not a workspace key: make one under Keys on the project's page"}.get(status, "") \
        if refused else ""
    line = f"{prog}: sikstack refused (HTTP {status}): {detail}{hint} ({nothing})"
    raise SystemExit(line.replace(link._key, "<key>") if link._key else line)


def cloud_settle_pull(base: dict) -> None:
    """A pull's write-ahead record (`pulling` in base.json: each append file's merged size, sha256 and base entry,
    saved before its write), settled against the disk after a pull that stopped midway: a file whose first `size`
    bytes are the merge's took the write, so its entry is the merge's (sikstack's lines are then inside the synced
    offset, never sent back); any other file did not, so its entry stays as it was and the next pull merges again."""
    pulling = base.pop("pulling", None)
    if not isinstance(pulling, dict) or not isinstance(base.get("files"), dict):
        return
    for rel, rec in pulling.items():
        if not (cloud_truth_rel(rel) and cloud_kind(rel) == "append" and isinstance(rec, dict)
                and isinstance(rec.get("entry"), dict) and isinstance(rec.get("size"), int)):
            continue
        try:
            data = (ROOT / rel).read_bytes()
        except OSError:
            continue
        if rec["size"] <= len(data) and _sha(data[:rec["size"]]) == rec.get("sha256"):
            base["files"][rel] = rec["entry"]


# Checkouts and the lease (0.14.0). Each linked checkout names itself in its [cloud] table's `checkout` (the
# X-Sikstack-Checkout header every request sends): link writes `<short host>-<4 hex of the workflow root's realpath>`, and
# a worktree phase's own checkout is `<parent id>.<phase id>`; a table without the key keeps the old hostname fallback
# (CloudLink). A worktree phase in a linked workspace is LEASED to its checkout: phase.json `execution.lease =
# {checkout, at}`, a truth file, so taking it is compare-and-swap through base_rev (a second taker meets sikstack's
# 409). The engine alone enforces it (the checkout header is the client's own word under one key, so a server check
# would be no boundary). The rule: a leased phase runs only in its checkout. Every other checkout may read it, never
# moves it, and has one path to close it:
# - the leases are read from sikstack's copies (cloud_leases with the session: a phase.json changed, moved or deleted on
#   this disk is read as sikstack holds it), so no local change can drop a phase out of the guard;
# - after the begin step's pull a command naming a phase leased to another checkout is refused before it runs
#   (cloud_lease_refusal), unless it is a read (cloud_lease_read) or one of the holder's parent's release verbs
#   (CLOUD_LEASE_PARENT: worktree teardown, close, whose teardown step releases it, and phase archive <P>, whose retire
#   does; the parent is the checkout whose id is the holder's without its `.<phase id>`), or `worktree teardown <P> --lost`
#   from any other default checkout of the project (0.23.0, cloud_lease_lost: the holder's machine is lost, or its account
#   left the org);
# - the begin step puts back from sikstack's copy any local divergence in the folder of a phase leased elsewhere (a stale
#   pull, a hand edit, a racing write: CloudSession.put_back_leased), with one line, since this checkout may never send
#   it; and the rebuild never renders such a phase's ## Slices block here (cloud_phases_leased_elsewhere);
# - phase rotate and phase archive --all never move a leased phase (wf_card._phase_blocker_kinds, cmd_phase_archive); only
#   phase archive <P> does, after its retire (wf_retire);
# - the commit step (and a plain sync) refuses any change under a held phase's folder (CloudSession.commit), so a hand
#   edit or delete never reaches sikstack;
# - a stamp that meets sikstack's 409 puts back everything the command changed and sends nothing (cloud_push_now).
# Each refusal is one line naming the holder. unlink refuses while any lease is held.
def cloud_checkout_id() -> str:
    """The id link writes into a checkout's [cloud] table: `<short host>-<4 hex of the workflow root's realpath>`."""
    import platform
    host = re.sub(r"[^A-Za-z0-9_-]+", "-", platform.node().split(".")[0]).strip("-")[:40] or "checkout"
    return f"{host}-{hashlib.sha256(os.path.realpath(str(ROOT)).encode('utf-8')).hexdigest()[:4]}"


def cloud_lease(data):
    """A phase record's lease, {checkout, at}, or None."""
    lease = (phase_execution(data) or {}).get("lease")
    return lease if isinstance(lease, dict) and isinstance(lease.get("checkout"), str) and lease["checkout"] else None


CLOUD_ACTIVE_PHASE_JSON = re.compile(r"works/phases/active/([^/]+)/phase\.json")


def cloud_leases(session: "CloudSession" = None, disk=None) -> dict:
    """{phase id: lease} of every active phase that holds one. Without a session: as the disk has them. With one (after
    its pull): as sikstack holds them -- a phase.json this disk changed, moved or deleted since the base (a refused
    command's leftover, a hand edit) is read from sikstack's copy, so no local change drops a phase out of the guard.
    `disk` is the session's latest scan, when the caller has one."""
    out, rels = {}, {}
    for pdir in phase_dirs():
        try:
            data = read_json(pdir / "phase.json")
        except (OSError, ValueError):
            continue
        lease = cloud_lease(data)
        if lease is not None and isinstance(data.get("id"), str):
            out[data["id"]] = lease
            rels[(pdir / "phase.json").relative_to(ROOT).as_posix()] = data["id"]
    if session is None:
        return out
    files = session.base["files"]
    disk = disk if disk is not None else cloud_scan(dict(session.cache))
    changed = sorted(rel for rel in set(files) | set(disk) if CLOUD_ACTIVE_PHASE_JSON.fullmatch(rel)
                     and disk.get(rel) != (files.get(rel) or {}).get("sha256"))
    for rel in changed:
        out.pop(rels.get(rel), None)
    got = session.fetch([rel for rel in changed if rel in files]) if any(rel in files for rel in changed) else {}
    for rel, (_item, data) in got.items():
        try:
            record = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            continue
        lease = cloud_lease(record) if isinstance(record, dict) else None
        if lease is not None:
            out[str(record.get("id") or CLOUD_ACTIVE_PHASE_JSON.fullmatch(rel).group(1))] = lease
    return out


# A read of a leased phase runs from any checkout: these verbs, a bare `gate`, `close --dry-run`, a section read and
# `section --to-topic --dry-run` write nothing (cloud_lease_read). `pr sync` on a phase leased elsewhere reads GitHub and
# writes nothing (P130-3g: wf_pr_sync.cmd_pr_sync); in its holder it records as before.
CLOUD_LEASE_READS = ("worktree status", "phase scope", "phase rounds", "pr check", "pr sync")
# The holder's parent (the checkout whose id is the holder's without `.<phase id>`) alone may run these on its child's
# phase: the release, the close whose teardown step releases it, and `phase archive <P>`, whose retire releases it with
# the archive's move in one batch (P130-3g; typed in the holder, it runs here: wf_retire.retire_handoff).
CLOUD_LEASE_PARENT = ("worktree teardown", "close", "phase archive")
CLOUD_SECTION_WRITES = ("replace", "append", "resolve", "remove", "to_topic")


def cloud_lease_read(args: argparse.Namespace) -> bool:
    """True when the command reads a phase and writes nothing."""
    if args.cmd in CLOUD_LEASE_READS:
        return True
    if args.cmd == "gate":
        return not getattr(args, "action", None)
    if args.cmd == "close":
        return bool(getattr(args, "dry_run", False))
    if args.cmd == "section":
        writes = [f for f in CLOUD_SECTION_WRITES if getattr(args, f, None)]
        return not writes or (writes == ["to_topic"] and bool(getattr(args, "dry_run", False)))
    return False


def cloud_lease_parent(holder: str, phase_id: str, me: str) -> bool:
    """True when `me` is the parent of the checkout `holder` that holds phase `phase_id`'s lease."""
    return holder == f"{me}.{phase_id}"


def cloud_lease_refusal(args: argparse.Namespace, session: "CloudSession"):
    """The one line refusing a command that names a phase leased to another checkout (its phase, its slice), or None.
    Run after the begin step's pull, against the leases sikstack holds, before the command writes anything. A read runs;
    the holder's parent's release verbs run, their commit step free to change that phase (lease_exempt)."""
    if not session.leased or cloud_lease_read(args):
        return None
    named = []
    if isinstance(getattr(args, "phase", None), str):
        named.append(args.phase)
    for sid in [getattr(args, "slice", None)] + list(getattr(args, "mark_slices", None) or []):
        if isinstance(sid, str) and "." in sid:
            named.append(sid.split(".", 1)[0])
    me = session.link.checkout
    lost = args.cmd == "worktree teardown" and bool(getattr(args, "lost", False))
    for pid in dict.fromkeys(named):
        holder = session.leased.get(pid)
        if not holder:
            continue
        parent_here = cloud_lease_parent(holder, pid, me)
        if lost:  # the release from any other checkout; the holder's parent keeps the ordinary teardown
            if parent_here:
                return (f"worktree teardown {pid} --lost refused: this checkout ({me}) is the parent of {pid}'s holder, "
                        f"{holder}, so the ordinary teardown releases it here: worktree teardown {pid}, or close {pid} "
                        "once it is done (nothing was written)")
            session.lease_exempt.add(pid)
            continue
        if args.cmd in CLOUD_LEASE_PARENT and parent_here:
            session.lease_exempt.add(pid)
            continue
        parent = holder[: -len(pid) - 1] if holder.endswith(f".{pid}") else None
        release = (f"release the lease from that checkout's parent, {parent} (worktree teardown {pid}, phase archive {pid} "
                   f"to retire it, or close {pid} once it is done)" if parent else "the lease is released only where it was taken")
        return (f"{args.cmd} refused: phase {pid} is leased to checkout {holder}, its worktree phase's own checkout, "
                f"so it runs only there; run it in that checkout, or {release}; if that checkout is lost, "
                f"worktree teardown {pid} --lost releases it from here (nothing was written)")
    return None
