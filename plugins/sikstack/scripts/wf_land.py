"""The landing (0.51.0): a solo repo's PR whose branch moved a detected release the rule numbers (wf_release; one it
cannot, `unnumbered`, lands by the repo's custom) lands with no hand step, numbered against current main. The close's
`land` step runs it in-process; `pr land <url>` runs it for a task. The PR is the one gh names: `gh pr view`'s `url`
(its pr_key's number gh's `number`, else a stop) is its one identity, whatever spelling was typed. The hold, the
pending record and the close's re-check compare only the PR a URL names, its key (`pr_key`: host, owner, repo and
number, case-folded; http or https, a leading `www.` of the host dropped, any path tail after `/pull/<n>`, the query
and the fragment ignored, percent-escapes not decoded, a number of at most 9 digits); a URL with no key names no PR
and matches nothing.

1. The per-repo lock: a file in the repo's shared git dir (`git rev-parse --git-common-dir`, one for every worktree
   of the repo), created exclusively and whole (an O_EXCL file of its own, hard-linked to the lock's name), holding
   the pid, host, PR URL and time. A live holder on this host is waited on (polled,
   at most LAND_LOCK_WAIT, then a stop naming it); a dead pid on this host is taken over with a line; another host's
   holder and a file that does not read as a lock count as live and are never deleted. Released in `finally`.
2. Settle: `pr base-in`'s code in the worktree holding the PR's branch, else a temporary one (fetch origin <base>,
   merge it, the release numbered by the branch's bump level applied to the base's version, wf_release.renumber), then
   a non-force push of the branch, its new head handed to the caller (`on_push`: the close re-records the PR entry's
   head, so its rerun reads the engine's own commits as unchanged).
3. Merge without touching a checkout: `git commit-tree <settled tree> -p <the base read> -p <settled head>`, message
   `Merge pull request #<n> from <owner>/<branch>`, a blank line, the PR title (read with `gh pr view`; written to
   git on stdin, never into a shell string), then any roll (wf_release.roll_commit: the oldest releases moved
   to `changelog/` in a commit on top, never on the branch). The tip is pushed non-force with `--porcelain`
   under `LC_ALL=C` to `refs/heads/<base>`: a compare-and-swap. Refused as `fetch first` / `non-fast-forward`
   (main moved: another machine landed), it drops both, re-fetches, re-settles and re-pushes, at most LAND_TRIES
   times, then stops; refused for any other reason (a protected branch) it falls back to `gh pr merge <url> --merge
   --match-head-commit <settled head>`, the one GitHub write, and says so. GitHub marks a PR merged when its head reaches the base by a push. Before each
   push to the base (and before the fallback) the pending record is written, under the lock: a file per PR number
   beside the lock (`sikstack-land.<n>.pending`) naming the number and gh's URL (together the PR: a record naming
   another PR's URL reads as no record of this one, never a stop and never removed), the base, the merge (None for
   the fallback: GitHub's) and the pairs it numbered (`version_file`, `changelog`, `new`). One a holder killed before
   its push left (the PR still open) is replaced; a try's push refused because main moved drops it at once, so a
   record names only a push that may have reached the base, or the fallback's.
4. Verify: fetch; the base's tip is the merge or descends from it; the version at the merge is the settled number,
   above its first parent's; the changelog set (wf_release.changelog_set) holds exactly one heading of it at the
   merge and at the tip; `gh pr view` reads MERGED within LAND_GH_POLLS. Any miss is a LandStop with the fix, the
   record kept; when every check holds the record is removed.
5. A PR already merged (a rerun after a stop, or a holder killed before its verify): `verify_merged` finishes only a
   landing of this engine left unverified, the one with a pending record. No record (a hand merge, a verified
   landing, another clone's landing, a record naming another PR): nothing to check. With one, its base fetched (a
   failed fetch stops): origin/<base> holds the merge; each recorded number is held once in its changelog set; while
   main still has the recorded version file, its version is held once there too, and no heading of the pair's own
   changelog file (not the rolled `changelog/` archive) is above it (a version file main moved or deleted since: the
   number check only).
   A stop holds until main does; once it holds, the record is removed. Every stop while a record is pending names
   one exit after its own fix: the record's path and its `rm`, once origin/<base> holds the release as it should or
   no push of this landing reached it (a base deleted or a folder moved since gets no rule of its own).

A PR recorded on an active phase `phase new` stamped pass_record whose review has not passed is refused, the entry's
URL and gh's matched by their keys (the guard's hold never sees this push). Never `--delete-branch`, `--admin` or a force-push."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import shlex
import socket
import subprocess
import time
import urllib.parse
from pathlib import Path

import wf_release
from wf_store import WORKFLOW_CMD
from wf_model import _one_line, ACTIVE, now_iso, read_json
from wf_stamp import engine_mutation
from wf_gitio import _git, _rev_parse
from wf_repo_base import _is_ancestor
from wf_pr import _pr_branch_tip, _pr_diff_ref, _pr_read_base, _pr_remotes, _pr_target
from wf_pr_rules import pr_team_mode
from wf_pr_sync import _gh, _json_or_none
from wf_pr_record import base_in
import wf_tmp_checkout

LAND_LOCK = "sikstack-land.lock"
LAND_LOCK_WAIT = 90.0  # seconds a live holder on this host is waited on: below a caller's 120 s Bash default
LAND_LOCK_POLL = 0.5
LAND_TRIES = 3
LAND_GH_POLLS = (6, 2.0)  # gh pr view reads after the merge, and the pause between them
LAND_VIEW = "state,isDraft,number,url,title,headRefName,headRefOid,headRepositoryOwner,baseRefName,mergeCommit,mergedAt"
MAIN_MOVED = ("(fetch first)", "(non-fast-forward)")
SHA_RE = re.compile(r"[0-9a-f]{40}")


class LandStop(Exception):
    """A typed stop of the landing: `.do` is the exact fix (the caller adds its rerun); `.repush` when that fix pushes
    to the PR's branch (the close adds its re-record)."""

    def __init__(self, do: str, repush: bool = False):
        super().__init__(do)
        self.do, self.repush = do, repush


