"""Deleting an account for good (``server/account_deletion.py``, ``server/account_api.py``)
— Postgres-gated, on the deletion suite's fixture and fill.

Proved here:

* an account alone in its orgs (a project with documents, a book, a design build and a
  row in every project table) deletes itself: sign-in is refused, no row anywhere names
  it, its orgs, projects, index rows and files are gone, and no memberless org is left;
* each refusal (a wrong email, a wrong password, the only owner of an org with another
  member, tenant #1, the install-feedback org) answers its own reason and changes
  nothing, the session included;
* shared orgs (a member's, a co-owner's) stay whole: their rows, other members and the
  keys others made; the keys the account made there are revoked (a key with no maker
  must not outlive it);
* the address's copies: invites to it deleted, installs' setup email cleared, a triage
  mark in a shared org kept;
* the operator command: a dry run lists and changes nothing, the delete deletes; the
  route answers the API's own host only, with the master bearer when one is set;
* the order: a sign-in once the delete has begun is refused; an org that appears
  mid-delete is deleted too; a refusal that appears mid-delete gives the password back;
* past the fence, every failure: an account left in no org (step 3 failing twice, the
  rounds running out, an org delete answering ``forbidden``) or one whose giving back
  failed stays fenced, answered ``incomplete``, and the operator command finishes it; a
  single step-3 failure completes on its own; a lost commit answer reads deleted; an
  account still in a shared org is given back (``restored``) and its retry works; a
  failure before the fence changes nothing (``failed``);
* the rows open sign-up added: the account's email verification codes, its orgs' held
  Feedback alerts and their daily alert counters go, while another org's counter and the
  day's shared mail budget stay;
* a suspended account: its session never reaches the delete, one suspended as its delete
  starts is refused (``suspended``, a 401) with nothing moved, and the operator command
  names the hold in its dry run and deletes it.
"""

from __future__ import annotations

import asyncio
import io
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from server import account_api, account_deletion, deletion
from server.persistence.models import (
    EmailVerificationModel,
    FeedbackEventModel,
    FeedbackTriageModel,
    InstallModel,
    MailCountModel,
    MailHeldModel,
    OrgInviteModel,
)
from tests.test_deletion import (  # noqa: F401 - kb is the shared fixture
    PASSWORD,
    _account,
    _all_gone,
    _all_there,
    _fill,
    _in,
    _join,
    _new_org,
    _files,
    _index_counts,
    _orgs,
    _pg_counts,
    _reindex,
    _row,
    _staged,
    _tenant_one,
    kb,
)


#: The account's own rows among a project's (reading, review, Listen progress): they go
#: with the account, wherever the project lives.
PERSONAL = (
    "reader_positions", "reader_bookmarks", "reader_annotations", "quiz_attempts",
    "review_cards", "review_logs", "listen_positions",
)


def _delete(client, who, *, email=None, password=PASSWORD, headers=None):
    return client.request(
        "DELETE",
        "/app/account",
        json={"email": who.email if email is None else email, "password": password},
        headers=headers or who.h,
    )


def _login(client, who, password=PASSWORD):
    return client.post("/auth/login", json={"email": who.email, "password": password})


def _rows_naming(client, user_id: UUID) -> dict[str, int]:
    """Rows in every table with a ``user_id`` column that name the account."""

    out: dict[str, int] = {}
    with client.db.connect() as conn:
        tables = conn.execute(text(
            "SELECT table_name FROM information_schema.columns WHERE table_schema = 'public'"
            " AND column_name = 'user_id' ORDER BY table_name"
        )).scalars().all()
        for table in tables:
            out[table] = conn.execute(
                text(f"SELECT count(*) FROM {table} WHERE user_id::text = :u"), {"u": str(user_id)}
            ).scalar_one()
        out["users"] = conn.execute(
            text("SELECT count(*) FROM users WHERE id = :u"), {"u": user_id}
        ).scalar_one()
    return out


def _memberless_since(client, start: datetime) -> int:
    with client.db.connect() as conn:
        return conn.execute(text(
            "SELECT count(*) FROM tenants t WHERE t.created_at >= :s AND NOT EXISTS"
            " (SELECT 1 FROM tenant_members m WHERE m.tenant_id = t.id)"
        ), {"s": start}).scalar_one()


