"""The landing (0.51.0): a solo repo's PR whose branch moved a detected release the rule numbers (wf_release; one it
cannot, `unnumbered`, lands by the repo's custom) lands with no hand step, numbered against current main. The close's
`land` step runs it in-process; `pr land <url>` runs it for a task. The PR is the one gh names: `gh pr view`'s `url`
(its pr_key's number gh's `number`, else a stop) is its one identity, whatever spelling was typed. The hold, the
pending record and the close's re-check compare only the PR a URL names, its key (`pr_key`: host, owner, repo and
number, case-folded; http or https, a leading `www.` of the host dropped, any path tail after `/pull/<n>`, the query
and the fragment ignored, percent-escapes not decoded, a number of at most 9 digits); a URL with no key names no PR
and matches nothing (`pr_key`, in wf_land_lock).

1. The per-repo lock (wf_land_lock): a file in the repo's shared git dir (`git rev-parse --git-common-dir`, one for every worktree
   of the repo), created exclusively and whole (an O_EXCL file of its own, hard-linked to the lock's name), holding
   the pid, host, PR URL and time. A live holder on this host is waited on (polled,
   at most LAND_LOCK_WAIT, then a stop naming it); a dead pid on this host is taken over with a line; another host's
   holder and a file that does not read as a lock count as live and are never deleted. Released in `finally`.
2. Settle (P155: wf_land_batch runs steps 2 and 3 for every PR queued onto the base, one batch). Each try first
   fetches origin <base> and confirms the tip it read (wf_ci.base_tip, `gh run list` reads): a run of the set the
   base's earlier tip ran (`push` and `workflow_run`, never `workflow_dispatch`) queued, in progress, failed or not
   started yet on it is a LandStop naming each run and its command, before the settle: the try pushes nothing. On the
   first try nothing is pushed anywhere, so the rerun once the base is green reads the PR's CI unchanged; on a later
   try (the base moved after an earlier try pushed a combined tip) the stop says this landing pushed its settle onto a
   confirmed tip to the PR branch and names that head (the close re-recorded it, `on_push`), and so does every later
   stop of the tries that does not name it; a stop, never a wait. Then `pr base-in`'s code (`_settle`), in a temporary
   detached worktree at the PR's queued head (no checkout moves), takes in that confirmed tip, or the batch's previous
   merge, by its sha (`tip`: no fetch and no second read of origin/<base>, so a ref another worktree's fetch moved
   meanwhile is never merged; the release numbered by the branch's bump level applied to that tip's version,
   wf_release.renumber). After the first settle, once per landing: a pair at the base read whose version file is a
   `.claude-plugin/plugin.json` naming the running plugin (its own plugin.json's `name`) above this engine's version
   prints one `land: warning:` line noting that this landing runs under the older engine's rules and may miss newer
   rules on the base, advising an update before the next landing; never a stop.
3. Merge without touching a checkout: `git commit-tree <settled tree> -p <the tip taken in> -p <settled head>`, message
   `Merge pull request #<n> from <owner>/<branch>`, a blank line, the PR title (read with `gh pr view`; written to
   git on stdin, never into a shell string), then any roll (wf_release.roll_commit: the oldest releases moved to
   `changelog/` in a commit on top of the batch's last merge, never in a branch's own commits). The combined tip goes
   to the carrier PR's branch and its run there checks it (wf_land_batch), then it is pushed non-force with
   `--porcelain` under `LC_ALL=C` to `refs/heads/<base>`: a compare-and-swap, a fast-forward. Refused as `fetch
   first` / `non-fast-forward` (main moved: another machine landed), the batch is rebuilt on the fresh tip, at most
   LAND_TRIES times, then stops (where the base has push CI, the next try stops on the moved tip, not confirmed yet);
   refused for any other reason (a protected branch) it falls back to `gh pr merge <carrier url> --merge
   --match-head-commit <its head>`, the one GitHub write, and says so. GitHub marks a PR merged when its head reaches
   the base by a push. Before each push to the base (and before the fallback) each PR's pending record (wf_land_lock)
   is written, under the lock: a file per PR number beside the lock (`sikstack-land.<n>.pending`) naming the number
   and gh's URL (together the PR: a record naming another PR's URL reads as no record of this one, never a stop and
   never removed), the base, its merge (None for the fallback's carrier: GitHub's) and the pairs it numbered
   (`version_file`, `changelog`, `new`). One a holder killed before its push left (the PR still open) is replaced; a
   try's push refused because main moved drops them at once, so a record names only a push that may have reached the
   base, or the fallback's.
4. Verify: fetch; the base's tip is the merge or descends from it; the version at the merge is the settled number,
   above its first parent's; the changelog set (wf_release.changelog_set) holds exactly one heading of it at the
   merge and at the tip; `gh pr view` reads MERGED within LAND_GH_POLLS. Any miss is a LandStop with the fix, the
   record kept; when every check holds the record is removed. Then each plan's changelog above wf_release.WARN_LINE at
   the pushed tip (the roll's, when it rolled; GitHub's merge for the fallback) prints one `land: warning:` line saying
   why no roll moved it.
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
import posixpath
import shlex
import subprocess
import time
from pathlib import Path

import wf_ci
import wf_release
import wf_setup
from wf_store import WORKFLOW_CMD
from wf_stamp import ENGINE_UPDATE_HOW
from wf_model import _one_line, ACTIVE, read_json
from wf_gitio import _git, _rev_parse
from wf_repo_base import _is_ancestor
from wf_pr import _pr_branch_tip, _pr_diff_ref, _pr_read_base, _pr_remotes, _pr_target
from wf_pr_rules import pr_team_mode
from wf_pr_sync import _gh, _json_or_none
from wf_pr_record import base_in
from wf_land_lock import (  # noqa: F401 -- the callers' names (wf_close: url_number, LandStop)
    LandLock, LandStop, pr_identity, pr_key, queued_head, read_record, record_path, SHA_RE, url_number, _drop_record,
    _write_record,
)

LAND_TRIES = 3
LAND_GH_POLLS = (6, 2.0)  # gh pr view reads after the merge, and the pause between them
LAND_VIEW = ("state,isDraft,number,url,title,headRefName,headRefOid,headRepositoryOwner,baseRefName,mergeCommit,mergedAt,"
             "reviewDecision")
MAIN_MOVED = ("(fetch first)", "(non-fast-forward)")


def _c_env() -> dict:
    """git's environment here: LC_ALL=C, so its refusal text is parsed only in the C locale."""
    return {**os.environ, "LC_ALL": "C", "LANGUAGE": "C"}


