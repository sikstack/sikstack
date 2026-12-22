"""Listen's backend core (P41-sr.B1) — the core guarantees only.

1. **The queue:** two claims never get the same job (a row another transaction
   holds is skipped, not waited on); an expired lease is claimable again; the third
   failure fails the job and its unit.
2. **The upload:** write-once (the same bytes are idempotent, other bytes a 409),
   and only the holder of a live lease on the part may upload; a project-bound key
   is refused.
3. **The manifest:** editing one section's text changes only the key of the part
   holding it (no Postgres needed).
4. **The preference (P41-sr.F2):** a Listen's state reads speed and follow along from
   the listener's newest row, whatever the item, never its own older one.
5. **The language (P41-sr.F3):** a saved place in another language than the Listen's
   reads as none (``position``, ``kept``; a book's ``resume`` the same way).
6. **The voice:** a Listen is made in the listener's voice, ``libra-maya`` until they
   pick another; a pick saved with the position is the voice of their next Listen, on
   any document; a voice outside ``KB_LISTEN_VOICES`` is a 422 naming the allowed ones;
   the claim never hands out a job of a unit in a voice or profile no longer current; a
   place is seconds on the voice it was heard in, offered in another voice only with that
   voice's audio (none without it, or from before voices); starting a kept Listen leaves
   the pick.

1, 2, 4, 5 and 6 are Postgres-gated through ``tests/test_documents_api``'s harness, so they
skip without a disposable ``KB_TEST_DATABASE_URL``.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import text

from server import db
from server.listen import manifest_for_source

from tests.test_documents_api import _project, _signup, documents_client  # noqa: F401

FIXTURE = Path(__file__).parent / "fixtures" / "listen" / "doc.md"
MAYA, SAM = "libra-maya", "libra-sam"
PROFILE = "libra-0.3b/aac-lc-48k-mono"
PART = (Path(__file__).parent / "fixtures" / "listen" / "part.m4a").read_bytes()


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@pytest.fixture
def listen(documents_client, tmp_path, monkeypatch):
    """A member's started Listen on a four-part native document, and an org key."""

    import server.api_auth as api_auth

    monkeypatch.setenv("KB_ROOT", str(tmp_path))
    monkeypatch.delenv("KB_OPERATOR_EMAIL", raising=False)
    monkeypatch.setattr(api_auth, "_tenant_one_cache", None)
    monkeypatch.setenv("KB_LISTEN_PART_CAP_S", "15")
    for knob in ("KB_LISTEN_VOICES", "KB_LISTEN_PROFILE"):
        monkeypatch.delenv(knob, raising=False)
    client, engine = documents_client
    h, tenant = _signup(client, f"listen-{uuid4()}@example.com")
    _doc(tenant, "talk")
    # The document's folder, as every indexed document has: with no registry row for
    # "lab", it is what tells a Listen write the project was not deleted.
    (tmp_path / "tenants" / tenant / "lab").mkdir(parents=True, exist_ok=True)
    key = client.post("/app/credentials", headers=h).json()["key"]
    body = {"org": tenant, "project": "lab", "doc": "2026-01-01-talk"}
    started = client.post("/app/listen/start", headers=h, json=body)
    assert started.status_code == 200, started.text
    return SimpleNamespace(
        client=client, engine=engine, h=h, r={"Authorization": f"Bearer {key}"},
        tenant=tenant, body=body, started=started.json(), root=tmp_path / "tenants" / tenant,
    )


def _doc(tenant: str, slug: str) -> str:
    """One more native document of the fixture's text in project ``lab``; its stem."""

    conn = db.connect()
    try:
        db.upsert_document(
            conn, project="lab", slug=slug, date="2026-01-01", title="Listen fixture",
            tags=[], source_repo=None, rel_path=f"lab/2026-01-01-{slug}.md", markdown="Body.",
            format="native", version=1, tenant_id=tenant,
            source=FIXTURE.read_text(encoding="utf-8"),
        )
    finally:
        conn.close()
    return f"2026-01-01-{slug}"


