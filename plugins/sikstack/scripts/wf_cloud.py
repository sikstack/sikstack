"""Cloud mode (link, unlink, sync, mark-committed and the command boundary), moved as is from the one-file
engine. Imports wf_store, wf_git, wf_agenda (one name) and wf_net (the transport and the device sign-in, which moved
there to need no workspace); the parser it re-runs inbox entries with is a seam bound by the entry."""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import posixpath
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
import wf_store  # noqa: E402 -- the inbox applier sets its _CLOUD_UNDO (write_text's undo notes)
import wf_cold  # noqa: E402 -- the cache: the eviction keeps an archived phase.json there; the hook's reads go lenient

from wf_store import (  # noqa: E402
    _git, _git_available, _git_dir, _meter_ts, _one_line, _one_line_usage_errors, _worktree_entries, AGENDA,
    AGENDA_ID_RE, all_active_phases, append_event, current_stream, ENGINE, engine_judge_held, engine_refuse_stale,
    DEFAULT_REFRESH_ENV, engine_verdict, ENGINE_STAMP_REL, GENERATED_FILES, HOST_ROOT,
    RETIRED_GENERATED_FILES,
    installed_workspace_version, NESTED, normalize_id_args, now_iso, phase_dirs, phase_execution, phase_in_flight,
    project_facts_fold, read_json, rebuild_index_and_state, require_slice, ROOT, ROOT_ENV, shown, write_json, write_text,
)
from wf_git import (  # noqa: E402
    _in_worktree_set,
)
from wf_agenda import (  # noqa: E402 -- the item file name form the inbox's item kinds are checked against
    ENTRY_NAME_RE,
)
from wf_net import (  # noqa: E402 -- the transport and the device sign-in, moved there (no workspace)
    _CloudStall, _CloudWire, _cloud_handlers, _cloud_wait, CLOUD_HOOK_BUDGET, cloud_device_sign_in, SIGNIN_DIR,
    SIGNIN_WAIT,
)

# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "workflow": (
        'build_parser',
    ),
}


# ---------------------------------------------------------------------------
# Cloud mode: sikstack holds this workspace's truth and the disk is its copy. A checkout is linked exactly
# when `.sikstack/config.toml` holds a [cloud] table ({schema, server, org_id, project_id, linked_at}; no key; the
# bookkeeping below stays in `.hi2vi/`, which only `sikstack migrate` reads a link.json from). Without
# it `main()` calls the command exactly as before: nothing below is read, imported or run, and no socket
# is opened. With it, the command boundary syncs: before the command, a fast-forward pull of what changed
# in sikstack (then the generated files are rebuilt); the command runs unchanged against the disk; after it,
# every truth-set difference against `.hi2vi/base.json` (the last-synced head, and each path's rev and sha256),
# in all-or-nothing batches sent in order (over CLOUD_BATCH_MAX a change splits; a 409 on a later batch leaves the
# earlier ones landed). Diffing the tree, not wrapping writes, also catches the files
# agents write with their own tools (plan.md, result.md, topics/), which ride the next batch as `carried`.
# The wire is sikstack's workspace API under /api/workspace/<project_id>/: head, manifest?since=, fetch and
# commit, with the workspace key only as a Bearer header, read from the user's config, never from argv.
CLOUD_DIR = ".hi2vi"
CLOUD_SCHEMA = 1
CLOUD_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
# The append-only files (the union files of .gitattributes): synced as appended lines, never as revisions.
CLOUD_APPEND_RE = re.compile(r"works/events\.jsonl")
CLOUD_DERIVED = ("works/state.json", "works/index.json")  # sent with every batch as the latest projection only
CLOUD_RACY_NS = 2_000_000_000  # a stat-cache entry this close to the clock is hashed again next time
CLOUD_BATCH_MAX = 8_000_000  # bytes per batch as sent: sikstack answers 413 above 8 MiB, so a bigger change splits
# The two lock waits run on wf_net's test-only clock (_cloud_wait), as the transport's limits do.
CLOUD_LOCK_WAIT = _cloud_wait(120.0)  # seconds a command waits for another command of this checkout before it refuses
CLOUD_HOOK_LOCK_WAIT = _cloud_wait(5.0)  # the session hook's wait: it never holds a session start for long
CLOUD_FAIL_OPEN = ("compact-resume",)  # the adapter's SessionStart hook (adapters/claude_code/adapter.py compact-resume, through
# workflow.run): a cloud stop is a note, the command runs on the disk
CLOUD_FETCH_PATHS = 5000  # paths per P3 request (sikstack takes at most 20,000 and pages its answer by bytes)
# The safety half. One engine process per checkout: `fcntl.flock` on `.hi2vi/lock` around the whole boundary
# (begin, command, commit). A journal, `.hi2vi/journal.json`, names every interrupted state: `running` from the
# begin step's end until the commit step clears it (a command that died midway: the next command refuses and
# names sync), and `pushing` with the batch ids still to send (their bodies in `.hi2vi/outbox/`), from just
# before the push until the base is updated, so a lost answer is resent with the same batch_id, which sikstack
# applies once. A pull needs no journal: a revisioned file it wrote equals the cloud's sha, which reads as "same";
# it never writes an append file (the event log is cold: sikstack keeps other checkouts' lines); and a pull stopped
# by a write error records in base.json what it wrote before it stopped. (An engine before 0.4.0 merged the log in
# its pull under a `pulling` write-ahead record; cloud_settle_pull still settles one left in base.json.) Eviction
# needs none either: an evicted file stays in the base, and an event log rewritten to its unsent tail before its
# offset was saved is settled against sikstack's copy (CloudSession.settle_appends).
# One rule at every boundary (begin, commit, link, unlink, sync): any failure inside it ends the command in
# CloudError's one line (the session hook: a note, exit 0), never a traceback or a false success.


class CloudError(Exception):
    """A cloud-mode stop. Its message is one line, safe to print: never the key."""


class CloudUnreachable(CloudError):
    pass


class CloudKeyRefused(CloudError):
    """sikstack's own 401 or 403 for a workspace key (never a block in front of it): link, trying a key saved for
    the project, goes to the connect page on it. `status` is the HTTP status."""

    def __init__(self, message: str, status: int) -> None:
        super().__init__(message)
        self.status = status


CLOUD_REKEY = "/sikstack:link (in a terminal: sikstack link)"  # what a linked checkout with no key says to run
CLOUD_REFUSED_FILE = "refused.json"  # in .hi2vi/: the key sikstack refused last (its sha256), so link re-keys with no request


def cloud_refused_line(server: str, status: int, tail: str) -> str:
    """The one line for sikstack's own 401, or its scope 403, to this checkout's workspace key in a linked checkout:
    the key was refused (revoked, or its account removed from the project's org), with the two ways on. `tail`: what
    happened to the command (nothing was changed, ...)."""
    return (f"sikstack refused this checkout's workspace key (HTTP {status} at {server}): the key was revoked, or its "
            "account was removed from the project's org; run `sikstack link` to get a new key through the connect page "
            "(an account still in the org gets back in), or `sikstack unlink --from-disk` to go back to local mode with "
            f"the disk as it is ({tail})")


def cloud_note_refused(key: str, status: int) -> None:
    """Remember that sikstack refused `key` (its sha256 only, never the key), so `link` here re-keys through the
    connect page instead of answering already linked; best effort (a write that fails only loses that shortcut)."""
    try:
        write_json(ROOT / CLOUD_DIR / CLOUD_REFUSED_FILE, {"key_sha256": hashlib.sha256(key.encode("utf-8")).hexdigest(),
                                                           "status": status, "at": now_iso()})
    except OSError:
        pass


def cloud_key_was_refused(key: str):
    """The HTTP status sikstack last refused `key` with in this checkout (cloud_note_refused), else None."""
    try:
        seen = read_json(ROOT / CLOUD_DIR / CLOUD_REFUSED_FILE)
    except (OSError, ValueError):
        return None
    if isinstance(seen, dict) and seen.get("key_sha256") == hashlib.sha256(key.encode("utf-8")).hexdigest():
        return seen.get("status") or 401
    return None


def cloud_stop_line(exc: BaseException, step: str) -> str:
    """The one line for a failure inside a linked command's boundary: a CloudError's own line, anything else
    named by its class (never a traceback). `step`: begin (the command did not run), commit (it ran, its change
    is on disk only) or sync."""
    if isinstance(exc, CloudError):
        return str(exc)
    what = exc.__class__.__name__ + (f": {_one_line(str(exc))[:200]}" if _one_line(str(exc)) else "")
    if step == "commit":
        return f"this change is on disk but not in sikstack ({what}): run sync"
    if step == "begin":
        return f"the step before the command stopped ({what}), so the command did not run: run sync to see this checkout against sikstack"
    return f"{step} stopped ({what}): run sync to see this checkout against sikstack"


class CloudConflict(CloudError):
    """A batch sikstack refused with 409: it wrote nothing. `conflicts` is the answer's list (a file's, or an inbox
    result's for an entry no longer pending: `{path: None, inbox, state}`)."""

    def __init__(self, message: str, conflicts=None) -> None:
        super().__init__(message)
        self.conflicts = conflicts if isinstance(conflicts, list) else []


class CloudLock:
    """The checkout's lock: `fcntl.flock(LOCK_EX)` on `.hi2vi/lock`, held around a whole command's boundary, so
    an orchestrator and its executors running engine commands at once in one checkout are serialized. A second
    process waits up to `wait` seconds, then refuses with one line. Re-entrant within one process (a nested
    acquire only counts), so a step that runs inside the boundary (the agenda inbox applier) can call
    `CloudSession.begin()` and `commit()` while the lock is held; closing the one descriptor releases it."""

    depth = 0
    fd = None

    def __init__(self, wait: float = CLOUD_LOCK_WAIT) -> None:
        self.wait = wait

    def acquire(self) -> None:
        if CloudLock.depth:
            CloudLock.depth += 1
            return
        try:
            import fcntl
        except ImportError:
            raise CloudError("cloud mode needs fcntl.flock (macOS or Linux) to lock this checkout: nothing was changed")
        import errno
        path = ROOT / CLOUD_DIR / "lock"
        try:
            fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o600)  # written to: LOCK_EX where flock is emulated
        except OSError as exc:
            raise CloudError(f"{shown(path)} cannot be opened ({exc.__class__.__name__}): nothing was changed")
        deadline = time.monotonic() + self.wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                busy = exc.errno in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK)
                if busy and time.monotonic() < deadline:
                    time.sleep(0.05)
                    continue
                os.close(fd)
                if busy:
                    raise CloudError(f"another engine command has held this checkout's lock ({shown(path)}) for "
                                     f"{self.wait:g} s: nothing was changed; run it again when that one ends")
                raise CloudError(f"{shown(path)} cannot be locked ({exc.__class__.__name__}): nothing was changed")
        CloudLock.fd, CloudLock.depth = fd, 1

    def release(self) -> None:
        if CloudLock.depth <= 0:
            return
        CloudLock.depth -= 1
        if CloudLock.depth == 0 and CloudLock.fd is not None:
            fd, CloudLock.fd = CloudLock.fd, None
            os.close(fd)

    def __enter__(self) -> "CloudLock":
        self.acquire()
        return self

    def __exit__(self, *exc) -> bool:
        self.release()
        return False


CLOUD_TABLE = "cloud"  # config.toml's [cloud] table is the link
CLOUD_TABLE_NOTE = "# This checkout's link (sikstack link and unlink write it; it holds no key)."


def cloud_config_file() -> Path:
    return ROOT / "config.toml"


def _toml_scalar(raw: str, table: str = CLOUD_TABLE):
    """A [cloud] (or an old [design]) value: a basic double-quoted string (with \\, \\" escapes), an integer or a boolean."""
    raw = raw.strip()
    m = re.fullmatch(r'"((?:[^"\\]|\\.)*)"\s*(?:#.*)?', raw)
    if m:
        return json.loads('"' + m.group(1) + '"')
    m = re.fullmatch(r"(-?[0-9]+|true|false)\s*(?:#.*)?", raw)
    if m:
        return json.loads(m.group(1))
    raise ValueError(f"cannot read {raw!r} (a [{table}] value is a double-quoted string, an integer or true/false)")


def _cloud_table_span(lines: list, table: str = CLOUD_TABLE):
    """(start, end) line indexes of config.toml's [cloud] table, or of the named one (an old [design]), from its header
    to the next table header, or None."""
    start = None
    for i, line in enumerate(lines):
        bare = line.strip()
        if not bare.startswith("["):
            continue
        if start is not None:
            return start, i
        if re.fullmatch(r"\[\s*" + re.escape(table) + r"\s*\]\s*(?:#.*)?", bare):
            start = i
    return (start, len(lines)) if start is not None else None


def cloud_read_link():
    """The link, config.toml's [cloud] table as a dict, or None when there is none. A table that cannot be read raises
    ValueError (the link is broken: still linked, and CloudLink says so)."""
    return config_read_table(cloud_config_file(), CLOUD_TABLE)


def config_read_table(path: Path, table: str):
    """A config.toml's [<table>] as a dict, or None when the file or the table is absent: the [cloud] link's grammar
    (key = value lines, comments and blank lines skipped), read by table name; wf_design and link read an old [design]
    with it. A table that cannot be read raises ValueError."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    lines = text.splitlines()
    span = _cloud_table_span(lines, table)
    if span is None:
        return None
    link = {}
    for n in range(span[0] + 1, span[1]):
        line = lines[n].strip()
        if not line or line.startswith("#"):
            continue
        m = re.fullmatch(r"([A-Za-z0-9_-]+)\s*=\s*(.+)", line)
        if not m:
            raise ValueError(f"config.toml line {n + 1}: cannot read {line!r} in [{table}]")
        link[m.group(1)] = _toml_scalar(m.group(2), table)
    return link


def cloud_linked() -> bool:
    """True when this checkout is linked: config.toml holds a [cloud] table (a broken one counts: it refuses loudly)."""
    try:
        return cloud_read_link() is not None
    except (OSError, ValueError):
        return True


def _cloud_link_lines(link: dict) -> list:
    out = []
    for key in ("schema", "server", "org_id", "project_id", "linked_at", "checkout"):
        value = link.get(key)
        if value is None:
            continue
        if isinstance(value, int) and not isinstance(value, bool):
            out.append(f"{key} = {value}")
        else:
            out.append(f"{key} = {json.dumps(value if isinstance(value, str) else str(value))}")
    return out


def cloud_write_link(link: dict) -> None:
    """Write the link as config.toml's [cloud] table, replacing one that is there; every other line stays."""
    config_write_table(cloud_config_file(), CLOUD_TABLE, CLOUD_TABLE_NOTE, link)


def config_write_table(path: Path, table: str, note: str, link: dict) -> None:
    """Write `link` as the config.toml at `path`'s [<table>] table, last, replacing one that is there; every other
    line stays."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = ""
    lines = cloud_drop_link_lines(text.splitlines(), table)
    while lines and not lines[-1].strip():
        lines.pop()
    block = ([""] if lines else []) + [f"[{table}]", note] + _cloud_link_lines(link)
    write_text(path, "\n".join(lines + block) + "\n")


def cloud_drop_link_lines(lines: list, table: str = CLOUD_TABLE) -> list:
    span = _cloud_table_span(lines, table)
    if span is None:
        return list(lines)
    start = span[0]
    while start > 0 and not lines[start - 1].strip():
        start -= 1  # the blank line cloud_write_link put before the table
    rest = lines[span[1]:]
    return lines[:start] + ([""] + rest if rest and start > 0 else rest)


def cloud_drop_link() -> None:
    """Remove config.toml's [cloud] table: local mode again. Every other line stays."""
    path = cloud_config_file()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return
    lines = cloud_drop_link_lines(text.splitlines())
    write_text(path, "\n".join(lines) + ("\n" if lines else ""))


def cloud_kind(rel: str) -> str:
    return "append" if CLOUD_APPEND_RE.fullmatch(rel) else "file"


# The cold set: truth paths a linked checkout keeps only in sikstack once sikstack holds their exact bytes (the base's
# sha after a landed push, with the base at head). The working set (every other truth path) always stays on disk.
# base.json keeps an entry for every cold path sikstack holds, so a cold path in the base and absent on disk is
# "evicted": unchanged, never a delete, never pulled. The event log is cold as an append file: only its pushed lines
# leave the disk (CloudSession.evict), so the file holds the lines not yet sent and its base offset restarts at 0.
CLOUD_COLD_PREFIXES = ("works/phases/archived/", "docs/versions/", "docs/reference/")
CLOUD_COLD_FILES = ("docs/index.json", "works/events.jsonl")
CLOUD_EMPTY_SHA = hashlib.sha256(b"").hexdigest()


def cloud_cold(rel: str) -> bool:
    """True for a truth-set path in the cold set."""
    return isinstance(rel, str) and (rel.startswith(CLOUD_COLD_PREFIXES) or rel in CLOUD_COLD_FILES)


def cloud_cold_top(rel: str) -> str:
    """The cold prefix a cold path falls under, as unlink --from-disk names it."""
    return next((p for p in CLOUD_COLD_PREFIXES if rel.startswith(p)), rel)


def cloud_truth_rel(rel: str) -> bool:
    """True for a ROOT-relative POSIX path in the truth set: under works/ or docs/, minus the generated files,
    the templates, the version marker and temp files. (Folders whose .gitignore is `*` are cut in the walk.)"""
    import fnmatch
    if not isinstance(rel, str) or "\\" in rel or not rel.startswith(("works/", "docs/")):
        return False
    parts = rel.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return False
    if rel.startswith("works/templates/") or rel == "works/.workspace-version.json":
        return False
    if any(fnmatch.fnmatchcase(rel, pattern) for pattern in GENERATED_FILES + RETIRED_GENERATED_FILES):
        return False
    return not (parts[-1].startswith(".tmp_") or parts[-1] == ".DS_Store")


def _cloud_ignored_dir(folder: Path) -> bool:
    """A folder the engine keeps local (its .gitignore holds only `*`: a local cache, such as the retired design renders)."""
    try:
        lines = [l.strip() for l in (folder / ".gitignore").read_text(encoding="utf-8").splitlines() if l.strip()]
    except (OSError, UnicodeDecodeError):
        return False
    return lines == ["*"]


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def cloud_scan(cache: dict) -> dict:
    """{rel: sha256} of the truth set on disk. `cache` (rel -> [mtime_ns, size, ino, sha256]) skips hashing a
    file whose stat is unchanged; it is refreshed in place. Every command's begin and commit step runs it, so the walk
    stays on plain strings (no Path per file): os.walk's order and its skips (an unreadable folder, a symlinked one)."""
    found, root = {}, str(ROOT)

    def walk(rel_dir: str) -> None:
        try:
            with os.scandir(os.path.join(root, rel_dir)) as listing:
                entries = list(listing)
        except OSError:
            return
        if any(entry.name == ".gitignore" for entry in entries) and _cloud_ignored_dir(ROOT / rel_dir):
            return
        folders = []
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    folders.append(entry.name)
                    continue
            except OSError:
                pass
            rel = f"{rel_dir}/{entry.name}"
            if not cloud_truth_rel(rel):
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            key = [st.st_mtime_ns, st.st_size, st.st_ino]
            hit = cache.get(rel)
            if isinstance(hit, list) and len(hit) == 4 and hit[:3] == key:
                found[rel] = hit[3]
                continue
            try:
                with open(entry.path, "rb") as f:
                    digest = _sha(f.read())
            except OSError:
                continue
            cache[rel] = key + [digest]
            found[rel] = digest
        for name in folders:
            walk(f"{rel_dir}/{name}")

    for top in ("works", "docs"):
        walk(top)
    for rel in [r for r in cache if r not in found]:
        del cache[rel]
    return found


def _cloud_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=path.name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _cloud_remove(rel: str) -> None:
    """Delete a pulled deletion's file, then every folder it leaves empty (never works/ or docs/ itself)."""
    path = ROOT / rel
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    folder = path.parent
    while folder != ROOT and folder.parent != ROOT:
        try:
            folder.rmdir()
        except OSError:
            break
        folder = folder.parent


def _cloud_content(data: bytes) -> tuple:
    """(encoding, content) for the wire: utf8 text, else base64."""
    try:
        return "utf8", data.decode("utf-8")
    except UnicodeDecodeError:
        import base64
        return "base64", base64.b64encode(data).decode("ascii")


def _config_home() -> Path:
    cfg = os.environ.get("XDG_CONFIG_HOME") or ""
    return Path(cfg) if os.path.isabs(cfg) else Path.home() / ".config"


def cloud_key_file() -> Path:
    """The key file sikstack writes: `$XDG_CONFIG_HOME/sikstack/workspace-keys.json`."""
    return _config_home() / "sikstack" / "workspace-keys.json"


def cloud_old_key_file() -> Path:
    """The pre-plugin engine's key file, read when the sikstack one holds no key for the link (never written)."""
    return _config_home() / "hi2vi" / "workspace-keys.json"


def cloud_key_problem(path: Path):
    """One line when the key file, or its folder, is open to anyone but its owner (group or others hold any
    permission bit, or another user owns it), else None. Missing is not a problem here. Never the key."""
    for target, mode in ((path.parent, 0o700), (path, 0o600)):
        try:
            st = os.stat(str(target))
        except FileNotFoundError:
            continue
        except OSError as exc:
            return f"{target} cannot be read ({exc.__class__.__name__}): nothing was changed"
        if hasattr(os, "getuid") and st.st_uid != os.getuid():
            return (f"{target} belongs to another user, so the workspace key there is not yours alone: "
                    "nothing was changed")
        if st.st_mode & 0o077:
            return (f"{target} can be read by group or others (mode {stat.S_IMODE(st.st_mode):04o}), and it holds "
                    f"workspace keys: run chmod {mode:o} {shlex.quote(str(target))}, then run this again "
                    "(nothing was changed)")
    return None


def cloud_server_check(server: str) -> str:
    """The server's base URL, refused unless https:// (plain http:// only to a local host)."""
    parsed = urlparse(server)
    host = (parsed.hostname or "").lower()
    local = host in CLOUD_LOCAL_HOSTS or host.endswith(".localhost")
    if not host or not (parsed.scheme == "https" or (parsed.scheme == "http" and local)):
        raise CloudError(f"sikstack server {server} must be https:// (plain http:// only to localhost, "
                         "127.0.0.1, ::1 or *.localhost): nothing was changed")
    return server.rstrip("/")


