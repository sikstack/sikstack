"""A worktree phase's checkout in a linked one: the lost lease, the phases leased elsewhere, the lease release, the
snapshot and the push now, and the phase checkout's join."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from wf_store import ENGINE, ROOT, ROOT_ENV, shown
from wf_model import now_iso, read_json
from wf_stamp import engine_judge_join, engine_refuse_stale, ENGINE_STAMP_REL, write_json
from wf_ids import append_event
import wf_section
from wf_section import rebuild_index_and_state

from wf_cloud import (
    cloud_cold, CLOUD_DIR, _cloud_ignored_dir, cloud_kind, cloud_linked, cloud_read_link, _cloud_remove, cloud_scan,
    cloud_stop_line, CLOUD_TABLE, CLOUD_TABLE_NOTE, cloud_truth_rel, _cloud_write_bytes, CloudConflict, CloudError,
    CloudLink, CloudLock, config_write_table, _sha,
)
from wf_cloud_lease import cloud_lease, cloud_lease_parent, cloud_phase_checkout
from wf_cloud_session import CloudSession


def cloud_my_checkout():
    """This checkout's id (the running session's, else its link's), or None when the link cannot be read."""
    if CloudSession.active is not None:
        return CloudSession.active.link.checkout
    try:
        return CloudLink().checkout
    except Exception:  # noqa: BLE001 - a broken link: no id, the conservative answer lists every phase
        return None


def cloud_lease_lost(phase_id: str, pdir: Path, data: dict) -> None:
    """`worktree teardown <P> --lost` (0.23.0): release a phase leased to another checkout from this one, when that
    checkout cannot release it (its machine lost, its worktree gone, its account removed from the org). The boundary let
    it through (cloud_lease_refusal); here it is refused in the holder, in the holder's parent (both keep the ordinary
    teardown), in another worktree phase's own checkout, in local mode and on a phase with no lease. It clears the
    execution block, its lease with it, in this command's one batch, touches no worktree or branch (they are on the
    holder's machine), and records phase_lease_released with the holder and this checkout (`by`). The phase then runs
    and closes on this checkout's default stream, as a phase that never had a worktree: next selects it here, close
    closes it here, and while it is still planned worktree start leases it again."""
    prog = f"worktree teardown {phase_id} --lost"
    if not cloud_linked():
        raise SystemExit(f"{prog} refused: --lost releases a lease another checkout of a linked project holds, and this "
                         f"checkout is not linked; worktree teardown {phase_id} retires a local worktree phase (nothing was written)")
    lease = cloud_lease(data)
    if lease is None:
        raise SystemExit(f"{prog} refused: phase {phase_id} holds no lease, so there is nothing to release "
                         "(nothing was written)")
    holder, me = lease["checkout"], cloud_my_checkout()
    parent = holder[: -len(phase_id) - 1] if holder.endswith(f".{phase_id}") else None
    if holder == me:
        where = f"in its parent, {parent}" if parent else "where it was taken"
        raise SystemExit(f"{prog} refused: this checkout holds {phase_id}'s lease, so the ordinary teardown releases it, "
                         f"{where}: worktree teardown {phase_id}, or close {phase_id} once it is done (nothing was written)")
    if cloud_lease_parent(holder, phase_id, me):
        raise SystemExit(f"{prog} refused: this checkout ({me}) is the parent of {phase_id}'s holder, {holder}, so the "
                         f"ordinary teardown releases it here: worktree teardown {phase_id} (nothing was written)")
    if cloud_phase_checkout():
        raise SystemExit(f"{prog} refused: this is a worktree phase's own checkout ({me}), and a released phase runs on a "
                         "default stream: run it from a default checkout of the project (nothing was written)")
    cloud_lease_release(phase_id)
    old = data.pop("execution")
    write_json(pdir / "phase.json", data)
    append_event("phase_lease_released", phase=phase_id, holder=holder, by=me, lost=True, execution=old)
    rebuild_index_and_state()
    status = data.get("status")
    print(f"lease released: phase {phase_id} was leased to checkout {holder}; this checkout, {me}, released it (--lost), "
          f"recorded as phase_lease_released by {me}")
    print(f"nothing was removed: its worktrees and branches ({old.get('host_worktree') or old.get('worktree') or 'none recorded'}) "
          "belong to the holder's machine; if that checkout comes back, its lease is gone: remove them there by hand")
    again = f"; while it is planned, worktree start {phase_id} leases it again" if status == "planned" else ""
    print(f"phase {phase_id} ({status}) now runs on this checkout's default stream: next selects it here and close "
          f"{phase_id} closes it here{again}")
    print("execution=cleared (the phase_lease_released event keeps it)")


def cloud_phases_leased_elsewhere(phases) -> set:
    """The ids of the active phases leased to another checkout, whose files this checkout never writes: the rebuild
    renders no ## Slices block for them (their holder renders it, and the pull brings it). Read from the disk's
    phase.json (after the begin step it is sikstack's copy) and, inside a command, from the leases its begin step read
    from sikstack, less the ones this command releases. Empty in local mode."""
    if not cloud_linked():
        return set()
    me = cloud_my_checkout()
    out = set()
    for phase in phases:
        lease = cloud_lease(phase)
        if lease is not None and lease["checkout"] != me:
            out.add(str(phase.get("id")))
    session = CloudSession.active
    if session is not None:
        out |= set(session.leased) - session.lease_exempt
    return out


