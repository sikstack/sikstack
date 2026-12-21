#!/usr/bin/env python3
"""One sikstack engine per machine, shared by every harness (P172): the newest engine any installed harness's plugin
carries. Stdlib only, and it imports no other engine module (the session-start hooks and the entries load it before
any workspace is found).

- **Where.** `~/.local/share/sikstack/<version>/` holds an engine (the bundle's `scripts/`, `templates/`, `adapters/`,
  `CHANGELOG.md`, `changelog/`, and an `engine.json` naming its version), and `~/.local/bin/sikstack` and
  `sikstack-adapter` are two small scripts (SHARED_MARK, then `engine="<that folder>"`) that run it. `$SIKSTACK_LOCAL`
  stands in for `~/.local` (the smoke suite points it at a scratch folder, so no test reaches the machine's own).
- **Who installs.** Each harness's SessionStart hook (Claude Code's `hooks/session_start.py`, Antigravity's
  `hooks/agy_session_start.py`) calls `session_start`, and `sikstack setup` and the Antigravity builder's `--install`
  call `install`, each from wherever its bundle runs (a later local build is shared too: to keep one private, give it
  no later version). What is installed (`installed`) is the later of the folder the `sikstack` wrapper names and the
  newest whole `<version>/` in `share/`, so a missing wrapper or an older setup's never lets an older bundle in.
  Under an `fcntl.flock` on
  `share/.lock`, when the bundle's version is later than that (or none is installed), its engine side is copied to
  `share/.tmp-*`, renamed onto `<version>/` (a folder is whole or absent); either way each wrapper that is missing, an
  older setup's or names another folder is written to a temp file and `os.replace`d onto the installed folder (a
  reader sees the old script or the new, never half). An older bundle changes no byte when the wrappers already name
  the newest. An equal version never replaces the folder (nothing flaps); `engine.json` records a hash of the engine
  code (CODE_PARTS), and a bundle at the same version with other code gets one advice line (`code_line`). A file at a
  wrapper's path that sikstack did not write (no SHARED_MARK, no TERMINAL_MARK) or a symlink is never touched.
- **Old folders.** A folder the wrappers move off gets a `.retired` file; one retired more than REAP_AFTER ago is
  removed at a later install (renamed aside first, so no reader sees half of it). A command started from a folder
  before it was retired has that long to finish; the current folder is never removed.
- **Who calls.** The bundles' `bin/` entries run their own `scripts/`; the engine and adapter entries call
  `follow_shared` first, which runs the shared engine's same entry when it is later than the bundle's own (never
  `sikstack` from PATH, so nothing loops). The shared `sikstack-adapter` runs the calling harness's adapter
  (`calling_harness`), which prints paths into that harness's own bundle (`harness_plugin_root`): a Claude Code
  session's own, which its session start names to the session's shell (`name_to_session`, through
  `$CLAUDE_ENV_FILE`); Antigravity's from the root its session start records in `share/harness/antigravity.json` (else
  its default install folder); a run that names none (a plain terminal) uses this engine's own folder.
- **Skew.** Each bundle declares the oldest engine its text needs (ENGINE_MIN). Its session start prints one line, and
  refuses nothing, when the shared engine is later than the bundle (update this plugin) or older than ENGINE_MIN (the
  install did not take: the same update).

    python3 wf_shared.py adapter <args>         # the shared sikstack-adapter: the calling harness's adapter
    python3 wf_shared.py install [<harness>]    # install the bundle this file is in (the builder's --install)
    python3 wf_shared.py session-notes <state>  # the Migration notes block for the workspace at <state>
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE_ROOT = Path(__file__).resolve().parent.parent  # the folder this engine runs from: a bundle or a shared folder
# The oldest engine this bundle's text (skills, agents, hooks) needs. Raise it, in a PR after the landing that made the
# release, to that release when the text starts calling a command it added.
ENGINE_MIN = "0.75.0"
SHARED_MARK = "# sikstack-shared-engine"
TERMINAL_MARK = "# sikstack-terminal-command"  # an older setup's or builder's wrapper: replaced by the shared one
LOCAL_ENV = "SIKSTACK_LOCAL"
HARNESS_ENV = "SIKSTACK_HARNESS"
HARNESS_ROOT_ENV = "SIKSTACK_HARNESS_ROOT"
HARNESSES = ("claude_code", "antigravity")
HARNESS_NAME = {"claude_code": "Claude Code", "antigravity": "Antigravity"}
UPDATE_HOW = {"claude_code": "`claude plugin update sikstack@sikstack`",
              "antigravity": "`agy plugin install` its newer sikstack bundle"}
ENGINE_FILE = "engine.json"
ENGINE_PARTS = ("scripts", "templates", "adapters", "CHANGELOG.md", "changelog")
CODE_PARTS = ("scripts", "adapters")  # the engine code engine.json's hash covers (both harness bundles copy them whole)
SKIP_DIRS = ("__pycache__", ".ruff_cache")  # never copied, never hashed
ENTRIES = {"sikstack": "scripts/workflow.py", "sikstack-adapter": "scripts/wf_shared.py"}
RETIRED_FILE = ".retired"
REAP_AFTER = 7 * 24 * 3600   # seconds a retired folder is kept for a command started from it
TMP_STALE = 3600             # a `.tmp-*` copy older than this was left by an installer that died
VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
ENGINE_LINE_RE = re.compile(r'^engine="([^"\n]+)"$', re.M)


def vtuple(version):
    """(X, Y, Z) of an `X.Y.Z` version, or None."""
    m = VERSION_RE.fullmatch(str(version or "").strip())
    return tuple(int(p) for p in m.groups()) if m else None


def local_dir() -> Path:
    raw = (os.environ.get(LOCAL_ENV) or "").strip()
    return Path(raw) if raw and os.path.isabs(raw) else Path.home() / ".local"


def share_dir() -> Path:
    return local_dir() / "share" / "sikstack"


def bin_dir() -> Path:
    return local_dir() / "bin"


def home_shown(path) -> str:
    """A path with the home folder as `~`."""
    text, home = str(path), str(Path.home())
    return "~" + text[len(home):] if text == home or text.startswith(home + os.sep) else text


# --------------------------------------------------------------------------------------------- manifests and harnesses

def bundle_harness(root: Path):
    """The harness whose plugin bundle `root` is (Claude Code's has `.claude-plugin/plugin.json`, Antigravity's a root
    `plugin.json`), or None (a shared engine folder, or no manifest)."""
    if (root / ".claude-plugin" / "plugin.json").is_file():
        return "claude_code"
    if (root / "plugin.json").is_file():
        return "antigravity"
    return None


def manifest(root: Path = HERE_ROOT) -> dict:
    """The manifest of an engine folder: a bundle's `plugin.json` (Antigravity) or `.claude-plugin/plugin.json` (Claude
    Code), or a shared folder's `engine.json`; {} when none reads. The one reader of the running engine's name and
    version (wf_setup.plugin_meta, wf_stamp, wf_init and wf_migrate call it)."""
    for cand in (root / "plugin.json", root / ".claude-plugin" / "plugin.json", root / ENGINE_FILE):
        if cand.is_file():
            try:
                data = json.loads(cand.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return {}
            return data if isinstance(data, dict) else {}
    return {}


def version_of(root: Path = HERE_ROOT):
    version = manifest(root).get("version")
    return version.strip() if isinstance(version, str) and version.strip() else None


def whole(folder: Path) -> bool:
    """A shared engine folder the wrappers may name: its engine.json and both entries are there."""
    return (folder / ENGINE_FILE).is_file() and all((folder / rel).is_file() for rel in ENTRIES.values())


def _read_record(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# Where Antigravity installs a plugin bundle: an Antigravity plugin from before the shared engine records nothing.
AGY_DEFAULT_ROOT = (".gemini", "config", "plugins", "sikstack")
AGY_RECORD = ("harness", "antigravity.json")  # under share/: Antigravity's plugin root, as its session start saw it


def claude_config_dir() -> Path:
    """Claude Code's configuration folder: $CLAUDE_CONFIG_DIR, else ~/.claude."""
    config = (os.environ.get("CLAUDE_CONFIG_DIR") or "").strip()
    return Path(config).expanduser() if config else Path.home() / ".claude"