class CloudLink:
    """The link (server, project) and the client. The key lives only in this object's request headers.
    `link` and `key` are given only by the link command, before the checkout's link file exists; wf_design builds one
    from an old [design] table (`link`, no key: read from the same key file) with `again` naming /sikstack:link and
    that table's address."""

    def __init__(self, link=None, key=None, again: str = CLOUD_REKEY) -> None:
        self.again = again  # what a missing or bad key's line says to run
        if link is None:
            path = cloud_config_file()
            try:
                link = cloud_read_link()
            except (OSError, ValueError) as exc:
                raise CloudError(f"{shown(path)}'s [{CLOUD_TABLE}] table is unreadable ({exc}): this checkout's link is broken")
            if not isinstance(link, dict) or not isinstance(link.get("server"), str) or not link.get("project_id"):
                raise CloudError(f"{shown(path)}'s [{CLOUD_TABLE}] table lacks its server or project_id: this checkout's link is broken")
        self.server = cloud_server_check(link["server"].rstrip("/"))
        self.project = str(link["project_id"])
        host = (urlparse(self.server).hostname or "").lower()
        self.local = host in CLOUD_LOCAL_HOSTS or host.endswith(".localhost")
        checkout = link.get("checkout")
        if not isinstance(checkout, str) or not checkout:
            import platform
            checkout = platform.node().split(".")[0] or "checkout"
        self.checkout = re.sub(r"[^A-Za-z0-9._-]+", "-", checkout)[:64] or "checkout"
        version = installed_workspace_version()
        self.engine = f"v{version}" if version is not None else "unknown"
        self._key = key if key is not None else self._read_key(link["server"])
        self.deadline = None  # time.monotonic() past which no request is made (the session hook's budget)

    def _read_key(self, raw_server: str) -> str:
        """The key from the sikstack key file, else (a key a pre-plugin link saved) the old hi2vi one."""
        path, key = cloud_key_file(), None
        for candidate in (cloud_key_file(), cloud_old_key_file()):
            if not candidate.exists():
                continue
            path = candidate
            problem = cloud_key_problem(candidate)
            if problem:
                raise CloudError(problem)
            try:
                data = read_json(candidate)
            except (OSError, ValueError):
                raise CloudError(f"no workspace key for this checkout: {candidate} is unreadable (run {self.again})")
            servers = data if isinstance(data, dict) else {}
            projects = servers.get(raw_server) or servers.get(self.server)
            entry = projects.get(self.project) if isinstance(projects, dict) else None
            key = entry.get("key") if isinstance(entry, dict) else None
            if isinstance(key, str) and key.strip():
                break
        if not isinstance(key, str) or not key.strip():
            raise CloudError(f"no workspace key for {self.server} project {self.project} in {cloud_key_file()} "
                             f"(or the older {cloud_old_key_file()}) (run {self.again})")
        if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in key.strip()):
            raise CloudError(f"the workspace key for {self.server} project {self.project} in {path} holds spaces or "
                             f"control characters, so it is not a key (run {self.again}): nothing was changed")
        return key.strip()

    blocked = None  # the last call's block line (a 403 that is not the API's own JSON: wf_setup.block_line), else None

    def call(self, method: str, route: str, body=None, extra=None) -> tuple:
        """(status, payload) of one request. Any failure to get a whole answer raises CloudUnreachable: a
        network error, a timeout, a cut or malformed answer (http.client's HTTPException), anything else the
        client raises; a 3xx is never followed (the key stays with the host it was meant for); a request fails
        when it stalls (_CloudWire), never while its bytes still move, and the session hook's request also when
        its `deadline` passes. An answer that is not JSON reads as {}; a 403 that is not the API's own JSON
        (wf_setup.block_line) leaves its block line in `self.blocked` (else None). `extra` adds headers (P1's X-Sikstack-Base)."""
        import urllib.request
        from urllib.parse import quote
        import wf_setup

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None

        url = f"{self.server}/api/workspace/{quote(self.project, safe='')}/{route}"
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = {"Authorization": "Bearer " + self._key, "Accept": "application/json",
                   "X-Sikstack-Checkout": self.checkout, "X-Sikstack-Engine": self.engine,
                   "User-Agent": wf_setup.user_agent()}
        if data is not None:
            headers["Content-Type"] = "application/json"
        headers.update(extra or {})
        wire = _CloudWire(self.deadline)
        handlers = [NoRedirect()] + _cloud_handlers(wire) + ([urllib.request.ProxyHandler({})] if self.local else [])
        opener = urllib.request.build_opener(*handlers)
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        self.blocked = None
        status, raw, kind = self._exchange(opener, request, wire)
        self.blocked = wf_setup.block_line(status, raw, kind, self._key)
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, ValueError):
            payload = {}
        return status, payload if isinstance(payload, dict) else {}

    def _exchange(self, opener, request, wire: _CloudWire) -> tuple:
        """(status, raw body, Content-Type); an HTTP error status whose body is read whole is an answer, every other
        failure CloudUnreachable. An error body cut short or stalled is no answer: a 409 never reads as one with no
        conflicts."""
        import urllib.error
        try:  # no timeout here: every wait of the request is a _CloudSocket step, or the connect's wire-bounded wait
            with opener.open(request) as resp:
                return resp.status, resp.read(), resp.headers.get("Content-Type") or ""
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, exc.read() or b"", (exc.headers.get("Content-Type") if exc.headers else "") or ""
            except Exception as err:  # noqa: BLE001 - the error answer was not read whole
                raise CloudUnreachable(self._why(err, wire))
        except Exception as exc:  # noqa: BLE001 - URLError, OSError, http.client.HTTPException, ValueError, ...
            raise CloudUnreachable(self._why(exc, wire))

    def _why(self, exc: BaseException, wire: _CloudWire) -> str:
        import socket
        reason = getattr(exc, "reason", None)
        if isinstance(exc, _CloudStall) or isinstance(reason, _CloudStall):
            return str(exc if isinstance(exc, _CloudStall) else reason)
        if isinstance(exc, socket.timeout) or isinstance(reason, socket.timeout):
            return wire.timed_out()
        return self._reason(exc)

    def _reason(self, exc: BaseException) -> str:
        """One short line naming the failure, never the key (a header error can quote a header's value)."""
        import http.client
        reason = getattr(exc, "reason", None)
        text = str(reason) if reason else str(exc)
        name = exc.__class__.__name__
        if isinstance(exc, http.client.HTTPException) and name not in text:
            text = f"{name}: {text}" if text.strip() else name
        if self._key:  # as typed, and as a str or bytes repr would quote it
            for form in (self._key, repr(self._key)[1:-1], repr(self._key.encode("utf-8", "replace"))[2:-1]):
                text = text.replace(form, "<key>")
        text = (text.splitlines() or [""])[0]
        return text[:200] or name


# The link the engine's other API verbs share (the design verbs, agenda-feedback): this checkout's [cloud] link and its
# workspace key, over this module's transport, with one line for every way a request can fail. They touch no workspace
# truth by themselves, so they never cross the cloud boundary on their own account.
API_SIGNIN_LINE = ("this checkout is not linked to sikstack (no [cloud] table in config.toml): run /sikstack:link "
                   "(or sikstack link <server>/projects/<project-id>) first")


def api_link(prog: str, nothing: str) -> CloudLink:
    """The linked checkout's CloudLink (server, project, key), or one line: the link line when unlinked."""
    if not cloud_linked():
        raise SystemExit(f"{prog}: {API_SIGNIN_LINE} ({nothing})")
    try:
        return CloudLink()
    except CloudError as exc:
        raise SystemExit(f"{prog}: {exc}")


def api_call(link: CloudLink, prog: str, nothing: str, method: str, path: str, body=None,
             content_type: str = "application/json", fallback: bool = False, idle=None, unsure=None) -> dict:
    """One request to `<server><path>` with the workspace key as the Bearer; the 2xx answer's JSON, else one line
    (the server's own words with their status, a block in front of it, or sikstack unreachable), the key never in it.
    `idle` is the request's own idle limit once connected, from sending the body through to the answer (the connect,
    with the TLS handshake, keeps CLOUD_TIMEOUT; None: CLOUD_TIMEOUT throughout). `unsure`, when given, ends the
    unreachable line instead of `nothing` once the whole request has been handed to the socket (_CloudWire.asked): a
    connection lost or silent after that may have delivered it; one before it (a refusal, a stalled set-up, a failure
    partway through the send) keeps `nothing`. An HTTP error answer keeps its own line.
    A dict or list `body` is sent as JSON; bytes as they are, under `content_type`. `fallback`: sikstack's own 401 or
    403 raises CloudKeyRefused instead (link trying a saved key). In a linked checkout, sikstack's own 401, or its
    scope 403, reads as the begin step's and a push's do (cloud_refused_line: the key refused, link and unlink
    --from-disk named), and is remembered so `link` re-keys; an old [design] table's link keeps the Keys-page hint."""
    import urllib.request
    import wf_setup

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    headers = {"Authorization": "Bearer " + link._key, "Accept": "application/json",
               "X-Sikstack-Checkout": link.checkout, "X-Sikstack-Engine": link.engine,
               "User-Agent": wf_setup.user_agent()}
    if isinstance(body, (dict, list)):
        body = json.dumps(body, ensure_ascii=False).encode("utf-8")
    if body is not None:
        headers["Content-Type"] = content_type
    wire = _CloudWire(idle=idle)
    handlers = [NoRedirect()] + _cloud_handlers(wire) + ([urllib.request.ProxyHandler({})] if link.local else [])
    request = urllib.request.Request(f"{link.server}{path}", data=body, method=method, headers=headers)
    try:
        status, raw, kind = link._exchange(urllib.request.build_opener(*handlers), request, wire)
    except CloudUnreachable as exc:
        raise SystemExit(f"{prog}: sikstack is not reachable at {link.server} ({exc}): "
                         f"{unsure if unsure and wire.asked else nothing}")
    blocked = wf_setup.block_line(status, raw, kind, link._key)
    if blocked:
        raise SystemExit(f"{prog}: the request to {link.server} was {blocked}, by something in front of it ({nothing})")
    try:
        payload = json.loads(raw.decode("utf-8")) if raw else {}
    except (UnicodeDecodeError, ValueError):
        payload = {}
    payload = payload if isinstance(payload, dict) else {}
    if 200 <= status < 300:
        return payload
    detail = payload.get("detail") if payload.get("detail") is not None else payload.get("error")
    if isinstance(detail, list) and detail and isinstance(detail[0], dict):
        detail = detail[0].get("msg")
    detail = " ".join(str(detail).split())[:300] if detail else f"HTTP {status}"
    if fallback and status in (401, 403):
        raise CloudKeyRefused(f"sikstack refused (HTTP {status})", status)
    refused = status == 401 or (status == 403 and re.search(r"\bscope\b", detail) is not None)
    if refused and cloud_linked():
        cloud_note_refused(link._key, status)
        line = f"{prog}: {cloud_refused_line(link.server, status, nothing)}"
        raise SystemExit(line.replace(link._key, "<key>") if link._key else line)
    hint = {401: "; make a workspace key under Keys on the project's page and link again",
            403: "; this is not a workspace key: make one under Keys on the project's page"}.get(status, "") \
        if refused else ""
    line = f"{prog}: sikstack refused (HTTP {status}): {detail}{hint} ({nothing})"
    raise SystemExit(line.replace(link._key, "<key>") if link._key else line)


def cloud_settle_pull(base: dict) -> None:
    """A pull's write-ahead record (`pulling` in base.json: each append file's merged size, sha256 and base entry,
    saved before its write), settled against the disk after a pull that stopped midway: a file whose first `size`
    bytes are the merge's took the write, so its entry is the merge's (sikstack's lines are then inside the synced
    offset, never sent back); any other file did not, so its entry stays as it was and the next pull merges again."""
    pulling = base.pop("pulling", None)
    if not isinstance(pulling, dict) or not isinstance(base.get("files"), dict):
        return
    for rel, rec in pulling.items():
        if not (cloud_truth_rel(rel) and cloud_kind(rel) == "append" and isinstance(rec, dict)
                and isinstance(rec.get("entry"), dict) and isinstance(rec.get("size"), int)):
            continue
        try:
            data = (ROOT / rel).read_bytes()
        except OSError:
            continue
        if rec["size"] <= len(data) and _sha(data[:rec["size"]]) == rec.get("sha256"):
            base["files"][rel] = rec["entry"]


# Checkouts and the lease (0.14.0). Each linked checkout names itself in its [cloud] table's `checkout` (the
# X-Sikstack-Checkout header every request sends): link writes `<short host>-<4 hex of the workflow root's realpath>`, and
# a worktree phase's own checkout is `<parent id>.<phase id>`; a table without the key keeps the old hostname fallback
# (CloudLink). A worktree phase in a linked workspace is LEASED to its checkout: phase.json `execution.lease =
# {checkout, at}`, a truth file, so taking it is compare-and-swap through base_rev (a second taker meets sikstack's
# 409). The engine alone enforces it (the checkout header is the client's own word under one key, so a server check
# would be no boundary). The rule: a leased phase runs only in its checkout. Every other checkout may read it, never
# moves it, and has one path to close it:
# - the leases are read from sikstack's copies (cloud_leases with the session: a phase.json changed, moved or deleted on
#   this disk is read as sikstack holds it), so no local change can drop a phase out of the guard;
# - after the begin step's pull a command naming a phase leased to another checkout is refused before it runs
#   (cloud_lease_refusal), unless it is a read (cloud_lease_read) or one of the holder's parent's two release verbs
#   (CLOUD_LEASE_PARENT: worktree teardown and close, whose teardown step releases it; the parent is the checkout whose
#   id is the holder's without its `.<phase id>`), or `worktree teardown <P> --lost` from any other default checkout of
#   the project (0.23.0, cloud_lease_lost: the holder's machine is lost, or its account left the org);
# - the begin step puts back from sikstack's copy any local divergence in the folder of a phase leased elsewhere (a stale
#   pull, a hand edit, a racing write: CloudSession.put_back_leased), with one line, since this checkout may never send
#   it; and the rebuild never renders such a phase's ## Slices block here (cloud_phases_leased_elsewhere);
# - phase rotate and phase archive never move a leased phase (wf_store._phase_blocker_kinds, cmd_phase_archive);
# - the commit step (and a plain sync) refuses any change under a held phase's folder (CloudSession.commit), so a hand
#   edit or delete never reaches sikstack;
# - a stamp that meets sikstack's 409 puts back everything the command changed and sends nothing (cloud_push_now).
# Each refusal is one line naming the holder. unlink refuses while any lease is held.
def cloud_checkout_id() -> str:
    """The id link writes into a checkout's [cloud] table: `<short host>-<4 hex of the workflow root's realpath>`."""
    import platform
    host = re.sub(r"[^A-Za-z0-9_-]+", "-", platform.node().split(".")[0]).strip("-")[:40] or "checkout"
    return f"{host}-{hashlib.sha256(os.path.realpath(str(ROOT)).encode('utf-8')).hexdigest()[:4]}"


def cloud_lease(data):
    """A phase record's lease, {checkout, at}, or None."""
    lease = (phase_execution(data) or {}).get("lease")
    return lease if isinstance(lease, dict) and isinstance(lease.get("checkout"), str) and lease["checkout"] else None


CLOUD_ACTIVE_PHASE_JSON = re.compile(r"works/phases/active/([^/]+)/phase\.json")


def cloud_leases(session: "CloudSession" = None, disk=None) -> dict:
    """{phase id: lease} of every active phase that holds one. Without a session: as the disk has them. With one (after
    its pull): as sikstack holds them -- a phase.json this disk changed, moved or deleted since the base (a refused
    command's leftover, a hand edit) is read from sikstack's copy, so no local change drops a phase out of the guard.
    `disk` is the session's latest scan, when the caller has one."""
    out, rels = {}, {}
    for pdir in phase_dirs():
        try:
            data = read_json(pdir / "phase.json")
        except (OSError, ValueError):
            continue
        lease = cloud_lease(data)
        if lease is not None and isinstance(data.get("id"), str):
            out[data["id"]] = lease
            rels[(pdir / "phase.json").relative_to(ROOT).as_posix()] = data["id"]
    if session is None:
        return out
    files = session.base["files"]
    disk = disk if disk is not None else cloud_scan(dict(session.cache))
    changed = sorted(rel for rel in set(files) | set(disk) if CLOUD_ACTIVE_PHASE_JSON.fullmatch(rel)
                     and disk.get(rel) != (files.get(rel) or {}).get("sha256"))
    for rel in changed:
        out.pop(rels.get(rel), None)
    got = session.fetch([rel for rel in changed if rel in files]) if any(rel in files for rel in changed) else {}
    for rel, (_item, data) in got.items():
        try:
            record = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            continue
        lease = cloud_lease(record) if isinstance(record, dict) else None
        if lease is not None:
            out[str(record.get("id") or CLOUD_ACTIVE_PHASE_JSON.fullmatch(rel).group(1))] = lease
    return out


# A read of a leased phase runs from any checkout: these verbs, a bare `gate`, `close --dry-run`, a section read and
# `section --to-topic --dry-run` write nothing (cloud_lease_read).
CLOUD_LEASE_READS = ("worktree status", "phase scope", "phase rounds", "pr check")
# The holder's parent (the checkout whose id is the holder's without `.<phase id>`) alone may run these on its child's
# phase: the release, and the close whose teardown step releases it.
CLOUD_LEASE_PARENT = ("worktree teardown", "close")
CLOUD_SECTION_WRITES = ("replace", "append", "resolve", "remove", "to_topic")


def cloud_lease_read(args: argparse.Namespace) -> bool:
    """True when the command reads a phase and writes nothing."""
    if args.cmd in CLOUD_LEASE_READS:
        return True
    if args.cmd == "gate":
        return not getattr(args, "action", None)
    if args.cmd == "close":
        return bool(getattr(args, "dry_run", False))
    if args.cmd == "section":
        writes = [f for f in CLOUD_SECTION_WRITES if getattr(args, f, None)]
        return not writes or (writes == ["to_topic"] and bool(getattr(args, "dry_run", False)))
    return False


def cloud_lease_parent(holder: str, phase_id: str, me: str) -> bool:
    """True when `me` is the parent of the checkout `holder` that holds phase `phase_id`'s lease."""
    return holder == f"{me}.{phase_id}"


def cloud_lease_refusal(args: argparse.Namespace, session: "CloudSession"):
    """The one line refusing a command that names a phase leased to another checkout (its phase, its slice), or None.
    Run after the begin step's pull, against the leases sikstack holds, before the command writes anything. A read runs;
    the holder's parent's release verbs run, their commit step free to change that phase (lease_exempt)."""
    if not session.leased or cloud_lease_read(args):
        return None
    named = []
    if isinstance(getattr(args, "phase", None), str):
        named.append(args.phase)
    for sid in [getattr(args, "slice", None)] + list(getattr(args, "mark_slices", None) or []):
        if isinstance(sid, str) and "." in sid:
            named.append(sid.split(".", 1)[0])
    me = session.link.checkout
    lost = args.cmd == "worktree teardown" and bool(getattr(args, "lost", False))
    for pid in dict.fromkeys(named):
        holder = session.leased.get(pid)
        if not holder:
            continue
        parent_here = cloud_lease_parent(holder, pid, me)
        if lost:  # the release from any other checkout; the holder's parent keeps the ordinary teardown
            if parent_here:
                return (f"worktree teardown {pid} --lost refused: this checkout ({me}) is the parent of {pid}'s holder, "
                        f"{holder}, so the ordinary teardown releases it here: worktree teardown {pid}, or close {pid} "
                        "once it is done (nothing was written)")
            session.lease_exempt.add(pid)
            continue
        if args.cmd in CLOUD_LEASE_PARENT and parent_here:
            session.lease_exempt.add(pid)
            continue
        parent = holder[: -len(pid) - 1] if holder.endswith(f".{pid}") else None
        release = (f"release the lease from that checkout's parent, {parent} (worktree teardown {pid}, or close {pid} "
                   "once it is done)" if parent else "the lease is released only where it was taken")
        return (f"{args.cmd} refused: phase {pid} is leased to checkout {holder}, its worktree phase's own checkout, "
                f"so it runs only there; run it in that checkout, or {release}; if that checkout is lost, "
                f"worktree teardown {pid} --lost releases it from here (nothing was written)")
    return None


def cloud_lease_lost(phase_id: str, pdir: Path, data: dict) -> None:
    """`worktree teardown <P> --lost` (0.23.0): release a phase leased to another checkout from this one, when that
    checkout cannot release it (its machine lost, its worktree gone, its account removed from the org). The boundary let
    it through (cloud_lease_refusal); here it is refused in the holder, in the holder's parent (both keep the ordinary
    teardown), in another worktree phase's own checkout, in local mode and on a phase with no lease. It clears the
    execution block, its lease with it, in this command's one batch, touches no worktree or branch (they are on the
    holder's machine), and records phase_lease_released with the holder and this checkout (`by`). The phase then runs
    and closes on this checkout's default stream, as a phase that never had a worktree: next selects it here, close
    closes it here, and while it is still planned worktree start leases it again."""
    prog = f"worktree teardown {phase_id} --lost"
    if not cloud_linked():
        raise SystemExit(f"{prog} refused: --lost releases a lease another checkout of a linked project holds, and this "
                         f"checkout is not linked; worktree teardown {phase_id} retires a local worktree phase (nothing was written)")
    lease = cloud_lease(data)
    if lease is None:
        raise SystemExit(f"{prog} refused: phase {phase_id} holds no lease, so there is nothing to release "
                         "(nothing was written)")
    holder, me = lease["checkout"], cloud_my_checkout()
    parent = holder[: -len(phase_id) - 1] if holder.endswith(f".{phase_id}") else None
    if holder == me:
        where = f"in its parent, {parent}" if parent else "where it was taken"
        raise SystemExit(f"{prog} refused: this checkout holds {phase_id}'s lease, so the ordinary teardown releases it, "
                         f"{where}: worktree teardown {phase_id}, or close {phase_id} once it is done (nothing was written)")
    if cloud_lease_parent(holder, phase_id, me):
        raise SystemExit(f"{prog} refused: this checkout ({me}) is the parent of {phase_id}'s holder, {holder}, so the "
                         f"ordinary teardown releases it here: worktree teardown {phase_id} (nothing was written)")
    if cloud_phase_checkout():
        raise SystemExit(f"{prog} refused: this is a worktree phase's own checkout ({me}), and a released phase runs on a "
                         "default stream: run it from a default checkout of the project (nothing was written)")
    cloud_lease_release(phase_id)
    old = data.pop("execution")
    write_json(pdir / "phase.json", data)
    append_event("phase_lease_released", phase=phase_id, holder=holder, by=me, lost=True, execution=old)
    rebuild_index_and_state()
    status = data.get("status")
    print(f"lease released: phase {phase_id} was leased to checkout {holder}; this checkout, {me}, released it (--lost), "
          f"recorded as phase_lease_released by {me}")
    print(f"nothing was removed: its worktrees and branches ({old.get('host_worktree') or old.get('worktree') or 'none recorded'}) "
          "belong to the holder's machine; if that checkout comes back, its lease is gone: remove them there by hand")
    again = f"; while it is planned, worktree start {phase_id} leases it again" if status == "planned" else ""
    print(f"phase {phase_id} ({status}) now runs on this checkout's default stream: next selects it here and close "
          f"{phase_id} closes it here{again}")
    print("execution=cleared (the phase_lease_released event keeps it)")


