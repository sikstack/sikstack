"""The reader pages leave the edge with ``Cache-Control: no-transform``: no database, no nginx needed.

Cloudflare's Email Address Obfuscation rewrites every address in an HTML page unless the
response carries ``Cache-Control: no-transform``; on a reader page its rewrite meets the
nonce CSP and React's hydration (#418). Next overwrites a Cache-Control set in the app on a
dynamic page, so ``deploy/sikstack.conf`` replaces it in the locations that serve the reader
(``/documents/<id>`` and ``/@<org>/...``). This picks the location for each reader address as
nginx does (``tests/test_edge_routes.py``'s picker) and reads its directives.
"""

from __future__ import annotations

from tests.test_edge_routes import CONF, WEB, _blocks, _locations, _pick, _tokens


def _directives(pattern: str) -> list[list[str]]:
    tree, _ = _blocks(_tokens(CONF.read_text(encoding="utf-8")))
    for words, children in tree:
        if words != ["server"] or ["server_name", "sikstack.com"] not in [w for w, c in children if c is None]:
            continue
        for w, c in children:
            if c is not None and w[0] == "location" and w[-1] == pattern:
                return [d for d, cc in c if cc is None]
    raise AssertionError(f"no location {pattern}")


def test_reader_pages_carry_no_transform_and_keep_hsts():
    locations = _locations()
    for path in ("/documents/3", "/@acme/platform/sessions", "/@0d48/shelf/books/intro/ch1"):
        loc = _pick(locations, path)
        assert loc is not None and loc[2] == f"http://{WEB}", path
        found = _directives(loc[1])
        assert ["proxy_hide_header", "Cache-Control"] in found, path
        cache = [d for d in found if d[:2] == ["add_header", "Cache-Control"]]
        assert len(cache) == 1 and "no-transform" in cache[0][2] and "no-store" in cache[0][2], path
        # A location's own add_header drops the server's: HSTS must be repeated.
        assert any(d[:2] == ["add_header", "Strict-Transport-Security"] for d in found), path


def test_other_pages_keep_nexts_cache_control():
    loc = _pick(_locations(), "/library")
    assert loc is not None and loc[1] == "/"
    assert not any(d[0] in ("add_header", "proxy_hide_header") for d in _directives("/"))
