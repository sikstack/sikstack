"""The landing's lock and its pending record (wf_land's module text, step 1 and step 3's record), the batch's queue and
records (wf_land_batch), with the PR identity they key on (`pr_key`, `pr_identity`) and the landing's typed stop
(`LandStop`). wf_land and wf_land_batch import this module, never the reverse."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shlex
import socket
import time
import urllib.parse
from pathlib import Path

import wf_release
from wf_model import _one_line, now_iso
from wf_stamp import engine_mutation
from wf_gitio import _git

LAND_LOCK = "sikstack-land.lock"
LAND_LOCK_WAIT = 90.0  # seconds a live holder on this host is waited on: below a caller's 120 s Bash default
LAND_LOCK_POLL = 0.5
SHA_RE = re.compile(r"[0-9a-f]{40}")


class LandStop(Exception):
    """A typed stop of the landing: `.do` is the exact fix (the caller adds its rerun); `.repush` when that fix pushes
    to the PR's branch (the close adds its re-record)."""

    def __init__(self, do: str, repush: bool = False):
        super().__init__(do)
        self.do, self.repush = do, repush


PR_PATH = re.compile(r"/([^/]+)/([^/]+)/pull/([0-9]{1,9})(?![0-9])")  # any tail after the number


def pr_key(url):
    """The PR `url` names (module text): `(host, owner, repo, number)` case-folded, else None (no control character or
    space, an http(s) scheme, a host, a path `/<owner>/<repo>/pull/<n>` read undecoded, `n` 1 to 9 digits)."""
    if not isinstance(url, str) or re.search(r"[\x00-\x20\x7f]", url):
        return None
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname  # lowercased, the port and any user dropped
    except ValueError:
        return None
    m = PR_PATH.match(parts.path)
    if parts.scheme not in ("http", "https") or not host or not m or not _number_ok(int(m.group(3))):
        return None
    host = host[4:] if host.startswith("www.") else host
    return (host.casefold(), m.group(1).casefold(), m.group(2).casefold(), int(m.group(3))) if host else None


def _number_ok(n) -> bool:
    return isinstance(n, int) and not isinstance(n, bool) and 0 < n < 10 ** 9


def url_number(url) -> int | None:
    """The PR number a recorded PR URL names (its pr_key's), else None: a URL with none was never landed by gh."""
    key = pr_key(url)
    return key[3] if key else None


def pr_identity(view: dict, url: str) -> tuple:
    """`(gh's URL, gh's number)` of the PR `gh pr view <url>` answered (module text), validated, else a LandStop: the
    URL one with a pr_key whose number is gh's. `url` (as typed) is for the text."""
    n, u = view.get("number"), view.get("url")
    if not _number_ok(n):
        raise LandStop(f"gh pr view {url} names no PR number ({_one_line(repr(n))[:40]}): fix gh, then rerun")
    key = pr_key(u)
    if key is None or key[3] != n:
        raise LandStop(f"gh pr view {url} names no URL of its PR #{n} ({_one_line(repr(u))[:120]}): fix gh, then rerun")
    return u.rstrip("/"), n


