#!/usr/bin/env python3
"""The smoke runner's own test: tests/run_smoke.py's store, key and selection, in a scratch repo, no network.

    python3 plugins/sikstack/tests/run_smoke_test.py [<plugin folder>]

The scratch repo is platform's shape in miniature: plugins/sikstack/ with the runner under test, the real smoke.sh
(its SMOKE_NEEDS set to this suite's one need), a toy lib.sh and four area files of eight units, prose, an engine stub,
a hook, the release files, and the key paths outside the plugin (README.md, the two workflows, the version check).
Every toy test appends its id to $RS_LOG when it runs; $RS_BREAK makes one fail (<id>), die (kill<id>), exit 0 early
(exit<id>), hang (slow<id>) or edit an engine file mid-run (edit<id>), all outside the key. Each case prints PASS or
FAIL; exit 1 on any FAIL.
  repeat:    a second run on an unchanged tree runs nothing, names the key, prints the pass line, under 5 s; the
             store sits under the git common dir and the tree stays clean
  rerun:     after a failed, killed, early-exiting or interrupted unit only that unit runs again; a tree edited
             mid-run stores no later pass
  matrix:    each edit (an engine module, a skill, a test, an area file, the workflows, the version check, README,
             staged, committed, untracked, deleted, a mode bit), another python3 for the units, another OS, a
             KEY_ENV variable, a tool an area file (command -v) or a test helper (shutil.which) branches on, installed,
             the WebKit driver installed: the key the runner computes changes (two edits and the tool run end to end,
             as do the session variables, dropped and not keyed, and another runner Python when one is on PATH)
  store:     a linked worktree reads the same passes; three writers at once lose none; a corrupt store reads as empty;
             --no-cache runs everything
  selection: --since, one case per class; the new area file is listed, scheduled, run and selected with no other
             edit; --shard deals a selection
  isolation: with the checkout under a workspace and SIKSTACK_ROOT naming it, a unit that imports the real engine
             in-process finds no workspace, through the runner and through smoke.sh alone, as in CI; a unit whose
             `python3 -I` child writes bytecode inside the plugin fails the run naming it (removed, written again on
             the rerun); bytecode there before a run with units to run (smoke.sh alone left it, or a developer)
             makes it refuse before any unit, naming it, deleting and storing nothing, and the command it prints
             removes that and nothing else; a run with nothing to run does not check
"""
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
RUNNER = PLUGIN / "tests" / "run_smoke.py"
FAILS = []
ALL = ["0", "0b", "0u", "5-9", "20", "30", "31", "40"]
TEXT = {"0", "0b", "0u"}
GIT = ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "-c", "commit.gpgsign=false"]


def check(ok, msg, detail=""):
    print(f"PASS: {msg}" if ok else f"FAIL: {msg} -- {detail}"[:1500], flush=True)
    if not ok:
        FAILS.append(msg)


def block(t, body=""):
    return (f'echo "== Test {t}: toy {t} =="\nran {t}\ntoggle {t} && bad "broken {t}"\n'
            f'toggle kill{t} && kill -9 $$\ntoggle exit{t} && exit 0\ntoggle slow{t} && sleep 30\n'
            f'toggle edit{t} && echo "# moved" >> "$PLUGIN/scripts/workflow.py"\n{body}ok "toy {t}"\n')


LIB = """set -u
PLUGIN="${SMOKE_PLUGIN_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
[ -f "$PLUGIN/.toy" ] || { echo "FAIL: not the toy plugin: $PLUGIN"; exit 3; }   # never touch a real plugin
FAILS=0
ok() { printf 'PASS: %s\\n' "$1"; }
bad() { printf 'FAIL: %s\\n' "$1"; FAILS=$((FAILS + 1)); }
ran() { echo "$1" >> "$RS_LOG"; }
toggle() { case " ${RS_BREAK:-} " in *" $1 "*) return 0 ;; esac; return 1; }
smoke_end() { echo; if [ "$FAILS" -eq 0 ]; then echo "ALL SIKSTACK SMOKE TESTS PASSED"; exit 0; else echo "$FAILS CHECK(S) FAILED"; exit 1; fi; }
"""


