"""The ``design_builds`` rows and the builds' files on disk.

Each build's files sit in ``KB_DESIGN_BUILDS_DIR/<id>/``; an upload unpacks into a
fresh ``.staging/<random>/`` folder beside them and is moved into place with one
``rename`` once its row can be written, so a build's host never serves half a build.
Delete removes the row first (its host answers 404 from then on), then the files.

Every read here is scoped by the caller: by project for the API; by friendly name, by
build id (an old host) or by frame session for the design origin, which then checks the
member or the share switch itself. Each build gets a unique friendly name at create
(``server.design.names``); a frame session is a row keyed by its id's digest
(``server.design.sessions``).
"""

from __future__ import annotations

import logging
import secrets
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar
from uuid import UUID

from sqlalchemy import case, delete, func, null, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from server.design import names, sessions, settings
from server.persistence.engine import get_session_maker
from server.persistence.models import (
    DesignBuildModel,
    DesignFrameSessionModel,
    ProjectModel,
    TenantMemberModel,
    UserModel,
)

logger = logging.getLogger(__name__)

_ID_ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"
_ID_TAIL = 25
STAGING = ".staging"


class DesignStoreError(RuntimeError):
    """The builds' database is unreachable or refused a write."""


def new_build_id() -> str:
    """A random lowercase DNS label: ``b`` and 25 base32 characters (125 bits)."""

    return "b" + "".join(secrets.choice(_ID_ALPHABET) for _ in range(_ID_TAIL))


def is_build_id(value: str) -> bool:
    return (
        len(value) == _ID_TAIL + 1
        and value[0] == "b"
        and all(ch in _ID_ALPHABET for ch in value[1:])
    )


def new_share_token() -> str:
    return secrets.token_urlsafe(24)


# -- files ------------------------------------------------------------------------------


def root() -> Path:
    path = settings.builds_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path.resolve()


def staging_folder() -> Path:
    """A fresh, empty folder to unpack one upload into."""

    folder = root() / STAGING / secrets.token_hex(12)
    folder.mkdir(parents=True)
    return folder


def build_folder(build_id: str) -> Path | None:
    """The build's folder when the id is a build id and the folder exists."""

    if not is_build_id(build_id):
        return None
    folder = root() / build_id
    return folder if folder.is_dir() else None


def place(staged: Path, build_id: str) -> Path:
    target = root() / build_id
    staged.rename(target)
    return target


def remove_folder(folder: Path) -> None:
    """Remove a staged or deleted build's folder; a failure is logged, never raised."""

    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        return
    except OSError:
        logger.warning("design: could not remove %s", folder, exc_info=True)


# -- rows -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BuildRecord:
    id: str
    name: str
    project_id: UUID
    source_commit: str | None
    source_branch: str | None
    source_dirty: bool | None
    recording_file: str | None
    size_bytes: int
    file_count: int
    manifest: dict[str, Any]
    published_by: UUID | None
    published_from: str | None
    published_at: datetime
    private: bool
    share_token: str | None
    share_on: bool
    #: The build this one is the next version of (``None``: a first version, or that build was deleted).
    revises: str | None = None
    #: Human-readable round title (``None`` for legacy or untitled builds).
    title: str | None = None
    #: Per-version changed pages and states (``None`` on v1 or when no diff exists).
    changes: dict[str, Any] | None = None
    #: When a sign-off marked the build (``sign``), else ``None``: a marked build is never pruned.
    signed_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class VersionSummary:
    """Where one build sits in its design's version chain (matches ``chain()``)."""

    n: int
    total: int
    latest_id: str


@dataclass(frozen=True, slots=True)
class BuildSummary:
    """A build's list-view fields plus its chain summary, without transferring the full manifest blob."""

    id: str
    name: str
    project_id: UUID
    source_commit: str | None
    source_branch: str | None
    source_dirty: bool | None
    recording_file: str | None
    recording_name: str | None
    size_bytes: int
    file_count: int
    page_count: int
    has_options: bool
    published_by: UUID | None
    published_from: str | None
    published_at: datetime
    private: bool
    share_token: str | None
    share_on: bool
    revises: str | None = None
    title: str | None = None
    changes: dict[str, Any] | None = None
    signed_at: datetime | None = None
    version: VersionSummary | None = None


