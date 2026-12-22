"""The operator's stop button: suspend an abusive account and take down what it publishes.

Run on the box as::

    docker compose exec api python -m server.suspend suspend <email> [--dry-run]
    docker compose exec api python -m server.suspend unsuspend <email>

``suspend`` does, in one transaction under the account's row lock:

- sets the account ``suspended`` (``users.status``; no DB ``CHECK``, revision ``0010``)
  and ends every session it holds. Every session resolver already admits only an
  ``approved`` account, so the account's cookies and bearer tokens are refused (401)
  even before the rows go; its sign-in answers one plain ``suspended``
  (``server.auth_api``), and no invite joins or re-approves it (``server.invites``);
- ends each install code it approved whose key was never collected (the poll refuses a
  code whose approver is not ``approved`` anyway, ``server.installs_api``), and revokes
  the install keys it did collect (``sikstack link``/``design-link`` workspace keys and
  ``sikstack library`` keys) and every key it made (``project_credentials.made_by``,
  revision ``0026``: Keys-page keys too), in whatever org they sit;
- takes down each org it **alone** owns, that is, an org with no other owner who is not
  suspended (so the second of two accounts one person runs takes their shared org
  down): it revokes every key of the org (org keys, project keys, install keys), turns
  every Public item and share link of its documents and books back to Members, makes its
  public projects private and marks them settled (so the start-up fill never makes their
  items Public again), ends its pending invites, and deletes its design builds, rows
  then files (their hosts and share links answer 404 from the commit on);
- leaves an org it shares with another (unsuspended) owner as it is, its own membership
  included: suspension already refuses the account everywhere, and dropping the
  membership would leave an unsuspended account with no org. The org's other owners
  keep their own keys; a Keys-page key made before makers were recorded names no
  account, so the command names how many such keys the org holds, for its owners to
  review.

``--dry-run`` prints every action ``suspend`` would take and changes nothing (the same
reads, in a transaction that is rolled back). Suspending a suspended account runs the
takedown again: what a request already in flight added (a build it was uploading, a key
being collected) is swept by a second run. The operator's own account
(``KB_OPERATOR_EMAIL``, which tenant #1 and the master bearer hang on) is refused.

``unsuspend`` moves a ``suspended`` account back to ``approved``: sign-in works again.
What the takedown removed stays removed (the sessions, the revoked keys, the Members
state of its items, its private projects, the deleted builds and their files), and the
command says so. Unsuspending an account that is not suspended changes nothing.

Exit codes: 0 done (or nothing to do), 1 unknown email, the operator's account, or no
``DATABASE_URL``.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from server import config
from server.accounts.types import ROLE_OWNER, USER_APPROVED, USER_SUSPENDED
from server.persistence.models import (
    AuthTokenModel,
    DesignBuildModel,
    InstallSignInModel,
    ItemShareModel,
    OrgInviteModel,
    ProjectCredentialModel,
    ProjectModel,
    TenantMemberModel,
    TenantModel,
    UserModel,
    utc_now,
)

#: Item kinds whose sharing the takedown turns off (a project's ``fill`` marker is no item).
_ITEM_KINDS = ("doc", "book")


@dataclass(slots=True)
class OrgTakedown:
    """One org the account alone owns, and what its takedown does there."""

    id: UUID
    name: str
    keys: int = 0
    public_items: int = 0
    links: int = 0
    public_projects: int = 0
    builds: list[str] = field(default_factory=list)
    invites: int = 0


@dataclass(slots=True)
class SharedOrg:
    """One org the account owns with another unsuspended owner: untouched."""

    id: UUID
    name: str
    other_owners: int
    unattributed_keys: int


@dataclass(slots=True)
class Takedown:
    """Everything one ``suspend`` does (or, dry, would do)."""

    email: str
    was: str
    sessions: int = 0
    waiting_codes: int = 0
    install_keys: int = 0
    orgs: list[OrgTakedown] = field(default_factory=list)
    shared: list[SharedOrg] = field(default_factory=list)


def _install_key_name(kind: str, repo: str) -> str:
    from server import installs_api

    label = installs_api._KEY_NAMES.get(kind, installs_api._KEY_NAMES[installs_api.KIND_LINK])
    return f"{label} ({repo})"[:200]


async def _orgs_owned(session, user_id: UUID) -> list[tuple[UUID, str, int]]:
    """``(org id, name, other unsuspended owners)`` of every org the account owns, oldest membership first."""

    others = (
        select(func.count())
        .select_from(TenantMemberModel)
        .join(UserModel, UserModel.id == TenantMemberModel.user_id)
        .where(
            TenantMemberModel.tenant_id == TenantModel.id,
            TenantMemberModel.role == ROLE_OWNER,
            TenantMemberModel.user_id != user_id,
            UserModel.status != USER_SUSPENDED,
        )
        .scalar_subquery()
    )
    rows = await session.execute(
        select(TenantModel.id, TenantModel.name, others)
        .join(TenantMemberModel, TenantMemberModel.tenant_id == TenantModel.id)
        .where(TenantMemberModel.user_id == user_id, TenantMemberModel.role == ROLE_OWNER)
        .order_by(TenantMemberModel.created_at, TenantModel.id)
    )
    return [(row[0], row[1], int(row[2])) for row in rows]


async def _take_down(session, org: OrgTakedown, now: datetime, *, apply: bool) -> None:
    """Read (and, with ``apply``, do) one org's takedown."""

    keys = select(ProjectCredentialModel.id).where(
        ProjectCredentialModel.tenant_id == org.id, ProjectCredentialModel.revoked_at.is_(None)
    )
    org.keys = len((await session.scalars(keys)).all())
    projects = (
        await session.execute(select(ProjectModel.id, ProjectModel.visibility).where(ProjectModel.tenant_id == org.id))
    ).all()
    project_ids = [row[0] for row in projects]
    org.public_projects = sum(1 for row in projects if row[1] == "public")
    shared = (
        await session.execute(
            select(ItemShareModel.state, func.count())
            .where(
                ItemShareModel.project_id.in_(project_ids),
                ItemShareModel.kind.in_(_ITEM_KINDS),
                ItemShareModel.state.in_(("public", "link")),
            )
            .group_by(ItemShareModel.state)
        )
    ).all() if project_ids else []
    counts = dict(shared)
    org.public_items, org.links = int(counts.get("public", 0)), int(counts.get("link", 0))
    org.builds = list(
        (
            await session.scalars(
                select(DesignBuildModel.id)
                .where(DesignBuildModel.project_id.in_(project_ids))
                .order_by(DesignBuildModel.published_at, DesignBuildModel.id)
            )
        ).all()
    ) if project_ids else []
    pending = (
        OrgInviteModel.tenant_id == org.id,
        OrgInviteModel.accepted_at.is_(None),
        OrgInviteModel.revoked_at.is_(None),
        OrgInviteModel.expires_at > now,
    )
    org.invites = int(await session.scalar(select(func.count()).select_from(OrgInviteModel).where(*pending)) or 0)
    if not apply:
        return

    await session.execute(
        update(ProjectCredentialModel)
        .where(ProjectCredentialModel.tenant_id == org.id, ProjectCredentialModel.revoked_at.is_(None))
        .values(revoked_at=now)
        .execution_options(synchronize_session=False)
    )
    if project_ids:
        await session.execute(
            update(ItemShareModel)
            .where(
                ItemShareModel.project_id.in_(project_ids),
                ItemShareModel.kind.in_(_ITEM_KINDS),
                ItemShareModel.state.in_(("public", "link")),
            )
            .values(state="members", share_token=None, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        await session.execute(
            update(ProjectModel)
            .where(ProjectModel.id.in_(project_ids), ProjectModel.visibility == "public")
            .values(visibility="private")
            .execution_options(synchronize_session=False)
        )
        # Settled: the once-ever start-up fill (``sharing.fill_once``) never touches them again.
        await session.execute(
            pg_insert(ItemShareModel)
            .values([{"project_id": pid, "kind": "fill", "item_key": "", "state": "members"} for pid in project_ids])
            .on_conflict_do_nothing(index_elements=["project_id", "kind", "item_key"])
        )
        await session.execute(
            delete(DesignBuildModel)
            .where(DesignBuildModel.project_id.in_(project_ids))
            .execution_options(synchronize_session=False)
        )
    await session.execute(
        update(OrgInviteModel).where(*pending).values(revoked_at=now).execution_options(synchronize_session=False)
    )


async def _install_keys(
    session, user_id: UUID, *, skip: set[UUID], apply: bool, now: datetime
) -> set[UUID]:
    """The keys the account made or collected that are still live outside the ``skip`` orgs (taken down
    whole); revoked with ``apply``.

    A key made since revision ``0026`` names its maker (``made_by``). No column ties a key to an install, so a
    collected code's key made before it is the one of its org (and project, for a link), its name and a
    ``created_at`` equal to the code's ``delivered_at`` (one clock reading, one transaction:
    ``installs_api.poll_sign_in``)."""

    codes = (
        await session.execute(
            select(
                InstallSignInModel.kind,
                InstallSignInModel.repo_name,
                InstallSignInModel.tenant_id,
                InstallSignInModel.project_id,
                InstallSignInModel.delivered_at,
            ).where(InstallSignInModel.decided_by == user_id, InstallSignInModel.delivered_at.is_not(None))
        )
    ).all()
    found: set[UUID] = set()
    for kind, repo, tenant_id, project_id, delivered_at in codes:
        query = select(ProjectCredentialModel.id).where(
            ProjectCredentialModel.name == _install_key_name(kind, repo),
            ProjectCredentialModel.created_at == delivered_at,
            ProjectCredentialModel.revoked_at.is_(None),
        )
        if skip:
            query = query.where(ProjectCredentialModel.tenant_id.not_in(skip))
        if project_id is not None:
            query = query.where(ProjectCredentialModel.project_id == project_id)
        elif tenant_id is not None:
            query = query.where(ProjectCredentialModel.tenant_id == tenant_id, ProjectCredentialModel.project_id.is_(None))
        else:
            continue  # its project or org is gone, and the key with it
        found.update((await session.scalars(query)).all())
    made = select(ProjectCredentialModel.id).where(
        ProjectCredentialModel.made_by == user_id, ProjectCredentialModel.revoked_at.is_(None)
    )
    if skip:
        made = made.where(ProjectCredentialModel.tenant_id.not_in(skip))
    found.update((await session.scalars(made)).all())
    if apply and found:
        await session.execute(
            update(ProjectCredentialModel)
            .where(ProjectCredentialModel.id.in_(found))
            .values(revoked_at=now)
            .execution_options(synchronize_session=False)
        )
    return found


async def _sweep(session, email: str, *, apply: bool, now: datetime) -> Takedown | None:
    """The takedown's reads and (with ``apply``) writes, in the caller's transaction."""

    user = await session.scalar(select(UserModel).where(UserModel.email == email).with_for_update())
    if user is None:
        return None
    plan = Takedown(email=user.email, was=user.status)
    if apply:
        # First, under the row lock: from here on no resolver admits the account, and an install poll or
        # an invite accept that waits on this lock reads the new status.
        await session.execute(
            update(UserModel).where(UserModel.id == user.id).values(status=USER_SUSPENDED)
        )
    plan.sessions = int(
        await session.scalar(select(func.count()).select_from(AuthTokenModel).where(AuthTokenModel.user_id == user.id))
        or 0
    )
    waiting = (
        InstallSignInModel.decided_by == user.id,
        InstallSignInModel.state == "approved",
        InstallSignInModel.delivered_at.is_(None),
    )
    plan.waiting_codes = int(
        await session.scalar(select(func.count()).select_from(InstallSignInModel).where(*waiting)) or 0
    )
    if apply:
        await session.execute(
            delete(AuthTokenModel).where(AuthTokenModel.user_id == user.id).execution_options(synchronize_session=False)
        )
        await session.execute(
            update(InstallSignInModel)
            .where(*waiting)
            .values(state="denied", expires_at=now)
            .execution_options(synchronize_session=False)
        )
    for org_id, name, others in await _orgs_owned(session, user.id):
        if others:
            plan.shared.append(SharedOrg(org_id, name, others, 0))
            continue
        org = OrgTakedown(org_id, name)
        await _take_down(session, org, now, apply=apply)
        plan.orgs.append(org)
    taken = {org.id for org in plan.orgs}
    revoked = await _install_keys(session, user.id, skip=taken, apply=apply, now=now)
    plan.install_keys = len(revoked)
    for shared in plan.shared:
        live = await session.scalars(
            select(ProjectCredentialModel.id).where(
                ProjectCredentialModel.tenant_id == shared.id,
                ProjectCredentialModel.revoked_at.is_(None),
                ProjectCredentialModel.made_by.is_(None),
            )
        )
        shared.unattributed_keys = len(set(live.all()) - revoked)
    return plan


async def sweep(email: str, *, apply: bool) -> Takedown | None:
    """Suspend the account and take down what it publishes (``apply``), or only read what that would do.

    ``None`` when no account has the email. Build files are removed after the commit."""

    from server.design import store
    from server.persistence.engine import get_session_maker

    now = utc_now()
    async with get_session_maker()() as session:
        try:
            plan = await _sweep(session, email, apply=apply, now=now)
            if plan is not None and apply:
                await session.commit()
            else:
                await session.rollback()
        except BaseException:
            await session.rollback()
            raise
    if plan is None:
        return None
    if apply:
        for org in plan.orgs:
            for build_id in org.builds:
                store.remove_folder(store.root() / build_id)
    return plan


def _report(plan: Takedown, *, dry: bool) -> list[str]:
    def act(would: str, did: str) -> str:
        return f"would {would}" if dry else did

    lines = []
    if dry:
        lines.append("dry run: nothing changes")
    if plan.was == USER_SUSPENDED:
        lines.append(f"{plan.email} is already suspended: the takedown runs again")
    lines.append(act(f"suspend {plan.email}", f"suspended {plan.email}") + f" (was {plan.was})")
    lines.append(act(f"end {plan.sessions} session(s)", f"ended {plan.sessions} session(s)"))
    lines.append(
        act(
            f"end {plan.waiting_codes} approved install code(s) not yet collected",
            f"ended {plan.waiting_codes} approved install code(s) not yet collected",
        )
    )
    for org in plan.orgs:
        lines.append(act(f"take down org {org.id} ({org.name}), owned by this account alone", f"took down org {org.id} ({org.name})"))
        builds = f" ({', '.join(org.builds)})" if org.builds else ""
        for would, did in (
            (f"revoke {org.keys} key(s)", f"revoked {org.keys} key(s)"),
            (
                f"turn off {org.public_items} Public item(s) and {org.links} share link(s)",
                f"turned off {org.public_items} Public item(s) and {org.links} share link(s)",
            ),
            (f"make {org.public_projects} public project(s) private", f"made {org.public_projects} public project(s) private"),
            (f"delete {len(org.builds)} design build(s){builds}", f"deleted {len(org.builds)} design build(s){builds}"),
            (f"end {org.invites} pending invite(s)", f"ended {org.invites} pending invite(s)"),
        ):
            lines.append("  " + act(would, did))
    lines.append(
        act(
            f"revoke {plan.install_keys} key(s) it made or collected in orgs it shares",
            f"revoked {plan.install_keys} key(s) it made or collected in orgs it shares",
        )
    )
    for shared in plan.shared:
        lines.append(
            f"org {shared.id} ({shared.name}): shared with {shared.other_owners} other owner(s), untouched; "
            "the account stays a member there, refused while suspended"
        )
        if shared.unattributed_keys:
            lines.append(
                f"  note: it holds {shared.unattributed_keys} live key(s) made before makers were recorded; "
                "its owners revoke any this account made"
            )
    return lines


STAYS_REMOVED = (
    "What the takedown removed stays removed: its ended sessions, the keys it revoked, the Public items "
    "and share links it turned back to Members, the projects it made private, the pending invites it "
    "ended and the design builds it deleted with their files. The account makes new keys and turns "
    "sharing back on itself."
)


async def suspend(email: str, *, dry_run: bool = False) -> int:
    email = email.strip().lower()
    operator = (config.operator_email() or "").strip().lower()
    if operator and email == operator:
        print(
            f"{email} is the operator account (KB_OPERATOR_EMAIL): never suspended, nothing changed",
            file=sys.stderr,
        )
        return 1
    plan = await sweep(email, apply=not dry_run)
    if plan is None:
        print(f"no account for {email}: nothing changed", file=sys.stderr)
        return 1
    for line in _report(plan, dry=dry_run):
        print(line)
    return 0


async def unsuspend(email: str) -> int:
    from server.accounts.service import get_accounts_service

    email = email.strip().lower()
    service = get_accounts_service()
    user = await service.get_user_by_email(email)
    if user is None:
        print(f"no account for {email}: nothing changed", file=sys.stderr)
        return 1
    flipped = await service.update_user_status(email, from_status=USER_SUSPENDED, to_status=USER_APPROVED)
    if flipped is None:
        print(f"{email} is not suspended: nothing changed")
        return 0
    print(f"unsuspended {email}: it signs in again")
    print(STAYS_REMOVED)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m server.suspend", description="Suspend an account and take down what it publishes."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    cmd = commands.add_parser("suspend", help="suspend the account and take down the orgs it alone owns")
    cmd.add_argument("email")
    cmd.add_argument("--dry-run", action="store_true", help="list every action; change nothing")
    back = commands.add_parser("unsuspend", help="let the account sign in again (the takedown stays)")
    back.add_argument("email")
    return parser


async def run(argv: list[str]) -> int:
    """The command on an engine the caller owns (the CLI disposes it; a test keeps its own)."""

    args = _parser().parse_args(argv)
    if args.command == "suspend":
        return await suspend(args.email, dry_run=args.dry_run)
    return await unsuspend(args.email)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    _parser().parse_args(args)  # usage errors before the database is needed
    if not config.database_url():
        print(
            "set DATABASE_URL (accounts live in the Postgres accounts plane, "
            "e.g. postgresql+psycopg://kb:pass@host:5432/kb)",
            file=sys.stderr,
        )
        return 1

    async def once() -> int:
        from server.persistence.engine import dispose_engine

        try:
            return await run(args)
        finally:
            await dispose_engine()

    return asyncio.run(once())


if __name__ == "__main__":
    sys.exit(main())
