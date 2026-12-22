"""The ``library`` sign-in kind and ``GET /api/usage``: Postgres-gated like ``test_installs``.

A ``library`` code signs a machine in to the Library (``sikstack library login``): the
connect page offers every org the account is a member of and never a project, the
approval picks one, and the first approved poll mints an org-level (``project_id
NULL``) ``full`` key named ``sikstack library (<repo>)``, its maker the approver, which
every Library route accepts. A later library sign-in of the same install into the same
org revokes that install's earlier library key of that org and no other key: a machine
signed in to a second org keeps the first org's key. ``GET /api/usage`` answers a full
key with its org's ``/app/usage`` payload.
"""

from __future__ import annotations

from uuid import uuid4

from sqlalchemy import text

from tests.test_installs import (  # noqa: F401 - the fixture
    _ENGINE_HEADERS,
    _install_row,
    _make_project,
    _poll,
    _project_count,
    _read,
    _second_org,
    _signup,
    _start_with,
    db,
)


def _library(client, install_id: str | None = None, repo: str = "mac-mini", **extra) -> dict:
    res = _start_with(client, install_id or str(uuid4()), repo=repo, kind="library", **extra)
    assert res.status_code == 200, res.text
    return res.json()


def _approve(client, started: dict, account: dict, body: dict | None = None):
    return client.post(f"/app/connect/{started['code']}/approve", json=body or {}, headers=account["session"])


def _bearer(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"}


def _credential(engine, key: str) -> dict:
    from server.accounts.security import sha256_hex

    with engine.connect() as conn:
        return dict(
            conn.execute(
                text("SELECT * FROM project_credentials WHERE token_hash = :h"), {"h": sha256_hex(key)}
            ).mappings().one()
        )


def _member_of(engine, org: str, account: dict, role: str = "member") -> None:
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO tenant_members (id, tenant_id, user_id, role, created_at) VALUES (:i, :t, :u, :r, now())"),
            {"i": str(uuid4()), "t": org, "u": account["user"]["id"], "r": role},
        )


def _set_role(engine, org: str, account: dict, role: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE tenant_members SET role = :r WHERE tenant_id = :t AND user_id = :u"),
            {"r": role, "t": org, "u": account["user"]["id"]},
        )


# --- the start (claim 1) ---------------------------------------------------------------


def test_a_library_start_is_accepted_and_stores_no_target(db):
    client, engine = db
    started = _library(client, project_id=str(uuid4()))
    with engine.connect() as conn:
        stored = conn.execute(
            text("SELECT kind, target_project_id FROM install_sign_ins WHERE code = :c"),
            {"c": started["code"].replace("-", "")},
        ).one()
    assert (stored.kind, stored.target_project_id) == ("library", None)
    assert set(started) == {"code", "url", "poll_token", "expires_in", "interval"}
    for kind in ("Library", "libraries", "org"):
        bad = _start_with(client, str(uuid4()), kind=kind)
        assert bad.status_code == 400 and bad.json() == {"detail": "kind is not valid"}, (kind, bad.text)


# --- the read (claim 2) ----------------------------------------------------------------


def test_a_library_read_offers_every_org_the_account_is_in_and_never_a_project(db):
    client, engine = db
    owner = _signup(client)
    _make_project(client, owner, "a-project")
    acme = _second_org(engine, owner, "Acme")
    stranger = _signup(client)
    _member_of(engine, stranger["tenant"]["id"], owner)  # a member there, not an owner: offered too
    started = _library(client, repo="mac-mini", project_id=str(uuid4()))

    out = _read(client, started)
    assert out["state"] == "out" and out["kind"] == "library" and "target" not in out

    ready = _read(client, started, owner)
    assert ready["state"] == "ready" and ready["kind"] == "library" and ready["target"] is None
    assert ready["install"]["repo"] == "mac-mini"
    assert ready["account"] == {
        "email": owner["user"]["email"],
        "orgs": [
            {"id": owner["tenant"]["id"], "name": owner["tenant"]["name"]},
            {"id": acme, "name": "Acme"},
            {"id": stranger["tenant"]["id"], "name": stranger["tenant"]["name"]},
        ],
    }
    assert "a-project" not in str(ready) and "new_name" not in str(ready)


def test_a_library_read_for_an_account_that_owns_no_org_offers_the_orgs_it_is_in(db):
    client, engine = db
    owner, helper = _signup(client), _signup(client)
    _member_of(engine, owner["tenant"]["id"], helper)
    _set_role(engine, helper["tenant"]["id"], helper, "member")  # stepped down in its own org
    started = _library(client)
    ready = _read(client, started, helper)
    assert ready["state"] == "ready", ready
    assert ready["account"]["orgs"] == [
        {"id": helper["tenant"]["id"], "name": helper["tenant"]["name"]},
        {"id": owner["tenant"]["id"], "name": owner["tenant"]["name"]},
    ]


# --- the approval (claim 3) ------------------------------------------------------------


