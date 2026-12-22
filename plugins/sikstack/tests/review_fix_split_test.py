#!/usr/bin/env python3
"""A review round's fixes (skills/review-phase/reference/rounds.md, *A round's fixes* and *The accept question*) and
the orchestrator's ladder (skills/do-whole-phase/reference/review.md): the commands, read from those files and run as
written, through the engine in a scratch repo made with `sikstack init` (nothing leaves this machine).

- case split: a phase changes two lines of app.py and adds a comment with a typo; the review's first read upholds a
  finding on each. Per code class the review cuts the fix slice (`--cut-by`, so its slice.json names the review),
  writes its plan.md (`## Promise` and its `run:`) and pins `sikstack-adapter route`, changing no product file. The
  typo is fixed in place, prechecked by the chained `git commit-tree` + `phase scope` (`diff=words`, twice on the same
  tree, HEAD unmoved); a second would-be wording fix in the same file that changes one token prints `diff=code`, goes
  back to the first one's tree (the typo fix kept) and is cut as a code class. The review hands back with nothing
  committed and every fix slice todo; `next` names rounds.md's *After the hand-back*. The orchestrator records
  `changes_requested`, commits the wording fix first (`diff=words` on it), then per fix slice (a stand-in executor)
  runs step 2: the files its plan names are clean before it starts, and its files_changed alone are committed (a new
  name holding a space, a staged deletion). Every other dirty path is after each commit as it was before it, staged
  state and contents, and in no commit: the operator's (staged, untracked, in an untracked folder, added or edited
  while a slice runs) and a slice's strays (into the operator's file, unstaged, staged, new, a staged rename). A slice
  dispatched twice commits what both spans changed; a file a stray left dirty stops a later slice whose plan names it.
  The closing run's read is named by the committed tip's sha (never the working tree): it refuses an agenda ruling
  with no words on a fix's own line; the in-place ruling (by P1.REVIEW) and the fix slices' hold `check --record` and
  the pass.
- case failed: a failed fix slice's result.md moved aside, so the card dispatches it from its plan.md again, never
  `slice finish`.
- case accept: the accept question's "fix them" on a words-only finding: the precheck on HEAD alone, one commit,
  `diff=words` on it, no new slice folder, and the record at the new tip holding `check --no-rebuild --record`; then a
  notebook replacement's `sikstack section ... --replace` command, run as written, replaces the section.
- case undo: the orchestrator's in-place commit (a words fix in app.py, a code edit in util.py) prints `diff=code`:
  the soft reset, the unstage and `git checkout -- <its files>` leave the tree at the read head, a path the operator
  had staged still staged; the rulings by P1.REVIEW are refused, rewritten to the cut fix slice they are refused while
  it is todo and while it is committed but not finished; the slice redoes both fixes from the `fixed in place:` lines
  its plan.md carries, and once it is done and committed the words fix is at the tip and the record holds.
- case ladder: the re-plan commands (`phase rounds` prints `R1 -> DECOMP2 -> REVIEW`, no WAITING ON OPERATOR, check
  passes); the cannot-meet-its-intent stop (WAITING ON OPERATOR, stop_kind=decision, the four ways out in on_words,
  the phase still in_progress, the stop command committing nothing and moving no branch); a severe base problem
  filed on the linked agenda while the phase is in_progress (agenda-show lists it).

Every command and name the test uses is in its file, backticked, as RECIPE writes it, and no text keeps what only the
review's own dispatch or a put-back needed (GONE), so the text and the run cannot drift. Each check prints PASS or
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
    # The review: a code class cut and planned, a wording fix made in place and prechecked.
    "tree": ("rounds", "git write-tree"),
    "new": ("rounds", 'sikstack slice new --phase <P> --slice <P>.F<n> --name "<class>" --kind fix --risk <risk> --cut-by <P>.REVIEW'),
    "route": ("rounds", "sikstack-adapter route <P>.F<n>"),
    "stage": ("rounds", "git add -- <its files>"),
    "c1": ("rounds", "git commit-tree <tb> -p HEAD -m code"),
    "c2": ("rounds", "git commit-tree <tw> -p <C1> -m words"),
    "scope": ("rounds", "sikstack phase scope <P> --base <C1> --head <C2>"),
    "words_back": ("rounds", "git checkout <tb> -- <its files>"),
    # After the hand-back, the orchestrator's: the words first, then each fix slice.
    "commit": ("rounds", "git commit -- <its files>"),
    "rescope": ("rounds", "sikstack phase scope <P> --base HEAD^ --head HEAD"),
    "undo": ("rounds", "git reset -q --soft HEAD^"),
    "undo_index": ("rounds", "git reset -q -- <its files>"),
    "restore": ("rounds", "git checkout -- <its files>"),
    "new_left": ("rounds", 'sikstack slice new --phase <P> --slice <P>.F<n> --name "<class>" --kind fix --risk <risk>'),
    "clean_word": ("rounds", "git status --porcelain -- <file>"),
    "clean_extra": ("fix", "git status --porcelain -- <file>"),
    "clean": ("rounds", "git status --porcelain -- <the files its plan names>"),
    "stage_new": ("rounds", "git add -- <the new ones>"),
    "aside": ("rounds", "mv <its slice folder>/result.md <its slice folder>/result-failed-<n>.md"),
    "finish": ("rounds", "sikstack slice finish <id>"),
    "record": ("rounds", "check --no-rebuild --record <P>"),
    # Names, not commands: the closing run's read (by the tip's sha), a fix made in place, the notebook replacements.
    "read_name": ("skill", "<tmp>/code-read-<sha7>.md"),
    "in_place": ("rounds", "fixed in place: <file>: <what>"),
    "in_place_by": ("rounds", "by: <P>.REVIEW"),
    "rewrite_by": ("rounds", "by: <P>.F<n>"),
    "after": ("rounds", "**After the hand-back**"),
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
# What only the review's own dispatch of fix slices, or putting back a path no fix named, needed: no text keeps it.
GONE = {"rounds": ("slice-executor", "fix.patch", "read-tree", "cmp -s", "working-tree", "fixed_in_review",
                   "git checkout -- <path>", "git reset -q -- <path>"),
        "skill": ("slice-executor", "fixed_in_review", "you dispatch"),
        "review": ("fix.patch", "cmp -s", "fixed_in_review"),
        "playbook": ("slice-executor", "fix.patch", "fixed_in_review")}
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


def cut(repo, pdir, key, sid, name, files):
    """The review's code class: its fix slice, its plan.md in the ## Promise form, its route pinned."""
    rc, out, _ = run(repo, key, {"<P>.F<n>": sid, "<P>": "P1", "<class>": name, "<risk>": "low"})
    check(f"{sid}: slice new makes it (kind fix) while the review is in progress", rc == 0, out)
    sdir = pdir / "slices" / sid
    (sdir / "plan.md").write_text(f"# {name}\n\n## Promise\n\n{name} is fixed and nothing else changes.\n"
                                  f"run: python3 topics/repro/probe.py (fails at the read head)\n\nFiles: {files}.\n",
                                  encoding="utf-8")
    rc, out, routed = run(repo, "route", {"<P>.F<n>": sid})
    check(f"{sid}: sikstack-adapter route names the fix playbook",
          rc == 0 and "subagent_type=sikstack:slice-executor" in routed and "playbooks/fix.md" in routed, out)
    with (sdir / "plan.md").open("a", encoding="utf-8") as fh:
        fh.write("\n## Dispatch\n\n" + routed + "\n")
    return sdir


