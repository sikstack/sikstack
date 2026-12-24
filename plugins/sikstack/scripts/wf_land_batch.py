"""The batch landing (P155): solo PRs accepted together land on their base as one batch, on one tree a run checked. The
close's `land` step and `pr land` run it in-process; wf_land holds the steps it shares (the confirm of the base's tip,
the settle, the merge commit, the roll, the verify) and the module text of each.

1. Queue: each call puts its PR in the queue beside the landing lock (`sikstack-land.<n>.queued` in the repo's shared
   git dir: URL, number, branch, base, the head read and the CI the close's `ci` step read), then takes the lock. A PR
   whose `reviewDecision` reads CHANGES_REQUESTED is never queued: a change request after Ready never lands, the stop
   names `phase reopen`. A head the engine pushed (below) keeps the entry queued before it.
2. Members: under the lock, every queued PR onto the same base, oldest first, read again (`gh pr view`); one that is
   not open and Ready, carries a change request, is held by a phase whose review has not passed, was retargeted, or
   whose head moved since it was queued (not by the engine's push) is left out with a `land:` line, its entry
   dropped (the caller's own: a stop). The head rule: `pr land` and the close's `land` step read it (`unlanded`)
   before any landing or advice to land by the repo's custom; `close --dry-run` fetches nothing and reads it not: it
   stops at `land` as the close does, advising no hand merge. It reads a shape, not who made it, from the heads
   themselves, never a file of this clone: the shape step 3 builds, a `Merge pull request #<n>` commit off the base
   whose first parents, through more such merges or a roll, reach the base. GitHub's merges of stacked PRs with nothing of the branch's own under them have
   it too, and are read the same way; a merge whose first parents reach another commit off the base is not read.
   Each merge of that shape in a member's head (as queued, and on GitHub, fetched when missing as `pull/<n>/head`)
   names a PR that must be a member whose queued head holds the head that merge took (its second parent, or the one
   under the settle's merge or renumber on it). Any other, or a head, base or history git cannot read, holds: the
   member is left out with a `land:` line, its entry kept (the caller's own: a stop naming its branch and those PRs,
   and the ways forward: land them with it unless GitHub reads one MERGED or CLOSED (a state gh cannot read is named
   unread), or the operator resets the branch after checking which commits are its own (listed, never named; a
   reset drops every commit not kept); no reset command is printed, and the engine never force-pushes).
3. Build, on the base's tip confirmed green (wf_land step 2; else a stop before any push): each member, from the head
   it was queued with, in a temporary detached worktree (no one's checkout moves), is settled by `pr base-in`'s code
   onto the previous tip by sha (numbered above the one before) and merged by `commit-tree` with the previous tip as
   first parent and its settled head as second; the roll (wf_release.roll_commit) goes on top. A batch waiting on the
   same base tip whose members are a prefix of these is extended from its combined tip; otherwise it is built anew,
   and each member head the engine pushed before (an earlier combined tip, holding only members, by step 2) is a
   further parent of the last merge, so every pushed PR head stays reachable. A member whose settle stops is left out
   (the caller's own: a stop), and step 2's last rule is read again.
4. Carrier: a lone member (its head on GitHub the one it was queued with) whose settle made no commit and no roll is
   the tree its own run checked: that run must read green or none (its close's `ci` read; `pr land` reads it here),
   else a stop before any push; then it lands at once. Otherwise the combined tip is pushed, non-force, to the carrier
   (the last member's PR branch; the close re-records its head when it is the caller's), the batch record is written
   beside the lock (`sikstack-land.<base key>.batch`: base, the base tip it was built on, the members with their
   heads, settles, merges and releases, the tip and every head pushed per PR) and the carrier's run on that tip is
   read (wf_ci.pr_ci), the batch's only CI read (a member's own run is not read): green or none (no run anywhere, or
   none started on it in 10 min, as the close's `ci` step reads a PR) goes on; red stops naming the run and every
   member; pending stops (a stop, never a wait on a run: only GitHub's own lag, its old head or a run not listed yet,
   is looked at again, for at most a minute after the push, wf_ci.Look; checks read green after such a lag count only
   with the tip's own runs listed and green). A rerun of any member's close, or `pr land`, on an unchanged batch and
   base tip reads the carrier's run again; a member arriving meanwhile extends the batch; a moved base rebuilds it.
5. Land: each member's pending record (wf_land step 3) is written, then the base moves to the combined tip by one
   non-force push (`--porcelain`, a compare-and-swap: a fast-forward, no new merge). Refused because the base moved:
   the records are dropped and the batch is rebuilt on the new tip (at most LAND_TRIES tries); refused otherwise:
   `gh pr merge <carrier> --merge --match-head-commit <its head>`, the one GitHub write. Then each member is verified
   (wf_land step 4: its merge held, its number once, its PR read MERGED; any miss a stop naming it, its record kept),
   its record, its queue entry and the batch record removed, and the landed batch noted (`sikstack-land.<base
   key>.landed`) for a later call whose PR it landed.

The close's reread and `ci` step read a head a waiting batch pushed to a member as the engine's own (`adopt`,
`carrier_ci`): never a changed PR, and its run is the carrier's, read here."""
from __future__ import annotations

