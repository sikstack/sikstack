"""Each API key's maker, and a key that lives only while its maker is in the org — a core test.

Postgres-gated like ``tests/test_org_invites`` (its fixture: real sign-up, invite, accept,
removal and leave). Proved here:

* every mint path records the key's maker (``project_credentials.made_by``, revision
  ``0026``): the project Keys page, the org Keys page, the connect page's link,
  design-link and Library sign-ins; the project's and the org's Keys lists name it, and
  a key with no maker (made before makers were recorded) reads ``made_by: null`` and an
  owner still revokes it;
* removing a member, or a member leaving, revokes every key the member made in that org
  (its project key, its workspace key, its Library key: each a 401 on the next call)
  and the owner's keys keep working;
* the resolver checks the maker's membership itself (one join), so a key whose maker is
  out of the org is refused even before any revocation, and a re-invited member's old
  keys stay dead while a newly minted one works;
* a key is never made for an account that is out of the org (the mint holds the
  membership), and a connect code approved by an account that left before the machine
  collected it mints nothing;
* making an item Public with an org key needs that key's maker to own the org: a
  member's Library key gets a 403 on Public and sets Members and Link; the owner's, and
  a key with no maker, make it Public; an owner who stepped down loses it;
* so does every other owner-only act an org key reaches (the sweep): the Listen runner
  API (claim, heartbeat, upload, finish, fail) and deleting feedback, each following its
  maker's role through a step-down and a promotion, while a member's key keeps every
  act a member's session has;
* a member revokes an org key it made (its Library key), and no other: an owner's key
  and one with no maker stay a 403 for it; the owner revokes any;
* deleting an account revokes the keys it made, so the ``SET NULL`` that follows leaves
  no live key with no maker.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.test_installs import _ENGINE_HEADERS
from tests.test_org_invites import PASSWORD, _account, _in, _invite, org  # noqa: F401


@pytest.fixture(autouse=True)
def _installs_unlimited(monkeypatch):
    import server.installs_api as installs_api

    monkeypatch.setattr(installs_api, "_rate_windows", {})


def _bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def _uid(client, email: str) -> str:
    with client.db.connect() as conn:
        return str(conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).scalar_one())


def _row(client, key: str) -> dict:
    from server.accounts.security import sha256_hex

    with client.db.connect() as conn:
        return dict(
            conn.execute(
                text("SELECT * FROM project_credentials WHERE token_hash = :h"), {"h": sha256_hex(key)}
            ).mappings().one()
        )


def _team(client) -> dict:
    """An owner and an invited member of the owner's org, with the project ``team`` in it."""

    owner = _account(client)
    oid = owner["default_org"]
    member = _account(client)
    code = _invite(client, owner, oid, member["email"])
    assert client.post(f"/app/invite/{code}/accept", headers=member["h"]).status_code == 200
    oh, mh = _in(owner["h"], oid), _in(member["h"], oid)
    res = client.post("/app/projects", json={"name": "team"}, headers=oh)
    assert res.status_code == 201, res.text
    rows = client.get("/app/members", headers=oh).json()["members"]
    mid = next(r["id"] for r in rows if r["email"] == member["email"])
    return {
        "owner": owner, "member": member, "oid": oid, "oh": oh, "mh": mh, "mid": mid,
        "pid": res.json()["project"]["id"],
    }


def _connect(client, who_h: dict, kind: str, *, org_id: str | None = None, project_id: str | None = None,
             repo: str = "laptop") -> str:
    """A connect-page sign-in of a new machine: start, approve as ``who_h``, collect; the key."""

    body = {"install_id": str(uuid4()), "repo": repo, "plugin_version": "1.0.0", "kind": kind}
    if project_id is not None:
        body["project_id"] = project_id
    started = client.post("/api/installs/sign-in", json=body)
    assert started.status_code == 200, started.text
    approval = {"org_id": org_id} if org_id is not None else {}
    res = client.post(f"/app/connect/{started.json()['code']}/approve", json=approval, headers=who_h)
    assert res.status_code == 200, res.text
    polled = client.post("/api/installs/sign-in/poll", json={"poll_token": started.json()["poll_token"]}).json()
    assert polled["status"] == "approved" and "key" in polled, polled
    return polled["key"]


