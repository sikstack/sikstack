"use client";

import { WS_PLACES } from "@/content/workspace/frame";
import { wsSyncLine, type WsBack } from "@/sikstack/workspace/frame";
import { agendaItemHref, sliceHref, wayBack } from "@/lib/workspace/address";
import { dates } from "@/lib/workspace/model";
import { PhaseView } from "@/sikstack/workspace/phase";

import { PHASE_ANSWERS } from "./answers";
import { PHASE_STATES, type PhaseState } from "./page-states";
import { NOW, PROJECT, RECORDING, TIME_ZONE } from "./recording";
import { Frame } from "./screens";
import { StatePage } from "./states";

/**
 * A phase (`/projects/<id>/workspace/phases/<phase>`), as production's route draws a ready read (`page.tsx`:
 * `PhaseView` with the way back to the Backlog, the sync line, the slices' links), on the made phase reads
 * (`answers.ts` PHASE_ANSWERS), one a state. The phase has no agenda item, so the route reads no Workspace.
 */
export function PhaseRoute() {
  const way = wayBack(PROJECT, { kind: "phase" }, null);
  const back: WsBack = { href: way.href, label: WS_PLACES.backlog };
  const ws = RECORDING.workspace;
  return (
    <StatePage states={PHASE_STATES}>
      {(state: PhaseState) => (
        <Frame>
          <PhaseView
            key={state}
            phase={PHASE_ANSWERS[state]}
            back={back}
            line={wsSyncLine(ws.sync, ws.version, { timeZone: TIME_ZONE, now: NOW })}
            item={null}
            links={{
              slice: (full) => sliceHref(PROJECT, full, way.list),
              item: (id) => agendaItemHref(PROJECT, id),
            }}
            dates={dates(TIME_ZONE, NOW)}
          />
        </Frame>
      )}
    </StatePage>
  );
}