def cloud_phases_leased_elsewhere(phases) -> set:
    """The ids of the active phases leased to another checkout, whose files this checkout never writes: the rebuild
    renders no ## Slices block for them (their holder renders it, and the pull brings it). Read from the disk's
    phase.json (after the begin step it is sikstack's copy) and, inside a command, from the leases its begin step read
    from sikstack, less the ones this command releases. Empty in local mode."""
    if not cloud_linked():
        return set()
    me = cloud_my_checkout()
    out = set()
    for phase in phases:
        lease = cloud_lease(phase)
        if lease is not None and lease["checkout"] != me:
            out.add(str(phase.get("id")))
    session = CloudSession.active
    if session is not None:
        out |= set(session.leased) - session.lease_exempt
    return out


CLOUD_ACTIVE_PHASE_FILE = re.compile(r"works/phases/active/([^/]+)/.+")
CLOUD_PUT_BACK = "put-back"  # .hi2vi/put-back/<path>: this disk's copy of a file the begin step put back (never synced)


def cloud_session_checkout() -> str:
    """The running command's checkout id (worktree start names the phase checkout after it)."""
    session = CloudSession.active
    return session.link.checkout if session is not None else CloudLink().checkout


def cloud_lease_release(phase_id: str) -> None:
    """worktree teardown's release: this command's commit step may change the phase's folder although its lease names
    another checkout (the lease goes in the same batch)."""
    if CloudSession.active is not None:
        CloudSession.active.lease_exempt.add(phase_id)