def agy_root():
    """Antigravity's plugin root: the one its last session start recorded, when that folder is still there; else its
    default install folder when a bundle is there; else None. Antigravity keeps no list of its installed plugins, so
    this record is the one store for it."""
    root = _read_record(share_dir().joinpath(*AGY_RECORD)).get("root")
    if isinstance(root, str) and root and os.path.isdir(root):
        return Path(root)
    default = Path.home().joinpath(*AGY_DEFAULT_ROOT)
    return default if bundle_harness(default) == "antigravity" else None


def name_to_session(env_file, harness: str, root: Path) -> None:
    """Name this bundle to its own session's shell: append `export SIKSTACK_HARNESS=<harness>` and
    `export SIKSTACK_HARNESS_ROOT=<root>` (shell-quoted) to `env_file`, the file Claude Code runs before each Bash
    command of the session ($CLAUDE_ENV_FILE, which its SessionStart hooks get), so the shared adapter there prints
    paths into this bundle (`harness_plugin_root`), whichever copy the session loaded. Nothing when `env_file` is no
    absolute path. Never raises."""
    target = (env_file or "").strip()
    if not os.path.isabs(target):
        return
    try:
        with open(target, "a", encoding="utf-8") as f:
            f.write(f"export {HARNESS_ENV}={shlex.quote(harness)}\nexport {HARNESS_ROOT_ENV}={shlex.quote(str(root))}\n")
    except (OSError, ValueError):
        pass


