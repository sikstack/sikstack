"""The uptime probe (deploy/uptime_probe.py, run hourly by .github/workflows/uptime.yml): a dead URL fails the run,
which is the alert (GitHub mails the schedule's owner); all up passes, with nothing else to set."""

from __future__ import annotations

import importlib.util
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("uptime_probe", ROOT / "deploy" / "uptime_probe.py")
uptime = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(uptime)


class _Up(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


@pytest.fixture
def up_url(monkeypatch):
    for name in [k for k in __import__("os").environ if k.startswith("UPTIME_")]:
        monkeypatch.delenv(name)
    web = ThreadingHTTPServer(("127.0.0.1", 0), _Up)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{web.server_address[1]}/"
    web.shutdown()
    web.server_close()


def _dead_url() -> str:
    with socketserver.TCPServer(("127.0.0.1", 0), socketserver.BaseRequestHandler) as probe:
        port = probe.server_address[1]
    return f"http://127.0.0.1:{port}/"


def test_a_dead_url_fails_the_run(up_url, capsys):
    assert uptime.main(["--retry-after", "0", "--timeout", "3", _dead_url(), up_url]) == 1
    captured = capsys.readouterr()
    assert captured.out.count("DOWN ") == 1 and captured.out.count("up   ") == 1
    assert "1 of 2 down" in captured.err


def test_all_up_passes_with_nothing_set(up_url):
    assert uptime.main(["--retry-after", "0", up_url, up_url]) == 0