import contextlib
import re
import tempfile
from pathlib import Path

import wf_ci
import wf_land
import wf_tmp_checkout
from wf_gitio import _git, _rev_parse
from wf_land_lock import (
    LandLock, LandStop, batch_path, drop_file, pr_key, queue_path, read_json_file, read_queue, record_path, SHA_RE,
    write_whole, _drop_record, _write_record,
)
from wf_model import _one_line, now_iso
from wf_pr_sync import _gh, _pr_gh_state
from wf_repo_base import _is_ancestor
from wf_stamp import engine_mutation
from wf_store import WORKFLOW_CMD

CHECKED = ("green", "none")  # a CI read a landing goes on with (wf_ci.pr_ci; none: no run checks it, as the close)
PLAN_KEYS = ("folder", "version_file", "changelog", "new")


class _LeftOut(Exception):
    def __init__(self, number: int):
        super().__init__(number)
        self.number = number


def pushed_heads(batch, number) -> list:
    """The heads the engine pushed to PR `number`'s branch as a batch's combined tip (the batch record's `pushed`)."""
    got = (batch or {}).get("pushed") if isinstance(batch, dict) else None
    heads = got.get(str(number)) if isinstance(got, dict) else None
    return [h for h in heads if isinstance(h, str)] if isinstance(heads, list) else []


def batched(path, url, head, base) -> bool:
    """True when `head` is a combined tip a waiting batch onto `base` pushed to the PR `url` names, a member of it."""
    key = pr_key(url)
    batch = read_json_file(batch_path(path, base)) if isinstance(base, str) and base and key else None
    return bool(batch and isinstance(head, str) and head in pushed_heads(batch, key[3])
                and any(isinstance(m, dict) and pr_key(m.get("url")) == key for m in batch.get("members") or []))


def adopt(entry: dict, view: dict, path) -> None:
    """The close's reread: a head a waiting batch pushed to this PR is the engine's own push, re-recorded as its head."""
    head = (view or {}).get("headRefOid")
    if head and head != entry.get("head") and batched(path, entry.get("url"), head, view.get("baseRefName")):
        entry["head"] = head


def carrier_ci(entry: dict, path, view):
    """The close's `ci` step for a PR whose head a waiting batch pushed: `(ci, detail)`, its run read at land; else None."""
    view = view or {}
    if batched(path, entry.get("url"), view.get("headRefOid"), view.get("baseRefName")):
        return "none", "its batch's carrier run is read at land"
    return None


def _changes(url: str, phase) -> str:
    return (f"{url} reads CHANGES_REQUESTED on GitHub: a change request after Ready never lands; it is left out of the "
            f"batch. On the operator's word: {WORKFLOW_CMD} phase reopen {phase or '<its phase>'} --note "
            f"\"operator-reported: <what>\" (the pr skill's reopen.md)")


def _enqueue(path, q: dict) -> None:
    """Step 1: the PR's queue entry; one queued before (its head the same, or one a batch pushed) keeps its place."""
    at = queue_path(path, q["number"])
    old = read_json_file(at)
    batch = read_json_file(batch_path(path, q["base"]))
    if (old and pr_key(old.get("url")) == pr_key(q["url"]) and old.get("base") == q["base"]
            and (old.get("head") == q["head"] or q["head"] in pushed_heads(batch, q["number"]))):
        q = dict(old, ci=q.get("ci") or old.get("ci"))
    write_whole(at, q)


def land(path, repo, label: str, url: str, base_hint=None, declared=(), on_push=None, ci=None, phase=None) -> dict:
    """Land PR `url` with whatever is queued beside it (the module text): `{"version", "merge", "view", "base"}` once it
    is on its base, else a LandStop with the fix (the carrier's wait among them). `ci` is the close's read of its tip;
    `phase` names it in a stop; `on_push(sha)` is called once a combined tip is pushed to its own branch."""
    view, pr_url, number, branch, base = wf_land.precheck(path, url, base_hint)
    head = view.get("headRefOid")
    if not isinstance(head, str) or not SHA_RE.fullmatch(head):
        raise LandStop(f"gh pr view {url} names no head commit: fix gh, then rerun")
    if view.get("reviewDecision") == "CHANGES_REQUESTED":
        drop_file(queue_path(path, number))
        raise LandStop(_changes(pr_url, phase))
    engine_mutation()
    _enqueue(path, {"number": number, "url": pr_url, "branch": branch, "base": base, "head": head,
                    "declared": [dict(p) for p in declared], "ci": ci, "at": now_iso()})
    lock = LandLock(path, url)
    lock.acquire()
    try:
        return _batch_run(path, repo, label, pr_url, number, base, on_push, phase)
    finally:
        lock.release()