def calling_harness() -> str:
    """Which harness this run serves: $SIKSTACK_HARNESS (a bundle entry that forwarded here sets it), else the bundle
    this engine runs from, else Claude Code when its shell's CLAUDECODE=1 says so, else Antigravity when a session of
    it was recorded on this machine or its bundle is in its default folder (its shell sets no such variable), else
    Claude Code."""
    env = (os.environ.get(HARNESS_ENV) or "").strip()
    if env in HARNESSES:
        return env
    own = bundle_harness(HERE_ROOT)
    if own:
        return own
    if os.environ.get("CLAUDECODE") == "1":
        return "claude_code"
    if agy_root() is not None:
        return "antigravity"
    return "claude_code"


def harness_plugin_root(harness: str) -> Path:
    """The calling harness's own plugin folder, where its skills, playbooks and agents are: the root its session or a
    forwarding entry named ($SIKSTACK_HARNESS_ROOT: a Claude Code session's start names its own, `name_to_session`),
    else this engine's folder when it is that harness's bundle, else Antigravity's recorded root (`agy_root`), else
    this engine's folder (a plain terminal, which dispatches no agents)."""
    env_root = (os.environ.get(HARNESS_ROOT_ENV) or "").strip()
    if env_root and (os.environ.get(HARNESS_ENV) or "").strip() == harness and os.path.isdir(env_root):
        return Path(env_root)
    if bundle_harness(HERE_ROOT) == harness:
        return HERE_ROOT
    return (agy_root() if harness == "antigravity" else None) or HERE_ROOT


# ---------------------------------------------------------------------------------------------------- the wrappers

def wrapper_text(folder: Path, name: str) -> str:
    tail = " adapter" if name == "sikstack-adapter" else ""
    return (f"#!/bin/sh\n{SHARED_MARK}: the newest sikstack engine any harness on this machine carries, installed by a "
            f"session start (a later one replaces it; an older one never does). Edit nothing here.\n"
            f'engine="{folder}"\nexec python3 "$engine/{ENTRIES[name]}"{tail} "$@"\n')


