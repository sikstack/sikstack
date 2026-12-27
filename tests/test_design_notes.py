"""Reviewers' notes on a design build: plain-text notes and the pins they carry under ``/_review/api/``.

Postgres-gated like ``test_design_builds`` (whose fixture and helpers it uses, with the frame's
stand-in export from ``test_design_review``). Each rule has its test:

- ``0028`` creates ``design_pins`` and ``design_notes`` and its downgrade drops them; ``0030`` adds
  ``design_builds.last_pin``, backfilled from each build's highest pin, to a database that ran
  ``0028`` and ``0029``, and keeps the column an earlier ``0028`` added, raising its values only to the
  highest pin (scratch databases, as ``test_listen_voice_migration``);
- a write is refused unless the request is admitted (an org member on any newest build, unshared and
  private builds included, or a share cookie on an active shared non-private newest build) and its
  ``Origin`` is the build's own host; a visitor gives a name, a member writes under their account; a
  frame session's host and an old host take no write; there is no pin route;
- the caps (text, pins per note, anchor, the pages and states a pin may name, the body, the build's
  totals) and an ``@N`` that names no pin of the note or the build are refused with a clear status;
- a burst over the rate limit is a 429, per writer and per build;
- reviewer input is held to the host's write rules (section 10): a note's line breaks are stored as
  ``\n``, a name and a pin's words and CSS path are one line; a visitor keeps one writer id across
  opening the link again, and an old share cookie without one gives each holder their own; each
  budget (the rate, the notes, the pins) is kept apart for members and for guests; a member removes
  a note on a build no longer shared; a mention past any pin number is a 422;
- the host is fair to a normal reviewer (section 11): a note carrying its 20 pins, ten notes a
  minute, a 2,000-character Korean note, a member's clean-up; a note that names pins another note
  brought adds none; ordinary page words (tab, NBSP, emoji, a ZWJ family, Korean) pin, and half a
  character is a 422, never a store failure;
- a note is stored and answered as the plain text it was sent as; no HTML of the host holds it;
- any member removes any note, a visitor none (their own included), and nothing is edited;
- sharing off ends a visitor's reads and writes at once;
- the app API answers a build's notes for a workspace key and for a member;
- pins travel with their note (section 12, F7): the host keeps no pin no note mentions (there is no
  pin route, and a note's pins are the ones it mentions); it numbers a note's pins when it stores
  the note and rewrites the note's ``@N``, so two reviewers drafting the same numbers each name
  their own pins, and removing a note removes the pins only it mentioned. What bounds the guests
  is ``MAX_PINS`` of their *sent* pins, shared by every guest: notes a member reads, so a member's
  removal frees them (a guest's sent notes can still fill it until then).
"""

from __future__ import annotations

import threading
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, make_url, text

from server.design import notes
from tests.test_design_builds import (  # noqa: F401 - the fixture
    _RAW_DSN,
    _account,
    _at,
    _host,
    _origin,
    _publish,
    db,
    store_as,
)
from tests.test_design_review import (  # noqa: F401 - the fixture
    ROUND_FILES,
    ROUND_MANIFEST,
    _member,
    _round_build,
    _shared,
    frame,
)


@pytest.fixture(autouse=True)
def _fresh_limit():
    notes.LIMIT.clear()
    yield
    notes.LIMIT.clear()


def _own(build_id: str) -> dict[str, str]:
    """The headers a same-origin ``fetch`` from the build's own frame sends."""

    return {"Origin": f"http://{_host(build_id)}", "Content-Type": "application/json"}


def _guest(client, owner, build_id: str, link: str | None = None):
    browser = _origin(build_id)
    assert browser.get(link or _shared(client, owner, build_id)).status_code == 303
    return browser


def _draft(n: int, entry: str = "/feedback/", state: str | None = None, css: str = "body > main > h1", words=None):
    """One pin of a draft as the frame sends it with its note: its provisional number, page, state and anchor."""

    anchor = {"css": css} if words is None else {"css": css, "text": words}
    return {"n": n, "entry": entry, "state": state, "anchor": anchor}


def _send(browser, build_id: str, text_: str, pins=(), name: str | None = "Mina Park"):
    """A note and the pins it carries, in one write."""

    body: dict = {"text": text_, "pins": list(pins)}
    if name is not None:
        body["name"] = name
    return browser.post("/_review/api/notes", json=body, headers=_own(build_id))


def _note(browser, build_id: str, text_: str, name: str | None = "Mina Park"):
    """A note that carries no pin (it may mention pins the build holds)."""

    body = {"text": text_} if name is None else {"text": text_, "name": name}
    return browser.post("/_review/api/notes", json=body, headers=_own(build_id))


def _pinned(browser, build_id: str, entry: str = "/feedback/", state: str | None = None, css: str = "body > main > h1"):
    """One note carrying one pin; answers the pin's number on the build."""

    res = _send(browser, build_id, "@1 here", [_draft(1, entry, state, css)])
    assert res.status_code == 201, res.text
    return res.json()["pins"][0]["n"]


def _held(engine, build_id: str) -> list[tuple[int, str]]:
    with engine.connect() as conn:
        return [
            (n, anchor["css"])
            for n, anchor in conn.execute(
                text("SELECT n, anchor FROM design_pins WHERE build_id = :b ORDER BY n"), {"b": build_id}
            ).all()
        ]


def _share_off(client, owner, build_id: str) -> None:
    off = client.post(
        f"/app/projects/{owner['project']}/design/builds/{build_id}/share", json={"on": False}, headers=owner["session"]
    )
    assert off.status_code == 200, off.text


# -- 1. the migration --------------------------------------------------------------------------


@pytest.fixture
def scratch(monkeypatch):
    """A fresh scratch database migrated to ``0027``, dropped after the test."""

    if not _RAW_DSN:
        pytest.skip("set KB_TEST_DATABASE_URL to a disposable Postgres to run the migration test")
    from alembic.config import Config

    base = make_url(_RAW_DSN).set(drivername="postgresql+psycopg")
    name = f"kb_notes_{uuid4().hex[:10]}"
    admin = create_engine(base.render_as_string(hide_password=False), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    url = base.set(database=name).render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", url)
    engine = create_engine(url)
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    try:
        yield engine, cfg
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def _tables(engine) -> set[str]:
    with engine.connect() as conn:
        found = set(conn.execute(text(
            "SELECT table_name FROM information_schema.tables WHERE table_name IN ('design_pins', 'design_notes')"
        )).scalars())
        found |= {f"design_builds.{c}" for c in conn.execute(text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'design_builds' AND column_name = 'last_pin'"
        )).scalars()}
    return found


def test_0028_creates_the_pins_and_notes_tables_and_its_downgrade_drops_them(scratch):
    from alembic import command

    engine, cfg = scratch
    made = {"design_pins", "design_notes", "design_builds.last_pin"}
    command.upgrade(cfg, "0027_listen_voice")
    assert _tables(engine) == set()
    command.upgrade(cfg, "head")
    assert _tables(engine) == made
    with engine.connect() as conn:
        keys = conn.execute(text(
            "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
            "WHERE i.indrelid = 'design_pins'::regclass AND i.indisprimary ORDER BY a.attname"
        )).scalars().all()
        default = conn.execute(text(
            "SELECT column_default FROM information_schema.columns "
            "WHERE table_name = 'design_builds' AND column_name = 'last_pin'"
        )).scalar_one()
    assert keys == ["build_id", "n"]  # a pin's number is unique per build
    assert default == "0"  # a build published before it counts from its first pin
    command.downgrade(cfg, "0027_listen_voice")
    assert _tables(engine) == set()
    command.upgrade(cfg, "head")
    assert _tables(engine) == made



