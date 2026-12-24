#!/usr/bin/env python3
"""A slice can end `dropped`, with a note, and `--depends-on` takes the bare suffix `--slice` takes (P156), through the
engine in a scratch single-repo install made with `sikstack init` (nothing leaves this machine):

- `slice new --phase P1 --slice S2 --depends-on S1` stores `depends_on=[P1.S1]`; `slice deps P1.S3 --depends-on S1
  --depends-on S2` stores both full ids;
- `slice status P1.S2 dropped` without `--note` is refused, nothing written (slice.json and events.jsonl byte-equal);
  `--note` with any other status is refused the same way; with `--note` it exits 0, the note stored as `outcome`,
  no `completed_at`;
- `phase rounds P1` no longer lists it; S3, which depends on it, is in `next`'s `ready_slices=`; the phase's
  `## Slices` row and `works/backlog.md` show `dropped` with the note; `check` passes and `index.json` counts it closed;
- a pass record ruling a finding `fix` by a dropped fix slice is refused (R1 "which is dropped, not done": nothing
  landed); ruled otherwise, the pass records with the dropped slices beside done ones, `check` passes, and
  `close P1 --dry-run` stops at no step;
- `review <P> --verdict pass` is refused while any other slice (a fix, an earlier review, a second decomposition) is
  neither done nor dropped, on a cleared gate and with no product file too: the slices and the ways on named, nothing
  written; `close`, and `close --dry-run` the same, names those slices before any step of the gate or the pass, on each
  gate; with only the review slice open it answers by the gate; each closed, the same command passes;
- `check` still names an unknown slice status; the meter's windows count a dropped slice neither finished nor open.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 100, or alone:

    python3 plugins/sikstack/tests/slice_dropped_test.py [<plugin folder>]
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
FAILS = []
ENV = {}
NOTE = "stopped on the operator's word; nothing applied"
METER_PROBE = """import sys
sys.path[:0] = [sys.argv[1] + '/scripts', sys.argv[1] + '/adapters/claude_code']
import adapter_meter as m
ev = lambda s, st, t: {'type': 'slice_status_changed', 'slice': s, 'new_status': st, 'ts': t}
w = m._MeterWindows([ev('P1.S1', 'in_progress', '2026-12-15T01:00:00Z'), ev('P1.S1', 'done', '2026-12-15T02:00:00Z'),
                     ev('P1.S2', 'in_progress', '2026-12-15T03:00:00Z'), ev('P1.S2', 'dropped', '2026-12-15T04:00:00Z')])
