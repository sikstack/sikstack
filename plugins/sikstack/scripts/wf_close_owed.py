"""What a close still owes before it may read done, and the order a series lands in: the reads behind wf_close's stops.

- `waived_branches`: a waived PR leaves its recorded branches with no landing step, so each is read against its base
  here, both fetched first. Merged is an ancestor of the base, or a merge that changes nothing, now or at an earlier
  commit of the base: a squash or a rebase, whatever the base did to its lines since (`git merge-tree --write-tree`, git
  2.38; an older git has the ancestor test alone). The operator's word that a branch stays unmerged is one fixed form,
  never read out of prose: the waive's note opens with `unmerged: <branch>[, <branch>]`, then a period, a line's end or
  the note's (`<repo>:<branch>` where two repos have one name unmerged).
- `gate_text`: a review in a phase worktree edits no doc and leaves the text in its result.md under `## Gate sections
  (written at merge)`. The section with text in it is the whole test: moving the text into the docs takes it out there.
- `series`: the order PR bodies state in their opening line (`> Part k/n of <feature>`, the pr skill's body.md)."""
from __future__ import annotations

import re
from pathlib import Path

from wf_store import NESTED, ROOT, shown, WORKFLOW_CMD
from wf_model import _one_line, nested_repos, read_json
from wf_ids import phase_execution
from wf_gitio import _git, _git_available, _rev_parse
from wf_cold import linked as cold_linked, logged_events
from wf_repo_base import _is_ancestor, _repo_default_branch
from wf_select import git_current_branch
from wf_pr import phase_pr, _pr_diff_ref, _pr_entry_path, _pr_label, _pr_read_base, _pr_ref_exists, _pr_remotes
from wf_pr_sync import _gh, _json_or_none


# --- a waived PR's branches ---------------------------------------------------------------------------------------


def _recorded_branches(P: str, data: dict) -> dict:
    """`{(repo, branch): (bases, base sha)}`: every product branch the phase recorded, as a PR branch or in its worktree
    set (torn down already: the set its last event kept). In a root install the phase's own branch is left out: the
    close's merge step lands it."""
    out, execution = {}, phase_execution(data) or next(
        (ev["execution"] for ev in reversed(logged_events()) if ev.get("phase") == P and isinstance(ev.get("execution"), dict)), {})

    def add(repo, branch, base, sha=None):
        if isinstance(branch, str) and branch:
            bases, had = out.get((repo, branch), ([], None))
            out[(repo, branch)] = (bases + ([base] if isinstance(base, str) and base and base not in bases else []), had or sha)

    for e in (phase_pr(data) or {}).get("branches") or []:
        add(e.get("repo"), e.get("branch"), e.get("base"))
    add(None, execution.get("host_branch"), execution.get("host_base"), execution.get("host_base_sha"))
    repos = execution.get("repos")
    for name, r in (repos.items() if isinstance(repos, dict) else ()):
        if isinstance(r, dict):
            add(name, r.get("branch"), r.get("base"), r.get("base_sha"))
    if NESTED is None and not cold_linked():
        out.pop((None, execution.get("branch")), None)
    return out


_WALK = 200  # the base's newest commits read for an earlier landing


def _merged(path, base: str, tip: str) -> bool:
    if _is_ancestor(path, tip, base):
        return True
    # `<commit> <tree>` of the base, then of the older commits on its own line that `tip` lacks
    read = ["log", "--no-show-signature", "--first-parent", "--format=%H %T"]
    line = _git([*read, f"--max-count={_WALK}", base, f"^{tip}"], cwd=path, check=False).stdout or \
        _git([*read, "-1", base], cwd=path, check=False).stdout  # `tip` lacks none: the base alone
    for at, tree in (ln.split() for ln in line.splitlines()):
        got = _git(["merge-tree", "--write-tree", at, tip], cwd=path, check=False)
        if got.returncode == 0 and got.stdout.split("\n", 1)[0].strip() == tree:
            return True
        if got.returncode not in (0, 1):  # 1 is a conflict; else git cannot tell, at any commit
            return False
    return False


