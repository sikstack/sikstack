"""``0026_key_made_by`` on a database that holds keys already. Postgres-gated.

The revision adds ``project_credentials.made_by`` and backfills it for the keys a
connect-page code minted, from the code's approver (``install_sign_ins.decided_by``): the
key with the code's key name, its project (link, design-link) or its org with no project
(library), and a ``created_at`` equal to the code's ``delivered_at``. A Keys-page key made
before it, and a key that only looks like a connect key (another time, another name),
stay without a maker. An approver still a member keeps its key live; a key whose approver
had already left the org is revoked by the same revision, so it reads Revoked on the Keys
pages, is refused, and stays refused when that account is invited back. A maker-less key
resolves as before. Downgrade drops the column and keeps every key (a revoked one stays
revoked); upgrading again backfills again.

Runs on a scratch database at ``0024`` (the fixture of ``test_verification_backfill``,
upgraded from ``0022``), seeded with raw rows.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import text

from tests.test_installs import _ENGINE_HEADERS
from tests.test_verification_backfill import INVITE_LINK, Db, _login, api, db  # noqa: F401 - the fixtures

BEFORE = "0025_feedback_sources"


def _project(dbx: Db, org: UUID) -> UUID:
    with dbx.engine.connect() as conn:
        return conn.execute(text("SELECT id FROM projects WHERE tenant_id = :t"), {"t": org}).scalar_one()


def _key(dbx: Db, *, org: UUID, project: UUID | None, name: str, scope: str, at: datetime) -> str:
    from server.accounts.security import sha256_hex

    key = f"vk_{uuid4().hex}"
    with dbx.engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO project_credentials "
                "(id, tenant_id, project_id, name, token_prefix, token_hash, scope, created_at) "
                "VALUES (:id, :t, :p, :n, :pre, :h, :s, :at)"
            ),
            {"id": uuid4(), "t": org, "p": project, "n": name, "pre": key[:12], "h": sha256_hex(key), "s": scope,
             "at": at},
        )
    return key


def _code(dbx: Db, *, kind: str, repo: str, by: UUID, org: UUID, project: UUID | None, at: datetime) -> None:
    install = uuid4()
    with dbx.engine.begin() as conn:
        conn.execute(
            text("INSERT INTO installs (id, install_id, email, plugin_version) VALUES (:id, :i, NULL, '1.0.0')"),
            {"id": install, "i": f"inst-{uuid4().hex}"},
        )
        conn.execute(
            text(
                "INSERT INTO install_sign_ins (id, install_id, code, poll_token_hash, repo_name, plugin_version, "
                "state, created_at, expires_at, decided_by, decided_at, tenant_id, project_id, delivered_at, kind) "
                "VALUES (:id, :inst, :code, :poll, :repo, '1.0.0', 'approved', :at, :exp, :by, :at, :t, :p, :at, :k)"
            ),
            {"id": uuid4(), "inst": install, "code": uuid4().hex[:8].upper(), "poll": uuid4().hex, "repo": repo,
             "at": at, "exp": at + timedelta(minutes=15), "by": by, "t": org, "p": project, "k": kind},
        )


def _made_by(dbx: Db, key: str) -> UUID | None:
    from server.accounts.security import sha256_hex

    with dbx.engine.connect() as conn:
        return conn.execute(
            text("SELECT made_by FROM project_credentials WHERE token_hash = :h"), {"h": sha256_hex(key)}
        ).scalar_one()


def _revoked(dbx: Db, key: str) -> bool:
    from server.accounts.security import sha256_hex

    with dbx.engine.connect() as conn:
        return conn.execute(
            text("SELECT revoked_at IS NOT NULL FROM project_credentials WHERE token_hash = :h"),
            {"h": sha256_hex(key)},
        ).scalar_one()


def _reinvite(client, owner, guest) -> None:
    """The owner invites ``guest`` back into its org and ``guest`` accepts (both verified,
    as every account approved before ``0023`` reads)."""

    from server import verification

    for who in (owner, guest):
        client.portal.call(verification.mark_verified, who.user_id)
    oh = {**_login(client, owner.email), "X-Sikstack-Org": str(owner.org_id)}
    client.sent.clear()
    res = client.post("/app/invites", json={"email": guest.email}, headers=oh)
    assert res.status_code == 201, res.text
    (code,) = [m.group(1) for m in (INVITE_LINK.search(x.get_content()) for x in client.sent) if m]
    res = client.post(f"/app/invite/{code}/accept", headers=_login(client, guest.email))
    assert res.status_code == 200, res.text


def test_the_upgrade_gives_connect_keys_their_maker_and_downgrades_and_upgrades_again(db, api):
    db.upgrade(BEFORE)
    owner = db.seed("approved")
    left = db.seed("approved")  # approved a link into the owner's org, then left it
    project = _project(db, owner.org_id)
    with db.engine.begin() as conn:
        conn.execute(
            text("INSERT INTO tenant_members (id, tenant_id, user_id, role) VALUES (:i, :t, :u, 'member')"),
            {"i": uuid4(), "t": owner.org_id, "u": left.user_id},
        )
    t0 = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    long_repo = "r" * 230  # the key's name is cut to 200 characters, as the poll cuts it

    _code(db, kind="link", repo="app", by=owner.user_id, org=owner.org_id, project=project, at=t0)
    link = _key(db, org=owner.org_id, project=project, name="sikstack link (app)", scope="workspace", at=t0)
    t1 = t0 + timedelta(minutes=1)
    _code(db, kind="design", repo=long_repo, by=owner.user_id, org=owner.org_id, project=project, at=t1)
    design = _key(db, org=owner.org_id, project=project, name=f"sikstack design-link ({long_repo})"[:200],
                  scope="workspace", at=t1)
    t2 = t0 + timedelta(minutes=2)
    _code(db, kind="library", repo="mac", by=owner.user_id, org=owner.org_id, project=None, at=t2)
    library = _key(db, org=owner.org_id, project=None, name="sikstack library (mac)", scope="full", at=t2)
    t3 = t0 + timedelta(minutes=3)
    _code(db, kind="link", repo="side", by=left.user_id, org=owner.org_id, project=project, at=t3)
    lefts = _key(db, org=owner.org_id, project=project, name="sikstack link (side)", scope="workspace", at=t3)
    t5 = t0 + timedelta(minutes=5)
    _code(db, kind="library", repo="away", by=left.user_id, org=owner.org_id, project=None, at=t5)
    left_library = _key(db, org=owner.org_id, project=None, name="sikstack library (away)", scope="full", at=t5)
    page = _key(db, org=owner.org_id, project=None, name="ci", scope="full", at=t0 + timedelta(minutes=4))
    lookalike = _key(db, org=owner.org_id, project=None, name="sikstack library (mac)", scope="full",
                     at=t2 + timedelta(seconds=1))
    with db.engine.begin() as conn:
        conn.execute(
            text("DELETE FROM tenant_members WHERE tenant_id = :t AND user_id = :u"),
            {"t": owner.org_id, "u": left.user_id},
        )

    db.upgrade()
    assert {name: _made_by(db, key) for name, key in {
        "link": link, "design": design, "library": library, "left": lefts, "left library": left_library,
        "page": page, "lookalike": lookalike,
    }.items()} == {
        "link": owner.user_id, "design": owner.user_id, "library": owner.user_id, "left": left.user_id,
        "left library": left.user_id, "page": None, "lookalike": None,
    }
    # An approver still a member: its keys stay live. One who had left: its keys are revoked.
    assert {key: _revoked(db, key) for key in (link, design, library, page, lookalike, lefts, left_library)} == {
        link: False, design: False, library: False, page: False, lookalike: False, lefts: True,
        left_library: True,
    }

    client = api()

    def status(key: str) -> int:
        return client.get("/api/projects", headers={"Authorization": f"Bearer {key}"}).status_code

    def workspace(key: str) -> int:
        return client.get(
            f"/api/workspace/{project}/head", headers={"Authorization": f"Bearer {key}", **_ENGINE_HEADERS}
        ).status_code

    for key in (library, page, lookalike):
        assert status(key) == 200
    assert workspace(link) == 200
    assert workspace(lefts) == 401 and status(left_library) == 401
    # The Keys pages read them Revoked (the owner's lists).
    oh = {**_login(client, owner.email), "X-Sikstack-Org": str(owner.org_id)}
    project_keys = {c["token_prefix"]: c for c in client.get(f"/app/projects/{project}/credentials",
                                                             headers=oh).json()["credentials"]}
    org_keys = {c["token_prefix"]: c for c in client.get("/app/credentials", headers=oh).json()["credentials"]}
    assert project_keys[lefts[:12]]["revoked_at"] is not None and project_keys[link[:12]]["revoked_at"] is None
    assert org_keys[left_library[:12]]["revoked_at"] is not None and org_keys[library[:12]]["revoked_at"] is None
    # Invited back and accepted: the old keys stay refused.
    _reinvite(client, owner, left)
    assert workspace(lefts) == 401 and status(left_library) == 401

    db.downgrade(BEFORE)
    with db.engine.connect() as conn:
        columns = set(conn.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'project_credentials'"
        )).scalars())
        assert "made_by" not in columns
        assert conn.execute(text(
            "SELECT count(*) FROM project_credentials WHERE tenant_id = :t"), {"t": owner.org_id}
        ).scalar_one() == 7
    db.upgrade()
    assert _made_by(db, link) == owner.user_id and _made_by(db, page) is None
    assert not _revoked(db, link) and not _revoked(db, library) and _revoked(db, lefts) and _revoked(db, left_library)
    client = api()
    assert workspace(link) == 200 and status(library) == 200 and status(page) == 200
    assert workspace(lefts) == 401 and status(left_library) == 401