def _landed(path, url: str, number: int, base: str, view: dict) -> dict:
    """The caller's PR reads MERGED under the lock: another call's batch landed it (its verify ran there, or runs now)."""
    oid = (view.get("mergeCommit") or {}).get("oid") if isinstance(view.get("mergeCommit"), dict) else None
    checked, why = wf_land.verify_merged(path, url, number, oid)
    note = read_json_file(batch_path(path, base, "landed")) or {}
    mine = next((m for m in note.get("members") or [] if isinstance(m, dict) and pr_key(m.get("url")) == pr_key(url)), {})
    drop_file(queue_path(path, number))
    version = ", ".join(p["new"] for p in checked) or str(mine.get("version") or "")
    merge = why if checked else str(mine.get("merge") or oid or "")
    print(f"land: {url} was landed by the batch of {note.get('at') or 'another landing'} (its record verified: "
          f"{'yes' if checked else why})")
    return {"version": version, "merge": merge, "view": view, "base": base}


def _out_why(path, q: dict, view: dict, batch, phase):
    """Why a queued PR is left out of the batch (step 2), else None."""
    state, head = view.get("state"), view.get("headRefOid")
    if state == "MERGED":
        return "it reads MERGED (landed already)"
    if state != "OPEN" or view.get("isDraft") is True:
        return f"it reads {state}{' (a draft)' if view.get('isDraft') is True else ''}: only an open, Ready PR lands"
    if view.get("reviewDecision") == "CHANGES_REQUESTED":
        return _changes(q["url"], phase)
    held = wf_land.held_by(q["url"])
    if held:
        return f"{held}'s review has not passed: it lands at {held}'s close"
    if view.get("baseRefName") != q["base"]:
        return f"its base is now {view.get('baseRefName')}, not {q['base']}: its close queues it again"
    if head != q["head"] and head not in pushed_heads(batch, q["number"]):
        return (f"its head moved to {str(head)[:7]} since it was queued at {q['head'][:7]} (someone pushed to the PR "
                f"branch): read it; its close (or pr land) queues it again")
    return None


def _has(path, sha: str) -> bool:
    return _git(["cat-file", "-e", f"{sha}^{{commit}}"], cwd=path, check=False).returncode == 0


def _members(path, base: str, me: int, batch, phase) -> list:
    """Step 2: the batch's members, oldest first, each with its `view`; the caller's own left out is a LandStop."""
    got = []
    for q in read_queue(path, base):
        view = wf_land._view(q["url"], path)
        why = _out_why(path, q, view, batch, phase if q["number"] == me else None)
        if why is None and not _has(path, q["head"]):
            wf_land._c_fetch(path, q["branch"])
            why = None if _has(path, q["head"]) else f"its head {q['head'][:7]} is not on origin/{q['branch']}"
        if why is not None:
            drop_file(queue_path(path, q["number"]))
            if q["number"] == me:
                raise LandStop(why)
            print(f"land: {q['url']} is left out of this batch: {why}")
            continue
        got.append(dict(q, view=view))
    if not any(m["number"] == me for m in got):
        raise LandStop(f"PR #{me} is not in the landing queue (its entry was removed meanwhile): rerun")
    return got


PR_MERGE = re.compile(r"Merge pull request #([0-9]{1,9}) from ")
ROLL = "chore(release): move the oldest releases to "  # wf_release.roll_commit's subject: the roll on a combined tip


class _Unread(Exception):
    """The head rule could not read a head (step 2): it holds, never reads as a head of the PR's own."""


def _pull(number) -> str:
    return f"pull/{number}/head"  # GitHub serves every PR's head there on the base repo, a fork's too