def _units(listen, doc: str) -> set[tuple[str, str]]:
    with listen.engine.connect() as conn:
        return {(r.voice, r.profile) for r in conn.execute(text(
            "SELECT voice, profile FROM listen_units WHERE tenant_id = :t AND doc = :d"),
            {"t": listen.tenant, "d": doc})}


def test_claim_lease_and_requeue(listen):
    c, r = listen.client, listen.r
    st = listen.started
    assert st["state"] == "making" and st["waiting"] is True
    assert st["part"] == {"n": 1, "of": 4, "chapter": None} and st["made"]["of"] == 4

    def claim():
        res = c.post("/api/listen/jobs/claim", headers=r)
        assert res.status_code == 200, res.text
        return res.json()

    # Reading order, and two claims never share a job.
    one, two = claim(), claim()
    assert one["segments"][0] == {"text": "Listen fixture"}
    assert (one["voice"], one["profile"]) == (MAYA, PROFILE)
    assert one["job"] != two["job"] and one["part_key"] != two["part_key"]
    with listen.engine.connect() as conn:
        tx = conn.begin()
        held = conn.execute(text(
            "SELECT id FROM listen_jobs WHERE tenant_id = :t AND state = 'queued' "
            "ORDER BY priority LIMIT 1 FOR UPDATE"), {"t": listen.tenant}).scalar_one()
        three = claim()  # SKIP LOCKED: passed over, never waited on
        assert three["job"] not in (str(held), one["job"], two["job"])
        tx.rollback()

    # The Mac slept: an expired lease is claimable again, as a new attempt.
    with listen.engine.begin() as conn:
        conn.execute(text("UPDATE listen_jobs SET lease_until = now() - interval '1 second' "
                          "WHERE id = :j"), {"j": one["job"]})
    again = claim()
    assert again["job"] == one["job"] and again["attempt"] == 2
    assert c.post(f"/api/listen/jobs/{one['job']}/heartbeat", headers=r).status_code == 200

    # A failure re-queues the job until its third attempt; then the job and the unit fail.
    job = two["job"]
    for attempt in (1, 2, 3):
        res = c.post(f"/api/listen/jobs/{job}/fail", headers=r, json={"error": f"boom {attempt}"})
        assert res.status_code == 200, res.text
        assert res.json()["state"] == ("failed" if attempt == 3 else "queued")
        if attempt < 3:
            nxt = claim()
            assert nxt["job"] == job and nxt["attempt"] == attempt + 1
    assert c.post(f"/api/listen/jobs/{job}/heartbeat", headers=r).status_code == 409
    state = c.get("/app/listen/state", headers=listen.h, params=listen.body).json()
    assert state["state"] == "failed" and state["runner_last_seen"] is not None
    assert state["failure"] == {"kind": "voice", "part": {"n": 2, "of": 4}, "message": "boom 3",
                                "chapter": None}

    # P41-sr.F2 (F3): speed and follow along are the listener's. This Listen's own row (1.5x)
    # is older than the listener's row for another item: the state reads that one; the
    # seconds stay this Listen's own.
    c.put("/app/listen/position", headers=listen.h,
          json={**listen.body, "seconds": 7, "speed": 1.5})
    with listen.engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO listen_positions (user_id, tenant_id, kind, project, item, from_chapter, "
            "lang, seconds, speed, follow, kept, updated_at) SELECT user_id, tenant_id, kind, "
            "project, 'heard-later', from_chapter, lang, 3, 1.25, false, false, "
            "updated_at + interval '1 minute' FROM listen_positions WHERE tenant_id = :t"),
            {"t": listen.tenant})
    state = c.get("/app/listen/state", headers=listen.h, params=listen.body).json()
    assert (state["speed"], state["follow"], state["position"]["seconds"]) == (1.25, False, 7)

    # P41-sr.F3: a place in another language is no place. The one row of this Listen, kept,
    # now holds another language's place (as a book's other language would leave it).
    with listen.engine.begin() as conn:
        conn.execute(text("UPDATE listen_positions SET lang = 'ko', kept = true "
                          "WHERE tenant_id = :t AND item = :i"),
                     {"t": listen.tenant, "i": listen.body["doc"]})
    state = c.get("/app/listen/state", headers=listen.h, params=listen.body).json()
    assert (state["position"], state["kept"], state["speed"]) == (None, False, 1.25)


