"use client";

import { ActivityPanel } from "@/app/(app)/dashboard/activity-panel";
import { ProjectsPanel } from "@/app/(app)/dashboard/projects-panel";
import "@/app/(app)/dashboard/org-home.css";
import {
  activityLines,
  ORG_KEYS_HEAD_ID,
  projectRows,
  type CreateProjectResult,
  type ProjectsForm,
} from "@/app/(app)/dashboard/org-home-model";
import { Keys, Trend, Usage } from "@/sikstack/frame";
import { SendFeedback } from "@/sikstack/send-feedback";
import type { ShellOrg } from "@/sikstack/shell/model";
import { Grid, Stack } from "@/sikstack/ui";
import type { KbDashboard } from "@/lib/knowledge/types";

import { DASHBOARD_ONE, ORG_HOME_RECORDED, type OrgUsage } from "./answers";
import { designMint, designRevokeKey, CURRENT_ORG, CURRENT_ORG_OWNED, ME, OTHER_ORGS, SAME_NAME_ORG } from "./org-data";
import { OpenOrgMenu, OrgFrame } from "./org-screens";
import { ORG_HOME_STATES, type OrgHomeState } from "./page-states";
import { NOW, RECORDING, TIME_ZONE } from "./recording";
import { DESIGN_FEEDBACK_LIMIT } from "./send-feedback-actions";
import { StatePage } from "./states";

/**
 * Org home (`/dashboard`): production's page (`src/app/(app)/dashboard/page.tsx`) drawn on production's components
 * in its order: the read-out, then the Projects panel. The org switcher's states (its signed design) are drawn over
 * it, the top bar's org menu open. Data: `answers.ts` (the usage answers, the dashboard), recorded but where it says
 * made.
 */

const FORMAT = { timeZone: TIME_ZONE, now: NOW };
const ORG_NAME = RECORDING.shell.org.name;
/** The account's id as the Keys list reads it (made: no org key is listed, so it marks none). */
const VIEWER = "00000000-0000-4000-8000-0000000000b1";
/** The org's keys: `GET /app/credentials` answered none for the recorded org (`data/sample/org-home.json`). */
const ORG_KEYS: [] = [];

interface OrgHomeSetup {
  usage: OrgUsage;
  dashboard: KbDashboard;
  orgs: ShellOrg[];
  owner: boolean;
  menu: boolean;
  form?: ProjectsForm;
}

function setup(state: OrgHomeState): OrgHomeSetup {
  const base: OrgHomeSetup = {
    usage: ORG_HOME_RECORDED.usage.one,
    dashboard: DASHBOARD_ONE,
    orgs: [CURRENT_ORG],
    owner: true,
    menu: false,
  };
  switch (state) {
    case "owner":
      return base;
    case "many":
      return { ...base, usage: ORG_HOME_RECORDED.usage.ten, dashboard: ORG_HOME_RECORDED.dashboard };
    case "member":
      return { ...base, owner: false };
    case "several":
      return { ...base, orgs: [CURRENT_ORG, ...OTHER_ORGS], menu: true };
    // The account's own org and one it joined, both named as the recording's org.
    case "same-name":
      return { ...base, orgs: [CURRENT_ORG_OWNED, SAME_NAME_ORG, OTHER_ORGS[0]], menu: true };
    case "one":
      return { ...base, menu: true };
  }
}

/** The design's create: made, it always succeeds. */
const designCreateProject = (name: string): Promise<CreateProjectResult> =>
  new Promise((resolve) => setTimeout(() => resolve({ ok: true, name: name.trim() }), 600));

function OrgHome({ s }: { s: OrgHomeSetup }) {
  const { usage, dashboard } = s;
  const series = usage.daily_counts.map((day) => day.searches);
  const lastDay = usage.daily_counts.at(-1)?.day ?? "";
  // The documents the org holds now: production reads `GET /app/documents`' `total`, the same count as the
  // projects' `active_documents` together (`server/dashboard_api.py`).
  const held = dashboard.projects.reduce((n, p) => n + (p.active_documents ?? 0), 0);
  return (
    <div className="column">
      <header className="page-top">
        <div className="page-head">
          <div className="page-title">
            <h1>{ORG_NAME}</h1>
          </div>
          <SendFeedback context="account" limit={DESIGN_FEEDBACK_LIMIT} account={ME} triggerClassName="btn" />
        </div>
      </header>
      <Usage
        figures={{
          docs30: usage.totals.documents_created,
          searches30: usage.totals.searches,
          deleted30: usage.totals.documents_deleted,
          docs: held,
        }}
      />
      <ProjectsPanel rows={projectRows(dashboard.projects, FORMAT)} create={designCreateProject} initial={s.form} />
      <Grid className="orghome-pair">
        <Stack gap={5}>
          <Trend series={series} lastDay={lastDay} format={FORMAT} />
        </Stack>
        <ActivityPanel lines={activityLines(dashboard.activity, ORG_KEYS, FORMAT)} />
      </Grid>
      <Keys
        scope="org"
        subject={ORG_NAME}
        rows={ORG_KEYS}
        mint={designMint}
        revoke={designRevokeKey}
        format={FORMAT}
        headId={ORG_KEYS_HEAD_ID}
        readOnly={!s.owner}
        viewer={VIEWER}
      />
    </div>
  );
}

export function OrgHomeRoute() {
  return (
    <StatePage states={ORG_HOME_STATES}>
      {(state: OrgHomeState) => {
        const s = setup(state);
        return (
          <OrgFrame key={state} orgs={s.orgs}>
            {s.menu ? <OpenOrgMenu /> : null}
            <OrgHome s={s} />
          </OrgFrame>
        );
      }}
    </StatePage>
  );
}