def _workspace_head(client, key: str, pid: str) -> int:
    return client.get(f"/api/workspace/{pid}/head", headers={**_bearer(key), **_ENGINE_HEADERS}).status_code


def _member_keys(client, t: dict) -> dict[str, str]:
    """The member's keys in the team org: a project key, a workspace key and a Library key."""

    res = client.post(f"/app/projects/{t['pid']}/credentials", json={"name": "ci"}, headers=t["mh"])
    assert res.status_code == 201, res.text
    return {
        "project": res.json()["key"],
        "workspace": _connect(client, t["mh"], "link", project_id=t["pid"]),
        "library": _connect(client, t["mh"], "library", org_id=t["oid"]),
    }


def _owner_keys(client, t: dict) -> dict[str, str]:
    org_key = client.post("/app/credentials", headers=t["oh"])
    assert org_key.status_code == 201, org_key.text
    return {
        "org": org_key.json()["key"],
        "workspace": _connect(client, t["oh"], "link", project_id=t["pid"], repo="desk"),
        "library": _connect(client, t["oh"], "library", org_id=t["oid"], repo="desk"),
    }


def _works(client, keys: dict[str, str], pid: str) -> dict[str, int]:
    """Each key's status on its own kind of route: the workspace head, else the Library's project list."""

    return {
        name: _workspace_head(client, key, pid) if name == "workspace" else client.get(
            "/api/projects", headers=_bearer(key)
        ).status_code
        for name, key in keys.items()
    }


# --- every mint path records its maker; the Keys lists name it --------------------------------


def test_every_mint_path_records_its_maker_and_the_keys_lists_name_it(org):
    t = _team(org)
    owner_id, member_id = _uid(org, t["owner"]["email"]), _uid(org, t["member"]["email"])
    page_project = org.post(f"/app/projects/{t['pid']}/credentials", json={"name": "ci"}, headers=t["mh"])
    assert page_project.status_code == 201, page_project.text
    assert page_project.json()["credential"]["made_by"] == {"id": member_id, "email": t["member"]["email"]}
    page_org = org.post("/app/credentials", json={"name": "ops"}, headers=t["oh"])
    assert page_org.status_code == 201, page_org.text
    assert page_org.json()["credential"]["made_by"] == {"id": owner_id, "email": t["owner"]["email"]}
    made = {
        "project page": (page_project.json()["key"], member_id),
        "org page": (page_org.json()["key"], owner_id),
        "link": (_connect(org, t["mh"], "link", project_id=t["pid"]), member_id),
        "design-link": (_connect(org, t["oh"], "design", project_id=t["pid"]), owner_id),
        "library": (_connect(org, t["mh"], "library", org_id=t["oid"]), member_id),
    }
    for path, (key, maker) in made.items():
        assert str(_row(org, key)["made_by"]) == maker, path

    project_list = org.get(f"/app/projects/{t['pid']}/credentials", headers=t["oh"]).json()["credentials"]
    makers = {c["token_prefix"]: c["made_by"] for c in project_list}
    for path in ("project page", "link", "design-link"):
        key, maker = made[path]
        email = t["member"]["email"] if maker == member_id else t["owner"]["email"]
        assert makers[key[:12]] == {"id": maker, "email": email}, path
    org_list = org.get("/app/credentials", headers=t["oh"]).json()["credentials"]
    makers = {c["token_prefix"]: c["made_by"] for c in org_list}
    assert makers[made["org page"][0][:12]] == {"id": owner_id, "email": t["owner"]["email"]}
    assert makers[made["library"][0][:12]] == {"id": member_id, "email": t["member"]["email"]}


def test_a_key_with_no_maker_reads_so_and_an_owner_revokes_it(org):
    t = _team(org)
    key = org.post("/app/credentials", headers=t["oh"]).json()["key"]
    with org.db.begin() as conn:  # a key made before makers were recorded
        conn.execute(
            text("UPDATE project_credentials SET made_by = NULL WHERE token_prefix = :p"), {"p": key[:12]}
        )
    listed = {c["token_prefix"]: c for c in org.get("/app/credentials", headers=t["oh"]).json()["credentials"]}
    assert listed[key[:12]]["made_by"] is None
    assert org.get("/api/projects", headers=_bearer(key)).status_code == 200  # resolves as before
    assert org.delete(f"/app/credentials/{listed[key[:12]]['id']}", headers=t["oh"]).status_code == 204
    assert org.get("/api/projects", headers=_bearer(key)).status_code == 401


