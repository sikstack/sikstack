#!/usr/bin/env python3
"""The pass record refuses only on R0 and R1 (scripts/wf_record.py), each case through the engine in a scratch repo
made with `sikstack init` (nothing leaves this machine).

- R1 bounds `out-of-model`: on an upheld finding in lines the phase changed it is refused like `agenda`; on a
  pre-existing line it holds;
- R1 takes a fix made in place only as git shows it: an upheld changed-line finding ruled `fix` by the phase's own
  REVIEW (any status) holds and passes once the first commit after the read to change its lines is diff=words there
  (after a code commit in the same file); with no commit after the read, a code commit on its lines, or only a words
  change elsewhere in its file, it is refused; an insertion at the edge of its lines changes none of them (a comment
  above an unfixed code line holds nothing, a code line below a typo hides no wording fix), one between two of them
  does; by an implementation slice, a fix slice not done, another phase's
  REVIEW, an unknown id or no `by` it is refused, each with its line; a done fix slice still holds; a read's record
  cannot name the REVIEW;
- What only R5-R7 and L2 refused passes: an upheld base-line finding ruled `out-of-model` with no model (or one no plan holds),
  a class back in the lines the last fix added ruled fix with `change: add` and no run, an upheld ruling with no class
  on a record of two reads, and an implementation slice created after the review started with no read marked `full`;
- R0 across a merge of main: a record at the phase's tip still holds after a clean `git merge main` that touches
  another file (the phase's own diff, by `git patch-id --verbatim`, is unchanged); it is refused, naming both shas, after
  a phase commit, after a whitespace-only phase commit, after a merge whose merge commit itself edits a phase file, and
  after a main change inside the phase hunk's context lines;
- R1 after such a hold: a findings file naming no head is placed at the record's head, so a clean merge adding lines
  above the phase's hunk leaves an upheld finding at the phase's line in changed lines (ruled agenda: refused);
- a head that is not a hex sha is never handed to git.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 56, or alone:

    python3 plugins/sikstack/tests/record_rounds_test.py [<plugin folder>]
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
PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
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
    """A scratch repo whose P1 (gate waived) adds a line to app.py: on main (`c` after a, b), or with `branch` on that
    branch (`9` after 1..8, beside other.txt)."""

    def __init__(self, base: Path, branch=None):
        self.repo = base
        base.mkdir(parents=True)
        git(base, "init", "-q", "-b", "main")
        (base / "app.py").write_text(APP if branch else "a\nb\n", encoding="utf-8")
        (base / "other.txt").write_text("x\n", encoding="utf-8")
        git(base, "add", "-A")
        git(base, "commit", "-qm", "chore: base")
        for args in (("init",), ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy"),
                     ("gate", "P1", "waive", "--note", "toy"), ("slice", "status", "P1.DECOMP", "done")):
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
        """A findings file: each item (id, path:line)."""
        (self.pdir / "topics").mkdir(parents=True, exist_ok=True)
        text = "".join(f"### {cid} · failure paths · major · confirmed\n\n**Evidence.** `{ev}`\n\n" for cid, ev in items)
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
          "ruled out-of-model: fix it in this round (outcome fix, by a done fix slice, or by P1.REVIEW for a fix made in "
          "place)" in out, out)
    p.record([{"file": "topics/code-read.md", "id": "C01", "ruling": "rejected", "why": "not reproduced"},
              up("C02", "code-read.md", "out-of-model")], files)
    rc, out = p.holds()
    check("R1: the same out-of-model ruling on a pre-existing line holds", rc == 0 and "record: holds for P1 (R0-R1)" in out, out)


def case_in_place(base):
    """R1 takes a fix the review made in place only when git shows it: the first commit after the read to change the
    finding's lines is diff=words in that file. The read sees app.py as a, b, c, `e = 5`, a comment with a typo (lines
    3-5 the phase's); C01 is the code line 3, C02 the comment at 5, C03 the code line 4. Ruled fix by P1.REVIEW: with
    no commit after the read, refused (the reader's C03); after a code commit changing line 3 and adding one below it,
    C01 is refused as diff=code and C02 (not yet changed) is refused; after the wording commit on the comment (now
    line 6), C02 holds, followed past the code commit's shift, while C03, a code line no commit changed, is still
    refused beside a words change in its file. The pass then records, the REVIEW in progress driven done. Every other
    `by` that is no done fix slice is still refused with its own line (an implementation slice, a fix slice not done,
    another phase's REVIEW, an id no slice has, none), a done fix slice still holds, and a read's record (kind read)
    cannot name the REVIEW."""
    p = Phase(base)
    (p.repo / "app.py").write_text("a\nb\nc\ne = 5\n# the totals are pasred last\n", encoding="utf-8")
    git(p.repo, "commit", "-qam", "feat: the phase's lines")
    head = git(p.repo, "rev-parse", "HEAD")
    p.findings("code-read.md", ("C01", "app.py:3"), ("C02", "app.py:5"), ("C03", "app.py:4"))
    files = [{"path": "topics/code-read.md", "head": head}]
    p.edit(p.pdir / "slices/P1.REVIEW/slice.json", status="in_progress")
    p.slice("P1.S8", "implementation")
    p.slice("P1.F1", "fix")
    rc, out = sik(p.repo, "slice", "new", "--phase", "P1", "--slice", "P1.F2", "--name", "F2", "--kind", "fix", "--order", "30")
    assert rc == 0, out
    rc, out = sik(p.repo, "phase", "new", "--phase", "P2", "--name", "other", "--objective", "other")
    assert rc == 0, out
    rest = [up("C01", "code-read.md", "fix", by="P1.F1"), up("C03", "code-read.md", "fix", by="P1.F1")]
    by_review = "is ruled fix by P1.REVIEW, but"
    p.record([up("C02", "code-read.md", "fix", by="P1.REVIEW"), *rest], files)
    rc, out = p.holds()
    check("R1: a finding ruled fix by the REVIEW with no commit after the read is refused (the line as read)",
          rc == 1 and f"C02 (topics/code-read.md) {by_review} no commit follows the read ({head[:12]}), so app.py:5 is as "
          "the reader read it" in out, out)
    rc, out = p.try_pass()
    check("... and review P1 --verdict pass is refused", rc != 0 and "review: pass" not in out, out)
    (p.repo / "app.py").write_text("a\nb\nc = 2\nd = 3\ne = 5\n# the totals are pasred last\n", encoding="utf-8")
    git(p.repo, "commit", "-qam", "fix: c")
    code = git(p.repo, "rev-parse", "HEAD")
    p.record([up("C01", "code-read.md", "fix", by="P1.REVIEW"), up("C02", "code-read.md", "fix", by="P1.REVIEW"), rest[1]], files)
    rc, out = p.holds()
    check("R1: a code change to the finding's lines ruled fix by the REVIEW is refused as diff=code",
          rc == 1 and f"C01 (topics/code-read.md) {by_review} the first commit after the read to change app.py:3, "
          f"{code[:12]}, is diff=code in it (tokens changed)" in out, out)
    check("R1: ... and a finding whose lines no commit changed yet is refused, the code commit's shift followed",
          f"C02 (topics/code-read.md) {by_review} no commit from the read ({head[:12]}) to the record's head ({code[:12]}) "
          "changes app.py:5" in out, out)
    (p.repo / "app.py").write_text("a\nb\nc = 2\nd = 3\ne = 5\n# the totals are parsed last\n", encoding="utf-8")
    git(p.repo, "commit", "-qam", "docs: the comment's typo")
    words = git(p.repo, "rev-parse", "HEAD")
    p.record([up("C02", "code-read.md", "fix", by="P1.REVIEW"), up("C03", "code-read.md", "fix", by="P1.REVIEW"), rest[0]], files)
    rc, out = p.holds()
    check("R1: a code line no commit changed, ruled fix by the REVIEW beside a words change in its file, is refused",
          rc == 1 and f"C03 (topics/code-read.md) {by_review} no commit from the read ({head[:12]}) to the record's head "
          f"({words[:12]}) changes app.py:4" in out and "C02 (topics/code-read.md)" not in out, out)
    p.record([up("C02", "code-read.md", "fix", by="P1.REVIEW"), *rest], files)
    rc, out = p.holds()
    check("R1: the wording commit on the finding's lines (diff=words, after a code commit in the file) holds by the REVIEW (in progress)",
          rc == 0 and "record: holds for P1 (R0-R1)" in out, out)
    rc, out = sik(p.repo, "review", "P1", "--verdict", "pass")
    review = json.loads((p.pdir / "slices/P1.REVIEW/slice.json").read_text(encoding="utf-8")).get("status")
    check("... and review P1 --verdict pass records the pass, the REVIEW done", rc == 0 and "review: pass" in out
          and review == "done", f"{out} (REVIEW {review})")
    p.edit(p.pdir / "phase.json", status="in_progress", review={"status": "pending"})
    p.edit(p.pdir / "slices/P1.REVIEW/slice.json", status="in_progress")
    name = "R1: C01 (topics/code-read.md) is ruled fix"
    done = [up("C02", "code-read.md", "fix", by="P1.F1"), up("C03", "code-read.md", "fix", by="P1.F1")]
    for by, line in (("P1.S8", f"{name} by P1.S8, a implementation slice: a fix slice fixes it, or P1.REVIEW for a fix made in place"),
                     ("P1.F2", f"{name} by P1.F2, which is todo, not done"),
                     ("P2.REVIEW", f"{name} by P2.REVIEW, which is no slice of P1"),
                     ("P1.F9", f"{name} by P1.F9, which is no slice of P1"),
                     (None, f"{name} with no by: name the fix slice of this phase that fixed it, or P1.REVIEW for a fix made in place")):
        p.record([up("C01", "code-read.md", "fix", **({"by": by} if by else {})), *done], files)
        rc, out = p.holds()
        check(f"R1: a fix ruling by {by or 'nobody'} is still refused with its line", rc == 1 and line in out, out)
    p.record([up("C01", "code-read.md", "fix", by="P1.F1"), *done], files)
    rc, out = p.holds()
    check("R1: a fix ruling by a done fix slice still holds", rc == 0 and "record: holds for P1 (R0-R1)" in out, out)
    rec = json.loads((p.pdir / "topics/review-record.json").read_text(encoding="utf-8"))
    rec.update(kind="read", rulings=[up("C02", "code-read.md", "fix", by="P1.REVIEW"), *rest])
    (p.pdir / "topics/review-record.json").write_text(json.dumps(rec), encoding="utf-8")
    rc, out = p.holds()
    check("R1: a read's record (kind read) cannot rule a fix by the REVIEW, the wording commit on its lines or not",
          rc == 1 and f"R1: C02 (topics/code-read.md) is ruled fix by P1.REVIEW, but a read's record (kind read) has no review to fix it in place: a fix slice fixes it" in out, out)


def case_beside(base):
    """An insertion at the edge of a finding's lines changes none of them; one between two of them does. The read sees
    app.py's phase lines as code at 3 (C01), a comment with a typo at 4 (C02) and two code lines at 5-6 (C03). Then a
    comment line is inserted above line 3, a code line below the comment, the wording commit fixes the comment, and a
    code line goes between lines 5 and 6. Ruled fix by P1.REVIEW: C01 is refused (no commit changed line 3: the comment
    above it is not its fix), C03 is refused as diff=code (the insertion between its lines), and C02 holds: the code
    line below it is not its first change, the wording commit is."""
    p = Phase(base)
    (p.repo / "app.py").write_text("a\nb\nreturn sum(xs) + 1\n# the totals are pasred last\nx = 1\ny = 2\n", encoding="utf-8")
    git(p.repo, "commit", "-qam", "feat: the phase's lines")
    head = git(p.repo, "rev-parse", "HEAD")
    p.findings("code-read.md", ("C01", "app.py:3"), ("C02", "app.py:4"), ("C03", "app.py:5-6"))
    files = [{"path": "topics/code-read.md", "head": head}]
    p.edit(p.pdir / "slices/P1.REVIEW/slice.json", status="in_progress")
    p.slice("P1.F1", "fix")
    steps = (("a\nb\n# the sum of the items\nreturn sum(xs) + 1\n# the totals are pasred last\nx = 1\ny = 2\n", "docs: a comment above"),
             ("a\nb\n# the sum of the items\nreturn sum(xs) + 1\n# the totals are pasred last\nxs = list(xs)\nx = 1\ny = 2\n", "fix: a line below"),
             ("a\nb\n# the sum of the items\nreturn sum(xs) + 1\n# the totals are parsed last\nxs = list(xs)\nx = 1\ny = 2\n", "docs: the typo"),
             ("a\nb\n# the sum of the items\nreturn sum(xs) + 1\n# the totals are parsed last\nxs = list(xs)\nx = 1\nz = 0\ny = 2\n", "fix: between"))
    for text, msg in steps:
        (p.repo / "app.py").write_text(text, encoding="utf-8")
        git(p.repo, "commit", "-qam", msg)
    tip = git(p.repo, "rev-parse", "HEAD")
    by_review = "is ruled fix by P1.REVIEW, but"
    p.record([up(c, "code-read.md", "fix", by="P1.REVIEW") for c in ("C01", "C02", "C03")], files)
    rc, out = p.holds()
    check("R1: a comment inserted above an unchanged code finding is not its fix in place (refused)",
          rc == 1 and f"C01 (topics/code-read.md) {by_review} no commit from the read ({head[:12]}) to the record's head "
          f"({tip[:12]}) changes app.py:3" in out, out)
    check("R1: a code line inserted between a finding's two lines is its first change, refused as diff=code",
          f"C03 (topics/code-read.md) {by_review} the first commit after the read to change app.py:5-6, {tip[:12]}, is "
          "diff=code" in out, out)
    check("R1: a code line inserted below a words finding is not its first change: the wording commit on it holds",
          "C02 (topics/code-read.md)" not in out, out)
    p.record([up("C01", "code-read.md", "fix", by="P1.F1"), up("C02", "code-read.md", "fix", by="P1.REVIEW"),
              up("C03", "code-read.md", "fix", by="P1.F1")], files)
    rc, out = p.holds()
    check("R1: ... and with the code findings by a done fix slice the record holds", rc == 0 and "record: holds for P1 (R0-R1)" in out, out)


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
    check("own_diff_at and diff_patch_id refuse a head that is no hex sha, writing nothing",
          wg.own_diff_at(rng, f"--output={out_file}") is None and wg.diff_patch_id(p.repo, f"--output={out_file}", tip) is None
          and not out_file.exists())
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
        for name, fn in (("gone", case_gone), ("out-of-model", case_out_of_model), ("in-place", case_in_place), ("beside", case_beside),
                         ("clean-merge", case_clean_merge), ("whitespace", case_whitespace),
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