def _merges(path, base_ref: str, head, number, fetch: bool = True) -> list:
    """The merges of a combined tip in `head`'s history off `base_ref`, newest first: `[(n, sha, parents)]`. A combined
    tip has step 3's shape: a `Merge pull request #<n>` commit whose first parents, through more of them or a roll,
    reach the base (whoever made it); any other merge is not read. `head` is fetched (`origin pull/<number>/head`)
    when this clone lacks it, never when `fetch` is off; _Unread when it still lacks it, or git cannot read the history."""
    if not isinstance(head, str) or not SHA_RE.fullmatch(head):
        raise _Unread(f"GitHub names no head commit of it ({_one_line(repr(head))[:50]})")
    if not _has(path, head):
        if not fetch:
            raise _Unread(f"its head {head[:7]} is not in this clone, and this read fetches nothing")
        got = wf_land._c_fetch(path, _pull(number))
        if not _has(path, head):
            why = _one_line((got.stderr or got.stdout).strip()) or "another head served"
            raise _Unread(f"its head {head[:7]} is not in this clone after git fetch origin {_pull(number)} ({why})")
    got = _git(["log", "--topo-order", "--format=%H %P%x09%s", f"{base_ref}..{head}"], cwd=path, check=False)
    if got.returncode != 0:
        raise _Unread(f"git log {base_ref[:7]}..{head[:7]} failed ({_one_line((got.stderr or got.stdout).strip())})")
    rows = {}  # every commit off the base: sha -> (parents, the PR a merge names or None, a roll)
    for line in got.stdout.splitlines():
        ids, _, subject = line.partition("\t")
        shas, m = ids.split(), PR_MERGE.match(subject)
        if shas:
            rows[shas[0]] = (shas[1:], int(m.group(1)) if m and len(shas) >= 3 else None,
                             len(shas) == 2 and subject.startswith(ROLL))
    built = {}

    def tip_of(sha):  # True when its first parents, through merges and rolls, reach the base: a combined tip's
        walk = []
        while sha in rows and sha not in built and (rows[sha][1] is not None or rows[sha][2]):
            walk.append(sha)
            sha = rows[sha][0][0]
        got = built[sha] if sha in built else sha not in rows
        built.update(dict.fromkeys(walk, got))
        return got

    return [(n, sha, parents) for sha, (parents, n, _r) in rows.items() if n is not None and tip_of(sha)]


def _own_head(path, parents: list):
    """The PR's own head a `Merge pull request` commit merged (`parents`: its first, second, ...): the head under the
    one commit the settle made on it (a merge of the first parent into it, or a `chore(release):` renumber), else its
    second parent itself; None when git cannot read it."""
    got = _git(["log", "-1", "--format=%P%x09%s", parents[1]], cwd=path, check=False)
    if got.returncode != 0:
        return None
    ids, _, subject = got.stdout.strip().partition("\t")
    up = ids.split()
    if (len(up) == 2 and up[1] == parents[0]) or (len(up) == 1 and subject.startswith("chore(release): ")):
        return up[0]
    return parents[1]


def _foreign(path, base_ref: str, h, number, own: dict) -> tuple:
    """The head rule (step 2) on `h`, PR `number`'s head: `(merges, bad)`, every merge of a combined tip in it off
    `base_ref` (with the head it took) and those whose PR is not one of `own` ({number: the head it lands with})
    holding that head; _Unread as _merges."""
    merges = [(n, sha, parents, _own_head(path, parents)) for n, sha, parents in _merges(path, base_ref, h, number)]
    return merges, [x for x in merges if not (x[0] in own and x[3] and _is_ancestor(path, x[3], own[x[0]]))]


def _state(path, url: str) -> tuple:
    """`(state, None)` as GitHub reads `url`'s PR (OPEN, MERGED or CLOSED, as wf_pr_sync._pr_gh_state reads them), else
    `(None, gh's reason or answer)`: an unread state is never read as open or shut."""
    out, why = wf_land._gh(["pr", "view", url, "--json", "state"], cwd=path)
    view = wf_land._json_or_none(out) if why is None else None
    if why is None and not (isinstance(view, dict) and _pr_gh_state(view)):
        why = f"gh answered no PR state: {_one_line((out or '').strip())[:120] or 'empty'}"
    return (view["state"], None) if why is None else (None, why)


def _hold_text(path, m: dict, h: str, merges: list, bad: list, base: str, url_of) -> str:
    """The hold's stop: only what the shape shows (step 2), landing the other PRs with it unless GitHub reads one MERGED
    or CLOSED (a state it cannot read is named unread, both ways kept), no head named as the branch's own, and no reset
    command (one could drop merged work)."""
    others = [url_of(n) for n in dict.fromkeys(x[0] for x in bad if x[0] != m["number"])]
    what = (f"`Merge pull request` commits of {', '.join(others)}, not landing with it at the head each merge took"
            if others else f"a `Merge pull request` commit of an earlier head of {m['url']}, not the head it lands at")
    b = m["branch"]
    read = {u: _state(path, u) for u in others}
    unread = "".join(f"{u}'s state on GitHub could not be read ({why}). " for u, (s, why) in read.items() if s is None)
    shut = [f"{u} reads {s}" for u, (s, _w) in read.items() if s in ("MERGED", "CLOSED")]
    ways = unread + (f"{'; '.join(shut)} on GitHub, and only an open PR is queued to land with it. The way forward: "
                     if shut else "Two ways forward: land those PRs with it, in one batch (each one's close, or pr "
                     "land, queues it), or, " if others else "The way forward: ")
    return (f"{b}'s head {h[:7]} holds {what}, in the shape a batch landing builds (each on the one before, the lowest "
            f"on a commit of {base}; the top {merges[0][1][:7]}): landing {m['url']} now would put those commits in "
            f"{base}'s history; nothing was pushed to {base}. {ways}on the operator's word, reset {b} after checking "
            f"which of its commits are its own (git log --oneline --graph origin/{base}..{h[:7]} lists them all; a reset "
            f"drops every commit not under the one it keeps, merged work too); the engine never force-pushes; then rerun")


