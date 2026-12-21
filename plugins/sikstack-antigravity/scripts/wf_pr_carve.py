"""`pr carve` (P144): turn a repo's one working branch into one branch per component it touched, with no checkout.

The phase works on one branch per repo. Before the branches open, `pr carve` rebuilds every component branch from
scratch from it, by path, through git plumbing alone (a temporary index, then `git commit-tree` with each commit's own
author, committer, dates and message), so the working checkout's branch, HEAD and status never move and `phase scope`
keeps reading it. The same working head gives the same tips.

- The working branch must hold its base's tip (else `pr base-in` on it first). Its first-parent commits from its fork
  point with the base are taken in order, each one's paths read against its first parent. A merge of the base adds only
  the paths where it differs from the base and that no earlier commit took (an edit made in the merge); any other merge
  is a commit like the rest.
- Routing by path: a component's path to that component (the repo's confirmed record, wf_components; under `root:
  component` root files are the root component's); a shared path (in no component, or in the record's `shared` list
  inside one: component_of returns None for both) to the component the commit's `type(scope)` names,
  else the lowest of the commit's own components, else the lowest component touched (stack depth, then record order).
  A commit crossing components splits by path, its message copied onto each part (a `crossing=` advice line names
  it and, after ` -- `, each component's files, shared ones as routed; a shared-only commit sent to the lowest
  component gets a `shared_lowest=` line). Under a strict record (wf_components) a crossing commit stops the carve
  after the route lines, naming every one, writing nothing, unless `--split`; a base merge's own edits never stop it.
- Each component a commit touched gets one commit on its branch: the previous tree with those paths set to their state
  at that commit (absent: removed), or, at that branch's last commit touching a path, its state at the working head,
  unless a branch stacked on it touches the path later (whose own commits bring it there) and no merge of the base
  changes it after (a lower branch never undoes the base). So each stack's top equals
  the working head on every path routed into the stack, and a shared file two independent branches touched holds the
  head's state on both; a commit that changes nothing on a branch is skipped there.
  A lower or independent branch starts at the base's tip, an upper one (`--stack <upper>=<lower>`) at its lower's
  final tip. Tree equality over all paths is still checked: the tops (each stack's top, the independent branches),
  merged against the base's tip, equal the working tree.
- It records its own `pr` entries (base: the default branch or the lower branch; `carved_from`: the component, the
  working head it carved and the tip it wrote), never through `pr branch`, and drops the working branch's own entry
  while it has no PR, with its preview (its `previews` entry and local file): the working branch is never a PR branch.
- Refused, writing nothing: a carved branch holding a commit the carve did not write (fixes go on the working branch
  before the branches open), and any carve once a carved branch of the repo has a recorded PR (they are ordinary PR
  branches then). It reads no remote state: the workflow's order keeps it before the open step's push (pr skill,
  reference/stack.md); a carve run after a push anyway rebuilds local branches only, and a plain push of one rebuilt
  off its pushed tip is refused non-fast-forward.
Needs git 2.40 or later (the check's merge-tree --write-tree --merge-base)."""
from __future__ import annotations

import contextlib
import os
import re
import shlex
import subprocess
import tempfile

from wf_store import WORKFLOW_CMD
from wf_model import now_iso, read_json
from wf_stamp import engine_mutation, write_json
from wf_ids import append_event
from wf_gitio import _git, _rev_parse
from wf_section import rebuild_index_and_state
from wf_phases import require_phase
from wf_repo_base import _repo_current_branch, _repo_default_branch
from wf_pr import (branch_slug_clash, _ensure_pr, phase_pr, phase_previews, pr_block_problems, _pr_default_base, _pr_diff_ref,
                   _pr_label, _pr_registry_names, _pr_target, topic_file)
from wf_pr_preview import preview_files
import wf_components

GIT_MIN = (2, 40)
ZERO = "0" * 40
NOTHING = "(nothing was written)"


def _stop(why: str):
    raise SystemExit(f"carve=stop {why} {NOTHING}")


def _refuse(why: str):
    raise SystemExit(f"pr carve: refused -- {why} -- nothing was written")


