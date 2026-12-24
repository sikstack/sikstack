#!/usr/bin/env python3
"""One round, run as written (skills/review-phase/reference/rounds.md) and the orchestrator's ladder
(skills/do-whole-phase/reference/review.md): the commands, read from those files, through the engine in a scratch repo
made with `sikstack init` (nothing leaves this machine).

- case round: the first read finds a major in code, a minor and a major in words only, the audit beside it another major
  and a minor, the cross-review a major the review's probe does not show (rejected) and a minor. Each is kept as the
  text says, from its own output folder: none replaces another. The record is refused while a finding of either is
  unruled, with no blind read too. The review cuts one fix slice
  per major (`--cut-by`, its plan.md in the ## Promise form, its route pinned), none for the minor, changing no product
  file, and hands back; `next` names *After the hand-back*. The orchestrator records `changes_requested` and runs each
  slice (a stand-in executor): the files its plan names are clean before it starts, and its files_changed alone are
  committed (a new name holding a space, a staged deletion). Every other dirty path is after each commit as it was
  before it, staged state and contents, and in no commit: the operator's and a slice's strays; a file a stray left
  dirty stops a later slice whose plan names it. The record, left at the read's head, is refused (R0) until the re-read
  writes it at the tip. The re-read's major, outside the fixes' lines, is cut as a shrink whose probe fails before it
  and passes after; the REVIEW then runs with no reader, writes the record at the tip, and it holds with the minor
  open. The accept stop; "fix them": one fix slice of the orchestrator's, the REVIEW with no reader, the accept asked
  again; the pass records.
- case audit_alone: the operator skipped the blind read: the audit's file alone is read, its major unruled refused.
- case carried, on a required and a waived gate: "fix 1 and 3, then accept". The words go in the changes_requested note;
  while a named fix is open the pass is refused, naming it, nothing written; after both, the record holding at the new
  tip with the unnamed minor and a new one open, the gate takes the words as said (or the pass's note does), with no
  second stop. Case carried_ends: a named fix that cannot be made leaves no pass, no cleared gate and the question asked
  again. Case drop: "drop 2, accept" passes with the words kept and no agenda made.
- case failed: a failed fix slice's result.md moved aside, so the card dispatches it from its plan.md again, never
  `slice finish`.
- case ladder: a notebook replacement's command; the re-plan commands (`phase rounds` prints `R1 -> DECOMP2 -> REVIEW`,
  no WAITING ON OPERATOR, check passes); the cannot-meet-its-intent stop (WAITING ON OPERATOR, stop_kind=decision, the
  four ways out in on_words, the phase still in_progress, the stop command committing nothing and moving no branch); a
  severe base problem filed on the linked agenda while the phase is in_progress (agenda-show lists it).

Every command and name the test uses is in its file, backticked, as RECIPE writes it, and no text keeps what only an
older flow needed (GONE), so the text and the run cannot drift. Each check prints PASS or
FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 90, or alone:

    python3 plugins/sikstack/tests/review_fix_split_test.py [<plugin folder>]
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
ADP = PLUGIN / "adapters/claude_code/adapter.py"  # by path, so run_smoke's --since maps an adapter change to Test 90
TEXTS = {"rounds": PLUGIN / "skills" / "review-phase" / "reference" / "rounds.md",
         "skill": PLUGIN / "skills" / "review-phase" / "SKILL.md",
         "review": PLUGIN / "skills" / "do-whole-phase" / "reference" / "review.md",
         "playbook": PLUGIN / "skills" / "do-whole-phase" / "playbooks" / "review.md",
         "fix": PLUGIN / "skills" / "do-whole-phase" / "playbooks" / "fix.md"}
WAYS = ("re-plan from this branch: <what it does>; restart from the base on a fresh branch, the old one kept: "
        "<what it does>; narrow the intent: <what it does>; drop the phase: <what it does>; recommended: <one>")
# Each command as its file writes it (backticked there): (file, text).
RECIPE = {
    # The review: a class cut and planned.
    "new": ("rounds", 'sikstack slice new --phase <P> --slice <P>.F<n> --name "<class>" --kind fix --risk <risk> --cut-by <P>.REVIEW'),
    "route": ("rounds", "sikstack-adapter route <P>.F<n>"),
    # After the hand-back, the orchestrator's: each fix slice.
    "after": ("rounds", "**After the hand-back**"),
    "clean": ("rounds", "git status --porcelain -- <the files its plan names>"),
    "clean_extra": ("fix", "git status --porcelain -- <file>"),
    "stage_new": ("rounds", "git add -- <the new ones>"),
    "commit": ("rounds", "git commit -- <its files>"),
    "aside": ("rounds", "mv <its slice folder>/result.md <its slice folder>/result-failed-<n>.md"),
    "finish": ("rounds", "sikstack slice finish <id>"),
    # The re-read, the shrink, the accept question.
    "reader": ("skill", "sikstack-adapter route --code --phase <P>"),
    "review_route": ("review", "sikstack-adapter route <P>.REVIEW"),  # the audit's model and effort too
    "keep": ("skill", "sikstack-adapter keep-read <file> <phase folder>"),
    "audit_tag": ("skill", "-audit"),
    "cross_tag": ("skill", "-cross"),
    "scope": ("rounds", "sikstack phase scope <P> --base <h> --head <head> [--repo <name>]"),
    "read_name": ("skill", "<tmp>/code-read-<sha7>.md"),
    "record": ("skill", "check --no-rebuild --record <P>"),
    "shrink": ("rounds", "shrink: <what it removes on purpose>"),
    "accept": ("rounds", 'sikstack slice status <P>.REVIEW pending --stop-kind decision --on-words "fix them: each fix and its '
                         'check, then ask again; fix some, then accept: the same, then your words are the accept, unless a fix '
                         'fails or a blocker or major turns up; drop some: neither fixed nor filed; accept: the other minors '
                         'filed, the pass, close"'),
    "fix_them": ("rounds", 'sikstack review <P> --verdict changes_requested --note "operator-reported: <what>"'),
    # An answer that also accepts: its words become the accept after the fixes.
    "carried_open": ("rounds", 'sikstack gate <P> open --walkthrough "<what was fixed, as checked>"'),
    "carried_clear": ("rounds", 'sikstack gate <P> clear --words "<their literal words>"'),
    "carried_pass": ("rounds", 'sikstack review <P> --verdict pass --note "operator: <their literal words>"'),
    "carried_ends": ("rounds", "**What ends it**"),
    "drop": ("rounds", '**"Drop 2, accept":**'),
    "drop_slice": ("rounds", 'sikstack slice status <id> dropped --note "<why>"'),
    # The notebook replacements.
    "notes_named": ("playbook", "## Notebook replacements"),
    "notes_applied": ("review", "## Notebook replacements"),
    "notes": ("playbook", 'sikstack section <P> "<section>" --replace "<text>"'),
    # The orchestrator's ladder.
    "replan": ("review", 'sikstack review <P> --verdict changes_requested --reviewer sikstack:slice-executor --note "re-plan: <finding>"'),
    "spike": ("review", 'sikstack slice new --phase <P> --slice <P>.R<n> --name "<spike>" --kind research --risk high'),
    "decomp2": ("review", 'sikstack slice new --phase <P> --slice <P>.DECOMP2 --name "re-plan" --kind decomposition'),
    "stop": ("review", f'sikstack slice status <P>.REVIEW pending --stop-kind decision --on-words "{WAYS}"'),
    "file": ("review", 'sikstack agenda-item add <A> --kind issue --author agent:<model> --source phase:<P> --body "<the problem and its run>"'),
}
# What only an older flow needed (the review's own dispatch of a fix, a wording fix made in place, a second round):
# no text keeps it.
OLD = ("fix.patch", "cmp -s", "fixed_in_review", "commit-tree", "write-tree", "in place:", "Must fix", "Suggested",
       "suggestion", "closing run", "third patch")
GONE = {"rounds": ("slice-executor", *OLD), "skill": ("you dispatch", *OLD), "review": OLD,
        "playbook": ("slice-executor", *OLD), "fix": OLD}
FAILS = []
ENV = {}
APP = "".join(f"line{i} = {i}\n" for i in range(1, 9))
UTIL = "def total():\n    return 1 + 2\n"
CONF = "mode = a\n"  # the file the operator has a staged edit in


def fill(key, subs):
    """A recipe name with its placeholders filled: one left unfilled (a new one, say a sha) is a setup failure."""
    out = RECIPE[key][1]
    for ph, val in subs.items():
        out = out.replace(ph, val)
    assert "<" not in out and ">" not in out, (key, out)
    return out


def check(name, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond else f" -- {detail}"))
    if not cond:
        FAILS.append(name)


def proc(cwd, argv):
    p = subprocess.run(argv, cwd=str(cwd), capture_output=True, text=True, env=ENV)
    return p.returncode, (p.stdout + p.stderr).strip(), p.stdout


def git(cwd, *args):
    rc, out, stdout = proc(cwd, ["git", *args])
    if rc != 0:
        raise RuntimeError(f"git {' '.join(args)} in {cwd}: {out}")
    return stdout.strip()


def sik(cwd, *args):
    rc, out, _ = proc(cwd, [sys.executable, str(ENG), *args])
    return rc, out


def run(cwd, key, subs=None, extra=()):
    """One recipe command, its placeholders filled from `subs` (each a list of words or one word), run in `cwd`."""
    subs, words, cmd = subs or {}, [], RECIPE[key][1]
    order = sorted(subs, key=len, reverse=True)  # <P>.F<n> before <P>
    marks = {f"@@{i}@@": subs[ph] for i, ph in enumerate(order)}
    for mark, ph in zip(marks, order):  # a placeholder may hold a space: mark it before the split
        cmd = cmd.replace(ph, mark)
    for tok in shlex.split(cmd):
        if isinstance(marks.get(tok), list):
            words.extend(marks[tok])
            continue
        for mark, val in marks.items():
            tok = tok.replace(mark, val) if isinstance(val, str) else tok
        words.append(tok)
    assert not any("<" in w for w in words), (key, words)
    head = {"sikstack": [sys.executable, str(ENG)], "sikstack-adapter": [sys.executable, str(ADP)]}
    argv = [*head[words[0]], *words[1:]] if words[0] in head else (
        [sys.executable, str(ENG), *words] if words[0] == "check" else words)
    rc, out, stdout = proc(cwd, [*argv, *extra])
    return rc, out, stdout.strip()


def commit(cwd, files, message):
    """rounds.md's `git commit -- <its files>`; the message goes before the `--`."""
    cmd = RECIPE["commit"][1]
    head, _, tail = cmd.partition(" -- ")
    assert (head, tail) == ("git commit", "<its files>"), cmd
    return proc(cwd, [*head.split(), "-q", "-m", message, "--", *files])


