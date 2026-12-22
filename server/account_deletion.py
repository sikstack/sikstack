"""Delete an account for good: the self-serve route's and the operator command's one path.

Two callers run :func:`delete_account`: ``DELETE /app/account`` (``server.account_api``),
the signed-in account given its email typed again and its password, and the operator
command below, run on the box for an account named in a mail to info@sikstack.com. The
command posts to the running API (``POST /operator/account-deletion``, loopback only),
so the delete runs in the API's own process: an org delete holds the process-wide
``WRITE_LOCK`` and runs its async steps on the API's event loop (``server.deletion``),
neither of which another process can share.

**What goes.** Every org the account alone is in, through ``deletion.delete_tenant`` (its
projects, documents, books, design builds, feedback, workspace, keys, index rows and
files), with no fresh ``Personal`` org made for the account (``fresh_org_for_caller``).
Then, in one transaction, the ``users`` row, whose foreign keys take the rest: its
memberships of shared orgs, sessions (``auth_tokens``), password-reset codes, email
verification codes (``email_verifications``), reading, review and Listen state, tenant #1
pins and design frame sessions cascade; the links
that name it (``tenants.made_by``, ``installs.claimed_by``, ``org_invites.invited_by`` /
``accepted_by``, workspace revisions and inbox rows, install sign-ins) are set null.
An org's held Feedback alerts (``mail_held``) go with the org; its daily alert counters
(``mail_counts`` scope ``feedback:<org id>``, no foreign key) are deleted with the
``users`` row, for each org this delete deleted. The day's shared mail counters (``all``,
``signup``, ``job:<kind>``) name no one and stay.

**The text copies of the address** (the choices the Privacy page states):
every ``org_invites`` row addressed to it is deleted, in any org and any state; every
``installs`` row the account claimed or whose setup email it is loses that email. Kept,
as part of a shared org's own record: ``person:<email>`` in ``feedback_triage.triaged_by``
(who set a feedback state), workspace authorship ``person:<handle>`` (the part before
the ``@`` only, ``workspace_web_api.person_author``; also synced into the members'
checkouts, beyond the server's reach), and feedback comments' free-text ``author``,
which an API key's caller chose.

**The refusals** (each a :class:`deletion.Refusal`; nothing moves): the email typed is
not the account's (``email``); the password is not right (``password``, the route
only); the account is the only owner of an org with another member (``only_owner``:
make one of them an owner, or remove them, first); it owns tenant #1 or is the
``KB_OPERATOR_EMAIL`` account (``tenant_one``); it owns the org that holds
``KB_INSTALL_FEEDBACK_PROJECT_ID`` (``install_feedback``).

**A suspended account** (``server.suspend``, an abuse hold) never deletes itself: every
session resolver refuses it, and the fence refuses the route's delete (``suspended``)
for an account suspended after its session was checked, so the hold's evidence stays
until the operator decides. The operator command deletes it like any other account.
Suspension and the fence never touch the same column (``users.status`` against
``users.password_hash``): an unsuspend never gives a fenced account back, and a
refusal that gives the password back leaves a suspended account suspended.

**The order, and what races it.**

1. *The fence*, one transaction: the ``users`` row ``FOR UPDATE``, then every member row
   of the account's orgs in id order (``orgs_api._locked_rows``' rule), the refusals
   checked on those locked rows; then every session goes, every open reset code is
   spent, and the password hash becomes :data:`UNUSABLE`, which no password verifies.
   From its commit a sign-in is the generic 401 and every session is gone, so the
   account itself can start nothing new; a request it made before is the only writer
   left.
2. *The orgs*: ``deletion.delete_tenant`` for each org the account alone is in, each
   its own transaction under ``WRITE_LOCK``, as the org delete always runs.
3. *The account*, one transaction: the ``users`` row ``FOR UPDATE`` (so no session,
   membership or other row naming the account can be inserted until it commits: each
   such insert's foreign key check waits on the row and then fails), the member rows
   again; an org the account is now alone in (one a request in flight made after the
   fence) sends it back to step 2, at most :data:`ROUNDS` times; a refusal that appeared
   since the fence (a co-owner stepped down meanwhile) is answered; else the address's
   copies go, every API key the account made is revoked (as a leave revokes them,
   ``orgs_api._end_membership``: the ``SET NULL`` that follows must not leave a live key
   with no maker), and the ``users`` row is deleted.

**Past the fence, the four exits** (:func:`delete_account`; nothing raises from there).
A failure in step 3 is retried once, in-process (the same transaction again). Then:

- deleted (a step 3 whose commit's answer was lost reads the row gone: deleted too);
- a refusal: the account is given back, and the refusal answered;
- :data:`RESTORED`: a failure, the account given back;
- :data:`INCOMPLETE`: a failure, the account kept fenced.

"Given back" (``_restore``, one transaction in the fence's lock order) puts the password
hash back only for an account still in an org: it signs in again (the sessions stay
ended) and a retry works. An account step 2 left in no org stays fenced, because
``require_user`` refuses an account with no tenant: given back, it could sign in to
nothing and retry nothing. So does an account whose giving back failed. A fenced account
cannot sign in; the route's answer names info@sikstack.com, the operator's dry run shows
it ``fenced``, and the operator command (it needs no password) finishes the delete. An
org deleted by then stays deleted. A crash between steps leaves the account fenced too.

Operator command (on the box: ``docker compose -f compose.prod.yml exec api python -m
server.account_deletion delete <email> [--dry-run]``)::

    python -m server.account_deletion delete <email> [--dry-run] [--api URL]

``--dry-run`` prints what would go and any refusal, and changes nothing. The API's
address is ``--api``, else ``KB_OPERATOR_API_URL``, else ``http://127.0.0.1:8000`` (the
API container's own port); ``KB_API_TOKEN`` from the environment is the bearer.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update

from server import config, deletion
from server.accounts.types import ROLE_OWNER, USER_SUSPENDED
from server.persistence.engine import get_session_maker
from server.persistence.models import (
    AuthTokenModel,
    InstallModel,
    MailCountModel,
    OrgInviteModel,
    PasswordResetModel,
    ProjectCredentialModel,
    ProjectModel,
    TenantMemberModel,
    TenantModel,
    UserModel,
    utc_now,
)

logger = logging.getLogger(__name__)

#: The password hash a fenced account holds: not an argon2 hash, so
#: ``verify_password`` answers ``False`` for every password (``InvalidHashError``).
UNUSABLE = "!account-deletion"
#: How many times step 2 may run again for an org that appeared since the fence.
ROUNDS = 3

EMAIL = deletion.Refusal("email", "the email typed is not this account's")
PASSWORD = deletion.Refusal("password", "the password is not right")
TENANT_ONE = deletion.Refusal(
    "tenant_one",
    "this account owns the instance's own org (it holds docs/ and the master token);"
    " it is never deleted this way",
)
INSTALL_FEEDBACK = deletion.Refusal(
    "install_feedback",
    "this account owns the org that receives the instance's install feedback;"
    " it is never deleted this way",
)
#: The route's delete of an account suspended since its session was checked (the route
#: answers it as the session's end, a 401, as every resolver answers a suspended account).
SUSPENDED = deletion.Refusal(
    "suspended",
    "this account is suspended: it is deleted only on a request to info@sikstack.com",
)


def only_owner(names: list[str]) -> deletion.Refusal:
    which = ", ".join(names)
    return deletion.Refusal(
        "only_owner",
        f"you are the only owner of {which}, which has other members: make one of them"
        " an owner, or remove them, then try again",
    )


def email_matches(typed: str, email: str) -> bool:
    """The typed confirmation: the account's own address, any case, outer spaces aside."""

    return typed.strip().casefold() == email.strip().casefold()


