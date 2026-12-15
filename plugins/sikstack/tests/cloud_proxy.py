"""Smoke Test 22b's HTTPS proxy that answers its CONNECT late (then forwards nothing) or drips it.

    python3 tests/cloud_proxy.py <port file> late|drip <scale>
Writes its port to <port file>."""
import os, select, socket, sys, threading
port_file, mode, scale = sys.argv[1], sys.argv[2], float(sys.argv[3])
def gone(c, secs):  # waits up to secs; True once the client has closed (end of stream or a reset)
    if not select.select([c], [], [], secs)[0]:
        return False
    try:
        return not c.recv(4096)
    except OSError:
        return True
def serve(c):
    try:
        c.recv(4096)
        if mode == "late":
            if not gone(c, 6 * scale):
                c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                while not gone(c, 60):
                    pass
        else:
            c.sendall(b"HTTP/1.1 200 Connection established\r\n")
            while True:
                for b in b"X-Wait: y\r\n":
                    c.sendall(bytes([b]))
                    if gone(c, 2 * scale):
                        return
    except OSError:
        pass
    finally:
        c.close()
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", 0))
s.listen(8)
with open(port_file + ".tmp", "w") as f:
    f.write(str(s.getsockname()[1]))
os.replace(port_file + ".tmp", port_file)
threading.Timer(300, lambda: os._exit(0)).start()
while True:
    c, _ = s.accept()
    threading.Thread(target=serve, args=(c,), daemon=True).start()