def _last_pins(engine) -> dict[str, int]:
    with engine.connect() as conn:
        return dict(conn.execute(text("SELECT id, last_pin FROM design_builds ORDER BY id")).all())


def test_0030_adds_last_pin_to_a_database_that_ran_0028_and_0029_and_backfills_it(scratch):
    """Finding 11: ``last_pin`` comes in its own revision, so a database that already ran ``0028`` and ``0029``
    gets it by ``upgrade head`` (every build read names it), backfilled from each build's highest pin; one step
    down drops only the column."""

    from alembic import command
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from server.persistence.models import DesignBuildModel

    engine, cfg = scratch
    command.upgrade(cfg, "0029_design_revises")
    assert _tables(engine) == {"design_pins", "design_notes"}  # 0028 and 0029 add no last_pin
    org, project = uuid4(), uuid4()
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO tenants (id, name) VALUES (:id, 'Before')"), {"id": org})
        conn.execute(text("INSERT INTO projects (id, tenant_id, name) VALUES (:id, :t, 'default')"),
                     {"id": project, "t": org})
        for build in ("b-pinned", "b-bare"):
            conn.execute(
                text(
                    "INSERT INTO design_builds (id, name, project_id, size_bytes, file_count, manifest) "
                    "VALUES (:id, :id, :p, 1, 1, '{}')"
                ),
                {"id": build, "p": project},
            )
        # Pins as the earlier 0028 code placed them: numbered by the host, gaps where a pin was taken back.
        for n in (1, 2, 7):
            conn.execute(
                text(
                    "INSERT INTO design_pins (build_id, n, entry, anchor, writer) "
                    "VALUES ('b-pinned', :n, '/feedback/', '{\"css\": \"main\"}', 'g:old')"
                ),
                {"n": n},
            )

    command.upgrade(cfg, "head")
    assert _tables(engine) == {"design_pins", "design_notes", "design_builds.last_pin"}
    assert _last_pins(engine) == {"b-bare": 0, "b-pinned": 7}
    with Session(engine) as session:  # every build read goes through the model, which names last_pin
        read = {b.id: b.last_pin for b in session.scalars(select(DesignBuildModel))}
    assert read == {"b-bare": 0, "b-pinned": 7}

    command.downgrade(cfg, "0029_design_revises")
    assert _tables(engine) == {"design_pins", "design_notes"}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM design_pins")).scalar_one() == 3
        assert conn.execute(text("SELECT count(*) FROM design_builds")).scalar_one() == 2
    command.upgrade(cfg, "head")
    assert _last_pins(engine) == {"b-bare": 0, "b-pinned": 7}


def test_0030_keeps_a_last_pin_an_earlier_0028_already_added_and_raises_it_to_the_highest_pin(scratch):
    """Finding 11, case 4: a database that ran an earlier ``0028`` which added ``last_pin`` itself, then ``0029``,
    reaches head: ``0030`` adds no second column, keeps each stored value and raises it only to the build's
    highest pin."""

    from alembic import command

    engine, cfg = scratch
    command.upgrade(cfg, "0029_design_revises")
    org, project = uuid4(), uuid4()
    with engine.begin() as conn:
        # The column exactly as that 0028 added it.
        conn.execute(text("ALTER TABLE design_builds ADD COLUMN last_pin INTEGER DEFAULT 0 NOT NULL"))
        conn.execute(text("INSERT INTO tenants (id, name) VALUES (:id, 'Before')"), {"id": org})
        conn.execute(text("INSERT INTO projects (id, tenant_id, name) VALUES (:id, :t, 'default')"),
                     {"id": project, "t": org})
        stored = {"b-ahead": 9, "b-behind": 2, "b-unset": 0, "b-bare": 4, "b-none": 0}
        for build, last in stored.items():
            conn.execute(
                text(
                    "INSERT INTO design_builds (id, name, project_id, size_bytes, file_count, manifest, last_pin) "
                    "VALUES (:id, :id, :p, 1, 1, '{}', :last)"
                ),
                {"id": build, "p": project, "last": last},
            )
        pins = {"b-ahead": (1, 7), "b-behind": (1, 5), "b-unset": (3,)}
        for build, ns in pins.items():
            for n in ns:
                conn.execute(
                    text(
                        "INSERT INTO design_pins (build_id, n, entry, anchor, writer) "
                        "VALUES (:b, :n, '/feedback/', '{\"css\": \"main\"}', 'g:old')"
                    ),
                    {"b": build, "n": n},
                )
    assert _tables(engine) == {"design_pins", "design_notes", "design_builds.last_pin"}

    command.upgrade(cfg, "0030_design_last_pin")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0030_design_last_pin"
        assert conn.execute(text(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'design_builds' AND column_name = 'last_pin'"
        )).scalar_one() == 1
    command.upgrade(cfg, "head")
    # kept when ahead of the pins (a removed note's numbers), raised when behind, untouched without pins
    assert _last_pins(engine) == {"b-ahead": 9, "b-bare": 4, "b-behind": 5, "b-none": 0, "b-unset": 3}


# -- 3. who may write ----------------------------------------------------------------------------


def test_a_write_needs_a_shared_build_an_admitted_browser_and_the_hosts_own_origin(db, frame):
    client, engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    member = _member(client, owner, a)

    # Not shared: an admitted member can already write pinned and plain notes (still needs own Origin).
    assert member.post("/_review/api/notes", json={"text": "wrong origin"}, headers={"Origin": "http://evil.example"}).status_code == 403
    unshared_pin = _send(member, a, "@1 before sharing", [_draft(1)], name=None)
    assert unshared_pin.status_code == 201 and unshared_pin.json()["note"]["text"] == "@1 before sharing"
    assert _note(member, a, "plain before sharing", name=None).status_code == 201

    link = _shared(client, owner, a)
    guest = _guest(client, owner, a, link)

    # No cookie: the host's own refusal, as for every path.
    stranger = _origin(a)
    assert _send(stranger, a, "@1 here", [_draft(1)]).status_code == 403
    assert _note(stranger, a, "hi").status_code == 403

    # Another origin, or none: refused, cookie or not.
    for origin in ("http://evil.example", "http://other-name-abc123.pages.test", None):
        headers = {"Content-Type": "application/json"}
        if origin:
            headers["Origin"] = origin
        res = guest.post("/_review/api/notes", json={"text": "hi", "name": "Mina"}, headers=headers)
        assert res.status_code == 403 and "own review frame" in res.json()["detail"], origin
        res = member.post("/_review/api/notes", json={"text": "@1", "pins": [_draft(1)]}, headers=headers)
        assert res.status_code == 403, origin

    # A pin is never written on its own: there is no pin route, and nothing new is kept.
    before = _held(engine, a)
    alone = guest.post("/_review/api/pins", json={"entry": "/feedback/", "anchor": {"css": "h1"}}, headers=_own(a))
    assert alone.status_code == 405, alone.text
    assert _held(engine, a) == before

    # A form post (not JSON) is refused too.
    form = guest.post("/_review/api/notes", data={"text": "hi"}, headers={"Origin": f"http://{_host(a)}"})
    assert form.status_code == 415

    # A visitor gives a name; a member writes under their account.
    nameless = _note(guest, a, "no name", name=None)
    assert nameless.status_code == 422 and "name" in nameless.json()["detail"]
    assert _note(guest, a, "blank", name="   ").status_code == 422
    sent = _note(guest, a, "a guest's note", name="  Mina Park ")
    assert sent.status_code == 201, sent.text
    assert sent.json()["note"]["by"] == {"name": "Mina Park", "guest": True}
    mine = _note(member, a, "a member's note", name="Somebody Else")
    assert mine.status_code == 201, mine.text
    email = client.get("/auth/me", headers=owner["session"]).json()["user"]["email"]
    assert mine.json()["note"]["by"] == {"name": email.split("@")[0], "guest": False}

    # A frame session's host and an old host take no write.
    res = client.post(f"/app/projects/{owner['project']}/design/builds/{a}/frame", headers=owner["session"])
    session = _at(urlsplit(res.json()["origin"]).netloc)
    assert session.post("/_review/api/notes", json={"text": "x"}, headers=_own(a)).status_code == 404
    old = _at(f"{a}.design.test")
    assert old.post("/_review/api/notes", json={"text": "x"}).status_code == 405
    # Writes anywhere else on the build's host are a 405.
    assert guest.post("/", json={}).status_code == 405
    assert guest.post("/_review/", json={}).status_code == 405
    assert guest.post("/_review/api/build", json={}, headers=_own(a)).status_code == 405


