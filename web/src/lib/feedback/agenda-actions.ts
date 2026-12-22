"use server";

import { getSession } from "@/lib/session";
import { ApiError, sendJson } from "@/lib/knowledge/client";

import { sent, type AgendaItem } from "./agenda";
import { getFeedbackAgenda } from "./app";
import type { FeedbackAgenda, FeedbackFiled } from "./types";

/**
 * Add to agenda's one write (P61-e9): files a piece of feedback on its project's agenda, on a new item (`{}`: the
 * server mints its id and writes the add and the `feedback` entry) or on an item already there (`{item}`: the entry
 * alone), through `POST /app/feedback/{id}/agenda`; then answers every item the feedback is on now
 * (`GET …/agenda`), each waiting for the sync until the workspace takes it. A 409 (the same feedback twice on one
 * item, or a piece another project's workspace filed in the meantime) answers `{refused}`, the server's sentence (a
 * thrown message would not reach the client in production), with what the agenda read says now (P142-5b): the
 * items it is on (`items`), or the agenda that holds it (`held`, that project's name or id and the item), so the
 * page shows what a reload would without one; a failed read answers the sentence alone, which the confirm shows. Any
 * other failure throws, and the confirm reads its failed notice.
 *
 * NOTE: a `"use server"` module may export ONLY async functions.
 */
export async function fileAgendaItem(
  feedbackId: string,
  pick: { kind: "new" } | { kind: "item"; id: string },
): Promise<AgendaItem[] | Refused> {
  const token = await getSession();
  if (!token) throw new Error("signed out");
  const path = `/app/feedback/${encodeURIComponent(feedbackId)}/agenda`;
  const body =
    pick?.kind === "item" && typeof pick.id === "string"
      ? { item: pick.id }
      : {};
  try {
    await sendJson<FeedbackFiled>(path, "POST", body, { token });
  } catch (error) {
    if (error instanceof ApiError && error.status === 409 && error.detail)
      return refusedNow(token, feedbackId, error.detail);
    throw error;
  }
  const agenda = await getFeedbackAgenda(token, feedbackId);
  return sent({ project_id: agenda.project }, agenda);
}

/** A 409's answer: the server's sentence, with the items it is on or the agenda that holds it, read anew. */
type Refused = {
  refused: string;
  items?: AgendaItem[];
  held?: { project: string; agenda: string | null };
};

async function refusedNow(
  token: string,
  feedbackId: string,
  refused: string,
): Promise<Refused> {
  let agenda: FeedbackAgenda | undefined;
  try {
    agenda = await getFeedbackAgenda(token, feedbackId);
  } catch {
    return { refused };
  }
  if (!agenda) return { refused };
  const items = sent({ project_id: agenda.project }, agenda);
  if (items.length > 0) return { refused, items };
  const held = agenda.held;
  if (held)
    return {
      refused,
      held: {
        project: held.project.name || held.project.id,
        agenda: held.agenda,
      },
    };
  return { refused };
}
