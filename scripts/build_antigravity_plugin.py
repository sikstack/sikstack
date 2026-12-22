#!/usr/bin/env python3
"""Build, validate, or install the Antigravity-native sikstack plugin from `plugins/sikstack/`.

Single source of truth: Claude Code's `plugins/sikstack/` stays untouched and passes every
Claude Code static pin, text budget, and smoke test. This script assembles the Antigravity-native
bundle (root `plugin.json`, root `hooks.json`, Antigravity `agents/*.md`, adapted `skills/`,
`adapters/antigravity/`, and portable relative links) into any target directory.

    python3 scripts/build_antigravity_plugin.py --out <dir>
    python3 scripts/build_antigravity_plugin.py --install
    python3 scripts/build_antigravity_plugin.py --check
"""
from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_PLUGIN = REPO_ROOT / "plugins" / "sikstack"
DEFAULT_INSTALL_DIR = Path.home() / ".gemini" / "config" / "plugins" / "sikstack"

TOOL_MAP = {
    "Read": ["read_file"],
    "Glob": ["read_file"],
    "Grep": ["read_file"],
    "Edit": ["edit_file"],
    "MultiEdit": ["edit_file"],
    "Write": ["write_file"],
    "Bash": ["run_command", "manage_task"],
    "WebSearch": ["search_web"],
    "WebFetch": ["search_web"],
    "Agent": ["invoke_subagent", "send_message"],
}

HOOKS_JSON = {
    "sikstack-session": {
        "SessionStart": [
            {
                "type": "command",
                "command": "python3 ./hooks/agy_session_start.py",
                "timeout": 15,
            }
        ]
    },
    "sikstack-guard": {
        "PreToolUse": [
            {
                "matcher": "run_command",
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 ./hooks/agy_guard.py",
                        "timeout": 10,
                    }
                ],
            },
            {
                "matcher": "read_file|view_file|grep_search|find_by_name|list_dir",
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 ./hooks/agy_guard.py",
                        "timeout": 10,
                    }
                ],
            },
        ]
    },
}

LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" fill="none">
  <rect x="20" y="24" width="88" height="20" rx="6" fill="#2563EB"/>
  <rect x="20" y="54" width="68" height="20" rx="6" fill="#0F172A"/>
  <rect x="94" y="54" width="14" height="20" rx="6" fill="#3B82F6"/>
  <rect x="20" y="84" width="88" height="20" rx="6" fill="#1E293B"/>
</svg>
"""

# Files the shipped text names by plugin root that live outside the folders `build` copies whole.
EXTRA_FILES = ("tests/canvas_check.mjs",)

# Claude Code's manifest path -> the bundle's (Antigravity reads a root `plugin.json`).
ROOT_PATH_MAP = {".claude-plugin/plugin.json": "plugin.json"}

# The subagent type for Claude Code's `general-purpose` agent. Antigravity's built-in `self` is a clone of the caller,
# and a subagent (a DECOMP executor running the approach judge) cannot dispatch it; the bundle's own `slice-executor`
# was dispatched in its place and worked. Antigravity's documented built-ins
# (https://antigravity.google/docs/subagents: research, browser, image-generator, self) name none for a general task.
GENERAL_AGENT = "slice-executor"
# Built-in subagent types (same page) the bundle's text may name besides its own agents; `self` is left out on purpose.
BUILTIN_SUBAGENTS = ("research", "browser", "image-generator")

ROOT_PATH_RE = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+)")

HOOK_FILES = (
    "agy_session_start.py",
    "agy_guard.py",
    "guard.py",
    "guard_hold.py",
    "guard_shell.py",
)

AGY_SETUP_SKILL = """---
name: setup
description: "Set sikstack up on this machine, once: make the install id, register it (with an email if you give one), and put `sikstack` and `sikstack-adapter` in your terminal. Optional: the `link` skill works without it."
---

# setup

One setup per machine, and optional: the `link` skill registers the install by itself. Nothing of your work leaves the machine: the server gets only the install id, the email when one is given, and the plugin version.

