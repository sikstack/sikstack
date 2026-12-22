import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { WS_HEAD } from "@/content/workspace/frame";
import { requireIdentity } from "@/lib/auth-guards";
import { readWorkspace } from "@/lib/workspace/read";

import { agendaView } from "../agenda-view";

// The Agenda at its own address, `/projects/<id>/workspace/agenda` (P97-x6, decision D7): what the Workspace's
// Agenda tab opens whatever is in flight, since the Workspace's landing opens on the backlog while a phase runs.
// A project the org does not hold: Not found.
//
// The tab title is the static `Workspace` (`Workspace · sikstack`): a title from the read would cost a second one.
export const metadata: Metadata = { title: WS_HEAD.title };

export default async function AgendaPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  const { token } = await requireIdentity();
  const read = await readWorkspace(token, projectId);
  if (read.state === "not-found") notFound();
  return agendaView(projectId, read);
}