def _c_env() -> dict:
    """git's environment here: LC_ALL=C, so its refusal text is parsed only in the C locale."""
    return {**os.environ, "LC_ALL": "C", "LANGUAGE": "C"}


def _c_push(path, src: str, ref: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "push", "--porcelain", "origin", f"{src}:{ref}"], cwd=str(path), capture_output=True,
                          text=True, env=_c_env())


def _c_fetch(path, base: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "fetch", "origin", base], cwd=str(path), capture_output=True, text=True, env=_c_env())


def _c_commit_tree(path, tree: str, first: str, second: str, message: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "commit-tree", tree, "-p", first, "-p", second, "-F", "-"], cwd=str(path),
                          capture_output=True, text=True, env=_c_env(), input=message)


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


def held_by(url: str):
    """The id of an active phase `phase new` stamped pass_record, whose review has not passed, that records `url`
    (gh's URL of the PR): an entry's URL whose pr_key is `url`'s."""
    key = pr_key(url)
    if key is None:
        return None
    for pj in sorted(ACTIVE.glob("*/phase.json")) if ACTIVE.is_dir() else []:
        try:
            data = read_json(pj)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not data.get("pass_record"):
            continue
        review = data.get("review")
        if isinstance(review, dict) and review.get("status") == "pass":
            continue
        pr = data.get("pr")
        branches = pr.get("branches") if isinstance(pr, dict) else None
        if any(isinstance(e, dict) and pr_key(e.get("url")) == key
               for e in (branches if isinstance(branches, list) else [])):
            return data.get("id") if isinstance(data.get("id"), str) else pj.parent.name
    return None


