#!/usr/bin/env python3
"""The plugin's guard, a PreToolUse hook on Bash, Read, Grep, Glob and EnterWorktree (a plugin's settings.json
permissions are ignored, R5). For everyone it denies a force push (`--force`, `-f`, `--force-with-lease`,
`--force-if-includes`, a `+refspec`) and an `rm -rf` / `rm -fr` (any rm with both a recursive and a force flag) that
reaches outside a temp folder, each with a one-line reason, and allows `playwright-cli` and its pinned install when
that is the whole command.

A recursive force delete passes when every path it names resolves strictly inside a temp folder (TEMP_ROOTS: `/tmp`,
`/var/tmp`, `/var/folders` and their macOS real paths under `/private`, written out so a decision is the same on every
host; `$TMPDIR`; a session's scratchpad lives there), or inside a Claude Code transcript folder of a session started in
one (`~/.claude/projects/-private-tmp-...`). A path is read as the shell would: from the hook's `cwd`, after a literal
`cd` and `NAME=value` earlier in the same command, `~`, `$HOME` and `$TMPDIR`; symlinks are resolved. A path the guard
cannot read (another variable, a command substitution, targets from `xargs`) is denied. For these two checks the
command is read as the shell reads it: quoted text is one word (a commit message or a search pattern that names rm is
not a command), a heredoc body is data unless a shell reads it, and `$(...)`, backticks, `bash -c` and `eval` are read
as the commands they run.

The executor class (0.24.0): a subagent's hook input carries `agent_type` (a plugin agent as `sikstack:<name>`). For
the agents in EXECUTOR_CLASS it denies, in the session's own repos (judged by the repository a git call names:
`--git-dir`, `--work-tree`, `GIT_DIR`/`GIT_WORK_TREE` set inline or exported earlier in the same call, `-C`, else the
cwd; a work tree named with no git dir adds the folder the call runs in, and `GIT_COMMON_DIR` counts too; one in a temp
folder is judged at the common git dir its nearest `.git` or git dir leads to through a `gitdir:` file and `commondir`,
the only links followed (on the walk up from `-C` or the cwd a symlink is not resolved: a `.git` symlink met there to a
repository's git dir is fixture work), so a linked worktree in a temp folder of a repository outside one, or in the
session's directory, is that repository, as is a folder an earlier `worktree add` of the same call makes, and a `gitdir:` file or `commondir` that cannot be read
counts as a repository): the history commands (STATE_GIT, a forced branch delete, a worktree add, remove or move; but a throwaway checkout
of the base passes: `worktree add --detach <path> [<commit>]`, with only -q/--quiet/--checkout/--no-checkout besides,
and `worktree remove [--force|-f] <path>`, the path a temp folder outside the session's directory, written out, held in
a mktemp or literal variable of the same call, or relative to the folder the call runs in), the whole-tree
discards (`_discard`; a path-scoped revert passes), and the engine commands `_state_command` names. Anywhere, it
denies the pull-request writes (GH_PR_WRITES) and a push to a remote that is not a temp path. Fixture work in a temp
folder outside the session's directory passes (a folder held in a variable set from `mktemp` or a literal in the same
call counts), as do the reads, `git stash list|show`, a `-h`/`--help` call and a heredoc body fed to anything but a
shell. The blind readers (BLIND) never reach `.sikstack/`: not by Read or Glob (path or pattern), Grep (path or glob;
its pattern is a content regex), a Bash read (READERS) or a git call there. No `agent_type` (the main session, the
operator's own commands): none of this applies.

The pass-record hold (P125), for every session, the main one included: a recorded PR branch of an active phase that
`phase new` stamped `pass_record` and whose review has not passed is not pushed (`git push` in any form
`_git_push_args` reads, `-C`, `cd`, a bare push of the current branch, `--all`, `--mirror` and a glob refspec that
matches it included) nor opened (`gh pr create` or its alias `new`, by `-H`/`--head` or the current branch) until
`scripts/wf_record.py` finds R0 (a read or a review of that tip) and R1 clean for it, and it opens only as a draft
(`--draft` or `-d`, read as a flag; one behind another option with no `=` is not). While such a phase has a recorded PR branch, every `gh
pr ready` and `gh pr merge` in its workspace is denied, whatever it selects (a smaller promise than naming the PR: no
selector or `-R` is read); only `--undo` / `--disable-auto` given as a flag, bare or `=true`, pass, and so does a
Bash command that is, whole, exactly a line `close` prints (_close_line: `gh pr ready <url>`, or `gh pr merge <url>`
with boolean flags only) whose one URL equals, but for one trailing slash, the recorded PR URL of another active phase
that has passed or is not stamped and of no held one (an exact-match allow-list, not a parser: a number, a quoted
value, a redirect, a pipe, a list, `cd`, `-R`, `--` or any other word waits). The workspace is the
nearest `.sikstack/` above the folder the command runs in (`-C`, `cd`), else the session's
(`works/phases/active/*/phase.json`). A `-h`/`--help` counts only where the tool reads it as one (not as the value of
the option before it). It fails open: an unreadable workspace, a parse error, a missing module, a legacy phase (no
stamp), a branch no phase recorded and, for a push or a draft, a phase with no product file pass.

Out of scope, by decision (a backstop against honest mistakes, not a sandbox; the contract subagent_start.py injects covers these deliberate workarounds): `bash -c`/`sh -c` bodies, `eval`, a variable exported in one call and used in a later one, `env -u`, `python3 -I` on workflow.py; and, for the hold, `git push origin :` and `+:` (matching branches) and a bare push under `push.default=matching`.

EnterWorktree with a `path` (decide_enter_worktree): denied, naming the folder to `cd` to, when the path is a worktree of
another repository than the one the session's folder is in, and not of one nested inside it. Claude Code (2.1.347)
asks its safety question for that call and then refuses it, and the same call from the owner's folder passes.

Everything else passes through untouched (no output, exit 0). Reads the hook's JSON on stdin; prints at most one JSON
object. Never fails: a bad input passes through. The command's reading is guard_shell.py's and the hold is
guard_hold.py's, both beside this file."""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys

