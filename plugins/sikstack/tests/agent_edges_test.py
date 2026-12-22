#!/usr/bin/env python3
"""The agent-side edges: one removable scratch form, a branch's agent text, a decomposition's grounding, the guard's
first cause. Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 99, or alone:

    python3 plugins/sikstack/tests/agent_edges_test.py [<plugin folder>]

- the scratch form (skills/do-whole-phase/reference/scratch.md), followed on this host: `mktemp -d` under the temp root
  as `sikstack-<P>-XXXXXX`, `git worktree add --detach --no-checkout` from a repo, a scratch install (`git init` +
  `sikstack init`), a plugin copy, a clone and a nested multi-repo host each in its own subfolder; `git worktree remove
  --force` leaves no folder, no worktree entry, nothing to prune and no `sikstack-<P>-` folder in the temp root, and
  the repo's own checkout never changed; every shipped text naming `mktemp` points to it;
- the guard passes that form for the executor class (`sikstack:slice-executor` and the bare `slice-executor`) with a
  macOS and a Linux temp root, written out, or through the call's own `t=$(mktemp -d "${TMPDIR:-/tmp}/...")` when the
  hook sees $TMPDIR (without it that add is denied); an add without --detach, a remove outside a temp folder or with a
  redirect are still denied, and a `${NAME:-word}` default reads NAME's value (`"${HOME:-/tmp}/x"` is the home folder,
  denied; the call's own `X=<temp>` passes), a NAME the hook cannot see being unknown, never the word (denied);
- the hold: beside a held phase, a passed phase's own PR made Ready with a pipe is denied with a first sentence that
  says only the bare command passes for that PR and names the pipe; the bare command passes; an unrelated PR's piped
  call, and a URL given as an option's value, keep the hold's first sentence;
- `sikstack-adapter route`: a decomposition (`DECOMP`, `DECOMP2`) whose plan.md names neither `ground.md` nor
  `grounding.md` prints one `advice=` line naming reference/ground.md, a plan that names either prints none, nor does
  another kind; an `implementation` or `fix` plan.md lacking the `## Promise` heading, a sentence under it or its
  `run:` line prints one promise `advice=` line, in Claude Code's route and Antigravity's, and the form, no plan.md
  and another kind print none, with `slice status ready` refusing nothing; a checkout whose own `plugins/sikstack/agents/<agent>.md` the phase changed (committed on its branch
  since the merge-base with main, or an uncommitted edit) and that differs from the running plugin's prints
  `branch_agent=`, `branch_dispatch=` (the bare subagent_type, the copy under the checkout's `.claude/agents/`) and
  `branch_limit=` (session start), at root and on a multi-repo host, for a slice and for `--code`; the same bytes, a
  text equal to its base (older or newer than the running one, on main or on a branch that left it alone), a plugin
  of another name and `--explore` print none.
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
ADP = PLUGIN / "adapters" / "claude_code" / "adapter.py"
GUARD = PLUGIN / "hooks" / "guard.py"
FAILS = []
ENV = {}
PHASE = "P99-te"
# The review flow's files (another phase's set): they name their own scratch folder, by that phase's change.
def check(name, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond else f" -- {detail}"))
    if not cond:
        FAILS.append(name)


def run(args, cwd=None, env=None):
    p = subprocess.run([str(a) for a in args], cwd=str(cwd) if cwd else None, capture_output=True, text=True,
                       env=env or ENV)
    return p.returncode, p.stdout + p.stderr


def must(args, cwd=None):
    rc, out = run(args, cwd)
    if rc != 0:
        raise RuntimeError(f"{' '.join(map(str, args))}: rc={rc} {out}")
    return out


def route(cwd, *args):
    return run([sys.executable, ADP, "route", *args], cwd)


# ------------------------------------------------------------------------------------------------ the guard

def guard(command, agent, project, tmpdir=None):
    hook = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(project), "tool_input": {"command": command}}
    if agent:
        hook["agent_type"] = agent
    env = {k: v for k, v in ENV.items() if k != "TMPDIR"}
    env["CLAUDE_PROJECT_DIR"] = str(project)
    if tmpdir:
        env["TMPDIR"] = tmpdir
    p = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(hook), capture_output=True, text=True, env=env)
    if not p.stdout.strip():
        return "pass", ""
    out = json.loads(p.stdout)["hookSpecificOutput"]
    return out["permissionDecision"], out["permissionDecisionReason"]


def guard_checks(project: Path):
    # linux: no $TMPDIR in the hook (the usual Linux case); linux TMPDIR: Claude Code's own environment holds one
    roots = [("linux", None, "/tmp"), ("linux TMPDIR", "/tmp", "/tmp"), ("macos", "/var/folders/ab/cd1234/T/", "/var/folders/ab/cd1234/T"),
             ("macos real path", "/private/var/folders/ab/cd1234/T/", "/private/var/folders/ab/cd1234/T")]
    for agent in ("sikstack:slice-executor", "slice-executor", "code-reader"):
        for label, tmpdir, root in roots:
            d = f"{root}/sikstack-{PHASE}-a1B2c3"
            one_call = f't=$(mktemp -d "${{TMPDIR:-/tmp}}/sikstack-{PHASE}-XXXXXX"); git -C {project} worktree add --detach --no-checkout "$t"'
            passes = [f'mktemp -d "${{TMPDIR:-/tmp}}/sikstack-{PHASE}-XXXXXX"',
                      f"git -C {project} worktree add --detach --no-checkout {d}",
                      f"git -C {project} worktree add --detach {d} HEAD",
                      f"git -C {project} worktree remove --force {d}",
                      f"git init -q {d}/install", f"git -C {d}/install commit -q --allow-empty -m x",
                      f"git clone -q {project} {d}/clone", f"cp -R {PLUGIN} {d}/plugin",
                      f'X={root}; git -C {project} worktree add --detach "${{X:-/}}/sikstack-{PHASE}-x"']
            # a name the hook cannot see is unknown, never its default's word: the shell may hold it
            denies = [f"git -C {project} worktree add --no-checkout {d}", f"git -C {project} worktree remove --force {project}/x",
                      f"git -C {project} worktree remove --force {d} >/dev/null 2>&1",
                      f'git -C {project} worktree add --detach "${{HOME:-/tmp}}/sikstack-{PHASE}-x"',
                      f'git -C {project} worktree add --detach "${{SIKSTACK_TEST_UNSET_VAR:-{root}}}/sikstack-{PHASE}-x"',
                      f'git -C "${{SIKSTACK_TEST_UNSET_VAR:-{d}}}" commit -m x',
                      f'git -C {project} worktree add --detach "${{SIKSTACK_TEST_UNSET_VAR:-/}}"', f"git -C {project} commit -m x"]
            (passes if tmpdir else denies).append(one_call)
            wrong = [c for c in passes if guard(c, agent, project, tmpdir)[0] != "pass"]
            wrong += [c for c in denies if guard(c, agent, project, tmpdir)[0] != "deny"]
            check(f"the guard passes the scratch form for {agent} under a {label} temp root and still denies the rest",
                  not wrong, wrong)


def hold_checks(tmp: Path):
    ws = tmp / "hold"
    act = ws / ".sikstack" / "works" / "phases" / "active"
    held_url, own, other = "https://github.com/acme/toy/pull/7", "https://github.com/acme/toy/pull/8", "https://github.com/acme/other/pull/3"
    for pid, data in (("P1", {"id": "P1", "pass_record": True, "pr": {"branches": [{"branch": "feat/h", "url": held_url}]}}),
                      ("P2", {"id": "P2", "pass_record": True, "review": {"status": "pass"},
                              "pr": {"branches": [{"branch": "feat/p", "url": own}]}})):
        (act / pid).mkdir(parents=True)
        (act / pid / "phase.json").write_text(json.dumps(data))
    first = lambda reason: reason.split(". ", 1)[0]  # noqa: E731
    verdict, reason = guard(f"gh pr ready {own} | tail -1", None, ws)
    check("a passed phase's own `gh pr ready <url> | tail -1` is denied, its first sentence: only the bare command "
          "passes for that PR, and the pipe", verdict == "deny" and f"only the bare command passes for {own}" in first(reason)
          and "a pipe (`|`)" in first(reason) and first(reason).startswith("sikstack guard: "), reason)
    check("the bare `gh pr ready <url>` of that passed phase passes", guard(f"gh pr ready {own}", None, ws)[0] == "pass")
    verdict, reason = guard(f"gh pr merge {own} --squash -R acme/toy", None, ws)
    check("a passed phase's own merge with -R leads with the bare command and names `-R`",
          verdict == "deny" and "only the bare command passes" in first(reason) and "the option `-R`" in first(reason), reason)
    for c in (f"gh pr ready {other} | tail -1", f"gh pr merge 7 --subject {own}"):
        verdict, reason = guard(c, None, ws)
        check(f"`{c}` keeps the hold's first sentence (a phase's review has not passed)",
              verdict == "deny" and reason.startswith("sikstack guard: gh pr ") and "waits while a phase's review has not passed" in first(reason)
              and "only the bare command" not in reason, reason)


# ------------------------------------------------------------------------------------- the scratch form, used

def text_checks():
    ref = PLUGIN / "skills" / "do-whole-phase" / "reference" / "scratch.md"
    text = " ".join(ref.read_text(encoding="utf-8").split()) if ref.is_file() else ""
    # The commands scratch_form() runs, so the text and the run cannot drift (the recipe-run test's own cross-check).
    for need in ('mktemp -d "${TMPDIR:-/tmp}/sikstack-<P>-XXXXXX"', "git -C <repo> worktree add --detach --no-checkout <dir>",
                 "git -C <repo> worktree remove --force <dir>", "git init <dir>/<name>"):
        check(f"scratch.md holds {need}", need in text)
    missing = []
    for path in sorted(p for p in list((PLUGIN / "skills").rglob("*.md")) + list((PLUGIN / "agents").glob("*.md"))):
        rel = path.relative_to(PLUGIN).as_posix()
        body = path.read_text(encoding="utf-8")
        if rel.endswith("reference/scratch.md") or "mktemp" not in body:
            continue
        if "scratch.md" not in body:
            missing.append(rel)
    check("every shipped text naming mktemp points to scratch.md", not missing, missing)


def promise_checks(install: Path, sdir: Path):
    """An implementation or fix plan lacking the `## Promise` form gets one advice= line from both harnesses' route;
    a `shrink:` line is no sentence; the form (each of `good`), another kind and no plan.md get none; slice status ready
    refuses nothing either way."""
    for sid, kind in (("S2", "implementation"), ("F1", "fix"), ("R1", "research"), ("C1", "co-work")):
        must([sys.executable, ENG, "slice", "new", "--phase", "P1", "--slice", sid, "--name", kind, "--kind", kind], install)
    agy = PLUGIN / "adapters" / "antigravity" / "adapter.py"

    def advice(sid, adapter):
        rc, out = run([sys.executable, adapter, "route", sid], install)
        return rc, [ln for ln in out.splitlines() if ln.startswith("advice=") and "## Promise" in ln], out

    good = {"plain": "# Plan\n\n## Promise\n\nThe narrowest guarantee.\nrun: the smoke test that fails at the base.\n\n## Goal\n\nx\n",
            "run as a list item": "# Plan\n\n## Promise\n\nThe narrowest guarantee.\n- run: the smoke test\n* run: and its twin\n",
            "run in bold": "# Plan\n\n## Promise\n\nThe narrowest guarantee.\n**run:** the smoke test\n",
            "the whole run line bold": "# Plan\n\n## Promise\n\nThe narrowest guarantee.\n**run: the smoke test**\n",
            "run as a numbered item": "# Plan\n\n## Promise\n\n1. The narrowest guarantee.\n2. run: the smoke test\n",
            "run in a task item, in backticks": "# Plan\n\n## Promise\n\nThe narrowest guarantee.\n- [ ] `run: the smoke test`\n"}
    bad = {"no heading": "# Plan\n\n## Goal\n\nWhat must hold.\nrun: a test\n",
           "no sentence": "# Plan\n\n## Promise\n\nrun: the smoke test\n\n## Goal\n\nx\n",
           "a shrink: line and no sentence": "# Plan\n\n## Promise\n\nshrink: the fallback\nrun: the smoke test\n",
           "no run: line": "# Plan\n\n## Promise\n\nThe narrowest guarantee.\n\n## Goal\n\nrun: a test\n",
           "an empty run:": "# Plan\n\n## Promise\n\nThe narrowest guarantee.\nrun:\n",
           "an empty bold run:": "# Plan\n\n## Promise\n\nThe narrowest guarantee.\n- **run:**\n",
           "a bold shrink: line and no sentence": "# Plan\n\n## Promise\n\n1. **shrink: the fallback**\n2. **run: the smoke test**\n"}
    for name, adapter in (("claude_code", ADP), ("antigravity", agy)):
        (sdir / "P1.S2" / "plan.md").unlink(missing_ok=True)
        rc, lines, out = advice("P1.S2", adapter)
        check(f"{name} route: an implementation slice with no plan.md gets no promise advice (plan it)", rc == 0 and not lines, out)
        for sid in ("P1.S2", "P1.F1"):
            for why, plan in bad.items():
                (sdir / sid / "plan.md").write_text(plan)
                rc, lines, out = advice(sid, adapter)
                check(f"{name} route {sid}: a plan with {why} prints one promise advice= line", rc == 0 and len(lines) == 1, out)
            for how, plan in good.items():
                (sdir / sid / "plan.md").write_text(plan)
                rc, lines, out = advice(sid, adapter)
                check(f"{name} route {sid}: a plan in the ## Promise form ({how}) prints none", rc == 0 and not lines, out)
        for sid in ("P1.R1", "P1.C1", "P1.DECOMP2"):
            (sdir / sid / "plan.md").write_text(bad["no heading"])
            rc, lines, out = advice(sid, adapter)
            check(f"{name} route {sid}: another kind never gets promise advice", rc == 0 and not lines, out)
    (sdir / "P1.S2" / "plan.md").write_text(bad["no heading"])
    rc, out = run([sys.executable, ENG, "slice", "status", "P1.S2", "ready"], install)
    check("slice status ready refuses nothing on a plan lacking its promise", rc == 0, out)


def route_checks(install: Path, nested_host: Path):
    must([sys.executable, ENG, "phase", "new", "--phase", "P1", "--name", "edges", "--objective", "probe"], install)
    must([sys.executable, ENG, "slice", "new", "--phase", "P1", "--slice", "DECOMP2", "--name", "re-cut", "--kind", "decomposition"], install)
    must([sys.executable, ENG, "slice", "new", "--phase", "P1", "--slice", "S1", "--name", "build", "--kind", "implementation"], install)
    sdir = install / ".sikstack" / "works" / "phases" / "active" / "P1" / "slices"
    ground = PLUGIN / "skills" / "do-whole-phase" / "reference" / "ground.md"

    def advice(sid):
        rc, out = route(install, sid)
        return rc, [ln for ln in out.splitlines() if ln.startswith("advice=")], out

    for sid, plan in (("P1.DECOMP", None), ("P1.DECOMP2", "# Plan\n\nNo grounding needed: the cut is small.\n")):
        if plan is not None:
            (sdir / sid / "plan.md").write_text(plan)
        rc, lines, out = advice(sid)
        check(f"route {sid} with a plan naming no grounding read prints one advice= line naming reference/ground.md",
              rc == 0 and len(lines) == 1 and str(ground) in lines[0], out)
    for plan in ("# Plan\n\nGrounding: read `reference/ground.md` first.\n", "# Plan\n\nGrounding ran: `topics/grounding.md`.\n",
                 "# Plan\n\nNo grounding: nothing stored changes (ground.md's trigger does not fire).\n"):
        (sdir / "P1.DECOMP2" / "plan.md").write_text(plan)
        rc, lines, out = advice("P1.DECOMP2")
        check(f"route P1.DECOMP2 on a plan naming the read prints no advice= ({plan.splitlines()[2][:40]})", rc == 0 and not lines, out)
    rc, lines, out = advice("P1.S1")
    check("an implementation slice gets no grounding advice", rc == 0 and not lines, out)
    promise_checks(install, sdir)
    def branch(cwd, *args):
        rc, out = route(cwd, *args)
        return rc, {ln.split("=", 1)[0]: ln.split("=", 1)[1] for ln in out.splitlines() if ln.startswith("branch_")}, out

    def plant(repo: Path, agent: str, extra: str, name="sikstack", commit=None, older=False):
        """The checkout's agents/<agent>.md: the running text plus `extra` (or, `older`, without its last paragraph),
        committed on the branch checked out when `commit` names the commit."""
        plugin = repo / "plugins" / "sikstack"
        (plugin / ".claude-plugin").mkdir(parents=True, exist_ok=True)
        (plugin / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": name, "version": "0.0.1"}))
        (plugin / "agents").mkdir(exist_ok=True)
        text = (PLUGIN / "agents" / f"{agent}.md").read_text(encoding="utf-8")
        text = text.rstrip().rsplit("\n\n", 1)[0] + "\n" if older else text + extra
        (plugin / "agents" / f"{agent}.md").write_bytes(text.encode())
        if commit:
            must(["git", "add", "plugins"], repo)
            must(["git", "commit", "-q", "-m", commit], repo)
        return plugin

    rc, lines, out = branch(install, "P1.S1")
    check("no plugin in the checkout: no branch_ lines", rc == 0 and not lines, out)
    # the phase's base: the default branch (main) with a released text; route prints lines only for the phase's change
    plugin = plant(install, "slice-executor", "", commit="chore: the running text")
    rc, lines, out = branch(install, "P1.S1")
    check("the checkout's slice-executor.md byte for byte the running one: no branch_ lines", rc == 0 and not lines, out)
    for label, kw in (("older", {"older": True}), ("newer", {"extra": "\nA later release's line.\n"})):
        plant(install, "slice-executor", kw.get("extra", ""), commit=f"chore: an {label} released text", older=kw.get("older", False))
        rc, lines, out = branch(install, "P1.S1")
        check(f"on the default branch, a committed text {label} than the running one, unchanged since its base: no branch_ lines",
              rc == 0 and not lines, out)
    must(["git", "checkout", "-q", "-b", "feat/agents"], install)
    rc, lines, out = branch(install, "P1.S1")
    check("a phase branch cut from it, its text not changed: no branch_ lines", rc == 0 and not lines, out)
    plant(install, "slice-executor", "\nA branch line.\n", commit="feat: the phase's executor text")
    rc, lines, out = branch(install, "P1.S1")
    copy = install / ".claude" / "agents" / "sikstack-branch-slice-executor.md"
    check("a changed slice-executor.md: branch_agent= names it, branch_dispatch= the copy and the bare subagent_type, "
          "branch_limit= session start; subagent_type= stays the installed one",
          rc == 0 and lines.get("branch_agent") == str(plugin / "agents" / "slice-executor.md")
          and str(copy) in lines.get("branch_dispatch", "") and "subagent_type=slice-executor " in lines.get("branch_dispatch", "")
          and f"as {plugin}" in lines.get("branch_dispatch", "") and "session start" in lines.get("branch_limit", "")
          and "subagent_type=sikstack:slice-executor" in out.splitlines(), out)
    rc, lines, out = branch(install, "--code")
    check("route --code with no code-reader.md: no branch_ lines", rc == 0 and not lines, out)
    must(["git", "checkout", "-q", "main"], install)
    plant(install, "code-reader", "\nA later release's line.\n", commit="chore: a newer released reader")
    rc, lines, out = branch(install, "--code")
    check("route --code with a code-reader.md equal to its base (newer than the running one): no branch_ lines",
          rc == 0 and not lines, out)
    plant(install, "code-reader", "\nA branch line.\n")
    rc, lines, out = branch(install, "--code")
    check("route --code with an uncommitted edit to code-reader.md names its copy and subagent_type=code-reader",
          rc == 0 and lines.get("branch_agent", "").endswith("plugins/sikstack/agents/code-reader.md")
          and "subagent_type=code-reader " in lines.get("branch_dispatch", ""), out)
    rc, lines, out = branch(install, "--explore")
    check("route --explore (a built-in agent) prints no branch_ lines", rc == 0 and not lines, out)
    plant(install, "slice-executor", "\nAn edit.\n", name="other")
    rc, lines, out = branch(install, "P1.S1")
    check("a plugin of another name is not the branch's sikstack", rc == 0 and not lines, out)
    # a multi-repo host: the plugin lives in a registered repo; the copy goes under the host
    must([sys.executable, ENG, "phase", "new", "--phase", "P1", "--name", "edges", "--objective", "probe"], nested_host)
    alpha = nested_host / "alpha"
    plugin = plant(alpha, "slice-executor", "", commit="chore: the running text", older=True)
    rc, lines, out = branch(nested_host, "P1.DECOMP")
    check("on a multi-repo host a registered repo's text equal to its base (older than the running one): no branch_ lines",
          rc == 0 and not lines, out)
    must(["git", "checkout", "-q", "-b", "feat/agents"], alpha)
    plant(alpha, "slice-executor", "\nA branch line.\n", commit="feat: the phase's executor text")
    rc, lines, out = branch(nested_host, "P1.DECOMP")
    check("on a multi-repo host a registered repo's changed agent text is named, its copy under the host's .claude/agents",
          rc == 0 and lines.get("branch_agent") == str(plugin / "agents" / "slice-executor.md")
          and str(nested_host / ".claude" / "agents" / "sikstack-branch-slice-executor.md") in lines.get("branch_dispatch", ""), out)


def scratch_form(tmp: Path):
    src = tmp / "src"
    src.mkdir()
    must(["git", "init", "-q"], src)
    (src / "app.txt").write_text("a\n")
    must(["git", "add", "-A"], src)
    must(["git", "commit", "-q", "-m", "chore: start"], src)
    temp_root = Path(tempfile.gettempdir()).resolve()
    d = Path(must(["mktemp", "-d", f"{tempfile.gettempdir()}/sikstack-{PHASE}-XXXXXX"]).strip()).resolve()
    check("mktemp makes sikstack-<P>-XXXXXX directly under the temp root",
          d.parent == temp_root and d.name.startswith(f"sikstack-{PHASE}-") and d.is_dir(), d)
    rc, out = run(["git", "-C", src, "worktree", "add", "--detach", "--no-checkout", d])
    check("git worktree add --detach --no-checkout into it", rc == 0 and (d / ".git").is_file(), out)
    try:
        use_scratch(src, d)
    finally:
        rc, out = run(["git", "-C", src, "worktree", "remove", "--force", d])
    listed = must(["git", "-C", src, "worktree", "list", "--porcelain"])
    pruned = must(["git", "-C", src, "worktree", "prune", "--dry-run", "-v"])
    left = glob.glob(f"{temp_root}/sikstack-{PHASE}-*") + glob.glob(f"{tempfile.gettempdir()}/sikstack-{PHASE}-*")
    check("git worktree remove --force deletes it all (install, plugin copy, clone, host): no folder, one worktree "
          "listed, nothing to prune, no sikstack-<P>- folder left in the temp root",
          rc == 0 and not d.exists() and listed.count("worktree ") == 1 and not pruned.strip() and not left, (out, listed, pruned, left))
    status = must(["git", "-C", src, "status", "--porcelain", "--untracked-files=all"])
    check("the repo's own checkout is untouched", not status.strip() and (src / "app.txt").read_text() == "a\n", status)


def use_scratch(src: Path, d: Path):
    install = d / "install"
    must(["git", "init", "-q", install])
    must(["git", "commit", "-q", "--allow-empty", "-m", "chore: start"], install)
    rc, out = run([sys.executable, ENG, "init"], install)
    check("a scratch install in its own git init subfolder", rc == 0 and (install / ".sikstack" / "works").is_dir()
          and not (src / ".sikstack").exists() and not (d / ".sikstack").exists(), out)
    rc, out = run(["cp", "-R", PLUGIN, d / "plugin"])
    check("a plugin copy in its own subfolder", rc == 0 and (d / "plugin" / "scripts" / "workflow.py").is_file(), out)
    rc, out = run(["git", "clone", "-q", src, d / "clone"])
    check("a clone in its own subfolder", rc == 0 and (d / "clone" / "app.txt").is_file(), out)
    host = d / "host"
    alpha = host / "alpha"
    alpha.mkdir(parents=True)
    must(["git", "init", "-q"], alpha)
    must(["git", "commit", "-q", "--allow-empty", "-m", "chore: start"], alpha)
    must(["git", "init", "-q"], host)
    must(["git", "commit", "-q", "--allow-empty", "-m", "chore: start the host history"], host)
    must([sys.executable, ENG, "init"], host)
    must([sys.executable, ENG, "repo", "add", "alpha"], host)
    must([sys.executable, ENG, "init"], host)
    route_checks(install, host)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="agent_edges_test_")).resolve()
    try:
        home = tmp / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("CLAUDE_PLUGIN_DATA", "SIKSTACK_ROOT", "WORKFLOW_CMD",
                                                                     "CLAUDE_CODE_EFFORT_LEVEL", "CLAUDE_CODE_SUBAGENT_MODEL_FORCE")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", CLAUDE_CONFIG_DIR=str(home / "claude"),
                   XDG_CONFIG_HOME=str(home / "xdg"), SIKSTACK_NO_OFFER="1")
        text_checks()
        scratch_form(tmp)
        project = tmp / "project"
        project.mkdir()
        must(["git", "init", "-q"], project)
        guard_checks(project)
        hold_checks(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"agent_edges_test: {len(FAILS)} failed" if FAILS else "agent_edges_test: all passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