def test_upload_is_write_once_and_needs_the_lease(listen):
    c, r = listen.client, listen.r
    job = c.post("/api/listen/jobs/claim", headers=r).json()
    key = job["part_key"]
    audio = PART  # P41-sr.B2: an upload must be the pinned packaging

    def put(part_key, data, headers=r):
        return c.put(
            f"/api/listen/parts/{part_key}", content=data,
            headers={**headers, "Content-Type": "audio/mp4", "X-Audio-Seconds": "3.5",
                     "X-Content-SHA256": hashlib.sha256(data).hexdigest()},
        )

    # No lease, no upload: a part nobody claimed, or the claimed part from another key.
    with listen.engine.connect() as conn:
        unclaimed = conn.execute(text(
            "SELECT part_key FROM listen_jobs WHERE tenant_id = :t AND state = 'queued' LIMIT 1"),
            {"t": listen.tenant}).scalar_one()
    assert put(unclaimed, audio).status_code == 409
    other = c.post("/app/credentials", headers=listen.h).json()["key"]
    assert put(key, audio, headers={"Authorization": f"Bearer {other}"}).status_code == 409
    pid = _project(c, listen.h, "bound")
    bound = c.post(f"/app/projects/{pid}/credentials", headers=listen.h).json()["key"]
    assert c.post("/api/listen/jobs/claim",
                  headers={"Authorization": f"Bearer {bound}"}).status_code == 403

    # Write-once, under the content root's gitignored .audio/.
    first = put(key, audio)
    assert first.status_code == 201, first.text
    assert first.json()["file"] == f"{key}.m4a"
    stored = listen.root / ".audio" / f"{key}.m4a"
    assert stored.read_bytes() == audio
    assert (listen.root / ".audio" / ".gitignore").read_text().splitlines()[-1] == "*"
    assert put(key, audio).status_code == 200  # the same bytes: a success
    assert put(key, audio + b"\x00\x00\x00\x08free").status_code == 409  # other bytes: refused
    assert stored.read_bytes() == audio

    # Finish: the part is made, measured from its bytes (P41-sr.B2), and the state moves.
    done = c.post(f"/api/listen/jobs/{job['job']}/finish", headers=r, json={})
    assert done.status_code == 200, done.text
    st = c.get("/app/listen/state", headers=listen.h, params=listen.body).json()
    assert (st["made"]["parts"], st["len"], st["so_far"]) == (1, 7.023, True)
    assert st["part"]["n"] == 2


def test_manifest_keys_move_only_where_the_text_did():
    source = FIXTURE.read_text(encoding="utf-8")

    def build(text_: str, cap: float = 15.0):
        return manifest_for_source(text_, title="Listen fixture", lang="en", voice="v",
                                   profile="p", cap_seconds=cap)

    m = build(source)
    sections = [sorted({s["section"] or "" for s in p.segments}) for p in m.parts]
    assert sections == [[""], ["one"], ["two"], ["five", "four", "three"]]
    part = m.parts[1]
    assert part.hashes[0] == _sha(f"{part.segments[0]['text']}\nen\nv\np")
    assert part.key == _sha("\n".join(part.hashes) + "\np")

    edited = build(source.replace("in plain words.", "in plain terms."))
    assert [a == b for a, b in zip(m.keys, edited.keys)] == [True, True, False, True]

    # A section longer than the cap splits at its segments; small neighbours still merge.
    small = build(source, cap=4.0)
    assert [p.first for p in small.parts if p.segments[0]["section"] == "one"] == [3, 4, 5]
    assert sum(len(p.segments) for p in small.parts) == len(small.segments)
    assert sorted({s["section"] for s in small.parts[-1].segments}) == ["five", "four"]


