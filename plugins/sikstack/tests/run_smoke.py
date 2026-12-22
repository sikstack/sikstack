#!/usr/bin/env python3
"""Run the sikstack smoke suite as independent units in parallel processes, once per tree.

A unit is a test with every test it needs (smoke.sh --list): the tests joined by a need run in one process, in suite
order, and never split. Each unit runs as `bash smoke.sh <ids...>` with its own TMPDIR and log, as many at once as
there are CPUs (longest first). One line per unit as it ends (its ids, seconds, PASS and FAIL counts), then the wall
clock; on a failure, the failing units' FAIL lines, log paths and the logs' last lines, exit 1; else ALL SIKSTACK SMOKE
TESTS PASSED (a selection: SELECTED SIKSTACK SMOKE TESTS PASSED), exit 0.

The store: one JSON file, `<git common dir>/sikstack-smoke/results.json`, shared by every worktree of the clone and
written nowhere else. Its key hashes the working tree of KEY_PATHS (index, unstaged edits and untracked files, through a
temporary index), the units' python3, git, bash and node (their path and version), the path of every other tool a
unit branches on (TOOL_USE: a skip that prints ok passed without it), the layout check's WebKit driver (installed or
not), the runner's Python, the OS, and the KEY_ENV variables. A unit that ends with exit 0, no FAIL line and the
suite's last line is stored as passed under the key, with its seconds, unless the key moved during the run (re-read
after each unit). A run skips the units already
passed under its key: a repeat on an unchanged tree runs nothing. An unreadable store reads as empty; --no-cache runs
every unit (and still stores). The units run without the session's CLAUDE*/ANTHROPIC_* variables and SIKSTACK_ROOT,
from a folder of their own with no workspace above it (smoke.sh moves there), as in CI.

Bytecode: a run with units to run refuses to start (exit 2, nothing run or stored, nothing deleted) while the plugin
folder holds bytecode, which a fresh checkout as CI's has none of and which would hide a unit's leak: it names each
path and prints the one command that removes them. It fails when bytecode appears there while it runs (a `python3 -I`
child ignores PYTHONPYCACHEPREFIX and PYTHONDONTWRITEBYTECODE, so without -B it writes beside the sources, which CI's
tree checks then read): it names each path, removes it, and stores no pass from the moment it is seen, so a rerun runs
the unit that wrote it.

Selection, --since <ref>: the paths changed between the merge base of <ref> and HEAD and the working tree (untracked
files too), each in one class: engine code, hooks, adapters, bin/, templates, the release files, the runner, smoke.sh,
a smoke lib or a test helper more than one area file uses -> every unit; an area file or a test file only one area file
uses -> its units; prose (skills/, agents/, contract.md) -> the readers of prose, found each run by scanning the units'
blocks and the files they use; a key path outside the plugin -> the units that name it; any plugin path in no class ->
every unit. Any change under the key paths adds the text units (TEXT_UNITS), and any plugin change the units that
copy or read the whole plugin (WHOLE_READ). Paths outside KEY_PATHS select nothing.

  python3 plugins/sikstack/tests/run_smoke.py                  (alone in its shell call, like smoke.sh)
  python3 plugins/sikstack/tests/run_smoke.py --since origin/main   (only the units that diff can affect)
  python3 plugins/sikstack/tests/run_smoke.py --shard 2/4      (the 2nd of 4 weight-balanced shards: CI's jobs)
  python3 plugins/sikstack/tests/run_smoke.py --list-units [--since <ref>] [--shard i/N]   (the plan, nothing run)
  options: -j N (units at once; default: the CPU count), --keep (keep the logs on success), --no-cache, --smoke <smoke.sh>

Python 3.8 standard library only.
"""
import argparse
import ast
import fcntl
import fnmatch
import glob
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
# The repo paths the suite's result depends on, from the repo's top (a missing one is skipped): the store's key hashes
# their working tree, and CI compares them between a merge and its PR head. README.md: Test 42 greps it; .gitignore:
# Test 0b's file list (tests/text_budget.py) is git's, which reads it. scripts/build_antigravity_plugin.py: Test 110
# builds the Antigravity bundle with it.
KEY_PATHS = ("plugins/sikstack", ".github/workflows/sikstack-ci.yml", ".github/workflows/publish-plugin.yml",
             "scripts/plugin_version_check.py", "scripts/ci_plan.py", "scripts/build_antigravity_plugin.py", "README.md",
             ".gitignore")
PLUGIN_REL = "plugins/sikstack"
# The variables the units read whose value changes what they check (SMOKE_PLUGIN_DIR aside: it must name this plugin).
KEY_ENV = re.compile(r"(SIKSTACK_|SMOKE_|XDG_|PYTHON|GIT_(?!(EDITOR|PAGER|SEQUENCE_EDITOR|TERMINAL_PROMPT|ASKPASS)$)"
                     r"|LC_(ALL|CTYPE|COLLATE|MESSAGES|NUMERIC|TIME)$|LANG$|TZ$)")