@dataclass(frozen=True, slots=True)
class PrunableRow:
    """Scalar columns retention pruning needs (never reads ``manifest``)."""

    id: str
    revises: str | None
    published_at: datetime
    share_on: bool
    signed_at: datetime | None = None


_PrunableT = TypeVar("_PrunableT", BuildRecord, PrunableRow)


@dataclass(frozen=True, slots=True)
class ServedBuild:
    """What the design origin needs of a build: its row and its project's org."""

    build: BuildRecord
    tenant_id: UUID


def _record(model: DesignBuildModel) -> BuildRecord:
    return BuildRecord(
        id=model.id,
        name=model.name,
        project_id=model.project_id,
        source_commit=model.source_commit,
        source_branch=model.source_branch,
        source_dirty=model.source_dirty,
        recording_file=model.recording_file,
        size_bytes=model.size_bytes,
        file_count=model.file_count,
        manifest=model.manifest,
        published_by=model.published_by,
        published_from=model.published_from,
        published_at=model.published_at,
        private=model.private,
        share_token=model.share_token,
        share_on=model.share_on,
        revises=model.revises,
        title=model.title,
        changes=model.changes,
        signed_at=model.signed_at,
    )


#: A new build's name is drawn again when it meets an existing one (a unique-name clash).
NAME_ATTEMPTS = 8


async def create(
    *,
    build_id: str,
    project_id: UUID,
    commit: str | None,
    branch: str | None,
    dirty: bool | None,
    recording: str | None,
    size: int,
    files: int,
    manifest: dict[str, Any],
    published_by: UUID | None,
    published_from: str | None,
    private: bool,
    revises: str | None = None,
    title: str | None = None,
    changes: dict[str, Any] | None = None,
) -> BuildRecord:
    """Store a new build's row. ``revises`` is checked by the caller to be a build of the same project
    (``revisable``); one deleted since is a ``DesignStoreError``, as any refused write."""

    for attempt in range(NAME_ATTEMPTS):
        try:
            async with get_session_maker()() as session, session.begin():
                model = DesignBuildModel(
                    id=build_id,
                    name=names.new_name(),
                    project_id=project_id,
                    source_commit=commit,
                    source_branch=branch,
                    source_dirty=dirty,
                    recording_file=recording,
                    size_bytes=size,
                    file_count=files,
                    manifest=manifest,
                    published_by=published_by,
                    published_from=published_from,
                    private=private,
                    revises=revises,
                    title=title,
                    changes=changes,
                )
                session.add(model)
                await session.flush()
                await session.refresh(model)
                return _record(model)
        except IntegrityError as exc:
            if "uq_design_builds_name" in str(exc.orig) and attempt + 1 < NAME_ATTEMPTS:
                continue
            raise DesignStoreError("could not store the build") from exc
        except SQLAlchemyError as exc:
            raise DesignStoreError("could not store the build") from exc
    raise DesignStoreError("could not store the build")  # pragma: no cover - the loop returns or raises


async def list_for_project(project_id: UUID) -> list[BuildRecord]:
    """Every build of the project, newest first."""

    try:
        async with get_session_maker()() as session:
            rows = await session.scalars(
                select(DesignBuildModel)
                .where(DesignBuildModel.project_id == project_id)
                .order_by(DesignBuildModel.published_at.desc(), DesignBuildModel.id.desc())
            )
            return [_record(row) for row in rows]
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not read the builds") from exc