def edit(path: Path, old: str, new: str):
    text = path.read_text(encoding="utf-8")
    assert old in text, (path, old)
    path.write_text(text.replace(old, new), encoding="utf-8")


def finding_file(pdir: Path, name: str, items):
    body = "".join(f"### {cid} · failure paths · {sev} · confirmed\n\n**Evidence.** `{ev}`\n\n" for cid, sev, ev in items)
    (pdir / "topics" / name).write_text(body, encoding="utf-8")


def kept(repo: Path, pdir: Path, name: str, items):
    """One child's findings file and probe, written in an output folder of its own and kept by the skill's command."""
    tmp = Path(tempfile.mkdtemp(prefix="sikstack-read-"))
    (tmp / "topics").mkdir()
    finding_file(tmp, name, items)
    (tmp / "topics" / name).rename(tmp / name)
    (tmp / "topics").rmdir()
    (tmp / "repro").mkdir()
    (tmp / "repro/C01.py").write_text(f"print({name!r})\n", encoding="utf-8")
    rc, out, _ = run(repo, "keep", {"<file>": str(tmp / name), "<phase folder>": str(pdir)})
    probe = pdir / "topics/repro" / name[:-3] / "C01.py"
    check(f"{name.replace(name[10:17], '<sha7>')}: kept with its probe, replacing nothing, its folder gone",
          rc == 0 and "replaced=no" in out and not tmp.exists() and name in probe.read_text(encoding="utf-8"), out)


