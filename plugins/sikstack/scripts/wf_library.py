"""`sikstack library`: the Library from this machine, in any folder, with or without a workspace. It runs before the
finder (workflow.py dispatches it like `setup`), so it imports no workspace module: only wf_setup (the install id, the
data folder, the User-Agent, the edge-block reading) and wf_net (the stall-bounded transport cloud mode rides, and the
connect page's device sign-in).

The credential: one Library key per machine, server and org, an org-level `full` `vk_` key, kept in
`$XDG_CONFIG_HOME/sikstack/library-keys.json` as `{<server>: {"orgs": {<org_id>: {key, org_id, org_name, email,
saved_at, web?}}, ...the newest entry's fields}}` (a pasted key, whose org is not known here, under ""; the newest
mirrored at the top so an older engine still reads one key; an old `{<server>: entry}` file reads as that one key and
is rewritten in this shape only by the next save), the folder 0700, the file 0600 from its first byte, written whole or
not at all, never printed and never on argv. A verb uses the key of the org `--org` names, else the org the current
checkout is linked to (`[cloud] org_id`), else the newest saved, and says which when more than one is saved: it never
writes to an org other than the one named (a `--org` that matches no saved key is refused).

- `login` (and `init`, its alias): the connect page with the `library` kind; the org picked there gets its key beside
  the other orgs' saved here. The start sends the machine's name as
  `repo`; the code and the page are printed, then the page is polled, at most `--wait` seconds a run (exit 3: run it
  again, the same code goes on; the pending code is kept per machine and server in `<data-dir>/sign-in/`). `--release`
  starts with `release: true`. `--paste-key` reads a key made on the web (a prompt, or one stdin line when stdin is no
  terminal), checks it with one Library read, and keeps it only when that read answers 200.
- `signup`: the web's sign-up page, which goes on to the connect page of a code started first; then as `login`.
- `logout`: forgets this server's keys here, or `--org`'s only (other servers' stay); a key itself is revoked on the
  web's Keys page (Org API keys), where a member revokes a key they made and an owner any key.
- `whoami`: the stored identity and a live check (one Library read). `config`: the resolved server and key, each with
  where it came from, the key only as its shape. Both list every saved org's key when more than one is saved. `guide`: the agent-readable contract.

The server: `--server`, else SIKSTACK_SERVER, else KB_API_BASE_URL (the knowledge CLI's name, with one note), else the
server of the newest key saved here, else the server `/sikstack:setup` registered with (`registration.json` in the
plugin's data folder: link's wf_setup.machine_server order, SIKSTACK_SERVER then that file then the default), else
https://sikstack.com; an old hosted host reads as the apex, and it is https:// only (plain http:// to a local host).
The key: SIKSTACK_LIBRARY_KEY (with one note when it displaces a different key saved for the server), else
KB_API_TOKEN (the old name; its note naming the new one only in `config` and `whoami`, where the key's source shows),
else the key file. An environment key's org is known only when it is a key saved here (that entry's); beside it, a
`--org` naming another org is refused. A refusal of an environment key names that variable and the key's tail, never a
saved org's. A machine the knowledge CLI signed in has its key
imported once: with no key saved for the server and `$XDG_CONFIG_HOME/knowledge-kb/config.json` holding `api.token`
for that server, the first command that needs a key copies it into the key file with one note, and never writes the
old file; its `api.project` (the old CLI's `init --project`) goes with it, as the default project outside a git repo
(`stored_project`). `library-import.json` beside the
key file records the servers whose import is settled (imported, or forgotten by logout), so a forgotten key never
comes back from the old file.

The verbs that read and write the Library (`save`, `check`, `search`, `list`, `read`, `share`, `projects`, `usage`)
are wf_library_verbs.py's, registered in `build_library_parser` on `require_credential()` and `library_call()`. The
machine side (the errors, the server rules, the key file and the knowledge CLI's import) is wf_library_core.py's."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import sys
from urllib.parse import quote, urlencode, urlparse

import wf_net
import wf_setup

from wf_library_core import (
    Answer, Credential, DEFAULT_SERVER, forget_key, import_knowledge, KEY_ENV, key_file, key_shape, KEYS_PAGE,
    _knowledge_for, LibraryUnreachable, linked_org, LOGIN, not_a_key, note, OLD_KEY_ENV, OLD_SERVER_ENV, _org_label,
    _org_named, _org_slot, pick_entry, PROBE, PROG, read_keys, save_key, saved_entry, SCOPE_403, server_check,
    server_entries, SERVER_ENV,
)


def stored_project(flag=None, data_dir=None) -> str:
    """The project the knowledge CLI's `init --project` configured (`api.project`), for the server a command resolves
    to: kept with that server's imported key, or read from the old config while its import is still to come; "" when
    none (a key saved by `login` carries none). The knowledge CLI's default project outside a git repo, before
    `default`. It says nothing and changes nothing: a problem here is the credential's, which reports it next."""
    import contextlib
    import io
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            server, _source = resolve_server(flag, data_dir)
            entry = saved_entry(read_keys(), server)
            if entry is not None:
                project = entry.get("project")
                return project.strip() if isinstance(project, str) else ""
            found = _knowledge_for(server)
    except SystemExit:
        return ""
    return (found[2] or "") if found else ""