async def list_summaries(project_id: UUID) -> list[BuildSummary]:
    """Every build of the project, newest first, with SQL-extracted manifest summary fields and
    per-build chain summaries — without transferring the full ``manifest`` JSONB blob to Python."""

    pages_json = DesignBuildModel.manifest["pages"]
    options_json = DesignBuildModel.manifest["options"]
    recording_json = DesignBuildModel.manifest["recording"]
    recording_name_json = DesignBuildModel.manifest["recording"]["name"]

    page_count_expr = case(
        (func.jsonb_typeof(pages_json) == "array", func.jsonb_array_length(pages_json)),
        else_=0,
    ).label("page_count")
    has_options_expr = (func.coalesce(func.jsonb_typeof(options_json), "") == "object").label("has_options")
    recording_name_expr = case(
        (
            (func.jsonb_typeof(recording_json) == "object")
            & (func.jsonb_typeof(recording_name_json) == "string"),
            recording_name_json.astext,
        ),
        else_=None,
    ).label("recording_name")

    try:
        async with get_session_maker()() as session:
            rows = (
                await session.execute(
                    select(
                        DesignBuildModel.id,
                        DesignBuildModel.name,
                        DesignBuildModel.project_id,
                        DesignBuildModel.source_commit,
                        DesignBuildModel.source_branch,
                        DesignBuildModel.source_dirty,
                        DesignBuildModel.recording_file,
                        recording_name_expr,
                        DesignBuildModel.size_bytes,
                        DesignBuildModel.file_count,
                        page_count_expr,
                        has_options_expr,
                        DesignBuildModel.published_by,
                        DesignBuildModel.published_from,
                        DesignBuildModel.published_at,
                        DesignBuildModel.private,
                        DesignBuildModel.share_token,
                        DesignBuildModel.share_on,
                        DesignBuildModel.revises,
                        DesignBuildModel.title,
                        DesignBuildModel.changes,
                        DesignBuildModel.signed_at,
                    )
                    .where(DesignBuildModel.project_id == project_id)
                    .order_by(DesignBuildModel.published_at.desc(), DesignBuildModel.id.desc())
                )
            ).all()
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not read the builds") from exc

    summaries = chain_summaries([(r.id, r.revises, r.published_at) for r in rows])
    return [
        BuildSummary(
            id=r.id,
            name=r.name,
            project_id=r.project_id,
            source_commit=r.source_commit,
            source_branch=r.source_branch,
            source_dirty=r.source_dirty,
            recording_file=r.recording_file,
            recording_name=r.recording_name,
            size_bytes=r.size_bytes,
            file_count=r.file_count,
            page_count=int(r.page_count or 0),
            has_options=bool(r.has_options),
            published_by=r.published_by,
            published_from=r.published_from,
            published_at=r.published_at,
            private=r.private,
            share_token=r.share_token,
            share_on=r.share_on,
            revises=r.revises,
            title=r.title,
            changes=r.changes,
            signed_at=r.signed_at,
            version=summaries.get(r.id),
        )
        for r in rows
    ]


async def get(project_id: UUID, build_id: str) -> BuildRecord | None:
    if not is_build_id(build_id):
        return None
    try:
        async with get_session_maker()() as session:
            row = await session.scalar(
                select(DesignBuildModel).where(
                    DesignBuildModel.id == build_id, DesignBuildModel.project_id == project_id
                )
            )
            return _record(row) if row is not None else None
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not read the build") from exc


async def revisable(project_id: UUID, build_id: str) -> bool:
    """Whether a publish to this project may name this build as the one it revises: a build of the same
    project (another project's build, an unknown id and a deleted build all answer ``False``)."""

    if not is_build_id(build_id):
        return False
    try:
        async with get_session_maker()() as session:
            found = await session.scalar(
                select(DesignBuildModel.id).where(
                    DesignBuildModel.id == build_id, DesignBuildModel.project_id == project_id
                )
            )
            return found is not None
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not read the build") from exc


# -- versions: a design's builds, each the next version of the one it revises ------------------------