def _c_push(path, src: str, ref: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "push", "--porcelain", "origin", f"{src}:{ref}"], cwd=str(path), capture_output=True,
                          text=True, env=_c_env())


def _c_fetch(path, base: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "fetch", "origin", base], cwd=str(path), capture_output=True, text=True, env=_c_env())


def _c_commit_tree(path, tree: str, first: str, second: str, message: str, extra=()) -> subprocess.CompletedProcess:
    more = [a for sha in extra for a in ("-p", sha)]
    return subprocess.run(["git", "commit-tree", tree, "-p", first, "-p", second, *more, "-F", "-"], cwd=str(path),
                          capture_output=True, text=True, env=_c_env(), input=message)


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
        ref = _pr_branch_tip(path, branch)
        tip = ref and queued_head(path, _pr_read_base(path, base), branch, _rev_parse(ref, cwd=path))  # a carrier: its own
        full, _shown = _pr_diff_ref(path, _pr_read_base(path, base))
        mb = _git(["merge-base", full, tip], cwd=path, check=False).stdout.strip() if tip and full else ""
        if not mb:
            return []
        return [p for p in (list(declared) or wf_release.detect(path, tip))
                if wf_release.moved(path, p, mb, tip) and not wf_release.unnumbered(path, p, mb, tip)]
    except Exception:  # noqa: BLE001 - an unreadable checkout lands by hand, as before
        return []


# --- the steps --------------------------------------------------------------------------------------------------


def _view(url: str, cwd) -> dict:
    out, why = _gh(["pr", "view", url, "--json", LAND_VIEW], cwd=cwd)
    view = _json_or_none(out) if why is None else None
    if not isinstance(view, dict) or not isinstance(view.get("state"), str):
        raise LandStop(f"gh pr view {url} could not be read ({why or 'its answer is not a PR'}): fix gh, then rerun")
    return view