# ---------------------------------------------------------------------------
# The server and the key a command uses.

def registered_server(data_dir=None):
    """(server, where it came from) for the server `/sikstack:setup` registered this machine with: `registration.json`
    in the plugin's data folder (`--data-dir`, else $CLAUDE_PLUGIN_DATA, else Claude Code's own), the file
    wf_setup.machine_server reads for link; None when it names none."""
    path = wf_setup.data_folder(data_dir, PROG) / wf_setup.REGISTRATION_FILE
    reg = wf_setup._read_json(path) or {}
    raw = reg.get("server")
    if not isinstance(raw, str) or not raw.strip():
        return None
    source = f"registered by setup in {path}"
    return server_check(raw, source), source


def resolve_server(flag=None, data_dir=None) -> tuple:
    """(server, where it came from): --server, SIKSTACK_SERVER, KB_API_BASE_URL, the newest saved key's server, the
    server setup registered with, the default."""
    if flag:
        return server_check(flag, "--server"), "--server"
    env = (os.environ.get(SERVER_ENV) or "").strip()
    if env:
        return server_check(env, SERVER_ENV), SERVER_ENV
    old = (os.environ.get(OLD_SERVER_ENV) or "").strip()
    if old:
        note(f"{OLD_SERVER_ENV} is the knowledge CLI's name: read because {SERVER_ENV} is not set; set {SERVER_ENV} "
             "instead")
        return server_check(old, OLD_SERVER_ENV), OLD_SERVER_ENV
    keys = read_keys()
    saved = [(str(e.get("saved_at") or ""), s) for s, e in keys.items() if saved_entry(keys, s) is not None]
    if saved:
        return server_check(max(saved)[1], f"saved in {key_file()}"), f"saved in {key_file()}"
    registered = registered_server(data_dir)
    if registered is not None:
        return registered
    return DEFAULT_SERVER, "default"


def credential(flag=None, imports: bool = True, data_dir=None, old_note: bool = False, org=None):
    """The server and key a command uses, or None for the key when there is none: (server, source, Credential|None).
    With `imports`, the knowledge CLI's key is imported first when the server has none saved here. `old_note`: the
    note naming KB_API_TOKEN's new name, printed only by the verbs that show where the key came from (config, whoami),
    so a run of other verbs never repeats it. Of the keys saved for the server, `pick_entry`'s (`org`, else this
    checkout's org, else the newest); the Credential's `why` says which rule picked it. An environment key's Credential
    carries the saved entry that holds that same key (its org, then known), else none: a saved entry's org is never
    named for a key it does not hold. `org` beside an environment key that is not that org's saved key is refused."""
    server, source = resolve_server(flag, data_dir)
    keys = read_keys()
    if imports:
        imported = import_knowledge(server, keys)
        if imported is not None:
            keys = read_keys()
    env = (os.environ.get(KEY_ENV) or "").strip()
    old = (os.environ.get(OLD_KEY_ENV) or "").strip()
    if env or old:
        name, value = (KEY_ENV, env) if env else (OLD_KEY_ENV, old)
        entry, _why = pick_entry(keys, server, quiet=True)
        holder = next((e for e in server_entries(keys, server) if e["key"].strip() == value), None)
        if org and not (holder is not None and _org_named(holder, org.strip())):
            raise SystemExit(f"{PROG}: --org {org.strip()} picks a key saved here, but {name} is set and is used over "
                             f"every saved key ({key_shape(value)}, not that org's saved key): unset {name} to use "
                             f"--org's, or drop --org to use {name}")
        if env and entry is not None and entry["key"].strip() != env:
            note(f"{KEY_ENV} is used over the key saved here for {server} ({key_shape(entry['key'].strip())}); unset "
                 "it to use the saved key")
        if old and not env and old_note:
            displaced = f" (over the key saved here, {key_shape(entry['key'])})" if entry and entry["key"].strip() != old else ""
            note(f"{OLD_KEY_ENV} is the knowledge CLI's name: read because {KEY_ENV} is not set{displaced}; set "
                 f"{KEY_ENV} instead, or unset it to use the key saved here")
        return server, source, Credential(server, source, value, name, holder)
    entry, why = pick_entry(keys, server, org)
    if entry is not None:
        how = "the knowledge CLI's config, imported" if entry.get("imported_from") else "file"
        cred = Credential(server, source, entry["key"].strip(), f"{how} ({key_file()})", entry)
        cred.why, cred.saved = why, len(server_entries(keys, server))
        return server, source, cred
    return server, source, None


