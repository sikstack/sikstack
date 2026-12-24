"""The guard's hold on a branch whose phase the operator ended as it stood (`phase archive <P> --force --words`). The hook
hooks/guard_hold.py imports it, and only when works/index.json lists such a branch (its _ended): the guard is compiled at
every shell call, and no other call pays for this. It reads commands with the hook's own readers and imports no engine module.

The branch stays held by its name, in its repo alone, until `phase restore <P>` brings the phase back or another phase
records the branch. Refused: a push that sends or updates it, a `gh pr create` of it, draft or not, and a `gh pr ready` or
`merge` that names it, its stored PR's URL or that PR's number. A call that names no branch or PR means the one checked out.

A word or a folder the guard cannot read never matches, and neither does another repo's branch of the same name, a PR
`pr record` did not store (known by its branch alone), the same commit under another name, nor a merge of it made here and
pushed. A push whose commits the repo's origin/HEAD already holds passes: they were merged."""
from __future__ import annotations

import os
import re

from guard_hold import (
    _branch_at, _gh_heads, _gh_words, _git_out, _names_pr, OUTSIDE, PULL_URL, _push_hits, _push_targets, _repo_names, _same_repo,
)
from guard_shell import _known, _refuse, WORD


def _refusal(what: str, e: dict):
    pid = e.get("phase")
    return _refuse(f"{what} is {pid}'s work: {pid} was ended as it stood on {str(e.get('since'))[:10]} and its work was not "
                   f"reviewed, so its branch {e['branch']} stays held. The ways on: sikstack phase restore {pid}, then its review; or "
                   f"a new phase that records the branch (sikstack pr branch <phase> --name {e['branch']}), then that phase's "
                   f"review. {OUTSIDE}", WORD)


def ended_push(ended: list, args: list, location, moved: bool, changed: list):
    """The refusal of a push that sends an _ended branch from its repo: named as a source or a target, taken in by --all or
    a glob, or checked out. After a branch switch in the same command the one checked out is not known, and a word with a
    `$` left in it is made one no branch can have (`~`)."""
    unread = moved or any("$" in a for a in args)
    targets = _push_targets([a.replace("$", "~") for a in args], os.devnull if unread else location)
    current = None if moved or not targets else _branch_at(location)
    for e in ended if targets else []:
        hits = _push_hits(e, targets, current, False)
        if not hits or e["at"] is None or not _same_repo(e["at"], location):
            continue
        for branch, src, _named in hits:
            tip = _git_out(["rev-parse", "--verify", "-q", f"{src}^{{commit}}"], location)  # None: --all with no such branch
            if tip and (changed or _git_out(["merge-base", "--is-ancestor", tip, "refs/remotes/origin/HEAD"], location) is None) \
                    or not tip and "~" in src:
                return _refusal(f"git push of {branch}" if branch == e["branch"] else f"git push of {src} to {branch}", e)
    return None


def ended_gh(ended: list, call, verb: str, verb_at: int, location, moved: bool):
    """The refusal of a `gh pr create`, `ready` or `merge` that clearly names an _ended branch in its repo: by its branch,
    its stored PR's URL or number, or, with no other word that could name a PR, by gh's default, the branch checked out.
    The repo is the one -R names, else the one at `location` (None: not read, so only a URL counts)."""
    opens = verb in ("create", "new")
    words, said = _gh_words(call, verb_at)
    # `gh pr create` takes no operand: an unread word there is an option's value, but after a flag that takes none
    unread = moved or call.xargs or any(w is None and not (opens and re.match(r"-(?!d$|f$|-draft$|-fill)", before or ""))
                                        for before, w in zip(["", *words], words))
    named = [_known(h, call.env) for h in _gh_heads(call.tokens, verb_at)[0]] if opens else \
        [w for w in words if w and not w.startswith("-")]
    current = _branch_at(location) if location and not named and not unread else None
    for e in ended:
        pull = PULL_URL.fullmatch(str(e.get("url")).lower())
        ours = {pull.group(1)} if pull else _repo_names(_git_out(["config", "--get-regexp", r"^remote\..*\.(url|pushurl)$"], e["at"]))
        here = None not in said and bool(ours & _repo_names("\n".join(said))) if said else \
            bool(location) and e["at"] is not None and _same_repo(e["at"], location)
        owners = {name.split("/")[0] for name in ours}  # `<owner>:<branch>` of another owner is another's branch
        if any(w and _names_pr(w, {**e, "url": None} if opens else e,
                               not here or ":" in w and w.split(":", 1)[0].lower() not in owners) for w in named) \
                or here and current == e["branch"]:
            return _refusal(f"gh pr {verb} of {e['branch']}", e)
    return None
