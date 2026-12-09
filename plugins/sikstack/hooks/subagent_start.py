#!/usr/bin/env python3
"""The SubagentStart hook: a subagent never gets the SessionStart card (that reaches the main session only), so the
executor class (slice-executor, code-reader, design-drafter, design-critic; `agent_type` as `sikstack:<name>`, the
bare name too) gets the plugin's `contract.md` (the one copy of the contract) as `additionalContext`, added before its
first prompt. Any other agent, or no `agent_type`: nothing. hooks.json matches the same four names; the check here
holds if a matcher drifts. A dispatch in a phase worktree (the hook's `cwd` under `.claude/worktrees/`, where every
phase worktree and Claude Code's own isolation live) gets the worktree brief after it: Claude Code refuses there a
command it cannot prove stays inside the worktree. Anywhere else the output is the contract alone.

Reads the hook's JSON on stdin; prints at most one JSON object. Never fails: a bad input passes through (exit 0)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

CONTRACT = Path(__file__).resolve().parent.parent / "contract.md"
EXECUTOR_CLASS = ("slice-executor", "code-reader", "design-drafter", "design-critic")  # as guard.py
WORKTREE_BRIEF = """## In this phase worktree

- One plain command per Bash call: no `&&`, `;`, pipes, heredocs or `cd`.
- File changes by Edit/Write.
- Browser code from a script file (`playwright-cli run-code --filename <file>`), never an inline eval string.
- Data in the main checkout is read by its absolute path."""


def in_worktree(cwd: object) -> bool:
    parts = Path(cwd).parts if isinstance(cwd, str) and cwd else ()
    return any(parts[i:i + 2] == (".claude", "worktrees") for i in range(len(parts) - 1))


def main() -> int:
    try:
        hook = json.loads(sys.stdin.read() or "null")
        agent = hook.get("agent_type") if isinstance(hook, dict) else None
        if not isinstance(agent, str):
            return 0
        name = agent.split(":", 1)[1] if agent.startswith("sikstack:") else agent
        if name not in EXECUTOR_CLASS:
            return 0
        text = CONTRACT.read_text(encoding="utf-8").rstrip("\n")
        if in_worktree(hook.get("cwd")):
            text += "\n\n" + WORKTREE_BRIEF
    except Exception:  # noqa: BLE001 - the hook never breaks a dispatch
        return 0
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