def ruled(name: str, cid: str, **keys):
    return {"file": f"topics/{name}", "id": cid, "ruling": "upheld", **keys}


def record(pdir: Path, head: str, rulings):
    """The review's own write of the record, whole."""
    rec = {"heads": {"host": head}, "rulings": rulings}
    (pdir / "topics" / "review-record.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")


def toy(repo: Path, files: dict, phase_edits, extra=()):
    """A scratch repo with a waived toy phase P1 whose one commit makes `phase_edits`; REVIEW in progress."""
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    for name, text in files.items():
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: base")
    for args in (("init",), ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy"),
                 ("gate", "P1", "waive", "--note", "toy"), ("slice", "status", "P1.DECOMP", "done"), *extra):
        rc, out = sik(repo, *args)
        assert rc == 0, (args, out)
    pdir = repo / ".sikstack/works/phases/active/P1"
    (pdir / "topics").mkdir(parents=True, exist_ok=True)
    for name, old, new in phase_edits:
        edit(repo / name, old, new)
    git(repo, "commit", "-qam", "feat: the phase's lines")
    rc, out = sik(repo, "slice", "start", "P1.REVIEW")
    assert rc == 0, out
    return pdir, git(repo, "rev-parse", "HEAD")


def dirty(repo, but=()):
    """Every changed, staged or untracked path outside `but`: its status (staged or not) and its contents."""
    rc, out, listed = proc(repo, ["git", "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames"])
    assert rc == 0, out
    return {e[3:]: (e[:2], (repo / e[3:]).read_text(encoding="utf-8") if (repo / e[3:]).is_file() else None)
            for e in listed.split("\0") if e and e[3:] not in but}


def plant_operator(repo):
    """The operator's own uncommitted work: a staged edit, an untracked file and an untracked folder."""
    edit(repo / "conf.txt", "mode = a", "mode = b")
    git(repo, "add", "--", "conf.txt")
    (repo / "my-notes.txt").write_text("mine\n", encoding="utf-8")
    (repo / "drafts").mkdir()
    (repo / "drafts/plan.txt").write_text("mine too\n", encoding="utf-8")


def cut(repo, pdir, sid, name, files, promise="", mine=False):
    """A class's fix slice, its plan.md in the ## Promise form, its route pinned: the review's, or (`mine`) the
    orchestrator's, the same command with no --cut-by."""
    subs = {"<P>.F<n>": sid, "<P>": "P1", "<class>": name, "<risk>": "low"}
    argv = shlex.split(fill("new", {k: v.replace(" ", "_") for k, v in subs.items()}))[1:]
    rc, out = sik(repo, *(argv[:argv.index("--cut-by")] if mine else argv))
    check(f"{sid}: slice new makes it (kind fix) while the review is in progress", rc == 0, out)
    sdir = pdir / "slices" / sid
    (sdir / "plan.md").write_text(f"# {name}\n\n## Promise\n\n{name} is fixed and nothing else changes.\n{promise}"
                                  f"run: python3 topics/repro/probe.py (fails at the read head)\n\nFiles: {files}.\n",
                                  encoding="utf-8")
    rc, out, routed = run(repo, "route", {"<P>.F<n>": sid})
    check(f"{sid}: sikstack-adapter route names the fix playbook",
          rc == 0 and "subagent_type=sikstack:slice-executor" in routed and "playbooks/fix.md" in routed, out)
    with (sdir / "plan.md").open("a", encoding="utf-8") as fh:
        fh.write("\n## Dispatch\n\n" + routed + "\n")
    return sdir


