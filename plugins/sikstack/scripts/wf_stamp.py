"""The engine stamp and the engine's writes: the inbox applier's undo notes (`_CLOUD_UNDO`), the stamp, the changelog's
order and Migration notes, the `engine_*` guards every workspace writer crosses, `write_text` / `write_json`, and the
project-facts mirror. `_ENGINE`, `_CHANGELOG` and `_CLOUD_UNDO` live here; other modules read them as wf_stamp.<name>."""
from __future__ import annotations

import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

from wf_store import NESTED, NESTED_MARKER, nested_marker_problems, NESTED_PROBLEMS, PLUGIN_ROOT, ROOT, shown
from wf_model import (
    _one_line, PROJECT_FACT_KEYS, project_facts, PROJECT_FACTS_REL, _project_facts_worth, read_json, STAMP_WORKS_FILES,
)


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_cold": (
        'CACHE_DIR',
    ),
    "wf_cloud": (
        'CLOUD_DIR', 'cloud_linked',
    ),
}


def project_facts_mirror(marker: dict) -> None:
    """After a marker write in a linked checkout: works/project.json follows it (the commit step sends it)."""
    if NESTED is None or not cloud_linked():
        return
    path = ROOT / PROJECT_FACTS_REL
    if path.exists() or _project_facts_worth(marker):
        write_json(path, project_facts(marker))


def project_facts_fold() -> bool:
    """The begin step's, after its pull: sikstack's project facts into the local marker (and this process's NESTED), or
    works/project.json written from the marker when there is none and the marker has a fact to share. Returns True when
    it wrote the file. A stale process, or a fold that would leave a malformed marker, changes nothing."""
    if NESTED is None or NESTED_PROBLEMS or engine_verdict()["stale"]:
        return False
    path, marker_path = ROOT / PROJECT_FACTS_REL, ROOT / NESTED_MARKER
    try:
        marker = read_json(marker_path)
    except (OSError, ValueError):
        return False
    if not isinstance(marker, dict):
        return False
    if not path.is_file():
        if not _project_facts_worth(marker):
            return False
        write_json(path, project_facts(marker))
        return True
    try:
        facts = read_json(path)
    except (OSError, ValueError):
        facts = None
    if not isinstance(facts, dict):
        print(f"note: {shown(path)} is not a JSON object, so the project facts were not read from it", file=sys.stderr)
        return False
    folded = dict(marker)
    for key in PROJECT_FACT_KEYS:
        if key not in facts:
            continue
        if facts[key] is not None:
            folded[key] = facts[key]
        elif key != "commit_convention":
            folded.pop(key, None)
    if folded == marker:
        return False
    problems = nested_marker_problems(folded)
    if problems:
        print(f"note: the project facts in {shown(path)} would leave {shown(marker_path)} malformed ({'; '.join(problems)}), "
              "so they were not folded in", file=sys.stderr)
        return False
    write_json(marker_path, folded)
    NESTED.clear()
    NESTED.update(folded)
    return False


DEFAULT_REFRESH_ENV = "AGENTIC_WORKSPACE_REFRESHING_DEFAULT"


def installed_workspace_version():
    """The plugin's version (`.claude-plugin/plugin.json`), or None when it cannot be read."""
    try:
        version = read_json(PLUGIN_ROOT / ".claude-plugin" / "plugin.json").get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return version if isinstance(version, str) and version.strip() else None


# Cloud mode's agenda inbox applier runs each web change as its agenda command in-process; while it does, every
# file the command is about to write (write_text, append_event) has its prior bytes noted here first, so a command
# that crashes midway can be undone to the tree it found. None, the default, outside that one call: nothing noted.
_CLOUD_UNDO = None


def _cloud_undo_note(path: Path) -> None:
    if _CLOUD_UNDO is None:
        return
    key = str(path)
    if key not in _CLOUD_UNDO:
        try:
            _CLOUD_UNDO[key] = path.read_bytes() if path.is_file() else None
        except OSError:
            _CLOUD_UNDO[key] = False  # unreadable: never restored blind (the undo's rescan names what is left)