def case_split(base: Path):
    repo = base / "repo"
    pdir, h = toy(repo, {"app.py": APP, "util.py": UTIL, "conf.txt": CONF, "old.py": "x = 1\n"},
                  [("app.py", "line2 = 2\n", "line2 = parse(raw)\n"), ("app.py", "line7 = 7\n", "line7 = open(path).read()\n"),
                   ("app.py", "line8 = 8\n", "line8 = 8\n# the totals are pasred last\n")])
    first = f"code-read-{h[:7]}.md"
    finding_file(pdir, first, (("C01", "app.py:2"), ("C02", "app.py:7"), ("C03", "app.py:9")))

    # The review: per code class its slice, plan and route, no product file changed.
    classes = (("P1.F1", "parse fails open", [("app.py", "line2 = parse(raw)\n", "line2 = parse(raw) or fail()\n")], {}),
               ("P1.F2", "unclosed file", [("app.py", "line7 = open(path).read()\n", "line7 = read_closed(path)\nclose_all()\n")],
                {"app test.py": "def test_read_closed():\n    assert True\n"}))
    for sid, name, edits, new_files in classes:
        sdir = cut(repo, pdir, "new", sid, name, sorted({e[0] for e in edits} | set(new_files)))
        check(f"{sid}: --cut-by records the review as slice.json's source",
              json.loads((sdir / "slice.json").read_text(encoding="utf-8")).get("source") == {"type": "review", "id": "P1.REVIEW"})
    rc, out, t0 = run(repo, "tree")
    check("the cut changed no product file (git write-tree is the read head's tree, nothing changed or untracked)",
          rc == 0 and t0 == git(repo, "rev-parse", "HEAD^{tree}") and not dirty(repo), (out, dirty(repo)))

    # The wording fix, in place, in a clean file: the chained precheck, twice on the same tree.
    check("the file is clean before its first wording fix", run(repo, "clean_word", {"<file>": "app.py"}) == (0, "", ""))
    edit(repo / "app.py", "pasred", "parsed")
    out, tw = precheck(repo, ["app.py"], t0, "words")
    check("the chained precheck prints diff=words for a comment fix", "diff=words" in out, out)
    out2, tw2 = precheck(repo, ["app.py"], t0, "a second run on the same tree")
    check("a second precheck on the same tree prints diff=words again, the same tree", "diff=words" in out2 and tw2 == tw, out2)
    # A second would-be wording fix in the same file that changes one token: diff=code, back to the tree it built on
    # (the first wording fix's <tw>), cut as a code class.
    edit(repo / "app.py", "line5 = 5\n", "line5 = 6\n")
    out, _ = precheck(repo, ["app.py"], tw, "a would-be wording fix")
    check("a one-token change prints diff=code naming its file", "diff=code" in out and "app.py" in out, out)
    rc, out, _ = run(repo, "words_back", {"<tb>": tw, "<its files>": ["app.py"]})
    rc2, _, t_back = run(repo, "tree")
    kept = (repo / "app.py").read_text()
    check("git checkout <tb> -- <its files> puts it back in the tree and the index, the first wording fix kept",
          rc == 0 and rc2 == 0 and t_back == tw and "parsed last" in kept and "pasred" not in kept and "line5 = 5\n" in kept, out)
    cut(repo, pdir, "new", "P1.F3", "line five", ["app.py"])
    fixes = [c[0] for c in classes] + ["P1.F3"]

    # The hand-back: nothing committed, every fix slice todo with no result.md, next names the orchestrator's section.
    in_place = {"file": f"topics/{first}", "id": "C03", "ruling": "upheld", "outcome": "fix",
                "by": fill("in_place_by", {"<P>": "P1"}).split(": ", 1)[1]}
    rulings = [{"file": f"topics/{first}", "id": "C01", "ruling": "upheld", "outcome": "fix", "by": "P1.F1"},
               {"file": f"topics/{first}", "id": "C02", "ruling": "upheld", "outcome": "fix", "by": "P1.F2"}, in_place]
    files = [{"path": f"topics/{first}", "repo": "host", "head": h}]
    record(pdir, h, rulings, files)
    rc, out = sik(repo, "check", "--no-rebuild")
    check("the review's record keeps the workflow state valid (plain check)", rc == 0, out)
    rc, out, _ = run(repo, "record", {"<P>": "P1"})
    check("while the fix slices are todo the review's own record does not hold (R1: not done)", rc == 1 and "P1.F1" in out, out)
    status = {s: json.loads((pdir / "slices" / s / "slice.json").read_text(encoding="utf-8")).get("status") for s in fixes}
    check("the hand-back: HEAD is the read head, every fix slice todo with no result.md",
          git(repo, "rev-parse", "HEAD") == h and set(status.values()) == {"todo"}
          and not any((pdir / "slices" / s / "result.md").exists() for s in fixes), status)
    rc, out = sik(repo, "next")
    after = RECIPE["after"][1].strip("*")
    check(f"next names rounds.md's *{after}* for a todo fix slice beside the review", f"*{after}*" in out, out)

    # After the hand-back: the verdict, the words first, then each fix slice (a stand-in executor), then the read.
    rc, out = sik(repo, "review", "P1", "--verdict", "changes_requested", "--reviewer", "sikstack:slice-executor", "--note", "toy")
    check("the orchestrator records changes_requested", rc == 0, out)
    slices_before = sorted(p.name for p in (pdir / "slices").iterdir())
    plant_operator(repo)
    mine = dirty(repo, ["app.py"])
    check("an operator's staged edit shows on a file checked before a fix touches it",
          all(run(repo, k, {"<file>": "conf.txt"})[2] for k in ("clean_word", "clean_extra")))
    rc, out, _ = run(repo, "stage", {"<its files>": ["app.py"]})
    rc2, out2, _ = commit(repo, ["app.py"], "docs: the comment's typo")
    words_commit = git(repo, "rev-parse", "HEAD")
    d = git(repo, "show", "--format=", words_commit)
    changed = [ln for ln in d.splitlines() if ln.startswith(("+", "-")) and not ln.startswith(("+++", "---"))]
    check("the wording fix commits first, on the read head, holding only the typo fix",
          rc == 0 and rc2 == 0 and git(repo, "rev-parse", "HEAD^") == h
          and changed == ["-# the totals are pasred last", "+# the totals are parsed last"], out + out2 + d)
    rc, out, _ = run(repo, "rescope", {"<P>": "P1"})
    check("phase scope --base HEAD^ --head HEAD prints diff=words on it", rc == 0 and "diff=words" in out, out)
    check("the wording fix made no slice folder", sorted(p.name for p in (pdir / "slices").iterdir()) == slices_before)

    plan = {"P1.F1": classes[0], "P1.F2": classes[1], "P1.F3": ("P1.F3", "line five", [("app.py", "line5 = 5\n", "line5 = 6\n")], {})}
    commits = []
    for sid in fixes:
        _, _, edits, new_files = plan[sid]
        own = sorted({e[0] for e in edits} | set(new_files) | ({"old.py"} if sid == "P1.F3" else set()))
        check(f"{sid}: the files its plan names are clean before it starts",
              run(repo, "clean", {"<the files its plan names>": own}) == (0, "", ""))
        rc, out = sik(repo, "slice", "start", sid)
        check(f"{sid}: slice start after changes_requested", rc == 0, out)
        # The executor (stood in for): its fix, strays it never lists, and a result.md naming files_changed.
        if sid == "P1.F1":  # strays into the operator's own file and util.py; the operator adds and edits files meanwhile
            edit(repo / "conf.txt", "mode = b", "mode = b\nstray = 1")
            edit(repo / "util.py", "1 + 2", "1 + 4")
            (repo / "added.txt").write_text("mine, during the run\n", encoding="utf-8")
            edit(repo / "my-notes.txt", "mine", "mine, edited during the run")
        elif sid == "P1.F2":  # a first span ends half done, then the slice is dispatched again; a staged stray, two new
            (repo / "app test.py").write_text("half done\n", encoding="utf-8")
            check(f"{sid}: dispatched again it is no longer todo, so its own first edits never stop it",
                  json.loads((pdir / "slices" / sid / "slice.json").read_text(encoding="utf-8")).get("status") == "in_progress")
            (repo / "stray_new.py").write_text("x = 1\n", encoding="utf-8")
            (repo / "notes.txt").write_text("notes\n", encoding="utf-8")
            git(repo, "add", "--", "util.py", "stray_new.py")
        else:  # its own staged deletion, and a stray staged rename
            git(repo, "rm", "-q", "old.py")
            git(repo, "mv", "util.py", "lib.py")
        for path, old, new in edits:
            edit(repo / path, old, new)
        for path, text in new_files.items():
            (repo / path).write_text(text, encoding="utf-8")
        (pdir / "slices" / sid / "result.md").write_text("- status: done\n- files_changed: " + ", ".join(own) + "\n", encoding="utf-8")
        left = dirty(repo, own)
        rc, out, _ = run(repo, "stage_new", {"<the new ones>": sorted(new_files)}) if new_files else (0, "", "")
        rc2, out2, _ = commit(repo, own, f"fix: {sid}")
        rc3, out3, _ = run(repo, "finish", {"<id>": sid})
        check(f"{sid}: commits and finishes", 0 == rc == rc2 == rc3, out + out2 + out3)
        check(f"{sid}: its files are committed whole, every other dirty path as it was, staged state and contents",
              dirty(repo) == left and set(mine) <= set(left), (left, dirty(repo)))
        commits.append(git(repo, "rev-parse", "HEAD"))
    check("a later fix slice whose plan names a file a stray left dirty stops before it starts",
          "util.py" in run(repo, "clean", {"<the files its plan names>": ["app.py", "util.py"]})[2])
    shown = [git(repo, "show", "--format=", c) for c in commits]
    check("one commit per class, in order, none holding another class's line",
          "or fail()" in shown[0] and "read_closed" not in shown[0] and "read_closed" in shown[1] and "or fail()" not in shown[1]
          and [ln for ln in shown[2].splitlines() if ln.startswith(("+l", "-l"))] == ["-line5 = 5", "+line5 = 6"], shown)
    tip = git(repo, "rev-parse", "HEAD")
    named = git(repo, "log", "--name-only", "--format=", f"{h}..HEAD").splitlines()
    check("the round's commits hold only the files its fixes name, one with a space and a staged deletion included",
          set(named) - {""} == {"app.py", "app test.py", "old.py"}, named)

    # The closing run: the REVIEW again; its read named by the committed tip's sha, a finding in a fix's own line.
    rc, out = sik(repo, "slice", "start", "P1.REVIEW")
    check("the closing run: slice start P1.REVIEW after the fixes", rc == 0, out)
    fix_read = fill("read_name", {"<tmp>/": "", "<sha7>": tip[:7]})
    finding_file(pdir, fix_read, (("C01", "app.py:8"),))
    files.append({"path": f"topics/{fix_read}", "repo": "host"})
    agenda = {"file": f"topics/{fix_read}", "id": "C01", "ruling": "upheld", "outcome": "agenda"}
    record(pdir, tip, [*rulings, agenda], files)
    rc, out, _ = run(repo, "record", {"<P>": "P1"})
    check("the closing run's read at the tip: its finding in a fix's own line ruled agenda with no words is refused",
          rc == 1 and f"C01 (topics/{fix_read}) is upheld in lines the phase changed, app.py:8 (added hunk" in out, out)
    record(pdir, tip, [*rulings, {"file": f"topics/{fix_read}", "id": "C01", "ruling": "rejected", "why": "toy: a stub"}], files)
    rc, out, _ = run(repo, "record", {"<P>": "P1"})
    check("with the fix slices done, C03 fixed in place by P1.REVIEW and heads at the tip, the record holds",
          rc == 0 and "record: holds for P1" in out, out)
    rc, out = sik(repo, "review", "P1", "--verdict", "pass", "--reviewer", "sikstack:slice-executor", "--note", "toy")
    check("... and review --verdict pass records", rc == 0 and "review: pass" in out, out)


