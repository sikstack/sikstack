#!/usr/bin/env python3
"""The plugin's size caps, per kind, from scripts/wf_caps.py (Claude Code's documented limits).

    python3 tests/text_budget.py [PLUGIN_DIR]    exit 1 naming each file over its hard cap, its size and the cap

Per kind (wf_caps): above the hard cap fails; above the near line (80% of hard) prints one warning line asking for a
split, or a cut to the soft cap (half of hard), and the exit is unaffected. Never trim a file to just under the line.
A near line is advice for every kind alike, never a failure, here or in a check built on this one (smoke Test 0b reads
the exit): CHANGELOG.md crosses its near line on a branch, which may not move releases out (the landing rolls it).
- read: every plugin file, in bytes. The files are `git ls-files --cached --others --exclude-standard` in the plugin
  folder (tracked plus new, unignored); outside git (a copied or installed plugin), or when git lists none there, a
  walk that skips what git skips (.git, __pycache__, *.pyc, .DS_Store, .venv, .env, keys). Symlinks are skipped.
  CHANGELOG.md's lines carry the roll rule (the landing moves its oldest releases).
- skill_body: each skills/<name>/SKILL.md, its lines after the frontmatter.
- claude_md: any CLAUDE.md or .claude/rules/*.md file the plugin holds, its lines.
- description: each skill's SKILL.md and agents/*.md, its frontmatter `description` plus `when_to_use`, unquoted
  (a folded or literal block's lines joined by one space), in characters.
- the card (what hooks/session_start.py's card() returns: contract.md plus the hook's start line): the hook kind's
  soft cap in characters, since the hook's notes and resume card share its output; above it fails.
There is no per-file budget and no exception list: a file past its hard cap splits.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
WALK_SKIP_NAMES = {".git", ".DS_Store", ".cache", ".assets", ".venv", ".env", "__pycache__", "site"}
WALK_SKIP_SUFFIXES = (".pyc", ".pyo", ".pem", ".key")
# The changelog's roll rule (its preamble), added to CHANGELOG.md's lines.
ROLL = "; the landing moves its oldest releases to the next changelog/NN.md (a branch never does)"


def _caps(root: Path):
    sys.path.insert(0, str(root / "scripts"))
    import wf_caps
    return wf_caps


def frontmatter(path: Path) -> "tuple[dict, list] | None":
    """({key: value}, body lines) of a file opening with `---` frontmatter, else None. A value is unquoted; a folded
    or literal block's lines are joined by one space."""
    lines = path.read_text(encoding="utf-8").split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    end = next((i for i, ln in enumerate(lines[1:], 1) if ln.strip() == "---"), None)
    if end is None:
        return None
    meta = {}
    for i in range(1, end):
        ln = lines[i]
        if ln[:1] in (" ", "\t") or ":" not in ln:
            continue
        key, _, val = ln.partition(":")
        val = val.strip()
        if val in (">", "|", ">-", "|-", ""):
            block = []
            for nxt in lines[i + 1:end]:
                if nxt.startswith((" ", "\t")) and nxt.strip():
                    block.append(nxt.strip())
                else:
                    break
            val = " ".join(block)
        elif len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        meta[key.strip()] = val
    body = lines[end + 1:]
    if body and body[-1] == "":
        body = body[:-1]
    return meta, body


def description(path: Path) -> "str | None":
    """The frontmatter description plus `when_to_use` (joined by one space), or None without a description."""
    fm = frontmatter(path)
    if fm is None or "description" not in fm[0]:
        return None
    meta = fm[0]
    return " ".join(v for v in (meta["description"], meta.get("when_to_use", "")) if v)


