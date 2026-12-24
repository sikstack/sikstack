#!/usr/bin/env python3
"""The pass record refuses only on R0 and R1 (scripts/wf_record.py), each case through the engine in a scratch repo
made with `sikstack init` (nothing leaves this machine).

- R1 bounds `out-of-model`: on an upheld finding in lines the phase changed it is refused like `agenda`; on a
  pre-existing line it holds;
- the records an older review writes hold and pass wherever they held before a minor needed no fix and a fix slice was
  the only fix (`--older` runs this case alone, so one command runs it against an older engine too);
- What only R5-R7 and L2 refused passes: an upheld base-line finding ruled `out-of-model` with no model (or one no plan holds),
  a class back in the lines the last fix added ruled fix with `change: add` and no run, an upheld ruling with no class
  on a record of two reads, and an implementation slice created after the review started with no read marked `full`;
- R0 across a merge of main: a record at the phase's tip still holds after a clean `git merge main` that touches
  another file (the phase's own diff, by `git patch-id --verbatim`, is unchanged); it is refused, naming both shas, after
  a phase commit, after a whitespace-only phase commit, after a merge whose merge commit itself edits a phase file, and
  after a main change inside the phase hunk's context lines;
- R1 after such a hold: a findings file naming no head is placed at the record's head, so a clean merge adding lines
  above the phase's hunk leaves an upheld finding at the phase's line in changed lines (ruled agenda: refused);
- an audit's and a cross-review's findings are read whatever `code_reader` says (a file it lists too, once), and one
  with no path:line is the base's only when ruled so;
- a head that is not a hex sha is never handed to git.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 56, or alone:

    python3 plugins/sikstack/tests/record_rounds_test.py [<plugin folder>] [--older]
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
# the engine's bytecode: cached under the suite's PYTHONPYCACHEPREFIX (about a third of a start), none written without one
NOBC = {} if os.environ.get("PYTHONPYCACHEPREFIX") else {"PYTHONDONTWRITEBYTECODE": "1"}

sys.dont_write_bytecode = True
ARGS = [a for a in sys.argv[1:] if a != "--older"]
PLUGIN = Path(ARGS[0] if ARGS else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
FAILS = []
ENV = {}
APP = "".join(f"{i}\n" for i in range(1, 9))  # app.py at the base: 1..8; the merge phases append 9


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


def iso(dt):
    return dt.isoformat(timespec="seconds")


class Phase:
    """A scratch repo whose P1 (gate waived, or as `gate` says) adds a line to app.py: on main (`c` after a, b), or with `branch` on that
    branch (`9` after 1..8, beside other.txt)."""

    def __init__(self, base: Path, branch=None, gate=("waive", "--note", "toy")):
        self.repo = base
        base.mkdir(parents=True)
        git(base, "init", "-q", "-b", "main")
        (base / "app.py").write_text(APP if branch else "a\nb\n", encoding="utf-8")
        (base / "other.txt").write_text("x\n", encoding="utf-8")
        git(base, "add", "-A")
        git(base, "commit", "-qm", "chore: base")
        for args in (("init",), ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy"),
                     ("gate", "P1", *gate), ("slice", "status", "P1.DECOMP", "done")):
            rc, out = sik(base, *args)
            assert rc == 0, (args, out)
        self.pdir = base / ".sikstack/works/phases/active/P1"
        if branch:
            git(base, "checkout", "-q", "-b", branch)
        self.commit_line("9" if branch else "c", "feat: the phase's line")

    def edit(self, path, **keys):
        data = json.loads(path.read_text(encoding="utf-8"))
        data.update(keys)
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def commit_line(self, text, msg, name="app.py"):
        with open(self.repo / name, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
        git(self.repo, "commit", "-qam", msg)
        return git(self.repo, "rev-parse", "HEAD")

    def on_main(self, text, msg, name="other.txt", prepend=False):
        """A commit on main (back on the phase's branch after it)."""
        branch = git(self.repo, "rev-parse", "--abbrev-ref", "HEAD")
        git(self.repo, "checkout", "-q", "main")
        path = self.repo / name
        path.write_text(text + path.read_text(encoding="utf-8") if prepend else path.read_text(encoding="utf-8") + text,
                        encoding="utf-8")
        git(self.repo, "commit", "-qam", msg)
        git(self.repo, "checkout", "-q", branch)

    def slice(self, sid, kind, **times):
        rc, out = sik(self.repo, "slice", "new", "--phase", "P1", "--slice", sid, "--name", sid, "--kind", kind, "--order", "20")
        assert rc == 0, out
        sdir = self.pdir / "slices" / sid
        (sdir / "plan.md").write_text("# plan\n\nx\n", encoding="utf-8")
        (sdir / "result.md").write_text("# result\n\ndone\n", encoding="utf-8")
        rc, out = sik(self.repo, "slice", "status", sid, "done")
        assert rc == 0, out
        if times:
            self.edit(sdir / "slice.json", **times)

    def findings(self, name, *items):
        """A findings file: each item (id, path:line[, severity; major])."""
        (self.pdir / "topics").mkdir(parents=True, exist_ok=True)
        text = "".join(f"### {cid} · failure paths · {sev[0] if sev else 'major'} · confirmed\n\n**Evidence.** `{ev}`\n\n" for cid, ev, *sev in items)
        (self.pdir / "topics" / name).write_text(text, encoding="utf-8")

    def record(self, rulings, files=None, head=None):
        """The record at `head` (default the tip): heads and rulings, and code_reader only when `files` is given."""
        rec = {"heads": {"host": head or git(self.repo, "rev-parse", "HEAD")}, "rulings": rulings}
        if files is not None:
            rec["code_reader"] = {"files": [dict(f, repo="host") if isinstance(f, dict) else f for f in files]}
        (self.pdir / "topics").mkdir(parents=True, exist_ok=True)
        (self.pdir / "topics" / "review-record.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")

    def holds(self):
        return sik(self.repo, "check", "--no-rebuild", "--record", "P1")

    def try_pass(self, *args):
        """`review P1 --verdict pass` (or `args`), then the workspace put back (so one phase tries many records)."""
        ws = self.repo / ".sikstack"
        git(ws, "add", "-A")
        subprocess.run(["git", "commit", "-qm", "snap"], cwd=str(ws), capture_output=True, env=ENV)
        rc, out = sik(self.repo, *(args or ("review", "P1", "--verdict", "pass")))
        git(ws, "reset", "-q", "--hard", "HEAD")
        git(ws, "clean", "-qfd")
        return rc, out


def up(cid, file, outcome, **keys):
    return {"file": f"topics/{file}", "id": cid, "ruling": "upheld", "outcome": outcome, **keys}


def case_gone(base):
    """R5-R7 and L2's fields pass: a first read at h1 (C01 at app.py:3), a fix F1 adding d (h2), a closing read at h2
    whose C01 sits in the fix's line (a second return of class guard, ruled add with no run) and whose C02, on a base
    line, is ruled out-of-model with no model; an implementation slice created after the review started has no full
    read."""
    p = Phase(base)
    h1 = git(p.repo, "rev-parse", "HEAD")
    p.slice("P1.F1", "fix")
    h2 = p.commit_line("d", "fix: d")
    p.slice("P1.F2", "fix")
    second = f"code-read-{h2[:7]}.md"
    p.findings("code-read.md", ("C01", "app.py:3"))
    p.findings(second, ("C01", "app.py:4"), ("C02", "app.py:1"))
    t0 = datetime.now(timezone.utc).astimezone() - timedelta(hours=2)
    p.edit(p.pdir / "slices/P1.REVIEW/slice.json", status="in_progress", started_at=iso(t0))
    p.slice("P1.S8", "implementation", created_at=iso(t0 + timedelta(minutes=10)))
    files = [{"path": "topics/code-read.md", "head": h1}, {"path": f"topics/{second}", "head": h2}]
    p.record([up("C01", "code-read.md", "fix", by="P1.F1", **{"class": "guard"}),
              up("C01", second, "fix", by="P1.F2", change="add", **{"class": "guard"}),
              up("C02", second, "out-of-model")], files)
    rc, out = p.try_pass()
    check("R5-R7 and L2 are gone: out-of-model with no model, a second return ruled add with no run and a mid-review "
          "feature with no full read pass", rc == 0 and "review: pass" in out and not any(f"{r}:" in out for r in ("R5", "R6", "R7", "L2")), out)
    p.record([up("C01", "code-read.md", "fix", by="P1.F1"), up("C01", second, "fix", by="P1.F2"),
              up("C02", second, "out-of-model", model="Threat model: nowhere: nobody; out: none")], files)
    rc, out = p.try_pass()
    check("no class on a record of two reads, and a model line no plan holds, pass", rc == 0 and "review: pass" in out, out)


def case_out_of_model(base):
    """R1 bounds out-of-model: an upheld finding in lines the phase changed (app.py:3, the c line) ruled out-of-model is
    refused like agenda, naming what it takes instead; the same ruling on a base line (app.py:1) holds."""
    p = Phase(base)
    head = git(p.repo, "rev-parse", "HEAD")
    p.findings("code-read.md", ("C01", "app.py:3"), ("C02", "app.py:1"))
    files = [{"path": "topics/code-read.md", "head": head}]
    rej = {"file": "topics/code-read.md", "id": "C02", "ruling": "rejected", "why": "not reproduced"}
    p.record([up("C01", "code-read.md", "out-of-model"), rej], files)
    rc, out = p.holds()
    check("R1: an upheld changed-line finding ruled out-of-model is refused, naming fix",
          rc == 1 and "R1: C01 (topics/code-read.md) is upheld in lines the phase changed, app.py:3 (added hunk +3,1), and "
          "ruled out-of-model: fix it in this round (outcome fix, by a done slice of this phase)" in out, out)
    p.record([{"file": "topics/code-read.md", "id": "C01", "ruling": "rejected", "why": "not reproduced"},
              up("C02", "code-read.md", "out-of-model")], files)
    rc, out = p.holds()
    check("R1: the same out-of-model ruling on a pre-existing line holds", rc == 0 and "record: holds for P1 (R0-R1)" in out, out)


def case_audit(base):
    p = Phase(base)
    name = f"code-read-{git(p.repo, 'rev-parse', 'HEAD')[:7]}-audit.md"
    p.findings(name, ("C01", "python3 app.py"))
    cross = name.replace("-audit", "-cross")
    p.findings(cross, ("C01", "app.py:3"))
    p.findings("code-read.md")
    for cr in ({"skipped": 'operator: "skip the read"'}, {"files": ["topics/code-read.md"]}, {"files": [f"topics/{cross}"]}):
        p.record([])
        p.edit(p.pdir / "topics/review-record.json", code_reader=cr)
        rc, out = p.holds()
        check(f"R1: code_reader {cr} hides neither the audit's unruled major nor the cross-review's", rc == 1
              and all(out.count(f"{f}: C01 unruled") == 1 for f in (name, cross)), out)
    p.findings(cross)
    p.record([up("C01", name, "agenda")])
    rc, out = p.holds()
    p.record([up("C01", name, "agenda", lines="pre-existing", why="the base prints it too")])
    rc2, out2 = p.holds()
    check("R1: a base problem with no path:line is refused naming `lines: pre-existing`, and holds with it",
          rc == 1 and "lines: pre-existing" in out and rc2 == 0, f"{out} // {out2}")


def case_older(base):
    """The records a review of an older plugin writes, each finding with its outcome, hold and pass. On a waived gate,
    two reads named with their repo, head and `full`: a major and a minor by a done fix slice, a wording fix `by` the
    REVIEW (the comment's typo, committed after the read), a changed-line finding filed with the operator's words, a
    base-line one `agenda`, one `drop`, one `out-of-model` with a `model`, a rejected one; `lines` and `class` beside
    them, the unread top keys, the REVIEW in progress. Then a skipped read; and, on a required gate, a `decision`."""
    p = Phase(base / "waived")
    (p.repo / "app.py").write_text("a\nb\nc\nd = 1\n# the totals are pasred last\n", encoding="utf-8")
    git(p.repo, "commit", "-qam", "feat: the phase's lines")
    h1 = git(p.repo, "rev-parse", "HEAD")
    first = f"code-read-{h1[:7]}.md"
    p.findings(first, ("C01", "app.py:3"), ("C02", "app.py:4", "minor"), ("C03", "app.py:5", "minor"), ("C04", "app.py:1"),
               ("C05", "app.py:2", "minor"), ("C06", "app.py:1"), ("C07", "app.py:3", "blocker"))
    (p.repo / "app.py").write_text("a\nb\nc\nd = 1\n# the totals are parsed last\n", encoding="utf-8")
    git(p.repo, "commit", "-qam", "docs: the comment's typo")
    p.slice("P1.F1", "fix")
    h2 = p.commit_line("e = 2", "fix: c and d")
    second = f"code-read-{h2[:7]}.md"
    p.findings(second, ("C01", "app.py:6", "minor"))
    p.edit(p.pdir / "slices/P1.REVIEW/slice.json", status="in_progress")
    p.record([up("C01", first, "fix", by="P1.F1", lines="changed", why="reproduced", run=f"python3 topics/repro/{first[:-3]}/C01.py {{host}}", **{"class": "guard"}),
              up("C02", first, "fix", by="P1.F1"), up("C03", first, "fix", by="P1.REVIEW"),
              up("C04", first, "agenda", lines="pre-existing"), up("C05", first, "drop"),
              up("C06", first, "out-of-model", model="one user"),
              {"file": f"topics/{first}", "id": "C07", "ruling": "rejected", "why": "not reproduced"},
              up("C01", second, "agenda", words='operator: "accept; file it"')],
             [{"path": f"topics/{first}", "head": h1}, {"path": f"topics/{second}", "head": h2, "full": "P1.F1"}])
    rec = p.pdir / "topics/review-record.json"
    p.edit(rec, kind="review", surfaces=[], unchanged=[], claims=[])
    for name in ("every ruling an older review writes", "a skipped read"):
        rc, out = p.holds()
        rc2, out2 = p.try_pass()
        check(f"older records, waived gate: {name} holds and passes",
              rc == 0 and "record: holds for P1 (R0-R1)" in out and rc2 == 0 and "review: pass" in out2, f"{out} // {out2}")
        p.edit(rec, rulings=[], code_reader={"skipped": 'operator: "skip the read"'})
    p = Phase(base / "required", gate=("require",))
    p.findings("code-read.md", ("C01", "app.py:3"), ("C02", "app.py:3", "minor"))
    p.record([up("C01", "code-read.md", "decision"), up("C02", "code-read.md", "decision")])
    rc, out = p.holds()
    rc2, out2 = sik(p.repo, "gate", "P1", "open", "--walkthrough", "walk")
    check("older records, required gate: a decision holds and opens the gate", rc == 0 and rc2 == 0, f"{out} // {out2}")


def merged_phase(base):
    """A phase on feat/x (9 appended to 1..8) with a {heads, rulings} record at its tip."""
    p = Phase(base, branch="feat/x")
    rec_head = git(p.repo, "rev-parse", "HEAD")
    p.record([])
    return p, rec_head


def stale(p, rec_head, out):
    tip = git(p.repo, "rev-parse", "HEAD")
    return f"R0: heads.host is {rec_head[:12]}, the phase's tip is {tip[:12]}: the record is for an older commit" in out


def case_clean_merge(base):
    p, rec_head = merged_phase(base)
    rc, out = p.holds()
    check("R0: a {heads, rulings} record at the tip holds", rc == 0 and "record: holds for P1 (R0-R1)" in out, out)
    p.on_main("y\n", "chore: main moves")
    git(p.repo, "merge", "-q", "--no-edit", "main")
    rc, out = p.holds()
    check("R0: after a clean merge of main touching another file, the record still holds (own diff by patch-id)",
          rc == 0 and "record: holds for P1 (R0-R1)" in out, out)
    rc, out = p.try_pass()
    check("R0: ... and review P1 --verdict pass records the pass", rc == 0 and "review: pass" in out, out)
    p.commit_line("10", "feat: after the record")
    rc, out = p.holds()
    check("R0 control: a phase commit after the merge and the record is refused, naming both shas",
          rc == 1 and stale(p, rec_head, out), out)


def case_whitespace(base):
    p, rec_head = merged_phase(base)
    (p.repo / "app.py").write_text(APP + "    9\n", encoding="utf-8")
    git(p.repo, "commit", "-qam", "style: indent")
    rc, out = p.holds()
    check("R0 control: a whitespace-only phase commit after the record is refused (patch-id --verbatim keeps whitespace)",
          rc == 1 and stale(p, rec_head, out), out)


def case_evil_merge(base):
    p, rec_head = merged_phase(base)
    p.on_main("y\n", "chore: main moves")
    git(p.repo, "merge", "-q", "--no-commit", "--no-ff", "main")
    with open(p.repo / "app.py", "a", encoding="utf-8") as fh:
        fh.write("sneaked\n")
    git(p.repo, "add", "app.py")
    git(p.repo, "commit", "-qm", "Merge branch 'main' into feat/x")
    rc, out = p.holds()
    check("R0 control: a merge whose merge commit itself edits a phase file is refused, naming both shas",
          rc == 1 and stale(p, rec_head, out), out)


def case_context_merge(base):
    p, rec_head = merged_phase(base)
    git(p.repo, "checkout", "-q", "main")
    (p.repo / "app.py").write_text(APP.replace("6\n", "six\n"), encoding="utf-8")
    git(p.repo, "commit", "-qam", "fix: line 6")
    git(p.repo, "checkout", "-q", "feat/x")
    git(p.repo, "merge", "-q", "--no-edit", "main")
    rc, out = p.holds()
    check("R0 control: a clean merge of a main change inside the phase hunk's context lines is refused, naming both shas",
          rc == 1 and stale(p, rec_head, out) and "six" in (p.repo / "app.py").read_text(encoding="utf-8"), out)


def case_headless_after_merge(base):
    """The judge's change i: main adds two lines above the phase's hunk (outside its context); after a clean merge the
    phase's line 9 is line 11 at the tip. A findings file naming no head, its C01 at app.py:9, is placed at the
    record's head: upheld and ruled agenda, it is refused as changed lines."""
    p, rec_head = merged_phase(base)
    p.on_main("0a\n0b\n", "chore: a header", name="app.py", prepend=True)
    git(p.repo, "merge", "-q", "--no-edit", "main")
    p.findings("code-read.md", ("C01", "app.py:9"))
    p.record([up("C01", "code-read.md", "agenda")], head=rec_head)
    rc, out = p.holds()
    check("R1 after a patch-id hold: a headless finding at the phase's line is classified at the record's head (changed)",
          rc == 1 and not stale(p, rec_head, out)
          and f"R1: C01 (topics/code-read.md) is upheld in lines the phase changed, app.py:9 (added hunk +9,1 at {rec_head[:7]})" in out, out)
    p.record([up("C01", "code-read.md", "fix", by="P1.F9")], head=rec_head)
    rc, out = p.holds()
    check("R1 after a patch-id hold: the same finding ruled fix names the missing fix slice, nothing else",
          rc == 1 and "R1: C01 (topics/code-read.md) is ruled fix by P1.F9, which is no slice of P1" in out and "R0:" not in out, out)


def case_hex_only(base):
    """A head that is not a hex sha never reaches git: shape refuses it, and the git helpers return None for it."""
    p, rec_head = merged_phase(base)
    sys.path.insert(0, str(PLUGIN / "scripts"))
    import wf_record_git as wg  # noqa: PLC0415
    tip = git(p.repo, "rev-parse", "HEAD")
    rng = {"name": "host", "cwd": str(p.repo), "base": git(p.repo, "rev-parse", "main"), "head": tip}
    out_file = base / "injected"
    check("own_diff_at refuses a head that is no hex sha, writing nothing",
          wg.own_diff_at(rng, f"--output={out_file}") is None and not out_file.exists())
    rec = {"heads": {"host": "--output=x"}, "rulings": []}
    (p.pdir / "topics" / "review-record.json").write_text(json.dumps(rec), encoding="utf-8")
    rc, out = sik(p.repo, "check", "--no-rebuild")
    check("a non-sha head is malformed in check", rc == 1 and "heads.host: '--output=x' is not a commit sha" in out, out)


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="record-rounds-test-"))
    try:
        home = base / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                   CLAUDE_CONFIG_DIR=str(home / "claude"), **NOBC)
        for name, fn in (("older", case_older),) if "--older" in sys.argv else (
                         ("older", case_older), ("gone", case_gone), ("out-of-model", case_out_of_model), ("audit", case_audit), ("clean-merge", case_clean_merge), ("whitespace", case_whitespace),
                         ("evil-merge", case_evil_merge), ("context-merge", case_context_merge),
                         ("headless", case_headless_after_merge), ("hex-only", case_hex_only)):
            try:
                fn(base / name)
            except Exception as exc:  # noqa: BLE001 - a broken setup is a failed case, never a crash
                check(f"case {name} ran", False, repr(exc))
        return 1 if FAILS else 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