def moved_releases(path, branch, base, declared=()) -> list:
    """The release pairs `branch` moved since its merge-base with `base` as last fetched (no network) that the rule
    numbers: what the landing lands. [] when it moved none, or only ones the rule cannot number
    (wf_release.unnumbered: the repo's custom lands them), or when the checkout cannot be read. Never raises."""
    try:
        if path is None or not Path(path).is_dir() or not branch:
            return []
        tip = _pr_branch_tip(path, branch)
        full, _shown = _pr_diff_ref(path, _pr_read_base(path, base))
        mb = _git(["merge-base", full, tip], cwd=path, check=False).stdout.strip() if tip and full else ""
        if not mb:
            return []
        return [p for p in (list(declared) or wf_release.detect(path, tip))
                if wf_release.moved(path, p, mb, tip) and not wf_release.unnumbered(path, p, mb, tip)]
    except Exception:  # noqa: BLE001 - an unreadable checkout lands by hand, as before
        return []


# --- the lock and the pending record --------------------------------------------------------------------------------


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


# --- the steps --------------------------------------------------------------------------------------------------


def _view(url: str, cwd) -> dict:
    out, why = _gh(["pr", "view", url, "--json", LAND_VIEW], cwd=cwd)
    view = _json_or_none(out) if why is None else None
    if not isinstance(view, dict) or not isinstance(view.get("state"), str):
        raise LandStop(f"gh pr view {url} could not be read ({why or 'its answer is not a PR'}): fix gh, then rerun")
    return view


def _settle(checkout: Path, repo, label: str, branch: str, base: str, declared: list) -> dict:
    """`pr base-in`'s code in the checkout (its lines printed `land: `-prefixed): the info of a settled branch."""
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            code, info = base_in(checkout, repo, label, branch, base, declared, fetch=True)
    except SystemExit as exc:
        code, info = 1, {"result": "refused"}
        buf.write(f"{exc.code}\n")
    lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
    for line in lines:
        print(f"land: {line}")
    if code != 0 or info.get("result") not in ("merged", "up-to-date", "renumbered"):
        raise LandStop(f"taking origin/{base} into {branch} stopped ({' / '.join(lines)[:600]}): do what it names where "
                       f"{branch} is checked out ({checkout}) (a conflict: merge origin/{base} in by hand), commit and push "
                       f"it, then rerun", repush=True)
    return info


def _push(checkout: Path, src: str, ref: str) -> tuple:
    """`(pushed, the porcelain line for ref or git's error)`: a non-force push of `src` to origin's `ref`."""
    proc = _c_push(checkout, src, ref)
    line = next((ln for ln in proc.stdout.splitlines() if "\t" in ln and ln.split("\t")[1].endswith(f":{ref}")), "")
    return proc.returncode == 0, (line or _one_line((proc.stderr or proc.stdout).strip()) or f"exit {proc.returncode}")


def _push_main(checkout: Path, merge: str, base: str) -> tuple:
    return _push(checkout, merge, f"refs/heads/{base}")


def _merge_commit(checkout: Path, view: dict, url: str, branch: str, main_read: str, settled: str) -> str:
    owner = view.get("headRepositoryOwner")
    login = owner.get("login") if isinstance(owner, dict) and isinstance(owner.get("login"), str) else None
    login = login or (url.split("github.com/", 1)[-1].split("/", 1)[0] if "github.com/" in url else "origin")
    title = _one_line(str(view.get("title") or "")).strip()
    message = f"Merge pull request #{view.get('number')} from {login}/{branch}\n" + (f"\n{title}\n" if title else "")
    proc = _c_commit_tree(checkout, f"{settled}^{{tree}}", main_read, settled, message)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise LandStop(f"git commit-tree failed in {checkout}: {_one_line(proc.stderr.strip())}; nothing was pushed to the "
                       f"base; fix git, then rerun")
    return proc.stdout.strip()


def _roll(checkout: Path, merge: str, plans: list, branch: str, base: str):
    """wf_release.roll_commit on the merge (step 3), or a LandStop."""
    try:
        return wf_release.roll_commit(checkout, merge, plans)
    except (wf_release.ReleaseConflict, RuntimeError) as exc:
        heads = isinstance(exc, wf_release.ReleaseConflict)
        fix = f"fix its changelog in {checkout} ({branch}), commit and push it" if heads else "fix git"
        raise LandStop(f"moving the oldest releases stopped ({_one_line(str(exc))}): {fix}, then rerun; nothing was "
                       f"pushed to {base}", repush=heads) from None


