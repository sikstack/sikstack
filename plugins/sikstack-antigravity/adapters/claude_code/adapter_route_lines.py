"""`route <slice>`'s lines below each harness's adapter_route.py: the playbook= lines (every harness's route prints
them from here, each into its own plugin), the grounding advice= of a decomposition, and Claude Code's branch_* lines
that run a checkout's own agent text."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import wf_shared
from wf_store import HOST_ROOT, ROOT
from wf_model import nested_repos
from wf_record_git import default_merge_base, repo_default_branch, rev_parse

# The calling Claude Code plugin (its agents are the installed ones), which the shared engine runs outside of.
PLUGIN_ROOT = wf_shared.harness_plugin_root("claude_code")

# The paths below are read inside the calling harness's own plugin (wf_shared.harness_plugin_root: the shared engine
# runs from outside it; an executor's shell has no plugin-root variable). scripts/build_antigravity_plugin.py --check
# reads these three names and each adapter's playbook table, and fails a bundle that lacks a file they name.
PLAYBOOKS_REL = "skills/do-whole-phase/playbooks"
# A plan.md heading that adds a playbook beside the kind's: `## Wave` adds wave.md; `## Writer` (the texts the operator
# asked the writer for; it runs only on their ask) adds writer.md.
PLAN_PLAYBOOKS = (("Wave", "wave.md"), ("Writer", "writer.md"))
GROUND_REL = "skills/do-whole-phase/reference/ground.md"
# Grounding runs by default (playbooks/decompose.md): a decomposition whose plan.md names neither the read
# (reference/ground.md) nor its output (topics/grounding.md) gets one advice= line; advice, never a refusal.
GROUNDING_RE = re.compile(r"ground(?:ing)?\.md")


def _plan_text(sdir: Path) -> str:
    try:
        return (sdir / "plan.md").read_text(encoding="utf-8")
    except OSError:
        return ""


def slice_plan_lines(kind, sdir: Path, table: dict, harness: str) -> list:
    """`route <slice>`'s playbook= line(s) from `table` (an adapter's {kind: [playbook names]}): the kind's playbooks,
    then one per PLAN_PLAYBOOKS heading plan.md carries; co-work and a kind with none print why there is none."""
    if kind == "co-work":
        lines = ["playbook=none (co-work runs inline on the orchestrator: the design-cowork skill)"]
    elif table.get(kind):
        lines = [playbook_line(name, harness) for name in table[kind]]
    elif kind in table:
        lines = [f"playbook=none ({kind}: no playbook; the plan and its phase are the brief)"]
    else:
        lines = [f"playbook=none (unknown kind {kind if kind not in (None, '') else 'unset'})"]
    plan = _plan_text(sdir)
    for heading, name in PLAN_PLAYBOOKS:
        if re.search(rf"^##[ \t]+{heading}[ \t]*$", plan, re.M):
            lines.append(playbook_line(name, harness))
    return lines


def playbook_line(name: str, harness: str) -> str:
    """`playbook=<path>` when the calling harness's plugin holds it, else a `playbook=missing (...)` line saying where
    it looked."""
    path = wf_shared.harness_plugin_root(harness) / PLAYBOOKS_REL / name
    if path.is_file():
        return f"playbook={path}"
    name = wf_shared.HARNESS_NAME[harness]
    return (f"playbook=missing ({path} is not there: the shared sikstack-adapter reads the plugin folder {name}'s "
            f"session start names, so run route from a {name} session; in one, update the plugin "
            f"({wf_shared.UPDATE_HOW[harness]}), then restart {name})")


def grounding_advice(kind, sdir: Path, harness: str) -> list:
    """The advice= line for a decomposition whose plan.md neither runs nor names the grounding read, naming the
    calling harness's own ground.md; else []."""
    if kind != "decomposition" or GROUNDING_RE.search(_plan_text(sdir)):
        return []
    ground = wf_shared.harness_plugin_root(harness) / GROUND_REL
    return [f"advice=this decomposition's plan.md neither runs nor names the grounding read, which runs by default "
            f"({ground}): run it, or say in plan.md why this cut needs none, naming ground.md"]


# An implementation or fix plan opens with its promise (do-whole-phase/SKILL.md): a `## Promise` heading, a sentence
# under it and a `run:` line naming what fails before the change. Advice, never a refusal; no plan.md is "plan it".
# A body line is read without its emphasis marks and what leads it (a list marker); a `shrink:` line is no sentence.
PROMISE_RE = re.compile(r"^##[ \t]+Promise[ \t]*\n(.*?)(?=^##[ \t]|\Z)", re.M | re.S)
PROMISE_LABEL_RE = re.compile(r"(?:\d+[.)]|\W)*(?:(run|shrink):)?\s*(.*)")


def promise_advice(kind, sdir: Path) -> list:
    """The advice= line for an implementation or fix slice whose plan.md lacks the `## Promise` form; else []."""
    if kind not in ("implementation", "fix") or not (sdir / "plan.md").is_file():
        return []
    match = PROMISE_RE.search(_plan_text(sdir))
    body = re.sub(r"[*_`]", "", match.group(1)).splitlines() if match else []
    filled = {m[1] for m in map(PROMISE_LABEL_RE.match, body) if m[2]}  # the labels holding text; None: a sentence
    if {None, "run"} <= filled:
        return []
    return ["advice=this plan.md lacks its promise: open it with `## Promise`, one or two sentences on the narrowest "
            "thing this slice guarantees, then a `run:` line naming the test or walkthrough step that fails before "
            "the change and passes after"]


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