# The engine stamp: works/engine.json = {"version": "<plugin.json version>"}, the plugin release that last wrote this
# workspace (a tracked truth file, synced in cloud mode; never works/.workspace-version.json, which migrate reads as an
# install before v102). Its verdict is taken once per process, at the command boundary (workflow.run, and in a linked
# checkout after the begin step's pull: cloud_rebuild, the inbox step, cloud_boundary, cloud_fail_open), before the
# command runs, and kept in _ENGINE, which every workspace writer reads:
# - stale (the stamp is a later release than this engine, or unreadable): the rebuild returns at once, a write that
#   would change a file refuses in one line (ENGINE_REFUSAL, exit 1), a same-bytes write writes nothing, and a command
#   that wrote nothing ends with one warning line on stderr (ENGINE_WARNING). No command is marked read or write, but
#   the refusal comes before any of a command's effects, its remote and bookkeeping ones included: the commands with
#   effects past these writers refuse up front (engine_refuse_stale), a linked command's commit step sends nothing,
#   and the web inbox is left pending, never answered refused (sync and an online unlink judge after their pull).
# - older or missing: the first real change of the process (bytes that differ, an event, a raw mutation) writes the
#   stamp at this engine's version first, and records (old, new) in _ENGINE["raised"] for the Migration notes; `old` is
#   the stamp, or with none the backlog's `sikstack version:` line read at the boundary (works/backlog.md, else the
#   root backlog.md 0.6.0 and 0.7.0 wrote; pre_stamp_start), else None. The fallback never refuses. A line equal to
#   this engine owes nothing: the stamp is raised silently (old == new records nothing) and the hook prints no block.
# Order is release order: the running plugin's changelog headings (`## <version> — <date>`, newest first; changelog_text:
# CHANGELOG.md, then its archive changelog/); a version
# it does not list was written by a later release. Unreadable: a semver tuple compare. With no running version
# (plugin.json unreadable) nothing is judged. Writes outside the workspace (the plugin's data, the scratchpad, init
# before a workspace exists) and its local bookkeeping (ENGINE_LOCAL_DIRS, untracked) are never guarded. In the
# default-checkout refresh (DEFAULT_REFRESH_ENV) the stamp is never raised, a stale verdict stays silent, and on an
# unstamped workspace the rebuilt backlog keeps the version its line held (backlog_version_line).
ENGINE_STAMP_REL = "works/engine.json"
# Never guarded: cloud mode's bookkeeping (wf_cloud CLOUD_DIR) and the cold reads' cache (wf_cold CACHE_DIR), both
# excluded from git and bound through SEAMS, and the repo's git dir (a change to the repo itself is guarded where it is
# made: _git's mutations and the worktree exclude line).
ENGINE_LOCAL_DIRS = (".git",)
ENGINE_BACKLOG_RE = re.compile(r"^- sikstack version: `([^`\n]*)`", re.M)
ENGINE_CHANGELOG_RE = re.compile(r"^## (\S+) — ", re.M)
ENGINE_REFUSAL = ("sikstack {running} is older than sikstack {stamp}, which last wrote this workspace ({where}), so it "
                  "writes nothing: restart Claude Code to load the updated plugin, after updating it first if this machine's "
                  "install is older (`claude plugin update sikstack@sikstack`) -- nothing was written (on a deliberate "
                  "rollback to {running}: set that file's version to \"{running}\" and commit it)")
ENGINE_UNREADABLE = ("{where} is not {{\"version\": \"<version>\"}} ({why}), so sikstack {running} writes nothing -- "
                     "nothing was written (fix the file; to keep this engine: set its version to \"{running}\" and commit it)")
ENGINE_WARNING = ("warning: sikstack {running} is older than sikstack {stamp}, which last wrote this workspace ({where}): "
                  "this command ran read-only and rebuilt nothing; restart Claude Code to load the updated plugin, after "
                  "updating it first if this machine's install is older (`claude plugin update sikstack@sikstack`)")
_ENGINE = None
_CHANGELOG = []  # [versions] once read (None: unreadable); empty: not read yet


