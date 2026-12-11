#!/usr/bin/env python3
"""The shipped text budget: a byte cap per shipped text file and per skill and agent description.

    python3 tests/text_budget.py [PLUGIN_DIR]            check (exit 1 naming each file, its size and its cap)
    python3 tests/text_budget.py [PLUGIN_DIR] --write    reset every cap to today's size, rounded up (the ratchet)

Shipped text is every UTF-8 file under skills/, agents/*.md and contract.md (the set `sikstack-adapter usage`
counts). A description is the frontmatter `description:` value of a skill's SKILL.md or an agent file, unquoted.
The budget is tests/text_budget.json: {"round": {"files": R, "descriptions": r}, "files": {path: cap},
"descriptions": {path: cap}}. A cap is the size plus a slack, rounded up to the next multiple of its round, so a
one-word fix always fits and real growth does not: files get 64 B and round to 256 B (a cap is 64 to 319 B over its
file), descriptions 16 B and 64 B (16 to 79 B over; a 200 B description growth must trip it).
The check fails when a file or description passes its cap, when a shipped file or description has no cap, and when
a cap names one that no longer exists. Lower a cap whenever the text shrinks; raise one only on purpose.

The file cap: every file of the plugin holds at most 40,960 B and 1,000 lines, so an agent reads any file whole.
The files are `git ls-files --cached --others --exclude-standard` in the plugin folder (tracked plus new, unignored);
outside git (a copied or installed plugin), or when git lists none there, a walk that skips what the repo's
.gitignore and git skip (.git, __pycache__, *.pyc, .DS_Store, .venv, .env, keys). Symlinks are skipped. No binary is
skipped: a file holding a NUL byte is held to the byte cap only (its lines mean nothing); the plugin ships none today.
A file over the cap is red unless the budget's "oversized" map lists it as {path: [bytes, lines]}, today's ceiling.
The map only shrinks: a listed file past its row is red, a listed file now under the cap is red until its row is
deleted (each split deletes its rows), and a row naming no file is red. --write keeps the map as it is.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

BUDGET = Path(__file__).resolve().parent / "text_budget.json"
ROUND = {"files": 256, "descriptions": 64}
SLACK = {"files": 64, "descriptions": 16}
CAP_BYTES, CAP_LINES = 40960, 1000
WALK_SKIP_NAMES = {".git", ".DS_Store", ".cache", ".assets", ".venv", ".env", "__pycache__", "site"}
WALK_SKIP_SUFFIXES = (".pyc", ".pyo", ".pem", ".key")
# The changelog's roll rule (its preamble), added to CHANGELOG.md's over-the-cap problem.
ROLL = "; move its oldest releases, whole and in order, to the next changelog/NN.md"


def shipped(root: Path) -> dict:
    out = {}
    cands = [p for p in sorted((root / "skills").rglob("*")) if p.is_file()] if (root / "skills").is_dir() else []
    cands += sorted((root / "agents").glob("*.md")) if (root / "agents").is_dir() else []
    cands += [root / "contract.md"] if (root / "contract.md").is_file() else []
    for p in cands:
        rel = p.relative_to(root).as_posix()
        if any(part.startswith(".") or part == "__pycache__" for part in rel.split("/")):
            continue
        data = p.read_bytes()
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if b"\0" not in data:
            out[rel] = len(data)
    return out


def description(path: Path) -> "str | None":
    """The frontmatter description, unquoted; a folded or literal block's lines joined by one space."""
    lines = path.read_text(encoding="utf-8").split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    for i, ln in enumerate(lines[1:], 1):
        if ln.strip() == "---":
            return None
        if ln.startswith("description:"):
            val = ln[len("description:"):].strip()
            if val in (">", "|", ">-", "|-", ""):
                block = []
                for nxt in lines[i + 1:]:
                    if nxt.startswith((" ", "\t")) and nxt.strip():
                        block.append(nxt.strip())
                    else:
                        break
                return " ".join(block)
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
            return val
    return None


