"""The drawn-layout routes leave the edge with ``Cache-Control: no-transform``: no database, no nginx needed.

``POST /api/documents/layout/render`` answers an HTML page that ``sikstack library render`` shoots. Cloudflare's
Email Address Obfuscation rewrites every address in an HTML response unless it carries ``Cache-Control:
no-transform`` (https://developers.cloudflare.com/waf/tools/scrape-shield/email-address-obfuscation/, read
2026-12-03: obfuscation does not apply when "You are using the `Cache-Control: no-transform` header"), so an address
drawn in a diagram came back as "[email protected]" in the PNG while the reader, whose locations add the header,
showed it. The route sets the header itself; ``deploy/sikstack.conf``'s layout location sets it at the edge too, as
the reader's locations do (``tests/test_edge_reader_headers.py``), for both layout routes. This picks the location for
each layout address as nginx does (``tests/test_edge_routes.py``'s picker) and reads its directives.
"""

from __future__ import annotations

from tests.test_edge_reader_headers import _directives
from tests.test_edge_routes import WEB, _locations, _pick


def test_layout_routes_carry_no_transform_and_keep_hsts():
    locations = _locations()
    for path in ("/api/documents/layout", "/api/documents/layout/render"):
        loc = _pick(locations, path)
        assert loc is not None and loc[2] == f"http://{WEB}", path
        found = _directives(loc[1])
        assert ["proxy_hide_header", "Cache-Control"] in found, path
        cache = [d for d in found if d[:2] == ["add_header", "Cache-Control"]]
        assert len(cache) == 1 and "no-transform" in cache[0][2] and "no-store" in cache[0][2], path
        # A location's own add_header drops the server's: HSTS must be repeated.
        assert any(d[:2] == ["add_header", "Strict-Transport-Security"] for d in found), path
