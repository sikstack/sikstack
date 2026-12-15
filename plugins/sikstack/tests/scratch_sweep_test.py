#!/usr/bin/env python3
"""`close <P>` sweeps the phase's leftover scratch worktrees (P156, scripts/wf_scratch.py), through the engine in a
scratch multi-repo host made with `sikstack init` and `repo add` (nothing leaves this machine). The scratch form: a
detached worktree in `mktemp -d "${TMPDIR:-/tmp}/sikstack-<P>-XXXXXX"`, its installs in their own `git init` subfolder.
Left on purpose (agents that "died"), beside folders the sweep must never touch:

- swept: P1's scratch on the host (holding a `git init` subfolder with a commit and an untracked file) and on repo alpha
  (`--no-checkout`), and one of alpha's whose folder is gone (its registration pruned);
- untouched: P1-ab's (another phase whose id starts with P1), P2's, a plain `mktemp -d` folder by P1's name that git
  never registered, a registered worktree by P1's name not directly under the temp root, and a locked one of P1's
  (kept, named);
- `close P1 --dry-run` names the four it would act on and changes nothing; the close removes three, prunes one, names
  the locked one as kept on its check step; a second close finds none.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 96, or alone:

    python3 plugins/sikstack/tests/scratch_sweep_test.py [<plugin folder>]
"""
from __future__ import annotations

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


def check(name, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond else f" -- {detail}"))
    if not cond:
        FAILS.append(name)


def git(cwd, *args, ok=True):
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    if ok and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} in {cwd}: {proc.stderr or proc.stdout}")
    return proc.stdout.strip()