def _wrapper(name: str):
    """(kind, text) of the file at ~/.local/bin/<name>: kind is "absent", "shared", "old" (an older setup's or
    builder's), or "foreign" (a file or symlink sikstack did not write)."""
    path = bin_dir() / name
    if path.is_symlink():
        return "foreign", None
    if not path.exists():
        return "absent", None
    if not path.is_file():
        return "foreign", None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "foreign", None
    if SHARED_MARK in text:
        return "shared", text
    if TERMINAL_MARK in text:
        return "old", text
    return "foreign", text


def current():
    """(version, folder) of the shared engine the `sikstack` wrapper names, when that folder is whole; else None."""
    kind, text = _wrapper("sikstack")
    if kind != "shared":
        return None
    m = ENGINE_LINE_RE.search(text or "")
    if not m:
        return None
    folder = Path(m.group(1))
    if not whole(folder):
        return None
    version = version_of(folder)
    return (version, folder) if vtuple(version) else None


def installed():
    """(version, folder) of the machine's shared engine: the later of the folder the `sikstack` wrapper names
    (`current`) and the newest whole `share/<version>/` (one whose engine.json names that version), so a removed or
    older-setup wrapper never hides a later folder; None when neither is there."""
    best = current()
    try:
        entries = list(share_dir().iterdir())
    except OSError:
        entries = []
    for entry in entries:
        v = vtuple(entry.name)
        if v is None or entry.is_symlink() or not whole(entry) or vtuple(version_of(entry)) != v:
            continue
        if best is None or v > vtuple(best[0]):
            best = (version_of(entry), entry)
    return best


def _replace(path: Path, text: str, mode: int = 0o755) -> None:
    """Write whole or not at all: a temp file beside it, then os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=path.name)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _write_wrappers(folder: Path) -> list:
    """Point both wrappers at `folder`: each one that is absent, an older setup's, or shared and naming another folder
    (a shared one naming `folder` is left byte for byte; a foreign one is never touched). The names written."""
    out = []
    for name in ENTRIES:
        kind, text = _wrapper(name)
        if kind == "foreign":
            continue
        named = ENGINE_LINE_RE.search(text or "") if kind == "shared" else None
        if named and Path(named.group(1)) == folder:
            continue
        _replace(bin_dir() / name, wrapper_text(folder, name))
        out.append(name)
    return out


# ------------------------------------------------------------------------------------------------------- the install

def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def code_hash(root: Path) -> str:
    """`sha256:<hex>` over every file under CODE_PARTS (path, then bytes; sorted by path; SKIP_DIRS left out): equal
    for two bundles of one release, whichever harness's."""
    files = []
    for part in CODE_PARTS:
        for dirpath, dirnames, filenames in os.walk(root / part):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            files.extend(Path(dirpath, f) for f in filenames)
    h = hashlib.sha256()
    for path in sorted(files, key=lambda p: p.relative_to(root).as_posix()):
        data = path.read_bytes()
        h.update(f"{path.relative_to(root).as_posix()}\0{len(data)}\0".encode("utf-8"))
        h.update(data)
    return "sha256:" + h.hexdigest()


def _copy_engine(bundle: Path, version: str, harness) -> Path:
    """`share/<version>/`, whole: copied from the bundle into `share/.tmp-*` and renamed on (a folder already whole
    there is kept; a broken one is moved aside first)."""
    share = share_dir()
    target = share / version
    if whole(target):
        return target
    if target.exists():
        _discard(target)
    tmp = share / f".tmp-{uuid.uuid4().hex}"
    tmp.mkdir()
    try:
        for part in ENGINE_PARTS:
            src = bundle / part
            if src.is_dir():
                shutil.copytree(src, tmp / part, symlinks=True, ignore=shutil.ignore_patterns(*SKIP_DIRS))
            elif src.is_file():
                shutil.copy2(src, tmp / part)
        (tmp / ENGINE_FILE).write_text(json.dumps({"name": manifest(bundle).get("name") or "sikstack",
                                                   "version": version, "from": harness, "source": str(bundle),
                                                   "code": code_hash(bundle), "at": _utc_now()}, indent=2) + "\n",
                                       encoding="utf-8")
        os.rename(tmp, target)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return target