# --- removal and leave revoke the leaver's keys; the owner's stay ------------------------------


def test_removing_a_member_stops_every_key_it_made_and_the_owners_keep_working(org):
    t = _team(org)
    mine, owners = _member_keys(org, t), _owner_keys(org, t)
    assert set(_works(org, mine, t["pid"]).values()) == {200}
    assert set(_works(org, owners, t["pid"]).values()) == {200}

    assert org.delete(f"/app/members/{t['mid']}", headers=t["oh"]).status_code == 204
    assert _works(org, mine, t["pid"]) == {name: 401 for name in mine}
    assert all(_row(org, key)["revoked_at"] is not None for key in mine.values())
    assert set(_works(org, owners, t["pid"]).values()) == {200}
    assert all(_row(org, key)["revoked_at"] is None for key in owners.values())


def test_a_member_who_leaves_takes_its_keys_with_it(org):
    t = _team(org)
    mine, owners = _member_keys(org, t), _owner_keys(org, t)
    assert org.post("/app/tenant/leave", headers=t["mh"]).status_code == 204
    assert _works(org, mine, t["pid"]) == {name: 401 for name in mine}
    assert all(_row(org, key)["revoked_at"] is not None for key in mine.values())
    assert set(_works(org, owners, t["pid"]).values()) == {200}


def test_a_re_invited_members_old_keys_stay_dead_and_a_new_one_works(org):
    t = _team(org)
    mine = _member_keys(org, t)
    assert org.delete(f"/app/members/{t['mid']}", headers=t["oh"]).status_code == 204
    code = _invite(org, t["owner"], t["oid"], t["member"]["email"])
    assert org.post(f"/app/invite/{code}/accept", headers=t["member"]["h"]).status_code == 200
    assert _works(org, mine, t["pid"]) == {name: 401 for name in mine}
    fresh = org.post(f"/app/projects/{t['pid']}/credentials", headers=t["mh"])
    assert fresh.status_code == 201, fresh.text
    assert org.get("/api/projects", headers=_bearer(fresh.json()["key"])).status_code == 200


def test_the_resolver_refuses_a_key_whose_maker_is_out_of_the_org_before_any_revocation(org):
    t = _team(org)
    key = _member_keys(org, t)["project"]
    member_id = _uid(org, t["member"]["email"])
    with org.db.begin() as conn:  # the membership gone, the key not (yet) revoked: a racing request's view
        conn.execute(
            text("DELETE FROM tenant_members WHERE tenant_id = :t AND user_id = :u"), {"t": t["oid"], "u": member_id}
        )
    assert _row(org, key)["revoked_at"] is None
    assert org.get("/api/projects", headers=_bearer(key)).status_code == 401


def test_no_key_is_made_for_an_account_out_of_the_org(org):
    from server.accounts.security import sha256_hex
    from server.accounts.service import NotAMemberError, get_accounts_service
    from server.accounts.types import CreateProjectCredential

    t = _team(org)
    stranger = _account(org)
    key = f"vk_{uuid4().hex}"
    payload = CreateProjectCredential(
        tenant_id=t["oid"], token_prefix=key[:12], token_hash=sha256_hex(key), made_by=_uid(org, stranger["email"])
    )
    with pytest.raises(NotAMemberError):
        org.portal.call(get_accounts_service().create_project_credential, payload)
    with org.db.connect() as conn:
        assert conn.execute(
            text("SELECT count(*) FROM project_credentials WHERE token_hash = :h"), {"h": sha256_hex(key)}
        ).scalar_one() == 0


def test_a_code_whose_approver_left_before_the_machine_collected_it_mints_nothing(org):
    t = _team(org)
    body = {"install_id": str(uuid4()), "repo": "laptop", "plugin_version": "1.0.0", "project_id": t["pid"]}
    started = org.post("/api/installs/sign-in", json=body).json()
    assert org.post(f"/app/connect/{started['code']}/approve", json={}, headers=t["mh"]).status_code == 200
    assert org.post("/app/tenant/leave", headers=t["mh"]).status_code == 204
    polled = org.post("/api/installs/sign-in/poll", json={"poll_token": started["poll_token"]}).json()
    assert polled == {"status": "expired"}
    with org.db.connect() as conn:
        assert conn.execute(
            text("SELECT count(*) FROM project_credentials WHERE project_id = :p AND made_by = :u"),
            {"p": t["pid"], "u": _uid(org, t["member"]["email"])},
        ).scalar_one() == 0


