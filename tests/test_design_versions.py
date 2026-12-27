"""A design's versions: a publish names the build it revises, and the frame steps between them.

Postgres-gated like ``test_design_builds`` (whose fixture and helpers it uses, with the frame's
stand-in export from ``test_design_review``). Each rule has its test:

- ``0029`` adds ``design_builds.revises`` (``ON DELETE SET NULL``) and its downgrade drops it;
- an upload's ``revises`` must name a build of the same project (another project's, an unknown or a
  malformed id is a 422 and nothing is stored); deleting the earlier build leaves ``revises`` null;
  the publish never prunes the build it revises;
- a signed build is never pruned and never counted, also when the sign-off and the publish meet;
- the chain: what a build revises back to the first, then its next versions (``store.chain``);
- the frame's read answers the chain (number, build, published time, note count, the frame's
  address on each), and a visitor gets no address for a version whose share link is off;
- ``/_review/api/version`` moves a member (a fresh ticket) or a visitor (that build's share link)
  to another version's host, landing in its frame at the same page and state; nothing outside the
  chain;
- an earlier version takes no new notes or pins; its notes are still read, and any member removes one
  (a visitor none).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, make_url, text

from server.design import notes, store
from tests.test_design_builds import (  # noqa: F401 - the fixture
    _RAW_DSN,
    _account,
    _builds_on_disk,
    _enter,
    _host,
    _origin,
    _publish,
    db,
    numbered,
)
from tests.test_design_review import ROUND_FILES, ROUND_MANIFEST, _member, _shared, frame  # noqa: F401
from tests.test_design_notes import _draft, _guest, _note, _own, _send


@pytest.fixture(autouse=True)
def _fresh_limit():
    notes.LIMIT.clear()
    yield
    notes.LIMIT.clear()


def _publish_round(client, owner, revises: str | None = None):
    url = f"/api/design/{owner['project']}/builds"
    if revises is not None:
        url += f"?revises={revises}"
    from tests.test_design_builds import _tar

    return client.post(
        url,
        content=_tar(manifest=ROUND_MANIFEST, extra=ROUND_FILES),
        headers={**owner["key"], "Content-Type": "application/gzip"},
    )


def _version(client, owner, revises: str | None = None) -> str:
    res = _publish_round(client, owner, revises)
    assert res.status_code == 201, res.text
    assert res.json()["build"]["revises"] == revises
    return res.json()["build"]["id"]


def _revises_of(engine, build_id: str) -> str | None:
    with engine.connect() as conn:
        return conn.execute(text("SELECT revises FROM design_builds WHERE id = :i"), {"i": build_id}).scalar()


# -- 1. the migration --------------------------------------------------------------------------


@pytest.fixture
def scratch(monkeypatch):
    """A fresh scratch database, dropped after the test."""

    if not _RAW_DSN:
        pytest.skip("set KB_TEST_DATABASE_URL to a disposable Postgres to run the migration test")
    from alembic.config import Config

    base = make_url(_RAW_DSN).set(drivername="postgresql+psycopg")
    name = f"kb_versions_{uuid4().hex[:10]}"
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


def _has_revises(engine) -> bool:
    with engine.connect() as conn:
        return bool(conn.execute(text(
            "SELECT 1 FROM information_schema.columns WHERE table_name = 'design_builds' AND column_name = 'revises'"
        )).scalar())


def test_0029_adds_revises_set_null_on_delete_and_its_downgrade_drops_it(scratch):
    from alembic import command

    engine, cfg = scratch
    command.upgrade(cfg, "0028_design_notes")
    assert not _has_revises(engine)
    command.upgrade(cfg, "head")
    assert _has_revises(engine)
    with engine.connect() as conn:
        rule = conn.execute(text(
            "SELECT confdeltype FROM pg_constraint WHERE conname = 'fk_design_builds_revises_design_builds'"
        )).scalar()
    assert rule == "n"  # ON DELETE SET NULL
    command.downgrade(cfg, "0028_design_notes")
    assert not _has_revises(engine)
    command.upgrade(cfg, "head")
    assert _has_revises(engine)


# -- 2. the upload's revises -------------------------------------------------------------------


def test_a_revision_that_names_no_page_keeps_its_parents_round_and_marks_only_its_changes(db):
    from tests.test_design_builds import _tar

    client, _engine, _tmp = db
    owner = _account(client)

    def publish(manifest, revises=None):
        res = client.post(
            f"/api/design/{owner['project']}/builds" + (f"?revises={revises}" if revises else ""),
            content=_tar(manifest=manifest, extra=ROUND_FILES),
            headers={**owner["key"], "Content-Type": "application/gzip"},
        )
        assert res.status_code == 201, res.text
        return res.json()

    named = ROUND_MANIFEST["round"]["pages"]
    outside = next(p["entry"] for p in ROUND_MANIFEST["pages"] if p["entry"] not in named)
    bare = {k: v for k, v in ROUND_MANIFEST.items() if k != "round"}
    first = publish(ROUND_MANIFEST)
    assert first["round"] == named

    # The changed page outside the round joins it; nothing else of the build counts as changed.
    second = publish({**bare, "round": {"changes": {"pages": [outside]}}}, first["build"]["id"])
    assert sorted(second["round"]) == sorted([*named, outside])
    assert second["build"]["changes"] == {"pages": [outside], "states": {}}
    third = publish(bare, second["build"]["id"])
    assert third["round"] == second["round"] and third["build"]["changes"] is None

    # A first version with no round still lists everything.
    assert publish(bare)["round"] == []


def test_revises_must_name_a_build_of_the_same_project_and_a_deleted_one_leaves_it_null(db):
    client, engine, tmp = db
    owner = _account(client)
    other = _account(client)
    first = _version(client, owner)
    theirs = _version(client, other)
    on_disk = _builds_on_disk(tmp)

    for bad in (theirs, "b" + "a" * 25, "nope", "../x"):
        res = _publish_round(client, owner, revises=bad)
        assert res.status_code == 422, (bad, res.text)
        assert "no build of this project" in res.json()["detail"]
    assert _builds_on_disk(tmp) == on_disk  # nothing stored
    assert client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]).json()["builds"][0]["id"] == first

    second = _version(client, owner, revises=first)
    assert _revises_of(engine, second) == first
    # An empty revises is none.
    assert _publish_round(client, owner, revises="").json()["build"]["revises"] is None

    gone = client.delete(f"/api/design/{owner['project']}/builds/{first}", headers=owner["key"])
    assert gone.status_code == 200
    assert _revises_of(engine, second) is None
    listed = client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]).json()["builds"]
    assert {b["id"]: b["revises"] for b in listed}[second] is None


def test_a_publish_never_prunes_the_build_it_revises(db, monkeypatch):
    client, _engine, _tmp = db
    monkeypatch.setenv("KB_DESIGN_KEEP_BUILDS", "2")
    owner = _account(client)
    first = _version(client, owner)
    _version(client, owner)
    # Keeping two, a third publish prunes the oldest unshared build: not the one it revises.
    third = _version(client, owner, revises=first)
    ids = [b["id"] for b in client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]).json()["builds"]]
    assert first in ids and third in ids


# -- signed builds stay ---------------------------------------------------------------------------


def _sign(client, owner, build_id: str):
    return client.post(f"/api/design/{owner['project']}/builds/{build_id}/sign", headers=owner["key"])


def _ids(client, owner) -> list[str]:
    listed = client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]).json()["builds"]
    return [b["id"] for b in listed]


def test_a_signed_build_stays_after_twelve_more_with_the_ten_newest_others(db):
    client, _engine, tmp = db
    owner = _account(client)
    signed = _version(client, owner)
    marked = _sign(client, owner, signed)
    assert marked.status_code == 200, marked.text
    assert marked.json()["build"] == signed and marked.json()["signed_at"].endswith("Z")

    later = [_version(client, owner) for _ in range(12)]
    assert _ids(client, owner) == [*reversed(later[2:]), signed]
    assert set(_builds_on_disk(tmp)) == {signed, *later[2:]}
    assert _member(client, owner, signed).get("/system/").status_code == 200
    listed = client.get(f"/app/projects/{owner['project']}/design/builds", headers=owner["session"]).json()["builds"]
    assert {b["id"]: b["signed_at"] for b in listed}[signed] == marked.json()["signed_at"]
    assert all(b["signed_at"] is None for b in listed if b["id"] != signed)

    # Marking it again answers the first time; the deliberate delete still works.
    assert _sign(client, owner, signed).json() == marked.json()
    assert client.delete(f"/api/design/{owner['project']}/builds/{signed}", headers=owner["key"]).status_code == 200
    assert signed not in _ids(client, owner) and signed not in _builds_on_disk(tmp)
    assert _sign(client, owner, signed).status_code == 404


def test_only_the_projects_own_workspace_key_marks_a_build(db):
    client, _engine, _tmp = db
    owner, other = _account(client), _account(client)
    a = _version(client, owner)
    url = f"/api/design/{owner['project']}/builds/{a}/sign"
    assert client.post(url).status_code == 401
    assert client.post(url, headers=owner["session"]).status_code == 403
    assert client.post(url, headers=other["key"]).status_code == 404
    assert _sign(client, other, a).status_code == 404  # their project holds no such build
    assert _sign(client, owner, "nope").status_code == 404
    assert client.get(url, headers=owner["key"]).status_code == 405
    assert client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]).json()["builds"][0]["signed_at"] is None


@pytest.mark.parametrize("marks", ["sign", "share"])
def test_a_build_marked_after_the_prune_chose_it_stays(db, monkeypatch, marks):
    """The publish has made its list; the sign-off (or the share) lands before its delete."""

    client, _engine, tmp = db
    monkeypatch.setenv("KB_DESIGN_KEEP_BUILDS", "1")
    owner = _account(client)
    first = _version(client, owner)
    real = store.prune
    chosen: list[str] = []

    async def marked_in_between(project_id, builds):
        chosen.extend(b.id for b in builds)
        for build in builds:
            if marks == "sign":
                assert await store.sign(project_id, build.id) is not None
            else:
                assert await store.set_share(project_id, build.id, True) is not None
        return await real(project_id, builds)

    monkeypatch.setattr(store, "prune", marked_in_between)
    second = _version(client, owner)
    assert chosen == [first]
    assert _ids(client, owner) == [second, first] and set(_builds_on_disk(tmp)) == {first, second}


@pytest.mark.parametrize("commits", [True, False])
def test_a_prune_waits_for_a_sign_off_that_holds_the_row(db, commits):
    """The mark is written and not yet committed when the prune reaches the build: the prune waits, then reads the
    row as the sign-off left it."""

    import asyncio
    import threading
    import time
    from uuid import UUID

    client, engine, _tmp = db
    owner = _account(client)
    pid = UUID(owner["project"])
    a = _version(client, owner)
    removed: list[list[str]] = []
    with engine.connect() as holder:
        sign = holder.begin()
        holder.execute(text("UPDATE design_builds SET signed_at = now() WHERE id = :i"), {"i": a})
        prune = threading.Thread(
            target=lambda: removed.append(asyncio.run(store.prune(pid, [store.PrunableRow(a, None, datetime.now(UTC), False)])))
        )
        prune.start()
        deadline = time.monotonic() + 10
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as watch:
            while not watch.execute(
                text("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' AND datname = current_database()")
            ).scalar():
                assert prune.is_alive() and time.monotonic() < deadline, "the prune never waited"
                time.sleep(0.02)
        sign.commit() if commits else sign.rollback()
        prune.join(10)
    assert removed == ([[]] if commits else [[a]])
    assert (a in _ids(client, owner)) is commits


def test_a_sign_off_that_comes_after_the_prunes_delete_finds_no_build(db):
    import asyncio
    from uuid import UUID

    client, _engine, _tmp = db
    owner = _account(client)
    a = _version(client, owner)
    assert asyncio.run(store.prune(UUID(owner["project"]), [store.PrunableRow(a, None, datetime.now(UTC), False)])) == [a]
    gone = _sign(client, owner, a)
    assert gone.status_code == 404 and gone.json()["detail"] == "build not found"


def test_pruning_never_counts_a_signed_build_and_counts_a_shared_one():
    def row(n: int, *, signed: bool = False, shared: bool = False) -> store.PrunableRow:
        at = datetime(2026, 12, 1, tzinfo=UTC) + timedelta(hours=n)
        return store.PrunableRow(f"b{n}", None, at, shared, at if signed else None)

    def dropped(rows, keep, **kwargs):
        return [r.id for r in store.prunable(list(reversed(rows)), keep, **kwargs)]  # oldest first in, newest first read

    assert dropped([row(1, signed=True), row(2), row(3)], 3) == []
    assert dropped([row(1, signed=True), row(2), row(3), row(4)], 3) == ["b2"]
    assert dropped([row(n, signed=True) for n in range(1, 30)], 1) == []
    assert dropped([row(1, shared=True), row(2), row(3)], 3) == ["b2"]
    assert dropped([row(1, signed=True, shared=True), row(2), row(3)], 2, keep_id="b2") == ["b3"]


def test_0032_adds_the_nullable_mark_that_an_older_copy_never_names(scratch):
    from alembic import command

    engine, cfg = scratch
    command.upgrade(cfg, "0031_design_round_metadata")
    org, project = uuid4(), uuid4()
    insert = text(
        "INSERT INTO design_builds (id, name, project_id, size_bytes, file_count, manifest) VALUES (:i, :n, :p, 10, 1, '{}')"
    )
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO tenants (id, name) VALUES (:id, 'Org')"), {"id": org})
        conn.execute(text("INSERT INTO projects (id, tenant_id, name) VALUES (:id, :t, 'default')"), {"id": project, "t": org})
        conn.execute(insert, {"i": "b-before", "n": "quiet-before-000001", "p": project})
    command.upgrade(cfg, "head")
    with engine.begin() as conn:
        conn.execute(insert, {"i": "b-after", "n": "quiet-after-000001", "p": project})  # as the older copy writes one
        assert conn.execute(text("SELECT id, signed_at FROM design_builds ORDER BY id")).all() == [
            ("b-after", None), ("b-before", None),
        ]
        nullable = conn.execute(text(
            "SELECT is_nullable, data_type FROM information_schema.columns "
            "WHERE table_name = 'design_builds' AND column_name = 'signed_at'"
        )).one()
        assert nullable == ("YES", "timestamp with time zone")
    command.downgrade(cfg, "0031_design_round_metadata")
    command.upgrade(cfg, "head")


# -- 3. the chain --------------------------------------------------------------------------------


def test_the_chain_walks_back_to_the_first_and_forward_by_the_newest_next_version():
    t0 = datetime(2026, 12, 1, tzinfo=UTC)
    at = [t0 + timedelta(minutes=i) for i in range(8)]
    rows = [
        ("a", None, at[0]),
        ("b", "a", at[1]),
        ("c", "b", at[2]),
        ("x", None, at[3]),  # another design
        ("d", "b", at[4]),  # b revised twice: the newer one, d, is the chain's
        ("e", "d", at[5]),
        ("f", "gone", at[6]),  # revises a build not in the project's rows (pruned since)
    ]
    assert store.chain(rows, "a") == ["a", "b", "d", "e"]
    assert store.chain(rows, "e") == ["a", "b", "d", "e"]
    assert store.chain(rows, "c") == ["a", "b", "c"]  # c is an earlier version's branch: its own line
    assert store.chain(rows, "x") == ["x"]
    assert store.chain(rows, "f") == ["f"]
    assert store.chain(rows, "missing") == []
    # A cycle (never made by an upload) still ends.
    assert store.chain([("p", "q", at[0]), ("q", "p", at[1])], "p") == ["q", "p"]


# -- 4. the frame's read --------------------------------------------------------------------------


def test_the_frames_read_answers_the_version_chain_with_numbers_notes_and_addresses(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    v1 = _version(client, owner)
    _shared(client, owner, v1)
    member1 = _member(client, owner, v1)
    assert _send(member1, v1, "@1 too loud", [_draft(1)], name=None).status_code == 201
    assert _note(member1, v1, "and the rest is fine", name=None).status_code == 201
    v2 = _version(client, owner, revises=v1)
    v3 = _version(client, owner, revises=v2)

    read = _member(client, owner, v2, exact=True).get("/_review/api/build").json()["versions"]
    assert read["open"] == 2
    assert [(v["n"], v["build"], v["notes"], v["frame"]) for v in read["list"]] == [
        (1, v1, 2, f"/_review/api/version?build={v1}"),
        (2, v2, 0, "/_review/"),
        (3, v3, 0, f"/_review/api/version?build={v3}"),
    ]
    stamps = [datetime.fromisoformat(v["at"].replace("Z", "+00:00")) for v in read["list"]]
    assert stamps == sorted(stamps)

    # A visitor of v3's share link: v1 is shared (an address), v2 is not (none).
    link3 = _shared(client, owner, v3)
    guest = _guest(client, owner, v3, link3)
    seen = guest.get("/_review/api/build").json()["versions"]
    assert seen["open"] == 3
    assert [v["frame"] for v in seen["list"]] == [f"/_review/api/version?build={v1}", None, "/_review/"]


def test_a_signed_version_is_true_in_both_reads_and_a_visitor_gets_the_word_alone(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    v1 = _version(client, owner)
    v2 = _version(client, owner, revises=v1)
    marked = _sign(client, owner, v1).json()["signed_at"]
    email = client.get("/auth/me", headers=owner["session"]).json()["user"]["email"]

    own = client.get(f"/app/projects/{owner['project']}/design/builds/{v2}", headers=owner["session"]).json()
    assert [(v["n"], v["signed"]) for v in own["versions"]] == [(1, True), (2, False)]
    read = _member(client, owner, v2).get("/_review/api/build").json()["versions"]
    assert [(v["n"], v["signed"]) for v in read["list"]] == [(1, True), (2, False)]

    guest = _guest(client, owner, v2, _shared(client, owner, v2))
    answer = guest.get("/_review/api/build")
    seen = answer.json()["versions"]
    assert [v["signed"] for v in seen["list"]] == [True, False]
    assert {key for v in seen["list"] for key in v} == {"n", "build", "at", "title", "notes", "changes", "signed", "frame"}
    assert "signed_at" not in answer.text and marked not in answer.text
    assert email not in answer.text and email.split("@")[0] not in answer.text


# -- 5. stepping between versions ------------------------------------------------------------------


def test_stepping_moves_a_member_by_a_ticket_and_a_visitor_by_the_share_link_to_the_same_page(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    v1 = _version(client, owner)
    v2 = _version(client, owner, revises=v1)
    unrelated = _version(client, owner)
    member = _member(client, owner, v2)

    step = member.get(f"/_review/api/version?build={v1}&page=/system/&state=full")
    assert step.status_code == 303
    where = urlsplit(step.headers["location"])
    assert where.netloc == _host(v1) and where.path == "/_open"
    assert parse_qs(where.query)["next"] == ["/_review/?page=%2Fsystem%2F&state=full"]
    # On v1's host the ticket lets the member in, landing in its frame at that page and state.
    there = _origin(v1)
    landed = _enter(there, step.headers["location"])
    assert landed.status_code == 303 and landed.headers["location"] == "/_review/?page=%2Fsystem%2F&state=full"
    assert there.get("/_review/api/build").json()["versions"]["open"] == 1
    # And back to v2, with no page asked: the frame's first.
    # The width the page is laid out at goes along; one the frame does not know is dropped, and so is a bare one.
    for asked, kept in [("tablet", "&width=tablet"), ("phone", "&width=phone"), ("desktop", ""), ("900", ""), ("", "")]:
        step = member.get(f"/_review/api/version?build={v1}&page=/system/&state=full&width={asked}")
        assert parse_qs(urlsplit(step.headers["location"]).query)["next"] == [
            f"/_review/?page=%2Fsystem%2F&state=full{kept}"
        ]
        landed = _enter(_origin(v1), step.headers["location"])
        assert landed.status_code == 303
        assert landed.headers["location"] == f"/_review/?page=%2Fsystem%2F&state=full{kept}"
    back = there.get(f"/_review/api/version?build={v2}")
    assert back.status_code == 303 and parse_qs(urlsplit(back.headers["location"]).query)["next"] == ["/_review/"]

    # Nothing outside the chain, nothing malformed.
    for bad in (unrelated, "nope", ""):
        assert member.get(f"/_review/api/version?build={bad}").status_code == 404

    # A visitor of v2: v1 unshared is a 404; shared, its share link.
    link2 = _shared(client, owner, v2)
    guest = _guest(client, owner, v2, link2)
    assert guest.get(f"/_review/api/version?build={v1}").status_code == 404
    link1 = _shared(client, owner, v1)
    step = guest.get(f"/_review/api/version?build={v1}&page=/feedback/")
    assert step.status_code == 303
    where = urlsplit(step.headers["location"])
    assert where.netloc == _host(v1) and where.path == link1
    visitor = _origin(v1)
    landed = visitor.get(f"{where.path}?{where.query}")
    assert landed.status_code == 303 and landed.headers["location"] == "/_review/?page=%2Ffeedback%2F"
    assert visitor.get("/_review/api/build").json()["viewer"]["kind"] == "guest"
    # Writes only answer POST: the step is a read.
    assert member.post(f"/_review/api/version?build={v1}", headers=_own(v2)).status_code == 405


# -- 6. an earlier version is read only ------------------------------------------------------------


def test_an_earlier_version_takes_no_new_notes_or_pins_its_notes_still_read_and_a_member_removes_one(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)
    v1 = _version(client, owner)
    link1 = _shared(client, owner, v1)
    member = _member(client, owner, v1)
    guest = _guest(client, owner, v1, link1)
    said = _send(guest, v1, "@1 smaller, please", [_draft(1)])
    assert said.status_code == 201
    note_id = said.json()["note"]["id"]
    kept = _note(guest, v1, "a second note").json()["note"]["id"]

    v2 = _version(client, owner, revises=v1)
    late = [_draft(1, css="main > p")]
    for res in (
        _send(guest, v1, "@1 late", late),
        _note(guest, v1, "late"),
        _send(member, v1, "@1 late", late, name=None),
        _note(member, v1, "late", name=None),
    ):
        assert res.status_code == 403 and "earlier version" in res.json()["detail"]
    # Its notes are still read, by both, and through the app API.
    both = ["@1 smaller, please", "a second note"]
    for browser in (guest, member):
        got = browser.get("/_review/api/notes").json()
        assert [n["text"] for n in got["notes"]] == both and [p["n"] for p in got["pins"]] == [1]
    api = client.get(f"/api/design/{owner['project']}/builds/{v1}/notes", headers=owner["key"]).json()
    assert [n["text"] for n in api["notes"]] == both
    # Any member removes any note, an earlier version's included (an abusive note never stays for good); a visitor
    # removes none, and only from the build's own frame.
    refused = guest.delete(f"/_review/api/notes/{note_id}", headers=_own(v1))
    assert refused.status_code == 403 and "member" in refused.json()["detail"]
    assert member.delete(f"/_review/api/notes/{note_id}", headers={"Origin": "http://evil.example"}).status_code == 403
    removal = member.delete(f"/_review/api/notes/{note_id}", headers=_own(v1))
    assert removal.status_code == 200 and removal.json() == {"deleted": note_id}
    assert [n["id"] for n in member.get("/_review/api/notes").json()["notes"]] == [kept]
    # Sharing off on the earlier version: a member still removes, writing stays refused as earlier, and guests are out.
    off = client.post(
        f"/app/projects/{owner['project']}/design/builds/{v1}/share", json={"on": False}, headers=owner["session"]
    )
    assert off.status_code == 200, off.text
    assert guest.get("/_review/api/notes").status_code == 403
    assert _note(guest, v1, "guest unshared earlier").status_code == 403
    assert member.delete(f"/_review/api/notes/{kept}", headers=_own(v1)).status_code == 200
    assert member.get("/_review/api/notes").json()["notes"] == []
    for res in (_send(member, v1, "@1 still late", late, name=None), _note(member, v1, "still late", name=None)):
        assert res.status_code == 403 and "earlier version" in res.json()["detail"], res.text

    # The newest takes member notes even while unshared, and pins count from 1 again: a version is a build.
    member2 = _member(client, owner, v2)
    assert member2.get("/_review/api/build").json()["shared"] is False
    first2 = _send(member2, v2, "@5 first here", [_draft(5)], name=None)
    assert first2.status_code == 201 and first2.json()["note"]["text"] == "@1 first here"
    assert _origin(v2).get("/_review/api/notes").status_code == 403

    # With v2 deleted, unshared v1 is the newest again and takes member notes without sharing.
    assert client.delete(f"/api/design/{owner['project']}/builds/{v2}", headers=owner["key"]).status_code == 200
    back = _send(member, v1, "@1 back again", [_draft(1)], name=None)
    assert back.status_code == 201, back.text
    assert guest.get("/_review/api/notes").status_code == 403
    assert _note(guest, v1, "still unshared for guest").status_code == 403


# -- 7. P170 round metadata: migration 0031, titles, changes, store integrity, latest-version entry ------


def _has_round_metadata(engine) -> set[str]:
    with engine.connect() as conn:
        return set(
            conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'design_builds' AND column_name IN ('title', 'changes')"
                )
            ).scalars()
        )


def test_0031_adds_nullable_title_and_changes_preserves_legacy_nulls_and_downgrades_cleanly(scratch):
    from alembic import command

    engine, cfg = scratch
    command.upgrade(cfg, "0030_design_last_pin")
    assert _has_round_metadata(engine) == set()

    org, project = uuid4(), uuid4()
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO tenants (id, name) VALUES (:id, 'LegacyOrg')"), {"id": org})
        conn.execute(
            text("INSERT INTO projects (id, tenant_id, name) VALUES (:id, :t, 'default')"),
            {"id": project, "t": org},
        )
        conn.execute(
            text(
                "INSERT INTO design_builds (id, name, project_id, size_bytes, file_count, manifest) "
                "VALUES ('b-legacy', 'quiet-legacy-000001', :p, 10, 1, '{}')"
            ),
            {"p": project},
        )

    command.upgrade(cfg, "head")
    assert _has_round_metadata(engine) == {"title", "changes"}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0032_design_signed_at"
        row = conn.execute(text("SELECT title, changes FROM design_builds WHERE id = 'b-legacy'")).one()
        assert row == (None, None)

    command.downgrade(cfg, "0030_design_last_pin")
    assert _has_round_metadata(engine) == set()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0030_design_last_pin"
        assert conn.execute(text("SELECT count(*) FROM design_builds WHERE id = 'b-legacy'")).scalar_one() == 1

    command.upgrade(cfg, "head")
    assert _has_round_metadata(engine) == {"title", "changes"}

    # Idempotency: pre-existing title/changes columns do not break upgrading from 0030 -> 0031.
    command.downgrade(cfg, "0030_design_last_pin")
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE design_builds ADD COLUMN title TEXT"))
        conn.execute(text("UPDATE design_builds SET title = 'Preexisting' WHERE id = 'b-legacy'"))
    command.upgrade(cfg, "head")
    assert _has_round_metadata(engine) == {"title", "changes"}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT title, changes FROM design_builds WHERE id = 'b-legacy'")).one() == (
            "Preexisting",
            None,
        )


def _publish_custom(
    client,
    owner,
    *,
    manifest: dict | None = None,
    extra: dict[str, bytes] | None = None,
    revises: str | None = None,
    title: str | None = None,
):
    from urllib.parse import urlencode
    from tests.test_design_builds import _tar

    params: dict[str, str] = {}
    if revises is not None:
        params["revises"] = revises
    if title is not None:
        params["title"] = title
    url = f"/api/design/{owner['project']}/builds"
    if params:
        url += "?" + urlencode(params)
    return client.post(
        url,
        content=_tar(manifest=manifest if manifest is not None else ROUND_MANIFEST, extra=extra or ROUND_FILES),
        headers={**owner["key"], "Content-Type": "application/gzip"},
    )


def test_publish_title_precedence_inheritance_validation_and_deterministic_changes(db):
    from server.design import names as host_names

    client, _engine, tmp = db
    owner = _account(client)

    # v1: title from manifest.round.title, explicit changes ignored on v1 (always null), random host subdomain preserved.
    v1_manifest = {
        **ROUND_MANIFEST,
        "round": {
            "pages": ["/feedback/", "/system/"],
            "title": "  Design   Round\nPolish  ",
            "changes": {"pages": ["/feedback/"]},
        },
    }
    res1 = _publish_custom(client, owner, manifest=v1_manifest)
    assert res1.status_code == 201, res1.text
    b1 = res1.json()["build"]
    assert b1["title"] == "Design Round Polish"
    assert b1["changes"] is None
    assert b1["version"] == {"n": 1, "total": 1, "latest_id": b1["id"]}
    assert host_names.is_name(b1["name"])

    # Invalid title or invalid explicit changes -> 422 before storing anything.
    on_disk = _builds_on_disk(tmp)
    assert _publish_custom(client, owner, title="x" * 121).status_code == 422
    assert _publish_custom(client, owner, title="bad\x00char").status_code == 422
    bad_page = {**ROUND_MANIFEST, "round": {"pages": ["/feedback/"], "changes": {"pages": ["/missing/"]}}}
    assert _publish_custom(client, owner, manifest=bad_page, revises=b1["id"]).status_code == 422
    bad_state = {**ROUND_MANIFEST, "round": {"pages": ["/system/"], "changes": {"states": {"/system/": ["ghost"]}}}}
    assert _publish_custom(client, owner, manifest=bad_state, revises=b1["id"]).status_code == 422
    assert _builds_on_disk(tmp) == on_disk

    # v2: inherits parent title when omitted; changing raw HTML bytes alone produces changes=None (no HTML hashing).
    res2 = _publish_custom(
        client,
        owner,
        manifest=ROUND_MANIFEST,
        extra={**ROUND_FILES, "feedback/index.html": b"<title>feedback changed bytes v2</title>"},
        revises=b1["id"],
    )
    assert res2.status_code == 201, res2.text
    b2 = res2.json()["build"]
    assert b2["title"] == "Design Round Polish"
    assert b2["changes"] is None
    assert b2["version"] == {"n": 2, "total": 2, "latest_id": b2["id"]}

    # v3: ?title= overrides manifest.round.title and parent; unions explicit changes + manifest structural diff.
    # Adding /summary/ to the round is detected; an out-of-round page /ignored/ does NOT leak into changes.
    v3_manifest = numbered({
        **ROUND_MANIFEST,
        "pages": [
            *ROUND_MANIFEST["pages"][:1],
            {
                "name": "System",
                "route": "/system",
                "entry": "/system/",
                "states": [
                    {"key": "empty", "label": "Empty"},
                    {"key": "full", "label": "Full"},
                    {"key": "loading", "label": "Loading"},
                ],
            },
            ROUND_MANIFEST["pages"][2],
            {"name": "Summary", "entry": "/summary/"},
            {"name": "Ignored", "entry": "/ignored/"},
        ],
        "round": {
            "pages": ["/feedback/", "/system/", "/summary/"],
            "title": "Should Be Overridden",
            "changes": {"pages": ["/feedback/"], "states": {"/system/": ["full"]}},
        },
    })
    res3 = _publish_custom(
        client,
        owner,
        manifest=v3_manifest,
        extra={**ROUND_FILES, "summary/index.html": b"<title>summary</title>", "ignored/index.html": b"<title>ignored</title>"},
        revises=b2["id"],
        title="Query Wins Title",
    )
    assert res3.status_code == 201, res3.text
    b3 = res3.json()["build"]
    assert b3["title"] == "Query Wins Title"
    assert b3["changes"] == {
        "pages": ["/feedback/", "/system/", "/summary/"],
        "states": {"/system/": ["full", "loading"]},
    }
    assert b3["version"] == {"n": 3, "total": 3, "latest_id": b3["id"]}

    # Explicit out-of-round change is refused with 422 before storing anything.
    bad_out_of_round = {
        **ROUND_MANIFEST,
        "round": {"pages": ["/feedback/"], "changes": {"pages": ["/system/"]}},
    }
    before_bad = _builds_on_disk(tmp)
    assert _publish_custom(client, owner, manifest=bad_out_of_round, revises=b3["id"]).status_code == 422
    assert _builds_on_disk(tmp) == before_bad


def test_store_lightweight_queries_chain_summaries_delete_reparent_and_pruning(db):
    import asyncio
    from uuid import UUID
    from sqlalchemy import event
    import server.persistence.engine as engine_mod

    client, engine, _tmp = db
    owner = _account(client)
    pid = UUID(owner["project"])

    v1 = _publish_custom(client, owner, title="Chain A").json()["build"]["id"]
    v2 = _publish_custom(client, owner, revises=v1).json()["build"]["id"]
    v3a = _publish_custom(client, owner, revises=v2).json()["build"]["id"]
    v3b = _publish_custom(client, owner, revises=v2).json()["build"]["id"]
    v4 = _publish_custom(client, owner, revises=v3b).json()["build"]["id"]

    # Capture raw SQL sent to Postgres for versions(), prunable_rows(), and list_summaries().
    captured: list[str] = []

    def _on_sql(_conn, _cursor, statement, _parameters, _context, _executemany):
        captured.append(statement)

    sync_eng = engine_mod._engine.sync_engine
    event.listen(sync_eng, "before_cursor_execute", _on_sql)
    try:
        captured.clear()
        vers_v4 = asyncio.run(store.versions(pid, v4))
        assert captured and all("manifest" not in sql.lower() for sql in captured), captured

        captured.clear()
        prows = asyncio.run(store.prunable_rows(pid))
        assert captured and all("manifest" not in sql.lower() for sql in captured), captured

        captured.clear()
        summaries = asyncio.run(store.list_summaries(pid))
        assert len(captured) == 1
        sql_lower = captured[0].lower()
        assert "jsonb_typeof" in sql_lower and "jsonb_array_length" in sql_lower
        assert ", design_builds.manifest," not in sql_lower and ", design_builds.manifest " not in sql_lower
    finally:
        event.remove(sync_eng, "before_cursor_execute", _on_sql)

    # list_summaries() matches versions() identically under branched revises.
    by_id = {s.id: s for s in summaries}
    assert by_id[v1].page_count == len(ROUND_MANIFEST["pages"])
    assert by_id[v1].has_options is True
    assert by_id[v1].recording_name == "sample"
    assert [(v.n, v.id) for v in vers_v4] == [(1, v1), (2, v2), (3, v3b), (4, v4)]
    assert by_id[v4].version == store.VersionSummary(n=4, total=4, latest_id=v4)
    assert by_id[v1].version == store.VersionSummary(n=1, total=4, latest_id=v4)
    assert by_id[v3a].version == store.VersionSummary(n=3, total=3, latest_id=v3a)

    # prunable() deprioritizes active_chain and never selects keep_id.
    other_old = _publish_custom(client, owner, title="Other").json()["build"]["id"]
    prows = asyncio.run(store.prunable_rows(pid))
    active = {v1, v2, v3b, v4}
    picked = store.prunable(prows, keep=5, active_chain=active, keep_id=v4)
    assert [p.id for p in picked] == [v3a, other_old]

    # Deleting intermediate v2 re-parents BOTH branched children v3a and v3b to v1 inside one tx.
    assert client.delete(f"/api/design/{owner['project']}/builds/{v2}", headers=owner["key"]).status_code == 200
    assert _revises_of(engine, v3a) == v1
    assert _revises_of(engine, v3b) == v1

    # Consecutive pruning of v3b keeps v4 attached to v1.
    removed = asyncio.run(store.prune(pid, [store.PrunableRow(v3b, v1, datetime.now(UTC), False)]))
    assert removed == [v3b]
    assert _revises_of(engine, v4) == v1


def test_deleting_root_build_clears_promoted_child_changes_while_intermediate_delete_preserves_them(db):
    """Deleting root v1 promotes v2 to root with revises=NULL and changes=NULL; deleting intermediate keeps changes."""

    client, engine, _tmp = db
    owner = _account(client)

    v1 = _publish_custom(client, owner, title="Checkout").json()["build"]["id"]
    v2_manifest = {
        **ROUND_MANIFEST,
        "round": {"pages": ["/feedback/", "/system/"], "changes": {"pages": ["/feedback/"]}},
    }
    v2 = _publish_custom(client, owner, manifest=v2_manifest, revises=v1).json()["build"]["id"]
    v3_manifest = {
        **ROUND_MANIFEST,
        "round": {"pages": ["/feedback/", "/system/"], "changes": {"states": {"/system/": ["full"]}}},
    }
    v3 = _publish_custom(client, owner, manifest=v3_manifest, revises=v2).json()["build"]["id"]

    # Deleting intermediate v2 re-parents v3 to v1 and preserves v3.changes.
    assert client.delete(f"/api/design/{owner['project']}/builds/{v2}", headers=owner["key"]).status_code == 200
    assert _revises_of(engine, v3) == v1
    listed = {
        b["id"]: b
        for b in client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]).json()["builds"]
    }
    assert listed[v3]["changes"] == {"pages": ["/system/"], "states": {"/system/": ["full"]}}

    # Deleting root v1 promotes v3 to root (revises=NULL) and clears v3.changes to SQL NULL.
    assert client.delete(f"/api/design/{owner['project']}/builds/{v1}", headers=owner["key"]).status_code == 200
    assert _revises_of(engine, v3) is None
    with engine.connect() as conn:
        is_sql_null = conn.execute(
            text("SELECT changes IS NULL FROM design_builds WHERE id = :i"), {"i": v3}
        ).scalar_one()
    assert is_sql_null is True
    listed_after = {
        b["id"]: b
        for b in client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]).json()["builds"]
    }
    assert listed_after[v3]["revises"] is None
    assert listed_after[v3]["changes"] is None
    assert listed_after[v3]["version"] == {"n": 1, "total": 1, "latest_id": v3}


def test_members_api_review_api_share_list_and_latest_version_redirects(db, frame):
    client, _engine, _tmp = db
    owner = _account(client)

    v1 = _publish_custom(client, owner, title="Checkout Flow").json()["build"]["id"]
    v2_manifest = {
        **ROUND_MANIFEST,
        "round": {
            "pages": ["/feedback/", "/system/"],
            "changes": {"states": {"/system/": ["full"]}},
        },
    }
    v2 = _publish_custom(client, owner, manifest=v2_manifest, revises=v1).json()["build"]["id"]
    v3 = _publish_custom(client, owner, revises=v2, title="Checkout Flow v3").json()["build"]["id"]

    # Both key-facing and member list endpoints expose title, version, and changes without detoasting manifest.
    for res_list in (
        client.get(f"/api/design/{owner['project']}/builds", headers=owner["key"]),
        client.get(f"/app/projects/{owner['project']}/design/builds", headers=owner["session"]),
    ):
        assert res_list.status_code == 200, res_list.text
        listed_by_id = {b["id"]: b for b in res_list.json()["builds"]}
        assert listed_by_id[v1]["title"] == "Checkout Flow"
        assert listed_by_id[v1]["version"] == {"n": 1, "total": 3, "latest_id": v3}
        assert listed_by_id[v1]["changes"] is None
        assert listed_by_id[v2]["version"] == {"n": 2, "total": 3, "latest_id": v3}
        assert listed_by_id[v2]["changes"] == {"pages": ["/system/"], "states": {"/system/": ["full"]}}
        assert listed_by_id[v3]["title"] == "Checkout Flow v3"
        assert listed_by_id[v3]["version"] == {"n": 3, "total": 3, "latest_id": v3}
        assert listed_by_id[v3]["pages"] == len(ROUND_MANIFEST["pages"])
        assert listed_by_id[v3]["options"] is True
        assert listed_by_id[v3]["recording_name"] == "sample"

    # Non-member / forged ticket on v1 returns 403 immediately and never redirects to v3.
    from server.design import settings as design_settings
    from server.design import tokens as design_tokens

    stranger = _account(client)
    secret = design_settings.secret()
    assert secret is not None
    stranger_ticket = design_tokens.mint_ticket(secret, v1, stranger["user"])
    refused_stranger = _origin(v1).get(f"/_open?t={stranger_ticket}")
    assert refused_stranger.status_code == 403 and "location" not in refused_stranger.headers
    refused_forged = _origin(v1).get("/_open?t=forged-ticket")
    assert refused_forged.status_code == 403 and "location" not in refused_forged.headers

    # GET <v1_host>/_open with explicit safe next preserves it onto v3; unsafe next is sanitized.
    open_with_next = client.post(
        f"/app/projects/{owner['project']}/design/builds/{v1}/open",
        json={"path": "/system/?state=full"},
        headers=owner["session"],
    ).json()["url"]
    redir_next = _enter(_origin(v1), open_with_next)
    assert redir_next.status_code == 303
    o3_next = _origin(v3)
    admitted3_next = _enter(o3_next, redir_next.headers["location"])
    assert admitted3_next.status_code == 303 and admitted3_next.headers["location"] == "/_review/?page=%2Fsystem%2F&state=full"

    # Untitled build /_pages omits <p class="meta mono"> and /_review/api/build sets titleFallback=True.
    untitled_id = _version(client, owner)
    u_origin = _member(client, owner, untitled_id)
    assert u_origin.get("/_review/api/build").json()["titleFallback"] is True
    u_pages = u_origin.get("/_pages").text
    assert "<h1>Build c0ffee1</h1>" in u_pages and 'class="meta mono"' not in u_pages

    # Members build detail returns versions keyed with `id` (not `build`), plus build title/version/changes.
    detail = client.get(
        f"/app/projects/{owner['project']}/design/builds/{v2}", headers=owner["session"]
    )
    assert detail.status_code == 200, detail.text
    payload = detail.json()
    assert payload["build"]["title"] == "Checkout Flow"
    assert payload["build"]["version"] == {"n": 2, "total": 3, "latest_id": v3}
    assert payload["build"]["changes"] == {"pages": ["/system/"], "states": {"/system/": ["full"]}}
    assert [(v["n"], v["id"], v["title"]) for v in payload["versions"]] == [
        (1, v1, "Checkout Flow"),
        (2, v2, "Checkout Flow"),
        (3, v3, "Checkout Flow v3"),
    ]
    assert all("build" not in v for v in payload["versions"])
    assert payload["versions"][1]["changes"] == {"pages": ["/system/"], "states": {"/system/": ["full"]}}

    # POST .../open with exact=True appends &exact=1; default omits it.
    open_default = client.post(
        f"/app/projects/{owner['project']}/design/builds/{v1}/open",
        json={},
        headers=owner["session"],
    ).json()["url"]
    assert "exact=1" not in open_default
    open_exact = client.post(
        f"/app/projects/{owner['project']}/design/builds/{v1}/open",
        json={"path": "/system/", "exact": True},
        headers=owner["session"],
    ).json()["url"]
    assert parse_qs(urlsplit(open_exact).query)["exact"] == ["1"]

    # GET <v1_host>/_open without exact=1 redirects valid member to v3 with a fresh ticket, and spends old ticket.
    o1 = _origin(v1)
    redir = _enter(o1, open_default)
    assert redir.status_code == 303
    loc = urlsplit(redir.headers["location"])
    assert loc.netloc == _host(v3) and loc.path == "/_open"
    # Replaying the spent v1 ticket returns 403.
    assert _enter(_origin(v1), open_default).status_code == 403
    # Following the fresh v3 ticket admits on v3.
    o3 = _origin(v3)
    admitted3 = _enter(o3, redir.headers["location"])
    assert admitted3.status_code == 303 and admitted3.headers["location"] == "/_review/?page=%2Ffeedback%2F"
    read3 = o3.get("/_review/api/build").json()
    assert read3["title"] == "Checkout Flow v3"
    assert read3["titleFallback"] is False
    assert read3["versions"]["open"] == 3
    assert [(v["build"], v["title"]) for v in read3["versions"]["list"]] == [
        (v1, "Checkout Flow"),
        (v2, "Checkout Flow"),
        (v3, "Checkout Flow v3"),
    ]

    # /_pages renders round title in <h1> and Build <short> in <p class="meta mono">.
    pages_html = o3.get("/_pages").text
    assert '<h1>Checkout Flow v3</h1><p class="meta mono">Build c0ffee1</p>' in pages_html

    # Entering v2 directly (exact=True) lands by default on its first changed page (/system/), not pages[0] (/feedback/).
    o2 = _origin(v2)
    ticket_v2 = client.post(
        f"/app/projects/{owner['project']}/design/builds/{v2}/open",
        json={"exact": True},
        headers=owner["session"],
    ).json()["url"]
    landed2 = _enter(o2, ticket_v2)
    assert landed2.status_code == 303 and landed2.headers["location"] == "/_review/?page=%2Fsystem%2F"
    # Reloading /_review/ with v2's cookie stays on v2 (never bounces to v3).
    assert o2.get("/_review/").status_code == 200
    assert o2.get("/_review/api/build").json()["versions"]["open"] == 2

    # /_review/api/version from v3 -> v1 appends &exact=1 for both member and guest.
    step_member = o3.get(f"/_review/api/version?build={v1}&page=/feedback/")
    assert step_member.status_code == 303
    assert parse_qs(urlsplit(step_member.headers["location"]).query)["exact"] == ["1"]

    # Share link security & newest-shared redirect invariants:
    # v1 shared, v2 shared, v3 NOT shared (draft) -> opening v1 share link redirects to v2 (never leaks v3!).
    link1 = _shared(client, owner, v1)
    link2 = _shared(client, owner, v2)
    g1 = _origin(v1).get(link1)
    assert g1.status_code == 303
    g1_loc = urlsplit(g1.headers["location"])
    assert g1_loc.netloc == _host(v2) and g1_loc.path == link2
    # Following v2's share link admits on v2 (v3 is unshared, so v2 does not redirect further) and lands on changed /system/.
    guest2 = _origin(v2)
    g2 = guest2.get(g1_loc.path)
    assert g2.status_code == 303 and g2.headers["location"] == "/_review/?page=%2Fsystem%2F"
    # Guest switching from v2 back to v1 via /_review/api/version gets &exact=1 and stays on v1.
    step_guest = guest2.get(f"/_review/api/version?build={v1}&page=/feedback/")
    assert step_guest.status_code == 303
    sg_loc = urlsplit(step_guest.headers["location"])
    assert sg_loc.netloc == _host(v1) and sg_loc.path == link1 and parse_qs(sg_loc.query)["exact"] == ["1"]
    guest1 = _origin(v1)
    assert guest1.get(f"{sg_loc.path}?{sg_loc.query}").status_code == 303
    assert guest1.get("/_review/api/build").json()["versions"]["open"] == 1

    # Sharing v3 now makes v1's share link redirect to v3; turning off v1's share link returns 403 and NEVER redirects to v3!
    link3 = _shared(client, owner, v3)
    g1_to_3 = _origin(v1).get(link1)
    assert g1_to_3.status_code == 303 and urlsplit(g1_to_3.headers["location"]).netloc == _host(v3)
    assert urlsplit(g1_to_3.headers["location"]).path == link3

    assert client.post(
        f"/app/projects/{owner['project']}/design/builds/{v1}/share",
        json={"on": False},
        headers=owner["session"],
    ).status_code == 200
    revoked = _origin(v1).get(link1)
    assert revoked.status_code == 403 and "location" not in revoked.headers
    wrong_tok = _origin(v2).get("/_share/wrong-token")
    assert wrong_tok.status_code == 403 and "location" not in wrong_tok.headers


def test_latest_version_redirect_validates_next_against_target_build(tmp_path, monkeypatch):
    """Cross-version /_open and /_share/ redirects keep `next` only when it resolves on the target build."""

    from starlette.testclient import TestClient

    from server.design import settings, tokens
    import server.design_serve as design_serve

    builds_dir = tmp_path / "builds"
    frame_dir = tmp_path / "frame"
    frame_dir.mkdir(parents=True)
    (frame_dir / "index.html").write_text("<!doctype html><title>Review Frame</title>", encoding="utf-8")

    monkeypatch.setenv("KB_DESIGN_BUILDS_DIR", str(builds_dir))
    monkeypatch.setenv("KB_DESIGN_FRAME_DIR", str(frame_dir))
    monkeypatch.setenv("KB_DESIGN_PAGES_ORIGIN", "http://{label}.sikstackpage.localhost")
    monkeypatch.setenv("KB_DESIGN_SECRET", "unit-secret-key-0123456789")
    monkeypatch.setenv("KB_PUBLIC_BASE_URL", "http://sikstack.localhost")

    pid, tid, uid = uuid4(), uuid4(), uuid4()
    t0 = datetime(2026, 12, 18, 0, 0, tzinfo=UTC)

    def _make(
        bid: str,
        name: str,
        tok: str,
        manifest: dict,
        files: dict[str, str],
        *,
        revises: str | None = None,
        changes: dict | None = None,
        offset_min: int = 0,
    ) -> store.ServedBuild:
        for rel, body in files.items():
            path = builds_dir / bid / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        rec = store.BuildRecord(
            id=bid,
            name=name,
            project_id=pid,
            source_commit="aaaaaaa",
            source_branch="main",
            source_dirty=False,
            recording_file=None,
            size_bytes=100,
            file_count=len(files),
            manifest=manifest,
            published_by=None,
            published_from=None,
            published_at=t0 + timedelta(minutes=offset_min),
            private=False,
            share_token=tok,
            share_on=True,
            revises=revises,
            title="Round",
            changes=changes,
        )
        return store.ServedBuild(build=rec, tenant_id=tid)

    v1_id, v2_removed_id, v2_dropped_id, v2_options_id = (
        store.new_build_id(),
        store.new_build_id(),
        store.new_build_id(),
        store.new_build_id(),
    )
    v1_manifest = {
        "$design": "sikstack-design-build",
        "pages": [
            {"name": "Legacy", "entry": "/legacy/"},
            {"name": "Keep", "entry": "/keep/", "states": [{"key": "foo", "label": "Foo"}, {"key": "bar", "label": "Bar"}]},
        ],
        "round": {"pages": ["/legacy/", "/keep/"]},
    }
    v1 = _make(
        v1_id,
        "quiet-harbor-111111",
        "tok-v1",
        v1_manifest,
        {"legacy/index.html": "<h1>Legacy v1</h1>", "keep/index.html": "<h1>Keep v1</h1>"},
    )
    # Target A: /legacy/ removed from export and round; /keep/ kept with state foo.
    v2_removed = _make(
        v2_removed_id,
        "quiet-harbor-222222",
        "tok-v2a",
        {
            "$design": "sikstack-design-build",
            "pages": [
                {"name": "Keep", "entry": "/keep/", "states": [{"key": "foo", "label": "Foo"}, {"key": "bar", "label": "Bar"}]},
            ],
            "round": {"pages": ["/keep/"]},
        },
        {"keep/index.html": "<h1>Keep v2</h1>"},
        revises=v1_id,
        changes={"pages": ["/keep/"], "states": {}},
        offset_min=1,
    )
    # Target B: /legacy/index.html still exists in static export, but /legacy/ dropped from round.pages.
    v2_dropped = _make(
        v2_dropped_id,
        "quiet-harbor-333333",
        "tok-v2b",
        {
            "$design": "sikstack-design-build",
            "pages": [
                {"name": "Legacy", "entry": "/legacy/"},
                {"name": "Keep", "entry": "/keep/", "states": [{"key": "foo", "label": "Foo"}]},
            ],
            "round": {"pages": ["/keep/"]},
        },
        {"legacy/index.html": "<h1>Legacy unframed</h1>", "keep/index.html": "<h1>Keep v2b</h1>"},
        revises=v1_id,
        changes={"pages": ["/keep/"], "states": {}},
        offset_min=2,
    )
    # Target C: options-only round (no frame pages).
    v2_options = _make(
        v2_options_id,
        "quiet-harbor-444444",
        "tok-v2c",
        {
            "$design": "sikstack-design-build",
            "pages": [{"name": "All pages", "entry": "/"}],
            "options": {
                "name": "Header",
                "entry": "/options/",
                "directions": [{"key": "a", "label": "Calm", "entry": "/options/?direction=a"}],
            },
            "round": {"pages": ["/options/"]},
        },
        {"index.html": "<h1>All pages</h1>", "options/index.html": "<h1>Options</h1>"},
        revises=v1_id,
        offset_min=3,
    )

    by_name = {s.build.name: s for s in (v1, v2_removed, v2_dropped, v2_options)}
    active_target = [v2_removed]

    async def _fake_served_by_name(name: str):
        return by_name.get(name)

    async def _fake_versions(_project_id, _build_id):
        target = active_target[0].build
        return [
            store.Version(1, v1.build.id, v1.build.name, v1.build.published_at, 0, v1.build.share_token, v1.build.title, None),
            store.Version(2, target.id, target.name, target.published_at, 0, target.share_token, target.title, target.changes),
        ]

    async def _fake_is_member(tenant_id, user_id):
        return tenant_id == tid and user_id == uid

    monkeypatch.setattr(store, "served_by_name", _fake_served_by_name)
    monkeypatch.setattr(store, "versions", _fake_versions)
    monkeypatch.setattr(store, "is_member", _fake_is_member)

    secret = settings.secret()
    assert secret is not None

    def _client(sb: store.ServedBuild) -> TestClient:
        return TestClient(design_serve.app, base_url=f"http://{sb.build.name}.sikstackpage.localhost", follow_redirects=False)

    def _follow_member(src: store.ServedBuild, dst: store.ServedBuild, query: str) -> tuple[str, str, int]:
        c_src, c_dst = _client(src), _client(dst)
        ticket = tokens.mint_ticket(secret, src.build.id, str(uid))
        r1 = c_src.get(f"/_open?t={ticket}&{query}" if query else f"/_open?t={ticket}")
        assert r1.status_code == 303
        loc1 = urlsplit(r1.headers["location"])
        assert loc1.netloc == f"{dst.build.name}.sikstackpage.localhost"
        r2 = c_dst.get(f"{loc1.path}?{loc1.query}" if loc1.query else loc1.path)
        assert r2.status_code == 303
        landed = r2.headers["location"]
        return r1.headers["location"], landed, c_dst.get(landed).status_code

    def _follow_guest(src: store.ServedBuild, dst: store.ServedBuild, query: str) -> tuple[str, str, int]:
        c_src, c_dst = _client(src), _client(dst)
        r1 = c_src.get(f"/_share/{src.build.share_token}?{query}" if query else f"/_share/{src.build.share_token}")
        assert r1.status_code == 303
        loc1 = urlsplit(r1.headers["location"])
        assert loc1.netloc == f"{dst.build.name}.sikstackpage.localhost"
        r2 = c_dst.get(f"{loc1.path}?{loc1.query}" if loc1.query else loc1.path)
        assert r2.status_code == 303
        landed = r2.headers["location"]
        return r1.headers["location"], landed, c_dst.get(landed).status_code

    # Cases 1 & 2: /legacy/ removed in v2 -> redirect omits `next` and lands in /_review/ (200), never /legacy/ (404).
    active_target[0] = v2_removed
    redir_m, land_m, status_m = _follow_member(v1, v2_removed, "next=%2Flegacy%2F")
    assert "next=" not in urlsplit(redir_m).query
    assert land_m == "/_review/?page=%2Fkeep%2F" and status_m == 200

    redir_g, land_g, status_g = _follow_guest(v1, v2_removed, "next=%2Flegacy%2F")
    assert "next=" not in urlsplit(redir_g).query
    assert land_g == "/_review/?page=%2Fkeep%2F" and status_g == 200

    # Case 4: /keep/?state=foo IS in v2's round -> preserved across redirect for both member and guest.
    _rm, land_keep_m, status_keep_m = _follow_member(v1, v2_removed, "next=%2Fkeep%2F%3Fstate%3Dfoo")
    assert land_keep_m == "/_review/?page=%2Fkeep%2F&state=foo" and status_keep_m == 200

    _rg, land_keep_g, status_keep_g = _follow_guest(v1, v2_removed, "next=%2Fkeep%2F%3Fstate%3Dfoo")
    assert land_keep_g == "/_review/?page=%2Fkeep%2F&state=foo" and status_keep_g == 200

    # Case 3: /legacy/index.html still on disk in v2, but dropped from v2's round.pages -> lands in /_review/, not raw HTML.
    active_target[0] = v2_dropped
    _rm3, land_drop_m, status_drop_m = _follow_member(v1, v2_dropped, "next=%2Flegacy%2F")
    assert land_drop_m == "/_review/?page=%2Fkeep%2F" and status_drop_m == 200

    _rg3, land_drop_g, status_drop_g = _follow_guest(v1, v2_dropped, "next=%2Flegacy%2F")
    assert land_drop_g == "/_review/?page=%2Fkeep%2F" and status_drop_g == 200

    # Options-only target: omits `next`, member lands on `/` (200) and guest lands on `/_pages` (200).
    active_target[0] = v2_options
    _rm4, land_opt_m, status_opt_m = _follow_member(v1, v2_options, "next=%2Flegacy%2F")
    assert land_opt_m == "/" and status_opt_m == 200

    _rg4, land_opt_g, status_opt_g = _follow_guest(v1, v2_options, "next=%2Flegacy%2F")
    assert land_opt_g == "/_pages" and status_opt_g == 200

    # Direct visit (exact=1 on v1, or direct visit to v2_dropped without redirecting) keeps existing `next` behavior.
    active_target[0] = v2_dropped
    t_exact = tokens.mint_ticket(secret, v1.build.id, str(uid))
    r_exact = _client(v1).get(f"/_open?t={t_exact}&next=%2Flegacy%2F&exact=1")
    assert r_exact.status_code == 303 and r_exact.headers["location"] == "/_review/?page=%2Flegacy%2F"
    r_direct_v2 = _client(v2_dropped).get(f"/_share/{v2_dropped.build.share_token}?next=%2Flegacy%2F")
    assert r_direct_v2.status_code == 303 and r_direct_v2.headers["location"] == "/legacy/"


def test_latest_version_redirect_preserves_shown_options_directions_and_pages_list(tmp_path, monkeypatch):
    """Cross-version redirects on a framed host preserve `/_pages`, `options.entry`, and shown direction entries."""

    from starlette.testclient import TestClient

    from server.design import settings, tokens
    import server.design_serve as design_serve

    builds_dir = tmp_path / "builds"
    frame_dir = tmp_path / "frame"
    frame_dir.mkdir(parents=True)
    (frame_dir / "index.html").write_text("<!doctype html><title>Review Frame</title>", encoding="utf-8")

    monkeypatch.setenv("KB_DESIGN_BUILDS_DIR", str(builds_dir))
    monkeypatch.setenv("KB_DESIGN_FRAME_DIR", str(frame_dir))
    monkeypatch.setenv("KB_DESIGN_PAGES_ORIGIN", "http://{label}.sikstackpage.localhost")
    monkeypatch.setenv("KB_DESIGN_SECRET", "unit-secret-key-0123456789")
    monkeypatch.setenv("KB_PUBLIC_BASE_URL", "http://sikstack.localhost")

    pid, tid, uid = uuid4(), uuid4(), uuid4()
    t0 = datetime(2026, 12, 18, 0, 0, tzinfo=UTC)
    options_block = {
        "name": "Header",
        "entry": "/options/",
        "directions": [
            {"key": "a", "label": "Calm", "entry": "/options/?direction=a"},
            {"key": "b", "label": "Bold", "entry": "/options/?direction=b"},
        ],
    }

    def _make(bid: str, name: str, tok: str, manifest: dict, files: dict[str, str], *, revises: str | None = None, offset: int = 0):
        for rel, body in files.items():
            fp = builds_dir / bid / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(body, encoding="utf-8")
        rec = store.BuildRecord(
            id=bid,
            name=name,
            project_id=pid,
            source_commit="aaaaaaa",
            source_branch="main",
            source_dirty=False,
            recording_file=None,
            size_bytes=100,
            file_count=len(files),
            manifest=manifest,
            published_by=None,
            published_from=None,
            published_at=t0 + timedelta(minutes=offset),
            private=False,
            share_token=tok,
            share_on=True,
            revises=revises,
            title="Header Options",
            changes=None,
        )
        return store.ServedBuild(build=rec, tenant_id=tid)

    v1_id = store.new_build_id()
    v1 = _make(
        v1_id,
        "calm-harbor-111111",
        "tok-v1",
        {
            "$design": "sikstack-design-build",
            "pages": [{"name": "Home", "entry": "/home/"}],
            "options": options_block,
            "round": {"pages": ["/home/", "/options/"]},
        },
        {"home/index.html": "<h1>Home v1</h1>", "options/index.html": "<h1>Options v1</h1>"},
    )
    v2_mixed = _make(
        store.new_build_id(),
        "calm-harbor-222222",
        "tok-v2m",
        {
            "$design": "sikstack-design-build",
            "pages": [{"name": "Home", "entry": "/home/"}],
            "options": options_block,
            "round": {"pages": ["/home/", "/options/"]},
        },
        {"home/index.html": "<h1>Home v2</h1>", "options/index.html": "<h1>Options v2</h1>"},
        revises=v1_id,
        offset=1,
    )
    v2_opts_only = _make(
        store.new_build_id(),
        "calm-harbor-333333",
        "tok-v2o",
        {
            "$design": "sikstack-design-build",
            "pages": [{"name": "All pages", "entry": "/"}],
            "options": options_block,
            "round": {"pages": ["/options/"]},
        },
        {"index.html": "<h1>All pages</h1>", "options/index.html": "<h1>Options v2</h1>"},
        revises=v1_id,
        offset=2,
    )
    v2_no_options = _make(
        store.new_build_id(),
        "calm-harbor-444444",
        "tok-v2n",
        {
            "$design": "sikstack-design-build",
            "pages": [{"name": "Home", "entry": "/home/"}],
            "options": options_block,
            "round": {"pages": ["/home/"]},
        },
        {"home/index.html": "<h1>Home v2</h1>", "options/index.html": "<h1>Options hidden</h1>"},
        revises=v1_id,
        offset=3,
    )

    by_name = {s.build.name: s for s in (v1, v2_mixed, v2_opts_only, v2_no_options)}
    active_target = [v2_mixed]

    async def _fake_served(name: str):
        return by_name.get(name)

    async def _fake_versions(_project_id, _build_id):
        tgt = active_target[0].build
        return [
            store.Version(1, v1.build.id, v1.build.name, v1.build.published_at, 0, v1.build.share_token, v1.build.title, None),
            store.Version(2, tgt.id, tgt.name, tgt.published_at, 0, tgt.share_token, tgt.title, tgt.changes),
        ]

    async def _fake_member(tenant_id, user_id):
        return tenant_id == tid and user_id == uid

    monkeypatch.setattr(store, "served_by_name", _fake_served)
    monkeypatch.setattr(store, "versions", _fake_versions)
    monkeypatch.setattr(store, "is_member", _fake_member)

    secret = settings.secret()
    assert secret is not None

    def _follow(dst: store.ServedBuild, mode: str, encoded_next: str) -> tuple[str, int]:
        c_src = TestClient(design_serve.app, base_url=f"http://{v1.build.name}.sikstackpage.localhost", follow_redirects=False)
        c_dst = TestClient(design_serve.app, base_url=f"http://{dst.build.name}.sikstackpage.localhost", follow_redirects=False)
        if mode == "member":
            ticket = tokens.mint_ticket(secret, v1.build.id, str(uid))
            r1 = c_src.get(f"/_open?t={ticket}&next={encoded_next}")
        else:
            r1 = c_src.get(f"/_share/{v1.build.share_token}?next={encoded_next}")
        assert r1.status_code == 303
        loc1 = urlsplit(r1.headers["location"])
        r2 = c_dst.get(f"{loc1.path}?{loc1.query}" if loc1.query else loc1.path)
        assert r2.status_code == 303
        landed = r2.headers["location"]
        return landed, c_dst.get(landed).status_code

    # Mixed round and options-only round preserve /options/?direction=a, /options/, and /_pages for members and guests.
    for dst in (v2_mixed, v2_opts_only):
        active_target[0] = dst
        for mode in ("member", "guest"):
            for encoded, expected in (
                ("%2Foptions%2F%3Fdirection%3Da", "/options/?direction=a"),
                ("%2Foptions%2F", "/options/"),
                ("%2F_pages", "/_pages"),
            ):
                landed, status = _follow(dst, mode, encoded)
                assert (landed, status) == (expected, 200), (dst.build.name, mode, expected, landed, status)

    # Removed direction on v2_mixed is dropped (falls back to framed page).
    active_target[0] = v2_mixed
    for mode in ("member", "guest"):
        landed, status = _follow(v2_mixed, mode, "%2Foptions%2F%3Fdirection%3Dgone")
        assert (landed, status) == ("/_review/?page=%2Fhome%2F", 200)

    # Round that dropped /options/ drops /options/?direction=a and /options/ (falls back to framed page).
    active_target[0] = v2_no_options
    for mode in ("member", "guest"):
        for encoded in ("%2Foptions%2F%3Fdirection%3Da", "%2Foptions%2F"):
            landed, status = _follow(v2_no_options, mode, encoded)
            assert (landed, status) == ("/_review/?page=%2Fhome%2F", 200)
        landed_pages, status_pages = _follow(v2_no_options, mode, "%2F_pages")
        assert (landed_pages, status_pages) == ("/_pages", 200)


def test_v1_stale_changes_suppressed_across_landing_review_api_and_design_api(tmp_path, monkeypatch):
    """Root/v1 builds suppress stale `changes` uniformly across landing, /_review/api/build, versions, and _build_json."""

    from starlette.testclient import TestClient

    from server import design_api
    from server.design import settings, tokens
    import server.design_serve as design_serve

    builds_dir = tmp_path / "builds"
    frame_dir = tmp_path / "frame"
    frame_dir.mkdir(parents=True)
    (frame_dir / "index.html").write_text("<!doctype html><title>Review Frame</title>", encoding="utf-8")

    monkeypatch.setenv("KB_DESIGN_BUILDS_DIR", str(builds_dir))
    monkeypatch.setenv("KB_DESIGN_FRAME_DIR", str(frame_dir))
    monkeypatch.setenv("KB_DESIGN_PAGES_ORIGIN", "http://{label}.sikstackpage.localhost")
    monkeypatch.setenv("KB_DESIGN_SECRET", "unit-secret-key-0123456789")
    monkeypatch.setenv("KB_PUBLIC_BASE_URL", "http://sikstack.localhost")

    pid, tid, uid = uuid4(), uuid4(), uuid4()
    t0 = datetime(2026, 12, 18, 0, 0, tzinfo=UTC)
    v1_id, v2_id = store.new_build_id(), store.new_build_id()
    stale = {"pages": ["/second/"], "states": {"/second/": ["y"]}}
    v2_changes = {"pages": ["/second/"], "states": {"/second/": ["y"]}}

    manifest = {
        "$design": "sikstack-design-build",
        "pages": [
            {"name": "First", "entry": "/first/", "states": [{"key": "a", "label": "A"}]},
            {"name": "Second", "entry": "/second/", "states": [{"key": "x", "label": "X"}, {"key": "y", "label": "Y"}]},
        ],
        "round": {"pages": ["/first/", "/second/"]},
    }
    for bid in (v1_id, v2_id):
        for rel, body in {"first/index.html": "<h1>First</h1>", "second/index.html": "<h1>Second</h1>"}.items():
            fp = builds_dir / bid / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(body, encoding="utf-8")

    rec1 = store.BuildRecord(
        id=v1_id,
        name="solo-harbor-111111",
        project_id=pid,
        source_commit="aaaaaaa",
        source_branch="main",
        source_dirty=False,
        recording_file=None,
        size_bytes=100,
        file_count=2,
        manifest=manifest,
        published_by=None,
        published_from=None,
        published_at=t0,
        private=False,
        share_token="tok-v1",
        share_on=True,
        revises=None,
        title="Promoted Root",
        changes=stale,
    )
    rec2 = store.BuildRecord(
        id=v2_id,
        name="solo-harbor-222222",
        project_id=pid,
        source_commit="bbbbbbb",
        source_branch="main",
        source_dirty=False,
        recording_file=None,
        size_bytes=100,
        file_count=2,
        manifest=manifest,
        published_by=None,
        published_from=None,
        published_at=t0 + timedelta(minutes=5),
        private=False,
        share_token="tok-v2",
        share_on=True,
        revises=v1_id,
        title="Promoted Root",
        changes=v2_changes,
    )
    by_name = {
        rec1.name: store.ServedBuild(build=rec1, tenant_id=tid),
        rec2.name: store.ServedBuild(build=rec2, tenant_id=tid),
    }
    chain_mode = ["solo"]

    async def _fake_served(name: str):
        return by_name.get(name)

    async def _fake_versions(_project_id, _build_id):
        rows = [store.Version(1, rec1.id, rec1.name, rec1.published_at, 0, rec1.share_token, rec1.title, rec1.changes)]
        if chain_mode[0] == "multi":
            rows.append(store.Version(2, rec2.id, rec2.name, rec2.published_at, 0, rec2.share_token, rec2.title, rec2.changes))
        return rows

    async def _fake_member(tenant_id, user_id):
        return tenant_id == tid and user_id == uid

    async def _fake_email(tenant_id, user_id):
        return "alice@example.com" if (tenant_id == tid and user_id == uid) else None

    monkeypatch.setattr(store, "served_by_name", _fake_served)
    monkeypatch.setattr(store, "versions", _fake_versions)
    monkeypatch.setattr(store, "is_member", _fake_member)
    monkeypatch.setattr(store, "member_email", _fake_email)

    secret = settings.secret()
    assert secret is not None

    # 1. Solo v1 build with stale changes: /_open, /_share/, and /_review/api/build all suppress stale changes.
    c1 = TestClient(design_serve.app, base_url=f"http://{rec1.name}.sikstackpage.localhost", follow_redirects=False)
    ticket1 = tokens.mint_ticket(secret, rec1.id, str(uid))
    assert c1.get(f"/_open?t={ticket1}").headers["location"] == "/_review/?page=%2Ffirst%2F"
    assert c1.get(f"/_share/{rec1.share_token}").headers["location"] == "/_review/?page=%2Ffirst%2F"
    api1 = c1.get("/_review/api/build").json()
    assert api1["changes"] is None
    assert api1["versions"]["list"][0]["changes"] is None

    # 2. Multi-version chain: v1 (exact=1) still suppresses stale changes while v2 preserves its changes.
    chain_mode[0] = "multi"
    ticket1_exact = tokens.mint_ticket(secret, rec1.id, str(uid))
    assert c1.get(f"/_open?t={ticket1_exact}&exact=1").headers["location"] == "/_review/?page=%2Ffirst%2F"
    api1_multi = c1.get("/_review/api/build").json()
    assert api1_multi["changes"] is None
    assert [v["changes"] for v in api1_multi["versions"]["list"]] == [None, v2_changes]

    c2 = TestClient(design_serve.app, base_url=f"http://{rec2.name}.sikstackpage.localhost", follow_redirects=False)
    ticket2 = tokens.mint_ticket(secret, rec2.id, str(uid))
    assert c2.get(f"/_open?t={ticket2}").headers["location"] == "/_review/?page=%2Fsecond%2F"
    api2 = c2.get("/_review/api/build").json()
    assert api2["changes"] == v2_changes
    assert [v["changes"] for v in api2["versions"]["list"]] == [None, v2_changes]

    # 3. design_api._build_json suppresses stale changes on v1 (revises=None or n=1) and preserves on v2.
    assert design_api._build_json(rec1, member=True, version=store.VersionSummary(1, 2, v2_id))["changes"] is None
    assert design_api._build_json(rec2, member=True, version=store.VersionSummary(1, 1, v2_id))["changes"] is None
    assert design_api._build_json(rec2, member=True, version=store.VersionSummary(2, 2, v2_id))["changes"] == v2_changes


def test_latest_version_redirect_drops_removed_page_end_to_end(db, frame):
    """End-to-end against Postgres: v1 per-page share/open link for a page removed in v2 lands in v2's /_review/."""

    client, _engine, _tmp = db
    owner = _account(client)

    v1_manifest = numbered({
        **ROUND_MANIFEST,
        "pages": [
            {"name": "All pages", "entry": "/"},
            {"name": "Legacy", "entry": "/legacy/"},
            {"name": "System", "route": "/system", "entry": "/system/", "states": [
                {"key": "empty", "label": "Empty"},
                {"key": "full", "label": "Full"},
            ]},
        ],
        "round": {"pages": ["/legacy/", "/system/"]},
    })
    v2_manifest = numbered({
        **ROUND_MANIFEST,
        "pages": [
            {"name": "All pages", "entry": "/"},
            {"name": "System", "route": "/system", "entry": "/system/", "states": [
                {"key": "empty", "label": "Empty"},
                {"key": "full", "label": "Full"},
            ]},
        ],
        "round": {"pages": ["/system/"]},
    })
    v1 = _publish_custom(
        client,
        owner,
        manifest=v1_manifest,
        extra={**ROUND_FILES, "legacy/index.html": b"<title>legacy</title>"},
        title="Migration Flow",
    ).json()["build"]["id"]
    v2 = _publish_custom(
        client,
        owner,
        manifest=v2_manifest,
        extra=ROUND_FILES,
        revises=v1,
    ).json()["build"]["id"]

    link1 = _shared(client, owner, v1)
    link2 = _shared(client, owner, v2)

    # Guest follows v1 per-page share link for removed /legacy/ -> redirects to v2 without next -> lands in /_review/ (200).
    g1 = _origin(v1).get(f"{link1}?next=%2Flegacy%2F")
    assert g1.status_code == 303
    g1_loc = urlsplit(g1.headers["location"])
    assert g1_loc.netloc == _host(v2) and g1_loc.path == link2 and g1_loc.query == ""
    guest2 = _origin(v2)
    g2 = guest2.get(g1_loc.path)
    assert g2.status_code == 303 and g2.headers["location"] == "/_review/?page=%2Fsystem%2F"
    assert guest2.get(g2.headers["location"]).status_code == 200

    # Member opens v1 with next=/legacy/ -> redirects to v2 without next -> lands in /_review/ (200).
    open_legacy = client.post(
        f"/app/projects/{owner['project']}/design/builds/{v1}/open",
        json={"path": "/legacy/"},
        headers=owner["session"],
    ).json()["url"]
    m1 = _enter(_origin(v1), open_legacy)
    assert m1.status_code == 303
    m1_loc = urlsplit(m1.headers["location"])
    assert m1_loc.netloc == _host(v2) and "next" not in parse_qs(m1_loc.query)
    member2 = _origin(v2)
    m2 = _enter(member2, m1.headers["location"])
    assert m2.status_code == 303 and m2.headers["location"] == "/_review/?page=%2Fsystem%2F"
    assert member2.get(m2.headers["location"]).status_code == 200
