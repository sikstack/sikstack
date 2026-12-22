"""A design build's friendly name and the user-pages settings: no database needed.

The word lists are clean (lowercase ``a-z``, distinct, no brand, sign-in, security or
money word inside any of them), a name has its shape and never a frame session's, and the
user-pages pattern takes ``{label}`` only as the host's whole first label.
"""

from __future__ import annotations

import re

from server.design import names, sessions, settings


def test_the_word_lists_are_plain_distinct_and_clean():
    for words in (names.ADJECTIVES, names.NOUNS):
        assert len(words) >= 120 and len(set(words)) == len(words)
        for word in words:
            assert re.fullmatch(r"[a-z]{2,12}", word), word
            assert not [b for b in names.BANNED if b in word], word


def test_a_name_has_its_shape_and_never_a_sessions():
    seen = {names.new_name() for _ in range(500)}
    assert len(seen) == 500
    for name in seen:
        assert names.is_name(name) and len(name) <= 63, name
        adjective, noun, tail = name.split("-")
        assert adjective in names.ADJECTIVES and noun in names.NOUNS and re.fullmatch(r"[a-z0-9]{6}", tail)
        assert not sessions.is_label(name)
    sid = sessions.new_sid()
    assert sessions.is_label(sessions.label(sid)) and not names.is_name(sessions.label(sid))
    assert len(sessions.digest(sid)) == 64 and sid not in sessions.digest(sid)
    for bad in ("quiet-harbor-4k7m2", "quiet-harbor-4K7M2X", "bquiet", "s-" + "a" * 26, "a-b-c"):
        assert not names.is_name(bad), bad


def test_the_pages_pattern_takes_label_as_the_whole_first_label(monkeypatch):
    for good, host, label in [
        ("https://{label}.sikstack.page", "quiet-harbor-4k7m2x.sikstack.page", "quiet-harbor-4k7m2x"),
        ("https://{label}.sikstack.page/", "quiet-harbor-4k7m2x.sikstack.page:443", "quiet-harbor-4k7m2x"),
        ("http://{label}.sikstackpage.localhost:3061", "s-" + "a" * 26 + ".sikstackpage.localhost:3061", "s-" + "a" * 26),
    ]:
        monkeypatch.setenv("KB_DESIGN_PAGES_ORIGIN", good)
        assert settings.pages_pattern() == good.rstrip("/")
        match = settings.pages_matcher().fullmatch(host)
        assert match and match.group(1) == label, (good, host)
        assert settings.page_origin("x") == good.rstrip("/").replace("{label}", "x")
    monkeypatch.setenv("KB_DESIGN_PAGES_ORIGIN", "https://{label}.sikstack.page")
    assert settings.secure_cookies()
    for host in ("a.b.sikstack.page", "sikstack.page", "x.sikstack.page.evil.test", "x.sikstack.page:8443"):
        assert settings.pages_matcher().fullmatch(host) is None, host
    for bad in (
        "https://x-{label}.sikstack.page",
        "https://www.{label}.sikstack.page",
        "https://{label}",
        "https://{label}.sikstack.page/path",
        "ftp://{label}.sikstack.page",
        "https://{label}.{label}.page",
        "https://d-{build}.sikstack.com",
    ):
        monkeypatch.setenv("KB_DESIGN_PAGES_ORIGIN", bad)
        assert settings.pages_pattern() is None, bad
    monkeypatch.delenv("KB_DESIGN_PAGES_ORIGIN")
    assert settings.pages_pattern() is None and settings.page_origin("x") is None and not settings.secure_cookies()


def test_the_legacy_pattern_names_the_build_id(monkeypatch):
    monkeypatch.setenv("KB_DESIGN_LEGACY_ORIGIN", "https://d-{build}.sikstack.com")
    match = settings.legacy_matcher().fullmatch("d-bjmnm74hbvi64lzswypqsi5ubj.sikstack.com")
    assert match and match.group(1) == "bjmnm74hbvi64lzswypqsi5ubj"
    assert settings.legacy_matcher().fullmatch("bjmnm74hbvi64lzswypqsi5ubj.sikstack.com") is None
    monkeypatch.delenv("KB_DESIGN_LEGACY_ORIGIN")
    assert settings.legacy_matcher() is None


def test_the_old_hosts_cutover_is_the_move_and_an_env_value_moves_it(monkeypatch):
    from datetime import UTC, datetime

    monkeypatch.delenv("KB_DESIGN_LEGACY_CUTOVER", raising=False)
    assert settings.legacy_cutover() == datetime(2026, 12, 1, 3, 32, 8, tzinfo=UTC) == settings.LEGACY_CUTOVER
    for raw, want in [
        ("2026-12-02T10:00:00Z", datetime(2026, 12, 2, 10, 0, tzinfo=UTC)),
        ("2026-12-02T19:00:00+09:00", datetime(2026, 12, 2, 10, 0, tzinfo=UTC)),
        ("2026-12-02T10:00:00", datetime(2026, 12, 2, 10, 0, tzinfo=UTC)),  # naive reads as UTC
    ]:
        monkeypatch.setenv("KB_DESIGN_LEGACY_CUTOVER", raw)
        assert settings.legacy_cutover() == want, raw
    for raw in ("", "  ", "yesterday", "2026-13-01"):
        monkeypatch.setenv("KB_DESIGN_LEGACY_CUTOVER", raw)
        assert settings.legacy_cutover() == settings.LEGACY_CUTOVER, raw
