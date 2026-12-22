"""No org has a plan or a cap on what it holds; only the account rate rows refuse.

Proved against the real routes, with every number at its default (no knob lowered):

* O1 a fresh account makes a 2nd and a 3rd org;
* O2 an org makes an 11th and a 12th project by every path that makes one
  (``POST /app/projects``, a publish, a book PUT, a Feedback capture);
* O3 publishes past 60 in a day are stored, and every one is embedded;
* O4 a Library publish and a book PUT past 100 MB of the org's content root, a design build
  past 200 MB of the org's builds, and an attachment past 100 MB of the org's attachments
  all store (the shared pools permitting);
* O5 an org's owner invites with no plan change, and the invitee joins by the accept, by
  sign-up and by a waitlisted sign-in, with an org already holding members and invites;
* O6 ``/app/usage`` and ``/api/usage`` carry no ``plan`` or ``caps``; ``/auth/me`` and
  ``/app/tenant`` no ``plan``;
* O7 the 4th invite in an hour and the 11th org in a day answer 429 with
  ``{"detail", "reason": "cap", "cap": {...}}`` and write one ``cap.hit:<name>`` row;
  nothing in O1 to O5 writes any; an account row's hit lands on an org the account owns,
  never on another owner's org it acts in (``limits.account_hit_org``).

Postgres-gated (``KB_TEST_DATABASE_URL``), like its neighbours.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from server import config, limits, publish
from server import main as main_mod
from tests.test_design_builds import _account as _design_account
from tests.test_design_builds import _publish as _design_publish
from tests.test_design_builds import db  # noqa: F401
from tests.test_documents_api import _project, _signup, documents_client  # noqa: F401
from tests.test_feedback_api import PNG, _h, _upload, fb  # noqa: F401
from tests.test_feedback_api import _key as _fb_key
from tests.test_feedback_api import _signup as _fb_signup
from tests.test_org_invites import (  # noqa: F401
    PASSWORD,
    _account,
    _email,
    _in,
    _invite,
    _new_org,
    org,
)

MB = 1024 * 1024


@pytest.fixture(autouse=True)
def _fresh():
    limits.reset_anonymous_reads()
    limits.reset_pool_mail()
    yield
    limits.reset_anonymous_reads()
    limits.reset_pool_mail()


def _hits(engine, tenant: str, name: str | None = None) -> int:
    """``cap.hit`` rows of ``tenant`` (one row's, or every one)."""

    where = "event_type = :t" if name else "event_type LIKE 'cap.hit:%'"
    with engine.connect() as conn:
        return conn.execute(
            text(f"SELECT count(*) FROM usage_events WHERE tenant_id = :o AND {where}"),
            {"o": tenant, "t": f"cap.hit:{name}"},
        ).scalar_one()


def _key(client, headers: dict) -> dict:
    res = client.post("/app/credentials", headers=headers)
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['key']}"}


def _publish(client, key: dict, project: str, slug: str, body: str = "Body.\n"):
    return client.post(
        "/api/documents",
        headers=key,
        json={"title": f"Doc {slug}", "markdown": f"# {slug}\n\n{body}", "project": project,
              "tags": ["t", "u"], "source_repo": "lab", "date": "2026-03-01", "slug": slug},
    )


def _book(client, key: dict, project: str, slug: str = "guide"):
    return client.put(
        f"/api/books/{project}/{slug}",
        headers=key,
        json={"title": "Guide", "kind": "codebase", "chapters": []},
    )


def _capture(client, key: dict, project: str):
    return client.post(
        "/api/feedback",
        headers=key,
        json={"message": "it broke", "source": {"product": "app-x"}, "user_id": "u-1",
              "project": project},
    )


def _rate_refused(res, name: str, used: int, limit: int) -> None:
    """A rate row's refusal: a 429 in the shape the plugin and the MCP relay read."""

    assert res.status_code == 429, res.text
    body = res.json()
    assert set(body) == {"detail", "reason", "cap"}, body
    assert body["reason"] == "cap" and isinstance(body["detail"], str) and body["detail"]
    assert body["cap"] == {"name": name, "used": used, "limit": limit, "unit": "count"}, body


# -- O1: orgs ----------------------------------------------------------------------------


def test_a_fresh_account_makes_a_second_and_a_third_org(org):
    me = _account(org)
    two = _new_org(org, me, "Two")
    three = _new_org(org, me, "Three")
    tenants = {t["id"] for t in org.get("/auth/me", headers=me["h"]).json()["tenants"]}
    assert {me["default_org"], two, three} <= tenants and len(tenants) == 3
    assert _hits(org.db, me["default_org"]) == 0


# -- O2: projects ------------------------------------------------------------------------


