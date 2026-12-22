"use client";

import { ConnectColumn, type ConnectSend } from "@/app/(auth)/connect/connect-column";
import { CONNECT_VIEWS } from "./answers";
import { CONNECT_STATES, type ConnectState } from "./page-states";
import { StatePage } from "./states";

/**
 * The design's answer to Connect and Don't connect, in place of the BFF (`/api/auth/connect`): a short wait, then
 * 200, Connect answering the project it landed in (the address's or the picked one; a new project's id is made).
 */
const designSend: ConnectSend = async (action, body) => {
  await new Promise((done) => setTimeout(done, 700));
  if (action === "decline") return { status: 200 };
  const picked = CONNECT_VIEWS.new.view.account?.orgs
    .flatMap((o) => o.projects)
    .find((p) => p.id === body.project_id);
  const target = CONNECT_VIEWS.ready.view.target;
  if (body.new_name) return { status: 200, project: { id: "00000000-0000-4000-8000-0000000000e9", name: body.new_name } };
  if (picked) return { status: 200, project: { id: picked.id, name: picked.name } };
  return { status: 200, project: target ? { id: target.id, name: target.name } : undefined };
};

/** The connect page (P89-v2.S1's design): production's `ConnectColumn` in each state of Decisions 9, on made views. */
export function ConnectRoute() {
  return (
    <StatePage states={CONNECT_STATES}>
      {(state: ConnectState) => {
        const { view, pick } = CONNECT_VIEWS[state];
        return <ConnectColumn key={state} initial={view} pick={pick} send={designSend} />;
      }}
    </StatePage>
  );
}
