"""Sign-in, `unlink` (from sikstack and from the disk), the cold set's restore and the keep check."""
from __future__ import annotations

import os
import posixpath
import shutil
import stat
import sys

import wf_cold
from wf_store import ROOT
from wf_model import read_json
from wf_stamp import engine_refuse_stale, engine_verdict

from wf_cloud import (
    cloud_cold, cloud_cold_top, CLOUD_DIR, cloud_drop_link, CLOUD_HOOK_LOCK_WAIT, cloud_key_file, cloud_kind,
    cloud_linked, cloud_read_link, cloud_scan, cloud_stop_line, cloud_truth_rel, _cloud_write_bytes, CloudError,
    CloudLock,
)
from wf_cloud_lease import cloud_leases, cloud_settle_pull
from wf_cloud_session import CloudSession
from wf_cloud_boundary import cloud_commit_hint
from wf_cloud_link import cloud_link


def cloud_sign_in(args: argparse.Namespace) -> int:
    """sign-in, kept for 0.13.x: link under its old name, after one line saying so."""
    print("sikstack sign-in became sikstack link (/sikstack:sign-in is now /sikstack:link): running sikstack link")
    sys.stdout.flush()
    return cloud_link(args)


def cloud_unlink(args: argparse.Namespace) -> int:
    """unlink: pull to sikstack's head (refused on a mismatch), push what is here, remove `.hi2vi/`; local mode
    again. --from-disk: the one offline command, which keeps the disk as it is."""
    if not cloud_linked():
        raise SystemExit("this checkout is not linked (no [cloud] table in config.toml): it is in local mode already")
    if args.from_disk:
        return cloud_unlink_from_disk()
    lock, stale, restored = CloudLock(), False, 0
    try:
        lock.acquire()
        session = CloudSession(["unlink"])
        session.begin()
        leases = cloud_leases(session)
        if leases:  # a worktree phase's checkout runs on its own link: release it first
            session.clear_journal()
            raise CloudError(cloud_unlink_lease_line(leases))
        # The verdict after the pull (sikstack's stamp is judged too), before the push, the cold restore and the rmtree:
        # a stale process ends here with the link and its bookkeeping as they were.
        stale = engine_verdict()["stale"]
        if stale:
            session.clear_journal()
        else:
            session.commit(evict=False)
            restored = cloud_restore_cold(session)
    except Exception as exc:  # noqa: BLE001 - one line, whatever stopped it
        lock.release()
        line = cloud_stop_line(exc, "unlink")
        offline = " (offline, unlink --from-disk keeps the disk as it is)" if line.startswith("sikstack is not reachable") else ""
        raise SystemExit(f"unlink refused, the checkout is still linked{offline}: {line}")
    if stale:
        lock.release()
        engine_refuse_stale()
    try:
        shutil.rmtree(str(ROOT / CLOUD_DIR))
        cloud_drop_link()
    finally:
        lock.release()
    print(f"unlinked from {session.link.server} project {session.link.project} at r{session.base['head']}")
    if restored:
        print(f"restored {restored} cold file(s) from sikstack (archived phases, doc versions, docs/reference, "
              "docs/index.json) and its whole event log")
    print(f"local mode: the files on disk are the truth again; commit them ({cloud_commit_hint()})")
    print(f"the workspace key stays in {cloud_key_file()}: revoke it on the project's page when no checkout needs it")
    return 0


def cloud_unlink_lease_line(leases: dict) -> str:
    pid = sorted(leases)[0]
    more = f" (and {len(leases) - 1} more)" if len(leases) > 1 else ""
    return (f"phase {pid} is leased to checkout {leases[pid]['checkout']}{more}, a worktree phase with its own linked "
            f"checkout: run worktree teardown {pid} from the default checkout first (nothing was changed)")