# Bytecode only under a pycache prefix, as workflow.py sets it (never a __pycache__/ beside the hook), and this folder
# first on the import path, so the siblings below load however the hook was started.
sys.dont_write_bytecode = sys.dont_write_bytecode or getattr(sys, "pycache_prefix", None) is None
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from guard_shell import (  # noqa: E402
    _agent, _assignments, _base, BLIND, _blind_read, _blind_reason, _bodies_out, _deletable, _engine_args,
    _added_worktree, _force_push, GH_PR_WRITES, _git_parts, _git_push_args, _git_verdict, _in_state, _inside,
    _judged_at, _known, _path,
    PLAYWRIGHT_INSTALLS, _rm_rf_targets, _scratch, _segments, SEPARATORS, _shell_parts, SHELLS, _split,
    _state_command, _tokens, UNREADABLE,
)
from guard_hold import decide_hold  # noqa: E402


def decide_agent(agent: str, command: str, cwd: str, session: str):
    """("deny", reason) when an executor-class agent's command changes state in the session's repos (or, for a blind
    reader, reads the workspace's records), else None."""
    command = _bodies_out(command)
    names, where, exported = _assignments(command), cwd, {}
    added = {}  # a worktree an earlier git call of this command adds: its folder -> where that call is judged
    for assigned, tokens in _segments(command, env=True):
        if tokens[0] in ("cd", "pushd"):
            where = _path(tokens[1] if len(tokens) > 1 else "~", where, names)
            continue
        if tokens[0] == "export":
            exported.update(t.split("=", 1) for t in tokens[1:] if "=" in t)
            continue
        env = {**exported, **assigned}
        if agent in BLIND and _blind_read(tokens, where, names):
            return _blind_reason(agent)
        if "-h" in tokens[1:] or "--help" in tokens[1:]:
            continue
        if tokens[0].rsplit("/", 1)[-1] == "gh" and "pr" in tokens[1:3]:
            verb = next((t for t in tokens[tokens.index("pr") + 1:] if not t.startswith("-")), None)
            if verb in GH_PR_WRITES:
                return "deny", (f"sikstack guard: {agent} never runs gh pr {verb}: pull requests are the "
                                "orchestrator's, on the operator's word -- say what is ready in your verdict")
        git = _git_parts(tokens, where, env, names)
        if git is not None:
            sub, args, locations, base, judged = git
            if agent in BLIND and any(_in_state(at) for at in locations):
                return _blind_reason(agent)
            judged = [next((repo for folder, repo in added.items() if at is not None and _inside(at, folder)), at)
                      for at in judged]
            verdict = _git_verdict(agent, sub, args, judged, names, session, base)
            if verdict is not None:
                return verdict
            folder = _added_worktree(sub, args, base, names)
            if folder is not None:  # not on disk yet when the guard reads this command: judged as the repo it joins
                added[folder] = next((at for at in judged if not _scratch(_judged_at(at, session), session)), judged[0])
        engine = _engine_args(tokens)
        state = _state_command(engine) if engine is not None else None
        if state is not None:
            root = env.get("SIKSTACK_ROOT")
            at = _path(root, where, names) if root else where
            if not _scratch(at, session):
                return "deny", (f"sikstack guard: {agent} never runs sikstack {state}: recording and moving state are "
                                "the orchestrator's -- return it in your verdict (fixture work runs in a scratch "
                                "workspace under a temp folder)")
    return None