# the layout check's WebKit probe in miniature: ready when $RS_WEBKIT_HOME/ready exists
TOY_CHECK = """import { existsSync } from "node:fs";
export const webkitHome = (env = process.env) => env.RS_WEBKIT_HOME || "/nonexistent";
export const webkitReady = (env = process.env) => existsSync(webkitHome(env) + "/ready");
"""


def build(root):
    p = root / "plugins" / "sikstack"
    files = {
        "README.md": "toy\n", "plugins/sikstack/.toy": "", ".gitignore": "__pycache__/\n", "web/app.ts": "x\n",
        ".github/workflows/publish-plugin.yml": "on: push\n", ".github/workflows/sikstack-ci.yml": "on: push\n",
        "scripts/plugin_version_check.py": "print('ok')\n",
        "plugins/sikstack/scripts/workflow.py": "print('engine')\n", "plugins/sikstack/hooks/guard.py": "pass\n",
        "plugins/sikstack/skills/x/SKILL.md": "a skill\n", "plugins/sikstack/agents/a.md": "an agent\n",
        "plugins/sikstack/contract.md": "the contract\n", "plugins/sikstack/templates/t.md": "a template\n",
        "plugins/sikstack/CHANGELOG.md": "# Changelog\n", "plugins/sikstack/.claude-plugin/plugin.json": "{}\n",
        "plugins/sikstack/tests/tool_test.py": "import shutil\nshutil.which(\"rs-py-tool\")\nprint('PASS: tool')\n",
        "plugins/sikstack/templates/design/check.mjs": TOY_CHECK,
        "plugins/sikstack/tests/shared_help.py": "print('PASS: shared')\n",
        "plugins/sikstack/tests/smoke/lib.sh": LIB,
        "plugins/sikstack/tests/smoke/01-text.sh": block("0") + block("0b") + block("0u"),
        "plugins/sikstack/tests/smoke/02-work.sh": block("5", 'cat "$PLUGIN/contract.md" >/dev/null\n'
                                                       '[ -z "${CLAUDE_PROJECT_DIR:-}" ] || bad "a session variable reached a unit"\n')
        + block("9"),
        "plugins/sikstack/tests/smoke/03-prose.sh": block("20", 'cat "$PLUGIN/skills/x/SKILL.md" >/dev/null\n'),
        "plugins/sikstack/tests/smoke/04-tool.sh": block("30", 'python3 "$PLUGIN/tests/tool_test.py"\n')
        + block("31", 'python3 "$PLUGIN/tests/shared_help.py"\ngrep -rq toy "$PLUGIN" || true\n'
                      'if command -v rs-sh-tool >/dev/null 2>&1; then ok "the tool"; else ok "no tool: skipped"; fi\n'),
        "plugins/sikstack/tests/smoke/05-other.sh": block(
            "40", 'python3 "$PLUGIN/tests/shared_help.py"\ngrep -q on "$PLUGIN/../../.github/workflows/publish-plugin.yml"\n'),
    }
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    smoke = (PLUGIN / "tests" / "smoke.sh").read_text().split("\n")
    smoke = ['SMOKE_NEEDS="9:5"' if ln.startswith("SMOKE_NEEDS=") else ln for ln in smoke]
    (p / "tests" / "smoke.sh").write_text("\n".join(smoke))
    shutil.copyfile(RUNNER, p / "tests" / "run_smoke.py")
    g(root, "init", "-q", "-b", "main")
    g(root, "add", "-A")
    g(root, "commit", "-qm", "toy")
    return g(root, "rev-parse", "HEAD").strip()


def g(root, *args):
    return subprocess.run([*GIT, "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


def env_for(log, brk="", **extra):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("RS_", "SIKSTACK_TEST_TIME_SCALE", "SMOKE_PLUGIN_DIR"))}
    e.update(RS_LOG=str(log), RS_BREAK=brk, **extra)
    return e


