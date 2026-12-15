#!/usr/bin/env python3
"""`sikstack pr base-in` near the changelog's cap (0.55.0), split from tests/base_in_test.py (its `run_cases` and
tests/base_in_check.py's helpers; nothing leaves this machine):

- nearcap: main and the branch each under the near line (wf_caps: 49,152 B, 80% of the 61,440 B read cap) beside `changelog/01.md`, merged past it: one warning line naming
  the landing's roll, nothing under `changelog/` written; merged under it: no warning.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 55, or alone:

    python3 plugins/sikstack/tests/base_in_cap_test.py [<plugin folder>] [<case>...]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.dont_write_bytecode = True  # base_in_check leaves no tests/__pycache__ behind
sys.path.insert(0, str(Path(__file__).resolve().parent))
from base_in_check import (  # noqa: E402
    CHANGELOG, check, clean, commit, git, make, PLUGIN_JSON, add_entry, push_base, rbytes, read, set_version, sik,
    version, write,
)
from base_in_test import run_cases  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from wf_caps import READ  # noqa: E402

LINE = READ.near  # wf_release.WARN_LINE


def case_near_cap(base):
    """Main's changelog near the LINE beside rel/changelog/01.md, main and the branch each adding an entry
    under it: base-in merges past the line with one warning naming the landing's roll, nothing under changelog/
    written; with small entries it stays under the line, no warning."""
    for name, words in (("over", 180), ("under", 2)):
        repo, other = make(base / name)
        def rel(k):
            return f"\n## 0.0.{k} — 2026-11-01\n\n- " + f"Release {k} text. " * 24 + "\n"
        n, total, head = 0, 0, len(rbytes(other, CHANGELOG))
        while head + total + len(rel(n + 1).encode()) <= LINE - 3200:  # each side ends up between LINE - 1 KB and LINE
            n += 1
            total += len(rel(n).encode())
        old = "".join(rel(k) for k in range(n, 0, -1))
        write(other, CHANGELOG, read(other, CHANGELOG) + old)
        write(other, "rel/changelog/01.md", "## v1 — 2026-01-01\n\n- The first.\n")
        push_base(other, "docs: older releases")
        git(repo, "fetch", "-q", "origin")
        git(repo, "merge", "-q", "--ff-only", "origin/main")
        for side, who in ((repo, "Branch"), (other, "Base")):
            set_version(side, PLUGIN_JSON, "0.2.0")
            add_entry(side, CHANGELOG, "0.2.0 — 2026-12-10", f"{who} feature. " + "More words. " * words)
        commit(repo, "feat: branch")
        push_base(other, "feat: base")
        sizes = [len(rbytes(repo, CHANGELOG)), len(rbytes(other, CHANGELOG))]
        rc, out = sik(repo, "pr", "base-in", "P1")
        size = len(rbytes(repo, CHANGELOG))
        warns = [ln for ln in out.splitlines() if ln.startswith("warning: ")]
        want = (f"warning: {CHANGELOG} is {size} B, above the {LINE} B near line: the landing moves its oldest "
                f"releases to the next changelog/NN.md beside it; a branch never does")
        archive = [git(repo, "ls-tree", "-r", rev, "rel/changelog") for rev in ("HEAD", "HEAD^1", "HEAD^2")]
        check(f"near the cap ({name}): main and the branch each under {LINE} B, base-in merges (0.3.0) to {size} B, "
              + ("one warning naming the landing's roll" if name == "over" else "no warning") + ", nothing under "
              "changelog/ written", rc == 0 and "result=merged" in out and version(repo) == "0.3.0"
              and all(s < LINE for s in sizes) and (size > LINE if name == "over" else size < LINE)
              and warns == ([want] if name == "over" else []) and len(set(archive)) == 1 and clean(repo),
              f"sizes={sizes} size={size} {out}")


if __name__ == "__main__":
    raise SystemExit(run_cases((("nearcap", case_near_cap),), prefix="base-in-cap-test-"))