def git_version_gate() -> None:
    """Refuse a git older than GIT_MIN, naming its version."""
    out = _git(["--version"], check=False).stdout
    m = re.search(r"(\d+)\.(\d+)", out or "")
    if not m or (int(m.group(1)), int(m.group(2))) < GIT_MIN:
        _refuse(f"{(out or 'git').strip()} has no merge-tree --write-tree --merge-base; the carve needs git "
                f"{GIT_MIN[0]}.{GIT_MIN[1]} or later (it moves no checkout)")


def _run(path, args: list):
    return _git(args, cwd=path, check=False)


def _out(path, args: list, strip: bool = True) -> str:
    """A read's stdout (else refused); `strip=False` for NUL-separated (`-z`) output, whose paths keep every byte."""
    p = _run(path, args)
    if p.returncode != 0:
        _refuse(f"git {' '.join(args)} failed: {(p.stderr or p.stdout).strip()}")
    return p.stdout.strip() if strip else p.stdout


def _nul(path, args: list) -> list:
    """The records of a `-z` read, split on NUL alone (a path or subject keeps its spaces and line separators)."""
    out = _out(path, args, strip=False).split("\0")
    return out[:-1] if out and out[-1] == "" else out


def _ancestor(path, a: str, b: str) -> bool:
    return _run(path, ["merge-base", "--is-ancestor", a, b]).returncode == 0


def _plumb(path, args: list, env: dict, data: str = None):
    """A plumbing call with its own environment (a temporary index, a commit's identity), its stdout; else refused."""
    try:
        p = subprocess.run(["git", *args], cwd=str(path), capture_output=True, text=True, env=env, input=data)
    except FileNotFoundError:
        _refuse("git is not available")
    if p.returncode != 0:
        _refuse(f"git {args[0]} failed: {(p.stderr or p.stdout).strip()}")
    return p.stdout.strip()


def _commit_tree(path, tree: str, parents: list, message: str, who=None) -> str:
    """A commit object (no ref moves); `who`: (author name, email, date, committer name, email, date)."""
    env = dict(os.environ)
    if who:
        env.update(zip(("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_AUTHOR_DATE", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL",
                        "GIT_COMMITTER_DATE"), who))
    return _plumb(path, ["commit-tree", tree, *[x for q in parents for x in ("-p", q)]], env, data=message)