1. **The email, if any.** Use an email address only if the operator explicitly passed one; otherwise go on with no email and do not ask for one. The account the user confirms on the connect page is who they are.
2. **Run the engine's setup** with the plugin's data folder (`~/.gemini/antigravity/plugin_data/sikstack`, or `$PLUGIN_DATA` when set), and `--email "<email>"` when one was given:

   ```
   sikstack setup [--email "<email>"] --data-dir "${PLUGIN_DATA:-$HOME/.gemini/antigravity/plugin_data/sikstack}"
   ```

3. **Report** what it printed, in a few lines: the install id, whether the registration landed or is pending, and the terminal command lines (with their PATH hint, when given). Then the next step: run the `sik-mode` skill in a repo, and the `link` skill there to see its work on the web.
"""


def _read_source_version(src: Path) -> str:
    meta = json.loads((src / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    ver = meta.get("version")
    if not isinstance(ver, str) or not ver.strip():
        raise RuntimeError("source plugin.json has no readable version")
    return ver.strip()


def _rel_plugin_path(from_rel: str, target_rel: str) -> str:
    """Compute a portable relative POSIX path from `from_rel` (a file inside the plugin) to `target_rel`."""
    start_dir = posixpath.dirname(from_rel)
    if not start_dir:
        return target_rel
    return posixpath.relpath(target_rel, start_dir)


def _bundle_target(target: str) -> str:
    """The bundle path of a plugin-root path Claude Code's text names."""
    for old, new in ROOT_PATH_MAP.items():
        if target == old or target.startswith(old) and not target[len(old):].strip("."):
            return new + target[len(old):]
    return target


def adapt_text(text: str, rel_file: str) -> str:
    """Adapt Claude Code plugin prose/paths to Antigravity-native, machine-independent text."""
    def _replace_root(m: re.Match) -> str:
        return _rel_plugin_path(rel_file, _bundle_target(m.group(1)))

    text = ROOT_PATH_RE.sub(_replace_root, text)
    text = text.replace("${CLAUDE_PLUGIN_ROOT}", ".")
    text = text.replace("${CLAUDE_PLUGIN_DATA}", "${PLUGIN_DATA:-$HOME/.gemini/antigravity/plugin_data/sikstack}")
    text = text.replace("$CLAUDE_PLUGIN_DATA", "${PLUGIN_DATA:-$HOME/.gemini/antigravity/plugin_data/sikstack}")

    for ag in ("slice-executor", "code-reader", "design-drafter", "design-critic"):
        text = text.replace(f"`sikstack:{ag}`", f"`{ag}`")
        text = text.replace(f"sikstack:{ag}", ag)

    text = re.sub(r"`/sikstack:([a-z0-9-]+)`", r"`\1` skill", text)
    text = re.sub(r"/sikstack:([a-z0-9-]+)", r"`\1` skill", text)
    text = text.replace("$ARGUMENTS", "(what the operator asked for)")
    text = text.replace("subagent_type: Explore", "TypeName: research")
    text = text.replace("subagent_type: general-purpose", f"TypeName: {GENERAL_AGENT}")
    text = text.replace("`general-purpose` agent", f"`{GENERAL_AGENT}` subagent")
    text = text.replace("the Agent tool", "the `invoke_subagent` tool")
    text = text.replace("with the Agent tool", "with `invoke_subagent`")
    text = text.replace("`EnterPlanMode`", "inline plan presentation")
    text = text.replace("`ExitPlanMode`", "explicit operator approval")
    text = text.replace(
        "`EnterWorktree`",
        "explicit worktree paths (`cd <wt> && ...` / `git -C <wt>`) or a fresh Antigravity session in `<wt>`",
    )
    text = text.replace("`ExitWorktree`", "return to the main checkout path")
    text = text.replace("`[claude.<row>]`", "`[antigravity.<row>]`")
    text = text.replace("Claude Code", "Antigravity")
    return text