def _settle(checkout: Path, repo, label: str, branch: str, base: str, declared: list, tip: str, where=None) -> dict:
    """`pr base-in`'s code in the checkout (its lines printed `land: `-prefixed), taking in `tip` (the base's sha
    _base_read read and _base_confirmed confirmed, or the batch's previous tip) by sha, never origin/<base> read again:
    the info of a settled branch. `where`: the checkout a stop names (default `checkout`)."""
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            code, info = base_in(checkout, repo, label, branch, base, declared, fetch=False, tip=tip)
    except SystemExit as exc:
        code, info = 1, {"result": "refused"}
        buf.write(f"{exc.code}\n")
    lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
    for line in lines:
        print(f"land: {line}")
    if code != 0 or info.get("result") not in ("merged", "up-to-date", "renumbered"):
        raise LandStop(f"taking origin/{base} into {branch} stopped ({' / '.join(lines)[:600]}): do what it names where "
                       f"{branch} is checked out ({where or checkout}) (a conflict: merge origin/{base} in by hand), commit and push "
                       f"it, then rerun", repush=True)
    return info


def _push(checkout: Path, src: str, ref: str) -> tuple:
    """`(pushed, the porcelain line for ref or git's error)`: a non-force push of `src` to origin's `ref`."""
    proc = _c_push(checkout, src, ref)
    line = next((ln for ln in proc.stdout.splitlines() if "\t" in ln and ln.split("\t")[1].endswith(f":{ref}")), "")
    return proc.returncode == 0, (line or _one_line((proc.stderr or proc.stdout).strip()) or f"exit {proc.returncode}")


def _push_main(checkout: Path, merge: str, base: str) -> tuple:
    return _push(checkout, merge, f"refs/heads/{base}")


def _holds(base: str, branch: str, moved: str) -> str:
    """The PR branch head `moved` this landing's own push gave origin (its settle onto a confirmed tip), as a stop
    names it (step 2): what this landing did, never what the branch holds now (another push may have replaced it)."""
    return f"this landing pushed its settle onto a confirmed {base} tip to the PR branch {branch} at {moved[:7]}"


def _pushed(base: str, branch: str, moved) -> str:
    """What this landing pushed, as a stop before a try's own push says it: `moved` (_holds), None while no push of
    this landing changed the PR branch."""
    return f"nothing was pushed to {base}" + (" or the PR branch" if moved is None else f"; {_holds(base, branch, moved)}")


def _base_read(checkout: Path, base: str, said: str) -> str:
    """Step 2's fetch of origin/<base> and its tip as fetched (the sha the settle takes in), or a LandStop saying
    `said` (_pushed)."""
    got = _c_fetch(checkout, base)
    full, _shown = _pr_diff_ref(checkout, base)
    tip = _rev_parse(full, cwd=checkout) if got.returncode == 0 and full else None
    if not tip:
        why = _one_line((got.stderr or got.stdout).strip()) or f"no origin/{base} after it"
        raise LandStop(f"git fetch origin {base} failed in {checkout} ({why}): {said}; fix git or the network, then rerun")
    return tip


def _base_confirmed(checkout: Path, base: str, main_read: str, url: str, said: str) -> None:
    """Step 2's read of the base's tip (wf_ci.base_tip): a LandStop, before this try pushes anything, while a run of
    the set its earlier tip ran is queued, in progress, failed or not started yet on it, saying `said` (_pushed); a
    stop, never a wait."""
    waits, notes = wf_ci.base_tip(checkout, base, main_read, url)
    for note in notes:
        print(f"land: {note}")
    if waits:
        raise LandStop(f"{base}'s tip {main_read[:7]} is not confirmed green yet, so {said} (a landing onto it would "
                       f"merge past an unchecked tip): {'; '.join(waits)}; then rerun")


def _merge_commit(checkout: Path, view: dict, url: str, branch: str, main_read: str, settled: str, extra=()) -> str:
    owner = view.get("headRepositoryOwner")
    login = owner.get("login") if isinstance(owner, dict) and isinstance(owner.get("login"), str) else None
    login = login or (url.split("github.com/", 1)[-1].split("/", 1)[0] if "github.com/" in url else "origin")
    title = _one_line(str(view.get("title") or "")).strip()
    message = f"Merge pull request #{view.get('number')} from {login}/{branch}\n" + (f"\n{title}\n" if title else "")
    proc = _c_commit_tree(checkout, f"{settled}^{{tree}}", main_read, settled, message, extra)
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