def measure(root: Path) -> tuple:
    files = shipped(root)
    descs = {}
    for rel in files:
        parts = rel.split("/")
        if (parts[0] == "skills" and len(parts) == 3 and parts[2] == "SKILL.md") or (parts[0] == "agents" and len(parts) == 2):
            d = description(root / rel)
            if d is not None:
                descs[rel] = len(d.encode("utf-8"))
    return files, descs


def cap(size: int, r: int, slack: int) -> int:
    return -(-(size + slack) // r) * r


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
    """{path: (bytes, lines)}; a binary (a NUL byte) counts 0 lines."""
    out = {}
    for rel in plugin_files(root):
        data = (root / rel).read_bytes()
        lines = 0 if b"\0" in data else data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)
        out[rel] = (len(data), lines)
    return out


def check_cap(root: Path, budget: dict) -> list:
    sizes, rows, problems = file_sizes(root), budget.get("oversized", {}), []
    cap = f"{CAP_BYTES} B and {CAP_LINES} lines"
    for rel, (n, lines) in sorted(sizes.items()):
        over = n > CAP_BYTES or lines > CAP_LINES
        row = rows.get(rel)
        if row is None:
            if over:
                problems.append(f"over the file cap: {rel} is {n} B and {lines} lines, the cap is {cap}"
                                + (ROLL if rel == "CHANGELOG.md" else ""))
        elif not over:
            problems.append(f"oversized row to delete: {rel} is {n} B and {lines} lines, under the cap of {cap}; "
                            f"delete its row in tests/text_budget.json (oversized)")
        elif n > row[0] or lines > row[1]:
            problems.append(f"oversized file grew: {rel} is {n} B and {lines} lines, its row is {row[0]} B and {row[1]} lines")
    for rel in sorted(set(rows) - set(sizes)):
        problems.append(f"stale oversized row: {rel} ({rows[rel][0]} B, {rows[rel][1]} lines) names no file")
    return problems


def check(root: Path, budget: dict) -> list:
    sizes = dict(zip(("files", "descriptions"), measure(root)))
    problems = []
    for group, label in (("files", "file"), ("descriptions", "description of")):
        caps = budget.get(group, {})
        for rel, n in sorted(sizes[group].items()):
            if rel not in caps:
                problems.append(f"uncapped {label} {rel}: {n} B, no cap in tests/text_budget.json ({group})")
            elif n > caps[rel]:
                problems.append(f"over budget: {label} {rel} is {n} B, its cap is {caps[rel]} B")
        for rel in sorted(set(caps) - set(sizes[group])):
            problems.append(f"stale cap: {group} {rel} (cap {caps[rel]} B) names no shipped {label.split()[0]}")
    return problems


def main(argv: list) -> int:
    write = "--write" in argv
    args = [a for a in argv if a != "--write"]
    root = Path(args[0]).resolve() if args else Path(__file__).resolve().parents[1]
    budget_path = root / "tests" / "text_budget.json" if args else BUDGET
    if write:
        files, descs = measure(root)
        try:
            oversized = json.loads(budget_path.read_text(encoding="utf-8")).get("oversized", {})
        except (OSError, ValueError):
            oversized = {}
        budget = {"round": ROUND,
                  "files": {k: cap(v, ROUND["files"], SLACK["files"]) for k, v in sorted(files.items())},
                  "descriptions": {k: cap(v, ROUND["descriptions"], SLACK["descriptions"]) for k, v in sorted(descs.items())},
                  "oversized": oversized}
        budget_path.write_text(json.dumps(budget, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {budget_path}: {len(files)} files, {len(descs)} descriptions")
        return 0
    try:
        budget = json.loads(budget_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"text budget: cannot read {budget_path}: {e}")
        return 1
    problems = check(root, budget)
    cap_problems = check_cap(root, budget)
    for p in problems + cap_problems:
        print(p)
    sizes = file_sizes(root)
    print(f"file cap: {CAP_BYTES} B and {CAP_LINES} lines; files={len(sizes)} "
          f"oversized={len(budget.get('oversized', {}))} problems={len(cap_problems)}")
    problems += cap_problems
    files, descs = measure(root)
    print(f"text budget: files={len(files)} bytes={sum(files.values())} descriptions={len(descs)} "
          f"description_bytes={sum(descs.values())} problems={len(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