def _members(client, org: str) -> list[tuple[str, str]]:
    with client.db.connect() as conn:
        return sorted(conn.execute(text(
            "SELECT u.email, m.role FROM tenant_members m JOIN users u ON u.id = m.user_id"
            " WHERE m.tenant_id = :t"
        ), {"t": org}).all())


def _count(client, sql: str, **params) -> int:
    with client.db.connect() as conn:
        return conn.execute(text(sql), params).scalar_one()


def _whole(client, who, filled) -> None:
    """Nothing of ``who`` moved: its row, its session, its sign-in and its project."""

    assert _count(client, "SELECT count(*) FROM users WHERE id = :u", u=who.user_id) == 1
    assert client.get("/auth/me", headers=who.h).status_code == 200
    assert _login(client, who).status_code == 200
    _all_there(client, filled)
    assert _staged(client) == []


# --- claim 1: the whole delete ---------------------------------------------------------------


def test_an_account_alone_in_its_orgs_deletes_itself_and_leaves_nothing(kb):
    start = datetime.now(UTC) - timedelta(seconds=1)
    me = _account(kb)
    home = _fill(kb, me, me.tenant, "atlas")
    second = _new_org(kb, me, "Side Lab")
    side = _fill(kb, me, second, "notes")
    _all_there(kb, home)
    _all_there(kb, side)
    assert (kb.root / "tenants" / me.tenant).is_dir()
    assert _rows_naming(kb, me.user_id)["tenant_members"] == 2

    res = _delete(kb, me, email=f"  {me.email.upper()} ")
    assert res.status_code == 200, res.text
    body = res.json()["deleted"]
    assert sorted(body["orgs_deleted"]) == sorted(["Personal", "Side Lab"])
    assert body["memberships_ended"] == []

    assert _login(kb, me).status_code == 401
    assert kb.get("/auth/me", headers=me.h).status_code == 401
    naming = _rows_naming(kb, me.user_id)
    assert not any(naming.values()), {k: v for k, v in naming.items() if v}
    for org in (me.tenant, second):
        assert _count(kb, "SELECT count(*) FROM tenants WHERE id = :t", t=org) == 0
        assert _count(kb, "SELECT count(*) FROM projects WHERE tenant_id = :t", t=org) == 0
        assert not (kb.root / "tenants" / org).exists()
    _all_gone(kb, home)
    _all_gone(kb, side)
    assert _memberless_since(kb, start) == 0
    assert _staged(kb) == []
    _reindex(kb)
    _all_gone(kb, home)
    _all_gone(kb, side)


# --- claim 2: the refusals ---------------------------------------------------------------------


def test_a_wrong_email_is_refused_and_nothing_moves(kb):
    me = _account(kb)
    f = _fill(kb, me, me.tenant, "atlas")
    res = _delete(kb, me, email=f"other-{me.email}")
    assert res.status_code == 409 and res.json()["reason"] == "email", res.text
    _whole(kb, me, f)


def test_a_wrong_password_is_refused_and_nothing_moves(kb):
    me = _account(kb)
    f = _fill(kb, me, me.tenant, "atlas")
    res = _delete(kb, me, password="not-the-password")
    assert res.status_code == 403 and res.json()["reason"] == "password", res.text
    _whole(kb, me, f)


def test_the_only_owner_of_an_org_with_another_member_is_refused(kb):
    me = _account(kb)
    other = _account(kb)
    org = _new_org(kb, me, "Crew")
    f = _fill(kb, me, org, "work")
    _join(kb, other, org)
    res = _delete(kb, me)
    assert res.status_code == 409, res.text
    answer = res.json()
    assert answer["reason"] == "only_owner"
    assert "Crew" in answer["detail"] and "make one of them an owner" in answer["detail"]
    _whole(kb, me, f)
    assert _members(kb, org) == sorted([(me.email, "owner"), (other.email, "member")])


def test_the_owner_of_tenant_one_is_refused(kb, monkeypatch):
    me = _tenant_one(kb, monkeypatch)
    f = _fill(kb, me, me.tenant, "public-notes", tenant_one=True)
    res = _delete(kb, me)
    assert res.status_code == 409 and res.json()["reason"] == "tenant_one", res.text
    _whole(kb, me, f)
    assert (kb.root / "docs" / "public-notes").is_dir()
    # A co-owner of tenant #1 is refused too; and the operator's account is, once it is
    # only a member there.
    co = _account(kb)
    _join(kb, co, me.tenant, role="owner")
    with kb.db.begin() as conn:
        conn.execute(text("UPDATE tenant_members SET role = 'member' WHERE tenant_id = :t AND user_id = :u"),
                     {"t": me.tenant, "u": me.user_id})
    for who in (co, me):
        res = _delete(kb, who)
        assert res.status_code == 409 and res.json()["reason"] == "tenant_one", res.text
        assert _login(kb, who).status_code == 200
    _all_there(kb, f)