def run_fix(repo, pdir, sid, own, edits, new_files=None, before=None):
    """One fix slice as rounds.md's *After the hand-back* runs it, its executor stood in for: `before` its strays, then
    its edits and its result.md; every path outside `own` is as it was after the commit. Returns the commit."""
    check(f"{sid}: the files its plan names are clean before it starts",
          run(repo, "clean", {"<the files its plan names>": own}) == (0, "", ""))
    rc, out = sik(repo, "slice", "start", sid)
    check(f"{sid}: slice start after changes_requested", rc == 0, out)
    if before:
        before()
    for path, old, new in edits:
        edit(repo / path, old, new)
    for path, text in (new_files or {}).items():
        (repo / path).write_text(text, encoding="utf-8")
    (pdir / "slices" / sid / "result.md").write_text("- status: done\n- files_changed: " + ", ".join(own) + "\n", encoding="utf-8")
    left = dirty(repo, own)
    rc, out, _ = run(repo, "stage_new", {"<the new ones>": sorted(new_files)}) if new_files else (0, "", "")
    rc2, out2, _ = commit(repo, own, f"fix: {sid}")
    rc3, out3, _ = run(repo, "finish", {"<id>": sid})
    check(f"{sid}: commits its files whole and finishes, every other dirty path as it was, staged state and contents",
          0 == rc == rc2 == rc3 and dirty(repo) == left, (out + out2 + out3, left, dirty(repo)))
    return git(repo, "rev-parse", "HEAD")


def holds(repo):
    rc, out, _ = run(repo, "record", {"<P>": "P1"})
    return rc == 0 and "record: holds for P1" in out, out


def review_again(repo):
    rc, out = sik(repo, "slice", "start", "P1.REVIEW")
    check("the REVIEW again: slice start P1.REVIEW after the fixes", rc == 0, out)


def changes(repo):
    rc, out = sik(repo, "review", "P1", "--verdict", "changes_requested", "--reviewer", "sikstack:slice-executor", "--note", "toy")
    check("the orchestrator records changes_requested", rc == 0, out)