def _look(checkout: Path, base: str) -> str:
    q = shlex.quote(str(checkout))
    return f"git -C {q} fetch origin {shlex.quote(base)}; git -C {q} log --first-parent -3 {shlex.quote('origin/' + base)}"


def _fetch_failed(got, merge: str, look: str, rerun: bool = True) -> LandStop:
    """The failed fetch's stop; `rerun` off where the record's exit (which ends in its rerun) follows."""
    return LandStop(f"the fetch to verify the landing failed ({_one_line(got.stderr.strip())}): the merge {merge[:7]} "
                    f"was pushed; read the base by hand ({look})" + (", then rerun" if rerun else ""))


def _held_tip(checkout: Path, base: str, merge: str, look: str) -> str:
    """origin/<base>'s tip as last fetched, when it is `merge` or descends from it; else a LandStop."""
    tip = _rev_parse(f"refs/remotes/origin/{base}", cwd=checkout)
    if not tip or not (tip == merge or _is_ancestor(checkout, merge, tip)):
        raise LandStop(f"origin/{base} ({(tip or 'missing')[:7]}) does not hold the landing merge {merge[:7]}: the base was "
                       f"rewritten after the push; read it ({look}) and land again by hand or rerun")
    return tip


def _main_fix(base: str, look: str) -> str:
    """The fix every landing stop on main's own content names: what main must hold, by a follow-up PR."""
    return f"in a follow-up PR make origin/{base}'s version the highest heading, held once; read it: {look}"


def _held_once(checkout: Path, base: str, rev: str, where: str, p: dict, v: str, look: str) -> None:
    """A LandStop unless the changelog set at `rev` holds `## v` exactly once."""
    n = wf_release.heading_count(checkout, rev, p, v)
    if n != 1:
        cls = ", ".join(wf_release.changelog_set(checkout, rev, p))
        why = "" if n else ": no entry carries the number"
        raise LandStop(f"the changelog set ({cls}) at {where} holds `## {v}` {n} times, not once{why}; "
                       f"{_main_fix(base, look)}")


def _main_checks(checkout: Path, base: str, merge: str, plans: list) -> None:
    """Step 4's checks right after the push, a LandStop at the first miss: (fetched) origin/<base> holds `merge`; each
    plan's version file at the merge reads its `new`, above the merge's first parent's; the changelog set holds `## new`
    exactly once at the merge and at origin/<base>."""
    look = _look(checkout, base)
    got = _c_fetch(checkout, base)
    if got.returncode != 0:
        raise _fetch_failed(got, merge, look)
    tip = _held_tip(checkout, base, merge, look)
    first = _rev_parse(f"{merge}^1", cwd=checkout)
    for p in plans:
        vf = p["version_file"]
        v_m, v_p = (wf_release.json_version(wf_release.show(checkout, r, vf)) if r else None for r in (merge, first))
        if v_m != p["new"] or (v_p is not None and not wf_release.semver_gt(v_m, v_p)):
            raise LandStop(f"{vf} at the landing merge {merge[:7]} reads {v_m}, not {p['new']} above {v_p} at its first "
                           f"parent: number it by hand in a follow-up PR (the next above origin/{base}); read it: {look}")
        for rev, where in ((merge, f"the landing merge {merge[:7]}"), (tip, f"origin/{base} ({tip[:7]})")):
            _held_once(checkout, base, rev, where, p, v_m, look)


NO_RECORD = "no engine landing of it is left unverified here"


def held_record(checkout: Path, base: str, tip: str, pairs: list, look: str) -> None:
    """The recorded pairs' rule at origin/<base>'s `tip` (module text, step 5), a LandStop at the first miss: each
    recorded number held once in its changelog set; while `tip` still has the recorded version file, its version held
    once there and no heading of the pair's own changelog file above it."""
    where = f"origin/{base} ({tip[:7]})"
    for p in pairs:
        _held_once(checkout, base, tip, where, p, p["new"], look)
        if wf_release.blob(checkout, tip, p["version_file"]) is None:
            continue  # main moved or deleted it since: main's own change, the number check only
        v = wf_release.json_version(wf_release.show(checkout, tip, p["version_file"]))
        if v is None:
            raise LandStop(f"{p['version_file']} at {where} has no semver version: {_main_fix(base, look)}")
        if v != p["new"]:
            _held_once(checkout, base, tip, where, p, v, look)
        top = v
        for h in wf_release.release_entries(wf_release.show(checkout, tip, p["changelog"])):
            top = h if wf_release.semver_gt(h, top) else top
        if top != v:
            raise LandStop(f"the changelog {p['changelog']} at {where} holds `## {top}` above its version {v} "
                           f"({p['version_file']}): {_main_fix(base, look)}")


