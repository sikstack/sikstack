#!/usr/bin/env python3
"""The default checkout's refresh from a phase stream (scripts/wf_refresh.py): a stream command never waits on it, and
the default checkout's backlog still follows the stream.

The refresher itself, in-process against a stub engine (a script standing in for `check`, logging what it saw):
- the stream's request returns in under 0.5 s with the stub sleeping 5 s; the refresher runs detached (its own session,
  stdio on /dev/null, no descriptor of the stream's but the lock's);
- ten requests in a row start at most two refreshers, and the last render saw the last stamp;
- the refresh lock is freed by the kernel when its refresher dies;
- SIKSTACK_REFRESH_SYNC=1 runs it in the foreground;
- a stamp bumped on every render stops after REFRESH_ROUNDS renders and hands the lock to one successor, which renders
  the bump made during the last one and never hands off again; a short deadline stops each sooner;
- a check skipped at the deadline (the default checkout's lock held; exit 0, nothing rendered) is not counted as a
  render: a successor renders the change once the lock frees, and a lock held throughout ends within two bounds;
- a default checkout that is gone, before or during a refresh, ends it silently and is never made again;
- refresh_lock_wait reads the refresher's deadline.

The engine, on the shipped clock (SIKSTACK_TEST_TIME_SCALE=1), in a scratch product repo linked to the local fake
sikstack (tests/fake_sikstack.py), and in a local multi-repo host:
- worktree start prints a line before its join with sikstack (the long wait), starts no refresh from that join (the 5 s it waited), and
  takes under START_BOUND;
- with the default checkout's lock held by another process, next and slice status in the stream each return within
  MARGIN of `next` with the refresh off, measured just before (the old refresh added 5 s; a bound relative to the
  machine's own pace, so a loaded CI runner reads the refresh's share); ten stream commands start at most two
  refreshers; within 10 s of the release, with nothing run in the default checkout, its backlog shows the last change;
  the refresh made no network connection (a failing transport) and no request under the default checkout's id;
- with the refresh stubbed to sleep 5 s and the lock free, next returns within MARGIN too (the request's own share is
  the 0.5 s check above); the same, and the backlog following, in the local multi-repo host.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 91, or alone:

    python3 plugins/sikstack/tests/default_refresh_test.py [<plugin folder>]
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
import wf_refresh  # noqa: E402 - the module under test, from the plugin named on the command line

REFRESH_ENV = "AGENTIC_WORKSPACE_REFRESHING_DEFAULT"
FAILS = []
ENV = {}
SPAWNED = []  # processes this test started: stopped at its end, whatever happened
MARGIN = 1.5  # seconds a stream command may take over `next` with the refresh off (the old refresh waited 5 s)
START_BOUND = 4.0  # seconds for worktree start (the old join's refresh waited 5 s; the cause is checked by the marker)

STUB = r'''import json, os, sys, time
root = os.environ["SIKSTACK_ROOT"]
held = os.environ.get("STUB_HELD")  # cloud_refresh's skip: the lock held until the refresher's deadline, exit 0, no render
while held and os.path.exists(held):
    if time.time() >= float(os.environ.get("SIKSTACK_REFRESH_UNTIL", "0")):
        sys.exit(0)
    time.sleep(0.05)
devnull = os.stat(os.devnull)
fds = [os.fstat(n) for n in (0, 1, 2)]
quiet = all((s.st_dev, s.st_ino) == (devnull.st_dev, devnull.st_ino) for s in fds)
try:
    os.fstat(int(os.environ.get("STUB_FD", "-1")))
    leaked = True
except (OSError, ValueError):
    leaked = False
try:
    stamp = open(os.environ["STUB_WANTED"]).read()
except OSError:
    stamp = None
line = {"pid": os.getpid(), "ppid": os.getppid(), "sid": os.getsid(0), "quiet": quiet, "leaked": leaked, "stamp": stamp}
with open(os.environ["STUB_LOG"], "a") as f:
    f.write(json.dumps(line) + "\n")
time.sleep(float(os.environ.get("STUB_SLEEP", "0")))
if os.environ.get("STUB_BUMP") and os.path.isdir(root):
    open(os.environ["STUB_WANTED"], "w").write(f"bump {time.time_ns()}\n")
'''

SITE = r'''import json, os, sys, time
if os.environ.get("AGENTIC_WORKSPACE_REFRESHING_DEFAULT") and not os.environ.get("REFRESH_TEST_BASELINE"):
    _work = __WORK__
    _role = "refresher" if sys.argv and sys.argv[0].endswith("wf_refresh.py") else "check"
    with open(os.path.join(_work, "refresh.log"), "a") as _f:
        _f.write(json.dumps({"role": _role, "pid": os.getpid(), "t": time.time()}) + "\n")
    import socket
    def _refuse(self, *a, **k):
        with open(os.path.join(_work, "connect.log"), "a") as _f:
            _f.write(f"{_role} {a!r}\n")
        raise OSError("a refresh opened a connection (refused by the test)")
    socket.socket.connect = _refuse
    socket.socket.connect_ex = _refuse
    _sleep = os.path.join(_work, "stub-sleep")
    if _role == "check" and os.path.exists(_sleep):
        time.sleep(float(open(_sleep).read()))
'''


def check(name, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond else f" -- {detail}"))
    if not cond:
        FAILS.append(name)


def lines(path: Path) -> list:
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.is_file() else []


def wait_for(cond, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return cond()


def cloud_dir(ws: Path) -> Path:
    """A linked workspace's bookkeeping folder (wf_cloud.CLOUD_DIR), found by what it holds: the link's base."""
    return next(p for p in sorted(ws.iterdir()) if (p / "base.json").is_file())


def lock_free(root: Path) -> bool:
    """The refresh lock of workspace `root` is free right now: the engine's in its workflow repo's .git, a stub
    run's in root/state."""
    folder = root / ".git" if (root / ".git").is_dir() else root / "state"
    fd = wf_refresh._refresh_lock(folder / wf_refresh.LOCK)
    if fd is None:
        return False
    wf_refresh._refresh_unlock(fd)
    return True