def sik(cwd, *args):
    proc = subprocess.run([sys.executable, str(ENG), *args], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def mktemp(phase: str, under=None) -> Path:
    """`mktemp -d "${TMPDIR:-/tmp}/sikstack-<phase>-XXXXXX"` (or under `under`), resolved as git records it."""
    proc = subprocess.run(["mktemp", "-d", f"{under or tempfile.gettempdir()}/sikstack-{phase}-XXXXXX"],
                          capture_output=True, text=True, check=True)
    return Path(proc.stdout.strip()).resolve()


def registered(repo: Path) -> list:
    return [line[len("worktree "):] for line in git(repo, "worktree", "list", "--porcelain").splitlines()
            if line.startswith("worktree ")]


def build(base: Path) -> Path:
    """A multi-repo host with repo alpha and a phase P1 that passed (gate waived, no PR): ready for `close P1`."""
    host = base / "host"
    alpha = host / "alpha"
    alpha.mkdir(parents=True)
    git(alpha, "init", "-q", "-b", "main")
    (alpha / "alpha.txt").write_text("alpha\n", encoding="utf-8")
    git(alpha, "add", "-A")
    git(alpha, "commit", "-qm", "feat: alpha")
    git(host, "init", "-q", "-b", "main")
    git(host, "commit", "-q", "--allow-empty", "-m", "chore: start the host history")
    for args in (("init",), ("repo", "add", "alpha"), ("init",), ("phase", "new", "--phase", "P1", "--name", "Sweep", "--objective", "x"),
                 ("gate", "P1", "waive", "--note", "none"), ("slice", "finish", "P1.DECOMP", "--outcome", "cut"),
                 ("slice", "start", "P1.REVIEW")):
        rc, out = sik(host, *args)
        assert rc == 0, (args, out)
    (host / ".sikstack/works/phases/active/P1/slices/P1.REVIEW/result.md").write_text("# result\n\ndone\n", encoding="utf-8")
    for args in (("pr", "record", "P1", "--waive", "--note", "no product"), ("slice", "finish", "P1.REVIEW", "--outcome", "done"),
                 ("review", "P1", "--verdict", "pass", "--reviewer", "smoke")):
        rc, out = sik(host, *args)
        assert rc == 0, (args, out)
    git(host / ".sikstack", "add", "-A")
    git(host / ".sikstack", "commit", "-qm", "chore(works): P1 passed")
    return host


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="scratch-sweep-test-")).resolve()
    made = []  # every scratch folder this test made under the temp root, removed at the end whatever happened
    hosts = []
    try:
        home = base / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                   CLAUDE_CONFIG_DIR=str(home / "claude"), PYTHONDONTWRITEBYTECODE="1")
        try:
            host = build(base)
        except Exception as exc:  # noqa: BLE001 - a broken setup is a failed check, never a crash
            check("the passed phase was built", False, repr(exc))
            return 1
        alpha = host / "alpha"
        hosts += [host, alpha]
        # what the sweep takes
        on_host = mktemp("P1"); made.append(on_host)
        git(host, "worktree", "add", "--detach", str(on_host))
        install = on_host / "probe"
        git(on_host, "init", "-q", "probe")
        (install / "f.txt").write_text("x\n", encoding="utf-8")
        git(install, "add", "-A")
        git(install, "commit", "-qm", "probe")
        (install / "untracked.txt").write_text("y\n", encoding="utf-8")
        on_alpha = mktemp("P1"); made.append(on_alpha)
        git(alpha, "worktree", "add", "--detach", "--no-checkout", str(on_alpha))
        gone = mktemp("P1"); made.append(gone)
        git(alpha, "worktree", "add", "--detach", "--no-checkout", str(gone))
        os.rename(str(gone), str(base / "gone-moved-away"))
        # what it never touches
        other_phase = mktemp("P1-ab"); made.append(other_phase)
        git(alpha, "worktree", "add", "--detach", "--no-checkout", str(other_phase))
        p2 = mktemp("P2"); made.append(p2)
        git(host, "worktree", "add", "--detach", "--no-checkout", str(p2))
        plain = mktemp("P1"); made.append(plain)
        (plain / "keep.txt").write_text("keep\n", encoding="utf-8")
        nested = base / "deeper"
        nested.mkdir()
        not_root = mktemp("P1", under=nested)
        git(host, "worktree", "add", "--detach", "--no-checkout", str(not_root))
        locked = mktemp("P1"); made.append(locked)
        git(host, "worktree", "add", "--detach", "--no-checkout", "--lock", str(locked))

        before = (registered(host), registered(alpha))
        rc, out = sik(host, "close", "P1", "--dry-run")
        line = next((x for x in out.splitlines() if x.startswith("step=check ")), "")
        check("close --dry-run names the four scratch worktrees of P1 (the gone one and the locked one marked) and nothing else",
              rc == 0 and all(str(p) in line for p in (on_host, on_alpha, gone, locked)) and "folder gone" in line and "locked: kept" in line
              and not any(str(p) in line for p in (other_phase, p2, plain, not_root)), out)
        check("the dry run changed nothing", (registered(host), registered(alpha)) == before and on_host.is_dir() and on_alpha.is_dir(), out)

        rc, out = sik(host, "close", "P1")
        line = next((x for x in out.splitlines() if x.startswith("step=check ")), "")
        check("the close removes P1's two live scratch worktrees, the git init install inside one with them",
              rc == 0 and not on_host.exists() and not on_alpha.exists() and "removed 2 leftover scratch worktree(s)" in line, out)
        check("it prunes the registration whose folder was gone", "pruned 1 whose folder was gone" in line
              and str(gone) not in registered(alpha), f"{line} / {registered(alpha)}")
        check("it keeps the locked one and names it", "kept 1" in line and locked.is_dir() and str(locked) in registered(host), line)
        check("another phase's (P1-ab, P2), an unregistered folder by P1's name and one not directly under the temp root are untouched",
              str(other_phase) in registered(alpha) and str(p2) in registered(host) and str(not_root) in registered(host)
              and other_phase.is_dir() and p2.is_dir() and not_root.is_dir() and (plain / "keep.txt").read_text() == "keep\n", out)
        rc, out = sik(host, "close", "P1")
        line = next((x for x in out.splitlines() if x.startswith("step=check ")), "")
        check("a second close sweeps nothing more than the locked one", "removed" not in line and "pruned" not in line, out)
        return 1 if FAILS else 0
    finally:
        for repo in hosts:
            for path in made + [p for p in (base / "deeper").glob("*")]:
                subprocess.run(["git", "worktree", "remove", "-f", "-f", str(path)], cwd=str(repo), capture_output=True, env=ENV)
        for path in made:
            shutil.rmtree(path, ignore_errors=True)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