def case_round(base: Path):
    repo = base / "repo"
    pdir, h = toy(repo, {"app.py": APP, "util.py": UTIL, "conf.txt": CONF, "old.py": "x = 1\n"},
                  [("app.py", "line2 = 2\n", "line2 = parse(raw)\n"), ("app.py", "line5 = 5\n", "line5 = guess(raw)\n"),
                   ("app.py", "line7 = 7\n", "line7 = open(path).read()\n"),
                   ("app.py", "line8 = 8\n", "line8 = 8\n# the totals are pasred last\n")])
    # The review: a slice per blocker or major, none for the minor, no product file changed, its record not holding yet.
    first = fill("read_name", {"<tmp>/": "", "<sha7>": h[:7]})
    (pdir / "intent.md").write_text("# Intent\n\nModels: reader helium\n", encoding="utf-8")
    rc, out, routed = run(repo, "reader", {"<P>": "P1"})
    rc2, out2, own = run(repo, "review_route", {"<P>": "P1"})
    check("on a phase whose reader is helium the audit keeps the review's own model", rc == rc2 == 0
          and "model=helium" in routed.split() and "model=opus" in own.split() and "effort=high" in own.split(), out + out2)
    audit = first[:-3] + fill("audit_tag", {}) + ".md"
    kept(repo, pdir, first, (("C01", "major", "app.py:2"), ("C02", "minor", "app.py:7"), ("C03", "major", "app.py:9")))
    kept(repo, pdir, audit, (("C01", "major", "the real file's blank row prints 0"), ("C02", "minor", "`total` prints 3")))
    cross = first[:-3] + fill("cross_tag", {}) + ".md"
    kept(repo, pdir, cross, (("C01", "major", "app.py:5"), ("C02", "minor", "app.py:7")))
    check("the read's probe is still its own beside the audit's", first in (pdir / "topics/repro" / first[:-3] / "C01.py").read_text(encoding="utf-8"))
    own = {"P1.F1": ["app test.py", "app.py", "old.py"], "P1.F2": ["app.py"]}
    for sid, name in (("P1.F1", "parse fails open"), ("P1.F2", "the comment's typo")):
        sdir = cut(repo, pdir, sid, name, own[sid])
        check(f"{sid}: --cut-by records the review as slice.json's source",
              json.loads((sdir / "slice.json").read_text(encoding="utf-8")).get("source") == {"type": "review", "id": "P1.REVIEW"})
    rulings = [ruled(first, "C01", outcome="fix", by="P1.F1"), ruled(first, "C02"), ruled(first, "C03", outcome="fix", by="P1.F2")]
    record(pdir, h, rulings)
    ok, out = holds(repo)
    check("the record is refused while the audit's or the cross-review's findings are unruled",
          not ok and f"{audit}: C01, C02 unruled" in out and f"{cross}: C01, C02 unruled" in out, out)
    rulings += [ruled(audit, "C01", outcome="fix", by="P1.F1"), ruled(audit, "C02"),  # one class with the reader's C01
                ruled(cross, "C01", ruling="rejected", why="topics/repro/own/C01.py exits 0: line5 is guarded"), ruled(cross, "C02")]
    record(pdir, h, rulings)
    ok, out = holds(repo)
    check("the hand-back: HEAD and the tree are the read head's, the record waits on the two slices alone",
          git(repo, "rev-parse", "HEAD") == h and not dirty(repo) and not ok and "P1.F1, which is todo" in out
          and "P1.F2, which is todo" in out and "C02" not in out, (out, dirty(repo)))
    after = RECIPE["after"][1].strip("*")
    rc, out = sik(repo, "next")
    check(f"next names rounds.md's *{after}* for a todo fix slice beside the review", rc == 0 and f"*{after}*" in out, out)

    # After the hand-back, beside the operator's own uncommitted work and each slice's strays.
    changes(repo)
    plant_operator(repo)
    mine = dirty(repo)
    check("an operator's staged edit shows on a file checked before a fix touches it", bool(run(repo, "clean_extra", {"<file>": "conf.txt"})[2]))

    def strays():  # into the operator's own file and util.py, staged and not, a stray rename; the operator edits meanwhile
        edit(repo / "conf.txt", "mode = b", "mode = b\nstray = 1")
        (repo / "added.txt").write_text("mine, during the run\n", encoding="utf-8")
        edit(repo / "my-notes.txt", "mine", "mine, edited during the run")
        (repo / "stray_new.py").write_text("x = 1\n", encoding="utf-8")
        git(repo, "add", "--", "stray_new.py")
        git(repo, "mv", "util.py", "lib.py")
        git(repo, "rm", "-q", "old.py")  # its own, staged
    c1 = run_fix(repo, pdir, "P1.F1", own["P1.F1"], [("app.py", "parse(raw)\n", "parse(raw) or fail()\n")],
                 {"app test.py": "def test_parse():\n    assert True\n"}, strays)
    c2 = run_fix(repo, pdir, "P1.F2", own["P1.F2"], [("app.py", "pasred", "parsed")])
    shown = [set(git(repo, "show", "--name-only", "--format=", c).splitlines()) for c in (c1, c2)]
    check("one commit per class, holding only the files its fix names", [sorted(x) for x in shown] == [sorted(own["P1.F1"]), ["app.py"]]
          and set(mine) <= set(dirty(repo)), shown)
    check("a later fix slice whose plan names a file a stray left dirty stops before it starts",
          "util.py" in run(repo, "clean", {"<the files its plan names>": ["app.py", "util.py"]})[2])
    ok, out = holds(repo)
    check("the record left at the read's head is refused by R0 alone, which orders no read",
          not ok and out.count("R0:") == 1 and "read the tip" not in out and "R1:" not in out, out)

    # The re-read: the fixes' diff alone; a major outside their lines is cut as a shrink, its probe the plan's run.
    review_again(repo)
    rc, out, _ = run(repo, "scope", {"<P>": "P1", "<h>": h, "<head>": c2, " [--repo <name>]": ""})
    rc2, out2, _ = run(repo, "scope", {"<P>": "P1", "<h>": c1, "<head>": c2, " [--repo <name>]": ""})
    check("phase scope over the fixes says diff=code, and diff=words over the fix in words only",
          rc == rc2 == 0 and "diff=code" in out and "diff=words" in out2, out + out2)
    second = fill("read_name", {"<tmp>/": "", "<sha7>": c2[:7]})
    finding_file(pdir, second, (("C01", "major", "app.py:5"),))
    probe = pdir / "topics/repro" / second[:-3] / "C01.py"
    probe.parent.mkdir(parents=True)
    probe.write_text("import pathlib, sys\nsys.exit('guess(' in (pathlib.Path(sys.argv[1]) / 'app.py').read_text())\n", encoding="utf-8")
    probed = lambda: proc(pdir, [sys.executable, str(probe.relative_to(pdir)), str(repo)])[0]  # noqa: E731
    cut(repo, pdir, "P1.F3", "no guess", ["app.py"], fill("shrink", {"<what it removes on purpose>": "the guess at a bad value"}) + "\n")
    rulings.append(ruled(second, "C01", outcome="fix", by="P1.F3"))
    record(pdir, c2, rulings)
    ok, out = holds(repo)
    check("the re-read's major waits on the shrink, its run failing", not ok and "P1.F3, which is todo" in out and probed() == 1, out)
    changes(repo)
    c3 = run_fix(repo, pdir, "P1.F3", ["app.py"], [("app.py", "line5 = guess(raw)\n", "line5 = 5\n")])
    ok, out = holds(repo)
    check("after the shrink its run passes and the record is refused (R0) until the REVIEW writes it", probed() == 0 and not ok and "R0:" in out, out)
    review_again(repo)  # with no reader: no new findings file, the record at the tip
    record(pdir, c3, rulings)
    ok, out = holds(repo)
    check("the REVIEW with no reader writes the record at the tip: it holds, the minor open", ok, out)

    # The accept question, "fix them", and the accept asked again.
    def ask(label):
        rc, out, _ = run(repo, "accept", {"<P>": "P1"})
        rc2, out2 = sik(repo, "next")
        check(f"{label}: the accept stop is set and next waits on the operator", rc == rc2 == 0 and "WAITING ON OPERATOR" in out2, out + out2)
    ask("the accept question")
    rc, out, _ = run(repo, "fix_them", {"<P>": "P1", "<what>": "fix C02"})
    check('"fix them": changes_requested records on the operator\'s word', rc == 0, out)
    cut(repo, pdir, "P1.F4", "unclosed file", ["app.py"], mine=True)
    c4 = run_fix(repo, pdir, "P1.F4", ["app.py"], [("app.py", "open(path).read()", "read_closed(path)")])
    review_again(repo)
    record(pdir, c4, [dict(r, outcome="fix", by="P1.F4") if r["id"] == "C02" else r for r in rulings])
    ok, out = holds(repo)
    check('"fix them": the minor by the orchestrator\'s fix slice, the record holds at the new tip', ok, out)
    ask("asked again")
    rc, out = sik(repo, "review", "P1", "--verdict", "pass", "--reviewer", "sikstack:slice-executor", "--note", "toy")
    check("on the accept, review --verdict pass records", rc == 0 and "review: pass" in out, out)


MINORS = [("app.py", "line2 = 2\n", "line2 = parse(raw)\n"), ("app.py", "line5 = 5\n", "line5 = guess(raw)\n"),
          ("app.py", "line7 = 7\n", "line7 = open(path).read()\n")]


