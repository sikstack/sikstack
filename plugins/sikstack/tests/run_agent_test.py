#!/usr/bin/env python3
"""`sikstack-adapter run-agent` on toy repos, against a fake `agy` and a fake `claude` first on PATH: what a reader's
clone holds and lacks (at a head, and of the working tree), the repos it can be made of, what the tool is told and
given, a finished file and its probes handed over (and kept by keep-read) or, for every way a run cannot work, one reason= line naming the model and
nothing at --out; a design agent in its real folder; the time limit, SIGTERM and a normal end each leaving no child and
no folder, and the user's own process alone; a finished file kept whatever lies beside it; the cross-reviewer's tools
from both adapters, its fallback and its skips. Each check prints PASS or FAIL; the exit is 1 when any failed. Run by
smoke.sh's Test 114, or alone:

    python3 plugins/sikstack/tests/run_agent_test.py [<plugin folder>]

No real agy or claude runs: each case has its own home, PATH and temp folder."""
from __future__ import annotations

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
PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]).resolve()
CC, AG = (PLUGIN / "adapters" / h / "adapter.py" for h in ("claude_code", "antigravity"))
NOBC = {} if os.environ.get("PYTHONPYCACHEPREFIX") else {"PYTHONDONTWRITEBYTECODE": "1"}
FAILS = []

# Both fakes: what they do is in ~/fake.json (the run's environment holds nothing of the caller's but the home), what
# they saw goes to ~/seen.json.
FAKE = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys, time
home = os.environ["HOME"]
conf = json.load(open(home + "/fake.json"))
tool, argv = os.path.basename(sys.argv[0]), sys.argv[1:]
if tool == "agy" and argv[:1] == ["usage"]:
    if conf.get("usage_fail"):
        sys.exit(conf["usage_fail"])
    b = lambda i, v: {"id": i, **({"reset_time": "2026-01-01T00:00:00Z"} if v is None else {"remaining_fraction": v})}
    q = conf["quota"]
    print(json.dumps({"command": {"data": {"groups": [{"buckets": [b(k + "-weekly", 1), b(k + "-5h", q[k])]} for k in q]}}}))
    sys.exit(0)
if tool == "agy" and argv[:1] == ["models"]:
    print("Fetching available models...")
    print("\n".join(m + "\tA name" for m in conf["models"]))
    sys.exit(0)
if tool == "claude" and argv[:2] == ["auth", "status"]:
    sys.exit(0 if conf["claude"] else 1)
