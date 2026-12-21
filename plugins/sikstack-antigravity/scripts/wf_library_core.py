"""The Library's machine side, below wf_library's commands: its errors and answers, the server rules (https only,
the old hosts), the key file (one org key per machine and server, never printed), the knowledge CLI's import, and
the project a checkout is linked to. Imports wf_setup only: never the finder."""
from __future__ import annotations

import json
import os
import re
import shlex
import stat
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import wf_setup


PROG = "sikstack library"
KEY_ENV = "SIKSTACK_LIBRARY_KEY"
OLD_KEY_ENV = "KB_API_TOKEN"  # the knowledge CLI's names, read only when the new ones are absent
OLD_SERVER_ENV = "KB_API_BASE_URL"
SERVER_ENV = wf_setup.SERVER_ENV
DEFAULT_SERVER = wf_setup.DEFAULT_SERVER
# The old hosted hosts only redirect to the apex, and no request follows a redirect, so a server naming one is read as
# the apex (the knowledge CLI's apex_base_url): the same service and database, so its key still works there.
OLD_HOSTED_HOSTS = ("knowledge.hi2vi.com", "hi2vi.com")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
KEY_FILE = "library-keys.json"
IMPORT_FILE = "library-import.json"
PROBE = "/api/projects"  # the one Library read that checks a key: a full key reads it, any other scope is a 403
LOGIN = "sikstack library login"
SCOPE_403 = re.compile(r"\bscope\b")  # the server's 403 for a key of another scope: "this key's scope is <scope>: ..."
KEYS_PAGE = "/dashboard"  # the web's Keys page: Org API keys


class LibraryUnreachable(Exception):
    """No whole answer came. `sent`: the connection was set up, so the request may have reached the server (a write
    is then checked by a read-back, never reported as not sent)."""

    def __init__(self, message: str, sent: bool) -> None:
        super().__init__(message)
        self.sent = sent


class Answer:
    """One answer: its status, its JSON (None when it is not JSON), the raw body, the Content-Type and, for a 3xx, the
    Location it named (never followed)."""

    def __init__(self, status: int, raw: bytes, content_type: str, location: str = "") -> None:
        self.status, self.raw, self.content_type, self.location = status, raw or b"", content_type or "", location or ""
        try:
            self.payload = json.loads(self.raw.decode("utf-8")) if self.raw else None
        except (UnicodeDecodeError, ValueError):
            self.payload = None

    def detail(self) -> str:
        """The server's own words: `detail` (a 422's list read as its messages) or `error`, on one line."""
        payload = self.payload if isinstance(self.payload, dict) else {}
        found = payload.get("detail") if payload.get("detail") is not None else payload.get("error")
        if isinstance(found, list):
            found = "; ".join(str(d.get("msg") if isinstance(d, dict) else d) for d in found)
        return " ".join(str(found).split())[:300] if found else ""


class Credential:
    """The server and the key a command uses, with where each came from. The key is never printed: `shape()` is."""

    def __init__(self, server: str, server_source: str, key: str, key_source: str, entry=None) -> None:
        self.server, self.server_source, self.key, self.key_source = server, server_source, key, key_source
        self.entry = entry if isinstance(entry, dict) else {}
        self.why, self.saved = "", 0  # which rule picked a saved key, and how many are saved for the server

    def shape(self) -> str:
        return key_shape(self.key)

    def local(self) -> bool:
        return is_local(self.server)


def note(line: str) -> None:
    sys.stdout.flush()
    print(f"note: {line}", file=sys.stderr)
    sys.stderr.flush()


def key_shape(key: str) -> str:
    """A key safe to print: `vk_…9f2c` (its prefix and last four), or `…` for anything short."""
    if not key:
        return ""
    if len(key) < 8:
        return "…"
    return ("vk_" if key.startswith("vk_") else "") + "…" + key[-4:]


def not_a_key(key: str) -> bool:
    return not key or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in key)


# ---------------------------------------------------------------------------
# Where things are.

def config_home() -> Path:
    """`$XDG_CONFIG_HOME` when it is an absolute path, else `~/.config` (as the workspace key file's)."""
    cfg = os.environ.get("XDG_CONFIG_HOME") or ""
    return Path(cfg) if os.path.isabs(cfg) else Path.home() / ".config"