def test_the_owner_of_the_install_feedback_org_is_refused(kb, monkeypatch):
    me = _account(kb)
    org = _new_org(kb, me, "Sink")
    f = _fill(kb, me, org, "sikstack")
    monkeypatch.setenv("KB_INSTALL_FEEDBACK_PROJECT_ID", f.project_id)
    res = _delete(kb, me)
    assert res.status_code == 409 and res.json()["reason"] == "install_feedback", res.text
    _whole(kb, me, f)


# --- claim 3: shared orgs stay whole ------------------------------------------------------------


def test_shared_orgs_a_member_or_a_co_owner_leaves_stay_whole(kb):
    me = _account(kb)
    boss = _account(kb)
    partner = _account(kb)
    as_member = _new_org(kb, boss, "Boss Co")
    bf = _fill(kb, boss, as_member, "plans")
    _join(kb, me, as_member)
    co_owned = _new_org(kb, partner, "Pair Co")
    _join(kb, me, co_owned, role="owner")
    mine_there = _fill(kb, me, co_owned, "shared-work")  # what it added stays with the org
    kb.post("/app/credentials", headers=_in(partner, co_owned))  # an org key
    keys = "SELECT count(*) FROM project_credentials WHERE tenant_id = :t AND revoked_at IS NULL"
    mine = keys + " AND made_by = :u"
    keys_before = {o: _count(kb, keys, t=o) for o in (as_member, co_owned)}
    mine_before = {o: _count(kb, mine, t=o, u=me.user_id) for o in (as_member, co_owned)}
    assert all(keys_before.values()) and mine_before[co_owned] > 0

    res = _delete(kb, me)
    assert res.status_code == 200, res.text
    assert sorted(res.json()["deleted"]["memberships_ended"]) == ["Boss Co", "Pair Co"]
    assert _count(kb, "SELECT count(*) FROM users WHERE id = :u", u=me.user_id) == 0
    _all_there(kb, bf)
    # What it added to the co-owned org stays; only its own reading state there goes.
    pg = _pg_counts(kb, mine_there)
    assert {k for k, v in pg.items() if not v} == set(PERSONAL), pg
    assert all(_index_counts(mine_there).values())
    assert all(_files(kb, mine_there).values())
    assert _members(kb, as_member) == [(boss.email, "owner")]
    assert _members(kb, co_owned) == [(partner.email, "owner")]
    # The keys others made stay; the account's own are revoked, not left live with no maker.
    assert {o: _count(kb, keys, t=o) for o in (as_member, co_owned)} == {
        o: keys_before[o] - mine_before[o] for o in (as_member, co_owned)
    }
    assert _count(kb, "SELECT count(*) FROM project_credentials WHERE made_by IS NULL AND revoked_at IS NULL "
                  "AND tenant_id = :t", t=co_owned) == 0
    for who in (boss, partner):
        assert kb.get("/auth/me", headers=who.h).status_code == 200
    assert {o["id"] for o in _orgs(kb, boss)} == {boss.tenant, as_member}
    assert {o["id"] for o in _orgs(kb, partner)} == {partner.tenant, co_owned}


# --- claim 4: the address's copies ----------------------------------------------------------------