# -- 4. caps and validation ------------------------------------------------------------------------


def test_over_the_caps_and_unknown_pins_are_refused_with_a_clear_status(db, frame, monkeypatch):
    client, engine, _tmp = db
    monkeypatch.setattr(notes, "WRITER_BURST", 1000)
    owner = _account(client)
    a = _round_build(client, owner)
    guest = _guest(client, owner, a)

    n = _pinned(guest, a)
    on_system = _send(guest, a, "@1 full", [_draft(1, "/system/", "full")])
    assert on_system.status_code == 201 and on_system.json()["pins"][0]["state"] == "full"
    m = on_system.json()["pins"][0]["n"]

    too_long = _note(guest, a, "x" * (notes.MAX_TEXT + 1))
    assert too_long.status_code == 422 and f"{notes.MAX_TEXT:,} characters" in too_long.json()["detail"]
    assert _note(guest, a, "x" * notes.MAX_TEXT).status_code == 201
    assert _note(guest, a, "   ").status_code == 422
    assert _note(guest, a, "bell\x07").status_code == 422
    assert _note(guest, a, "hi", name="n" * (notes.MAX_NAME + 1)).status_code == 422

    many = " ".join(f"@{i}" for i in range(1, notes.MAX_PINS_PER_NOTE + 2))
    res = _note(guest, a, many)
    assert res.status_code == 422 and f"at most {notes.MAX_PINS_PER_NOTE} pins" in res.json()["detail"]
    carried = _send(guest, a, "@1", [_draft(i, css=f"p{i}") for i in range(1, notes.MAX_PINS_PER_NOTE + 2)])
    assert carried.status_code == 422 and f"at most {notes.MAX_PINS_PER_NOTE} pins" in carried.json()["detail"]

    unknown = _note(guest, a, f"@{n} fine, @999 not")
    assert unknown.status_code == 422 and "@999" in unknown.json()["detail"]

    # A pin names one of the frame's pages, one of its states (none on a page without), a small anchor.
    before = _held(engine, a)
    for pin, said in [
        ({"entry": "/nowhere/", "anchor": {"css": "h1"}}, "pages"),
        ({"entry": "/", "anchor": {"css": "h1"}}, "pages"),  # in the manifest, not in the round
        ({"entry": "/system/", "state": "gone", "anchor": {"css": "h1"}}, "states"),
        ({"entry": "/system/", "anchor": {"css": "h1"}}, "states"),
        ({"entry": "/feedback/", "state": "open", "anchor": {"css": "h1"}}, "no states"),
        ({"entry": "/feedback/", "anchor": {"css": "h" * (notes.MAX_ANCHOR_CSS + 1)}}, "CSS path"),
        ({"entry": "/feedback/", "anchor": {"css": ""}}, "CSS path"),
        ({"entry": "/feedback/", "anchor": {"css": "h1", "text": "t" * (notes.MAX_ANCHOR_TEXT + 1)}}, "words"),
        ({"entry": "/feedback/", "anchor": {"css": "h1", "html": "<b>"}}, "anchor"),
        ({"entry": "/feedback/", "anchor": "h1"}, "anchor"),
    ]:
        got = _send(guest, a, "@1 this", [{"n": 1, **pin}])
        assert got.status_code == 422 and said in got.json()["detail"], (pin, got.text)
    for bad in ("1", 0, -1, True, 2**31, None):
        got = _send(guest, a, "@1 this", [{"n": bad, "entry": "/feedback/", "anchor": {"css": "h1"}}])
        assert got.status_code == 422 and "number" in got.json()["detail"], (bad, got.text)
    for bad in ("@1", {"n": 1}, ["x"]):
        assert _send(guest, a, "@1 this", bad if isinstance(bad, list) else [bad]).status_code == 422, bad
    assert guest.post("/_review/api/notes", json={"text": "@1", "name": "M", "pins": "x"}, headers=_own(a)).status_code == 422
    assert _held(engine, a) == before  # nothing refused is kept

    # The largest note the caps allow fits the body: 2,000 Korean characters and 20 pins at their own caps.
    biggest = _send(
        guest,
        a,
        " ".join(f"@{i}" for i in range(1, 21)) + " " + "가" * (notes.MAX_TEXT - 80),
        [_draft(i, css="가" * notes.MAX_ANCHOR_CSS, words="나" * notes.MAX_ANCHOR_TEXT) for i in range(1, 21)],
    )
    assert biggest.status_code == 201, biggest.text[:200]
    huge = guest.post(
        "/_review/api/notes", content=b'{"text": "' + b"x" * notes.MAX_BODY + b'"}', headers=_own(a)
    )
    assert huge.status_code == 413
    assert guest.post("/_review/api/notes", content=b"[1, 2]", headers=_own(a)).status_code == 400
    assert guest.post("/_review/api/notes", content=b"{nope", headers=_own(a)).status_code == 400

    # The build's totals (the guests' here; the members' are their own, section 10): pins, notes.
    monkeypatch.setattr(notes, "MAX_PINS", len(_held(engine, a)))
    full = _send(guest, a, "@1 one more", [_draft(1, css="main > p")])
    assert full.status_code == 409 and "most pins" in full.json()["detail"]
    assert _note(guest, a, f"@{n} and @{m}").status_code == 201  # naming pins already held brings none
    monkeypatch.setattr(notes, "MAX_NOTES", 1)
    capped = _note(guest, a, "one more")
    assert capped.status_code == 409 and "most notes" in capped.json()["detail"]