def require_credential(args, verb: str, old_note: bool = False) -> Credential:
    """The credential, or SystemExit with the line naming `sikstack library login`. With more than one key saved for
    the server, one note names the org whose key it is and why (whoami prints it instead)."""
    server, _source, cred = credential(getattr(args, "server", None), data_dir=getattr(args, "data_dir", None),
                                       old_note=old_note, org=getattr(args, "org", None))
    if cred is None:
        raise SystemExit(f"{PROG} {verb}: no Library key for {server} on this machine: run {LOGIN} (or set {KEY_ENV})")
    if cred.saved > 1 and verb != "whoami":
        hint = "" if cred.why == "--org" else "; --org picks another"
        note(f"{cred.saved} Library keys are saved here for {server}: using {_org_label(cred.entry)}'s ({cred.why}{hint})")
    return cred


# ---------------------------------------------------------------------------
# The transport: one request over wf_net's wire, never a redirect followed.

def _marked(handlers: list, state: dict) -> list:
    """wf_net's handlers, each noting in `state["ready"]` that the connection's set-up finished (the TCP connect, a
    proxy's tunnel, the TLS handshake): from then on bytes of the request may have left."""
    out = []
    for handler in handlers:
        class Marked(type(handler)):
            def do_open(self, http_class, req, **kw):
                class Ready(http_class):
                    def send(self, data):
                        if self.sock is None and self.auto_open:
                            self.connect()
                        state["ready"] = True
                        return super().send(data)
                return super().do_open(Ready, req, **kw)
        out.append(Marked())
    return out


def _why(exc: BaseException, wire, key: str) -> str:
    """One short line naming a failure, never the key."""
    import http.client
    import socket
    reason = getattr(exc, "reason", None)
    if isinstance(exc, wf_net._CloudStall) or isinstance(reason, wf_net._CloudStall):
        return str(exc if isinstance(exc, wf_net._CloudStall) else reason)
    if isinstance(exc, socket.timeout) or isinstance(reason, socket.timeout):
        return wire.timed_out()
    text = str(reason) if reason else str(exc)
    name = exc.__class__.__name__
    if isinstance(exc, http.client.HTTPException) and name not in text:
        text = f"{name}: {text}" if text.strip() else name
    if key:
        for form in (key, repr(key)[1:-1]):
            text = text.replace(form, "<key>")
    return (text.splitlines() or [""])[0][:200] or name


