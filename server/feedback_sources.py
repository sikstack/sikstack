"""Feedback sources: a project's workspace also reads other projects' feedback.

A workspace key is bound to one project (``api_auth.resolve_api_workspace``), and its
triage routes (``/api/feedback/{project}/triage``, the engine's ``agenda-feedback``) read
that project's feedback. A **feedback source** widens what one workspace reads, by the
org owner's act only: the workspace of project P also lists, files and dismisses the
feedback of project Q (table ``feedback_sources``, revision ``0025``).

- **Who adds or removes one**: an owner of the org that holds both P and Q, signed in
  (``/app/projects/{P}/feedback-sources``, a session's ``/app`` route; Project settings'
  Feedback sources panel). A member is a **403**; a P or Q that is missing or another
  org's is a **404** (``app_api._load_scoped_project``'s words, so nothing leaks); P
  itself is a **422**. No key reaches these routes (``require_user``: a key is a 401), so
  a workspace key never widens itself.
- **What a source gives**: the triage list of P's workspace holds P's untriaged feedback
  and every source's, newest first, each piece naming its project; get, file and dismiss
  take a piece of P or of a source, and any other is the same 404 as before. The
  workspace sync (``server.feedback.sync``) files a source's piece that P's agenda items
  name, as it does P's own, and then resolves and moves it. A source's piece can be named
  by two workspaces (Q may be linked to its own): only the workspace that filed it moves
  its row (``feedback_triage.agenda_project_id``), and the other's file or dismiss is a
  409.
- **Read-time check**: :func:`readable_projects` keeps only sources still in P's org, so a
  row can never reach across orgs, whatever wrote it.

Removing a source takes it out of the next list; a piece already filed on P's agenda
keeps its state (it is Q's record), and P's workspace no longer reads it, but P's sync
still closes it: its item done resolves it, its item gone returns it to Open.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from server.accounts.auth import AuthContext, require_owner, require_user
from server.accounts.service import get_accounts_service
from server.persistence.engine import get_session_maker
from server.persistence.models import FeedbackSourceModel, ProjectModel

router = APIRouter()


@dataclass(slots=True, frozen=True)
class ReadProject:
    """One project a workspace reads feedback from: its own (``source`` False) or a source."""

    id: UUID
    name: str
    source: bool
    added_at: datetime | None = None


async def readable_projects_in(session: AsyncSession, project_id: UUID) -> list[ReadProject]:
    """The projects ``project_id``'s workspace reads feedback from, in ``session``: the
    project itself first, then its sources by name, each still in the project's org. An
    unknown project reads nothing (an empty list)."""

    own = await session.get(ProjectModel, project_id)
    if own is None:
        return []
    source = aliased(ProjectModel)
    rows = (
        await session.execute(
            select(source.id, source.name, FeedbackSourceModel.created_at)
            .join(FeedbackSourceModel, FeedbackSourceModel.source_project_id == source.id)
            .where(
                FeedbackSourceModel.project_id == project_id,
                source.tenant_id == own.tenant_id,
                source.id != project_id,
            )
            .order_by(source.name, source.id)
        )
    ).all()
    return [ReadProject(id=own.id, name=own.name, source=False)] + [
        ReadProject(id=row.id, name=row.name, source=True, added_at=row.created_at) for row in rows
    ]


async def readable_projects(project_id: UUID) -> list[ReadProject]:
    """:func:`readable_projects_in` in its own session."""

    async with get_session_maker()() as session:
        return await readable_projects_in(session, project_id)


async def readable_ids_in(session: AsyncSession, project_id: UUID) -> tuple[UUID, ...]:
    """The ids of :func:`readable_projects_in`; the project alone when it has no source."""

    found = await readable_projects_in(session, project_id)
    return tuple(p.id for p in found) or (project_id,)


# --- the owner's routes (session only) ---------------------------------------------


class AddSourceInput(BaseModel):
    """``{project_id}``: the project whose feedback this project's workspace also reads."""

    project_id: UUID


def _project_not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="project not found")


async def _scoped(project_id: UUID, ctx: AuthContext):
    """``app_api._load_scoped_project``'s rule: a missing or another org's project is a 404."""

    project = await get_accounts_service().get_project(project_id)
    if project is None or project.tenant_id != ctx.tenant.id:
        raise _project_not_found()
    return project


def _serialize(found: ReadProject) -> dict[str, object]:
    return {
        "id": str(found.id),
        "name": found.name,
        "added_at": found.added_at.isoformat() if found.added_at else None,
    }


async def _sources(project_id: UUID) -> list[dict[str, object]]:
    return [_serialize(p) for p in await readable_projects(project_id) if p.source]


@router.get("/app/projects/{project_id}/feedback-sources")
async def list_feedback_sources(
    project_id: UUID, ctx: AuthContext = Depends(require_user)
) -> dict[str, object]:
    """The projects whose feedback this project's workspace also reads, by name. Any
    member of the org reads it; 404 for a missing or another org's project."""

    await _scoped(project_id, ctx)
    return {"sources": await _sources(project_id)}


@router.post("/app/projects/{project_id}/feedback-sources", status_code=201)
async def add_feedback_source(
    project_id: UUID, payload: AddSourceInput, ctx: AuthContext = Depends(require_user)
) -> dict[str, object]:
    """Add ``payload.project_id`` as a feedback source of this project (the org owner's
    act; adding one already there changes nothing). 404 for either project missing or
    another org's (first, so nothing leaks), 403 for a member, 422 for the project itself."""

    await _scoped(project_id, ctx)
    await _scoped(payload.project_id, ctx)
    await require_owner(ctx)
    if payload.project_id == project_id:
        raise HTTPException(
            status_code=422, detail="a project's workspace reads its own feedback already"
        )
    async with get_session_maker()() as session, session.begin():
        await session.execute(
            pg_insert(FeedbackSourceModel)
            .values(project_id=project_id, source_project_id=payload.project_id,
                    added_by=ctx.user.id)
            .on_conflict_do_nothing(index_elements=["project_id", "source_project_id"])
        )
    return {"sources": await _sources(project_id)}


@router.delete(
    "/app/projects/{project_id}/feedback-sources/{source_project_id}", status_code=204
)
async def remove_feedback_source(
    project_id: UUID, source_project_id: UUID, ctx: AuthContext = Depends(require_user)
) -> Response:
    """Remove a feedback source (the org owner's act): the workspace stops reading it at
    once. 404 for a project that is missing or another org's, or one that is not a
    source; 403 for a member."""

    await _scoped(project_id, ctx)
    await require_owner(ctx)
    async with get_session_maker()() as session, session.begin():
        gone = (
            await session.execute(
                delete(FeedbackSourceModel)
                .where(FeedbackSourceModel.project_id == project_id,
                       FeedbackSourceModel.source_project_id == source_project_id)
                .returning(FeedbackSourceModel.source_project_id)
            )
        ).first()
    if gone is None:
        raise HTTPException(status_code=404, detail="feedback source not found")
    return Response(status_code=204)