def cloud_snapshot(folders=(), files=()) -> dict:
    """{rel: bytes, or None for no file}: every file under `folders` and each of `files`, as the disk has them now
    (cloud_push_now's restore)."""
    out = {}
    for folder in folders:
        root = ROOT / folder
        for dirpath, _dirnames, filenames in os.walk(str(root)):
            for name in filenames:
                path = Path(dirpath) / name
                if path.is_file() and not path.is_symlink():
                    out[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    for rel in files:
        path = ROOT / rel
        out[rel] = path.read_bytes() if path.is_file() else None
    return out


def cloud_push_now(restore: dict, what: str, folders=()) -> None:
    """Send this command's changes so far as their own batch, now (worktree start's stamp: compare-and-swap on
    phase.json through base_rev, before any worktree is cut). On sikstack's 409 everything the command changed is put
    back as it found it -- each file of `restore` (cloud_snapshot: {rel: bytes, or None for no file}), and any file
    under `folders` the snapshot lacks is removed -- then the generated files are rebuilt, so the commit step that
    follows the refusal has nothing of this command to send: one line, nothing cut and nothing in sikstack. Any other
    stop is the commit step's own line."""
    session = CloudSession.active
    if session is None:
        raise SystemExit(f"{what}: refused -- no cloud session holds this command (nothing was written)")
    try:
        session.commit(evict=False)
    except CloudConflict as exc:
        for rel, data in cloud_snapshot(folders).items():
            if rel not in restore:
                _cloud_remove(rel)
        for rel, data in restore.items():
            if data is None:
                _cloud_remove(rel)
            elif not (ROOT / rel).is_file() or (ROOT / rel).read_bytes() != data:
                _cloud_write_bytes(ROOT / rel, data)
        rebuild_index_and_state()
        by = next((str(c["by"]) for c in exc.conflicts if isinstance(c, dict) and c.get("by")), None)
        held = ", ".join(sorted(rel for rel in restore if rel.endswith("phase.json"))) or "its files"
        raise SystemExit(f"{what} refused: another checkout changed it first (sikstack answered 409 on {held}"
                         f"{f', by {by}' if by else ''}), so the lease is not taken: nothing was cut and nothing was "
                         "written; run next to see where it runs")
    except CloudError as exc:
        raise SystemExit(cloud_stop_line(exc, "commit"))
    session.set_journal("running", pid=os.getpid())  # the rest of the command runs inside the boundary as before


def cloud_phase_checkout() -> bool:
    """True when this linked checkout is a worktree phase's own (its workflow branch is a stamped phase's stream)."""
    return current_stream(all_active_phases()) is not None


def cloud_phase_checkout_join(nested_wt, host_wt, child: str) -> tuple:
    """worktree start's last step in a linked checkout: the phase checkout's own [cloud] table (this one's, with its own
    checkout id), then its join, run by this engine in that checkout (`link --phase-join`: its own lock and its own
    .hi2vi/ base). Returns (exit code, output)."""
    link = dict(cloud_read_link() or {})
    link.update(checkout=child, linked_at=now_iso())
    config_write_table(Path(nested_wt) / "config.toml", CLOUD_TABLE, CLOUD_TABLE_NOTE, link)
    env = dict(os.environ, **{ROOT_ENV: str(nested_wt)})
    try:
        proc = subprocess.run([sys.executable, str(ENGINE), "link", "--phase-join"], cwd=str(host_wt), env=env,
                              capture_output=True, text=True)
    except OSError as exc:
        return 1, f"the phase checkout's join could not start ({exc})"
    return proc.returncode, "\n".join(l for l in (proc.stdout + proc.stderr).splitlines() if l.strip())


def cloud_phase_join() -> int:
    """`link --phase-join`, run by worktree start in a worktree phase's new checkout (its nested worktree, whose
    [cloud] table worktree start wrote): its tracked files never count as truth, so the truth set on disk is cleared
    and sikstack's taken (the cold set recorded, never fetched), under its own lock and its own .hi2vi/ base."""
    prog = "sikstack link --phase-join"
    engine_refuse_stale()
    try:
        link = cloud_read_link()
    except (OSError, ValueError) as exc:
        raise SystemExit(f"{prog}: config.toml's [{CLOUD_TABLE}] table is unreadable ({exc}): nothing was written")
    if not isinstance(link, dict) or "." not in str(link.get("checkout") or ""):
        raise SystemExit(f"{prog}: this checkout has no phase checkout id in its [{CLOUD_TABLE}] table (worktree start "
                         "writes one): nothing was written")
    if (ROOT / CLOUD_DIR / "base.json").exists():
        raise SystemExit(f"{prog}: this checkout has joined sikstack already ({shown(ROOT / CLOUD_DIR)}/base.json): "
                         "nothing was written")
    (ROOT / CLOUD_DIR).mkdir(exist_ok=True)
    try:
        with CloudLock():
            session = CloudSession(["link", "--phase-join"])
            for rel in sorted(cloud_scan({})):  # the tracked copy: never truth here
                _cloud_remove(rel)
            session.cache = {}
            session.begin()
            session.commit()
    except Exception as exc:  # noqa: BLE001 - one line, whatever stopped the join
        raise SystemExit(f"{prog}: {cloud_stop_line(exc, 'link')}")
    print(f"phase checkout {session.link.checkout} joined sikstack's workspace at r{session.base['head']} "
          "(its own .hi2vi/ base; the tracked files never count as truth there)")
    return 0


def cloud_phase_checkout_problem(nested_wt):
    """worktree teardown's check of a phase checkout's folder before it is removed: one phrase naming what sikstack
    lacks from it (a journal: an interrupted command or an unsent batch; a change on disk past its base), or None."""
    root = Path(nested_wt)
    hi = root / CLOUD_DIR
    if (hi / "journal.json").exists():
        try:
            state = (read_json(hi / "journal.json") or {}).get("state")
        except (OSError, ValueError):
            state = "unreadable"
        return f"a journal ({state}: a command there stopped before its changes reached sikstack)"
    try:
        base = read_json(hi / "base.json")
    except (OSError, ValueError):
        return None if not hi.exists() else "no readable .hi2vi/base.json (it never finished joining)"
    files = base.get("files") if isinstance(base, dict) and isinstance(base.get("files"), dict) else {}
    disk = {}
    for top in ("works", "docs"):
        for dirpath, dirnames, filenames in os.walk(str(root / top)):
            if _cloud_ignored_dir(Path(dirpath)):
                dirnames[:] = []
                continue
            for name in filenames:
                path = Path(dirpath) / name
                rel = path.relative_to(root).as_posix()
                if cloud_truth_rel(rel) and path.is_file() and not path.is_symlink():
                    try:
                        disk[rel] = _sha(path.read_bytes())
                    except OSError:
                        continue
    changed = []
    for rel in sorted(set(files) | set(disk)):
        b = files.get(rel) if isinstance(files.get(rel), dict) else {}
        if rel not in disk:
            if not cloud_cold(rel) and b:
                changed.append(rel)  # deleted here, never sent
            continue
        if cloud_kind(rel) == "append":
            data = (root / rel).read_bytes()
            offset = b.get("offset") if isinstance(b.get("offset"), int) else 0
            if data.rfind(b"\n", offset) + 1 > offset:
                changed.append(rel)  # complete lines past the synced offset
            continue
        if disk[rel] != b.get("sha256"):
            changed.append(rel)
    if changed:
        more = f" and {len(changed) - 1} more" if len(changed) > 1 else ""
        return f"{len(changed)} change(s) sikstack lacks ({changed[0]}{more})"
    return None


class CloudSession:
    """One command's boundary in a linked checkout: begin (pull, pre-command scan), then commit (its batches, in order).
    The newest session is `active`: the cold reads (wf_cold) fetch through it, so a read inside a command uses the
    session (and the lock) that command already holds."""

    active = None

    def __init__(self, tokens: list, deadline=None) -> None:
        self.tokens = list(tokens)
        self.dir = ROOT / CLOUD_DIR
        self.link = CloudLink()
        self.link.deadline = deadline
        self.base = self._load("base.json") or {}
        if not isinstance(self.base.get("files"), dict) or not isinstance(self.base.get("head"), int):
            self.base = {"schema": CLOUD_SCHEMA, "head": 0, "files": {}}
        cloud_settle_pull(self.base)  # in memory only: the next save_base records it, with the lock held
        self.cache = self._load("stat.json") or {}
        self.pre = {}
        self.inbox_pending = None  # P1's count, read at the begin step; None: unknown, so the inbox is asked
        self.feedback_untriaged = None  # P1's untriaged feedback count (0.22.0), for next's line; None: not named
        self.cloud_head = None  # the newest head sikstack named (P1, a manifest, a landed batch): eviction needs base = it
        self.evicted = 0  # files the last eviction took off the disk
        self.leased = {}  # {phase id: holder}: the phases leased to another checkout, read after the begin step's pull
        self.put_back = {}  # {phase id: (holder, [paths])}: local divergences in a phase leased elsewhere, put back
        self.lease_exempt = set()  # phases whose lease this command releases (worktree teardown)
        CloudSession.active = self

    def _load(self, name: str):
        try:
            data = read_json(self.dir / name)
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _unreachable(self, why: str) -> CloudError:
        return CloudError(f"sikstack is not reachable at {self.link.server} ({why}): in cloud mode nothing runs offline, "
                          "and nothing was changed.")

    def _ask(self, method: str, route: str, body=None) -> dict:
        """A begin-step request: anything but a 200 stops the command before it runs. P1 head names the head
        this checkout last synced (X-Sikstack-Base), so a read-only day still counts as synced in sikstack."""
        extra = {"X-Sikstack-Base": str(self.base["head"])} if route == "head" else None
        try:
            status, payload = self.link.call(method, route, body, extra)
        except CloudUnreachable as exc:
            raise self._unreachable(str(exc))
        if status != 200 and self.link.blocked:
            raise CloudError(f"sikstack is not reachable at {self.link.server}: the request was {self.link.blocked}, by "
                             "something in front of it; in cloud mode nothing runs offline, and nothing was changed.")
        if status in (401, 403):
            cloud_note_refused(self.link._key, status)
            raise CloudError(cloud_refused_line(self.link.server, status, "nothing was changed"))
        if status != 200:
            raise self._unreachable(f"HTTP {status} on {route.split('?')[0]}")
        return payload

    def fetch(self, paths) -> dict:
        """P3 for any number of paths: {rel: (item, bytes)} of the live ones. sikstack answers one page at a time
        (`rest` names the asked paths left for the next request) and a path with no live record is simply
        absent; each request asks for at most CLOUD_FETCH_PATHS paths. An answer that does not decode (not a
        list of files, content that is not text, base64 that is not base64) stops it before anything is written."""
        import base64
        got, queue = {}, list(dict.fromkeys(paths))
        while queue:
            ask, queue = queue[:CLOUD_FETCH_PATHS], queue[CLOUD_FETCH_PATHS:]
            while ask:
                answer = self._ask("POST", "fetch", {"paths": ask})
                files = answer.get("files") or []
                if not isinstance(files, list):
                    raise self._unreachable("a malformed fetch answer")
                for item in files:
                    rel = item.get("path") if isinstance(item, dict) else None
                    if not isinstance(rel, str) or rel not in ask:
                        continue
                    raw = item.get("content") or ""
                    try:
                        if not isinstance(raw, str):
                            raise TypeError(type(raw).__name__)
                        data = base64.b64decode(raw) if item.get("encoding") == "base64" else raw.encode("utf-8")
                    except (TypeError, ValueError):  # binascii.Error and UnicodeEncodeError are ValueErrors
                        how = "base64" if item.get("encoding") == "base64" else "utf-8 text"
                        raise self._unreachable(f"a fetched file did not decode as {how}: {rel}")
                    if _sha(data) != item.get("sha256"):
                        raise self._unreachable(f"a fetched file did not match its sha256: {rel}")
                    got[rel] = (item, data)
                rest = [r for r in (answer.get("rest") or []) if isinstance(r, str) and r in ask and r not in got]
                if len(rest) >= len(ask):
                    raise self._unreachable("a fetch page returned nothing")
                ask = rest
        return got

    def save_base(self) -> None:
        write_json(self.dir / "base.json", self.base)

    def save_cache(self) -> None:
        now = time.time_ns()
        keep = {rel: entry for rel, entry in self.cache.items() if entry[0] < now - CLOUD_RACY_NS}
        write_text(self.dir / "stat.json", json.dumps(keep, separators=(",", ":"), sort_keys=True) + "\n")

    # The journal ---------------------------------------------------------------------------------
    def journal(self):
        return self._load("journal.json")

    def set_journal(self, state: str, **fields) -> None:
        write_json(self.dir / "journal.json", dict({"schema": CLOUD_SCHEMA, "state": state,
                                                   "command": shlex.join(self.tokens), "at": now_iso()}, **fields))

    def clear_journal(self) -> None:
        try:
            (self.dir / "journal.json").unlink()
        except FileNotFoundError:
            pass
        shutil.rmtree(str(self.dir / "outbox"), ignore_errors=True)

    def mark_crashed(self, exc: BaseException) -> None:
        """The command raised (not a refusal): the journal stays `running` and names the crash for the next
        command's line. Best effort: the original exception is what propagates."""
        try:
            entry = self.journal() or {}
            if entry.get("state") == "running":
                write_json(self.dir / "journal.json", dict(entry, crashed=exc.__class__.__name__))
        except Exception:  # noqa: BLE001 - never mask the command's own crash
            pass

    def _recover(self) -> None:
        """Journal, step 3 of the begin step: resend a batch whose answer was lost (`pushing`), or refuse after
        a command that died midway (`running`). Nothing runs past an interrupted state."""
        entry = self.journal()
        if entry is None:
            return
        if entry.get("state") == "pushing" and isinstance(entry.get("batches"), list):
            self._push([str(b) for b in entry["batches"]], begin=True)
            entry = self.journal()  # a sync --keep's push resumes the interrupted state it was made in
            if entry is None:
                return
        crashed = f", {entry['crashed']}" if isinstance(entry.get("crashed"), str) else ""
        changed = self._count_changed()
        raise CloudError(f"the last command here ({entry.get('command') or 'unknown'}) stopped before it finished"
                         f"{crashed}: {changed} file(s) changed by it are on disk but not in sikstack (interrupted): "
                         "run sync to see them (nothing was changed)")

    def _count_changed(self) -> int:
        files, disk = self.base["files"], cloud_scan(dict(self.cache))
        return sum(1 for rel in set(files) | set(disk)
                   if disk.get(rel) != (files.get(rel) or {}).get("sha256") and not (rel not in disk and cloud_cold(rel)))

    # The begin step ------------------------------------------------------------------------------
    def begin(self, inbox: bool = False) -> None:
        """Steps 3 to 6: the journal, P1 head, a fast-forward pull, the pre-command scan, journal `running`.
        Called with the checkout's lock held (`cloud_run`, or a step inside the boundary). `inbox` (next):
        the web's agenda inbox is applied after the pull, before the command reads the disk."""
        self._recover()
        info = self._ask("GET", "head")
        if str(info.get("project_id")) != self.link.project:
            raise CloudError(f"sikstack answered for project {info.get('project_id')}, not {self.link.project}: "
                             "this checkout's link is broken, and nothing was changed")
        self.inbox_pending = info.get("inbox_pending")
        self.feedback_untriaged = _cloud_count(info.get("feedback_untriaged"))
        disk = cloud_scan(self.cache)
        head = info.get("head")
        self.cloud_head = head if isinstance(head, int) else None
        if isinstance(head, int) and head != self.base["head"] and self._pull(disk):
            disk = cloud_scan(self.cache)
        if self.settle_appends():
            disk = cloud_scan(self.cache)
        if project_facts_fold():  # works/project.json, sikstack's copy of the marker's project facts (written when absent)
            disk = cloud_scan(self.cache)
        if inbox and cloud_inbox_step(self):
            disk = cloud_scan(self.cache)
        self.read_leases(disk)
        if self.put_back_leased(disk):
            disk = cloud_scan(self.cache)
        self.say_put_back()
        self.pre = disk
        self.set_journal("running", pid=os.getpid())

    def read_leases(self, disk=None) -> None:
        """`leased`: the phases sikstack holds leased to another checkout, after the pull (cloud_leases)."""
        me = self.link.checkout
        self.leased = {pid: lease["checkout"] for pid, lease in cloud_leases(self, disk).items() if lease["checkout"] != me}

    def _phase_divergence(self, disk: dict, pids) -> dict:
        """{phase id: [paths]}: each path under the folder of a phase in `pids` whose disk copy differs from the base
        (changed, added or deleted here; a cold path absent here is never one, nor the event log)."""
        files, out = self.base["files"], {}
        for rel in sorted(set(files) | set(disk)):
            m = CLOUD_ACTIVE_PHASE_FILE.fullmatch(rel)
            if not m or m.group(1) not in pids or cloud_kind(rel) == "append":
                continue
            here, b = disk.get(rel), files.get(rel)
            if here is None and (b is None or cloud_cold(rel)):
                continue
            if here != (b or {}).get("sha256"):
                out.setdefault(m.group(1), []).append(rel)
        return out

    def put_back_leased(self, disk: dict) -> bool:
        """The begin step's, after read_leases: every local divergence in the folder of a phase leased to another
        checkout (a stale copy, a hand edit, a racing write) is put back from sikstack's copy -- written, or removed when
        sikstack holds no live record of it -- with its base entry, since this checkout may never send it. Recorded in
        `put_back` for one line each (say_put_back). Returns True when a file was written or removed (the generated
        files are then rebuilt)."""
        divergent = self._phase_divergence(disk, set(self.leased)) if self.leased else {}
        if not divergent:
            return False
        rels = [rel for paths in divergent.values() for rel in paths]
        got, files = self.fetch(rels), self.base["files"]
        for rel in rels:
            self._keep_local(rel)
            if rel in got:
                item, data = got[rel]
                _cloud_write_bytes(ROOT / rel, data)
                files[rel] = {"rev": item.get("rev"), "sha256": item.get("sha256"), "kind": cloud_kind(rel)}
            else:
                _cloud_remove(rel)
                files.pop(rel, None)
            self.cache.pop(rel, None)
        self.save_base()
        for pid, paths in divergent.items():
            self.put_back.setdefault(pid, (self.leased[pid], []))[1].extend(paths)
        cloud_rebuild(rels)
        return True

    def _keep_local(self, rel: str) -> None:
        """Before a put-back overwrites or removes a file: this disk's copy, kept under .hi2vi/put-back/ (never synced,
        never read back), so a hand edit there is not lost. Best effort: the put-back goes on without it."""
        path = ROOT / rel
        try:
            if path.is_file() and not path.is_symlink():
                _cloud_write_bytes(self.dir / CLOUD_PUT_BACK / rel, path.read_bytes())
        except OSError:
            pass

    def say_put_back(self) -> None:
        """One line per phase leased elsewhere whose local divergence was put back (stderr: a --json stdout stays
        valid); then the record is cleared."""
        for pid, (holder, paths) in sorted(self.put_back.items()):
            paths = list(dict.fromkeys(paths))
            more = f" and {len(paths) - 1} more" if len(paths) > 1 else ""
            print(f"put back {len(paths)} file(s) of phase {pid} from sikstack's copy ({paths[0]}{more}): it is leased to "
                  f"checkout {holder}, so only that checkout changes it; this checkout's copy never reaches sikstack and "
                  f"is kept in {shown(self.dir / CLOUD_PUT_BACK)}/", file=sys.stderr)
        self.put_back = {}

    def _pull(self, disk: dict, strict: bool = True):
        """Fast-forward the disk to sikstack's head. A path changed on both sides is a mismatch: refused before
        anything is written. Returns True when a file was written or deleted (the generated files are then
        rebuilt). Not `strict` (sync): the clean paths are pulled, the mismatched ones left as they are, the
        base's head kept (so the next manifest names them again), and the list of mismatched paths returned.
        The cold set is never written from sikstack: a cold path absent here is only recorded in the base (rev,
        sha, kind; a deletion drops it), so a fresh join takes the working set alone; a cold path present here
        keeps the rules of any other path. The event log's lines from other checkouts are never appended here:
        the pull records the record's rev, and this checkout's own synced offset stays as it was."""
        manifest = self._ask("GET", f"manifest?since={self.base['head']}")
        new_head, changes = manifest.get("head"), manifest.get("changes")
        if not isinstance(new_head, int) or not isinstance(changes, list):
            raise self._unreachable("a malformed manifest")
        files = self.base["files"]
        fetch, delete, same, mismatch, appends, by_path = {}, [], {}, [], {}, {}
        for change in changes:
            rel = change.get("path") if isinstance(change, dict) else None
            if not cloud_truth_rel(rel):
                continue  # nothing outside the truth set is ever written from the cloud
            by_path[rel] = change
            b, here = files.get(rel), disk.get(rel)
            if cloud_kind(rel) == "append" or change.get("kind") == "append":
                appends[rel] = change  # appends never conflict, and sikstack's lines stay in sikstack
            elif change.get("deleted"):
                if here is None:
                    same[rel] = None
                elif b is not None and here == b.get("sha256"):
                    delete.append(rel)
                else:
                    mismatch.append(rel)
            elif here is None and cloud_cold(rel):
                same[rel] = change  # cold: recorded, never fetched (an evicted path, or a fresh join's)
            elif here is not None and here == change.get("sha256"):
                same[rel] = change
            elif (b is None and here is None) or (b is not None and here == b.get("sha256")):
                fetch[rel] = change
            else:
                mismatch.append(rel)
        if mismatch:  # a path both sides changed in a phase leased elsewhere: only its holder writes it, so sikstack's wins
            theirs = self._leased_elsewhere_now({m.group(1) for m in map(CLOUD_ACTIVE_PHASE_FILE.fullmatch, mismatch) if m})
            for rel in list(mismatch):
                m = CLOUD_ACTIVE_PHASE_FILE.fullmatch(rel)
                if not m or m.group(1) not in theirs:
                    continue
                mismatch.remove(rel)
                self._keep_local(rel)
                if by_path[rel].get("deleted"):
                    delete.append(rel)
                else:
                    fetch[rel] = by_path[rel]
                self.put_back.setdefault(m.group(1), (theirs[m.group(1)], []))[1].append(rel)
        if mismatch and strict:
            raise CloudError(f"{len(mismatch)} files differ between this checkout and sikstack: run sync to see them "
                             "(nothing was changed)")
        got = {}
        if fetch:
            got = self.fetch(sorted(fetch))
            missing = sorted(set(fetch) - set(got))
            if missing:
                raise self._unreachable(f"{len(missing)} file(s) missing from the fetch, first {missing[0]}")
        written, at = [], None  # the paths written or deleted so far, and the path in hand
        try:
            for rel, (item, data) in sorted(got.items()):
                path, at = ROOT / rel, rel
                _cloud_write_bytes(path, data)
                files[rel] = {"rev": item.get("rev"), "sha256": item.get("sha256"), "kind": "file"}
                written.append(rel)
            for rel in delete:
                at = rel
                _cloud_remove(rel)
                files.pop(rel, None)
                written.append(rel)
        except OSError as exc:  # record what landed (the head stays), so the next command's pull resumes from it
            try:
                self.save_base()
                if written:
                    cloud_rebuild(written)
            except Exception:  # noqa: BLE001 - the write error is the line to show
                pass
            raise CloudError(f"{at} could not be written here from sikstack ({exc.__class__.__name__}: "
                             f"{exc.strerror or exc}): {len(written)} pulled path(s) landed before it and are recorded "
                             "in .hi2vi/base.json; fix it, then run the command again (the pull resumes from there)")
        for rel, change in same.items():
            if change is None:
                files.pop(rel, None)
            else:
                files[rel] = {"rev": change.get("rev"), "sha256": change.get("sha256"), "kind": "file"}
        for rel, change in appends.items():
            self._pull_append(rel, change)
        if not mismatch:
            self.base["head"] = new_head
            self.cloud_head = new_head
        self.save_base()
        wrote = bool(got or delete)
        if wrote:
            cloud_rebuild(list(got) + delete)
        return wrote if strict else sorted(mismatch)

    def _leased_elsewhere_now(self, pids) -> dict:
        """{phase id: holder} of those of `pids` whose phase.json, as sikstack holds it now, leases them to another
        checkout (the pull's mismatches are read against it, never against this disk's copy)."""
        rels = {f"works/phases/active/{pid}/phase.json": pid for pid in pids}
        out = {}
        for rel, (_item, data) in (self.fetch(sorted(rels)) if rels else {}).items():
            try:
                record = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                continue
            lease = cloud_lease(record) if isinstance(record, dict) else None
            if lease is not None and lease["checkout"] != self.link.checkout:
                out[rels[rel]] = lease["checkout"]
        return out

    def _pull_append(self, rel: str, change: dict) -> None:
        """The pull's record of an append file (the event log): its rev only. A base with no entry yet gets one that
        says what of the local file sikstack holds: nothing (no file, or an empty one), all of it (equal bytes), or
        unknown (sha256 None), which the next settle_appends answers against sikstack's copy."""
        files = self.base["files"]
        if change.get("deleted"):
            files.pop(rel, None)
            return
        b = files.get(rel)
        if isinstance(b, dict) and b.get("kind") == "append":
            files[rel] = dict(b, rev=change.get("rev"))
            return
        try:
            data = (ROOT / rel).read_bytes()
        except OSError:
            data = b""
        if not data:
            files[rel] = {"rev": change.get("rev"), "sha256": CLOUD_EMPTY_SHA, "kind": "append", "offset": 0}
        elif _sha(data) == change.get("sha256"):
            files[rel] = {"rev": change.get("rev"), "sha256": _sha(data), "kind": "append", "offset": len(data)}
        else:
            files[rel] = {"rev": change.get("rev"), "sha256": None, "kind": "append", "offset": 0}

    def settle_appends(self) -> bool:
        """Make every append file's base entry true of the disk again: its first `offset` bytes are what sikstack
        holds of it. When they are not (an eviction stopped between the file's rewrite and base.json, a hand
        edit, a joined checkout's own copy, unlink's restored log), sikstack's copy is fetched and every local
        line it already holds is dropped from the disk (it lives in sikstack), the rest kept as not yet sent, with
        the offset at 0. Never a revisioned put of the log: its lines reach sikstack once, as appends. Returns True
        when a file was rewritten."""
        files, wrote = self.base["files"], False
        for rel, b in sorted(files.items()):
            if cloud_kind(rel) != "append" or not isinstance(b, dict):
                continue
            path = ROOT / rel
            try:
                data = path.read_bytes()
            except OSError:
                continue  # no file: nothing here is unsent
            offset = b.get("offset")
            if b.get("kind") == "append" and isinstance(offset, int) and 0 <= offset <= len(data) \
                    and _sha(data[:offset]) == b.get("sha256"):
                continue
            item, cloud = self.fetch([rel]).get(rel, (None, b""))
            held, lines = {}, cloud.split(b"\n")
            if lines[-1] == b"":
                lines.pop()  # the newline closing the last line (or an empty record)
            for line in lines:
                held[line] = held.get(line, 0) + 1
            cut = data.rfind(b"\n") + 1
            keep = []
            for line in data[:cut].split(b"\n")[:-1]:
                if held.get(line, 0):
                    held[line] -= 1
                else:
                    keep.append(line + b"\n")
            pending = b"".join(keep) + data[cut:]
            if pending != data:
                _cloud_write_bytes(path, pending)
                self.cache.pop(rel, None)
                wrote = True
            files[rel] = {"rev": (item or {}).get("rev", b.get("rev")), "sha256": CLOUD_EMPTY_SHA, "kind": "append",
                          "offset": 0}
            self.save_base()
        return wrote

    # The commit step -----------------------------------------------------------------------------
    def _origin(self, rel: str, sha) -> str:
        """`command` when the command itself changed the path, `carried` when it changed before (an agent)."""
        return "carried" if self.pre.get(rel) == sha else "command"

    def _diff(self, post: dict, skip=()) -> list:
        """[(wire op, base entry after a 200 or None for a delete)] of every truth-set difference, bar the
        paths in `skip` (sync's mismatched paths, which only `sync --keep` resolves). A cold path in the base and
        absent here is unchanged (evicted: sikstack holds it), never a delete and never half of a move; the event
        log sends only its lines past the synced offset, never a put."""
        files, out, adds, dels = self.base["files"], [], {}, {}
        for rel in sorted((set(files) | set(post)) - set(skip)):
            b, here = files.get(rel), post.get(rel)
            if b is None:
                adds[rel] = here
                continue
            if here is None:
                if not cloud_cold(rel):
                    dels[rel] = b
                continue
            if here == b.get("sha256"):
                continue
            data = (ROOT / rel).read_bytes()
            if cloud_kind(rel) == "append":
                offset = b.get("offset") if b.get("kind") == "append" else None
                if not (isinstance(offset, int) and 0 <= offset <= len(data) and _sha(data[:offset]) == b.get("sha256")):
                    offset = 0  # settle_appends ran at the begin step: only a write since then gets here
                op = self._append_op(rel, data, offset, b.get("rev"), here)
                if op:
                    out.append(op)
                continue
            out.append(self._put_op(rel, data, b.get("rev"), here))
        # P7: a delete and an add of equal content are one move, so the record's history follows it.
        for rel, b in sorted(dels.items()):
            match = [a for a, sha in adds.items() if sha == b.get("sha256") and cloud_kind(a) == cloud_kind(rel)]
            if not match:
                out.append(({"op": "delete", "path": rel, "base_rev": b.get("rev"),
                             "origin": "carried" if rel not in self.pre else "command"}, None, rel))
                continue

            def tail(a, parts=rel.split("/")):
                other, n = a.split("/"), 0
                while n < min(len(parts), len(other)) and parts[-1 - n] == other[-1 - n]:
                    n += 1
                return (-n, a)
            to = min(match, key=tail)
            del adds[to]
            out.append(({"op": "move", "from": rel, "to": to, "base_rev": b.get("rev"),
                         "origin": "command" if rel in self.pre else "carried"}, dict(b), to))
        for rel, here in sorted(adds.items()):
            data = (ROOT / rel).read_bytes()
            if cloud_kind(rel) == "append":
                op = self._append_op(rel, data, 0, None, here)
                if op:
                    out.append(op)
            else:
                out.append(self._put_op(rel, data, None, here))
        return out

    def _put_op(self, rel: str, data: bytes, base_rev, here: str) -> tuple:
        encoding, content = _cloud_content(data)
        op = {"op": "put", "path": rel, "base_rev": base_rev, "sha256": here, "encoding": encoding,
              "content": content, "origin": self._origin(rel, here)}
        entry = {"rev": None, "sha256": here, "kind": cloud_kind(rel)}
        if entry["kind"] == "append":
            op["kind"] = "append"
            entry["offset"] = len(data)
        return op, entry, rel

    def _append_op(self, rel: str, data: bytes, offset: int, rev, here: str):
        """P6: the complete lines past the synced offset, or None when there are none. A byte that is not utf-8
        goes as U+FFFD: a revisioned put would replace sikstack's whole log with this disk's unsent tail."""
        cut = data.rfind(b"\n", offset) + 1
        if cut <= offset:
            return None
        lines = data[offset:cut].decode("utf-8", errors="replace").split("\n")[:-1]
        entry = {"rev": rev, "sha256": _sha(data[:cut]), "kind": "append", "offset": cut}
        return {"op": "append", "path": rel, "lines": lines, "origin": self._origin(rel, here)}, entry, rel

    def commit(self, skip=(), evict: bool = True) -> int:
        """Steps 1 to 4: diff, the batches (each under CLOUD_BATCH_MAX as sent), journal `pushing`, P4, the base
        updated per landed batch, the journal cleared. A 409 or a network error keeps the disk as it is.
        Then (`evict`) the cold set is thinned, only once the push landed or there was nothing to push.
        Returns the number of ops sent. A stale process (an older engine than the stamp, judged after the begin step's
        pull) sends nothing and thins nothing: the journal its begin step opened is cleared, and a change on disk stays
        in the base's diff for a current engine's next command."""
        if engine_verdict()["stale"]:
            self.clear_journal()
            return 0
        if self.settle_appends():
            self.save_cache()
        post = cloud_scan(self.cache)
        planned = self._diff(post, skip)
        self.save_cache()
        held = {pid: who for pid, who in self.leased.items() if pid not in self.lease_exempt}
        for op, _entry, _rel in planned if held else ():
            for rel in (op.get("path"), op.get("from"), op.get("to")):
                bits = rel.split("/") if isinstance(rel, str) else []
                if len(bits) > 4 and bits[:3] == ["works", "phases", "active"] and bits[3] in held:
                    self.clear_journal()
                    raise CloudError(f"{rel} is in phase {bits[3]}, leased to checkout {held[bits[3]]}, its worktree "
                                     "phase's own checkout: nothing was sent to sikstack; make that change there, or put "
                                     f"sikstack's copy back here with sync --keep cloud {rel}")
        if not planned:
            self.clear_journal()
        else:
            self.send(planned)
        if evict:
            self.evict(post)  # the send writes only the session's own folder: the truth set on disk is still `post`
        return len(planned)

    def evict(self, disk=None) -> int:
        """Take off the disk what sikstack provably holds: each cold file whose bytes, hashed now, equal the base's
        sha256, and the event log's synced lines. Runs only with no journal (the push landed, the base updated)
        and the base at the newest head sikstack named. Never touches a path outside the truth set (a folder
        whose .gitignore is `*`), a cold file the base lacks (sikstack does not hold it) or one whose bytes
        differ from the base's (a change not yet sent). Each file goes on its own and the base is never changed
        for it (an evicted path stays in the base), so a stop midway leaves files the next eviction takes; the
        event log is rewritten to its unsent tail first, then its offset set to 0 (stopped between, the next
        settle_appends drops what sikstack holds). Returns the number of files taken off. `disk`: the caller's scan,
        when nothing has written the truth set since."""
        self.evicted = 0
        if self.journal() is not None or not isinstance(self.cloud_head, int) or self.base["head"] != self.cloud_head:
            return 0
        files, logs = self.base["files"], False
        for rel in sorted(disk if disk is not None else cloud_scan(self.cache)):
            b = files.get(rel)
            if not cloud_cold(rel) or not isinstance(b, dict):
                continue
            path = ROOT / rel
            try:
                data = path.read_bytes()
            except OSError:
                continue
            if cloud_kind(rel) == "append":
                offset = b.get("offset")
                if not (b.get("kind") == "append" and isinstance(offset, int) and 0 < offset <= len(data)
                        and _sha(data[:offset]) == b.get("sha256")):
                    continue
                _cloud_write_bytes(path, data[offset:])
                files[rel] = dict(b, sha256=CLOUD_EMPTY_SHA, offset=0)
                self.cache.pop(rel, None)
                logs = True
                continue
            if b.get("kind") != "file" or _sha(data) != b.get("sha256"):
                continue
            if re.fullmatch(r"works/phases/archived/[^/]+/phase\.json", rel):  # its reads (agenda links, the PR
                try:  # stack, ids) then never cost a fetch on this machine; best effort, the bytes just checked
                    wf_cold.keep(rel, data)
                except OSError:
                    pass
            _cloud_remove(rel)
            self.cache.pop(rel, None)
            self.evicted += 1
        if logs:
            self.save_base()
        self.save_cache()
        return self.evicted

    def send(self, planned: list, resume=None, inbox=(), command=None) -> None:
        """The batches of `planned` ops, journaled in the outbox, then pushed. `resume`: a journal entry to put
        back once the push ends (sync --keep inside an interrupted state keeps its `running` journal). `inbox`:
        the agenda inbox results that travel with these ops, all in one batch (`command`: the argv it names)."""
        derived, phase_checkout = [], cloud_phase_checkout()
        for rel in CLOUD_DERIVED:
            if phase_checkout and rel == "works/state.json":  # a worktree phase's pointer never moves the default stream's
                continue
            try:
                derived.append({"path": rel, "content": (ROOT / rel).read_text(encoding="utf-8")})
            except (OSError, UnicodeDecodeError):
                pass
        try:
            batches = self._batches(planned, derived, inbox, command)
        except CloudError:
            self._end_push(resume)  # nothing was sent: the base still names the change, so the next command retries it
            raise
        outbox = self.dir / "outbox"
        for batch, updates in batches:
            write_text(outbox / f"{batch['batch_id']}.json",
                       json.dumps({"batch": batch, "updates": updates}, ensure_ascii=False) + "\n")
        fields = {"resume": resume} if resume else {}
        self.set_journal("pushing", batches=[batch["batch_id"] for batch, _ in batches], **fields)
        self._push([batch["batch_id"] for batch, _ in batches])

    def _end_push(self, resume=None) -> None:
        """A push is over (landed, or refused for good): clear the journal, or put back the entry it resumes."""
        if resume is None:
            entry = self.journal() or {}
            resume = entry.get("resume") if entry.get("state") == "pushing" else None
        self.clear_journal()
        if isinstance(resume, dict):
            write_json(self.dir / "journal.json", resume)

    def _batches(self, planned: list, derived: list, inbox=(), command=None) -> list:
        """[(wire batch, base updates)]: the ops in order, cut so that each batch's JSON as sent stays under
        CLOUD_BATCH_MAX; each batch has its own batch_id and carries the P9 records. One op too big for any
        batch refuses before anything is sent. Inbox results go in one batch with all of their ops (an entry's
        files and its result land together or not at all), so ops that would need two batches are refused."""
        import uuid

        def size(obj) -> int:
            return len(json.dumps(obj, ensure_ascii=False).encode("utf-8"))

        inbox = list(inbox or [])
        command = command or shlex.join(self.tokens)
        envelope = size({"batch_id": uuid.uuid4().hex, "command": command, "origin": "carried", "ops": [],
                         "events": [], "derived": derived, "inbox": inbox})
        groups, current, used = [], [], envelope
        for item in planned:
            n = size(item[0]) + 1  # the op and its comma
            if envelope + n > CLOUD_BATCH_MAX:
                raise CloudError(f"{item[2]} is {n:,} bytes as sent, over sikstack's {CLOUD_BATCH_MAX:,}-byte batch "
                                 "limit: it is on disk but not in sikstack; make it smaller, then run any command")
            if current and used + n > CLOUD_BATCH_MAX:
                groups.append(current)
                current, used = [], envelope
            current.append(item)
            used += n
        if current or (inbox and not groups):
            groups.append(current)
        if inbox and len(groups) > 1:
            raise CloudError(f"an agenda change's files are over sikstack's {CLOUD_BATCH_MAX:,}-byte batch limit, and they "
                             "must land in one batch with its result")
        out = []
        for group in groups:
            ops = [op for op, _, _ in group]
            batch = {"batch_id": uuid.uuid4().hex, "command": command,
                     "origin": "command" if inbox or any(op["origin"] == "command" for op in ops) else "carried",
                     "ops": ops, "events": [], "derived": derived, "inbox": inbox}
            updates = [{"op": op["op"], "from": op.get("from"), "path": rel, "entry": entry} for op, entry, rel in group]
            out.append((batch, updates))
        return out

    def _push(self, ids: list, begin: bool = False) -> None:
        """Send the journal's batches in order. Each 200 updates the base and leaves the journal; a resent
        batch_id gets sikstack's first answer, so a batch lands once. A 409 is final (the batch wrote nothing,
        the base still names the change, the journal is cleared); a lost answer or another status keeps the
        journal, so the next command resends the same batch."""
        def unsent(why: str) -> CloudError:
            if begin and why.startswith("sikstack unreachable"):
                return self._unreachable(why.split(": ", 1)[-1])
            return CloudError(f"this change is on disk but not in sikstack ({why}): run sync")

        remaining = list(ids)
        while remaining:
            bid = remaining[0]
            item = self._load(f"outbox/{bid}.json") if re.fullmatch(r"[0-9a-f]{32}", bid) else None
            if not isinstance(item, dict) or not isinstance(item.get("batch"), dict):
                raise CloudError(f"the unsent batch {bid} is missing from {shown(self.dir / 'outbox')}: this change "
                                 "is on disk but not in sikstack (interrupted): run sync")
            try:
                status, answer = self.link.call("POST", "commit", item["batch"])
            except CloudUnreachable as exc:
                raise unsent(f"sikstack unreachable: {exc}")
            if status == 409:
                self._end_push()
                raise CloudConflict(str(unsent(f"{len(answer.get('conflicts') or [])} conflict(s)")), answer.get("conflicts"))
            if status != 200 and self.link.blocked:
                raise unsent(f"the request was {self.link.blocked}")
            if status in (401, 403):  # the journal keeps the batch: a new key's next command sends it
                cloud_note_refused(self.link._key, status)
                raise CloudError(f"this change is on disk but not in sikstack: "
                                 f"{cloud_refused_line(self.link.server, status, 'the change is sent once the checkout has a key')}")
            if status != 200 or not isinstance(answer.get("head"), int):
                raise unsent(f"sikstack answered HTTP {status}")
            self._landed(answer, item.get("updates") or [])
            remaining.pop(0)
            if remaining:  # the journal keeps its command: a resend at the begin step is the earlier command's
                write_json(self.dir / "journal.json", dict(self.journal() or {}, batches=remaining))
            try:
                (self.dir / "outbox" / f"{bid}.json").unlink()
            except FileNotFoundError:
                pass
        self._end_push()

    def _landed(self, answer: dict, updates: list) -> None:
        revs = answer.get("revs") if isinstance(answer.get("revs"), dict) else {}
        files = self.base["files"]
        for u in updates:
            rel = u.get("path")
            if u.get("op") == "delete":
                files.pop(rel, None)
                continue
            if u.get("op") == "move":
                files.pop(u.get("from"), None)
            entry = dict(u.get("entry") or {})
            entry["rev"] = revs.get(rel, answer["head"])
            files[rel] = entry
        if answer["head"] == self.base["head"] + 1:
            self.base["head"] = answer["head"]  # else another writer landed between: the next pull reads from here
        self.cloud_head = max(answer["head"], self.cloud_head if isinstance(self.cloud_head, int) else 0)
        self.save_base()


def cloud_run(args: argparse.Namespace, tokens: list):
    """`main()`'s command call in a linked checkout, under the checkout's lock: begin, the command unchanged,
    then the commit (also after a refusal). A failed begin refuses before the command runs; a failed commit
    exits 1 even when the command succeeded, and a refusal's own line is kept. The session hook
    (CLOUD_FAIL_OPEN) never fails on the cloud: any cloud stop becomes a note and it runs on the disk, and its
    whole cloud time (the lock wait and every request) stays inside CLOUD_HOOK_BUDGET."""
    if args.cmd == "check" and os.environ.get(DEFAULT_REFRESH_ENV):
        return cloud_refresh(args)
    fail_open = args.cmd in CLOUD_FAIL_OPEN
    deadline = time.monotonic() + CLOUD_HOOK_BUDGET if fail_open else None
    lock = CloudLock(min(CLOUD_HOOK_LOCK_WAIT, CLOUD_HOOK_BUDGET) if fail_open else CLOUD_LOCK_WAIT)
    try:
        lock.acquire()
    except Exception as exc:  # noqa: BLE001 - one line, whatever stopped it
        if fail_open:
            return cloud_fail_open(args, cloud_stop_line(exc, "begin"))
        raise SystemExit(cloud_stop_line(exc, "begin"))
    try:
        return cloud_boundary(args, tokens, fail_open, deadline)
    finally:
        lock.release()


def cloud_refresh(args: argparse.Namespace):
    """A parallel stream's refresh of this default checkout (wf_store.refresh_default_checkout): `check` on the disk
    as it is, with no pull and no batch. What it changes is the generated files, which never sync (each phase.md's
    ## Slices block is rendered from this same disk, so it stays as the last pull left it); the leased phase's
    progress they show is read from its own checkout's files. It waits briefly for this checkout's lock, so it never
    writes beside a command running here; a lock still held skips it (that command rebuilds as it ends)."""
    lock = CloudLock(CLOUD_HOOK_LOCK_WAIT)
    try:
        lock.acquire()
    except CloudError:
        return 0
    try:
        engine_verdict()
        normalize_id_args(args)
        return args.func(args)
    finally:
        lock.release()


def cloud_fail_open(args: argparse.Namespace, line: str):
    """The hook's way past a cloud stop: the command runs on the disk as it is (its ids read from it), then the
    stop as a note."""
    normalize_id_args(args)
    engine_verdict()
    wf_cold.LENIENT = True  # an evicted file with no valid cached copy reads as absent: no second wait on the network
    try:
        result = args.func(args)
    finally:
        wf_cold.LENIENT = False
    print(f"note: {line}")
    return result


def cloud_boundary(args: argparse.Namespace, tokens: list, fail_open: bool = False, deadline=None):
    """The boundary itself, with the lock held. Every failure of the begin or the commit step is one line
    (cloud_stop_line): a refusal before the command, or "on disk but not in sikstack" after it. The command's typed
    ids are resolved after the begin step's pull, against the tree sikstack holds (a brief id names what another
    checkout made, and a number two phases now share is refused); an id refusal is a refusal like the
    command's own, so the commit step still runs."""
    try:
        session = CloudSession(tokens, deadline=deadline)
        session.begin(inbox=args.cmd in CLOUD_INBOX_AT)
    except Exception as exc:  # noqa: BLE001 - a CloudError's line, or any other failure named in one
        if fail_open:
            return cloud_fail_open(args, cloud_stop_line(exc, "begin"))
        raise SystemExit(cloud_stop_line(exc, "begin"))
    try:
        engine_verdict()  # after the begin step's pull, before the command: the stamp sikstack holds is judged
        normalize_id_args(args)
        leased = cloud_lease_refusal(args, session)
        if leased:
            raise SystemExit(leased)
        result = args.func(args)
    except SystemExit as stop:
        line = cloud_commit_step(session)
        if line is not None:
            if fail_open:
                print(f"note: {line}")
            elif stop.code in (None, 0):
                raise SystemExit(line)
            else:
                print(line, file=sys.stderr)
        raise
    except BrokenPipeError as crash:  # stdout's reader went away (`agenda | head -1`): not a crash when nothing changed
        if cloud_scan(session.cache) == session.pre:  # a read: the commit step has nothing to send and clears the journal
            cloud_commit_step(session)
        else:  # a write cut short mid-print: the journal stays `running` and names it, as any crash
            session.mark_crashed(crash)
        raise
    except BaseException as crash:  # a crash, not a refusal: no commit, the journal stays `running` and names it
        session.mark_crashed(crash)
        raise
    line = cloud_commit_step(session)
    if line is not None:
        if fail_open:
            print(f"note: {line}")
            return result
        raise SystemExit(line)
    return result


def cloud_commit_step(session: CloudSession):
    """The commit step after the command: None when it landed (or had nothing to send), else its one line. A
    failure that is not a CloudError leaves the journal as it was (`running` names it to the next command, a
    `pushing` one is resent)."""
    try:
        session.commit()
    except Exception as exc:  # noqa: BLE001 - one line, never a traceback after the command ran
        if not isinstance(exc, CloudError):
            session.mark_crashed(exc)
        return cloud_stop_line(exc, "commit")
    return None


# The link, the way back, and sync. These three run outside the boundary (main() calls them directly): each
# takes the checkout's lock itself, and none goes through the begin step's journal recovery, because sync is
# how an interrupted state is resolved and unlink --from-disk is the one command that runs offline.
CLOUD_OWN = ("link", "unlink", "sync", "sign-in")  # sign-in: link's old name, kept for 0.13.x
CLOUD_KEY_PROMPT = "Paste a workspace key for this project (make one under Keys on the project's page): "
# Answered in cloud mode with one line each, before anything is read or written (exit 0): a worktree phase's workflow
# state lives in sikstack, never on its branch, so there is nothing to merge; teardown releases its lease. (worktree
# start, add-repo, teardown and phase reopen run in cloud mode since 0.14.0, each on a leased phase checkout.)
CLOUD_STREAM_ANSWERED = ("worktree gate", "worktree merge-finish")
# An unused install's truth set: only what a fresh install seeds (the five plain docs, the engine stamp; an older
# install's docs/index.json and v0001 versions). Joining sikstack from one replaces these.
CLOUD_SEED_RE = re.compile(r"docs/README\.md|docs/current/(?:product|architecture|operations|qa|decisions)\.md|docs/index\.json"
                           r"|docs/versions/[^/]+/v0001_bootstrap\.md|works/events\.jsonl|works/engine\.json")
CLOUD_SHOWN_ROWS = 20


def cloud_refusal(args: argparse.Namespace):
    """The one line answering a stream command that has nothing to do in a linked checkout, or None."""
    if args.cmd in CLOUD_STREAM_ANSWERED:
        return (f"{args.cmd}: nothing to merge in cloud mode -- a worktree phase's workflow state lives in sikstack, "
                "never on its branch; worktree teardown <P>, run from the default checkout, releases its lease "
                "(nothing was written)")
    return None


def _cloud_count(raw):
    """A count sikstack named (a non-negative int), else None."""
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0 else None


def cloud_feedback_line():
    """`next`'s line in a linked checkout when sikstack's head answer (this command's begin step, no request of its
    own) counted untriaged feedback in the project and its feedback sources: how many, and the command that lists
    them. None when there is none, or sikstack named no count (an older server)."""
    session = CloudSession.active
    count = getattr(session, "feedback_untriaged", None) if session is not None else None
    if not count:
        return None
    return f"feedback_untriaged={count} (sikstack agenda-feedback list, or /agenda feedback, triages them)"


def cloud_store_line() -> str:
    """`next`'s line in a linked checkout: the skills skip the workflow repo's commit when they see it."""
    try:
        link = cloud_read_link() or {}
    except (OSError, ValueError):
        return "store=cloud link=unreadable"
    return f"store=cloud server={link.get('server')} project={link.get('project_id')}"


# The waiting-commit record of a linked checkout. In local mode a `done` slice whose slice.json the workflow repo
# has not committed is a commit that waits (the do-* skills read git); a linked checkout never commits workflow
# state (sikstack's revisions are the history), so there the record is explicit: `mark-committed <slice>` writes
# `committed_at` into slice.json (a truth file: it syncs) after the slice's product commit, or right after its
# finish when it changed no product file. A slice leaving `done` loses it; a second finish keeps it (as a second
# slice finish after a commit never waits in git). Slices done before the link were committed (link refuses an
# unclean workflow repo), so only those finished at or after the link's `linked_at` can wait. Local mode never
# reads, writes or prints any of it.
COMMITTED_AT = "committed_at"


def cloud_my_checkout():
    """This checkout's id (the running session's, else its link's), or None when the link cannot be read."""
    if CloudSession.active is not None:
        return CloudSession.active.link.checkout
    try:
        return CloudLink().checkout
    except Exception:  # noqa: BLE001 - a broken link: no id, the conservative answer lists every phase
        return None


def cloud_commit_phase_ours(phase: dict, me: str, phase_checkout: bool) -> bool:
    """True when this checkout runs `phase`, so its slices' commits are this checkout's: a worktree phase's own
    checkout runs only the phase leased to it; every other checkout runs the phases no other checkout holds."""
    lease = cloud_lease(phase)
    if phase_checkout:
        return lease is not None and lease["checkout"] == me
    return lease is None or lease["checkout"] == me


def cloud_commits_waiting(phases=None) -> list:
    """The ids of the done slices without `committed_at`, finished at or after the link, in finish order, across the
    phases this checkout runs (cloud_commit_phase_ours): a leased phase's in its own checkout only, every other phase's
    in the checkouts that hold no lease, so each checkout lists, and clears, only the commits it makes."""
    try:
        linked_at = _meter_ts((cloud_read_link() or {}).get("linked_at"))
    except (OSError, ValueError, AttributeError):
        linked_at = None  # an unreadable link: every unmarked done slice is listed, the conservative answer
    me = cloud_my_checkout()
    phases = phases if phases is not None else all_active_phases()
    phase_checkout = current_stream(phases) is not None
    rows = []
    for phase in phases:
        if me is not None and not cloud_commit_phase_ours(phase, me, phase_checkout):
            continue
        for s in phase.get("slices", []):
            if not isinstance(s, dict) or s.get("status") != "done" or s.get(COMMITTED_AT):
                continue
            done = _meter_ts(s.get("completed_at"))
            if linked_at is not None and done is not None and done < linked_at:
                continue
            rows.append((done if done is not None else float("inf"), len(rows), str(s.get("id"))))
    return [sid for _done, _n, sid in sorted(rows)]


def cloud_commits_waiting_line(phases=None) -> str:
    """`next`'s line in a linked checkout: the do-* skills read it in place of git's answer."""
    waiting = cloud_commits_waiting(phases)
    return f"commits_waiting={','.join(waiting) if waiting else 'none'}"


def mark_committed(args: argparse.Namespace) -> None:
    """A linked checkout's waiting-commit record: `committed_at` on each named done slice. All or nothing."""
    if not cloud_linked():
        raise SystemExit("mark-committed is for a linked checkout: in local mode the workflow repo's commit of a slice's "
                         "slice.json is the record (nothing was written)")
    phases = all_active_phases()
    if current_stream(phases) is not None:  # a worktree phase's own checkout records only its own phase's commits
        me = cloud_my_checkout()
        ours = {str(p.get("id")) for p in phases if cloud_commit_phase_ours(p, me, True)}
        other = [sid for sid in dict.fromkeys(args.mark_slices) if sid.split(".", 1)[0] not in ours]
        if other:
            raise SystemExit(f"mark-committed refused: {other[0]} is not in the phase this checkout holds "
                             f"({', '.join(sorted(ours)) or 'none'}), so its commit is made and recorded in the checkout that "
                             "runs it (nothing was written)")
    targets, problems = [], []
    for sid in dict.fromkeys(args.mark_slices):
        sdir = require_slice(sid)
        data = read_json(sdir / "slice.json")
        if data.get("status") != "done":
            problems.append(f"{sid} is {data.get('status')}, not done")
        else:
            targets.append((sid, sdir, data))
    if problems:
        raise SystemExit(f"mark-committed: refused -- {'; '.join(problems)}: only a done slice's commit is recorded "
                         "(nothing was written)")
    marked = False
    for sid, sdir, data in targets:
        if data.get(COMMITTED_AT):
            print(f"{sid}: already marked (committed_at={data[COMMITTED_AT]})")
            continue
        data[COMMITTED_AT] = now_iso()
        write_json(sdir / "slice.json", data)
        append_event("slice_commit_recorded", slice=sid)
        print(f"{sid}: committed_at={data[COMMITTED_AT]}")
        marked = True
    if marked:
        rebuild_index_and_state()
    print(cloud_commits_waiting_line())


def cloud_rebuild(rels) -> None:
    """The generated files after the disk took files from sikstack. The engine stamp's verdict is taken here first,
    so a stamp the pull just brought is the one judged (an older engine than it rebuilds nothing)."""
    engine_verdict()
    rebuild_index_and_state()


def cloud_commit_hint() -> str:
    rel = os.path.relpath(ROOT, HOST_ROOT) if HOST_ROOT is not None else "."
    return f"git -C {rel} add -A && git -C {rel} commit"


def cloud_exclude() -> None:
    """Hide `.hi2vi/` and the cold reads' `cache/` in the workflow repo's common info/exclude (init does too; this
    covers an install made before either). `link` calls it, and so does a process's first cache write
    (`wf_cold.keep`), so a checkout linked before the cache existed hides it before git can see it. Never
    .gitignore, which is tracked."""
    exclude = _git_dir(common=True) / "info" / "exclude"
    existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    have = {l.strip() for l in existing.splitlines()}
    add = [f"/{name}/" for name in (CLOUD_DIR, wf_cold.CACHE_DIR) if not {f"{name}/", f"/{name}/", name, f"/{name}"} & have]
    if not add:
        return
    write_text(exclude, existing + ("\n" if existing and not existing.endswith("\n") else "") + "".join(f"{l}\n" for l in add))


def cloud_parse_address(address: str, command: str = "link") -> tuple:
    """(server, project id) from the project's page address, `<server>/projects/<project-id>`; a
    trailing section of that page (`/workspace`, a trailing slash) is the same project."""
    from urllib.parse import unquote
    parsed = urlparse(address.strip())
    found = re.fullmatch(r"(.*?)/projects/([^/]+)(?:/.*)?", parsed.path or "")
    if parsed.username is not None or parsed.password is not None:
        raise CloudError(f"{command} takes the project's page address with no credentials in it: nothing was written")
    if not parsed.scheme or not parsed.netloc or not found or parsed.query or parsed.fragment:
        raise CloudError(f"{command} takes the project's page address, <server>/projects/<project-id> (not {address}): "
                         "nothing was written")
    return cloud_server_check(f"{parsed.scheme}://{parsed.netloc}{found.group(1)}"), unquote(found.group(2))


def _link_phases() -> list:
    """The active phase records on disk, as link reads them (an unreadable one is skipped)."""
    phases = []
    for pdir in phase_dirs():
        try:
            phases.append(read_json(pdir / "phase.json"))
        except (OSError, ValueError):
            continue
    return phases


def cloud_link_default():
    """The default checkout's workspace root when this unlinked checkout is a phase's nested worktree (then link runs
    there: cloud_link_from_default), else None."""
    if cloud_linked() or NESTED is None or not _in_worktree_set():
        return None
    root = wf_store._default_checkout_root()
    return root if root is not None and (root / ".agentic-nested.json").is_file() else None


def cloud_link_from_default(root: Path) -> int:
    """link run in a phase's worktree of an unlinked host (0.14.0): a phase checkout cannot link itself, so the same
    command runs for the default checkout (SIKSTACK_ROOT), whose link adopts the phases in flight, this one included,
    and links each worktree as its own leased checkout (cloud_adopt_join). Every refusal is the default checkout's (its
    own uncommitted changes, a phase worktree's, a path both sides changed), and the connect page's code is that
    checkout's, so a rerun from either place keeps it. One line first names the checkout it links."""
    print(f"link: this is a phase's worktree, so it links the default checkout {root.parent}, which takes this phase "
          "in flight and links this worktree as its own checkout")
    sys.stdout.flush()
    env = {**os.environ, ROOT_ENV: str(root)}
    return subprocess.run([sys.executable, str(ENGINE), *sys.argv[1:]], env=env).returncode


def cloud_link_refusal():
    """The one line refusing a link before anything is read or written, or None: at root, in a phase's
    worktree, with a dirty workflow repo (its last commit is the known point before the link; the generated files never
    count), with a worktree of the
    workflow repo that is no phase's in flight, with a phase in flight that cannot be adopted (cloud_adopt_plan), or
    already linked. A phase in flight in its own nested worktree is adopted (0.14.0): see cloud_adopt_plan."""
    if cloud_linked():
        return f"this checkout is already linked ({cloud_store_line()}): run unlink first (nothing was written)"
    if NESTED is None:
        return ("link refuses an at-root install: cloud mode needs the nested layout, whose phase scope reads the "
                "anchors in phase.json, never the workflow repo's history (nothing was written)")
    phases = _link_phases()
    if _in_worktree_set() or current_stream(phases):
        return "link refuses in a phase's worktree: link the default checkout, where every phase then runs (nothing was written)"
    top = _git(["rev-parse", "--show-toplevel"], check=False) if _git_available() else None
    if top is None or top.returncode != 0 or os.path.realpath(top.stdout.strip()) != os.path.realpath(str(ROOT)):
        return (f"link needs {shown(ROOT)} to be a git repo of its own with a commit to come back to "
                "(nothing was written)")
    if _git(["rev-parse", "--verify", "-q", "HEAD"], check=False).returncode != 0:
        return f"link needs a first commit in {shown(ROOT)}: commit it, then link (nothing was written)"
    # The generated files never count: they are no truth (the sync never sends them) and the engine rewrites them, a
    # parallel stream's commands among them (refresh_default_checkout leaves them uncommitted here by design).
    dirty = [l[3:] for l in _git(["status", "--porcelain", "--untracked-files=all"]).stdout.splitlines()
             if l.strip() and l[3:] not in GENERATED_FILES]
    if dirty:
        return (f"link refuses a workflow repo with uncommitted changes ({len(dirty)} path(s), first {dirty[0]}): "
                f"commit them first, so its last commit is the point before the link (nothing was written)")
    return cloud_adopt_plan(phases)[1]


# Link with phases in flight (0.14.0). A worktree phase of an unlinked multi-repo host runs on its own branch of the
# workflow repo, in its nested worktree. Uploading to an empty project, link ADOPTS each one: what the phase changed
# on its branch since the merge-base with the default checkout's HEAD goes up with the default checkout's truth set,
# then the phase is leased to its worktree, which joins as its own linked checkout (cloud_phase_checkout_join). What a
# branch carries: every truth path it changed (git diff --no-renames merge-base..branch; the generated files are never
# truth), and its event log's lines past the merge-base, appended after the default checkout's. The overlay is written
# into the default checkout's own files before the first sync's scan, so its truth set equals what was sent and its
# base is honest; the branch itself is left as it is (a linked phase checkout's tracked files never count as truth)
# and teardown deletes it later. A path both sides changed (but the event log) or two phases changed, a phase
# worktree with uncommitted changes, a phase in flight with no worktree of its own here, and a worktree that is no
# phase's refuse the link in one line with nothing written.
CLOUD_ADOPT_SHOWN = 5  # paths named in an adopt refusal's one line


def _git_show(spec: str):
    """`git show <rev>:<path>` in the workflow repo: the file's bytes at that commit, or None when it has none."""
    try:
        proc = subprocess.run(["git", "show", spec], cwd=str(ROOT), capture_output=True)
    except OSError:
        return None
    return proc.stdout if proc.returncode == 0 else None


def _git_out(args: list) -> str:
    """A read-only git command's stripped stdout in the workflow repo, or "" when it fails."""
    proc = _git(args, check=False)
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _git_changed(base: str, tip: str) -> dict:
    """{rel: status letter} of the truth paths `tip` changed since `base` (renames as a delete and an add)."""
    proc = _git(["diff", "--no-renames", "--name-status", "-z", base, tip, "--", "works", "docs"], check=False)
    bits, found = (proc.stdout if proc.returncode == 0 else "").split("\0"), {}
    for i in range(0, len(bits) - 1, 2):
        if cloud_truth_rel(bits[i + 1]):
            found[bits[i + 1]] = bits[i][:1]
    return found


def _adopt_listed(paths: list) -> str:
    more = f" and {len(paths) - CLOUD_ADOPT_SHOWN} more" if len(paths) > CLOUD_ADOPT_SHOWN else ""
    return ", ".join(paths[:CLOUD_ADOPT_SHOWN]) + more


def _adopt_new_lines(older: bytes, newer: bytes) -> bytes:
    """The event log's complete lines in `newer` past `older` (its merge-base copy): the tail when `newer` extends it,
    else every line `older` does not hold (counted, as a union merge keeps them)."""
    cut = newer.rfind(b"\n") + 1
    newer = newer[:cut]
    if newer.startswith(older):
        return newer[len(older):]
    held = {}
    for line in older.split(b"\n")[:-1] if older.endswith(b"\n") else older.split(b"\n"):
        held[line] = held.get(line, 0) + 1
    keep = []
    for line in newer.split(b"\n")[:-1]:
        if held.get(line, 0):
            held[line] -= 1
        else:
            keep.append(line + b"\n")
    return b"".join(keep)


def cloud_adopt_plan(phases=None) -> tuple:
    """(the phases in flight link adopts, the one line refusing the link or None). Each adopted phase is {id, branch,
    worktree, host_worktree, files: {rel: the branch's bytes, or None for a deletion}, events: the branch's event lines
    past the merge-base}. Read-only: git reads in the workflow repo and the phase worktrees, nothing written."""
    phases = _link_phases() if phases is None else phases
    worktrees = {os.path.realpath(path): (path, ref) for path, ref in _worktree_entries()[1:]}
    adopt, problems, stamped = [], [], set()
    for data in phases:
        if not phase_in_flight(data):
            continue
        pid, execution = str(data.get("id")), phase_execution(data) or {}
        branch, wt = execution.get("branch"), execution.get("worktree")
        held = worktrees.get(os.path.realpath(str(wt))) if isinstance(wt, str) and wt else None
        if held is None:
            problems.append(f"phase {pid} is in flight on its own stream ({branch}) with no worktree of its own here "
                            f"({wt or 'none stamped'}), so there is nothing to adopt: merge it and tear it down first "
                            f"(worktree teardown {pid})")
            continue
        stamped.add(os.path.realpath(str(wt)))
        if held[1] != f"refs/heads/{branch}":
            problems.append(f"phase {pid}'s worktree {held[0]} is on {held[1] or 'a detached HEAD'}, not its branch "
                            f"{branch}: switch it back first")
            continue
        status = _git(["status", "--porcelain", "--untracked-files=all"], cwd=held[0], check=False)
        dirty = [l[3:] for l in (status.stdout or "").splitlines() if l.strip()] if status.returncode == 0 else ["(git status failed)"]
        if dirty:
            problems.append(f"phase {pid}'s worktree {held[0]} holds uncommitted changes ({len(dirty)} path(s): "
                            f"{_adopt_listed(dirty)}): commit them on {branch} there first")
            continue
        base = _git_out(["merge-base", "HEAD", f"refs/heads/{branch}"])
        if not base:
            problems.append(f"phase {pid}'s branch {branch} shares no history with this checkout's HEAD")
            continue
        adopt.append({"id": pid, "branch": branch, "worktree": held[0], "host_worktree": execution.get("host_worktree"),
                      "base": base, "files": {}, "events": b""})
    others = [path for real, (path, _ref) in worktrees.items() if real not in stamped]
    if others:
        return [], (f"link refuses while the workflow repo has another worktree ({others[0]}), which is no phase's "
                    "in flight: tear it down first (nothing was written)")
    claimed = {}  # rel -> (phase id, blob)
    for item in adopt if not problems else ():
        ref = f"refs/heads/{item['branch']}"
        mine, theirs = _git_changed(item["base"], ref), _git_changed(item["base"], "HEAD")
        both, shared = [], []
        for rel, letter in sorted(mine.items()):
            if cloud_kind(rel) == "append":
                older = _git_show(f"{item['base']}:{rel}") or b""
                item["events"] += _adopt_new_lines(older, _git_show(f"{ref}:{rel}") or b"")
                continue
            blob = None if letter == "D" else _git_out(["rev-parse", f"{ref}:{rel}"])
            if rel in theirs and blob != (None if theirs[rel] == "D" else _git_out(["rev-parse", f"HEAD:{rel}"])):
                both.append(rel)
            elif rel in claimed and claimed[rel][1] != blob:
                shared.append(f"{rel} (also {claimed[rel][0]})")
            else:
                claimed[rel] = (item["id"], blob)
                item["files"][rel] = None if letter == "D" else _git_show(f"{ref}:{rel}")
                if item["files"][rel] is None and letter != "D":
                    problems.append(f"phase {item['id']}'s {rel} could not be read from {item['branch']}")
        if both:
            problems.append(f"{len(both)} path(s) changed both on phase {item['id']}'s branch {item['branch']} and here "
                            f"since their merge-base ({_adopt_listed(both)}): keep one side's copy on both, commit it, "
                            "then link")
        if shared:
            problems.append(f"{len(shared)} path(s) changed by two phases in flight ({_adopt_listed(shared)}): keep one "
                            "phase's copy, commit it, then link")
    if problems:
        return [], ("link refuses to adopt the phases in flight: " + "; ".join(problems) + " (nothing was written)")
    return adopt, None


def cloud_adopt_write(adopt: list, parent: str) -> None:
    """The adopt's overlay, into the default checkout's own files before the first sync's scan: each phase's branch
    copies (a deletion removed), its event lines appended, then its lease (`<parent>.<phase id>`, the shape worktree
    start writes) in its phase.json; the generated files rebuilt. A write error puts back what it wrote, from HEAD."""
    written = []
    try:
        for item in adopt:
            for rel, data in sorted(item["files"].items()):
                written.append(rel)
                if data is None:
                    _cloud_remove(rel)
                else:
                    _cloud_write_bytes(ROOT / rel, data)
            if item["events"]:
                rel = "works/events.jsonl"
                written.append(rel)
                path = ROOT / rel
                old = path.read_bytes() if path.is_file() else b""
                _cloud_write_bytes(path, old + (b"\n" if old and not old.endswith(b"\n") else b"") + item["events"])
            for pdir in phase_dirs():
                data = read_json(pdir / "phase.json")
                if str(data.get("id")) == item["id"] and isinstance(data.get("execution"), dict):
                    written.append((pdir / "phase.json").relative_to(ROOT).as_posix())
                    data["execution"]["lease"] = {"checkout": f"{parent}.{item['id']}", "at": now_iso()}
                    write_json(pdir / "phase.json", data)
                    break
            else:
                raise OSError(f"phase {item['id']}'s phase.json with its execution block is not on disk after the overlay")
        rebuild_index_and_state()
    except Exception:
        for rel in dict.fromkeys(written):
            if _git(["cat-file", "-e", f"HEAD:{rel}"], check=False).returncode == 0:
                _git(["checkout", "-q", "HEAD", "--", rel], check=False)
            else:
                _cloud_remove(rel)
        try:
            rebuild_index_and_state()
        except Exception:  # noqa: BLE001 - the write error is the line to show
            pass
        raise


def cloud_read_key() -> str:
    """The key, never echoed and never on argv: getpass at a terminal, else one line of stdin."""
    if sys.stdin is not None and sys.stdin.isatty():
        import getpass
        key = getpass.getpass(CLOUD_KEY_PROMPT)
    else:
        sys.stderr.write(CLOUD_KEY_PROMPT + "\n")
        sys.stderr.flush()
        key = sys.stdin.readline() if sys.stdin is not None else ""
    key = key.strip()
    if not key:
        raise CloudError("no workspace key was given: nothing was written")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in key):
        raise CloudError("that is not a workspace key (it holds spaces or control characters): nothing was written")
    return key