def library_call(cred: Credential, method: str, path: str, body=None, params=None, data=None,
                 content_type: str = "application/json") -> Answer:
    """One request to `<server><path>` with the Library key as the Bearer. A dict or list `body` is sent as JSON;
    `data` as bytes under `content_type`; `params` as the query. An HTTP status whose body is read whole is an
    Answer (a 3xx too: never followed, the key stays with its server); every other failure raises
    LibraryUnreachable, whose `sent` says whether the connection was set up."""
    import urllib.error
    import urllib.request

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    headers = {"Authorization": "Bearer " + cred.key, "Accept": "application/json",
               "User-Agent": wf_setup.user_agent()}
    if body is not None:
        data, content_type = json.dumps(body, ensure_ascii=False).encode("utf-8"), "application/json"
    if data is not None:
        headers["Content-Type"] = content_type
    url = cred.server + path + (("&" if "?" in path else "?") + urlencode(params, doseq=True) if params else "")
    wire, state = wf_net._CloudWire(), {"ready": False}
    handlers = [NoRedirect()] + _marked(wf_net._cloud_handlers(wire), state) + \
        ([urllib.request.ProxyHandler({})] if cred.local() else [])
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:  # no timeout: every wait is a wf_net._CloudSocket step, or the connect's wire-bounded wait
        with urllib.request.build_opener(*handlers).open(request) as resp:
            return Answer(resp.status, resp.read(), resp.headers.get("Content-Type") or "")
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read() or b""
        except Exception as err:  # noqa: BLE001 - the error answer was not read whole
            raise LibraryUnreachable(_why(err, wire, cred.key), sent=True)
        hdrs = exc.headers
        return Answer(exc.code, raw, (hdrs.get("Content-Type") if hdrs else "") or "",
                      (hdrs.get("Location") if hdrs else "") or "")
    except Exception as exc:  # noqa: BLE001 - URLError, OSError, http.client.HTTPException, ValueError, ...
        raise LibraryUnreachable(_why(exc, wire, cred.key), sent=state["ready"])


def refusal(cred: Credential, answer: Answer) -> str:
    """The line for an answer that is not a 2xx: an edge block, a move (named, never followed), the key refused, or the
    server's own words with their status; never the key."""
    blocked = wf_setup.block_line(answer.status, answer.raw, answer.content_type, cred.key)
    if blocked:
        line = f"the request to {cred.server} was {blocked}, by something in front of it"
    elif 300 <= answer.status < 400:
        moved = urlparse(answer.location)
        where = f"{moved.scheme}://{moved.netloc}" if moved.scheme and moved.netloc else (answer.location or "nowhere named")
        line = (f"{cred.server} answered HTTP {answer.status}, moving the request to {where}: it is never followed (the "
                f"key stays with {cred.server}); if sikstack moved, set {SERVER_ENV} to the new address")
    elif answer.status == 403 and not SCOPE_403.search(answer.detail()):
        # The key works; the org's rule refuses this act (making an item Public is an owner's: a member's key, or one
        # whose maker is no longer an owner, gets this). Signing in again would not change it.
        said = answer.detail() or "refused"
        whose = f" in {_org_label(cred.entry)}" if cred.entry.get("org_id") or cred.entry.get("org_name") else ""
        line = f"sikstack refused this (HTTP 403: {said}): the Library key works, but its maker may not do this{whose}"
        if "owner" in said.lower():
            line += ("; making an item public is an org owner's act (members and link are any member's), so signing "
                     "in again does not change it: ask an owner of the org")
    elif answer.status in (401, 403):
        # The key named is the key sent: an environment key by its variable (and a saved entry's org only when that
        # entry holds this very key); the linked checkout's workspace key is named only when the refused key is a 401
        # on a key of this checkout's own org (a removal from that org revokes both).
        said = answer.detail() or f"HTTP {answer.status}"
        whose = f", {_org_label(cred.entry)}'s" if cred.entry.get("org_id") or cred.entry.get("org_name") else ""
        line = (f"the Library key for {cred.server}{whose} ({cred.shape()}, from {cred.key_source}) does not work (HTTP "
                f"{answer.status}: {said})")
        if answer.status == 401:
            line += ": it was refused, so it was revoked or its account was removed from the org"
        if cred.key_source in (KEY_ENV, OLD_KEY_ENV):
            line += (f"; set {cred.key_source} to a working key, or unset {cred.key_source} to use a key saved here "
                     f"({LOGIN} saves one)")
        else:
            line += f"; run {LOGIN} to sign in again"
            org = cred.entry.get("org_id")
            if answer.status == 401 and org and str(org) == linked_org(cred.server):
                line += (" (this linked checkout's workspace key likely went with it: `sikstack link` gets a new one "
                         "through the connect page, or `sikstack unlink --from-disk` goes back to local mode with the "
                         "disk as it is)")
    else:
        line = f"sikstack answered HTTP {answer.status}" + (f": {answer.detail()}" if answer.detail() else "")
    return line.replace(cred.key, "<key>") if cred.key else line