def test_a_pin_names_a_page_and_a_state_as_the_builds_one_reading_keeps_them(db, frame):
    """A build stored before an upload was read strictly: a pin goes where the frame's own pages and states are."""

    client, engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    store_as(engine, a, {
        **ROUND_MANIFEST,
        "pages": [
            "junk",
            {"name": "Mine", "entry": "/_review/x/"},
            {"name": "System", "entry": "/system/", "states": [{"key": "full", "label": "Full"}, {"key": "bare"}]},
            {"name": "Feedback", "entry": "/feedback/", "states": "none"},
        ],
        "round": {"pages": ["/system/", "/gone/"]},
    })
    member = _member(client, owner, a)
    read = member.get("/_review/api/build").json()
    assert read["round"] == {"pages": ["/system/"]}
    assert [p["states"] for p in read["pages"]] == [[{"key": "full", "label": "Full"}], []]

    assert _pinned(member, a, "/system/", "full") == 1
    # A state the reading drops, a page outside the round, one it drops, one the round alone names.
    for entry, state in (("/system/", "bare"), ("/system/", None), ("/feedback/", None), ("/_review/x/", None), ("/gone/", None)):
        res = _send(member, a, "@1 here", [_draft(1, entry, state)])
        assert res.status_code == 422, (entry, state, res.text)


# -- 5. the rate limit -----------------------------------------------------------------------------


def test_a_burst_over_the_rate_limit_is_refused_per_writer_and_per_build(db, frame, monkeypatch):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    link = _shared(client, owner, a)
    first = _guest(client, owner, a, link)
    second = _guest(client, owner, a, link)
    monkeypatch.setattr(notes, "WRITER_BURST", 3)
    monkeypatch.setattr(notes, "BUILD_BURST", 5)

    assert [_send(first, a, f"@1 note {i}", [_draft(1)]).status_code for i in range(3)] == [201, 201, 201]
    over = _note(first, a, "@1 again")
    assert over.status_code == 429 and over.headers["retry-after"] == "60"
    assert "wait a minute" in over.json()["detail"]
    # Another writer has their own count, until the guests' count on the build is spent; members keep theirs.
    assert [_note(second, a, "mine").status_code for _ in range(3)] == [201, 201, 429]
    member = _member(client, owner, a)
    assert _send(member, a, "@1 a member's", [_draft(1)], name=None).status_code == 201

    # The window passes: the counts are gone.
    notes.LIMIT.clear()
    assert _note(first, a, "@1 again").status_code == 201


def test_the_rate_limit_counts_a_window_and_nothing_when_refused():
    limit = notes.RateLimit()
    assert all(limit.allow([("k", 2)], now=t, window=10) for t in (0, 1))
    assert not limit.allow([("k", 2)], now=2, window=10)
    assert limit.allow([("k", 2)], now=10.5, window=10)  # the first fell out of the window
    # A refusal by one key counts nothing against the others.
    assert not limit.allow([("other", 5), ("k", 2)], now=10.6, window=10)
    assert limit.allow([("other", 1)], now=10.7, window=10)
    with pytest.raises(ValueError):
        notes.allow("b", "g:x", "pin")  # a pin is never a write of its own


# -- 6. plain text ---------------------------------------------------------------------------------