def _unread_text(m: dict, base: str, why: str) -> str:
    return (f"the engine cannot read whether {m['branch']}'s head holds another PR's merge ({why}), so {m['url']} does "
            f"not land: nothing was pushed to {base}; fix git or the network (git fetch origin {_pull(m['number'])}), "
            f"then rerun")


def _url_of(members: list):
    known = {m["number"]: m["url"] for m in members}
    root = next(iter(known.values()), "").rsplit("/pull/", 1)[0]
    return lambda n: known.get(n) or f"{root}/pull/{n}"


def _cover(path, base: str, main_read: str, members: list, me: int) -> list:
    """Step 2's head rule: a member whose head (as queued or on GitHub) holds a merge of a combined tip off the base
    of a PR that is not a member holding the head that merge took, or whose head cannot be read, is left out, its
    queue entry kept, until none is (the caller's own: a stop)."""
    url_of = _url_of(members)
    while True:
        own, why = {m["number"]: m["head"] for m in members}, None
        for m in members:
            for h in dict.fromkeys((m["view"].get("headRefOid"), m["head"])):
                try:
                    merges, bad = _foreign(path, main_read, h, m["number"], own)
                except _Unread as exc:
                    why = _unread_text(m, base, str(exc))
                else:
                    why = _hold_text(path, m, h, merges, bad, base, url_of) if bad else None
                if why:
                    break
            if why:
                break
        if why is None:
            return members
        if m["number"] == me:
            raise LandStop(why)
        print(f"land: {m['url']} is left out of this batch: {why}")
        members = [x for x in members if x is not m]


def unlanded(path, view: dict, url: str, branch=None, base=None) -> None:
    """The read before any "land by the repo's custom" stop (`pr land`, the close's `land` step): the head rule on
    the PR's head on GitHub, its base and its head (`pull/<n>/head`, when missing) fetched. A hold, or a head or base
    it cannot read, is a LandStop, never a merge by hand."""
    n = view.get("number") if isinstance(view.get("number"), int) else wf_land.url_number(url)
    branch, base = view.get("headRefName") or branch, view.get("baseRefName") or base
    m = {"number": n, "head": view.get("headRefOid"), "view": view, "url": url, "branch": branch}
    if not isinstance(base, str) or not base or not isinstance(branch, str) or not branch or not isinstance(n, int):
        raise LandStop(_unread_text(m, str(base), "GitHub names no head or base branch or number of it"))
    if path is None or not Path(path).is_dir():
        raise LandStop(_unread_text(m, base, f"no checkout of its repo here ({path})"))
    got = wf_land._c_fetch(path, base)
    main = _rev_parse(f"refs/remotes/origin/{base}", cwd=path) if got.returncode == 0 else None
    if not main:
        why = _one_line((got.stderr or got.stdout).strip()) if got.returncode else "none fetched"
        raise LandStop(_unread_text(m, base, f"origin/{base} could not be read: {why}"))
    _cover(path, base, main, [m], n)


def _checked(members: list, base: str, said: str) -> None:
    """Step 4's lone rule: the member's own tip (as queued, its head on GitHub) reads green or none, else a stop."""
    look = wf_ci.Look("land")
    for m in members:
        ci, detail = (m.get("ci"), "") if m.get("ci") in CHECKED else \
            wf_ci.pr_ci({"url": m["url"], "branch": m["branch"], "head": m["head"]}, {}, m["view"], look)
        if ci not in CHECKED:
            raise LandStop(f"{m['url']}'s own tip {m['head'][:7]} reads {ci} ({detail or 'no verdict'}): a batch lands only "
                           f"tips a run checked, so {said}; gh pr checks {m['url']} --watch --fail-fast, then rerun")


@contextlib.contextmanager
def _scratch(path, start: str):
    """A temporary detached worktree of the repo at `start` (no branch is checked out or moved), removed after."""
    engine_mutation()
    tmp = Path(tempfile.mkdtemp(prefix=wf_tmp_checkout.PREFIX))
    wt = tmp / "batch"
    added = _git(["worktree", "add", "--quiet", "--detach", str(wt), start], cwd=path, check=False)
    if added.returncode != 0:
        wf_tmp_checkout._drop(path, wt, tmp)
        raise LandStop(f"git worktree add --detach {wt} failed: {_one_line((added.stderr or added.stdout).strip())}; "
                       f"nothing was pushed; fix git, then rerun")
    try:
        yield wt
    finally:
        wf_tmp_checkout._drop(path, wt, tmp)


