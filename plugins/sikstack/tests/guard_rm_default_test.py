#!/usr/bin/env python3
"""The guard's `rm -rf` reader (hooks/guard_shell.py `_known`, P156) reads a default, `${NAME:-word}`, as `_expand`
does, and never leaves a `$` it cannot read as a relative path. Run as Claude Code runs the hook (its PreToolUse JSON
on stdin), from a session folder inside a temp folder, where a word read as relative would land inside it:

- denied: `rm -rf "${HOME:-/tmp}/x"` (bash deletes $HOME/x; before, read as `<cwd>/${HOME:-/tmp}/x` and passed), a
  default of a name the guard does not know (`${NOPE:-/tmp}`: the shell may hold it), `${#HOME}`, `${HOME/a/b}`, `$1`;
- passed: a default whose known value is a temp folder (`${TMPDIR:-/x}`), a line's own empty value taking its word
  (`X=; rm -rf "${X:-/tmp/q}/b"`), and the forms Test 29b already passes (`"$TMPDIR/build"`, `${SP}/b`, a relative
  path under a temp cwd).

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 101, or alone:

    python3 plugins/sikstack/tests/guard_rm_default_test.py [<plugin folder>]
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
FAILS = []
HOME, TMP = "/Users/tester", "/var/folders/ab/xyz/T"
CWD = f"{TMP}/sikstack-P1-abc123/probe"  # a session folder inside a temp folder


def decision(command: str) -> str:
    hook = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": CWD, "tool_input": {"command": command}}
    env = {k: v for k, v in os.environ.items() if k not in ("TMPDIR", "CLAUDE_CONFIG_DIR", "CLAUDE_PROJECT_DIR")}
    env.update(HOME=HOME, TMPDIR=TMP + "/")
    proc = subprocess.run([sys.executable, str(PLUGIN / "hooks/guard.py")], input=json.dumps(hook), capture_output=True,
                          text=True, env=env)
    out = proc.stdout.strip()
    return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out else "pass"


def check(name, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond else f" -- {detail}"))
    if not cond:
        FAILS.append(name)


def main() -> int:
    for command in ('rm -rf "${HOME:-/tmp}/x"', 'rm -rf ${HOME:-/tmp}', 'rm -rf "${HOME-/tmp}/x"', 'rm -rf "${NOPE:-/tmp}/x"',
                    'rm -rf "${#HOME}/x"', 'rm -rf "${HOME/a/b}/x"', 'rm -rf "$1/x"', 'X=$(pwd); rm -rf "${X:-/tmp}/x"'):
        got = decision(command)
        check(f"denied from a temp cwd: {command}", got == "deny", got)
    for command in ('rm -rf "${TMPDIR:-/x}/build"', 'X=; rm -rf "${X:-/tmp/q}/b"', 'X=/tmp/a; rm -rf "${X:-/}/b"',
                    'rm -rf "$TMPDIR/build"', 'export SP=/tmp/a && rm -rf ${SP}/b', 'rm -rf out'):
        got = decision(command)
        check(f"passed: {command}", got == "pass", got)
    print(f"guard_rm_default_test: {'FAIL' if FAILS else 'all passed'} ({len(FAILS)} failed)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
