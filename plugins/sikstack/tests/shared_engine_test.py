#!/usr/bin/env python3
"""One shared engine per machine (scripts/wf_shared.py), across both harnesses' plugin bundles at different versions,
each in a scratch HOME (its ~/.local, ~/.claude and ~/.gemini; never the machine's own).

A Claude Code bundle is a copy of this plugin at <HOME>/.claude/plugins/cache/sikstack/sikstack/<X>/; an Antigravity
bundle is built by scripts/build_antigravity_plugin.py at <Y> into <HOME>/.gemini/config/plugins/sikstack (outside the
platform repo, where the builder is absent: a copy with its manifest at the root). A session start is that bundle's own
SessionStart hook, run once; a Claude Code one gets its own $CLAUDE_ENV_FILE, which that session's shell ("cc") runs
before each command, as Claude Code does.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 111, or alone:

    python3 plugins/sikstack/tests/shared_engine_test.py [<plugin folder>] [--rounds N] [--no-join]"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
ARGS = [a for a in sys.argv[1:] if not a.startswith("--") and not a.isdigit()]
PLUGIN = Path(ARGS[0] if ARGS else Path(__file__).resolve().parents[1]).resolve()
BUILDER = PLUGIN.parents[1] / "scripts" / "build_antigravity_plugin.py"
ROUNDS = int(sys.argv[sys.argv.index("--rounds") + 1]) if "--rounds" in sys.argv else 6
JOIN = "--no-join" not in sys.argv
PY_DIR = os.path.dirname(sys.executable)
SKEW = "sikstack: this machine's shared engine is "
FAILED: list = []
sys.path.insert(0, str(PLUGIN / "scripts"))
import wf_shared  # noqa: E402 -- this plugin's, for its constants


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + ("" if ok else f"\n  {str(detail)[-1500:]}"))
    if not ok:
        FAILED.append(name)


class Machine:
    """One scratch HOME with its bundles."""

    def __init__(self, top: Path, name: str):
        self.home = top / name
        self.none = self.home / "none"   # a folder with no workspace above it
        self.none.mkdir(parents=True)
        (self.home / "gitconfig").write_text("[user]\n\temail = shared@example.invalid\n\tname = shared\n"
                                             "[init]\n\tdefaultBranch = main\n", encoding="utf-8")
        self.cc = self.agy = None
        self.session = None   # the $CLAUDE_ENV_FILE of the last Claude Code session started
        self.starts = 0

    def env(self, kind: str = "terminal", **extra) -> dict:
        drop = ("CLAUDECODE", "CLAUDE_PLUGIN_DATA", "PLUGIN_DATA", wf_shared.LOCAL_ENV, wf_shared.HARNESS_ENV,
                wf_shared.HARNESS_ROOT_ENV, "SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PROJECT_DIR",
                "PYTHONPATH", "CLAUDE_ENV_FILE", "CLAUDE_CODE_PLUGIN_CACHE_DIR")
        env = {k: v for k, v in os.environ.items() if k not in drop}
        local = f"{self.home}/.local/bin"
        paths = {"terminal": f"{local}:{PY_DIR}:/usr/bin:/bin",
                 "cc": f"{local}:{PY_DIR}:/usr/bin:/bin:{self.cc}/bin",   # Claude Code's Bash: its bin/ last
                 "cc-alone": f"{PY_DIR}:/usr/bin:/bin:{self.cc}/bin",       # no ~/.local/bin on PATH
                 "agy": f"{local}:{PY_DIR}:/usr/bin:/bin"}                  # Antigravity's: no bundle bin/
        env.update(HOME=str(self.home), CLAUDE_CONFIG_DIR=str(self.home / ".claude"), XDG_CONFIG_HOME=str(self.home / ".xdg"),
                   SIKSTACK_SERVER="http://127.0.0.1:9", SIKSTACK_NO_OFFER="1", PYTHONDONTWRITEBYTECODE="1",
                   GIT_CONFIG_GLOBAL=str(self.home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", PATH=paths[kind],
                   SIKSTACK_REFRESH_SYNC="1")
        if kind.startswith("cc"):
            env["CLAUDECODE"] = "1"
        env.update(extra)
        return env

    def run(self, cmd, kind="terminal", cwd=None, stdin="", session=None, **extra) -> subprocess.CompletedProcess:
        """`cmd` from `kind`'s shell; a Claude Code shell runs its session's env file first (`session`, else the last
        session started; False: none)."""
        session = self.session if session is None else session
        if kind.startswith("cc") and session:
            cmd = ["/bin/sh", "-c", '. "$0" && exec "$@"', str(session), *cmd]
        return subprocess.run(cmd, cwd=str(cwd or self.none), input=stdin, capture_output=True, text=True,
                              env=self.env(kind, **extra), timeout=180)

    def sh(self, line: str, kind="terminal", cwd=None, stdin="") -> subprocess.CompletedProcess:
        return self.run(["/bin/sh", "-c", line], kind, cwd, stdin)

    @property
    def local(self) -> Path:
        return self.home / ".local"

    def cc_bundle(self, src: Path) -> Path:
        version = json.loads((src / ".claude-plugin" / "plugin.json").read_text())["version"]
        root = self.home / ".claude" / "plugins" / "cache" / "sikstack" / "sikstack" / version
        shutil.copytree(src, root)
        self.cc = root
        return root

    def agy_bundle(self, src: Path) -> Path:
        root = self.home / ".gemini" / "config" / "plugins" / "sikstack"
        if root.exists():
            shutil.rmtree(root)
        if BUILDER.is_file():
            p = subprocess.run([sys.executable, str(BUILDER), "--source", str(src), "--out", str(root)],
                               capture_output=True, text=True, env=self.env())
            assert p.returncode == 0, p.stdout + p.stderr
        else:
            shutil.copytree(src, root)
            (root / ".claude-plugin" / "plugin.json").rename(root / "plugin.json")
            (root / ".claude-plugin").rmdir()
        self.agy = root
        return root

    def start_cc(self, root=None, **extra) -> str:
        """A new Claude Code session of `root` (else the installed bundle), with its own $CLAUDE_ENV_FILE (made empty
        beforehand), which becomes `session`."""
        self.starts += 1
        env_file = self.home / "session-env" / str(self.starts) / "sessionstart-hook-0.sh"
        env_file.parent.mkdir(parents=True)
        env_file.write_text("")
        p = self.run([sys.executable, str((root or self.cc) / "hooks" / "session_start.py")],
                     stdin=json.dumps({"source": "startup", "cwd": str(self.none)}),
                     CLAUDE_ENV_FILE=str(env_file), **extra)
        self.session = env_file
        return p.stdout

    def start_agy(self, root=None) -> str:
        p = self.run([sys.executable, str((root or self.agy) / "hooks" / "agy_session_start.py")],
                     stdin=json.dumps({"conversationId": "c1", "rootConversationId": "c1", "cwd": str(self.none)}))
        try:
            return json.loads(p.stdout)["injectSteps"][0]["systemMessage"]["systemMessage"]
        except (ValueError, KeyError, IndexError, TypeError):
            return f"<not the hook's JSON: {p.stdout!r} {p.stderr!r}>"

    def version(self, kind: str) -> str:
        p = self.sh("sikstack --version", kind)
        return p.stdout.strip() if p.returncode == 0 else f"rc={p.returncode} {p.stdout}{p.stderr}".strip()

    def snap(self) -> dict:
        """sha256 of every file of the wrappers and the versioned folders (not the harness records or the lock)."""
        out = {}
        for top in (self.local / "bin", self.local / "share" / "sikstack"):
            for f in sorted(top.rglob("*")) if top.is_dir() else []:
                rel = f.relative_to(self.local).as_posix()
                if f.is_file() and "/harness/" not in rel and not rel.endswith("/.lock"):
                    out[rel] = hashlib.sha256(f.read_bytes()).hexdigest()
        return out

    def shown(self, path: Path) -> str:
        """A path as a session start under this HOME prints it."""
        return "~/" + path.relative_to(self.home).as_posix()

    def wrapper_engine(self):
        try:
            m = wf_shared.ENGINE_LINE_RE.search((self.local / "bin" / "sikstack").read_text())
        except OSError:
            return None
        return m.group(1) if m else None


def source(top: Path, version: str) -> Path:
    """A copy of this plugin claiming `version` (made once per version)."""
    src = top / "src" / version / "sikstack"
    if not src.exists():
        shutil.copytree(PLUGIN, src, ignore=shutil.ignore_patterns("__pycache__", ".ruff_cache", "tests"))
        for rel in ("tests/canvas_check.mjs",):  # the one test file a skill names (the builder's --check reads it)
            if (PLUGIN / rel).is_file():
                (src / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(PLUGIN / rel, src / rel)
        manifest = src / ".claude-plugin" / "plugin.json"
        data = json.loads(manifest.read_text())
        data["version"] = version
        manifest.write_text(json.dumps(data, indent=2) + "\n")
    return src


def skews(text: str) -> list:
    return [line for line in text.splitlines() if line.startswith(SKEW)]


# ------------------------------------------------------------------------------------------------- walkthrough 1, 2, 7

def test_orders(top: Path) -> None:
    hi, lo = "80.1.0", "80.0.0"
    for order, cc_v, agy_v in (("X > Y", hi, lo), ("Y > X", lo, hi)):
        m = Machine(top, f"order-{cc_v}-{agy_v}")
        m.cc_bundle(source(top, cc_v))
        m.agy_bundle(source(top, agy_v))
        newer, older = ("cc", "agy") if cc_v == hi else ("agy", "cc")
        start = {"cc": m.start_cc, "agy": m.start_agy}
        out_new = start[newer]()
        after_new = m.snap()
        out_old = start[older]()
        after_old = m.snap()
        wrapper = (m.local / "bin" / "sikstack").read_text()
        versions = {k: m.version(k) for k in ("terminal", "cc", "agy", "cc-alone")}
        check(f"{order}: the shared engine is ~/.local/share/sikstack/{hi}/ (whole), both wrappers name it, and "
              "sikstack --version prints it in a plain terminal, from each harness's PATH and from Claude Code's "
              "bundle bin/ alone",
              m.wrapper_engine() == str(m.local / "share" / "sikstack" / hi) and wf_shared.whole(m.local / "share" / "sikstack" / hi)
              and str(m.local / "share" / "sikstack" / hi) in (m.local / "bin" / "sikstack-adapter").read_text()
              and set(versions.values()) == {f"sikstack {hi}"} and not (m.local / "share" / "sikstack" / lo).exists(),
              f"{versions} {wrapper}")
        check(f"{order}: the older bundle's session start leaves the versioned folder and both wrappers byte for byte",
              after_new == after_old and len(after_new) > 10, sorted(set(after_new.items()) ^ set(after_old.items()))[:6])
        name = {"cc": "Claude Code", "agy": "Antigravity"}[older]
        how = wf_shared.UPDATE_HOW["claude_code" if older == "cc" else "antigravity"]
        check(f"{order}: the newer one's session start prints no skew line; the older ({name}) one prints exactly one, "
              "naming its own harness's update",
              skews(out_new) == [] and len(skews(out_old)) == 1 and f"this {name} plugin ({lo})" in skews(out_old)[0]
              and how in skews(out_old)[0], f"newer: {out_new!r}\nolder: {out_old!r}")
        ws = m.home / "ws"
        ws.mkdir()
        p = m.sh("git init -q && git commit -q --allow-empty -m start && sikstack init >/dev/null && sikstack next",
                 "cc" if older == "cc" else "agy", cwd=ws)
        check(f"{order}: with that skew, sikstack next from the older harness's PATH exits 0", p.returncode == 0,
              p.stdout + p.stderr)
        if order == "Y > X":
            # the older Claude Code bundle's bin/sikstack-adapter (by full path) forwards to the shared adapter, which
            # serves Claude Code and prints the playbook in that bundle (its own route module is gone: only a forward runs)
            (m.cc / "adapters" / "claude_code" / "adapter_route.py").unlink()
            p = m.run([str(m.cc / "bin" / "sikstack-adapter"), "route", "P1.DECOMP"], "cc", cwd=ws) \
                if m.sh("sikstack phase new --phase P1 --name One --objective one", cwd=ws).returncode == 0 else None
            book = re.search(r"^playbook=(.*)$", p.stdout if p else "", re.M)
            check("an older bundle's own bin/sikstack-adapter runs the shared (later) adapter for its own harness, "
                  "whose playbook path is in that bundle",
                  p is not None and p.returncode == 0 and book is not None and book.group(1).startswith(str(m.cc))
                  and Path(book.group(1)).is_file(), (p.stdout + p.stderr) if p else "phase new failed")


# ------------------------------------------------------- what is installed: the wrapper and share/ (F1 cases 1, 2)

def test_wrapper_gone(top: Path) -> None:
    """A missing wrapper, or an older setup's, never lets an older bundle's engine in while share/ holds a later whole
    folder: its session start points both wrappers back at that folder, copies nothing and prints its skew line."""
    hi, lo = "80.14.0", "80.13.0"
    for case in ("missing", "old"):
        m = Machine(top, f"gone-{case}")
        m.cc_bundle(source(top, hi))
        m.agy_bundle(source(top, lo))
        m.start_cc()
        for name in ("sikstack", "sikstack-adapter"):
            path = m.local / "bin" / name
            if case == "missing":
                path.unlink()
            else:
                path.write_text(f"#!/bin/sh\n{wf_shared.TERMINAL_MARK}: written by an older setup.\nexec true\n")
        out = m.start_agy()
        target = str(m.local / "share" / "sikstack" / hi)
        check(f"wrappers {case} ({'removed' if case == 'missing' else 'an older setup'}): the older bundle's session "
              f"start points both back at the later whole folder ({hi}), copies no {lo} folder and prints its skew line",
              m.wrapper_engine() == target and f'engine="{target}"' in (m.local / "bin" / "sikstack-adapter").read_text()
              and not (m.local / "share" / "sikstack" / lo).exists() and m.version("terminal") == f"sikstack {hi}"
              and len(skews(out)) == 1 and f"is {hi}, later than this Antigravity plugin ({lo})" in skews(out)[0],
              f"wrapper={m.wrapper_engine()} out={out!r} share={sorted(p.name for p in (m.local / 'share' / 'sikstack').iterdir())}")


# ---------------------------------------------------------------- equal version, other code (F1 case 4)

CODE = "sikstack: this machine's shared engine 80.15.0 came from "


def test_equal_code(top: Path) -> None:
    m = Machine(top, "equal")
    src = source(top, "80.15.0")
    m.cc_bundle(src)
    m.agy_bundle(src)
    first, second = m.start_cc(), m.start_agy()
    folder = m.local / "share" / "sikstack" / "80.15.0"
    check("a Claude Code bundle and an Antigravity bundle built from one tree at one version hash equal: neither "
          "session start prints a line", "code" in json.loads((folder / "engine.json").read_text())
          and CODE not in first and CODE not in second, f"cc={first!r} agy={second!r}")
    script = m.agy / "scripts" / "wf_shared.py"
    script.write_text(script.read_text() + "\n# a local edit\n")
    before = m.snap()
    out = m.start_agy()
    lines = [line for line in out.splitlines() if line.startswith(CODE)]
    check("an equal-version bundle with other code replaces nothing and prints exactly one line naming where the shared "
          "engine came from and the update, and no folder to remove (the wrappers run it)",
          m.snap() == before and len(lines) == 1 and f"from {m.shown(m.cc)} with" in lines[0] and "other code than this "
          "Antigravity plugin's 80.15.0" in lines[0] and "update the plugin that carries the local build" in lines[0]
          and "later version" in lines[0] and "remove" not in lines[0] and m.shown(folder) not in lines[0]
          and str(folder) not in lines[0] and not skews(out),
          f"out={out!r}")
    data = json.loads((folder / "engine.json").read_text())
    data.pop("code", None)
    (folder / "engine.json").write_text(json.dumps(data))
    check("an engine.json with no hash (an older install) prints no line", CODE not in m.start_agy(), "")


# --------------------------------------------------------------------------------------------- walkthrough 7 (older)

def test_older_than_needed(top: Path) -> None:
    m = Machine(top, "older")
    old = m.cc_bundle(source(top, "0.1.0"))
    p = m.run([sys.executable, str(old / "scripts" / "wf_shared.py"), "install"])
    newer = m.cc_bundle(source(top, "80.2.0"))
    lock = m.local / "share" / "sikstack" / ".lock"
    lock.unlink()
    lock.mkdir()   # the next install cannot take its lock (an OSError even for root): it keeps 0.1.0
    out = m.start_cc(newer)
    ws = m.home / "ws"
    ws.mkdir()
    q = m.sh("git init -q && git commit -q --allow-empty -m start && sikstack init >/dev/null && sikstack next", "cc", cwd=ws)
    line = skews(out)
    check("a shared engine older than the bundle's ENGINE_MIN that its session start could not replace: exactly one "
          "line naming Claude Code's update, and sikstack next still exits 0",
          p.returncode == 0 and len(line) == 1 and f"older than this Claude Code plugin needs ({wf_shared.ENGINE_MIN})" in line[0]
          and wf_shared.UPDATE_HOW["claude_code"] in line[0] and m.version("cc") == "sikstack 0.1.0" and q.returncode == 0,
          f"install={p.stdout}{p.stderr} out={out!r} version={m.version('cc')} next={q.returncode} {q.stderr[-300:]}")


# -------------------------------------------------------------------------------------------------------- walkthrough 3

def test_race(top: Path) -> None:
    m = Machine(top, "race")
    hi, lo = "80.4.0", "80.3.0"
    m.cc_bundle(source(top, lo))
    m.agy_bundle(source(top, hi))
    seen, bad_rounds, reads = set(), [], 0
    for r in range(ROUNDS):
        if m.local.exists():
            shutil.rmtree(m.local)
        hooks = [("cc", m.cc / "hooks" / "session_start.py"), ("agy", m.agy / "hooks" / "agy_session_start.py")] * 2
        procs = []
        for kind, hook in hooks:
            stdin = json.dumps({"source": "startup", "cwd": str(m.none)} if kind == "cc"
                               else {"conversationId": "c", "rootConversationId": "c", "cwd": str(m.none)})
            proc = subprocess.Popen([sys.executable, str(hook)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, env=m.env(), cwd=str(m.none))
            proc.stdin.write(stdin.encode())
            proc.stdin.close()
            procs.append(proc)
        wrapper = m.local / "bin" / "sikstack"
        while any(p.poll() is None for p in procs):
            try:
                text = wrapper.read_text()
            except OSError:
                continue
            if not (text.startswith("#!/bin/sh\n") and text.endswith('"$@"\n') and wf_shared.SHARED_MARK in text):
                seen.add(f"half wrapper {text!r}")
                continue
            folder = wf_shared.ENGINE_LINE_RE.search(text)
            if not folder or not wf_shared.whole(Path(folder.group(1))):
                seen.add(f"wrapper names a folder not whole: {folder and folder.group(1)}")
            run = subprocess.run([str(wrapper), "--version"], capture_output=True, text=True, env=m.env())
            reads += 1
            if run.returncode != 0 or run.stdout.strip() not in (f"sikstack {hi}", f"sikstack {lo}"):
                seen.add(f"--version rc={run.returncode} {run.stdout!r} {run.stderr[-200:]!r}")
        leftovers = [p.name for p in (m.local / "share" / "sikstack").iterdir() if p.name.startswith(".tmp-")]
        final = m.version("terminal")
        if final != f"sikstack {hi}" or leftovers:
            bad_rounds.append(f"round {r}: final={final} leftovers={leftovers}")
    check(f"{ROUNDS} rounds of two Claude Code and two Antigravity session starts at once ({lo} and {hi}): every "
          f"wrapper read was whole and ran, no half folder was ever named, each round ended at {hi} with no .tmp-* left",
          not seen and not bad_rounds and reads > 0, f"reads={reads} seen={sorted(seen)[:5]} rounds={bad_rounds}")


# ------------------------------------------------------------------------------------------------------- walkthrough 11

def test_update(top: Path) -> None:
    m = Machine(top, "update")
    m.cc_bundle(source(top, "80.5.0"))
    m.start_cc()
    before = m.version("terminal")
    m.cc_bundle(source(top, "80.6.0"))  # the update: a new cache folder
    m.start_cc()
    old_retired = (m.local / "share" / "sikstack" / "80.5.0" / wf_shared.RETIRED_FILE).is_file()
    check("updating a plugin and restarting is the whole update: the next session start of the new cache folder makes "
          "sikstack --version print the new version in a plain terminal, and marks the old folder retired (kept)",
          before == "sikstack 80.5.0" and m.version("terminal") == "sikstack 80.6.0" and old_retired,
          f"{before} -> {m.version('terminal')} retired={old_retired}")
    # reaping: a folder retired more than REAP_AFTER ago goes at a later install; the current one never does
    retired = m.local / "share" / "sikstack" / "80.5.0" / wf_shared.RETIRED_FILE
    then = time.time() - wf_shared.REAP_AFTER - 60
    os.utime(retired, (then, then))
    m.start_cc()
    check("a folder retired more than REAP_AFTER ago is removed at a later session start; the current one stays",
          not (m.local / "share" / "sikstack" / "80.5.0").exists() and m.version("terminal") == "sikstack 80.6.0",
          sorted(p.name for p in (m.local / "share" / "sikstack").iterdir()))


# --------------------------------------------------------------------------------------------- the forwarder (claim 7)

def test_forwarder(top: Path) -> None:
    m = Machine(top, "forward")
    old = m.cc_bundle(source(top, "80.7.0"))
    m.agy_bundle(source(top, "80.8.0"))
    m.start_agy()
    trap = m.home / "trap"
    trap.mkdir()
    (trap / "sikstack").write_text("#!/bin/sh\necho FROM-PATH\nexit 9\n")
    (trap / "sikstack").chmod(0o755)
    path_trap = f"{trap}:{m.local}/bin:{PY_DIR}:/usr/bin:/bin"
    # the guard's in-process engine reads are its own bundle's (one release per process), even with a later shared engine
    ws = m.home / "ws"
    ws.mkdir()
    m.sh("git init -q && git commit -q --allow-empty -m start && sikstack init >/dev/null", cwd=ws)
    probe = m.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import guard_hold; "
                   "line = guard_hold._preview_line(sys.argv[2], 'P1', {'branch': 'feat/x'}); "
                   "print(sys.modules['wf_pr_preview'].__file__)", str(old / "hooks"), str(ws / ".sikstack")], cwd=ws)
    check("with a later shared engine, the guard hold's in-process engine import (wf_pr_preview; wf_record takes the same path) comes from "
          "its own bundle's scripts/", probe.returncode == 0 and probe.stdout.strip().startswith(str(old / "scripts") + "/"),
          probe.stdout + probe.stderr)
    fwd = subprocess.run([str(old / "bin" / "sikstack"), "--version"], capture_output=True, text=True,
                         env=m.env(PATH=path_trap))
    (m.local / "bin" / "sikstack").rename(m.local / "bin" / "sikstack.aside")
    gone = subprocess.run([str(old / "bin" / "sikstack"), "--version"], capture_output=True, text=True, env=m.env(PATH=path_trap))
    (m.local / "bin" / "sikstack.aside").rename(m.local / "bin" / "sikstack")
    (m.local / "share" / "sikstack" / "80.8.0" / "scripts" / "workflow.py").unlink()
    broken = subprocess.run([str(old / "bin" / "sikstack"), "--version"], capture_output=True, text=True, env=m.env(PATH=path_trap))
    check("a bundle's bin/sikstack runs the later shared engine; with the shared wrapper missing, or its folder broken, "
          "it runs its own scripts/; it never runs `sikstack` from PATH",
          fwd.stdout.strip() == "sikstack 80.8.0" and gone.stdout.strip() == "sikstack 80.7.0"
          and broken.stdout.strip() == "sikstack 80.7.0" and "FROM-PATH" not in fwd.stdout + gone.stdout + broken.stdout,
          f"fwd={fwd.stdout!r}{fwd.stderr[-200:]} gone={gone.stdout!r} broken={broken.stdout!r}")


# ------------------------------------------------------------------------------------- the calling harness (claim 8)

def test_adapter_harness(top: Path) -> None:
    m = Machine(top, "adapter")
    m.cc_bundle(source(top, "80.9.0"))
    m.agy_bundle(source(top, "80.9.1"))
    m.start_cc()
    m.start_agy()
    ws = m.home / "ws"
    ws.mkdir()
    made = m.sh("git init -q && git commit -q --allow-empty -m start && sikstack init >/dev/null && "
                "sikstack phase new --phase P1 --name One --objective one >/dev/null", cwd=ws)
    out = {}
    for kind, root, agent_dir in (("cc", m.cc, m.cc / "agents"), ("agy", m.agy, m.agy / "agents")):
        p = m.sh("sikstack-adapter route P1.DECOMP", kind, cwd=ws)
        book = re.search(r"^playbook=(.*)$", p.stdout, re.M)
        agent = re.search(r"^subagent_type=(?:sikstack:)?(.*)$", p.stdout, re.M)
        out[kind] = (p.returncode, book and book.group(1), agent and agent.group(1), p.stdout + p.stderr)
        check(f"the shared sikstack-adapter, called from {'Claude Code' if kind == 'cc' else 'Antigravity'}'s PATH, "
              "routes for that harness: its playbook and agent are files in that harness's own bundle",
              made.returncode == 0 and p.returncode == 0 and book is not None and book.group(1).startswith(str(root) + "/")
              and Path(book.group(1)).is_file() and agent is not None and (agent_dir / f"{agent.group(1)}.md").is_file(),
              f"{made.stderr[-300:]} {out[kind]}")
    # an Antigravity plugin from before the shared engine records nothing: its bundle in the default folder still counts
    (m.local / "share" / "sikstack" / "harness" / "antigravity.json").unlink()
    p = m.sh("sikstack-adapter route P1.DECOMP", "agy", cwd=ws)
    book = re.search(r"^playbook=(.*)$", p.stdout, re.M)
    check("with no Antigravity record (a plugin from before this release), the shared adapter called from "
          "Antigravity's PATH still serves Antigravity from its bundle in the default folder",
          p.returncode == 0 and book is not None and book.group(1).startswith(str(m.agy) + "/"), p.stdout + p.stderr)
    usage = m.sh("sikstack-adapter usage --json", "cc", cwd=ws)
    agy_usage = m.sh(f"sikstack-adapter usage --json --plugin '{m.agy}'", "cc", cwd=ws)
    try:
        u1, u2 = json.loads(usage.stdout), json.loads(agy_usage.stdout)
    except ValueError:
        u1 = u2 = {}
    check("usage from the shared adapter counts the calling Claude Code bundle by default, and reads an Antigravity "
          "bundle's name from its root plugin.json (no .claude-plugin/ needed)",
          u1.get("plugin_root") == str(m.cc) and u2.get("plugin") == "sikstack" and not (m.agy / ".claude-plugin").exists(),
          f"{usage.stdout[:200]} {usage.stderr[-200:]} {agy_usage.stdout[:200]} {agy_usage.stderr[-200:]}")


def test_builder_install(top: Path) -> None:
    if not BUILDER.is_file():
        print("SKIP: the Antigravity builder is not here (outside the platform repo)")
        return
    m = Machine(top, "builder")
    out = m.home / ".gemini" / "config" / "plugins" / "sikstack"
    p = m.run([sys.executable, str(BUILDER), "--source", str(source(top, "80.12.0")), "--install", "--out", str(out)])
    record = m.local / "share" / "sikstack" / "harness" / "antigravity.json"
    texts = [(m.local / "bin" / n).read_text() if (m.local / "bin" / n).is_file() else "" for n in ("sikstack", "sikstack-adapter")]
    check("the builder's --install makes the built bundle's engine the shared one: it writes only the two shared "
          "wrappers, naming ~/.local/share/sikstack/<version>/ (never the bundle), and records the bundle",
          p.returncode == 0 and all(f'engine="{m.local}/share/sikstack/80.12.0"' in x for x in texts)
          and not any(str(out) in x for x in texts) and sorted(q.name for q in (m.local / "bin").iterdir()) == ["sikstack", "sikstack-adapter"]
          and json.loads(record.read_text()).get("root") == str(out) and m.version("agy") == "sikstack 80.12.0",
          p.stdout + p.stderr + repr(texts))


# ------------------------------------------------------- the stores a run reads (review F2: C02, C06; F5: C01, C02)

def ask(m: Machine, kind: str, expr: str, session=None, **extra) -> str:
    """`expr` evaluated by the shared engine (the folder the wrapper names), as a run from `kind`'s shell would."""
    code = f"import sys; sys.path.insert(0, sys.argv[1]); import wf_shared, wf_setup; print({expr})"
    p = m.run([sys.executable, "-c", code, f"{m.wrapper_engine()}/scripts"], kind, session=session, **extra)
    return p.stdout.strip() if p.returncode == 0 else f"rc={p.returncode} {p.stderr[-300:]}"