@dataclass(frozen=True, slots=True)
class Version:
    """One version of a design: its place (1 is the first), its build, when, and its notes."""

    n: int
    id: str
    name: str
    published_at: datetime
    notes: int
    #: The build's share link while it is on (a visitor of another version opens this one by it), else ``None``.
    share_token: str | None
    #: Human-readable round title (``None`` for legacy or untitled builds).
    title: str | None = None
    #: Per-version changed pages and states (``None`` on v1 or when no diff exists).
    changes: dict[str, Any] | None = None
    #: Whether the operator's sign-off marked the build (``signed_at``).
    signed: bool = False


#: The longest chain walked either way: a project keeps about ten builds, so a real one is far shorter.
MAX_CHAIN = 200


def chain(rows: list[tuple[str, str | None, datetime]], build_id: str) -> list[str]:
    """The versions of the design ``build_id`` belongs to, oldest first, from the project's builds
    (``(id, revises, published_at)``): the builds it revises back to the first, itself, then its next
    version forward (the newest build that revises it, when two do), and that one's, and so on.

    Pure. A build revises only one that existed when it was published, so there is no cycle; the walk
    still stops at a build it has seen, and at ``MAX_CHAIN`` steps each way."""

    revises = {bid: parent for bid, parent, _ in rows}
    if build_id not in revises:
        return []
    newer: dict[str, list[tuple[datetime, str]]] = {}
    for bid, parent, at in rows:
        if parent is not None and parent in revises:
            newer.setdefault(parent, []).append((at, bid))
    seen = {build_id}
    back: list[str] = []
    at_id = revises[build_id]
    while at_id is not None and at_id in revises and at_id not in seen and len(back) < MAX_CHAIN:
        back.append(at_id)
        seen.add(at_id)
        at_id = revises[at_id]
    forward: list[str] = []
    at_id = build_id
    while len(forward) < MAX_CHAIN:
        nexts = sorted((c for c in newer.get(at_id, []) if c[1] not in seen), reverse=True)
        if not nexts:
            break
        at_id = nexts[0][1]
        forward.append(at_id)
        seen.add(at_id)
    return [*reversed(back), build_id, *forward]


def chain_summaries(rows: list[tuple[str, str | None, datetime]]) -> dict[str, VersionSummary]:
    """Per-build ``VersionSummary`` computed via ``chain()``, so ``list_summaries()`` and
    ``versions()`` agree identically under both linear and branched ``revises`` graphs."""

    out: dict[str, VersionSummary] = {}
    for bid, _parent, _at in rows:
        ids = chain(rows, bid)
        if not ids:
            out[bid] = VersionSummary(n=1, total=1, latest_id=bid)
        else:
            out[bid] = VersionSummary(n=ids.index(bid) + 1, total=len(ids), latest_id=ids[-1])
    return out


async def version_summary(project_id: UUID, build_id: str) -> VersionSummary:
    """Scalar-only version summary for one build (never reads ``manifest`` or notes)."""

    try:
        async with get_session_maker()() as session:
            rows = (
                await session.execute(
                    select(
                        DesignBuildModel.id,
                        DesignBuildModel.revises,
                        DesignBuildModel.published_at,
                    ).where(DesignBuildModel.project_id == project_id)
                )
            ).all()
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not read the versions") from exc
    ids = chain([(r.id, r.revises, r.published_at) for r in rows], build_id)
    if not ids:
        return VersionSummary(n=1, total=1, latest_id=build_id)
    return VersionSummary(n=ids.index(build_id) + 1, total=len(ids), latest_id=ids[-1])