def test_the_voice_is_the_listeners_pick(listen):
    c, h, body = listen.client, listen.h, listen.body
    doc = body["doc"]
    # No voice anywhere: the default pick, and the state says which and what else there is.
    assert (listen.started["voice"], listen.started["voices"]) == (MAYA, [MAYA, SAM])
    assert _units(listen, doc) == {(MAYA, PROFILE)}

    # Asked for Sam: made in Sam, beside Maya's unit of the same document.
    sam = c.post("/app/listen/start", headers=h, json={**body, "voice": SAM})
    assert sam.status_code == 200, sam.text
    assert sam.json()["voice"] == SAM and sam.json()["play"] != listen.started["play"]
    assert _units(listen, doc) == {(MAYA, PROFILE), (SAM, PROFILE)}
    # Starting is no pick: with nothing saved, the state still reads Maya.
    assert c.get("/app/listen/state", headers=h, params=body).json()["voice"] == MAYA

    # The pick rides on the position, and is the voice of the next Listen on any document.
    put = c.put("/app/listen/position", headers=h, json={**body, "seconds": 4, "voice": SAM})
    assert put.status_code == 200 and put.json()["position"]["voice"] == SAM
    other = _doc(listen.tenant, "other")
    started = c.post("/app/listen/start", headers=h,
                     json={"org": listen.tenant, "project": "lab", "doc": other})
    assert started.status_code == 200, started.text
    assert (started.json()["voice"], started.json()["voices"]) == (SAM, [MAYA, SAM])
    assert _units(listen, other) == {(SAM, PROFILE)}
    state = c.get("/app/listen/state", headers=h, params=body).json()
    assert state["voice"] == SAM and state["position"]["voice"] == SAM
    assert state["play"] == sam.json()["play"]
    # A position saved without a voice keeps the pick.
    c.put("/app/listen/position", headers=h,
          json={"org": listen.tenant, "project": "lab", "doc": other, "seconds": 2})
    assert c.get("/app/listen/state", headers=h, params=body).json()["voice"] == SAM


def test_a_voice_outside_the_list_is_a_422_naming_the_allowed(listen):
    c, h, body = listen.client, listen.h, listen.body
    stale = {**body, "voice": "retired-voice"}
    answers = [
        c.post("/app/listen/start", headers=h, json=stale),
        c.post("/app/listen/update", headers=h, json=stale),
        c.get("/app/listen/state", headers=h, params=stale),
        c.put("/app/listen/position", headers=h, json={**stale, "seconds": 1}),
    ]
    for res in answers:
        assert res.status_code == 422, res.text
        assert MAYA in res.text and SAM in res.text
    assert _units(listen, body["doc"]) == {(MAYA, PROFILE)}


def test_the_claim_skips_units_no_longer_current(listen, monkeypatch):
    c, h, r = listen.client, listen.h, listen.r
    # Units left from before: a voice no longer offered, and a current voice under an
    # engine profile no longer current. Started last, their jobs come first in the queue.
    retired_voice = _doc(listen.tenant, "retired-voice")
    retired_profile = _doc(listen.tenant, "retired-profile")
    monkeypatch.setenv("KB_LISTEN_VOICES", "retired-voice")
    assert c.post("/app/listen/start", headers=h,
                  json={"org": listen.tenant, "project": "lab", "doc": retired_voice}).status_code == 200
    monkeypatch.setenv("KB_LISTEN_VOICES", f"{MAYA},{SAM}")
    monkeypatch.setenv("KB_LISTEN_PROFILE", "retired-engine/aac-lc-48k-mono")
    assert c.post("/app/listen/start", headers=h,
                  json={"org": listen.tenant, "project": "lab", "doc": retired_profile}).status_code == 200
    monkeypatch.delenv("KB_LISTEN_VOICES")
    monkeypatch.delenv("KB_LISTEN_PROFILE")
    assert _units(listen, retired_voice) == {("retired-voice", PROFILE)}
    assert _units(listen, retired_profile) == {(MAYA, "retired-engine/aac-lc-48k-mono")}

    claimed = []
    while (res := c.post("/api/listen/jobs/claim", headers=r)).status_code == 200:
        claimed.append(res.json())
    assert res.status_code == 204
    assert len(claimed) == 4 and {(j["voice"], j["profile"]) for j in claimed} == {(MAYA, PROFILE)}
    with listen.engine.connect() as conn:
        left = conn.execute(text(
            "SELECT j.attempts FROM listen_jobs j WHERE j.tenant_id = :t AND j.state = 'queued'"),
            {"t": listen.tenant}).scalars().all()
    assert len(left) == 8 and set(left) == {0}