def cloud_unlink_from_disk() -> int:
    """unlink --from-disk: no request at all. The disk becomes the truth as it is, plus what the checkout already
    holds: every evicted cold file whose cached copy is at the base's bytes goes back to its own path, and an
    archived folder it cannot fill stays by its archive name with wf_cold.HELD_MARKER naming what only sikstack
    holds, so no archived phase id is minted again and an archived phase.json's agenda link still counts. Then it
    says what it could not bring back, and never names a re-link: a local change after it makes link refuse. A stale
    process refuses first, with the link and its bookkeeping as they were."""
    engine_refuse_stale()
    leases = cloud_leases()
    if leases:
        raise SystemExit(f"unlink --from-disk refused, the checkout is still linked: {cloud_unlink_lease_line(leases)}")
    folder = ROOT / CLOUD_DIR
    try:
        base = read_json(folder / "base.json")
    except (OSError, ValueError):
        base = {}
    if isinstance(base, dict):
        cloud_settle_pull(base)
    files = base.get("files") if isinstance(base.get("files"), dict) else {}
    head = base.get("head") if isinstance(base.get("head"), int) else 0
    try:
        link = cloud_read_link() or {}
    except (OSError, ValueError):
        link = {}
    server, project = link.get("server") or "its server", link.get("project_id") or "?"
    disk = cloud_scan({})
    cold = sorted(rel for rel, b in files.items() if cloud_cold(rel) and cloud_kind(rel) == "file" and rel not in disk)
    unsent = sum(1 for rel in set(files) | set(disk)
                 if disk.get(rel) != (files.get(rel) or {}).get("sha256") and not (rel not in disk and cloud_cold(rel)))
    try:
        with CloudLock(CLOUD_HOOK_LOCK_WAIT):
            try:  # each file equals the base's, so a stop here leaves a linked checkout the next eviction thins
                back = wf_cold.write_back(cold, files)
            except OSError as exc:
                raise CloudError(f"a cached cold file could not be written back ({exc})")
            shutil.rmtree(str(folder))
            cloud_drop_link()
    except CloudError as exc:
        raise SystemExit(f"unlink --from-disk refused, the checkout is still linked: {exc}")
    cold = [rel for rel in cold if rel not in set(back)]
    try:
        held = wf_cold.keep_held(cold, head, server, project)
    except OSError as exc:
        held = []
        print(f"cannot keep the archived folders' {wf_cold.HELD_MARKER} notes ({exc}): their phase ids may be minted again")

    def tops(rels):
        counts = {}
        for rel in rels:
            counts[cloud_cold_top(rel)] = counts.get(cloud_cold_top(rel), 0) + 1
        return ", ".join(f"{top} {n}" for top, n in sorted(counts.items()))
    print(f"unlinked from the disk, offline: changes made in sikstack after r{head} are not on this disk"
          + (f", and {unsent} file(s) changed here were never sent to sikstack" if unsent else ""))
    if back:
        print(f"restored {len(back)} cold file(s) from this checkout's cache, at sikstack's bytes ({tops(back)})")
    if cold:
        print(f"cannot restore offline: {len(cold)} cold file(s) held only in sikstack ({tops(cold)}); they stay there "
              f"(project {project} on {server}), and local mode reads only this disk")
    if held:
        print(f"kept {len(held)} archived phase folder(s) with {wf_cold.HELD_MARKER} naming the files held only in "
              "sikstack, so their phase ids are never minted again")
    if any(cloud_kind(rel) == "append" and isinstance(b, dict) and b.get("offset") == 0 and b.get("rev") is not None
           for rel, b in files.items()):
        print("cannot restore offline: works/events.jsonl holds only the lines never sent; the sent ones are in sikstack")
    print(f"local mode: the files on disk are the truth again; commit them ({cloud_commit_hint()})")
    return 0