# --- what the account holds ---------------------------------------------------------


@dataclass(frozen=True)
class OrgLine:
    id: UUID
    name: str
    role: str
    members: int
    projects: tuple[str, ...]

    def as_json(self) -> dict[str, object]:
        return {
            "id": str(self.id),
            "name": self.name,
            "role": self.role,
            "members": self.members,
            "projects": list(self.projects),
        }


@dataclass
class Plan:
    """What a delete of the account would do now, and what refuses it."""

    user_id: UUID
    email: str
    delete: list[OrgLine] = field(default_factory=list)  # orgs the account alone is in
    leave: list[OrgLine] = field(default_factory=list)  # shared orgs: the membership ends
    refusals: list[deletion.Refusal] = field(default_factory=list)
    sessions: int = 0
    invites: int = 0
    installs: int = 0
    fenced: bool = False  # a delete began and did not finish: the account cannot sign in
    suspended: bool = False  # the operator's abuse hold (``server.suspend``)

    def as_json(self) -> dict[str, object]:
        return {
            "user_id": str(self.user_id),
            "email": self.email,
            "fenced": self.fenced,
            "suspended": self.suspended,
            "delete_orgs": [o.as_json() for o in self.delete],
            "end_memberships": [o.as_json() for o in self.leave],
            "sessions": self.sessions,
            "invites": self.invites,
            "installs": self.installs,
            "refusals": [{"reason": r.reason, "detail": r.detail} for r in self.refusals],
        }