def decide_blind(agent: str, tool_input: dict, tool: str = "Read"):
    """("deny", reason) when a blind reader's Read, Grep or Glob reaches into `.sikstack/`, else None. Grep's
    `pattern` is a content regex, not a path, so it is not checked."""
    for key in ("file_path", "path", "glob") + (() if tool == "Grep" else ("pattern",)):
        value = tool_input.get(key)
        if isinstance(value, str) and re.search(r"(?:^|/)\.sikstack(?:/|$)", value):
            return _blind_reason(agent)
    return None


def _git_lines(at: str, *args: str):
    """`git -C <at> <args>`'s output lines, or None when git cannot answer there."""
    try:
        run = subprocess.run(["git", "-C", at, *args], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return None
    return run.stdout.splitlines() if run.returncode == 0 else None


def _worktrees(at: str):
    """The real paths `git -C <at> worktree list` names, the main working tree first; None for a bare main or no git."""
    lines = _git_lines(at, "worktree", "list", "--porcelain")
    if not lines or "bare" in lines[:3]:
        return None
    return [os.path.realpath(line[len("worktree "):]) for line in lines if line.startswith("worktree ")] or None


def decide_enter_worktree(path, cwd):
    """("deny", reason) when EnterWorktree's `path` is a worktree of a repository the session's folder is not in nor
    holds nested, else None: a name-only call, a relative cwd, a folder git cannot read or a path that is no
    registered worktree (Claude Code's own error) pass."""
    if not isinstance(path, str) or not path.strip() or not os.path.isabs(cwd):
        return None
    target = os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))
    here = _worktrees(cwd)
    if here is None or target in here:
        return None
    top, owner = _git_lines(cwd, "rev-parse", "--show-toplevel"), _worktrees(target)
    if not top or owner is None or target not in owner:
        return None
    home, top = owner[0], os.path.realpath(top[0])
    if _inside(home, top) or _inside(target, top):  # a repository nested in this one: Claude Code enters it from here
        return None
    return "deny", (f"sikstack guard: {path} is a worktree of the repository at {home}, not of {top}, where this "
                    f"session's folder is, so EnterWorktree would ask and then refuse it: run `cd {home}` in Bash, then "
                    "call EnterWorktree again with the same path")


