"""The default checkout's refresh from a phase stream: a stream command never waits on it.

A state change in a phase worktree (wf_section.refresh_default_checkout) calls `refresh_request`: it bumps a "refresh
wanted" stamp in the default checkout's workflow repo's `.git` folder (outside the workspace's tree: never committed,
synced, mirrored or seen by a "nothing was written" check), then takes the refresher lock there without waiting.
Taken: it starts this file as a detached refresher (its own session, no stdio, only the lock's descriptor passed) and
returns. Held: a refresher is running, and it reads the stamp again before it ends. So ten stream commands in a row
start at most two refreshers, and the last change is rendered.

The refresher (`refresher_main`, this file run as a script; it imports nothing of the engine, whose modules root one
workspace at import) runs the engine's `check` in the default checkout with DEFAULT_REFRESH_ENV set
(wf_cloud_boundary.cloud_refresh: in a linked checkout, a disk-only check that waits for that checkout's lock until
REFRESH_UNTIL_ENV's deadline, and reads no file from the network). Before releasing the lock it reads the stamp again
and renders again when a stream bumped it meanwhile; after releasing it reads it once more, so a bump that met the
lock held is never lost. At most REFRESH_ROUNDS renders, within REFRESH_DEADLINE seconds; a check that ends at or
past the deadline counts as unrendered (cloud_refresh skips, exit 0, when that checkout's lock is still held then, and
the exit cannot tell). A refresher that reaches that bound with a change it has not rendered hands the lock to one
successor with the same bound, which never hands
off again (so a stamp that moves on every render ends after two bounds, its last bump left for the next request). A
default checkout that is gone ends it silently, creating nothing. The lock is an flock: a refresher that dies frees it with its descriptor.

REFRESH_SYNC_ENV=1 runs the refresher in the foreground (the smoke suite sets it, so its checks read the default
checkout right after a stream command; tests/default_refresh_test.py unsets it to test the detached path)."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

REFRESH_SYNC_ENV = "SIKSTACK_REFRESH_SYNC"
REFRESH_UNTIL_ENV = "SIKSTACK_REFRESH_UNTIL"  # the refresher's deadline (epoch seconds): its check's lock wait ends there
REFRESH_HANDOFF_ENV = "SIKSTACK_REFRESH_HANDOFF"  # set in a successor: it never hands off again
REFRESH_DEADLINE = 60.0
REFRESH_ROUNDS = 5
WANTED = "sikstack-refresh-wanted"
LOCK = "sikstack-refresh-lock"


def _refresh_stamp(path: Path):
    try:
        return path.read_bytes()
    except OSError:
        return None


def _refresh_lock(path: Path):
    """The refresher lock's descriptor, taken without waiting, or None (held elsewhere, or no flock here)."""
    try:
        import fcntl
    except ImportError:
        return None
    try:
        fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o600)
    except OSError:
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def _refresh_unlock(fd: int) -> None:
    """Release for every holder of the descriptor (a foreground caller still holds its copy), then close it."""
    try:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)
    except (ImportError, OSError):
        pass
    try:
        os.close(fd)
    except OSError:
        pass


def refresh_request(root: Path, folder: Path, engine: Path, env: dict, write, deadline: float = REFRESH_DEADLINE) -> None:
    """A stream's ask for a refresh of the default checkout's workspace `root`; returns at once (unless
    REFRESH_SYNC_ENV). `folder` holds the stamp and the lock (the engine's: root's workflow repo's `.git`); `env` is
    the refresh's environment (DEFAULT_REFRESH_ENV and the root set); `write(path, text)` writes the stamp (the
    engine's guarded wf_stamp.write_text); `deadline` its seconds (REFRESH_DEADLINE on the engine's clock: the smoke
    suite's is shorter). Best effort and silent: nothing here ever stops the stream."""
    try:
        if not (root / "works").is_dir():
            return
        folder.mkdir(exist_ok=True)
        write(folder / WANTED, f"{time.time_ns()} {os.getpid()}\n")
    except OSError:
        return
    try:
        import fcntl  # noqa: F401 - no flock (not macOS or Linux): the refresh runs in the foreground, unlocked, as before
        fd = _refresh_lock(folder / LOCK)
        if fd is None:  # a refresher holds it: it reads the stamp again before it ends
            return
        sync = bool(os.environ.get(REFRESH_SYNC_ENV))
    except ImportError:
        fd, sync = -1, True
    try:
        child = {k: v for k, v in env.items() if k != REFRESH_HANDOFF_ENV}
        _start(root, folder, engine, {**child, REFRESH_UNTIL_ENV: repr(time.time() + deadline)}, fd, sync, deadline)
    finally:
        if fd >= 0:
            os.close(fd)  # the refresher's copy keeps the lock


