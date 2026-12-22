"use client";

import { useSyncExternalStore } from "react";

import "@/app/(app)/projects/[projectId]/project-home.css";
import { feedbackCount, feedbackRows, libraryCount, workspacePart } from "@/app/(app)/projects/[projectId]/model";
import { ProjectHead } from "@/app/(app)/projects/[projectId]/project-head";
import { date } from "@/lib/format";
import { feedbackHref } from "@/lib/feedback/place";
import { projectLibraryHref } from "@/lib/reader-href";
import { Trend, Usage } from "@/sikstack/frame";
import { Grid } from "@/sikstack/ui";

import { FeedbackPanel, LibraryPanel, WorkspacePanel } from "@/app/(app)/projects/[projectId]/parts";
import { FEEDBACK } from "./answers";
import { PROJECT_HOME_STATES, type ProjectHomeState } from "./page-states";
import { LIBRARY_ROWS, LIBRARY_TOTAL, TREND, USAGE } from "./project-home-data";
import { NOW, RECORDING, TIME_ZONE } from "./recording";
import { Frame, useWorkspace } from "./screens";
import { StatePage } from "./states";

const FORMAT = { now: NOW, timeZone: TIME_ZONE };
const never = () => () => {};

/**
 * Project home (`src/app/(app)/projects/[projectId]/page.tsx`), drawn here for the first time (P89-v2.S1's design):
 * production's head, Library and Feedback panels, Usage and Trend, and its Workspace panel
 * (`parts.tsx`). Not linked, the panel holds the plugin's link command in the
 * Copy field; linked, the recording's workspace. The origin is the page's own, as production's is the request's.
 */
export function ProjectHomeRoute() {
  return (
    <StatePage states={PROJECT_HOME_STATES}>
      {(state: ProjectHomeState) => (
        <Frame>
          <ProjectHome state={state} />
        </Frame>
      )}
    </StatePage>
  );
}

function ProjectHome({ state }: { state: ProjectHomeState }) {
  const ws = useWorkspace();
  const shell = RECORDING.shell;
  const part =
    state === "linked" ? workspacePart({ state: "ready", value: ws }, ws.project) : ({ kind: "link" } as const);
  // the build has no origin: the command waits for the browser, so the build and the first paint agree
  const origin = useSyncExternalStore(never, () => window.location.origin, () => null);
  const records = Object.values(FEEDBACK).map((f) => f.record);
  return (
    <div className="column">
      <ProjectHead
        name={shell.project.name}
        org={shell.org.name}
        created={date(shell.project.created_at, FORMAT)}
        visibility={shell.project.visibility}
      />
      <WorkspacePanel part={part} origin={origin} projectId={ws.project} />
      <Grid min="26em">
        <LibraryPanel
          count={libraryCount(LIBRARY_TOTAL)}
          state={{ kind: "rows", rows: LIBRARY_ROWS, all: projectLibraryHref(ws.project) }}
          format={FORMAT}
        />
        <FeedbackPanel
          count={feedbackCount(records.length)}
          state={{ kind: "rows", rows: feedbackRows(records, ws.project, FORMAT), all: feedbackHref(ws.project) }}
        />
      </Grid>
      <div className="section">
        <Usage figures={USAGE} />
        <Trend series={TREND.series} lastDay={TREND.lastDay} format={FORMAT} />
      </div>
    </div>
  );
}
