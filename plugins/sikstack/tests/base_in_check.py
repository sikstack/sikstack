"""The shared constants and helpers of tests/base_in_test.py (`pr base-in`): the PASS/FAIL line, the git and engine
runners on the test's own environment, the scratch release folder (a JSON version file beside a CHANGELOG.md) and its
repo with a local bare origin, the byte readers, the lock files and the guard hook's call."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
FAILS = []
ENV = {}

PLUGIN_JSON = "rel/.claude-plugin/plugin.json"
CHANGELOG = "rel/CHANGELOG.md"
CHANGELOG_TEXT = """# Changelog

The releases, newest first.

## 0.1.0 — 2026-12-01

- First.
- Older bullet.
"""


def check(name, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond else f" -- {detail}"))
    if not cond:
        FAILS.append(name)


def git(cwd, *args, ok=True):
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    if ok and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} in {cwd}: {proc.stderr or proc.stdout}")
    return proc.stdout.strip()


def sik(cwd, *args):
    proc = subprocess.run([sys.executable, str(ENG), *args], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def write(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def read(root, rel):
    return (Path(root) / rel).read_text(encoding="utf-8")


def set_version(root, rel, version):
    data = json.loads(read(root, rel))
    data["version"] = version
    write(root, rel, json.dumps(data, indent=2) + "\n")


def add_entry(root, rel, heading, *bullets):
    """Put a `## <heading>` entry above the changelog's newest one."""
    text = read(root, rel)
    at = text.index("\n## ") + 1
    write(root, rel, text[:at] + f"## {heading}\n\n" + "".join(f"- {b}\n" for b in bullets) + "\n" + text[at:])


def commit(root, msg):
    git(root, "add", "-A")
    git(root, "commit", "-qm", msg)


def headings(root, rel=CHANGELOG):
    return re.findall(r"^## (.+)$", read(root, rel), re.M)


def entry_of(root, heading, rel=CHANGELOG):
    text = read(root, rel)
    start = text.index(f"## {heading}\n")
    nxt = text.find("\n## ", start + 1)
    return text[start:] if nxt < 0 else text[start:nxt + 1]


def version(root, rel=PLUGIN_JSON):
    return json.loads(read(root, rel))["version"]


def make(base: Path, two=False, start="0.1.0"):
    """A product repo `repo` with a sikstack workspace, a recorded PR branch feat/x cut from origin/main, and `other`:
    a second clone that moves main on the shared origin. The release starts at `start`."""
    origin, repo, other = base / "origin.git", base / "repo", base / "other"
    base.mkdir(parents=True, exist_ok=True)
    git(base, "init", "-q", "--bare", "-b", "main", str(origin))
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    write(repo, PLUGIN_JSON, json.dumps({"name": "rel", "version": start, "keywords": ["a"]}, indent=2) + "\n")
    write(repo, CHANGELOG, CHANGELOG_TEXT.replace("## 0.1.0", f"## {start}"))
    write(repo, "rel/notes.txt", "pins\n")
    write(repo, "app.txt", "line1\nline2\nline3\n")
    if two:
        write(repo, "rel2/package.json", json.dumps({"name": "rel2", "version": "1.0.0"}, indent=2) + "\n")
        write(repo, "rel2/CHANGELOG.md", "# Changelog\n\n## 1.0.0 — 2026-11-01\n\n- One.\n")
    commit(repo, "chore: start")
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "-u", "origin", "main")
    rc, out = sik(repo, "init")
    assert rc == 0, out
    rc, out = sik(repo, "phase", "new", "--phase", "P1", "--name", "Base in probe", "--objective", "toy")
    assert rc == 0, out
    rc, out = sik(repo, "pr", "branch", "P1", "--name", "feat/x")
    assert rc == 0, out
    git(base, "clone", "-q", str(origin), str(other))
    return repo, other


def push_base(other, msg):
    commit(other, msg)
    git(other, "push", "-q", "origin", "main")


def clean(repo):
    """True when the tree holds no tracked change and no merge is in progress."""
    gd = Path(git(repo, "rev-parse", "--absolute-git-dir"))
    return git(repo, "status", "--porcelain", "--untracked-files=no") == "" and not (gd / "MERGE_HEAD").exists()


def merged_from_base(repo):
    parents = git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()
    return len(parents) == 3 and parents[2] == git(repo, "rev-parse", "origin/main")


def wbytes(root, rel, data: bytes):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def rbytes(root, rel):
    return (Path(root) / rel).read_bytes()


def tree_bytes(root, rels):
    return {r: rbytes(root, r) for r in rels}


def share(repo, other, msg):
    """Commit the branch's change onto main too (pushed), and bring `other` to it: the merge-base holds it."""
    commit(repo, msg)
    git(repo, "push", "-q", "origin", "HEAD:main")
    git(other, "pull", "-q", "--ff-only", "origin", "main")


def bump_bytes(repo, other, nl: bytes):
    """Both sides at 0.2.0 by byte edits (keeping each file's encoding and line endings), each with its own entry."""
    for side, who in ((repo, b"Branch"), (other, b"Base")):
        wbytes(side, PLUGIN_JSON, rbytes(side, PLUGIN_JSON).replace(b'"0.1.0"', b'"0.2.0"'))
        wbytes(side, CHANGELOG, rbytes(side, CHANGELOG).replace(b"## 0.1.0", b"## 0.2.0" + nl + nl + b"- " + who
                                                                + b" feature." + nl + nl + b"## 0.1.0", 1))
    commit(repo, "feat: branch")
    push_base(other, "feat: base")
    git(repo, "fetch", "-q", "origin")


def lockfile(v):
    return json.dumps({"name": "web", "version": v, "lockfileVersion": 3, "requires": True,
                       "packages": {"": {"name": "web", "version": v}}}, indent=2) + "\n"


def lockfile_dep(v):
    """A lock file whose dependency `foo` sits at 1.1.0: its `"version": "1.1.0",` line is byte-equal to the package's
    own `packages[""]` line once the package is at 1.1.0."""
    return json.dumps({"name": "web", "version": v, "lockfileVersion": 3, "requires": True,
                       "packages": {"": {"name": "web", "version": v, "dependencies": {"foo": "^1.1.0"}},
                                    "node_modules/foo": {"version": "1.1.0",
                                                         "resolved": "https://registry.example/foo-1.1.0.tgz"}}},
                      indent=2) + "\n"


def guard(repo, cmd):
    """The guard hook's decision on one Bash command run in `repo`: "deny" or "allow"."""
    hook = {"session_id": "t", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd},
            "cwd": str(repo)}
    proc = subprocess.run([sys.executable, str(PLUGIN / "hooks" / "guard.py")], input=json.dumps(hook),
                          capture_output=True, text=True, env=ENV, cwd=str(repo))
    return "deny" if '"deny"' in proc.stdout else "allow"


def merges_clean(repo, ours, theirs):
    return subprocess.run(["git", "merge-tree", "--write-tree", ours, theirs], cwd=str(repo), capture_output=True,
                          text=True, env=ENV).returncode == 0