def reviewed(base: Path, name: str, gate: str):
    """A phase whose review would pass with three minors open, its accept question asked on a `gate` gate."""
    repo = base / name
    pdir, h = toy(repo, {"app.py": APP}, MINORS, [("gate", "P1", "require")] if gate == "required" else ())
    found = fill("read_name", {"<tmp>/": "", "<sha7>": h[:7]})
    finding_file(pdir, found, [(f"C0{n}", "minor", f"app.py:{line}") for n, line in ((1, 2), (2, 5), (3, 7))])
    rulings = [ruled(found, f"C0{n}") for n in (1, 2, 3)]
    record(pdir, h, rulings)
    if gate == "required":
        rc, out = sik(repo, "gate", "P1", "open", "--walkthrough", "open app.py; three minors: fix, drop or file each")
    else:
        rc, out, _ = run(repo, "accept", {"<P>": "P1"})
    assert rc == 0, out
    return repo, pdir, rulings


def phase_json(pdir: Path) -> dict:
    return json.loads((pdir / "phase.json").read_text(encoding="utf-8"))


def no_pass(repo, pdir, label, names, unnamed=()):
    """`review --verdict pass` is refused naming the open slices and both ways on, and writes nothing."""
    files = [pdir / "phase.json", repo / ".sikstack/works/events.jsonl"]
    before = [f.read_bytes() for f in files]
    rc, out = sik(repo, "review", "P1", "--verdict", "pass", "--note", "early")
    check(f"{label}: the pass is refused, naming the open slices and the ways on, nothing written",
          rc != 0 and all(f"{n} (" in out for n in names) and not any(n in out for n in unnamed) and "slice status <id> dropped --note" in out
          and "nothing was written" in out and [f.read_bytes() for f in files] == before, out)
    for more in ([], ["--dry-run"]):
        rc, out = sik(repo, "close", "P1", *more)
        check(f"{label}: close{' --dry-run' if more else ''} names the open slices first, never the gate or the pass, nothing written",
              rc != 0 and out.startswith("close P1: refused -- not every slice is finished: ") and all(f"{n} (" in out for n in names)
              and not any(n in out for n in unnamed) and "gate P1" not in out and "--verdict pass" not in out
              and [f.read_bytes() for f in files] == before, out)


def waits(repo):
    return "WAITING ON OPERATOR" in sik(repo, "next")[1]


def case_carried(base: Path):
    """"Fix 1 and 3, then accept" on each gate: the words wait in the note and are the accept only after both fixes."""
    words = "fix 1 and 3, then accept - it's fine"
    for gate in ("required", "waived"):
        repo, pdir, rulings = reviewed(base, f"carried-{gate}", gate)
        rc, out, _ = run(repo, "fix_them", {"<P>": "P1", "<what>": words})
        block = phase_json(pdir)
        check(f"carried, {gate}: their words go in the changes_requested note at once, no gate cleared",
              rc == 0 and block["review"] == dict(block["review"], status="changes_requested", note=f"operator-reported: {words}")
              and not block["acceptance"].get("cleared_at"), out)
        for sid, name in (("P1.F1", "parse fails open"), ("P1.F2", "unclosed file")):
            cut(repo, pdir, sid, name, ["app.py"], mine=True)
        no_pass(repo, pdir, f"carried, {gate}, both fixes to do", ["P1.F1", "P1.F2"], ["P1.REVIEW ("])
        run_fix(repo, pdir, "P1.F1", ["app.py"], [("app.py", "parse(raw)", "parse(raw) or 0")])
        no_pass(repo, pdir, f"carried, {gate}, one fix to do", ["P1.F2"], ["P1.F1"])
        tip = run_fix(repo, pdir, "P1.F2", ["app.py"], [("app.py", "open(path).read()", "read_closed(path)")])
        review_again(repo)
        by = {"C01": "P1.F1", "C03": "P1.F2"}
        # a new minor, found while checking: the record holds with it open, so it does not end the carried accept
        again = fill("read_name", {"<tmp>/": "", "<sha7>": tip[:7]})
        finding_file(pdir, again, [("C01", "minor", "app.py:2")])
        record(pdir, tip, [dict(r, outcome="fix", by=by[r["id"]]) if r["id"] in by else r for r in rulings] + [ruled(again, "C01")])
        ok, out = holds(repo)
        check(f"carried, {gate}: the record holds at the new tip, the unnamed minor and a new one open", ok, out)
        check(f"carried, {gate}: no stop was set between their words and the accept", not waits(repo))
        if gate == "required":
            rc, out, _ = run(repo, "carried_open", {"<P>": "P1", "<what was fixed, as checked>": "1 and 3, each run passes"})
            rc2, out2, _ = run(repo, "carried_clear", {"<P>": "P1", "<their literal words>": words})
            shown = sik(repo, "gate", "P1")[1]
            check("carried, required: gate open and clear in one step, the gate printing the words as said",
                  rc == rc2 == 0 and f"words={words}" in shown.splitlines() and not waits(repo), out + out2 + shown)
            rc, out = sik(repo, "review", "P1", "--verdict", "pass")
        else:
            rc, out, _ = run(repo, "carried_pass", {"<P>": "P1", "<their literal words>": words})
            check("carried, waived: the pass's note holds the words as said", phase_json(pdir)["review"].get("note") == f"operator: {words}")
        check(f"carried, {gate}: the pass records and check passes",
              rc == 0 and phase_json(pdir)["review"]["status"] == "pass" and sik(repo, "check")[0] == 0, out)


