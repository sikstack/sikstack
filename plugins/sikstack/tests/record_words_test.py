#!/usr/bin/env python3
"""The operator's words on a ruling (scripts/wf_record.py's R1), each case through the engine in a scratch repo made
with `sikstack init` (nothing leaves this machine).

- An upheld finding in lines the phase changed, ruled `agenda` with `words: operator: "<words>"`, holds on a waived
  gate: `check --record`, `review --verdict pass`, `pr record` before the pass and the guard's push hold let it through,
  and the gate stays waived (`gate P1` prints `required=false`);
- on a required gate the same ruling is refused, naming fix and the gate's `decision`, never the words (the gate's
  `acceptance.words` is the one store of the operator's word there): `check --record` and `gate open` refuse it before
  any word, so `gate clear` has no open gate and `close --dry-run` does not pass the gate; after a cleared gate, `pr
  record` and the guard's push hold refuse it, and let the same finding ruled `decision` through;
- nothing else becomes acceptable: `agenda` with no words (a re-read's finding in a fix's own lines included), `drop`
  or `out-of-model` with words and `decision` on a waived gate are refused, naming fix and agenda with the words;
- a `words` value not in the form `operator: "<words>"` fails `check` with one line naming the ruling;
- a required gate's `decision` opens the gate, clears with words and closes past step=gate, as before;
- a fix slice made inside the review (`slice new --kind fix` while REVIEW is in progress, finished from todo, the
  reader's re-read placed at the fix commit) makes the record hold; the guard lets an executor run `slice new` and
  `git diff` and denies it `slice finish` and `git commit`;
- the pass's lines agree with `phase archive <P>`, and name it only when nothing is left to close: with a recorded PR
  branch not merged, or product files and no branch, they name the close and no archive command.

`--unchanged` runs only the cases that read the same before this change and after it, asserting only what both hold
(an older engine refuses a ruling with `words` as an unknown key: still a refusal). Each check prints PASS or FAIL; the
exit is 1 when any failed. Run by smoke.sh's Test 89, or alone:

    python3 plugins/sikstack/tests/record_words_test.py [<plugin folder>] [--unchanged]
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ARGS = [a for a in sys.argv[1:] if a != "--unchanged"]
FULL = "--unchanged" not in sys.argv[1:]
PLUGIN = Path(ARGS[0] if ARGS else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
GUARD = PLUGIN / "hooks" / "guard.py"
FAILS = []
ENV = {}
WORDS = 'operator: "accept; file the two suggestions"'
CHANGED = "is upheld in lines the phase changed, app.py:3 (added hunk +3,1), and ruled"
FIX_ALT = "fix it in this round (outcome fix, by a done fix slice"  # both engines; the head's goes on with FIX_IN_PLACE
FIX_IN_PLACE = f"{FIX_ALT}, or by P1.REVIEW for a fix made in place)"
WORDS_ALT = "or file it on the agenda with the operator's words (outcome agenda, words: operator: \"<their literal words>\")"
REQUIRED_WORDS = f"{CHANGED} agenda with words, which file a finding only on a waived gate (a required gate keeps the operator's words on the gate)"
DECISION_ALT = "or, on this required gate, a decision for the walkthrough (the operator's call)"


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


def guard(repo, cmd, agent=None, reason=False):
    """The guard's decision for this Bash call in `repo` (the session's own): deny, ask, or pass when it prints nothing;
    with `reason`, (decision, its reason)."""
    hook = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(repo)}
    if agent:
        hook["agent_type"] = agent
    proc = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(hook), capture_output=True, text=True,
                          env=dict(ENV, CLAUDE_PROJECT_DIR=str(repo)), cwd=str(repo))
    out = json.loads(proc.stdout)["hookSpecificOutput"] if proc.stdout.strip() else {}
    got = out.get("permissionDecision", "pass")
    return (got, out.get("permissionDecisionReason", "")) if reason else got


class Phase:
    """A scratch repo whose P1 (gate waived, or required) adds `c` as app.py:3, on main or on its recorded PR branch."""

    def __init__(self, base: Path, gate="waive", branch=None):
        self.repo = base
        base.mkdir(parents=True)
        git(base, "init", "-q", "-b", "main")
        (base / "app.py").write_text("a\nb\n", encoding="utf-8")
        git(base, "add", "-A")
        git(base, "commit", "-qm", "chore: base")
        gate_args = ("gate", "P1", "require") if gate == "require" else ("gate", "P1", "waive", "--note", "toy")
        for args in (("init",), ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy"), gate_args,
                     ("slice", "status", "P1.DECOMP", "done")) + ((("pr", "branch", "P1", "--name", branch),) if branch else ()):
            rc, out = sik(base, *args)
            assert rc == 0, (args, out)
        self.pdir = base / ".sikstack/works/phases/active/P1"
        self.commit_line("c", "feat: c")

    def head(self):
        return git(self.repo, "rev-parse", "HEAD")

    def commit_line(self, text, msg):
        with open(self.repo / "app.py", "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
        git(self.repo, "commit", "-qam", msg)
        return self.head()

    def findings(self, name, cid, ev):
        (self.pdir / "topics").mkdir(parents=True, exist_ok=True)
        (self.pdir / "topics" / name).write_text(f"### {cid} · failure paths · minor · confirmed\n\n**Evidence.** `{ev}`\n",
                                                 encoding="utf-8")

    def record(self, rulings, files):
        rec = {"heads": {"host": self.head()}, "rulings": rulings,
               "code_reader": {"files": [dict(f, repo="host") for f in files]}}
        (self.pdir / "topics" / "review-record.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")

    def one(self, **ruling):
        """The record of one finding, C01 at app.py:3 (the phase's own line), read at the tip and ruled upheld so."""
        self.findings("code-read.md", "C01", "app.py:3")
        self.record([dict({"file": "topics/code-read.md", "id": "C01", "ruling": "upheld"}, **ruling)],
                    [{"path": "topics/code-read.md", "head": self.head()}])

    def holds(self):
        return sik(self.repo, "check", "--no-rebuild", "--record", "P1")

    def attempt(self, *args):
        """`review P1 --verdict pass` (or `args`), then the workspace put back, so one phase tries many records."""
        ws = self.repo / ".sikstack"
        git(ws, "add", "-A")
        subprocess.run(["git", "commit", "-qm", "snap"], cwd=str(ws), capture_output=True, env=ENV)
        rc, out = sik(self.repo, *(args or ("review", "P1", "--verdict", "pass")))
        git(ws, "reset", "-q", "--hard", "HEAD")
        git(ws, "clean", "-qfd")
        return rc, out


def required_line(p):
    return next((ln for ln in sik(p.repo, "gate", "P1")[1].splitlines() if ln.startswith("required=")), None)


def case_words_hold(base):
    """agenda + words on the phase's own line holds on a waived gate; the gate stays waived."""
    p = Phase(base / "waive")
    p.one(outcome="agenda", words=WORDS)
    rc, out = p.holds()
    check("waived gate: agenda + words on a changed line holds at check --record", rc == 0 and "record: holds for P1 (R0-R1)" in out, out)
    rc, out = p.attempt()
    check("waived gate: review --verdict pass records it", rc == 0 and "phase P1 review: pass (status -> done)" in out, out)
    names_close = lambda o: "Do NOT archive" not in o and "phase archive" not in o and "close P1`" in o
    check("product files and no branch: the pass names the close and no archive command (code-read-0215520 C04)", names_close(out), out)
    check("waived gate: the gate still reads required=false", required_line(p) == "required=false", required_line(p))
    rc, out = sik(p.repo, "pr", "record", "P1", "--waive", "--note", "toy")
    assert rc == 0, out
    rc, out = p.attempt()
    check("the pass's lines agree with phase archive once nothing is left to close (PR waived)",
          rc == 0 and "Do NOT archive" not in out and "phase archive P1` (this phase)" in out, out)
    b = Phase(base / "waive-branch", branch="feat/w")
    b.one(outcome="agenda", words=WORDS)
    rc, out = b.attempt()
    check("a recorded branch not yet closed: the pass names the close and no archive command (code-read-0215520 C04)",
          rc == 0 and names_close(out), out)


def case_required_words_refused(base):
    """On a required gate, agenda + words is refused before any operator word (the gate holds their words): check
    --record and gate open refuse it, naming fix and decision, never the words; gate clear then has no open gate to
    clear and close --dry-run does not pass the gate (code-read-0215520 C01)."""
    p = Phase(base / "require", gate="require")
    p.one(outcome="agenda", words=WORDS)
    rc, out = p.holds()
    check("required gate: agenda + words on a changed line is refused at check --record, naming fix and decision, not the words",
          rc == 1 and f"C01 (topics/code-read.md) {REQUIRED_WORDS}" in out and FIX_IN_PLACE in out and DECISION_ALT in out
          and WORDS_ALT not in out, out)
    rc, out = sik(p.repo, "gate", "P1", "open", "--walkthrough", "walk it")
    check("required gate: gate open is refused on agenda + words", rc != 0 and "acceptance gate OPEN" not in out and REQUIRED_WORDS in out, out)
    rc2, out2 = sik(p.repo, "gate", "P1", "clear", "--words", "no, fix C01 before this lands")
    rc3, out3 = sik(p.repo, "close", "P1", "--dry-run")
    check("required gate: gate clear has no open gate and close --dry-run does not pass the gate",
          rc2 != 0 and "step=gate state=done" not in out3, f"{out2} // {out3}")
    check("required gate: the gate still reads required=true", required_line(p) == "required=true", required_line(p))


def case_refused(base):
    """Each refusal holds at both engines; the head's names fix and agenda with the words."""
    p = Phase(base / "w")
    for name, ruling, outcome in (("agenda with no words", {"outcome": "agenda"}, "agenda"),
                                  ("drop with words", {"outcome": "drop", "words": WORDS}, "drop"),
                                  ("out-of-model with words", {"outcome": "out-of-model", "words": WORDS}, "out-of-model"),
                                  ("decision on a waived gate", {"outcome": "decision"}, "decision")):
        p.one(**ruling)
        rc, out = p.holds()
        rc2, out2 = p.attempt()
        ok = rc == 1 and rc2 != 0 and "review: pass" not in out2
        if name == "agenda with no words" or FULL:
            ok = ok and f"C01 (topics/code-read.md) {CHANGED} {outcome}" in out and FIX_ALT in out
        if FULL:
            ok = ok and FIX_IN_PLACE in out and WORDS_ALT in out and ("words" not in ruling or "with words, which file only an agenda outcome" in out)
        check(f"waived gate, changed line, {name}: check --record and review --verdict pass refuse it", ok, f"{out} // {out2}")


def case_malformed(base):
    p = Phase(base / "m")
    for bad in ("", "file them", 'operator: ""', 'user: "file them"', 42, None, ["operator: \"x\""]):
        p.one(outcome="agenda", words=bad)
        rc, out = sik(p.repo, "check", "--no-rebuild")
        lines = [ln for ln in out.splitlines() if "rulings[0]" in ln]
        ok = rc == 1 and len(lines) == 1
        if FULL:
            ok = ok and f"rulings[0]: words {bad!r}: expected operator: \"<their literal words>\"" in lines[0]
        check(f"words {bad!r} fails check with one line naming the ruling", ok, out)


def case_required_decision(base):
    """Unchanged: a required gate's decision opens the gate, clears with the operator's words, closes past the gate."""
    p = Phase(base / "r", gate="require")
    p.one(outcome="decision")
    rc, out = sik(p.repo, "gate", "P1", "open", "--walkthrough", "walk it")
    rc2, out2 = sik(p.repo, "gate", "P1", "clear", "--words", "accept")
    rc3, out3 = sik(p.repo, "close", "P1", "--dry-run")
    check("required gate, changed line, decision: gate open holds, gate clear --words clears, close --dry-run passes the gate",
          rc == 0 and rc2 == 0 and "step=gate state=done" in out3, f"{out} // {out2} // {out3}")


def _pr_phase(base, name, gate="waive"):
    """A phase on its recorded PR branch feat/<name>, its PR body written and the stub gh's view at its tip."""
    p = Phase(base / name, gate=gate, branch=f"feat/{name}")
    (p.pdir / "topics").mkdir(parents=True, exist_ok=True)
    (p.pdir / "topics" / "pr-body.md").write_text("## Summary\n\nc.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne line.\n\n"
                                                  "## Why\n\nIt was asked.\n\n## Related issue\n\nNone.\n", encoding="utf-8")
    (base / "view.json").write_text(json.dumps({"state": "OPEN", "isDraft": False, "headRefOid": p.head(),
                                                "updatedAt": "2026-12-10T00:00:00Z", "comments": []}) + "\n", encoding="utf-8")
    return p


def case_pr_and_guard(base):
    """pr record before the pass (mode pr) and the guard's push hold read the record as the pass does, on each gate."""
    base.mkdir(parents=True)
    bin_dir = base / "bin"
    bin_dir.mkdir()
    view = base / "view.json"
    (bin_dir / "gh").write_text(f'#!/bin/sh\n[ "$1 $2" = "pr view" ] && [ -f "{view}" ] && {{ cat "{view}"; exit 0; }}\n'
                                'echo "stub: no such PR" >&2; exit 1\n', encoding="utf-8")
    (bin_dir / "gh").chmod(0o755)
    ENV["PATH"] = f"{bin_dir}{os.pathsep}{ENV.get('PATH', '')}"
    case_pr_and_guard_required(base)
    p = _pr_phase(base, "h")
    p.one(outcome="agenda")
    check("guard: a push of the PR branch is held on agenda with no words", guard(p.repo, "git push -u origin feat/h") == "deny")
    rc, out = p.attempt("pr", "record", "P1", "--url", "https://github.com/acme/toy/pull/1")
    check("pr record before the pass is refused on agenda with no words", rc == 1 and f"{CHANGED} agenda" in out, out)
    if FULL:
        p.one(outcome="agenda", words=WORDS)
        check("guard: the push is let through on agenda + words", guard(p.repo, "git push -u origin feat/h") == "pass")
        rc, out = p.attempt("pr", "record", "P1", "--url", "https://github.com/acme/toy/pull/1")
        check("pr record before the pass records on agenda + words",
              rc == 0 and "pr_branch=host:feat/h base=main url=https://github.com/acme/toy/pull/1" in out, out)


def case_pr_and_guard_required(base):
    """A required gate opened on decision and cleared with the operator's words: pr record and the guard's push hold let
    decision through and, at this engine, refuse the same finding ruled agenda + words (the gate holds the words)."""
    p = _pr_phase(base, "q", gate="require")
    p.one(outcome="decision")
    for args in (("gate", "P1", "open", "--walkthrough", "walk it"), ("gate", "P1", "clear", "--words", "accept")):
        rc, out = sik(p.repo, *args)
        assert rc == 0, (args, out)
    push, url = "git push -u origin feat/q", "https://github.com/acme/toy/pull/2"
    check("required gate, cleared: guard lets the push through on decision", guard(p.repo, push) == "pass")
    rc, out = p.attempt("pr", "record", "P1", "--url", url)
    check("required gate, cleared: pr record before the pass records on decision", rc == 0 and f"url={url}" in out, out)
    if FULL:
        p.one(outcome="agenda", words=WORDS)
        got, why = guard(p.repo, push, reason=True)
        check("required gate, cleared: guard holds the push on agenda + words, naming the refusal",
              got == "deny" and REQUIRED_WORDS in why, f"{got}: {why}")
        rc, out = p.attempt("pr", "record", "P1", "--url", url)
        check("required gate, cleared: pr record before the pass is refused on agenda + words",
              rc == 1 and REQUIRED_WORDS in out and DECISION_ALT in out, out)


def case_fix_in_review(base):
    """A fix slice made inside the review, finished from todo, its re-read placed at the fix commit."""
    p = Phase(base / "f")
    h1 = p.head()
    sj = p.pdir / "slices/P1.REVIEW/slice.json"
    sj.write_text(json.dumps(dict(json.loads(sj.read_text(encoding="utf-8")), status="in_progress"), indent=2) + "\n", encoding="utf-8")
    p.findings("code-read.md", "C01", "app.py:3")
    rc, out = sik(p.repo, "slice", "new", "--phase", "P1", "--slice", "P1.F1", "--name", "fix C01", "--kind", "fix", "--depends-on", "none")
    check("slice new --kind fix while REVIEW is in progress", rc == 0, out)
    h2 = p.commit_line("d", "fix: C01")
    second = f"code-read-{h2[:7]}.md"
    p.findings(second, "C01", "app.py:4")  # the re-read's finding sits in the fix's own line
    rc, out = sik(p.repo, "slice", "finish", "P1.F1", "--outcome", "fixed in the review")
    check("slice finish P1.F1 straight from todo", rc == 0, out)
    files = [{"path": "topics/code-read.md", "head": h1}, {"path": f"topics/{second}", "head": h2}]
    fixed = {"file": "topics/code-read.md", "id": "C01", "ruling": "upheld", "outcome": "fix", "by": "P1.F1"}
    p.record([fixed, {"file": f"topics/{second}", "id": "C01", "ruling": "rejected", "why": "not a regression"}], files)
    rc, out = p.holds()
    rc2, out2 = p.attempt()
    check("the record holds on the fix by P1.F1 and the re-read ruled, and the pass records", rc == 0 and rc2 == 0, f"{out} // {out2}")
    p.record([fixed, {"file": f"topics/{second}", "id": "C01", "ruling": "upheld", "outcome": "agenda"}], files)
    rc, out = p.holds()
    check("a re-read's finding in the fix's own lines ruled agenda with no words is refused",
          rc == 1 and f"C01 (topics/{second}) is upheld in lines the phase changed, app.py:4" in out and FIX_ALT in out, out)
    if FULL:
        p.record([fixed, {"file": f"topics/{second}", "id": "C01", "ruling": "upheld", "outcome": "agenda", "words": WORDS}], files)
        rc, out = p.holds()
        check("... and holds ruled agenda with the operator's words", rc == 0, out)
    for cmd, want in (("sikstack slice new --phase P1 --slice P1.F2 --name x --kind fix --depends-on none", "pass"),
                      (f"git -C {p.repo} diff --binary HEAD", "pass"), ("sikstack slice finish P1.F2", "deny"), ("git commit -qam fix", "deny")):
        got = guard(p.repo, cmd, agent="sikstack:slice-executor")
        check(f"guard, slice-executor: {cmd.split(' --')[0].replace(str(p.repo), '<repo>')} -> {want}", got == want, got)


CASES = (("words-hold", case_words_hold, False), ("required-words-refused", case_required_words_refused, False),
         ("refused", case_refused, True), ("malformed", case_malformed, True),
         ("required-decision", case_required_decision, True), ("pr-and-guard", case_pr_and_guard, True),
         ("fix-in-review", case_fix_in_review, True))


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="record-words-test-"))
    try:
        home = base / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                   CLAUDE_CONFIG_DIR=str(home / "claude"), PYTHONDONTWRITEBYTECODE="1")
        for name, fn, unchanged in CASES:
            if FULL or unchanged:
                try:
                    fn(base / name)
                except Exception as exc:  # noqa: BLE001 - a broken setup is a failed case, never a crash
                    check(f"case {name} ran", False, repr(exc))
        return 1 if FAILS else 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