def test_stores(top: Path) -> None:
    """A run that names no data folder reads Claude Code's when it holds install.json (Antigravity's is never read to
    decide); a Claude Code session's shell names the plugin that session loaded, never a last-writer record or a
    machine-wide one."""
    m = Machine(top, "stores")
    m.cc_bundle(source(top, "80.19.0"))
    m.agy_bundle(source(top, "80.19.1"))
    m.start_cc()
    m.start_agy()
    claude = m.home / ".claude" / "plugins" / "data" / "sikstack-sikstack"
    agy = m.home / ".gemini" / "antigravity" / "plugin_data" / "sikstack"
    folder = "wf_setup.data_folder(None, 'probe')"
    shells = ("terminal", "cc", "agy")
    fresh = {k: ask(m, k, folder) for k in shells}
    agy.mkdir(parents=True)
    (agy / "install.json").write_text('{"install_id": "agy"}')
    agy_only = {k: ask(m, k, folder) for k in shells}
    claude.mkdir(parents=True)
    (claude / "install.json").write_text('{"install_id": "cc"}')
    both = {k: ask(m, k, folder) for k in shells}
    (agy / "install.json").unlink()
    claude_only = {k: ask(m, k, folder) for k in shells}
    wins = {"flag": ask(m, "terminal", f"wf_setup.data_folder({str(m.home / 'flag')!r}, 'probe')"),
            "PLUGIN_DATA": ask(m, "agy", folder, PLUGIN_DATA=str(m.home / "pd")),
            "CLAUDE_PLUGIN_DATA": ask(m, "cc", folder, CLAUDE_PLUGIN_DATA=str(m.home / "cpd")),
            "a relative variable": ask(m, "cc", folder, CLAUDE_PLUGIN_DATA="rel/data")}
    defaults = {"terminal": str(agy), "cc": str(claude), "agy": str(agy)}
    check("with no --data-dir and no data variable, the data folder is Claude Code's when it holds install.json, from "
          "every shell (the terminal taken to serve Antigravity included), else the calling harness's default; "
          "Antigravity's install.json decides nothing; a flag or an absolute variable still wins",
          ask(m, "terminal", "wf_shared.calling_harness()") == "antigravity"
          and fresh == defaults and agy_only == defaults
          and set(both.values()) == {str(claude)} and set(claude_only.values()) == {str(claude)}
          and wins == {"flag": str(m.home / "flag"), "PLUGIN_DATA": str(m.home / "pd"),
                       "CLAUDE_PLUGIN_DATA": str(m.home / "cpd"), "a relative variable": str(claude)},
          f"fresh={fresh} agy_only={agy_only} both={both} claude_only={claude_only} wins={wins}")
    # Claude Code's plugin folder (review F5: C01, C02): each session's shell names the copy that session loaded, from
    # its own session start, whichever started last and wherever the copy is (first read C06: an older cache folder's
    # session starting later moves no other session's); a run with no session names the engine's own folder
    root = "wf_shared.harness_plugin_root('claude_code')"
    installed = m.session
    older = m.home / ".claude" / "plugins" / "cache" / "sikstack" / "sikstack" / "80.18.0"
    shutil.copytree(source(top, "80.18.0"), older)
    m.start_cc(older)
    after_older = ask(m, "cc", root)
    dev = m.home / "dev checkout" / "sikstack"  # a `claude --plugin-dir` copy, a space in its path
    shutil.copytree(source(top, "80.18.5"), dev)
    m.start_cc(dev)
    plugin_dir = m.session
    plugins_root = m.home / "plugins-root"  # CLAUDE_CODE_PLUGIN_CACHE_DIR: Claude Code's plugins root moved
    moved = plugins_root / "cache" / "sikstack" / "sikstack" / "80.18.1"
    shutil.copytree(source(top, "80.18.1"), moved)
    m.start_cc(moved, CLAUDE_CODE_PLUGIN_CACHE_DIR=str(plugins_root))
    cache_dir = m.session
    seen = {"installed": ask(m, "cc", root, session=installed), "older resumed": after_older,
            "--plugin-dir": ask(m, "cc", root, session=plugin_dir),
            "plugin cache dir": ask(m, "cc", root, session=cache_dir, CLAUDE_CODE_PLUGIN_CACHE_DIR=str(plugins_root)),
            "Claude Code shell, no session file": ask(m, "cc", root, session=False),
            "terminal": ask(m, "terminal", root)}
    want = {"installed": str(m.cc), "older resumed": str(older), "--plugin-dir": str(dev),
            "plugin cache dir": str(moved), "Claude Code shell, no session file": m.wrapper_engine(),
            "terminal": m.wrapper_engine()}
    start = json.dumps({"source": "startup", "cwd": str(m.none)})
    unset = m.run([sys.executable, str(m.cc / "hooks" / "session_start.py")], stdin=start)
    nowhere = m.run([sys.executable, str(m.cc / "hooks" / "session_start.py")], stdin=start,
                    CLAUDE_ENV_FILE=str(m.home / "no-such-folder" / "env.sh"))
    lines = installed.read_text().splitlines()
    check("a Claude Code session's shell names the plugin that session loaded (its session start appends two export "
          "lines to its $CLAUDE_ENV_FILE): the installed copy, an older cache folder that started later, a --plugin-dir "
          "copy with no installed one, and one under CLAUDE_CODE_PLUGIN_CACHE_DIR; a run with no session file names "
          "the engine's own folder; with $CLAUDE_ENV_FILE unset or unwritable the hook still exits 0 with its line; "
          "nothing writes share/harness/claude_code.json",
          seen == want and lines == [f"export {wf_shared.HARNESS_ENV}=claude_code",
                                     f"export {wf_shared.HARNESS_ROOT_ENV}={m.cc}"]
          and unset.returncode == 0 and "sikstack is installed" in unset.stdout
          and nowhere.returncode == 0 and "sikstack is installed" in nowhere.stdout
          and not (m.home / "no-such-folder").exists()
          and not (m.local / "share" / "sikstack" / "harness" / "claude_code.json").exists()
          and (m.local / "share" / "sikstack" / "harness" / "antigravity.json").is_file(),
          f"seen={seen} lines={lines} unset={unset.returncode} {unset.stdout[-200:]} nowhere={nowhere.returncode} "
          f"{nowhere.stdout[-200:]}")


