"""The engine's network transport, which needs no workspace: the stall-bounded request wire (_CloudWire, _CloudSocket,
_cloud_connect, _cloud_handlers) and the connect page's device sign-in (cloud_device_sign_in), moved as they are from
wf_cloud.py, so that a command that runs in any folder (`sikstack library`) rides the transport cloud mode rides. It
imports no workspace module (wf_store, or one that imports it): only wf_setup, inside the sign-in. wf_cloud imports
these names back."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path


def _json_file(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


read_json = _json_file  # wf_model.read_json's twin (this module may not import wf_store); bound, so no def is defined twice


# A request fails when it stalls, never while its bytes still move: no byte for CLOUD_TIMEOUT seconds, or fewer than
# CLOUD_FLOOR bytes in a CLOUD_TIMEOUT window (a peer dripping its answer: about 100 B/s, far below any real link). While
# the connection is set up only the peer's bytes count toward the floor: this checkout's own (a CONNECT line, a
# ClientHello of about 200 B to over 1,500 B by the TLS library) prove nothing about the path. Every
# wait of a request is a wait on its TCP socket (_CloudSocket): the connect, a proxy's CONNECT tunnel, the TLS handshake
# (TLS runs over memory buffers, so its bytes are counted as they cross the socket, never a record or a send at a time),
# each send and each read. No such wait lasts over CLOUD_STEP (the connect, where nothing can move, waits once for what
# the wire allows); after each, progress is read at the socket (the bytes in and out, and this checkout's upload
# draining from the socket's queue). A transfer this machine sees moving always finishes; only the session hook keeps a
# wall-clock budget (CLOUD_HOOK_BUDGET), checked before every wait. A name lookup (getaddrinfo) has no bound.


def _cloud_time_scale():
    """Test-only, for the plugin's smoke suite: SIKSTACK_TEST_TIME_SCALE, a number s with 0 < s < 1, runs every wait
    below (CLOUD_TIMEOUT, CLOUD_STEP, CLOUD_HOOK_BUDGET) and wf_cloud's two lock waits on a clock s times as long; byte
    counts (CLOUD_FLOOR, the pieces, the batch limit) stay. Unset, or anything else (not a number, nan, inf, 0, 1, over
    1), is the shipped clock: every constant keeps its value and type, and every line its text."""
    try:
        scale = float(os.environ.get("SIKSTACK_TEST_TIME_SCALE", ""))
    except ValueError:
        return 1
    return scale if 0 < scale < 1 else 1  # nan and inf fail both comparisons


CLOUD_TIME_SCALE = _cloud_time_scale()  # 1 for every user: the one read of the variable


def _cloud_wait(seconds):
    return seconds if CLOUD_TIME_SCALE == 1 else seconds * CLOUD_TIME_SCALE


CLOUD_TIMEOUT = _cloud_wait(10)  # seconds a request waits for its next byte
CLOUD_FLOOR = 1024  # bytes a request must move in each CLOUD_TIMEOUT window
CLOUD_STEP = _cloud_wait(1.0)  # the longest single wait on the socket: then progress is read and the rules judge again
CLOUD_SEND_PIECE = 65536  # bytes offered to one send (the kernel takes what fits) or taken by one read
CLOUD_TLS_PIECE = 16384  # plaintext encrypted at a time (one TLS record), so an upload is never held twice in memory
# The session hook's whole cloud time: the lock wait and every request of its boundary, against the hook's 15 s
# timeout in settings.json; the interpreter's start, the disk scan and the resume card fit in the 6 s left.
CLOUD_HOOK_BUDGET = _cloud_wait(9.0)
# A design build's upload (design-publish's POST): the connect (with the TLS handshake) waits up to CLOUD_TIMEOUT;
# once connected, the upload waits up to this long with no byte moving, from sending the body through to the answer
# (_CloudWire.connected); every other request keeps CLOUD_TIMEOUT. A 28 MB body leaves this checkout before Cloudflare
# and the server are done with it, and the answer then comes after a silence that grows with the build (a 35 MB build
# stalled at 10 s every time, 0.27.0).
# Below Cloudflare's proxy read timeout (100 s on its plans for years, 125 s in its "Connection limits" page read
# 2026-12-09) and the sikstack edge's nginx proxy_read_timeout of 120 s: the client gives up before either edge cuts
# the answer off, so its own line is the one the user reads.
CLOUD_UPLOAD_IDLE = _cloud_wait(90)


class _CloudStall(Exception):
    """A request that stopped moving (or ran past the session hook's budget); its message is the one-line why.
    Raised only while the request waits for more bytes, so an answer already in hand is never turned into a stall."""


class _CloudWire:
    """One request's progress. `left(judge)` is called before every wait on the socket and says how long that wait may
    last; it raises _CloudStall when the request has stalled: the session hook's deadline passed, no byte moved for
    CLOUD_TIMEOUT seconds, or (when `judge`) a CLOUD_TIMEOUT window that moved fewer than CLOUD_FLOOR bytes. The floor
    is judged before every wait that follows movement, and at every step while the connection is set up (the connect, a
    proxy's tunnel, the TLS handshake: no server thinks there); a silent wait for the answer is the server thinking, and
    only the idle limit and the deadline judge it. During the set-up only the peer's bytes count toward the floor
    (`moved(n, floor=False)` for this checkout's own: they still reset the idle clock). The request's sending, and from
    the answer's first byte its reading, have floor windows apart. There is no timer: nothing can fire after the answer
    is read. `idle` (CLOUD_UPLOAD_IDLE for a design upload) is the idle limit once `connected`, from sending the body
    through to the answer; the connect (with a proxy's tunnel and the TLS handshake), every floor window and every
    request without one keep CLOUD_TIMEOUT. `asked` is set once the whole request has been handed to the socket: a
    connection lost or silent before it cannot have delivered the request, and one lost or silent after it (a timeout,
    a close, a reset) may have. An HTTP answer is read as before."""

    def __init__(self, deadline=None, idle=None) -> None:
        self.deadline = deadline  # time.monotonic() past which no wait starts (the session hook's budget), or None
        self.idle = idle  # this request's idle limit once connected, or None: CLOUD_TIMEOUT (read at each wait)
        self.connected = False  # the connect, a proxy's tunnel and the TLS handshake are done (_cloud_handlers)
        self.asked = False  # the whole request has been handed to the socket (_cloud_handlers, after endheaders)
        self.last = self.window = time.monotonic()
        self.count = 0
        self.sending = True  # until the answer's first byte
        self.by_deadline = False  # the last wait was cut short by the deadline (a socket timeout then names the budget)

    def limit(self) -> float:
        """The idle limit now: CLOUD_TIMEOUT, or this request's own `idle` once `connected`."""
        return self.idle if self.idle is not None and self.connected else CLOUD_TIMEOUT

    def answer(self) -> None:
        """The answer's first byte (over TLS its first decrypted byte): the answer's own floor window starts here."""
        if self.sending:
            self.sending, self.window, self.count = False, time.monotonic(), 0

    def moved(self, n: int, answer: bool = False, floor: bool = True) -> None:
        if not n or n <= 0:
            return
        if answer:
            self.answer()
        self.last = time.monotonic()
        if floor:
            self.count += n

    def left(self, judge: bool = True) -> float:
        now = time.monotonic()
        limit = self.limit()
        idle = limit - (now - self.last)
        hook = None if self.deadline is None else self.deadline - now
        if hook is not None and hook < 0.1:
            raise _CloudStall(f"the session hook's {CLOUD_HOOK_BUDGET:g} s for sikstack ran out")
        if idle <= 0:
            raise _CloudStall(f"no byte moved for {limit:g} s")
        if judge and now - self.window >= CLOUD_TIMEOUT:
            if self.count < CLOUD_FLOOR:
                raise _CloudStall(f"fewer than {CLOUD_FLOOR} bytes moved in {CLOUD_TIMEOUT:g} s")
            self.window, self.count = now, 0
        self.by_deadline = hook is not None and hook < idle
        return min(idle, hook) if hook is not None else idle

    def timed_out(self) -> str:
        """The line for a connect that timed out (the one wait that is not a _CloudSocket step)."""
        if self.by_deadline:
            return f"the session hook's {CLOUD_HOOK_BUDGET:g} s for sikstack ran out"
        return f"no byte moved for {self.limit():g} s"


def _cloud_unsent(sock):
    """Bytes queued on this socket that the peer has not taken yet (Linux SIOCOUTQ, macOS SO_NWRITE), or None. While
    an upload drains from the socket's buffer the request is still moving, though no send or read returns."""
    import socket
    try:
        if sys.platform.startswith("linux"):
            import fcntl
            import struct
            import termios
            return struct.unpack("i", fcntl.ioctl(sock.fileno(), termios.TIOCOUTQ, b"\0\0\0\0"))[0]
        if sys.platform == "darwin":
            return sock.getsockopt(socket.SOL_SOCKET, 0x1024)  # SO_NWRITE
    except (OSError, ValueError, AttributeError, ImportError):
        return None
    return None


class _CloudSocket:
    """A connection's TCP socket seen through the request's _CloudWire, from the moment it connects: a proxy's tunnel,
    the TLS handshake, every send and every read wait on it in steps of at most CLOUD_STEP. Before each step the wire
    says whether the request has stalled; after each, what moved is counted: the bytes sent or read, and the bytes of
    this checkout's upload that left the socket's queue meanwhile. Over TLS (`start_tls`) the encryption runs over
    memory buffers (ssl.MemoryBIO), so the TLS bytes cross this socket too and count as they move, never a whole record
    or a whole send piece at a time. While `setup`, this checkout's own bytes reset the idle clock but count nothing
    toward the floor: only the peer's do."""

    def __init__(self, sock, wire: _CloudWire) -> None:
        self._sock, self._wire = sock, wire
        self.setup = True  # the connection is being set up: the floor is judged at every step
        self.answers = False  # a read is the answer's (plain HTTP once set up); a tunnel's or TLS's raw reads are not
        self._tls = None  # (ssl.SSLObject, incoming MemoryBIO, outgoing MemoryBIO) once start_tls ran

    def __getattr__(self, name):
        return getattr(self._sock, name)

    def _wait(self, op, *args):
        """op(*args) on the TCP socket, in waits of at most CLOUD_STEP each judged by the wire first."""
        import socket
        judge = True
        while True:
            wait = min(self._wire.left(judge), CLOUD_STEP)
            queued = _cloud_unsent(self._sock)
            self._sock.settimeout(wait)
            try:
                return op(*args)
            except socket.timeout:
                now = _cloud_unsent(self._sock)
                drained = queued is not None and now is not None and now < queued
                if drained:  # the upload still draining from the socket is progress
                    self._wire.moved(queued - now, floor=not self.setup)
                judge = drained or self.setup

    def _send(self, data) -> None:
        view = memoryview(data).cast("B")
        while len(view):
            n = self._wait(self._sock.send, view[:CLOUD_SEND_PIECE])
            self._wire.moved(n, floor=not self.setup)
            view = view[n:]

    def _flush(self) -> None:
        out = self._tls[2].read()
        if out:
            self._send(out)

    def _tls_io(self, op, *args):
        """op(*args) on the TLS object: what it writes goes out on the socket, and what it waits for is read from it."""
        import ssl
        incoming = self._tls[1]
        while True:
            try:
                result = op(*args)
            except ssl.SSLWantReadError:
                self._flush()
                if incoming.eof:
                    raise ConnectionResetError("the TLS connection closed mid-record")
                data = self._wait(self._sock.recv, CLOUD_SEND_PIECE)
                self._wire.moved(len(data))
                if data:
                    incoming.write(data)
                else:
                    incoming.write_eof()
                continue
            self._flush()
            return result

    def start_tls(self, context, hostname: str) -> None:
        """The TLS handshake over this socket (the context's verification and hostname check, as wrap_socket's)."""
        import ssl
        incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
        self._tls = (context.wrap_bio(incoming, outgoing, server_hostname=hostname), incoming, outgoing)
        self._tls_io(self._tls[0].do_handshake)

    def sendall(self, data, flags=0) -> None:
        if self._tls is None:
            return self._send(data)
        view = memoryview(data).cast("B")
        while len(view):
            view = view[self._tls_io(self._tls[0].write, view[:CLOUD_TLS_PIECE]):]

    def recv_into(self, buf, nbytes=0, flags=0) -> int:
        import ssl
        if self._tls is None:
            n = self._wait(self._sock.recv_into, buf, nbytes)
            self._wire.moved(n, answer=self.answers)
            return n
        try:
            n = self._tls_io(self._tls[0].read, nbytes or len(buf), buf)
        except (ssl.SSLError, ConnectionResetError):
            if self._tls[1].eof:
                return 0  # the peer closed: an answer cut short is http.client's IncompleteRead, as with wrap_socket
            raise
        if n:
            self._wire.answer()
        return n

    def makefile(self, mode="r", buffering=None, **_):
        import io
        import socket
        self._sock._io_refs += 1  # as socket.makefile does: the socket stays open until the answer is read
        return io.BufferedReader(socket.SocketIO(self, "rb"))


def _cloud_connect(address, wire: _CloudWire, source_address=None):
    """socket.create_connection with each attempt's wait bounded by the wire. Nothing can move while a connect waits,
    so one wait of what the wire allows (the idle limit, the session hook's deadline) is the whole rule there."""
    import socket
    host, port = address
    err = None
    for family, kind, proto, _, addr in socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM):
        wait = wire.left()
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(wait)
            if source_address:
                sock.bind(source_address)
            sock.connect(addr)
            return sock
        except OSError as exc:
            err = exc
            sock.close()
    raise err if err is not None else OSError(f"no address for {host}")


def _cloud_handlers(wire: _CloudWire) -> list:
    """urllib's HTTP and HTTPS handlers, whose connections wait only on a _CloudSocket: http.client's own connect
    (the TCP connect, then a proxy's CONNECT tunnel) runs on a socket made through the wire, and HTTPS then runs its
    handshake and every TLS byte through that same socket (never wrap_socket's own waits). The wire is `connected`
    once that set-up is done, and `asked` once endheaders has handed the whole request (its headers and body) to the
    socket."""
    import http.client
    import urllib.request

    def counted(base):
        class Connection(base):
            def connect(self):
                self._create_connection = lambda address, timeout=None, source_address=None: \
                    _CloudSocket(_cloud_connect(address, wire, source_address), wire)
                http.client.HTTPConnection.connect(self)
                tls = isinstance(self, getattr(http.client, "HTTPSConnection", ()))
                if tls:
                    self.sock.start_tls(self._context, self._tunnel_host or self.host)
                self.sock.setup, self.sock.answers = False, not tls
                wire.connected = True

            def endheaders(self, *args, **kwargs):
                super().endheaders(*args, **kwargs)
                wire.asked = True
        return Connection

    out = []
    for name in ("HTTPHandler", "HTTPSHandler"):
        handler = getattr(urllib.request, name, None)  # HTTPSHandler is absent without ssl
        if handler is None:
            continue

        class Counted(handler):
            def do_open(self, http_class, req, **kw):
                return super().do_open(counted(http_class), req, **kw)
        out.append(Counted())
    return out


SIGNIN_WAIT = 540  # seconds one run waits for the connect page (under the Bash tool's 10-minute cap); run it again to go on
SIGNIN_DIR = "sign-in"  # <data dir>/sign-in/<this checkout's hash>.json: a started sign-in (code, url, poll token), 0600


def _signin_open(url: str) -> str:
    """Open the connect page in the user's browser (`open`, `xdg-open`); one line saying what happened."""
    import subprocess
    opener = "open" if sys.platform == "darwin" else ("xdg-open" if shutil.which("xdg-open") else None)
    if opener is None:
        return "open it in your browser"
    try:
        subprocess.run([opener, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=True)
        return "opened in your browser"
    except (OSError, subprocess.SubprocessError):
        return "open it in your browser"


def cloud_device_sign_in(args: argparse.Namespace, prog: str, server: str, data_dir: Path, pending: Path, repo: str,
                         rerun: str, restart: str, purpose: str, approved, project_id=None, kind: str = "link",
                         page=None) -> int:
    """The connect page, past its command's own refusals: start a code (or resume the one kept in `pending`), print
    the code and the connect page, poll until the page is answered, then hand the one-time key to
    `approved(answer, project, key)` and return what it returns: `link` links this checkout with it (or re-keys it),
    `library login` keeps it as this machine's Library key.
    The start sends the install id (made in `data_dir` when it has none: the server registers it), `kind` ("link", or
    "library" for `sikstack library login`, whose answer names an org and no project; the server's "design" stays for
    the retired design-link of older engines) and
    `project_id` (the project an address named, a linked checkout's own, or an old [design] table's: the page offers
    only that one; None: the page's pick). `repo` names a new
    project (for "library", the machine); `rerun` is the command that keeps waiting, `restart` the one that starts over,
    `purpose` what the key is for. `page(url)`, when given, names another page to open first, `(label, address)`
    (library signup: the web's sign-up, which goes on to the connect page). Exit 3: still waiting."""
    import wf_setup
    release = bool(getattr(args, "release", False))
    started = None
    if release:  # a release always starts a new code: a pending one could still claim for the old account
        pending.unlink(missing_ok=True)
    try:
        started = read_json(pending)
    except (OSError, ValueError):
        started = None
    fresh = isinstance(started, dict) and started.get("server") == server and \
        started.get("project_id") == project_id and started.get("kind", "link") == kind and \
        isinstance(started.get("poll_token"), str) and float(started.get("until") or 0) > time.time()
    if fresh:
        print(f"waiting for the connect page again (code {started['code']})")
    else:
        install = wf_setup.link_install(data_dir)
        body = {"install_id": install, "repo": repo, "plugin_version": wf_setup.plugin_version(), "kind": kind}
        if project_id is not None:
            body["project_id"] = project_id
        if release:
            body["release"] = True
        status, answer, blocked = wf_setup.post_json(server, "/api/installs/sign-in", body, wf_setup.SETUP_TIMEOUT)
        if blocked:
            raise SystemExit(f"{prog}: the request to {server} was {blocked}, by something in front of it: nothing was "
                             "written")
        if status != 200 or not isinstance(answer.get("code"), str) or not isinstance(answer.get("poll_token"), str):
            why = answer if status is None else (answer.get("detail") or f"HTTP {status}")
            raise SystemExit(f"{prog}: {server} did not start a connect code ({why}): nothing was written")
        if release:
            released = answer.get("released")
            if not isinstance(released, bool):
                raise SystemExit(f"{prog}: {server} does not support --release yet: nothing was released")
            print("released: this install no longer belongs to its previous account; the next Connect claims it"
                  if released else "release: this install was not connected to an account, so nothing was released")
        started = {"server": server, "code": answer["code"], "url": str(answer.get("url") or ""),
                   "poll_token": answer["poll_token"], "interval": max(1, int(answer.get("interval") or 5)),
                   "until": time.time() + int(answer.get("expires_in") or 900), "repo": repo, "kind": kind,
                   "project_id": project_id}
        wf_setup._write_json(pending, started)  # owner-only from its first byte: it holds the poll token
    print(f"code: {started['code']} (check that the page shows the same code)")
    first = page(started["url"]) if page is not None and started["url"] else None
    if first is not None:  # another page first, which goes on to the connect page by itself
        opened = "open it in your browser" if args.no_browser else _signin_open(first[1])
        print(f"{first[0]}: {first[1]} ({opened})")
        print(f"connect page: {started['url']} (it follows)")
    else:
        opened = "open it in your browser" if args.no_browser or not started["url"] else _signin_open(started["url"])
        print(f"connect page: {started['url']} ({opened})")
    sys.stdout.flush()
    interval, stop = int(started["interval"]), time.monotonic() + max(1, int(args.wait))
    while True:
        status, answer, blocked = wf_setup.post_json(server, "/api/installs/sign-in/poll",
                                                     {"poll_token": started["poll_token"]}, wf_setup.SETUP_TIMEOUT)
        if blocked:  # the pending code stays: the next run resumes it once the way through is open again
            raise SystemExit(f"{prog}: the request to {server} was {blocked}, by something in front of it: the code "
                             f"{started['code']} is kept; run {rerun} again to keep waiting")
        state = answer.get("status") if isinstance(answer, dict) else None
        if status == 429 or state == "slow_down":
            interval += 5
        elif status is None:
            pass  # the server did not answer this time: keep waiting while the code lives
        elif state in ("expired", "denied") or status == 404:
            pending.unlink(missing_ok=True)
            if state == "denied":
                raise SystemExit(f"{prog}: the code was declined on the connect page: nothing was written")
            raise SystemExit(f"{prog}: the code {started['code']} no longer works: run {restart} again "
                             "(nothing was written)")
        elif state == "approved":
            pending.unlink(missing_ok=True)
            key, project = answer.get("key"), answer.get("project_id")
            if not isinstance(key, str) or not key.strip() or (kind == "link" and not isinstance(project, str)):
                raise SystemExit(f"{prog}: the install is connected, but this run did not get its key (another run "
                                 f"collected it): run {restart} again to {purpose}")
            return approved(answer, project, key.strip())
        if float(started["until"]) <= time.time():
            pending.unlink(missing_ok=True)
            raise SystemExit(f"{prog}: the code {started['code']} expired: run {restart} again "
                             "(nothing was written)")
        if time.monotonic() + interval > stop:
            print(f"still waiting for the connect page (code {started['code']}): run {rerun} again to keep "
                  "waiting")
            return 3
        time.sleep(interval)
