#!/usr/bin/env python3
"""Antigravity SessionStart hook for sikstack.

Antigravity fires SessionStart for both the main session (`conversationId == rootConversationId`)
and every subagent (`conversationId != rootConversationId`), so this one hook serves as the single
injection point for `contract.md`:
- Main session inside `.sikstack/`: `contract.md` + start line + `wf_stamp.engine_session_notes`.
- Subagent inside `.sikstack/`: `contract.md` alone (no duplicated copy in `agents/*.md`).
- Legacy `workflow/` install: migration hint; outside any workspace: install hint (main only).
- Main session, first: this bundle's engine becomes the machine's shared one when it is later, this bundle's folder is
  recorded for the shared `sikstack-adapter`, and one line follows when the shared engine is later than this bundle or
  older than it needs (scripts/wf_shared.py). The notes come from the shared engine when it is later.

Outputs strict Antigravity camelCase protojson (`injectSteps`) and always exits 0."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = sys.dont_write_bytecode or getattr(sys, "pycache_prefix", None) is None

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
CONTRACT = PLUGIN_ROOT / "contract.md"
STATE_DIR = ".sikstack"
OLD_MARKER = Path("workflow") / ".agentic-nested.json"

START_LINE = "This repo has a sikstack workspace: start or continue with the `sik-mode` skill (it reads `sikstack next`)."
OUTSIDE_LINE = (
    "sikstack is installed, but no .sikstack/ workspace is here: the `sik-mode` skill starts one in a git "
    "repo (`sikstack init`){setup}."
)
OLD_LINE = (
    "sikstack is installed, and {where} holds an old workflow/ install: `sikstack migrate` there prints the "
    "move into .sikstack/ (a dry run), and `sikstack migrate --apply` makes it."
)


def _walk(start):
    if not isinstance(start, str) or not start:
        return None
    try:
        here = Path(start).resolve()
    except (OSError, RuntimeError):
        return None
    for d in (here, *here.parents):
        if (d / STATE_DIR).is_dir():
            return "state", d / STATE_DIR
        if (d / OLD_MARKER).is_file():
            return "old", d
    return None


def _notes(state: Path) -> str:
    """`wf_shared.py session-notes`, run apart: its entry follows the shared engine when that one is later."""
    try:
        proc = subprocess.run([sys.executable, *subprocess._args_from_interpreter_flags(),  # -B, -I ... as this hook's
                               str(PLUGIN_ROOT / "scripts" / "wf_shared.py"), "session-notes", str(state)],
                              capture_output=True, text=True, cwd=str(state.parent), timeout=10,
                              env={**os.environ, "SIKSTACK_ROOT": str(state)})
        return proc.stdout if proc.returncode == 0 else ""
    except Exception:  # noqa: BLE001 - never fail a session start
        return ""


def _shared_engine() -> str:
    """wf_shared.session_start for this bundle: the skew line, or "" (never raises)."""
    try:
        scripts = str(PLUGIN_ROOT / "scripts")
        if scripts not in sys.path:
            sys.path.insert(0, scripts)
        import wf_shared
        return wf_shared.session_start(PLUGIN_ROOT, "antigravity")
    except Exception:  # noqa: BLE001 - never fail a session start
        return ""


def _emit(message: str) -> int:
    print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": message}}]}))
    return 0


def main() -> int:
    os.environ["SIKSTACK_NO_OFFER"] = "1"
    try:
        hook = json.loads(sys.stdin.read() or "null")
    except Exception:  # noqa: BLE001
        hook = None
    hook = hook if isinstance(hook, dict) else {}

    conv_id = hook.get("conversationId")
    root_id = hook.get("rootConversationId")
    is_subagent = bool(isinstance(root_id, str) and root_id and isinstance(conv_id, str) and conv_id != root_id)

    data_dir = os.environ.get("PLUGIN_DATA") or ""
    if not is_subagent and data_dir and os.path.isdir(data_dir):
        try:
            scripts = str(PLUGIN_ROOT / "scripts")
            if scripts not in sys.path:
                sys.path.insert(0, scripts)
            import wf_setup
            wf_setup.retry_pending(data_dir)
        except Exception:  # noqa: BLE001
            pass
    skew = "" if is_subagent else _shared_engine()

    candidates = []
    if isinstance(hook.get("cwd"), str):
        candidates.append(hook["cwd"])
    ws = hook.get("workspacePaths")
    if isinstance(ws, list):
        candidates.extend(p for p in ws if isinstance(p, str))

    found = None
    for cand in candidates:
        found = _walk(cand)
        if found:
            break

    try:
        if found and found[0] == "state":
            text = CONTRACT.read_text(encoding="utf-8").rstrip("\n")
            if is_subagent:
                return _emit(text)
            out = f"{text}\n\n{START_LINE}\n"
            block = _notes(found[1])
            if block:
                out = f"{out}\n{block}"
            return _emit(f"{out}\n{skew}\n" if skew else out)
        if is_subagent:
            print("{}")
            return 0
        tail = f"\n\n{skew}" if skew else ""
        if found:
            return _emit(OLD_LINE.format(where=found[1]) + tail)
        set_up = bool(data_dir) and (Path(data_dir) / "install.json").is_file()
        return _emit(OUTSIDE_LINE.format(setup="" if set_up else "; the `setup` skill registers this machine once") + tail)
    except Exception:  # noqa: BLE001
        print("{}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