def _engine_line(checkout: Path, base: str, main_read: str) -> None:
    """Step 2's warning (module text): one line when a pair at `main_read` (origin/<base> as the settle read it) has a
    `.claude-plugin/plugin.json` naming the running plugin above this engine's version. Never raises, never stops."""
    try:
        name, running = wf_setup.plugin_meta().get("name"), wf_setup.plugin_version()
        if not isinstance(name, str) or not name or not wf_release.SEMVER_RE.match(running):
            return
        for p in wf_release.detect(checkout, main_read):
            vf = p["version_file"]
            if posixpath.basename(vf) != "plugin.json" or posixpath.basename(posixpath.dirname(vf)) != ".claude-plugin":
                continue
            text = wf_release.show(checkout, main_read, vf)
            data, v = json.loads(text), wf_release.json_version(text)
            if isinstance(data, dict) and data.get("name") == name and v and wf_release.semver_gt(v, running):
                print(f"land: warning: this engine (sikstack {running}) is older than {vf} on {base} ({v}): this landing "
                      f"runs under {running}'s rules (such as its changelog roll threshold) and may miss newer landing "
                      f"rules on {base}; update it ({ENGINE_UPDATE_HOW}) and restart the app it runs in before the "
                      f"next landing")
                return
    except Exception:  # noqa: BLE001 - a warning only: an unreadable file never stops a landing
        return


def _size_lines(checkout: Path, base: str, tip: str, plans: list, fallback: bool) -> None:
    """Step 4's warning (module text): one line per plan whose changelog at the pushed `tip` is above WARN_LINE."""
    for p in plans:
        size = len(wf_release.blob(checkout, tip, p["changelog"]) or b"")
        if size <= wf_release.WARN_LINE:
            continue
        d = wf_release._roll_dir(p)
        if fallback:
            why = "the gh pr merge fallback lands with no roll; the next landing's roll moves its oldest releases"
        elif wf_release.archive_top(checkout, tip, p) is None:
            why = (f"no roll moves its oldest releases: {d}/ " + ("does not read 01..N (a gap): renumber it without one"
                   if len(wf_release.changelog_set(checkout, tip, p)) > 1 else f"is no archive: start it ({d}/01.md "
                   f"holding the oldest releases)") + " in a follow-up PR")
        else:
            why = ("the roll left it there (its note above says why, or its newest release, which always stays, is "
                   "that large)")
        print(f"land: warning: {p['changelog']} is {size} B at {base} {tip[:7]}, above the {wf_release.WARN_LINE:,} B "
              f"near line: {why}")


def precheck(path, url: str, base_hint=None) -> tuple:
    """The PR a landing takes (the module text's identity and hold): `(view, gh's URL, gh's number, branch, base)` of an
    open, Ready PR no unpassed phase holds, its base the recorded one; else a LandStop with the fix."""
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
    if "origin" not in _pr_remotes(path):
        raise LandStop(f"{path} has no origin remote to land through: land {url} by its repo's custom")
    local, head = _rev_parse(f"refs/heads/{branch}", cwd=path), view.get("headRefOid")
    if local and isinstance(head, str) and local != head and not _is_ancestor(path, local, head):
        from wf_merge import _branch_pull_cmd, _pr_checkout_of
        p = Path(path)
        take, _ = _branch_pull_cmd(p, branch, _pr_checkout_of(p, branch))
        q, qb = shlex.quote(str(path)), shlex.quote(branch)
        raise LandStop(f"{branch} in {path} is at {local[:7]} but the PR's head is {head[:7]}: push your commits (git -C "
                       f"{q} push origin {qb}) or take the PR's ({take}), then rerun")
    return view, pr_url, number, branch, base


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
        else:
            import wf_land_batch  # the batch imports this module: bound here, at the call
            if not moved_releases(target["path"], branch, view.get("baseRefName"), declared):
                wf_land_batch.unlanded(target["path"], view, args.url)  # the head rule (wf_land_batch step 2): a stop first
                raise LandStop(f"{branch or args.url} moves no detected release the engine numbers, so it does not land "
                               f"it: land {args.url} by its repo's custom (its CLAUDE.md, AGENTS.md or CONTRIBUTING; none "
                               f"stated: gh pr merge {args.url} with the repo's one allowed method)")
            got = wf_land_batch.land(target["path"], target["repo"], target["label"], args.url, None, declared)
    except LandStop as exc:
        print(f"stop=land do={exc.do}; {rerun}")
        return 1
    print(f"landed={target['label']}:{branch} version={got['version']} merge={got['merge'][:7]} url={args.url}")
    return 0
