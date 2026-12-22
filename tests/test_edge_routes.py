"""Every web route reaches the web app through the edge: no database, no nginx needed.

``deploy/sikstack.conf`` routes ``sikstack.com`` by path, and ``location /api/`` sends
everything under ``/api/`` to knowledge-api (FastAPI). A Next route handler there
(``web/src/app/api/**/route.ts``) needs its own location to reach knowledge-web: an
exact ``=`` one, a regex, or the ``/api/auth/`` prefix. Without one a browser reads
FastAPI's ``{"detail":"Not Found"}`` in production, while the local stack, which calls
``next dev`` directly, never shows it. This reads the vhost's locations and picks one
for a sample path of each web route as nginx does
(https://nginx.org/en/docs/http/ngx_http_core_module.html#location): an exact match
wins; else the longest prefix, which wins outright when it is ``^~``; else the first
regex that matches, in the file's order; else that longest prefix. Pages and the other
route handlers are checked the same way, so a web route under ``/auth/``, ``/app/`` or
``/mcp`` would fail here too.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONF = ROOT / "deploy" / "sikstack.conf"
APP = ROOT / "web" / "src" / "app"
WEB = "$knowledge_web_upstream:3000"
#: A sample value for a dynamic segment whose location matches a shape (an image relay's file name).
SAMPLES = {"file": "0" * 64 + ".png"}


def _tokens(text: str) -> list[str]:
    out: list[str] = []
    for m in re.finditer(r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'|#[^\n]*|[{};]|[^\s{};"\'#]+', text):
        tok = m.group(0)
        if tok.startswith("#"):
            continue
        out.append(tok[1:-1] if tok[0] in "\"'" else tok)
    return out


def _blocks(tokens: list[str], i: int = 0) -> tuple[list, int]:
    """The directives from ``i`` to the closing brace: ``(words, children or None)`` each."""

    items: list = []
    words: list[str] = []
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if tok == ";":
            items.append((words, None))
            words = []
        elif tok == "{":
            children, i = _blocks(tokens, i)
            items.append((words, children))
            words = []
        elif tok == "}":
            return items, i
        else:
            words.append(tok)
    return items, i


def _locations() -> list[tuple[str, str, str]]:
    """The https ``sikstack.com`` server's locations: ``(modifier, pattern, proxy_pass)``."""

    tree, _ = _blocks(_tokens(CONF.read_text(encoding="utf-8")))
    servers = [
        children
        for words, children in tree
        if words == ["server"]
        and ["server_name", "sikstack.com"] in [w for w, c in children if c is None]
        and any(w[:2] == ["listen", "443"] for w, c in children if c is None)
    ]
    assert len(servers) == 1, "one https server for sikstack.com"
    found = []
    for words, children in servers[0]:
        if children is None or words[0] != "location":
            continue
        modifier, pattern = (words[1], words[2]) if len(words) == 3 else ("", words[1])
        assert not any(c is not None for _w, c in children), f"nested location in {pattern}: not modelled here"
        passes = [w[1] for w, c in children if c is None and w[0] == "proxy_pass"]
        found.append((modifier, pattern, passes[0] if passes else ""))
    return found


def _pick(locations: list[tuple[str, str, str]], path: str) -> tuple[str, str, str] | None:
    for loc in locations:
        if loc[0] == "=" and loc[1] == path:
            return loc
    prefixes = [loc for loc in locations if loc[0] in ("", "^~") and path.startswith(loc[1])]
    longest = max(prefixes, key=lambda loc: len(loc[1]), default=None)
    if longest is not None and longest[0] == "^~":
        return longest
    for loc in locations:
        if loc[0] in ("~", "~*") and re.search(loc[1], path, re.IGNORECASE if loc[0] == "~*" else 0):
            return loc
    return longest


def _sample(handler: Path) -> str:
    """A request path the route answers: route groups dropped, each dynamic segment a sample value."""

    parts = []
    for part in handler.parent.relative_to(APP).parts:
        if part.startswith("(") and part.endswith(")"):
            continue
        if part.startswith("[[...") or part.startswith("[..."):
            parts.append("a/b")
        elif part.startswith("["):
            parts.append(SAMPLES.get(part[1:-1], "1"))
        else:
            parts.append(part)
    return "/" + "/".join(parts)


def _web_routes() -> list[Path]:
    return sorted(p for name in ("route.ts", "route.tsx", "page.tsx") for p in APP.rglob(name))


def test_every_web_route_reaches_the_web_app():
    locations = _locations()
    handlers = _web_routes()
    assert sum(1 for h in handlers if h.parts[-3:-1] == ("design", "viewer")) == 1
    missed = []
    for handler in handlers:
        path = _sample(handler)
        loc = _pick(locations, path)
        if loc is None or loc[2] != f"http://{WEB}":
            missed.append(f"{path} ({handler.relative_to(ROOT)}) -> {loc}")
    assert not missed, "web routes the edge sends elsewhere:\n" + "\n".join(missed)


def test_the_picker_reads_nginx_order():
    locs = _locations()
    # The catch-all, a longer prefix, an exact match and a regex each win where nginx says.
    assert _pick(locs, "/api/documents/1")[:2] == ("", "/api/")
    assert _pick(locs, "/api/auth/login")[:2] == ("", "/api/auth/")
    assert _pick(locs, "/api/design/open")[:2] == ("=", "/api/design/open")
    assert _pick(locs, "/api/design/open/x")[:2] == ("", "/api/")
    assert _pick(locs, "/api/documents/1/raw")[0] == "~"
    assert _pick(locs, "/api/design/p/builds")[2] == "http://$knowledge_upstream:8000"
    assert _pick(locs, "/feedback/mcp")[:2] == ("", "/feedback/mcp")
    assert _pick(locs, "/healthz")[:2] == ("=", "/healthz")