def _record_exit(at: Path, base: str) -> str:
    """The one exit every stop names while a record is pending (module text, step 5)."""
    return (f"this re-check is the pending landing record {at}: once origin/{base} holds the release as it should "
            f"(read it), or no push of this landing reached it, remove it (rm {shlex.quote(str(at))}); then rerun")


def verify_merged(path, url: str, number, merge, fetch: bool = True) -> tuple:
    """Step 5 of the module text: a merged PR's landing finished, when this engine started it and has not seen it
    verified (PR `number`'s pending record, in `path`'s shared git dir, naming the PR `url` names, by pr_key: gh's URL
    in `pr land`, the entry's recorded one in the close; a record naming another PR reads as none). `merge` is GitHub's merge
    commit, read only when the record names none (the gh fallback). `(checked, why)`: `checked` the recorded pairs
    (`new` the landing's number), the record then removed, and `why` the merge it verified; when empty, `why` says why
    nothing was checked (NO_RECORD; with `fetch` off, a merge not fetched yet). A failed fetch is a LandStop, as is
    every miss, each naming the record's one exit; the record stays."""
    at = record_path(path, number)
    rec = read_record(at, url, number)
    if rec is None:
        return [], NO_RECORD
    base, merge = rec["base"], rec["merge"] or merge
    checkout = Path(path)
    try:
        if not isinstance(merge, str) or not SHA_RE.fullmatch(merge):
            raise LandStop(f"GitHub names no merge commit of {url} and its pending landing record names none: read it "
                           f"(gh pr view {url} --json mergeCommit)")
        look = _look(checkout, base)
        if fetch:
            got = _c_fetch(checkout, base)
            if got.returncode != 0:
                raise _fetch_failed(got, merge, look, rerun=False)
        elif _git(["cat-file", "-e", f"{merge}^{{commit}}"], cwd=checkout, check=False).returncode != 0:
            return [], f"its merge {merge[:7]} is not in this checkout (not fetched)"
        held_record(checkout, base, _held_tip(checkout, base, merge, look), rec["pairs"], look)
    except LandStop as exc:
        raise LandStop(f"{exc.do}; {_record_exit(at, base)}") from None
    if fetch:
        _drop_record(at)
    return [dict(p) for p in rec["pairs"]], merge


def _verify(checkout: Path, base: str, merge, plans: list, url: str, settled: str) -> tuple:
    """Step 4 of the module text: `(the PR's gh pr view answer, the merge it verified)` when every check holds, else a
    LandStop."""
    if merge is None:  # the gh fallback: GitHub made the merge
        for i in range(LAND_GH_POLLS[0]):
            view = _view(url, checkout)
            oid = (view.get("mergeCommit") or {}).get("oid") if isinstance(view.get("mergeCommit"), dict) else None
            if view.get("state") == "MERGED" and isinstance(oid, str) and SHA_RE.fullmatch(oid):
                merge = oid
                break
            time.sleep(LAND_GH_POLLS[1] if i + 1 < LAND_GH_POLLS[0] else 0)
        else:
            raise LandStop(f"gh pr merge ran but GitHub does not read {url} merged: read it (gh pr view {url}), then rerun")
    _main_checks(checkout, base, merge, plans)
    for i in range(LAND_GH_POLLS[0]):
        view = _view(url, checkout)
        if view.get("state") == "MERGED":
            return view, merge
        time.sleep(LAND_GH_POLLS[1] if i + 1 < LAND_GH_POLLS[0] else 0)
    raise LandStop(f"GitHub still reads {url} {view.get('state')} though origin/{base} holds its head {settled[:7]} (merge "
                   f"{merge[:7]}): it marks a PR merged when its head reaches the base by a push, so read it (gh pr view "
                   f"{url}) and rerun once it does; if it never does, ask the operator")


