#!/usr/bin/env python3
"""Teardown treats test-runner results and build output as caches, untracked as well as ignored (P156,
scripts/wf_discard.py `_worktree_dirt`), each case through the engine in a scratch multi-repo host made with
`sikstack init` and `repo add` (nothing leaves this machine). A merged worktree set (host worktree + repo alpha's):

- refused: beside the caches, an untracked `tools/` holding only `out/report.txt` (an `out/` with no `_next/`), an
  unknown untracked `my notes.txt`, an untracked `mix/` of a cache and a file, an untracked `results/` holding a
  hand-made file in a `test-results/` with no Playwright file, an untracked `reports/` whose `playwright-report/`
  holds `data/` and no `index.html`, an untracked `linked/` whose `playwright-report/index.html` is a symlink, an
  untracked symlink, a staged rename, a rename in the worktree column
  (`git add -N`) and an ignored `web/test-results/` with no Playwright file are named, each once (a rename as
  `XY old -> new`), and no cache line is; the ignored files' refusal names Playwright's folders by what each holds; nothing
  changed (every file, both worktree lists, the stamp);
- close's teardown stop (wf_discard.teardown_stop) shows a long refusal's lines whole, then how many it left out and
  the command printing them all;
- with those moved out: `worktree teardown` with no flag exits 0, removes both worktrees and discards the
  host worktree's untracked `test-results/` (Playwright's `.last-run.json`), `playwright-report/` (its `index.html`
  alone), `e2e/` (a report's `index.html`, `data/`, `trace/` and Finder's `.DS_Store`) and `blob-report/` (its unsharded `report.zip`), its
  untracked `node_modules/` of only
  `.vite`/`.vitest-cache`, its wholly untracked `site/` (a Next export `out/` with `_next/` and no `next.config.*`, a
  `next-env.d.ts`), the repo worktree's ignored `test-results/` and its untracked `web/design/out/`, `web/next-env.d.ts`
  and `web/tsconfig.tsbuildinfo` beside tracked `web/` source, and 100 `__pycache__` folders
  in one untracked `py/`: one line, the total then a count per kind, and no path of a discarded thing anywhere in the
  output; the git clean step's args still name each entry; the symlink's target outside survives.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 95, or alone:

    python3 plugins/sikstack/tests/teardown_caches_test.py [<plugin folder>]
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
FAILS = []
ENV = {}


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


def write(path: Path, text="x\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def signature(root: Path) -> str:
    """Every path under `root` (links unfollowed, .git folders skipped), each file's bytes and each link's target."""
    h = hashlib.sha256()
    for top, dirs, files in sorted(os.walk(root)):
        dirs[:] = sorted(d for d in dirs if d != ".git")
        for name in sorted(dirs + files):
            full = os.path.join(top, name)
            h.update(full.encode())
            if os.path.islink(full):
                h.update(os.readlink(full).encode())
            elif os.path.isfile(full):
                h.update(Path(full).read_bytes())
    return h.hexdigest()


def build(base: Path):
    """A multi-repo host with repo alpha (tracked web/design/page.tsx, ignoring test-results/), P1 cut as a set and
    merged; returns (host, host worktree, alpha's worktree, phase.json)."""
    host = base / "host"
    alpha = host / "alpha"
    alpha.mkdir(parents=True)
    git(alpha, "init", "-q", "-b", "main")
    write(alpha / "alpha.txt", "alpha\n")
    write(alpha / "web" / "design" / "page.tsx", "export default 1\n")
    write(alpha / ".gitignore", "test-results/\n")
    git(alpha, "add", "-A")
    git(alpha, "commit", "-qm", "feat: alpha")
    git(host, "init", "-q", "-b", "main")
    git(host, "commit", "-q", "--allow-empty", "-m", "chore: start the host history")
    for args in (("init",), ("repo", "add", "alpha"), ("init",), ("phase", "new", "--phase", "P1", "--name", "Caches", "--objective", "x"),
                 ("gate", "P1", "waive", "--note", "none")):
        rc, out = sik(host, *args)
        assert rc == 0, (args, out)
    git(host / ".sikstack", "add", "-A")
    git(host / ".sikstack", "commit", "-qm", "chore: the phase")
    rc, out = sik(host, "worktree", "start", "P1", "--host-branch", "hb", "--repo", "alpha=feat/a", "--repo-base", "alpha=main")
    assert rc == 0, out
    pj = host / ".sikstack/works/phases/active/P1/phase.json"
    execution = json.loads(pj.read_text(encoding="utf-8"))["execution"]
    hw, branch = Path(execution["host_worktree"]), execution["branch"]
    git(hw / ".sikstack", "commit", "-q", "--allow-empty", "-m", "chore(works): slice work")
    git(host / ".sikstack", "merge", "-q", "--no-ff", "-m", "merge: the phase", branch)
    return host, hw, Path(execution["repos"]["alpha"]["worktree"]), pj


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="teardown-caches-test-")).resolve()
    try:
        home = base / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                   CLAUDE_CONFIG_DIR=str(home / "claude"), PYTHONDONTWRITEBYTECODE="1")
        try:
            host, hw, aw, pj = build(base)
        except Exception as exc:  # noqa: BLE001 - a broken setup is a failed check, never a crash
            check("the merged multi-repo set was built", False, repr(exc))
            return 1
        outside = base / "outside"
        write(outside / "keep.txt", "keep\n")
        # the caches: walkthrough lines 4 and 5
        write(hw / "test-results" / ".last-run.json", '{"status": "passed"}\n')
        write(hw / "playwright-report" / "index.html")  # a passing run with no attachment: index.html alone
        write(hw / "e2e" / "playwright-report" / "index.html")
        write(hw / "e2e" / "playwright-report" / "data" / "a1b2.png")
        write(hw / "e2e" / "playwright-report" / "trace" / "index.html")
        write(hw / "e2e" / "playwright-report" / ".DS_Store")  # Finder's, once the report is opened there
        write(hw / "blob-report" / "report.zip")  # unsharded, no command hash
        write(hw / "node_modules" / ".vite" / "deps" / "_metadata.json")
        write(hw / "node_modules" / ".vitest-cache" / "results.json")
        write(hw / "site" / "out" / "index.html")
        (hw / "site" / "out" / "_next" / "static").mkdir(parents=True)
        write(hw / "site" / "out" / "_next" / "static" / "a.js")
        write(hw / "site" / "next-env.d.ts")
        write(aw / "test-results" / ".last-run.json", '{"status": "failed"}\n')
        write(aw / "web" / "design" / "out" / "index.html")
        write(aw / "web" / "design" / "out" / "_next" / "b.js")
        write(aw / "web" / "next-env.d.ts")
        write(aw / "web" / "tsconfig.tsbuildinfo", "{}\n")
        # the work: refused, each named
        write(aw / "tools" / "out" / "report.txt", "mine\n")
        write(hw / "my notes.txt", "mine\n")
        write(hw / "mix" / "node_modules" / "a.js")
        write(hw / "mix" / "keep.txt", "mine\n")
        write(hw / "results" / "test-results" / "benchmark-notes.md", "mine\n")
        write(hw / "reports" / "playwright-report" / "data" / "a1b2.png")  # no index.html: not Playwright's
        write(outside / "index.html")
        (hw / "linked" / "playwright-report").mkdir(parents=True)
        os.symlink(str(outside / "index.html"), str(hw / "linked" / "playwright-report" / "index.html"))
        write(aw / "web" / "test-results" / "notes.md", "mine\n")  # ignored, with no Playwright file
        os.symlink(str(outside), str(hw / "link"))
        git(aw, "mv", "alpha.txt", "alpha2.txt")
        os.rename(str(aw / "web" / "design" / "page.tsx"), str(aw / "web" / "design" / "page2.tsx"))
        git(aw, "add", "-N", "web/design/page2.tsx")

        def lists():
            return "\n".join(git(where, "worktree", "list", "--porcelain") for where in (host, host / "alpha", host / ".sikstack"))
        sig0, wl0, pj0 = signature(hw), lists(), pj.read_bytes()
        rc, out = sik(host, "worktree", "teardown", "P1")
        named = [line.strip() for line in out.splitlines() if line.startswith("      ")]
        want = {"?? tools/", "?? my notes.txt", "?? mix/", "?? results/", "?? reports/", "?? linked/", "?? link", "R  alpha.txt -> alpha2.txt",
                "R web/design/page.tsx -> web/design/page2.tsx", f"{aw}/web/test-results/"}  # ` R`, its line stripped
        check("teardown refuses the operator's work, naming each untracked entry, the ignored one and the rename once "
              "and no cache", rc != 0 and sorted(named) == sorted(want), f"rc={rc} named={named} -- {out}")
        check("the ignored files' refusal names Playwright's folders as judged by what each holds",
              "Playwright's test-results/, playwright-report/, blob-report/ by what each holds, " in out, out)
        check("the refusal changed nothing: every file, the worktree lists and the stamp",
              signature(hw) == sig0 and lists() == wl0 and pj.read_bytes() == pj0, out)
        sys.path.insert(0, str(PLUGIN / "scripts"))
        os.environ["SIKSTACK_ROOT"] = str(host)  # the engine's import finds its workspace here, never the caller's folder
        from wf_discard import teardown_stop
        long = ["worktree teardown P1 refused -- nothing was removed:"] + [f"      {hw}/e2e/suite-{n}/test-results/" for n in range(30)]
        shown = teardown_stop(long, "sikstack", "P1")
        whole = [n for n in range(30) if f" {hw}/e2e/suite-{n}/test-results/ " in shown]
        check("close's teardown stop shows a long refusal's lines whole, then how many it left out and the command listing them",
              whole == list(range(len(whole))) and 0 < len(whole) < 30
              and f"/suite-{len(whole) - 1}/test-results/ [{30 - len(whole)} more line(s) left out; sikstack worktree teardown P1 "
                  "prints them all] -- teardown discards" in shown, shown)

        git(aw, "mv", "alpha2.txt", "alpha.txt")
        git(aw, "reset", "-q", "--", "web/design/page2.tsx")
        os.rename(str(aw / "web" / "design" / "page2.tsx"), str(aw / "web" / "design" / "page.tsx"))
        for path in (aw / "tools", hw / "my notes.txt", hw / "mix", hw / "results", hw / "reports", hw / "linked", hw / "link",
                     aw / "web" / "test-results"):
            os.rename(str(path), str(base / f"moved-{path.parent.name}-{path.name}"))
        for n in range(100):
            write(aw / "py" / f"pkg{n}" / "__pycache__" / "m.pyc")
        from wf_discard import untracked_discard_step
        label, clean, _cwd = untracked_discard_step(str(aw), ["py/", "web/next-env.d.ts"])
        check("the git clean step's label counts by kind, its args (a failed step's by-hand command) name each entry",
              label.endswith("(git clean: 100 __pycache__, 1 generated file)") and clean[-2:] == [":(literal)py/", ":(literal)web/next-env.d.ts"],
              f"{label} {clean}")
        rc, out = sik(host, "worktree", "teardown", "P1")
        discarded = next((line for line in out.splitlines() if line.startswith("discarded ")), "")
        check("teardown with no flag exits 0 and removes both worktrees", rc == 0 and not hw.exists() and not aw.exists(), out)
        check("it counts what it discarded in one line, the total then each kind, and names no discarded path",
              discarded == "discarded 111 cache(s) and generated path(s) with the worktrees: 100 __pycache__, 3 generated files, 2 out, "
                           "2 playwright-report, 2 test-results, 1 blob-report, 1 node_modules"
              and not any(name in out for name in ("pkg", "py/", "e2e", "site/", "next-env.d.ts", "tsbuildinfo")), out)
        check("no --discard-ignored was needed or advised", "--discard-ignored" not in out, out)
        check("the symlink's target outside survives", (outside / "keep.txt").read_text(encoding="utf-8") == "keep\n")
        check("the stamp's execution block is cleared", "execution" not in json.loads(pj.read_text(encoding="utf-8")), pj.read_text())
        rc, out = sik(host, "check", "--no-rebuild")
        check("check passes after the teardown", rc == 0, out)
        return 1 if FAILS else 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