def cloud_leased_elsewhere(phase_id: str, data=None):
    """The checkout another checkout's lease on `phase_id` names, or None: local mode, no lease, or this checkout holds
    it. Inside a command, the leases its begin step read from sikstack; else the record's own (`data`)."""
    if not cloud_linked():
        return None
    session = CloudSession.active
    if session is not None:
        return session.leased.get(phase_id)
    lease = cloud_lease(data) if isinstance(data, dict) else None
    return lease["checkout"] if lease is not None and lease["checkout"] != cloud_my_checkout() else None


def cloud_cold_removed(rels) -> None:
    """phase restore's move out of archived/: these cold paths, gone from this disk, are deletes this command made (the
    commit step pairs each with its add as a move), not evictions."""
    if CloudSession.active is not None:
        CloudSession.active.cold_removed.update(rels)


def cloud_session_checkout() -> str:
    """The running command's checkout id (worktree start names the phase checkout after it)."""
    session = CloudSession.active
    return session.link.checkout if session is not None else CloudLink().checkout


def cloud_lease_release(phase_id: str) -> None:
    """worktree teardown's release: this command's commit step may change the phase's folder although its lease names
    another checkout (the lease goes in the same batch)."""
    if CloudSession.active is not None:
        CloudSession.active.lease_exempt.add(phase_id)