def cloud_restore_cold(session: CloudSession) -> int:
    """unlink's way back for the cold set, after its push: every cold file in the base and absent here is fetched,
    checked against the base's sha256 and written; the event log becomes sikstack's whole log plus the bytes here
    past the synced offset (a line not yet complete). A file sikstack does not hold at the base's bytes refuses
    before anything is written, so the link stays and nothing is dropped. Returns the number of files written."""
    files = session.base["files"]
    want = sorted(rel for rel, b in files.items()
                  if cloud_cold(rel) and cloud_kind(rel) == "file" and isinstance(b, dict) and not (ROOT / rel).is_file())
    logs = sorted(rel for rel, b in files.items() if cloud_kind(rel) == "append" and isinstance(b, dict))
    if not want and not logs:
        return 0
    got = session.fetch(want + logs)
    bad = [rel for rel in want if rel not in got or got[rel][0].get("sha256") != files[rel].get("sha256")]
    if bad:
        more = f" (and {len(bad) - 1} more)" if len(bad) > 1 else ""
        raise CloudError(f"{len(bad)} cold file(s) could not be brought back from sikstack at the synced bytes, first "
                         f"{bad[0]}{more}: run unlink again (nothing was dropped)")
    at = None
    try:
        for rel in want:
            at = rel
            _cloud_write_bytes(ROOT / rel, got[rel][1])
        for rel in logs:
            if rel not in got:
                continue
            at, path = rel, ROOT / rel
            local = path.read_bytes() if path.is_file() else b""
            offset = files[rel].get("offset") if isinstance(files[rel].get("offset"), int) else len(local)
            _cloud_write_bytes(path, got[rel][1] + local[min(offset, len(local)):])
    except OSError as exc:
        raise CloudError(f"{at} could not be written here ({exc.__class__.__name__}: {exc.strerror or exc}): run unlink "
                         "again (the files written so far are sikstack's own bytes)")
    return len(want)


def cloud_rel_arg(raw: str) -> str:
    """A path the operator typed (as sync lists it, from the workspace root, or from the cwd) as a truth-set rel.
    Only a file is a synced path: a folder, or anything on disk that is not a regular file, is refused here."""
    root = os.path.realpath(str(ROOT))
    full = os.path.realpath(raw if os.path.isabs(raw) else os.path.join(os.getcwd(), raw))
    rel = os.path.relpath(full, root).replace(os.sep, "/") if full.startswith(root + os.sep) else posixpath.normpath(raw)
    if not cloud_truth_rel(rel):
        raise SystemExit(f"{raw} is not in the synced set (works/ or docs/, bar the generated files): nothing was changed")
    try:
        mode = os.lstat(str(ROOT / rel)).st_mode
    except OSError:
        return rel  # absent here: sync --keep asks sikstack whether it holds the file
    if stat.S_ISDIR(mode):
        raise SystemExit(f"{raw} is a folder: sync takes file paths, one by one as sync lists them (nothing was changed)")
    if not stat.S_ISREG(mode):
        raise SystemExit(f"{raw} is not a regular file, so it is never synced (nothing was changed)")
    return rel


def cloud_keep_check(session: CloudSession, paths: list, side=None) -> None:
    """sync --keep's refusal before anything is sent or written: every path must be a file on disk or a file
    sikstack holds (a path on neither side has nothing to keep); --keep local never takes a cold path absent here
    (evicted: there is no copy here to keep, and sending its absence would delete it in sikstack), nor a path in a phase
    leased to another checkout (only that checkout writes it; --keep cloud puts sikstack's copy back here)."""
    if side == "local":
        session.read_leases()
        for rel in paths:
            bits = rel.split("/")
            if len(bits) > 4 and bits[:3] == ["works", "phases", "active"] and bits[3] in session.leased:
                raise CloudError(f"sync --keep local refused: {rel} is in phase {bits[3]}, leased to checkout "
                                 f"{session.leased[bits[3]]}, its worktree phase's own checkout: make that change there, or "
                                 f"put sikstack's copy back here with sync --keep cloud {rel} (nothing was changed)")
    absent = [rel for rel in paths if not (ROOT / rel).is_file()]
    if not absent:
        return
    cold = [rel for rel in absent if cloud_cold(rel)]
    if side == "local" and cold:
        raise CloudError(f"sync --keep local refused: {cold[0]} is cold, held in sikstack and not on this disk, so there "
                         "is no copy here to keep; sync --keep cloud brings it here (nothing was changed)")
    got = session.fetch(absent)
    unknown = [rel for rel in absent if rel not in got]
    if unknown:
        more = f" (and {len(unknown) - 1} more)" if len(unknown) > 1 else ""
        raise CloudError(f"sync --keep refused: {unknown[0]}{more} names no file here or in sikstack; it takes the file "
                         "paths sync lists (nothing was changed)")