def test_a_place_is_read_on_the_timeline_of_the_voice_it_was_heard_in(listen):
    """A place is seconds on one voice's timeline. Read in another voice, it comes with that
    voice's own audio (``position.play``), where the web reads its spoken segment; with no
    audio in that voice, or no voice at all (a place from before voices: Ming's timeline),
    it is no place, as a place in another language is."""

    c, h, body = listen.client, listen.h, listen.body
    # Saved without naming a voice: heard in the voice in effect, Maya.
    assert c.put("/app/listen/position", headers=h,
                 json={**body, "seconds": 25, "kept": True}).status_code == 200
    maya = c.get("/app/listen/state", headers=h, params=body).json()
    assert maya["position"]["voice"] == MAYA and maya["position"].get("play") is None
    assert c.post("/app/listen/start", headers=h, json={**body, "voice": SAM}).status_code == 200

    # Read in Sam: Maya's seconds, with Maya's audio, never Sam's seconds.
    sam = c.get("/app/listen/state", headers=h, params={**body, "voice": SAM}).json()
    assert sam["voice"] == SAM and sam["play"] != maya["play"]
    assert (sam["position"]["seconds"], sam["position"]["voice"]) == (25, MAYA)
    assert sam["position"]["play"] == maya["play"]

    # Heard in Maya where no Maya audio exists: no place to read it on, so no place.
    other = {"org": listen.tenant, "project": "lab", "doc": _doc(listen.tenant, "sam-only")}
    assert c.post("/app/listen/start", headers=h, json={**other, "voice": SAM}).status_code == 200
    c.put("/app/listen/position", headers=h,
          json={**other, "seconds": 25, "voice": MAYA, "kept": True})
    state = c.get("/app/listen/state", headers=h, params={**other, "voice": SAM}).json()
    assert (state["position"], state["kept"]) == (None, False)

    # A place from before voices (no voice on its row) was heard on audio no longer made.
    with listen.engine.begin() as conn:
        conn.execute(text("UPDATE listen_positions SET voice = NULL WHERE tenant_id = :t"),
                     {"t": listen.tenant})
    state = c.get("/app/listen/state", headers=h, params=body).json()
    assert (state["voice"], state["position"], state["kept"]) == (MAYA, None, False)


def test_starting_a_kept_listen_leaves_the_pick(listen):
    """Starting a Listen clears its kept place but is no save: its row does not become the
    newest, so its voice never becomes the pick."""

    c, h, body = listen.client, listen.h, listen.body
    c.put("/app/listen/position", headers=h,
          json={**body, "seconds": 9, "voice": MAYA, "kept": True})
    other = {"org": listen.tenant, "project": "lab", "doc": _doc(listen.tenant, "picked-on")}
    c.put("/app/listen/position", headers=h, json={**other, "seconds": 3, "voice": SAM})
    assert c.get("/app/listen/state", headers=h, params=body).json()["voice"] == SAM

    started = c.post("/app/listen/start", headers=h, json={**body, "voice": SAM})
    assert started.status_code == 200 and started.json()["kept"] is False
    assert c.get("/app/listen/state", headers=h, params=other).json()["voice"] == SAM