def test_a_library_approval_takes_an_org_and_makes_no_project(db):
    client, engine = db
    owner = _signup(client)
    started = _library(client)
    before = _project_count(engine, owner)
    for body in ({"project_id": str(uuid4())}, {"new_name": "x"}, {"org_id": owner["tenant"]["id"], "new_name": "x"}):
        bad = _approve(client, started, owner, body)
        assert bad.status_code == 400, (body, bad.text)
    res = _approve(client, started, owner)  # one owned org: no pick
    assert res.status_code == 200, res.text
    assert res.json() == {
        "state": "connected", "org_id": owner["tenant"]["id"],
        "org": {"id": owner["tenant"]["id"], "name": owner["tenant"]["name"]},
    }
    assert _project_count(engine, owner) == before
    assert str(_install_row(engine, _install_of(engine, started))["claimed_by"]) == owner["user"]["id"]
    assert _read(client, started, owner) == {
        "state": "already", "code": started["code"], "kind": "library",
        "org": {"id": owner["tenant"]["id"], "name": owner["tenant"]["name"]},
    }


def _install_of(engine, started: dict) -> str:
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT i.install_id FROM installs i JOIN install_sign_ins s ON s.install_id = i.id WHERE s.code = :c"),
            {"c": started["code"].replace("-", "")},
        ).scalar_one()


def test_a_library_approval_with_two_owned_orgs_needs_the_pick(db):
    client, engine = db
    owner = _signup(client)
    acme = _second_org(engine, owner, "Acme")
    started = _library(client)
    assert _approve(client, started, owner).status_code == 400
    res = _approve(client, started, owner, {"org_id": acme})
    assert res.status_code == 200, res.text
    assert res.json()["org"] == {"id": acme, "name": "Acme"}
    first = _poll(client, started).json()
    assert first["org_id"] == acme and first["org_name"] == "Acme"


def test_a_library_approval_into_an_org_not_the_accounts_is_a_404_and_another_accounts_install_a_403(db):
    client, engine = db
    owner, stranger = _signup(client), _signup(client)
    started = _library(client)
    res = _approve(client, started, owner, {"org_id": stranger["tenant"]["id"]})
    assert res.status_code == 404, res.text
    assert _poll(client, started).json() == {"status": "pending"}
    assert _install_row(engine, _install_of(engine, started))["claimed_by"] is None

    assert _approve(client, started, owner).status_code == 200
    again = _library(client, _install_of(engine, started))
    assert _approve(client, again, stranger).status_code == 403
    assert _read(client, again, stranger) == {"state": "other", "code": again["code"], "kind": "library"}


# --- the poll and the key (claims 4, 5) --------------------------------------------------


def test_the_first_poll_mints_an_org_level_full_key_that_the_library_routes_take(db):
    client, engine = db
    owner = _signup(client)
    started = _library(client, repo="mac-mini")
    assert _approve(client, started, owner).status_code == 200
    first = _poll(client, started).json()
    assert set(first) == {"status", "key", "org_id", "org_name", "email", "web_url"}
    assert first["status"] == "approved" and first["key"].startswith("vk_")
    assert first["org_id"] == owner["tenant"]["id"] and first["org_name"] == owner["tenant"]["name"]
    assert first["email"] == owner["user"]["email"]
    assert first["web_url"] == "https://web.example/library"
    second = _poll(client, started).json()
    assert second == {k: v for k, v in first.items() if k != "key"}

    row = _credential(engine, first["key"])
    assert row["project_id"] is None and row["scope"] == "full" and row["revoked_at"] is None
    assert str(row["tenant_id"]) == owner["tenant"]["id"] and row["name"] == "sikstack library (mac-mini)"

    key = _bearer(first["key"])
    assert client.get("/api/projects", headers=key).status_code == 200
    doc = {
        "title": "Library Key", "markdown": "# Library Key\n\nBody.\n",
        "project": "default", "tags": ["testing", "library"], "source_repo": "libkey", "commit": False,
    }
    saved = client.post("/api/documents", json=doc, headers=key)
    assert saved.status_code == 201, saved.text


def test_a_member_signs_a_machine_in_to_the_team_org_and_its_key_names_the_member(db):
    client, engine = db
    owner, member = _signup(client), _signup(client)
    team = owner["tenant"]["id"]
    _member_of(engine, team, member)
    started = _library(client, repo="laptop")
    res = _approve(client, started, member, {"org_id": team})
    assert res.status_code == 200, res.text
    first = _poll(client, started).json()
    assert first["status"] == "approved" and first["org_id"] == team, first
    row = _credential(engine, first["key"])
    assert str(row["made_by"]) == member["user"]["id"] and str(row["tenant_id"]) == team
    assert client.get("/api/projects", headers=_bearer(first["key"])).status_code == 200


