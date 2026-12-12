"""Cloud mode (link, unlink, sync, mark-committed and the command boundary), moved as is from the one-file engine;
this module is its base: the errors, CloudLock, the [cloud] link table, the cold set, the truth scan and CloudLink.
The rest sits in flat siblings, each importing of cloud mode only the siblings below it (wf_cloud lowest; then
wf_cloud_lease, wf_cloud_inbox, wf_cloud_push, wf_cloud_session, wf_cloud_checkout, wf_cloud_boundary, wf_cloud_link,
wf_cloud_unlink, wf_cloud_sync). Imports the store's modules and wf_net (the transport and the device sign-in, which
moved there to need no workspace)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import stat
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

from wf_store import ROOT, shown
from wf_model import _one_line, GENERATED_FILES, RETIRED_GENERATED_FILES, now_iso, read_json
from wf_stamp import installed_workspace_version, write_json, write_text
from wf_net import _CloudStall, _CloudWire, _cloud_handlers, _cloud_wait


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
MIRROR_MARKER = "mirror.json"  # the file that marks a copy `sikstack mirror` wrote: link refuses it on its existence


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