@dataclass
class Deleted:
    """A deleted account: what went, for the route's answer and the command's lines."""

    email: str
    orgs: list[str] = field(default_factory=list)
    memberships: list[str] = field(default_factory=list)
    sessions: int = 0
    invites: int = 0
    installs: int = 0
    files_done: bool = True
    org_ids: list[UUID] = field(default_factory=list)  # the orgs deleted, for their counters

    def as_json(self) -> dict[str, object]:
        return {
            "email": self.email,
            "orgs_deleted": self.orgs,
            "memberships_ended": self.memberships,
            "sessions_ended": self.sessions,
            "invites_deleted": self.invites,
            "installs_cleared": self.installs,
            "files_done": self.files_done,
        }


#: A failure past the fence, the account given back: its password signs in again, to
#: the org it is still in, and a delete can be tried again (the sessions stay ended).
RESTORED = "restored"
#: A failure past the fence, the account kept fenced: in no org (its orgs are deleted),
#: or not given back. It cannot sign in; the operator command finishes the delete.
INCOMPLETE = "incomplete"

#: What a delete answers short of deleting: the account is gone already (``unknown``,
#: before the fence), a refusal, :data:`RESTORED` or :data:`INCOMPLETE`.
Outcome = Deleted | deletion.Refusal | str


def _membership_rows(user_id: UUID, *, lock: bool):
    """Every member row of every org the account is in, in id order (locked when asked)."""

    orgs = select(TenantMemberModel.tenant_id).where(TenantMemberModel.user_id == user_id)
    query = (
        select(TenantMemberModel)
        .where(TenantMemberModel.tenant_id.in_(orgs))
        .order_by(TenantMemberModel.id)
    )
    return query.with_for_update() if lock else query


def _invites_to(email: str):
    return func.lower(OrgInviteModel.email) == email.strip().lower()


def _installs_of(user_id: UUID, email: str):
    return or_(
        InstallModel.claimed_by == user_id,
        func.lower(InstallModel.email) == email.strip().lower(),
    ) & InstallModel.email.is_not(None)


async def _plan(session, user: UserModel, *, lock: bool, tenant_one_id: UUID | None) -> Plan:
    rows = (await session.execute(_membership_rows(user.id, lock=lock))).scalars().all()
    by_org: dict[UUID, list[TenantMemberModel]] = {}
    for row in rows:
        by_org.setdefault(row.tenant_id, []).append(row)
    names: dict[UUID, str] = {}
    projects: dict[UUID, list[tuple[UUID, str]]] = {}
    if by_org:
        for tid, name in (
            await session.execute(
                select(TenantModel.id, TenantModel.name).where(TenantModel.id.in_(list(by_org)))
            )
        ).all():
            names[tid] = name
        for tid, pid, pname in (
            await session.execute(
                select(ProjectModel.tenant_id, ProjectModel.id, ProjectModel.name)
                .where(ProjectModel.tenant_id.in_(list(by_org)))
                .order_by(ProjectModel.name)
            )
        ).all():
            projects.setdefault(tid, []).append((pid, pname))

    plan = Plan(
        user_id=user.id,
        email=user.email,
        fenced=user.password_hash == UNUSABLE,
        suspended=user.status == USER_SUSPENDED,
    )
    install_feedback = deletion._install_feedback_id()
    operator = (config.operator_email() or "").strip().lower()
    sole: list[str] = []
    refused_tenant_one = bool(operator) and operator == user.email.strip().lower()
    refused_feedback = False
    for tid, members in by_org.items():
        mine = next(r for r in members if r.user_id == user.id)
        others = [r for r in members if r.user_id != user.id]
        line = OrgLine(
            id=tid,
            name=names.get(tid, ""),
            role=mine.role,
            members=len(members),
            projects=tuple(name for _pid, name in projects.get(tid, [])),
        )
        owner = mine.role == ROLE_OWNER
        if owner and tenant_one_id is not None and tid == tenant_one_id:
            refused_tenant_one = True
        if owner and install_feedback is not None and any(
            pid == install_feedback for pid, _name in projects.get(tid, [])
        ):
            refused_feedback = True
        if not others:
            plan.delete.append(line)
        else:
            if owner and not any(r.role == ROLE_OWNER for r in others):
                sole.append(line.name)
            plan.leave.append(line)
    if refused_tenant_one:
        plan.refusals.append(TENANT_ONE)
    if refused_feedback:
        plan.refusals.append(INSTALL_FEEDBACK)
    if sole:
        plan.refusals.append(only_owner(sorted(sole)))

    count = lambda model, *where: select(func.count()).select_from(model).where(*where)  # noqa: E731
    plan.sessions = int((await session.execute(
        count(AuthTokenModel, AuthTokenModel.user_id == user.id))).scalar_one())
    plan.invites = int((await session.execute(
        count(OrgInviteModel, _invites_to(user.email)))).scalar_one())
    plan.installs = int((await session.execute(
        count(InstallModel, _installs_of(user.id, user.email)))).scalar_one())
    return plan


