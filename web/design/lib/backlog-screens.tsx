"use client";

import { useEffect } from "react";

import { WsNav, wsSyncLine } from "@/sikstack/workspace/frame";
import { workspaceHrefs } from "@/sikstack/workspace/agenda";
import { backlogView } from "@/sikstack/workspace/backlog";
import { BacklogWaiting } from "@/sikstack/workspace/backlog/waiting";

// The backlog's parts as signed: a task's row on the phase row's columns.
import { BacklogNow, BacklogPhases } from "@/sikstack/workspace/backlog/parts";

import { BACKLOG_WORKSPACES } from "./answers";
import { BACKLOG_STATES } from "./page-states";
import { NOW, TIME_ZONE } from "./recording";
import { Frame } from "./screens";
import { StatePage } from "./states";

/**
 * The Backlog (`/projects/<id>/workspace/backlog`), as production's route draws a synced workspace (`page.tsx`: `WsNav`
 * with Backlog current, Waiting, Now, Phases, Tasks), on the made workspace (`answers.ts` BACKLOG_WORKSPACES).
 */
type BacklogState = (typeof BACKLOG_STATES.list)[number]["key"];

/** Opens the Korean task's words as a click on The ask would (a native disclosure keeps its own state). */
function OpenAsk({ id }: { id: string }) {
  useEffect(() => {
    const row = [...document.querySelectorAll<HTMLElement>(".backlog-tasks .ws-row")].find((r) =>
      r.textContent?.includes(id),
    );
    const words = row?.querySelector("details");
    if (words) words.open = true;
  }, [id]);
  return null;
}

export function BacklogRoute() {
  return (
    <StatePage states={BACKLOG_STATES}>
      {(state: BacklogState) => {
        const ws = BACKLOG_WORKSPACES[state === "no-tasks" ? "no-tasks" : "tasks"];
        const view = backlogView(ws, ws.project, 1);
        return (
          <Frame>
            {state === "ask-open" ? <OpenAsk id="T2-mx" /> : null}
            <div className="column" key={state}>
              <WsNav
                current="backlog"
                line={wsSyncLine(ws.sync, ws.version, { timeZone: TIME_ZONE, now: NOW })}
                hrefs={workspaceHrefs(ws.project)}
              />
              <BacklogWaiting items={view.waiting} />
              <BacklogNow now={view.now} />
              <BacklogPhases phases={view.phases} archived={view.archived} project={ws.project} tasks={view.tasks} />
            </div>
          </Frame>
        );
      }}
    </StatePage>
  );
}