def unreachable(cred: Credential, exc: LibraryUnreachable) -> str:
    return f"sikstack is not reachable at {cred.server} ({exc})"


def probe(cred: Credential) -> Answer:
    """The one Library read that checks a key."""
    return library_call(cred, "GET", PROBE)


# ---------------------------------------------------------------------------
# The verbs.

def machine_name() -> str:
    import platform
    name = platform.node().split(".")[0] or "machine"
    return re.sub(r"[^A-Za-z0-9._-]+", "-", name)[:64] or "machine"


def _pending(data_dir: Path, server: str) -> Path:
    """A started Library sign-in's file: per machine (the data folder) and server, never per checkout."""
    digest = hashlib.sha256(server.encode("utf-8")).hexdigest()[:16]
    return data_dir / wf_net.SIGNIN_DIR / f"library-{digest}.json"


def _read_pasted() -> str:
    prompt = (f"Paste a Library key (an org key from the web's Keys page; it is not shown) for {PROG} login:")
    if sys.stdin is not None and sys.stdin.isatty():
        import getpass
        key = getpass.getpass(prompt + " ")
    else:
        print(prompt, file=sys.stderr)
        sys.stderr.flush()
        key = sys.stdin.readline() if sys.stdin is not None else ""
    key = key.strip()
    if not key:
        raise SystemExit(f"{PROG} login: no key was given: nothing was saved")
    if not_a_key(key):
        raise SystemExit(f"{PROG} login: that is not a key (it holds spaces or control characters): nothing was saved")
    return key


def cmd_login(args: argparse.Namespace, signup: bool = False) -> int:
    verb = "signup" if signup else ("init" if getattr(args, "verb", "") == "init" else "login")
    prog = f"{PROG} {verb}"
    server, _source = resolve_server(args.server, args.data_dir)
    if args.paste_key:
        cred = Credential(server, _source, _read_pasted(), "pasted")
        try:
            answer = probe(cred)
        except LibraryUnreachable as exc:
            raise SystemExit(f"{prog}: {unreachable(cred, exc)}: nothing was saved")
        if answer.status != 200:
            blocked = wf_setup.block_line(answer.status, answer.raw, answer.content_type, cred.key)
            if answer.status in (401, 403) and not blocked:
                line = (f"{prog}: sikstack refused this key (HTTP {answer.status}: {answer.detail() or 'refused'}): "
                        "nothing was saved; make an org key on the web's Keys page, or run "
                        f"{LOGIN} without --paste-key")
            else:
                line = f"{prog}: {refusal(cred, answer)}: nothing was saved"
            raise SystemExit(line.replace(cred.key, "<key>"))
        path = save_key(server, cred.key)
        others = len(server_entries(read_keys(), server)) - 1
        beside = f"; the {others} org key(s) saved here by the connect page stay" if others > 0 else ""
        print(f"signed in to the Library at {server} with the pasted key (kept in {path}, never printed{beside})")
        return 0
    data_dir = wf_setup.data_folder(args.data_dir, prog)

    def approved(answer, _project, key):
        web = urlparse(str(answer.get("web_url") or ""))
        path = save_key(server, key, org_id=answer.get("org_id"), org_name=answer.get("org_name"),
                        email=answer.get("email"),
                        web=f"{web.scheme}://{web.netloc}" if web.scheme and web.netloc else None)
        others = len(server_entries(read_keys(), server)) - 1
        beside = f"; the {others} other org key(s) saved here stay" if others > 0 else ""
        print(f"signed in to the Library of {answer.get('org_name') or 'your org'} as {answer.get('email') or 'you'} "
              f"at {server} (the key is kept in {path}, never printed{beside})")
        return 0

    def sign_up_first(url: str):
        page = urlparse(url)
        if not page.scheme or not page.netloc:
            return None
        target = page.path + (f"?{page.query}" if page.query else "")
        return "sign-up page", f"{page.scheme}://{page.netloc}/signup?next={quote(target, safe='')}"

    again = f"{PROG} {verb}" + (f" --server {shlex.quote(args.server)}" if args.server else "")
    return wf_net.cloud_device_sign_in(args, prog, server, data_dir, _pending(data_dir, server), machine_name(),
                                       again, again, "sign this machine in to the Library", approved,
                                       kind="library", page=sign_up_first if signup else None)