async def _tenant_one_id() -> UUID | None:
    from server.api_auth import get_tenant_one_id  # imported late: api_auth reads config at call time

    return await get_tenant_one_id()


async def find_user(email: str) -> UserModel | None:
    """The account with this address (any case), or ``None``."""

    async with get_session_maker()() as session:
        return (
            await session.execute(
                select(UserModel).where(func.lower(UserModel.email) == email.strip().lower())
            )
        ).scalar_one_or_none()


async def read_plan(user_id: UUID) -> Plan | None:
    """What a delete would do now, read without a lock (the dry run); ``None`` for no account."""

    tenant_one_id = await _tenant_one_id()
    async with get_session_maker()() as session:
        user = await session.get(UserModel, user_id)
        if user is None:
            return None
        return await _plan(session, user, lock=False, tenant_one_id=tenant_one_id)


# --- the delete -----------------------------------------------------------------------


@dataclass
class _Fenced:
    old_hash: str
    plan: Plan


async def _fence(user_id: UUID, verified_hash: str | None, tenant_one_id) -> _Fenced | Outcome:
    async with get_session_maker()() as session, session.begin():
        user = await session.get(UserModel, user_id, with_for_update=True)
        if user is None:
            return "unknown"
        if verified_hash is not None and user.password_hash != verified_hash:
            return PASSWORD  # changed since it was checked: ask again
        if verified_hash is not None and user.status == USER_SUSPENDED:
            return SUSPENDED  # suspended since its session was checked: the operator's call
        plan = await _plan(session, user, lock=True, tenant_one_id=tenant_one_id)
        if plan.refusals:
            return plan.refusals[0]
        old_hash = user.password_hash
        user.password_hash = UNUSABLE
        await session.execute(
            delete(AuthTokenModel)
            .where(AuthTokenModel.user_id == user_id)
            .execution_options(synchronize_session=False)
        )
        await session.execute(
            update(PasswordResetModel)
            .where(PasswordResetModel.user_id == user_id, PasswordResetModel.used_at.is_(None))
            .values(used_at=utc_now())
            .execution_options(synchronize_session=False)
        )
    return _Fenced(old_hash=old_hash, plan=plan)


async def _restore(user_id: UUID, old_hash: str) -> str:
    """After a refusal or a failure past the fence: give the account back, or keep it fenced.

    One transaction, in the fence's lock order (the ``users`` row, then the member rows):
    an account that is still in an org gets its password hash back (``"restored"``: it
    signs in again, to that org); an account left in no org stays fenced (``"fenced"``),
    since ``require_user`` refuses an account with no tenant and its sign-in would lead
    nowhere; the operator command finishes it. ``"gone"``: the ``users`` row is already
    deleted.
    """

    async with get_session_maker()() as session, session.begin():
        user = await session.get(UserModel, user_id, with_for_update=True)
        if user is None:
            return "gone"
        if user.password_hash != UNUSABLE:
            return "restored"
        member = (await session.execute(_membership_rows(user_id, lock=True))).scalars().first()
        if member is None or old_hash == UNUSABLE:  # no org, or fenced before this delete began
            return "fenced"
        user.password_hash = old_hash
    return "restored"