def test_invites_to_the_address_go_install_emails_clear_and_triage_marks_stay(kb):
    me = _account(kb)
    boss = _account(kb)
    org = _new_org(kb, boss, "Boss Co")
    f = _fill(kb, boss, org, "plans")
    _join(kb, me, org)
    later = datetime(2030, 1, 1, tzinfo=UTC)
    stranger = f"someone-{uuid4().hex}@example.com"
    mine_install, setup_install, other_install = (f"inst-{uuid4().hex}" for _ in range(3))
    with kb.db.begin() as conn:
        for email in (me.email.upper(), me.email):  # a pending one and an accepted one
            _row(conn, OrgInviteModel, id=uuid4(), tenant_id=UUID(org), email=email.lower(),
                 role="member", token_hash=uuid4().hex, expires_at=later,
                 accepted_at=datetime.now(UTC) if email == me.email else None)
        _row(conn, OrgInviteModel, id=uuid4(), tenant_id=UUID(org), email=stranger,
             role="member", token_hash=uuid4().hex, expires_at=later)
        _row(conn, InstallModel, id=uuid4(), install_id=mine_install, email="setup@example.com",
             plugin_version="0.19.0", claimed_by=me.user_id)
        _row(conn, InstallModel, id=uuid4(), install_id=setup_install, email=me.email,
             plugin_version="0.19.0")
        _row(conn, InstallModel, id=uuid4(), install_id=other_install, email=stranger,
             plugin_version="0.19.0")
        conn.execute(
            FeedbackTriageModel.__table__.update()
            .where(FeedbackTriageModel.feedback_id == f.feedback)
            .values(state="dropped", triaged_by=f"person:{me.email}")
        )

    res = _delete(kb, me)
    assert res.status_code == 200, res.text
    deleted = res.json()["deleted"]
    assert deleted["invites_deleted"] == 2 and deleted["installs_cleared"] == 2

    invited = "SELECT count(*) FROM org_invites WHERE lower(email) = :e"
    assert _count(kb, invited, e=me.email) == 0
    assert _count(kb, invited, e=stranger) == 1
    email_of = "SELECT email FROM installs WHERE install_id = :i"
    assert _count(kb, email_of, i=mine_install) is None
    assert _count(kb, email_of, i=setup_install) is None
    assert _count(kb, email_of, i=other_install) == stranger
    assert _count(kb, "SELECT claimed_by FROM installs WHERE install_id = :i", i=mine_install) is None
    # Kept: the shared org's own record of who dropped its feedback.
    assert _count(kb, "SELECT triaged_by FROM feedback_triage WHERE feedback_id = :i",
                  i=f.feedback) == f"person:{me.email}"
    _all_there(kb, f)


# --- claim 5: the operator command ----------------------------------------------------------------


@pytest.fixture
def operator(kb, monkeypatch):
    """The command, its posts answered by the API as a loopback client."""

    local = TestClient(kb.app_, client=("127.0.0.1", 50123))

    def post(url: str, body: dict, token: str | None):
        assert url.endswith(account_deletion.OPERATOR_PATH)
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        res = local.post(account_deletion.OPERATOR_PATH, json=body, headers=headers)
        return res.status_code, res.json()

    monkeypatch.setattr(account_deletion, "_post", post)
    return local


