#!/usr/bin/env python3
"""A review round's classes committed in order (skills/review-phase/reference/rounds.md, *The orchestrator*): the
commands, read from that file through review_fix_split_test.py's RECIPE (which checks each is in its file) and run as
written, in a scratch repo made with `sikstack init`.

- case twin: two classes make the same change in twin blocks of one file. Their `git patch-id --stable` ids are equal
  and, after the first's commit, the second's patch passes `git apply --cached --reverse --check` (why neither is a
  test); HEAD's own diff is the first's patch only, so the orchestrator commits both, in order, and a resume after
  the first's commit only finishes it.
- case failed: a failed executor's result.md moved aside (step 3); after changes_requested the slice gets slice start.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 90, or alone:

    python3 plugins/sikstack/tests/review_fix_resume_test.py [<plugin folder>]
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from review_fix_split_test import APP, ENV, check, edit, git, loop, run, sandbox, sik, toy


def case_twin(base: Path):
    """Two classes make the same change in twin blocks of one file (F1 guards handler_a, F2 the identical handler_b).
    Their patch-ids are equal and F2's patch reverse-applies at an offset on F1's tree, so neither is a test; HEAD's own
    diff is F1's patch only, so the orchestrator commits both, in order, and a resume after F1's commit only finishes
    it."""
    repo = base / "twin"
    body = ["    user = req.user", "    data = req.data", "    meta = req.meta", "    result = run(data)", "    log(result)",
            "    return result", ""]
    app = "\n".join(["import base", *[ln for n in "ab" for ln in (f"def handler_{n}(req):", *body)]]) + "\n"
    pdir, _h = toy(repo, {"app.py": app}, [("app.py", "import base\n", "import phase\n")])
    rc, out, t_prev = run(repo, "tree")
    assert rc == 0, out
    for sid, n in (("P1.F1", "a"), ("P1.F2", "b")):
        rc, out, _ = run(repo, "new", {"<P>.F<n>": sid, "<P>": "P1", "<class>": f"guard handler_{n}", "<risk>": "low"})
        assert rc == 0, out
        sdir = pdir / "slices" / sid
        (sdir / "plan.md").write_text(f"# guard handler_{n}\n", encoding="utf-8")
        edit(repo / "app.py", f"def handler_{n}(req):\n    user = req.user\n    data = req.data\n    meta = req.meta\n",
             f"def handler_{n}(req):\n    user = req.user\n    data = req.data\n    meta = req.meta\n    check(user)\n")
        run(repo, "stage", {"<its files>": ["app.py"]})
        _, _, t_k = run(repo, "tree")
        rc, out, _ = run(repo, "patch", {"<its slice folder>": str(sdir), "<t(k-1)>": t_prev, "<tk>": t_k})
        assert rc == 0, out
        if sid == "P1.F1":
            t1 = t_k
        t_prev = t_k
    p1, p2 = (pdir / "slices" / s / "fix.patch" for s in ("P1.F1", "P1.F2"))
    ids = [subprocess.run(["git", "patch-id", "--stable"], cwd=repo, env=ENV, input=p.read_bytes(), capture_output=True)
           .stdout.split()[:1] for p in (p1, p2)]
    check("twin: the two classes' git patch-id --stable ids are equal (why a patch-id is no test)", ids[0] and ids[0] == ids[1], ids)
    git(repo, "read-tree", t1)
    check("twin: on F1's tree, F2's patch passes git apply --cached --reverse --check though it lacks F2 (no test either)",
          subprocess.run(["git", "apply", "--cached", "--reverse", "--check", str(p2)], cwd=repo, env=ENV).returncode == 0)
    check("twin: the two patches differ byte for byte (index lines, line numbers)", p1.read_bytes() != p2.read_bytes())
    commits = loop(repo, pdir, ["P1.F1", "P1.F2"], "twin", again="P1.F1")
    guards = [git(repo, "show", "--format=", c).count("+    check(user)") for c in commits]
    check("twin: both classes commit, in order, one guard each; HEAD holds both and git diff HEAD prints nothing",
          len(commits) == 2 and guards == [1, 1] and git(repo, "show", "HEAD:app.py").count("check(user)") == 2
          and run(repo, "empty")[2] == "" and git(repo, "status", "--porcelain") == "", (commits, guards))


def case_failed(base: Path):
    """A failed executor's result.md moved aside by step 3, then a recorded changes_requested: the slice is dispatched
    from its plan.md, never finished."""
    repo = base / "failed"
    pdir, _h = toy(repo, {"app.py": APP}, [("app.py", "line2 = 2\n", "line2 = parse(raw)\n")])
    f1 = pdir / "slices/P1.F1"
    run(repo, "new", {"<P>.F<n>": "P1.F1", "<P>": "P1", "<class>": "fix", "<risk>": "low"})
    (f1 / "plan.md").write_text("# P1.F1\n", encoding="utf-8")
    (f1 / "result.md").write_text("- status: blocked\n", encoding="utf-8")
    run(repo, "aside", {"<its slice folder>": str(f1), "<n>": "1"})
    rc, out = sik(repo, "review", "P1", "--verdict", "changes_requested", "--reviewer", "sikstack:slice-executor", "--note", "toy")
    _, card = sik(repo, "next", "--card")
    check("failed: after changes_requested the moved-aside slice gets slice start and plan.md's dispatch, never slice finish",
          rc == 0 and (f1 / "result-failed-1.md").is_file()
          and "next action: slice start P1.F1, then dispatch from plan.md's ## Dispatch" in card, (out, card))


if __name__ == "__main__":
    raise SystemExit(sandbox((case_twin, case_failed), "review-fix-resume-test-"))