# The engine's origin (P131): in a linked checkout (cloud_linked) the stamp is shared, so an engine Claude Code did not
# install (a branch's, a --plugin-dir one) whose version differs from the stamp is stale too, whichever way it differs:
# it writes nothing and sends nothing, through the same `stale` state, with its own lines (ENGINE_ORIGIN_*). The
# installed engine keeps the rule above. "Installed": PLUGIN_ROOT is the resolved installPath of a sikstack@sikstack row
# in Claude Code's installed_plugins.json, where wf_setup.installed_plugins_file finds it (the ~/.local/bin launcher's
# file: $CLAUDE_CODE_PLUGIN_CACHE_DIR's, else ${CLAUDE_CONFIG_DIR:-~/.claude}/plugins'); an absent or unreadable file
# installs nothing. ENGINE_RAISE_ENV=1 lets any engine take the installed one's path (an
# upgrade from source). engine_judge_held applies the rule to a stamp sikstack holds, and engine_judge_linking, at
# link, to the disk's stamp, the one a link would send. A local (unlinked) workspace never reads the file.
ENGINE_RAISE_ENV = "SIKSTACK_ENGINE_RAISE"
INSTALLED_PLUGIN_KEY = "sikstack@sikstack"
ENGINE_ORIGIN_RELATION = {
    "older": "is older than sikstack {stamp}, which last wrote this workspace ({where})",
    "newer": "is a later release than sikstack {stamp}, which last wrote this workspace ({where})",
    "none": "finds no stamp in this workspace ({where})",
}
ENGINE_ORIGIN_WHO = ("and is not the sikstack Claude Code installed, which a linked workspace needs (this one runs from "
                     "{path}; installed: {installed})")
ENGINE_ORIGIN_FIX = {
    "older": f"run the installed `sikstack` instead ({ENGINE_RAISE_ENV}=1 lets an engine that is not installed raise "
             "the stamp, never write under a later one)",
    "newer": f"run the installed `sikstack` instead, or set {ENGINE_RAISE_ENV}=1 to let this engine raise the stamp to "
             "{running}",
}
ENGINE_ORIGIN_REFUSAL = "sikstack {running} {relation}, {who}, so it writes nothing: {fix} -- nothing was written"
ENGINE_ORIGIN_WARNING = ("warning: sikstack {running} {relation}, {who}: this command ran read-only and rebuilt "
                         "nothing; {fix}")
_INSTALLED = []  # [(installed roots, the one shown)] once read; empty: not read yet


def installed_engine_roots() -> tuple:
    """(the resolved installPath of every sikstack@sikstack row Claude Code lists, the one to show: the user row's
    first, as the launcher picks it, else None). An absent, unreadable or malformed file lists none, never raising."""
    if _INSTALLED:
        return _INSTALLED[0]
    import wf_setup  # no workspace module: the one rule for where Claude Code keeps the file
    roots, rows = [], []
    try:
        with open(wf_setup.installed_plugins_file(), encoding="utf-8") as f:
            data = json.load(f)
        plugins = data.get("plugins") if isinstance(data, dict) else None
        rows = plugins.get(INSTALLED_PLUGIN_KEY) if isinstance(plugins, dict) else None
        rows = [r for r in rows if isinstance(r, dict) and isinstance(r.get("installPath"), str)
                and r["installPath"].strip()] if isinstance(rows, list) else []
        rows.sort(key=lambda row: row.get("scope") != "user")
        for row in rows:
            try:
                roots.append(Path(os.path.expanduser(row["installPath"].strip())).resolve())
            except (OSError, RuntimeError, ValueError):
                continue
    except (OSError, ValueError):
        roots = []
    _INSTALLED.append((tuple(roots), str(roots[0]) if roots else None))
    return _INSTALLED[0]


def engine_origin(stamp):
    """None when this engine may write over `stamp` (a version, or None for no stamp) by the stamp's own rule: the
    stamp is its version, it is the installed engine, or ENGINE_RAISE_ENV is 1. Else what its refusal names:
    {"path", "installed", "kind"} (kind: older, newer or none)."""
    running = installed_workspace_version()
    if running is None or stamp == running or os.environ.get(ENGINE_RAISE_ENV) == "1":
        return None
    roots, shown_root = installed_engine_roots()
    try:
        here = PLUGIN_ROOT.resolve()
    except (OSError, RuntimeError):
        here = PLUGIN_ROOT
    if here in roots:
        return None
    relation = release_cmp(stamp, running) if stamp is not None else None
    kind = "none" if stamp is None else ("newer" if relation is not None and relation < 0 else "older")
    return {"path": str(here), "installed": shown_root or "none", "kind": kind}