def cloud_save_key(server: str, project: str, org, key: str) -> None:
    """Keep the key in the user's config, `$XDG_CONFIG_HOME/sikstack/workspace-keys.json`: the folder 0700, the
    file 0600 from its first byte (a temp file made owner-only, then renamed over)."""
    path = cloud_key_file()
    path.parent.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.mkdir(str(path.parent), 0o700)
    except FileExistsError:
        pass
    problem = cloud_key_problem(path)
    if problem:
        raise CloudError(problem)
    data = {}
    if path.exists():
        try:
            data = read_json(path)
        except (OSError, ValueError) as exc:
            raise CloudError(f"{path} is unreadable ({exc.__class__.__name__}): fix or remove it, then link again")
        data = data if isinstance(data, dict) else {}
    projects = data.get(server) if isinstance(data.get(server), dict) else {}
    projects[project] = {"key": key, "org_id": org, "saved_at": now_iso()}
    data[server] = projects
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=path.name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def cloud_probe(link: CloudLink, route: str) -> dict:
    """One of link's requests before anything is written; any answer but a 200 refuses with one line."""
    try:
        status, payload = link.call("GET", route)
    except CloudUnreachable as exc:
        raise CloudError(f"sikstack is not reachable at {link.server} ({exc}): nothing was written")
    if status == 200:
        return payload
    if link.blocked:
        raise CloudError(f"the request to {link.server} was {link.blocked}, by something in front of it: "
                         "nothing was written")
    why = {401: "sikstack refused this key (HTTP 401): make a workspace key under Keys on the project's page",
           403: "this key cannot reach a workspace (HTTP 403: it is not a workspace key); make one under Keys on the "
                "project's page",
           404: f"sikstack has no project {link.project} for this key (HTTP 404)"}.get(status, f"sikstack answered HTTP {status}")
    if status in (401, 403):
        raise CloudKeyRefused(f"{why}: nothing was written", status)
    raise CloudError(f"{why}: nothing was written")