def stop(pid: int) -> None:
    for kill in (lambda: os.killpg(pid, signal.SIGKILL), lambda: os.kill(pid, signal.SIGKILL)):
        try:
            kill()
        except OSError:
            pass


# ---------------------------------------------------------------------------- the refresher, against a stub engine
def unit(tmp: Path) -> None:
    stub = tmp / "stub_engine.py"
    stub.write_text(STUB)
    log = tmp / "stub.log"

    def fresh(name: str) -> Path:
        root = tmp / name / ".sikstack"
        (root / "works").mkdir(parents=True)
        return root

    def env(root: Path, **extra) -> dict:
        return {**ENV, "SIKSTACK_ROOT": str(root), REFRESH_ENV: "1", "STUB_LOG": str(log),
                "STUB_WANTED": str(root / "state" / wf_refresh.WANTED), **extra}

    def ask(root: Path, envd: dict, *deadline) -> None:  # the stream's call, its stamp and lock in root/state
        wf_refresh.refresh_request(root, root / "state", stub, envd, lambda p, t: p.write_text(t), *deadline)

    # (1) detached and quick
    root = fresh("a1")
    log.unlink(missing_ok=True)
    held = os.open(str(tmp / "held.txt"), os.O_RDWR | os.O_CREAT, 0o600)
    os.set_inheritable(held, True)
    t0 = time.monotonic()
    ask(root,env(root, STUB_SLEEP="5", STUB_FD=str(held)))
    took = time.monotonic() - t0
    os.close(held)
    seen = wait_for(lambda: lines(log), 5)
    got = (lines(log) or [{}])[0]
    check(f"the stream's request returns in {took:.3f}s (under 0.5 s) while the refresh it starts sleeps 5 s",
          took < 0.5 and seen, f"took={took:.3f} started={seen}")
    check("the refresher runs detached: its own session, stdin/stdout/stderr on /dev/null, no descriptor of the stream's "
          "but the lock's", got.get("sid") not in (None, os.getsid(0)) and got.get("quiet") is True and got.get("leaked") is False,
          str(got))
    check("the refresh lock is held while it runs", not lock_free(root))
    refresher = got.get("ppid")
    if refresher:
        stop(got.get("sid") or refresher)
    check("a refresher that dies frees the refresh lock (the kernel's: an flock on its descriptor)",
          wait_for(lambda: lock_free(root), 3))

    # (2) ten requests in a row: at most two refreshers, the last stamp rendered
    root = fresh("a2")
    log.unlink(missing_ok=True)
    for _ in range(10):
        ask(root,env(root, STUB_SLEEP="0.3"))
        time.sleep(0.05)
    done = wait_for(lambda: lock_free(root), 15)
    got = lines(log)
    refreshers = {g["ppid"] for g in got}
    final = (root / "state" / wf_refresh.WANTED).read_text()
    check(f"ten requests in a row start {len(refreshers)} refresher(s) (at most two), {len(got)} render(s), and the last "
          "render read the last stamp", done and 1 <= len(refreshers) <= 2 and got and got[-1]["stamp"] == final,
          f"done={done} refreshers={len(refreshers)} renders={len(got)} last={got[-1]['stamp'] if got else None!r} final={final!r}")

    # (3) the foreground switch
    root = fresh("a3")
    log.unlink(missing_ok=True)
    os.environ[wf_refresh.REFRESH_SYNC_ENV] = "1"
    try:
        t0 = time.monotonic()
        ask(root,env(root, STUB_SLEEP="0.5"))
        took = time.monotonic() - t0
    finally:
        os.environ.pop(wf_refresh.REFRESH_SYNC_ENV, None)
    check(f"{wf_refresh.REFRESH_SYNC_ENV}=1 runs the refresh in the foreground: the request returns after its render "
          f"({took:.2f}s), lock free", took >= 0.5 and len(lines(log)) == 1 and lock_free(root), f"took={took:.2f} {lines(log)}")

    # (4) bounded: a stamp bumped on every render, then a short deadline
    root = fresh("a4")
    log.unlink(missing_ok=True)
    ask(root,env(root, STUB_BUMP="1"))
    done = wait_for(lambda: lock_free(root), 15)
    got = lines(log)
    first = [g for g in got if g["ppid"] == got[0]["ppid"]] if got else []
    check(f"a stamp that moves on every render: REFRESH_ROUNDS ({wf_refresh.REFRESH_ROUNDS}) renders, then one "
          "successor's (the bump made during the last render is rendered), then it ends",
          done and len(first) == wf_refresh.REFRESH_ROUNDS and len(got) == 2 * wf_refresh.REFRESH_ROUNDS
          and len({g["ppid"] for g in got}) == 2 and got[wf_refresh.REFRESH_ROUNDS]["stamp"] != first[-1]["stamp"],
          f"done={done} renders={len(got)} refreshers={len({g['ppid'] for g in got})}")
    root = fresh("a5")
    log.unlink(missing_ok=True)
    t0 = time.monotonic()
    ask(root,env(root, STUB_BUMP="1", STUB_SLEEP="0.4"), 1.0)
    done = wait_for(lambda: lock_free(root), 15)
    took = time.monotonic() - t0
    check(f"a 1 s deadline stops it sooner, its successor too: {len(lines(log))} render(s) in {took:.1f}s",
          done and 2 <= len(lines(log)) <= 6 and took < 5, f"renders={len(lines(log))} took={took:.1f}")
    root = fresh("a5b")  # a change requested during the last render, the requester meeting the lock held
    log.unlink(missing_ok=True)
    os.environ[wf_refresh.REFRESH_SYNC_ENV] = "1"
    try:
        ask(root, env(root, STUB_BUMP="1", STUB_SLEEP="0.2"))
    finally:
        os.environ.pop(wf_refresh.REFRESH_SYNC_ENV, None)
    last = (lines(log) or [{}])[-1].get("stamp")
    check("in the foreground too, a bump during the last render is not left with the lock free: a successor holds it",
          not lock_free(root) or (root / "state" / wf_refresh.WANTED).read_text() == last, f"renders={len(lines(log))}")
    wait_for(lambda: lock_free(root), 15)
    root = fresh("a5c")  # the check skipped: the default checkout's lock held past the refresher's deadline
    log.unlink(missing_ok=True)
    held = tmp / "a5c" / "held"
    held.write_text("held\n")
    ask(root, env(root, STUB_HELD=str(held)), 1.0)
    time.sleep(1.5)
    held.unlink()
    rendered = wait_for(lambda: lines(log), 5)
    final = (root / "state" / wf_refresh.WANTED).read_text()
    check("a check skipped at the deadline (lock held, exit 0, nothing rendered) is not counted: a successor renders "
          "the change once the lock frees", rendered and len(lines(log)) == 1 and lines(log)[0]["stamp"] == final
          and wait_for(lambda: lock_free(root), 5), f"renders={lines(log)}")
    root = fresh("a5d")
    log.unlink(missing_ok=True)
    held = tmp / "a5d" / "held"
    held.write_text("held\n")
    t0 = time.monotonic()
    ask(root, env(root, STUB_HELD=str(held)), 1.0)
    done = wait_for(lambda: time.monotonic() - t0 > 1.2 and lock_free(root), 6)
    took = time.monotonic() - t0
    time.sleep(1.0)
    check(f"a lock held throughout ends within two bounds ({took:.1f}s for a 1 s deadline), nothing rendered, the "
          "successor handing off no more", done and took < 3.5 and not lines(log) and lock_free(root),
          f"done={done} took={took:.1f} renders={len(lines(log))}")
    held.unlink()

    # (5) a default checkout that is gone
    gone = tmp / "a6" / ".sikstack"
    log.unlink(missing_ok=True)
    ask(gone, env(gone))
    time.sleep(0.3)
    check("a request for a default checkout that is gone starts nothing and makes nothing",
          not gone.parent.exists() and not lines(log))
    proc = subprocess.run([sys.executable, str(PLUGIN / "scripts" / "wf_refresh.py"), str(gone), str(gone / "state"), str(stub),
                           "250"],
                          capture_output=True, text=True, env=env(gone), timeout=30)
    check("a refresher whose default checkout is gone exits 0 silently and makes nothing",
          proc.returncode == 0 and not proc.stdout and not proc.stderr and not gone.parent.exists(),
          f"rc={proc.returncode} {proc.stdout}{proc.stderr}")
    root = fresh("a7")
    log.unlink(missing_ok=True)
    ask(root,env(root, STUB_SLEEP="0.5", STUB_BUMP="1"))
    wait_for(lambda: lines(log), 5)
    shutil.rmtree(root.parent)
    time.sleep(1.5)
    check("a default checkout removed while its refresher runs: the refresher ends after that render, silently, and "
          "makes nothing again", not root.parent.exists() and len(lines(log)) == 1, f"exists={root.parent.exists()} renders={len(lines(log))}")

    # (6) the check's lock wait
    os.environ.pop(wf_refresh.REFRESH_UNTIL_ENV, None)
    plain = wf_refresh.refresh_lock_wait(5.0)
    os.environ[wf_refresh.REFRESH_UNTIL_ENV] = repr(time.time() + 30)
    try:
        until = wf_refresh.refresh_lock_wait(5.0)
    finally:
        os.environ.pop(wf_refresh.REFRESH_UNTIL_ENV, None)
    check("a refresh's check waits for the default checkout's lock until the refresher's deadline (5 s when run by hand)",
          plain == 5.0 and 29 < until <= 30, f"plain={plain} until={until}")