# --- Public with an org key is its maker's owner act --------------------------------------------


def _doc(slug: str) -> dict:
    return {
        "title": f"Doc {slug}", "markdown": f"# Doc {slug}\n\nBody of {slug}.\n", "project": "team",
        "tags": ["t", "u"], "source_repo": "team", "date": "2026-03-01", "slug": slug,
    }


def test_public_with_an_org_key_needs_its_maker_to_own_the_org(org):
    t = _team(org)
    owners = _connect(org, t["oh"], "library", org_id=t["oid"], repo="desk")
    members = _connect(org, t["mh"], "library", org_id=t["oid"])
    old = org.post("/app/credentials", headers=t["oh"]).json()["key"]
    with org.db.begin() as conn:  # made before makers were recorded: only an owner could make it then
        conn.execute(text("UPDATE project_credentials SET made_by = NULL WHERE token_prefix = :p"), {"p": old[:12]})
    saved = org.post("/api/documents", headers=_bearer(members), json=_doc("plan"))
    assert saved.status_code == 201, saved.text
    rel = saved.json()["rel_path"]

    def share(key: str, state: str) -> int:
        return org.post("/api/share", headers=_bearer(key), json={"document": rel, "state": state}).status_code

    assert share(members, "public") == 403
    assert share(members, "link") == 200 and share(members, "members") == 200
    assert org.post("/api/documents", headers=_bearer(members), json={**_doc("leak"), "share": "public"}).status_code == 403
    assert share(owners, "public") == 200
    assert share(old, "public") == 200

    # The member made an owner: its key publishes; the owner stepped down: its key no longer does.
    assert org.post(f"/app/members/{t['mid']}/owner", headers=t["oh"]).status_code == 204
    assert share(members, "public") == 200
    rows = org.get("/app/members", headers=t["oh"]).json()["members"]
    oid_row = next(r["id"] for r in rows if r["email"] == t["owner"]["email"])
    assert org.post(f"/app/members/{oid_row}/member", headers=t["oh"]).status_code == 204
    assert share(owners, "public") == 403


# --- an account's delete revokes the keys it made -----------------------------------------------


def test_deleting_an_account_revokes_the_keys_it_made_before_its_maker_goes(org):
    t = _team(org)
    mine = _member_keys(org, t)
    res = org.request(
        "DELETE", "/app/account", json={"email": t["member"]["email"], "password": PASSWORD}, headers=t["member"]["h"]
    )
    assert res.status_code == 200, res.text
    for key in mine.values():
        row = _row(org, key)
        assert row["made_by"] is None and row["revoked_at"] is not None
    assert _works(org, mine, t["pid"]) == {name: 401 for name in mine}


# --- every owner-only act an org key reaches is its maker's owner act ---------------------------
#
# The sweep: the routes an org-level ``vk_`` key reaches, each act judged by what the same act
# needs through a session. Owner-only: making an item Public (``/api/share``, ``share: public`` on
# a document or book write), the Listen runner API (claim, heartbeat, upload, finish, fail; no
# session reaches it, it is the org's own machine) and deleting feedback (``/app/feedback/delete``
# is the owner's). Any member's: every read, a document or book write at the project's default
# sharing, Members and Link, a document's delete, usage, and feedback reads, edits and comments.


def _runner(client, key: str) -> dict[str, int]:
    """Each runner route's status for ``key``: an unknown job and a part with no lease of its own."""

    import hashlib

    h, job, body = _bearer(key), str(uuid4()), b"not audio"
    part = {**h, "Content-Type": "audio/mp4", "X-Content-SHA256": hashlib.sha256(body).hexdigest()}
    return {
        "claim": client.post("/api/listen/jobs/claim", headers=h).status_code,
        "heartbeat": client.post(f"/api/listen/jobs/{job}/heartbeat", headers=h).status_code,
        "upload": client.put(f"/api/listen/parts/{'0' * 64}", content=body, headers=part).status_code,
        "finish": client.post(f"/api/listen/jobs/{job}/finish", json={}, headers=h).status_code,
        "fail": client.post(f"/api/listen/jobs/{job}/fail", json={"error": "x"}, headers=h).status_code,
    }