def key_file() -> Path:
    return config_home() / "sikstack" / KEY_FILE


def import_file() -> Path:
    return config_home() / "sikstack" / IMPORT_FILE


def knowledge_file() -> Path:
    """The knowledge CLI's config, read (never written) for the one-time import."""
    return config_home() / "knowledge-kb" / "config.json"


def is_local(server: str) -> bool:
    host = (urlparse(server).hostname or "").lower()
    return host in LOCAL_HOSTS or host.endswith(".localhost")


def apex(url: str) -> str:
    """`url`, unless its host is exactly an old hosted one: then the apex."""
    return DEFAULT_SERVER if url and (urlparse(url).hostname or "").lower() in OLD_HOSTED_HOSTS else url


def checked_server(raw: str, source: str) -> tuple:
    """(base URL, "") when the Library key may be sent there: https://, or plain http:// only to a local host, as link
    refuses it; else ("", the refusal). The one rule for every address the key goes to (the server's and the web
    app's)."""
    server = apex(raw.strip().rstrip("/"))
    parsed = urlparse(server)
    if not parsed.hostname or not (parsed.scheme == "https" or (parsed.scheme == "http" and is_local(server))):
        return "", (f"the server {raw.strip()} ({source}) must be https:// (plain http:// only to localhost, 127.0.0.1, "
                    "::1 or *.localhost): nothing was sent")
    return server, ""


def server_check(raw: str, source: str) -> str:
    """The server's base URL, refused (an exit) unless `checked_server` admits it."""
    server, refused = checked_server(raw, source)
    if refused:
        raise SystemExit(f"{PROG}: {refused}")
    return server


# ---------------------------------------------------------------------------
# The key file.

def file_problem(path: Path):
    """One line when the key file, or its folder, is open to anyone but its owner, else None (missing is fine)."""
    for target, mode in ((path.parent, 0o700), (path, 0o600)):
        try:
            st = os.stat(str(target))
        except FileNotFoundError:
            continue
        except OSError as exc:
            return f"{target} cannot be read ({exc.__class__.__name__}): nothing was changed"
        if hasattr(os, "getuid") and st.st_uid != os.getuid():
            return f"{target} belongs to another user, so the Library key there is not yours alone: nothing was changed"
        if st.st_mode & 0o077:
            return (f"{target} can be read by group or others (mode {stat.S_IMODE(st.st_mode):04o}), and it holds "
                    f"Library keys: run chmod {mode:o} {shlex.quote(str(target))}, then run this again "
                    "(nothing was changed)")
    return None


def _read_object(path: Path) -> dict:
    """A JSON object file, {} when absent; SystemExit with one line when it is open to others or unreadable."""
    problem = file_problem(path)
    if problem:
        raise SystemExit(f"{PROG}: {problem}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise SystemExit(f"{PROG}: {path} is unreadable ({exc.__class__.__name__}): fix or remove it, then run this "
                         "again (nothing was changed)")
    if not isinstance(data, dict):
        raise SystemExit(f"{PROG}: {path} is not a JSON object: fix or remove it, then run this again (nothing was changed)")
    return data


def _write_object(path: Path, data: dict) -> None:
    """Write whole or not at all: the folder 0700, a temp file made owner-only, then renamed over."""
    path.parent.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.mkdir(str(path.parent), 0o700)
    except FileExistsError:
        pass
    problem = file_problem(path)
    if problem:
        raise SystemExit(f"{PROG}: {problem}")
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


def read_keys() -> dict:
    return _read_object(key_file())


def _usable(entry) -> bool:
    key = entry.get("key") if isinstance(entry, dict) else None
    return isinstance(key, str) and not not_a_key(key.strip())


def _org_slot(entry: dict) -> str:
    org = entry.get("org_id")
    return str(org) if org else ""