def cmd_signup(args: argparse.Namespace) -> int:
    return cmd_login(args, signup=True)


def cmd_logout(args: argparse.Namespace) -> int:
    server, _source = resolve_server(args.server, args.data_dir)
    org = None
    if getattr(args, "org", None):
        want = args.org.strip()
        match = [e for e in server_entries(read_keys(), server)
                 if _org_slot(e) == want or str(e.get("org_name") or "").casefold() == want.casefold()]
        if not match:
            print(f"no Library key for the org {want} was kept here for {server}: nothing to forget")
            return 0
        org = _org_slot(match[0])
    gone = forget_key(server, org)
    web = next((e.get("web") for e in gone if e.get("web")), None)
    keys_page = f"{web or server}{KEYS_PAGE}"
    if not gone:
        print(f"no Library key was kept here for {server}: nothing to forget")
    else:
        which = ", ".join(_org_label(e) for e in gone)
        left = len(server_entries(read_keys(), server))
        stay = f"; the {left} other org key(s) saved here stay" if left else ""
        print(f"signed out of the Library at {server} ({which}): forgotten on this machine ({key_file()}){stay}; a key "
              f"still works until it is revoked on the web's Keys page ({keys_page}, Org API keys), where a member "
              "revokes a key they made and an owner any key")
    for name in (KEY_ENV, OLD_KEY_ENV):
        if (os.environ.get(name) or "").strip():
            print(f"{name} is still set in this shell, and a command here still uses it: unset it to sign out fully")
    return 0


def cmd_whoami(args: argparse.Namespace) -> int:
    cred = require_credential(args, "whoami", old_note=True)
    entry = cred.entry  # an environment key's only when a saved entry holds that same key
    print(f"server: {cred.server}")
    print(f"email: {entry.get('email') or 'unknown'}")
    print(f"org: {entry.get('org_name') or 'unknown'}" + (f" ({entry['org_id']})" if entry.get("org_id") else ""))
    print(f"key: {cred.shape()} (from {cred.key_source})")
    _list_saved(cred.server, cred if cred.key_source not in (KEY_ENV, OLD_KEY_ENV) else None)
    sys.stdout.flush()
    try:
        answer = probe(cred)
    except LibraryUnreachable as exc:
        raise SystemExit(f"{PROG} whoami: {unreachable(cred, exc)}: the key was not checked")
    if answer.status != 200:
        raise SystemExit(f"{PROG} whoami: {refusal(cred, answer)}")
    print("live: the key works (a Library read answered)")
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    server, source, cred = credential(args.server, data_dir=args.data_dir, old_note=True, org=args.org)
    print(f"server: {server} (from {source})")
    if cred is None:
        print(f"key: none (run {LOGIN}, or set {KEY_ENV})")
    else:
        print(f"key: {cred.shape()} (from {cred.key_source})")
    _list_saved(server, cred if cred is not None and cred.key_source not in (KEY_ENV, OLD_KEY_ENV) else None)
    print(f"key file: {key_file()}")
    return 0 if cred is not None else 1


def _list_saved(server: str, used) -> None:
    """One `saved:` line per Library key saved here for `server` (its org, shape and date; `used` marks the one the
    verbs pick, with why), when more than one is saved or the one picked says why."""
    entries = server_entries(read_keys(), server)
    if len(entries) < 2:
        return
    for entry in entries:
        mark = f" (used: {used.why})" if used is not None and used.entry.get("key") == entry.get("key") else ""
        print(f"saved: {_org_label(entry)} {key_shape(str(entry.get('key')).strip())} {entry.get('saved_at') or ''}"
              f"{mark}".rstrip())


def cmd_guide(_args: argparse.Namespace) -> int:
    from wf_library_guide import GUIDE
    print(GUIDE)
    return 0


# ---------------------------------------------------------------------------
# The parser. A verb registers with verb(): it gets --server and --data-dir, and its func takes the args.

