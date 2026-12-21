#!/usr/bin/env python3
"""The close makes a worktree phase's merge in the default checkout: `close <P>` there, the phase branch not
merged and no merge in progress, restores each changed generated works/ file from HEAD (the merge's regeneration
rebuilds them) and sets its uncommitted event lines aside (put back after), merges the branch itself and walks on;
nothing else is ever set aside. Each case builds its own nested
install (a host repo, `sikstack init`, a phase P1 with a waived gate run in its worktree: its pass recorded, and
committed on its branch by the worktree's close), scratch folders removed after. Nothing leaves this machine.

- generated: the default checkout's works/backlog.md is dirty (the engine regenerated it) and the branch changed it too.
  `close P1` there merges with no commit before the merge: the first-parent history from the old HEAD is one merge
  commit (`merge(P1): Wt`, parents the old HEAD and the branch tip); the close's records committed, `close` reads
  close=done. A dry run first writes nothing and names what it would restore.
- pull: the default branch has an upstream that moved: close takes `pull --ff-only` first, then merges onto it.
- stamp: main's committed engine stamp is older than this engine (its first write raises it) and the branch changed it
  too: the raised stamp is set aside like a generated file, the conflict side taken, the merge holds this release.
- authored, staged, untracked: a dirty phase.md the branch changed too, a staged file, an untracked file at a path the
  branch adds: close stops naming it, and HEAD, the status and every dirty or untracked file's bytes are unchanged
  (the dirty backlog not restored either).
- land-first: the branch's committed pass records a PR not landed: close stops in the worktree's words, nothing
  touched; the repo recorded team, a Ready PR with green CI is past land: close merges, the main checkout's
  uncommitted event lines (pr team's) set aside for the merge and put back after it, uncommitted, and the merge reads
  done when the reread stops after it (the stub gh refuses every call).
- not-default, gate-closed, unpassed, mid-merge: the checkout on another branch; `worktree gate` reading GATE CLOSED (a
  busy default stream, the branch touching a file outside its phase folder); the branch holding no committed pass;
  the checkout mid-merge of another branch with a hand conflict: each stops as named, nothing touched.
- after-stop: after a stop, the pass of a phase whose branch holds it prints `state=done` (and its commit-pass), not
  `due`; with no pass committed it prints `due`.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke Test mm3, or alone:

    python3 plugins/sikstack/tests/close_merge_generated_test.py [<plugin folder>] [<case>...]"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
ARGS = sys.argv[1:]
PLUGIN = Path(ARGS.pop(0) if ARGS and Path(ARGS[0]).is_dir() else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
RUNNING = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())["version"]
OLDER = [v for v in re.findall(r"^## (\d+\.\d+\.\d+)", (PLUGIN / "CHANGELOG.md").read_text(), re.M) if v != RUNNING][:2]
BACKLOG = "works/backlog.md"
PHASE_MD = "works/phases/active/P1/phase.md"
NOTE = "works/phases/active/P1/topics/note.md"


class Case:
    def __init__(self, name: str, root: Path):
        self.name, self.lines, self.fails = name, [], 0
        home = root / "home"
        (home / "bin").mkdir(parents=True)
        (home / "bin" / "gh").write_text("#!/bin/sh\necho \"stub gh: no network in this test\" >&2\nexit 1\n")
        (home / "bin" / "gh").chmod(0o755)
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        drop = ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "SIKSTACK_HARNESS", "SIKSTACK_HARNESS_ROOT", "GIT_DIR",
                "GIT_WORK_TREE")
        self.env = {k: v for k, v in os.environ.items() if k not in drop}
        self.env.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                        SIKSTACK_LOCAL=str(home / "local"),
                        PYTHONPYCACHEPREFIX=str(home / "pycache"), CLAUDE_CONFIG_DIR=str(home / "claude"),
                        PATH=os.pathsep.join((str(home / "bin"), str(PLUGIN / "bin"), os.environ.get("PATH", ""))))
        self.root, self.H = root, root / "host"
        self.WF = self.H / ".sikstack"

    def check(self, what: str, cond: bool, detail: str = "") -> None:
        self.lines.append(("PASS: " if cond else "FAIL: ") + f"{self.name}: {what}" + ("" if cond else f" -- {detail[:1500]}"))
        self.fails += 0 if cond else 1

    def run(self, cwd, *args, ok=True) -> str:
        proc = subprocess.run(list(args), cwd=str(cwd), capture_output=True, text=True, env=self.env)
        if ok and proc.returncode != 0:
            raise RuntimeError(f"{' '.join(map(str, args))} in {cwd}: {proc.stdout}{proc.stderr}")
        return (proc.stdout + proc.stderr).strip()

    def git(self, cwd, *args, ok=True) -> str:
        return self.run(cwd, "git", *args, ok=ok)

    def sik(self, cwd, *args) -> str:
        return self.run(cwd, sys.executable, str(ENG), *args)

    def setup(self, *, close_in_worktree=True, outside=False) -> None:
        """P1 (waived gate) in its worktree: DECOMP cut, REVIEW done, PR waived, a topics note on the branch (and, with
        `outside`, a file outside the phase folder), the pass recorded; with `close_in_worktree`, the worktree's close
        commits the pass on the branch and stops at the merge."""
        self.H.mkdir()
        self.git(self.H, "init", "-q")
        (self.H / "a.txt").write_text("a\n")
        self.git(self.H, "add", "-A")
        self.git(self.H, "commit", "-qm", "base")
        self.sik(self.H, "init")
        self.sik(self.H, "phase", "new", "--phase", "P1", "--name", "Wt", "--objective", "x")
        self.sik(self.H, "gate", "P1", "waive", "--note", "no gate")
        self.git(self.WF, "add", "-A")
        self.git(self.WF, "commit", "-qm", "p1")
        self.sik(self.H, "worktree", "start", "P1", "--host-branch", "feat/wt")
        self.WT = next((self.H / ".claude" / "worktrees").glob("P1-*"))
        self.BR = self.git(self.WT / ".sikstack", "branch", "--show-current")
        w = self.WT / ".sikstack"
        self.sik(self.WT, "slice", "finish", "P1.DECOMP", "--outcome", "cut")
        self.sik(self.WT, "slice", "start", "P1.REVIEW")
        (w / "works/phases/active/P1/slices/P1.REVIEW/result.md").write_text("")
        self.sik(self.WT, "pr", "record", "P1", "--waive", "--note", "no product")
        (w / NOTE).parent.mkdir(parents=True, exist_ok=True)
        (w / NOTE).write_text("from the branch\n")
        if outside:
            (w / "op.md").write_text("outside the phase folder\n")
        self.git(w, "add", "-A")
        self.git(w, "commit", "-qm", "branch work")
        self.sik(self.WT, "slice", "finish", "P1.REVIEW", "--outcome", "done")
        self.sik(self.WT, "review", "P1", "--verdict", "pass", "--reviewer", "smoke")
        if close_in_worktree:
            out = self.sik(self.WT, "close", "P1")
            self.check("the worktree's close commits the pass and stops at the merge, naming the main checkout's close",
                       "step=commit-pass state=done -- committed" in out and f"in the main checkout: sikstack close P1, which makes the merge of {self.BR}" in out, out)

    def touched(self) -> set:
        base = self.git(self.WF, "merge-base", "HEAD", self.BR)
        return set(self.git(self.WF, "diff", "--name-only", base, self.BR).split())

    def snapshot(self) -> str:
        """HEAD, MERGE_HEAD, the status, and the bytes of every dirty or untracked file."""
        status = self.git(self.WF, "status", "--porcelain=v1", "--untracked-files=all")
        parts = [self.git(self.WF, "rev-parse", "HEAD"), self.git(self.WF, "rev-parse", "-q", "--verify", "MERGE_HEAD", ok=False), status]
        for line in status.splitlines():
            p = self.WF / line[3:]
            parts.append(f"{line[3:]} {hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else '-'}")
        return "\n".join(parts)

    def stops(self, out: str, want: str, before: str) -> None:
        last = out.splitlines()[-1] if out else ""
        self.check(f"close stops at the merge: {want}", last.startswith("stop=merge do=") and want in last, out)
        self.check("nothing touched (HEAD, MERGE_HEAD, status, every dirty or untracked file's bytes)", self.snapshot() == before,
                   f"before:\n{before}\nafter:\n{self.snapshot()}")


def case_generated(c: Case) -> None:
    c.setup()
    dirty = c.git(c.WF, "diff", "--name-only")
    c.check("the default checkout's backlog is dirty and the branch changed it too", BACKLOG in dirty.split() and BACKLOG in c.touched(), dirty)
    h0, tip, before = c.git(c.WF, "rev-parse", "HEAD"), c.git(c.WF, "rev-parse", c.BR), c.snapshot()
    dry = c.sik(c.H, "close", "P1", "--dry-run")
    c.check("a dry run writes nothing and names what it would restore and merge",
            c.snapshot() == before and f"step=merge state=due -- would restore {BACKLOG} from HEAD, merge {c.BR} and commit it as merge(P1): Wt" in dry, dry)
    out = c.sik(c.H, "close", "P1")
    c.check("close merges: the backlog restored from HEAD, the merge committed",
            f"step=merge state=done -- restored {BACKLOG} from HEAD; merged {c.BR}; regenerated the generated files and committed the merge " in out
            and out.splitlines()[-1].startswith("stop=commit do="), out)
    chain = c.git(c.WF, "log", "--first-parent", "--format=%P|%s", f"{h0}..HEAD").splitlines()
    c.check("one merge commit since the old HEAD, no commit before it", chain == [f"{h0} {tip}|merge(P1): Wt"], "\n".join(chain))
    c.check("no merge in progress and no conflict left", not c.git(c.WF, "rev-parse", "-q", "--verify", "MERGE_HEAD", ok=False)
            and not c.git(c.WF, "diff", "--name-only", "--diff-filter=U"))
    c.git(c.WF, "add", "works")
    c.git(c.WF, "commit", "-qm", "chore(works): close P1")
    last = c.sik(c.H, "close", "P1").splitlines()[-1]
    c.check("the close's records committed, close reads close=done", last == "close=done", last)


def case_pull(c: Case) -> None:
    c.setup()
    origin, other = c.root / "origin.git", c.root / "other"
    c.git(c.root, "init", "-q", "--bare", "-b", "main", str(origin))
    c.git(c.WF, "remote", "add", "origin", str(origin))
    c.git(c.WF, "push", "-q", "-u", "origin", "main")
    c.git(c.root, "clone", "-q", str(origin), str(other))
    (other / "docs-note.md").write_text("from another checkout\n")
    c.git(other, "add", "-A")
    c.git(other, "commit", "-qm", "docs: another checkout's commit")
    c.git(other, "push", "-q", "origin", "main")
    c.git(c.WF, "fetch", "-q", "origin")
    up = c.git(c.WF, "rev-parse", "origin/main")
    out = c.sik(c.H, "close", "P1")
    c.check("close takes pull --ff-only, then merges onto the pulled tip",
            "; pulled --ff-only; merged " in out and c.git(c.WF, "rev-parse", "HEAD^1") == up
            and c.git(c.WF, "log", "-1", "--format=%s") == "merge(P1): Wt", out)


def case_stamp(c: Case) -> None:
    c.setup()
    stamp = "works/engine.json"
    (c.WT / ".sikstack" / stamp).write_text(json.dumps({"version": OLDER[0]}, indent=2) + "\n")
    c.git(c.WT / ".sikstack", "commit", "-qm", "stamp on the branch", "--", stamp)
    (c.WF / stamp).write_text(json.dumps({"version": OLDER[1]}, indent=2) + "\n")
    c.git(c.WF, "commit", "-qm", "stamp on main", "--", stamp)
    out = c.sik(c.H, "close", "P1")
    held = json.loads(c.git(c.WF, "show", f"HEAD:{stamp}") or "{}").get("version")
    c.check(f"the raised stamp set aside, its conflict side taken: the merge holds {RUNNING}",
            "step=merge state=done -- restored " in out and stamp in out.split("step=merge", 1)[1].split("\n", 1)[0]
            and "took a side on" in out and held == RUNNING and c.git(c.WF, "log", "-1", "--format=%s") == "merge(P1): Wt", f"{held} / {out}")


def case_authored(c: Case) -> None:
    c.setup()
    with open(c.WF / PHASE_MD, "a", encoding="utf-8") as f:
        f.write("\nan operator's line\n")
    c.check("the branch changed phase.md too", PHASE_MD in c.touched())
    before = c.snapshot()
    c.stops(c.sik(c.H, "close", "P1"), f"{PHASE_MD} (uncommitted)", before)


def case_staged(c: Case) -> None:
    c.setup()
    (c.WF / "op-staged.md").write_text("staged\n")
    c.git(c.WF, "add", "op-staged.md")
    before = c.snapshot()
    out = c.sik(c.H, "close", "P1")
    c.stops(out, "op-staged.md (staged) -- STOP and ask the operator", before)
    c.check("after-stop: the pass and commit-pass the branch holds print done",
            "step=pass state=done" in out and "step=commit-pass state=done" in out and "step=ci state=due" in out, out)


def case_untracked(c: Case) -> None:
    c.setup()
    (c.WF / NOTE).parent.mkdir(parents=True, exist_ok=True)
    (c.WF / NOTE).write_text("the operator's own note\n")
    (c.WF / "op-new.md").write_text("untracked, the merge never touches it\n")
    before = c.snapshot()
    out = c.sik(c.H, "close", "P1")
    c.stops(out, f"{NOTE} (untracked)", before)
    c.check("an untracked file the merge never touches is not named", "op-new.md" not in out.splitlines()[-1], out)


def case_not_default(c: Case) -> None:
    c.setup()
    c.git(c.WF, "switch", "-q", "-c", "side")
    before = c.snapshot()
    c.stops(c.sik(c.H, "close", "P1"), "this checkout is on side, not the default branch main", before)


def case_gate_closed(c: Case) -> None:
    c.setup(outside=True)
    c.sik(c.H, "phase", "new", "--phase", "P2", "--name", "Busy", "--objective", "x")
    c.sik(c.H, "slice", "start", "P2.DECOMP")
    before = c.snapshot()
    c.stops(c.sik(c.H, "close", "P1"), "worktree gate P1 reads GATE CLOSED reason=", before)


def case_unpassed(c: Case) -> None:
    c.setup(close_in_worktree=False)
    before = c.snapshot()
    out = c.sik(c.H, "close", "P1")
    c.stops(out, f"in this phase's worktree: sikstack close P1 there (it commits the pass on {c.BR}); then sikstack close P1 here, which makes the merge", before)
    c.check("after-stop: no pass committed on the branch prints pass due", "step=pass state=due" in out, out)


def case_land_first(c: Case) -> None:
    c.setup()
    w, rel = c.WT / ".sikstack", "works/phases/active/P1/phase.json"
    data = json.loads((w / rel).read_text())
    data["pr"] = {"branches": [{"repo": None, "branch": "feat/wt", "url": "https://github.com/example/x/pull/1", "state": "ready",
                                "ci": "green"}], "waived": None}
    (w / rel).write_text(json.dumps(data, indent=2) + "\n")
    c.git(w, "commit", "-qm", "a PR not landed yet", "--", rel)
    before = c.snapshot()
    c.stops(c.sik(c.H, "close", "P1"), f"(it commits the pass on {c.BR} once ", before)
    c.sik(c.H, "pr", "team", "--record", "team", "--evidence", "the test's word")
    ev = "works/events.jsonl"
    head, disk = c.git(c.WF, "show", f"HEAD:{ev}"), (c.WF / ev).read_text()
    lines = disk[len(head):].strip()
    c.check("pr team's event line is uncommitted, and the branch changed the event log too",
            disk.startswith(head) and lines and ev in c.touched(), lines)
    out = c.sik(c.H, "close", "P1")
    c.check("the uncommitted event lines are set aside for the merge and put back after it, uncommitted",
            lines in (c.WF / ev).read_text() and lines not in c.git(c.WF, "show", f"HEAD:{ev}") and f"{ev} from HEAD (the new event lines put back after)" in out, out)
    c.check("a team repo's Ready PR with green CI is past land: close merges, then stops at its reread (the stub gh refuses), "
            "the merge it made printed done", c.git(c.WF, "log", "-1", "--format=%s") == "merge(P1): Wt"
            and any(x.startswith("step=merge state=done -- ") and f"merged {c.BR}; " in x for x in out.splitlines())
            and out.splitlines()[-1].startswith("stop=reread do="), out)


def case_mid_merge(c: Case) -> None:
    c.setup()
    (c.WF / "op.txt").write_text("main\n")
    c.git(c.WF, "add", "op.txt")
    c.git(c.WF, "commit", "-qm", "op on main")
    c.git(c.WF, "switch", "-q", "-c", "other", "HEAD~1")
    (c.WF / "op.txt").write_text("other\n")
    c.git(c.WF, "add", "op.txt")
    c.git(c.WF, "commit", "-qm", "op on other")
    c.git(c.WF, "switch", "-q", "main")
    c.git(c.WF, "merge", "-q", "other", ok=False)
    before = c.snapshot()
    c.stops(c.sik(c.H, "close", "P1"), f"not of {c.BR}'s tip, with conflicts outside the generated files: op.txt", before)


CASES = {name[5:].replace("_", "-"): fn for name, fn in globals().items() if name.startswith("case_")}


def one(name: str) -> Case:
    root = Path(tempfile.mkdtemp(prefix="close-merge-"))
    c = Case(name, root)
    try:
        CASES[name](c)
    except Exception as exc:  # noqa: BLE001 - a broken setup is one FAIL line, never a traceback
        c.check("ran to its end", False, f"{type(exc).__name__}: {exc}")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return c


def main() -> int:
    unknown = [a for a in ARGS if a not in CASES]
    if unknown:
        print(f"unknown case(s): {', '.join(unknown)}; the cases: {', '.join(CASES)}")
        return 2
    picked = ARGS or list(CASES)
    with ThreadPoolExecutor(max_workers=min(len(picked), os.cpu_count() or 4)) as pool:
        results = list(pool.map(one, picked))
    for c in results:
        print("\n".join(c.lines))
    return 1 if sum(c.fails for c in results) else 0


if __name__ == "__main__":
    sys.exit(main())
