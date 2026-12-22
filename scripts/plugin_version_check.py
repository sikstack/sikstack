#!/usr/bin/env python3
"""The plugin's release check — ROOT-ONLY; run by the ``version`` job of
``.github/workflows/sikstack-ci.yml``. Stdlib only.

Installs pull a plugin update only when ``plugins/sikstack/.claude-plugin/plugin.json``'s
``version`` changes, and parallel branches may pick the same number, so:

* ``pull_request``: when the PR changes ``plugins/sikstack/**``, the head's version must
  differ from the PR base's (the bump) and be above **current** ``main``'s by semver
  precedence (``git fetch origin main`` at run time, so a number main took after the
  PR's base fails too). A PR whose head commit is already on the fetched ``main`` has
  landed (the close's landing pushes the branch seconds before main, and this run may start
  after): it passes, since the push-to-main run checks the landed version. The head comes from
  ``HEAD_SHA`` (``github.event.pull_request.head.sha``, hex only); without it, the second
  parent of GitHub's test merge (``HEAD`` with the PR base as first parent), else ``HEAD``.
  A PR that changes ``plugins/sikstack-antigravity/`` against current ``main`` fails: the
  ``Antigravity bundle`` workflow alone writes that folder.
* ``push`` (to ``main``): when the push changes ``plugins/sikstack/**``, the version must
  be above the pushed-over commit's; and the version's ``## <version>`` /
  ``## [<version>]`` heading appears exactly once across ``plugins/sikstack/CHANGELOG.md``
  and ``plugins/sikstack/changelog/*.md``.

No ``plugin.json`` at the compared ref (or an all-zero ``before``): nothing to compare.
Every failure is one line on stderr naming what is wrong and the fix; exit 1.

The version string and changelog lines come from the PR head: they are parsed by regex,
never executed or put in a shell. The shas come from the event, by environment.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PLUGIN_DIR = "plugins/sikstack"
BUNDLE_DIR = "plugins/sikstack-antigravity"
PLUGIN_JSON = f"{PLUGIN_DIR}/.claude-plugin/plugin.json"
CHANGELOG = f"{PLUGIN_DIR}/CHANGELOG.md"
CHANGELOG_DIR = f"{PLUGIN_DIR}/changelog"
MAIN_REF = "refs/remotes/origin/main"

_SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)(?:\.(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*))*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)


class CheckFailed(Exception):
    """One line saying what is wrong and the fix."""


def semver_key(version: str) -> tuple:
    """A sort key with semver precedence (semver.org item 11): build metadata ignored,
    a pre-release below its release, pre-release identifiers numeric < alphanumeric."""
    m = _SEMVER.match(version)
    if not m:
        raise CheckFailed(f"plugin.json's version {version!r} is not semver (MAJOR.MINOR.PATCH): fix the version")
    core = tuple(int(x) for x in m.group(1, 2, 3))
    pre = m.group(4)
    if pre is None:
        return core + ((1,),)
    ids = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split("."))
    return core + ((0,) + ids,)


def above(new: str, old: str) -> bool:
    return semver_key(new) > semver_key(old)


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=check)


def version_of(text: str, where: str) -> str:
    try:
        version = json.loads(text)["version"]
    except (ValueError, KeyError, TypeError):
        raise CheckFailed(f"{PLUGIN_JSON} at {where} has no readable \"version\": fix the file")
    if not isinstance(version, str):
        raise CheckFailed(f"{PLUGIN_JSON} at {where} has a non-string \"version\": fix the file")
    return version


def version_at(ref: str) -> str | None:
    """The plugin version at a commit, or None when it has no plugin.json."""
    shown = git("show", f"{ref}:{PLUGIN_JSON}", check=False)
    if shown.returncode != 0:
        return None
    return version_of(shown.stdout, ref)


def head_version() -> str | None:
    path = Path(PLUGIN_JSON)
    if not path.is_file():
        return None
    return version_of(path.read_text(encoding="utf-8"), "the head")


def has_commit(sha: str) -> bool:
    return bool(sha) and set(sha) != {"0"} and git("cat-file", "-e", f"{sha}^{{commit}}", check=False).returncode == 0


def changed(base: str, folder: str = PLUGIN_DIR) -> bool:
    """Whether HEAD changed anything under ``folder`` since its merge base with ``base``."""
    diff = git("diff", "--name-only", f"{base}...HEAD", "--", f"{folder}/", check=False)
    if diff.returncode != 0:
        raise CheckFailed(f"cannot diff {base}...HEAD ({diff.stderr.strip()}): check out with fetch-depth: 0")
    return bool(diff.stdout.strip())


_SHA = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")


def fetch_main() -> None:
    fetched = git("fetch", "--quiet", "origin", f"+refs/heads/main:{MAIN_REF}", check=False)
    if fetched.returncode != 0:
        raise CheckFailed(f"cannot fetch origin main ({fetched.stderr.strip()}): re-run the job")


def pr_head(head_sha: str, base: str) -> str | None:
    """The PR's head commit: ``head_sha`` when given (refused unless a full hex sha); else the
    second parent of GitHub's test merge (``HEAD``'s first parent is the base); else ``HEAD``."""
    if head_sha:
        if not _SHA.match(head_sha):
            raise CheckFailed(f"the PR head sha {head_sha!r} is not a hex commit id: pass github.event.pull_request.head.sha")
        return head_sha if has_commit(head_sha) else None
    parents = git("rev-list", "--parents", "-n", "1", "HEAD", check=False).stdout.split()
    if len(parents) == 3 and parents[1] == git("rev-parse", f"{base}^{{commit}}", check=False).stdout.strip():
        return parents[2]
    return parents[0] if parents else None


def landed(head: str | None) -> bool:
    return head is not None and git("merge-base", "--is-ancestor", head, MAIN_REF, check=False).returncode == 0


def check_pull_request(base: str, head_sha: str = "") -> str:
    if not has_commit(base):
        raise CheckFailed(f"the PR base {base!r} is not a commit here: check out with fetch-depth: 0")
    head = pr_head(head_sha, base)
    if changed(base, BUNDLE_DIR):  # by the PR, or by main since a base the event names late: ask current main
        fetch_main()
        if changed(MAIN_REF, BUNDLE_DIR):
            raise CheckFailed(
                f"{BUNDLE_DIR}/ is written by the Antigravity bundle workflow after a merge, never by hand: "
                f"drop this PR's changes to it (git restore --source=origin/main...HEAD --staged --worktree {BUNDLE_DIR})"
            )
    if not changed(base):
        return "nothing under plugins/sikstack/ changed: no version to check"
    new = head_version()
    if new is None:
        return f"no {PLUGIN_JSON} at the head: nothing to compare"
    old = version_at(base)
    if old is not None and old == new:
        raise CheckFailed(
            f"plugins/sikstack/** changed but plugin.json's version is still {old}: "
            "bump it (semver) and add its CHANGELOG.md entry"
        )
    fetch_main()
    if landed(head):
        return "the PR's head is on main: landed; the push-to-main run checks it"
    main = version_at(MAIN_REF)
    if main is None:
        return f"no {PLUGIN_JSON} on main: nothing to compare"
    if not above(new, main):
        raise CheckFailed(
            f"plugin.json's version {new} is not above main's: main is now {main}; "
            "the close's land step renumbers at landing; to merge by hand, "
            f"bump above {main} and move the CHANGELOG heading"
        )
    return f"plugin.json version {new}: above main's {main} (PR base {old or 'none'})"


def heading_count(version: str) -> int:
    pattern = re.compile(r"^## (?:" + re.escape(version) + r"|\[" + re.escape(version) + r"\])(?:\s|$)")
    files = [Path(CHANGELOG), *sorted(Path(CHANGELOG_DIR).glob("*.md"))]
    count = 0
    for path in files:
        if path.is_file():
            count += sum(1 for line in path.read_text(encoding="utf-8").splitlines() if pattern.match(line))
    return count


def check_push(before: str) -> str:
    new = head_version()
    if new is None:
        return f"no {PLUGIN_JSON} at the head: nothing to compare"
    semver_key(new)
    notes = []
    old = version_at(before) if has_commit(before) else None
    if old is None:
        notes.append(f"no {PLUGIN_JSON} before the push: nothing to compare")
    elif changed(before):
        if not above(new, old):
            raise CheckFailed(
                f"main's plugin.json version {new} did not rise above {old} although plugins/sikstack/** changed: "
                f"bump above {old} and move the CHANGELOG heading in a follow-up PR"
            )
        notes.append(f"plugin.json version rose {old} -> {new}")
    else:
        notes.append("nothing under plugins/sikstack/ changed: no rise to check")
    n = heading_count(new)
    if n != 1:
        raise CheckFailed(
            f"the changelog holds the {new} heading {n} times across {CHANGELOG} and {CHANGELOG_DIR}/*.md, not once: "
            + ("add its entry" if n == 0 else "keep one entry and renumber or merge the others")
        )
    notes.append(f"the {new} heading appears once in the changelog")
    return "; ".join(notes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--event", default=os.environ.get("EVENT_NAME", ""), help="pull_request or push (env EVENT_NAME)")
    parser.add_argument("--base", default=os.environ.get("BASE_SHA", ""), help="the PR base sha (env BASE_SHA)")
    parser.add_argument("--before", default=os.environ.get("BEFORE_SHA", ""), help="the push's before sha (env BEFORE_SHA)")
    parser.add_argument("--head", default=os.environ.get("HEAD_SHA", ""), help="the PR head sha (env HEAD_SHA)")
    args = parser.parse_args(argv)
    try:
        if args.event == "pull_request":
            print(check_pull_request(args.base, args.head))
        elif args.event == "push":
            print(check_push(args.before))
        else:
            raise CheckFailed(f"unknown event {args.event!r}: pass --event pull_request or push")
    except CheckFailed as failed:
        print(failed, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