class Toy:
    def __init__(self, root):
        self.root, self.base, self.log = root, build(root), root.parent / "ran.log"

    def run(self, *args, brk="", py=None, cwd=None, **extra):
        self.log.write_text("")
        t0 = time.monotonic()
        p = subprocess.run([py or sys.executable, str((cwd or self.root) / "plugins/sikstack/tests/run_smoke.py"),
                            "-j", "8", *args], cwd=cwd or self.root, capture_output=True, text=True,
                           env=env_for(self.log, brk, **extra), timeout=120)
        ran = sorted({x for x in self.log.read_text().split()})
        return p.returncode, p.stdout + p.stderr, units_of(ran), time.monotonic() - t0

    def reset(self):
        g(self.root, "reset", "-q", "--hard", self.base)
        g(self.root, "clean", "-qfd")


def units_of(ids):
    return [u for u in ALL + ["99z"] if set(u.split("-")) & set(ids)]


def listed(out):
    """The units a --list-units output deals, as names, in ALL's order."""
    got = [m.group(1).replace(" ", "-") for m in (re.match(r"^  ([\w -]+?)  \(\d+s\)$", ln) for ln in out.splitlines()) if m]
    return sorted(got, key=lambda u: (ALL + ["99z"]).index(u) if u in ALL + ["99z"] else 99)