def _start(root: Path, folder: Path, engine, env: dict, fd: int, sync: bool, deadline: float) -> bool:
    """Run a refresher holding the lock's descriptor `fd` (-1: none): in the foreground when `sync`, else detached."""
    cmd = [sys.executable, str(Path(__file__).resolve()), str(root), str(folder), str(engine), str(fd)]
    io = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    passed = (fd,) if fd >= 0 else ()
    try:
        if sync:
            subprocess.run(cmd, cwd=str(root.parent), env=env, pass_fds=passed, timeout=deadline + 30, **io)
        else:
            subprocess.Popen(cmd, cwd=str(root.parent), env=env, pass_fds=passed, close_fds=True,
                             start_new_session=True, **io)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def refresh_lock_wait(default: float) -> float:
    """Seconds a refresh's check waits for the default checkout's lock: until the refresher's deadline, else `default`
    (a check run by hand with DEFAULT_REFRESH_ENV)."""
    try:
        until = float(os.environ.get(REFRESH_UNTIL_ENV, ""))
    except ValueError:
        return default
    return max(0.0, until - time.time())


def refresher_main(argv: list) -> int:
    """The refresher: `wf_refresh.py <root> <folder> <engine> <lock fd>`, started by `refresh_request` holding the lock."""
    try:
        root, folder, engine, fd = Path(argv[1]), Path(argv[2]), argv[3], int(argv[4])
    except (IndexError, ValueError):
        return 0
    started = time.time()
    try:
        until = float(os.environ.get(REFRESH_UNTIL_ENV, ""))
    except ValueError:
        until = started + REFRESH_DEADLINE
    wanted, rendered = folder / WANTED, object()
    for _ in range(REFRESH_ROUNDS):
        left = until - time.time()
        if left <= 0 or not (root / "works").is_dir():  # out of time, or the default checkout is gone: nothing made
            break
        seen = _refresh_stamp(wanted)
        try:
            subprocess.run([sys.executable, engine, "check"], cwd=str(root.parent), timeout=left + 30,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            break
        if time.time() >= until:  # its lock wait may have run out: cloud_refresh then skips, exit 0, nothing rendered
            break
        rendered = seen
        if _refresh_stamp(wanted) != seen:  # a stream changed again while this one rendered: render again
            continue
        _refresh_unlock(fd)
        if _refresh_stamp(wanted) == seen:
            return 0
        fd = _refresh_lock(folder / LOCK)  # bumped as the lock went: render it, unless another refresher took it
        if fd is None:
            return 0
    # The bound (rounds or deadline): a change this refresher has not rendered goes, with the lock, to one successor,
    # which never hands off again (its requester met the lock held and returned).
    if (root / "works").is_dir() and _refresh_stamp(wanted) != rendered and not os.environ.get(REFRESH_HANDOFF_ENV):
        env = {**os.environ, REFRESH_HANDOFF_ENV: "1", REFRESH_UNTIL_ENV: repr(time.time() + max(1.0, until - started))}
        if _start(root, folder, engine, env, fd, False, until - started):
            os.close(fd)  # the successor's copy keeps the lock
            return 0
    _refresh_unlock(fd)
    return 0


if __name__ == "__main__":
    sys.exit(refresher_main(sys.argv))