def _discard(folder: Path) -> None:
    """Remove a folder so no reader ever sees half of it: renamed aside first, then deleted."""
    aside = folder.parent / f".tmp-gone-{uuid.uuid4().hex}"
    os.rename(folder, aside)
    shutil.rmtree(aside, ignore_errors=True)


def _reap(keep: Path) -> None:
    """Remove each `<version>/` retired more than REAP_AFTER ago and each stale `.tmp-*` (never `keep`)."""
    share, now = share_dir(), time.time()
    for entry in share.iterdir():
        try:
            if entry == keep or not entry.is_dir() or entry.is_symlink():
                continue
            if entry.name.startswith(".tmp-"):
                if now - entry.stat().st_mtime > TMP_STALE:
                    shutil.rmtree(entry, ignore_errors=True)
            elif vtuple(entry.name) and (entry / RETIRED_FILE).is_file() \
                    and now - (entry / RETIRED_FILE).stat().st_mtime > REAP_AFTER:
                _discard(entry)
        except OSError:
            continue


def _make_current(target: Path, others) -> None:
    """Make `target` the shared engine: never reaped while named, both wrappers on it, each other folder the wrappers
    or `installed` named marked retired (once: a later mark never extends its window), stale ones reaped."""
    try:
        (target / RETIRED_FILE).unlink()
    except OSError:
        pass
    _write_wrappers(target)
    for folder in {f for f in others if f is not None and f != target}:
        if whole(folder) and not (folder / RETIRED_FILE).exists():
            (folder / RETIRED_FILE).write_text(_utc_now() + "\n", encoding="utf-8")
    _reap(target)


def _settle_installed():
    """Under the lock: point the wrappers at `installed()` (a run from a shared folder, which has nothing to copy)."""
    if _wrapper("sikstack")[0] == "foreign":
        return None
    cur, have = current(), installed()
    if have:
        _make_current(have[1], (cur and cur[1],))
    return have


