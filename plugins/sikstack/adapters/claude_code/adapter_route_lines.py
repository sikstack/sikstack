"""`route <slice>`'s extra lines below adapter_route.py: the grounding advice= of a decomposition and the branch_* lines
that run a checkout's own agent text."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from wf_store import HOST_ROOT, ROOT
from wf_model import nested_repos
from wf_record_git import default_merge_base, repo_default_branch, rev_parse

PLUGIN_ROOT = Path(__file__).resolve().parents[2]  # the plugin this adapter runs from: its agents are the installed ones

# Grounding runs by default (playbooks/decompose.md): a decomposition whose plan.md names neither the read
# (reference/ground.md) nor its output (topics/grounding.md) gets one advice= line; advice, never a refusal.
GROUNDING_RE = re.compile(r"ground(?:ing)?\.md")
GROUND_DOC = PLUGIN_ROOT / "skills" / "do-whole-phase" / "reference" / "ground.md"


def grounding_advice(kind, sdir: Path) -> list:
    """The advice= line for a decomposition whose plan.md neither runs nor names the grounding read; else []."""
    if kind != "decomposition":
        return []
    try:
        plan = (sdir / "plan.md").read_text(encoding="utf-8")
    except OSError:
        plan = ""
    if GROUNDING_RE.search(plan):
        return []
    return [f"advice=this decomposition's plan.md neither runs nor names the grounding read, which runs by default "
            f"({GROUND_DOC}): run it, or say in plan.md why this cut needs none, naming ground.md"]


# A phase that changes the plugin's own agent texts runs them (59271105): Claude Code dispatches `sikstack:<agent>` from
# the installed plugin, and loads a project agent (`.claude/agents/*.md` under the session's folder, its frontmatter
# `name` the subagent_type, outranking a plugin's) at session start only (a file written mid-session was not found by
# 2.1.347, run in P156-t4). So when a checkout's own sikstack plugin (`plugins/sikstack/` or the plugin at a repo's top)
# holds an agents/<agent>.md the phase changed (it differs from the same file at the checkout's base: its merge-base
# with the repo's default branch, uncommitted edits included) and that differs from the installed one, route names a
# copy of it as a project agent, its bare name (the guard's _agent holds `slice-executor` as it holds
# `sikstack:slice-executor`), and that one limit. A text equal to its base is the default branch's, older or newer than
# the installed plugin: running it would only swap one released text for another, so it prints nothing.

def _plugin_name(plugin: Path):
    try:
        data = json.loads((plugin / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data.get("name") if isinstance(data, dict) else None


def _changed_since_base(text: Path, default_branch=None) -> bool:
    """True when the file `text` differs from itself at its checkout's base (merge-base of HEAD with the repo's default
    branch, else HEAD), or is absent there; False when equal, or when git cannot say (no repository, no commit)."""
    where = text.parent
    head = rev_parse("HEAD", where)
    if head is None:
        return False
    name = repo_default_branch(where, default_branch)
    base = (default_merge_base(where, name, head) if name else None) or head
    try:
        proc = subprocess.run(["git", "show", f"{base}:./{text.name}"], cwd=str(where), capture_output=True)
        return proc.returncode != 0 or proc.stdout != text.read_bytes()
    except OSError:
        return False


def branch_agent_lines(agent: str, plugin_name: str, installed_type: str) -> list:
    """branch_agent= / branch_dispatch= / branch_limit= for `agent` (dispatched as `installed_type` from the installed
    plugin) when this checkout's `plugin_name` plugin holds an agents/<agent>.md the phase changed and that differs
    from the installed one; [] otherwise."""
    top = HOST_ROOT if HOST_ROOT is not None else ROOT.parent
    repos = [r for r in nested_repos() if isinstance(r, dict) and isinstance(r.get("path"), str)]
    roots = [(top, None)] + [(top / r["path"], r.get("default_branch")) for r in repos]
    try:
        installed = (PLUGIN_ROOT / "agents" / f"{agent}.md").read_bytes()
    except OSError:
        installed = None
    for plugin, default in ((p, d) for root, d in roots for p in (root / "plugins" / plugin_name, root)):
        text = plugin / "agents" / f"{agent}.md"
        if not text.is_file() or _plugin_name(plugin) != plugin_name or plugin.resolve() == PLUGIN_ROOT:
            continue
        if text.read_bytes() == installed or not _changed_since_base(text, default):
            return []
        copy = top / ".claude" / "agents" / f"{plugin_name}-branch-{agent}.md"
        return [f"branch_agent={text}",
                f"branch_dispatch=write branch_agent to {copy}, each ${{CLAUDE_PLUGIN_ROOT}} in it as {plugin}, then "
                f"dispatch subagent_type={agent} (the bare name: the guard holds it by the executor rules); delete the "
                f"copy when the phase stops running it",
                f"branch_limit=Claude Code loads a project agent at session start only: dispatch it from a session "
                f"started in {top} after the copy; a session already running has only {installed_type}, the "
                f"installed text"]
    return []