def record_path(path, number):
    """Where the pending record of PR `number`'s landing lives (module text, step 3), or None when `path` is no
    checkout or `number` no PR number."""
    if path is None or not Path(path).is_dir() or not _number_ok(number):
        return None
    proc = _git(["rev-parse", "--git-common-dir"], cwd=path, check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    return (Path(path) / proc.stdout.strip()).resolve() / f"sikstack-land.{number}.pending"


def _write_record(at: Path, url: str, number: int, base: str, merge, plans: list) -> None:
    """The pending record, written whole (its own file, then renamed over the name)."""
    engine_mutation()
    rec = {"number": number, "url": url.rstrip("/"), "base": base, "merge": merge, "pid": os.getpid(),
           "host": socket.gethostname(), "at": now_iso(),
           "pairs": [{k: p[k] for k in ("version_file", "changelog", "new")} for p in plans]}
    own = at.with_name(f"{at.name}.{os.getpid()}.new")
    own.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    os.replace(own, at)


def _drop_record(at) -> None:
    if at is None:
        return
    engine_mutation()
    with contextlib.suppress(FileNotFoundError):
        at.unlink()


OTHER_PR = "it names another PR"


def _record_why(rec, number: int, url: str):
    """Why `rec` does not read as the pending record of PR `number` at `url` (gh's URL, or the close's recorded one),
    else None; OTHER_PR when it is well formed up to its URL and that names another PR than `url` does (by pr_key; read
    as no record)."""
    if not isinstance(rec, dict):
        return "not a JSON object"
    if not _number_ok(rec.get("number")) or rec["number"] != number:
        return f"it names PR {_one_line(repr(rec.get('number')))[:40]}, not #{number}"
    key = pr_key(rec.get("url"))
    if key is None or key[3] != number:
        return f"its URL {_one_line(repr(rec.get('url')))[:80]} is not one of PR #{number}"
    if key != pr_key(url):
        return OTHER_PR
    base = rec.get("base")
    if (not isinstance(base, str) or not base or base.startswith("-")
            or _git(["check-ref-format", f"refs/heads/{base}"], check=False).returncode != 0):
        return "its base is not a branch name"
    if rec.get("merge") is not None and not (isinstance(rec["merge"], str) and SHA_RE.fullmatch(rec["merge"])):
        return "its merge is not a commit id"
    pairs = rec.get("pairs")
    if not isinstance(pairs, list) or not pairs:
        return "it names no release pair"
    for p in pairs:
        if not (isinstance(p, dict) and all(isinstance(p.get(k), str) and p[k] and not p[k].startswith(("-", "/"))
                                            for k in ("version_file", "changelog"))
                and isinstance(p.get("new"), str) and wf_release.SEMVER_RE.match(p["new"])):
            return "a pair is not {version_file, changelog, new}"
    return None


def read_record(at, url: str, number: int):
    """The pending record of PR `number` at `url` (a dict), None when there is none or it names another PR (kept); a
    LandStop naming the file when it does not read as one (never deleted here)."""
    if at is None:
        return None
    try:
        raw = at.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        why = _one_line(str(exc))
    else:
        try:
            rec = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            rec = None
        why = _record_why(rec, number, url) if rec is not None else "not JSON"
        if why is None:
            return rec
        if why == OTHER_PR:
            return None
    raise LandStop(f"the pending landing record {at} does not read as {url}'s ({why}): read it; when no landing of it by "
                   f"this engine is left to verify, remove it by hand (rm {shlex.quote(str(at))})")


def common_dir(path):
    """The repo's shared git dir (one for every worktree), where the lock, the records, the queue and the batch live;
    None when `path` is no checkout."""
    if path is None or not Path(path).is_dir():
        return None
    proc = _git(["rev-parse", "--git-common-dir"], cwd=path, check=False)
    return (Path(path) / proc.stdout.strip()).resolve() if proc.returncode == 0 and proc.stdout.strip() else None


def base_key(base: str) -> str:
    """A file-name-safe key of the base branch a queue entry or a batch names (a branch name may hold `/`)."""
    return re.sub(r"[^A-Za-z0-9._-]", "-", base)[:40] + "." + hashlib.sha1(base.encode("utf-8")).hexdigest()[:8]


def write_whole(at: Path, data) -> None:
    """A JSON file written whole: its own file, then renamed over the name (a reader never sees it half written)."""
    engine_mutation()
    own = at.with_name(f"{at.name}.{os.getpid()}.new")
    own.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(own, at)


def read_json_file(at):
    """The JSON object in `at`, else None (no file, unreadable, not an object: a stale file reads as none)."""
    try:
        data = json.loads(Path(at).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def queue_path(path, number):
    """PR `number`'s place in the landing queue (wf_land_batch): `sikstack-land.<n>.queued` beside the lock."""
    common = common_dir(path)
    return None if common is None or not _number_ok(number) else common / f"sikstack-land.{number}.queued"


def read_queue(path, base: str) -> list:
    """The queued PRs onto `base`, oldest first (by `at`, then number); a file that does not read as one is skipped."""
    common = common_dir(path)
    got = []
    for at in sorted(common.glob("sikstack-land.*.queued")) if common else []:
        q = read_json_file(at)
        if (q and _number_ok(q.get("number")) and pr_key(q.get("url")) and q.get("base") == base
                and isinstance(q.get("branch"), str) and isinstance(q.get("head"), str) and SHA_RE.fullmatch(q["head"])):
            got.append(q)
    return sorted(got, key=lambda q: (str(q.get("at")), q["number"]))


def batch_path(path, base: str, kind: str = "batch"):
    """The batch record onto `base` (`kind` batch: the one waiting on its carrier's run; landed: the last one landed)."""
    common = common_dir(path)
    return None if common is None else common / f"sikstack-land.{base_key(base)}.{kind}"


def queued_head(path, base: str, branch: str, tip):
    """`tip`, unless it is a combined tip a waiting batch onto `base` pushed to `branch`: then the head its PR was queued
    with (what the PR itself moves: wf_land.moved_releases reads it, never the other members' releases)."""
    batch = read_json_file(batch_path(path, base)) if base else None
    pushed = batch.get("pushed") if batch else None
    for q in read_queue(path, base) if isinstance(pushed, dict) else []:
        if q["branch"] == branch and tip in (pushed.get(str(q["number"])) or []):
            return q["head"]
    return tip


def drop_file(at) -> None:
    if at is not None:
        engine_mutation()
        with contextlib.suppress(FileNotFoundError):
            Path(at).unlink()


def _holder(lock: Path):
    """`(raw bytes, holder)` of the lock file, holder a dict with an int pid and a str host or None when the file does
    not read as one (then it is a live holder); None when there is no file."""
    try:
        raw = lock.read_bytes()
    except FileNotFoundError:
        return None
    except OSError:
        return b"", None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return raw, None
    ok = (isinstance(data, dict) and isinstance(data.get("pid"), int) and not isinstance(data.get("pid"), bool)
          and isinstance(data.get("host"), str))
    return raw, data if ok else None


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:  # PermissionError: another user's live process
        return True
    return True


def _shown(holder, lock: Path) -> str:
    if holder is None:
        return f"a file that does not read as a landing lock ({lock})"
    return (f"pid {holder['pid']} on {_one_line(holder['host'])} ({_one_line(str(holder.get('what')))}, since "
            f"{_one_line(str(holder.get('at')))})")


class LandLock:
    """The per-repo landing lock (module text, step 1)."""

    def __init__(self, checkout: Path, what: str):
        common = _git(["rev-parse", "--git-common-dir"], cwd=checkout).stdout.strip()
        self.path = (Path(checkout) / common).resolve() / LAND_LOCK
        self.what, self.held = what, False

    def _take_over(self, raw: bytes) -> None:
        """Move a dead holder's file aside and drop it; a fresh lock moved aside by a race with another taker is put back
        (unless a third process created one in that instant: not guarded)."""
        engine_mutation()
        aside = self.path.with_name(f"{LAND_LOCK}.dead-{os.getpid()}")
        try:
            os.rename(self.path, aside)
        except FileNotFoundError:
            return
        try:
            same = aside.read_bytes() == raw
        except OSError:
            same = False
        if not same:
            with contextlib.suppress(OSError):
                os.link(aside, self.path)
        with contextlib.suppress(OSError):
            aside.unlink()

    def acquire(self) -> None:
        """The lock is created whole: its text goes to this process's own file (O_EXCL), hard-linked to the lock's name
        (exclusive like O_EXCL, and never seen empty by a waiter), then the own file is dropped."""
        engine_mutation()
        me = json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "what": self.what, "at": now_iso()})
        own = self.path.with_name(f"{LAND_LOCK}.{os.getpid()}.new")
        with contextlib.suppress(FileNotFoundError):
            own.unlink()
        with os.fdopen(os.open(own, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644), "w", encoding="utf-8") as f:
            f.write(me + "\n")
        try:
            self._acquire(own)
        finally:
            with contextlib.suppress(FileNotFoundError):
                own.unlink()

    def _acquire(self, own: Path) -> None:
        start, waited = time.monotonic(), None
        while True:
            try:
                os.link(own, self.path)
            except FileExistsError:
                got = _holder(self.path)
                if got is None:
                    continue
                raw, holder = got
                if holder and holder["host"] == socket.gethostname() and not _alive(holder["pid"]):
                    print(f"land: took over the landing lock {self.path} from {_shown(holder, self.path)}: that process is gone")
                    self._take_over(raw)
                    continue
                if waited is None:
                    waited = _shown(holder, self.path)
                    print(f"land: waiting on the landing lock held by {waited}")
                if time.monotonic() - start >= LAND_LOCK_WAIT:
                    raise LandStop(f"the landing lock {self.path} is still held by {_shown(holder, self.path)} after "
                                   f"{int(LAND_LOCK_WAIT)}s: let that landing finish, then rerun; only when no landing runs "
                                   f"(its process gone on another machine, or the file is not a lock's), remove it by hand "
                                   f"(rm {shlex.quote(str(self.path))})")
                time.sleep(LAND_LOCK_POLL)
                continue
            self.held = True
            if waited is not None:
                print(f"land: waited {time.monotonic() - start:.1f}s on the landing lock held by {waited}; it is this landing's now")
            return

    def release(self) -> None:
        if not self.held:
            return
        engine_mutation()  # crossed already by acquire: a no-op, named here for the guard's lint
        got = _holder(self.path)
        if got is not None and got[1] and got[1]["pid"] == os.getpid() and got[1]["host"] == socket.gethostname():
            with contextlib.suppress(FileNotFoundError):
                self.path.unlink()
        self.held = False