def _states(path, rev: str, files) -> dict:
    """`{file: "<mode> <sha>" or None (absent)}` for `files` at `rev`: one whole-tree `ls-tree -r -z` read as a stream
    and filtered while it is parsed, so no path is an argument (tens of thousands fit) and only the asked paths are
    kept (memory follows the paths asked, never the tree's size)."""
    out = {f: None for f in files}
    if not out:
        return out
    args = ["ls-tree", "-r", "-z", "--full-tree", rev]
    try:
        proc = subprocess.Popen(["git", *args], cwd=str(path), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    except FileNotFoundError:
        _refuse("git is not available")
    rest = ""
    with proc:
        for chunk in iter(lambda: proc.stdout.read(1 << 16), ""):
            *recs, rest = (rest + chunk).split("\0")
            for rec in recs:
                meta, _tab, f = rec.partition("\t")
                if f in out:
                    mode, _kind, sha = meta.split()
                    out[f] = f"{mode} {sha}"
        err = proc.stderr.read()
    if proc.returncode != 0:
        _refuse(f"git {' '.join(args)} failed: {err.strip()}")
    return out


def _files(path, a: str, b: str) -> list:
    return [f for f in _nul(path, ["diff-tree", "-r", "--no-commit-id", "--name-only", "-z", "--no-renames", a, b]) if f]


def _merge_tree(path, onto: str, theirs: str, base: str) -> tuple:
    """`(tree, [])` on a clean merge, `(None, [conflicted files])` on a conflict (merge-tree exit 1)."""
    args = ["merge-tree", "--write-tree", "-z", "--name-only", "--merge-base", base, onto, theirs]
    p = _run(path, args)
    recs = p.stdout.split("\0")
    if p.returncode == 0:
        return recs[0].strip(), []
    if p.returncode == 1:
        return None, [f for f in recs[1:recs.index("")] if f] if "" in recs[1:] else ["(unnamed)"]
    _refuse(f"git {' '.join(args)} failed: {(p.stderr or p.stdout).strip()}")


def _checked_out(path) -> set:
    out = _run(path, ["worktree", "list", "--porcelain"]).stdout
    return {ln[len("branch refs/heads/"):] for ln in out.splitlines() if ln.startswith("branch refs/heads/")}


def _pairs(raw: list, flag: str) -> dict:
    out = {}
    for item in raw or []:
        left, sep, right = item.partition("=")
        if not sep or not left.strip() or not right.strip():
            _refuse(f"{flag} {item!r}: write {'UPPER=LOWER' if flag == '--stack' else 'COMPONENT=BRANCH'}")
        if left.strip() in out:
            _refuse(f"{flag} names {left.strip()} twice")
        out[left.strip()] = right.strip()
    return out


def _depth(stack: dict, comp: str) -> int:
    seen, d = set(), 0
    while comp in stack:
        if comp in seen:
            _refuse(f"--stack forms a cycle through {comp}")
        seen.add(comp)
        comp, d = stack[comp], d + 1
    return d


def _lowers(stack: dict, comp: str) -> set:
    out = set()
    while comp in stack:
        comp = stack[comp]
        out.add(comp)
    return out


def _commits(path, head: str, base_full: str) -> list:
    """The working branch's first-parent commits from its fork point with the base, oldest first."""
    fmt = "%H%x00%P%x00%an%x00%ae%x00%ad%x00%cn%x00%ce%x00%cd%x00%s"  # nine fields, each record NUL-ended (-z)
    rows, recs = [], _nul(path, ["log", "-z", "--first-parent", "--reverse", "--date=raw", f"--format={fmt}", head, f"^{base_full}"])
    for i in range(0, len(recs) - len(recs) % 9, 9):
        f = recs[i:i + 9]
        raw = _run(path, ["cat-file", "commit", f[0]]).stdout
        rows.append({"sha": f[0], "parents": f[1].split(), "who": tuple(f[2:8]), "subject": f[8],
                     "message": raw.split("\n\n", 1)[1] if "\n\n" in raw else f[8] + "\n"})
    return rows


def _build(path, start: str, steps: list, head_states: dict) -> tuple:
    """`(tip, commits written)`: `start` plus one commit per step `(commit, {file: True to take the working head's
    state, else the commit's})` that changes its tree, through one temporary index."""
    with tempfile.TemporaryDirectory(prefix="sikstack-carve-") as tmp:  # objects only: no ref, no working index moves
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(tmp, "index"))
        _plumb(path, ["read-tree", start], env)
        tip, tree, n = start, _out(path, ["rev-parse", f"{start}^{{tree}}"]), 0
        for c, files in steps:
            now = _states(path, c["sha"], [f for f, last in files.items() if not last])
            now.update({f: head_states[f] for f, last in files.items() if last})
            info = "".join(f"{st or '0 ' + ZERO}\t{f}\0" for f, st in now.items())  # `0 <zeros>`: removed
            _plumb(path, ["update-index", "-z", "--index-info"], env, data=info)
            new = _plumb(path, ["write-tree"], env)
            if new == tree:
                continue
            tip, tree, n = _commit_tree(path, new, [tip], c["message"], who=c["who"]), new, n + 1
        return tip, n