def clean_skill_frontmatter(raw: str, folder_name: str, rel_file: str) -> str:
    m = re.match(r"^---\n(.*?)\n---\n(.*)", raw, re.DOTALL)
    if not m:
        return adapt_text(raw, rel_file)
    fm_text, body = m.group(1), m.group(2)
    desc = ""
    for line in fm_text.splitlines():
        if line.startswith("description:"):
            desc = line.split(":", 1)[1].strip()
            break
    if not desc:
        desc = f'"sikstack {folder_name} skill."'
    elif not (desc.startswith('"') or desc.startswith("'")):
        desc = json.dumps(desc)
    else:
        inner = desc[1:-1]
        desc = json.dumps(adapt_text(inner, rel_file))
    new_fm = f"---\nname: {folder_name}\ndescription: {desc}\n---\n"
    return new_fm + adapt_text(body, rel_file)


def convert_agent(raw: str, rel_file: str) -> str:
    m = re.match(r"^---\n(.*?)\n---\n(.*)", raw, re.DOTALL)
    if not m:
        raise ValueError(f"{rel_file}: missing YAML frontmatter")
    fm_text, body = m.group(1), m.group(2)
    name, desc, tools_raw = "", "", ""
    for line in fm_text.splitlines():
        if line.startswith("name:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("description:"):
            desc = line.split(":", 1)[1].strip()
        elif line.startswith("tools:"):
            tools_raw = line.split(":", 1)[1].strip()

    mapped: list[str] = []
    for t in [x.strip() for x in tools_raw.split(",") if x.strip()]:
        for nt in TOOL_MAP.get(t, []):
            if nt not in mapped:
                mapped.append(nt)
    if not mapped:
        mapped = ["read_file", "edit_file", "write_file", "run_command", "manage_task", "search_web"]

    if desc and not (desc.startswith('"') or desc.startswith("'")):
        desc = json.dumps(desc)

    new_fm = (
        "---\n"
        f"name: {name}\n"
        f"description: {desc}\n"
        "subagent: true\n"
        "mainAgent: false\n"
        f"tools: [{', '.join(mapped)}]\n"
        "---\n\n"
    )
    return new_fm + adapt_text(body.lstrip("\n"), rel_file)


def build(src: Path, dst: Path) -> dict:
    version = _read_source_version(src)
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)

    plugin_json = {
        "name": "sikstack",
        "displayName": "sikstack",
        "version": version,
        "description": (
            "A phase-and-slice workflow for Antigravity: plan a phase, run each slice on its own "
            "subagent executor, review it, and walk it before it lands. State lives in .sikstack/."
        ),
        "logo": "assets/logo.svg",
        "author": {"name": "sikstack"},
        "homepage": "https://sikstack.com",
        "repository": "https://github.com/sikstack/sikstack",
        "suggestedPrompts": [
            "Run sik-mode in this repo to see what is next",
            "Create a new sikstack phase for my request",
            "Review the active phase and prepare it to land",
        ],
    }

    (dst / "plugin.json").write_text(json.dumps(plugin_json, indent=2) + "\n", encoding="utf-8")
    (dst / "hooks.json").write_text(json.dumps(HOOKS_JSON, indent=2) + "\n", encoding="utf-8")

    assets_dir = dst / "assets"
    assets_dir.mkdir()
    (assets_dir / "logo.svg").write_text(LOGO_SVG, encoding="utf-8")

    # contract.md & CHANGELOG.md (wf_stamp reads CHANGELOG.md and changelog/ for release ordering)
    (dst / "contract.md").write_text(
        adapt_text((src / "contract.md").read_text(encoding="utf-8"), "contract.md"),
        encoding="utf-8",
    )
    if (src / "CHANGELOG.md").is_file():
        shutil.copy2(src / "CHANGELOG.md", dst / "CHANGELOG.md")
    if (src / "changelog").is_dir():
        shutil.copytree(src / "changelog", dst / "changelog")

    # Engine scripts & templates
    shutil.copytree(src / "scripts", dst / "scripts", ignore=shutil.ignore_patterns("__pycache__", ".ruff_cache"))
    shutil.copytree(src / "templates", dst / "templates")

    # Hooks
    hooks_dst = dst / "hooks"
    hooks_dst.mkdir()
    for fname in HOOK_FILES:
        src_f = src / "hooks" / fname
        dst_f = hooks_dst / fname
        shutil.copy2(src_f, dst_f)
        if fname.startswith("agy_"):
            dst_f.chmod(dst_f.stat().st_mode | stat.S_IXUSR)

    # Adapters: every harness's, whole, so an engine installed from this bundle serves either harness
    shutil.copytree(src / "adapters", dst / "adapters", ignore=shutil.ignore_patterns("__pycache__", ".ruff_cache"))
    for entry in sorted((dst / "adapters").glob("*/adapter.py")):
        entry.chmod(entry.stat().st_mode | stat.S_IXUSR)

    for rel in EXTRA_FILES:
        if (src / rel).is_file():
            (dst / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / rel, dst / rel)

    # bin/
    bin_dst = dst / "bin"
    bin_dst.mkdir()
    b_engine = bin_dst / "sikstack"
    b_engine.write_text(
        '#!/bin/sh\nhere=$(cd "$(dirname "$0")" && pwd -P)\nexec python3 "$here/../scripts/workflow.py" "$@"\n',
        encoding="utf-8",
    )
    b_engine.chmod(0o755)
    b_adapter = bin_dst / "sikstack-adapter"
    b_adapter.write_text(
        '#!/bin/sh\nhere=$(cd "$(dirname "$0")" && pwd -P)\nexec python3 "$here/../adapters/antigravity/adapter.py" "$@"\n',
        encoding="utf-8",
    )
    b_adapter.chmod(0o755)

    # agents/
    agents_dst = dst / "agents"
    agents_dst.mkdir()
    for ag in sorted((src / "agents").glob("*.md")):
        rel = f"agents/{ag.name}"
        (agents_dst / ag.name).write_text(convert_agent(ag.read_text(encoding="utf-8"), rel), encoding="utf-8")

    # skills/
    skills_dst = dst / "skills"
    shutil.copytree(src / "skills", skills_dst)
    for md in sorted(skills_dst.rglob("*.md")):
        rel = md.relative_to(dst).as_posix()
        if rel == "skills/setup/SKILL.md":
            md.write_text(AGY_SETUP_SKILL, encoding="utf-8")
        elif md.name == "SKILL.md":
            md.write_text(clean_skill_frontmatter(md.read_text(encoding="utf-8"), md.parent.name, rel), encoding="utf-8")
        else:
            md.write_text(adapt_text(md.read_text(encoding="utf-8"), rel), encoding="utf-8")

    return {"version": version, "dest": str(dst)}


