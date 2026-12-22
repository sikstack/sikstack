"""The drawn-layout routes reach the web app through the edge: no database, no nginx needed.

``POST /api/documents/layout`` and ``POST /api/documents/layout/render`` are Next route handlers
(``web/src/app/api/documents/layout/``) that ``sikstack library check`` and ``render`` call. Under
``/api/`` they would fall into ``location /api/`` and reach knowledge-api, so ``deploy/sikstack.conf``
gives them their own location. This picks the location for each path as nginx does
(``tests/test_edge_routes.py``'s picker) and checks that the API's own document routes beside them,
the check the layout routes relay to included, still reach knowledge-api.
"""

from __future__ import annotations

from tests.test_edge_routes import WEB, _locations, _pick

API = "$knowledge_upstream:8000"


def test_layout_routes_reach_the_web_app():
    locations = _locations()
    for path in ("/api/documents/layout", "/api/documents/layout/render"):
        loc = _pick(locations, path)
        assert loc is not None and loc[2] == f"http://{WEB}", (path, loc)


def test_the_apis_document_routes_stay_on_the_api():
    locations = _locations()
    for path in (
        "/api/documents/check",
        "/api/documents",
        "/api/documents/12",
        "/api/documents/layout/other",
        "/api/documents/layouts",
        "/api/documents/by-path/demo/2026-01-01-layout.md",
    ):
        loc = _pick(locations, path)
        assert loc is not None and loc[2] == f"http://{API}", (path, loc)