def _fetch_branch(path, branch: str) -> str:
    """Fetch origin's `branch` into its origin/ ref, whatever the clone's own refspec takes: why it failed, or ""."""
    got = _git(["fetch", "-q", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}"], cwd=path, check=False)
    return "" if got.returncode == 0 else f"git fetch origin failed: {_one_line(got.stderr or got.stdout)[:160]}"


def _bases(path, repo, branch: str, recorded: list, dry: bool) -> tuple:
    """`(refs, why)`: the refs a branch may be merged into, as `[(full ref, shown)]`, the recorded base before the
    default branch, each fetched first unless `dry`; `why`: the fetch that failed. A base the fetch does not find on
    origin is dropped, the default branch alone kept as last fetched."""
    configured = next((r.get("default_branch") for r in nested_repos() if r.get("name") == repo), None) if repo else None
    default = _repo_default_branch(path, configured)
    names = list(dict.fromkeys([_pr_read_base(path, b) for b in recorded] + ([default] if default else [])))
    refs, why, origin = [], "", "origin" in _pr_remotes(path)
    for name in (n for n in names if n != branch):  # a branch recorded on itself shows nothing
        if origin and not dry:
            failed = _fetch_branch(path, name)
            if failed and name != default:
                continue
            why = failed or why
        full, said = _pr_diff_ref(path, name)
        if full:
            refs.append((full, said))
    return refs, why


def _tips(path, branch: str, dry: bool) -> tuple:
    """`(refs, why)`: the refs holding `branch`, the local one and origin's copy, fetched first, less one the other
    contains. `why`: what kept origin's copy from being fetched (a dry run fetches nothing); with it, no refs when origin
    has, or may have, commits that are not here. A branch gone from origin leaves no `why`, and its stale copy alone no
    ref."""
    local, remote = f"refs/heads/{branch}", f"refs/remotes/origin/{branch}"
    why = ("" if "origin" not in _pr_remotes(path) else "a dry run fetches nothing" if dry
           else _fetch_branch(path, branch))
    tips = [ref for ref in (local, remote) if _pr_ref_exists(path, ref)]
    if why:
        asked = _git(["ls-remote", "--exit-code", "origin", local], cwd=path, check=False)
        if asked.returncode == 2:  # origin answers, and has no such branch
            tips, why = tips if local in tips else [], ""
        elif asked.returncode == 0 and not _rev_parse(asked.stdout.split()[0], cwd=path):
            tips = []
    for inner, outer in ((remote, local), (local, remote)):
        if len(tips) == 2 and _is_ancestor(path, inner, outer):
            tips.remove(inner)
    return tips, why


def _branch_owed(repo, branch: str, bases: list, sha, data: dict, dry: bool) -> str:
    """What is unmerged of one recorded branch, or "" when nothing is: merged, gone, or with no commit of its own."""
    path = _pr_entry_path({"repo": repo}, data)
    if path is None or not path.is_dir() or not _git_available(cwd=path):
        return "could not be read (its repo's checkout is missing), so nothing shows it merged"
    tips, unread = _tips(path, branch, dry)
    if unread and not tips:
        return f"could not be read from origin ({unread}), so nothing shows it merged"
    if sha and _rev_parse(sha, cwd=path):
        tips = [t for t in tips if not _is_ancestor(path, t, sha)]
    if not tips:
        return ""
    refs, why = _bases(path, repo, branch, bases, dry)
    if not refs:
        return "could not be read (its repo has no base branch to compare with), so nothing shows it merged"
    left = [t for t in tips if not any(_merged(path, full, t) for full, _said in refs)]
    if not left:
        return ""
    full, said = refs[0]
    n = _git(["rev-list", "--count", *left, "--not", full], cwd=path, check=False).stdout.strip() or "?"
    return (f"has {n} commit{'' if n == '1' else 's'} {said} lacks"
            + (f" (as last fetched; {why or unread})" if why or unread else ""))


def _left_unmerged(note: str) -> list:
    """The branches `note` says stay unmerged, by the one form that counts (this module's docstring)."""
    head = re.split(r"\.\s|\n", note + "\n", maxsplit=1)[0]
    return [b.strip() for b in re.split(r",\s", head[len("unmerged:"):])] if head.startswith("unmerged:") else []


def waived_branches(P: str, data: dict, dry: bool) -> tuple:
    """`(stop, kept)` for a phase whose PR is waived: what the land step stops with ("" when nothing is owed), and the
    line for the branches the waive's note leaves unmerged. ("", "") when it is not waived."""
    waived = (phase_pr(data) or {}).get("waived")
    if not isinstance(waived, dict):
        return "", ""
    left, unmerged, owed, kept = _left_unmerged(str(waived.get("note") or "")), [], [], []
    for (repo, branch), (bases, sha) in _recorded_branches(P, data).items():
        said = _branch_owed(repo, branch, bases, sha, data, dry)
        if said:
            unmerged.append((branch, _pr_label({"repo": repo, "branch": branch}), said))
    for branch, label, said in unmerged:  # one name unmerged in two repos: each needs its own word, by its label
        name = branch if sum(b == branch for b, _l, _s in unmerged) == 1 else label
        (kept if name in left or label in left else owed).append((name, f"{label} {said}"))
    line = f"left unmerged on the waive's note: {'; '.join(t for _b, t in kept)}" if kept else ""
    if not owed:
        return "", line
    execution, where = phase_execution(data) or {}, ""
    if cold_linked() and execution and git_current_branch() != execution.get("branch"):
        # a leased phase is written only in its own checkout
        at = execution.get("host_worktree") or execution.get("worktree") or ""
        where = (f"in this phase's worktree, {at}: " if at and Path(at).is_dir() else
                 f"its worktree is gone, so release its lease first ({WORKFLOW_CMD} worktree teardown {P}), then: ")
    names = ", ".join(b for b, _t in [*owed, *kept])
    return (f"the PR is waived, but {'; '.join(t for _b, t in owed)}. Merge it by its repo's custom; or, when the operator "
            f"says it stays unmerged, replace the waive's note, its opening as printed and their words after it: {where}"
            f"{WORKFLOW_CMD} pr record {P} --waive --note \"unmerged: {names}. <their words>\""), line


# --- a review's gate sections -------------------------------------------------------------------------------------

_HEADING = re.compile(r" {0,3}(#{1,6})\s+(.*)")
_FENCE = re.compile(r"(?:[\s>*+-]|\d+[.)])*(`{3,}(?!.*`)|~{3,})(.*)")  # in a list item or a quote too
_NONE, _WORD = re.compile(r"[\W_]*none[\W_]*", re.I), re.compile(r"[^\W_]")


def _gate_owed(text: str, quoted: bool = True) -> bool:
    """True unless a gate section of `text` holds only a bare "None" under its title and under each heading in it, or
    nothing at all under the title. A heading with nothing under it is owed: its words may be the text. With no words
    before the next heading of its depth, the section runs to the end: another doc's `##` headings belong to it. A title
    in a fence is a quote, unless a fence of `text` is left open: then it counts (`quoted` False)."""
    level, fence, unsure, parts = 0, "", False, []  # level: the open section's depth, 0 outside, -1 to the end
    for line in text.splitlines():
        head, mark = _HEADING.match(line), _FENCE.match(line)
        title = head.group(2).lower() if head else ""
        if "gate sections" in title and "written at merge" in title and not (fence and quoted):
            level, fence = len(head.group(1)), ""
            parts.append([True, title.partition("written at merge")[2] + "\n"])
            continue
        if fence:
            if mark and mark.group(1).startswith(fence):
                unsure = unsure or bool(mark.group(2).strip())  # an opening line inside a fence: one of them never closed
                fence = fence if mark.group(2).strip() else ""
        elif mark:
            fence = mark.group(1)
        elif head and level:
            if len(head.group(1)) <= level:
                level = 0 if _WORD.search(parts[-1][1]) else -1
            if level:
                parts.append([False, ""])
            continue
        if level:
            parts[-1][1] += line + "\n"
    owed = any(not _NONE.fullmatch(t) and (_WORD.search(t) or not top) for top, t in parts)
    return owed or (quoted and (unsure or bool(fence)) and _gate_owed(text, False))


def gate_text(pdir) -> str:
    """What the check step stops with while a review's gate sections are owed to the docs, else ""."""
    files = []
    for path in sorted((pdir / "slices").glob("*/result.md")):
        try:
            if read_json(path.parent / "slice.json").get("kind") == "review" and \
                    _gate_owed(path.read_text(encoding="utf-8", errors="replace")):
                files.append(shown(path))
        except (OSError, ValueError, AttributeError):
            continue
    if not files:
        return ""
    return (f"the docs lack what the review left for them, under Gate sections (written at merge) in {', '.join(files)}: "
            f"write its text into {shown(ROOT / 'docs' / 'current')}/ (the file and heading it names), then take the "
            f"section out of that result.md; when it owes nothing, only take it out")


# --- a series' order ----------------------------------------------------------------------------------------------

_PART = re.compile(r"\W*Part\s+(\d+)\s*/\s*(\d+)\b", re.I)


class Series:
    """The PRs left to land (`live`) in the order their bodies state. `parts`: `{id(entry): "Part k/n"}`, read from each
    body's first line; `rank`: `{id(entry): k}`, 0 with none stated. An entry stacked on another (`lower_of`) ranks no
    lower than it, so the two orders never wait on each other. `why`: a body that could not be read. With one PR left
    nothing is read."""

    def __init__(self, live: list, data: dict, lower_of):
        self.live, self.parts, self.rank, self.why, self.gone = live, {}, {}, "", set()
        own = {}
        for e in live if len(live) > 1 else ():
            out, why = _gh(["pr", "view", e["url"], "--json", "body"], cwd=_pr_entry_path(e, data))
            view = _json_or_none(out) if why is None else None
            if not isinstance(view, dict):
                self.why = (f"{_pr_label(e)}'s body, which may state its place in a series, could not be read "
                            f"({why or 'no answer'}): fix gh")
                return
            m = _PART.match(next((ln for ln in str(view.get("body") or "").splitlines() if ln.strip()), ""))
            if m:
                self.parts[id(e)], own[id(e)] = f"Part {m.group(1)}/{m.group(2)}", int(m.group(1))

        def rank(e, seen):
            low, mine = lower_of(e), own.get(id(e), 0)
            return mine if low is None or id(low) in seen else max(mine, rank(low, seen | {id(low)}))

        self.rank = {id(e): rank(e, {id(e)}) for e in live}

    def key(self, e: dict) -> int:
        return self.rank.get(id(e), 0)

    def holds(self, e: dict, hand: list) -> str:
        """Why `e` cannot land yet, or "": a lower part is open. `hand`: the lower parts that may be open, since the stop
        lists them before `e` ([] when the engine itself would land `e`)."""
        below = [o for o in self.live if self.key(o) < self.key(e) and o.get("state") != "merged"
                 and id(o) not in self.gone and not any(o is h for h in hand)]
        return (f"{_pr_label(e)} is {self.parts.get(id(e), 'stacked on a later part')}: it waits for "
                f"{', '.join(map(_pr_label, below))} to land") if below else ""

    def said(self, hand: list) -> str:
        """The order line of a stop that names more than one PR to land by hand, else ""."""
        if len(hand) < 2:
            return ""
        if all(id(e) in self.parts for e in hand):
            return "; land them in this order, each once the one before it reads merged"
        return ("; their bodies do not all open with a `Part k/n` line: read the order in the bodies before you land "
                "more than one")