def load_runner(path):
    spec = importlib.util.spec_from_file_location("toy_run_smoke", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def repeat(t):
    rc, out, ran, _ = t.run()
    check(rc == 0 and ran == ALL and "ALL SIKSTACK SMOKE TESTS PASSED" in out, "a first run runs all 8 units and passes",
          f"rc={rc} ran={ran} {out[-600:]}")
    key = next((ln.split()[3].rstrip(",") for ln in out.splitlines() if ln.startswith("smoke: tree key ")), None)
    rc, out, ran, secs = t.run()
    check(rc == 0 and ran == [] and f"tree {key} already passed all 8" in out and out.rstrip().endswith(
        "ALL SIKSTACK SMOKE TESTS PASSED") and secs < 5,
        f"a repeat on the unchanged tree runs nothing, names its key and prints the pass line ({secs:.1f}s)",
        f"rc={rc} ran={ran} key={key} {out[-600:]}")
    common = g(t.root, "rev-parse", "--git-common-dir").strip()
    store = (t.root / common / "sikstack-smoke" / "results.json")
    status = g(t.root, "status", "--porcelain", "--ignored")
    check(store.is_file() and status == "", "the store is under the git common dir and the tree stays clean",
          f"store={store.is_file()} status={status!r}")
    return store


def stored(store, key):
    try:
        return json.loads(store.read_text())["keys"].get(key, {}).get("units", {})
    except (OSError, ValueError):
        return {}


def rerun(t, store):
    for n, (brk, what) in enumerate([("30", "a failed"), ("kill30", "a killed"), ("exit30", "an early-exiting (exit 0, no end line)")]):
        (t.root / "README.md").write_text(f"toy {n}\n")
        rc, out, ran, _ = t.run(brk=brk)
        rc2, out2, ran2, _ = t.run()
        check(rc == 1 and ran == ALL and rc2 == 0 and ran2 == ["30"],
              f"after {what} unit, the next run on that tree runs only it",
              f"first rc={rc} ran={ran}; then rc={rc2} ran={ran2} {out[-300:]} {out2[-300:]}")
    (t.root / "README.md").write_text("toy interrupted\n")
    t.log.write_text("")
    mod = load_runner(t.root / "plugins/sikstack/tests/run_smoke.py")
    key = mod.tree_key(str(t.root), mod.machine(dict(env_for(t.log, "slow30"), SMOKE_PLUGIN_DIR=str(t.root / "plugins/sikstack"))))
    p = subprocess.Popen([sys.executable, str(t.root / "plugins/sikstack/tests/run_smoke.py"), "-j", "8"],
                         cwd=t.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         env=env_for(t.log, "slow30"))
    t0 = time.monotonic()
    while time.monotonic() - t0 < 60 and len(stored(store, key)) < 7:  # every unit but the hanging one stored
        time.sleep(0.1)
    p.send_signal(signal.SIGINT)
    try:
        out, rc = p.communicate(timeout=15)[0], p.returncode
    except subprocess.TimeoutExpired:
        p.kill()
        out, rc = p.communicate()[0], "hung"
    rc2, out2, ran2, _ = t.run()
    check(rc == 130 and "interrupted" in out and ran2 == ["30"],
          "an interrupted run stores the units that ended and never the one it stopped",
          f"rc={rc} {out[-300:]}; then ran={ran2}")
    t.reset()
    (t.root / "README.md").write_text("toy moved\n")
    rc, out, ran, _ = t.run(brk="edit30")
    moved = "the tree changed during the run" in out
    rc2, out2, ran2, _ = t.run()
    g(t.root, "checkout", "-q", "--", "plugins/sikstack/scripts/workflow.py")
    rc3, out3, ran3, _ = t.run()
    check(moved and ran2 == ALL and "30" in ran3, "a tree edited mid-run stores no pass after the edit",
          f"moved={moved} then ran={ran2}, back ran={ran3} {out[-400:]}")


def matrix(t):
    """Each row changes one input from the passed base tree: the key (computed in-process by the runner under test,
    as its run computes it) must change. Two tree rows, the session variables and another runner Python run end to end."""
    t.reset()
    mod = load_runner(t.root / "plugins/sikstack/tests/run_smoke.py")
    env = dict(env_for(t.log), SMOKE_PLUGIN_DIR=str(t.root / "plugins/sikstack"))
    fixed = mod.machine(env)
    k0 = mod.tree_key(str(t.root), fixed)
    rc, out, ran, _ = t.run()
    check(ran == [] and f"tree {k0[:16]} already passed" in out,
          "the base tree is still passed, under the key the runner computes in-process", out[-300:])
    shim = t.root.parent / "shim"
    shim.mkdir(exist_ok=True)
    (shim / "python3").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    (shim / "python3").chmod(0o755)
    P = "plugins/sikstack/"

    def edit(rel, text="# edited\n"):
        with open(t.root / rel, "a") as f:
            f.write(text)

    rows = [
        ("an engine module edit", lambda: edit(P + "scripts/workflow.py")),
        ("a skill edit", lambda: edit(P + "skills/x/SKILL.md")),
        ("a test file edit", lambda: edit(P + "tests/tool_test.py")),
        ("an area file edit", lambda: edit(P + "tests/smoke/03-prose.sh")),
        ("a publish-plugin.yml edit", lambda: edit(".github/workflows/publish-plugin.yml")),
        ("a sikstack-ci.yml edit", lambda: edit(".github/workflows/sikstack-ci.yml")),
        ("a plugin_version_check.py edit", lambda: edit("scripts/plugin_version_check.py")),
        ("a README.md edit (Test 42 greps it)", lambda: edit("README.md")),
        ("a staged edit", lambda: (edit(P + "contract.md"), g(t.root, "add", P + "contract.md"))),
        ("a committed edit", lambda: (edit(P + "agents/a.md"), g(t.root, "commit", "-qam", "edit"))),
        ("an untracked new test file", lambda: edit(P + "tests/new_test.py", "print(1)\n")),
        ("a deleted file", lambda: (t.root / P / "hooks/guard.py").unlink()),
        ("a mode change", lambda: (t.root / P / "skills/x/SKILL.md").chmod(0o755)),
    ]
    for what, change in rows:
        t.reset()
        change()
        k = mod.tree_key(str(t.root), fixed)
        check(k != k0, f"key: {what} changes it", k[:12])
    for what, change in rows[:1] + rows[10:11]:
        t.reset()
        change()
        rc, out, ran, _ = t.run()
        check(rc == 0 and ran == ALL and "already passed" not in out, f"key: after {what} the next run runs every unit",
              f"rc={rc} ran={ran} {out[-300:]}")
    t.reset()
    for what, extra in (("another python3 on the units' PATH", {"PATH": f"{shim}{os.pathsep}{os.environ['PATH']}"}),
                        ("another SIKSTACK_TEST_TIME_SCALE", {"SIKSTACK_TEST_TIME_SCALE": "0.5"})):
        k = mod.tree_key(str(t.root), mod.machine(dict(env, **extra)))
        check(k != k0, f"key: {what} changes it", k[:12])
    # a tool a unit branches on (a skip that prints ok passed without it): installing one, or the WebKit driver,
    # changes the key; a tool only the scan's names reach is found in a test helper and an area file alike
    tools = t.root.parent / "tools"
    tools.mkdir(exist_ok=True)
    wk = t.root.parent / "webkit"
    wk.mkdir(exist_ok=True)
    k_wk = mod.tree_key(str(t.root), mod.machine(dict(env, RS_WEBKIT_HOME=str(wk))))
    (wk / "ready").write_text("")
    k_ready = mod.tree_key(str(t.root), mod.machine(dict(env, RS_WEBKIT_HOME=str(wk))))
    check(k_ready != k_wk, "key: the WebKit driver installed at its home (the check's own webkitReady()) changes it",
          f"{k_wk[:12]} {k_ready[:12]}")
    for name, where in (("rs-sh-tool", "an area file's command -v"), ("rs-py-tool", "a test helper's shutil.which")):
        for f in tools.iterdir():
            f.unlink()
        (tools / name).write_text("#!/bin/sh\necho 1.0\n")
        (tools / name).chmod(0o755)
        k = mod.tree_key(str(t.root), mod.machine(dict(env, PATH=f"{tools}{os.pathsep}{os.environ['PATH']}")))
        check(k != k0, f"key: a tool {where} branches on, installed, changes it", k[:12])
    rc, out, ran, _ = t.run(PATH=f"{tools}{os.pathsep}{os.environ['PATH']}")
    check(rc == 0 and ran == ALL and "already passed" not in out,
          "key: after a tool a unit branches on is installed the next run runs every unit", f"rc={rc} ran={ran} {out[-300:]}")
    real = mod.platform.uname
    try:
        mod.platform.uname = lambda: real()._replace(system="Plan9", release="4", version="x", machine="mips")
        k = mod.tree_key(str(t.root), mod.machine(env))
    finally:
        mod.platform.uname = real
    check(k != k0 and (fixed.get("runner") or [None])[0] == sys.version, "key: another OS (uname) changes it; the runner's sys.version is in it",
          k[:12])
    session = dict(CLAUDE_PROJECT_DIR="/elsewhere", ANTHROPIC_BASE_URL="http://127.0.0.1:1")
    rc, out, ran, _ = t.run(**session)
    rc2, out2, ran2, _ = t.run("--no-cache", **session)
    check(ran == [] and rc2 == 0 and ran2 == ALL,
          "key: a session's CLAUDE_*/ANTHROPIC_* variables are not keyed, and no unit sees them",
          f"ran={ran}; --no-cache rc={rc2} ran={ran2} {out2[-300:]}")
    other = next((x for x in (shutil.which(f"python3.{v}") for v in range(9, 20)) if x and subprocess.run(
        [x, "-c", "import sys; print(sys.version)"], capture_output=True, text=True).stdout.strip() != sys.version), None)
    if other:
        rc, out, ran, _ = t.run(py=other)
        check(ran == ALL, f"key: the runner on another Python ({os.path.basename(other)}) runs every unit again",
              f"ran={ran} {out[-300:]}")


def store_cases(t, store):
    t.reset()
    wt = t.root.parent / "wt"
    g(t.root, "worktree", "add", "-q", "--detach", str(wt), t.base)
    rc, out, ran, _ = t.run(cwd=wt)
    check(ran == [] and "already passed" in out and os.path.realpath(store) in out,
          "a linked worktree of the same tree reads the main checkout's passes", f"ran={ran} {out[-400:]}")
    mod = load_runner(t.root / "plugins/sikstack/tests/run_smoke.py")
    code = ("import sys, importlib.util as u; s = u.spec_from_file_location('m', sys.argv[1]); m = u.module_from_spec(s); "
            "s.loader.exec_module(m); st = m.Store(sys.argv[2])\n"
            "for i in range(40): st.add('k-race', sys.argv[3] + str(i), 1.0)")
    race = t.root.parent / "race" / "results.json"
    ps = [subprocess.Popen([sys.executable, "-B", "-c", code, str(t.root / "plugins/sikstack/tests/run_smoke.py"),
                            str(race), w]) for w in ("a", "b", "c")]
    rcs = [p.wait(timeout=60) for p in ps]
    units = mod.Store(str(race)).load()["keys"].get("k-race", {}).get("units", {})
    check(rcs == [0, 0, 0] and len(units) == 120, "three writers at once keep every one of their 120 passes",
          f"rcs={rcs} kept={len(units)}")
    for bad_text, what in (("{not json", "a store that is not JSON"),
                           ('{"v": 1, "keys": {"x": {"units": "all"}}, "times": {}}', "a store of the wrong shape")):
        store.write_text(bad_text)
        rc, out, ran, _ = t.run()
        rc2, out2, ran2, _ = t.run()
        check(rc == 0 and ran == ALL and "unreadable" in out and ran2 == [],
              f"{what} reads as empty (every unit runs), then holds the new passes", f"ran={ran} then {ran2} {out[-300:]}")
    rc, out, ran, _ = t.run("--no-cache")
    check(rc == 0 and ran == ALL, "--no-cache runs every unit on a passed tree", f"ran={ran}")
    g(t.root, "worktree", "remove", "--force", str(wt))


def selection(t):
    P = "plugins/sikstack/"
    cases = [
        ("engine code", P + "scripts/workflow.py", ALL), ("a hook", P + "hooks/guard.py", ALL),
        ("a template", P + "templates/t.md", ALL), ("the release files", P + "CHANGELOG.md", ALL),
        ("smoke lib.sh", P + "tests/smoke/lib.sh", ALL), ("the runner", P + "tests/run_smoke.py", ALL),
        ("smoke.sh", P + "tests/smoke.sh", ALL),
        ("a test helper two area files use", P + "tests/shared_help.py", ALL),
        ("a plugin path in no class (fail closed)", P + "notes.txt", ALL),
        ("an area file (and the whole-plugin reader)", P + "tests/smoke/03-prose.sh", ["0", "0b", "0u", "20", "31"]),
        ("a test file one area file uses", P + "tests/tool_test.py", ["0", "0b", "0u", "30", "31"]),
        ("prose (a skill)", P + "skills/x/SKILL.md", ["0", "0b", "0u", "5-9", "20", "31"]),
        ("prose (the contract)", P + "contract.md", ["0", "0b", "0u", "5-9", "20", "31"]),
        ("a key path outside the plugin a unit names", ".github/workflows/publish-plugin.yml", ["0", "0b", "0u", "40"]),
    ]
    for what, rel, want in cases:
        t.reset()
        with open(t.root / rel, "a") as f:
            f.write("# changed\n")
        rc, out, _, _ = t.run("--list-units", "--since", t.base)
        got = listed(out)
        check(rc == 0 and got == want and f"{rel}: " in out, f"--since: {what} selects {' '.join(want)} and says why",
              f"rc={rc} got={got} {out[-500:]}")
    t.reset()
    with open(t.root / P / "skills/x/SKILL.md", "a") as f:
        f.write("# changed\n")
    rc, out, ran, _ = t.run("--since", t.base)
    rc2, out2, ran2, _ = t.run("--since", t.base)
    check(rc == 0 and ran == ["0", "0b", "0u", "5-9", "20", "31"] and "SELECTED SIKSTACK SMOKE TESTS PASSED (6 of 8 units)" in out
          and ran2 == [] and "already passed" in out2, "--since runs its selection, then finds it passed on that tree",
          f"rc={rc} ran={ran} then {ran2} {out[-400:]}")
    parts = [listed(t.run("--list-units", "--since", t.base, "--shard", f"{i}/2")[1]) for i in (1, 2)]
    check(all(parts) and sorted(parts[0] + parts[1], key=ALL.index) == ["0", "0b", "0u", "5-9", "20", "31"],
          "--since with --shard deals the selection into the shards", f"{parts}")
    t.reset()
    with open(t.root / ".github/workflows/publish-plugin.yml", "a") as f:
        f.write("# changed\n")
    rc, out, ran, _ = t.run("--since", t.base, "--shard", "8/8")
    check(rc == 0 and ran == [] and "nothing to run (shard 8/8)" in out,
          "--since with --shard: a shard the selection leaves empty runs nothing, exit 0", f"rc={rc} {out[-300:]}")
    t.reset()
    with open(t.root / "web/app.ts", "a") as f:
        f.write("// changed\n")
    rc, out, ran, _ = t.run("--since", t.base)
    check(rc == 0 and ran == [] and "smoke: selected 0 of 8 units: nothing to run" in out and "outside the key paths" in out,
          "--since: a change outside the key paths runs nothing and says so", f"rc={rc} ran={ran} {out[-300:]}")
    t.reset()
    (t.root / P / "tests/smoke/06-new.sh").write_text(block("99z"))
    rc, out, _, _ = t.run("--list-units", "--shard", "2/2")
    rc1, out1, _, _ = t.run("--list-units", "--shard", "1/2")
    shown = "99z" in listed(out) + listed(out1)
    rc, out, ran, _ = t.run()
    rc2, out2, _, _ = t.run("--list-units", "--since", t.base)
    alone = g(t.root, "status", "--porcelain") == "?? plugins/sikstack/tests/smoke/06-new.sh\n" \
        and "99z" not in (t.root / P / "tests/run_smoke.py").read_text()
    check(shown and "99z" in ran and "tests/smoke/06-new.sh: area file -> 99z" in out2 and alone,
          "a new area file's test is listed, scheduled, run and selected with no WEIGHTS entry or other edit",
          f"listed={shown} alone={alone} ran={ran} {out2[-300:]}")


def isolation(t):
    """Each unit starts in a folder of its own with no workspace above it and no SIKSTACK_ROOT; bytecode a run writes
    inside the plugin fails it."""
    P = "plugins/sikstack/"
    t.reset()
    ws = t.root.parent / ".sikstack"  # the toy checkout now sits under a workspace, as a phase worktree does
    ws.mkdir()
    (t.root / P / "tests/smoke/06-engine.sh").write_text(block(
        "98z", '_o=$(python3 -B -c "import sys; sys.path.insert(0, sys.argv[1]); import wf_store" "$RS_ENGINE" 2>&1) '
               '|| bad "the engine in-process: $_o"\n'))
    seen = dict(RS_ENGINE=str(PLUGIN / "scripts"), SIKSTACK_ROOT=str(t.root.parent))
    rc, out, _, _ = t.run(**seen)
    ran = "98z" in t.log.read_text().split()
    check(rc == 1 and ran and "FAIL: the engine in-process: no sikstack workspace found from" in out,
          "a unit importing the engine in-process finds no workspace from a checkout under one, SIKSTACK_ROOT set",
          f"rc={rc} ran={ran} {out[-600:]}")
    p = subprocess.run(["bash", str(t.root / P / "tests/smoke.sh"), "98z"], cwd=t.root, capture_output=True, text=True,
                       env=env_for(t.log, **seen), timeout=120)
    check(p.returncode == 1 and "FAIL: the engine in-process: no sikstack workspace found from" in p.stdout,
          "smoke.sh alone agrees: the same unit finds no workspace", f"rc={p.returncode} {(p.stdout + p.stderr)[-600:]}")
    ws.rmdir()
    t.reset()
    # -I drops PYTHONPYCACHEPREFIX; the flag is set too because macOS's own python3 writes no bytecode by default
    (t.root / P / "tests/smoke/06-pyc.sh").write_text(block("97z", (
        'python3 -I -c "import sys; sys.dont_write_bytecode = False; sys.path.insert(0, sys.argv[1]); import guard" '
        '"$PLUGIN/hooks"\n')))
    store = t.root / g(t.root, "rev-parse", "--git-common-dir").strip() / "sikstack-smoke" / "results.json"
    leaked = t.root / P / "hooks/__pycache__"
    old = t.root / P / "scripts/__pycache__/workflow.cpython-00.pyc"  # a developer's own leftover, there before the run
    # smoke.sh alone (or an interrupted run) leaves the unit's own bytecode there first; CI's checkout never has it
    subprocess.run(["bash", str(t.root / P / "tests/smoke.sh"), "97z"], cwd=t.root, capture_output=True, text=True,
                   env=env_for(t.log), timeout=120)
    first = leaked.is_dir()
    stray = t.root / P / "hooks/old guard.pyc"
    inside = lambda: {str(p) for p in (t.root / P).rglob("*")}
    for what, paths in (("the leaking unit's own bytecode, left by smoke.sh alone", [leaked]),
                        ("a developer's own bytecode", [stray, old.parent])):
        if old.parent in paths:
            old.parent.mkdir(exist_ok=True)
            old.write_text("")
            stray.write_text("")
        held, there = store.read_bytes(), inside()
        rc, out, ran, _ = t.run()
        named = "".join(f"\n  {p}" for p in paths) + "\n"
        check(first and rc == 2 and ran == [] and "logs in" not in out and named in out and "run directly" in out
              and inside() == there and store.read_bytes() == held,
              f"with {what} inside the plugin before the run, the run refuses before any unit, names it and deletes "
              "nothing", f"left_by_smoke_sh={first} rc={rc} ran={ran} {out[-500:]}")
        command = out.rstrip("\n").split("\n")[-1]
        subprocess.run(["bash", "-c", command], cwd=t.root, capture_output=True, text=True, timeout=60)
        kept = {x for x in there if not any(f"{x}/".startswith(f"{p}/") for p in paths)}
        check("rm " not in command and inside() == kept,
              f"the refusal's last line, run as printed, removes {what} and nothing else",
              f"command={command} differs={sorted(inside() ^ kept)}")
    runs = [t.run() + ("97z" in t.log.read_text().split(), leaked.exists()) for _ in range(2)]
    fail = f"FAIL: bytecode inside the plugin: {leaked}\n"
    check(all(rc == 1 and ran and fail in out and not left for rc, out, _, _, ran, left in runs),
          "once the leftovers are removed, a unit whose `python3 -I` child writes bytecode inside the plugin fails the "
          "run naming it, removed and written again on the rerun",
          f"{[(rc, ran, left, out[-500:]) for rc, out, _, _, ran, left in runs]}")
    t.reset()
    old.parent.mkdir(exist_ok=True)
    old.write_text("")
    rc, out, ran, _ = t.run()
    check(rc == 0 and ran == [] and "nothing to run" in out and "run_smoke:" not in out and old.is_file(),
          "a run with nothing to run (all passed under its key) neither refuses nor touches bytecode there",
          f"rc={rc} ran={ran} old={old.is_file()} {out[-400:]}")
    shutil.rmtree(old.parent, ignore_errors=True)


def main():
    tmp = Path(tempfile.mkdtemp(prefix="rst-"))
    try:
        (tmp / "repo").mkdir()
        t = Toy(tmp / "repo")
        store = repeat(t)
        rerun(t, store)
        matrix(t)
        store_cases(t, store)
        selection(t)
        isolation(t)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"run_smoke_test: {len(FAILS)} failed" if FAILS else "run_smoke_test: all passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