def cloud_probe_file(link: CloudLink, rel: str):
    """One file's bytes as sikstack holds it, by a P3 fetch before anything is written (None when it holds none); an
    answer that does not decode or match its sha256 refuses with one line."""
    import base64
    try:
        status, payload = link.call("POST", "fetch", {"paths": [rel]})
    except CloudUnreachable as exc:
        raise CloudError(f"sikstack is not reachable at {link.server} ({exc}): nothing was written")
    if status != 200 or not isinstance(payload, dict):
        raise CloudError(f"sikstack answered HTTP {status} on fetch: nothing was written")
    for item in payload.get("files") or []:
        if isinstance(item, dict) and item.get("path") == rel:
            try:
                raw = item.get("content") or ""
                data = base64.b64decode(raw) if item.get("encoding") == "base64" else str(raw).encode("utf-8")
            except ValueError:
                data = None
            if data is None or _sha(data) != item.get("sha256"):
                raise CloudError(f"sikstack's {rel} did not decode or match its sha256: nothing was written")
            return data
    return None


def cloud_saved_key(server: str, project: str):
    """The workspace key saved for `server`'s `project` (the key file, else the pre-plugin engine's), or None: a
    missing, unreadable or malformed entry is none. Never printed."""
    for candidate in (cloud_key_file(), cloud_old_key_file()):
        try:
            data = read_json(candidate)
        except (OSError, ValueError):
            continue
        servers = data if isinstance(data, dict) else {}
        projects = servers.get(server) or servers.get(server.rstrip("/"))
        entry = projects.get(project) if isinstance(projects, dict) else None
        key = entry.get("key") if isinstance(entry, dict) else None
        if isinstance(key, str) and key.strip() and \
                not any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in key.strip()):
            return key.strip()
    return None


def cloud_rekey_target(server, project):
    """A linked checkout's (server, project) when its key is gone, so link re-keys that project through the connect
    page; None when this checkout is not linked. A linked checkout whose key is here, or an address naming another
    link, refuses in one line (nothing was written)."""
    if not cloud_linked():
        return None
    already = f"this checkout is already linked ({cloud_store_line()}): run unlink first (nothing was written)"
    try:
        link = cloud_read_link() or {}
    except (OSError, ValueError):
        raise CloudError(already)
    found, held = str(link.get("server") or "").rstrip("/"), str(link.get("project_id") or "")
    saved = cloud_saved_key(found, held) if found and held else None
    refused = cloud_key_was_refused(saved) if saved else None
    if not found or not held or (saved and not refused):
        raise CloudError(already)
    found = cloud_server_check(found)
    if server is not None and (server, project) != (found, held):
        raise CloudError(f"this checkout is linked to {found} project {held}, not {server}/projects/{project}: run "
                         "unlink first to link another project (nothing was written)")
    if refused:
        print(f"the key saved for this checkout's project {held} was refused (HTTP {refused}): a new key for it")
        sys.stdout.flush()
    return found, held


def cloud_link(args: argparse.Namespace) -> int:
    """link [<address>]: make sikstack the truth for this checkout (see its parser's help). With an address, a key saved
    for that project is tried first; with none, or one sikstack refuses, and with no address, the connect page (in a
    linked checkout whose key is gone, for its own project). --paste-key reads the key at a prompt instead."""
    import wf_setup
    prog = "sikstack link"
    engine_refuse_stale()  # before a key is read or asked for, and before any request
    if getattr(args, "phase_join", False):  # worktree start's own step in a worktree phase's new checkout
        return cloud_phase_join()
    default = cloud_link_default()
    if default is not None:  # a phase's worktree links through its default checkout
        return cloud_link_from_default(default)
    address = (getattr(args, "address", None) or "").strip() or None
    release, paste = bool(getattr(args, "release", False)), bool(getattr(args, "paste_key", False))
    key = None
    try:
        if paste and not address:
            raise CloudError("link --paste-key needs the project's page address, <server>/projects/<project-id>: "
                             "nothing was written")
        server, project = cloud_parse_address(address) if address else (None, None)
        rekey = cloud_rekey_target(server, project)
        problem = (None if rekey else cloud_link_refusal()) or cloud_key_problem(cloud_key_file())
        if problem:
            raise CloudError(problem)
        if rekey:
            server, project = rekey
        if paste:
            key = cloud_read_key()
    except CloudError as exc:
        raise SystemExit(str(exc))
    if key is not None:
        return cloud_rekey_with(server, project, None, key) if rekey else cloud_link_with(server, project, key)
    if address and not rekey and not release:
        saved = cloud_saved_key(server, project)
        if saved:
            try:
                return cloud_link_with(server, project, saved, fallback=True)
            except CloudKeyRefused as exc:
                print(f"the key saved for {server} project {project} was refused (HTTP {exc.status}); linking through "
                      "the connect page")
                sys.stdout.flush()
    data_dir = wf_setup.data_folder(getattr(args, "data_dir", None), prog)
    offered = None
    if server is None:  # no address: an old [design] table's project is the one the connect page offers
        server, offered = _link_design_offer()
    if server is None:
        try:
            server = cloud_server_check(wf_setup.machine_server(data_dir))
        except (CloudError, ValueError) as exc:
            raise SystemExit(f"{prog}: {exc}")

    def approved(answer: dict, got: str, new_key: str) -> int:
        if project is not None and got != project:
            raise SystemExit(f"{prog}: the connect page answered for project {got}, not {project}: nothing was written")
        try:  # first, before any probe: a probe that fails below leaves the key for the rerun it names
            cloud_save_key(server, got, answer.get("org_id"), new_key)
        except CloudError as exc:
            raise SystemExit(f"{prog}: {exc}")
        name = answer.get("project_name") or got
        print("connected: the install now belongs to your account; "
              + (f"a new key for this checkout's project {name}" if rekey else f"linking this checkout to {name}"))
        sys.stdout.flush()
        if rekey:
            code = cloud_rekey_with(server, got, answer.get("org_id"), new_key, saved=True)
        else:
            code = cloud_link_with(server, got, new_key, rerun=f"sikstack link {server}/projects/{got}")
        if answer.get("web_url"):
            print(f"on the web: {answer['web_url']}")
        return code

    named = f" {server}/projects/{project}" if address else ""
    return cloud_device_sign_in(args, prog, server, data_dir, _signin_file(data_dir), (HOST_ROOT or ROOT.parent).name,
                                f"`sikstack link{named}`", f"/sikstack:link{named}", "link this checkout", approved,
                                project_id=project or offered)


def _link_design_offer() -> tuple:
    """(server, project id) of an old [design] table (the retired design-link's: the main checkout's config.toml first,
    wf_design.design_read_link), for link with no address to offer on the connect page, through the sign-in start's
    `project_id` (the field an address already fills: the page then offers that one project); else (None, None). A
    table that cannot be read, or names no server or no project id in a project's id form, offers nothing."""
    import uuid
    import wf_design
    try:
        table, _path = wf_design.design_read_link()
    except (OSError, ValueError):
        return None, None
    if not isinstance(table, dict) or not isinstance(table.get("server"), str):
        return None, None
    try:
        project = str(uuid.UUID(str(table.get("project_id"))))
        server = cloud_server_check(table["server"].rstrip("/"))
    except (ValueError, CloudError):
        return None, None
    print(f"offering project {project}, the old [{wf_design.DESIGN_TABLE}] table's, on the connect page: linking drops "
          "that table")
    sys.stdout.flush()
    return server, project


def _link_drop_design(project: str) -> None:
    """Drop an old [design] table from this checkout's config.toml (link runs only in the default checkout, the main
    one, where the retired design-link wrote it), with one line; a table naming another project says the link wins.
    Every other line stays; the link's own config commit takes the change."""
    path = cloud_config_file()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return
    if _cloud_table_span(lines, "design") is None:
        return
    try:
        held = (config_read_table(path, "design") or {}).get("project_id")
    except ValueError:
        held = None  # an unreadable table goes too: the link replaces it either way
    lines = cloud_drop_link_lines(lines, "design")
    write_text(path, "\n".join(lines) + ("\n" if lines else ""))
    if held is not None and str(held) != project:
        print(f"the old [design] table named project {held}; this link to project {project} wins, and the table is dropped")
    else:
        print("the old [design] table is dropped: this link publishes design builds now")


def cloud_rekey_with(server: str, project: str, org, key: str, saved: bool = False) -> int:
    """A linked checkout's new key for its own project, the [cloud] table kept as it is: one head request with it,
    then it is kept. `saved`: the connect page's key, kept already, so a failed check says the next command uses it."""
    engine_refuse_stale()
    try:
        info = cloud_probe(CloudLink({"server": server, "project_id": project}, key=key), "head")
        if str(info.get("project_id")) != project:
            raise CloudError(f"sikstack answered for project {info.get('project_id')}, not {project}: nothing was written")
        cloud_save_key(server, project, info.get("org_id") or org, key)
    except CloudError as exc:
        raise SystemExit(f"{exc}; the new key is kept, so the next command tries it" if saved else str(exc))
    print(f"linked: a new key for project {project} is kept; this checkout's [{CLOUD_TABLE}] table is unchanged")
    print(f"store=cloud server={server} project={project} head=r{info.get('head')}")
    return 0


def cloud_link_with(server: str, project: str, key: str, command: str = "link", fallback: bool = False,
                    rerun=None) -> int:
    """The link's every step past its refusals and the key: probe the project, keep the key (cloud_save_key), write
    the [cloud] table (cloud_write_link), commit it alone, then the first sync (an empty project gets this checkout's
    files). The key is a pasted one, one saved for the project (`fallback`: sikstack's own 401 or 403 on the first
    probe raises CloudKeyRefused, for the connect page), or the one the connect page handed over, kept already
    (`rerun`: the command a failed probe names, which links with it and no page). A stale process refuses before
    anything is kept or written; joining, the stamp sikstack holds is judged too."""
    engine_refuse_stale()
    try:
        probe = CloudLink({"server": server, "project_id": project}, key=key)
        info = cloud_probe(probe, "head")
        if str(info.get("project_id")) != project:
            raise CloudError(f"sikstack answered for project {info.get('project_id')}, not {project}: nothing was written")
        manifest = cloud_probe(probe, "manifest?since=0")
        if not isinstance(manifest.get("head"), int) or not isinstance(manifest.get("changes"), list):
            raise CloudError("sikstack answered a malformed manifest: nothing was written")
    except CloudError as exc:
        if fallback and isinstance(exc, CloudKeyRefused):
            raise
        raise SystemExit(str(exc) + (f"; the key is saved, so run {rerun} to link without the connect page"
                                     if rerun else ""))
    live = {c["path"]: c for c in manifest["changes"]
            if isinstance(c, dict) and not c.get("deleted") and cloud_truth_rel(c.get("path"))}
    disk = cloud_scan({})
    mode = "upload"
    adopt, problem = cloud_adopt_plan()  # again, past the connect page's wait: the phases in flight as they are now
    if problem:
        raise SystemExit(problem)
    if live and adopt:
        raise SystemExit(f"link refuses: sikstack already holds this project's workspace (r{manifest['head']}), and "
                         f"{len(adopt)} phase(s) are in flight here on their own stream "
                         f"({', '.join(item['id'] for item in adopt)}); a link adopts a phase in flight only when it "
                         "uploads to an empty project: merge it and tear its worktree down first, or link to an empty "
                         "project (nothing was written)")
    if live:
        rows = cloud_join_rows(disk, live)
        if not rows:
            mode = "equal"
        elif all(CLOUD_SEED_RE.fullmatch(rel) for rel in disk):
            mode = "unused"
        else:
            print(f"link refuses: sikstack already holds this project's workspace (r{manifest['head']}), and {len(rows)} "
                  "path(s) here differ from it; a second checkout joins only from an unused install or an equal set "
                  "(nothing was written)")
            for row in rows[:CLOUD_SHOWN_ROWS]:
                print(row)
            if len(rows) > CLOUD_SHOWN_ROWS:
                print(f"... and {len(rows) - CLOUD_SHOWN_ROWS} more")
            return 1
    held = live.get(ENGINE_STAMP_REL)
    if held is not None and held.get("sha256") != disk.get(ENGINE_STAMP_REL):  # joining: sikstack's stamp, judged now
        try:
            engine_judge_held(cloud_probe_file(probe, ENGINE_STAMP_REL), f"{ENGINE_STAMP_REL} in sikstack")
        except CloudError as exc:
            raise SystemExit(str(exc))
    engine_refuse_stale()
    # Past every refusal: the key, the exclude, the link file, then the first sync under the lock.
    try:
        cloud_save_key(server, project, info.get("org_id"), key)
    except CloudError as exc:
        raise SystemExit(str(exc))
    cloud_exclude()
    checkout = cloud_checkout_id()
    if adopt:  # the phases in flight: their branch copies, event lines and leases, before the first sync's scan
        try:
            cloud_adopt_write(adopt, checkout)
        except Exception as exc:  # noqa: BLE001 - one line; what it wrote is put back from HEAD
            raise SystemExit(f"link stopped while it took the phases in flight from their branches "
                             f"({exc.__class__.__name__}: {exc}): what it wrote was put back, and no link was made")
    shutil.rmtree(str(ROOT / CLOUD_DIR), ignore_errors=True)  # bookkeeping left with no link names nothing
    (ROOT / CLOUD_DIR).mkdir()
    cloud_write_link({"schema": CLOUD_SCHEMA, "server": server, "org_id": info.get("org_id"),
                      "project_id": project, "linked_at": now_iso(), "checkout": checkout})
    _link_drop_design(project)  # the retired design-link's table goes in the same config commit: the link publishes now
    # The workflow repo was clean (link refuses otherwise), so the link's config.toml line is its one change: commit it
    # alone (the cold set's eviction then shows in its status: the workflow repo is inert while linked, and unlink
    # brings every cold path back before its one commit). No git identity there: say so, and leave it to the user.
    if _git(["add", "--", "config.toml"], check=False).returncode != 0 or \
            _git(["commit", "-q", "-m", f"chore(sikstack): link this checkout to {server}"], check=False).returncode != 0:
        print(f"note: config.toml's [{CLOUD_TABLE}] table is not committed in the workflow repo; commit it ({cloud_commit_hint()})")
    try:
        with CloudLock():
            session = CloudSession([command, f"{server}/projects/{project}"])
            session.lease_exempt.update(item["id"] for item in adopt)  # the adopt sends each phase with its new lease
            if mode == "unused":  # an unused install's seed files give way to sikstack's copy
                for rel, sha in disk.items():
                    if (live.get(rel) or {}).get("sha256") != sha:
                        _cloud_remove(rel)
            elif mode == "upload":
                session.base["head"] = manifest["head"]  # nothing live in sikstack: every file goes up as new
            session.begin()
            sent = session.commit()
    except Exception as exc:  # noqa: BLE001 - one line, whatever stopped the first sync
        flying = (f"; the phases in flight ({', '.join(item['id'] for item in adopt)}) are on this disk with their leases, "
                  "and their worktrees have not joined" if adopt else "")
        raise SystemExit(f"{cloud_stop_line(exc, command)} (the link is made: [{CLOUD_TABLE}] in {shown(cloud_config_file())}"
                         f"{flying})")
    if mode == "upload":
        print(f"linked: {sent} file(s) sent to sikstack")
    else:
        pulled = sum(1 for rel, c in live.items() if disk.get(rel) != c.get("sha256") and not cloud_cold(rel))
        print(f"linked: joined sikstack's workspace ({pulled} file(s) taken from sikstack"
              + (", this unused install's seed files replaced)" if mode == "unused" else ")"))
    cold = sum(1 for rel, b in session.base["files"].items()
               if cloud_cold(rel) and cloud_kind(rel) == "file" and not (ROOT / rel).is_file())
    if cold:
        print(f"cold: {cold} file(s) (archived phases, doc versions, docs/reference, docs/index.json) are kept in "
              "sikstack only, off this disk; sent event lines too")
    code = cloud_adopt_join(adopt, checkout)
    print(f"store=cloud server={server} project={project} head=r{session.base['head']}")
    return code


def cloud_adopt_join(adopt: list, checkout: str) -> int:
    """The adopt's last step, once the first sync landed the leases: each adopted phase's worktree joins as its own
    linked checkout (worktree start's own join: its [cloud] table with `<checkout>.<phase id>`, then link --phase-join
    there). Returns 0, or 1 when a join failed (named, with the way to finish by hand)."""
    code = 0
    for item in adopt:
        child = f"{checkout}.{item['id']}"
        host_wt = item.get("host_worktree") or str(Path(item["worktree"]).parent)
        rc, out = cloud_phase_checkout_join(item["worktree"], host_wt, child)
        if rc != 0:
            code = 1
            print(f"{out}\nphase {item['id']} is adopted and leased to {child} in sikstack, but its worktree did not join; "
                  f"fix the cause and finish by hand: cd {shlex.quote(str(host_wt))} && {ROOT_ENV}="
                  f"{shlex.quote(str(item['worktree']))} sikstack link --phase-join (or give the phase back: sikstack "
                  f"worktree teardown {item['id']}, from this checkout)")
            continue
        lines = item["events"].count(b"\n")
        print(f"adopted: phase {item['id']} from {item['branch']} ({len(item['files'])} file(s) and {lines} event "
              f"line(s) changed there since the merge-base), leased to {child}; {(out.splitlines() or [''])[-1]}")
    return code


