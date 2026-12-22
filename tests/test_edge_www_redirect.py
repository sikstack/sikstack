"""``www.sikstack.com`` only redirects to the apex, in one hop, on both ports.

The edge's ``conf.d/`` is tested and reloaded as a unit, so the www blocks keep the
house rules (no ``default_server``, no IPv6 ``listen``) and reuse the apex's cert pair.
"""

from __future__ import annotations

from tests.test_edge_routes import CONF, _blocks, _tokens


def _servers(name: str) -> list[list[list[str]]]:
    tree, _ = _blocks(_tokens(CONF.read_text(encoding="utf-8")))
    return [
        [w if c is None else ["{block}", *w] for w, c in children]
        for words, children in tree
        if words == ["server"] and ["server_name", name] in [w for w, c in children if c is None]
    ]


def _one(directives: list[list[str]], name: str) -> list[str]:
    found = [w for w in directives if w[0] == name]
    assert len(found) == 1, f"one {name}: {found}"
    return found[0]


def test_www_redirects_to_the_apex_in_one_hop_on_both_ports() -> None:
    www = _servers("www.sikstack.com")
    by_port = {_one(d, "listen")[1]: d for d in www}
    assert len(www) == 2 and set(by_port) == {"80", "443"}
    assert _one(by_port["80"], "listen") == ["listen", "80"]
    assert _one(by_port["443"], "listen") == ["listen", "443", "ssl"]
    for directives in www:
        flat = [tok for w in directives for tok in w]
        assert "default_server" not in flat and not any(tok.startswith("[::]") for tok in flat)
        assert _one(directives, "return") == ["return", "308", "https://sikstack.com$request_uri"]
        assert not any(w[0] in ("{block}", "proxy_pass") for w in directives), "a redirect host serves nothing"


def test_www_uses_the_apex_cert_and_the_apex_blocks_stay_single() -> None:
    apex = _servers("sikstack.com")
    assert sorted(_one(d, "listen")[1] for d in apex) == ["443", "80"]
    apex_tls = next(d for d in apex if _one(d, "listen")[1] == "443")
    www_tls = next(d for d in _servers("www.sikstack.com") if _one(d, "listen")[1] == "443")
    for name in ("ssl_certificate", "ssl_certificate_key"):
        assert _one(www_tls, name) == _one(apex_tls, name)
