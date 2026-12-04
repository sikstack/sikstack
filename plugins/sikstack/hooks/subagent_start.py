#!/usr/bin/env python3
"""The SubagentStart hook: a subagent never gets the SessionStart card (that reaches the main session only), so the
executor class (slice-executor, code-reader, design-drafter, design-critic; `agent_type` as `sikstack:<name>`, the
bare name too) gets the plugin's `contract.md` (the one copy of the contract) as `additionalContext`, added before its
first prompt. Any other agent, or no `agent_type`: nothing. hooks.json matches the same four names; the check here
holds if a matcher drifts.

Reads the hook's JSON on stdin; prints at most one JSON object. Never fails: a bad input passes through (exit 0)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

CONTRACT = Path(__file__).resolve().parent.parent / "contract.md"
EXECUTOR_CLASS = ("slice-executor", "code-reader", "design-drafter", "design-critic")  # as guard.py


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
    except Exception:  # noqa: BLE001 - the hook never breaks a dispatch
        return 0
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
