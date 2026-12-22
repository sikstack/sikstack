import { cookies, headers } from "next/headers";
import type { ReactElement } from "react";

import { PROJECT_HOME } from "@/content/project";
import {
  AgendaFailed,
  AgendaList,
  workspaceHrefs,
} from "@/sikstack/workspace/agenda";
import { NO_LINE, WsNav, wsSyncLine } from "@/sikstack/workspace/frame";
import { viewerTimeZone } from "@/lib/time-zone";
import type { WorkspaceRead } from "@/lib/workspace/read";

import { requestOrigin } from "../model";

// The Agenda (design job 02, `Agenda.dc.html`, frame.md F41), inside the Shell, in `.app-main > .column`: `WsNav`
// with the Agenda current, then the agenda's parts, from the Workspace's one read (`GET …/workspace`): its sync
// line, its phases (an item's state and end cell) and the agenda with its unplaced changes. Not linked or never
// synced: `WsNav` alone, its one panel. The read failed: the head stands and the part says it, with Try again
// (F49). Dates are in the viewer's zone.
//
// Drawn at the Agenda's own address (`…/workspace/agenda`) and at the Workspace's landing (`…/workspace`) when no
// phase is in flight (P97-x6, decision D7); each page makes the read (and answers Not found) itself.

/** The read as the page holds it: not-found is answered before this is drawn. */
type AgendaRead = Exclude<WorkspaceRead, { state: "not-found" }>;

/** The Agenda's page body: called, not rendered as a component, so the page stays one async render. */
export async function agendaView(
  projectId: string,
  read: AgendaRead,
): Promise<ReactElement> {
  const timeZone = viewerTimeZone(await cookies());
  const hrefs = workspaceHrefs(projectId);

  if (read.state === "unlinked" || read.state === "never") {
    const origin = requestOrigin(await headers());
    return (
      <div className="column">
        <WsNav
          current="agenda"
          line={wsSyncLine(read.head.sync, read.head.version, { timeZone })}
          hrefs={hrefs}
          command={
            origin
              ? PROJECT_HOME.workspace.run.command(origin, projectId)
              : null
          }
        />
      </div>
    );
  }

  if (read.state === "error") {
    return (
      <div className="column">
        <WsNav current="agenda" line={NO_LINE} hrefs={hrefs} />
        <AgendaFailed />
      </div>
    );
  }

  const ws = read.value;
  return (
    <div className="column">
      <WsNav
        current="agenda"
        line={wsSyncLine(ws.sync, ws.version, { timeZone })}
        hrefs={hrefs}
      />
      <AgendaList
        project={projectId}
        read={{ agenda: ws.agenda, unplaced: ws.unplaced, synced: ws.sync.at }}
        phases={ws.phases.map((p) => ({
          id: p.id,
          short: p.short,
          status: p.status,
        }))}
        timeZone={timeZone}
      />
    </div>
  );
}