def cmd_pr_carve(args) -> int:
    git_version_gate()
    pdir = require_phase(args.phase)
    data = read_json(pdir / "phase.json")
    target = _pr_target(data, args.repo, "pr carve")
    path, repo = target["path"], target["repo"]
    flag = f" --repo {repo}" if repo else ""
    record = wf_components.component_record(repo)
    if record is None:
        _refuse(f"{target['label']} has no confirmed components record: {WORKFLOW_CMD} pr components{flag} proposes one, "
                f"and --record writes it on the operator's word")
    if "pr" in data and phase_pr(data) is None:
        _ensure_pr(data)  # raises: a malformed block is never overwritten
    work = _repo_current_branch(path)
    work_head = _rev_parse("HEAD", cwd=path)
    if not work or not work_head:
        _refuse(f"{path} has no branch checked out (detached HEAD): check out the phase's working branch")
    base = _pr_default_base(path, target["default"])
    if base is None:
        _refuse(f"cannot find the default branch in {path} (no origin/HEAD, no main or master)")
    base_full, base_shown = _pr_diff_ref(path, base)
    base_tip = _rev_parse(base_full, cwd=path)
    if work in (base, _repo_default_branch(path, target["default"])):
        _refuse(f"{path} is on the default branch {work}: check out the phase's working branch")
    order_names = [c["name"] for c in record["components"]] + ([wf_components.ROOT_NAME] if record["root"] == "component" else [])
    block = phase_pr(data) or {"branches": []}
    mine = [e for e in block["branches"] if e.get("repo") == repo]
    carved = {e["carved_from"]["component"]: e for e in mine if isinstance(e.get("carved_from"), dict)}
    by_branch = {e["branch"]: c for c, e in carved.items()}
    opened = next((e for e in carved.values() if e.get("url")), None)
    if opened is not None:
        _refuse(f"{_pr_label(opened)} has a PR ({opened['url']}): the carve runs before the branches open, so {target['label']} "
                f"is carved no more -- its carved branches are ordinary PR branches now: open the ones still unopened "
                f"on the operator's word after their preview, and fixes, pr base-in and phase reopen go on them (pr skill: reference/stack.md)")
    if work in by_branch:
        _refuse(f"{work} is a carved branch; the carve reads the working branch: check that out")
    work_entry = next((e for e in mine if e.get("branch") == work), None)
    if work_entry is not None and work_entry.get("url"):
        _refuse(f"{_pr_label(work_entry)} has an open PR ({work_entry['url']}); a branch with a PR is not carved")
    names = _pairs(args.name, "--name")
    stack = _pairs(args.stack, "--stack")
    for k, v in list(stack.items()) + [(k, None) for k in names]:
        for c in (k, v):
            if c is not None and c not in order_names:
                _refuse(f"{c} is not one of {target['label']}'s components ({', '.join(order_names)})")
        if k == v:
            _refuse(f"--stack {k}={v}: a component cannot stack on itself")
    # The recorded stack (a re-carve): an entry whose base is another carved branch
    recorded = {c: by_branch[e["base"]] for c, e in carved.items() if e.get("base") in by_branch}
    for c in carved:
        if c in names and names[c] != carved[c]["branch"]:
            _refuse(f"--name {c}={names[c]}: {c} is already carved as {carved[c]['branch']}")
        if c in stack and recorded.get(c) != stack[c]:
            _refuse(f"{c}'s stack is recorded ({c} on {recorded.get(c) or base}); a re-carve keeps it")
    stack = {**stack, **recorded}
    for c in stack:
        _depth(stack, c)
    # A carved branch is rebuilt only from the tip the carve last wrote: a commit made on it (and not on the working
    # branch) stops it; a branch moved back or deleted is just rebuilt
    busy, was = _checked_out(path), {}
    for c, e in carved.items():
        b, wrote = e["branch"], e["carved_from"]["tip"]
        if b in busy:
            _refuse(f"the carved branch {b} is checked out in a worktree; the carve writes it with no checkout: switch that "
                    f"checkout off it")
        tip = was[c] = _rev_parse(f"refs/heads/{b}", cwd=path)
        foreign = _nul(path, ["log", "-z", "--first-parent", "--format=%h %s", f"{wrote}..{tip}", f"^{work_head}"]) if tip else []
        if foreign:
            q = shlex.quote(str(path))
            plain = _out(path, ["rev-list", "--first-parent", "--reverse", "--no-merges", "--abbrev-commit", f"{wrote}..{tip}",
                                f"^{work_head}"]).split()
            take = ([f"git -C {q} cherry-pick {' '.join(plain)}"] if plain else []) + (
                [f"a merge: {WORKFLOW_CMD} pr base-in {args.phase}{flag} --branch {work}"] if len(plain) < len(foreign) else [])
            _stop(f"branch={b} holds {foreign[-1]}, a commit the carve did not write (its tip is {tip[:7]}, the carve wrote "
                  f"{wrote[:7]}): fixes go on the working branch {work} before the branches open -- take it there ({'; '.join(take)}), "
                  f"put {b} back (git -C {q} branch -f {b} {wrote[:7]}), then pr carve again")
    if not _ancestor(path, base_full, work_head):
        _refuse(f"{work} does not hold {base_shown}'s tip {base_tip[:7]}, and the carve rebuilds from a working branch that "
                f"holds its base: take it in first ({WORKFLOW_CMD} pr base-in {args.phase}{flag} --branch {work}), then pr carve again")
    # Pass 1: route each commit's paths
    taken, routed, shown = set(), [], []  # routed: [(commit, {component: [files]}, shared files, scope-named component)]
    based = {}  # file -> the number of commits routed before the last merge of the base that changed it
    merges = set()  # the routed indexes of base merges (their own edits): advice, never the strict stop
    for c in _commits(path, work_head, base_full):
        files = _files(path, c["parents"][0], c["sha"])
        shown.append(f"route={c['sha'][:7]} {c['subject']} -> ")
        if len(c["parents"]) > 1 and all(_ancestor(path, p, base_full) for p in c["parents"][1:]):
            merges.add(len(routed))
            based.update({f: len(routed) for f in files})
            beyond = set.intersection(*(set(_files(path, p, c["sha"])) for p in c["parents"][1:]))
            files = sorted(beyond - taken)
            if not files:
                shown[-1] += f"skipped (a merge of {base_shown}: every branch starts at its tip)"
                continue
        if not files:
            shown[-1] += "skipped (it changes no file)"
            continue
        by, shared = {}, []
        for f in files:
            comp = wf_components.component_of(record, f)
            (by.setdefault(comp, []) if comp else shared).append(f)
        taken.update(files)
        named = next((s for s in (wf_components.title_scopes(c["subject"]) or []) if s in order_names), None)
        routed.append((c, by, shared, named))
        shown[-1] = len(routed) - 1
    if not routed and not carved:
        _refuse(f"{work} holds no commit over {base_shown}")
    touched = {k for _c, by, shared, named in routed for k in list(by) + ([named] if shared and named else [])} | set(carved)
    rank = lambda c: (_depth(stack, c), order_names.index(c))  # noqa: E731
    lowest = min(touched, key=rank) if touched else order_names[0]
    last = {}  # (component, file) -> the index of the routed commit that last gives that component the file
    advice, crossing = [], []  # P150: the crossing= / shared_lowest= lines; the crossing commits the strict stop names
    for i, (c, by, shared, named) in enumerate(routed):
        why = "component"
        if shared:
            to = named or (min(by, key=rank) if by else lowest)
            why = "shared, scope" if named and named not in by else "shared, lowest" if not by else why
            by.setdefault(to, []).extend(shared)
        touched.update(by)
        for k, fs in by.items():
            last.update({(k, f): i for f in fs})
        at = shown.index(i)
        shown[at] = (f"route={c['sha'][:7]} {c['subject']} -> " + (f"{', '.join(sorted(by, key=rank))} (split by path)" if len(by) > 1
                                                                    else f"{next(iter(by))} ({why})"))
        merge = f" (a merge of {base_shown}: its own edits, never a stop)" if i in merges else ""
        if len(by) > 1:
            parts = ", ".join(sorted(by, key=rank))
            each = " | ".join(f"{k}: {' '.join(shlex.quote(f) for f in sorted(by[k]))}" for k in sorted(by, key=rank))
            advice.append(f"crossing={c['sha'][:7]} {c['subject']} -> {parts}: one commit touching {len(by)} components, so its "
                          f"message is copied onto each part{merge} -- {each}")
            if not merge:
                crossing.append(f"{c['sha'][:7]} {c['subject']} ({parts})")
        elif why == "shared, lowest":
            advice.append(f"shared_lowest={c['sha'][:7]} {c['subject']} -> {next(iter(by))}: it touches only shared files and its "
                          f"scope names no component, so it went to the lowest one{merge}")
    for line in shown + advice:
        print(line)
    if crossing and wf_components.is_strict(record) and not args.split:
        _stop(f"{target['label']}'s component record is strict (one component per PR), and {len(crossing)} commit(s) touch more "
              f"than one: {'; '.join(crossing)} -- rewrite each into one commit per component on the unpushed working branch "
              f"{work} (pr skill: reference/stack.md, \"Rewrite a crossing commit\"), then pr carve again; or, on the "
              f"operator's word, {WORKFLOW_CMD} pr carve {args.phase}{flag} --split splits them by path, the message on each part")
    for up, low in stack.items():
        if up in touched and low not in touched:
            _refuse(f"--stack {up}={low}: {low} has no commits to carve, so {up} has nothing to stack on")
    order = sorted(touched, key=rank)
    # Branch names
    default_name = _repo_default_branch(path, target["default"])
    kept = [e["branch"] for e in mine if e.get("branch") != work and isinstance(e.get("branch"), str)]
    branch = {}
    for c in order:
        if c in carved:
            branch[c] = carved[c]["branch"]
            continue
        b = names.get(c) or f"{work}-{c}"
        if _run(path, ["check-ref-format", "--branch", b]).returncode != 0:
            _refuse(f"the branch name {b!r} (for {c}) is not a valid branch name; name one with --name {c}=<branch>")
        if b in (work, base, default_name) or b in branch.values():
            _refuse(f"the branch name {b} (for {c}) is the working, base or another carved branch; name one with --name {c}=<branch>")
        if _rev_parse(f"refs/heads/{b}", cwd=path) or any(e.get("branch") == b for e in mine):
            _refuse(f"branch {b} (for {c}) already exists and the carve did not write it; name another with --name {c}=<branch>")
        clash = branch_slug_clash(b, (*branch.values(), *kept))
        if clash is not None:
            body = topic_file(pdir, "pr-body", repo, b).relative_to(pdir).as_posix()
            clash_body = topic_file(pdir, "pr-body", repo, clash).relative_to(pdir).as_posix()
            on = f"body file {body}" if body == clash_body else f"body file {body} / {clash_body} (case-insensitive)"
            _refuse(f"branch {b} (for {c}) collides with branch {clash} on {on}; name another with --name {c}=<branch>")
        branch[c] = b
    # Pass 2: rebuild, lower branches first (objects only; no ref moves until every check passed)
    head_states = _states(path, work_head, {f for _k, f in last})
    tips, counts = {}, {}
    for c in order:
        above = [u for u in order if u != c and c in _lowers(stack, u)]  # their later commits bring a path to the head
        steps = [(cm, {f: last[(c, f)] == i and (based.get(f, -1) > i or not any(last.get((u, f), -1) > i for u in above))
                       for f in by[c]}) for i, (cm, by, _s, _n) in enumerate(routed) if by.get(c)]
        tips[c], counts[c] = _build(path, tips[stack[c]] if c in stack else base_tip, steps, head_states)
    order = [c for c in order if counts[c] or c in carved or c in stack.values()]  # a branch nothing changes is not cut
    if not order:
        _refuse(f"{work} changes nothing over {base_shown} in any component")
    # Tree equality over all paths: the tops merged against the base's tip equal the working tree
    lowers = set(stack[c] for c in order if c in stack)
    tops = [tips[c] for c in order if c not in lowers]
    combined = tops[0]
    for t in tops[1:]:
        tree, bad = _merge_tree(path, combined, t, base_tip)
        if tree is None:
            _stop(f"the carved branches do not merge back into one tree: conflicts {', '.join(bad)} -- this is the carve's own "
                  f"guard (send it with /sikstack:feedback)")
        who = tuple(_out(path, ["log", "-1", "--date=raw", "--format=%an%x00%ae%x00%ad%x00%cn%x00%ce%x00%cd", work_head]).split("\0"))
        combined = _commit_tree(path, tree, [combined, t], "carve check\n", who=who)  # an object no ref names
    trees = [_out(path, ["rev-parse", f"{x}^{{tree}}"]) for x in (work_head, combined)]
    if trees[0] != trees[1]:
        differ = _files(path, work_head, combined)
        _stop(f"tree_equal=no work={trees[0][:7]} carved={trees[1][:7]} -- the carved branches do not add up to {work} on "
              f"{', '.join(differ[:5])}{' ...' if len(differ) > 5 else ''}: this is the carve's own guard (send it with /sikstack:feedback)")
    same = all(c in carved and tips[c] == was[c] == carved[c]["carved_from"]["tip"] for c in order) and len(order) == len(carved)
    if same and {e["carved_from"]["work"] for e in carved.values()} == {work_head} and work_entry is None:
        print(f"carve=up-to-date {target['label']}:{work} at {work_head[:7]}: every carved branch is already at its rebuilt tip")
        return 0
    # The entries, checked before any ref moves
    new = read_json(pdir / "phase.json")
    blk = _ensure_pr(new)
    dropped = [e for e in blk["branches"] if e.get("repo") == repo and e.get("branch") == work]
    blk["branches"] = [e for e in blk["branches"] if not (e.get("repo") == repo and e.get("branch") == work)]
    gone = [x for x in phase_previews(new) if x.get("repo") == repo and x.get("branch") == work]
    if gone:  # a preview of the working branch goes with its entry (every previews entry names a recorded branch)
        new["previews"] = [x for x in new["previews"] if not any(x is g for g in gone)]
    for c in order:
        e = next((x for x in blk["branches"] if x.get("repo") == repo and x.get("branch") == branch[c]), None)
        if e is None:
            e = {"repo": repo, "branch": branch[c], "base": branch[stack[c]] if c in stack else base, "url": None,
                 "recorded_at": now_iso(), "opened_at": None}
            blk["branches"].append(e)
        e["carved_from"] = {"component": c, "work": work_head, "tip": tips[c]}
    problems = pr_block_problems(blk, _pr_registry_names())
    if problems:
        _refuse(f"the pr block would be malformed: {'; '.join(problems)}")
    engine_mutation()
    moved = []  # each ref moves only from the value it was read at (a create only where none exists); a failure puts back the rest
    for c in order:
        old = was.get(c) or ZERO
        if old == tips[c]:
            continue
        p = _git(["update-ref", f"refs/heads/{branch[c]}", tips[c], old], cwd=path, check=False)
        if p.returncode != 0:
            for ref, before, now in reversed(moved):
                _git(["update-ref", ref, before, now] if before != ZERO else ["update-ref", "-d", ref, now], cwd=path, check=False)
            _refuse(f"git update-ref of {branch[c]} failed, and the branches moved before it were put back: "
                    f"{(p.stderr or p.stdout).strip()}")
        moved.append((f"refs/heads/{branch[c]}", old, tips[c]))
    write_json(pdir / "phase.json", new)
    for stale in (p for x in gone for p in preview_files(pdir, x)):
        with contextlib.suppress(OSError):
            stale.unlink()
    append_event("pr_carved", phase=args.phase, repo=repo, work=work_head,
                 branches=[{"component": c, "branch": branch[c], "tip": tips[c]} for c in order])
    rebuild_index_and_state()
    for c in order:
        state = (" unchanged" if was.get(c) == tips[c] else " rebuilt") if c in carved else ""
        print(f"carved={branch[c]} base={branch[stack[c]] if c in stack else base} commits={counts[c]}{state}")
    print(f"tree_equal=yes work={trees[0][:7]} carved={trees[1][:7]}")
    for e in dropped:
        print(f"dropped={_pr_label(e)}: the working branch is never a PR branch (its entry had no PR"
              f"{'; its preview went with it' if gone else ''})")
    for c in order:
        print(f"pr_branch={target['label']}:{branch[c]} base={branch[stack[c]] if c in stack else base}")
    for c in order:
        if c in stack:
            print(f"series={target['label']}:{branch[c]} merges after {branch[stack[c]]}: its body opens with the series line "
                  f"(pr skill: body.md)")
    print(f"pr carve: {len(order)} branch(es) rebuilt from {work} by git plumbing with no checkout; {path} stays on {work} at "
          f"{work_head[:7]}; nothing pushed")
    return 0