def case_failed(base: Path):
    """A failed fix slice: its result.md moved aside, so the card dispatches it from its plan.md again and never says
    slice finish."""
    repo = base / "failed"
    pdir, _h = toy(repo, {"app.py": APP}, [("app.py", "line2 = 2\n", "line2 = parse(raw)\n")])
    sdir = cut(repo, pdir, "new", "P1.F1", "fix", ["app.py"])
    sik(repo, "review", "P1", "--verdict", "changes_requested", "--reviewer", "sikstack:slice-executor", "--note", "toy")
    rc, out = sik(repo, "slice", "start", "P1.F1")
    (sdir / "result.md").write_text("- status: done\n- files_changed: app.py\n", encoding="utf-8")
    _, before = sik(repo, "next", "--card")
    rc2, out2, _ = run(repo, "aside", {"<its slice folder>": str(sdir), "<n>": "1"})
    _, card = sik(repo, "next", "--card")
    check("failed: with its result.md moved aside the card dispatches it from plan.md, never slice finish",
          rc == 0 and rc2 == 0 and "slice finish P1.F1" in before and (sdir / "result-failed-1.md").is_file()
          and "dispatch from plan.md's ## Dispatch" in card and "slice finish P1.F1" not in card, (out, out2, card))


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
    rc2, out2, _ = commit(repo, ["app.py"], "docs: the comment's typo")
    check("accept: one commit", rc == 0 and rc2 == 0 and git(repo, "rev-list", "--count", f"{h}..HEAD") == "1", out + out2)
    rc, out, _ = run(repo, "rescope", {"<P>": "P1"})
    check("accept: phase scope --base HEAD^ --head HEAD prints diff=words", rc == 0 and "diff=words" in out, out)
    check("accept: no slice new (the slice folders unchanged)", sorted(p.name for p in (pdir / "slices").iterdir()) == slices_before)
    tip = git(repo, "rev-parse", "HEAD")
    rulings = [{"file": f"topics/{first}", "id": "C01", "ruling": "upheld", "outcome": "fix", "by": "P1.REVIEW"}]
    record(pdir, tip, rulings, [{"path": f"topics/{first}", "repo": "host", "head": h}])
    rc, out, _ = run(repo, "record", {"<P>": "P1"})
    check("accept: the record, heads at the new tip, holds check --no-rebuild --record", rc == 0 and "record: holds for P1" in out, out)
    # A notebook replacement the review handed over, run as written.
    text = "- the parser reads raw input once"
    rc, out, _ = run(repo, "notes", {"<P>": "P1", "<section>": "Notes for later slices", "<text>": text})
    rc2, out2 = sik(repo, "section", "P1", "Notes for later slices")
    check("notes: the handed-over sikstack section ... --replace command runs as written and replaces the section",
          rc == 0 and rc2 == 0 and text in out2, out + out2)