async def _delete_orgs(user_id: UUID, tenant_one_id, done: Deleted) -> deletion.Refusal | None:
    """Step 2: every org the account alone is in, through the org delete."""

    from starlette.concurrency import run_in_threadpool

    plan = await read_plan(user_id)
    if plan is None:
        return None
    for org in plan.delete:
        target = deletion.TenantTarget(
            tenant_id=org.id,
            name=org.name,
            user_id=user_id,
            root=deletion.tenant_root(org.id, tenant_one_id),
            fresh_org_for_caller=False,
        )
        outcome = await run_in_threadpool(deletion.delete_tenant, target)
        if isinstance(outcome, deletion.Deleted):
            done.orgs.append(org.name)
            done.org_ids.append(org.id)
            done.files_done = done.files_done and outcome.files_done
        elif outcome == deletion.WRONG_NAME or outcome == "unknown":
            continue  # renamed or gone meanwhile: the next round reads it again
        elif isinstance(outcome, deletion.Refusal):
            return outcome
        else:  # "forbidden": not an owner of an org it alone is in
            raise RuntimeError(f"org {org.id} could not be deleted: {outcome}")
    return None


async def _finish(user_id: UUID, tenant_one_id, done: Deleted) -> Outcome | None:
    """Step 3: ``None`` when an org to delete appeared (step 2 again), else the outcome."""

    async with get_session_maker()() as session, session.begin():
        user = await session.get(UserModel, user_id, with_for_update=True)
        if user is None:
            return "unknown"
        plan = await _plan(session, user, lock=True, tenant_one_id=tenant_one_id)
        if plan.delete:
            return None
        if plan.refusals:
            return plan.refusals[0]
        done.memberships = [o.name for o in plan.leave]
        done.invites = (await session.execute(
            delete(OrgInviteModel)
            .where(_invites_to(user.email))
            .execution_options(synchronize_session=False)
        )).rowcount or 0
        done.installs = (await session.execute(
            update(InstallModel)
            .where(_installs_of(user.id, user.email))
            .values(email=None)
            .execution_options(synchronize_session=False)
        )).rowcount or 0
        await session.execute(
            update(ProjectCredentialModel)
            .where(ProjectCredentialModel.made_by == user_id, ProjectCredentialModel.revoked_at.is_(None))
            .values(revoked_at=utc_now())
            .execution_options(synchronize_session=False)
        )
        if done.org_ids:
            await session.execute(
                delete(MailCountModel)
                .where(MailCountModel.scope.in_([f"feedback:{org_id}" for org_id in done.org_ids]))
                .execution_options(synchronize_session=False)
            )
        await session.execute(
            delete(UserModel)
            .where(UserModel.id == user_id)
            .execution_options(synchronize_session=False)
        )
    return done


async def _finish_retried(user_id: UUID, tenant_one_id, done: Deleted) -> Outcome | None:
    """Step 3, run once more if it raises (a deadlock abort, a dropped connection).

    The same single transaction again, in the same lock order, so the retry adds no lock;
    a first attempt that committed before its answer was lost reads ``unknown``.
    """

    try:
        return await _finish(user_id, tenant_one_id, done)
    except Exception:
        logger.warning("account delete: step 3 for %s failed; once more", user_id, exc_info=True)
        return await _finish(user_id, tenant_one_id, done)


async def delete_account(user_id: UUID, *, verified_hash: str | None = None) -> Outcome:
    """Delete the account for good (see the module docstring).

    ``verified_hash`` is the password hash the caller checked the password against (the
    route); the fence refuses with ``password`` if it changed since. The operator command
    passes ``None``.
    """

    tenant_one_id = await _tenant_one_id()
    fenced = await _fence(user_id, verified_hash, tenant_one_id)  # raises: nothing changed
    if not isinstance(fenced, _Fenced):
        return fenced
    done = Deleted(email=fenced.plan.email, sessions=fenced.plan.sessions)
    # Past the fence, every exit is one of four: deleted (``done``), a refusal with the
    # account given back, ``RESTORED`` (a failure, the account given back), or
    # ``INCOMPLETE`` (the account kept fenced). Nothing raises from here on.
    outcome: Outcome | None = None
    try:
        for _round in range(ROUNDS):
            refused = await _delete_orgs(user_id, tenant_one_id, done)
            if refused is not None:
                outcome = refused
                break
            outcome = await _finish_retried(user_id, tenant_one_id, done)
            if outcome is not None:
                break
        if outcome is None:
            logger.error("account delete: %s kept gaining orgs while it was deleted", user_id)
    except Exception:
        logger.error("account delete: %s failed past the fence", user_id, exc_info=True)
        outcome = None
    if isinstance(outcome, Deleted):
        return outcome
    if outcome == "unknown":  # the users row is gone: a step 3 whose answer was lost, or the operator's
        return done
    try:
        settled = await _restore(user_id, fenced.old_hash)
    except Exception:
        logger.error("account delete: %s could not be given back; it stays fenced", user_id,
                     exc_info=True)
        settled = "fenced"
    if settled == "gone":
        return done
    if settled == "fenced":
        logger.error("account delete: %s is incomplete: fenced, for the operator command", user_id)
        return INCOMPLETE
    return outcome if isinstance(outcome, deletion.Refusal) else RESTORED