def install_shared(plugin_dir: Path) -> list[str]:
    """Make the built bundle's engine the machine's shared one when it is later than the installed one, and record the
    bundle for the shared `sikstack-adapter`: the bundle's own `scripts/wf_shared.py install`, what its session start
    runs. It writes only the shared wrappers (`~/.local/bin/sikstack`, `sikstack-adapter`), never one into this bundle."""
    proc = subprocess.run([sys.executable, str(plugin_dir / "scripts" / "wf_shared.py"), "install", "antigravity"],
                          capture_output=True, text=True)
    return [line for line in (proc.stdout + proc.stderr).splitlines() if line.strip()]


AGENT_FORM_RE = re.compile(r"(?<![\w/-])sikstack:([a-z][a-z0-9-]*)")
SUBAGENT_TYPE_RE = re.compile(r"\b(?:subagent_type|TypeName)\s*[:=]\s*`?([A-Za-z][\w:-]*)")
UP_PATH_RE = re.compile(r"(?<![\w./-])((?:\.\./)+[\w.-]+(?:/[\w.-]+)*)")
MANIFEST_RE = re.compile(r"(?<![\w-])([\w./-]*plugin\.json)\b")
HOOK_PATH_RE = re.compile(r"(?<!\S)\./([\w./-]+)")


def _exists_in(bundle: Path, base_rel: str, path: str) -> bool:
    """Whether `path`, read from the folder `base_rel` of the bundle, names a file or folder inside the bundle."""
    joined = posixpath.normpath(posixpath.join(base_rel, path.rstrip(".")))
    return not (joined == ".." or joined.startswith("../")) and (bundle / joined).exists()