def case_undo(base: Path):
    """The orchestrator's in-place commit prints diff=code: undone and its files put back, so the tree is the read
    head and nothing uncommitted crosses the dispatch; its fixes are one fix slice whose plan.md carries their
    `fixed in place:` lines, the rulings by the REVIEW rewritten to it. The words fix, in a file the slice's code never
    touches, is redone from its line and at the tip; the record holds only once that slice is done and committed."""
    repo = base / "undo"
    pdir, h = toy(repo, {"app.py": APP, "util.py": UTIL, "conf.txt": CONF},
                  [("app.py", "line3 = 3\n", "line3 = parse(raw)\n# the raw input is pasred here\n"),
                   ("util.py", "1 + 2", "parse(raw)")])
    first = f"code-read-{h[:7]}.md"
    finding_file(pdir, first, (("C01", "app.py:4"), ("C02", "util.py:2")))
    # The review's in-place fixes: a words-only typo fix in app.py and an edit in util.py that is code (say its
    # precheck was skipped), each with its `fixed in place:` line.
    fixed = {"app.py": ("pasred", "parsed"), "util.py": ("parse(raw)", "parse(raw) or fail()")}
    lines = [fill("in_place", {"<file>": p, "<what>": f'"{old}" to "{new}"'}) for p, (old, new) in fixed.items()]
    for path, (old, new) in fixed.items():
        edit(repo / path, old, new)
    plant_operator(repo)
    mine = dirty(repo, fixed)
    rc, out, _ = run(repo, "stage", {"<its files>": sorted(fixed)})
    rc2, out2, _ = commit(repo, sorted(fixed), "docs: in place")
    rc3, out3, _ = run(repo, "rescope", {"<P>": "P1"})
    check("undo: the in-place commit prints diff=code", 0 == rc == rc2 == rc3 and "diff=code" in out3, out + out2 + out3)
    rc, out, _ = run(repo, "undo")
    rc2, out2, _ = run(repo, "undo_index", {"<its files>": sorted(fixed)})
    rc3, out3, _ = run(repo, "restore", {"<its files>": sorted(fixed)})
    check("undo: the soft reset, the unstage and git checkout -- <its files> leave HEAD and the tree at the read head, "
          "the operator's paths as they were (the staged one still staged)",
          0 == rc == rc2 == rc3 and git(repo, "rev-parse", "HEAD") == h and dirty(repo) == mine
          and "pasred" in (repo / "app.py").read_text(), out + out2 + out3)
    rulings = [{"file": f"topics/{first}", "id": c, "ruling": "upheld", "outcome": "fix",
                "by": fill("in_place_by", {"<P>": "P1"}).split(": ", 1)[1]} for c in ("C01", "C02")]
    files = [{"path": f"topics/{first}", "repo": "host", "head": h}]
    record(pdir, h, rulings, files)
    rc, out, _ = run(repo, "record", {"<P>": "P1"})
    check("undo: the rulings by P1.REVIEW, left as they were, are refused", rc == 1 and "P1.REVIEW" in out, out)
    rc, out = sik(repo, "review", "P1", "--verdict", "changes_requested", "--reviewer", "sikstack:slice-executor", "--note", "toy")
    rc2, out2, _ = run(repo, "new_left", {"<P>.F<n>": "P1.F1", "<P>": "P1", "<class>": "in place", "<risk>": "low"})
    sdir = pdir / "slices/P1.F1"
    (sdir / "plan.md").write_text("# in place\n\n## Promise\n\nThe in-place fixes land.\nrun: the probe\n\n"
                                  + "".join(f"- {ln}\n" for ln in lines) + "\nFiles: app.py, util.py, util_test.py.\n",
                                  encoding="utf-8")
    for r in rulings:
        r["by"] = fill("rewrite_by", {"<P>.F<n>": "P1.F1"}).split(": ", 1)[1]
    record(pdir, h, rulings, files)
    rc3, out3, _ = run(repo, "record", {"<P>": "P1"})
    check("undo: rewritten to by: P1.F1 (todo), the record still does not hold",
          0 == rc == rc2 and rc3 == 1 and "P1.F1" in out3, out + out2 + out3)
    # The orchestrator dispatches it first. The executor (stood in for) redoes each fix from its plan's line and adds
    # a test.
    sik(repo, "slice", "start", "P1.F1")
    for ln in (sdir / "plan.md").read_text(encoding="utf-8").splitlines():
        if ln.startswith("- fixed in place: "):
            path, what = ln[len("- fixed in place: "):].split(": ", 1)
            old, new = what.strip('"').split('" to "')
            edit(repo / path, old, new)
    (repo / "util_test.py").write_text("def test_fail():\n    assert True\n", encoding="utf-8")
    own = {"app.py", "util.py", "util_test.py"}
    (sdir / "result.md").write_text("- status: done\n- files_changed: " + ", ".join(sorted(own)) + "\n", encoding="utf-8")
    run(repo, "stage_new", {"<the new ones>": ["util_test.py"]})
    rc, out, _ = commit(repo, sorted(own), "fix: in place")
    tip = git(repo, "rev-parse", "HEAD")
    record(pdir, tip, rulings, files)
    rc2, out2, _ = run(repo, "record", {"<P>": "P1"})
    check("undo: committed, P1.F1 not yet finished: the record does not hold", rc == 0 and rc2 == 1 and "P1.F1" in out2,
          out + out2)
    rc, out, _ = run(repo, "finish", {"<id>": "P1.F1"})
    rc2, out2, _ = run(repo, "record", {"<P>": "P1"})
    at_tip = git(repo, "show", f"{tip}:app.py")
    check("undo: the words fix is at the tip and, P1.F1 done and committed, the record holds",
          0 == rc == rc2 and "record: holds for P1" in out2 and "parsed here" in at_tip and "pasred" not in at_tip
          and "or fail()" in git(repo, "show", f"{tip}:util.py"), out + out2)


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
        check(f"{TEXTS[src].name} names the recipe's {key} `{cmd}`", f"`{cmd}`" in texts[src] or cmd.startswith("**") and cmd in texts[src])
    for src, words in GONE.items():
        left = [w for w in words if w in texts[src]]
        check(f"{TEXTS[src].relative_to(PLUGIN / 'skills')} keeps nothing of the review's own dispatch", not left, left)
    return sandbox((case_split, case_failed, case_accept, case_undo, case_ladder), "review-fix-split-test-")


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
