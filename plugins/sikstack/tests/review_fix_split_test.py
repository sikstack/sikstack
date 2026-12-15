#!/usr/bin/env python3
"""Fixes made inside the review, split into one commit per class (skills/review-phase/reference/rounds.md, *Fixes
inside the review*): the recipe's commands, read from that file and run as written, through the engine in a scratch
repo made with `sikstack init` (nothing leaves this machine).

A phase changes two lines of app.py; the review's first read upholds one finding on each (two classes). The review
executor fixes both in the one file, the second class adding a new file too, by the executor's commands (a fix slice
per class by `slice new`, each class staged, a tree per class, the patch between consecutive trees); the orchestrator
commits them by its commands (the index reset, each patch applied to the index, a commit and `slice finish` each):

- each commit holds exactly one class (its own hunk, the new file only in the second), and the last commit's tree is
  the tree the reader read (the working tree at the executor's return); `git diff HEAD` prints nothing after;
- while the fix slices are `todo` the record does not hold (R1 names the fix slice not done); once they are finished,
  the fix read's entry given its head and `heads` the tip, `check --record` holds and `review --verdict pass` records;
- the fix read, named as rounds.md names it (with no sha, so R1 never places it at the read's base) and listed with
  no head, or by its per-repo name, or given its head, places its finding in a fix's own line among the lines the
  phase changed: ruled agenda with no words, the record is refused (code-read-0215520 C03);
- every command and file name the test uses is in rounds.md, backticked, as the test names it (RECIPE), so the text
  and the run cannot drift.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 90, or alone:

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
ROUNDS = PLUGIN / "skills" / "review-phase" / "reference" / "rounds.md"
# The recipe, as rounds.md writes it (each backticked there): the executor's, then the orchestrator's.
RECIPE = {
    "tree": "git write-tree",
    "new": 'sikstack slice new --phase <P> --slice <P>.F<n> --name "<class>" --kind fix',
    "stage": "git add -- <its files>",
    "patch": "git diff --binary --output=<its slice folder>/fix.patch <t(k-1)> <tk>",
    "unstage": "git reset -q",
    "apply": "git apply --cached <its fix.patch>",
    "commit": "git commit",
    "finish": "sikstack slice finish <id>",
    "empty": "git diff HEAD",
    "record": "check --no-rebuild --record <P>",
    # The fix read's file names (not commands): no sha in them, so R1 never reads the read's base as its head.
    "fix_read": "code-read-fix-<P>.F<n>.md",
    "fix_read_repo": "code-read-<repo>-fix-<P>.F<n>.md",
}
FAILS = []
ENV = {}
APP = "".join(f"line{i} = {i}\n" for i in range(1, 9))


def fill(key, subs):
    """A recipe file name with its placeholders filled: one left unfilled (a new one, say a sha) is a setup failure."""
    out = RECIPE[key]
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
    subs, words, cmd = subs or {}, [], RECIPE[key]
    marks = {f"@@{i}@@": val for i, val in enumerate(subs.values())}
    for mark, ph in zip(marks, subs):  # a placeholder may hold a space: mark it before the split
        cmd = cmd.replace(ph, mark)
    for tok in shlex.split(cmd):
        if isinstance(marks.get(tok), list):
            words.extend(marks[tok])
            continue
        for mark, val in marks.items():
            tok = tok.replace(mark, val) if isinstance(val, str) else tok
        words.append(tok)
    argv = [sys.executable, str(ENG), *words[1:]] if words[0] == "sikstack" else (
        [sys.executable, str(ENG), *words] if words[0] == "check" else words)
    rc, out, stdout = proc(cwd, [*argv, *extra])
    return rc, out, stdout.strip()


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


def case_split(base: Path):
    repo = base / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    (repo / "app.py").write_text(APP, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: base")
    for args in (("init",), ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy"),
                 ("gate", "P1", "waive", "--note", "toy"), ("slice", "status", "P1.DECOMP", "done")):
        rc, out = sik(repo, *args)
        assert rc == 0, (args, out)
    pdir = repo / ".sikstack/works/phases/active/P1"
    (pdir / "topics").mkdir(parents=True, exist_ok=True)
    edit(repo / "app.py", "line2 = 2\n", "line2 = parse(raw)\n")
    edit(repo / "app.py", "line7 = 7\n", "line7 = open(path).read()\n")
    git(repo, "commit", "-qam", "feat: the phase's two lines")
    h = git(repo, "rev-parse", "HEAD")
    sj = pdir / "slices/P1.REVIEW/slice.json"
    data = json.loads(sj.read_text(encoding="utf-8"))
    data["status"] = "in_progress"
    sj.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    first = f"code-read-{h[:7]}.md"
    finding_file(pdir, first, (("C01", "app.py:2"), ("C02", "app.py:7")))

    # The review executor: a tree first, then each class staged before the next is edited.
    rc, out, t_prev = run(repo, "tree")
    assert rc == 0, out
    classes = (("P1.F1", "parse fails open", [("app.py", "line2 = parse(raw)\n", "line2 = parse(raw) or fail()\n")], {}),
               ("P1.F2", "unclosed file", [("app.py", "line7 = open(path).read()\n", "line7 = read_closed(path)\nclose_all()\n")],
                {"app_test.py": "def test_read_closed():\n    assert True\n"}))
    trees = [t_prev]
    for sid, name, edits, new_files in classes:
        rc, out, _ = run(repo, "new", {"<P>.F<n>": sid, "<P>": "P1", "<class>": name})
        check(f"the executor's slice new makes {sid} (kind fix) while the review is in progress", rc == 0, out)
        sdir = pdir / "slices" / sid
        (sdir / "plan.md").write_text(f"# {name}\n\nIts cases: the probe.\n", encoding="utf-8")
        (sdir / "result.md").write_text("status: done\n", encoding="utf-8")
        for path, old, new in edits:
            edit(repo / path, old, new)
        for path, text in new_files.items():
            (repo / path).write_text(text, encoding="utf-8")
        files = sorted({e[0] for e in edits} | set(new_files))
        rc, out, _ = run(repo, "stage", {"<its files>": files})
        assert rc == 0, out
        rc, out, t_k = run(repo, "tree")
        assert rc == 0, out
        rc, out, _ = run(repo, "patch", {"<its slice folder>": str(sdir), "<t(k-1)>": t_prev, "<tk>": t_k})
        check(f"{sid}'s patch is the diff between consecutive trees", rc == 0 and (sdir / "fix.patch").is_file(), out)
        trees.append(t_k)
        t_prev = t_k
    read_tree = trees[-1]
    fix_read = fill("fix_read", {"<P>.F<n>": classes[0][0]})
    # The fix read finds something in a fix's own line: app.py:8, the second class's added line (at <h> an unchanged one).
    finding_file(pdir, fix_read, (("C01", "app.py:8"),))
    agenda = {"file": f"topics/{fix_read}", "id": "C01", "ruling": "upheld", "outcome": "agenda"}
    rulings = [{"file": f"topics/{first}", "id": "C01", "ruling": "upheld", "outcome": "fix", "by": "P1.F1"},
               {"file": f"topics/{first}", "id": "C02", "ruling": "upheld", "outcome": "fix", "by": "P1.F2"}, agenda]
    files = [{"path": f"topics/{first}", "repo": "host", "head": h}, {"path": f"topics/{fix_read}", "repo": "host"}]
    record(pdir, h, rulings, files)
    rc, out = sik(repo, "check", "--no-rebuild")
    check("the executor's record keeps the workflow state valid (plain check)", rc == 0, out)
    rc, out, _ = run(repo, "record", {"<P>": "P1"})
    check("while the fix slices are todo the review's own record does not hold (R1: not done)",
          rc == 1 and "P1.F1" in out, out)

    # The orchestrator: the index back to HEAD, then per fix slice its patch, a commit and slice finish.
    rc, out, _ = run(repo, "unstage")
    check("git reset -q keeps the tree the reader read", rc == 0 and git(repo, "status", "--porcelain") != "", out)
    commits = []
    for sid, name, _edits, _new in classes:
        rc, out, _ = run(repo, "apply", {"<its fix.patch>": str(pdir / "slices" / sid / "fix.patch")})
        check(f"{sid}'s patch applies to the index", rc == 0, out)
        rc, out, _ = run(repo, "commit", extra=("-q", "-m", f"fix: {name}"))
        check(f"{sid} commits", rc == 0, out)
        commits.append(git(repo, "rev-parse", "HEAD"))
        rc, out, _ = run(repo, "finish", {"<id>": sid})
        check(f"{sid} finishes from todo", rc == 0, out)
    for i, c in enumerate(commits):
        check(f"commit {i + 1}'s tree is the executor's tree after class {i + 1}",
              git(repo, "rev-parse", f"{c}^{{tree}}") == trees[i + 1])
    one = git(repo, "show", "--format=", "--name-only", commits[0]).split()
    two = git(repo, "show", "--format=", "--name-only", commits[1]).split()
    d1 = git(repo, "show", "--format=", commits[0])
    d2 = git(repo, "show", "--format=", commits[1])
    check("the first commit holds only the first class", one == ["app.py"] and "or fail()" in d1 and "read_closed" not in d1, d1)
    check("the second commit holds only the second class and the new file",
          two == ["app.py", "app_test.py"] and "read_closed" in d2 and "or fail()" not in d2, d2)
    rc, out, stdout = run(repo, "empty")
    check("git diff HEAD prints nothing after the last commit (the last tree is the tree the reader read)",
          rc == 0 and stdout == "" and git(repo, "rev-parse", "HEAD^{tree}") == read_tree
          and git(repo, "status", "--porcelain") == "", out)
    tip = git(repo, "rev-parse", "HEAD")
    # The fix read as the executor names it (no head) and as the orchestrator completes it (head the last fix commit):
    # either way a finding in a fix's own line, ruled agenda with no words, is in lines the phase changed.
    refused = "is upheld in lines the phase changed, app.py:8 (added hunk"
    per_repo = fill("fix_read_repo", {"<repo>": "host", "<P>.F<n>": classes[0][0]})
    for label, fname, head in (("rounds.md's name, no head yet", fix_read, None),
                               ("rounds.md's per-repo name, no head yet", per_repo, None),
                               ("rounds.md's name, head the last fix commit", fix_read, tip)):
        if fname != fix_read:
            (pdir / "topics" / fix_read).rename(pdir / "topics" / fname)
        files[1] = dict({"path": f"topics/{fname}", "repo": "host"}, **({"head": head} if head else {}))
        rulings[2] = dict(agenda, file=f"topics/{fname}")
        record(pdir, tip, rulings, files)
        rc, out, _ = run(repo, "record", {"<P>": "P1"})
        check(f"the fix read named by {label}: its finding in a fix's own line ruled agenda with no words is refused",
              rc == 1 and f"C01 (topics/{fname}) {refused}" in out, out)
        if fname != fix_read:
            (pdir / "topics" / fname).rename(pdir / "topics" / fix_read)
    rulings[2] = {"file": f"topics/{fix_read}", "id": "C01", "ruling": "rejected", "why": "toy: the test is a stub"}
    record(pdir, tip, rulings, files)
    rc, out, _ = run(repo, "record", {"<P>": "P1"})
    check("with the fix slices finished, the fix read at the last fix commit and heads at the tip, the record holds",
          rc == 0 and "record: holds for P1" in out, out)
    rc, out = sik(repo, "review", "P1", "--verdict", "pass", "--reviewer", "sikstack:slice-executor", "--note", "toy")
    check("... and review --verdict pass records", rc == 0 and "review: pass" in out, out)


def main() -> int:
    text = " ".join(ROUNDS.read_text(encoding="utf-8").split())
    for key, cmd in RECIPE.items():
        check(f"rounds.md names the recipe's {key} `{cmd}`", f"`{cmd}`" in text)
    base = Path(tempfile.mkdtemp(prefix="review-fix-split-test-"))
    try:
        home = base / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                   CLAUDE_CONFIG_DIR=str(home / "claude"), PYTHONDONTWRITEBYTECODE="1")
        try:
            case_split(base / "split")
        except Exception as exc:  # noqa: BLE001 - a broken setup is a failed case, never a crash
            check("case split ran", False, repr(exc))
        return 1 if FAILS else 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