sent = sys.stdin.read()
text = json.loads(sent)["message"]["content"] if tool == "agy" else sent
out = re.search(r"one file, `(.+?)`", text).group(1)
git = lambda *a: subprocess.run(["git", "-C", "repo", *a], stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout.decode()
seen = {"tool": tool, "argv": argv, "cwd": os.getcwd(), "env": sorted(os.environ), "text": text, "out": out, "git": {}}
if os.path.isdir("repo"):
    seen["git"] = {"head": git("rev-parse", "HEAD").strip(), "remote": git("remote", "-v"), "status": git("status", "--short"),
                   "stash": git("stash", "list"), "main": git("rev-parse", "origin/main").strip()}
    seen["tree"] = {os.path.relpath(os.path.join(d, f), "repo"): open(os.path.join(d, f)).read()
                    for d, _, fs in os.walk("repo") if "/.git" not in d for f in fs}
if os.path.isfile(out):
    seen["before"] = open(out).read()
json.dump(seen, open(home + "/seen.json", "w"))
open(home + "/runs", "a").write(tool + "\n")
mode = conf["mode"]
def end(rc=0, **kw):
    if tool == "claude":
        print(json.dumps({"is_error": rc != 0, "result": kw.get("error", ""), "num_turns": kw.get("num_turns", 5),
                          "total_cost_usd": 0.5, "usage": {"input_tokens": 7}, "modelUsage": {"claude-opus-5-6": {}}}))
    else:
        print(json.dumps({"event": "result", "result": {"status": "ERROR" if rc else "SUCCESS", "response": "", **kw, **conf.get("ended", {}),
                          "usage": {"input_tokens": 11, "output_tokens": 3}}}))
    sys.exit(rc)
def write(last="**END OF FILE**\n"):
    os.makedirs(os.path.dirname(out) + "/repro/.git", exist_ok=True)
    open(os.path.dirname(out) + "/repro/C01.py", "w").write("raise SystemExit(1)\n")
    open(os.path.dirname(out) + "/repro/.git/HEAD", "w").write("x")
    open(out, "w").write("# Findings\n\n### C01 by " + tool + "\n\n" + last)
def child():  # the groups of two tools' shells, each a session of its own, as both real tools give theirs
    p = subprocess.Popen(["sh", "-c", "sleep 300 & wait"], start_new_session=True)
    # one that puts a server in the background and returns: its parent is gone before any look
    q = subprocess.run(["sh", "-c", "python3 -c 'import time; time.sleep(300)' >/dev/null 2>&1 & echo $!"],
                       start_new_session=True, stdout=subprocess.PIPE)
    time.sleep(3)  # the first is seen by the runner's look, every 2 s, at least once
    return [p.pid, os.getpgid(int(q.stdout))]
if conf.get("only") not in (None, tool):
    mode = "ok"
if mode == "ok":
    write()
    end(denied_actions=[{"action": "read_file"}])
if mode == "design":
    open("page.html", "a").write("<button>")
    write()
    end()
if mode == "untidy":  # closed folders in closed folders, a probe nobody can read, its own stdout gone
    write()
    os.makedirs("a/b/c")
    os.chmod("a/b", 0)
    os.chmod("a", 0)
    open(os.path.dirname(out) + "/repro/locked", "w").close()
    os.chmod(os.path.dirname(out) + "/repro/locked", 0)
    os.unlink("stdout")
    end()
if mode == "no-file":
    end(response="I could not read it", denied_actions=[{"action": "read_file"}])
if mode == "no-end-line":
    write(last="cut he")
    end()
if mode == "refused":
    end(1, error="invalid model selection: not recognized as a known model", num_turns=0)
if mode == "limit":
    end(1, error="You've hit your weekly limit", num_turns=1)
if mode == "quota-cut":
    write(last="cut he")
    conf["quota"] = {"gemini": 0, "3p": 0}
    json.dump(conf, open(home + "/fake.json", "w"))
    end(1, error="503 upstream")
if mode == "leaves-child":
    json.dump(child(), open(home + "/child", "w"))
    write()
    end()
if mode == "done-then-hangs":  # a finished file, then a server it started keeps the turn open
    write()
    time.sleep(300)
if mode == "hang":
    write(last="cut he")
    json.dump(child(), open(home + "/child", "w"))
    time.sleep(300)
'''
MODELS = ["gemini-4-neon-high", "gemini-4-neon-low", "gemini-4-carbon-high", "gemini-helium-high", "gemini-pro-orchestrator-neon",
          "claude-opus-5-5-high", "claude-opus-5-10-high", "claude-opus-5-6-high", "claude-sonnet-5-5-high"]


def check(name, ok, detail=""):
    print(("PASS: " if ok else "FAIL: ") + name + ("" if ok else f"\n  {detail}"))
    if not ok:
        FAILS.append(name)


def sh(*cmd, cwd=None):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, check=True, stdout=subprocess.PIPE, env=env).stdout.decode()


def put(root: Path, files: dict):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


class Desk:
    """A home, a PATH and a temp folder of a case's own, and a toy repo that tracks a .sikstack/ and an .env."""

    def __init__(self, base: Path, name: str, **conf):
        self.root = base / name
        self.home, self.bin, self.tmp, self.outs = (self.root / d for d in ("home", "bin", "tmp", "outs"))
        for d in (self.home, self.bin, self.tmp, self.outs):
            d.mkdir(parents=True)
        for t in ("git", "ps", "sh", "sleep"):
            (self.bin / t).symlink_to(shutil.which(t))
        put(self.bin, {"python3": f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', "agy": FAKE, "claude": FAKE})
        for t in ("python3", "agy", "claude"):
            (self.bin / t).chmod(0o755)
        self.conf(**{"mode": "ok", "quota": {"gemini": 0.5, "3p": 0.5}, "claude": True, "models": MODELS, **conf})
        put(self.root, {"brief.md": "Read it."})
        self.n = 0

    def conf(self, **kw):
        at = self.home / "fake.json"
        old = json.loads(at.read_text()) if at.exists() else {}
        at.write_text(json.dumps({**old, **kw}))

    def repo(self) -> Path:
        r = self.root / "repo"
        r.mkdir()
        sh("git", "init", "-q", cwd=r)
        for k, v in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false")):
            sh("git", "config", k, v, cwd=r)
        put(r, {"a.py": "one\n", "gone.py": "x\n", "d/f.py": "x\n", ".sikstack/plan.md": "secret plan\n", ".env": "KEY=1\n",
                "web/.env.local": "KEY=2\n", ".gitignore": "*.log\n.secret/\n"})
        sh("git", "add", "-A", "-f", cwd=r)
        sh("git", "commit", "-qm", f"one, {self.root.name}", cwd=r)  # no two desks share a sha
        self.first = sh("git", "rev-parse", "HEAD", cwd=r).strip()
        sh("git", "update-ref", "refs/remotes/origin/main", self.first, cwd=r)
        sh("git", "checkout", "-q", "--detach", cwd=r)  # a commit no branch holds, as a linked worktree may give
        put(r, {"a.py": "two\n"})
        sh("git", "commit", "-qam", "two", cwd=r)
        self.head = sh("git", "rev-parse", "HEAD", cwd=r).strip()
        put(r, {"a.py": "stashed\n"})
        sh("git", "stash", "-q", cwd=r)
        sh("git", "remote", "add", "origin", "https://example.invalid/x.git", cwd=r)
        return r

    def out(self, name="code-read-abc1234.md") -> Path:
        self.n += 1
        d = self.tmp / f"sikstack-read-{self.n}"
        d.mkdir()
        return d / name

    def start(self, *argv, adapter=CC, **env):
        full = {"HOME": str(self.home), "PATH": f"{self.bin}{os.pathsep}/usr/bin{os.pathsep}/bin", "TMPDIR": str(self.tmp),
                "MY_API_KEY": "k", "CLAUDECODE": "1", "SIKSTACK_HARNESS": "claude_code", "SIKSTACK_LOCAL": str(self.home / "local"),
                "GIT_CONFIG_GLOBAL": os.devnull, **NOBC, **env}
        return subprocess.Popen([sys.executable, str(adapter), "run-agent", *map(str, argv)], cwd=str(self.root), env=full,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def run(self, *argv, **kw):
        p = self.start(*argv, **kw)
        text = p.communicate(timeout=120)[0]
        return p.returncode, text.strip()

    def seen(self) -> dict:
        return json.loads((self.home / "seen.json").read_text())

    def runs(self) -> list:
        at = self.home / "runs"
        return at.read_text().split() if at.exists() else []

    def left(self) -> list:
        return [p.name for p in self.tmp.glob("sikstack-run-*")]


def alive(groups: list) -> list:
    """Those of the process groups that hold a live process."""
    out = subprocess.run(["ps", "-A", "-o", "pgid=,stat="], stdout=subprocess.PIPE).stdout.decode()
    live = {int(r.split()[0]) for r in out.splitlines() if len(r.split()) > 1 and not r.split()[1].startswith("Z")}
    return [g for g in groups if g in live]


def reads(base):
    d = Desk(base, "read")
    repo, out, known = d.repo(), d.out(), d.root / "KNOWN.md"
    put(d.root, {"KNOWN.md": "known\n", "brief.md": f"repo {repo} base {d.first} head {d.head}. Output: {out}. Known: {known}."})
    before = sh("git", "for-each-ref", cwd=repo) + sh("git", "status", "--short", cwd=repo)
    rc, said = d.run("sikstack:code-reader", "--model", "helium", "--brief", d.root / "brief.md", "--file", known, "--out", out,
                     "--repo", repo, "--head", d.head)
    lines = said.splitlines()
    check("a read: exit 0, done= and one usage= line naming the tool and the model", rc == 0 and lines[:1] == [f"done={out}"]
          and len(lines) == 2 and lines[1].startswith("usage=tool=agy model=gemini-helium-high ") and "output_tokens=3" in lines[1], said)
    if rc != 0:
        return
    s = d.seen()
    check("the file is handed over without its end line, the probe without a .git, and nothing else",
          out.read_text() == "# Findings\n\n### C01 by agy\n" and sorted(p.relative_to(out.parent).as_posix() for p in out.parent.rglob("*"))
          == [out.name, "repro", "repro/C01.py"], list(out.parent.rglob("*")))
    check("the clone: at the head, clean, no remote, no stash, a base only a remote branch holds, and neither .sikstack/ nor .env*",
          s["git"] == {"head": d.head, "remote": "", "status": "", "stash": "", "main": d.first}
          and sorted(s["tree"]) == [".gitignore", "a.py", "d/f.py", "gone.py"] and s["tree"]["a.py"] == "two\n", (s["git"], s.get("tree")))
    a = s["argv"]
    check("agy runs headless in auto mode, in its sandbox, with no server and the limit, and no settings or rules of ours",
          a[a.index("--mode") + 1] == "auto" and "--sandbox" in a and "--no-server" in a and a[a.index("--print-timeout") + 1] == "3600s"
          and not [x for x in a if "settings" in x or "skip-permissions" in x], a)
    check("the environment is small: the home, no key, no harness of the caller's", "HOME" in s["env"] and not
          {"MY_API_KEY", "CLAUDECODE", "SIKSTACK_HARNESS"} & set(s["env"]), s["env"])
    run = Path(s["cwd"])
    check("the page is the agent's, its plugin paths in the run's folder; the brief's paths are the clone's, the file's and the copy's",
          "first hostile reader" in s["text"] and "CLAUDE_PLUGIN_ROOT" not in s["text"] and f"{run}/plugin/skills/do-whole-phase" in s["text"]
          and f"repo {run}/repo base" in s["text"] and f"Output: {run}/out/{out.name}." in s["text"]
          and f"Known: {run}/in/KNOWN.md." in s["text"] and "name: code-reader" not in s["text"], s["text"][-900:])
    check("the repo is unchanged and the run's folder gone", d.left() == [] and before == sh("git", "for-each-ref", cwd=repo)
          + sh("git", "status", "--short", cwd=repo), d.left())
    again = d.run("code-reader", "--model", "helium", "--brief", d.root / "brief.md", "--out", out, "--repo", repo, "--head", d.head)
    check("a file already at --out is never written over", again[0] == 1 and again[1].startswith("reason=usage") and "C01" in out.read_text(), again)
    (d.root / "phase").mkdir()
    kept = subprocess.run([sys.executable, str(CC), "keep-read", str(out), str(d.root / "phase")], stdout=subprocess.PIPE, text=True,
                          env={**os.environ, "TMPDIR": str(d.tmp), **NOBC}).stdout
    check("keep-read takes the file and its probe and empties the folder", "probes=1" in kept and "folder=deleted" in kept, kept)

    put(repo, {"a.py": "three\n", "new/u.py": "u\n", "x.log": "ignored\n", ".env.new": "K\n", "staged.py": "s\n", ".secret/k": "k\n"})
    (repo / "gone.py").unlink()
    shutil.rmtree(repo / "d")
    put(repo, {"d": "a file now\n"})
    sh("git", "add", "staged.py", cwd=repo)
    os.symlink("a.py", repo / "link")
    before = sh("git", "status", "--short", cwd=repo)
    rc, said = d.run("code-reader", "--model", "sonnet", "--brief", d.root / "brief.md", "--out", d.out(), "--repo", repo, "--working-tree")
    s = d.seen()
    check("the working tree: edited, deleted, staged and untracked files as they are, none that git ignores, no .env*",
          rc == 0 and s["git"]["head"] == d.head and s["tree"] == {".gitignore": "*.log\n.secret/\n", "a.py": "three\n", "d": "a file now\n",
          "link": "three\n", "new/u.py": "u\n", "staged.py": "s\n"} and sh("git", "status", "--short", cwd=repo) == before, (said, s["tree"]))
    check("sonnet runs on agy too, at its newest id", "claude-sonnet-5-5-high" in s["argv"], s["argv"])
    shared = d.root / "shared"  # the machine's shared engine: no agents, no skills
    for part in ("scripts", "templates", "adapters"):
        shutil.copytree(str(PLUGIN / part), str(shared / part), ignore=shutil.ignore_patterns("__pycache__"))
    rc, said = d.run("code-reader", "--model", "helium", "--brief", d.root / "brief.md", "--out", d.out(), "--repo", repo, "--head", d.head,
                     adapter=shared / "adapters" / "claude_code" / "adapter.py", SIKSTACK_HARNESS_ROOT=str(PLUGIN))
    check("from the shared engine the pages come from the calling harness's own plugin", rc == 0 and "first hostile reader" in d.seen()["text"], said)


def clones(base):
    """The repos git works in and a plain fetch of every ref does not."""
    d = Desk(base, "clones")
    plain = d.repo()

    def read(repo, brief="Read it."):
        put(d.root, {"brief.md": brief})
        return d.run("code-reader", "--model", "helium", "--brief", d.root / "brief.md", "--out", d.out(), "--repo", repo, "--head", "HEAD")

    for key in ("uploadpack.allowFilter", "uploadpack.allowAnySHA1InWant"):
        sh("git", "config", key, "true", cwd=plain)
    for kind in ("blob:none", "tree:0"):
        part = d.root / kind[:4]
        sh("git", "-c", "advice.detachedHead=false", "clone", "-q", f"--filter={kind}", plain.as_uri(), part)
        sh("git", "config", "remote.origin.url", "file:///gone", cwd=part)
        rc, said = read(part)
        check(f"a partial clone ({kind}) whose remote is gone: one line, the git step and the remote", rc == 1
              and said.startswith("reason=error gemini-helium-high: git fetch: ") and "'/gone'" in said and len(said.splitlines()) == 1, said)
        sh("git", "config", "remote.origin.url", plain.as_uri(), cwd=part)
        rc, said = read(part)
        check(f"a partial clone ({kind}) is read whole", rc == 0 and d.seen()["git"]["head"] == d.head and d.seen()["tree"]["a.py"] == "two\n", said)
    sha256 = d.root / "sha256"
    sh("git", "init", "-q", "--object-format=sha256", sha256)
    put(sha256, {"a.py": "one\n"})
    sh("git", "add", "-A", cwd=sha256)
    sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "one", cwd=sha256)
    rc, said = read(sha256)
    check("a sha256 repo is read", rc == 0 and len(d.seen()["git"]["head"]) == 64, said)
    # refs as a fetch may pack them
    (plain / ".git" / "packed-refs").write_text("".join(f"{sha} refs/remotes/origin/{name}\n" for sha, name in (
        (d.head, "Feat/x"), (d.first, "feat"), ("1" * 40, "lost"))))
    rc, said = read(plain)
    check("a ref whose commit is missing, and two that a Mac's disk cannot hold side by side, stop no read; the base is there", rc == 0
          and d.seen()["git"]["main"] == d.first, said)
    rc, said = read(plain, "base origin/lost.")
    check("... but a base the brief names must be there", rc == 1 and said.startswith("reason=error gemini-helium-high: git fetch: ")
          and "1" * 40 in said, said)


def designs(base):
    d = Desk(base, "design", mode="design")
    folder, slice_ = d.root / "web" / "design", d.root / "slice"
    put(folder, {"page.html": "<h1>"})
    put(slice_, {"draft.md": "the first pass\n", "brief.md": "add a button"})
    out = slice_ / "draft.md"
    args = ("--brief", d.root / "brief.md", "--cwd", folder)
    rc, said = d.run("sikstack:design-drafter", "--model", "neon", "--out", out, *args)
    s = d.seen()
    check("a drafter works in the real folder, outside agy's sandbox, from the draft that is there", rc == 0 and s["cwd"] == str(folder)
          and "--sandbox" not in s["argv"] and s["argv"][-1] == str(slice_) and s["before"] == "the first pass\n"
          and (folder / "page.html").read_text() == "<h1><button>" and "C01 by agy" in out.read_text() and d.left() == [], (said, s))
    d.conf(mode="no-end-line")
    rc, said = d.run("design-critic", "--model", "helium", "--out", out, *args)
    check("a critic with no finished file: one reason= line, the file that was there kept, and no earlier text given",
          rc == 1 and said.startswith("reason=unfinished gemini-helium-high: ") and "C01 by agy" in out.read_text()
          and "before" not in d.seen(), said)


def failures(base):
    d = Desk(base, "fail")
    repo = d.repo()

    def fails(name, starts, *more, agent="code-reader", model="helium", says="", ran=0, **conf):
        old = (d.home / "fake.json").read_text()
        d.conf(**conf)
        (d.home / "runs").unlink() if (d.home / "runs").exists() else None
        out = d.out()
        at = ("--cwd", repo) if agent.startswith("design") else ("--repo", repo, "--head", d.head)
        rc, said = d.run(agent, "--model", model, "--brief", d.root / "brief.md", "--out", out, *at, *more)
        check(f"{name}: exit 1, one reason= line, nothing at --out, nothing left, {ran} run(s)", rc == 1 and said.startswith("reason=" + starts)
              and says in said and len(said.splitlines()) == 1 and not list(out.parent.iterdir()) and d.left() == [] and len(d.runs()) == ran, said)
        (d.home / "fake.json").write_text(old)
        return said

    fails("signed out", "signed-out helium: ", usage_fail="Error: Please sign in to view account usage.")
    fails("the quota cannot be read", "quota-unreadable neon: ", model="neon", agent="design-critic", usage_fail="no route to host")
    fails("out of quota", "no-quota neon: ", model="neon", agent="design-drafter", quota={"gemini": 0, "3p": 1}, says="gemini-5h")
    fails("out of quota, the fraction left out", "no-quota opus: ", model="opus", quota={"gemini": 1, "3p": None}, says="back at 2026-01-01")
    fails("a model agy does not list at that effort", "model-refused neon: ", "--effort", "max", model="neon")
    fails("a model agy lists and refuses", "model-refused gemini-helium-high: ", mode="refused", ran=1)
    fails("a run that wrote no file, though agy says SUCCESS", "unfinished gemini-helium-high: ", mode="no-file", says="refused: read_file", ran=1)
    fails("a file cut before its end line", "unfinished gemini-helium-high: ", mode="no-end-line", ran=1)
    for finished, reason in (("print_timeout", "timeout"), ("interrupted", "cut")):
        fails(f"a run agy ended itself ({finished}), its status SUCCESS", f"{reason} gemini-helium-high: ", mode="no-file",
              ended={"finished_reason": finished}, ran=1)
    fails("a run the quota cut off", "no-quota gemini-helium-high: the run was cut off", mode="quota-cut", ran=1)
    fails("a head that is no commit", "usage gemini-helium-high: ", "--head", "0" * 40, says="holds no commit 000")
    said = fails("a model that is not one of ours", "usage fable: ", model="fable")
    check("... and its line offers neither fable nor carbon", "helium, neon, sonnet or opus" in said and "carbon" not in said, said)
    rc, said = d.run("code-reader", "--model", "carbon", "--brief", d.root / "brief.md", "--out", d.out(), "--repo", repo, "--head", d.head)
    check("carbon runs when it is named", rc == 0 and "model=gemini-4-carbon-high" in said, said)
    rc, said = d.run("code-reader", "--model", "opus", "--brief", d.root / "brief.md", "--out", d.out(), "--repo", repo, "--head", d.head)
    check("the newest version agy lists is taken (5.10 over 5.6 and 5.5)", rc == 0 and "model=claude-opus-5-10-high" in said, said)
    (d.bin / "agy").rename(d.bin / "agy-off")
    fails("agy is not installed", "tool-missing helium: ")
    fails_env = d.run("code-reader", "--model", "helium", "--brief", d.root / "brief.md", "--out", d.out(), "--repo", repo, "--head", d.head,
                      adapter=AG, ANTIGRAVITY_AGENT="1")
    check("inside Antigravity's sandbox, where the home is not there: run it outside, never `not installed`", fails_env[0] == 1
          and fails_env[1].startswith("reason=sandboxed") and "outside it" in fails_env[1], fails_env)
    if os.geteuid():  # root reads every folder
        closed = d.home / "tools"  # where agy is installed, under the home, refused by the sandbox
        closed.mkdir(mode=0o000)
        try:
            shut = d.run("code-reader", "--model", "helium", "--brief", d.root / "brief.md", "--out", d.out(), "--repo", repo, "--head",
                         d.head, PATH=f"{d.bin}{os.pathsep}{closed}{os.pathsep}/usr/bin{os.pathsep}/bin")
        finally:
            closed.chmod(0o700)
        check("a folder on PATH under the home that cannot be read is a sandbox too", shut[0] == 1 and shut[1].startswith("reason=sandboxed"), shut)


def ends(base):
    def begin(name, mode, *more):
        d = Desk(base, name, mode=mode)
        repo, out = d.repo(), d.out()
        return d, out, d.start("code-reader", "--model", "helium", "--brief", d.root / "brief.md", "--out", out, "--repo", repo,
                               "--head", d.head, *more)
    limited = begin("limit", "hang", "--timeout", "0.05")
    held = begin("held", "done-then-hangs", "--timeout", "0.05")
    stopped = begin("stopped", "hang")
    normal = begin("normal", "leaves-child")
    until = time.monotonic() + 60
    while not (stopped[0].home / "child").exists() and time.monotonic() < until:
        time.sleep(0.1)
    groups, folders = json.loads((stopped[0].home / "child").read_text()), stopped[0].left()
    was = alive(groups) == groups and len(folders) == 1
    # the user's own, started in the run's folder and naming its mark
    own = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)", f"SIKSTACK_RUN={folders[0]}"],
                           cwd=str(stopped[0].tmp / folders[0]))
    stopped[2].send_signal(signal.SIGTERM)
    for (d, out, p), name, starts in ((stopped, "SIGTERM", "reason=stopped gemini-helium-high: "),
                                      (limited, "the time limit", "reason=timeout gemini-helium-high: ")):
        said = p.communicate(timeout=60)[0].strip()
        groups = json.loads((d.home / "child").read_text())
        check(f"{name}: one reason= line, the tool's own children gone, the one with no parent too, the folder gone, nothing at --out", p.returncode == 1 and was
              and said.startswith(starts) and len(said.splitlines()) == 1 and not alive(groups) and d.left() == []
              and not list(out.parent.iterdir()), (was, said, alive(groups), d.left()))
        if d is stopped[0]:
            check("... and a process of the user's own, in the run's folder and with the run's mark as an argument, still runs",
                  own.poll() is None)
            own.kill()
            own.wait()
    d, out, p = held
    said = p.communicate(timeout=60)[0]
    check("a finished file counts though the run then hung to its limit", p.returncode == 0 and "C01 by agy" in out.read_text() and d.left() == [], said)
    d, out, p = normal
    said = p.communicate(timeout=60)[0]
    check("a run that ends well leaves no child of its own either", p.returncode == 0 and out.is_file()
          and not alive(json.loads((d.home / "child").read_text())), said)
    d = Desk(base, "untidy", mode="untidy")
    repo, out, mine = d.repo(), d.out(), d.root / "mine.py"
    mine.write_text("mine\n")
    (out.parent / "repro").mkdir()
    (out.parent / "repro" / "C01.py").symlink_to(mine)
    rc, said = d.run("code-reader", "--model", "helium", "--brief", d.root / "brief.md", "--out", out, "--repo", repo, "--head", d.head)
    missed = "repro/C01.py" + (", repro/locked" if os.geteuid() else "")  # root reads every file
    check("a finished file is handed over whatever lies beside it, one line names each probe that was not, no link is written "
          "through, and the folder is gone", rc == 0 and "C01 by agy" in out.read_text() and mine.read_text() == "mine\n"
          and said.splitlines()[0] == f"done={out}" and said.splitlines()[2:] == [f"not-copied={missed}"] and d.left() == [], (said, d.left()))


def crosses(base):
    d = Desk(base, "cross")
    repo = d.repo()

    def cross(adapter, **conf):
        d.conf(**{"mode": "ok", "only": None, "quota": {"gemini": 1, "3p": 1}, "claude": True, "usage_fail": None, **conf})
        out = d.out("code-read-abc1234-cross.md")
        (d.home / "runs").unlink() if (d.home / "runs").exists() else None
        checked = d.run("cross-reviewer", "--check", adapter=adapter)
        none = d.runs()
        rc, said = d.run("sikstack:cross-reviewer", "--brief", d.root / "brief.md", "--out", out, "--repo", repo, "--head", d.head, adapter=adapter)
        check("... --check spends no run and exits 0", checked[0] == 0 and none == [], checked)
        return rc, said, out.read_text() if out.exists() else None, checked[1], d.runs()

    rc, said, text, checked, runs = cross(CC)
    check("from Claude Code: agy's Neon, by the cross-review's page", rc == 0 and "tool=agy model=gemini-4-neon-high" in said and "by agy" in text
          and checked == "cross=ready with=agy gemini-4-neon-high" and "A plan" in d.seen()["text"] and "other provider" in d.seen()["text"], said)
    rc, said, text, checked, runs = cross(AG)
    check("from Antigravity, inside a Claude Code session too: agy's newest Opus", rc == 0 and "tool=agy model=claude-opus-5-10-high" in said
          and runs == ["agy"] and checked == "cross=ready with=agy claude-opus-5-10-high", (said, checked))
    rc, said, text, checked, runs = cross(AG, quota={"gemini": 1, "3p": 0})
    a = d.seen()["argv"]
    check("its Claude quota used up: Claude Code's Opus at high effort, and the same kind of file", rc == 0 and "tool=claude model=claude-opus-5-6" in said
          and "cost_usd=0.5" in said and text == "# Findings\n\n### C01 by claude\n" and runs == ["claude"] and checked == "cross=ready with=claude opus"
          and a[:5] == ["-p", "--model", "opus", "--effort", "high"] and "CLAUDECODE" not in d.seen()["env"], (said, a))
    rc, said, text, checked, runs = cross(AG, mode="quota-cut", only="agy")
    check("agy's quota cut the run off: Claude Code's Opus from a fresh clone", rc == 0 and "tool=claude" in said and runs == ["agy", "claude"], said)
    rc, said, text, checked, runs = cross(AG, models=["gemini-helium-high"])
    check("agy does not serve Opus: Claude Code's", rc == 0 and "tool=claude" in said and runs == ["claude"], said)
    d.conf(models=MODELS)
    for name, adapter, conf, words in (
            ("Claude Code signed out as well", AG, {"quota": {"gemini": 1, "3p": 0}, "claude": False}, ("no-quota agy opus", "signed-out claude opus")),
            ("agy signed out", CC, {"usage_fail": "Error: Please sign in"}, ("signed-out agy neon",)),
            ("agy out of quota", CC, {"quota": {"gemini": 0, "3p": 1}}, ("no-quota agy neon",))):
        rc, said, text, checked, runs = cross(adapter, **conf)
        check(f"{name}: a skip, exit 0, its one line the file too and --check's answer", rc == 0 and said.startswith("cross=skipped reason=")
              and all(w in said for w in words) and text == said + "\n" and checked == said and runs == [], (said, text, checked))
    rc, said, text, checked, runs = cross(AG, quota={"gemini": 1, "3p": 0}, mode="limit")
    check("Claude Code at its own limit before any work: a skip", rc == 0 and said.startswith("cross=skipped") and "weekly limit" in said and text == said + "\n", said)
    for name, conf, starts in (("fails", {"mode": "no-file"}, "reason=unfinished gemini-4-neon-high"),
                               ("is cut off by the quota", {"mode": "quota-cut"}, "reason=no-quota gemini-4-neon-high"),
                               ("is ended by agy at its limit", {"mode": "no-file", "ended": {"finished_reason": "print_timeout"}},
                                "reason=timeout gemini-4-neon-high")):
        rc, said, text, checked, runs = cross(CC, **conf)
        check(f"a cross run that starts and {name}: exit 1, no file, no second run", rc == 1 and said.startswith(starts) and text is None and runs == ["agy"], said)
    (d.bin / "agy").unlink()
    rc, said, text, checked, runs = cross(CC)
    check("agy not installed: a skip", rc == 0 and said.startswith("cross=skipped reason=tool-missing agy neon") and text == said + "\n", said)
    rc, said = d.run("cross-reviewer", "--check", adapter=AG, ANTIGRAVITY_AGENT="1")
    check("--check inside the sandbox says to run it outside", rc == 0 and said.startswith("cross=skipped reason=sandboxed") and "outside it" in said, said)


def skips_recorded(base):
    """A phase of two changed repos, one skip per repo: keep-read keeps both and the pass record has nothing to rule."""
    sys.path.insert(0, str(PLUGIN / "scripts"))
    import wf_record
    import wf_record_git
    phase, repos = base / "two" / "phase", []
    phase.mkdir(parents=True)
    for name in ("one", "two"):
        d = Desk(base / "two", name, quota={"gemini": 0, "3p": 0})
        repo = d.repo()
        out = d.out(f"code-read-{d.head[:7]}-cross.md")
        d.run("cross-reviewer", "--brief", d.root / "brief.md", "--out", out, "--repo", repo, "--head", d.head)
        subprocess.run([sys.executable, str(CC), "keep-read", str(out), str(phase)], stdout=subprocess.DEVNULL, env={**os.environ, **NOBC})
        repos.append({"name": name, "cwd": str(repo), "base": d.first, "head": d.head, "files": ["a.py"], "prefix": name + "/"})
    kept = [p.read_text() for p in (phase / "topics").glob("code-read-*-cross.md")]
    said = wf_record.check({"heads": {r["name"]: r["head"] for r in repos}, "rulings": []}, phase="P1", pdir=phase,
                           ranges=wf_record_git.scope_ranges(repos), slices=[], required_gate=False)
    ruled = [line for line in said if "code-read" in line]
    check("a skip in each of two repos: kept, and nothing for the pass record to rule", len(kept) == 2
          and all(k.startswith("cross=skipped reason=no-quota") for k in kept) and ruled == [], (kept, said))


def main() -> int:
    base = Path(os.path.realpath(tempfile.mkdtemp(prefix="run-agent-test-")))
    try:
        for part in (reads, clones, designs, failures, ends, crosses, skips_recorded):
            part(base)
    finally:
        shutil.rmtree(str(base), ignore_errors=True)
    print(f"run_agent_test: {len(FAILS)} failed" if FAILS else "run_agent_test: all passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