def cloud_join_rows(disk: dict, live: dict) -> list:
    """The paths that keep a checkout from joining sikstack's workspace as an equal set, as link lists them. A thin
    checkout is equal too: a cold path absent here is held in sikstack, and an empty event log holds no line."""
    rows = []
    for rel in sorted(set(disk) | set(live)):
        here, c = disk.get(rel), live.get(rel)
        if c is not None and here == c.get("sha256"):
            continue
        if c is not None and cloud_cold(rel) and here in (None, CLOUD_EMPTY_SHA if cloud_kind(rel) == "append" else None):
            continue
        rows.append(f"here only  {rel}" if c is None else f"cloud only  {rel}" if here is None else f"differs  {rel}")
    return rows


def _signin_file(data_dir: Path, root=None) -> Path:
    """A started sign-in's file, per checkout (`root`, ROOT by default). An older engine's design-link kept its own at
    `<digest>-design.json`; nothing reads that one now."""
    digest = hashlib.sha256(str((root or ROOT).resolve()).encode("utf-8")).hexdigest()[:16]
    return data_dir / SIGNIN_DIR / (digest + ".json")


def cloud_sign_in(args: argparse.Namespace) -> int:
    """sign-in, kept for 0.13.x: link under its old name, after one line saying so."""
    print("sikstack sign-in became sikstack link (/sikstack:sign-in is now /sikstack:link): running sikstack link")
    sys.stdout.flush()
    return cloud_link(args)


def cloud_unlink(args: argparse.Namespace) -> int:
    """unlink: pull to sikstack's head (refused on a mismatch), push what is here, remove `.hi2vi/`; local mode
    again. --from-disk: the one offline command, which keeps the disk as it is."""
    if not cloud_linked():
        raise SystemExit("this checkout is not linked (no [cloud] table in config.toml): it is in local mode already")
    if args.from_disk:
        return cloud_unlink_from_disk()
    lock, stale, restored = CloudLock(), False, 0
    try:
        lock.acquire()
        session = CloudSession(["unlink"])
        session.begin()
        leases = cloud_leases(session)
        if leases:  # a worktree phase's checkout runs on its own link: release it first
            session.clear_journal()
            raise CloudError(cloud_unlink_lease_line(leases))
        # The verdict after the pull (sikstack's stamp is judged too), before the push, the cold restore and the rmtree:
        # a stale process ends here with the link and its bookkeeping as they were.
        stale = engine_verdict()["stale"]
        if stale:
            session.clear_journal()
        else:
            session.commit(evict=False)
            restored = cloud_restore_cold(session)
    except Exception as exc:  # noqa: BLE001 - one line, whatever stopped it
        lock.release()
        line = cloud_stop_line(exc, "unlink")
        offline = " (offline, unlink --from-disk keeps the disk as it is)" if line.startswith("sikstack is not reachable") else ""
        raise SystemExit(f"unlink refused, the checkout is still linked{offline}: {line}")
    if stale:
        lock.release()
        engine_refuse_stale()
    try:
        shutil.rmtree(str(ROOT / CLOUD_DIR))
        cloud_drop_link()
    finally:
        lock.release()
    print(f"unlinked from {session.link.server} project {session.link.project} at r{session.base['head']}")
    if restored:
        print(f"restored {restored} cold file(s) from sikstack (archived phases, doc versions, docs/reference, "
              "docs/index.json) and its whole event log")
    print(f"local mode: the files on disk are the truth again; commit them ({cloud_commit_hint()})")
    print(f"the workspace key stays in {cloud_key_file()}: revoke it on the project's page when no checkout needs it")
    return 0


def cloud_unlink_lease_line(leases: dict) -> str:
    pid = sorted(leases)[0]
    more = f" (and {len(leases) - 1} more)" if len(leases) > 1 else ""
    return (f"phase {pid} is leased to checkout {leases[pid]['checkout']}{more}, a worktree phase with its own linked "
            f"checkout: run worktree teardown {pid} from the default checkout first (nothing was changed)")


def cloud_unlink_from_disk() -> int:
    """unlink --from-disk: no request at all. The disk becomes the truth as it is, plus what the checkout already
    holds: every evicted cold file whose cached copy is at the base's bytes goes back to its own path, and an
    archived folder it cannot fill stays by its archive name with wf_cold.HELD_MARKER naming what only sikstack
    holds, so no archived phase id is minted again and an archived phase.json's agenda link still counts. Then it
    says what it could not bring back, and never names a re-link: a local change after it makes link refuse. A stale
    process refuses first, with the link and its bookkeeping as they were."""
    engine_refuse_stale()
    leases = cloud_leases()
    if leases:
        raise SystemExit(f"unlink --from-disk refused, the checkout is still linked: {cloud_unlink_lease_line(leases)}")
    folder = ROOT / CLOUD_DIR
    try:
        base = read_json(folder / "base.json")
    except (OSError, ValueError):
        base = {}
    if isinstance(base, dict):
        cloud_settle_pull(base)
    files = base.get("files") if isinstance(base.get("files"), dict) else {}
    head = base.get("head") if isinstance(base.get("head"), int) else 0
    try:
        link = cloud_read_link() or {}
    except (OSError, ValueError):
        link = {}
    server, project = link.get("server") or "its server", link.get("project_id") or "?"
    disk = cloud_scan({})
    cold = sorted(rel for rel, b in files.items() if cloud_cold(rel) and cloud_kind(rel) == "file" and rel not in disk)
    unsent = sum(1 for rel in set(files) | set(disk)
                 if disk.get(rel) != (files.get(rel) or {}).get("sha256") and not (rel not in disk and cloud_cold(rel)))
    try:
        with CloudLock(CLOUD_HOOK_LOCK_WAIT):
            try:  # each file equals the base's, so a stop here leaves a linked checkout the next eviction thins
                back = wf_cold.write_back(cold, files)
            except OSError as exc:
                raise CloudError(f"a cached cold file could not be written back ({exc})")
            shutil.rmtree(str(folder))
            cloud_drop_link()
    except CloudError as exc:
        raise SystemExit(f"unlink --from-disk refused, the checkout is still linked: {exc}")
    cold = [rel for rel in cold if rel not in set(back)]
    try:
        held = wf_cold.keep_held(cold, head, server, project)
    except OSError as exc:
        held = []
        print(f"cannot keep the archived folders' {wf_cold.HELD_MARKER} notes ({exc}): their phase ids may be minted again")

    def tops(rels):
        counts = {}
        for rel in rels:
            counts[cloud_cold_top(rel)] = counts.get(cloud_cold_top(rel), 0) + 1
        return ", ".join(f"{top} {n}" for top, n in sorted(counts.items()))
    print(f"unlinked from the disk, offline: changes made in sikstack after r{head} are not on this disk"
          + (f", and {unsent} file(s) changed here were never sent to sikstack" if unsent else ""))
    if back:
        print(f"restored {len(back)} cold file(s) from this checkout's cache, at sikstack's bytes ({tops(back)})")
    if cold:
        print(f"cannot restore offline: {len(cold)} cold file(s) held only in sikstack ({tops(cold)}); they stay there "
              f"(project {project} on {server}), and local mode reads only this disk")
    if held:
        print(f"kept {len(held)} archived phase folder(s) with {wf_cold.HELD_MARKER} naming the files held only in "
              "sikstack, so their phase ids are never minted again")
    if any(cloud_kind(rel) == "append" and isinstance(b, dict) and b.get("offset") == 0 and b.get("rev") is not None
           for rel, b in files.items()):
        print("cannot restore offline: works/events.jsonl holds only the lines never sent; the sent ones are in sikstack")
    print(f"local mode: the files on disk are the truth again; commit them ({cloud_commit_hint()})")
    return 0


def cloud_restore_cold(session: CloudSession) -> int:
    """unlink's way back for the cold set, after its push: every cold file in the base and absent here is fetched,
    checked against the base's sha256 and written; the event log becomes sikstack's whole log plus the bytes here
    past the synced offset (a line not yet complete). A file sikstack does not hold at the base's bytes refuses
    before anything is written, so the link stays and nothing is dropped. Returns the number of files written."""
    files = session.base["files"]
    want = sorted(rel for rel, b in files.items()
                  if cloud_cold(rel) and cloud_kind(rel) == "file" and isinstance(b, dict) and not (ROOT / rel).is_file())
    logs = sorted(rel for rel, b in files.items() if cloud_kind(rel) == "append" and isinstance(b, dict))
    if not want and not logs:
        return 0
    got = session.fetch(want + logs)
    bad = [rel for rel in want if rel not in got or got[rel][0].get("sha256") != files[rel].get("sha256")]
    if bad:
        more = f" (and {len(bad) - 1} more)" if len(bad) > 1 else ""
        raise CloudError(f"{len(bad)} cold file(s) could not be brought back from sikstack at the synced bytes, first "
                         f"{bad[0]}{more}: run unlink again (nothing was dropped)")
    at = None
    try:
        for rel in want:
            at = rel
            _cloud_write_bytes(ROOT / rel, got[rel][1])
        for rel in logs:
            if rel not in got:
                continue
            at, path = rel, ROOT / rel
            local = path.read_bytes() if path.is_file() else b""
            offset = files[rel].get("offset") if isinstance(files[rel].get("offset"), int) else len(local)
            _cloud_write_bytes(path, got[rel][1] + local[min(offset, len(local)):])
    except OSError as exc:
        raise CloudError(f"{at} could not be written here ({exc.__class__.__name__}: {exc.strerror or exc}): run unlink "
                         "again (the files written so far are sikstack's own bytes)")
    return len(want)


def cloud_rel_arg(raw: str) -> str:
    """A path the operator typed (as sync lists it, from the workspace root, or from the cwd) as a truth-set rel.
    Only a file is a synced path: a folder, or anything on disk that is not a regular file, is refused here."""
    root = os.path.realpath(str(ROOT))
    full = os.path.realpath(raw if os.path.isabs(raw) else os.path.join(os.getcwd(), raw))
    rel = os.path.relpath(full, root).replace(os.sep, "/") if full.startswith(root + os.sep) else posixpath.normpath(raw)
    if not cloud_truth_rel(rel):
        raise SystemExit(f"{raw} is not in the synced set (works/ or docs/, bar the generated files): nothing was changed")
    try:
        mode = os.lstat(str(ROOT / rel)).st_mode
    except OSError:
        return rel  # absent here: sync --keep asks sikstack whether it holds the file
    if stat.S_ISDIR(mode):
        raise SystemExit(f"{raw} is a folder: sync takes file paths, one by one as sync lists them (nothing was changed)")
    if not stat.S_ISREG(mode):
        raise SystemExit(f"{raw} is not a regular file, so it is never synced (nothing was changed)")
    return rel


def cloud_keep_check(session: CloudSession, paths: list, side=None) -> None:
    """sync --keep's refusal before anything is sent or written: every path must be a file on disk or a file
    sikstack holds (a path on neither side has nothing to keep); --keep local never takes a cold path absent here
    (evicted: there is no copy here to keep, and sending its absence would delete it in sikstack), nor a path in a phase
    leased to another checkout (only that checkout writes it; --keep cloud puts sikstack's copy back here)."""
    if side == "local":
        session.read_leases()
        for rel in paths:
            bits = rel.split("/")
            if len(bits) > 4 and bits[:3] == ["works", "phases", "active"] and bits[3] in session.leased:
                raise CloudError(f"sync --keep local refused: {rel} is in phase {bits[3]}, leased to checkout "
                                 f"{session.leased[bits[3]]}, its worktree phase's own checkout: make that change there, or "
                                 f"put sikstack's copy back here with sync --keep cloud {rel} (nothing was changed)")
    absent = [rel for rel in paths if not (ROOT / rel).is_file()]
    if not absent:
        return
    cold = [rel for rel in absent if cloud_cold(rel)]
    if side == "local" and cold:
        raise CloudError(f"sync --keep local refused: {cold[0]} is cold, held in sikstack and not on this disk, so there "
                         "is no copy here to keep; sync --keep cloud brings it here (nothing was changed)")
    got = session.fetch(absent)
    unknown = [rel for rel in absent if rel not in got]
    if unknown:
        more = f" (and {len(unknown) - 1} more)" if len(unknown) > 1 else ""
        raise CloudError(f"sync --keep refused: {unknown[0]}{more} names no file here or in sikstack; it takes the file "
                         "paths sync lists (nothing was changed)")


# The web's agenda inbox. The web never writes a truth file: each change is a pending entry
# {id, created_at, kind, items, fields, minted_id}, and a linked engine applies it at sync and next
# by running the very agenda command in-process (never main(), whose boundary would begin and commit again).
# Exit 0 is `applied`; 1 (a refusal) or 2 (a usage error) is `refused`, its one line the reason, verbatim; any
# other end (a crash, another exit) sends no result, so the entry stays pending, and the tree is put back as the
# command found it. Each entry's result travels in a batch of its own with exactly the files its command wrote,
# so sikstack's 409 for an entry no longer pending (another checkout applied it) voids only that entry: its files
# are dropped here and sikstack's copy pulled, never applied twice.
CLOUD_INBOX_AT = ("next",)  # besides sync, the commands whose begin step applies the inbox
# `entry` and `accept` (P72) wait for the server to send them: an entry's fields are its `kind`, `body`, and
# optionally `author` and `source`; an add's, an entry's (an item's), a propose's, an item change's and a split's
# author is the web's writer, `person:web` unless the entry names one, so a web add or split is Open at once.
# 0.6.0: `propose` takes the retired `defer`'s place (no fields). The item kinds -- item-done, item-dismiss,
# item-reopen, item-delete -- hold the one agenda id in `items` and its items' full file names in `fields.entries`
# (never a brief tail: the web reads the names, so they are never ambiguous). `split` holds the agenda it splits in
# `items`, the items it moves in `fields.entries`, the new agenda's title in `fields.title` and its id, minted as an
# add's is, in `minted_id`. An old pending `defer` is refused with one line and never run.
CLOUD_INBOX_COMMANDS = {"add": "agenda-add", "edit": "agenda-edit", "move": "agenda-move", "propose": "agenda-propose",
                        "solve": "agenda-solve", "drop": "agenda-drop", "reopen": "agenda-reopen",
                        "delete": "agenda-delete", "entry": "agenda-item add", "accept": "agenda-accept",
                        "item-done": "agenda-item done", "item-dismiss": "agenda-item dismiss",
                        "item-reopen": "agenda-item reopen", "item-delete": "agenda-item delete", "split": "agenda-split"}
CLOUD_INBOX_RETIRED = {"defer": "Deferred is gone since 0.6.0, so propose the agenda back instead (kind propose)"}
CLOUD_INBOX_ITEM_KINDS = ("item-done", "item-dismiss", "item-reopen", "item-delete")
CLOUD_INBOX_AUTHOR = "person:web"
CLOUD_INBOX_MAX = 500  # entries tried in one step (a bound: the rest wait for the next sync)


def _cloud_inbox_id_shown(raw) -> str:
    return raw if isinstance(raw, str) and len(raw) <= 40 and raw.isprintable() else "that value"


def cloud_inbox_tokens(entry: dict, prog: str) -> tuple:
    """(argv, None) for an entry's agenda command, or (None, its usage line) when it is refused unrun: a retired
    kind (`defer`), an unknown kind, any id (items, add's and split's minted id, move's --before/--after) that does
    not fullmatch AGENDA_ID_PATTERN, or, for an item kind or a split, not exactly one agenda in `items` or an entry
    name in `fields.entries` off the item file name form. Brief forms are never resolved here: numbers are reused (no
    tombstone), so a brief id could name a re-minted agenda. Texts go as --flag=value, so a value starting with a
    dash stays a value."""
    kind = entry.get("kind")
    if isinstance(kind, str) and kind in CLOUD_INBOX_RETIRED:
        return None, (f"{prog}: error: the inbox entry's kind {kind} is retired: {CLOUD_INBOX_RETIRED[kind]}; nothing ran")
    cmd = CLOUD_INBOX_COMMANDS.get(kind) if isinstance(kind, str) else None
    if cmd is None:
        return None, (f"{prog}: error: the inbox entry's kind {_cloud_inbox_id_shown(kind)} is not an agenda change "
                      f"(one of {', '.join(CLOUD_INBOX_COMMANDS)}): nothing ran")
    fields = entry.get("fields") if isinstance(entry.get("fields"), dict) else {}
    items = entry.get("items") if isinstance(entry.get("items"), list) else []
    ids = [entry.get("minted_id")] if kind == "add" else list(items)
    if kind == "move":
        ids += [fields[k] for k in ("before", "after") if fields.get(k) is not None]
    if kind == "split":
        ids.append(entry.get("minted_id"))
    for raw in ids:
        if not (isinstance(raw, str) and AGENDA_ID_RE.fullmatch(raw)):
            return None, (f"{prog} {cmd}: error: {_cloud_inbox_id_shown(raw)} is not a full agenda id (like A7-m3): "
                          "the inbox applies full ids only, so nothing ran")
    names = []
    if kind in CLOUD_INBOX_ITEM_KINDS or kind == "split":
        if len(items) != 1:
            return None, (f"{prog} {cmd}: error: an inbox {kind} names exactly one agenda in items, got {len(items)}: "
                          "nothing ran")
        names = fields.get("entries") if isinstance(fields.get("entries"), list) else []
        if not names:
            return None, f"{prog} {cmd}: error: an inbox {kind} names its items in fields.entries, got none: nothing ran"
        for raw in names:
            if not (isinstance(raw, str) and ENTRY_NAME_RE.fullmatch(raw)):
                return None, (f"{prog} {cmd}: error: {_cloud_inbox_id_shown(raw)} is not an item's full file name "
                              "(like 20261125T010203.000004Z-hnj0.json): the inbox applies full names only, so nothing ran")

    def text(flag: str, key: str) -> list:
        value = fields.get(key)
        return [f"--{flag}={value}"] if isinstance(value, str) else []

    author = [f"--author={fields['author'] if isinstance(fields.get('author'), str) else CLOUD_INBOX_AUTHOR}"]
    words = cmd.split()
    if kind == "add":
        return words + [f"--id={entry['minted_id']}"] + author + text("title", "title") + text("note", "note"), None
    if kind == "entry":
        source = [f"--source={fields['source'] if isinstance(fields.get('source'), str) else 'web:inbox'}"]
        return words + items + author + source + text("kind", "kind") + text("body", "body"), None
    if kind in CLOUD_INBOX_ITEM_KINDS:
        return words + [f"{items[0]}/{name}" for name in names] + author, None
    if kind == "split":
        return words + items + names + author + text("title", "title") + [f"--id={entry['minted_id']}"], None
    if kind == "propose":
        return words + items + author, None
    if kind == "edit":
        return words + items + text("title", "title") + text("note", "note"), None
    if kind == "move":
        place = [f"--{k}" for k in ("first", "last") if fields.get(k) is True]
        place += [f"--{k}={fields[k]}" for k in ("before", "after") if isinstance(fields.get(k), str)]
        return words + items + place, None
    extra = text("outcome", "outcome") if kind == "solve" else text("reason", "reason") if kind == "drop" else []
    return words + items + extra, None


def cloud_inbox_run(parser: argparse.ArgumentParser, tokens: list) -> tuple:
    """(exit, line) of one agenda command run in-process: parsed by `parser`, its ids normalized, its function
    called, stdout and stderr captured. The line: a refusal's message, a usage error's one line, or an applied
    command's first output line. An exception other than SystemExit propagates (the caller undoes it)."""
    import contextlib
    import io
    out, err, cmd = io.StringIO(), io.StringIO(), " ".join(tokens[:2]) if tokens[0] == "agenda-item" else tokens[0]
    saved = parser.error
    parser.error = lambda message: parser.exit(2, f"{parser.prog} {cmd}: error: {message}\n")
    code, line = 0, None
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            args = parser.parse_args(tokens)
            normalize_id_args(args)
            result = args.func(args)
        code = 0 if result is None or isinstance(result, tuple) else int(result or 0)
    except SystemExit as stop:
        if stop.code is None:
            code = 0
        elif isinstance(stop.code, int):
            code = stop.code
        else:
            code, line = 1, str(stop.code)
    finally:
        parser.error = saved
    if line is None:
        shown_lines = [l for l in (err.getvalue() if code else out.getvalue() or err.getvalue()).splitlines() if l.strip()]
        line = (shown_lines[-1] if code else shown_lines[0]) if shown_lines else ""
    return code, line.strip() or f"{cmd} exited {code} with no message"


def _cloud_agenda_snapshot() -> dict:
    """{path: bytes} of every file under works/agenda/ (an item folder is removed whole by agenda-delete)."""
    snap = {}
    if AGENDA.is_dir():
        for path in AGENDA.rglob("*"):
            if path.is_file():
                try:
                    snap[str(path)] = path.read_bytes()
                except OSError:
                    pass
    return snap


def _cloud_inbox_undo(undo: dict, snap: dict, pre: dict, cache: dict) -> int:
    """Put the tree back as one entry's command found it: every file it wrote (noted before the write) and the
    agenda folders, then the generated files rebuilt. Returns how many truth-set paths still differ."""
    def remove(path: Path) -> None:
        try:
            path.unlink()
        except FileNotFoundError:
            return
        try:
            rel = path.relative_to(ROOT).as_posix()
        except ValueError:
            return
        _cloud_remove(rel)
    for key, data in undo.items():
        path = Path(key)
        if data is None:
            remove(path)
        elif data is not False:
            _cloud_write_bytes(path, data)
    for key, data in snap.items():
        path = Path(key)
        try:
            same = path.is_file() and path.read_bytes() == data
        except OSError:
            same = False
        if not same:
            _cloud_write_bytes(path, data)
    if AGENDA.is_dir():
        for path in sorted(AGENDA.rglob("*"), reverse=True):
            if path.is_file() and str(path) not in snap:
                remove(path)
    rebuild_index_and_state()
    post = cloud_scan(cache)
    return sum(1 for rel in set(pre) | set(post) if pre.get(rel) != post.get(rel))