def land(path, repo, label: str, url: str, base_hint=None, declared=(), on_push=None) -> dict:
    """Land one PR (the module text): `{"version", "merge", "view", "base"}`, or a LandStop with the fix. `path` is the
    repo's checkout (any worktree of it), `repo` its registry name (None: the one repo), `label` the repo's label
    (`host`, `root` or the name); `on_push(sha)` is called once the settled branch is pushed at `sha`."""
    view = _view(url, path)
    pr_url, number = pr_identity(view, url)
    held = held_by(pr_url)
    if held:
        raise LandStop(f"{pr_url} is {held}'s recorded PR and {held}'s review has not passed: it lands at {held}'s close, "
                       f"after the pass ({WORKFLOW_CMD} close {held})")
    branch, base = view.get("headRefName"), view.get("baseRefName")
    if view.get("state") != "OPEN" or view.get("isDraft") is True:
        raise LandStop(f"{url} reads {view.get('state')}{' (a draft)' if view.get('isDraft') is True else ''} on GitHub, "
                       f"not an open, Ready PR: only an open one lands" + (f" (gh pr ready {url})" if view.get("isDraft") is True else ""))
    if not isinstance(branch, str) or not branch or not isinstance(base, str) or not base:
        raise LandStop(f"gh pr view {url} names no head or base branch: fix gh, then rerun")
    if base_hint and _pr_read_base(path, base_hint) != base:
        raise LandStop(f"{url}'s base on GitHub is {base}, recorded {base_hint}: retarget one of them, then rerun")
    with wf_tmp_checkout.checkout(path, branch, LandStop) as checkout:  # P144: a temporary one, never a switch
        return _land_in(checkout, repo, label, url, view, pr_url, number, branch, base, declared, on_push)


def _land_in(checkout: Path, repo, label: str, url: str, view: dict, pr_url: str, number: int, branch: str, base: str,
             declared, on_push) -> dict:
    if "origin" not in _pr_remotes(checkout):
        raise LandStop(f"{checkout} has no origin remote to land through: land {url} by its repo's custom")
    head = _rev_parse("HEAD", cwd=checkout)
    q, qb, qo = shlex.quote(str(checkout)), shlex.quote(branch), shlex.quote(f"origin/{branch}")
    if head != view.get("headRefOid"):
        raise LandStop(f"{branch} in {checkout} is at {(head or '?')[:7]} but the PR's head is "
                       f"{str(view.get('headRefOid'))[:7]}: push your commits (git -C {q} push origin {qb}) or take the "
                       f"PR's (git -C {q} fetch origin; git -C {q} merge --ff-only {qo}), then rerun")
    engine_mutation()
    lock = LandLock(checkout, url)
    lock.acquire()
    try:
        merge, at = None, record_path(checkout, number)
        if at.exists():  # read under the lock: the PR reads open, so that landing never reached its base
            print(f"land: the pending record {at} of an earlier landing of {url} (the PR still open) is replaced at "
                  f"this landing's push")
        for attempt in range(1, LAND_TRIES + 1):
            info = _settle(checkout, repo, label, branch, base, list(declared))
            plans, hand = info["plans"], [p for p in info["plans"] if p.get("hand")]
            if not plans or hand:
                why = "; ".join(f"{p['folder']}: {p['hand']}" for p in hand) or f"none against origin/{base}"
                raise LandStop(f"{branch} moves no detected release the engine numbers ({why}): land {url} by its repo's "
                               f"custom (nothing was pushed)")
            settled, main_read = _rev_parse("HEAD", cwd=checkout), info["theirs"]
            pushed, line = _push(checkout, settled, f"refs/heads/{branch}")
            if not pushed:
                raise LandStop(f"the push of {branch} to origin was refused ({line}): someone pushed to the PR branch; take "
                               f"it in (git -C {q} fetch origin; git -C {q} merge {qo}), then rerun")
            if on_push is not None:
                on_push(settled)
            merge = _merge_commit(checkout, view, url, branch, main_read, settled)
            tip, rolled = _roll(checkout, merge, plans, branch, base)
            _write_record(at, pr_url, number, base, merge, plans)
            pushed, line = _push_main(checkout, tip, base)
            if pushed:
                also = f"; its roll {tip[:7]} moved {'; '.join(rolled)}" if rolled else ""
                print(f"land: pushed {merge[:7]} to {base} -- {', '.join(p['folder'] + ' ' + p['new'] for p in plans)}{also}")
                break
            if any(m in line for m in MAIN_MOVED):
                merge = None
                _drop_record(at)  # this try's push never reached the base
                if attempt < LAND_TRIES:
                    print(f"land: {base} moved since the fetch ({line}): {'merge and roll dropped, ' if rolled else ''}"
                          f"re-fetching and re-numbering (try {attempt + 1} of {LAND_TRIES})")
                continue
            print(f"land: the push to {base} was refused ({line}): falling back to gh pr merge {url} --merge "
                  f"--match-head-commit {settled} (the one GitHub write{', no roll' if rolled else ''})")
            _write_record(at, pr_url, number, base, None, plans)
            _out, why = _gh(["pr", "merge", url, "--merge", "--match-head-commit", settled], cwd=checkout)
            if why is not None:
                raise LandStop(f"the push to {base} was refused ({line}) and gh pr merge failed ({why}): land {url} by its "
                               f"repo's custom (its branch {branch} is pushed at {settled[:7]}), then rerun")
            merge = None
            break
        else:
            raise LandStop(f"{base} moved on every one of {LAND_TRIES} tries (each push refused: {line}): another landing "
                           f"keeps winning; rerun")
        view, merge = _verify(checkout, base, merge, plans, url, settled)
        _drop_record(at)
    finally:
        lock.release()
    return {"version": ", ".join(p["new"] for p in plans), "merge": merge, "view": view, "base": base}