def cloud_snapshot(folders=(), files=()) -> dict:
    """{rel: bytes, or None for no file}: every file under `folders` and each of `files`, as the disk has them now
    (cloud_push_now's restore)."""
    out = {}
    for folder in folders:
        root = ROOT / folder
        for dirpath, _dirnames, filenames in os.walk(str(root)):
            for name in filenames:
                path = Path(dirpath) / name
                if path.is_file() and not path.is_symlink():
                    out[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    for rel in files:
        path = ROOT / rel
        out[rel] = path.read_bytes() if path.is_file() else None
    return out


def cloud_push_now(restore: dict, what: str, folders=()) -> None:
    """Send this command's changes so far as their own batch, now (worktree start's stamp: compare-and-swap on
    phase.json through base_rev, before any worktree is cut). On sikstack's 409 everything the command changed is put
    back as it found it -- each file of `restore` (cloud_snapshot: {rel: bytes, or None for no file}), and any file
    under `folders` the snapshot lacks is removed -- then the generated files are rebuilt, so the commit step that
    follows the refusal has nothing of this command to send: one line, nothing cut and nothing in sikstack. Any other
    stop is the commit step's own line."""
    session = CloudSession.active
    if session is None:
        raise SystemExit(f"{what}: refused -- no cloud session holds this command (nothing was written)")
    try:
        session.commit(evict=False)
    except CloudConflict as exc:
        for rel, data in cloud_snapshot(folders).items():
            if rel not in restore:
                _cloud_remove(rel)
        for rel, data in restore.items():
            if data is None:
                _cloud_remove(rel)
            elif not (ROOT / rel).is_file() or (ROOT / rel).read_bytes() != data:
                _cloud_write_bytes(ROOT / rel, data)
        rebuild_index_and_state()
        by = next((str(c["by"]) for c in exc.conflicts if isinstance(c, dict) and c.get("by")), None)
        held = ", ".join(sorted(rel for rel in restore if rel.endswith("phase.json"))) or "its files"
        raise SystemExit(f"{what} refused: another checkout changed it first (sikstack answered 409 on {held}"
                         f"{f', by {by}' if by else ''}), so the lease is not taken: nothing was cut and nothing was "
                         "written; run next to see where it runs")
    except CloudError as exc:
        raise SystemExit(cloud_stop_line(exc, "commit"))
    session.set_journal("running", pid=os.getpid())  # the rest of the command runs inside the boundary as before


def cloud_phase_checkout_join(nested_wt, host_wt, child: str) -> tuple:
    """worktree start's last step in a linked checkout: the phase checkout's own [cloud] table (this one's, with its own
    checkout id), then its join, run by this engine in that checkout (`link --phase-join`: its own lock and its own
    .hi2vi/ base). Returns (exit code, output)."""
    link = dict(cloud_read_link() or {})
    link.update(checkout=child, linked_at=now_iso())
    config_write_table(Path(nested_wt) / "config.toml", CLOUD_TABLE, CLOUD_TABLE_NOTE, link)
    env = dict(os.environ, **{ROOT_ENV: str(nested_wt)})
    try:
        proc = subprocess.run([sys.executable, str(ENGINE), "link", "--phase-join"], cwd=str(host_wt), env=env,
                              capture_output=True, text=True)
    except OSError as exc:
        return 1, f"the phase checkout's join could not start ({exc})"
    return proc.returncode, "\n".join(l for l in (proc.stdout + proc.stderr).splitlines() if l.strip())


def cloud_phase_join() -> int:
    """`link --phase-join`, run by worktree start in a worktree phase's new checkout (its nested worktree, whose
    [cloud] table worktree start wrote): its tracked files never count as truth, so the truth set on disk is cleared
    and sikstack's taken (the cold set recorded, never fetched), under its own lock and its own .hi2vi/ base. Each file
    the default checkout on this disk holds at sikstack's sha256 is copied from there; only the rest is downloaded. The
    engine stamp it judges, before anything is written, is the one sikstack holds (engine_judge_join). Its
    rebuilds never refresh the default checkout: worktree start, its parent, holds that checkout's lock all along (a
    refresh only waited on it), and rendered it before cutting; the stream's own commands refresh it after."""
    prog = "sikstack link --phase-join"
    wf_section.REFRESH_DEFAULT = False
    try:
        link = cloud_read_link()
    except (OSError, ValueError) as exc:
        raise SystemExit(f"{prog}: config.toml's [{CLOUD_TABLE}] table is unreadable ({exc}): nothing was written")
    if not isinstance(link, dict) or "." not in str(link.get("checkout") or ""):
        raise SystemExit(f"{prog}: this checkout has no phase checkout id in its [{CLOUD_TABLE}] table (worktree start "
                         "writes one): nothing was written")
    if (ROOT / CLOUD_DIR / "base.json").exists():
        raise SystemExit(f"{prog}: this checkout has joined sikstack already ({shown(ROOT / CLOUD_DIR)}/base.json): "
                         "nothing was written")
    try:  # the stamp sikstack holds, read before anything is written: the tracked one is never judged here
        session = CloudSession(["link", "--phase-join"])
        held = session.fetch([ENGINE_STAMP_REL]).get(ENGINE_STAMP_REL)
    except Exception as exc:  # noqa: BLE001 - one line, whatever stopped the read
        raise SystemExit(f"{prog}: {cloud_stop_line(exc, 'link')}")
    engine_judge_join(held[1] if held else None, f"{ENGINE_STAMP_REL} in sikstack")
    engine_refuse_stale()
    (ROOT / CLOUD_DIR).mkdir(exist_ok=True)
    try:
        with CloudLock():
            for rel in sorted(cloud_scan({})):  # the tracked copy: never truth here
                _cloud_remove(rel)
            session.cache = {}
            session.near = wf_section._default_checkout_root()
            session.begin()
            session.commit()
    except Exception as exc:  # noqa: BLE001 - one line, whatever stopped the join
        raise SystemExit(f"{prog}: {cloud_stop_line(exc, 'link')}")
    print(f"phase checkout {session.link.checkout} joined sikstack's workspace at r{session.base['head']} "
          f"({session.copied} file(s) copied from the default checkout, {session.downloaded} downloaded; its own .hi2vi/ "
          "base; the tracked files never count as truth there)")
    return 0


def cloud_phase_checkout_problem(nested_wt):
    """worktree teardown's check of a phase checkout's folder before it is removed: one phrase naming what sikstack
    lacks from it (a journal: an interrupted command or an unsent batch; a change on disk past its base), or None."""
    root = Path(nested_wt)
    hi = root / CLOUD_DIR
    if (hi / "journal.json").exists():
        try:
            state = (read_json(hi / "journal.json") or {}).get("state")
        except (OSError, ValueError):
            state = "unreadable"
        return f"a journal ({state}: a command there stopped before its changes reached sikstack)"
    try:
        base = read_json(hi / "base.json")
    except (OSError, ValueError):
        return None if not hi.exists() else "no readable .hi2vi/base.json (it never finished joining)"
    files = base.get("files") if isinstance(base, dict) and isinstance(base.get("files"), dict) else {}
    disk = {}
    for top in ("works", "docs"):
        for dirpath, dirnames, filenames in os.walk(str(root / top)):
            if _cloud_ignored_dir(Path(dirpath)):
                dirnames[:] = []
                continue
            for name in filenames:
                path = Path(dirpath) / name
                rel = path.relative_to(root).as_posix()
                if cloud_truth_rel(rel) and path.is_file() and not path.is_symlink():
                    try:
                        disk[rel] = _sha(path.read_bytes())
                    except OSError:
                        continue
    changed = []
    for rel in sorted(set(files) | set(disk)):
        b = files.get(rel) if isinstance(files.get(rel), dict) else {}
        if rel not in disk:
            if not cloud_cold(rel) and b:
                changed.append(rel)  # deleted here, never sent
            continue
        if cloud_kind(rel) == "append":
            data = (root / rel).read_bytes()
            offset = b.get("offset") if isinstance(b.get("offset"), int) else 0
            if data.rfind(b"\n", offset) + 1 > offset:
                changed.append(rel)  # complete lines past the synced offset
            continue
        if disk[rel] != b.get("sha256"):
            changed.append(rel)
    if changed:
        more = f" and {len(changed) - 1} more" if len(changed) > 1 else ""
        return f"{len(changed)} change(s) sikstack lacks ({changed[0]}{more})"
    return None
