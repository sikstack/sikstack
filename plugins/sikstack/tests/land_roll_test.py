#!/usr/bin/env python3
"""The landing's roll (0.55.0), split from tests/land_test.py (its scratch repos, stub `gh` and `run_cases`; nothing
leaves this machine):

- roll: a landed changelog above the read cap's near line (wf_caps: 49,152 B) beside `changelog/01.md` gets one commit on
  top of the merge moving its oldest releases into `02.md` (at most the 30,720 B soft cap left, byte for byte, every heading once, wf_stamp's reader
  unchanged; the PR branch carries it as part of the combined tip, P155); a non-release or twice-held heading among them stops before any push; (noroll)
  no archive, or one with a gap, lands as before; (whole) a link reference definition or a fenced `## ` line in the text
  that would move: nothing moves, one note line, it lands; (rolltwo) two branches from one padded main land back to back with no
  conflict; (rollrace) a rolling landing's refused push drops its merge and roll and lands on the fresh main.
- rolled: a landing with its roll on top of the merge, killed before its verify: the rerun reads the record's merge
  under the roll (landed=), and stops while a duplicate heading sits above the roll.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 66c, or alone:

    python3 plugins/sikstack/tests/land_roll_test.py [<plugin folder>] [<case>...]"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from land_test import (  # noqa: E402
    bump, hand_push, main_version, pending, run, run_cases, solo, stub, URL, worktrees,
)
from base_in_check import (  # noqa: E402
    CHANGELOG, check, commit, ENG, ENV, git, make, PLUGIN, sik,
)

ROLL = "chore(release): move the oldest releases to "

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from wf_caps import READ  # noqa: E402

ABOVE, TO = READ.near, READ.soft  # wf_release.ROLL_ABOVE, ROLL_TO


def big(other, archive=("01.md",), tail="", reps=110):
    """From the clone `other`: main's changelog padded past the roll's ABOVE with 30 old releases (0.42.0 down to
    0.13.0, about 1.9 KB each, then `tail`) beside `rel/changelog/` holding `archive` (`## v<i>` each), pushed."""
    git(other, "pull", "-q", "--ff-only", "origin", "main")
    old = "".join(f"\n## 0.{k}.0 — 2026-11-01\n\n- " + f"Release {k} text. " * reps + "\n" for k in range(42, 12, -1))
    (other / CHANGELOG).write_text((other / CHANGELOG).read_text(encoding="utf-8") + old + tail, encoding="utf-8")
    for i, name in enumerate(archive, 1):
        (other / "rel/changelog").mkdir(exist_ok=True)
        (other / "rel/changelog" / name).write_text(f"## v{i} — 2026-01-0{i}\n\n- Old {i}.\n", encoding="utf-8")
    commit(other, "docs: older releases")
    git(other, "push", "-q", "origin", "main")


def blob_at(repo, rev, rel) -> bytes:
    return subprocess.run(["git", "show", f"{rev}:{rel}"], cwd=str(repo), capture_output=True, env=ENV).stdout


def archive_at(repo, rev):
    return git(repo, "ls-tree", "--name-only", f"{rev}:rel/changelog", ok=False).split()


def held_once(repo, rev) -> bool:
    """Every `## ` heading of rel/CHANGELOG.md and rel/changelog/*.md at `rev` is held once across them."""
    hs = [ln for rel in [CHANGELOG, *(f"rel/changelog/{n}" for n in archive_at(repo, rev))]
          for ln in blob_at(repo, rev, rel).decode("utf-8").splitlines() if ln.startswith("## ")]
    return bool(hs) and len(hs) == len(set(hs))


def reader(repo, rev) -> str:
    """wf_stamp.changelog_text (the engine's one changelog reader) over `rel/` at `rev`, run in `repo`'s workspace."""
    d = Path(tempfile.mkdtemp(dir=str(Path(repo).parent)))
    for rel in git(repo, "ls-tree", "-r", "--name-only", rev, "rel").splitlines():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_bytes(blob_at(repo, rev, rel))
    probe = ("import sys, pathlib; sys.path.insert(0, sys.argv[1]); import wf_stamp; "
             "sys.stdout.write(wf_stamp.changelog_text(pathlib.Path(sys.argv[2])))")
    return subprocess.run([sys.executable, "-c", probe, str(PLUGIN / "scripts"), str(d / "rel")], cwd=str(repo),
                          capture_output=True, text=True, env=ENV).stdout



def rolled(base, name, archive=("01.md",), tail="", reps=110):
    """A repo whose main `big` padded, feat/x at 0.44.0 on its older main, landed by `pr land`: `(repo, rc, out)`."""
    repo, other = make(base / name, start="0.43.0")
    env = stub(base / name, base / name / "origin.git", {1: ("feat/x", "feat: one")})
    solo(repo, env)
    big(other, archive, tail, reps)
    bump(repo, "0.44.0", "Branch one.")
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    git(repo, "fetch", "-q", "origin")
    return repo, rc, out


def case_roll(base):
    repo, rc, out = rolled(base, "roll")
    tip, merge = git(repo, "rev-parse", "origin/main"), git(repo, "rev-parse", "origin/main^1")
    head, kept, moved = (blob_at(repo, r, p) for r, p in ((merge, CHANGELOG), (tip, CHANGELOG), (tip, "rel/changelog/02.md")))
    subjects = git(repo, "log", "--first-parent", "--format=%s", "-2", "origin/main").splitlines()
    check(f"roll: a landing whose landed CHANGELOG.md is above {ABOVE} B pushes its merge and one commit on top moving the "
          f"oldest releases into rel/changelog/02.md: CHANGELOG.md at most {TO} B, the two byte for byte the merge's "
          "file, every heading once, wf_stamp's reader reading the same text at the merge and the tip; landed= names "
          "the merge; the PR branch carries the combined tip, the roll included (P155: its run checks that tree); no "
          "record left",
          rc == 0 and f"landed=host:feat/x version=0.44.0 merge={merge[:7]} " in out and len(head) > ABOVE
          and len(kept) <= TO and kept + moved == head and moved.startswith(b"## 0.")
          and subjects[0].startswith(ROLL + "rel/changelog/02.md (0.13.0 to ") and subjects[1].startswith("Merge pull request #1")
          and git(repo, "rev-list", "--parents", "-n", "1", tip).split()[1:] == [merge]
          and f"; its roll {tip[:7]} moved rel/changelog/02.md (0.13.0 to " in out
          and archive_at(repo, tip) == ["01.md", "02.md"] and held_once(repo, merge) and held_once(repo, tip)
          and "## v1 — " in reader(repo, tip) and reader(repo, tip) == reader(repo, merge)
          and git(repo, "rev-parse", "origin/feat/x") == tip and not pending(repo),
          f"{out} sizes={len(head)}/{len(kept)} subjects={subjects}")
    for name, tail, archive, why in (("notes", "\n## Notes\n\n- Not a release.\n", ("01.md",), "is not a release heading"),
                                     ("twice", "", ("01.md", "02.md"), "holds `## 0.13.0` 2 times")):
        if name == "twice":
            repo, other = make(base / name, start="0.43.0")
            big(other, archive, tail)
            (other / "rel/changelog/01.md").write_text("## 0.13.0 — 2026-11-01\n\n- Twice.\n\n## v1 — 2026-01-01\n", encoding="utf-8")
            commit(other, "docs: a release held twice")
            git(other, "push", "-q", "origin", "main")
            env = stub(base / name, base / name / "origin.git", {1: ("feat/x", "feat: one")})
            solo(repo, env)
            bump(repo, "0.44.0", "Branch one.")
            rc, out = run(repo, env, "pr", "land", f"{URL}1")
        else:
            repo, rc, out = rolled(base, name, archive, tail)
        check(f"roll ({name}): a release that would move {why}: the landing stops naming it before any push to main, "
              f"nothing moved", rc == 1 and "stop=land do=moving the oldest releases stopped (rel/CHANGELOG.md: " in out
              and why in out and "nothing was pushed to main" in out and main_version(repo) == "0.43.0", out)


def case_noroll(base):
    repo, rc, out = rolled(base, "near", reps=75)
    size = len(blob_at(repo, "origin/main", CHANGELOG))
    check(f"noroll (near): a landed CHANGELOG.md of {size} B, above the {TO} B soft cap and under the {ABOVE} B near "
          f"line, beside rel/changelog/01.md: nothing moves and no warning line prints",
          rc == 0 and "landed=host:feat/x version=0.44.0" in out and TO < size <= ABOVE
          and git(repo, "log", "-1", "--format=%s", "origin/main").startswith("Merge pull request #1")
          and archive_at(repo, "origin/main") == ["01.md"] and "warning" not in out, out)
    for name, archive in (("none", ()), ("gap", ("01.md", "03.md"))):
        repo, rc, out = rolled(base, name, archive)
        check(f"noroll ({name}): a landed CHANGELOG.md above {ABOVE} B beside {'no archive' if not archive else 'an archive not numbered 01..N'} "
              f"lands as before: the merge is main's tip, no roll commit, the archive as it was",
              rc == 0 and "landed=host:feat/x version=0.44.0" in out
              and git(repo, "log", "-1", "--format=%s", "origin/main").startswith("Merge pull request #1")
              and archive_at(repo, "origin/main") == list(archive) and len(blob_at(repo, "origin/main", CHANGELOG)) > ABOVE, out)


def case_whole(base):
    """Text that would move and is not whole releases: nothing moves, one note line, the landing lands."""
    refs = "\n" + "".join(f"[0.{k}.0]: https://example.invalid/compare/0.{k}.0\n" for k in range(44, 12, -1))
    for name, tail, why in (("linkref", refs, "`[0.44.0]: https://example.invalid/compare/0.44.0` is a link reference"),
                            ("fence", "\n```md\n## Example heading\n```\n", "`## Example heading` sits in a fenced block"),
                            ("fencever", "\n~~~\n## 0.9.0 — 2026-01-01\n~~~\n", "`## 0.9.0 — 2026-01-01` sits in a fenced")):
        repo, rc, out = rolled(base, name, tail=tail)
        note = [ln for ln in out.splitlines() if ln.startswith("land: rel/CHANGELOG.md keeps its oldest releases (")]
        check(f"whole ({name}): text that would move is not whole releases ({why}): the roll moves nothing, prints "
              f"one note line, and the landing lands (its merge main's tip, the archive as it was, no stop)",
              rc == 0 and "landed=host:feat/x version=0.44.0" in out and len(note) == 1 and why in note[0]
              and "stop=" not in out and git(repo, "log", "-1", "--format=%s", "origin/main").startswith("Merge pull request #1")
              and archive_at(repo, "origin/main") == ["01.md"] and len(blob_at(repo, "origin/main", CHANGELOG)) > ABOVE, out)


def case_rolltwo(base):
    repo, other = make(base, start="0.43.0")
    env = stub(base, base / "origin.git", {1: ("feat/a", "feat: a"), 2: ("feat/b", "feat: b")})
    solo(repo, env)
    big(other)
    git(repo, "fetch", "-q", "origin")
    worktrees(base, repo, env, ["feat/a", "feat/b"])
    cut = [len(blob_at(repo, f"origin/{b}", CHANGELOG)) for b in ("feat/a", "feat/b")]
    got = []
    for n in (1, 2):
        rc, out = run(repo, env, "pr", "land", f"{URL}{n}")
        git(repo, "fetch", "-q", "origin")
        got.append((rc, out, len(blob_at(repo, "origin/main", CHANGELOG)), archive_at(repo, "origin/main"),
                    held_once(repo, "origin/main"), "## v1 — " in reader(repo, "origin/main")))
    subjects = git(repo, "log", "--first-parent", "--format=%s", "-3", "origin/main").splitlines()
    check(f"rolltwo: two branches cut from one main, each past {ABOVE} B, land back to back through pr land with no "
          f"conflict= line: 0.44.0 then 0.45.0, the archive 01..02 with no gap, CHANGELOG.md under {ABOVE} B on main after "
          "each, every heading once, the reader reading it",
          all(c > ABOVE for c in cut) and [g[0] for g in got] == [0, 0]
          and all("conflict=" not in g[1] for g in got) and "version=0.44.0" in got[0][1] and "version=0.45.0" in got[1][1]
          and all(g[2] < ABOVE and g[3] == ["01.md", "02.md"] and g[4] and g[5] for g in got)
          and subjects[0] == "Merge pull request #2 from acme/feat/b" and subjects[1].startswith(ROLL + "rel/changelog/02.md")
          and subjects[2] == "Merge pull request #1 from acme/feat/a",
          f"cut={cut} {[(g[0], g[2], g[3], g[4], g[5]) for g in got]} {subjects} {got[0][1]} / {got[1][1]}")


def case_rollrace(base):
    repo, other = make(base, start="0.43.0")
    big(other)
    git(repo, "fetch", "-q", "origin")
    clone = base / "clone2"
    git(base, "clone", "-q", str(base / "origin.git"), str(clone))
    assert sik(clone, "init")[0] == 0
    env = stub(base, base / "origin.git", {1: ("feat/a", "feat: a"), 2: ("feat/b", "feat: b")})
    solo(repo, env)
    solo(clone, env)
    git(repo, "switch", "-q", "-c", "feat/a", "origin/main")
    bump(repo, "0.44.0", "Clone one.")
    git(clone, "switch", "-q", "-c", "feat/b", "origin/main")
    bump(clone, "0.44.0", "Clone two.")
    first = json.dumps({"argv": [sys.executable, str(ENG), "pr", "land", f"{URL}1"], "cwd": str(repo)})
    rc, out = run(clone, env, "pr", "land", f"{URL}2", patch="race", arg=first)
    git(repo, "fetch", "-q", "origin")
    rolls = [ln for ln in git(repo, "log", "--first-parent", "--format=%H %s", "origin/main").splitlines()
             if f" {ROLL}" in ln]
    check("rollrace: a rolling landing whose push to main is refused (fetch first) drops its merge and its roll, rolls "
          "again from the fresh main (nothing left to move) and lands 0.45.0; main's first parents hold the first "
          "landing's roll only (the dropped one, pushed to the PR branch as its combined tip, stays reachable as a "
          "parent of the rebuilt merge, P155), the archive 01..02",
          rc == 0 and "[rejected] (fetch first)" in out and "merge and roll dropped, re-fetching" in out
          and "landed=host:feat/b version=0.45.0" in out and len(rolls) == 1
          and git(repo, "rev-parse", "origin/main^") == rolls[0].split()[0]
          and archive_at(repo, "origin/main") == ["01.md", "02.md"] and held_once(repo, "origin/main") and not pending(clone),
          f"{out} rolls={rolls}")


def case_rolled(base):
    """A landing whose merge has its roll on top (land_test's `big`), killed before its verify: the rerun checks the
    merge under the roll, each number held once at the tip."""
    for name, patch in (("clean", "kill"), ("taken", "killdup")):
        repo, other = make(base / name, start="0.43.0")
        env = stub(base / name, base / name / "origin.git", {1: ("feat/x", "feat: one")})
        solo(repo, env)
        big(other)
        bump(repo, "0.44.0", "Branch one.")
        rc, out = run(repo, env, "pr", "land", f"{URL}1", patch=patch, arg=str(other))
        git(repo, "fetch", "-q", "origin")
        merge = git(repo, "rev-parse", "origin/main~1" if name == "clean" else "origin/main~2")
        on_top = git(repo, "log", "--format=%s", "--reverse", "--first-parent", f"{merge}..origin/main").startswith(ROLL)
        rc2, out2 = run(repo, env, "pr", "land", f"{URL}1")
        landed = f"landed=host:feat/x version=0.44.0 merge={merge[:7]} "
        if name == "clean":
            check("rolled: a landing killed before its verify whose base tip is its merge plus the roll on top: pr land's "
                  "rerun checks the record's merge, landed= naming it, the record removed",
                  rc == 9 and on_top and rc2 == 0 and out2.splitlines()[-1].startswith(landed) and not pending(repo),
                  f"{out} / {out2}")
            continue
        kept = len(pending(repo)) == 1
        hand_push(other, "main", CHANGELOG, "0.44.0", drop=True)
        rc3, out3 = run(repo, env, "pr", "land", f"{URL}1")
        check("rolled: the same with `## 0.44.0` taken again above the roll before the kill: the rerun stops (held 2 "
              "times at the tip) with the record kept; after the follow-up it reads landed=, the record removed",
              rc == 9 and on_top and rc2 == 1 and "holds `## 0.44.0` 2 times" in out2 and kept and rc3 == 0
              and out3.splitlines()[-1].startswith(landed) and not pending(repo), f"{out} / {out2} / {out3}")


CASES = (("roll", case_roll), ("noroll", case_noroll), ("whole", case_whole), ("rolltwo", case_rolltwo),
         ("rollrace", case_rollrace), ("rolled", case_rolled))

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
