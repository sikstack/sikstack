#!/usr/bin/env python3
"""The review's rounds converge (0.38.0): the pass record's rules R5-R7 (scripts/wf_record.py), each through
`review P1 --verdict pass` in a scratch repo made with `sikstack init` (nothing leaves this machine).

- R5, out of model: an upheld changed-line finding ruled `out-of-model`, quoting a done plan's `Threat model:` line that
  names no visitor, passes; the same ruling with a line no plan holds, on a line naming visitor, on a rejected finding
  or with actors outside the vocabulary is refused, each naming R5; the line binds to the finding: (a) another
  surface's line, (b) a path another done line marks visitor, (e) a folder not holding the path and (f) a finding with
  no placeable evidence path are refused, (d) the finding's own file and (e) a folder holding it (with or without the
  slash) pass; on a multi-repo host the excuse is host-relative: a repo-relative `src/` line does not excuse a
  `platform/src/app.py` finding, `platform/src/` does; the visitor scan matches both forms, so a `src/: visitor` or
  `platform/src/: visitor` line blocks it (fail closed, with one nested repo or two);
- R6, a second return shrinks: a closing read's finding of a class the first read upheld, in the lines the fix added,
  ruled fix with change: add (or no change) is refused naming R6; change: shrink passes; a new class there, and the
  class outside the fix's lines, pass; with two reads an upheld ruling with no class is refused; reads are placed by
  their heads: (a) listed newest first, (b) a class differing in case or spacing, (g) a `full` read are still found,
  (c) a read naming no head and (a2) two reads at diverging heads are refused, the refusal naming the read off the
  tip's line, (a3) an amended read and a read of the tip too, with no remedy that keeps the amended read's classes,
  (a4) two reads on branches both merged into the tip, naming no read off it; (f) the refusal offers decision only on
  a required gate; R6 bounds only the reads the record lists (the earlier read left out, the return passes);
- R7, a mid-review feature gets one full read: an implementation slice created after the review slice started is
  refused by name with no read marked `full`, passes with one at the tip, and (e) still passes when no commit follows
  its finish; a fix slice created after is never named;
- unchanged: a phase stamped before 0.38.0 (pass_record 1) with two reads, no class and a mid-review feature passes.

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

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
FAILS = []
ENV = {}

MODEL = "Threat model: app.py: agent, operator; out: a hand-edited record"
VISITOR = "Threat model: app.py: visitor, team; out: none"
PLAN = "# plan\n\n## Claims and contracts\n\n- {model}\n- Unchanged: none -- a toy\n"
RESULT = "# result\n\n- claims: the toy line holds (run: cat app.py -> c)\n"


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
    """A scratch repo whose P1 (gate waived) adds `c` as app.py's line 3 on top of a, b."""

    def __init__(self, base: Path, stamp=None, gated=False):
        self.repo = base
        base.mkdir(parents=True)
        git(base, "init", "-q", "-b", "main")
        (base / "app.py").write_text("a\nb\n", encoding="utf-8")
        git(base, "add", "-A")
        git(base, "commit", "-qm", "chore: base")
        steps = (("init",), ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy"),
                 ("gate", "P1", "require") if gated else ("gate", "P1", "waive", "--note", "toy"), ("slice", "status", "P1.DECOMP", "done"))
        for args in steps:
            rc, out = sik(base, *args)
            assert rc == 0, (args, out)
        self.pdir = base / ".sikstack/works/phases/active/P1"
        if stamp is not None:
            self.edit(self.pdir / "phase.json", pass_record=stamp)
        self.commit_line("c", "feat: c")

    def edit(self, path, **keys):
        data = json.loads(path.read_text(encoding="utf-8"))
        data.update(keys)
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def commit_line(self, text, msg):
        with open(self.repo / "app.py", "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
        git(self.repo, "commit", "-qam", msg)
        return git(self.repo, "rev-parse", "HEAD")

    def slice(self, sid, kind, plan=None, result=RESULT, **times):
        rc, out = sik(self.repo, "slice", "new", "--phase", "P1", "--slice", sid, "--name", sid, "--kind", kind, "--order", "20")
        assert rc == 0, out
        sdir = self.pdir / "slices" / sid
        (sdir / "plan.md").write_text(plan or PLAN.format(model="Claim: c is line 3."), encoding="utf-8")
        (sdir / "result.md").write_text(result, encoding="utf-8")
        rc, out = sik(self.repo, "slice", "status", sid, "done")
        assert rc == 0, out
        if times:
            self.edit(sdir / "slice.json", **times)

    def findings(self, name, *items):
        """A findings file: each item (id, path:line)."""
        (self.pdir / "topics").mkdir(parents=True, exist_ok=True)
        text = "".join(f"### {cid} · failure paths · major · confirmed\n\n**Evidence.** `{ev}`\n\n" for cid, ev in items)
        (self.pdir / "topics" / name).write_text(text, encoding="utf-8")

    def record(self, files, rulings):
        rec = {"kind": "review", "heads": {"host": git(self.repo, "rev-parse", "HEAD")},
               "code_reader": {"files": [dict(f, repo="host") if isinstance(f, dict) else f for f in files]}, "rulings": rulings,
               "surfaces": [], "unchanged": [], "claims": []}
        (self.pdir / "topics" / "review-record.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")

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


def refused(rc, out, *lines):
    return rc == 1 and all(line in out for line in lines)


def case_out_of_model(base):
    p = Phase(base)
    p.slice("P1.S1", "implementation", PLAN.format(model=MODEL) + f"- {VISITOR.replace('app.py', 'web/page.tsx')}\n")
    head = git(p.repo, "rev-parse", "HEAD")
    p.findings("code-read.md", ("C01", "app.py:3"))
    files = [{"path": "topics/code-read.md", "head": head}]
    p.record(files, [up("C01", "code-read.md", "out-of-model", model=f"- `{MODEL}`")])
    rc, out = p.try_pass()
    check("R5: an upheld changed-line finding ruled out-of-model, quoting a done plan's Threat model line (agent, "
          "operator), passes", rc == 0 and "review: pass" in out, out)
    p.record(files, [up("C01", "code-read.md", "out-of-model", model="Threat model: app.py: agent; out: a hand-edited record")])
    rc, out = p.try_pass()
    check("R5: a model line no done plan holds is refused, naming R5",
          refused(rc, out, "R5: C01 (topics/code-read.md) is ruled out-of-model on", "a line no done implementation or fix plan's"), out)
    p.record(files, [up("C01", "code-read.md", "out-of-model", model=VISITOR.replace("app.py", "web/page.tsx"))])
    rc, out = p.try_pass()
    check("R5: a model naming visitor is refused: an anonymous visitor's bypass is always fixed",
          refused(rc, out, "R5: C01 (topics/code-read.md) is ruled out-of-model on a surface whose model names visitor"), out)
    p.record(files, [{"file": "topics/code-read.md", "id": "C01", "ruling": "rejected", "why": "not reproduced",
                      "outcome": "out-of-model", "model": MODEL}])
    rc, out = p.try_pass()
    check("R5: a rejected finding ruled out-of-model is refused",
          refused(rc, out, "R5: C01 (topics/code-read.md) is ruled out-of-model but not upheld"), out)
    p.record(files, [up("C01", "code-read.md", "out-of-model")])
    rc, out = p.try_pass()
    check("R5: out-of-model with no model is refused", refused(rc, out, "R5: C01 (topics/code-read.md) is ruled out-of-model with no model"), out)
    (p.pdir / "slices/P1.S1/plan.md").write_text(PLAN.format(model="Threat model: app.py: anyone; out: none"), encoding="utf-8")
    p.record(files, [up("C01", "code-read.md", "out-of-model", model="Threat model: app.py: anyone; out: none")])
    rc, out = p.try_pass()
    check("R5: a model whose actors are outside agent | operator | team | visitor | main is refused",
          refused(rc, out, "R5: C01 (topics/code-read.md): the model", "names actors outside agent | operator | team | visitor | main"), out)


def case_model_binding(base):
    """R5 binds the quoted line to the finding: its surface (a repo file or folder) holds the finding's evidence path,
    and no done plan's line covering that path names visitor."""
    p = Phase(base)
    for rel in ("src/app.py", "srcx/app.py"):
        (p.repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (p.repo / rel).write_text("a\nb\nc\n", encoding="utf-8")
    git(p.repo, "add", "-A")
    git(p.repo, "commit", "-qm", "feat: src")
    lines = {"app": MODEL, "server": "Threat model: server.py: agent; out: none", "web": "Threat model: web/: agent; out: none",
             "src/": "Threat model: src/: agent; out: none", "src": "Threat model: src: operator; out: none"}
    p.slice("P1.S1", "implementation", PLAN.format(model=MODEL) + "".join(f"- {v}\n" for k, v in lines.items() if k != "app"))
    head = git(p.repo, "rev-parse", "HEAD")
    finds = (("C01", "app.py:3"), ("C02", "src/app.py:3"), ("C03", "srcx/app.py:3"), ("C04", "the record as a whole"))
    p.findings("code-read.md", *finds)
    files = [{"path": "topics/code-read.md", "head": head}]

    def attempt(cid, model):
        p.record(files, [up(c, "code-read.md", "out-of-model", model=model) if c == cid else
                         {"file": "topics/code-read.md", "id": c, "ruling": "rejected", "why": "not reproduced"} for c, _ in finds])
        return p.try_pass()

    def passes(name, cid, model):
        rc, out = attempt(cid, model)
        check(name, rc == 0 and "review: pass" in out, out)

    def unbound(name, cid, model, *lines_):
        rc, out = attempt(cid, model)
        check(name, refused(rc, out, f"R5: {cid} (topics/code-read.md) is ruled out-of-model", *lines_), out)

    unbound("R5 (a): an app.py finding quoting server.py's line is refused", "C01", lines["server"], "whose surface server.py does not hold app.py")
    unbound("R5 (a): an app.py finding quoting web/'s line is refused", "C01", lines["web"], "whose surface web does not hold app.py")
    passes("R5 (d): app.py: agent, operator on an app.py:3 finding, no visitor line covering app.py, passes", "C01", MODEL)
    passes("R5 (e): a folder surface src/ covering src/app.py:3 passes", "C02", lines["src/"])
    passes("R5 (e): the folder surface src (no slash) covering src/app.py:3 passes", "C02", lines["src"])
    unbound("R5 (e): srcx/app.py:3 quoting src/'s line is refused", "C03", lines["src/"], "whose surface src does not hold srcx/app.py")
    unbound("R5 (f): an out-of-model finding with no placeable evidence path is refused", "C04", MODEL, "no placeable evidence path")
    p.slice("P1.S2", "fix", PLAN.format(model=VISITOR) + "- Threat model: src/: visitor; out: none\n")
    unbound("R5 (b): an app.py line without visitor, while another done plan's line for app.py names visitor, is refused",
            "C01", MODEL, f"{_norm(VISITOR)!r} covers app.py and names visitor")
    unbound("R5 (b): a src line without visitor, while another done plan's line for the folder src/ names visitor, is refused",
            "C02", lines["src"], "'threat model: src/: visitor; out: none' covers src/app.py and names visitor")
    rc, out = attempt("C01", VISITOR)
    check("R5 (c): quoting a line that names visitor is refused (stays)",
          refused(rc, out, "R5: C01 (topics/code-read.md) is ruled out-of-model on a surface whose model names visitor"), out)


def nested_host(base, names):
    """A host with nested repos `names` registered by `repo add`, each adding `c` as src/app.py's line 3; P1 (gate
    waived) with an implementation slice whose plan holds a repo-relative `src/` line and the host-relative
    `platform/src/` line; a finding at platform/src/app.py:3. Returns (phase, attempt(model) -> (rc, out))."""
    host = base / "host"
    host.mkdir(parents=True)
    git(host, "init", "-q", "-b", "main")
    git(host, "commit", "-q", "--allow-empty", "-m", "chore: start")
    for name in names:
        (host / name / "src").mkdir(parents=True)
        git(host / name, "init", "-q", "-b", "main")
        (host / name / "src" / "app.py").write_text("a\nb\n", encoding="utf-8")
        git(host / name, "add", "-A")
        git(host / name, "commit", "-qm", "chore: base")
    for args in (("init",), *(("repo", "add", name) for name in names), ("init",),
                 ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy"), ("gate", "P1", "waive", "--note", "toy"),
                 ("slice", "status", "P1.DECOMP", "done")):
        rc, out = sik(host, *args)
        assert rc == 0, (args, out)
    heads = {}
    for name in names:
        with open(host / name / "src" / "app.py", "a", encoding="utf-8") as fh:
            fh.write("c\n")
        git(host / name, "commit", "-qam", "feat: c")
        heads[name] = git(host / name, "rev-parse", "HEAD")
    p = Phase.__new__(Phase)
    p.repo, p.pdir = host, host / ".sikstack/works/phases/active/P1"
    p.slice("P1.S1", "implementation", PLAN.format(model=REPO_REL) + f"- {HOST_REL}\n")
    p.findings("code-read-platform.md", ("C01", "platform/src/app.py:3"))
    files = [{"path": "topics/code-read-platform.md", "repo": "platform", "head": heads["platform"]}]

    def attempt(model):
        rec = {"kind": "review", "heads": heads, "code_reader": {"files": files},
               "rulings": [up("C01", "code-read-platform.md", "out-of-model", model=model)], "surfaces": [], "unchanged": [], "claims": []}
        (p.pdir / "topics" / "review-record.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
        return p.try_pass()

    return p, attempt


REPO_REL = "Threat model: src/: agent, operator; out: a hand-edited record"
HOST_REL = "Threat model: platform/src/: agent; out: none"


def case_multi_repo(base):
    """R5 on a multi-repo host: a finding's path is host-relative (`platform/src/app.py`). The excuse binds only a
    host-relative surface (`platform/src/`); the visitor scan matches both forms, so a repo-relative `src/: visitor`
    line (any repo's: the engine cannot tell whose) blocks it too -- fail closed."""
    p, attempt = nested_host(base, ("platform", "vocky"))
    rc, out = attempt(REPO_REL)
    check("R5 (multi-repo a): a repo-relative src/ line on a platform/src/app.py finding is refused: the surface is "
          "host-relative there", refused(rc, out, "R5: C01 (topics/code-read-platform.md) is ruled out-of-model",
                                         "whose surface src does not hold platform/src/app.py"), out)
    rc, out = attempt(HOST_REL)
    check("R5 (multi-repo b): the host-relative platform/src/ line on platform/src/app.py passes",
          rc == 0 and "review: pass" in out, out)
    p.slice("P1.S2", "fix", PLAN.format(model="Threat model: src/: visitor; out: none"))
    rc, out = attempt(HOST_REL)
    check("R5 (multi-repo a2): a repo-relative src/: visitor line, even one meant for another repo, blocks "
          "platform/src/'s ruling (the visitor scan matches both path forms: fail closed)",
          refused(rc, out, "'threat model: src/: visitor; out: none' covers platform/src/app.py and names visitor"), out)
    p.slice("P1.S3", "fix", PLAN.format(model="Threat model: platform/src/: visitor; out: none"))
    rc, out = attempt(HOST_REL)
    check("R5 (multi-repo d): a host-relative platform/src/: visitor line still refuses",
          refused(rc, out, "'threat model: platform/src/: visitor; out: none' covers platform/src/app.py and names visitor"), out)


def case_one_nested(base):
    """R5 on a host with one nested repo: a plan's repo-relative `src/: visitor` line blocks an out-of-model ruling on
    platform/src/app.py that quotes `platform/src/: agent` (closing run 2's probe_b); a repo-relative non-visitor line
    still excuses nothing."""
    p, attempt = nested_host(base, ("platform",))
    rc, out = attempt(REPO_REL)
    check("R5 (one nested repo c): a repo-relative src/ line (no visitor) still does not excuse platform/src/app.py",
          refused(rc, out, "R5: C01 (topics/code-read-platform.md) is ruled out-of-model",
                  "whose surface src does not hold platform/src/app.py"), out)
    p.slice("P1.S2", "fix", PLAN.format(model="Threat model: src/: visitor, agent; out: none"))
    rc, out = attempt(HOST_REL)
    check("R5 (one nested repo a): a repo-relative src/: visitor line blocks an out-of-model ruling on "
          "platform/src/app.py quoting platform/src/: agent",
          refused(rc, out, "R5: C01 (topics/code-read-platform.md) is ruled out-of-model",
                  "'threat model: src/: visitor, agent; out: none' covers platform/src/app.py and names visitor"), out)


def _norm(text):
    return " ".join(text.split()).lower()


def rounds(base, stamp=None, gated=False):
    """P1 with a first read at h1 (C01 at app.py:3, the c line), a fix F1 adding d at line 4 (h2), and a closing read
    at h2 whose C01 sits at app.py:4 (the fix's line) and C02 at app.py:3 (outside it)."""
    p = Phase(base, stamp, gated)
    h1 = git(p.repo, "rev-parse", "HEAD")
    p.slice("P1.F1", "fix")
    h2 = p.commit_line("d", "fix: d")
    p.slice("P1.F2", "fix")
    p.findings("code-read.md", ("C01", "app.py:3"))
    p.findings(f"code-read-{h2[:7]}.md", ("C01", "app.py:4"), ("C02", "app.py:3"))
    files = [{"path": "topics/code-read.md", "head": h1}, {"path": f"topics/code-read-{h2[:7]}.md", "head": h2}]
    return p, files, h2


def case_second_return(base):
    p, files, h2 = rounds(base)
    second = f"code-read-{h2[:7]}.md"
    first = up("C01", "code-read.md", "fix", by="P1.F1", **{"class": "guard"})
    outside = up("C02", second, "fix", by="P1.F2", change="add", run="cat app.py -> c", **{"class": "guard"})

    def attempt(ruling, others=(outside,)):
        p.record(files, [first, ruling, *others])
        return p.try_pass()

    rc, out = attempt(up("C01", second, "fix", by="P1.F2", change="add", run="cat app.py -> d", **{"class": "guard"}))
    check("R6: a class back in the lines the last fix added, ruled fix with change: add, is refused naming the rule",
          refused(rc, out, f"R6: C01 (topics/{second}) is a second return of class 'guard' (upheld in topics/code-read.md)",
                  "app.py:4", "ruled fix with change: add: a class back a second time is fixed by a smaller promise"), out)
    check("R6: the same class outside the fix's lines (C02, app.py:3) is no second return", f"C02 (topics/{second})" not in out, out)
    rc, out = attempt(up("C01", second, "fix", by="P1.F2", **{"class": "guard"}))
    check("R6: a second return ruled fix with no change counts as add: refused",
          refused(rc, out, f"R6: C01 (topics/{second}) is a second return", "ruled fix with change: none"), out)
    rc, out = attempt(up("C01", second, "fix", by="P1.F2", change="shrink", **{"class": "guard"}))
    check("R6: the same second return with change: shrink passes", rc == 0 and "review: pass" in out, out)
    rc, out = attempt(up("C01", second, "fix", by="P1.F2", change="add", run="cat app.py -> d", **{"class": "parser"}))
    check("R6: a new class in the fix's lines passes as today", rc == 0 and "review: pass" in out, out)
    p.record([files[1]], [up("C01", second, "fix", by="P1.F2", change="add", run="cat app.py -> d", **{"class": "guard"}), outside])
    rc, out = p.try_pass()
    check("R6 bounds only the reads the record lists: the same return with the earlier read left out passes",
          rc == 0 and "review: pass" in out, out)
    rc, out = attempt(up("C01", second, "fix", by="P1.F2", change="shrink"))
    check("R6: on a phase stamped 0.38.0, a record of two reads refuses an upheld ruling with no class",
          refused(rc, out, f"R6: C01 (topics/{second}) is upheld with no class"), out)


def case_read_placement(base):
    """R6 places each read by its head, never by list order or spelling: (a) newest first, (b) class case and spacing,
    (c) a read with no head, (f) `decision` named only on a gated phase, (g) a `full` read's findings."""
    p, files, h2 = rounds(base)
    second = f"code-read-{h2[:7]}.md"
    found = f"R6: C01 (topics/{second}) is a second return of class"

    def back(cls_first, cls_back, files_=files):
        p.record(files_, [up("C01", "code-read.md", "fix", by="P1.F1", **{"class": cls_first}),
                          up("C01", second, "fix", by="P1.F2", change="add", run="cat app.py -> d", **{"class": cls_back}),
                          up("C02", second, "fix", by="P1.F2", change="add", run="cat app.py -> c", **{"class": "other"})])
        return p.try_pass()

    rc, out = back("guard", "guard", list(reversed(files)))
    check("R6 (a): the reads listed newest first: the second return is still found by their heads and refused",
          refused(rc, out, found, "app.py:4", "ruled fix with change: add"), out)
    for a, b in (("Guard", "guard"), ("guard  args", "guard args"), ("`guard`", "GUARD")):
        rc, out = back(a, b)
        check(f"R6 (b): class {a!r} then {b!r} is one class: the second return ruled add is refused",
              refused(rc, out, found), out)
    rc, out = back("guard", "guard")
    check("R6 (f): on a waived gate the refusal never offers decision (R1 refuses it there)",
          refused(rc, out, found) and "decision" not in out.split(found, 1)[1].split("\n", 1)[0], out)
    for label, head_less in (("a bare path", "topics/code-read.md"), ("{path, repo}", {"path": "topics/code-read.md"})):
        rc, out = back("guard", "guard", [head_less, files[1]])
        check(f"R6 (c): on a stamp-2 record of two reads, a read with no head ({label}) is refused naming R6, never "
              f"placed at the tip", refused(rc, out, "R6: topics/code-read.md names no head on a record of more than one read"), out)
    t0 = datetime.now(timezone.utc).astimezone() - timedelta(hours=2)
    p.edit(p.pdir / "slices/P1.REVIEW/slice.json", status="in_progress", started_at=iso(t0))
    p.slice("P1.S8", "implementation", created_at=iso(t0 + timedelta(minutes=10)))
    rc, out = back("guard", "guard", [files[0], dict(files[1], full="P1.S8")])
    check("R6 (g): a full read's finding of a class an earlier read upheld, in the lines added since the previous read, "
          "is a second return too: ruled add, refused", refused(rc, out, found) and "R7" not in out, out)


def case_diverged(base):
    """R6 (a2): two reads of one repo whose heads are not on one line of history are refused, naming both."""
    p = Phase(base)
    h1 = git(p.repo, "rev-parse", "HEAD")
    p.slice("P1.F1", "fix")
    git(p.repo, "checkout", "-q", "-b", "side")
    hs = p.commit_line("d", "fix: d")
    git(p.repo, "checkout", "-q", "main")
    git(p.repo, "cherry-pick", "-x", hs)  # -x: a distinct copy even within the same second
    hm = git(p.repo, "rev-parse", "HEAD")
    p.slice("P1.F2", "fix")
    p.findings("code-read.md", ("C01", "app.py:3"))
    p.findings(f"code-read-{hs[:7]}.md", ("C01", "app.py:4"))
    p.findings(f"code-read-{hm[:7]}.md", ("C01", "app.py:4"))
    files = [{"path": "topics/code-read.md", "head": h1}, {"path": f"topics/code-read-{hs[:7]}.md", "head": hs},
             {"path": f"topics/code-read-{hm[:7]}.md", "head": hm}]
    p.record(files, [up("C01", "code-read.md", "fix", by="P1.F1", **{"class": "guard"}),
                     up("C01", f"code-read-{hs[:7]}.md", "fix", by="P1.F1", change="shrink", **{"class": "guard"}),
                     up("C01", f"code-read-{hm[:7]}.md", "fix", by="P1.F2", change="add", run="cat app.py -> d",
                        **{"class": "guard"})])
    rc, out = p.try_pass()
    check("R6 (a2): two reads whose heads diverge (a commit and its cherry-picked copy) are refused, naming both",
          refused(rc, out, f"R6: topics/code-read-{hs[:7]}.md (head {hs[:7]}) and topics/code-read-{hm[:7]}.md "
                           f"(head {hm[:7]}) read host at heads not on one line of history"), out)
    check("R6 (a2): the refusal names the side branch's read as the one off the tip's line",
          f"topics/code-read-{hs[:7]}.md is off the tip's line" in out and f"code-read-{hm[:7]}.md is off" not in out, out)


def case_merged(base):
    """R6 (a4): two reads on parallel branches both merged into the tip: refused, naming no read as off the tip's line."""
    p = Phase(base)
    p.slice("P1.F1", "fix")
    git(p.repo, "checkout", "-q", "-b", "side")
    hs = p.commit_line("d", "fix: d")
    git(p.repo, "checkout", "-q", "main")
    (p.repo / "other.py").write_text("x\n", encoding="utf-8")
    git(p.repo, "add", "other.py")
    git(p.repo, "commit", "-qm", "fix: x")
    hm = git(p.repo, "rev-parse", "HEAD")
    git(p.repo, "merge", "-q", "--no-edit", "side")
    p.slice("P1.F2", "fix")
    p.findings(f"code-read-{hs[:7]}.md", ("C01", "app.py:4"))
    p.findings(f"code-read-{hm[:7]}.md", ("C01", "other.py:1"))
    p.record([{"path": f"topics/code-read-{hs[:7]}.md", "head": hs}, {"path": f"topics/code-read-{hm[:7]}.md", "head": hm}],
             [up("C01", f"code-read-{hs[:7]}.md", "fix", by="P1.F1", **{"class": "guard"}),
              up("C01", f"code-read-{hm[:7]}.md", "fix", by="P1.F2", **{"class": "parser"})])
    rc, out = p.try_pass()
    check("R6 (a4): two reads on branches both merged into the tip are refused, naming no read off the tip's line and "
          "no rewrite",
          refused(rc, out, f"R6: topics/code-read-{hs[:7]}.md (head {hs[:7]}) and topics/code-read-{hm[:7]}.md "
                           f"(head {hm[:7]}) read host at heads not on one line of history")
          and not any(w in out for w in ("off the tip's line", "both are", "history rewrite", "stop counting")), out)


def case_amended(base):
    """R6 (a3): a read whose commit was since amended is refused; the remedy is a new read of the tip, never a copy."""
    p = Phase(base)
    p.slice("P1.F1", "fix")
    h_old = p.commit_line("d", "fix: d")
    with open(p.repo / "app.py", "a", encoding="utf-8") as fh:
        fh.write("e\n")
    git(p.repo, "commit", "-qa", "--amend", "--no-edit")
    h_new = git(p.repo, "rev-parse", "HEAD")
    old, new = f"code-read-{h_old[:7]}.md", f"code-read-{h_new[:7]}.md"
    p.findings(old, ("C01", "app.py:4"))
    p.findings(new, ("C01", "app.py:5"))
    p.record([{"path": f"topics/{old}", "head": h_old}, {"path": f"topics/{new}", "head": h_new}],
             [up("C01", old, "fix", by="P1.F1", **{"class": "guard"}),
              up("C01", new, "fix", by="P1.F1", change="add", run="cat app.py -> e", **{"class": "guard"})])
    rc, out = p.try_pass()
    check("R6 (a3): a read whose commit was amended and a read of the tip diverge: refused, naming the amended read as "
          "off the tip's line, saying a rewrite resets R6, and offering no remedy that keeps its classes",
          refused(rc, out, f"R6: topics/{old} (head {h_old[:7]}) and topics/{new} (head {h_new[:7]}) read host at heads "
                           "not on one line of history", f"topics/{old} is off the tip's line",
                  "R6 compares reads on one line of history; a history rewrite during a review resets it (reads before "
                  "it stop counting)")
          and not any(w in out for w in ("rebased copy", "new read of the tip", "only on the tip's history")), out)


def case_gated(base):
    """R6 (f): on a phase whose gate is required, the refusal (`gate open` reads the record) offers decision."""
    p, files, h2 = rounds(base, gated=True)
    second = f"code-read-{h2[:7]}.md"
    p.record(files, [up("C01", "code-read.md", "fix", by="P1.F1", **{"class": "guard"}),
                     up("C01", second, "fix", by="P1.F2", change="add", run="cat app.py -> d", **{"class": "guard"}),
                     {"file": f"topics/{second}", "id": "C02", "ruling": "rejected", "why": "not reproduced"}])
    rc, out = p.try_pass("gate", "P1", "open", "--walkthrough", "toy")
    check("R6 (f): on a required gate the refusal offers decision", refused(rc, out, f"R6: C01 (topics/{second}) is a second "
          "return", "or rule it decision for the walkthrough"), out)


def case_full_read(base):
    p = Phase(base)
    now = datetime.now(timezone.utc).astimezone()
    t0 = now - timedelta(hours=2)
    p.edit(p.pdir / "slices/P1.REVIEW/slice.json", status="in_progress", started_at=iso(t0))
    p.slice("P1.S8", "implementation", created_at=iso(t0 + timedelta(minutes=10)), started_at=iso(t0 + timedelta(minutes=11)),
            completed_at=iso(t0 + timedelta(minutes=30)))
    head = p.commit_line("e", "feat: e")
    p.slice("P1.F1", "fix", created_at=iso(t0 + timedelta(minutes=40)))
    p.findings("code-read.md", ("C01", "app.py:3"))
    rej = [{"file": "topics/code-read.md", "id": "C01", "ruling": "rejected", "why": "not reproduced"}]
    p.record([{"path": "topics/code-read.md", "head": head}], rej)
    rc, out = p.try_pass()
    check("R7: an implementation slice created after the review started, with no read marked full, is refused naming it",
          refused(rc, out, "R7: P1.S8 is an implementation slice created after the review started") and "P1.F1" not in out, out)
    p.record([{"path": "topics/code-read.md", "head": head, "full": "P1.S8"}], rej)
    rc, out = p.try_pass()
    check("R7: one read at the tip marked full: P1.S8 passes; the fix slice created after is never named",
          rc == 0 and "review: pass" in out, out)
    p.edit(p.pdir / "slices/P1.S8/slice.json", completed_at=iso(now + timedelta(hours=1)))
    rc, out = p.try_pass()
    check("R7 (e): the full mark is what R7 reads: no product commit after the slice finished (set done again) passes",
          rc == 0 and "review: pass" in out, out)


def case_legacy(base):
    p, files, h2 = rounds(base, stamp=1)
    t0 = datetime.now(timezone.utc).astimezone() - timedelta(hours=2)
    p.edit(p.pdir / "slices/P1.REVIEW/slice.json", status="in_progress", started_at=iso(t0))
    p.slice("P1.S8", "implementation", created_at=iso(t0 + timedelta(minutes=10)))
    second = f"code-read-{h2[:7]}.md"
    p.record(files, [up("C01", "code-read.md", "fix", by="P1.F1"), up("C01", second, "fix", by="P1.F2"),
                     up("C02", second, "fix", by="P1.F2")])
    rc, out = p.try_pass()
    check("unchanged: a phase stamped before 0.38.0 (two reads, no class, a fix in the fix's lines, a mid-review "
          "feature with no full read) passes", rc == 0 and "review: pass" in out and "R6" not in out and "R7" not in out, out)


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="record-rounds-test-"))
    try:
        home = base / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                   CLAUDE_CONFIG_DIR=str(home / "claude"), PYTHONDONTWRITEBYTECODE="1")
        for name, fn in (("model", case_out_of_model), ("binding", case_model_binding), ("multi", case_multi_repo),
                         ("one-nested", case_one_nested), ("second", case_second_return),
                         ("placement", case_read_placement), ("diverged", case_diverged), ("amended", case_amended), ("merged", case_merged),
                         ("gated", case_gated),
                         ("full", case_full_read), ("legacy", case_legacy)):
            try:
                fn(base / name)
            except Exception as exc:  # noqa: BLE001 - a broken setup is a failed case, never a crash
                check(f"case {name} ran", False, repr(exc))
        return 1 if FAILS else 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
