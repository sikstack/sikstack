#!/usr/bin/env python3
"""A review round's fixes (skills/review-phase/reference/rounds.md, *Fixes inside the review* and *The accept
question*) and the orchestrator's ladder (skills/do-whole-phase/reference/review.md): the commands, read from those
files and run as written, through the engine in a scratch repo made with `sikstack init` (nothing leaves this machine).

- case split: a phase changes two lines of app.py and adds a comment with a typo; the review's first read upholds a
  finding on each. Per code class the review cuts the fix slice (`--cut-by`, so its slice.json names the review),
  writes its plan.md and pins `sikstack-adapter route` before any product file changes (`git write-tree` still the last staged tree, nothing
  changed or untracked). The dispatched executor (stood in for here)
  fixes; the review puts the index back to the last staged tree and checks the changed and untracked paths against
  its files_changed (an unstaged stray edit, a staged one and a staged and an untracked new file are each caught, put
  back and never staged), stages it and writes the patch. The typo is fixed in place, last, prechecked by the chained
  `git commit-tree` + `phase scope` (`diff=words`, twice on the same tree, HEAD unmoved); a second would-be wording fix
  in the same file that changes one token prints `diff=code`, goes back to the first one's tree (the typo fix kept)
  and is cut as a fix slice left todo (no `--cut-by`: the next round's). The orchestrator commits each class in
  order from its fix.patch, `slice finish` right after each commit (the first todo one counts as committed only when
  HEAD's own diff is its fix.patch byte for byte, so a resume after the first commit only finishes it), then the
  in-place file as its own commit
  (`diff=words` on it), then the todo slice's fix as its own class; each commit holds one class, the words commit's
  tree is the tree the reader read, `git diff HEAD` prints nothing; the in-place ruling (by P1.REVIEW) and the fix
  slices' hold `check --record` and the pass; the fix read, named as rounds.md names it, still refuses an agenda
  ruling with no words on a fix's own line.
- case twin (two twin-block classes): in review_fix_resume_test.py, on this file's RECIPE and helpers.
- case accept: the accept question's "fix them" on a words-only finding: the precheck on HEAD alone, one commit,
  `diff=words` on it, no new slice folder, and the record at the new tip holding `check --no-rebuild --record`.
- case undo: the orchestrator's in-place commit prints `diff=code`: `git reset -q HEAD^` keeps the edits, the ruling
  by P1.REVIEW is refused, rewritten to the cut fix slice it is refused while that slice is todo, and holds once it is
  done and committed.
- case ladder: the re-plan commands (`phase rounds` prints `R1 -> DECOMP2 -> REVIEW`, no WAITING ON OPERATOR, check
  passes); the cannot-meet-its-intent stop (WAITING ON OPERATOR, stop_kind=decision, the four ways out in on_words,
  the phase still in_progress, the stop command committing nothing and moving no branch); a severe base problem
  filed on the linked agenda while the phase is in_progress (agenda-show lists it).

Every command and name the test uses is in its file, backticked, as RECIPE writes it, so the text and the run cannot
drift. Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 90, or alone:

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
         "review": PLUGIN / "skills" / "do-whole-phase" / "reference" / "review.md"}
WAYS = ("re-plan from this branch: <what it does>; restart from the base on a fresh branch, the old one kept: "
        "<what it does>; narrow the intent: <what it does>; drop the phase: <what it does>; recommended: <one>")
# Each command as its file writes it (backticked there): (file, text).
RECIPE = {
    "tree": ("rounds", "git write-tree"),
    "new": ("rounds", 'sikstack slice new --phase <P> --slice <P>.F<n> --name "<class>" --kind fix --risk <risk> --cut-by <P>.REVIEW'),
    "new_left": ("rounds", 'sikstack slice new --phase <P> --slice <P>.F<n> --name "<class>" --kind fix --risk <risk>'),
    "route": ("rounds", "sikstack-adapter route <P>.F<n>"),
    "index_back": ("rounds", "git read-tree <t(k-1)>"),
    "changed": ("rounds", "git diff --name-only"),
    "untracked": ("rounds", "git ls-files --others --exclude-standard"),
    "put_back": ("rounds", "git checkout -- <path>"),
    "stage": ("rounds", "git add -- <its files>"),
    "patch": ("rounds", "git diff --binary --output=<its slice folder>/fix.patch <t(k-1)> <tk>"),
    "c1": ("rounds", "git commit-tree <tb> -p HEAD -m code"),
    "c2": ("rounds", "git commit-tree <tw> -p <C1> -m words"),
    "scope": ("rounds", "sikstack phase scope <P> --base <C1> --head <C2>"),
    "words_back": ("rounds", "git checkout <tb> -- <its files>"),
    # Step 3: a failed executor's result.md moved aside, so the next round dispatches its slice from plan.md.
    "aside": ("rounds", "mv <its slice folder>/result.md <its slice folder>/result-failed-<n>.md"),
    # The orchestrator: the classes in order from their patches; the first todo one is committed only when HEAD's own
    # diff is its patch byte for byte.
    "unstage": ("rounds", "git reset -q"),
    "held": ("rounds", "git diff --binary --no-color HEAD^ HEAD | cmp -s - <its fix.patch>"),
    "held_review": ("review", "git diff --binary --no-color HEAD^ HEAD | cmp -s - <its fix.patch>"),
    "apply": ("rounds", "git apply --cached <its fix.patch>"),
    "commit": ("rounds", "git commit"),
    "finish": ("rounds", "sikstack slice finish <id>"),
    "rescope": ("rounds", "sikstack phase scope <P> --base HEAD^ --head HEAD"),
    "undo": ("rounds", "git reset -q HEAD^"),
    "empty": ("rounds", "git diff HEAD"),
    "record": ("rounds", "check --no-rebuild --record <P>"),
    # Names, not commands: the fix read's files (no sha, so R1 never reads the read's base as its head), the line and
    # the ruling of a fix made in place.
    "fix_read": ("rounds", "code-read-fix-<P>.F<n>.md"),
    "fix_read_repo": ("rounds", "code-read-<repo>-fix-<P>.F<n>.md"),
    "in_place": ("rounds", "fixed in place: <file>: <what>"),
    "in_place_by": ("rounds", "by: <P>.REVIEW"),
    "rewrite_by": ("rounds", "by: <P>.F<n>"),
    # The orchestrator's ladder.
    "replan": ("review", 'sikstack review <P> --verdict changes_requested --reviewer sikstack:slice-executor --note "re-plan: <finding>"'),
    "spike": ("review", 'sikstack slice new --phase <P> --slice <P>.R<n> --name "<spike>" --kind research --risk high'),
    "decomp2": ("review", 'sikstack slice new --phase <P> --slice <P>.DECOMP2 --name "re-plan" --kind decomposition'),
    "stop": ("review", f'sikstack slice status <P>.REVIEW pending --stop-kind decision --on-words "{WAYS}"'),
    "file": ("review", 'sikstack agenda-item add <A> --kind issue --author agent:<model> --source phase:<P> --body "<the problem and its run>"'),
}
FAILS = []
ENV = {}
APP = "".join(f"line{i} = {i}\n" for i in range(1, 9))
UTIL = "def total():\n    return 1 + 2\n"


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


def run_sh(cwd, key, subs):
    """A recipe command with a pipe or a redirect, run by `sh -c`, its placeholders filled shell-quoted."""
    cmd = RECIPE[key][1]
    for ph in sorted(subs, key=len, reverse=True):
        cmd = cmd.replace(ph, shlex.quote(subs[ph]))
    assert not any(w.startswith("<") and len(w) > 1 for w in cmd.split()), (key, cmd)
    rc, out, stdout = proc(cwd, ["sh", "-c", cmd])
    return rc, out, stdout.strip()


def held(repo, patch) -> bool:
    """The orchestrator's test for the first todo class: HEAD's own diff is its patch byte for byte (cmp exits 0)."""
    rc, out, _ = run_sh(repo, "held", {"<its fix.patch>": str(patch)})
    assert rc in (0, 1), out
    return rc == 0


def loop(repo, pdir, sids, label, again=None):
    """The orchestrator's loop as rounds.md writes it: `git reset -q`, then per slice in order its test (the first
    only), else apply, commit and finish. `again`: the slice after whose commit the session compacts before its
    finish; the loop then runs once more from `git reset -q`. Returns the commits it made."""
    made = []
    rc, out, _ = run(repo, "unstage")
    assert rc == 0, out
    todo, first = list(sids), True
    while todo:
        sid, patch = todo[0], str(pdir / "slices" / todo[0] / "fix.patch")
        test, first = first, False  # the test is the first todo slice's only
        if not (test and held(repo, patch)):
            rc, out, _ = run(repo, "apply", {"<its fix.patch>": patch})
            check(f"{label}: {sid}'s patch applies to the index", rc == 0, out)
            rc, out, _ = run(repo, "commit", extra=("-q", "-m", f"fix: {sid}"))
            check(f"{label}: {sid} commits", rc == 0, out)
            made.append(git(repo, "rev-parse", "HEAD"))
            if sid == again:
                again = None
                rc, out, _ = run(repo, "unstage")
                nxt = [str(pdir / "slices" / s / "fix.patch") for s in todo[1:2]]
                check(f"{label}: the orchestrator again after {sid}'s commit, before its finish: git reset -q, then "
                      f"HEAD's own diff is {sid}'s patch (only slice finish)"
                      + (f" and not {todo[1]}'s (it applies)" if nxt else ""),
                      rc == 0 and held(repo, patch) and not any(held(repo, p) for p in nxt), out)
                first = True  # the loop again from its start: its first todo slice gets the test
                continue
        rc, out, _ = run(repo, "finish", {"<id>": sid})
        check(f"{label}: {sid} finishes from todo", rc == 0, out)
        todo.pop(0)
    return made


def edit(path: Path, old: str, new: str):
    text = path.read_text(encoding="utf-8")
    assert old in text, (path, old)
    path.write_text(text.replace(old, new), encoding="utf-8")


def finding_file(pdir: Path, name: str, items):
    body = "".join(f"### {cid} · failure paths · major · confirmed\n\n**Evidence.** `{ev}`\n\n" for cid, ev in items)
    (pdir / "topics" / name).write_text(body or "No findings: the fix diff read whole.\n", encoding="utf-8")


def record(pdir: Path, head: str, rulings, files):
    rec = {"heads": {"host": head}, "rulings": rulings, "code_reader": {"files": files}}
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


def precheck(repo, files, tb, label):
    """The wording precheck as rounds.md writes it, on the tree it builds on (`<tb>`); returns (scope output, the
    words' tree). HEAD never moves."""
    before = git(repo, "rev-parse", "HEAD")
    rc, out, _ = run(repo, "stage", {"<its files>": files})
    assert rc == 0, out
    rc, out, tw = run(repo, "tree")
    assert rc == 0, out
    rc, out, c1 = run(repo, "c1", {"<tb>": tb})
    assert rc == 0, out
    rc, out, c2 = run(repo, "c2", {"<tw>": tw, "<C1>": c1})
    assert rc == 0, out
    rc, out, _ = run(repo, "scope", {"<P>": "P1", "<C1>": c1, "<C2>": c2})
    check(f"{label}: HEAD unchanged by the precheck", git(repo, "rev-parse", "HEAD") == before)
    return out, tw


def dirty(repo):
    """The changed and untracked paths, by rounds.md's two commands."""
    _, _, changed = run(repo, "changed")
    _, _, untracked = run(repo, "untracked")
    return set(changed.split()) | set(untracked.split())


def put_back(repo, paths):
    """Step 3's put-back, the index already at the last staged tree: a tracked path from it, a new one deleted."""
    for path in sorted(paths):
        if git(repo, "ls-files", "--", path):
            rc, out, _ = run(repo, "put_back", {"<path>": path})
            assert rc == 0, out
        else:
            (repo / path).unlink()


def case_split(base: Path):
    repo = base / "repo"
    pdir, h = toy(repo, {"app.py": APP, "util.py": UTIL},
                  [("app.py", "line2 = 2\n", "line2 = parse(raw)\n"), ("app.py", "line7 = 7\n", "line7 = open(path).read()\n"),
                   ("app.py", "line8 = 8\n", "line8 = 8\n# the totals are pasred last\n")])
    first = f"code-read-{h[:7]}.md"
    finding_file(pdir, first, (("C01", "app.py:2"), ("C02", "app.py:7"), ("C03", "app.py:9")))

    # The review: a tree first; per class the plan and route before any product change, then the executor's fix.
    rc, out, t_prev = run(repo, "tree")
    check("git write-tree first is the read head's tree", rc == 0 and t_prev == git(repo, "rev-parse", "HEAD^{tree}"), out)
    classes = (("P1.F1", "parse fails open", [("app.py", "line2 = parse(raw)\n", "line2 = parse(raw) or fail()\n")], {}),
               ("P1.F2", "unclosed file", [("app.py", "line7 = open(path).read()\n", "line7 = read_closed(path)\nclose_all()\n")],
                {"app_test.py": "def test_read_closed():\n    assert True\n"}))
    trees = [t_prev]
    for sid, name, edits, new_files in classes:
        rc, out, _ = run(repo, "new", {"<P>.F<n>": sid, "<P>": "P1", "<class>": name, "<risk>": "low"})
        check(f"the review's slice new makes {sid} (kind fix) while the review is in progress", rc == 0, out)
        sdir = pdir / "slices" / sid
        check(f"{sid}: --cut-by records the review as slice.json's source",
              json.loads((sdir / "slice.json").read_text(encoding="utf-8")).get("source") == {"type": "review", "id": "P1.REVIEW"})
        files = sorted({e[0] for e in edits} | set(new_files))
        (sdir / "plan.md").write_text(f"# {name}\n\nIts cases: the probe. Files: {files}.\n", encoding="utf-8")
        rc, out, routed = run(repo, "route", {"<P>.F<n>": sid})
        check(f"{sid}: sikstack-adapter route names the fix playbook",
              rc == 0 and "subagent_type=sikstack:slice-executor" in routed and "playbooks/fix.md" in routed, out)
        with (sdir / "plan.md").open("a", encoding="utf-8") as fh:
            fh.write("\n## Dispatch\n\n" + routed + "\n")
        rc, out, t_now = run(repo, "tree")
        check(f"{sid}: plan.md and ## Dispatch exist before any product file changes (the tree is the last staged one)",
              rc == 0 and t_now == t_prev and dirty(repo) == set(), (t_now, t_prev, dirty(repo)))
        # The dispatched executor (stood in for): its fix, a result.md naming files_changed. F1 strays into util.py
        # unstaged; F2 stages a stray edit to util.py and a stray new file, and leaves an untracked one.
        for path, old, new in edits:
            edit(repo / path, old, new)
        for path, text in new_files.items():
            (repo / path).write_text(text, encoding="utf-8")
        strays = {"util.py"} if sid == "P1.F1" else {"util.py", "stray_new.py", "notes.txt"}
        if sid == "P1.F1":
            edit(repo / "util.py", "1 + 2", "1 + 4")
        else:
            edit(repo / "util.py", "1 + 2", "1 + 3")
            (repo / "stray_new.py").write_text("x = 1\n", encoding="utf-8")
            (repo / "notes.txt").write_text("notes\n", encoding="utf-8")
            git(repo, "add", "--", "util.py", "stray_new.py")
            missed = dirty(repo) - set(files)
            check("before the index goes back, git diff --name-only misses the staged strays (C04)",
                  "util.py" not in missed and "stray_new.py" not in missed, missed)
        (sdir / "result.md").write_text("- status: done\n- files_changed: " + ", ".join(files) + "\n", encoding="utf-8")
        rc, out, _ = run(repo, "index_back", {"<t(k-1)>": t_prev})
        check(f"{sid}: git read-tree <t(k-1)> puts the index back to the last staged tree",
              rc == 0 and git(repo, "write-tree") == t_prev, out)
        stray = dirty(repo) - set(files)
        check(f"{sid}: the files check catches every path outside files_changed, staged or not", stray == strays, stray)
        put_back(repo, stray)
        check(f"{sid}: each stray path goes back (util.py as it was, the new ones gone, none staged)",
              (repo / "util.py").read_text() == UTIL and not (repo / "stray_new.py").exists()
              and not (repo / "notes.txt").exists() and git(repo, "write-tree") == t_prev
              and dirty(repo) == set(files), dirty(repo))
        rc, out, _ = run(repo, "stage", {"<its files>": files})
        assert rc == 0, out
        rc, out, t_k = run(repo, "tree")
        assert rc == 0, out
        rc, out, _ = run(repo, "patch", {"<its slice folder>": str(sdir), "<t(k-1)>": t_prev, "<tk>": t_k})
        check(f"{sid}'s patch is the diff between consecutive trees", rc == 0 and (sdir / "fix.patch").is_file(), out)
        trees.append(t_k)
        t_prev = t_k

    # The wording fix, in place, last: the chained precheck, twice on the same tree.
    edit(repo / "app.py", "pasred", "parsed")
    out, tw = precheck(repo, ["app.py"], t_prev, "words after the staged code fixes")
    check("the chained precheck prints diff=words for a comment fix after the code fixes", "diff=words" in out, out)
    out2, tw2 = precheck(repo, ["app.py"], t_prev, "a second run on the same tree")
    check("a second precheck on the same tree prints diff=words again, the same tree", "diff=words" in out2 and tw2 == tw, out2)
    # A second would-be wording fix in the same file that changes one token: diff=code, back to the tree it built on
    # (the first wording fix's <tw>, not the last code class's <tk>), cut as a fix slice.
    edit(repo / "app.py", "line5 = 5\n", "line5 = 6\n")
    out, _ = precheck(repo, ["app.py"], tw, "a would-be wording fix")
    check("a one-token change prints diff=code naming its file", "diff=code" in out and "app.py" in out, out)
    check("the last code class's tree lacks the first wording fix (so <tb> is the wording tree)",
          "pasred" in git(repo, "show", f"{t_prev}:app.py"))
    rc, out, _ = run(repo, "words_back", {"<tb>": tw, "<its files>": ["app.py"]})
    rc2, _, t_back = run(repo, "tree")
    kept = (repo / "app.py").read_text()
    check("git checkout <tb> -- <its files> puts it back in the tree and the index, the first wording fix kept",
          rc == 0 and rc2 == 0 and t_back == tw and dirty(repo) == set() and "parsed last" in kept and "pasred" not in kept and "line5 = 5\n" in kept, out)
    rc, out, _ = run(repo, "new_left", {"<P>.F<n>": "P1.F3", "<P>": "P1", "<class>": "line five", "<risk>": "low"})
    check("its fix slice is cut with no --cut-by (slice.json's source manual: the next round's) and left todo",
          rc == 0 and json.loads((pdir / "slices/P1.F3/slice.json").read_text(encoding="utf-8")).get("source")
          == {"type": "manual", "id": None}, out)
    (pdir / "slices/P1.F3/plan.md").write_text("# line five\n\nIts cases: app.py:5.\n", encoding="utf-8")
    read_tree = tw
    fix_read = fill("fix_read", {"<P>.F<n>": classes[0][0]})
    # The fix read finds something in a fix's own line: app.py:8, the second class's added line.
    finding_file(pdir, fix_read, (("C01", "app.py:8"),))
    in_place = {"file": f"topics/{first}", "id": "C03", "ruling": "upheld", "outcome": "fix",
                "by": fill("in_place_by", {"<P>": "P1"}).split(": ", 1)[1]}
    agenda = {"file": f"topics/{fix_read}", "id": "C01", "ruling": "upheld", "outcome": "agenda"}
    rulings = [{"file": f"topics/{first}", "id": "C01", "ruling": "upheld", "outcome": "fix", "by": "P1.F1"},
               {"file": f"topics/{first}", "id": "C02", "ruling": "upheld", "outcome": "fix", "by": "P1.F2"}, in_place, agenda]
    files = [{"path": f"topics/{first}", "repo": "host", "head": h}, {"path": f"topics/{fix_read}", "repo": "host"}]
    record(pdir, h, rulings, files)
    rc, out = sik(repo, "check", "--no-rebuild")
    check("the review's record keeps the workflow state valid (plain check)", rc == 0, out)
    rc, out, _ = run(repo, "record", {"<P>": "P1"})
    check("while the fix slices are todo the review's own record does not hold (R1: not done)", rc == 1 and "P1.F1" in out, out)

    # The orchestrator: the index back to HEAD, per fix slice its patch, a commit and slice finish; then the words.
    # The session compacts after F1's commit, before its finish: the loop runs again from its start.
    check("before the loop, HEAD's own diff is no class's patch (the phase's commit)",
          not any(held(repo, pdir / "slices" / c[0] / "fix.patch") for c in classes))
    commits = loop(repo, pdir, [c[0] for c in classes], "split", again="P1.F1")
    check("git reset -q kept the tree the reader read (the words still to commit)", git(repo, "status", "--porcelain") != "")
    for i, c in enumerate(commits):
        check(f"commit {i + 1}'s tree is the review's tree after class {i + 1}", git(repo, "rev-parse", f"{c}^{{tree}}") == trees[i + 1])
    one = git(repo, "show", "--format=", "--name-only", commits[0]).split()
    two = git(repo, "show", "--format=", "--name-only", commits[1]).split()
    d1 = git(repo, "show", "--format=", commits[0])
    d2 = git(repo, "show", "--format=", commits[1])
    check("the first commit holds only the first class", one == ["app.py"] and "or fail()" in d1 and "read_closed" not in d1, d1)
    check("the second commit holds only the second class and the new file, not the stray util.py",
          two == ["app.py", "app_test.py"] and "read_closed" in d2 and "or fail()" not in d2 and "parsed" not in d2, d2)
    slices_before = sorted(p.name for p in (pdir / "slices").iterdir())
    rc, out, _ = run(repo, "stage", {"<its files>": ["app.py"]})
    rc2, out2, _ = run(repo, "commit", extra=("-q", "-m", "docs: the comment's typo"))
    check("the in-place file commits as its own commit", rc == 0 and rc2 == 0, out + out2)
    words_commit = git(repo, "rev-parse", "HEAD")
    d3 = git(repo, "show", "--format=", words_commit)
    added = [ln for ln in d3.splitlines() if ln.startswith(("+", "-")) and not ln.startswith(("+++", "---"))]
    check("the wording commit holds only the typo fix, after the fix commits",
          added == ["-# the totals are pasred last", "+# the totals are parsed last"]
          and git(repo, "rev-parse", f"{words_commit}^") == commits[-1], d3)
    rc, out, _ = run(repo, "rescope", {"<P>": "P1"})
    check("phase scope --base HEAD^ --head HEAD prints diff=words on the wording commit", rc == 0 and "diff=words" in out, out)
    check("the wording fix made no slice folder", sorted(p.name for p in (pdir / "slices").iterdir()) == slices_before)
    rc, out, stdout = run(repo, "empty")
    check("git diff HEAD prints nothing after the last commit (its tree the tree the reader read)",
          rc == 0 and stdout == "" and git(repo, "rev-parse", "HEAD^{tree}") == read_tree
          and git(repo, "status", "--porcelain") == "", out)
    tip = git(repo, "rev-parse", "HEAD")
    refused = "is upheld in lines the phase changed, app.py:8 (added hunk"
    per_repo = fill("fix_read_repo", {"<repo>": "host", "<P>.F<n>": classes[0][0]})
    for label, fname, head in (("rounds.md's name, no head yet", fix_read, None),
                               ("rounds.md's per-repo name, no head yet", per_repo, None),
                               ("rounds.md's name, head the last commit", fix_read, tip)):
        if fname != fix_read:
            (pdir / "topics" / fix_read).rename(pdir / "topics" / fname)
        files[1] = dict({"path": f"topics/{fname}", "repo": "host"}, **({"head": head} if head else {}))
        rulings[3] = dict(agenda, file=f"topics/{fname}")
        record(pdir, tip, rulings, files)
        rc, out, _ = run(repo, "record", {"<P>": "P1"})
        check(f"the fix read named by {label}: its finding in a fix's own line ruled agenda with no words is refused",
              rc == 1 and f"C01 (topics/{fname}) {refused}" in out, out)
        if fname != fix_read:
            (pdir / "topics" / fname).rename(pdir / "topics" / fix_read)

    # The todo slice the precheck cut, dispatched by the orchestrator: its own class, its own commit, diff=code.
    edit(repo / "app.py", "line5 = 5\n", "line5 = 6\n")
    run(repo, "stage", {"<its files>": ["app.py"]})
    rc, out, _ = run(repo, "commit", extra=("-q", "-m", "fix: line five"))
    rc2, out2, _ = run(repo, "finish", {"<id>": "P1.F3"})
    d4 = git(repo, "show", "--format=", "HEAD")
    changed4 = [ln for ln in d4.splitlines() if ln.startswith(("+", "-")) and not ln.startswith(("+++", "---"))]
    check("the would-be wording fix commits as its own class, holding only its line of app.py",
          rc == 0 and rc2 == 0 and changed4 == ["-line5 = 5", "+line5 = 6"], out + out2 + d4)
    rc, out, _ = run(repo, "rescope", {"<P>": "P1"})
    check("... and phase scope prints diff=code on it", "diff=code" in out, out)
    tip = git(repo, "rev-parse", "HEAD")
    files[1] = {"path": f"topics/{fix_read}", "repo": "host", "head": words_commit}
    rulings[3] = {"file": f"topics/{fix_read}", "id": "C01", "ruling": "rejected", "why": "toy: the test is a stub"}
    record(pdir, tip, rulings, files)
    rc, out, _ = run(repo, "record", {"<P>": "P1"})
    check("with the fix slices finished, C03 fixed in place by P1.REVIEW and heads at the tip, the record holds",
          rc == 0 and "record: holds for P1" in out, out)
    rc, out = sik(repo, "review", "P1", "--verdict", "pass", "--reviewer", "sikstack:slice-executor", "--note", "toy")
    check("... and review --verdict pass records", rc == 0 and "review: pass" in out, out)


def case_accept(base: Path):
    """The accept question's "fix them" on a words-only finding: in place, no slice new, one commit, diff=words."""
    repo = base / "accept"
    pdir, h = toy(repo, {"app.py": APP}, [("app.py", "line3 = 3\n", "line3 = parse(raw)\n# the raw input is pasred here\n")])
    first = f"code-read-{h[:7]}.md"
    finding_file(pdir, first, (("C01", "app.py:4"),))
    slices_before = sorted(p.name for p in (pdir / "slices").iterdir())
    rc, out, tk = run(repo, "tree")
    check("accept: git write-tree of the clean tree is HEAD's tree", rc == 0 and tk == git(repo, "rev-parse", "HEAD^{tree}"), out)
    edit(repo / "app.py", "pasred", "parsed")
    out, _ = precheck(repo, ["app.py"], tk, "accept: words alone on HEAD")
    check("accept: the precheck on HEAD alone prints diff=words", "diff=words" in out, out)
    rc, out, _ = run(repo, "stage", {"<its files>": ["app.py"]})
    rc2, out2, _ = run(repo, "commit", extra=("-q", "-m", "docs: the comment's typo"))
    check("accept: one commit", rc == 0 and rc2 == 0 and git(repo, "rev-list", "--count", f"{h}..HEAD") == "1", out + out2)
    rc, out, _ = run(repo, "rescope", {"<P>": "P1"})
    check("accept: phase scope --base HEAD^ --head HEAD prints diff=words", rc == 0 and "diff=words" in out, out)
    check("accept: no slice new (the slice folders unchanged)", sorted(p.name for p in (pdir / "slices").iterdir()) == slices_before)
    tip = git(repo, "rev-parse", "HEAD")
    rulings = [{"file": f"topics/{first}", "id": "C01", "ruling": "upheld", "outcome": "fix", "by": "P1.REVIEW"}]
    record(pdir, tip, rulings, [{"path": f"topics/{first}", "repo": "host", "head": h}])
    rc, out, _ = run(repo, "record", {"<P>": "P1"})
    check("accept: the record, heads at the new tip, holds check --no-rebuild --record", rc == 0 and "record: holds for P1" in out, out)


def case_undo(base: Path):
    """The orchestrator's in-place commit prints diff=code: undone, the finding cut as a fix slice and its ruling
    by the REVIEW rewritten to it; the record holds only once that slice is done."""
    repo = base / "undo"
    pdir, h = toy(repo, {"app.py": APP}, [("app.py", "line3 = 3\n", "line3 = parse(raw)\n# the raw input is pasred here\n")])
    first = f"code-read-{h[:7]}.md"
    finding_file(pdir, first, (("C01", "app.py:4"),))
    # The in-place file holds a code edit beside the typo fix (say the precheck ran before it was made).
    edit(repo / "app.py", "pasred", "parsed")
    edit(repo / "app.py", "line1 = 1\n", "line1 = 0\n")
    rc, out, _ = run(repo, "stage", {"<its files>": ["app.py"]})
    rc2, out2, _ = run(repo, "commit", extra=("-q", "-m", "docs: the comment's typo"))
    rc3, out3, _ = run(repo, "rescope", {"<P>": "P1"})
    check("undo: the in-place commit prints diff=code", 0 == rc == rc2 == rc3 and "diff=code" in out3, out + out2 + out3)
    rc, out, _ = run(repo, "undo")
    check("undo: git reset -q HEAD^ leaves HEAD at the read head, the edits kept",
          rc == 0 and git(repo, "rev-parse", "HEAD") == h and "parsed" in (repo / "app.py").read_text()
          and "line1 = 0" in (repo / "app.py").read_text(), out)
    ruling = {"file": f"topics/{first}", "id": "C01", "ruling": "upheld", "outcome": "fix",
              "by": fill("in_place_by", {"<P>": "P1"}).split(": ", 1)[1]}
    files = [{"path": f"topics/{first}", "repo": "host", "head": h}]
    record(pdir, h, [ruling], files)
    rc, out, _ = run(repo, "record", {"<P>": "P1"})
    check("undo: the ruling by P1.REVIEW, left as it was, is refused", rc == 1 and "P1.REVIEW" in out, out)
    rc, out, _ = run(repo, "new", {"<P>.F<n>": "P1.F1", "<P>": "P1", "<class>": "the comment's typo", "<risk>": "low"})
    sdir = pdir / "slices/P1.F1"
    (sdir / "plan.md").write_text("# the comment's typo\n\nIts cases: the probe. Files: ['app.py'].\n", encoding="utf-8")
    ruling["by"] = fill("rewrite_by", {"<P>.F<n>": "P1.F1"}).split(": ", 1)[1]
    record(pdir, h, [ruling], files)
    rc2, out2, _ = run(repo, "record", {"<P>": "P1"})
    check("undo: rewritten to by: P1.F1 (todo), the record still does not hold",
          rc == 0 and rc2 == 1 and "P1.F1" in out2, out + out2)
    # The orchestrator dispatches it (stood in for): its fix, its commit, slice finish; heads at the tip.
    run(repo, "stage", {"<its files>": ["app.py"]})
    rc, out, _ = run(repo, "commit", extra=("-q", "-m", "fix: the comment's typo"))
    rc2, out2, _ = run(repo, "finish", {"<id>": "P1.F1"})
    record(pdir, git(repo, "rev-parse", "HEAD"), [ruling], files)
    rc3, out3, _ = run(repo, "record", {"<P>": "P1"})
    check("undo: once P1.F1 is done and heads is the tip, the record holds",
          0 == rc == rc2 == rc3 and "record: holds for P1" in out3, out + out2 + out3)


def case_ladder(base: Path):
    """The ladder's re-plan, stop and filing commands as reference/review.md writes them."""
    # Re-plan inside the intent: changes_requested, a spike and a DECOMP2, no stop.
    repo = base / "replan"
    toy(repo, {"app.py": APP}, [("app.py", "line3 = 3\n", "line3 = parse(raw)\n")])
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
        check(f"{TEXTS[src].name} names the recipe's {key} `{cmd}`", f"`{cmd}`" in texts[src])
    return sandbox((case_split, case_accept, case_undo, case_ladder), "review-fix-split-test-")


def sandbox(cases, prefix) -> int:
    """Run `cases` in one temp folder with a scratch git config and no session variables; 1 when any check failed.
    review_fix_resume_test.py runs its cases through it too."""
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
