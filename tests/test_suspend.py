"""The operator's stop button: ``python -m server.suspend suspend|unsuspend <email> [--dry-run]``.

Postgres-gated like ``test_design_builds`` (whose fixture it extends with the install
settings). A core test: a suspended account acts through no credential. Proved here:

* every credential path of the account is refused after ``suspend``: its live session
  (401), an org key and a project ``vk_`` key of the org it alone owns (401), the install
  keys it collected (a link's workspace key and a library key, also in an org it shares;
  and an approved code it never collected mints nothing), and, in an org it shares (so the
  build survives), a design ticket minted before, the member cookie it entered with and a
  frame session (403);
* sign-in answers one plain ``suspended`` (only to the right password), and an invite
  carried at sign-in neither joins nor re-approves it;
* the takedown of an org it alone owns: its Public items and share links read 404
  anonymously, its projects turn private and settled (no fill re-publishes them), its
  pending invites end, and its design builds go with their files (their hosts and share
  links 404);
* an org it shares with another owner is untouched (its membership stays: suspension
  already refuses it everywhere);
* ``--dry-run`` lists every action and changes nothing;
* ``unsuspend`` restores sign-in, says what stays removed, and is idempotent.
"""

from __future__ import annotations

import asyncio
import io
from contextlib import redirect_stderr, redirect_stdout
from datetime import timedelta
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from tests.test_design_builds import (  # noqa: F401 - the fixture
    _account,
    _at,
    _enter,
    _origin,
    _publish,
    _ticket_url,
    db,
)

_ENGINE_HEADERS = {"X-Sikstack-Checkout": "test-checkout", "X-Sikstack-Engine": "v99"}
PASSWORD = "hunter2pass"


@pytest.fixture
def stack(db, monkeypatch):
    """The design fixture plus the install routes' settings and no mail."""

    client, engine, tmp = db
    import server.feedback.notify as notify
    import server.installs_api as installs_api

    monkeypatch.setenv("KB_PUBLIC_BASE_URL", "https://web.example")
    monkeypatch.setattr(notify, "send_message", lambda message: True)
    monkeypatch.setattr(installs_api, "_rate_windows", {})
    monkeypatch.setattr(installs_api, "POLL_SLACK_S", 5.0)
    monkeypatch.delenv("KB_OPERATOR_EMAIL", raising=False)
    return client, engine, tmp


# -- helpers ---------------------------------------------------------------------------


def _run(*argv: str) -> tuple[int, str]:
    """Run the command in this process (its own event loop, as the CLI's ``asyncio.run``)."""

    from server import suspend

    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        code = asyncio.run(suspend.run(list(argv)))
    return code, out.getvalue()


def _email(account: dict, engine) -> str:
    with engine.connect() as conn:
        return conn.execute(text("SELECT email FROM users WHERE id = :u"), {"u": account["user"]}).scalar_one()


def _tenant(client, account: dict) -> str:
    return client.get("/auth/me", headers=account["session"]).json()["tenants"][0]["id"]


def _in(headers: dict, org: str) -> dict:
    return {**headers, "X-Sikstack-Org": org}


def _bearer(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"}


def _org_key(client, account: dict, org: str | None = None) -> str:
    headers = _in(account["session"], org) if org else account["session"]
    res = client.post("/app/credentials", headers=headers)
    assert res.status_code == 201, res.text
    return res.json()["key"]


def _project_key(client, account: dict, project: str, scope: str = "full", org: str | None = None) -> str:
    headers = _in(account["session"], org) if org else account["session"]
    res = client.post(f"/app/projects/{project}/credentials", json={"name": "k", "scope": scope}, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()["key"]


def _join(engine, org: str, user: str, role: str) -> None:
    """Test setup only: put an account in another org with a role (the members routes have their own tests)."""

    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO tenant_members (id, tenant_id, user_id, role, created_at) "
                "VALUES (:i, :t, :u, :r, now())"
            ),
            {"i": uuid4(), "t": org, "u": user, "r": role},
        )


def _install_code(client, kind: str = "link", repo: str = "platform") -> dict:
    install_id = str(uuid4())
    body = {"install_id": install_id, "repo": repo, "plugin_version": "1.0.0"}
    if kind != "link":
        body["kind"] = kind
    res = client.post("/api/installs/sign-in", json=body)
    assert res.status_code == 200, res.text
    return res.json()