# ---------------------------------------------------------------------------- the engine
def sik(cwd: Path, *args, stdin=None, env=None):
    t0 = time.monotonic()
    proc = subprocess.run([sys.executable, str(ENG), *args], cwd=str(cwd), capture_output=True, text=True,
                          env=env or ENV, input=stdin, timeout=120)
    return proc.returncode, proc.stdout, proc.stderr, time.monotonic() - t0


def must(cwd: Path, *args, stdin=None):
    rc, out, err, _ = sik(cwd, *args, stdin=stdin)
    if rc != 0:
        raise RuntimeError(f"sikstack {' '.join(args)}: rc={rc} {out}{err}")
    return out


def git(*args):
    subprocess.run(["git", *args], check=True, env=ENV, capture_output=True)


def hold(lock: Path, work: Path):
    """Another process holding the default checkout's lock until it is stopped."""
    lock.parent.mkdir(exist_ok=True)
    ready = work / "held"
    ready.unlink(missing_ok=True)
    proc = subprocess.Popen([sys.executable, "-c", "import fcntl, os, sys, time\n"
                             "fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT); fcntl.flock(fd, fcntl.LOCK_EX)\n"
                             "open(sys.argv[2], 'w').close(); time.sleep(120)", str(lock), str(ready)], env=ENV)
    SPAWNED.append(proc)
    wait_for(ready.exists, 10)
    return proc