async def versions(project_id: UUID, build_id: str) -> list[Version]:
    """The versions of the build's design, oldest first (``chain``), each with its note count; one
    version (the build alone) when nothing revises it and it revises nothing."""

    from server.persistence.models import DesignNoteModel

    try:
        async with get_session_maker()() as session:
            rows = (
                await session.execute(
                    select(
                        DesignBuildModel.id,
                        DesignBuildModel.revises,
                        DesignBuildModel.published_at,
                        DesignBuildModel.name,
                        DesignBuildModel.share_on,
                        DesignBuildModel.private,
                        DesignBuildModel.share_token,
                        DesignBuildModel.title,
                        DesignBuildModel.changes,
                        DesignBuildModel.signed_at,
                    ).where(DesignBuildModel.project_id == project_id)
                )
            ).all()
            ids = chain([(r.id, r.revises, r.published_at) for r in rows], build_id)
            counts = (
                dict(
                    (
                        await session.execute(
                            select(DesignNoteModel.build_id, func.count())
                            .where(DesignNoteModel.build_id.in_(ids))
                            .group_by(DesignNoteModel.build_id)
                        )
                    ).all()
                )
                if ids
                else {}
            )
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not read the versions") from exc
    by_id = {r.id: r for r in rows}
    return [
        Version(
            n=i + 1,
            id=bid,
            name=by_id[bid].name,
            published_at=by_id[bid].published_at,
            notes=int(counts.get(bid, 0)),
            share_token=(
                by_id[bid].share_token
                if by_id[bid].share_on and not by_id[bid].private and by_id[bid].share_token
                else None
            ),
            title=by_id[bid].title,
            changes=by_id[bid].changes,
            signed=by_id[bid].signed_at is not None,
        )
        for i, bid in enumerate(ids)
    ]


async def sign(project_id: UUID, build_id: str) -> datetime | None:
    """Mark the build as signed off, so retention keeps it: when it was first marked, or ``None`` when the
    project holds no such build. Marking it again changes nothing."""

    if not is_build_id(build_id):
        return None
    try:
        async with get_session_maker()() as session, session.begin():
            return await session.scalar(
                update(DesignBuildModel)
                .where(DesignBuildModel.id == build_id, DesignBuildModel.project_id == project_id)
                .values(signed_at=func.coalesce(DesignBuildModel.signed_at, func.now()))
                .returning(DesignBuildModel.signed_at)
            )
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not mark the build") from exc


async def has_newer(build_id: str) -> bool:
    """Whether another build revises this one: it is then an earlier version, and takes no new notes."""

    try:
        async with get_session_maker()() as session:
            found = await session.scalar(
                select(DesignBuildModel.id).where(DesignBuildModel.revises == build_id).limit(1)
            )
            return found is not None
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not read the versions") from exc


async def delete_build(project_id: UUID, build_id: str, *, pruning: bool = False) -> bool:
    """Remove the row (transactionally re-parenting direct ``revises`` children to this build's
    parent so deleting or pruning an intermediate version keeps the chain intact, and clearing
    ``changes`` when promoting a child to root), then the files; ``False`` when the project holds
    no such build. ``pruning``: also ``False`` for a build signed or shared by now, read from the
    locked row, so one marked since the prune's list was made stays (a sign-off or a share on its
    way holds that lock first or finds no build)."""

    if not is_build_id(build_id):
        return False
    try:
        async with get_session_maker()() as session, session.begin():
            row = (
                await session.execute(
                    select(
                        DesignBuildModel.id,
                        DesignBuildModel.revises,
                        DesignBuildModel.share_on,
                        DesignBuildModel.signed_at,
                    )
                    .where(DesignBuildModel.id == build_id, DesignBuildModel.project_id == project_id)
                    .with_for_update()
                )
            ).first()
            if row is None or (pruning and _kept(row)):
                return False
            reparent: dict[str, Any] = {"revises": row.revises}
            if row.revises is None:
                reparent["changes"] = null()
            await session.execute(
                update(DesignBuildModel)
                .where(DesignBuildModel.project_id == project_id, DesignBuildModel.revises == build_id)
                .values(**reparent)
            )
            await session.execute(
                delete(DesignBuildModel).where(
                    DesignBuildModel.id == build_id, DesignBuildModel.project_id == project_id
                )
            )
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not delete the build") from exc
    folder = root() / build_id
    remove_folder(folder)
    return True


# -- retention and the pool (``server.limits``) ----------------------------------------


def _kept(build: Any) -> bool:
    """Whether retention never drops this build: it is signed, or its share link is on."""

    return build.signed_at is not None or build.share_on