class _Parser(argparse.ArgumentParser):
    """argparse, whose usage errors never echo a key typed on the command line (a key is read at a prompt only)."""

    def error(self, message):
        super().error(re.sub(r"vk_\S+", "<key>", message))


def _common() -> argparse.ArgumentParser:
    common = _Parser(add_help=False)
    common.add_argument("--server", default=None,
                        help=f"the sikstack server (default: ${SERVER_ENV}, else ${OLD_SERVER_ENV}, else the server of "
                             "the newest key saved here, else the one /sikstack:setup registered with, else "
                             f"{DEFAULT_SERVER}); https:// only, http:// to localhost")
    common.add_argument("--data-dir", default=None, dest="data_dir",
                        help="the plugin's data folder (default: $CLAUDE_PLUGIN_DATA, else "
                             "${CLAUDE_CONFIG_DIR:-~/.claude}/plugins/data/sikstack-sikstack): the install id, the "
                             "server setup registered with, and a pending sign-in")
    return common


def _login_args(p) -> None:
    p.add_argument("--paste-key", action="store_true", dest="paste_key",
                   help="read a key made on the web's Keys page at a prompt (one stdin line when stdin is not a "
                        "terminal), never on the command line; it is checked with one Library read before it is kept")
    p.add_argument("--no-browser", action="store_true", dest="no_browser", help="print the page's address without opening it")
    p.add_argument("--wait", type=int, default=wf_net.SIGNIN_WAIT,
                   help=f"seconds to wait in this run (default {wf_net.SIGNIN_WAIT}); exit 3 while the code is "
                        "pending: run it again to go on with the same code")
    p.add_argument("--release", action="store_true", dest="release",
                   help="first release this install from the account that claimed it (a wrong account), then go on: "
                        "always a new code")


def build_library_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog=PROG, description="The Library from this machine, in any folder: one sign-in per machine (an org key kept "
        f"in {key_file()}, never printed), then the Library's verbs. Run `{PROG} guide` for the agent-readable contract.")
    sub = parser.add_subparsers(dest="verb", required=True, metavar="<verb>")
    common = _common()

    def verb(name: str, help: str, func):
        p = sub.add_parser(name, help=help, description=help, parents=[common])
        p.set_defaults(func=func)
        if name not in ("login", "init", "signup", "guide"):
            p.add_argument("--org", default=None, metavar="ORG",
                           help="the org whose saved Library key to use (its id or name), over the org a linked "
                                "checkout is linked to; with none named, a linked checkout's own org's key, else the "
                                "newest saved")
        return p

    login_help = ("Sign this machine in to the Library through the connect page: it prints a short code and the "
                  "page (and opens it, unless --no-browser), then waits while you confirm the code there, at most "
                  "--wait seconds a run (exit 3: run it again to go on with the same code). On approval the org key "
                  "is kept with your email and the org's name, beside the keys of other orgs saved here (signing in to the "
                  "same org again replaces its key). --paste-key keeps a key made on the web instead. Any member of an "
                  "org signs a machine in to it")
    _login_args(verb("login", login_help, cmd_login))
    _login_args(verb("init", "login under the knowledge CLI's name: the same flags and the same sign-in", cmd_login))
    _login_args(verb("signup", "Make an account first: prints (and opens, unless --no-browser) the web's sign-up page, "
                     "which goes on to the connect page, then signs this machine in as login does", cmd_signup))
    verb("logout", "Forget this server's Library keys on this machine, or with --org only that org's (other servers' "
         "keys stay); a key itself is revoked on the web's Keys page, where a member revokes a key they made",
         cmd_logout)
    verb("whoami", "The server, email and org this machine is signed in as (the saved key the verbs use here, and "
         "every saved org's when more than one is saved), and a live check of the key (one Library read); exit 1 "
         "when the key no longer works or there is none", cmd_whoami)
    verb("config", "The resolved server and key, each with where it came from (the key only as its shape, never its "
         "value), and every saved org's key when more than one is saved; exit 1 with no key", cmd_config)
    verb("guide", "Print the agent-readable contract of sikstack library", cmd_guide)
    import wf_library_verbs  # the Library's nine verbs, on this module's credential and transport
    wf_library_verbs.register_verbs(verb)
    return parser


def library_main(argv: list) -> int:
    args = build_library_parser().parse_args(argv)
    return int(args.func(args) or 0)