def _settle_one(path, tmp: Path, repo, label: str, base: str, m: dict, prev: str, me: int) -> list:
    """Step 3's settle of member `m` onto `prev` in `tmp`: its plans; a stop of another member leaves it out."""
    _git(["checkout", "-q", "--detach", m["head"]], cwd=tmp, check=False)
    where = wf_tmp_checkout.holder(path, m["branch"]) or path
    try:
        if _rev_parse("HEAD", cwd=tmp) != m["head"]:
            raise LandStop(f"the batch's worktree could not check out {m['head'][:7]}: fix git, then rerun")
        info = wf_land._settle(tmp, repo, label, m["branch"], base, list(m.get("declared") or []), prev, where=where)
        plans, hand = info["plans"], [p for p in info["plans"] if p.get("hand")]
        if not plans or hand:
            why = "; ".join(f"{p['folder']}: {p['hand']}" for p in hand) or f"none against origin/{base}"
            raise LandStop(f"{m['branch']} moves no detected release the engine numbers ({why}): land {m['url']} by its "
                           f"repo's custom")
    except LandStop as exc:
        if m["number"] == me:
            drop_file(queue_path(path, m["number"]))
            raise
        drop_file(queue_path(path, m["number"]))
        print(f"land: {m['url']} is left out of this batch: {_one_line(exc.do)[:400]}")
        raise _LeftOut(m["number"]) from None
    return [{k: p[k] for k in PLAN_KEYS} for p in plans]


def _batch_build(path, repo, label: str, base: str, main_read: str, members: list, batch, me: int) -> tuple:
    """Step 3: `(chain, tip, rolled)`, each chain entry a member with its settled head, merge and plans."""
    old = (batch or {}).get("members") or []
    keep = bool(old) and batch.get("main") == main_read and len(old) < len(members) \
        and [(m.get("number"), m.get("head")) for m in old] == [(m["number"], m["head"]) for m in members[:len(old)]] \
        and members[len(old) - 1]["view"].get("headRefOid") == batch.get("tip")
    chain, prev = ([dict(m) for m in old], batch["tip"]) if keep else ([], main_read)
    extra = [] if keep else list(dict.fromkeys(m["view"]["headRefOid"] for m in members
                                              if m["view"].get("headRefOid") != m["head"]))
    todo, more = members[len(chain):], []
    with _scratch(path, todo[0]["head"]) as tmp:
        for i, m in enumerate(todo):
            plans = _settle_one(path, tmp, repo, label, base, m, prev, me)
            settled = _rev_parse("HEAD", cwd=tmp)
            more = [x for x in extra if not (_is_ancestor(path, x, settled) or _is_ancestor(path, x, prev))] \
                if i == len(todo) - 1 else []
            merge = wf_land._merge_commit(path, m["view"], m["url"], m["branch"], prev, settled, more)
            chain.append({"number": m["number"], "url": m["url"], "branch": m["branch"], "head": m["head"],
                          "settled": settled, "merge": merge, "plans": plans})
            prev = merge
    plans = list({p["changelog"]: p for m in chain for p in m["plans"]}.values())
    tip, rolled = wf_land._roll(path, prev, plans, chain[-1]["branch"], base)
    if rolled and more:  # a roll goes only on top of a two-parent merge: the next landing's roll moves them
        print(f"land: no roll this landing (its last merge keeps the batch's earlier combined tips): the next landing's "
              f"roll moves {'; '.join(rolled)}")
        tip, rolled = prev, []
    return chain, tip, rolled


def _carrier_read(path, base: str, carrier: dict, tip: str, chain: list, at: str) -> None:
    """Step 4's read of the carrier's run on the combined tip, pushed at `at`: returns when green or none, else a
    LandStop. GitHub's lag behind the push (its old head, no run listed) is looked at again, a minute in all."""
    view, look = wf_land._view(carrier["url"], path), wf_ci.Look("land")
    while view.get("headRefOid") != tip and look.again(
            wf_ci._epoch(at), f"GitHub does not read {carrier['url']}'s head at the pushed {tip[:7]} yet"):
        view = wf_land._view(carrier["url"], path)
    them = ", ".join(m["url"] for m in chain)
    if view.get("headRefOid") != tip:
        raise LandStop(f"the batch ({them}) waits on {carrier['url']}: GitHub reads its head at "
                       f"{str(view.get('headRefOid'))[:7]}, not the combined tip {tip[:7]} pushed to it; nothing was "
                       f"pushed to {base}; rerun once it does (a head pushed by hand leaves it out and the batch rebuilds)")
    entry = {"url": carrier["url"], "branch": carrier["branch"], "head": tip, "updated_at": at}
    ci, detail = wf_ci.pr_ci(entry, {}, view, look)
    while ci == "green" and look.began is not None:  # GitHub lagged on this call: these may still be the old head's checks
        runs, why = wf_ci._runs(["--commit", tip, *wf_ci.repo_args(carrier["url"])], path)
        if runs:
            if not all(r.get("conclusion") in wf_ci.GREEN for r in runs):
                ci, detail = "pending", wf_ci._running(runs, tip) or "its checks read green but a run on it does not"
            break
        if not look.again(wf_ci._epoch(at), "no run is listed on it yet"):
            ci, detail = "pending", why or "its checks read green with no run listed on it: they may be the old head's"
            break
        ci, detail = wf_ci.pr_ci(entry, {}, view, look)
    if ci in CHECKED:
        return
    if ci == "red":
        raise LandStop(f"the batch's carrier run failed on its combined tip {tip[:7]} ({detail}; gh pr checks "
                       f"{carrier['url']}): nothing was pushed to {base}, untouched; its members: {them}. A real failure "
                       f"is fixed in the PR that broke it (on the operator's word: {WORKFLOW_CMD} phase reopen <its "
                       f"phase>), a flaky run rerun on the operator's word (gh run rerun <id> --failed); then rerun")
    raise LandStop(f"the batch ({them}) waits on its carrier {carrier['url']}'s run on the combined tip {tip[:7]} ({ci}: "
                   f"{detail or 'no verdict'}); nothing was pushed to {base}: gh pr checks {carrier['url']} --watch "
                   f"--fail-fast, then rerun")