async def prunable_rows(project_id: UUID) -> list[PrunableRow]:
    """Every build of the project as scalar columns for retention pruning, newest first
    (never reads ``manifest``)."""

    try:
        async with get_session_maker()() as session:
            rows = (
                await session.execute(
                    select(
                        DesignBuildModel.id,
                        DesignBuildModel.revises,
                        DesignBuildModel.published_at,
                        DesignBuildModel.share_on,
                        DesignBuildModel.signed_at,
                    )
                    .where(DesignBuildModel.project_id == project_id)
                    .order_by(DesignBuildModel.published_at.desc(), DesignBuildModel.id.desc())
                )
            ).all()
            return [
                PrunableRow(
                    id=r.id,
                    revises=r.revises,
                    published_at=r.published_at,
                    share_on=r.share_on,
                    signed_at=r.signed_at,
                )
                for r in rows
            ]
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not read the builds") from exc


def prunable(
    existing: Sequence[_PrunableT],
    keep: int,
    *,
    active_chain: set[str] | None = None,
    keep_id: str | None = None,
) -> list[_PrunableT]:
    """The builds one more publish pushes out: oldest first, never a signed or a shared one,
    deprioritizing builds in ``active_chain`` and never selecting ``keep_id``.

    ``existing`` is the project's builds newest first, before the publish. A signed build is not
    counted, so signing never costs the project one of its newest ``keep``. With the new
    build the project would hold one more; while it holds more than ``keep`` the oldest
    build whose share link is off goes (candidates outside ``active_chain`` before those
    inside it). A build with its share link on stays (someone was sent its address), so a
    project whose old builds are all shared keeps more than ``keep``. The new build itself
    is never among them.
    """

    counted = [b for b in existing if b.signed_at is None]
    excess = len(counted) + 1 - max(1, keep)
    if excess <= 0:
        return []
    candidates = [b for b in reversed(counted) if not _kept(b) and b.id != keep_id]
    if not active_chain:
        return candidates[:excess]
    outside = [b for b in candidates if b.id not in active_chain]
    inside = [b for b in candidates if b.id in active_chain]
    return (outside + inside)[:excess]


async def pool_bytes() -> int:
    """The unpacked bytes of every build of every org (the design pool)."""

    try:
        async with get_session_maker()() as session:
            total = await session.scalar(
                select(func.coalesce(func.sum(DesignBuildModel.size_bytes), 0))
            )
            return int(total or 0)
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not measure the builds") from exc


async def prune(project_id: UUID, builds: Sequence[BuildRecord | PrunableRow]) -> list[str]:
    """Delete these builds of the project, rows then files; the ids actually removed. One signed or
    shared since they were chosen stays (``delete_build``).

    Best-effort per build: one that cannot be deleted is logged and left for the next
    publish, never failing the publish that already stored its own build."""

    removed: list[str] = []
    for build in builds:
        try:
            if await delete_build(project_id, build.id, pruning=True):
                removed.append(build.id)
        except DesignStoreError:
            logger.warning("design: could not prune build %s", build.id, exc_info=True)
    return removed


async def set_share(project_id: UUID, build_id: str, on: bool) -> BuildRecord | None:
    """Turn the share link on (a new token every time) or off (the token dropped).

    A link that was turned off never opens again, even after sharing is turned back
    on: each turn-on mints a new link. The caller refuses a private build first.
    """

    values: dict[str, Any] = {"share_on": True, "share_token": new_share_token()} if on else {
        "share_on": False,
        "share_token": None,
    }
    try:
        async with get_session_maker()() as session, session.begin():
            row = await session.scalar(
                update(DesignBuildModel)
                .where(
                    DesignBuildModel.id == build_id,
                    DesignBuildModel.project_id == project_id,
                    DesignBuildModel.private.is_(False),
                )
                .values(**values)
                .returning(DesignBuildModel)
            )
            return _record(row) if row is not None else None
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not change the share link") from exc


# -- the design origin's reads ------------------------------------------------------------


