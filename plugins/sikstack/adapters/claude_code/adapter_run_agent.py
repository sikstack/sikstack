"""The adapter's `run-agent`: one headless run of the code reader, the cross-reviewer, the design critic or the design
drafter, on agy or (the cross-reviewer's fallback) Claude Code. Stdlib only, no workspace and no engine: a recipe of
adapter_recipes.py, whose CALLER names the harness that called.

- **The run's folder.** Everything is laid in one `sikstack-run-*` temp folder, always removed: the plugin's agents,
  skills and templates (`plugin/`), the caller's files (`in/`), the output (`out/`) and, for the two readers, a clone
  (`repo/`) at the named head, or of the working tree, with no remote and no `.sikstack/` or `.env*` in its tree. The
  design agents work in the real checkout (`--cwd`). The clone is for the work's sake, not a jail: the user's own agy
  and Claude settings apply, and nothing is added to them.
- **Done is the output file with its end line (END_LINE), never the reply**: one refused read empties agy's reply and
  still exits 0. Only a finished file and its `repro/` reach `--out`'s folder, the end line taken off.
- **No other model, no retry.** The one exception is the cross-reviewer called from Antigravity: Opus on agy's Claude
  quota, else Claude Code's Opus.
- **What can be told to be the run's ends with it**, on the limit and on a stop signal too: the tool's own process
  group, each group a descendant of it was seen in, and each group of a process that carries the run's mark (MARK) in
  its environment, its parent gone or not. Nothing else is touched. The exception: a process whose environment cannot be
  read (macOS hides it for its own tools, such as /bin/sleep and /bin/sh) or was cleared, and that lost its parent
  between two looks, is left running."""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import adapter_writer as writer

READERS, DESIGNERS = ("code-reader", "cross-reviewer"), ("design-critic", "design-drafter")
CROSS = "cross-reviewer"
CROSS_PAGE = "skills/review-phase/reference/cross.md"
PAGE_FOLDERS = ("agents", "skills", "templates")  # what the agents' texts name by plugin root
END_LINE = "END OF FILE"
TIMEOUT_MINUTES = 60
BRIEF_CAP = 64 * 1024  # bytes: agy cut a long message without a word; the rest goes in --file
KILL_WAIT = 5  # seconds between SIGTERM and SIGKILL
MARK = "SIKSTACK_RUN"  # a variable every process of the run inherits: the name of the run's folder
# A model's name: agy's id for it, its version the group. The newest listed one is taken.
MODEL_IDS = {"helium": r"gemini-(?:([\d.-]+)-)?helium", "neon": r"gemini-(?:([\d.-]+)-)?neon",
             "carbon": r"gemini-(?:([\d.-]+)-)?carbon", "sonnet": r"claude-sonnet-(?:([\d.-]+))?",
             "opus": r"claude-opus-(?:([\d.-]+))?"}
