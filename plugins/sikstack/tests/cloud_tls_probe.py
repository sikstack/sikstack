"""Smoke Test 22b's TLS row, in-process: an untrusted certificate refused, a quick answer verified, and a 16 KiB
record crossing a 4,000 B/s link counted byte by byte.

    python3 tests/cloud_tls_probe.py <cert> <key>   (ENG: the engine entry; SF_IP: the in-process rows' clock)
Prints one "untrusted:", "quick:" and "record:" line."""
import importlib.util, json, os, socket, ssl, sys, threading, time
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("workflow_engine", __import__("os").environ["ENG"])
mod = importlib.util.module_from_spec(spec)
sys.modules["workflow_engine"] = mod
spec.loader.exec_module(mod)
mod = sys.modules["wf_cloud"]  # the cloud part the engine imported: its names, and the limits it reads
net = sys.modules["wf_net"]  # the transport the engine imported (beside wf_cloud): the limits it reads, and its clock
S = float(os.environ["SF_IP"])  # the in-process rows' clock
net.CLOUD_TIMEOUT, net.CLOUD_FLOOR = 2 * S, 1024
cert, key = sys.argv[1], sys.argv[2]
server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
server_ctx.load_cert_chain(cert, key)
def listener():
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    s.bind(("127.0.0.1", 0))
    s.listen(8)
    return s
def answer(c, body):
    c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(body) + body)
def tls_origin(s):  # head: a quick answer; big: 17,000 bytes in one write (records of 16 KiB)
    while True:
        c, _ = s.accept()
        try:
            c = server_ctx.wrap_socket(c, server_side=True)
            line = c.recv(65536).split(b"\r\n")[0]
            answer(c, json.dumps({"x": "y" * 17000} if b"/big" in line else {"head": 1}).encode())
        except (OSError, ssl.SSLError):
            pass
        finally:
            c.close()
def link(up_port, rate):  # a slow link: each direction forwarded at <rate> bytes a second
    s = listener()
    def pump(a, b):
        try:
            while True:
                d = a.recv(max(1, int(rate) // 20))
                if not d:
                    break
                b.sendall(d)
                time.sleep(len(d) / rate)
        except OSError:
            pass
        for x in (a, b):
            try:
                x.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
    def run():
        while True:
            c, _ = s.accept()
            u = socket.create_connection(("127.0.0.1", up_port))
            threading.Thread(target=pump, args=(c, u), daemon=True).start()
            threading.Thread(target=pump, args=(u, c), daemon=True).start()
    threading.Thread(target=run, daemon=True).start()
    return s.getsockname()[1]
def call(port, route):
    link_ = mod.CloudLink({"server": f"https://localhost:{port}", "project_id": "proj-1"}, "k-tls")
    t = time.monotonic()
    try:
        status, payload = link_.call("GET", route)
        return f"{status} {len(payload.get('x', ''))} {time.monotonic() - t:.3f}s"
    except Exception as exc:  # noqa: BLE001
        return f"{exc.__class__.__name__}: {str(exc)[:90]} {time.monotonic() - t:.3f}s"
origin = listener()
threading.Thread(target=tls_origin, args=(origin,), daemon=True).start()
slow = link(origin.getsockname()[1], 4000 / S)  # 4,000 B/s on the in-process rows' clock
trusted = lambda: ssl.create_default_context(cafile=cert)
ssl._create_default_https_context = ssl.create_default_context
print("untrusted:", call(origin.getsockname()[1], "head"))
ssl._create_default_https_context = trusted
print("quick:", call(origin.getsockname()[1], "head"))
print("record:", call(slow, "big"))