# ------------------------------------------------------------------------------- the static pin (walkthrough 9, claim 9)

BIN_PATH_RE = re.compile(r"(?<!\.local/)\bbin/sikstack")
LOCAL_RE = re.compile(r"""["']\.local["']|\$\{?HOME\}?/\.local""")  # a path part in code, or a shell path


def pin_problems(plugin: Path, bundle=None, builder=None) -> list:
    """Text in a bundle that names a bundle bin/ path, and code that names ~/.local outside wf_shared.py (the one writer
    of the shared wrappers, which name only ~/.local/share/sikstack/<version>)."""
    problems = []
    for root in [r for r in (plugin, bundle) if r is not None]:
        texts = [root / "contract.md", *sorted((root / "skills").rglob("*.md")), *sorted((root / "agents").glob("*.md")),
                 *sorted((root / "hooks").glob("*.py")), *sorted((root / "hooks").glob("*.json")),
                 *([root / "hooks.json"] if (root / "hooks.json").is_file() else [])]
        for f in texts:
            if f.is_file():
                for m in BIN_PATH_RE.finditer(f.read_text(encoding="utf-8")):
                    problems.append(f"{f.relative_to(root)}: names a bundle bin/ path ({m.group(0)})")
    code = [*sorted((plugin / "scripts").glob("*.py")), *sorted((plugin / "hooks").glob("*.py")),
            *sorted((plugin / "adapters").rglob("*.py")), *sorted((plugin / "bin").iterdir())]
    if builder is not None and builder.is_file():
        code.append(builder)
    for f in code:
        if f.name == "wf_shared.py" or not f.is_file():
            continue
        body = "\n".join(line for line in f.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#"))
        body = re.sub(r'"""[\s\S]*?"""', "", body)  # docstrings may say where the wrappers are
        if LOCAL_RE.search(body):
            problems.append(f"{f.name}: names ~/.local in code (only wf_shared.py writes the shared wrappers)")
    return problems


def test_pins(top: Path) -> None:
    bundle = None
    if BUILDER.is_file():
        bundle = top / "pin-bundle"
        subprocess.run([sys.executable, str(BUILDER), "--source", str(PLUGIN), "--out", str(bundle)], capture_output=True)
    real = pin_problems(PLUGIN, bundle, BUILDER)
    seeded = top / "pin-seeded" / "sikstack"
    shutil.copytree(PLUGIN, seeded, ignore=shutil.ignore_patterns("__pycache__", "tests"))
    skill = seeded / "skills" / "setup" / "SKILL.md"
    skill.write_text(skill.read_text() + "\nRun `${CLAUDE_PLUGIN_ROOT}/bin/sikstack setup`.\n")
    setup = seeded / "scripts" / "wf_setup.py"
    setup.write_text(setup.read_text() + '\nLAUNCHER = Path.home() / ".local" / "bin" / "sikstack"\n')
    bad = pin_problems(seeded)
    wrapper = wf_shared.wrapper_text(Path("/x/.local/share/sikstack/1.2.3"), "sikstack")
    check("no skill, hook, agent or contract text (the source and a built Antigravity bundle) names a bundle bin/ path, "
          "and no code but wf_shared.py names ~/.local; a seeded violation of each is caught; the shared wrapper holds "
          "no older setup's mark, so an older setup leaves it alone",
          real == [] and any("SKILL.md: names a bundle bin/" in b for b in bad) and any("wf_setup.py: names ~/.local" in b for b in bad)
          and len(bad) == 2 and wf_shared.TERMINAL_MARK not in wrapper and wf_shared.SHARED_MARK in wrapper
          and (bundle is None or (bundle / "scripts" / "wf_shared.py").is_file()),
          f"real={real} seeded={bad}")


# ------------------------------------------------------------------------------------------------------- walkthrough 4

def test_join(top: Path) -> None:
    """Both harnesses at different versions, each one's session start run: `worktree start` from Claude Code's PATH and
    from Antigravity's finishes in one step (joined, leased) in a linked multi-repo host against the fake sikstack, the
    default checkout's HEAD holding a stale 0.14.0 stamp, with no override variable."""
    for cc_v, agy_v in (("80.11.0", "80.10.0"), ("80.10.0", "80.11.0")):
        m = Machine(top, f"join-{cc_v}")
        m.cc_bundle(source(top, cc_v))
        m.agy_bundle(source(top, agy_v))
        m.start_cc()
        m.start_agy()
        fake_dir = m.home / "fake"
        (m.home / "key").write_text("join-key\n")
        (m.home / "key").chmod(0o600)
        fake = subprocess.Popen([sys.executable, str(PLUGIN / "tests" / "fake_sikstack.py"), "--dir", str(fake_dir),
                                 "--port-file", str(m.home / "port"), "--key-file", str(m.home / "key"),
                                 "--project", "proj-1", "--org", "org-1", "--lifetime", "300"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=m.env())
        try:
            for _ in range(100):
                if (m.home / "port").is_file() and (m.home / "port").read_text().strip():
                    break
                time.sleep(0.1)
            srv = f"http://127.0.0.1:{(m.home / 'port').read_text().strip()}"
            host = m.home / "host"
            (host / "alpha").mkdir(parents=True)
            made = m.sh("git -C alpha init -q && git -C alpha commit -q --allow-empty -m start && git init -q && "
                        "git commit -q --allow-empty -m start && sikstack init >/dev/null && sikstack repo add alpha >/dev/null "
                        "&& sikstack init >/dev/null && sikstack phase new --phase P1 --name One --objective one >/dev/null "
                        "&& sikstack phase new --phase P2 --name Two --objective two >/dev/null "
                        "&& git -C .sikstack add -A && git -C .sikstack commit -qm install "
                        f"&& printf 'join-key\\n' | sikstack link '{srv}/projects/proj-1' --paste-key >/dev/null "
                        "&& blob=$(printf '{\\n  \"version\": \"0.14.0\"\\n}\\n' | git -C .sikstack hash-object -w --stdin) "
                        "&& git -C .sikstack update-index --cacheinfo \"100644,$blob,works/engine.json\" "
                        "&& git -C .sikstack commit -qm 'stale stamp'", cwd=host)
            runs = {}
            for kind, phase in (("cc", "P1"), ("agy", "P2")):
                p = m.sh(f"sikstack worktree start {phase} --host-branch feat/{phase} --repo alpha=feat/{phase} "
                         "--repo-base alpha=main", kind, cwd=host)
                # the join's base.json, in the checkout's cloud folder (wf_cloud.CLOUD_DIR)
                joined = any((host / ".claude" / "worktrees").glob(f"{phase}-*/.sikstack/*/base.json"))
                runs[kind] = (p.returncode, joined, (p.stdout + p.stderr)[-600:])
            check(f"Claude Code {cc_v}, Antigravity {agy_v}: worktree start from Claude Code's PATH and from "
                  "Antigravity's each exit 0 with the phase checkout joined, in one step, with no override variable",
                  made.returncode == 0 and all(r[0] == 0 and r[1] for r in runs.values())
                  and not any(k.startswith("SIKSTACK_ENGINE_") for k in m.env()),
                  f"setup rc={made.returncode} {made.stderr[-400:]} runs={runs}")
        finally:
            fake.terminate()
            fake.wait()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="sikstack-shared-tests-") as td:
        top = Path(td).resolve()
        test_orders(top)
        test_wrapper_gone(top)
        test_equal_code(top)
        test_older_than_needed(top)
        test_race(top)
        test_update(top)
        test_forwarder(top)
        test_adapter_harness(top)
        test_pins(top)
        test_builder_install(top)
        test_stores(top)
        if JOIN:
            test_join(top)
    if FAILED:
        print(f"\n{len(FAILED)} check(s) failed: {', '.join(FAILED)}", file=sys.stderr)
        return 1
    print("\nAll shared-engine checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