DROP_ENV = re.compile(r"(CLAUDE|ANTHROPIC_|SIKSTACK_ROOT$)")
TEXT_UNITS = ("0", "0b", "0u")
EVERY = ("scripts/", "hooks/", "adapters/", "bin/", "templates/", ".claude-plugin/", "changelog/", "CHANGELOG.md",
         "tests/run_smoke.py", "tests/smoke.sh", "tests/smoke/lib")
PROSE = ("skills/", "agents/", "contract.md")
# A test source reads prose when it names a prose path or a skill's or agent's folder; it reads the whole plugin when
# it copies it (cp -R "$PLUGIN", a copytree of it) or reads it whole (grep -r, find, tar, rsync, `claude plugin
# validate` or a *_scan of the bare "$PLUGIN"): such a unit runs for any plugin change. A hook, adapter or bin file
# reads prose when its code holds a prose name as a string ("contract.md", "skills", "agents/x").
PROSE_READ = re.compile(r'\b(?:skills|agents)/|/(?:skills|agents)\b|"(?:skills|agents)"|contract\.md|SKILL\.md')
WHOLE_READ = re.compile(r'(?:\bcp|\bgrep|\bfind|\btar|\brsync|\bvalidate|_scan)\b[^\n|;&]*"\$PLUGIN/?\.?"(?!/)'
                        r'|copytree\(.*plugin', re.I)
ENGINE_PROSE = re.compile(r'^"(?:contract\.md|skills|agents)(?:/[^"\n]*)?"$', re.M)
END_LINE = "ALL SIKSTACK SMOKE TESTS PASSED"
STORE_KEYS = 100
# Seconds per test as CI's smoke jobs measure them (ubuntu-latest, 2 units at once per job): the mean of each unit's
# time in the sikstack runs 49443677624 and 49444633652 (2026-12-15), a unit of several tests split by their earlier
# local proportions, Test 66's old block by its four files' times alone (now 66, 66b, 66c, 66d). They deal the shards
# (CI starts with an empty store, so its 4 jobs must agree on the deal from the tree alone): a test not named here
# weighs DEFAULT_WEIGHT and still runs. A local run orders its units by the store's seconds where it has them.
# 66, 66b, 66c, 55, 62 and 47 (rebuilt since) and 66e/66f (split from 66): each is the CI time of the base e6f2f7d0
# (the mean of runs 49494540243 and 49493823147) times the unit's Mac after/before ratio, timed back to back at
# one load (66 0.293, 66b 0.116, 66c 0.083, 55 0.169, 62 0.202, 47 0.546): its Mac after-time times the base's CI/Mac
# ratio. 66's 61.2 s goes to 66, 66e and 66f by their files' Mac times alone (17, 17, 28 s).
# The tests from 62b on in the last two rows (main's 91, 95, 96, 99-101 among them), never timed in CI: each one's Mac
# time in one full --no-cache run (2026-12-15, 97 units, 12 at once) times that run's CI/Mac ratio over the units
# weighed above (1045.1 / 1929.9 = 0.542); a unit of two tests split evenly.
WEIGHTS = {
    "0": 1.6, "0b": 3.3, "0u": 1.0, "5": 12.0, "5b": 12.1, "9": 1.2, "10": 1.3, "10b": 11.8, "10d": 6.3, "10e": 4.0,
    "10f": 2.6, "10i": 12.7, "10j": 23.2, "74": 2.6, "75": 3.3, "10k": 9.6, "10h": 3.3, "11": 1.4, "62": 23.0,
    "13": 2.7, "14": 9.8, "17": 9.0, "19": 17.4, "20": 37.0, "21": 5.8, "22": 14.1, "22b": 35.8, "23": 14.1, "34": 8.1,
    "35": 18.1, "24": 9.7, "25": 11.8, "26": 7.2, "27": 9.2, "27b": 0.1, "27c": 0.1, "27d": 0.1, "27e": 0.1, "28": 36.9,
    "29": 39.2, "29b": 30.1, "30": 4.2, "31": 6.6, "32": 10.8, "33": 6.7, "33c": 13.5, "33b": 5.3, "39": 4.0, "36": 3.5,
    "37": 4.2, "38": 11.3, "40": 16.3, "41": 4.1, "42": 14.9, "43": 21.9, "44": 8.1, "45": 32.2, "46": 9.6, "47": 33.2,
    "48": 4.7, "49": 15.1, "50": 10.6, "51": 0.8, "52": 16.7, "53": 25.5, "54": 27.1, "55": 15.4, "56": 34.5,
    "66": 16.8, "66e": 16.8, "66f": 27.6, "66b": 26.4, "66c": 4.7, "66d": 4.9, "71": 1.2, "57": 8.6, "61": 31.9,
    "58": 9.6, "59": 11.4, "60": 8.2, "63": 9.2, "69": 14.6, "72": 3.2, "77": 8.1, "78": 14.2, "76": 11.8,
    "62b": 8.7, "78b": 15.9, "79": 7.1, "80": 7.1, "81": 3.4, "82": 6.5, "83": 8.3, "84": 6.4, "85": 5.1, "86": 6.9,
    "87": 6.2, "88": 28.8, "89": 50.0, "90": 7.0, "22c": 3.3, "29c": 1.3, "93": 19.5, "94": 0.8, "91": 22.5, "95": 5.6,
    "96": 6.3, "99": 11.0, "100": 11.6, "101": 0.6,
}
DEFAULT_WEIGHT = 10.0