def cmd_pr_land(args: argparse.Namespace) -> int:
    """`pr land <url> [--repo <name>]`: a task's landing, with no phase (the close's `land` step runs the same)."""
    target = _pr_target({}, args.repo, "pr land")
    mode = pr_team_mode(target["repo"])
    rerun = f"then {WORKFLOW_CMD} pr land {args.url}" + (f" --repo {args.repo}" if args.repo else "")
    if mode != "solo":
        print(f"stop=land do={target['label']} is {'a team repo: the team merges' if mode == 'team' else 'not recorded solo or team'}"
              f" -- pr land lands only a solo repo's PR ({WORKFLOW_CMD} pr team{' --repo ' + args.repo if args.repo else ''})")
        return 1
    declared = wf_release.declared(args.release)
    try:
        view = _view(args.url, target["path"])
        branch = view.get("headRefName") if isinstance(view.get("headRefName"), str) else None
        if view.get("state") == "MERGED":  # a rerun after a stop: it holds until the base does (module text, step 5)
            oid = (view.get("mergeCommit") or {}).get("oid") if isinstance(view.get("mergeCommit"), dict) else None
            checked, why = verify_merged(target["path"], *pr_identity(view, args.url), oid)
            if not checked:
                print(f"merged={target['label']}:{branch} url={args.url} -- merged on GitHub; {why}")
                return 0
            got = {"version": ", ".join(p["new"] for p in checked), "merge": why}  # the merge it verified, not gh's
        elif not moved_releases(target["path"], branch, view.get("baseRefName"), declared):
            raise LandStop(f"{branch or args.url} moves no detected release the engine numbers, so it does not land it: "
                           f"land {args.url} by its repo's custom (its CLAUDE.md, AGENTS.md or CONTRIBUTING; none stated: gh "
                           f"pr merge {args.url} with the repo's one allowed method)")
        else:
            got = land(target["path"], target["repo"], target["label"], args.url, None, declared)
    except LandStop as exc:
        print(f"stop=land do={exc.do}; {rerun}")
        return 1
    print(f"landed={target['label']}:{branch} version={got['version']} merge={got['merge'][:7]} url={args.url}")
    return 0