def cloud_inbox_apply(session: CloudSession, parser: argparse.ArgumentParser, entry: dict) -> tuple:
    """Apply one entry and report it: (outcome, line). Outcomes: applied, refused, pending (no result sent:
    the entry stays pending) and conflict (sikstack refused the batch with 409: this checkout's change dropped,
    sikstack's copy pulled). A network error mid-push propagates: the batch stays journaled and is resent."""
    eid, kind = entry["id"], entry.get("kind")
    tokens, unrun = cloud_inbox_tokens(entry, parser.prog)
    items = entry.get("items") if isinstance(entry.get("items"), list) else []
    named = [entry.get("minted_id")] if kind == "add" else items + ([entry.get("minted_id")] if kind == "split" else [])
    what = " ".join([CLOUD_INBOX_COMMANDS.get(kind, "agenda") if isinstance(kind, str) else "agenda"]
                    + [_cloud_inbox_id_shown(x) for x in named][:5] + (["..."] if len(named) > 5 else []))
    undo, snap, pre = {}, {}, {}
    if tokens is None:
        code, line = 2, unrun
    else:
        pre, snap = cloud_scan(session.cache), _cloud_agenda_snapshot()
        crash, wf_store._CLOUD_UNDO = None, {}
        try:
            code, line = cloud_inbox_run(parser, tokens)
        except BaseException as exc:  # noqa: BLE001 - any crash leaves the entry pending, the tree as it was
            crash = exc
        finally:
            undo, wf_store._CLOUD_UNDO = wf_store._CLOUD_UNDO, None
        if crash is not None or code not in (0, 1, 2):
            left = _cloud_inbox_undo(undo, snap, pre, session.cache)
            if crash is not None and not isinstance(crash, Exception):
                raise crash
            why = f"{crash.__class__.__name__} inside the command" if crash is not None else f"the command exited {code}"
            return "pending", (f"inbox {eid}: left pending ({what}): {why}; "
                               + (f"{left} file(s) could not be put back: run sync" if left else "its changes were undone"))
    planned = []
    if code == 0:
        post = cloud_scan(session.cache)
        changed = {rel for rel in set(pre) | set(post) if pre.get(rel) != post.get(rel)}
        session.pre = pre
        planned = session._diff(post, skip=(set(session.base["files"]) | set(post)) - changed)
        result = {"id": eid, "state": "applied", "exit": 0}
    else:
        if undo:  # a refusal writes nothing; anything one left is undone, so its result carries no file
            _cloud_inbox_undo(undo, snap, pre, session.cache)
        result = {"id": eid, "state": "refused", "reason": line, "exit": code}
    try:
        session.send(planned, inbox=[result], command=shlex.join(tokens) if tokens else f"inbox {eid}")
    except CloudConflict as exc:
        if code == 0:
            _cloud_inbox_undo(undo, snap, pre, session.cache)
            session._pull(cloud_scan(session.cache), strict=False)
        gone = [c for c in exc.conflicts if isinstance(c, dict) and c.get("inbox") == eid]
        why = (f"sikstack holds it {gone[0].get('state') or 'resolved'} already (another checkout)" if gone
               else f"sikstack refused its batch ({len(exc.conflicts)} conflict(s): run sync)")
        return "conflict", (f"inbox {eid}: not applied here ({what}): {why}; "
                            + ("this checkout's change was dropped and sikstack's copy pulled" if code == 0 else "nothing was sent"))
    except CloudError as exc:
        if session.journal() is not None:  # sent, or about to be: the journal resends it at the next command
            raise
        if code == 0:
            _cloud_inbox_undo(undo, snap, pre, session.cache)
        return "pending", f"inbox {eid}: left pending ({what}): {exc}"
    if code == 0:
        return "applied", f"inbox {eid}: applied ({what}): {line}"
    return "refused", f"inbox {eid}: refused, exit {code} ({what}): {line}"


def cloud_inbox_step(session: CloudSession) -> bool:
    """The web's agenda inbox, applied by a linked engine inside its lock: entries oldest first, each as its
    agenda command, each result in a batch of its own with the files that command wrote; one line printed per
    entry. Skipped while a journal is open (a push to resend, an interrupted command), and when P1 counted
    nothing pending. After a 409 the inbox is read again, so an entry another checkout took is not tried. A stale
    process (judged after the pull) applies and answers nothing: an older engine's refusal is never sikstack's final
    answer, so every entry stays pending for a current engine. True when an entry was tried (the disk may have
    changed: the caller scans again)."""
    if session.inbox_pending == 0 or session.journal() is not None:
        return False
    if engine_verdict()["stale"]:
        return False
    with CloudLock():
        parser, tried = None, set()
        while len(tried) < CLOUD_INBOX_MAX:
            entries = session._ask("GET", "inbox").get("entries")
            todo = [e for e in (entries if isinstance(entries, list) else [])
                    if isinstance(e, dict) and isinstance(e.get("id"), str) and e["id"] not in tried]
            if not todo:
                return bool(tried)
            parser = parser or build_parser()
            again = False
            for entry in todo[:CLOUD_INBOX_MAX - len(tried)]:
                tried.add(entry["id"])
                outcome, line = cloud_inbox_apply(session, parser, entry)
                print(line)
                if outcome == "conflict":
                    again = True
                    break
            if not again:
                return True
    return bool(tried)


def cloud_differences(session: CloudSession, running: bool) -> list:
    """[(state, rel, here's facts, sikstack's facts)] for every path that differs between the disk, base.json and
    sikstack. States: differs, here only, cloud only, deleted here, deleted in sikstack, interrupted (a change on
    disk left by a command that stopped midway)."""
    manifest = session._ask("GET", f"manifest?since={session.base['head']}")
    changes = {c["path"]: c for c in manifest.get("changes") or [] if isinstance(c, dict) and cloud_truth_rel(c.get("path"))}
    disk, files, rows = cloud_scan(session.cache), session.base["files"], []
    for rel in sorted(set(files) | set(disk) | set(changes)):
        b, here, c = files.get(rel), disk.get(rel), changes.get(rel)
        if here is None and cloud_cold(rel):
            continue  # cold: held in sikstack, never on this disk until fetched (evicted, or never pulled)
        if cloud_kind(rel) == "append":
            c = None  # sikstack's lines are never pulled here: only this disk's unsent lines can differ
        bsha = (b or {}).get("sha256")
        csha = bsha if c is None else (None if c.get("deleted") else c.get("sha256"))
        here_changed, cloud_changed = here != bsha, csha != bsha
        if (not here_changed and not cloud_changed) or here == csha:
            continue  # unchanged, or both sides agree (the next command fixes the base)
        if here_changed and cloud_changed:
            state = "deleted here" if here is None else ("deleted in sikstack" if csha is None else "differs")
        elif here_changed:
            state = "interrupted" if running else "here only"
        else:
            state = "cloud only"
        since = f"r{b.get('rev')}" if b else "the link"
        if here is None:
            here_fact = f"deleted since {since}" if b else "absent"
        else:
            mtime = datetime.fromtimestamp((ROOT / rel).stat().st_mtime).astimezone().replace(microsecond=0).isoformat()
            here_fact = (f"changed since {since}" if b else "new") if here_changed else f"unchanged since {since}"
            here_fact += f" ({mtime})"
        if c is None:
            cloud_fact = f"r{b.get('rev')} (unchanged)" if b else "no record"
        else:
            cloud_fact = f"r{c.get('rev')}" + (" deleted" if c.get("deleted") else "")
        rows.append((state, rel, here_fact, cloud_fact))
    session.cloud_head = manifest.get("head")
    return rows


def cloud_sync(args: argparse.Namespace) -> int:
    """sync: pull clean sikstack changes, push clean local ones, apply the agenda inbox, list what remains (exit 1
    while anything differs). --diff <path>, --keep local|cloud <path>..., --status. Never resolves a mismatch on
    its own."""
    if not cloud_linked():
        raise SystemExit("this checkout is not linked (no [cloud] table in config.toml): sync is for a linked checkout")
    if sum(bool(x) for x in (args.diff is not None, args.keep is not None, args.status)) > 1:
        raise SystemExit("sync takes one of --diff, --keep and --status at a time")
    if args.keep is not None and not args.paths:
        raise SystemExit("sync --keep needs at least one path: it never resolves everything at once "
                         "(sync lists them; nothing was changed)")
    if args.keep is None and args.paths:
        raise SystemExit("sync takes paths only with --keep local|cloud (nothing was changed)")
    paths = list(dict.fromkeys(cloud_rel_arg(p) for p in args.paths))
    try:
        if args.status:
            return cloud_sync_status(CloudSession(["sync", "--status"]))
        if args.diff is not None:
            return cloud_sync_diff(CloudSession(["sync", "--diff"]), cloud_rel_arg(args.diff))
        with CloudLock():
            tokens = ["sync"] + (["--keep", args.keep] + paths if args.keep else [])
            return cloud_sync_run(CloudSession(tokens), args.keep, paths)
    except Exception as exc:  # noqa: BLE001 - a CloudError's line, or any other failure named in one
        raise SystemExit(cloud_stop_line(exc, "sync"))


def _cloud_sync_head(session: CloudSession) -> dict:
    info = session._ask("GET", "head")
    if str(info.get("project_id")) != session.link.project:
        raise CloudError(f"sikstack answered for project {info.get('project_id')}, not {session.link.project}: "
                         "this checkout's link is broken, and nothing was changed")
    session.inbox_pending = info.get("inbox_pending")
    session.feedback_untriaged = _cloud_count(info.get("feedback_untriaged"))
    return info


def cloud_sync_status(session: CloudSession) -> int:
    info = _cloud_sync_head(session)
    entry = session.journal()
    rows = cloud_differences(session, bool(entry and entry.get("state") == "running"))
    here = sum(1 for r in rows if r[0] in ("here only", "interrupted"))
    differ = sum(1 for r in rows if r[0] in ("differs", "deleted here", "deleted in sikstack"))
    print(f"store=cloud server={session.link.server} project={session.link.project} head=r{info.get('head')} "
          f"base=r{session.base['head']} here={here} differ={differ} inbox={info.get('inbox_pending', 0)}"
          + (f" journal={entry.get('state')}" if entry else ""))
    return 0


def cloud_sync_diff(session: CloudSession, rel: str) -> int:
    _cloud_sync_head(session)
    item, cloud = session.fetch([rel]).get(rel, (None, b""))
    path = ROOT / rel
    here = path.read_bytes() if path.is_file() else b""
    if item is not None and here == cloud and path.is_file():
        print(f"no difference: {rel} (r{item.get('rev')})")
        return 0
    left = f"sikstack/{rel} " + (f"(r{item.get('rev')})" if item is not None else "(no record)")
    right = f"here/{rel}" + ("" if path.is_file() else " (absent)")
    try:
        a, b = cloud.decode("utf-8").splitlines(keepends=True), here.decode("utf-8").splitlines(keepends=True)
    except UnicodeDecodeError:
        print(f"binary content differs: {left} {len(cloud)} bytes, {right} {len(here)} bytes")
        return 0
    for line in difflib.unified_diff(a, b, left, right):
        sys.stdout.write(line if line.endswith("\n") else line + "\n")
    return 0


def cloud_keep(session: CloudSession, side: str, paths: list, running) -> None:
    """sync --keep local|cloud <path>...: the operator's choice, path by path. local pushes the disk's copy
    over sikstack's current revision (a deliberate overwrite, recorded with this command); cloud writes sikstack's
    copy over the disk."""
    got, files = session.fetch(paths), session.base["files"]
    if side == "cloud":
        done = 0
        try:
            for rel in paths:
                if rel in got:
                    item, data = got[rel]
                    _cloud_write_bytes(ROOT / rel, data)
                    entry = {"rev": item.get("rev"), "sha256": item.get("sha256"), "kind": cloud_kind(rel)}
                    if entry["kind"] == "append":
                        entry["offset"] = len(data)
                    files[rel] = entry
                else:
                    _cloud_remove(rel)
                    files.pop(rel, None)
                done += 1
        except OSError as exc:  # the paths kept before it are recorded; this one and the rest are as they were
            session.save_base()
            raise CloudError(f"{paths[done]} could not be written here ({exc.__class__.__name__}: {exc.strerror or exc}): "
                             f"{done} path(s) before it are kept; fix it, then run sync --keep cloud again")
        session.save_base()
        cloud_rebuild(paths)
        print(f"kept sikstack's copy of {len(paths)} path(s): the disk holds it now")
        return
    planned, session.pre = [], {}
    for rel in paths:
        path, cloud = ROOT / rel, got.get(rel)
        rev = cloud[0].get("rev") if cloud else None
        if path.is_file():
            data = path.read_bytes()
            if cloud and cloud[0].get("sha256") == _sha(data):
                entry = {"rev": rev, "sha256": cloud[0].get("sha256"), "kind": cloud_kind(rel)}
                if entry["kind"] == "append":
                    entry["offset"] = len(data)
                files[rel] = entry
                continue
            if cloud_kind(rel) == "append":  # its unsent lines, never a put over sikstack's whole log
                session.settle_appends()
                data, b = path.read_bytes(), files.get(rel) or {}
                offset = b.get("offset") if b.get("kind") == "append" and isinstance(b.get("offset"), int) else 0
                op = session._append_op(rel, data, offset if _sha(data[:offset]) == b.get("sha256") else 0,
                                        b.get("rev"), _sha(data))
                if op:
                    planned.append(op)
                continue
            planned.append(session._put_op(rel, data, rev, _sha(data)))
        elif cloud:
            planned.append(({"op": "delete", "path": rel, "base_rev": rev, "origin": "command"}, None, rel))
        else:
            files.pop(rel, None)
    session.save_base()
    if planned:
        session.send(planned, resume=running)
    print(f"kept this checkout's copy of {len(paths)} path(s): sikstack holds it now")


def cloud_sync_run(session: CloudSession, keep, paths: list) -> int:
    """sync's run under the lock. A stale process (an older engine than the stamp) refuses --keep before anything is
    sent or written, judging this disk's stamp and the one sikstack holds; a plain sync pulls, then judges, and then
    sends nothing and applies no inbox entry: it lists what differs, read-only. The resend of a journaled batch is an
    earlier command's push, finished as that command composed it."""
    _cloud_sync_head(session)
    if keep:
        engine_judge_held((session.fetch([ENGINE_STAMP_REL]).get(ENGINE_STAMP_REL) or (None, None))[1],
                          f"{ENGINE_STAMP_REL} in sikstack")
        engine_refuse_stale()
        cloud_keep_check(session, paths, keep)
    notes = []
    entry = session.journal()
    if entry and entry.get("state") == "pushing" and isinstance(entry.get("batches"), list):
        try:  # the last command's push, resent with its batch ids (sikstack applies each once)
            session._push([str(b) for b in entry["batches"]])
        except CloudError as exc:
            notes.append(str(exc))
        entry = session.journal()
    running = entry if entry and entry.get("state") == "running" else None
    if keep:
        cloud_keep(session, keep, paths, running)
        entry = session.journal()
        running = entry if entry and entry.get("state") == "running" else None
        session._pull(cloud_scan(session.cache), strict=False)  # sikstack's clean changes, so the base catches up
    else:
        mismatch = session._pull(cloud_scan(session.cache), strict=False)
        if engine_verdict()["stale"]:  # judged after the pull: read-only, nothing sent and the inbox left pending
            pass
        elif running is None:  # an interrupted command's changes wait for the operator's --keep
            session.pre = cloud_scan(session.cache)
            try:
                session.read_leases(session.pre)  # a phase leased elsewhere: its folder's divergences are put back first
                if session.put_back_leased(session.pre):
                    session.pre = cloud_scan(session.cache)
                session.commit(skip=mismatch)
            except CloudError as exc:
                notes.append(str(exc).replace(": run sync", ""))
            cloud_inbox_step(session)  # an interrupted command's files wait for --keep, and so does the inbox
        elif session.inbox_pending:
            notes.append(f"the agenda inbox waits ({session.inbox_pending} change(s)): it is applied once the "
                         "interrupted command's files are resolved")
    session.say_put_back()
    rows = cloud_differences(session, running is not None)
    session.save_cache()
    if running is not None and not any(r[0] == "interrupted" for r in rows):
        session.clear_journal()
        notes.append(f"the interrupted command ({running.get('command') or 'unknown'}) is resolved: its journal is cleared")
    for note in notes:
        print(note)
    for state, rel, here_fact, cloud_fact in rows:
        print(f"{state}  {rel}  here: {here_fact}  sikstack: {cloud_fact}")
    if rows:
        print(f"{len(rows)} path(s) differ between this checkout and sikstack: sync --diff <path> shows one, "
              "sync --keep local|cloud <path>... resolves it")
        return 1
    print(f"in sync: head=r{session.cloud_head} base=r{session.base['head']}")
    return 1 if any(n.startswith("this change is on disk") for n in notes) else 0


def _add_link_args(p) -> None:
    """link's arguments (sign-in, its old name, takes the same)."""
    p.add_argument("address", nargs="?", default=None,
                   help="the project's page address, <server>/projects/<project-id> (none: the connect page's pick, or a "
                        "linked checkout's own project)")
    p.add_argument("--data-dir", default=None, dest="data_dir",
                   help="the plugin's data folder (default: $CLAUDE_PLUGIN_DATA, else "
                        "${CLAUDE_CONFIG_DIR:-~/.claude}/plugins/data/sikstack-sikstack)")
    p.add_argument("--paste-key", action="store_true", dest="paste_key",
                   help="read a workspace key at a prompt (one stdin line when not a terminal) instead of the connect "
                        "page; needs the address")
    p.add_argument("--release", action="store_true", dest="release",
                   help="first release this install from the account that claimed it (a wrong account), then go on: "
                        "always a new code, never a pending one")
    p.add_argument("--no-browser", action="store_true", dest="no_browser", help="print the connect page's address without opening it")
    p.add_argument("--wait", type=int, default=SIGNIN_WAIT, help=f"seconds to wait in this run (default {SIGNIN_WAIT})")
    p.add_argument("--phase-join", action="store_true", dest="phase_join", help=argparse.SUPPRESS)  # worktree start's step


def add_cloud_parsers(sub) -> None:
    """Link, sign-in (link's old name), unlink, sync: this part's commands, registered by the entry's build_parser in
    their place."""
    p = sub.add_parser("link", help="Link this checkout to sikstack (cloud mode): sikstack becomes the truth for works/ and docs/, and every command syncs at its boundary (the /sikstack:link skill runs it). With the project's page address, <server>/projects/<project-id> (a trailing section such as /workspace is the same project), a workspace key already saved for that project is tried first; with none, or one sikstack refuses, it goes through the connect page for that project. With no address it goes through the connect page, where you pick the org and an existing or a new project; in a linked checkout whose key is gone, it gives the [cloud] table's own project a new key there and changes nothing else. The connect page: it prints a short code and the page's address (and opens it, unless --no-browser), then waits while you confirm the code there, at most --wait seconds a run (exit 3: run it again to go on with the same code); a declined or expired code ends with one line. No setup is needed: the install id is made in the plugin's data folder when it holds none (--data-dir, else $CLAUDE_PLUGIN_DATA, else ${CLAUDE_CONFIG_DIR:-~/.claude}/plugins/data/sikstack-sikstack), and the server (the address's, else SIKSTACK_SERVER, else setup's, else https://sikstack.com) registers it. On approval the key is kept first, in $XDG_CONFIG_HOME/sikstack/workspace-keys.json (folder 0700, file 0600, never printed; a key the pre-plugin engine kept in $XDG_CONFIG_HOME/hi2vi/workspace-keys.json is still read), so a probe that fails after it names sikstack link <server>/projects/<project-id>, which then links with no page. --paste-key (with the address) reads the key at a prompt instead (one stdin line when not a terminal), never on the command line. --release first frees the install from the account that claimed it (a wrong account), always with a new code. The link itself is the [cloud] table of .sikstack/config.toml. An empty project in sikstack gets this checkout's files; one that already holds files is joined only from an unused install or an equal set (a cold file absent here counts as equal), else the differences are listed. Once sikstack holds them, the cold set leaves the disk: archived phases, docs/versions, docs/reference, docs/index.json and the event log's sent lines (a join never takes them); every command after a landed push does the same. Run in a phase's worktree of an unlinked host, it links the default checkout, which takes that phase in flight. Refused, nothing written: at root, with a phase in flight on a stream that it cannot take or another worktree, with uncommitted changes in the workflow repo (the generated files aside), when already linked (a key here), http:// to a non-local host, a key file open to group or others. Prints store=cloud server= project= head=")
    _add_link_args(p)
    p.set_defaults(func=cloud_link)
    _one_line_usage_errors(p)

    p = sub.add_parser("sign-in", help="Kept for 0.13.x: link under its old name (the old sign-in skill became /sikstack:link). Prints one line saying so, then runs link with the same arguments")
    _add_link_args(p)
    p.set_defaults(func=cloud_sign_in)
    _one_line_usage_errors(p)

    p = sub.add_parser("unlink", help="Return a linked checkout to local mode: pull to sikstack's head (refused on a mismatch: sync first), push what is here, bring every cold file back from sikstack (archived phases, doc versions, docs/reference, docs/index.json, checked by sha; the whole event log), remove .hi2vi/; then commit the workflow repo once. Any cold file sikstack cannot give back refuses, still linked. The key stays in user config (revoke it on the project's page). --from-disk: offline, keep the disk as it is plus every cold file this checkout's cache holds at sikstack's bytes (written back to its own path), keep each archived folder it cannot fill by its archive name with HELD_IN_SIKSTACK.md naming the files only sikstack holds (its phase id stays spent), and say what it cannot hold, the cold files by prefix")
    p.add_argument("--from-disk", action="store_true", dest="from_disk", help="the offline way back: no request; the disk becomes the truth as it is")
    p.set_defaults(func=cloud_unlink)
    _one_line_usage_errors(p)

    p = sub.add_parser("sync", help="A linked checkout's mismatch tool: pull clean sikstack changes, push clean local ones, apply the web's pending agenda changes (each as its agenda command, one line each; next applies them too), then list what remains, one line per path (differs, here only, cloud only, deleted here, deleted in sikstack, interrupted), exit 1 while anything differs. --diff PATH: a unified diff of sikstack's copy against the disk. --keep local|cloud PATH...: resolve those paths only (local pushes the disk's copy over sikstack's revision, cloud writes sikstack's copy over the disk); never without a path. --status: one line, store=cloud server= project= head= base= here= differ= inbox=")
    p.add_argument("--diff", metavar="PATH", help="show sikstack's copy against the disk for one path")
    p.add_argument("--keep", choices=("local", "cloud"), help="resolve the named paths with this side's copy")
    p.add_argument("--status", action="store_true", help="one line: the head, the base and the counts")
    p.add_argument("paths", nargs="*", help="--keep only: the paths to resolve")
    p.set_defaults(func=cloud_sync)
    _one_line_usage_errors(p)