def _decide(command: str, cwd, env: dict, depth: int = 0):
    """("deny", reason) for a force push or an rm -rf outside a temp folder anywhere in the command, else None."""
    if depth > 4:
        return None
    segments, subs = _shell_parts(_bodies_out(command))
    for inner in subs:
        verdict = _decide(inner, cwd, env, depth + 1)
        if verdict:
            return verdict
    for segment in segments:
        tokens, xargs = _tokens(segment)
        if not tokens or tokens[0] == "export":  # NAME=value: known to the later commands of the same line
            for w in _split(segment):
                m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", w, re.S)
                if m:
                    value = _known(m.group(2), env)
                    env.pop(m.group(1), None)
                    if value is not UNREADABLE:
                        env[m.group(1)] = value
            continue
        if tokens[0] == "cd":
            dest = _known(tokens[1], env) if len(tokens) > 1 else env["HOME"]
            if dest is UNREADABLE or dest == "-":
                cwd = None
            elif cwd is not None or os.path.isabs(dest):
                cwd = os.path.normpath(os.path.join(cwd or "/", dest))
            continue
        flag = next((k for k, a in enumerate(tokens[1:-1], 1) if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", a)), None)
        if _base(tokens[0]) in SHELLS and flag is not None:
            verdict = _decide(tokens[flag + 1], cwd, dict(env), depth + 1)
            if verdict:
                return verdict
        if tokens[0] == "eval" and len(tokens) > 1:
            verdict = _decide(" ".join(tokens[1:]), cwd, dict(env), depth + 1)
            if verdict:
                return verdict
        push = _git_push_args(tokens)
        if push is not None and _force_push(push):
            return "deny", ("sikstack guard: a force push rewrites shared history and is never run by an agent; "
                            "push normally, or ask the operator to run it themselves")
        targets = _rm_rf_targets(tokens)
        if targets is not None:
            bad = "the paths xargs feeds it" if xargs else next(
                (t for t in targets if not _deletable(t, cwd, env)), None)
            if bad is not None:
                return "deny", ("sikstack guard: rm -rf runs only on paths inside a temp folder (/tmp, $TMPDIR, the "
                                f"session scratchpad); {bad!r} is outside one or unreadable here: write the path out, "
                                "remove the named files one by one, or ask the operator")
    return None


def decide(command: str, cwd=None, env=None):
    """("deny" | "allow", reason) or None to pass through. `cwd` is the session's working folder (None: unknown, so a
    relative rm -rf path is denied); `env` gives HOME, TMPDIR and CLAUDE_CONFIG_DIR (default: this process's)."""
    source = os.environ if env is None else env
    known = {name: source[name] for name in ("TMPDIR", "CLAUDE_CONFIG_DIR", "ANTIGRAVITY_ARTIFACT_DIR", "ANTIGRAVITY_GEMINI_DIR") if source.get(name)}
    known["HOME"] = source.get("HOME") or os.path.expanduser("~")
    verdict = _decide(command, cwd, known)
    if verdict:
        return verdict
    stripped = command.strip()
    if stripped in PLAYWRIGHT_INSTALLS:
        return "allow", "sikstack guard: the pinned playwright-cli install"
    if not SEPARATORS.search(stripped) and not re.search(r"[<>]", stripped):
        try:
            first = shlex.split(stripped)[:1]
        except ValueError:
            first = []
        if first == ["playwright-cli"]:
            return "allow", "sikstack guard: playwright-cli, the agent's own headless browser"
    return None


def main() -> int:
    try:
        hook = json.loads(sys.stdin.read() or "null")
        if not isinstance(hook, dict):
            return 0
        tool, tool_input, agent = hook.get("tool_name"), hook.get("tool_input") or {}, _agent(hook)
        if not isinstance(tool_input, dict):
            return 0
        if tool == "EnterWorktree":
            cwd = hook.get("cwd")
            verdict = decide_enter_worktree(tool_input.get("path"), cwd) if isinstance(cwd, str) else None
        elif tool in ("Read", "Grep", "Glob"):
            verdict = decide_blind(agent, tool_input, tool) if agent in BLIND else None
        elif tool != "Bash" or not isinstance(tool_input.get("command"), str):
            return 0
        else:
            command = tool_input["command"]
            given = hook.get("cwd") if isinstance(hook.get("cwd"), str) and os.path.isabs(hook.get("cwd")) else None
            verdict = decide(command, given)
            if verdict is None or verdict[0] != "deny":
                verdict = decide_hold(command, given or os.getcwd()) or verdict  # P125: every session
            if (verdict is None or verdict[0] != "deny") and agent is not None:
                cwd = hook.get("cwd") if isinstance(hook.get("cwd"), str) else os.getcwd()
                session = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
                verdict = decide_agent(agent, command, os.path.realpath(cwd), os.path.realpath(session)) or verdict
    except Exception:  # noqa: BLE001 - the guard never breaks a session; a bad input passes through
        return 0
    if verdict is None:
        return 0
    decision, reason = verdict
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                             "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