MODELS_SAID = "helium, neon, sonnet or opus"
# What a run needs of the caller's environment: who and where the user is, the way to the network, the tools' sign-in.
ENV_KEEP = ("HOME", "USER", "LOGNAME", "SHELL", "PATH", "LANG", "TMPDIR", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME",
            "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy",
            "https_proxy", "no_proxy", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS")

RUN_AGENT_HELP = (
    "Run one agent headless and leave its finished output file at --out. The model runs on agy; the cross-reviewer "
    "takes none: from Claude Code it is agy's Neon, from Antigravity Opus on agy, else Claude Code's Opus. A reader "
    "works in a throwaway clone of --repo, a design agent in --cwd. A real review takes 10 to 25 minutes: start it in "
    "the background. Exit 0 with done=<out> and a usage= line (and a not-copied= line naming each probe that could not be "
    "handed over); exit 1 with one reason= line and nothing new at --out. The "
    "cross-reviewer alone, when its tool is absent, signed out or out of quota: exit 0, cross=skipped reason=<why>, "
    "that line as the file at --out. Run it outside a sandbox")


class RunFail(Exception):
    """`unusable`: the tool could not start its work, so the cross-reviewer goes to its next tool, or skips."""
    def __init__(self, reason: str, detail: str, unusable: bool = False):
        super().__init__(detail)
        self.reason, self.unusable = reason, unusable


class GitFail(RunFail):
    """A git step that failed; apart from the RunFail of a stop signal, which no step may swallow."""


def run_agent_add_args(p) -> None:
    p.add_argument("agent", help="code-reader, cross-reviewer, design-critic or design-drafter (a sikstack: prefix is fine)")
    p.add_argument("--model", metavar="NAME", help=f"{MODELS_SAID}; the cross-reviewer takes none")
    p.add_argument("--effort", default="high", help="default high")
    p.add_argument("--brief", metavar="F", help="what you tell the agent, in a file")
    p.add_argument("--file", metavar="F", action="append", default=[], help="a file laid beside the brief (repeatable)")
    p.add_argument("--out", metavar="F", help="where the finished file goes, a reader's probes in repro/ beside it")
    p.add_argument("--repo", metavar="DIR", help="a reader's repo, cloned")
    at = p.add_mutually_exclusive_group()
    at.add_argument("--head", metavar="SHA", help="with --repo: the commit to read")
    at.add_argument("--working-tree", action="store_true", help="with --repo: HEAD with the uncommitted and untracked files")
    p.add_argument("--cwd", metavar="DIR", help="a design agent's folder, in the real checkout")
    p.add_argument("--timeout", metavar="MINUTES", type=float, default=TIMEOUT_MINUTES, help=f"default {TIMEOUT_MINUTES}")
    p.add_argument("--check", action="store_true", help="cross-reviewer only: can it run? No quota spent, exit 0")


# --- the tools -------------------------------------------------------------------------------------------------------

def _env() -> dict:
    return {k: v for k, v in os.environ.items() if k in ENV_KEEP or k.startswith("LC_")}


def _ask(cmd: list):
    """(exit code, stdout, stderr) of one short question to a tool."""
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_env(),
                           cwd=tempfile.gettempdir(), timeout=90, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, "", str(exc)
    return p.returncode, p.stdout, p.stderr


def _refuse_sandbox() -> None:
    """Antigravity's own shell sandbox hides the home folder, where both tools and their sign-ins are, so everything
    in it would read as not installed: refused on macOS, not there on Linux."""
    home = Path.home()
    hidden = bool(os.environ.get("ANTIGRAVITY_AGENT")) and not (home / ".gemini").is_dir()
    on_path = [Path(d) for d in os.environ.get("PATH", "").split(os.pathsep) if d]  # where a tool under the home is
    for d in [home / ".gemini", home / ".claude", *(d for d in on_path if home in d.parents)]:
        try:
            os.listdir(str(d))
        except PermissionError:
            hidden = True
        except OSError:
            pass
    if hidden:
        raise RunFail("sandboxed", "this shell is in a sandbox, where neither agy nor Claude Code can start: run the "
                                   "same command outside it")


def _tool(name: str) -> str:
    exe = shutil.which(name)
    if exe is None:
        raise RunFail("tool-missing", f"{name} is not on PATH", unusable=True)
    return exe


def _agy_quota(exe: str, name: str) -> None:
    """RunFail when agy is signed out or the model's quota is used up (`agy usage` is free). A bucket at 0 comes as 0,
    or with no fraction beside its reset time; one that says neither stops nothing."""
    rc, out, err = _ask([exe, "usage", "--json"])
    if rc != 0:
        said = writer._writer_oneline(err or out or "no answer")
        reason = "signed-out" if re.search(r"sign in|log ?in|auth", said, re.I) else "quota-unreadable"
        raise RunFail(reason, f"agy usage: {said}", unusable=True)
    kind = "3p-" if name in ("sonnet", "opus") else "gemini-"
    try:
        buckets = [b for g in json.loads(out)["command"]["data"]["groups"] for b in g["buckets"]
                   if str(b.get("id")).startswith(kind)]
    except (ValueError, KeyError, TypeError, AttributeError):
        return
    for b in buckets:
        left = b.get("remaining_fraction", 0 if b.get("reset_time") else None)
        if isinstance(left, (int, float)) and left <= 0:
            until = f", back at {b['reset_time']}" if b.get("reset_time") else ""
            raise RunFail("no-quota", f"agy's quota {b['id']} is used up{until}", unusable=True)


def _agy_model(exe: str, name: str, effort: str) -> str:
    """The newest id `agy models` lists for the name at that effort."""
    rc, out, err = _ask([exe, "models"])
    if rc != 0:
        raise RunFail("error", f"agy models: {writer._writer_oneline(err or out or 'no answer')}", unusable=True)
    pattern = re.compile(MODEL_IDS[name] + "-" + re.escape(effort))
    found = []
    for line in out.splitlines():
        m = pattern.fullmatch((line.split() or [""])[0])
        if m:
            found.append(([int(n) for n in re.findall(r"\d+", m.group(1) or "")], m.group(0)))
    if not found:
        raise RunFail("model-refused", f"agy lists no {name} at effort {effort}", unusable=True)
    return max(found)[1]


def _ready(tool: str, name: str, effort: str):
    """(executable, model id) of a tool that can run the model now, or RunFail."""
    exe = _tool(tool)
    if tool == "claude":
        if _ask([exe, "auth", "status"])[0] != 0:
            raise RunFail("signed-out", "Claude Code is not signed in (claude auth login)", unusable=True)
        return exe, name
    _agy_quota(exe, name)
    return exe, _agy_model(exe, name, effort)


def _command(tool: str, exe: str, model: str, a, run: Path, limit: int):
    """The headless command line; the message goes in on stdin."""
    more = [] if a.repo else ["--add-dir", str(run), "--add-dir", str(a.out.parent)]
    if tool == "claude":
        return [exe, "-p", "--model", model, "--effort", a.effort, "--permission-mode", "auto", "--output-format", "json",
                "--no-session-persistence", *more]
    # The sandbox would stop a design server and a browser, so only the readers get it.
    return [exe, "--print=", "--input-format", "stream-json", "--output-format", "stream-json", "--mode", "auto",
            *(["--sandbox"] if a.repo else []), "--no-server", "--model", model, "--print-timeout", f"{limit}s",
            "--log-file", str(run / "agy.log"), *more]


# --- the run's folder ------------------------------------------------------------------------------------------------

def _git(at: Path, *argv: str) -> bytes:
    # a partial clone fetches what it lacks from its remote, with the user's ssh; nobody is there to type a password
    env = {**_env(), **{k: os.environ[k] for k in ("SSH_AUTH_SOCK", "GIT_SSH_COMMAND") if k in os.environ},
           "GIT_LFS_SKIP_SMUDGE": "1", "GIT_NO_LAZY_FETCH": "0", "GIT_TERMINAL_PROMPT": "0"}
    p = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "gc.auto=0", "-c", "maintenance.auto=false",
                        "-c", "protocol.version=2", "-c", "protocol.file.allow=always", "-c", "init.defaultRefFormat=files",
                        "-C", str(at), *argv], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    if p.returncode != 0:
        raise GitFail("error", f"git {argv[0]}: {writer._writer_oneline(p.stderr.decode(errors='replace'))}")
    return p.stdout


