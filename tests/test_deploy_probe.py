"""The deploy probe (deploy/deploy_probe.py): what counts as a failure, and the verdict it exits with.

A request fails unless it gets the status its surface's own service gives (`NAME=URL=STATUS`)."""

from __future__ import annotations

import argparse
import importlib.util
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parent.parent / "deploy" / "deploy_probe.py"
_spec = importlib.util.spec_from_file_location("deploy_probe", _PATH)
probe = importlib.util.module_from_spec(_spec)
sys.modules["deploy_probe"] = probe  # its dataclass looks itself up there
_spec.loader.exec_module(probe)

_CODES = {
    "/ok": 200, "/auth": 401, "/mcp": 406, "/moved": 308, "/down": 502, "/boom": 503,
    "/write-only": 405, "/cf-wall": 403, "/cf-limit": 429,
}


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        code = _CODES.get(self.path, 404)
        self.send_response(code)
        if code == 308:
            self.send_header("Location", "/elsewhere")
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


@pytest.fixture()
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# e. Each surface's own answer is an answer: 200 on the pages, health and design host, 401 on a
# signed-out /api read, 406 on a bare GET to /mcp; a redirect where one is written as expected.
@pytest.mark.parametrize(("path", "expected"), [
    ("/ok", {200}), ("/auth", {401}), ("/mcp", {406}), ("/moved", {200, 308}),
])
def test_the_surfaces_own_status_is_an_answer(server, path, expected):
    what, failed = probe.ask(server + path, timeout=5, expected=frozenset(expected))
    assert not failed
    assert what == str(_CODES[path])


# d. Anything else fails: a 5xx, the wrong service's 404 or 405, Cloudflare's 403 or 429, a
# redirect where the surface serves, and the other surfaces' own statuses where they are not its own.
@pytest.mark.parametrize(("path", "expected"), [
    ("/down", {200}), ("/boom", {200}),
    ("/nothing", {200}), ("/write-only", {200}),
    ("/cf-wall", {200}), ("/cf-limit", {200}), ("/cf-wall", {401}), ("/cf-limit", {406}),
    ("/moved", {200}), ("/auth", {200}), ("/mcp", {200}), ("/ok", {401}), ("/ok", {406}),
])
def test_any_other_status_is_a_failure(server, path, expected):
    what, failed = probe.ask(server + path, timeout=5, expected=frozenset(expected))
    assert failed
    assert what == str(_CODES.get(path, 404))


def test_no_answer_is_a_failure():
    what, failed = probe.ask(f"http://127.0.0.1:{_closed_port()}/", timeout=5, expected=frozenset({200}))
    assert failed and what == "URLError"


@pytest.mark.parametrize(("text", "name", "url", "expected"), [
    ("/=https://sikstack.com/=200", "/", "https://sikstack.com/", {200}),
    ("/api read=https://sikstack.com/api/search?q=deploy-probe=401", "/api read",
     "https://sikstack.com/api/search?q=deploy-probe", {401}),
    ("moved=http://x.test/a?b=1&c=2=200,308", "moved", "http://x.test/a?b=1&c=2", {200, 308}),
])
def test_a_surface_names_its_own_status(text, name, url, expected):
    surface = probe.parse_surface(text)
    assert (surface.name, surface.url, surface.expected) == (name, url, frozenset(expected))


@pytest.mark.parametrize("text", [
    "/=https://sikstack.com/",  # no status: every surface must say what its own answer is
    "/=https://sikstack.com/=ok", "/=https://sikstack.com/=99", "/=https://sikstack.com/=600",
    "/=sikstack.com/=200", "=https://sikstack.com/=200",
])
def test_a_surface_without_a_valid_status_is_refused(text):
    with pytest.raises(argparse.ArgumentTypeError):
        probe.parse_surface(text)


def test_a_clean_run_exits_0_and_reports_counts(server, tmp_path):
    summary = tmp_path / "probe.md"
    code = probe.main([
        "--surface", f"/={server}/ok=200", "--surface", f"api={server}/auth=401", "--surface", f"mcp={server}/mcp=406",
        "--rate", "30", "--duration", "1", "--summary", str(summary),
    ])
    text = summary.read_text()
    assert code == 0
    assert "**0 failed requests.**" in text
    assert "| `api` |" in text and "| 401 |" in text and "401×" in text


def test_one_failing_surface_fails_the_run(server, tmp_path):
    summary = tmp_path / "probe.md"
    code = probe.main([
        "--surface", f"/={server}/ok=200", "--surface", f"gone=http://127.0.0.1:{_closed_port()}/=200",
        "--rate", "20", "--duration", "1", "--summary", str(summary),
    ])
    assert code == 1
    assert "**FAILED**" in summary.read_text()


def test_a_surface_answered_by_the_wrong_service_fails_the_run(server, tmp_path):
    # d, end to end: /healthz answered 404 (the design service where the api should be).
    summary = tmp_path / "probe.md"
    code = probe.main([
        "--surface", f"/={server}/ok=200", "--surface", f"/healthz={server}/nothing=200",
        "--rate", "20", "--duration", "1", "--summary", str(summary),
    ])
    text = summary.read_text()
    assert code == 1
    assert "**FAILED**" in text and "404×" in text


def test_the_stop_file_ends_the_run(server, tmp_path):
    stop = tmp_path / "stop"
    threading.Timer(0.5, stop.touch).start()
    code = probe.main(["--surface", f"/={server}/ok=200", "--rate", "10", "--stop-file", str(stop)])
    assert code == 0