def _follow(path, branch: str, tip: str) -> None:
    """The carrier's local branch follows the push when origin's new tip holds it (no commit of its own left behind):
    fast-forwarded in the worktree holding it, else moved by update-ref; otherwise untouched, said."""
    local = _rev_parse(f"refs/heads/{branch}", cwd=path)
    if not local or local == tip:
        return
    if not _is_ancestor(path, local, tip):
        print(f"land: the local {branch} ({local[:7]}) holds commits the combined tip lacks: left as it is")
        return
    where = wf_tmp_checkout.holder(path, branch)
    got = _git(["merge", "--ff-only", "-q", tip], cwd=where, check=False) if where else \
        _git(["update-ref", f"refs/heads/{branch}", tip, local], cwd=path, check=False)
    if got.returncode != 0:
        print(f"land: the local {branch} stays at {local[:7]} ({_one_line((got.stderr or got.stdout).strip())}): take "
              f"origin's (git fetch origin; git merge --ff-only origin/{branch}) before your next push to it")


def _record_batch(path, base: str, main_read: str, chain: list, tip: str, batch) -> None:
    pushed = dict((batch or {}).get("pushed") or {}) if isinstance((batch or {}).get("pushed"), dict) else {}
    carrier = str(chain[-1]["number"])
    pushed[carrier] = list(dict.fromkeys([*pushed_heads(batch, carrier), tip]))
    write_whole(batch_path(path, base), {"base": base, "main": main_read, "tip": tip, "members": chain,
                                         "pushed": pushed, "at": now_iso()})


def _push_base(path, base: str, chain: list, tip: str, carrier_head: str, rolled: list, attempt: int) -> str:
    """Step 5's push: `pushed`, `moved` (refused: the base moved; the records dropped) or `fallback` (gh's merge)."""
    for m in chain:
        _write_record(record_path(path, m["number"]), m["url"], m["number"], base, m["merge"], m["plans"])
    pushed, line = wf_land._push_main(path, tip, base)
    if pushed:
        for m in chain:
            also = f"; its roll {tip[:7]} moved {'; '.join(rolled)}" if rolled and m is chain[-1] else ""
            print(f"land: pushed {m['merge'][:7]} to {base} -- "
                  f"{', '.join(p['folder'] + ' ' + p['new'] for p in m['plans'])} ({m['url']}){also}")
        return "pushed"
    if any(x in line for x in wf_land.MAIN_MOVED):
        for m in chain:
            _drop_record(record_path(path, m["number"]))
        if attempt < wf_land.LAND_TRIES:
            print(f"land: {base} moved since the fetch ({line}): {'merge and roll dropped, ' if rolled else ''}"
                  f"re-fetching and re-numbering (try {attempt + 1} of {wf_land.LAND_TRIES}): the batch is rebuilt on "
                  f"its new tip")
        return "moved"
    last = chain[-1]
    print(f"land: the push to {base} was refused ({line}): falling back to gh pr merge {last['url']} --merge "
          f"--match-head-commit {carrier_head} (the one GitHub write)")
    _write_record(record_path(path, last["number"]), last["url"], last["number"], base, None, last["plans"])
    _out, why = _gh(["pr", "merge", last["url"], "--merge", "--match-head-commit", carrier_head], cwd=path)
    if why is not None:
        raise LandStop(f"the push to {base} was refused ({line}) and gh pr merge failed ({why}): land {last['url']} by "
                       f"its repo's custom (its branch {last['branch']} is pushed at {carrier_head[:7]}), then rerun")
    return "fallback"