def case_carried_ends(base: Path):
    """A named fix that cannot be made ends it: following the text leaves no pass, no cleared gate, and a stop."""
    for gate in ("required", "waived"):
        repo, pdir, rulings = reviewed(base, f"ends-{gate}", gate)
        run(repo, "fix_them", {"<P>": "P1", "<what>": "fix 1, then accept"})
        cut(repo, pdir, "P1.F1", "parse fails open", ["app.py"], mine=True)
        rc, out, _ = run(repo, "drop_slice", {"<id>": "P1.F1", "<why>": "cannot be made as named: raw is not ours"})
        check(f"ends, {gate}: the fix that cannot be made ends dropped with its reason", rc == 0, out)
        review_again(repo)
        record(pdir, git(repo, "rev-parse", "HEAD"), rulings)
        if gate == "required":
            rc, out, _ = run(repo, "carried_open", {"<P>": "P1", "<what was fixed, as checked>": "1 cannot be made as named"})
        else:
            rc, out, _ = run(repo, "accept", {"<P>": "P1"})
        block = phase_json(pdir)
        check(f"ends, {gate}: the accept is asked again: next waits, no pass, no cleared gate",
              rc == 0 and waits(repo) and block["review"]["status"] == "changes_requested" and not block["acceptance"].get("cleared_at"), out)


def case_drop(base: Path):
    """"Drop 2, accept": neither fixed nor filed; their words are on the gate or in the pass's note."""
    words = "drop 2, accept"
    for gate in ("required", "waived"):
        repo, pdir, rulings = reviewed(base, f"drop-{gate}", gate)
        record(pdir, git(repo, "rev-parse", "HEAD"), [dict(r, outcome="drop") if r["id"] == "C02" else r for r in rulings])
        ok, out = holds(repo)
        check(f"drop, {gate}: the record holds with the minor ruled drop, or with no outcome", ok, out)
        if gate == "required":
            rc, out, _ = run(repo, "carried_clear", {"<P>": "P1", "<their literal words>": words})
            rc2, out2 = sik(repo, "review", "P1", "--verdict", "pass")
            said = phase_json(pdir)["acceptance"].get("words")
        else:
            rc, out, _ = run(repo, "carried_pass", {"<P>": "P1", "<their literal words>": words})
            rc2, out2, said = 0, "", phase_json(pdir)["review"].get("note", "")[len("operator: "):]
        check(f"drop, {gate}: the pass records with their words, and no agenda was made",
              rc == rc2 == 0 and said == words and not list((repo / ".sikstack/works").glob("agenda/*/agenda.json")), (out, out2, said))


def case_audit_alone(base: Path):
    """The operator skipped the blind read: the audit still runs, and its file alone is read."""
    repo = base / "alone"
    pdir, h = toy(repo, {"app.py": APP}, [("app.py", "line2 = 2\n", "line2 = parse(raw)\n")])
    audit = fill("read_name", {"<tmp>/": "", "<sha7>": h[:7]})[:-3] + fill("audit_tag", {}) + ".md"
    kept(repo, pdir, audit, (("C01", "major", "the real file's blank row prints 0"),))
    record(pdir, h, [])
    ok, out = holds(repo)
    check("with no blind read the record is refused while the audit's major is unruled", not ok and f"{audit}: C01 unruled" in out, out)
    record(pdir, h, [ruled(audit, "C01")])
    ok, out = holds(repo)
    check("... and while it is upheld with no fix", not ok and "R1: C01" in out and "upheld with no outcome" in out, out)


def case_failed(base: Path):
    """A failed fix slice: its result.md moved aside, so the card dispatches it from its plan.md again and never says
    slice finish."""
    repo = base / "failed"
    pdir, _h = toy(repo, {"app.py": APP}, [("app.py", "line2 = 2\n", "line2 = parse(raw)\n")])
    sdir = cut(repo, pdir, "P1.F1", "fix", ["app.py"])
    sik(repo, "review", "P1", "--verdict", "changes_requested", "--reviewer", "sikstack:slice-executor", "--note", "toy")
    rc, out = sik(repo, "slice", "start", "P1.F1")
    (sdir / "result.md").write_text("- status: done\n- files_changed: app.py\n", encoding="utf-8")
    _, before = sik(repo, "next", "--card")
    rc2, out2, _ = run(repo, "aside", {"<its slice folder>": str(sdir), "<n>": "1"})
    _, card = sik(repo, "next", "--card")
    check("failed: with its result.md moved aside the card dispatches it from plan.md, never slice finish",
          rc == 0 and rc2 == 0 and "slice finish P1.F1" in before and (sdir / "result-failed-1.md").is_file()
          and "dispatch from plan.md's ## Dispatch" in card and "slice finish P1.F1" not in card, (out, out2, card))