def _engine_origin_parts(state: dict, where: str) -> dict:
    origin = state["origin"]
    fix = ENGINE_ORIGIN_FIX["older" if origin["kind"] == "older" else "newer"]
    return {"running": state["running"],
            "relation": ENGINE_ORIGIN_RELATION[origin["kind"]].format(stamp=state["stamp"], where=where),
            "who": ENGINE_ORIGIN_WHO.format(path=origin["path"], installed=origin["installed"]),
            "fix": fix.format(running=state["running"])}


# The Migration notes an update owes (P85): every release after the workspace's last writer up to this engine that
# carries a `**Migration notes**` line, newest first, walked in the CHANGELOG's order. The session-start hook prints
# the block after the contract card (engine_session_notes, rooted by the hook, which has no verdict), and the first
# command that raises the stamp prints the same block on stderr once it ends (engine_raised_notes). At most
# ENGINE_NOTES_CAP characters, cut at whole lines with a pointer at the running plugin's CHANGELOG.md and changelog/.
ENGINE_NOTES_CAP = 2000
ENGINE_NOTES_HEAD = ("sikstack updated from {old} to {new} in this workspace: the Migration notes below may need manual "
                     "steps. Tell the operator, and run a step only on their word.")
ENGINE_NOTES_NONE = "sikstack updated from {old} to {new}: no release in between needs a manual step."
ENGINE_NOTES_CUT = "(cut to fit: the rest is under each release's Migration notes in {changelog})"
ENGINE_NOTES_UNREAD = ("sikstack updated from {old} to {new}, but {changelog} could not be read: its Migration notes may "
                       "need manual steps. Tell the operator, and run a step only on their word.")
ENGINE_NOTES_UNKNOWN = ("this workspace has no record of the sikstack release that last wrote it ({new} now): the "
                        "Migration notes in {changelog} may need manual steps. Tell the operator, and run a step only on "
                        "their word.")
ENGINE_NEWER_LINE = ("this workspace was last written by sikstack {stamp}, newer than this install's {running}: update the "
                     "plugin (`claude plugin update sikstack@sikstack`), then restart Claude Code")
ENGINE_NOTE_RE = re.compile(r"^(- )?\*\*Migration notes(?::\*\*|\.\*\*|\*\*[:.])\s*(.*)$")


def changelog_text(plugin_root=None) -> str:
    """The plugin's whole changelog, newest first, the one reader of it: CHANGELOG.md, then its archive's
    changelog/NN.md in descending NN (the oldest releases move there whole when CHANGELOG.md would pass the file cap's 40,960 B warning line).
    Raises OSError or UnicodeDecodeError as a read does, and FileNotFoundError when the archive's NN.md are not
    numbered 01 up without a gap, or when the text does not reach v1, the first release (as with no archive)."""
    root = plugin_root or PLUGIN_ROOT
    archive = sorted((p for p in (root / "changelog").glob("*.md") if p.stem.isdigit()), key=lambda p: int(p.stem), reverse=True)
    if [int(p.stem) for p in archive] != list(range(len(archive), 0, -1)):
        raise FileNotFoundError(f"{root / 'changelog'}: its NN.md files are not numbered 01 to {len(archive):02d}")
    text = "".join(p.read_text(encoding="utf-8") for p in [root / "CHANGELOG.md", *archive])
    if "\n## v1 — " not in text:
        raise FileNotFoundError(f"{root / 'CHANGELOG.md'} and {root / 'changelog'}/ do not reach v1, the first release")
    return text


def changelog_versions():
    """The running plugin's releases, newest first, from its changelog's headings; None when it cannot be read."""
    if not _CHANGELOG:
        try:
            text = changelog_text()
            _CHANGELOG.append(ENGINE_CHANGELOG_RE.findall(text) or None)
        except (OSError, UnicodeDecodeError):
            _CHANGELOG.append(None)
    return _CHANGELOG[0]


def _semver(value):
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", value.strip()) if isinstance(value, str) else None
    return tuple(int(n) for n in match.group(1).split(".")) if match else None


