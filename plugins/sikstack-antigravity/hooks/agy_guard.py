#!/usr/bin/env python3
"""Antigravity PreToolUse guard hook wrapping sikstack's guard.py and guard_hold.py.

Enforces the same invariants as Claude Code's guard:
- Global: no `git push --force`, no `rm -rf` outside temp folders / Antigravity session scratchpad,
  and pass-record / acceptance-gate holds (`guard_hold.decide_hold`).
- Subagent executor-class (`slice-executor`, `code-reader`, `design-drafter`, `design-critic`):
  no commits, pushes, merges, worktree mutations, `gh pr` writes, or state-mutating `sikstack` commands.
- Blind reader (`code-reader`): no reads into `.sikstack/` via file tools or shell commands.

Subagent identity is resolved from explicit hook fields when present, else by correlating
`conversationId != rootConversationId` against the parent conversation's `transcript_full.jsonl`
(cached per conversationId so repeated calls do no re-parsing).

Outputs strict Antigravity camelCase protojson (`decision`, `reason`) and always exits 0."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = sys.dont_write_bytecode or getattr(sys, "pycache_prefix", None) is None
HOOK_DIR = Path(__file__).resolve().parent
if str(HOOK_DIR) not in sys.path:
    sys.path.insert(0, str(HOOK_DIR))

import guard  # noqa: E402
from guard_hold import decide_hold  # noqa: E402
from guard_shell import BLIND, EXECUTOR_CLASS  # noqa: E402

READ_TOOLS = ("read_file", "view_file", "grep_search", "find_by_name", "list_dir")
PATH_ARG_KEYS = ("Path", "AbsolutePath", "DirectoryPath", "SearchPath", "SearchDirectory", "file_path", "path")
STATE_PATH_RE = re.compile(r"(?:^|/)\.sikstack(?:/|$)")


def _cache_file() -> Path:
    data_dir = os.environ.get("PLUGIN_DATA")
    if data_dir and os.path.isdir(data_dir):
        return Path(data_dir) / "subagent_types.json"
    return Path(tempfile.gettempdir()) / f"sikstack-agy-subagents-{os.getuid()}.json"


def _cache_get(conv_id: str):
    try:
        data = json.loads(_cache_file().read_text(encoding="utf-8"))
        if isinstance(data, dict) and conv_id in data:
            return data[conv_id]
    except Exception:  # noqa: BLE001
        pass
    return None


def _cache_put(conv_id: str, agent_name: str) -> None:
    try:
        path = _cache_file()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except Exception:  # noqa: BLE001
            data = {}
        if len(data) > 512:
            for k in list(data.keys())[:256]:
                data.pop(k, None)
        data[conv_id] = agent_name
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_sub_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, str(path))
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    except Exception:  # noqa: BLE001
        pass


def _unquote(val) -> str:
    if not isinstance(val, str):
        return ""
    if val.startswith('"') and val.endswith('"'):
        try:
            parsed = json.loads(val)
            if isinstance(parsed, str):
                return parsed
        except ValueError:
            pass
    return val.strip('"')


def _child_first_prompt(tpath: str) -> str:
    try:
        for raw in Path(tpath).read_text(encoding="utf-8", errors="replace").splitlines()[:6]:
            step = json.loads(raw)
            if step.get("type") == "SYSTEM_MESSAGE" and "sender=" in str(step.get("content", "")):
                m = re.search(r"content=(.+?)\n</SYSTEM_MESSAGE>", step["content"], re.DOTALL)
                if m:
                    return m.group(1).strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def _resolve_subagent_type_from_parent(hook: dict):
    conv_id = hook.get("conversationId")
    root_id = hook.get("rootConversationId")
    tpath = hook.get("transcriptPath")
    if not (isinstance(conv_id, str) and isinstance(root_id, str) and conv_id and root_id and conv_id != root_id):
        return None
    cached = _cache_get(conv_id)
    if cached is not None:
        return cached
    if not isinstance(tpath, str) or not tpath:
        return None
    try:
        # <brain>/<conv_id>/.system_generated/logs/transcript_full.jsonl
        brain_dir = Path(tpath).parents[3]
        parent_log = brain_dir / root_id / ".system_generated" / "logs" / "transcript_full.jsonl"
        if not parent_log.is_file():
            parent_log = brain_dir / root_id / ".system_generated" / "logs" / "transcript.jsonl"
        if not parent_log.is_file():
            return None

        last_planner_step = -1
        last_tool_calls: list[dict] = []
        invoke_calls: list[tuple[str, str]] = []  # (TypeName, Prompt)

        for raw in parent_log.read_text(encoding="utf-8", errors="replace").splitlines():
            if not raw.strip():
                continue
            try:
                step = json.loads(raw)
            except ValueError:
                continue
            stype = step.get("type")
            sidx = step.get("step_index")
            if stype == "PLANNER_RESPONSE" and isinstance(step.get("tool_calls"), list) and isinstance(sidx, int):
                last_planner_step = sidx
                last_tool_calls = step["tool_calls"]
                for tc in last_tool_calls:
                    if tc.get("name") == "invoke_subagent":
                        args = tc.get("args") or {}
                        invoke_calls.append((_unquote(args.get("TypeName")), _unquote(args.get("Prompt"))))
            elif stype == "GENERIC" and isinstance(step.get("content"), str) and conv_id in step["content"]:
                # Exact positional match: step_index = planner_step + 1 + tool_call_index
                if isinstance(sidx, int) and last_planner_step >= 0:
                    offset = sidx - last_planner_step - 1
                    if 0 <= offset < len(last_tool_calls):
                        tc = last_tool_calls[offset]
                        if tc.get("name") == "invoke_subagent":
                            tn = _unquote((tc.get("args") or {}).get("TypeName"))
                            if tn:
                                _cache_put(conv_id, tn)
                                return tn
                # Prompt-content fallback when sibling steps shift offsets
                prompt = _child_first_prompt(tpath)
                if prompt:
                    for tn, p in reversed(invoke_calls):
                        if p and (p == prompt or prompt.startswith(p[:80])):
                            _cache_put(conv_id, tn)
                            return tn
                for tc in last_tool_calls:
                    if tc.get("name") == "invoke_subagent":
                        tn = _unquote((tc.get("args") or {}).get("TypeName"))
                        if tn:
                            _cache_put(conv_id, tn)
                            return tn
    except Exception:  # noqa: BLE001
        return None
    return None


def _detect_agent(hook: dict):
    for key in ("agentType", "agentName", "subagentType", "subagentName", "agent_type"):
        val = hook.get(key)
        if isinstance(val, str):
            name = val.split(":", 1)[1] if ":" in val else val
            if name in EXECUTOR_CLASS:
                return name
    tn = _resolve_subagent_type_from_parent(hook)
    if isinstance(tn, str):
        name = tn.split(":", 1)[1] if ":" in tn else tn
        if name in EXECUTOR_CLASS:
            return name
    return None


def _check_blind_args(agent: str, args: dict):
    for key in PATH_ARG_KEYS:
        val = args.get(key)
        if isinstance(val, str) and STATE_PATH_RE.search(val):
            return (
                "deny",
                f"sikstack guard: {agent} is blind to .sikstack/ records -- read only the diff and repo files",
            )
    return None


def main() -> int:
    try:
        hook = json.loads(sys.stdin.read() or "null")
        if not isinstance(hook, dict):
            print("{}")
            return 0
        tool_call = hook.get("toolCall")
        if not isinstance(tool_call, dict):
            print("{}")
            return 0
        tool = tool_call.get("name") or ""
        args = tool_call.get("args") or {}
        if not isinstance(args, dict):
            print("{}")
            return 0

        agent = _detect_agent(hook)
        cwd = hook.get("cwd") if isinstance(hook.get("cwd"), str) and os.path.isabs(hook.get("cwd")) else None
        ws = hook.get("workspacePaths")
        session_dir = ws[0] if isinstance(ws, list) and ws and isinstance(ws[0], str) else (cwd or os.getcwd())
        env = dict(os.environ)
        artifact_dir = hook.get("artifactDirectoryPath")
        if isinstance(artifact_dir, str) and artifact_dir:
            env["ANTIGRAVITY_ARTIFACT_DIR"] = artifact_dir

        verdict = None
        if tool in READ_TOOLS:
            if agent in BLIND:
                verdict = _check_blind_args(agent, args)
        elif tool == "run_command":
            command = args.get("CommandLine")
            if isinstance(command, str):
                verdict = guard.decide(command, cwd, env)
                if verdict is None or verdict[0] != "deny":
                    verdict = decide_hold(command, cwd or session_dir) or verdict
                if (verdict is None or verdict[0] != "deny") and agent is not None:
                    verdict = guard.decide_agent(
                        agent,
                        command,
                        os.path.realpath(cwd or session_dir),
                        os.path.realpath(session_dir),
                    ) or verdict

        if verdict is None:
            print("{}")
            return 0
        decision, reason = verdict
        print(json.dumps({"decision": decision, "reason": reason}))
        return 0
    except Exception:  # noqa: BLE001 - never break a session
        print("{}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
