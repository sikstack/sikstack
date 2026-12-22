import type { Metadata } from "next";
import { notFound, redirect } from "next/navigation";

import { WS_HEAD } from "@/content/workspace/frame";
import { requireIdentity } from "@/lib/auth-guards";
import { backlogHref } from "@/lib/workspace/address";
import { inFlight } from "@/lib/workspace/landing";
import { readWorkspace } from "@/lib/workspace/read";

import { agendaView } from "./agenda-view";

// The Workspace's landing, `/projects/<id>/workspace` (the project rail's Workspace entry; P97-x6, decision D7): a
// linked project with a phase in flight opens on the backlog, where Now names that phase and its slice and Waiting
// on operator comes first; any other opens on the Agenda, drawn here as before (F41). The Agenda keeps its own
// address, `…/workspace/agenda`, which the Workspace's tabs link. One read; a project the org does not hold: Not
// found.
//
// The backlog, not the phase's own page: it holds every stream's phase when two run, and what waits on the
// operator, where a phase's page holds one. `redirect` is Next.js's (`next/navigation`, a 307 when it answers before
// the page streams, else the client's navigation: https://nextjs.org/docs/app/api-reference/functions/redirect,
// read 2026-12-02, Next 16.3.8 pinned).
//
// The tab title is the static `Workspace` (`Workspace · sikstack`): a title from the read would cost a second one.
export const metadata: Metadata = { title: WS_HEAD.title };

export default async function WorkspaceLandingPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  const { token } = await requireIdentity();
  const read = await readWorkspace(token, projectId);
  if (read.state === "not-found") notFound();
  if (read.state === "ready" && inFlight(read.value))
    redirect(backlogHref(projectId));
  return agendaView(projectId, read);
}