def case_ladder(base: Path):
    """The ladder's re-plan, stop and filing commands as reference/review.md writes them."""
    # A notebook replacement the review handed over, then a re-plan inside the intent: changes_requested, a spike and a
    # DECOMP2, no stop.
    repo = base / "replan"
    toy(repo, {"app.py": APP}, [("app.py", "line3 = 3\n", "line3 = parse(raw)\n")])
    text = "- the parser reads raw input once"
    rc, out, _ = run(repo, "notes", {"<P>": "P1", "<section>": "Notes for later slices", "<text>": text})
    rc2, out2 = sik(repo, "section", "P1", "Notes for later slices")
    check("notes: the handed-over sikstack section ... --replace command runs as written and replaces the section",
          rc == 0 and rc2 == 0 and text in out2, out + out2)
    rc, out, _ = run(repo, "replan", {"<P>": "P1", "<finding>": "the approach is wrong for the parser"})
    check("re-plan: review --verdict changes_requested records", rc == 0, out)
    rc, out, _ = run(repo, "spike", {"<P>.R<n>": "P1.R1", "<P>": "P1", "<spike>": "parser spike"})
    rc2, out2, _ = run(repo, "decomp2", {"<P>": "P1"})
    check("re-plan: the spike and the DECOMP2 are cut", rc == 0 and rc2 == 0, out + out2)
    rc, out = sik(repo, "phase", "rounds", "P1")
    check("re-plan: phase rounds prints R1 -> DECOMP2 -> REVIEW", rc == 0 and "R1 -> DECOMP2 -> REVIEW" in out, out)
    rc, out = sik(repo, "next")
    check("re-plan: next shows no WAITING ON OPERATOR", rc == 0 and "WAITING ON OPERATOR" not in out, out)
    rc, out = sik(repo, "check")
    check("re-plan: check passes", rc == 0, out)

    # The phase cannot meet its intent: the typed decision stop, no engine blocked verdict.
    repo = base / "stop"
    pdir, _h = toy(repo, {"app.py": APP}, [("app.py", "line3 = 3\n", "line3 = parse(raw)\n")])
    git(repo, "branch", "keep")
    before = (git(repo, "log", "--oneline", "--all"), git(repo, "branch", "--list"))
    ways = {"<P>": "P1", "<what it does>": "toy", "<one>": "narrow the intent"}
    rc, out, _ = run(repo, "stop", ways)
    check("stop: slice status <P>.REVIEW pending --stop-kind decision is set", rc == 0, out)
    rc, out = sik(repo, "next")
    check("stop: next prints WAITING ON OPERATOR, stop_kind=decision and the four ways out",
          "WAITING ON OPERATOR" in out and "stop_kind=decision" in out
          and all(w in out for w in ("re-plan from this branch", "restart from the base on a fresh branch, the old one kept",
                                     "narrow the intent", "drop the phase")), out)
    phase = json.loads((pdir / "phase.json").read_text(encoding="utf-8"))
    check("stop: the phase stays in_progress, no review verdict recorded",
          phase.get("status") == "in_progress" and "blocked" not in json.dumps(phase.get("review") or {}), phase.get("status"))
    check("stop: the stop command commits nothing and moves no branch in the product repo",
          (git(repo, "log", "--oneline", "--all"), git(repo, "branch", "--list")) == before)

    # A severe problem the base had: filed on the linked agenda at the review's return, the phase in_progress.
    repo = base / "file"
    pdir, _h = toy(repo, {"app.py": APP}, [("app.py", "line3 = 3\n", "line3 = parse(raw)\n")])
    rc, out = sik(repo, "agenda-add", "--title", "toy agenda", "--author", "agent:toy")
    aid = out.split()[1].rstrip(":") if rc == 0 and out.startswith("added ") else ""
    rc2, out2 = sik(repo, "agenda-link", aid, "--phase", "P1")
    assert aid and rc2 == 0, (out, out2)
    body = "the base drops a row on save; probe exits 1 on main"
    rc, out, _ = run(repo, "file", {"<A>": aid, "<model>": "claude-opus-5-5", "<P>": "P1", "<the problem and its run>": body})
    check("file: agenda-item add records the severe base problem", rc == 0, out)
    rc, out = sik(repo, "agenda-show", aid)
    phase = json.loads((pdir / "phase.json").read_text(encoding="utf-8"))
    check("file: agenda-show lists it while the phase is in_progress",
          rc == 0 and body in out and phase.get("status") == "in_progress", out)


def main() -> int:
    texts = {k: " ".join(p.read_text(encoding="utf-8").split()) for k, p in TEXTS.items()}
    for key, (src, cmd) in RECIPE.items():
        check(f"{TEXTS[src].name} names the recipe's {key} `{cmd}`", f"`{cmd}`" in texts[src] or cmd.startswith("**") and cmd in texts[src])
    # The review dispatches one executor, the audit, and never a fix: the type stands in the audit's step alone.
    named = [ln for ln in TEXTS["skill"].read_text(encoding="utf-8").splitlines() if "slice-executor" in ln]
    check("SKILL.md names the executor type once, for the audit by its brief", len(named) == 1 and named[0].count("slice-executor") == 1
          and "**The audit against the intent**" in named[0] and "reference/audit.md" in named[0]
          and "never open the diff" in named[0] and "`## Dispatch`" in named[0] and "as step 1's, in the" not in named[0], named)
    head = "| Should be true | Shown by | Result |"
    check("the audit's runs have the columns of the body's Proof, so its rows go in as they are",
          all(f.is_file() and head in f.read_text(encoding="utf-8")
              for f in (PLUGIN / "skills/review-phase/reference/audit.md", PLUGIN / "skills/pr/reference/body.md")))
    for src, words in GONE.items():
        left = [w for w in words if w in texts[src]]
        check(f"{TEXTS[src].relative_to(PLUGIN / 'skills')} keeps nothing of an older flow", not left, left)
    return sandbox((case_round, case_carried, case_carried_ends, case_drop, case_audit_alone, case_failed, case_ladder),
                   "review-fix-split-test-")


def sandbox(cases, prefix) -> int:
    """Run `cases` in one temp folder with a scratch git config and no session variables; 1 when any check failed."""
    base = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        home = base / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                   CLAUDE_CONFIG_DIR=str(home / "claude"), PYTHONDONTWRITEBYTECODE="1")
        for case in cases:
            try:
                case(base)
            except Exception as exc:  # noqa: BLE001 - a broken setup is a failed case, never a crash
                check(f"{case.__name__} ran", False, repr(exc))
        return 1 if FAILS else 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