def read(path):
    """A file's text (undecodable bytes replaced), its handle closed."""
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def refuse(msg):
    print(f"run_smoke: {msg}")
    sys.exit(2)


def read_list(smoke):
    """smoke.sh --list: [(id, [needs...])] in suite order."""
    p = subprocess.run(["bash", smoke, "--list"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if p.returncode != 0:
        refuse(f"smoke.sh --list failed (rc {p.returncode}): {p.stdout.strip()[:200]}")
    tests = []
    for line in p.stdout.splitlines():
        t, _, rest = line.partition(":")
        tests.append((t.strip(), rest.split()))
    return tests


def make_units(tests):
    """The tests joined by a need, each group one unit, in suite order."""
    order = [t for t, _ in tests]
    parent = {t: t for t in order}

    def find(t):
        while parent[t] != t:
            parent[t] = parent[parent[t]]
            t = parent[t]
        return t

    for t, needs in tests:
        for n in needs:
            if n not in parent:
                refuse(f"test {t} needs {n}, which smoke.sh --list does not name")
            parent[find(n)] = find(t)
    groups = {}
    for t in order:
        groups.setdefault(find(t), []).append(t)
    units = sorted(groups.values(), key=lambda u: order.index(u[0]))
    flat = [t for u in units for t in u]
    if sorted(flat) != sorted(order) or len(flat) != len(set(flat)):
        refuse("the units are not exactly smoke.sh's list")
    return units


def uname(unit):
    return "-".join(unit)


def weight(unit, times=None):
    t = (times or {}).get(uname(unit))
    return t if isinstance(t, (int, float)) else sum(WEIGHTS.get(t, DEFAULT_WEIGHT) for t in unit)


def shards(units, n):
    """n weight-balanced partitions on the seed weights: heaviest unit first onto the lightest shard (ties: the lower
    index)."""
    parts = [[] for _ in range(n)]
    loads = [0.0] * n
    for u in sorted(units, key=lambda u: (-weight(u), u[0])):
        k = min(range(n), key=lambda i: (loads[i], i))
        parts[k].append(u)
        loads[k] += weight(u)
    return parts


# ---- the key and the store -------------------------------------------------------------------------------------

def git_env():
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def git(top, *args, env=None, check=True):
    p = subprocess.run(["git", "-C", top, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                       env=env or git_env())
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])}: {p.stderr.strip()[:200]}")
    return p.stdout


def repo_top(plugin):
    p = subprocess.run(["git", "-C", plugin, "rev-parse", "--show-toplevel"], stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL, text=True, env=git_env())
    return p.stdout.strip() if p.returncode == 0 else None


def tree_entries(top):
    """The working tree of KEY_PATHS as `git ls-tree` lines: the index copied to a temporary one, every change under
    the key paths (edits, deletions, untracked files; .gitignore'd files aside) added to it, written as a tree."""
    listed = git(top, "ls-files", "--cached", "-z", "--", *KEY_PATHS).split("\0")
    paths = [p for p in KEY_PATHS if os.path.lexists(os.path.join(top, p))
             or any(f == p or f.startswith(p + "/") for f in listed)]
    if not paths:
        return []
    src = git(top, "rev-parse", "--git-path", "index").strip()
    src = src if os.path.isabs(src) else os.path.join(top, src)
    with tempfile.TemporaryDirectory(prefix="sks-key-") as d:
        env = dict(git_env(), GIT_INDEX_FILE=os.path.join(d, "index"))
        if os.path.exists(src):
            shutil.copyfile(src, env["GIT_INDEX_FILE"])
        git(top, "add", "-A", "--", *paths, env=env)
        tree = git(top, "write-tree", env=env).strip()
    return git(top, "ls-tree", tree, "--", *KEY_PATHS).splitlines()