AGY_ROUTE = "adapters/antigravity/adapter_route.py"
CC_ROUTE = "adapters/claude_code/adapter_route.py"
ROUTE_LINES = "adapters/claude_code/adapter_route_lines.py"


def _assigned(bundle: Path, rel: str, name: str):
    """The literal a module of the bundle assigns to `name` at its top, or None (no file, no such literal)."""
    import ast
    path = bundle / rel
    if not path.is_file():
        return None
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            try:
                return ast.literal_eval(node.value)
            except ValueError:
                return None
    return None


def _route_agents(bundle: Path) -> list[str]:
    """The agent names the Antigravity adapter's route table dispatches (`ROUTE_AGENT`'s values)."""
    agents = _assigned(bundle, AGY_ROUTE, "ROUTE_AGENT")
    return [v for v in agents.values() if isinstance(v, str)] if isinstance(agents, dict) else []


def _route_paths(bundle: Path) -> list[str]:
    """Every way a path the Antigravity route prints (adapter_route_lines.slice_plan_lines and grounding_advice) is not
    in the bundle: each playbook its KIND_PLAYBOOKS maps a kind to, each plan.md heading's playbook and the grounding
    doc; and a KIND_PLAYBOOKS that differs from Claude Code's PLAYBOOKS (one playbook set for both harnesses)."""
    problems: list[str] = []
    table = _assigned(bundle, AGY_ROUTE, "KIND_PLAYBOOKS")
    if not isinstance(table, dict):
        return [f"{AGY_ROUTE}: no KIND_PLAYBOOKS literal to check"]
    claude = _assigned(bundle, CC_ROUTE, "PLAYBOOKS")
    if table != claude:
        problems.append(f"{AGY_ROUTE}: KIND_PLAYBOOKS {table!r} differs from {CC_ROUTE}'s PLAYBOOKS {claude!r}")
    folder = _assigned(bundle, ROUTE_LINES, "PLAYBOOKS_REL")
    heads = _assigned(bundle, ROUTE_LINES, "PLAN_PLAYBOOKS")
    ground = _assigned(bundle, ROUTE_LINES, "GROUND_REL")
    if not (isinstance(folder, str) and isinstance(heads, tuple) and isinstance(ground, str)):
        return problems + [f"{ROUTE_LINES}: no PLAYBOOKS_REL, PLAN_PLAYBOOKS or GROUND_REL literal to check"]
    names = [(f"kind {kind}", n) for kind, ns in sorted(table.items()) for n in (ns or [])]
    names += [(f"plan.md's ## {head}", n) for head, n in heads]
    for why, name in names:
        if not (bundle / folder / name).is_file():
            problems.append(f"{AGY_ROUTE}: route prints {folder}/{name} for {why}, which is not in the bundle")
    if not (bundle / ground).is_file():
        problems.append(f"{ROUTE_LINES}: a decomposition's grounding advice names {ground}, which is not in the bundle")
    return problems