def test_an_org_makes_an_eleventh_project_at_every_path(org):
    me = _account(org)
    tenant, h = me["default_org"], me["h"]
    key = _key(org, h)
    for n in range(10):
        assert org.post("/app/projects", json={"name": f"p{n}"}, headers=h).status_code == 201
    assert org.post("/app/projects", json={"name": "eleventh"}, headers=h).status_code == 201
    assert _publish(org, key, "by-publish", "one").status_code == 201
    assert _book(org, key, "by-book").status_code == 200
    assert _capture(org, key, "by-capture").status_code == 202
    names = [p["name"] for p in org.get("/app/projects", headers=h).json()["projects"]]
    assert len(names) == 14 and {"eleventh", "by-publish", "by-book", "by-capture"} <= set(names)
    assert _hits(org.db, tenant) == 0


# -- O3: publishes and their embeds ------------------------------------------------------


def test_publishes_past_sixty_a_day_are_stored_and_every_one_embedded(documents_client, monkeypatch):  # noqa: F811
    client, engine = documents_client
    done: list[str] = []
    monkeypatch.setattr(config, "embeddings_enabled", lambda: True)
    monkeypatch.setattr(main_mod, "_embed_task", lambda **kw: (lambda: done.append(kw["title"])))
    h, tenant = _signup(client, f"open-{uuid4()}@example.com")
    _project(client, h, "lab")
    key = _key(client, h)
    at = datetime.now(UTC) - timedelta(hours=1)
    with engine.begin() as conn:  # the day's 60 publishes, the old cap and four times the old embed budget
        for _ in range(60):
            conn.execute(
                text("INSERT INTO usage_events (id, tenant_id, event_type, occurred_at) "
                     "VALUES (:i, :t, 'document.created', :at)"),
                {"i": uuid4(), "t": tenant, "at": at},
            )
    for slug in ("sixty-first", "sixty-second"):
        res = _publish(client, key, "lab", slug)
        assert res.status_code == 201, res.text
    assert publish.drain(timeout=10)
    assert done == ["Doc sixty-first", "Doc sixty-second"]
    assert _hits(engine, tenant) == 0


# -- O4: bytes ---------------------------------------------------------------------------


def test_library_writes_past_the_old_org_storage_store(org, tmp_path):
    me = _account(org)
    tenant, h = me["default_org"], me["h"]
    key = _key(org, h)
    assert _publish(org, key, "lab", "first").status_code == 201
    root = tmp_path / "tenants" / tenant
    assert root.is_dir()
    with open(root / "filler.bin", "wb") as filler:  # 150 MB on paper, sparse on disk
        filler.truncate(150 * MB)
    assert _publish(org, key, "lab", "past-old-cap", "x" * 4000).status_code == 201
    assert _book(org, key, "lab").status_code == 200
    assert _hits(org.db, tenant) == 0
    os.remove(root / "filler.bin")


def test_a_design_build_past_the_old_org_total_stores(db):  # noqa: F811
    client, engine = db[0], db[1]
    account = _design_account(client)
    first = _design_publish(client, account)
    assert first.status_code == 201, first.text
    with engine.begin() as conn:  # the org's builds now read as 300 MB together
        conn.execute(text("UPDATE design_builds SET size_bytes = :s WHERE id = :i"),
                     {"s": 300 * MB, "i": first.json()["build"]["id"]})
    second = _design_publish(client, account)
    assert second.status_code == 201, second.text


def test_an_attachment_past_the_old_org_quota_stores(fb, monkeypatch):  # noqa: F811
    from sqlalchemy import create_engine

    owner = _fb_signup(fb)
    key = _fb_key(fb, owner, scope="capture")
    first = _upload(fb, _h(key))
    assert first.status_code == 201, first.text
    engine = create_engine(os.environ["DATABASE_URL"])  # the fixture's own database
    try:
        with engine.begin() as conn:  # the org's attachments now read as 150 MB together
            stored = conn.execute(text("SELECT coalesce(sum(byte_size), 0) FROM feedback_attachments")).scalar_one()
            conn.execute(text("UPDATE feedback_attachments SET byte_size = :s WHERE id = :i"),
                         {"s": 150 * MB, "i": first.json()["attachment_id"]})
    finally:
        engine.dispose()
    # The shared pools' ceilings with room: only an org's own quota could refuse, and none is left.
    monkeypatch.setenv("KB_FEEDBACK_ATTACHMENTS_TOTAL_MAX_BYTES", str(stored + 400 * MB))
    monkeypatch.setenv("KB_FEEDBACK_ATTACHMENTS_UNLINKED_MAX_BYTES", str(stored + 400 * MB))
    second = _upload(fb, _h(key))
    assert second.status_code == 201, second.text


# -- O5: members -------------------------------------------------------------------------