#: A runner key's answers with no job queued: no job to claim, no such job, no lease on the part.
RUNNER_OK = {"claim": 204, "heartbeat": 404, "upload": 409, "finish": 404, "fail": 404}
RUNNER_REFUSED = {name: 403 for name in RUNNER_OK}


def _seen_runners(client, key: str) -> int:
    with client.db.connect() as conn:
        return conn.execute(
            text("SELECT count(*) FROM listen_runners WHERE credential_id = :c"), {"c": _row(client, key)["id"]}
        ).scalar_one()


def _makerless(client, key: str) -> str:
    with client.db.begin() as conn:  # made before makers were recorded: only an owner could make it then
        conn.execute(text("UPDATE project_credentials SET made_by = NULL WHERE token_prefix = :p"), {"p": key[:12]})
    return key


def test_the_listen_runner_api_takes_only_an_org_key_an_owner_made(org):
    t = _team(org)
    members = _connect(org, t["mh"], "library", org_id=t["oid"])
    owners = _connect(org, t["oh"], "library", org_id=t["oid"], repo="desk")
    page = org.post("/app/credentials", headers=t["oh"]).json()["key"]
    old = _makerless(org, org.post("/app/credentials", headers=t["oh"]).json()["key"])

    assert _runner(org, members) == RUNNER_REFUSED
    assert _seen_runners(org, members) == 0  # a refused call never reads as the runner's last call
    for key in (owners, page, old):
        assert _runner(org, key) == RUNNER_OK
        assert _seen_runners(org, key) == 1


def test_a_runner_key_follows_its_makers_role_through_a_step_down_and_a_promotion(org):
    t = _team(org)
    members = _connect(org, t["mh"], "library", org_id=t["oid"])
    owners = org.post("/app/credentials", headers=t["oh"]).json()["key"]
    assert org.post(f"/app/members/{t['mid']}/owner", headers=t["oh"]).status_code == 204
    assert _runner(org, members) == RUNNER_OK
    rows = org.get("/app/members", headers=t["oh"]).json()["members"]
    owner_row = next(r["id"] for r in rows if r["email"] == t["owner"]["email"])
    assert org.post(f"/app/members/{owner_row}/member", headers=t["oh"]).status_code == 204
    assert _runner(org, owners) == RUNNER_REFUSED
    assert org.get("/api/projects", headers=_bearer(owners)).status_code == 200  # still a member's key


def _feedback(client, key: str) -> str:
    body = {"message": "the button is broken", "source": {"product": "app-x"}, "user_id": "u-1", "project": "team"}
    res = client.post("/api/feedback", json=body, headers=_bearer(key))
    assert res.status_code == 202, res.text
    return res.json()["request_id"]


def test_deleting_feedback_with_an_org_key_needs_its_maker_to_own_the_org(org):
    t = _team(org)
    members = _connect(org, t["mh"], "library", org_id=t["oid"])
    owners = _connect(org, t["oh"], "library", org_id=t["oid"], repo="desk")
    old = _makerless(org, org.post("/app/credentials", headers=t["oh"]).json()["key"])
    first, second = _feedback(org, members), _feedback(org, members)

    assert org.delete(f"/api/project/feedback/{first}", headers=_bearer(members)).status_code == 403
    assert org.get(f"/api/project/feedback/{first}", headers=_bearer(members)).status_code == 200
    assert org.patch(
        f"/api/project/feedback/{first}", json={"comment": "seen"}, headers=_bearer(members)
    ).status_code == 200
    assert org.delete(f"/api/project/feedback/{first}", headers=_bearer(owners)).status_code == 204
    assert org.delete(f"/api/project/feedback/{second}", headers=_bearer(old)).status_code == 204

    # The owner stepped down: its key no longer deletes; the member made owner: its key does.
    third = _feedback(org, owners)
    assert org.post(f"/app/members/{t['mid']}/owner", headers=t["oh"]).status_code == 204
    rows = org.get("/app/members", headers=t["oh"]).json()["members"]
    owner_row = next(r["id"] for r in rows if r["email"] == t["owner"]["email"])
    assert org.post(f"/app/members/{owner_row}/member", headers=t["oh"]).status_code == 204
    assert org.delete(f"/api/project/feedback/{third}", headers=_bearer(owners)).status_code == 403
    assert org.delete(f"/api/project/feedback/{third}", headers=_bearer(members)).status_code == 204