def row(backlog: Path, sid: str):
    """The status cell of slice `sid`'s row in a backlog's phase section, or None."""
    text = backlog.read_text() if backlog.is_file() else ""
    m = re.search(r"^\| \[.\] `" + re.escape(sid) + r"` \| `([a-z_]+)` \|", text, re.M)
    return m.group(1) if m else None


def baseline(stream: Path) -> float:
    """`next` in the stream with the refresh off (the env guard a refresh runs under), the faster of two: what a stream
    command costs on this machine now, so a bound reads the refresh's share, not the machine's load."""
    times = []
    for _ in range(2):
        rc, out, err, took = sik(stream, "next", env={**ENV, REFRESH_ENV: "1", "REFRESH_TEST_BASELINE": "1"})
        if rc != 0:
            raise RuntimeError(f"next with the refresh off: rc={rc} {out}{err}")
        times.append(took)
    return min(times)


def refreshers(work: Path) -> int:
    return len({g["pid"] for g in lines(work / "refresh.log") if g["role"] == "refresher"})


def linked(tmp: Path) -> None:
    work = tmp / "linked"
    repo = work / "a"
    repo.mkdir(parents=True)
    git("-C", str(repo), "init", "-q")
    git("-C", str(repo), "commit", "-q", "--allow-empty", "-m", "chore: start")
    must(repo, "init")
    must(repo, "phase", "new", "--phase", "P1", "--name", "Default", "--objective", "default")
    must(repo, "phase", "new", "--phase", "P2", "--name", "Stream", "--objective", "stream")
    ws = repo / ".sikstack"
    git("-C", str(ws), "add", "-A")
    git("-C", str(ws), "commit", "-qm", "install")
    key = "refresh-test-" + os.urandom(8).hex()
    (work / "key").write_text(key + "\n")
    os.chmod(work / "key", 0o600)
    fake = subprocess.Popen([sys.executable, str(PLUGIN / "tests" / "fake_sikstack.py"), "--dir", str(work / "fake"),
                             "--port-file", str(work / "port"), "--key-file", str(work / "key"), "--project", "proj-1",
                             "--org", "org-1", "--lifetime", "900"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENV)
    SPAWNED.append(fake)
    wait_for(lambda: (work / "port").is_file() and (work / "port").read_text().strip(), 10)
    server = f"http://127.0.0.1:{(work / 'port').read_text().strip()}"
    must(repo, "link", f"{server}/projects/proj-1", "--paste-key", stdin=key + "\n")
    default_id = re.search(r'^checkout = "([^"]+)"', (ws / "config.toml").read_text(), re.M).group(1)

    (work / "refresh.log").unlink(missing_ok=True)
    rc, out, err, took = sik(repo, "worktree", "start", "P2", "--host-branch", "feat/p2")
    waits = [l for l in err.splitlines() if l.startswith("waiting on sikstack: ")]
    check(f"linked: worktree start takes {took:.2f}s (under {START_BOUND:g} s)", rc == 0 and took < START_BOUND,
          f"rc={rc} {out[-300:]}{err[-300:]}")
    check("linked: worktree start prints one line before its wait on the phase checkout's join with sikstack (on "
          "stderr, ahead of its result)", len(waits) == 1 and "link --phase-join" in waits[0] and not out.startswith("waiting"),
          str(waits))
    check("linked: worktree start's join refreshes nothing in the default checkout (no refresh process started)",
          not lines(work / "refresh.log"), str(lines(work / "refresh.log")))

    stream = repo / ".claude" / "worktrees" / "P2-stream"
    backlog = ws / "works" / "backlog.md"
    log = work / "fake" / "requests.jsonl"
    base = baseline(stream)
    mark = len(log.read_text().splitlines())
    holder = hold(cloud_dir(ws) / "lock", work)  # the default checkout's own lock (wf_cloud.CloudLock)
    rc1, _o, e1, t_next = sik(stream, "next")
    rc2, _o, e2, t_status = sik(stream, "slice", "status", "P2.DECOMP", "in_progress")
    check(f"linked, the default checkout's lock held elsewhere: next {t_next:.2f}s and slice status {t_status:.2f}s in the "
          f"stream, each within {MARGIN:g} s of next with the refresh off ({base:.2f}s; the old refresh waited 5 s)",
          rc1 == 0 and rc2 == 0 and max(t_next, t_status) < base + MARGIN, f"rc={rc1}/{rc2} {e1}{e2}")
    statuses = ["blocked", "in_progress"] * 4
    statuses[-1] = "in_review"
    rcs = [sik(stream, "slice", "status", "P2.DECOMP", s)[0] for s in statuses]
    n = refreshers(work)
    check(f"linked: ten stream commands with the lock held start {n} refresher(s) (at most two)",
          rcs == [0] * len(statuses) and 1 <= n <= 2, f"rcs={rcs} refreshers={n}")
    stale = row(backlog, "P2.DECOMP")
    holder.kill()
    holder.wait()
    t0 = time.monotonic()
    caught = wait_for(lambda: row(backlog, "P2.DECOMP") == "in_review", 10)
    check(f"linked: {time.monotonic() - t0:.2f}s after the lock's release, with nothing run there, the default checkout's "
          f"backlog shows the last change (P2.DECOMP in_review; it read {stale} while the lock was held)", caught,
          f"row={row(backlog, 'P2.DECOMP')}")
    wait_for(lambda: lock_free(ws), 10)
    dreq = [l for l in log.read_text().splitlines()[mark:] if f'"checkout": "{default_id}"' in l]
    check("linked: the refresh made no network connection (a failing transport) and no request under the default "
          "checkout's id", not (work / "connect.log").exists() and not dreq,
          f"connect={(work / 'connect.log').read_text() if (work / 'connect.log').exists() else ''} requests={dreq[:2]}")

    (work / "stub-sleep").write_text("5")
    rc, _o, err, took = sik(stream, "next")
    check(f"linked, the refresh stubbed to sleep 5 s and the lock free: next returns in {took:.2f}s, within {MARGIN:g} s "
          f"of next with the refresh off ({base:.2f}s)", rc == 0 and took < base + MARGIN, err)
    wait_for(lambda: lock_free(ws), 15)
    (work / "stub-sleep").unlink()


def local(tmp: Path) -> None:
    work = tmp / "local"
    host = work / "host"
    alpha = host / "alpha"
    alpha.mkdir(parents=True)
    git("-C", str(alpha), "init", "-q")
    (alpha / "alpha.txt").write_text("alpha\n")
    git("-C", str(alpha), "add", "-A")
    git("-C", str(alpha), "commit", "-qm", "feat: alpha")
    git("-C", str(host), "init", "-q")
    git("-C", str(host), "commit", "-q", "--allow-empty", "-m", "chore: start")
    must(host, "init")
    must(host, "repo", "add", "alpha")
    must(host, "init")
    must(host, "phase", "new", "--phase", "P1", "--name", "Default", "--objective", "default")
    must(host, "phase", "new", "--phase", "P2", "--name", "Stream", "--objective", "stream")
    ws = host / ".sikstack"
    git("-C", str(ws), "add", "-A")
    git("-C", str(ws), "commit", "-qm", "install")
    rc, out, err, took = sik(host, "worktree", "start", "P2", "--host-branch", "hb", "--repo", "alpha=feat/a",
                            "--repo-base", "alpha=main")
    check(f"local multi-repo host: worktree start takes {took:.2f}s (under {START_BOUND:g} s)", rc == 0 and took < START_BOUND,
          f"rc={rc} {out[-300:]}{err[-300:]}")
    stream = host / ".claude" / "worktrees" / "P2-stream"
    tops = sorted(os.listdir(ws))
    base = baseline(stream)
    (work / "stub-sleep").write_text("5")
    rc1, _o, e1, t_next = sik(stream, "next")
    rc2, _o, e2, t_status = sik(stream, "slice", "status", "P2.DECOMP", "in_progress")
    check(f"local multi-repo host, the refresh stubbed to sleep 5 s: next {t_next:.2f}s and slice status {t_status:.2f}s "
          f"in the stream, each within {MARGIN:g} s of next with the refresh off ({base:.2f}s)",
          rc1 == 0 and rc2 == 0 and max(t_next, t_status) < base + MARGIN, f"{e1}{e2}")
    backlog = ws / "works" / "backlog.md"
    caught = wait_for(lambda: row(backlog, "P2.DECOMP") == "in_progress", 10)
    check("local multi-repo host: within 10 s, with nothing run there, the default checkout's backlog shows P2.DECOMP "
          f"in_progress ({refreshers(work)} refresher(s))", caught and 1 <= refreshers(work) <= 2,
          f"row={row(backlog, 'P2.DECOMP')} refreshers={refreshers(work)}")
    wait_for(lambda: lock_free(ws), 15)
    check("local multi-repo host: the refresh's stamp and lock leave nothing in the default checkout's workspace tree "
          "(they sit in its workflow repo's .git)", sorted(os.listdir(ws)) == tops and (ws / ".git" / wf_refresh.LOCK).exists(),
          f"{tops} -> {sorted(os.listdir(ws))}")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="default_refresh_test_")).resolve()
    try:
        home = tmp / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        site = tmp / "site"
        ENV.update({k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_PLUGIN_DATA", "SIKSTACK_ROOT", "WORKFLOW_CMD", REFRESH_ENV, wf_refresh.REFRESH_SYNC_ENV,
                                 wf_refresh.REFRESH_UNTIL_ENV)})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", CLAUDE_CONFIG_DIR=str(home / "claude"),
                   XDG_CONFIG_HOME=str(home / "xdg"), SIKSTACK_NO_OFFER="1", SIKSTACK_TEST_TIME_SCALE="1")
        os.environ.pop(wf_refresh.REFRESH_SYNC_ENV, None)
        unit(tmp)
        for part in (linked, local):
            (site).mkdir(exist_ok=True)
            work = tmp / part.__name__
            work.mkdir(exist_ok=True)
            (site / "sitecustomize.py").write_text(SITE.replace("__WORK__", repr(str(work))))
            ENV["PYTHONPATH"] = str(site) + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else "")
            part(tmp)
    except Exception as exc:  # noqa: BLE001 - a broken setup is one FAIL line, never a traceback alone
        check("the probe ran to its end", False, f"{exc.__class__.__name__}: {exc}")
    finally:
        for proc in SPAWNED:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        shutil.rmtree(tmp, ignore_errors=True)  # a refresher still running finds its root gone and ends silently
    print(f"default refresh: {'FAIL' if FAILS else 'PASS'} ({len(FAILS)} failed)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
