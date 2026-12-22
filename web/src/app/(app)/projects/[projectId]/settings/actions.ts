"use server";

import { revalidatePath } from "next/cache";
import { z } from "zod";

import { requireIdentity } from "@/lib/auth-guards";
import { addFeedbackSource, deleteProject, listFeedbackSources, removeFeedbackSource } from "@/lib/knowledge/app";
import type { DeleteResult } from "@/sikstack/frame/delete-dialog";
import type { SourcesResult } from "@/sikstack/project/settings";

import { deleteRefusal } from "../../../settings/refusal";

/**
 * Project settings' own write (P88-ms.S3's signed design), a SERVER ACTION in the project pages' pattern
 * (`../actions.ts`, whose visibility, mint and revoke actions the page uses as project home did): behind
 * `requireIdentity()` (outside the `try`), the token handed to the API, the answer mapped by STATUS and `reason`.
 *
 * `deleteProjectAction`: Delete project's confirm (`DELETE /app/projects/{id}` with the typed name). Deleted, the
 * layout is revalidated (the Shell's project picker loses it) and the page moves to org home (the dialog's
 * `onDeleted`, `project-settings.tsx`), so the confirm's answer reaches the page and its toast shows.
 */
export async function deleteProjectAction(projectId: string, typed: string): Promise<DeleteResult> {
  const id = z.uuid().safeParse(projectId);
  if (!id.success) return { ok: false, reason: "failed" };
  if (typeof typed !== "string" || typed.trim() === "") return { ok: false, reason: "name" };
  const { token } = await requireIdentity();
  try {
    await deleteProject(token, id.data, typed.trim());
  } catch (error) {
    return { ok: false, reason: deleteRefusal(error) };
  }
  revalidatePath("/", "layout");
  return { ok: true };
}

/**
 * Feedback sources' two writes (the org owner's; the API refuses a member's with a 403): add one of the org's other
 * projects as a source of this project's workspace, or remove one. Both ids are untrusted input, parsed as UUIDs; the
 * boundary is the API's (`server/feedback_sources.py`: 404 for another org's project, 403 for a member). The answer
 * is the sources as they are after the write (the API's own list), or `{ok: false}`; the page is revalidated.
 */
export async function addFeedbackSourceAction(projectId: string, sourceId: string): Promise<SourcesResult> {
  const ids = z.tuple([z.uuid(), z.uuid()]).safeParse([projectId, sourceId]);
  if (!ids.success) return { ok: false };
  const { token } = await requireIdentity();
  try {
    const sources = await addFeedbackSource(token, ids.data[0], ids.data[1]);
    revalidatePath("/projects/[projectId]/settings", "page");
    return { ok: true, sources: sources.map(({ id, name }) => ({ id, name })) };
  } catch {
    return { ok: false };
  }
}

export async function removeFeedbackSourceAction(projectId: string, sourceId: string): Promise<SourcesResult> {
  const ids = z.tuple([z.uuid(), z.uuid()]).safeParse([projectId, sourceId]);
  if (!ids.success) return { ok: false };
  const { token } = await requireIdentity();
  try {
    await removeFeedbackSource(token, ids.data[0], ids.data[1]);
    const sources = await listFeedbackSources(token, ids.data[0]);
    revalidatePath("/projects/[projectId]/settings", "page");
    return { ok: true, sources: sources.map(({ id, name }) => ({ id, name })) };
  } catch {
    return { ok: false };
  }
}