def install(bundle: Path = HERE_ROOT, harness=None) -> tuple:
    """Install `bundle`'s engine as the shared one when it is later than the installed one (`installed`, or none is);
    else point the wrappers back at the installed one when they do not name it. Returns (what, version now shared or
    None, why): what is "installed", "kept" (an equal or later one is there), "foreign" (a file sikstack did not write
    holds ~/.local/bin/sikstack) or "failed" (why says)."""
    harness = harness or bundle_harness(bundle)
    mine = version_of(bundle)
    if vtuple(mine) is None or bundle_harness(bundle) is None:
        return "failed", None, f"{bundle} is no harness plugin with an X.Y.Z version"
    share = share_dir()
    try:
        share.mkdir(parents=True, exist_ok=True)
        with open(share / ".lock", "a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if _wrapper("sikstack")[0] == "foreign":
                return "foreign", None, f"{home_shown(bin_dir() / 'sikstack')} is a file sikstack did not write"
            cur, have = current(), installed()
            if have and vtuple(have[0]) >= vtuple(mine):
                _make_current(have[1], (cur and cur[1],))
                return "kept", have[0], ""
            folder = _copy_engine(bundle, mine, harness)
            _make_current(folder, (cur and cur[1], have and have[1]))
            return "installed", mine, ""
    except OSError as exc:
        return "failed", (installed() or (None,))[0], f"{exc.strerror or exc}"


def record_harness(harness: str, root: Path) -> None:
    """Record Antigravity's plugin root and version (what the shared adapter prints paths into: `agy_root`). A Claude
    Code session names its own to its shell (`name_to_session`), so nothing is written for it. Never raises."""
    if harness != "antigravity":
        return
    try:
        _replace(share_dir().joinpath(*AGY_RECORD),
                 json.dumps({"root": str(root), "version": version_of(root), "at": _utc_now()}, indent=2) + "\n", 0o644)
    except OSError:
        pass


def skew_line(harness: str, mine, shared, why: str = "") -> str:
    """One advice line when the shared engine is later than this bundle or older than ENGINE_MIN; else ""."""
    name, how = HARNESS_NAME.get(harness, harness), UPDATE_HOW.get(harness, "update the plugin")
    if vtuple(shared) is None or vtuple(mine) is None:
        return ""
    if vtuple(shared) > vtuple(mine):
        return (f"sikstack: this machine's shared engine is {shared}, later than this {name} plugin ({mine}), and runs "
                f"its skills: update this plugin ({how}), then restart {name}.")
    if vtuple(shared) < vtuple(ENGINE_MIN):
        return (f"sikstack: this machine's shared engine is {shared}, older than this {name} plugin needs "
                f"({ENGINE_MIN}), and this session start could not replace it ({why or 'see ~/.local/bin/sikstack'}): "
                f"update this plugin ({how}), then restart {name}.")
    return ""


def code_line(harness: str, bundle: Path, mine) -> str:
    """One advice line when the shared engine is at this bundle's version but its engine.json records other code than
    this bundle's (CODE_PARTS); "" otherwise, and when an older engine.json records no hash. It names the drift and
    no folder to remove: the wrappers run that folder."""
    have = installed()
    if not have or vtuple(have[0]) != vtuple(mine):
        return ""
    data = _read_record(have[1] / ENGINE_FILE)
    code = data.get("code")
    if not isinstance(code, str) or not code or code == code_hash(bundle):
        return ""
    name = HARNESS_NAME.get(harness, harness)
    return (f"sikstack: this machine's shared engine {have[0]} came from {home_shown(data.get('source') or '?')} with "
            f"other code than this {name} plugin's {mine}: update the plugin that carries the local build, or give "
            f"that build a later version.")


def session_start(bundle: Path, harness: str) -> str:
    """The SessionStart hooks' part: record Antigravity's plugin root (`record_harness`; Claude Code's hook names its
    own to the session, `name_to_session`), install this bundle's engine when it is later than the shared one (or point missing or
    older-setup wrappers back at the installed one), and return the advice line ("" when none). Never raises; nothing
    here refuses."""
    try:
        record_harness(harness, bundle)
        mine = version_of(bundle)
        what, shared, why = install(bundle, harness)
        if what == "foreign":
            return ""
        return skew_line(harness, mine, shared, why) or code_line(harness, bundle, mine)
    except Exception:  # noqa: BLE001 - a session never fails for the shared install
        return ""


def setup_line() -> str:
    """`sikstack setup`'s terminal line: the shared wrappers, installed from the bundle setup runs from (or as they
    are, from the shared engine), and a PATH hint when ~/.local/bin is not on PATH."""
    if bundle_harness(HERE_ROOT):
        what, shared, why = install(HERE_ROOT)
    elif _wrapper("sikstack")[0] == "foreign":
        what, shared, why = "foreign", None, f"{home_shown(bin_dir() / 'sikstack')} is a file sikstack did not write"
    else:
        have = installed() and _locked(_settle_installed)
        what, shared, why = ("kept", have[0], "") if have else ("failed", None, "no shared engine is installed")
    where = home_shown(bin_dir())
    if what == "foreign":
        return f"terminal command: not written -- {why} (nothing was changed there)"
    if what == "failed":
        return f"terminal command: not written -- {why}"
    line = (f"terminal command: `sikstack` and `sikstack-adapter` in {where} run this machine's shared engine "
            f"{shared} ({home_shown(share_dir() / shared)}), the newest any harness here carries")
    real = os.path.realpath(str(bin_dir()))
    if not any(p and os.path.realpath(os.path.expanduser(p)) == real for p in os.environ.get("PATH", "").split(os.pathsep)):
        line += f" -- {where} is not on your PATH: add it to your shell profile to use it"
    return line


def _locked(fn):
    share_dir().mkdir(parents=True, exist_ok=True)
    with open(share_dir() / ".lock", "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return fn()


# ------------------------------------------------------------------------------------------------------ the callers

def follow_shared(entry) -> None:
    """Called first by the engine's and each adapter's entry when run as a script: when this engine is a harness's
    bundle and the shared engine is later than it, exec the shared engine's same entry (argv, environment and
    interpreter flags unchanged; $SIKSTACK_HARNESS and $SIKSTACK_HARNESS_ROOT name this bundle, so the shared adapter
    prints paths into it). Anything else (a shared folder, an equal or older shared engine, none, an entry not started
    as a file, a missing target, a failed exec) returns silently and the entry runs itself. The target is a shared
    folder, which never forwards, so nothing loops."""
    try:
        harness = bundle_harness(HERE_ROOT)
        if harness is None:
            return
        cur = current()
        mine = vtuple(version_of(HERE_ROOT))
        if not cur or mine is None or vtuple(cur[0]) <= mine:
            return
        script = Path(entry).resolve()
        if not sys.argv or Path(sys.argv[0]).resolve() != script:
            return
        target = cur[1] / script.relative_to(HERE_ROOT)
        if not target.is_file() or not sys.executable:
            return
        os.environ[HARNESS_ENV] = harness
        os.environ[HARNESS_ROOT_ENV] = str(HERE_ROOT)
        import subprocess  # noqa: PLC0415 -- only on a forward
        flags = subprocess._args_from_interpreter_flags()  # -I, -B, -X ... as this run was started
        os.execv(sys.executable, [sys.executable, *flags, str(target), *sys.argv[1:]])
    except Exception:  # noqa: BLE001 - any failure runs this engine, as before
        return


def adapter_main(argv: list) -> int:
    """The shared `sikstack-adapter`: the calling harness's adapter from this engine, told which harness it serves."""
    harness = calling_harness()
    target = HERE_ROOT / "adapters" / harness / "adapter.py"
    if not target.is_file():
        print(f"sikstack-adapter: this engine ({HERE_ROOT}) has no {HARNESS_NAME[harness]} adapter", file=sys.stderr)
        return 2
    os.environ[HARNESS_ENV] = harness
    os.execv(sys.executable, [sys.executable, str(target), *argv])
    return 2  # not reached


def session_notes_main(argv: list) -> int:
    """The Migration notes block for the workspace at argv[0] (a `.sikstack/`), as the session-start hooks print it."""
    if len(argv) != 1:
        return 2
    os.environ["SIKSTACK_ROOT"] = argv[0]
    sys.path.insert(0, str(HERE_ROOT / "scripts"))
    import wf_stamp  # noqa: PLC0415 -- the store finds its root at import
    block = wf_stamp.engine_session_notes(Path(argv[0]))
    sys.stdout.write(block if isinstance(block, str) else "")
    return 0


def cli_main(argv: list) -> int:
    sys.dont_write_bytecode = sys.dont_write_bytecode or getattr(sys, "pycache_prefix", None) is None  # as workflow.py
    cmd, rest = (argv[0], argv[1:]) if argv else ("", [])
    if cmd == "adapter":
        return adapter_main(rest)
    if cmd == "session-notes":
        follow_shared(__file__)
        return session_notes_main(rest)
    if cmd == "install":
        harness = rest[0] if rest and rest[0] in HARNESSES else bundle_harness(HERE_ROOT)
        if harness:
            record_harness(harness, HERE_ROOT)
        what, shared, why = install(HERE_ROOT, harness)
        print(f"shared engine: {what} {shared or ''}{(' -- ' + why) if why else ''}".rstrip())
        return 0 if what in ("installed", "kept") else 1
    print("usage: wf_shared.py adapter <args> | install [<harness>] | session-notes <state>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(cli_main(sys.argv[1:]))