def _batch_run(path, repo, label: str, url: str, number: int, base: str, on_push, phase) -> dict:
    view = wf_land._view(url, path)
    if view.get("state") == "MERGED":
        return _landed(path, url, number, base, view)
    at = record_path(path, number)
    if at is not None and at.exists():  # read under the lock: the PR reads open, so that landing never reached its base
        print(f"land: the pending record {at} of an earlier landing of {url} (the PR still open) is replaced at this "
              f"landing's push")
    moved = None  # (branch, tip): the combined tip this call pushed to a carrier; every later stop names it
    try:
        for attempt in range(1, wf_land.LAND_TRIES + 1):
            said = wf_land._pushed(base, moved[0] if moved else "", moved[1] if moved else None)
            main_read = wf_land._base_read(path, base, said)
            batch = read_json_file(batch_path(path, base))
            if batch and batch.get("base") != base:
                batch = None
            members = _cover(path, base, main_read, _members(path, base, number, batch, phase), number)
            old = (batch or {}).get("members") or []
            if (batch and batch.get("main") == main_read and [(m.get("number"), m.get("head")) for m in old]
                    == [(m["number"], m["head"]) for m in members]):
                chain, tip, rolled, lone = old, batch["tip"], [], False  # the waiting batch: its carrier's run decides
                print(f"land: the batch onto {base} {main_read[:7]} ({', '.join(m['url'] for m in chain)}) waits on its "
                      f"carrier's run on {tip[:7]}")
            else:
                wf_land._base_confirmed(path, base, main_read, url, said)
                while True:
                    try:
                        chain, tip, rolled = _batch_build(path, repo, label, base, main_read, members, batch, number)
                        break
                    except _LeftOut as out:
                        members = _cover(path, base, main_read, [m for m in members if m["number"] != out.number], number)
                if attempt == 1:
                    wf_land._engine_line(path, base, main_read)
                first = [m for m in members if m["number"] == chain[0]["number"]]
                lone = len(chain) == 1 and first[0]["view"].get("headRefOid") == chain[0]["head"] \
                    and chain[0]["settled"] == chain[0]["head"] and tip == chain[0]["merge"]
                if lone:  # its tree is its own tip's, its head on GitHub: its own run is the check
                    _checked(first, base, said)
                else:
                    carrier = chain[-1]  # the tip's own merges name its PRs: step 2's head rule reads them from origin
                    pushed, line = wf_land._push(path, tip, f"refs/heads/{carrier['branch']}")
                    if not pushed:
                        raise LandStop(f"the push of the combined tip to {carrier['branch']} was refused ({line}): someone "
                                       f"pushed to the PR branch; nothing was pushed to {base}; rerun (that PR leaves "
                                       f"the batch until its close queues it again)")
                    moved = (carrier["branch"], tip)
                    _follow(path, carrier["branch"], tip)
                    _record_batch(path, base, main_read, chain, tip, batch)
                    print(f"land: pushed the combined tip {tip[:7]} of {len(chain)} PR(s) to {carrier['branch']} "
                          f"(the carrier: its run checks that tree before {base} moves)")
                    if carrier["number"] == number and on_push is not None:
                        on_push(tip)
            batch = read_json_file(batch_path(path, base))
            if not lone:
                _carrier_read(path, base, chain[-1], tip, chain, str((batch or {}).get("at") or ""))
            carrier_head = chain[-1]["head"] if lone else tip
            outcome = _push_base(path, base, chain, tip, carrier_head, rolled, attempt)
            if outcome != "moved":
                break
        else:
            raise LandStop(f"{base} moved on every one of {wf_land.LAND_TRIES} tries: another landing keeps winning; rerun")
        moved = None  # the tries are over: a stop of the verify names the merge, which holds the branch
        views, fallback = {}, outcome == "fallback"
        for m in chain:
            gh_merge = fallback and m is chain[-1]
            views[m["number"]], merge = wf_land._verify(path, base, None if gh_merge else m["merge"], m["plans"], m["url"],
                                                        tip if m is chain[-1] and not lone else m["settled"])
            m["merge"] = merge
            _drop_record(record_path(path, m["number"]))
        for m in chain:
            drop_file(queue_path(path, m["number"]))
        drop_file(batch_path(path, base))
        write_whole(batch_path(path, base, "landed"), {"base": base, "tip": tip, "at": now_iso(), "members": [
            {"number": m["number"], "url": m["url"], "merge": m["merge"],
             "version": ", ".join(p["new"] for p in m["plans"])} for m in chain]})
        plans = list({p["changelog"]: p for m in chain for p in m["plans"]}.values())
        wf_land._size_lines(path, base, chain[-1]["merge"] if fallback else tip, plans, fallback)
    except LandStop as exc:
        if moved is None or moved[1][:7] in exc.do:
            raise
        raise LandStop(f"{exc.do}; {wf_land._holds(base, moved[0], moved[1])}", exc.repush) from None
    mine = next(m for m in chain if m["number"] == number)
    return {"version": ", ".join(p["new"] for p in mine["plans"]), "merge": mine["merge"], "view": views[number],
            "base": base}