def plugin_files(root: Path) -> list:
    """Every file of the plugin, relative: git's list (tracked plus new, unignored), else a walk."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        proc = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "."],
                              cwd=root, env=env, capture_output=True)
        listed = sorted({r for r in proc.stdout.decode("utf-8", "replace").split("\0") if r}) if proc.returncode == 0 else []
    except OSError:
        listed = []
    if not listed:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in WALK_SKIP_NAMES]
            for name in filenames:
                if name in WALK_SKIP_NAMES or name.endswith(WALK_SKIP_SUFFIXES) or name.startswith("knowledge_deploy_key"):
                    continue
                listed.append((Path(dirpath) / name).relative_to(root).as_posix())
        listed.sort()
    return [r for r in listed if (root / r).is_file() and not (root / r).is_symlink()]


def file_sizes(root: Path) -> dict:
    """{path: bytes}."""
    return {rel: (root / rel).stat().st_size for rel in plugin_files(root)}


def _judge(cap, label: str, n: int, extra: str = "") -> tuple:
    """(warning or None, problem or None) of one measure against one cap."""
    if n > cap.hard:
        return None, f"over the hard cap: {label} is {n} {cap.unit}, the cap is {cap.hard} {cap.unit}{extra}"
    if n > cap.near:
        return (f"warning: {label} is {n} {cap.unit}, above the {cap.near} {cap.unit} near line of the {cap.hard} "
                f"{cap.unit} hard cap: split it, or cut it to the {cap.soft} {cap.unit} soft cap{extra}"), None
    return None, None


def card_text(root: Path) -> "str | None":
    """The card the session-start hook prints inside a workspace: the output of `root`'s own hooks/session_start.py
    card(), loaded from that file (never a module another root left in sys.modules), or None without a contract."""
    hook = root / "hooks" / "session_start.py"
    if not (root / "contract.md").is_file() or not hook.is_file():
        return None
    spec = importlib.util.spec_from_file_location(f"_text_budget_session_start_{id(root)}", hook)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.card(root / ".sikstack")


def check(root: Path) -> tuple:
    """(warnings, problems, counts) over every kind."""
    caps = _caps(root)
    warnings, problems = [], []
    files = file_sizes(root)

    def add(pair):
        w, p = pair
        warnings.extend([w] if w else [])
        problems.extend([p] if p else [])

    for rel, n in sorted(files.items()):
        add(_judge(caps.READ, rel, n, ROLL if rel == "CHANGELOG.md" else ""))
    skills = descs = rules = 0
    for rel in sorted(files):
        parts = rel.split("/")
        is_skill = parts[0] == "skills" and len(parts) == 3 and parts[2] == "SKILL.md"
        is_agent = parts[0] == "agents" and len(parts) == 2 and rel.endswith(".md")
        if parts[-1] == "CLAUDE.md" or (len(parts) >= 3 and parts[-3:-1] == [".claude", "rules"] and rel.endswith(".md")):
            rules += 1
            add(_judge(caps.CLAUDE_MD, rel, len((root / rel).read_text(encoding="utf-8").splitlines())))
        if not (is_skill or is_agent):
            continue
        try:
            fm = frontmatter(root / rel)
        except (OSError, UnicodeDecodeError):
            continue
        if is_skill:
            skills += 1
            body = fm[1] if fm else (root / rel).read_text(encoding="utf-8").splitlines()
            add(_judge(caps.SKILL_BODY, f"{rel} body", len(body)))
        d = description(root / rel)
        if d is not None:
            descs += 1
            add(_judge(caps.DESCRIPTION, f"description of {rel}", len(d)))
    card = card_text(root)
    if card is not None and len(card) > caps.HOOK_OUTPUT.soft:
        problems.append(f"over the card cap: the session-start card (contract.md) is {len(card)} characters, the cap "
                        f"is {caps.HOOK_OUTPUT.soft} characters (half the {caps.HOOK_OUTPUT.hard}-character hook output)")
    counts = {"files": len(files), "skills": skills, "descriptions": descs, "claude_md": rules,
              "card": len(card) if card is not None else 0}
    return warnings, problems, counts


def main(argv: list) -> int:
    root = Path(argv[0]).resolve() if argv else Path(__file__).resolve().parents[1]
    warnings, problems, counts = check(root)
    for line in problems + warnings:
        print(line)
    caps = _caps(root)
    print("size caps: " + "; ".join(f"{c.kind} {c.hard}/{c.near}/{c.soft} {c.unit}" for c in caps.CAPS)
          + " (hard/near/soft); " + " ".join(f"{k}={v}" for k, v in counts.items())
          + f" warnings={len(warnings)} problems={len(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