async def _served(where) -> ServedBuild | None:
    try:
        async with get_session_maker()() as session:
            row = (
                await session.execute(
                    select(DesignBuildModel, ProjectModel.tenant_id)
                    .join(ProjectModel, ProjectModel.id == DesignBuildModel.project_id)
                    .where(where)
                )
            ).first()
            if row is None:
                return None
            return ServedBuild(build=_record(row[0]), tenant_id=row[1])
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not read the build") from exc


async def served(build_id: str) -> ServedBuild | None:
    """The build and its project's org, by id alone, or ``None`` when it is gone."""

    if not is_build_id(build_id):
        return None
    return await _served(DesignBuildModel.id == build_id)


async def served_by_name(name: str) -> ServedBuild | None:
    """The build and its project's org, by its friendly name, or ``None`` when no build has it."""

    if not names.is_name(name):
        return None
    return await _served(DesignBuildModel.name == name)


# -- frame sessions -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FrameSession:
    """A frame session's build (with its org), its member and when it ends."""

    served: ServedBuild
    user_id: UUID
    expires_at: datetime

    def ended(self, now: datetime | None = None) -> bool:
        return self.expires_at <= (now or datetime.now(UTC))


async def open_frame_session(build_id: str, user_id: UUID) -> tuple[str, datetime]:
    """Mint a frame session for one build and one member: its id (never stored) and its end.

    Sessions that ended are swept here, so the table holds about a day of viewer opens.
    """

    sid = sessions.new_sid()
    now = datetime.now(UTC)
    ends = now + timedelta(seconds=sessions.TTL_S)
    try:
        async with get_session_maker()() as session, session.begin():
            await session.execute(
                delete(DesignFrameSessionModel).where(DesignFrameSessionModel.expires_at <= now)
            )
            session.add(
                DesignFrameSessionModel(
                    sid_hash=sessions.digest(sid), build_id=build_id, user_id=user_id, expires_at=ends
                )
            )
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not open a frame session") from exc
    return sid, ends


async def frame_session(sid: str) -> FrameSession | None:
    """The session by its id, with its build and the build's org, or ``None`` when unknown (or its build is gone)."""

    try:
        async with get_session_maker()() as session:
            row = (
                await session.execute(
                    select(DesignFrameSessionModel, DesignBuildModel, ProjectModel.tenant_id)
                    .join(DesignBuildModel, DesignBuildModel.id == DesignFrameSessionModel.build_id)
                    .join(ProjectModel, ProjectModel.id == DesignBuildModel.project_id)
                    .where(DesignFrameSessionModel.sid_hash == sessions.digest(sid))
                )
            ).first()
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not read the frame session") from exc
    if row is None:
        return None
    frame, build, tenant = row
    return FrameSession(
        served=ServedBuild(build=_record(build), tenant_id=tenant),
        user_id=frame.user_id,
        expires_at=frame.expires_at,
    )


async def is_member(tenant_id: UUID, user_id: UUID) -> bool:
    """Whether the user is an approved member of the org."""

    try:
        async with get_session_maker()() as session:
            found = await session.scalar(
                select(TenantMemberModel.id)
                .join(UserModel, UserModel.id == TenantMemberModel.user_id)
                .where(
                    TenantMemberModel.tenant_id == tenant_id,
                    TenantMemberModel.user_id == user_id,
                    UserModel.status == "approved",
                )
            )
            return found is not None
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not read the membership") from exc


async def member_email(tenant_id: UUID, user_id: UUID) -> str | None:
    """The user's address when they are an approved member of the org (``is_member``), else ``None``.

    The review frame's read names a member by it (``server.design.review.build_read``).
    """

    try:
        async with get_session_maker()() as session:
            return await session.scalar(
                select(UserModel.email)
                .join(TenantMemberModel, TenantMemberModel.user_id == UserModel.id)
                .where(
                    TenantMemberModel.tenant_id == tenant_id,
                    TenantMemberModel.user_id == user_id,
                    UserModel.status == "approved",
                )
            )
    except SQLAlchemyError as exc:
        raise DesignStoreError("could not read the membership") from exc