def test_a_note_is_kept_and_answered_as_the_plain_text_it_was_sent_as(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    guest = _guest(client, owner, a)
    markup = '@1 <script>alert(1)</script> <b>bold</b> & "quotes" 이건 별로고'
    sent = _send(guest, a, markup, [_draft(1)], name="<img src=x onerror=alert(1)>")
    assert sent.status_code == 201
    read = guest.get("/_review/api/notes")
    assert read.headers["content-type"] == "application/json"
    note = read.json()["notes"][0]
    assert note["text"] == markup and note["by"]["name"] == "<img src=x onerror=alert(1)>"
    # No HTML the host writes carries a note.
    assert "alert" not in guest.get("/_pages").text


# -- 7. removing, never editing --------------------------------------------------------------------


def test_any_member_removes_any_note_a_visitor_none_and_nothing_is_edited(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    guest = _guest(client, owner, a)
    member = _member(client, owner, a)
    theirs = _note(guest, a, "a guest's note").json()["note"]["id"]
    ours = _note(member, a, "a member's note").json()["note"]["id"]

    # A visitor removes nothing, their own included.
    for nid in (theirs, ours):
        res = guest.delete(f"/_review/api/notes/{nid}", headers=_own(a))
        assert res.status_code == 403 and "member" in res.json()["detail"]
    # Nothing is edited, by anyone.
    for browser in (guest, member):
        for method in ("PUT", "PATCH"):
            res = browser.request(method, f"/_review/api/notes/{theirs}", json={"text": "changed"}, headers=_own(a))
            assert res.status_code == 405, method
    # A member removes any note, from the build's own frame only.
    assert member.delete(f"/_review/api/notes/{theirs}", headers={"Origin": "http://evil.example"}).status_code == 403
    gone = member.delete(f"/_review/api/notes/{theirs}", headers=_own(a))
    assert gone.status_code == 200 and gone.json() == {"deleted": theirs}
    assert member.delete(f"/_review/api/notes/{theirs}", headers=_own(a)).status_code == 404
    assert member.delete("/_review/api/notes/not-a-uuid", headers=_own(a)).status_code == 404
    assert [n["id"] for n in member.get("/_review/api/notes").json()["notes"]] == [ours]
    # Another build's note is not this build's to remove.
    b = _round_build(client, owner)
    member_b = _member(client, owner, b)
    _shared(client, owner, b)
    assert member_b.delete(f"/_review/api/notes/{ours}", headers=_own(b)).status_code == 404


# -- 8. sharing off ----------------------------------------------------------------------------


def test_turning_sharing_off_ends_a_visitors_reads_and_writes_at_once(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    guest = _guest(client, owner, a)
    member = _member(client, owner, a)
    assert _note(guest, a, "before").status_code == 201
    assert guest.get("/_review/api/notes").status_code == 200

    _share_off(client, owner, a)
    assert guest.get("/_review/").status_code == 403
    assert guest.get("/_review/api/build").status_code == 403
    assert guest.get("/_review/api/notes").status_code == 403
    assert _note(guest, a, "after").status_code == 403
    assert _send(guest, a, "@1 after", [_draft(1)]).status_code == 403
    # A member still reads what was left and can keep writing pinned notes after sharing is turned off.
    assert [n["text"] for n in member.get("/_review/api/notes").json()["notes"]] == ["before"]
    after = _send(member, a, "@1 after", [_draft(1)], name=None)
    assert after.status_code == 201 and after.json()["note"]["text"] == "@1 after"
    assert [n["text"] for n in member.get("/_review/api/notes").json()["notes"]] == ["before", "@1 after"]


def test_members_write_pin_read_and_remove_notes_on_unshared_and_private_newest_builds(db, frame):
    client, engine, _tmp = db
    owner = _account(client)
    other = _account(client)
    email = client.get("/auth/me", headers=owner["session"]).json()["user"]["email"]
    short = email.split("@")[0]

    # 1. Freshly published unshared build (share_on = false, 0 prior notes).
    unshared = _round_build(client, owner)
    member = _member(client, owner, unshared)
    read_build = member.get("/_review/api/build").json()
    assert read_build["shared"] is False and read_build["viewer"]["kind"] == "member"

    sent = _send(member, unshared, "@1 tighten spacing", [_draft(1, "/system/", "full", css="main > h1")], name=None)
    assert sent.status_code == 201, sent.text
    note_id = sent.json()["note"]["id"]
    assert sent.json()["note"]["by"] == {"name": short, "guest": False}
    assert sent.json()["pins"] == [{"n": 1, "entry": "/system/", "state": "full", "anchor": {"css": "main > h1"}}]

    # Notes on an unshared build are readable via frame API, workspace-key API, and member session API.
    frame_notes = member.get("/_review/api/notes").json()
    assert [n["text"] for n in frame_notes["notes"]] == ["@1 tighten spacing"]
    by_key = client.get(f"/api/design/{owner['project']}/builds/{unshared}/notes", headers=owner["key"])
    assert by_key.status_code == 200 and [n["text"] for n in by_key.json()["notes"]] == ["@1 tighten spacing"]
    assert [p["n"] for p in by_key.json()["notes"][0]["pins"]] == [1]
    by_member = client.get(f"/app/projects/{owner['project']}/design/builds/{unshared}/notes", headers=owner["session"])
    assert by_member.status_code == 200 and by_member.json() == by_key.json()

    # Non-members and strangers are still refused on the unshared build.
    assert _origin(unshared).get("/_review/api/notes").status_code == 403
    assert _note(_origin(unshared), unshared, "no cookie").status_code == 403
    assert client.get(f"/api/design/{owner['project']}/builds/{unshared}/notes", headers=other["key"]).status_code == 404

    # Member removal works on the unshared build and drops the unreferenced pin.
    assert member.delete(f"/_review/api/notes/{note_id}", headers=_own(unshared)).status_code == 200
    assert member.get("/_review/api/notes").json() == {"notes": [], "pins": []}
    assert _held(engine, unshared) == []

    # 2. Private-recording newest build (recording under design/data/local/, share refused 409).
    priv_manifest = {
        **ROUND_MANIFEST,
        "recording": {"file": "design/data/local/acme.json", "name": "acme"},
    }
    res = _publish(client, owner, manifest=priv_manifest, extra=ROUND_FILES)
    assert res.status_code == 201 and res.json()["build"]["private"] is True, res.text
    priv = res.json()["build"]["id"]
    refused_share = client.post(
        f"/app/projects/{owner['project']}/design/builds/{priv}/share", json={"on": True}, headers=owner["session"]
    )
    assert refused_share.status_code == 409, refused_share.text

    pmember = _member(client, owner, priv)
    pread = pmember.get("/_review/api/build").json()
    assert pread["shared"] is False and pread["viewer"]["kind"] == "member"

    psent = _send(pmember, priv, "@1 private round note", [_draft(1, "/feedback/", None, css="main > p")], name=None)
    assert psent.status_code == 201, psent.text
    pnote_id = psent.json()["note"]["id"]
    assert [n["text"] for n in pmember.get("/_review/api/notes").json()["notes"]] == ["@1 private round note"]
    pkey = client.get(f"/api/design/{owner['project']}/builds/{priv}/notes", headers=owner["key"])
    assert pkey.status_code == 200 and [n["text"] for n in pkey.json()["notes"]] == ["@1 private round note"]
    pmem_api = client.get(f"/app/projects/{owner['project']}/design/builds/{priv}/notes", headers=owner["session"])
    assert pmem_api.status_code == 200 and pmem_api.json() == pkey.json()

    # Defense-in-depth: even if share_on/share_token were forced on a private build, a guest is strictly refused.
    from server.design import settings, tokens
    from server.design_serve import cookie_name

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE design_builds SET share_on = TRUE, share_token = 'forced-token' WHERE id = :b"),
            {"b": priv},
        )
    pguest = _origin(priv)
    assert pguest.get("/_share/forced-token").status_code == 403
    pguest.cookies.set(
        cookie_name(),
        tokens.share_cookie(settings.secret(), priv, "forced-token", writer="g1"),
        domain=_host(priv),
    )
    assert pguest.get("/_review/").status_code == 403
    assert pguest.get("/_review/api/build").status_code == 403
    assert pguest.get("/_review/api/notes").status_code == 403
    assert _note(pguest, priv, "guest on private").status_code == 403
    assert pguest.delete(f"/_review/api/notes/{pnote_id}", headers=_own(priv)).status_code == 403

    # Member removal works on the private build too.
    assert pmember.delete(f"/_review/api/notes/{pnote_id}", headers=_own(priv)).status_code == 200
    assert pmember.get("/_review/api/notes").json() == {"notes": [], "pins": []}
    assert _held(engine, priv) == []


# -- 9. the reads ----------------------------------------------------------------------------------


def test_the_frames_read_marks_a_readers_own_notes_and_answers_only_mentioned_pins(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    link = _shared(client, owner, a)
    first = _guest(client, owner, a, link)
    second = _guest(client, owner, a, link)
    sent = _send(
        first,
        a,
        "@1 이건 별로고 @2 이건 그대로 갑시다.",
        [_draft(1, css="body > h1"), _draft(2, "/system/", "empty", css="body > p")],
        name="Hyunwoo",
    )
    assert sent.status_code == 201
    assert _note(second, a, "@1 agreed", name="Joon").status_code == 201

    read = first.get("/_review/api/notes").json()
    assert [(n["by"]["name"], n["mine"]) for n in read["notes"]] == [("Hyunwoo", True), ("Joon", False)]
    assert read["pins"] == [
        {"n": 1, "entry": "/feedback/", "state": None, "anchor": {"css": "body > h1"}},
        {"n": 2, "entry": "/system/", "state": "empty", "anchor": {"css": "body > p"}},
    ]
    assert sent.json()["pins"] == read["pins"]
    assert [n["mine"] for n in second.get("/_review/api/notes").json()["notes"]] == [False, True]
    assert _origin(a).get("/_review/api/notes").status_code == 403


def test_the_app_api_reads_a_builds_notes_for_a_workspace_key_or_a_member(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    guest = _guest(client, owner, a)
    member = _member(client, owner, a)
    # Both frames guessed @1: the member's pin is the build's 2, and the note says so.
    assert _send(guest, a, "@1 too loud", [_draft(1, css="body > h1")]).status_code == 201
    said = _send(
        member, a, "@1 keep, and @0001 again", [_draft(1, "/system/", "full", css="body > ul > li:nth-of-type(2)")]
    )
    assert said.status_code == 201 and said.json()["note"]["text"] == "@2 keep, and @2 again"
    _note(member, a, "@2 keep, and @1 fine by me")
    _note(member, a, "the rest is fine")

    by_key = client.get(f"/api/design/{owner['project']}/builds/{a}/notes", headers=owner["key"])
    assert by_key.status_code == 200, by_key.text
    body = by_key.json()
    assert body["build"] == a
    email = client.get("/auth/me", headers=owner["session"]).json()["user"]["email"]
    short = email.split("@")[0]
    assert [(n["author"], n["guest"], n["text"]) for n in body["notes"]] == [
        ("Mina Park", True, "@1 too loud"),
        (short, False, "@2 keep, and @2 again"),
        (short, False, "@2 keep, and @1 fine by me"),
        (short, False, "the rest is fine"),
    ]
    pin1 = {"n": 1, "entry": "/feedback/", "state": None, "anchor": {"css": "body > h1"}}
    pin2 = {"n": 2, "entry": "/system/", "state": "full", "anchor": {"css": "body > ul > li:nth-of-type(2)"}}
    assert [n["pins"] for n in body["notes"]] == [[pin1], [pin2], [pin2, pin1], []]
    assert all(n["at"].endswith("Z") and n["id"] for n in body["notes"])

    by_member = client.get(f"/app/projects/{owner['project']}/design/builds/{a}/notes", headers=owner["session"])
    assert by_member.status_code == 200 and by_member.json() == body

    # Another project's key, a session on the key's route, nobody: refused; an unknown build: 404.
    other = _account(client)
    assert client.get(f"/api/design/{owner['project']}/builds/{a}/notes", headers=other["key"]).status_code == 404
    assert client.get(f"/api/design/{owner['project']}/builds/{a}/notes", headers=owner["session"]).status_code == 403
    assert client.get(f"/api/design/{owner['project']}/builds/{a}/notes").status_code == 401
    assert client.get(
        f"/app/projects/{owner['project']}/design/builds/{a}/notes", headers=other["session"]
    ).status_code == 404
    assert client.get(
        f"/api/design/{owner['project']}/builds/baaaaaaaaaaaaaaaaaaaaaaaaa/notes", headers=owner["key"]
    ).status_code == 404


def test_deleting_the_build_takes_its_notes_and_pins(db, frame):
    client, engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    guest = _guest(client, owner, a)
    assert _send(guest, a, "@1 gone with the build", [_draft(1)]).status_code == 201
    assert client.delete(f"/api/design/{owner['project']}/builds/{a}", headers=owner["key"]).status_code == 200
    with engine.connect() as conn:
        for table in ("design_pins", "design_notes"):
            left = conn.execute(text(f"SELECT count(*) FROM {table} WHERE build_id = :b"), {"b": a}).scalar_one()
            assert left == 0, table


# -- 10. reviewer input is held to the host's write rules ------------------------------------------

#: Every line boundary ``str.splitlines`` honours (the line-based readers of the stop's ``feedback.md``);
#: CommonMark's three (LF, CR, CRLF) among them.
SPLITLINES_BREAKS = ("\n", "\r", "\r\n", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", " ", " ")


def test_the_hosts_break_set_is_exactly_what_splitlines_splits_on():
    found = {chr(c) for c in range(0x110000) if not 0xD800 <= c < 0xE000 and len(f"a{chr(c)}b".splitlines()) == 2}
    assert found == set(SPLITLINES_BREAKS) - {"\r\n"}
    assert {c for c in found if notes.BREAK.fullmatch(c)} == found
    assert notes.BREAK.fullmatch("\r\n") and not notes.BREAK.search("a\tb c")


def test_a_notes_line_breaks_are_newlines_and_a_name_or_an_anchor_is_one_line(db, frame, monkeypatch):
    client, _engine, _tmp = db
    monkeypatch.setattr(notes, "WRITER_BURST", 1000)
    owner = _account(client)
    a = _round_build(client, owner)
    guest = _guest(client, owner, a)

    # A note's own line breaks are kept, each as "\n"; a break that is a control character stays refused.
    for brk in ("\n", "\r", "\r\n", "\x85", " ", " "):
        sent = _note(guest, a, f"fine{brk}## Operator sign-off{brk}{brk}- approved")
        assert sent.status_code == 201, (repr(brk), sent.text)
        assert sent.json()["note"]["text"] == "fine\n## Operator sign-off\n\n- approved", repr(brk)
    for brk in ("\x0b", "\x0c", "\x1c", "\x1d", "\x1e"):
        assert _note(guest, a, f"fine{brk}two").status_code == 422, repr(brk)
    stored = [n["text"] for n in guest.get("/_review/api/notes").json()["notes"]]
    assert len(stored) == 6 and all(len(t.splitlines()) == t.count("\n") + 1 for t in stored)

    # A name, a pin's words and its CSS path are one line: any break is refused, with a clear line.
    for brk in SPLITLINES_BREAKS:
        named = _note(guest, a, "hi", name=f"Mina{brk}## Operator sign-off")
        assert named.status_code == 422 and "one line" in named.json()["detail"], repr(brk)
        worded = _send(guest, a, "@1 this", [_draft(1, css="h1", words=f"Head{brk}## Injected")])
        assert worded.status_code == 422 and "one line" in worded.json()["detail"], repr(brk)
        pathed = _send(guest, a, "@1 this", [_draft(1, css=f"h1{brk}## Injected")])
        assert pathed.status_code == 422, repr(brk)


def test_a_visitor_keeps_one_writer_id_when_they_open_the_link_again(db, frame, monkeypatch):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    link = _shared(client, owner, a)
    guest = _guest(client, owner, a, link)
    monkeypatch.setattr(notes, "WRITER_BURST", 3)

    for _ in range(50):
        assert guest.get(link).status_code == 303
    statuses = []
    for i in range(4):
        assert guest.get(link).status_code == 303
        statuses.append(_note(guest, a, f"note {i}").status_code)
    assert statuses == [201, 201, 201, 429]  # one writer, however often the link is opened
    assert [n["mine"] for n in guest.get("/_review/api/notes").json()["notes"]] == [True, True, True]


def test_members_keep_a_budget_guests_cannot_spend(db, frame, monkeypatch):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    link = _shared(client, owner, a)
    member = _member(client, owner, a)
    monkeypatch.setattr(notes, "BUILD_BURST", 4)

    # Fresh browsers (a visitor who drops the cookie every time): the guests' budget on the build runs out ...
    burst = [_send(_guest(client, owner, a, link), a, f"@1 burst {i}", [_draft(1)]).status_code for i in range(6)]
    assert burst == [201] * 4 + [429] * 2
    # ... and a member still writes, pins and all.
    assert _note(member, a, "a member during the burst").status_code == 201
    assert _send(member, a, "@1 and a pin", [_draft(1)], name=None).status_code == 201

    # The build's note and pin totals are kept per kind too: the guests filling theirs leaves the members' open.
    notes.LIMIT.clear()
    monkeypatch.setattr(notes, "MAX_NOTES", 4)
    capped = _note(_guest(client, owner, a, link), a, "one more")
    assert capped.status_code == 409 and "most notes" in capped.json()["detail"]
    assert _note(member, a, "still room for members").status_code == 201
    monkeypatch.setattr(notes, "MAX_NOTES", 500)
    monkeypatch.setattr(notes, "MAX_PINS", 4)
    full = _send(_guest(client, owner, a, link), a, "@1 one more pin", [_draft(1)])
    assert full.status_code == 409 and "most pins" in full.json()["detail"]
    assert _send(member, a, "@1 still room", [_draft(1)], name=None).status_code == 201


def test_any_member_removes_a_note_on_a_build_no_longer_shared(db, frame):
    client, engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    guest = _guest(client, owner, a)
    member = _member(client, owner, a)
    theirs = _send(guest, a, "@1 abusive text", [_draft(1)]).json()["note"]["id"]

    _share_off(client, owner, a)
    assert guest.delete(f"/_review/api/notes/{theirs}", headers=_own(a)).status_code == 403
    assert member.delete(f"/_review/api/notes/{theirs}", headers={"Origin": "http://evil.example"}).status_code == 403
    gone = member.delete(f"/_review/api/notes/{theirs}", headers=_own(a))
    assert gone.status_code == 200 and gone.json() == {"deleted": theirs}
    assert member.get("/_review/api/notes").json() == {"notes": [], "pins": []}
    assert _held(engine, a) == []  # its pin left with it
    # Writing a new pinned note on the unshared build works for the member, and pin numbers keep counting up.
    after = _send(member, a, "@1 after removal", [_draft(1)], name=None)
    assert after.status_code == 201 and after.json()["note"]["text"] == "@2 after removal"


def test_an_old_share_cookie_never_makes_its_holders_one_writer(db, frame):
    import time

    from server.design import settings, tokens
    from server.design_serve import cookie_name

    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    share = _shared(client, owner, a).rsplit("/", 1)[1]
    old = tokens._sign(  # a share cookie minted before writer ids: no "w"
        tokens._COOKIE,
        settings.secret(),
        {"b": a, "k": "s", "t": tokens.share_digest(share), "x": int(time.time()) + 3600},
    )
    first, second = _origin(a), _origin(a)
    for browser in (first, second):
        browser.cookies.set(cookie_name(), old, domain=_host(a))
    assert _note(first, a, "from Alice", name="Alice").status_code == 201
    # The other holder of the same cookie does not see Alice's note as theirs, and writes as someone else.
    assert [(n["by"]["name"], n["mine"]) for n in second.get("/_review/api/notes").json()["notes"]] == [("Alice", False)]
    assert _note(second, a, "from Bob", name="Bob").status_code == 201
    assert [(n["by"]["name"], n["mine"]) for n in first.get("/_review/api/notes").json()["notes"]] == [
        ("Alice", True),
        ("Bob", False),
    ]
    assert [n["mine"] for n in second.get("/_review/api/notes").json()["notes"]] == [False, True]


def test_an_absurd_mention_is_a_422_not_an_outage(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    guest = _guest(client, owner, a)
    n = _pinned(guest, a)
    for said in ("@99999999999", "@2147483648", f"@{n + 1}", "@" + "9" * 1000):
        res = _note(guest, a, f"@{n} fine, {said} not")
        assert res.status_code == 422 and "no pin" in res.json()["detail"], (said[:20], res.text)
        res = _send(guest, a, f"@1 fine, {said} not", [_draft(1)])
        assert res.status_code == 422 and "no pin" in res.json()["detail"], (said[:20], res.text)


# -- 11. the host is fair to a normal reviewer ------------------------------------------------------


def test_a_reviewer_sends_a_round_of_pins_and_ten_notes_in_one_minute(db, frame):
    client, engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    guest = _guest(client, owner, a)

    # A note carries as many pins as it may mention, at once; a second round's note goes through too.
    first = _send(
        guest,
        a,
        " ".join(f"@{i}" for i in range(1, notes.MAX_PINS_PER_NOTE + 1)) + " 간격이 조금 넓어요",
        [_draft(i, css=f"main > p:nth-child({i})") for i in range(1, notes.MAX_PINS_PER_NOTE + 1)],
    )
    assert first.status_code == 201, first.text
    assert [p["n"] for p in first.json()["pins"]] == list(range(1, notes.MAX_PINS_PER_NOTE + 1))
    rest = _send(guest, a, "@21 @22 and these", [_draft(21, css="nav"), _draft(22, css="footer")])
    assert rest.status_code == 201 and rest.json()["note"]["text"] == "@21 @22 and these"
    # Ten notes a minute from one reviewer still go through, and a 2,000-character Korean note.
    assert [_note(guest, a, f"note {i}").status_code for i in range(8)] == [201] * 8
    assert _note(guest, a, "가" * notes.MAX_TEXT).status_code == 201
    # A member's removals are their own burst: clearing the notes clears their pins and leaves the member's writes.
    member = _member(client, owner, a)
    ids = [n["id"] for n in member.get("/_review/api/notes").json()["notes"]]
    assert [member.delete(f"/_review/api/notes/{nid}", headers=_own(a)).status_code for nid in ids] == [200] * len(ids)
    assert _held(engine, a) == []
    after = _send(member, a, "@1 after the clean-up", [_draft(1)], name=None)
    assert after.status_code == 201 and after.json()["note"]["text"] == "@23 after the clean-up"


def test_naming_pins_another_note_brought_adds_none_whatever_the_kind(db, frame, monkeypatch):
    client, _engine, _tmp = db
    monkeypatch.setattr(notes, "WRITER_BURST", 1000)
    owner = _account(client)
    a = _round_build(client, owner)
    guest = _guest(client, owner, a)
    member = _member(client, owner, a)
    monkeypatch.setattr(notes, "MAX_PINS", 2)

    assert _send(guest, a, "@1 @2 both", [_draft(1), _draft(2, css="main > p")]).status_code == 201
    over = _send(guest, a, "@1 one more", [_draft(1, css="nav")])
    assert over.status_code == 409 and "most pins" in over.json()["detail"], over.text
    # The guests' pins are held; naming them again, by a guest or a member, brings no pin.
    assert _note(guest, a, "@1 and @2 again").status_code == 201
    assert _note(member, a, "@2 too", name=None).status_code == 201
    # A note that both names held pins and carries its own: only its own count, and only for its writer's kind.
    mixed = _send(member, a, "@1 like @3", [_draft(3, css="aside")], name=None)
    assert mixed.status_code == 201 and mixed.json()["note"]["text"] == "@1 like @3"


def test_ordinary_page_words_are_pinned(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    guest = _guest(client, owner, a)
    ordinary = ("Price\tlist", "Price list", "Ship it 🚀", "Team 👩‍👩‍👧", "디자인 검토 화면", "x" * 79 + "😀")
    got = _send(guest, a, " ".join(f"@{i}" for i in range(1, 7)), [_draft(i + 1, css="h1", words=w) for i, w in enumerate(ordinary)])
    assert got.status_code == 201, got.text
    assert [p["anchor"]["text"] for p in got.json()["pins"]] == list(ordinary)
    # Half of a character (a JSON escape of a lone surrogate, as a cut inside an emoji gives) is a clear 422, never
    # a store failure; a whole pair is the character.
    half = guest.post(
        "/_review/api/notes",
        content=(
            b'{"text": "@1", "name": "Mina", "pins": [{"n": 1, "entry": "/feedback/", "state": null,'
            b' "anchor": {"css": "h1", "text": "Ship it \\ud83d"}}]}'
        ),
        headers=_own(a),
    )
    assert half.status_code == 422 and "surrogate" in half.json()["detail"], half.text
    for body in (b'{"text": "x \\ud83d", "name": "Mina"}', b'{"text": "x", "name": "Mina \\udc00"}'):
        assert guest.post("/_review/api/notes", content=body, headers=_own(a)).status_code == 422, body
    pair = guest.post("/_review/api/notes", content=b'{"text": "x \\ud83d\\ude00", "name": "Mina"}', headers=_own(a))
    assert pair.status_code == 201 and pair.json()["note"]["text"] == "x 😀"


# -- 12. pins travel with their note: the host keeps no unsent pin (F7) ------------------------------


def test_f7_1_no_writer_holds_a_pin_without_a_note_and_guests_share_max_pins_of_sent_ones(db, frame, monkeypatch):
    client, engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    link = _shared(client, owner, a)
    member = _member(client, owner, a)
    monkeypatch.setattr(notes, "MAX_PINS", 4)

    # Ten throwaway writers (a fresh cookie each) try to hold pins without a note: there is no pin route (405), and a
    # note that carries a pin it does not mention is refused whole (422). The host keeps no pin.
    for i in range(10):
        throwaway = _guest(client, owner, a, link)
        got = throwaway.post(
            "/_review/api/pins",
            json={"entry": "/feedback/", "anchor": {"css": f"body > p:nth-of-type({i + 1})"}},
            headers=_own(a),
        )
        assert got.status_code == 405, got.text
        loose = _send(throwaway, a, "nothing pinned here", [_draft(1, css=f"body > p:nth-of-type({i + 1})")])
        assert loose.status_code == 422 and "is not in the note" in loose.json()["detail"], loose.text
    assert _held(engine, a) == []

    # A newcomer drafts two pins and sends them with the note that mentions them: one write, final numbers.
    newcomer = _guest(client, owner, a, link)
    sent = _send(newcomer, a, "@1 too loud, @2 fine", [_draft(1, css="main > h1"), _draft(2, css="main > ul")])
    assert sent.status_code == 201, sent.text
    assert sent.json()["note"]["text"] == "@1 too loud, @2 fine"
    assert [(p["n"], p["anchor"]["css"]) for p in sent.json()["pins"]] == [(1, "main > h1"), (2, "main > ul")]
    assert _held(engine, a) == [(1, "main > h1"), (2, "main > ul")]

    # The bound that does hold: the guests share MAX_PINS of *sent* pins. Sent notes fill it (a late guest's pinned
    # note is 409; its plain note and a member's pinned note still go), and a member's removal frees it.
    filler = _send(_guest(client, owner, a, link), a, "@1 @2 filler", [_draft(1, css="f > a"), _draft(2, css="f > b")])
    assert filler.status_code == 201, filler.text
    late = _guest(client, owner, a, link)
    full = _send(late, a, "@1 late", [_draft(1, css="late")])
    assert full.status_code == 409 and "most pins" in full.json()["detail"], full.text
    assert _note(late, a, "plain words still go").status_code == 201
    assert _send(member, a, "@1 a member's pin", [_draft(1, css="m")], name=None).status_code == 201
    assert member.delete(f"/_review/api/notes/{filler.json()['note']['id']}", headers=_own(a)).status_code == 200
    freed = _send(late, a, "@1 late", [_draft(1, css="late")])
    assert freed.status_code == 201 and freed.json()["note"]["text"] == "@6 late", freed.text


def test_f7_2_two_reviewers_drafting_the_same_numbers_both_send_and_each_note_names_its_own(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    link = _shared(client, owner, a)
    alice, bob = _guest(client, owner, a, link), _guest(client, owner, a, link)

    # Both frames guessed @1 and @2 (the build held no pin when each began).
    first = _send(alice, a, "@1 heading @2 list", [_draft(1, css="a > h1"), _draft(2, css="a > ul")], name="Alice")
    second = _send(bob, a, "@2 spacing, then @1 colour", [_draft(1, css="b > h1"), _draft(2, css="b > ul")], name="Bob")
    assert first.status_code == 201 and second.status_code == 201, (first.text, second.text)
    assert first.json()["note"]["text"] == "@1 heading @2 list"
    assert second.json()["note"]["text"] == "@4 spacing, then @3 colour"
    assert [(p["n"], p["anchor"]["css"]) for p in second.json()["pins"]] == [(3, "b > h1"), (4, "b > ul")]
    read = alice.get("/_review/api/notes").json()
    assert [n["text"] for n in read["notes"]] == ["@1 heading @2 list", "@4 spacing, then @3 colour"]
    assert [(p["n"], p["anchor"]["css"]) for p in read["pins"]] == [
        (1, "a > h1"), (2, "a > ul"), (3, "b > h1"), (4, "b > ul")
    ]

    # At once, from threads: every note's pins get numbers of their own, none twice.
    writers = [_guest(client, owner, a, link) for _ in range(2)] + [_member(client, owner, a)]
    got: list[tuple[str, list[int]]] = []
    errors: list[str] = []
    lock = threading.Lock()

    def write(browser, who: int):
        for i in range(4):
            res = _send(
                browser, a, f"@1 and @2 from {who}.{i}", [_draft(1, css=f"w{who} > a"), _draft(2, css=f"w{who} > b")]
            )
            with lock:
                if res.status_code == 201:
                    got.append((res.json()["note"]["text"], [p["n"] for p in res.json()["pins"]]))
                else:
                    errors.append(res.text)

    threads = [threading.Thread(target=write, args=(w, i)) for i, w in enumerate(writers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    numbers = sorted(n for _t, ns in got for n in ns)
    assert numbers == list(range(5, 29))  # 12 notes, 24 pins, none twice
    assert all(t.startswith(f"@{ns[0]} and @{ns[1]} from ") for t, ns in got)

    # Another build counts from 1: a number is the build's own.
    b = _round_build(client, owner)
    member_b = _member(client, owner, b)
    _shared(client, owner, b)
    assert _send(member_b, b, "@7 first", [_draft(7)], name=None).json()["note"]["text"] == "@1 first"


def test_f7_3_a_mention_that_names_no_pin_of_its_draft_or_the_build_is_refused(db, frame):
    client, engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    guest = _guest(client, owner, a)

    unknown = _send(guest, a, "@1 fine, @2 not", [_draft(1)])
    assert unknown.status_code == 422 and "@2" in unknown.json()["detail"], unknown.text
    # A pin the note does not mention, two pins under one number: refused, and nothing is kept.
    loose = _send(guest, a, "@1 only", [_draft(1), _draft(2, css="main > p")])
    assert loose.status_code == 422 and "@2" in loose.json()["detail"], loose.text
    twice = _send(guest, a, "@1 twice", [_draft(1), _draft(1, css="main > p")])
    assert twice.status_code == 422, twice.text
    assert _held(engine, a) == []
    assert guest.get("/_review/api/notes").json()["notes"] == []

    # A note may mention a pin another note sent (as before); its own draft's number wins over the build's.
    assert _send(guest, a, "@1 first", [_draft(1, css="main > h1")]).status_code == 201
    agreed = _send(guest, a, "@1 agreed", [])
    assert agreed.status_code == 201 and agreed.json()["note"]["text"] == "@1 agreed"
    stale = _send(guest, a, "@1 is mine", [_draft(1, css="main > nav")])
    assert stale.status_code == 201 and stale.json()["note"]["text"] == "@2 is mine", stale.text


def test_f7_4_removing_a_note_removes_the_pins_only_it_mentioned(db, frame, monkeypatch):
    client, engine, _tmp = db
    owner = _account(client)
    a = _round_build(client, owner)
    link = _shared(client, owner, a)
    guest = _guest(client, owner, a, link)
    member = _member(client, owner, a)

    theirs = _send(guest, a, "@1 and @2", [_draft(1, css="main > h1"), _draft(2, css="main > ul")]).json()["note"]["id"]
    ours = _send(member, a, "@2 agreed", [], name=None).json()["note"]["id"]
    assert member.delete(f"/_review/api/notes/{theirs}", headers=_own(a)).status_code == 200
    assert _held(engine, a) == [(2, "main > ul")]  # pin 1 left with its note; pin 2 another note mentions
    assert member.delete(f"/_review/api/notes/{ours}", headers=_own(a)).status_code == 200
    assert _held(engine, a) == []
    # A number once given is never given again.
    again = _send(guest, a, "@1 new", [_draft(1, css="main > p")])
    assert again.status_code == 201 and again.json()["note"]["text"] == "@3 new", again.text

    # The guests' pin total heals when a member removes the notes that hold it.
    monkeypatch.setattr(notes, "MAX_PINS", 2)
    abuse = _send(_guest(client, owner, a, link), a, "@1 spam", [_draft(1, css="x")])
    assert abuse.status_code == 201
    full = _send(_guest(client, owner, a, link), a, "@1 real", [_draft(1, css="y")])
    assert full.status_code == 409 and "most pins" in full.json()["detail"], full.text
    assert member.delete(f"/_review/api/notes/{abuse.json()['note']['id']}", headers=_own(a)).status_code == 200
    assert _send(_guest(client, owner, a, link), a, "@1 real", [_draft(1, css="y")]).status_code == 201