def release_cmp(a: str, b: str):
    """Negative when release `a` came before `b`, 0 when they are one, positive when `a` came after; None when it
    cannot be told. By the running CHANGELOG's order (a version it does not list is a later release than every one
    it does); with the CHANGELOG unreadable, or neither listed, by a semver tuple compare."""
    if a == b:
        return 0
    order = changelog_versions()
    if order:
        ia = order.index(a) if a in order else None
        ib = order.index(b) if b in order else None
        if ia is not None and ib is not None:
            return ib - ia
        if ia is not None or ib is not None:
            return 1 if ia is None else -1
    sa, sb = _semver(a), _semver(b)
    if sa is None or sb is None:
        return None
    return (sa > sb) - (sa < sb)


def read_engine_stamp(root: Path = None):
    """(version, why): the stamp's version, or (None, None) with no file, or (None, why) when it is unreadable."""
    path = (root or ROOT) / ENGINE_STAMP_REL
    if not path.is_file():
        return None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"{exc.__class__.__name__}: {_one_line(str(exc))[:80]}"
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or not version.strip():
        return None, "no version string"
    return version.strip(), None


def _backlog_version(root: Path = None):
    """The `- sikstack version:` line of the backlog an older engine left (works/, else the root's), or None."""
    for rel in ("works/backlog.md", "backlog.md"):
        try:
            match = ENGINE_BACKLOG_RE.search(((root or ROOT) / rel).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        if match:
            return match.group(1).strip()
    return None


def pre_stamp_start(running: str, root: Path = None) -> tuple:
    """With no stamp, where the Migration notes start, from the backlog line an older engine left (the one derivation
    the hook, the verdict and the raise share): ("older", X) for a listed release X before `running` (the notes from
    X); ("equal", running) for the running release itself (nothing owed: the stamp is raised silently); ("unknown",
    None) for no line, `unknown`, a version the running CHANGELOG does not list, or a later one (the pointer line)."""
    line = _backlog_version(root)
    if not line or line == "unknown":
        return "unknown", None
    if line == running:
        return "equal", running
    order = changelog_versions()
    if order is not None and line not in order:
        return "unknown", None
    relation = release_cmp(line, running)
    return ("older", line) if relation is not None and relation < 0 else ("unknown", None)


def engine_may_raise() -> bool:
    """False in a process that may not raise the stamp: the default-checkout refresh (DEFAULT_REFRESH_ENV)."""
    return not os.environ.get(DEFAULT_REFRESH_ENV)


def backlog_version_line():
    """The version the rebuilt backlog's `sikstack version:` line shows (None: `unknown`): the running one in every
    process that may raise the stamp, or once a stamp exists; in one that may not (the refresh) on an unstamped
    workspace, the version the line already holds, so the older release the Migration notes start from survives."""
    running = installed_workspace_version()
    if engine_may_raise() or (ROOT / ENGINE_STAMP_REL).exists():
        return running
    held = _backlog_version()
    return None if held in (None, "unknown") else held


def _changelog_notes(text: str) -> dict:
    """{version: its Migration notes text} for each CHANGELOG release that carries one, as a list item (its wrapped
    lines indented) or as a paragraph of its own (running to the next blank line): wrapped lines joined, a nested
    list item kept on its own line."""
    notes, heads = {}, list(ENGINE_CHANGELOG_RE.finditer(text))
    for n, head in enumerate(heads):
        body = text[head.end():heads[n + 1].start() if n + 1 < len(heads) else len(text)].split("\n")
        for i, line in enumerate(body):
            match = ENGINE_NOTE_RE.match(line)
            if not match:
                continue
            item, parts = bool(match.group(1)), [match.group(2).strip()]
            for more in body[i + 1:]:
                if not more.strip() or (item and not more.startswith(" ")):
                    break
                if more.lstrip().startswith("- "):
                    parts.append("\n  " + more.strip())
                else:
                    parts[-1] += " " + more.strip()
            notes[head.group(1)] = "".join(parts)
            break
    return notes


def migration_notes(old, new: str) -> str:
    """The block of Migration notes from release `old` (exclusive) up to `new`, ending in a newline."""
    changelog = f"{PLUGIN_ROOT / 'CHANGELOG.md'} and {PLUGIN_ROOT / 'changelog'}/"
    if old is None:
        return ENGINE_NOTES_UNKNOWN.format(new=new, changelog=changelog) + "\n"
    try:
        text = changelog_text()
    except (OSError, UnicodeDecodeError):
        return ENGINE_NOTES_UNREAD.format(old=old, new=new, changelog=changelog) + "\n"
    order = ENGINE_CHANGELOG_RE.findall(text)
    if old not in order:
        return ENGINE_NOTES_UNKNOWN.format(new=new, changelog=changelog) + "\n"
    span = order[order.index(new) if new in order else 0:order.index(old)]
    found = _changelog_notes(text)
    items = [f"- {version}: {found[version]}" for version in span if version in found]
    if not items:
        return ENGINE_NOTES_NONE.format(old=old, new=new) + "\n"
    cut = ENGINE_NOTES_CUT.format(changelog=changelog)
    lines = [ENGINE_NOTES_HEAD.format(old=old, new=new)] + "\n".join(items).split("\n")
    if sum(len(line) + 1 for line in lines) <= ENGINE_NOTES_CAP:
        return "\n".join(lines) + "\n"
    kept, used = [], len(cut) + 1
    for line in lines:
        if used + len(line) + 1 > ENGINE_NOTES_CAP:
            break
        kept.append(line)
        used += len(line) + 1
    return "\n".join(kept + [cut]) + "\n"


def engine_session_notes(root: Path) -> str:
    """What the session-start hook prints after the card for the workspace at `root`: the Migration notes when the
    stamp (else the pre-stamp backlog line) is an older release than this engine, the update line when it is a later
    one, else "" (an equal or unreadable stamp, or no running version)."""
    running = installed_workspace_version()
    if running is None:
        return ""
    stamp, why = read_engine_stamp(root)
    if why is not None:
        return ""
    if stamp is None:
        kind, old = pre_stamp_start(running, root)
        return "" if kind == "equal" else migration_notes(old, running)
    relation = release_cmp(stamp, running)
    if relation is not None and relation > 0:
        return ENGINE_NEWER_LINE.format(stamp=stamp, running=running) + "\n"
    return migration_notes(stamp, running) if relation is not None and relation < 0 else ""


def engine_raised_notes() -> None:
    """Once the command ends, in the process that raised the stamp: the same Migration notes, on stderr, once."""
    state = _ENGINE
    if state is None or not state["raised"] or state.get("noted"):
        return
    state["noted"] = True
    try:
        block = migration_notes(*state["raised"])
    except Exception:  # noqa: BLE001 - the notes never fail the command that raised
        return
    sys.stdout.flush()
    sys.stderr.write(block)


def engine_verdict() -> dict:
    """Take this process's verdict on the stamp, once (later calls return it unchanged)."""
    global _ENGINE
    if _ENGINE is not None:
        return _ENGINE
    running = installed_workspace_version()
    refreshing = not engine_may_raise()
    state = {"running": running, "stamp": None, "why": None, "stale": False, "pending": False, "old": None,
             "raised": None, "refused": False, "warned": False, "silent": refreshing, "raise_ok": not refreshing,
             "origin": None}
    if running is not None:
        stamp, why = read_engine_stamp()
        state["stamp"], state["why"] = stamp, why
        origin = engine_origin(stamp) if why is None and stamp != running and cloud_linked() else None
        if why is not None:
            state["stale"] = True
        elif origin is not None:  # linked, and not the installed engine: a differing stamp is never written over
            state["stale"], state["origin"] = True, origin
        elif stamp is not None:
            relation = release_cmp(stamp, running)
            if relation is None or relation > 0:
                state["stale"] = True
            elif relation < 0:
                state["pending"], state["old"] = True, stamp
        else:  # no stamp yet: an older engine's backlog line, read before any rebuild rewrites it, seeds `old`
            state["pending"] = True
            state["old"] = pre_stamp_start(running)[1]  # equal: old is the running release, so nothing is owed
    _ENGINE = state
    return state


def engine_stale() -> bool:
    return _ENGINE is not None and _ENGINE["stale"]


def engine_refuse_stale(where: str = None) -> None:
    """Take the verdict now, and refuse a stale process here, in the one line a write gets. A command with effects past
    the workspace's guarded writers calls it before the first of them: a request that changes sikstack, the link's
    bookkeeping (CLOUD_DIR, the [cloud] table, an old [design] table link drops), the user's key file, an install's
    connect code. Those are link (and its old name sign-in), unlink (both forms) and sync --keep (tests/static_pins_engine.py
    pins each one's order); design-link, retired since 0.14.0, writes nothing."""
    state = engine_verdict()
    if state["stale"]:
        state["refused"] = True
        raise SystemExit(engine_refusal(where or state.get("where")))


def engine_judge_held(data, where: str) -> None:
    """Fold a stamp held off this disk into the verdict: sikstack's copy, read before link joins a workspace there or
    sync --keep resolves against it. One from a later release than this engine, or unreadable, makes the process
    stale (named by `where`), so engine_refuse_stale then refuses; None (sikstack holds no stamp) changes nothing."""
    state = engine_verdict()
    if data is None or state["running"] is None or state["stale"]:
        return
    try:
        parsed = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
        version = parsed.get("version") if isinstance(parsed, dict) else None
        why = None if isinstance(version, str) and version.strip() else "no version string"
    except (UnicodeDecodeError, ValueError) as exc:
        version, why = None, f"{exc.__class__.__name__}: {_one_line(str(exc))[:80]}"
    if why is not None:
        state.update(stale=True, why=why, pending=False, where=where)
        return
    origin = engine_origin(version.strip())  # the held stamp is the shared one: the origin rule judges it too
    if origin is not None:
        state.update(stale=True, stamp=version.strip(), why=None, pending=False, where=where, origin=origin)
        return
    relation = release_cmp(version.strip(), state["running"])
    if relation is None or relation > 0:
        state.update(stale=True, stamp=version.strip(), why=None, pending=False, where=where)


def engine_judge_linking() -> None:
    """link, before its first effect: the checkout is about to be linked, so the disk's stamp (the one a link uploads or
    keeps) is judged by the origin rule now, as engine_verdict judges a linked checkout's. engine_refuse_stale follows."""
    state = engine_verdict()
    if state["running"] is None or state["stale"] or state["why"] is not None:
        return
    origin = engine_origin(state["stamp"])
    if origin is not None:
        state.update(stale=True, pending=False, origin=origin)


def engine_refusal(where: str = None) -> str:
    where = where or shown(ROOT / ENGINE_STAMP_REL)
    if _ENGINE.get("origin") is not None:
        return ENGINE_ORIGIN_REFUSAL.format(**_engine_origin_parts(_ENGINE, where))
    if _ENGINE["why"] is not None:
        return ENGINE_UNREADABLE.format(where=where, why=_ENGINE["why"], running=_ENGINE["running"])
    return ENGINE_REFUSAL.format(running=_ENGINE["running"], stamp=_ENGINE["stamp"], where=where)


def engine_warn() -> None:
    """The stale read's one warning line, on stderr, once per process (never after a refusal, never in the refresh)."""
    state = _ENGINE
    if state is None or not state["stale"] or state["refused"] or state["warned"] or state["silent"]:
        return
    state["warned"] = True
    where = shown(ROOT / ENGINE_STAMP_REL)
    if state.get("origin") is not None:
        line = ENGINE_ORIGIN_WARNING.format(**_engine_origin_parts(state, where))
    elif state["why"] is not None:
        line = f"warning: {where} is unreadable ({state['why']}): this command ran read-only and rebuilt nothing"
    else:
        line = ENGINE_WARNING.format(running=state["running"], stamp=state["stamp"], where=where)
    sys.stdout.flush()
    print(line, file=sys.stderr)


def _engine_in_scope(path) -> bool:
    """True for a path inside the workspace (ROOT) and outside its local bookkeeping."""
    try:
        rel = Path(os.path.abspath(str(path))).relative_to(ROOT)
    except ValueError:
        return False
    return not (rel.parts and rel.parts[0] in (CLOUD_DIR, CACHE_DIR) + ENGINE_LOCAL_DIRS)


def engine_mutation(path=None) -> None:
    """Every workspace writer calls this before it changes anything: a stale process refuses (exit 1), and the
    process's first real change under a newer engine raises the stamp first. `path` None: a change to the
    workspace's own git repo (a commit, a worktree, its exclude file)."""
    state = _ENGINE
    if state is None or (path is not None and not _engine_in_scope(path)):
        return
    if state["stale"]:
        state["refused"] = True
        raise SystemExit(engine_refusal())
    if state["pending"] and state["raise_ok"]:
        state["pending"] = False
        old, new = state["old"], state["running"]
        target = ROOT / ENGINE_STAMP_REL
        if _CLOUD_UNDO is not None:
            _cloud_undo_note(target)
        _write_text_raw(target, json.dumps({"version": new}, indent=2) + "\n")
        state["raised"] = (old, new) if old != new else None  # it already held this release: raised silently


def engine_write(path: Path, text: str) -> bool:
    """write_text's guard: False when the write must be skipped (a stale process writing the bytes already there)."""
    state = _ENGINE
    if state is None or not (state["stale"] or state["pending"]) or not _engine_in_scope(path):
        return True
    try:
        same = path.is_file() and path.read_text(encoding="utf-8") == text
    except (OSError, UnicodeDecodeError):
        same = False
    if same:
        return not state["stale"]  # a same-bytes rewrite never raises the stamp, and a stale one writes nothing
    engine_mutation(path)
    return True


def engine_resolve_merge(parents: list) -> None:
    """`worktree merge-finish`: the stamp after a merge is the latest release of the disk's and the merged parents'
    (a conflict in it was resolved by taking either side). One later than this engine refuses like any stale write;
    else the stamp is raised now, to this engine's version, with `old` the latest the workspace held."""
    state = _ENGINE
    if state is None or state["running"] is None:
        return
    if state["stale"]:  # merge-finish regenerates, so an older engine than the stamp refuses it whole
        state["refused"] = True
        raise SystemExit(engine_refusal())
    held = [v for v in [state["stamp"], *parents] if isinstance(v, str) and v.strip()]
    latest = None
    for version in held:
        if latest is None or (release_cmp(version, latest) or 0) > 0:
            latest = version
    if latest is None:
        return
    relation = release_cmp(latest, state["running"])
    if relation is None or relation > 0:
        state.update(stale=True, stamp=latest, why=None, pending=False)
        state["refused"] = True
        raise SystemExit(engine_refusal(f"{shown(ROOT / ENGINE_STAMP_REL)}, on one side of the merge"))
    if read_engine_stamp()[0] == state["running"]:
        return
    state.update(pending=True, old=latest)
    engine_mutation(ROOT / ENGINE_STAMP_REL)  # a merged side already at this version: nothing is recorded raised


def stamp_works_files() -> tuple:
    """What a worktree stamp commit carries besides the phase folder: STAMP_WORKS_FILES, plus the stamp once it exists."""
    return STAMP_WORKS_FILES + ((ENGINE_STAMP_REL,) if (ROOT / ENGINE_STAMP_REL).is_file() else ())


def write_text(path: Path, text: str, executable: bool = False) -> None:
    if _ENGINE is not None and not engine_write(path, text):
        return
    _write_text_raw(path, text, executable)


def _write_text_raw(path: Path, text: str, executable: bool = False) -> None:
    if _CLOUD_UNDO is not None:
        _cloud_undo_note(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=path.name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        if executable:
            os.chmod(tmp, os.stat(tmp).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_json(path: Path, data: object) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def write_json_stamped(path: Path, data: dict, key: str, stamp: str) -> dict:
    """Write a generated JSON file whose `key` stamps when it was built, unless nothing but that
    stamp would change: then write nothing and keep the old stamp. So a read (`next`,
    a plain `rebuild`) leaves these tracked files, and the tree, unchanged; the stamp moves only
    with a real change (v74). Returns `data` holding the stamp that is on disk."""
    try:
        old = read_json(path)
    except (OSError, ValueError):
        old = None
    if isinstance(old, dict) and key in old and {k: v for k, v in old.items() if k != key} == {k: v for k, v in data.items() if k != key}:
        data[key] = old[key]
        return data
    data[key] = stamp
    write_json(path, data)
    return data
