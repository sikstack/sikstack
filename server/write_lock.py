"""The write lock: one writer at a time, across threads AND processes (P34-n0.S2).

It used to live in ``server/main.py`` and moved here so that a module ``main`` imports
can take the same lock; ``main`` re-exports it (``main.WRITE_LOCK``), so the process
still holds exactly **one** lock object.

The lock serializes the whole write critical section (file -> index -> DB). Each copy
of the API runs a single uvicorn worker, but a deploy starts the new copy beside the
old one (``compose.prod.yml``), so for up to about a minute two processes share one
content root and one SQLite index. The lock therefore has two layers, taken in order
and released in reverse:

1. a ``threading.Lock``, so the threads of one process queue in memory, and
2. ``fcntl.flock(LOCK_EX)`` on a lock file beside the SQLite index
   (``<KB_DB_PATH>.write-lock``), so two processes on one content root queue too.
   Both copies bind-mount the same host folder, so they open one inode, and
   ``flock(2)`` locks are held per open file description in the host kernel: the lock
   holds across containers. The kernel drops it when its holder dies, so a killed
   copy never leaves it held.

It is **not reentrant**: a thread that holds it must not take it again (it would wait
out the bound below and fail). Every taker runs off the event loop (a sync handler's
worker thread, ``run_in_threadpool``, the start-up before serving), so a wait never
stalls the loop.

**The bound.** A wait is capped at ``KB_WRITE_LOCK_TIMEOUT_S`` (default 90 s, under the
edge's 120 s read timeout): past it ``acquire`` returns ``False``, and the context
manager raises ``WriteLockTimeout``, which the API answers as a 503 with
``Retry-After`` (``server.main``). So a wedged holder in the other copy costs a writer
a retry, never a hang. ``with WRITE_LOCK:`` is the only form callers use. The lock
file's path is resolved on each acquire (from ``config.db_path()``), so a test that
points ``KB_DB_PATH`` elsewhere gets its own lock.

The reindex CLI takes it too, through ``server.reindex``.
"""
from __future__ import annotations

import fcntl
import os
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from server import config

#: The default bound on one wait for the lock, in seconds.
DEFAULT_TIMEOUT_S = 90.0
#: How often a waiter retries the file lock (it never blocks in the kernel, so the
#: bound holds): short at first, then at most this.
_POLL_MAX_S = 0.05


class WriteLockTimeout(TimeoutError):
    """The lock stayed held past its bound; nothing was written. Retry later."""


def timeout_s() -> float:
    """``KB_WRITE_LOCK_TIMEOUT_S`` (default 90); unparseable or non-positive -> 90."""

    raw = os.environ.get("KB_WRITE_LOCK_TIMEOUT_S", "")
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_TIMEOUT_S
    return value if value > 0 else DEFAULT_TIMEOUT_S


def _db_lock_path() -> Path:
    db_file = config.db_path()
    return db_file.with_name(db_file.name + ".write-lock")


class ProcessLock:
    """A non-reentrant lock held across threads and processes: see the module docstring.

    ``path`` names the lock file, resolved at each acquire. Release from the thread that
    acquired (the ``with`` form does).
    """

    def __init__(self, path: Callable[[], Path], name: str = "lock") -> None:
        self._path = path
        self._name = name
        self._thread_lock = threading.Lock()
        self._fd: Optional[int] = None

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        """Take both layers; ``False`` when ``timeout`` (or a non-blocking try) ran out.

        ``timeout`` < 0 with ``blocking`` means the default bound (``timeout_s()``), never
        forever.
        """

        if not blocking:
            wait = 0.0
        elif timeout is None or timeout < 0:
            wait = timeout_s()
        else:
            wait = float(timeout)
        deadline = time.monotonic() + wait
        got = self._thread_lock.acquire(timeout=wait) if wait > 0 else self._thread_lock.acquire(False)
        if not got:
            return False
        fd: Optional[int] = None
        try:
            fd = self._open()
            delay = 0.001
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        os.close(fd)
                        fd = None
                        self._thread_lock.release()
                        return False
                    time.sleep(min(delay, left))
                    delay = min(delay * 2, _POLL_MAX_S)
        except BaseException:
            if fd is not None:
                os.close(fd)
            self._thread_lock.release()
            raise
        self._fd = fd
        return True

    def _open(self) -> int:
        path = self._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        return os.open(str(path), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o644)

    def release(self) -> None:
        fd, self._fd = self._fd, None
        if fd is None:
            raise RuntimeError(f"release of an unheld {self._name}")
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
            self._thread_lock.release()

    def locked(self) -> bool:
        """Whether a thread of this process holds it (the other process is not asked)."""

        return self._thread_lock.locked()

    def __enter__(self) -> "ProcessLock":
        if not self.acquire():
            raise WriteLockTimeout(
                f"the {self._name} stayed held past {timeout_s():g} s; nothing was written"
            )
        return self

    def __exit__(self, *exc) -> None:
        self.release()


WRITE_LOCK = ProcessLock(_db_lock_path, name="write lock")