def check_bundle(bundle: Path, src: Path | None = None) -> list[str]:
    """Every way the bundle's text or hooks name what the bundle lacks; with `src`, every plugin-root path the
    source text names, as it lands in the bundle."""
    problems: list[str] = []
    agents = {p.stem for p in (bundle / "agents").glob("*.md")}
    dispatchable = agents | set(BUILTIN_SUBAGENTS)
    for md in sorted(bundle.rglob("*.md")):
        rel = md.relative_to(bundle).as_posix()
        if rel == "CHANGELOG.md" or rel.startswith(("changelog/", "templates/")):
            continue
        base = posixpath.dirname(rel)
        text = md.read_text(encoding="utf-8")
        if "${CLAUDE_PLUGIN_ROOT}" in text:
            problems.append(f"{rel}: unresolved ${{CLAUDE_PLUGIN_ROOT}}")
        if "${CLAUDE_PLUGIN_DATA}" in text:
            problems.append(f"{rel}: unresolved ${{CLAUDE_PLUGIN_DATA}}")
        for name in sorted(set(AGENT_FORM_RE.findall(text))):
            problems.append(f"{rel}: names `sikstack:{name}`, a Claude Code form the bundle has no {name!r} under")
        for name in sorted(set(SUBAGENT_TYPE_RE.findall(text))):
            if name not in dispatchable:
                problems.append(f"{rel}: subagent type {name!r} is neither a bundle agent nor a built-in "
                                f"a subagent can dispatch ({', '.join(sorted(dispatchable))})")
        if "general-purpose" in text:
            problems.append(f"{rel}: names Claude Code's `general-purpose` agent type, which Antigravity has not")
        # a path that runs on into a `<placeholder>` (a URL template such as `../blob/<sha>/...`) cannot be checked
        ups = {m.group(1) for m in UP_PATH_RE.finditer(text) if not text.startswith(("/<", "<"), m.end())}
        for path in sorted(ups):
            if not _exists_in(bundle, base, path):
                problems.append(f"{rel}: relative path {path} is not in the bundle")
        for path in sorted(set(MANIFEST_RE.findall(text))):
            where = base if path.startswith(("./", "../")) else ""
            if not _exists_in(bundle, where, path):
                problems.append(f"{rel}: manifest path {path} is not in the bundle")
    hooks = bundle / "hooks.json"
    if hooks.is_file():
        for path in sorted(set(HOOK_PATH_RE.findall(hooks.read_text(encoding="utf-8")))):
            if not (bundle / path).is_file():
                problems.append(f"hooks.json: runs ./{path}, which is not in the bundle")
    for name in _route_agents(bundle):
        if name not in dispatchable:
            problems.append(f"{AGY_ROUTE}: routes to {name!r}, neither a bundle agent nor "
                            f"a built-in a subagent can dispatch")
    problems += _route_paths(bundle)
    if src is not None:
        for md in sorted([src / "contract.md", *(src / "skills").rglob("*.md"), *(src / "agents").glob("*.md")]):
            if not md.is_file():
                continue
            rel = md.relative_to(src).as_posix()
            for target in sorted(set(ROOT_PATH_RE.findall(md.read_text(encoding="utf-8")))):
                if not _exists_in(bundle, "", _bundle_target(target)):
                    problems.append(f"{rel}: plugin-root path {target} lands as {_bundle_target(target).rstrip('.')}, "
                                    "which is not in the bundle")
    agy = shutil.which("agy")
    if agy:
        proc = subprocess.run([agy, "plugin", "validate", "--strict", str(bundle)], capture_output=True, text=True)
        if proc.returncode != 0:
            problems.append(f"agy plugin validate --strict failed:\n{(proc.stdout + proc.stderr).strip()}")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--source", default=str(SRC_PLUGIN), help="source plugins/sikstack directory")
    parser.add_argument("--out", default=None, help="output directory for assembled Antigravity plugin")
    parser.add_argument("--install", action="store_true", help=f"install to {DEFAULT_INSTALL_DIR}, and its engine as the machine's shared one when later")
    parser.add_argument("--check", action="store_true", help="build to a temp folder and validate strictly")
    args = parser.parse_args(argv)

    src = Path(args.source).resolve()
    if args.check:
        with tempfile.TemporaryDirectory(prefix="sikstack-agy-check-") as tmp:
            out = Path(tmp) / "sikstack"
            info = build(src, out)
            problems = check_bundle(out, src)
            if problems:
                for p in problems:
                    print(f"FAIL: {p}", file=sys.stderr)
                return 1
            print(f"PASS: Antigravity plugin {info['version']} built and validated cleanly.")
            return 0

    if args.install:
        out = Path(args.out).expanduser().resolve() if args.out else DEFAULT_INSTALL_DIR
        info = build(src, out)
        problems = check_bundle(out, src)
        if problems:
            for p in problems:
                print(f"FAIL: {p}", file=sys.stderr)
            return 1
        notes = install_shared(out)
        print(f"Installed Antigravity sikstack {info['version']} to {out}")
        for n in notes:
            print(f"  - {n}")
        return 0

    if not args.out:
        parser.error("specify --out <dir>, --install, or --check")
    out = Path(args.out).expanduser().resolve()
    info = build(src, out)
    print(f"Built Antigravity sikstack {info['version']} at {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