def _approve(client, started: dict, account: dict, body: dict, org: str | None = None) -> dict:
    headers = _in(account["session"], org) if org else account["session"]
    res = client.post(f"/app/connect/{started['code']}/approve", json=body, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def _poll(client, started: dict) -> dict:
    return client.post("/api/installs/sign-in/poll", json={"poll_token": started["poll_token"]}).json()


def _doc(project: str, slug: str, **over) -> dict:
    return {
        "title": f"Doc {slug}", "markdown": f"# Doc {slug}\n\nBody of {slug}.\n",
        "project": project, "tags": ["t", "u"], "source_repo": project,
        "date": "2026-03-01", "slug": slug, **over,
    }


def _post_doc(client, key: str, body: dict) -> dict:
    res = client.post("/api/documents", headers=_bearer(key), json=body)
    assert res.status_code == 201, res.text
    return res.json()


def _share_doc(client, headers: dict, doc_id: int, state: str) -> dict:
    res = client.put(f"/app/documents/{doc_id}/share", json={"state": state}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["share"]


def _project_named(client, account: dict, name: str, org: str | None = None) -> str:
    headers = _in(account["session"], org) if org else account["session"]
    res = client.post("/app/projects", json={"name": name}, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()["project"]["id"]


def _build_share(client, account: dict, project: str, build: str, org: str | None = None) -> str:
    headers = _in(account["session"], org) if org else account["session"]
    res = client.post(f"/app/projects/{project}/design/builds/{build}/share", json={"on": True}, headers=headers)
    assert res.status_code == 200, res.text
    return urlsplit(res.json()["build"]["share"]["url"]).path


def _frame(client, account: dict, project: str, build: str, org: str | None = None) -> str:
    headers = _in(account["session"], org) if org else account["session"]
    res = client.post(f"/app/projects/{project}/design/builds/{build}/frame", headers=headers)
    assert res.status_code == 200, res.text
    return urlsplit(res.json()["origin"]).netloc


def _login(client, email: str, password: str = PASSWORD, **extra):
    return client.post("/auth/login", json={"email": email, "password": password, **extra})


def _invite_row(engine, org: str, email: str, inviter: str) -> str:
    """Test setup only: an invite row for ``email`` into ``org`` (the invite routes have their own tests)."""

    from server.accounts.security import sha256_hex

    code = f"inv_{uuid4().hex}"
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO org_invites (id, tenant_id, email, role, token_hash, invited_by, created_at, expires_at) "
                "VALUES (:i, :t, :e, 'member', :h, :b, now(), now() + interval '1 day')"
            ),
            {"i": uuid4(), "t": org, "e": email, "h": sha256_hex(code), "b": inviter},
        )
    return code


def _snapshot(engine) -> dict:
    """Every table the takedown writes, whole."""

    tables = {
        "users": "SELECT id, status FROM users ORDER BY id",
        "auth_tokens": "SELECT id FROM auth_tokens ORDER BY id",
        "project_credentials": "SELECT id, revoked_at FROM project_credentials ORDER BY id",
        "item_shares": "SELECT project_id, kind, item_key, state, share_token FROM item_shares ORDER BY 1, 2, 3",
        "projects": "SELECT id, visibility FROM projects ORDER BY id",
        "design_builds": "SELECT id, share_on FROM design_builds ORDER BY id",
        "install_sign_ins": "SELECT id, state, expires_at, delivered_at FROM install_sign_ins ORDER BY id",
        "org_invites": "SELECT id, revoked_at, accepted_at FROM org_invites ORDER BY id",
        "tenant_members": "SELECT tenant_id, user_id, role FROM tenant_members ORDER BY 1, 2",
    }
    with engine.connect() as conn:
        return {name: [tuple(row) for row in conn.execute(text(sql))] for name, sql in tables.items()}


# -- 1. every credential path is refused ------------------------------------------------


def test_every_credential_path_of_a_suspended_account_is_refused(stack):
    client, engine, _tmp = stack
    abuser, other = _account(client), _account(client)
    own_org = _tenant(client, abuser)
    shared_org = _tenant(client, other)
    _join(engine, shared_org, abuser["user"], "owner")

    # Its own org: an org key and a project full key; its workspace key is ``abuser["key"]``.
    org_key = _org_key(client, abuser)
    project_key = _project_key(client, abuser, abuser["project"])
    # Install keys it collected: a link into its own org, a library key, and a link into the shared org.
    link = _install_code(client)
    _approve(client, link, abuser, {"org_id": own_org})
    link_answer = _poll(client, link)
    library = _install_code(client, kind="library", repo="laptop")
    _approve(client, library, abuser, {"org_id": own_org})
    library_key = _poll(client, library)["key"]
    shared_link = _install_code(client, repo="shared-repo")
    shared_answer = _approve(client, shared_link, abuser, {"org_id": shared_org}, org=shared_org)
    shared_install = _poll(client, shared_link)
    # An approved code it never collected.
    waiting = _install_code(client, repo="later")
    _approve(client, waiting, abuser, {"org_id": own_org})

    # A build in the shared org (the other owner's project and key): the ticket, cookie and frame paths.
    build = _publish(client, other).json()["build"]["id"]
    as_member = {**abuser, "project": other["project"], "session": _in(abuser["session"], shared_org)}
    unspent = _ticket_url(client, as_member, build)
    entered = _origin(build)
    assert _enter(entered, _ticket_url(client, as_member, build)).status_code == 303
    assert entered.get("/").status_code == 200
    frame = _at(_frame(client, abuser, other["project"], build, org=shared_org))
    assert frame.get("/").status_code == 200

    # Before: every path works.
    assert client.get("/auth/me", headers=abuser["session"]).status_code == 200
    assert client.get("/api/projects", headers=_bearer(org_key)).status_code == 200
    assert client.get("/api/projects", headers=_bearer(project_key)).status_code == 200
    assert client.get("/api/projects", headers=_bearer(library_key)).status_code == 200
    head = f"/api/workspace/{link_answer['project_id']}/head"
    assert client.get(head, headers={**_bearer(link_answer["key"]), **_ENGINE_HEADERS}).status_code == 200
    shared_head = f"/api/workspace/{shared_answer['project']['id']}/head"
    assert client.get(shared_head, headers={**_bearer(shared_install["key"]), **_ENGINE_HEADERS}).status_code == 200
    builds = f"/api/design/{abuser['project']}/builds"
    assert client.get(builds, headers=abuser["key"]).status_code == 200

    code, out = _run("suspend", _email(abuser, engine))
    assert code == 0, out

    # After: none of them.
    assert client.get("/auth/me", headers=abuser["session"]).status_code == 401
    assert client.get("/app/projects", headers=abuser["session"]).status_code == 401
    for key in (org_key, project_key, library_key):
        assert client.get("/api/projects", headers=_bearer(key)).status_code == 401
    assert client.get(head, headers={**_bearer(link_answer["key"]), **_ENGINE_HEADERS}).status_code == 401
    assert client.get(shared_head, headers={**_bearer(shared_install["key"]), **_ENGINE_HEADERS}).status_code == 401
    assert client.get(builds, headers=abuser["key"]).status_code == 401
    collected_late = _poll(client, waiting)
    assert collected_late["status"] == "denied" and "key" not in collected_late
    # The design origin, in the org it shares (the build is still there): ticket, cookie, frame.
    assert _enter(_origin(build), unspent).status_code == 403
    assert entered.get("/").status_code == 403
    assert frame.get("/").status_code == 403
    # The other owner's own ways in are untouched.
    other_entered = _origin(build)
    assert _enter(other_entered, _ticket_url(client, other, build)).status_code == 303
    assert other_entered.get("/").status_code == 200
    assert client.get(f"/api/design/{other['project']}/builds", headers=other["key"]).status_code == 200


def test_an_install_code_the_account_approved_mints_nothing_once_it_is_suspended(stack):
    """The poll's own guard, apart from the takedown: an approver who is not approved gets no key."""

    client, engine, _tmp = stack
    abuser = _account(client)
    own_org = _tenant(client, abuser)
    link = _install_code(client)
    _approve(client, link, abuser, {"org_id": own_org})
    library = _install_code(client, kind="library", repo="laptop")
    _approve(client, library, abuser, {"org_id": own_org})
    with engine.begin() as conn:  # the status alone, as a request racing the command would see it
        conn.execute(text("UPDATE users SET status = 'suspended' WHERE id = :u"), {"u": abuser["user"]})
    for started in (link, library):
        answer = _poll(client, started)
        assert answer["status"] == "expired" and "key" not in answer, answer


# -- 2. sign-in says suspended; an invite never re-approves ------------------------------


def test_sign_in_answers_suspended_and_an_invite_never_joins_or_reapproves(stack):
    client, engine, _tmp = stack
    abuser, other = _account(client), _account(client)
    email = _email(abuser, engine)
    other_org = _tenant(client, other)
    assert _run("suspend", email)[0] == 0

    res = _login(client, email)
    assert res.status_code == 403, res.text
    assert res.json() == {"detail": "suspended", "status": "suspended", "email": email}
    assert "token" not in res.text
    wrong = _login(client, email, "not-the-password")
    assert wrong.status_code == 401 and wrong.json() == {"detail": "invalid email or password"}

    code = _invite_row(engine, other_org, email, other["user"])
    carried = _login(client, email, invite=code)
    assert carried.status_code == 403 and carried.json()["status"] == "suspended", carried.text
    with engine.connect() as conn:
        status = conn.execute(text("SELECT status FROM users WHERE id = :u"), {"u": abuser["user"]}).scalar_one()
        joined = conn.execute(
            text("SELECT count(*) FROM tenant_members WHERE tenant_id = :t AND user_id = :u"),
            {"t": other_org, "u": abuser["user"]},
        ).scalar_one()
        used = conn.execute(
            text("SELECT accepted_at FROM org_invites WHERE tenant_id = :t AND email = :e"),
            {"t": other_org, "e": email},
        ).scalar_one()
    assert (status, joined, used) == ("suspended", 0, None)

    # The accept itself, as any caller would reach it: no join, no approval.
    from server import invites
    from server.accounts.service import get_accounts_service

    async def accept():
        user = await get_accounts_service().get_user_by_email(email)
        return await invites.accept(user, code, approve=True)

    result = asyncio.run(accept())
    assert result.state == "suspended" and not result.accepted
    with engine.connect() as conn:
        assert conn.execute(text("SELECT status FROM users WHERE id = :u"), {"u": abuser["user"]}).scalar_one() == "suspended"
    # Signing up again with the address is the usual duplicate.
    assert client.post("/auth/signup", json={"email": email, "password": PASSWORD}).status_code == 409


# -- 3. the takedown of an org it alone owns ---------------------------------------------


def test_the_takedown_turns_off_sharing_and_deletes_the_builds_of_an_org_it_alone_owns(stack):
    client, engine, tmp = stack
    abuser, member = _account(client), _account(client)
    own_org = _tenant(client, abuser)
    _join(engine, own_org, member["user"], "member")  # a member is not an owner: the org is still its alone
    slug = f"org-{uuid4().hex[:10]}"
    assert client.patch("/app/tenant", json={"slug": slug}, headers=abuser["session"]).status_code == 200
    key = _org_key(client, abuser)
    lab = _project_named(client, abuser, "lab")
    assert client.patch(f"/app/projects/{lab}", json={"visibility": "public"}, headers=abuser["session"]).status_code == 200
    public = _post_doc(client, key, _doc("lab", "open"))
    linked = _post_doc(client, key, _doc("lab", "linked", share="members"))
    token = _share_doc(client, abuser["session"], linked["id"], "link")["url"].rsplit("/s/", 1)[1]
    assert public["share"] == "public"
    build = _publish(client, abuser).json()["build"]["id"]
    share_path = _build_share(client, abuser, abuser["project"], build)
    _invite_row(engine, own_org, f"spam-{uuid4().hex}@example.com", abuser["user"])

    # Before: anonymous readers see the Public document and the link; the build's share link opens.
    assert client.get(f"/app/documents/{public['id']}").status_code == 200
    assert client.get(f"/app/orgs/{slug}/lab/open").status_code == 200
    assert client.get(f"/app/documents/{linked['id']}", headers={"X-Share-Token": token}).status_code == 200
    assert client.get(f"/app/shared/{token}").status_code == 200
    assert _origin(build).get(share_path).status_code == 303
    assert (tmp / "builds" / build).is_dir()

    code, out = _run("suspend", _email(abuser, engine))
    assert code == 0, out
    assert f"took down org {own_org}" in out

    assert client.get(f"/app/documents/{public['id']}").status_code == 404
    assert client.get(f"/app/orgs/{slug}/lab/open").status_code == 404
    assert client.get(f"/app/orgs/{slug}/library").status_code == 404
    assert client.get(f"/app/documents/{linked['id']}", headers={"X-Share-Token": token}).status_code == 404
    assert client.get(f"/app/shared/{token}").status_code == 404
    gone = _origin(build)
    assert gone.get("/").status_code == 404 and gone.get(share_path).status_code == 404
    assert not (tmp / "builds" / build).exists()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM design_builds WHERE id = :b"), {"b": build}).scalar_one() == 0
        assert conn.execute(text("SELECT visibility FROM projects WHERE id = :p"), {"p": lab}).scalar_one() == "private"
        states = conn.execute(
            text("SELECT state FROM item_shares WHERE project_id = :p AND kind = 'doc'"), {"p": lab}
        ).scalars().all()
        assert sorted(states) == ["members", "members"]
        settled = conn.execute(
            text("SELECT count(*) FROM item_shares WHERE project_id = :p AND kind = 'fill'"), {"p": lab}
        ).scalar_one()
        assert settled == 1
        revoked = conn.execute(
            text("SELECT revoked_at FROM org_invites WHERE tenant_id = :t"), {"t": own_org}
        ).scalar_one()
        assert revoked is not None
    # No fill ever re-publishes a taken-down project.
    from server import db as content_db
    from server import sharing

    async def fill():
        conn = content_db.connect()
        try:
            return await sharing.fill_once(conn)
        finally:
            conn.close()

    asyncio.run(fill())
    assert client.get(f"/app/documents/{public['id']}").status_code == 404
    # The org's member keeps its membership and reads the Members items as a member.
    assert client.get(f"/app/documents/{public['id']}", headers=_in(member["session"], own_org)).status_code == 200


# -- 4. an org it shares with another owner is untouched ---------------------------------


def test_an_org_it_shares_with_another_owner_is_untouched(stack):
    client, engine, _tmp = stack
    abuser, other = _account(client), _account(client)
    shared_org = _tenant(client, other)
    _join(engine, shared_org, abuser["user"], "owner")
    slug = f"org-{uuid4().hex[:10]}"
    assert client.patch("/app/tenant", json={"slug": slug}, headers=other["session"]).status_code == 200
    key = _org_key(client, other)
    lab = _project_named(client, other, "lab")
    assert client.patch(f"/app/projects/{lab}", json={"visibility": "public"}, headers=other["session"]).status_code == 200
    public = _post_doc(client, key, _doc("lab", "open"))
    build = _publish(client, other).json()["build"]["id"]
    share_path = _build_share(client, other, other["project"], build)
    before = _snapshot(engine)

    code, out = _run("suspend", _email(abuser, engine))
    assert code == 0, out
    assert f"org {shared_org}" in out and "untouched" in out
    after = _snapshot(engine)

    def of_org(snapshot: dict) -> dict:
        with engine.connect() as conn:
            projects = {str(p) for p in conn.execute(text("SELECT id FROM projects WHERE tenant_id = :t"), {"t": shared_org}).scalars()}
            creds = {str(c) for c in conn.execute(text("SELECT id FROM project_credentials WHERE tenant_id = :t"), {"t": shared_org}).scalars()}
        return {
            "item_shares": [r for r in snapshot["item_shares"] if str(r[0]) in projects],
            "projects": [r for r in snapshot["projects"] if str(r[0]) in projects],
            "project_credentials": [r for r in snapshot["project_credentials"] if str(r[0]) in creds],
            "design_builds": snapshot["design_builds"],
            "tenant_members": [r for r in snapshot["tenant_members"] if str(r[0]) == shared_org],
        }

    assert of_org(before) == of_org(after)
    assert client.get(f"/app/documents/{public['id']}").status_code == 200
    assert client.get(f"/app/orgs/{slug}/lab/open").status_code == 200
    assert client.get("/api/projects", headers=_bearer(key)).status_code == 200
    assert _origin(build).get(share_path).status_code == 303
    assert client.get("/auth/me", headers=other["session"]).status_code == 200


def test_the_keys_it_made_as_a_member_of_another_org_are_revoked_and_the_owners_stay(stack):
    """A Keys-page key names its maker (revision 0026): suspension revokes it wherever it sits."""

    client, engine, _tmp = stack
    abuser, other = _account(client), _account(client)
    team = _tenant(client, other)
    _join(engine, team, abuser["user"], "member")
    lab = _project_named(client, other, "lab")
    theirs = _project_key(client, abuser, lab, org=team)
    owners = _project_key(client, other, lab)
    assert client.get("/api/projects", headers=_bearer(theirs)).status_code == 200

    code, out = _run("suspend", _email(abuser, engine))
    assert code == 0, out
    assert "revoked 1 key(s) it made or collected in orgs it shares" in out, out
    assert client.get("/api/projects", headers=_bearer(theirs)).status_code == 401
    assert client.get("/api/projects", headers=_bearer(owners)).status_code == 200


def test_an_org_whose_other_owners_are_all_suspended_is_taken_down(stack):
    """Two accounts of one abuser owning one org: the second suspend takes it down."""

    client, engine, _tmp = stack
    first, second = _account(client), _account(client)
    org = _tenant(client, first)
    _join(engine, org, second["user"], "owner")
    firsts = _org_key(client, first)
    key = _org_key(client, second, org)
    assert "untouched" in _run("suspend", _email(first, engine))[1]
    assert client.get("/api/projects", headers=_bearer(firsts)).status_code == 401  # the keys it made go
    assert client.get("/api/projects", headers=_bearer(key)).status_code == 200
    code, out = _run("suspend", _email(second, engine))
    assert code == 0 and f"took down org {org}" in out, out
    assert client.get("/api/projects", headers=_bearer(key)).status_code == 401


# -- 5. --dry-run --------------------------------------------------------------------------


def test_dry_run_lists_every_action_and_changes_nothing(stack):
    client, engine, tmp = stack
    abuser, other = _account(client), _account(client)
    own_org = _tenant(client, abuser)
    shared_org = _tenant(client, other)
    _join(engine, shared_org, abuser["user"], "owner")
    key = _org_key(client, abuser)
    lab = _project_named(client, abuser, "lab")
    assert client.patch(f"/app/projects/{lab}", json={"visibility": "public"}, headers=abuser["session"]).status_code == 200
    _post_doc(client, key, _doc("lab", "open"))
    build = _publish(client, abuser).json()["build"]["id"]
    _build_share(client, abuser, abuser["project"], build)
    _invite_row(engine, own_org, f"spam-{uuid4().hex}@example.com", abuser["user"])
    waiting = _install_code(client)
    _approve(client, waiting, abuser, {"org_id": own_org})
    before = _snapshot(engine)

    code, out = _run("suspend", _email(abuser, engine), "--dry-run")
    assert code == 0, out
    assert _snapshot(engine) == before
    assert (tmp / "builds" / build).is_dir()
    assert client.get("/auth/me", headers=abuser["session"]).status_code == 200
    assert out.startswith("dry run: nothing changes")
    for line in (
        f"would suspend {_email(abuser, engine)}",
        "would end 1 session(s)",
        f"would take down org {own_org}",
        "would revoke 2 key(s)",  # the org key and the workspace key; the waiting code's key is not minted
        "would turn off 1 Public item(s) and 0 share link(s)",
        "would make 1 public project(s) private",
        f"would delete 1 design build(s) ({build})",
        "would end 1 pending invite(s)",
        "would end 1 approved install code(s) not yet collected",
        f"org {shared_org}",
    ):
        assert line in out, (line, out)


# -- 6. unsuspend ------------------------------------------------------------------------


def test_unsuspend_restores_sign_in_says_what_stays_removed_and_is_idempotent(stack):
    client, engine, tmp = stack
    abuser = _account(client)
    email = _email(abuser, engine)
    key = _org_key(client, abuser)
    build = _publish(client, abuser).json()["build"]["id"]
    assert _run("suspend", email)[0] == 0
    again = _run("suspend", email)
    assert again[0] == 0 and "already suspended" in again[1]

    code, out = _run("unsuspend", email)
    assert code == 0, out
    assert f"unsuspended {email}" in out
    assert "stays removed" in out and "keys" in out and "design builds" in out
    res = _login(client, email)
    assert res.status_code == 200 and res.json()["token"]
    session = _bearer(res.json()["token"])
    assert client.get("/auth/me", headers=session).status_code == 200
    assert client.get("/api/projects", headers=_bearer(key)).status_code == 401
    assert not (tmp / "builds" / build).exists()
    assert client.get(f"/api/design/{abuser['project']}/builds", headers=session).status_code in (401, 403, 404, 405)

    second = _run("unsuspend", email)
    assert second[0] == 0 and "is not suspended: nothing changed" in second[1]
    assert _login(client, email).status_code == 200
    assert _run("unsuspend", "nobody-here@example.com")[0] == 1
    assert _run("suspend", "nobody-here@example.com")[0] == 1


def test_the_operator_account_is_never_suspended(stack, monkeypatch):
    client, engine, _tmp = stack
    operator = _account(client)
    email = _email(operator, engine)
    monkeypatch.setenv("KB_OPERATOR_EMAIL", email)
    before = _snapshot(engine)
    code, out = _run("suspend", email)
    assert code == 1 and "operator" in out
    assert _snapshot(engine) == before


def test_the_command_needs_the_accounts_plane(monkeypatch, capsys):
    from server import suspend

    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert suspend.main(["suspend", "a@example.com"]) == 1
    assert "DATABASE_URL" in capsys.readouterr().err