def test_an_owner_invites_and_the_invitee_joins_every_way(org, monkeypatch):
    owner = _account(org)
    tenant = owner["default_org"]
    h = _in(owner["h"], tenant)
    joiner = _account(org)
    stranger = _email()
    waiting = _email()
    monkeypatch.setenv("KB_SIGNUP_WAITLIST", "1")
    assert org.post("/auth/signup", json={"email": waiting, "password": PASSWORD}).status_code == 202
    monkeypatch.delenv("KB_SIGNUP_WAITLIST")

    code_joiner = _invite(org, owner, tenant, joiner["email"])  # a one-member org invites
    code_stranger = _invite(org, owner, tenant, stranger)
    code_waiting = _invite(org, owner, tenant, waiting)

    accepted = org.post(f"/app/invite/{code_joiner}/accept", headers=joiner["h"])
    assert accepted.status_code == 200 and accepted.json()["state"] == "joined", accepted.text
    signup = org.post("/auth/signup", json={"email": stranger, "password": PASSWORD, "invite": code_stranger})
    assert signup.status_code == 201 and signup.json()["joined"]["id"] == tenant, signup.text
    login = org.post("/auth/login", json={"email": waiting, "password": PASSWORD, "invite": code_waiting})
    assert login.status_code == 200 and "token" in login.json(), login.text

    members = {m["email"] for m in org.get("/app/members", headers=h).json()["members"]}
    assert members == {owner["email"], joiner["email"], stranger, waiting}
    assert _hits(org.db, tenant) == 0


# -- O6: no plan in any answer -----------------------------------------------------------


def test_no_answer_carries_a_plan_or_caps(org):
    me = _account(org)
    h = me["h"]
    usage = org.get("/app/usage", headers=h)
    assert usage.status_code == 200, usage.text
    assert {"window", "totals", "daily_counts", "projects"} <= set(usage.json())
    assert "plan" not in usage.json() and "caps" not in usage.json()
    api = org.get("/api/usage", headers=_key(org, h))
    assert api.status_code == 200, api.text
    assert "plan" not in api.json() and "caps" not in api.json()
    assert all("plan" not in t for t in org.get("/auth/me", headers=h).json()["tenants"])
    assert "plan" not in org.get("/app/tenant", headers=h).json()["tenant"]


# -- O7: the rate rows -------------------------------------------------------------------


def test_the_fourth_invite_in_an_hour_is_the_rate_rows_429(org):
    owner = _account(org)
    tenant = owner["default_org"]
    h = _in(owner["h"], tenant)
    for _ in range(limits.INVITES_PER_HOUR):
        _invite(org, owner, tenant, _email())
    refused = org.post("/app/invites", json={"email": _email()}, headers=h)
    _rate_refused(refused, "invites_per_hour", 3, 3)
    assert _hits(org.db, tenant, "invites_per_hour") == 1
    assert _hits(org.db, tenant) == 1


def test_the_eleventh_org_in_a_day_is_the_rate_rows_429(org):
    me = _account(org)
    for n in range(limits.ORGS_PER_DAY):
        _new_org(org, me, f"Org {n}")
    refused = org.post("/app/orgs", json={"name": "One too many"}, headers=me["h"])
    _rate_refused(refused, "orgs_per_day", 10, 10)
    assert "try tomorrow" in refused.json()["detail"]
    assert _hits(org.db, me["default_org"], "orgs_per_day") == 1
    assert _hits(org.db, me["default_org"]) == 1


def test_an_account_rows_hit_lands_on_an_org_the_account_owns(org, monkeypatch):
    """``limits.account_hit_org``: acting in another owner's org, a member's ``orgs_per_day`` hit is written to
    an org it owns, never to the org it acts in; owning none, the active org is the only one."""

    from server import orgs_api

    host = _account(org)
    theirs = host["default_org"]
    me = _account(org)
    mine = me["default_org"]
    code = _invite(org, host, theirs, me["email"])
    assert org.post(f"/app/invite/{code}/accept", headers=me["h"]).status_code == 200
    monkeypatch.setattr(orgs_api, "ORGS_PER_DAY", 0)  # the next org is past the row

    # Acting in the host's org, the hit goes to the org I own.
    refused = org.post("/app/orgs", json={"name": "Mine 2"}, headers=_in(me["h"], theirs))
    _rate_refused(refused, "orgs_per_day", 0, 0)
    assert (_hits(org.db, mine, "orgs_per_day"), _hits(org.db, theirs, "orgs_per_day")) == (1, 0)
    # Acting in my own org, it goes there too.
    refused = org.post("/app/orgs", json={"name": "Mine 3"}, headers=_in(me["h"], mine))
    _rate_refused(refused, "orgs_per_day", 0, 0)
    assert (_hits(org.db, mine, "orgs_per_day"), _hits(org.db, theirs, "orgs_per_day")) == (2, 0)

    # Owning none (my org deleted, a member elsewhere): the active org is the only one.
    gone = org.request("DELETE", "/app/tenant", json={"name": "Personal"}, headers=_in(me["h"], mine))
    assert gone.status_code == 200, gone.text
    refused = org.post("/app/orgs", json={"name": "Day"}, headers=_in(me["h"], theirs))
    _rate_refused(refused, "orgs_per_day", 0, 0)
    assert _hits(org.db, theirs, "orgs_per_day") == 1