# --- the operator command ----------------------------------------------------------------

DEFAULT_API = "http://127.0.0.1:8000"
OPERATOR_PATH = "/operator/account-deletion"


def _post(url: str, body: dict, token: str | None) -> tuple[int, dict]:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=600) as response:  # noqa: S310 - the operator's own API
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        except ValueError:
            return exc.code, {}


def _org_lines(orgs: list[dict]) -> list[str]:
    out = []
    for org in orgs:
        projects = org.get("projects") or []
        what = f"{len(projects)} project{'s' if len(projects) != 1 else ''}"
        if projects:
            what += ": " + ", ".join(projects)
        out.append(f"  - {org.get('name')} ({org.get('id')}), {org.get('role')}, {what}")
    return out


def describe_plan(plan: dict) -> list[str]:
    lines = [f"account: {plan['email']} ({plan['user_id']})"]
    if plan.get("fenced"):
        lines.append("fenced: a delete began and did not finish; the account cannot sign in")
    if plan.get("suspended"):
        lines.append("suspended: the account is on hold (python -m server.suspend); the delete goes ahead")
    lines.append(f"would delete {len(plan['delete_orgs'])} org(s) the account alone is in:")
    lines += _org_lines(plan["delete_orgs"]) or ["  (none)"]
    lines.append(f"would end {len(plan['end_memberships'])} membership(s) of shared orgs:")
    lines += [
        f"  - {o['name']} ({o['id']}), {o['role']} of {o['members']} members"
        for o in plan["end_memberships"]
    ] or ["  (none)"]
    lines.append(
        f"would end {plan['sessions']} session(s), delete {plan['invites']} invite(s) to the"
        f" address, clear the address from {plan['installs']} install(s)"
    )
    for refusal in plan["refusals"]:
        lines.append(f"refused: {refusal['reason']}: {refusal['detail']}")
    if not plan["refusals"]:
        lines.append("no refusal: run again without --dry-run to delete")
    return lines


def describe_deleted(deleted: dict) -> list[str]:
    return [
        f"deleted account {deleted['email']}",
        f"  orgs deleted: {', '.join(deleted['orgs_deleted']) or '(none)'}",
        f"  memberships ended: {', '.join(deleted['memberships_ended']) or '(none)'}",
        f"  sessions ended: {deleted['sessions_ended']}; invites deleted:"
        f" {deleted['invites_deleted']}; installs cleared: {deleted['installs_cleared']}",
        *([] if deleted.get("files_done", True) else
          ["  some files are still owed: the next delete or the next start-up finishes them"]),
    ]


def main(argv: list[str] | None = None) -> int:
    import os

    parser = argparse.ArgumentParser(
        prog="python -m server.account_deletion",
        description="Delete an account for good, through the running API (loopback only).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("delete", help="delete the account with this email")
    cmd.add_argument("email")
    cmd.add_argument("--dry-run", action="store_true", help="list what would go; change nothing")
    cmd.add_argument("--api", default=None, help=f"the API's address (default {DEFAULT_API})")
    args = parser.parse_args(argv)

    base = (args.api or os.environ.get("KB_OPERATOR_API_URL") or DEFAULT_API).rstrip("/")
    status, body = _post(
        base + OPERATOR_PATH,
        {"email": args.email, "dry_run": bool(args.dry_run)},
        config.api_token(),
    )
    if status == 200 and "plan" in body:
        print("\n".join(describe_plan(body["plan"])))
        return 1 if body["plan"]["refusals"] else 0
    if status == 200 and "deleted" in body:
        print("\n".join(describe_deleted(body["deleted"])))
        return 0
    reason = body.get("reason") or "error"
    detail = body.get("detail") or f"the API answered {status}"
    print(f"refused: {reason}: {detail}" if status in (404, 409) else f"error: {status}: {detail}",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