def test_a_members_org_key_does_what_a_members_session_does_and_no_owner_act(org):
    t = _team(org)
    members = _connect(org, t["mh"], "library", org_id=t["oid"])
    h = _bearer(members)
    saved = org.post("/api/documents", headers=h, json=_doc("sweep"))
    assert saved.status_code == 201, saved.text
    rel = saved.json()["rel_path"]
    fid = _feedback(org, members)

    any_member = {
        "read projects": org.get("/api/projects", headers=h).status_code,
        "read documents": org.get("/api/documents", headers=h).status_code,
        "search": org.get("/api/search", params={"q": "sweep"}, headers=h).status_code,
        "usage": org.get("/api/usage", headers=h).status_code,
        "feedback list": org.get("/api/project/feedback", headers=h).status_code,
        "feedback usage": org.get("/api/project/usage", headers=h).status_code,
        "feedback comment": org.post(
            f"/api/project/feedback/{fid}/comments", json={"body": "seen"}, headers=h
        ).status_code,
        "share members": org.post("/api/share", headers=h, json={"document": rel, "state": "members"}).status_code,
        "share link": org.post("/api/share", headers=h, json={"document": rel, "state": "link"}).status_code,
        "delete document": org.delete(f"/api/documents/by-path/{rel}", params={"commit": "false"},
                                      headers=h).status_code,
    }
    assert any_member == {
        "read projects": 200, "read documents": 200, "search": 200, "usage": 200, "feedback list": 200,
        "feedback usage": 200, "feedback comment": 201, "share members": 200, "share link": 200,
        "delete document": 200,
    }
    owner_only = {
        "publish public": org.post("/api/documents", headers=h, json={**_doc("pub"), "share": "public"}).status_code,
        "runner claim": org.post("/api/listen/jobs/claim", headers=h).status_code,
        "feedback delete": org.delete(f"/api/project/feedback/{fid}", headers=h).status_code,
    }
    assert owner_only == {"publish public": 403, "runner claim": 403, "feedback delete": 403}


# --- a member revokes an org key it made ---------------------------------------------------------


def test_a_member_revokes_an_org_key_it_made_and_no_other(org):
    t = _team(org)
    mine = _connect(org, t["mh"], "library", org_id=t["oid"])
    spare = _connect(org, t["mh"], "library", org_id=t["oid"], repo="spare")
    owners = org.post("/app/credentials", headers=t["oh"]).json()["key"]
    old = _makerless(org, org.post("/app/credentials", headers=t["oh"]).json()["key"])
    listed = {c["token_prefix"]: c for c in org.get("/app/credentials", headers=t["mh"]).json()["credentials"]}
    assert listed[mine[:12]]["made_by"]["email"] == t["member"]["email"]

    for other in (owners, old):
        assert org.delete(f"/app/credentials/{listed[other[:12]]['id']}", headers=t["mh"]).status_code == 403
        assert org.get("/api/projects", headers=_bearer(other)).status_code == 200

    res = org.delete(f"/app/credentials/{listed[mine[:12]]['id']}", headers=t["mh"])
    assert res.status_code == 204, res.text
    assert org.delete(f"/app/credentials/{uuid4()}", headers=t["mh"]).status_code == 404
    assert org.get("/api/projects", headers=_bearer(mine)).status_code == 401
    after = {c["token_prefix"]: c for c in org.get("/app/credentials", headers=t["mh"]).json()["credentials"]}
    assert after[mine[:12]]["revoked_at"] is not None

    # The owner revokes any key: the member's, and one with no maker.
    for key in (spare, old):
        assert org.delete(f"/app/credentials/{after[key[:12]]['id']}", headers=t["oh"]).status_code == 204
        assert org.get("/api/projects", headers=_bearer(key)).status_code == 401