def server_entries(keys: dict, server: str) -> list:
    """Every usable key saved for `server`, newest first: one per org. The file's per-org shape is
    `{<server>: {"orgs": {<org_id or "">: entry}, ...the newest entry's fields}}` (the newest mirrored at the top, so an
    engine from before it still reads one key); an old `{<server>: entry}` reads as that one entry."""
    value = keys.get(server)
    if not isinstance(value, dict):
        return []
    orgs = value.get("orgs")
    if isinstance(orgs, dict):
        found = [e for e in orgs.values() if _usable(e)]
    else:
        found = [value] if _usable(value) else []
    return sorted(found, key=lambda e: str(e.get("saved_at") or ""), reverse=True)


def saved_entry(keys: dict, server: str):
    """The newest entry saved for `server` when one holds a usable key, else None."""
    found = server_entries(keys, server)
    return found[0] if found else None


def _shaped(entries: list) -> dict:
    """A server's value in the per-org shape: the newest entry's fields, plus `orgs`."""
    entries = sorted(entries, key=lambda e: str(e.get("saved_at") or ""), reverse=True)
    out = {k: v for k, v in entries[0].items() if k != "orgs"}
    out["orgs"] = {_org_slot(e): {k: v for k, v in e.items() if k != "orgs"} for e in reversed(entries)}
    return out


def save_key(server: str, key: str, org_id=None, org_name=None, email=None, **extra) -> Path:
    """Keep `key` as this machine's Library key for `server` and its org, replacing only that org's key there; the
    other orgs' keys and other servers' stay. The whole file is written in the per-org shape (an old one's entry
    moves in under its org)."""
    keys = read_keys()
    entry = {"key": key, "org_id": org_id, "org_name": org_name, "email": email, "saved_at": wf_setup._now()}
    entry.update({k: v for k, v in extra.items() if v is not None})
    for name in list(keys):
        if name != server and server_entries(keys, name):
            keys[name] = _shaped(server_entries(keys, name))
    keep = [e for e in server_entries(keys, server) if _org_slot(e) != _org_slot(entry)]
    keys[server] = _shaped([entry] + keep)
    _write_object(key_file(), keys)
    return key_file()


def forget_key(server: str, org=None):
    """Remove `server`'s keys (other servers' stay), or with `org` only that org's, and settle its import; the removed
    entries, newest first ([] when none)."""
    keys = read_keys()
    entries = server_entries(keys, server)
    gone = [e for e in entries if org is None or _org_slot(e) == org]
    left = [e for e in entries if e not in gone]
    if left:
        keys[server] = _shaped(left)
    elif server in keys:
        keys.pop(server)
    if gone or (org is None and server in read_keys()):
        _write_object(key_file(), keys)
    if not left:
        _settle_import(server, "logout")
    return gone


def _org_label(entry: dict) -> str:
    name, org = entry.get("org_name"), entry.get("org_id")
    if name and org:
        return f"{name} ({org})"
    return str(name or org or "an org not recorded (a pasted key)")


def checkout_link():
    """The current checkout's [cloud] table (`.sikstack/config.toml`, the folder SIKSTACK_ROOT names, else the nearest
    `.sikstack/` from here up) as a dict of its string values, or None when this is no linked checkout. Read here
    with no workspace module: only its `key = "value"` lines, anything unreadable reads as none."""
    named = (os.environ.get("SIKSTACK_ROOT") or "").strip()
    state = None
    if named:
        folder = Path(named).expanduser()
        state = folder if folder.name == ".sikstack" else folder / ".sikstack"
    else:
        here = Path.cwd()
        for d in (here, *here.parents):
            if (d / ".sikstack").is_dir():
                state = d / ".sikstack"
                break
    if state is None:
        return None
    try:
        text = (state / "config.toml").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    table, found = None, {}
    for line in text.splitlines():
        bare = line.strip()
        if bare.startswith("["):
            table = re.sub(r"\s*#.*$", "", bare).strip("[] ")
            continue
        m = re.fullmatch(r'([A-Za-z0-9_-]+)\s*=\s*"((?:[^"\\]|\\.)*)"\s*(?:#.*)?', bare) if table == "cloud" else None
        if m:
            try:
                found[m.group(1)] = json.loads('"' + m.group(2) + '"')
            except ValueError:
                pass
    return found if ("server" in found or "project_id" in found) else None