def _left_out(path: str) -> bool:
    return any(part == ".sikstack" or part.startswith(".env") for part in path.split("/"))


def _clone(src: Path, head, dst: Path, brief: str) -> str:
    """A clone of `src` at `head`, or (None) at HEAD with its working tree laid on; the commit it is at. Every branch,
    remote branch and tag git can read comes along, a stash does not. The head and each commit, branch or tag the brief
    names must."""
    def commit(name):
        return _git(src, "rev-parse", "-q", "--verify", f"{name}^{{commit}}").decode().strip()

    def fetch(shas, *more):
        _git(dst, "fetch", "-q", "--update-shallow", "--no-tags", "--no-recurse-submodules", *more, str(src), *shas)
        return shas

    def fetch_what_can(shas):
        """Those of `shas` that came: one whose objects are missing keeps no other back."""
        try:
            return fetch(shas, f"--negotiation-tip={want}")
        except (GitFail, OSError):  # OSError: more names than one command line holds
            half = len(shas) // 2
            return fetch_what_can(shas[:half]) + fetch_what_can(shas[half:]) if half else []

    try:
        want = commit(head or "HEAD")
    except GitFail:
        raise RunFail("usage", f"{src} holds no commit {head or 'yet'}")
    refs = [line.split(" ", 1) for line in os.fsdecode(_git(
        src, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads", "refs/remotes", "refs/tags")).splitlines()]
    words = {w.strip(".") for w in re.split(r"[^\w./-]+|\.{2,}", brief)}
    must = {want, *(sha for sha, ref in refs if words & {ref, ref.split("/", 2)[2]})}
    for word in words:
        if re.fullmatch(r"[0-9a-f]{7,64}", word):
            try:
                must.add(commit(word))
            except GitFail:
                pass
    dst.mkdir()
    _git(dst, "init", "-q", "--template=", "--object-format=" + _git(src, "rev-parse", "--show-object-format").decode().strip())
    fetch(must)
    came = must.union(fetch_what_can(sorted({sha for sha, _ in refs} - must)))
    # one file, as git's own clone writes it: on macOS two loose refs that differ only in case are one
    (dst / ".git" / "packed-refs").write_bytes(os.fsencode("".join(f"{sha} {ref}\n" for sha, ref in refs if sha in came)))
    (dst / ".git" / "FETCH_HEAD").unlink()  # it names the original
    (dst / ".git" / "info").mkdir(exist_ok=True)
    (dst / ".git" / "info" / "sparse-checkout").write_text("/*\n!.sikstack\n!.env*\n", encoding="utf-8")
    _git(dst, "config", "core.sparseCheckout", "true")
    _git(dst, "config", "core.sparseCheckoutCone", "false")
    _git(dst, "checkout", "-q", "--detach", want)
    if head is None:
        _lay_tree(src, dst)
    return want


def _lay_tree(src: Path, dst: Path) -> None:
    """The working tree over a clone at its HEAD: what git says changed since HEAD, and the untracked files."""
    names = lambda out: [n for n in os.fsdecode(out).split("\0") if n]  # noqa: E731
    new = set(names(_git(src, "ls-files", "-z", "--others", "--exclude-standard")))
    diff = names(_git(src, "diff", "-z", "--no-ext-diff", "--no-renames", "--name-status", "HEAD"))
    changed = dict(zip(diff[1::2], diff[::2]))
    paths = sorted(p for p in new | set(changed) if not _left_out(p))
    there = [p for p in paths if os.path.lexists(str(src / p)) and (changed.get(p) != "D" or p in new)]
    for p in set(paths) - set(there):
        if os.path.lexists(str(dst / p)) and not _is_dir(dst / p):
            (dst / p).unlink()
    for p in there:
        if _is_dir(src / p):  # a submodule, or a repo of its own
            continue
        if _is_dir(dst / p):
            shutil.rmtree(str(dst / p))
        (dst / p).parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(str(dst / p)):
            (dst / p).unlink()
        shutil.copy2(str(src / p), str(dst / p), follow_symlinks=False)


def _is_dir(p: Path) -> bool:
    return p.is_dir() and not p.is_symlink()


def _plugin_root() -> Path:
    """The plugin whose texts the run takes: the one this file is in, else (the machine's shared engine holds no
    agents or skills) the calling harness's own."""
    here = Path(__file__).resolve().parents[2]
    if (here / "agents").is_dir() and (here / "skills").is_dir():
        return here
    import adapter_recipes
    if str(here / "scripts") not in sys.path:
        sys.path.append(str(here / "scripts"))
    import wf_shared
    return wf_shared.harness_plugin_root(adapter_recipes.CALLER)


def _lay_pages(run: Path, agent: str):
    """The plugin's pages in the run's folder, their plugin-root paths made to point there; (the page's path, text)."""
    root, at = _plugin_root(), run / "plugin"
    page = CROSS_PAGE if agent == CROSS else f"agents/{agent}.md"
    if not (root / page).is_file():
        raise RunFail("error", f"{root} holds no {page}: update the sikstack plugin")
    for folder in PAGE_FOLDERS:
        if (root / folder).is_dir():
            shutil.copytree(str(root / folder), str(at / folder), ignore=shutil.ignore_patterns("__pycache__"))
    for md in at.rglob("*.md"):
        text = md.read_text(encoding="utf-8")
        md.write_text(text.replace("${CLAUDE_PLUGIN_ROOT}", str(at)), encoding="utf-8")
    text = (at / page).read_text(encoding="utf-8")
    return at / page, re.sub(r"\A---\n.*?\n---\n+", "", text, flags=re.S)


def _lay_files(run: Path, files: list) -> dict:
    """Each --file under its own base name (a repeated one numbered): {the caller's path: the copy}."""
    laid = {}
    (run / "in").mkdir()
    for f in files:
        at, n = run / "in" / f.name, 2
        while at.exists() or at.name == "brief.md":
            at, n = run / "in" / f"{n}-{f.name}", n + 1
        shutil.copyfile(str(f), str(at))
        laid[f] = at
    return laid


def _message(a, run: Path, page: Path, text: str, sha, laid: dict, limit: int) -> str:
    out = run / "out" / a.out.name
    moved = {**laid, a.out: out}
    if a.repo:
        moved.update({a.out.parent / "repro": run / "out" / "repro", a.repo: run / "repo", a.repo_said: run / "repo"})
    brief = a.brief.read_text(encoding="utf-8")
    for old in sorted(moved, key=lambda p: -len(str(p))):
        for said in {str(old), os.path.realpath(str(old))}:
            brief = re.sub(r"(?<![\w./-])" + re.escape(said) + r"(?![\w-]|\.\w)", lambda _m, to=moved[old]: str(to), brief)
    (run / "in" / "brief.md").write_text(brief, encoding="utf-8")
    rules = [f"You run headless, once, in `{run if a.repo else a.cwd}`. Nobody answers a question, and nobody reads "
             "your reply.", "",
             f"- **Your result is one file, `{out}`**, wherever the page or the brief names your output file. What the page "
             f"asks you to return goes into it too. When it is whole, add `{END_LINE}` as its last line: a file without "
             "that line is thrown away. Never end your turn before it is there.",
             f"- You have {max(1, limit // 60)} minutes. Write the file as you go."]
    if a.repo:
        laid_on = "" if a.head else ", with its uncommitted and untracked files laid on it (`git diff HEAD`, `git status`)"
        rules += [f"- `{run / 'repo'}` is a throwaway clone of the repo at {sha}{laid_on}. It is your scratch checkout: make "
                  "no other one. It has no remote, and `.sikstack/` and `.env*` files are left out on purpose: that is no "
                  f"finding. Your probes go in `{run / 'out' / 'repro'}`.",
                  f"- Stay in `{run}`: read and write nothing outside it but system tools and the temp folders you or a "
                  "test makes."]
    else:
        rules += [f"- The file is put at `{a.out}` when you end; never write there yourself. Paths in it are relative to "
                  f"`{a.out.parent}`, where any other file the page asks for goes."]
        if out.exists():
            rules += ["- Your result file already holds its earlier text: go on from it."]
    rules += ["- A refused action is an answer: go on without it. Stop every process you started. If git says it cannot "
              "read its global config, put `GIT_CONFIG_GLOBAL=/dev/null` before the command."]
    if laid:
        rules += ["- Files for you: " + ", ".join(f"`{p}`" for p in laid.values()) + "."]
    return "\n".join(rules + ["", f"# The page you work by (`{page}`; a path in it that starts with `../` is read from "
                              "there)", "", text.strip(), "", "# The brief", "", brief.strip(), ""])


# --- the process -----------------------------------------------------------------------------------------------------

def _marked(pid: int, mark: bytes) -> bool:
    """Whether the process has `mark` as a variable of its environment, not in an argument. False when it is another
    user's, gone, or hidden."""
    try:
        if sys.platform != "darwin":
            return mark in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
        import ctypes
        size = ctypes.c_size_t(1 << 20)  # ARG_MAX
        buf = ctypes.create_string_buffer(size.value)
        # CTL_KERN, KERN_PROCARGS2: the number of arguments, the program's path, the arguments, the environment
        if ctypes.CDLL(None).sysctl((ctypes.c_int * 3)(1, 49, pid), 3, buf, ctypes.byref(size), None, 0) != 0:
            return False
        raw = ctypes.string_at(buf, size.value)
    except (OSError, ImportError):
        return False
    return mark in raw[4:].partition(b"\0")[2].lstrip(b"\0").split(b"\0")[int.from_bytes(raw[:4], sys.byteorder):]


def _groups(leader, known: set, run: Path) -> set:
    """The process groups of the run that hold a live process now: the tool's own (`leader`, None before it started),
    each one a descendant opened, each one of a marked process. One that emptied is dropped, so a number the system
    gives out again is never taken for ours."""
    try:
        p = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid=,stat="], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return {leader} - {None}
    mark = f"{MARK}={run.name}".encode()
    rows = [tuple(map(int, r[:3])) for r in map(str.split, p.stdout.decode().splitlines()) if len(r) == 4 and r[3][0] != "Z"]
    known = (known | {leader}) & {pgid for _, _, pgid in rows} | {pgid for pid, _, pgid in rows if _marked(pid, mark)}
    ours = {leader}
    while True:
        more = {pid for pid, ppid, pgid in rows if ppid in ours or pgid in known} - ours
        if not more:
            return known
        ours |= more
        known |= {pgid for pid, _, pgid in rows if pid in more}


def _end(proc, groups: set, run: Path) -> None:
    """End every group: SIGTERM, a short wait, SIGKILL; then look again, for what one of them started meanwhile."""
    def send(sig):
        left = set()
        for g in groups:
            try:
                os.killpg(g, sig)
                left.add(g)
            except (ProcessLookupError, PermissionError):  # none left (macOS: only a dead one)
                pass
        return left
    for _ in range(3):
        groups = _groups(proc and proc.pid, groups, run)
        if not groups:
            break
        groups = send(signal.SIGTERM)
        until = time.monotonic() + KILL_WAIT
        while groups and time.monotonic() < until:
            if proc is not None:
                proc.poll()
            time.sleep(0.05)
            groups = send(0)
        send(signal.SIGKILL)
    if proc is not None:
        if proc.poll() is None:
            proc.kill()
        proc.wait()


def _remove(folder: Path) -> None:
    def ours(path):  # a folder a probe closed
        try:
            os.path.islink(path) or os.chmod(path, stat.S_IRWXU)
        except OSError:
            pass
    ours(str(folder))
    for at, dirs, _ in os.walk(str(folder)):  # a folder is opened before the walk goes into it
        for d in dirs:
            ours(os.path.join(at, d))
    shutil.rmtree(str(folder), ignore_errors=True)
    if folder.exists():
        print(f"left={folder} (it could not be removed whole)")


def _text(path: Path) -> str:
    """A file of the run's, or "" when the run took it away or closed it."""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _finished(path: Path):
    """The output file's text without its end line, or None when it is not there or has none."""
    body, _, last = _text(path).rstrip().rpartition("\n")
    return body.rstrip() + "\n" if last.strip(" `*_") == END_LINE and body.strip() else None


def _hand_over(text: str, repro: Path, out: Path) -> str:
    """The probes, then the file, so a file at --out is always a whole result. No `.git`, and nothing but plain files,
    never through a link that is there. A probe that cannot be copied costs no finished file: the line naming each, or ""."""
    to, missed = out.parent / "repro", []

    def skip(folder, names):
        out_of = [n for n in names if n in (".git", "__pycache__") or not (
            os.path.islink(os.path.join(folder, n)) or os.path.isdir(os.path.join(folder, n))
            or os.path.isfile(os.path.join(folder, n)))]
        there = os.path.join(str(to), os.path.relpath(folder, str(repro)))
        linked = [n for n in names if n not in out_of and os.path.islink(os.path.join(there, n))]
        missed.extend(os.path.join(folder, n) for n in linked)
        return out_of + linked
    if repro.is_dir():
        try:
            shutil.copytree(str(repro), str(to), symlinks=True, ignore=skip, dirs_exist_ok=True)
        except shutil.Error as exc:  # raised at its end, the rest copied
            missed += [str(e[0]) for e in exc.args[0]]
        except OSError:
            missed.append(str(repro))
    part = out.with_name(f".{out.name}.part")
    part.write_text(text, encoding="utf-8")
    os.replace(str(part), str(out))
    names = ", ".join(sorted({os.path.relpath(m, str(repro.parent)) for m in missed}))
    return writer._writer_oneline(f"not-copied={names}", 600) if names else ""


def _claude_result(out: str):
    try:
        found = json.loads(out)
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def _why(tool: str, model: str, rc, out: str, err: str, a) -> RunFail:
    """Why a run that ended by itself left no finished file."""
    if tool == "claude":
        r = _claude_result(out) or {}
        said = writer._writer_oneline(r.get("result") or err or "no answer")
        if r.get("is_error") and re.search(r"hit your .*limit|usage limit", said, re.I):
            return RunFail("no-quota", f"Claude Code: {said}", unusable=(r.get("num_turns") or 0) <= 1)
        if rc != 0 or r.get("is_error") or not r:
            return RunFail("error", f"Claude Code exit {rc}: {said}")
        denied = {d.get("tool_name") for d in r.get("permission_denials") or [] if isinstance(d, dict)}
    else:
        r = writer._writer_result(out)
        # agy ends a run at its own limit with exit 0 and SUCCESS: finished_reason alone says that it was cut
        if rc != 0 or not r or r.get("status") != "SUCCESS" or r.get("finished_reason"):
            f = writer.writer_fail_reason(rc, out, err, r, model)
            return RunFail(f.reason, str(f).partition(" -- ")[0], unusable=f.reason == "model-refused")
        said = writer._writer_oneline(r.get("response") or "nothing")
        denied = {d.get("action") if isinstance(d, dict) else d for d in r.get("denied_actions") or []}
    refused = f"; refused: {', '.join(sorted(map(str, denied)))}" if denied else ""
    return RunFail("unfinished", f"the run ended with no finished {a.out.name}{refused}; it said: {said}")


def _run(tool: str, name: str, exe: str, model: str, a) -> str:
    """One run; the usage= line (and _hand_over's) once the file is at --out, or RunFail."""
    limit = max(1, round(a.timeout * 60))
    run = proc = None
    groups = set()
    t0 = time.monotonic()
    try:
        run = Path(os.path.realpath(tempfile.mkdtemp(prefix="sikstack-run-")))
        (run / "out" / "repro").mkdir(parents=True)
        sha = _clone(a.repo, a.head, run / "repo", a.brief.read_text(encoding="utf-8")) if a.repo else None
        page, text = _lay_pages(run, a.agent)
        laid = _lay_files(run, a.file)
        if a.agent == "design-drafter" and a.out.is_file():
            shutil.copyfile(str(a.out), str(run / "out" / a.out.name))
        message = _message(a, run, page, text, sha, laid, limit)
        if tool == "agy":
            message = json.dumps({"event": "user", "message": {"role": "user", "content": message}}, ensure_ascii=False) + "\n"
        (run / "message").write_text(message, encoding="utf-8")
        with open(str(run / "message"), "rb") as i, open(str(run / "stdout"), "wb") as o, open(str(run / "stderr"), "wb") as e:
            try:
                proc = subprocess.Popen(_command(tool, exe, model, a, run, limit), cwd=str(run if a.repo else a.cwd),
                                        env={**_env(), MARK: run.name}, stdin=i, stdout=o, stderr=e, start_new_session=True)
            except OSError as exc:
                raise RunFail("error", f"{tool} could not start: {exc}")
        # the tool is told the limit too: past it, a little longer to end by itself
        until = time.monotonic() + limit + min(60, limit)
        while proc.poll() is None and time.monotonic() < until:
            groups = _groups(proc.pid, groups, run)
            try:
                proc.wait(timeout=min(2, max(0.05, until - time.monotonic())))
            except subprocess.TimeoutExpired:
                pass
        rc = proc.returncode
        done = _finished(run / "out" / a.out.name)
        out, err = _text(run / "stdout"), _text(run / "stderr")
        if done is None:
            if rc is None:
                raise RunFail("timeout", f"no finished {a.out.name} within {limit // 60 or 1} min; it was stopped")
            why = _why(tool, model, rc, out, err, a)
            if tool == "agy" and why.reason != "model-refused":
                try:
                    _agy_quota(exe, name)  # a run the quota cut off says so in no known words
                except RunFail as now:
                    if now.reason == "no-quota":
                        raise RunFail("no-quota", f"the run was cut off: {now}")
            raise why
        writer._writer_hold_signals()
        missed = _hand_over(done, run / "out" / "repro", a.out)
        if tool == "claude":
            r = _claude_result(out) or {}
            model = next((m for m in r.get("modelUsage") or {} if name in m), model)
            spent = {**(r.get("usage") or {}), "cost_usd": r.get("total_cost_usd")}
        else:
            spent = (writer._writer_result(out) or {}).get("usage")
        usage = writer._writer_usage_line({"tool": tool, "model": model}, spent if isinstance(spent, dict) else {},
                                          time.monotonic() - t0)
        return f"{usage}\n{missed}" if missed else usage
    finally:
        held = {sig: signal.signal(sig, signal.SIG_IGN) for sig in writer.WRITER_STOP_SIGNALS}  # a second ^C cuts nothing
        try:
            if run is not None:
                _end(proc, groups, run)
                _remove(run)
        finally:
            for sig, handler in held.items():
                signal.signal(sig, handler)


# --- the command -----------------------------------------------------------------------------------------------------

def _tools(a) -> list:
    """The (tool, model name)s a run may take, in order: one, but for the cross-reviewer from Antigravity."""
    import adapter_recipes
    if a.agent != CROSS:
        return [("agy", a.model)]
    return [("agy", "opus"), ("claude", "opus")] if adapter_recipes.CALLER == "antigravity" else [("agy", "neon")]


def _read_args(a) -> None:
    """The arguments checked, their paths made absolute."""
    def bad(text):
        raise RunFail("usage", text)
    a.agent = a.agent[len("sikstack:"):] if a.agent.startswith("sikstack:") else a.agent
    if a.agent not in READERS + DESIGNERS:
        bad(f"no agent {a.agent} here (code-reader, cross-reviewer, design-critic, design-drafter)")
    if a.agent == CROSS and a.model:
        bad("the cross-reviewer takes no --model: it runs on the other provider's strong one")
    if a.check:
        return None if a.agent == CROSS else bad("--check is the cross-reviewer's")
    if a.agent != CROSS and a.model not in MODEL_IDS:
        bad(f"--model {a.model or 'is missing'}: name {MODELS_SAID}")
    if not (a.brief and a.out):
        bad("--brief and --out are needed")
    if a.agent in READERS and not (a.repo and (a.head or a.working_tree) and not a.cwd):
        bad(f"{a.agent} takes --repo with --head or --working-tree")
    if a.agent in DESIGNERS and (a.repo or not a.cwd):
        bad(f"{a.agent} takes --cwd")
    if not a.timeout > 0:
        bad("--timeout is a number of minutes above 0")
    full = lambda p: Path(os.path.abspath(os.path.expanduser(p)))  # noqa: E731
    a.brief, a.out, a.file = full(a.brief), full(a.out), [full(f) for f in a.file]
    for f in [a.brief, *a.file]:
        if not f.is_file():
            bad(f"no file {f}")
    if a.brief.stat().st_size > BRIEF_CAP:
        bad(f"the brief is over {BRIEF_CAP // 1024} KB: put its long parts in --file")
    if not a.out.parent.is_dir():
        bad(f"no folder {a.out.parent}")
    if a.repo:
        if a.out.exists():
            bad(f"{a.out} is there already")
        said, a.repo = full(a.repo), Path(os.fsdecode(_git(full(a.repo), "rev-parse", "--show-toplevel")).rstrip("\n"))
        a.repo_said = said if os.path.realpath(str(said)) == os.path.realpath(str(a.repo)) else a.repo
    else:
        a.cwd = full(a.cwd)
        if not a.cwd.is_dir():
            bad(f"no folder {a.cwd}")


def _stopped(signum, _frame):
    raise RunFail("stopped", f"by {signal.Signals(signum).name}; the run was ended and its folder removed")


def cmd_run_agent(a) -> int:
    old = {sig: signal.signal(sig, _stopped) for sig in writer.WRITER_STOP_SIGNALS
           if signal.getsignal(sig) is not signal.SIG_IGN}
    try:
        return _main(a)
    finally:
        for sig, handler in old.items():
            signal.signal(sig, handler)


def _main(a) -> int:
    said, why, model = "", [], a.model
    try:
        _read_args(a)
        _refuse_sandbox()
        tools = _tools(a)
        for tool, name in tools:
            model = name
            try:
                exe, model = _ready(tool, name, a.effort)
                if a.check:
                    said = f"cross=ready with={tool} {model}"
                    break
                usage = _run(tool, name, exe, model, a)
                said = f"done={a.out}\n{usage}"
                break
            except RunFail as exc:
                # a run the quota cut off is a failure, unless there is a tool after it
                if a.agent != CROSS or not (exc.unusable or exc.reason == "no-quota" and (tool, name) != tools[-1]):
                    raise
                why.append(f"{exc.reason} {tool} {model}: {exc}")
        else:
            said = "cross=skipped reason=" + writer._writer_oneline("; then ".join(why), 600)
            if not a.check:
                _hand_over(said + "\n", Path(os.devnull), a.out)
    except Exception as exc:  # noqa: BLE001 - a full disk, a file that went away: one line, never a traceback
        writer._writer_hold_signals()
        if not isinstance(exc, RunFail):
            exc = RunFail("error", f"{type(exc).__name__}: {exc}")
        line = writer._writer_oneline(f"reason={exc.reason} {model or a.agent}: {exc}", 900)
        if a.check:
            print("cross=skipped " + line)
            return 0
        begun = a.agent == "design-drafter" and not exc.unusable and exc.reason not in ("usage", "sandboxed")
        print(line + (f" (part of its edits may be in {a.cwd})" if begun else ""))
        return 1
    writer._writer_hold_signals()
    print(said)
    return 0