print([s for _, s in w.finished], [s for _, s in w.open])
"""


def check(name, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond else f" -- {detail}"))
    if not cond:
        FAILS.append(name)


def git(cwd, *args):
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} in {cwd}: {proc.stderr or proc.stdout}")
    return proc.stdout.strip()


def sik(cwd, *args):
    proc = subprocess.run([sys.executable, str(ENG), *args], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def must(cwd, *args):
    rc, out = sik(cwd, *args)
    if rc != 0:
        raise RuntimeError(f"{' '.join(args)}: rc {rc}: {out}")
    return out


def build(base: Path) -> Path:
    """A repo whose P1 (gate waived) changed app.py, DECOMP done, and S1 (declared, no dependency) made."""
    repo = base / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "app.py").write_text("a\nb\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: base")
    for args in (("init",), ("phase", "new", "--phase", "P1", "--name", "Drop", "--objective", "x"),
                 ("gate", "P1", "waive", "--note", "toy"), ("slice", "status", "P1.DECOMP", "done"),
                 ("slice", "new", "--phase", "P1", "--slice", "S1", "--name", "one", "--depends-on", "none")):
        must(repo, *args)
    with (repo / "app.py").open("a", encoding="utf-8") as f:
        f.write("c\n")
    git(repo, "commit", "-qam", "feat: c")
    return repo


def short_ids(repo: Path, sj) -> None:
    rc, out = sik(repo, "slice", "new", "--phase", "P1", "--slice", "S2", "--name", "two", "--depends-on", "S1")
    check("slice new --slice S2 --depends-on S1 stores depends_on=[P1.S1]",
          rc == 0 and sj("P1.S2").get("depends_on") == ["P1.S1"] and "depends_on=P1.S1" in out, f"rc {rc}: {out}")
    if rc != 0:  # an engine without the short form: the rest runs on full ids
        must(repo, "slice", "new", "--phase", "P1", "--slice", "S2", "--name", "two", "--depends-on", "P1.S1")
    must(repo, "slice", "new", "--phase", "P1", "--slice", "S3", "--name", "three")
    rc, out = sik(repo, "slice", "deps", "P1.S3", "--depends-on", "S1", "--depends-on", "S2")
    check("slice deps P1.S3 --depends-on S1 --depends-on S2 stores both full ids",
          rc == 0 and sj("P1.S3").get("depends_on") == ["P1.S1", "P1.S2"], f"rc {rc}: {out}")
    if rc != 0:
        must(repo, "slice", "deps", "P1.S3", "--depends-on", "P1.S1", "--depends-on", "P1.S2")
    rc, out = sik(repo, "slice", "deps", "P1.S3", "--depends-on", "S9")
    check("a bare suffix naming no slice is refused as before, by its full id",
          rc != 0 and "--depends-on P1.S9: phase P1 has no such slice" in out, out)


def dropped(repo: Path, ws: Path, pdir: Path, sj) -> None:
    must(repo, "slice", "status", "P1.S1", "done")
    files = (pdir / "slices/P1.S2/slice.json", ws / "works/events.jsonl")
    before = [f.read_bytes() for f in files]
    rc_a, out_a = sik(repo, "slice", "status", "P1.S2", "dropped")
    rc_b, out_b = sik(repo, "slice", "status", "P1.S2", "in_progress", "--note", "x")
    after = [f.read_bytes() for f in files]
    check("slice status dropped without --note is refused, nothing written",
          rc_a != 0 and "a dropped slice needs --note" in out_a and before == after, out_a)
    check("--note with another status is refused, nothing written",
          rc_b != 0 and "--note goes with dropped only" in out_b and before == after, out_b)
    rc, out = sik(repo, "slice", "status", "P1.S2", "dropped", "--note", NOTE)
    s2 = sj("P1.S2")
    check("slice status P1.S2 dropped --note exits 0, the note stored as outcome, no completed_at",
          rc == 0 and s2.get("status") == "dropped" and s2.get("outcome") == NOTE and s2.get("completed_at") is None,
          f"rc {rc}: {out} {s2}")
    # closed for the rounds, the ready set, the views and check
    rc, out = sik(repo, "phase", "rounds", "P1")
    plan = next((x for x in out.splitlines() if x.startswith("parallel_plan=P1: ")), "")
    named = plan[len("parallel_plan=P1: "):].replace("->", " ").replace("+", " ").split()
    check("phase rounds no longer lists the dropped slice", rc == 0 and "S2" not in named and "S3" in named, out)
    rc, out = sik(repo, "next")
    ready = next((x for x in out.splitlines() if x.startswith("ready_slices=")), "")
    check("a slice depending on the dropped one is ready", rc == 0 and ready.startswith("ready_slices=P1.S3"), out)
    row = next((x for x in (pdir / "phase.md").read_text(encoding="utf-8").splitlines() if x.startswith("| `P1.S2`")), "")
    check("the ## Slices row shows dropped with the note", "`dropped`" in row and NOTE in row, row)
    backlog = (ws / "works/backlog.md").read_text(encoding="utf-8").splitlines()
    brow = next((x for x in backlog if "`P1.S2`" in x and x.startswith("| [")), "")
    check("backlog.md shows dropped with the note", brow.startswith("| [-] `P1.S2` | `dropped` |") and NOTE in brow, brow)
    rc, out = sik(repo, "check")
    index = json.loads((ws / "works/index.json").read_text(encoding="utf-8"))
    count = next((p.get("done_slice_count") for p in index.get("active_phases", []) if p.get("id") == "P1"), None)
    check("check passes, and index.json counts the dropped slice closed (DECOMP, S1, S2)", rc == 0 and count == 3,
          f"rc {rc} count {count}: {out}")


def passed(repo: Path, ws: Path, pdir: Path) -> None:
    """A finding ruled fix by a dropped fix slice is refused; ruled otherwise, the pass and the close accept the phase."""
    must(repo, "slice", "status", "P1.S3", "done")
    must(repo, "slice", "new", "--phase", "P1", "--slice", "F1", "--name", "fix", "--kind", "fix")
    sik(repo, "slice", "status", "P1.F1", "dropped", "--note", "the operator stopped it")
    (pdir / "topics").mkdir(exist_ok=True)
    (pdir / "topics/code-read.md").write_text("### C01 · failure paths · major · confirmed\n\n**Evidence.** `app.py:3`\n",
                                              encoding="utf-8")

    def rule(ruling: str) -> None:
        merge = '{"code_reader": {"files": ["topics/code-read.md"]}, "rulings": [' + ruling + "]}"
        subprocess.run([sys.executable, str(PLUGIN / "tests/write_record.py"), "P1", "--merge", merge],
                       cwd=str(repo), capture_output=True, text=True, env=ENV, check=True)
    rule('{"file": "topics/code-read.md", "id": "C01", "ruling": "upheld", "outcome": "fix", "by": "P1.F1"}')
    phase_before = (pdir / "phase.json").read_bytes()
    rc, out = sik(repo, "review", "P1", "--verdict", "pass")
    check("a finding ruled fix by a dropped fix slice is refused (nothing landed), nothing written",
          rc != 0 and "R1: C01 (topics/code-read.md) is ruled fix by P1.F1, which is dropped, not done" in out
          and (pdir / "phase.json").read_bytes() == phase_before, out)
    rule('{"file": "topics/code-read.md", "id": "C01", "ruling": "rejected", "why": "not reproduced"}')
    must(repo, "pr", "record", "P1", "--waive", "--note", "toy")
    rc, out = sik(repo, "review", "P1", "--verdict", "pass")
    check("the pass records with slices each done or dropped", rc == 0 and "phase P1 review: pass (status -> done)" in out, out)
    rc, out = sik(repo, "check")
    check("check passes on a done phase holding dropped slices", rc == 0, out)
    git(ws, "add", "-A")
    git(ws, "commit", "-qm", "chore(works): P1 passed")
    rc, out = sik(repo, "close", "P1", "--dry-run")
    lines = out.splitlines()
    steps = [x for x in lines if x.startswith("step=")]
    check("close --dry-run accepts the phase: no step stops",
          rc == 0 and bool(steps) and not any("state=stop" in x for x in steps) and not any(x.startswith("stop=") for x in lines), out)


def refused(base: Path) -> None:
    """No pass while another slice is open, whatever its kind or status: nothing written, the slices and the ways on
    named; `close` names them first, whatever the gate; each closed, the same command passes."""
    repo = base / "open"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "app.py").write_text("a\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: base")
    ws = repo / ".sikstack"
    pdir = ws / "works/phases/active/P1"
    for args in (("init",), ("phase", "new", "--phase", "P1", "--name", "Open", "--objective", "x"), ("gate", "P1", "require"),
                 ("pr", "record", "P1", "--waive", "--note", "toy")):
        must(repo, *args)
    (repo / "app.py").write_text("a\nb\n", encoding="utf-8")
    git(repo, "commit", "-qam", "feat: b")
    subprocess.run([sys.executable, str(PLUGIN / "tests/write_record.py"), "P1"], cwd=str(repo), capture_output=True,
                   text=True, env=ENV, check=True)
    files = (pdir / "phase.json", pdir / "slices/P1.REVIEW/slice.json", ws / "works/events.jsonl")

    def tried(label, *named, cmd=("review", "P1", "--verdict", "pass")):
        before = [f.read_bytes() for f in files]
        rc, out = sik(repo, *cmd)
        ok = all(f"{n} (" in out for n in named) and "P1.REVIEW (" not in out and "slice status <id> dropped --note" in out
        check(f"{label}: no pass, the open slices and the ways on named, nothing written",
              ok and [f.read_bytes() for f in files] == before and rc != 0, f"rc {rc}: {out}")
        return out

    def closes(label, *named):
        first = f"close P1: refused -- not every slice is finished: {', '.join(named)}; finish each"
        for more in ([], ["--dry-run"]):
            out = tried(f"close{' --dry-run' if more else ''}, {label}", *(n.split(" (")[0] for n in named), cmd=("close", "P1", *more))
            check(f"... in close's own words, no step of the gate or the pass{' (--dry-run)' if more else ''}",
                  out.startswith(first) and "step=" not in out and "gate P1" not in out and "--verdict pass" not in out, out)

    def review_only(label, *said):
        for more in ([], ["--dry-run"]):
            rc, out = sik(repo, "close", "P1", *more)
            check(f"close{' --dry-run' if more else ''}, only the review slice open, {label}: answered by the gate, as before",
                  "not every slice is finished" not in out and all(s in out for s in said), f"rc {rc}: {out}")

    tried("an open decomposition, the gate not cleared", "P1.DECOMP")
    declared = json.loads((pdir / "phase.json").read_text(encoding="utf-8"))["acceptance"]

    def undeclare(value):
        data = json.loads((pdir / "phase.json").read_text(encoding="utf-8"))
        data["acceptance"] = value
        (pdir / "phase.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for status in ("todo", "in_progress"):
        must(repo, "slice", "status", "P1.DECOMP", status)
        closes(f"a slice {status}, a required gate not cleared", f"P1.DECOMP ({status})")
        undeclare(dict(declared, required=None))
        closes(f"a slice {status}, no gate declared", f"P1.DECOMP ({status})")
        undeclare(declared)
        must(repo, "gate", "P1", "waive", "--note", "toy")
        closes(f"a slice {status}, a waived gate", f"P1.DECOMP ({status})")
        must(repo, "gate", "P1", "require")
    must(repo, "slice", "status", "P1.DECOMP", "done")
    review_only("a required gate not cleared", "the acceptance gate is required and not cleared")
    undeclare(dict(declared, required=None))
    review_only("no gate declared", "the acceptance gate is undeclared")
    undeclare(declared)
    must(repo, "gate", "P1", "waive", "--note", "toy")
    review_only("a waived gate", "with the gate waived the close needs the review's pass first")
    must(repo, "gate", "P1", "require")
    rc, out = sik(repo, "review", "P1", "--verdict", "pass")
    check("every slice closed, a required gate not cleared still refuses the pass", rc != 0 and "the gate is not cleared" in out, out)
    must(repo, "gate", "P1", "open", "--walkthrough", "open app.py")
    rc, out = sik(repo, "gate", "P1", "clear", "--words", "  ")
    check("gate clear with empty words is still refused", rc != 0 and "literal words" in out, out)
    must(repo, "gate", "P1", "clear", "--words", "fix the wording, then accept")
    for sid, kind in (("F1", "fix"), ("M1", "review"), ("DECOMP2", "decomposition")):
        must(repo, "slice", "new", "--phase", "P1", "--slice", sid, "--name", sid, "--kind", kind)
    must(repo, "slice", "status", "P1.M1", "pending", "--stop-kind", "decision", "--on-words", "accept: this draft opens")
    git(ws, "add", "-A")
    git(ws, "commit", "-qm", "chore(works): state")
    tried("a fix to do, an earlier review waiting and a second decomposition, the gate cleared", "P1.F1", "P1.M1", "P1.DECOMP2")
    closes("the gate cleared", "P1.F1 (todo)", "P1.M1 (pending)", "P1.DECOMP2 (todo)")
    must(repo, "slice", "status", "P1.F1", "in_progress")
    closes("the gate cleared, the fix under way", "P1.F1 (in_progress)", "P1.M1 (pending)", "P1.DECOMP2 (todo)")
    must(repo, "slice", "status", "P1.DECOMP2", "done")
    must(repo, "slice", "status", "P1.M1", "done")
    must(repo, "slice", "status", "P1.F1", "dropped", "--note", NOTE)
    rc, out = sik(repo, "close", "P1", "--dry-run")
    check("close --dry-run on the cleared gate, only the review slice open: the pass is due, as before",
          rc == 0 and "step=pass state=due" in out, out)
    rc, out = sik(repo, "review", "P1", "--verdict", "pass")
    check("each finished or dropped, the same command passes", rc == 0 and "review: pass" in out and sik(repo, "check")[0] == 0, out)

    # from the main checkout of a phase in its own worktree, the copy read there may be old: its checkout, never the drop
    must(repo, "phase", "new", "--phase", "P3", "--name", "Tree", "--objective", "x")
    git(ws, "add", "-A")
    git(ws, "commit", "-qm", "chore(works): P3")
    must(repo, "worktree", "start", "P3", "--host-branch", "feat/tree")
    tree = json.loads((ws / "works/phases/active/P3/phase.json").read_text(encoding="utf-8"))["execution"]
    rc, out = sik(repo, "review", "P3", "--verdict", "pass")
    check("from another checkout the refusal names the phase's own and offers no drop",
          rc != 0 and "not in this checkout" in out and tree["host_worktree"] in out and "slice status" not in out, out)

    must(Path(tree["host_worktree"]), "gate", "P3", "waive", "--note", "toy")
    git(tree["worktree"], "add", "-A")
    git(tree["worktree"], "commit", "-qm", "chore(works): P3 under way")
    for more in ([], ["--dry-run"]):
        rc, out = sik(repo, "close", "P3", *more)
        check(f"close{' --dry-run' if more else ''} there, its branch not merged, still sends to the worktree's close",
              rc == 0 and "stop=merge do=in this phase's worktree: sikstack close P3 there" in out and "every slice" not in out, out)

    # a phase with no product file and no gate declared
    must(repo, "phase", "new", "--phase", "P2", "--name", "Notes", "--objective", "x")
    rc, out = sik(repo, "review", "P2", "--verdict", "pass")
    rc2, out2 = sik(repo, "slice", "status", "P2.DECOMP", "done")
    rc3, out3 = sik(repo, "review", "P2", "--verdict", "pass")
    check("a phase with no product file: refused with its decomposition open, passed once it is done",
          rc != 0 and "P2.DECOMP (todo)" in out and rc2 == rc3 == 0 and "review: pass" in out3, out + out2 + out3)


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="slice-dropped-test-")).resolve()
    try:
        home = base / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                   CLAUDE_CONFIG_DIR=str(home / "claude"), PYTHONDONTWRITEBYTECODE="1")
        try:
            repo = build(base)
            ws = repo / ".sikstack"
            pdir = ws / "works/phases/active/P1"

            def sj(sid):
                return json.loads((pdir / "slices" / sid / "slice.json").read_text(encoding="utf-8"))
            short_ids(repo, sj)
            dropped(repo, ws, pdir, sj)
            passed(repo, ws, pdir)
            refused(base)
            # check still names an unknown status
            data = sj("P1.S3")
            data["status"] = "cancelled"
            (pdir / "slices/P1.S3/slice.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            rc, out = sik(repo, "check", "--no-rebuild")
            check("check still names an unknown slice status", rc != 0 and "invalid slice status P1.S3: cancelled" in out, out)
            # the meter: a dropped slice is neither a finished window nor an open one
            proc = subprocess.run([sys.executable, "-c", METER_PROBE, str(PLUGIN)], cwd=str(repo), capture_output=True,
                                  text=True, env=ENV)
            check("the meter counts a dropped slice neither finished nor open",
                  proc.returncode == 0 and proc.stdout.strip() == "['P1.S1'] []", proc.stdout + proc.stderr)
        except Exception as exc:  # noqa: BLE001 - a step the rest needs failed: one FAIL line, never a crash
            check("the run reached its end", False, repr(exc))
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print(f"slice_dropped_test: {'FAIL' if FAILS else 'all passed'} ({len(FAILS)} failed)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