def tools(env, plugin):
    """The units' python3, git, bash and node: each one's path on the units' PATH and its version; and the layout
    check's WebKit driver (Test 27d runs only when it is installed), as the check's own webkitHome() and
    webkitReady() report it."""
    script = ('for c in python3 git bash node; do printf "%s=%s\\n" "$c" "$(command -v $c)"; done; '
              'python3 -c "import platform, sys; print(sys.version); print(sys.executable); print(platform.platform())"; '
              'git --version; bash -c \'echo "bash $BASH_VERSION"\'; node --version 2>/dev/null; '
              '[ -f "$RS_CHECK_MJS" ] && node --input-type=module -e "$RS_WEBKIT" 2>/dev/null; true')
    webkit = ('import { pathToFileURL } from "node:url"; const m = await import(pathToFileURL(process.env.RS_CHECK_MJS).href); '
              'console.log(`webkit=${m.webkitHome()} ready=${m.webkitReady()}`);')
    p = subprocess.run(["bash", "-c", script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                       env=dict(env, RS_CHECK_MJS=os.path.join(plugin, "templates", "design", "check.mjs"), RS_WEBKIT=webkit))
    return p.stdout.splitlines()


# A tool a unit branches on: a `command -v` or `shutil.which(...)` of a literal name anywhere in the plugin's code and
# tests (an f-string field in the name, python3.{v}, is a glob over PATH). A unit that skips with `ok` when such a
# tool is missing passed without it, so the key holds each one's path on the units' PATH (empty: absent): installing
# or moving one runs the suite again. Their versions are not keyed (an auto-updating CLI would empty the store each
# update); python3, git, bash and node's are (tools()).
TOOL_USE = re.compile(r"""\bcommand -v ([A-Za-z0-9_.+-]+)|\bshutil\.which\(\s*f?["']([A-Za-z0-9_.+{}-]+)["']""")
TOOL_DIRS = ("tests", "scripts", "hooks", "adapters", "bin", "templates")


def branch_tools(plugin):
    """The names TOOL_USE finds in the plugin's TOOL_DIRS, sorted."""
    names = set()
    for sub in TOOL_DIRS:
        for d, dirs, files in os.walk(os.path.join(plugin, sub)):
            dirs[:] = [x for x in dirs if x not in ("node_modules", "__pycache__")]
            for n in files:
                if sub == "bin" or n.endswith((".sh", ".py", ".mjs", ".js")):
                    try:
                        text = read(os.path.join(d, n))
                    except OSError:
                        continue
                    names.update(m.group(1) or re.sub(r"\{[^}]*\}", "*", m.group(2)) for m in TOOL_USE.finditer(text))
    return sorted(names)


def tool_paths(names, env):
    """`name=<its path on env's PATH>` per name (empty when absent); a glob name lists each match by its first path."""
    dirs = [d for d in env.get("PATH", "").split(os.pathsep) if d]
    out = []
    for name in names:
        if "*" not in name:
            out.append(f"{name}={(shutil.which(name, path=os.pathsep.join(dirs)) if dirs else None) or ''}")
            continue
        found = {}
        for d in dirs:
            for p in sorted(glob.glob(os.path.join(glob.escape(d), name))):
                if os.path.basename(p) not in found and os.path.isfile(p) and os.access(p, os.X_OK):
                    found[os.path.basename(p)] = p
        out += [f"{b}={p}" for b, p in sorted(found.items())] or [f"{name}="]
    return out


def machine(env):
    """What the key holds beside the tree: the units' tools (those every unit runs, with their versions, the WebKit
    driver, and each tool a unit branches on), the runner's Python, the OS, the KEY_ENV variables."""
    u = platform.uname()
    plugin = env.get("SMOKE_PLUGIN_DIR") or os.path.dirname(HERE)
    return {"tools": tools(env, plugin), "branch_tools": tool_paths(branch_tools(plugin), env),
            "runner": [sys.version, sys.executable], "os": [u.system, u.release, u.version, u.machine],
            "env": sorted((k, v) for k, v in env.items() if KEY_ENV.match(k) and k != "SMOKE_PLUGIN_DIR")}


def tree_key(top, fixed):
    """The store's key: sha256 over the key paths' working tree and machine()'s parts."""
    return hashlib.sha256(json.dumps(dict(fixed, tree=tree_entries(top)), sort_keys=True).encode()).hexdigest()


class Store:
    """{"v": 1, "keys": {key: {"at": epoch, "units": {unit: seconds}}}, "times": {unit: seconds}}, read and replaced
    whole under an exclusive lock (flock) and written by an atomic rename, so two runs at once keep both's passes."""

    def __init__(self, path):
        self.path, self.note = path, None

    @staticmethod
    def _valid(d):
        return (isinstance(d, dict) and d.get("v") == 1 and isinstance(d.get("keys"), dict)
                and isinstance(d.get("times"), dict)
                and all(isinstance(r, dict) and isinstance(r.get("units"), dict)
                        and all(isinstance(s, (int, float)) for s in r["units"].values()) for r in d["keys"].values()))

    def _read(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except FileNotFoundError:
            return {"v": 1, "keys": {}, "times": {}}
        except (OSError, ValueError) as e:
            d = e
        if not self._valid(d):
            self.note = f"the store {self.path} is unreadable; read as empty"
            return {"v": 1, "keys": {}, "times": {}}
        return d

    def _locked(self, mode):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        f = open(self.path + ".lock", "a")
        fcntl.flock(f, mode)
        return f

    def load(self):
        try:
            with self._locked(fcntl.LOCK_SH):
                return self._read()
        except OSError as e:
            self.note = f"the store {self.path} is unreadable ({e}); read as empty"
            return {"v": 1, "keys": {}, "times": {}}

    def add(self, key, unit, secs):
        with self._locked(fcntl.LOCK_EX):
            d = self._read()
            rec = d["keys"].setdefault(key, {"units": {}})
            rec["at"] = time.time()
            rec["units"][unit] = round(secs, 1)
            d["times"][unit] = round(secs, 1)
            for k in sorted(d["keys"], key=lambda k: d["keys"][k].get("at") or 0)[:-STORE_KEYS]:
                del d["keys"][k]
            fd, tmp = tempfile.mkstemp(prefix=".results-", dir=os.path.dirname(self.path))
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(d, f, sort_keys=True)
            os.replace(tmp, self.path)


# ---- selection -----------------------------------------------------------------------------------------------------

def areas(plugin):
    """{test id: (area file, its block's text)}, split the way smoke.sh splits them."""
    out = {}
    folder = os.path.join(plugin, "tests", "smoke")
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not re.fullmatch(r"[0-9][0-9]-.*\.sh", name):
            continue
        lines = read(os.path.join(folder, name)).split("\n")
        starts = [(i, m.group(1)) for i, ln in enumerate(lines) if (m := re.match(r'echo "== Test ([0-9A-Za-z]+):', ln))]
        for k, (i, t) in enumerate(starts):
            end = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
            out[t] = (f"tests/smoke/{name}", "\n".join(lines[i:end]))
    return out


def stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def words(text):
    return set(re.findall(r"[\w-]+", text))


def py_code(text):
    """A Python file's code as lines: its imports, its calls (the callee and first argument, as their source with its
    whitespace collapsed) and its strings as JSON (docstrings aside); no comments. Not Python: the text."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return text
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body
            and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    # ast.get_source_segment's slice, with the file's lines split once (it splits them on every call, char by char on
    # 3.8): ast's line breaks, columns in UTF-8 bytes.
    lines = [ln.encode() for ln in re.findall(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$", text)]

    def src(n):
        try:
            a, b = n.lineno - 1, n.end_lineno - 1
            part = [lines[a][n.col_offset:n.end_col_offset]] if a == b else \
                [lines[a][n.col_offset:], *lines[a + 1:b], lines[b][:n.end_col_offset]]
        except (IndexError, TypeError):  # a position past the text (an f-string's inner node on an old Python)
            return ""
        return " ".join(b"".join(part).decode("utf-8", "replace").split())

    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            out.append(json.dumps(n.value))
        elif isinstance(n, ast.Import):
            out += [f"import {x.name}" for x in n.names]
        elif isinstance(n, ast.ImportFrom) and n.module:
            out.append(f"from {n.module} import")
        elif isinstance(n, ast.Call):
            out.append(src(n.func) + "(" + (src(n.args[0]) if n.args else "") + ")")
    return "\n".join(out)


class Sources:
    """What each unit runs and reads, from a scan of the test sources: its blocks and, closed over the files they
    name, the plugin's test files (named by their name less its extension, as a word, or by a glob), hooks and adapters (by path,
    hooks/<name> or claude_code/<name>, or $ADP) and bin entries. A Python file names files by its code only (no
    comments or docstrings), a hook or adapter only by import or path, and data files name none. lib.sh's names are no
    unit's own: a change to one runs every unit. The engine's scripts/ are never scanned: every unit runs them."""

    def __init__(self, plugin, units):
        self.units, self.area = units, areas(plugin)
        listed = {t for u in units for t in u}
        if set(self.area) != listed:
            refuse(f"the area files' blocks ({len(self.area)}) are not smoke.sh's list ({len(listed)})")
        self.code = {}
        for sub in ("tests", "hooks", "adapters", "bin"):
            for d, dirs, names in os.walk(os.path.join(plugin, sub)):
                dirs[:] = [x for x in dirs if x != "__pycache__"]
                for n in names:
                    rel = os.path.relpath(os.path.join(d, n), plugin)
                    skip = rel in ("tests/run_smoke.py", "tests/smoke.sh", "tests/smoke/lib.sh")
                    if not (skip or n.endswith((".pyc", ".pyo")) or re.fullmatch(r"tests/smoke/[0-9][0-9]-.*", rel)):
                        text = read(os.path.join(d, n))
                        self.code[rel] = py_code(text) if n.endswith(".py") else text
        self.engine_side = {f for f in self.code if not f.startswith("tests/")}
        runs = {f for f in self.code if f.endswith((".py", ".sh", ".mjs", ".js")) or f.startswith("bin/")}
        by_stem = {}
        for f in self.code:
            by_stem.setdefault(stem(f), []).append(f)

        def by_path(text):
            out = {g for g in self.engine_side if not g.startswith("bin/")
                   and re.search(r"(?:hooks|claude_code)/" + re.escape(stem(g)) + r"\b", text)}
            return out | ({"adapters/claude_code/adapter.py"} if re.search(r"\$\{?ADP\b", text) else set())

        def named(f, text):
            if f in self.engine_side:
                mods = set(re.findall(r"^(?:from|import) (\w+)", text, re.M))
                return by_path(text) | {g for m in mods for g in by_stem.get(m, ()) if g in self.engine_side}
            globs = {g for pat in re.findall(r"[\w-]{3,}\*[\w.*-]*", text) for g in self.code
                     if g.startswith("tests/") and fnmatch.fnmatch(os.path.basename(g), pat.strip("."))}
            return by_path(text) | globs | {g for w in words(text) for g in by_stem.get(w, ())
                                            if g.startswith(("tests/", "bin/"))}

        self.shared = {g for g in named(None, read(os.path.join(plugin, "tests", "smoke", "lib.sh")))
                       if g.startswith("tests/")}
        self.closure = {}
        for u in units:
            blocks = [self.area[t][1] for t in u]
            seen, todo = set(), [named(None, b) for b in blocks]
            while todo:
                for f in todo.pop() - seen:
                    seen.add(f)
                    if f in runs:
                        todo.append(named(f, self.code[f]))
            self.closure[uname(u)] = (blocks, seen)

    def readers(self, f):
        return [u for u in self.units if f in self.closure[uname(u)][1]]

    def prose_readers(self):
        def reads(f):
            return (ENGINE_PROSE if f in self.engine_side else PROSE_READ).search(self.code[f])
        return [u for u in self.units if any(PROSE_READ.search(x) for x in self.closure[uname(u)][0])
                or any(reads(f) for f in self.closure[uname(u)][1])]

    def whole_readers(self):
        return [u for u in self.units if any(WHOLE_READ.search(x) for x in self.closure[uname(u)][0])
                or any(WHOLE_READ.search(self.code[f]) for f in self.closure[uname(u)][1] if f.startswith("tests/"))]

    def naming(self, path):
        return [u for u in self.units if any(stem(path) in words(x) for x in self.closure[uname(u)][0])
                or any(stem(path) in words(self.code[f]) for f in self.closure[uname(u)][1])]


def changed(top, ref):
    base = git(top, "merge-base", ref, "HEAD", check=False).strip()
    if not base:
        refuse(f"--since {ref}: no merge base with HEAD (fetch it first)")
    paths = git(top, "diff", "--name-only", "--no-renames", "-z", base, "--").split("\0")
    paths += git(top, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    return base, sorted({p for p in paths if p})


def classify(path, src):
    """(why, units) for one changed path relative to the repo top; units None means every unit."""
    rel = path[len(PLUGIN_REL) + 1:] if path.startswith(PLUGIN_REL + "/") else None
    if rel is None:
        if not any(path == k or path.startswith(k + "/") for k in KEY_PATHS):
            return "outside the key paths", []
        found = src.naming(path)
        return ("a key path the units name" if found else "a key path no unit names"), found
    if rel.startswith(EVERY):
        return "engine, release, runner or smoke lib", None
    if rel.startswith(PROSE):
        return "prose", src.prose_readers()
    if re.fullmatch(r"tests/smoke/[0-9][0-9]-[^/]*\.sh", rel):
        own = [u for u in src.units if any(src.area[t][0] == rel for t in u)]
        return ("area file" if own else "area file with no block now"), own
    if rel.startswith("tests/"):
        if rel in src.shared:
            return "a helper lib.sh names", None
        users = src.readers(rel)
        files = {src.area[t][0] for u in users for t in u if not set(u) & set(TEXT_UNITS)}
        if users and len(files) <= 1:
            return f"test file of {files.pop() if files else 'the text units'}", users
        return (f"test helper of {len(files)} area files" if files else "test file no unit names"), None
    return "a plugin path in no class", None


def select(top, plugin, units, ref):
    """The units a diff since ref can affect, printing each path's class; [] when none."""
    base, paths = changed(top, ref)
    src = Sources(plugin, units)
    print(f"smoke: --since {ref} (merge base {base[:12]}): {len(paths)} changed path(s)")
    chosen, every, plugin_touched, touched, outside = set(), False, False, False, 0
    for p in paths:
        why, us = classify(p, src)
        if why == "outside the key paths":
            outside += 1
            continue
        plugin_touched |= p.startswith(PLUGIN_REL + "/")
        touched = True
        if us is None:
            every = True
        else:
            chosen.update(uname(u) for u in us)
        print(f"  {p}: {why} -> {'every unit' if us is None else ' '.join(uname(u) for u in us) or 'none'}")
    if outside:
        print(f"  ({outside} path(s) outside the key paths: no unit reads them)")
    if touched:
        chosen.update(uname(u) for u in units if any(t in TEXT_UNITS for t in u))
    if plugin_touched:
        chosen.update(uname(u) for u in src.whole_readers())
    sel = list(units) if every else [u for u in units if uname(u) in chosen]
    print(f"smoke: selected {len(sel)} of {len(units)} units" + (": nothing to run" if not sel else ""))
    return sel


# ---- running -------------------------------------------------------------------------------------------------------

RUNNING, STOPPING = {}, []


def bytecode(plugin):
    """Every __pycache__ folder and .pyc/.pyo file inside the plugin folder."""
    found = set()
    for d, dirs, files in os.walk(plugin):
        found.update(os.path.join(d, x) for x in dirs if x == "__pycache__")
        found.update(os.path.join(d, x) for x in files if x.endswith((".pyc", ".pyo")))
    return found


def new_bytecode(plugin):
    """The bytecode paths (once the run starts, all the run's: it refuses to start while any is there), less those
    inside a folder of them."""
    found = bytecode(plugin)
    return sorted(p for p in found if os.path.dirname(p) not in found)


def remove(path):
    try:
        shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
    except OSError:
        pass


def run_unit(smoke, unit, root, env):
    name = uname(unit)
    tmp = os.path.join(root, unit[0])
    os.makedirs(tmp)
    log = os.path.join(root, f"{name}.log")
    t0 = time.monotonic()
    with open(log, "w") as f:
        p = subprocess.Popen(["bash", smoke, *unit], stdout=f, stderr=subprocess.STDOUT, env=dict(env, TMPDIR=tmp),
                             start_new_session=True)
        RUNNING[name] = p
        if STOPPING:
            os.killpg(p.pid, signal.SIGTERM)
        rc = p.wait()
        RUNNING.pop(name, None)
    secs = time.monotonic() - t0
    shutil.rmtree(tmp, ignore_errors=True)
    text = read(log)
    passes = len(re.findall(r"^PASS: ", text, re.M))
    fails = re.findall(r"^FAIL: .*$", text, re.M)
    last = [ln for ln in text.splitlines() if ln.strip()][-1:]
    return unit, rc, secs, passes, fails, log, rc == 0 and not fails and last == [END_LINE]


def stop_running(*_):
    STOPPING.append(1)
    for p in list(RUNNING.values()):
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except OSError:
            pass
    raise KeyboardInterrupt


def main():
    ap = argparse.ArgumentParser(description="Run the sikstack smoke suite as parallel units, once per tree.")
    ap.add_argument("--shard", help="i/N: run only the i-th of N weight-balanced shards")
    ap.add_argument("--since", metavar="REF", help="run only the units the diff since REF's merge base can affect")
    ap.add_argument("--list-units", action="store_true", help="print the units (and shards) without running them")
    ap.add_argument("-j", type=int, default=os.cpu_count() or 4, help="units at once (default: the CPU count)")
    ap.add_argument("--keep", action="store_true", help="keep the logs folder on success")
    ap.add_argument("--no-cache", action="store_true", help="run every unit even if it passed on this tree")
    ap.add_argument("--smoke", default=os.path.join(HERE, "smoke.sh"), help=argparse.SUPPRESS)
    a = ap.parse_args()
    smoke = os.path.abspath(a.smoke)
    plugin = os.path.dirname(os.path.dirname(smoke))
    top = repo_top(plugin)

    units = make_units(read_list(smoke))
    every = units
    if a.since:
        if not top:
            refuse("--since needs the plugin in a git repo")
        units = select(top, plugin, units, a.since)
    n, i = 1, 1
    if a.shard:
        m = re.fullmatch(r"(\d+)/(\d+)", a.shard)
        if not m or not 1 <= int(m.group(1)) <= int(m.group(2)):
            refuse(f"--shard wants i/N with 1 <= i <= N, not {a.shard}")
        i, n = int(m.group(1)), int(m.group(2))
    parts = shards(units, n)
    union = sorted(t for p in parts for u in p for t in u)
    if union != sorted(t for u in units for t in u):
        refuse(f"the {n} shards' union is not smoke.sh's list")
    mine = parts[i - 1]
    if not mine and not a.since:
        refuse(f"shard {i}/{n} has no units (smoke.sh has {len(units)}): use N <= {len(units)}")

    if a.list_units:
        for k, p in enumerate(parts, 1):
            if a.shard and k != i:
                continue
            print(f"shard {k}/{n}: {len(p)} units, weight {sum(weight(u) for u in p):.0f}s")
            for u in p:
                print(f"  {' '.join(u)}  ({weight(u):.0f}s)")
        return 0
    label = f" (shard {i}/{n})" if a.shard else ""
    whole = len(units) == len(every)
    done_line = END_LINE if whole else f"SELECTED SIKSTACK SMOKE TESTS PASSED ({len(units)} of {len(every)} units)"
    if not mine:
        print(f"smoke: nothing to run{label}")
        return 0

    env = {k: v for k, v in os.environ.items() if not DROP_ENV.match(k)}
    env.setdefault("SMOKE_PLUGIN_DIR", plugin)
    store, key, passed, times = None, None, {}, {}
    if not top or os.path.relpath(os.path.realpath(plugin), os.path.realpath(top)) != PLUGIN_REL:
        print(f"smoke: no store (the plugin is not {PLUGIN_REL} of a git repo)")
    elif os.path.realpath(env["SMOKE_PLUGIN_DIR"]) != os.path.realpath(plugin):
        print(f"smoke: no store (SMOKE_PLUGIN_DIR names another plugin: {env['SMOKE_PLUGIN_DIR']})")
    else:
        try:
            fixed = machine(env)
            key = tree_key(top, fixed)
            common = git(top, "rev-parse", "--git-common-dir").strip()
            store = Store(os.path.join(common if os.path.isabs(common) else os.path.join(top, common),
                                       "sikstack-smoke", "results.json"))
            data = store.load()
            times = data["times"]
            passed = {} if a.no_cache else data["keys"].get(key, {}).get("units", {})
            if store.note:
                print(f"smoke: {store.note}")
        except (RuntimeError, OSError) as e:
            print(f"smoke: no store (the tree cannot be keyed: {e})")
            store, key = None, None
    todo = [u for u in mine if uname(u) not in passed]
    if key:
        print(f"smoke: tree key {key[:16]}, store {store.path}"
              + (" (--no-cache: every unit runs)" if a.no_cache else ""))
    if not todo:
        print(f"smoke: tree {key[:16]} already passed {'all ' if whole and not a.shard else 'the '}{len(mine)} "
              f"unit(s){label}; nothing to run (--no-cache runs them again)")
        print(done_line)
        return 0
    old = new_bytecode(env["SMOKE_PLUGIN_DIR"])  # the plugin the units run
    if old:
        refuse("bytecode is already inside the plugin folder; a fresh checkout has none, and a unit's leak into it "
               "could not be seen. A test or engine file run directly usually leaves it. Remove it and run again:\n"
               + "\n".join(f"  {p}" for p in old) + f"\nfind {' '.join(map(shlex.quote, old))} -delete")
    if len(todo) < len(mine):
        print(f"smoke: {len(mine) - len(todo)} of {len(mine)} unit(s) already passed under this key; "
              f"running the other {len(todo)}")

    # a short root: playwright-cli's socket folder sits under TMPDIR and refuses a path over ~100 bytes
    base = min((d for d in (tempfile.gettempdir(), "/tmp") if os.path.isdir(d) and os.access(d, os.W_OK)), key=len)
    root = tempfile.mkdtemp(prefix="sks-", dir=base)
    print(f"smoke: {len(todo)} units{label}, {max(1, a.j)} at once, logs in {root}", flush=True)
    t0 = time.monotonic()
    results, moved, stored, leaked = [], False, 0, False
    signal.signal(signal.SIGTERM, stop_running)
    pool, futs = ThreadPoolExecutor(max_workers=max(1, a.j)), []
    try:
        futs = [pool.submit(run_unit, smoke, u, root, env) for u in sorted(todo, key=lambda u: -weight(u, times))]
        for fut in as_completed(futs):
            unit, rc, secs, passes, fails, log, ok = fut.result()
            results.append((unit, rc, fails, log, ok))
            mark = "ok" if ok else (f"FAILED (rc {rc})" if rc or fails else f"FAILED (no {END_LINE} line)")
            print(f"  {' '.join(unit):<34} {secs:6.1f}s  PASS {passes:3d}  FAIL {len(fails)}  {mark}", flush=True)
            if not leaked and new_bytecode(env["SMOKE_PLUGIN_DIR"]):
                leaked = True
                print("smoke: bytecode appeared inside the plugin folder: no later pass is stored", flush=True)
            if ok and key and not moved and not leaked:
                try:
                    now = tree_key(top, fixed)
                except (RuntimeError, OSError) as e:
                    now = f"unkeyable ({e})"
                if now != key:
                    moved = True
                    print(f"smoke: the tree changed during the run (key {key[:16]} -> {now[:16]}): "
                          "no later pass is stored", flush=True)
                else:
                    store.add(key, uname(unit), secs)
                    stored += 1
    except KeyboardInterrupt:
        for f in futs:
            f.cancel()
        stop_running_quietly()
        pool.shutdown(wait=True)
        print(f"\nsmoke: interrupted; {stored} unit pass(es) stored, no other unit is")
        return 130
    pool.shutdown(wait=True)
    wall = time.monotonic() - t0
    print(f"wall clock: {wall:.1f}s")
    broken = [(u, rc, fails, log) for u, rc, fails, log, ok in results if not ok]
    left = new_bytecode(env["SMOKE_PLUGIN_DIR"])
    if broken or left:
        for u, rc, fails, log in broken:
            print(f"\n== unit {' '.join(u)} (rc {rc}), log {log}")
            for f in fails or ["(no FAIL line)"]:
                print(f)
            print("the log ends:", *(f"  {ln}" for ln in read(log).rstrip("\n").split("\n")[-12:]), sep="\n")
        if left:
            print("\n== bytecode written inside the plugin folder during the run (a `python3 -I` child ignores "
                  "PYTHONPYCACHEPREFIX and PYTHONDONTWRITEBYTECODE: give it -B; a process outside the run importing the "
                  "plugin during it writes there too); removed, so a rerun writes it again:")
        for p in left:
            print(f"FAIL: bytecode inside the plugin: {p}")
            remove(p)
        print(f"\n{len(broken)} UNIT(S) FAILED" + ("; THE RUN WROTE BYTECODE INSIDE THE PLUGIN" if left else ""))
        return 1
    if a.keep:
        print(f"logs kept in {root}")
    else:
        shutil.rmtree(root, ignore_errors=True)
    print(done_line)
    return 0


def stop_running_quietly():
    try:
        stop_running()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