def test_the_operator_dry_run_lists_and_changes_nothing_then_the_delete_deletes(kb, operator, capsys):
    start = datetime.now(UTC) - timedelta(seconds=1)
    me = _account(kb)
    home = _fill(kb, me, me.tenant, "atlas")
    boss = _account(kb)
    org = _new_org(kb, boss, "Boss Co")
    _join(kb, me, org)

    assert account_deletion.main(["delete", me.email.upper(), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"account: {me.email}" in out
    assert "would delete 1 org(s)" in out and "Personal" in out and "atlas" in out
    assert "would end 1 membership(s)" in out and "Boss Co" in out
    assert "no refusal" in out
    _whole(kb, me, home)
    assert _members(kb, org) == sorted([(boss.email, "owner"), (me.email, "member")])

    assert account_deletion.main(["delete", me.email]) == 0
    out = capsys.readouterr().out
    assert f"deleted account {me.email}" in out
    assert _login(kb, me).status_code == 401
    naming = _rows_naming(kb, me.user_id)
    assert not any(naming.values()), {k: v for k, v in naming.items() if v}
    _all_gone(kb, home)
    assert not (kb.root / "tenants" / me.tenant).exists()
    assert _members(kb, org) == [(boss.email, "owner")]
    assert _memberless_since(kb, start) == 0

    assert account_deletion.main(["delete", me.email, "--dry-run"]) == 1
    assert "unknown" in capsys.readouterr().err


def test_the_operator_dry_run_names_a_refusal(kb, operator, capsys):
    me = _account(kb)
    other = _account(kb)
    _join(kb, other, me.tenant)
    assert account_deletion.main(["delete", me.email, "--dry-run"]) == 1
    assert "refused: only_owner" in capsys.readouterr().out
    assert account_deletion.main(["delete", me.email]) == 1
    assert "refused: only_owner" in capsys.readouterr().err
    assert kb.get("/auth/me", headers=me.h).status_code == 200


def test_the_operator_route_answers_only_its_own_host_with_the_master_bearer(kb, operator, monkeypatch):
    me = _account(kb)
    body = {"email": me.email, "dry_run": True}
    res = kb.post(account_deletion.OPERATOR_PATH, json=body)  # the test client is not loopback
    assert res.status_code == 403, res.text
    assert operator.post(account_deletion.OPERATOR_PATH, json=body).status_code == 200
    monkeypatch.setenv("KB_API_TOKEN", "the-master-token")
    assert operator.post(account_deletion.OPERATOR_PATH, json=body).status_code == 401
    res = operator.post(account_deletion.OPERATOR_PATH, json=body,
                        headers={"Authorization": "Bearer the-master-token"})
    assert res.status_code == 200 and res.json()["plan"]["email"] == me.email
    assert account_api.LOOPBACK == {"127.0.0.1", "::1"}


# --- the order: what races the delete ----------------------------------------------------------------


def _during_org_delete(monkeypatch, step):
    """Run ``step`` once, before the first org delete of an account's delete (after the fence)."""

    real = deletion.delete_tenant
    seen: dict = {}

    def wrapped(target):
        if not seen:
            seen["step"] = step()
        return real(target)

    monkeypatch.setattr(deletion, "delete_tenant", wrapped)
    return seen


def test_a_sign_in_once_the_delete_began_is_refused(kb, monkeypatch):
    me = _account(kb)
    _fill(kb, me, me.tenant, "atlas")
    seen = _during_org_delete(monkeypatch, lambda: _login(kb, me).status_code)
    res = _delete(kb, me)
    assert res.status_code == 200, res.text
    assert seen["step"] == 401
    assert _login(kb, me).status_code == 401


def test_an_org_made_mid_delete_is_deleted_too_and_none_is_left_memberless(kb, monkeypatch):
    start = datetime.now(UTC) - timedelta(seconds=1)
    me = _account(kb)
    late = uuid4()

    def made_late():  # a create_org that authenticated before the fence and commits now
        with kb.db.begin() as conn:
            conn.execute(text("INSERT INTO tenants (id, name, created_at) VALUES (:t, 'Late', now())"),
                         {"t": late})
            conn.execute(text("INSERT INTO tenant_members (id, tenant_id, user_id, role, created_at)"
                              " VALUES (gen_random_uuid(), :t, :u, 'owner', now())"),
                         {"t": late, "u": me.user_id})

    _during_org_delete(monkeypatch, made_late)
    res = _delete(kb, me)
    assert res.status_code == 200, res.text
    assert "Late" in res.json()["deleted"]["orgs_deleted"]
    assert _count(kb, "SELECT count(*) FROM tenants WHERE id = :t", t=late) == 0
    assert _count(kb, "SELECT count(*) FROM users WHERE id = :u", u=me.user_id) == 0
    assert _memberless_since(kb, start) == 0


def test_a_refusal_that_appears_mid_delete_gives_the_password_back(kb, monkeypatch):
    me = _account(kb)
    partner = _account(kb)
    org = _new_org(kb, partner, "Pair Co")
    _join(kb, me, org, role="owner")

    def partner_steps_down():  # after the fence: me is now its only owner, partner a member
        with kb.db.begin() as conn:
            conn.execute(text("UPDATE tenant_members SET role = 'member' WHERE tenant_id = :t AND user_id = :u"),
                         {"t": org, "u": partner.user_id})

    _during_org_delete(monkeypatch, partner_steps_down)
    res = _delete(kb, me)
    assert res.status_code == 409 and res.json()["reason"] == "only_owner", res.text
    assert _count(kb, "SELECT count(*) FROM users WHERE id = :u", u=me.user_id) == 1
    assert _login(kb, me).status_code == 200  # the password is back; the sessions stay ended
    assert kb.get("/auth/me", headers=me.h).status_code == 401
    assert _members(kb, org) == sorted([(me.email, "owner"), (partner.email, "member")])


# --- past the fence: every way a delete can end short of done ---------------------------------------
#
# Once the fence has run, the account's sessions are gone and its password no longer
# signs in. A delete then ends deleted, refused or failed. A failure leaves the account
# one of two ways: given back (its password works and it still has an org, so a retry
# from the web works once it signs in again), or kept fenced with the answer
# ``incomplete`` (it cannot sign in to an account with no org; the operator command
# finishes it). It is never left able to sign in to nothing.


def _hash_of(client, who) -> str:
    return _count(client, "SELECT password_hash FROM users WHERE id = :u", u=who.user_id)


def _fails(monkeypatch, name, *, times=None, after_real=False):
    """``account_deletion.<name>`` raises (``times`` calls, else every call until ``on`` is off)."""

    real = getattr(account_deletion, name)
    state = {"left": times, "on": True, "calls": 0}

    async def broken(*args, **kwargs):
        state["calls"] += 1
        if state["on"] and (state["left"] is None or state["left"] > 0):
            if state["left"] is not None:
                state["left"] -= 1
            if after_real:
                await real(*args, **kwargs)
            raise RuntimeError(f"simulated database failure in {name}")
        return await real(*args, **kwargs)

    monkeypatch.setattr(account_deletion, name, broken)
    return state


def _stays_fenced(client, who) -> None:
    """The account is still there, fenced: no sign-in, no session, no way in but the operator's."""

    assert _count(client, "SELECT count(*) FROM users WHERE id = :u", u=who.user_id) == 1
    assert _hash_of(client, who) == account_deletion.UNUSABLE
    assert _login(client, who).status_code == 401
    assert client.get("/auth/me", headers=who.h).status_code == 401


def _incomplete(res) -> None:
    assert res.status_code == 503, res.text
    assert res.json()["reason"] == "incomplete", res.text


def _finished_by_the_operator(client, who, start, capsys) -> None:
    assert account_deletion.main(["delete", who.email, "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "fenced" in out
    assert "would delete 0 org(s)" in out and "would end 0 membership(s)" in out
    assert account_deletion.main(["delete", who.email]) == 0
    assert f"deleted account {who.email}" in capsys.readouterr().out
    naming = _rows_naming(client, who.user_id)
    assert not any(naming.values()), {k: v for k, v in naming.items() if v}
    assert _memberless_since(client, start) == 0


def test_a_failure_before_the_fence_changes_nothing_and_says_try_again(kb, monkeypatch):
    me = _account(kb)
    f = _fill(kb, me, me.tenant, "atlas")
    _fails(monkeypatch, "_fence")
    res = _delete(kb, me)
    assert res.status_code == 503 and res.json()["reason"] == "failed", res.text
    _whole(kb, me, f)


def test_a_solo_account_whose_step_three_keeps_failing_stays_fenced_until_the_operator_finishes_it(
    kb, operator, monkeypatch, capsys
):
    start = datetime.now(UTC) - timedelta(seconds=1)
    me = _account(kb)
    home = _fill(kb, me, me.tenant, "atlas")
    broken = _fails(monkeypatch, "_finish")
    res = _delete(kb, me)
    _all_gone(kb, home)  # step 2 ran: the content is gone
    assert _rows_naming(kb, me.user_id)["tenant_members"] == 0
    _stays_fenced(kb, me)
    _incomplete(res)
    broken["on"] = False
    _finished_by_the_operator(kb, me, start, capsys)


def test_a_single_transient_step_three_failure_completes_the_delete_on_its_own(kb, monkeypatch):
    start = datetime.now(UTC) - timedelta(seconds=1)
    me = _account(kb)
    _fill(kb, me, me.tenant, "atlas")
    broken = _fails(monkeypatch, "_finish", times=1)
    res = _delete(kb, me)
    assert res.status_code == 200, res.text
    assert broken["calls"] == 2
    assert _count(kb, "SELECT count(*) FROM users WHERE id = :u", u=me.user_id) == 0
    assert _memberless_since(kb, start) == 0


def test_a_step_three_whose_commit_answer_is_lost_answers_deleted(kb, monkeypatch):
    me = _account(kb)
    _fails(monkeypatch, "_finish", times=1, after_real=True)  # committed, then the error
    res = _delete(kb, me)
    assert res.status_code == 200, res.text
    assert "deleted" in res.json()
    assert _count(kb, "SELECT count(*) FROM users WHERE id = :u", u=me.user_id) == 0


def test_a_solo_account_that_runs_out_of_rounds_stays_fenced(kb, operator, monkeypatch, capsys):
    start = datetime.now(UTC) - timedelta(seconds=1)
    me = _account(kb)
    real = account_deletion._finish
    state = {"on": True}

    async def always_another_org(*args, **kwargs):  # step 3 always finds an org to delete
        return None if state["on"] else await real(*args, **kwargs)

    monkeypatch.setattr(account_deletion, "_finish", always_another_org)
    res = _delete(kb, me)
    _stays_fenced(kb, me)
    _incomplete(res)
    state["on"] = False
    _finished_by_the_operator(kb, me, start, capsys)


def test_a_forbidden_org_delete_for_a_solo_account_stays_fenced(kb, operator, monkeypatch, capsys):
    start = datetime.now(UTC) - timedelta(seconds=1)
    me = _account(kb)
    real = deletion.delete_tenant
    state = {"on": True}

    def deleted_then_forbidden(target):  # the org goes, then the answer is "forbidden"
        outcome = real(target)
        return "forbidden" if state["on"] else outcome

    monkeypatch.setattr(deletion, "delete_tenant", deleted_then_forbidden)
    res = _delete(kb, me)
    _stays_fenced(kb, me)
    _incomplete(res)
    state["on"] = False
    _finished_by_the_operator(kb, me, start, capsys)


def test_a_failure_giving_the_password_back_leaves_the_account_fenced_never_half_restored(
    kb, operator, monkeypatch
):
    me = _account(kb)
    boss = _account(kb)
    org = _new_org(kb, boss, "Boss Co")
    _join(kb, me, org)
    _fails(monkeypatch, "_finish")
    giving_back = _fails(monkeypatch, "_restore")
    res = _delete(kb, me)
    _stays_fenced(kb, me)
    _incomplete(res)
    assert _members(kb, org) == sorted([(boss.email, "owner"), (me.email, "member")])
    # The operator's delete of it failing too: it was fenced before, so it stays fenced
    # and is answered as such, never "restored" (that would put the fence's own hash back).
    giving_back["on"] = False
    res = operator.post(account_deletion.OPERATOR_PATH, json={"email": me.email, "dry_run": False})
    _stays_fenced(kb, me)
    _incomplete(res)


def test_a_failure_giving_the_password_back_after_a_late_refusal_leaves_the_account_fenced(kb, monkeypatch):
    me = _account(kb)
    partner = _account(kb)
    org = _new_org(kb, partner, "Pair Co")
    _join(kb, me, org, role="owner")

    def partner_steps_down():
        with kb.db.begin() as conn:
            conn.execute(text("UPDATE tenant_members SET role = 'member' WHERE tenant_id = :t AND user_id = :u"),
                         {"t": org, "u": partner.user_id})

    _during_org_delete(monkeypatch, partner_steps_down)
    _fails(monkeypatch, "_restore")
    res = _delete(kb, me)
    _stays_fenced(kb, me)
    _incomplete(res)


def test_a_shared_org_account_after_a_step_three_failure_gets_its_password_back_and_its_retry_works(
    kb, monkeypatch
):
    me = _account(kb)
    boss = _account(kb)
    org = _new_org(kb, boss, "Boss Co")
    bf = _fill(kb, boss, org, "plans")
    _join(kb, me, org)
    broken = _fails(monkeypatch, "_finish")
    res = _delete(kb, me)
    assert res.status_code == 503, res.text
    assert res.json()["reason"] == "restored", res.text
    assert kb.get("/auth/me", headers=me.h).status_code == 401  # the fence ended the session
    signed_in = _login(kb, me)
    assert signed_in.status_code == 200, signed_in.text
    again = {"Authorization": f"Bearer {signed_in.json()['token']}"}
    assert kb.get("/auth/me", headers=again).status_code == 200
    assert _members(kb, org) == sorted([(boss.email, "owner"), (me.email, "member")])
    broken["on"] = False
    res = _delete(kb, me, headers=again)
    assert res.status_code == 200, res.text
    assert _count(kb, "SELECT count(*) FROM users WHERE id = :u", u=me.user_id) == 0
    _all_there(kb, bf)


# --- the rows open sign-up added, and the suspended account ------------------------------------------


def _suspend(*argv: str) -> tuple[int, str]:
    """The operator's stop button, run in this process (its own event loop, as the CLI's)."""

    from server import suspend

    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        code = asyncio.run(suspend.run(list(argv)))
    return code, out.getvalue()


def _status_of(client, who) -> str:
    return _count(client, "SELECT status FROM users WHERE id = :u", u=who.user_id)


def test_the_verification_codes_held_alerts_and_alert_counters_go_with_the_account_and_its_orgs(kb):
    me = _account(kb)
    home = _fill(kb, me, me.tenant, "atlas")
    other = _account(kb)
    today = datetime.now(UTC).date()
    later = datetime(2030, 1, 1, tzinfo=UTC)
    with kb.db.begin() as conn:
        _row(conn, EmailVerificationModel, id=uuid4(), user_id=me.user_id, token_hash=uuid4().hex,
             reason="resend", expires_at=later)
        _row(conn, EmailVerificationModel, id=uuid4(), user_id=me.user_id, token_hash=uuid4().hex,
             reason="signup", expires_at=later, used_at=datetime.now(UTC))
        _row(conn, MailHeldModel, event_id=home.feedback, tenant_id=UUID(me.tenant), day=today)
        for scope in (f"feedback:{UUID(me.tenant)}", f"feedback:{UUID(other.tenant)}"):
            _row(conn, MailCountModel, scope=scope, day=today, count=7)
        conn.execute(text(
            "INSERT INTO mail_counts (scope, day, count) VALUES ('all', :d, 1) ON CONFLICT DO NOTHING"
        ), {"d": today})
    verifications = "SELECT count(*) FROM email_verifications WHERE user_id = :u"
    assert _count(kb, verifications, u=me.user_id) >= 2
    counter = "SELECT count(*) FROM mail_counts WHERE scope = :s"

    res = _delete(kb, me)
    assert res.status_code == 200, res.text

    naming = _rows_naming(kb, me.user_id)
    assert not any(naming.values()), {k: v for k, v in naming.items() if v}
    assert _count(kb, verifications, u=me.user_id) == 0
    assert _count(kb, "SELECT count(*) FROM mail_held WHERE tenant_id = :t", t=me.tenant) == 0
    assert _count(kb, counter, s=f"feedback:{UUID(me.tenant)}") == 0
    # Another org's counter and the day's shared budget stay.
    assert _count(kb, counter, s=f"feedback:{UUID(other.tenant)}") == 1
    assert _count(kb, "SELECT count(*) FROM mail_counts WHERE scope = 'all' AND day = :d", d=today) == 1
    _all_gone(kb, home)


def test_a_suspended_account_never_deletes_itself_and_the_operator_command_deletes_it(
    kb, operator, capsys
):
    start = datetime.now(UTC) - timedelta(seconds=1)
    me = _account(kb)
    home = _fill(kb, me, me.tenant, "atlas")
    before = _hash_of(kb, me)
    code, out = _suspend("suspend", me.email)
    assert code == 0, out

    res = _delete(kb, me)  # its session is over: the route never reaches the delete
    assert res.status_code == 401, res.text
    assert _status_of(kb, me) == "suspended"
    assert _hash_of(kb, me) == before
    assert _login(kb, me).status_code != 200

    assert account_deletion.main(["delete", me.email, "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "suspended: the account is on hold" in out
    assert "would delete 1 org(s)" in out and "no refusal" in out
    assert _status_of(kb, me) == "suspended"

    assert account_deletion.main(["delete", me.email]) == 0
    assert f"deleted account {me.email}" in capsys.readouterr().out
    naming = _rows_naming(kb, me.user_id)
    assert not any(naming.values()), {k: v for k, v in naming.items() if v}
    _all_gone(kb, home)
    assert not (kb.root / "tenants" / me.tenant).exists()
    assert _memberless_since(kb, start) == 0


def test_an_account_suspended_as_its_delete_starts_is_refused_and_nothing_moves(kb, monkeypatch):
    me = _account(kb)
    f = _fill(kb, me, me.tenant, "atlas")
    before = _hash_of(kb, me)
    real = account_deletion._tenant_one_id

    async def suspended_meanwhile():
        # The session was checked; the operator's suspend commits before the fence.
        with kb.db.begin() as conn:
            conn.execute(text("UPDATE users SET status = 'suspended' WHERE id = :u"), {"u": me.user_id})
        return await real()

    monkeypatch.setattr(account_deletion, "_tenant_one_id", suspended_meanwhile)
    res = _delete(kb, me)
    assert res.status_code == 401, res.text
    assert res.json()["reason"] == "suspended", res.text
    assert _status_of(kb, me) == "suspended"
    assert _hash_of(kb, me) == before
    _all_there(kb, f)
    assert _staged(kb) == []
