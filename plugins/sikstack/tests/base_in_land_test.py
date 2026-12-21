#!/usr/bin/env python3
"""`sikstack pr base-in` when the base moves after the pass (finding 19 case 3), split from tests/base_in_test.py (its
`run_cases` and tests/base_in_check.py's helpers; nothing leaves this machine):

- land: at a solo repo's `land`, as close.md says, base-in first; a release clash and a plain move merged, pushed with
  the guard's allow (the same push allowed before the pass too: the read still holds) and re-recorded, the branch then merging
  clean into the base; no move up to date; a non-release-only conflict aborted clean; a release clash beside a real
  conflict settled in place (`result=conflicts`), resolved, committed and pushed cleanly.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 55, or alone:

    python3 plugins/sikstack/tests/base_in_land_test.py [<plugin folder>] [<case>...]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # base_in_check leaves no tests/__pycache__ behind
sys.path.insert(0, str(Path(__file__).resolve().parent))
from base_in_check import (  # noqa: E402
    add_entry, CHANGELOG, check, clean, commit, git, guard, make, merged_from_base, merges_clean, PLUGIN, PLUGIN_JSON,
    push_base, set_version, sik, version, write,
)
from base_in_test import run_cases  # noqa: E402


def case_land(base):
    """Finding 19 case 3: the base moves after the pass, while the gate waits; at `land`, as close.md says, `pr base-in`
    runs first where the branch is checked out, a merged result is pushed (the guard holds nothing after the pass) and
    re-recorded, and the branch then merges clean into the base. The base moved with a release clash, moved plainly,
    did not move, and moved with a real conflict (aborted clean: merged by hand). The guard's allow is checked against
    the same push with the pass not yet recorded: allowed after the clash and after the plain merge (a renumbered
    release keeps the phase's own diff, so the read still holds R0; tests/record_own_diff_test.py holds a real change)."""
    close = (PLUGIN / "skills/pr/reference/close.md").read_text(encoding="utf-8")
    land = next((ln for ln in close.splitlines() if ln.startswith("- **`land`** (a solo repo):")), "")
    check("close.md's land step (a solo repo's; a team repo's reads skipped): the engine's landing checked by the last "
          "queued PR's run before main moves (P155); a hand landing takes the base in first: base-in where checked out, a merged result pushed, re-recorded, "
          "its CI read; a hand merge then the same",
          "`close` lands a branch whose release the engine numbers" in land and "the last PR's run checks the combined tip before main moves to it" in land
          and "Any other PR lands by hand: `pr base-in` first, where checked out" in land and "`result=merged` is pushed" in land
          and "`pr record --url`" in land and "its CI read" in land
          and "`result=aborted`: merge by hand, then the same." in land
          and "A team repo's `land` reads `skipped` (the team merges)" in land, land)
    for name in ("clash", "plain", "unmoved", "aborted", "conflicts"):
        repo, other = make(base / name)
        pdir = next((repo / ".sikstack/works/phases/active").glob("P1*"))
        set_version(repo, PLUGIN_JSON, "0.2.0")
        add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
        write(repo, "app.txt", "line1\nline2 branch\nline3\n")
        commit(repo, "feat: branch")
        # Before the review: base in (nothing new), the read at the tip, the draft pushed and recorded, then the pass.
        sik(repo, "pr", "base-in", "P1")
        tip = git(repo, "rev-parse", "HEAD")
        (pdir / "topics").mkdir(exist_ok=True)
        (pdir / "topics/review-record.json").write_text(json.dumps({
            "kind": "read", "heads": {"host": tip}, "code_reader": {"skipped": 'operator: "test"'},
            "rulings": [], "surfaces": [], "unchanged": [], "claims": []}, indent=2))
        git(repo, "push", "-q", "-u", "origin", "feat/x")
        rc0, out0 = sik(repo, "pr", "record", "P1", "--url", "https://example.invalid/pr/1")
        data = json.loads((pdir / "phase.json").read_text(encoding="utf-8"))
        data["review"] = dict(data.get("review") or {}, status="pass")
        (pdir / "phase.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        # The gate waits; the base moves.
        if name == "clash":
            set_version(other, PLUGIN_JSON, "0.2.0")
            add_entry(other, CHANGELOG, "0.2.0 — 2026-12-11", "Base feature.")
            push_base(other, "feat: base releases 0.2.0")
        elif name == "plain":
            write(other, "base.txt", "from the base\n")
            push_base(other, "fix: base")
        elif name == "aborted":
            write(other, "app.txt", "line1\nline2 base\nline3\n")
            push_base(other, "fix: base")
        elif name == "conflicts":
            set_version(other, PLUGIN_JSON, "0.2.0")
            add_entry(other, CHANGELOG, "0.2.0 — 2026-12-11", "Base feature.")
            write(other, "app.txt", "line1\nline2 base\nline3\n")
            push_base(other, "feat: base releases 0.2.0 and edits app.txt")
        git(repo, "fetch", "-q", "origin")
        stale = merges_clean(repo, "origin/feat/x", "origin/main")
        # land: pr base-in first.
        rc, out = sik(repo, "pr", "base-in", "P1")
        if name == "unmoved":
            check("land, the base not moved: base-in is up to date, nothing to push (the remote branch is the tip)",
                  rc0 == 0 and rc == 0 and "result=up-to-date" in out and git(repo, "rev-parse", "HEAD") == tip
                  and git(repo, "rev-parse", "origin/feat/x") == tip and clean(repo), f"rc={rc} out={out}")
            continue
        if name == "aborted":
            check("land, the base moved with a real conflict: base-in aborts clean (merge by hand), HEAD unmoved, rc 1",
                  rc == 1 and "result=aborted" in out and "conflict=app.txt" in out and clean(repo)
                  and git(repo, "rev-parse", "HEAD") == tip, f"rc={rc} out={out}")
            continue
        if name == "conflicts":
            unmerged = git(repo, "diff", "--name-only", "--diff-filter=U").splitlines()
            ok_mid = (rc == 1 and "result=conflicts" in out and "conflict=app.txt" in out and "version=0.2.0->0.3.0" in out
                      and version(repo) == "0.3.0" and unmerged == ["app.txt"] and git(repo, "rev-parse", "HEAD") == tip)
            write(repo, "app.txt", "line1\nline2 resolved\nline3\n")
            git(repo, "add", "app.txt")
            git(repo, "commit", "--no-edit", "--cleanup=strip", "-q")
            allowed = guard(repo, "git push origin feat/x")
            git(repo, "push", "-q", "origin", "feat/x")
            rc2, out2 = sik(repo, "pr", "record", "P1", "--url", "https://example.invalid/pr/1")
            git(repo, "fetch", "-q", "origin")
            check("land, the base moved with a release clash and a real conflict after the pass: base-in settles the "
                  "release pair (0.3.0) leaving only app.txt unmerged (result=conflicts), and resolving/committing "
                  "keeps 0.3.0, passes the guard, re-records and merges clean into origin/main",
                  rc0 == 0 and ok_mid and clean(repo) and version(repo) == "0.3.0" and merged_from_base(repo)
                  and allowed == "allow" and rc2 == 0 and git(repo, "rev-parse", "origin/feat/x") == git(repo, "rev-parse", "HEAD")
                  and merges_clean(repo, "origin/feat/x", "origin/main"),
                  f"rc={rc} out={out} unmerged={unmerged} guard={allowed} record={rc2} {out2}")
            continue
        # The same push with the pass not yet recorded: a clean merge (plain) and a merge that only renumbers the
        # release (clash) both keep the phase's own diff (wf_record_own), so the read of the old tip still holds R0 and
        # the push passes (a real change is held: tests/record_own_diff_test.py).
        held = dict(data, review=dict(data["review"], status="pending"))
        (pdir / "phase.json").write_text(json.dumps(held, indent=2) + "\n", encoding="utf-8")
        pending = guard(repo, "git push origin feat/x")
        (pdir / "phase.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        allowed = guard(repo, "git push origin feat/x")
        git(repo, "push", "-q", "origin", "feat/x")
        rc2, out2 = sik(repo, "pr", "record", "P1", "--url", "https://example.invalid/pr/1")
        git(repo, "fetch", "-q", "origin")
        want, want_pending = ("0.3.0" if name == "clash" else "0.2.0"), "allow"
        check(f"land, the base moved ({name}) after the pass: base-in merges (version {want}), the guard allows the push "
              + ("(and allows it with the pass not recorded: a renumbered release keeps the phase's own diff), "
                 if name == "clash" else "(and allows it with the pass not recorded: the clean merge kept the read current), ")
              + "pr record --url rc 0, and the pushed branch merges clean into the base"
              + (" (it did not before the base-in)" if name == "clash" else ""),
              rc0 == 0 and rc == 0 and "result=merged" in out and version(repo) == want and merged_from_base(repo)
              and pending == want_pending and allowed == "allow" and rc2 == 0 and git(repo, "rev-parse", "origin/feat/x") == git(repo, "rev-parse", "HEAD")
              and merges_clean(repo, "origin/feat/x", "origin/main") and (stale is False if name == "clash" else True),
              f"rc={rc} out={out} guard={pending}->{allowed} record={rc2} {out2} stale_clean={stale}")


CASES = (("land", case_land),)

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