def test_a_poll_whose_approver_stepped_down_still_mints_and_one_whose_approver_left_mints_nothing(db):
    client, engine = db
    owner, co = _signup(client), _signup(client)
    _member_of(engine, owner["tenant"]["id"], co, "owner")
    stepped = _library(client)
    assert _approve(client, stepped, owner).status_code == 200
    _set_role(engine, owner["tenant"]["id"], owner, "member")
    assert _poll(client, stepped).json()["status"] == "approved"  # still a member: its key is a member's

    gone = _library(client)
    assert _approve(client, gone, co, {"org_id": owner["tenant"]["id"]}).status_code == 200
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM tenant_members WHERE tenant_id = :t AND user_id = :u"),
            {"t": owner["tenant"]["id"], "u": co["user"]["id"]},
        )
    assert _poll(client, gone).json() == {"status": "expired"}
    with engine.connect() as conn:
        assert conn.execute(
            text("SELECT count(*) FROM project_credentials WHERE tenant_id = :t AND made_by = :u"),
            {"t": owner["tenant"]["id"], "u": co["user"]["id"]},
        ).scalar_one() == 0


# --- one live library key per install and org (claim 6) ------------------------------------


def test_a_later_library_sign_in_revokes_that_installs_earlier_library_key_of_that_org_and_no_other(db):
    client, engine = db
    owner = _signup(client)
    acme = _second_org(engine, owner, "Acme")
    install = str(uuid4())

    # A link from the same install, a Keys-page org key named like a library key, another install's library key.
    link = _start_with(client, install, repo="mac-mini").json()
    assert _approve(client, link, owner, {"org_id": acme}).status_code == 200
    link_key = _poll(client, link).json()["key"]
    page = client.post(
        "/app/credentials", json={"name": "sikstack library (mac-mini)"}, headers=owner["session"]
    )
    assert page.status_code == 201, page.text
    page_key = page.json()["key"]
    elsewhere = _library(client, repo="mac-mini")
    assert _approve(client, elsewhere, owner, {"org_id": acme}).status_code == 200
    elsewhere_key = _poll(client, elsewhere).json()["key"]

    first = _library(client, install, repo="mac-mini")
    assert _approve(client, first, owner, {"org_id": acme}).status_code == 200
    first_key = _poll(client, first).json()["key"]
    assert client.get("/api/projects", headers=_bearer(first_key)).status_code == 200

    # A sign-in into the other org mints that org's key and keeps the first.
    other = _library(client, install, repo="mac-mini")
    assert _approve(client, other, owner, {"org_id": owner["tenant"]["id"]}).status_code == 200
    other_key = _poll(client, other).json()["key"]
    assert client.get("/api/projects", headers=_bearer(other_key)).status_code == 200
    assert client.get("/api/projects", headers=_bearer(first_key)).status_code == 200
    assert _credential(engine, first_key)["revoked_at"] is None

    # The next sign-in into the first org mints its key and revokes the first, and only it.
    second = _library(client, install, repo="mac-mini")
    assert _approve(client, second, owner, {"org_id": acme}).status_code == 200
    second_key = _poll(client, second).json()["key"]
    assert client.get("/api/projects", headers=_bearer(first_key)).status_code == 401
    assert _credential(engine, first_key)["revoked_at"] is not None
    assert client.get("/api/projects", headers=_bearer(second_key)).status_code == 200
    for kept in (page_key, elsewhere_key, other_key):
        assert client.get("/api/projects", headers=_bearer(kept)).status_code == 200
        assert _credential(engine, kept)["revoked_at"] is None
    assert _credential(engine, link_key)["revoked_at"] is None


# --- GET /api/usage (claim 7) -------------------------------------------------------------


def test_api_usage_answers_a_full_key_with_its_orgs_app_usage(db):
    client, engine = db
    owner = _signup(client)
    _make_project(client, owner, "tracked")
    started = _library(client)
    assert _approve(client, started, owner).status_code == 200
    key = _bearer(_poll(client, started).json()["key"])
    for query in ("", "?days=7", "?days=365"):
        via_key = client.get(f"/api/usage{query}", headers=key)
        via_session = client.get(f"/app/usage{query}", headers=owner["session"])
        assert via_key.status_code == 200, via_key.text
        assert via_key.json() == via_session.json()
    for bad in ("0", "366", "nope"):
        app = client.get(f"/app/usage?days={bad}", headers=owner["session"])
        api = client.get(f"/api/usage?days={bad}", headers=key)
        assert api.status_code == app.status_code and app.status_code in (400, 422), (bad, api.text)

    assert client.get("/api/usage").status_code == 401
    project = _make_project(client, owner, "ws")
    minted = client.post(
        f"/app/projects/{project}/credentials", json={"scope": "workspace"}, headers=owner["session"]
    )
    assert minted.status_code == 201, minted.text
    refused = client.get("/api/usage", headers=_bearer(minted.json()["key"]))
    assert refused.status_code == 403, refused.text


def test_a_library_key_never_reaches_the_workspace_routes(db):
    client, engine = db
    owner = _signup(client)
    project = _make_project(client, owner, "ws-only")
    started = _library(client)
    assert _approve(client, started, owner).status_code == 200
    key = _poll(client, started).json()["key"]
    head = client.get(f"/api/workspace/{project}/head", headers={**_bearer(key), **_ENGINE_HEADERS})
    assert head.status_code == 403, head.text