def linked_org(server: str):
    """The org the current checkout is linked to (`[cloud] org_id`) when its link is to `server`, else None."""
    link = checkout_link()
    if not link or not link.get("org_id"):
        return None
    if apex(str(link.get("server") or "").rstrip("/")) != server:
        return None
    return str(link["org_id"])


def _org_named(entry: dict, want: str) -> bool:
    """Whether `entry` is the org `want` names: its id, or its name in any case."""
    return _org_slot(entry) == want or str(entry.get("org_name") or "").casefold() == want.casefold()


def pick_entry(keys: dict, server: str, org_flag=None, quiet: bool = False):
    """(entry, why) of the saved key a verb uses for `server`: the org `--org` names (an id or a name), else the org the
    checkout is linked to, else the newest saved; (None, "") when none is saved. An explicit choice wins over the
    implicit one, so a verb never writes to an org other than the one named. A `--org` that matches no saved key is
    refused (it is a choice, never guessed past, and never the linked org's key in its place); a linked org with no
    key saved here is said in a note, naming the org used (`quiet`: no note, when another key is sent anyway)."""
    entries = server_entries(keys, server)
    if not entries:
        return None, ""
    if org_flag:
        want = org_flag.strip()
        for entry in entries:
            if _org_named(entry, want):
                return entry, "--org"
        saved = ", ".join(_org_label(e) for e in entries)
        raise SystemExit(f"{PROG}: no Library key for the org {want} is saved here for {server} (saved: {saved}): run "
                         f"{LOGIN} and pick that org on the connect page")
    linked = linked_org(server)
    if linked:
        for entry in entries:
            if _org_slot(entry) == linked:
                return entry, "this checkout's org"
        if not quiet:
            note(f"no Library key for this checkout's org ({linked}) is saved here for {server}: using "
                 f"{_org_label(entries[0])}; run {LOGIN} and pick this checkout's org to publish there")
        return entries[0], "the newest saved (none for this checkout's org)"
    return entries[0], "the newest saved"


def _settle_import(server: str, how: str) -> None:
    marks = _read_object(import_file())
    if server not in marks:
        marks[server] = {"how": how, "at": wf_setup._now()}
        _write_object(import_file(), marks)


def _knowledge_for(server: str):
    """What the import would copy for `server`, read only: (token, email, project) from the knowledge CLI's config, or
    None when its import is settled, the old file is absent or unreadable, or it holds no key for that server."""
    old = knowledge_file()
    if not old.is_file():
        return None
    marks = _read_object(import_file())
    if server in marks:
        return None
    try:
        cfg = json.loads(old.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    api = cfg.get("api") if isinstance(cfg, dict) and isinstance(cfg.get("api"), dict) else {}
    auth = cfg.get("auth") if isinstance(cfg, dict) and isinstance(cfg.get("auth"), dict) else {}
    token = api.get("token")
    base = api.get("base_url") if isinstance(api.get("base_url"), str) and api.get("base_url").strip() else DEFAULT_SERVER
    if not isinstance(token, str) or not_a_key(token.strip()) or apex(base.strip().rstrip("/")) != server:
        return None
    email = auth.get("email") if isinstance(auth.get("email"), str) else None
    project = api.get("project").strip() if isinstance(api.get("project"), str) and api.get("project").strip() else None
    return token.strip(), email, project


def import_knowledge(server: str, keys: dict):
    """The knowledge CLI's key for `server`, copied once into the key file with its email and `api.project` (one note;
    the old file is only read), or None: when a key is saved here for it, its import is settled, or the old config
    holds no key for it."""
    if saved_entry(keys, server) is not None:
        return None
    found = _knowledge_for(server)
    if found is None:
        return None
    token, email, project = found
    old = knowledge_file()
    path = save_key(server, token, email=email, project=project, imported_from=str(old))
    _settle_import(server, "imported")
    kept = f"; its project {project} (api.project) stays the default project outside a git repo" if project else ""
    note(f"imported the knowledge CLI's Library key for {server} from {old} into {path} (once; the old file is "
         f"unchanged){kept}")
    return read_keys().get(server)
