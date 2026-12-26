/**
 * Every page's states, as plain data: the state widget draws them (`states.tsx`) and the build's front page
 * (`app/page.tsx`) and manifest (`lib/pages.ts`, `scripts/build.mjs`) list them. Kept out of the "use client"
 * screens so a server module reads the lists themselves, not client references. A new page's states go here.
 */

export interface StateDef<K extends string> {
  /** Its place in the review, a whole number from 1 (no two alike): a page opens on its first, then steps through them. */
  order: number;
  key: K;
  /** The preset's words on the widget. */
  label: string;
  /** Where production draws it (a file and line, or a component), shown as the preset's tooltip. */
  from: string;
  /** The state is the page's data (the store), not a view over it. */
  data?: boolean;
}

export interface PageStates<K extends string> {
  page: string;
  list: readonly StateDef<K>[];
}

/** `list` in the order its numbers give: the build's pages and each page's states. A number that is no whole number
 * from 1, or that two hold, stops the build here, as sikstack refuses it at a publish. */
export function inOrder<T extends { order: number }>(what: string, list: readonly T[]): readonly T[] {
  const taken = new Set<number>();
  for (const { order } of list) {
    if (!Number.isInteger(order) || order < 1) throw new Error(`${what}: order ${order} is not a whole number from 1`);
    if (taken.has(order)) throw new Error(`${what}: two hold order ${order}`);
    taken.add(order);
  }
  return [...list].sort((a, b) => a.order - b.order);
}

/** A page's states, typed by their keys, in their numbers' order; the first is the default. */
export function pageStates<const K extends string>(
  page: string,
  list: readonly StateDef<K>[],
): PageStates<K> {
  if (list.length === 0) throw new Error(`${page}: a page has at least one state`);
  return { page, list: inOrder(page, list) };
}

const WS = "src/app/(app)/projects/[projectId]/workspace";

/** The Agenda's states: every branch of its route (`page.tsx`, `loading.tsx`, `error.tsx`, `not-found.tsx`)
 * and the data shapes its parts draw. The data states put a data set from `answers.ts` in the store. */
export const AGENDA_STATES = pageStates("Agenda", [
  { order: 1, key: "recorded", label: "Recorded", from: `${WS}/page.tsx:75 (ready) · data/sample/recording.json`, data: true },
  { order: 2, key: "waiting", label: "Waiting for sync", from: "agenda-list.tsx:760 unplaced, WaitingBadge · data/sample/states/waiting.json", data: true },
  { order: 3, key: "web-waiting", label: "Note, feedback and accept waiting", from: "agenda/agenda-list.tsx Proposed, rows WaitingBadge · data/sample/states/web-waiting.json", data: true },
  { order: 4, key: "behind", label: "Synced long ago", from: "frame/sync-model.ts:44 behind (made: answers.ts)", data: true },
  { order: 5, key: "many", label: "Many items", from: `${WS}/page.tsx:75 (ready) · data/sample/states/many.json`, data: true },
  { order: 6, key: "empty", label: "Empty agenda", from: "agenda-list.tsx:853 emptyText · data/sample/states/empty.json", data: true },
  { order: 7, key: "unlinked", label: "Not linked", from: `${WS}/page.tsx:48 unlinked · data/sample/states/unlinked.json` },
  { order: 8, key: "never", label: "Never synced", from: `${WS}/page.tsx:48 never · data/sample/states/never.json` },
  { order: 9, key: "loading", label: "Loading", from: `${WS}/loading.tsx` },
  { order: 10, key: "failed", label: "Read failed", from: `${WS}/page.tsx:66 error` },
  { order: 11, key: "error", label: "Page error", from: `${WS}/error.tsx` },
  { order: 12, key: "not-found", label: "Not found", from: `${WS}/page.tsx:46 notFound() → not-found.tsx` },
]);
const ITEM = `${WS}/agenda/[item]`;

/** An agenda item's states: every branch of its route (`page.tsx`, `load.ts`, `loading.tsx`, `error.tsx`)
 * and the item in each state the store can give it. The data states set this item's own fields. */
export const ITEM_STATES = pageStates("Agenda item", [
  { order: 1, key: "open", label: "Open", from: "agenda-item/item-page.tsx (ready) · item.state open", data: true },
  { order: 2, key: "items", label: "Items done and dismissed", from: "agenda-item/thread.tsx items · entry.state done, dismissed (made: the agenda's first item done, its second dismissed)", data: true },
  { order: 3, key: "note-waiting", label: "Note waiting for sync", from: "agenda-item/thread.tsx WaitingBadge · entry.sync waiting (made: states/web-waiting.json's pending note, put on this item)", data: true },
  { order: 4, key: "waiting", label: "Waiting for sync", from: "frame/waiting.tsx WaitingBadge · item.sync waiting (states/waiting.json)", data: true },
  { order: 5, key: "proposed", label: "Proposed", from: "agenda-item/model.ts headActions, head.tsx HeadMarks · item.state proposed (recorded: A8-sf, A9-hb; made on another item from A9-hb's proposed)", data: true },
  { order: 6, key: "solved", label: "Solved", from: "agenda-item/item-page.tsx (ready) · item.state solved, its outcome", data: true },
  { order: 7, key: "dropped", label: "Dropped", from: "agenda-item/item-page.tsx (ready) · item.state dropped, its reason", data: true },
  { order: 8, key: "loading", label: "Loading", from: `${ITEM}/loading.tsx` },
  { order: 9, key: "failed", label: "Read failed", from: `${ITEM}/page.tsx:67 · load.ts:66 error` },
  { order: 10, key: "error", label: "Page error", from: `${ITEM}/error.tsx` },
  { order: 11, key: "not-found", label: "Not found", from: `${ITEM}/page.tsx:98 · load.ts:67 (no such item)` },
  { order: 12, key: "project-not-found", label: "Project not found", from: `${ITEM}/page.tsx:65 notFound() → workspace/not-found.tsx` },
]);
const LIST = "src/sikstack/design/list.tsx";
const VIEW = "next/sikstack/design/viewer.tsx";

/** The Design list's states: grouped version chains with round titles and untitled fallback (`design-data.ts`). */
export const DESIGN_LIST_STATES = pageStates("Design", [
  { order: 1, key: "many", label: "Many rounds (grouped)", from: `${LIST} groupBuildChains, roundTitle, Version column · design-many.json + made P170-v1 titles/chains` },
  { order: 2, key: "one", label: "One round", from: `${LIST} single titled round · design-one.json + made title` },
  { order: 3, key: "shared", label: "A shared round", from: `${LIST} Shared, multi-version · design-shared.json + made title/chain` },
  { order: 4, key: "private", label: "A private round", from: `${LIST} Private · design-private.json + made titles` },
  { order: 5, key: "empty", label: "No builds yet", from: `${LIST} none · data/sample/states/design-empty.json` },
]);
/** The viewer's states: round titles, version switching, earlier-version banner, per-version changes, and untitled fallback. */
export const DESIGN_BUILD_STATES = pageStates("Design build", [
  { order: 1, key: "no-options", label: "No options", from: `${VIEW} pages · recording design.details (no manifest options)` },
  { order: 2, key: "options", label: "Options", from: `${VIEW} options side by side · recording design.details (manifest options)` },
  { order: 3, key: "shared", label: "Shared", from: `${VIEW} share on, Copy · recording design.details (share.on)` },
  { order: 4, key: "private", label: "Private", from: `${VIEW} one line · recording design.shareRefused (409)` },
  { order: 5, key: "round", label: "Round v3 (newest, changes)", from: `${VIEW} roundTitle, version switcher (v3/3), partitionPagesByChanges & partitionPageStatesByChanges · made ROUND_V3_CHANGES` },
  { order: 6, key: "round-all", label: "Round v3: all, not only changed", from: `${VIEW} the Shown control on All: the changed groups, then Unchanged · made ROUND_V3_CHANGES` },
  { order: 7, key: "round-versions", label: "Round v3: versions open", from: `${VIEW} design-ver-menu open · made ROUND_BUILD_VERSIONS` },
  { order: 8, key: "round-earlier", label: "Round v2 (earlier version)", from: `${VIEW} design-earlier banner with Open version 3, Changed in v2 · made ROUND_V2_CHANGES` },
  { order: 9, key: "round-v1", label: "Round v1 (single version)", from: `${VIEW} single version: no switcher, changes null (no diff noise) · made` },
  { order: 10, key: "round-full", label: "A round of 4 pages, 33 states", from: `${VIEW} renderPageRow, PageStates: each page and state numbered as the frame's bar counts it · made round-data.ts` },
  { order: 11, key: "round-signed", label: "Six versions, the third signed", from: `${VIEW} design-ver-menu, DesignBuildVersion.signed · made round-data.ts` },
  { order: 12, key: "whole", label: "A whole build, 23 pages", from: `${VIEW} roundPages null: every page, numbered · made wholeBuildDetail` },
  { order: 13, key: "long", label: "The longest names", from: `${VIEW} title, page and state at their longest · made round-data.ts` },
  { order: 14, key: "untitled", label: "Untitled legacy build", from: `${VIEW} roundTitle fallback Build 19ba502 (mono) · recording bnhcgusl` },
  { order: 15, key: "options-only", label: "A round of the options", from: `${VIEW} optionsOnly (roundPages []) · data/sample/states/design-options-round.json` },
  { order: 16, key: "gone", label: "Gone", from: `${VIEW} DesignBuildGone · recording design.gone (404)` },
]);

const FB = "src/sikstack/feedback";
const FB_AGENDA = "src/sikstack/feedback/agenda";
const FB_ROUTE = "src/app/(app)/projects/[projectId]/feedback/[feedbackId]";
// P91-v3.S3's design, applied: the list and the shared state module in S4, the item in S5; each `from` names production.
const NX_LIST = `${FB}/list/view.tsx`;
const NX_STATE = `${FB}/state`;
const FB_LIST_ROUTE = "src/app/(app)/feedback";

/**
 * The Feedback list (`/feedback`, the org's; a project's list is the same component): production's view on made
 * data (`feedback-list-data.ts`). Each state filter, the three empties, picking rows and acting on them, the two
 * confirms, a member's view, and the route's loading and failed branches.
 */
export const FEEDBACK_LIST_STATES = pageStates("Feedback list", [
  { order: 1, key: "open", label: "Open (default)", from: `${NX_LIST}:268 the head, :292 Open current · list/model.ts:80 · feedback-list-data.ts (made)` },
  { order: 2, key: "filed", label: "Filed", from: `${NX_LIST}:188 holds agenda, :371 the Agenda column (made)` },
  { order: 3, key: "resolved", label: "Resolved", from: `${NX_LIST}:371 the Agenda column (resolved by its agenda item; made)` },
  { order: 4, key: "dropped", label: "Dropped", from: `${NX_LIST}:380 the Reason column, a dash without one (made)` },
  { order: 5, key: "one", label: "One selected", from: `${NX_LIST}:342 is-selected, :302 the head's actions (52em), :496 the strip narrower` },
  { order: 6, key: "several", label: "Several selected", from: `${NX_LIST}:196 the count, :211 one act for all picked` },
  { order: 7, key: "resolving", label: "Resolving", from: `${NX_LIST}:211 Resolve acts at once, :196 the count says Resolving…` },
  { order: 8, key: "confirm-drop", label: "Drop, with a reason", from: `${NX_STATE}/confirm.tsx:77 one reason for the selection` },
  { order: 9, key: "confirm-delete", label: "Delete confirm (owner)", from: `${NX_STATE}/confirm.tsx:112 btn-danger · state/model.ts:47 owner only` },
  { order: 10, key: "member", label: "A member's view", from: `${NX_STATE}/model.ts:47 no Delete (POST /app/feedback/delete answers a member 403)` },
  { order: 11, key: "none", label: "No feedback yet", from: `${NX_LIST}:439 · list/model.ts:79 every count 0, no filter` },
  { order: 12, key: "state-empty", label: "None open", from: `${NX_LIST}:447 · list/model.ts:80 the org has feedback, none Open, no filter` },
  { order: 13, key: "no-match", label: "Search matches nothing", from: `${NX_LIST}:470 · list/model.ts:77 a search set; the counts show where it matches` },
  { order: 14, key: "loading", label: "Loading", from: `${FB_LIST_ROUTE}/loading.tsx · ${FB}/list/loading.tsx (the skeleton rows and counts)` },
  { order: 15, key: "failed", label: "Did not load", from: `${FB}/list/list.tsx failed · ${NX_LIST}:477` },
]);

/**
 * A piece of feedback not on the agenda yet (P61-e9; f3 of the recording): the add in each of its phases, its waiting
 * answer, the two not-offered answers (no workspace linked, no project), and the routes' branches.
 */
export const FEEDBACK_STATES = pageStates("Feedback item", [
  { order: 1, key: "offered", label: "Open, Add to agenda", from: `${FB}/item/body.tsx offered (linked, on no item) · ${FB_AGENDA}/control.tsx · recording f3, on no item`, data: true },
  { order: 2, key: "confirm-new", label: "Confirm: a new item", from: `${FB_AGENDA}/control.tsx:163 isOpen, :179 the choice (A new item)` },
  { order: 3, key: "confirm-existing", label: "Confirm: an existing item", from: `${FB_AGENDA}/control.tsx:179 the choice (A3-1z picked)` },
  { order: 4, key: "adding", label: "Adding", from: `${FB_AGENDA}/control.tsx:163 isLocked (Adding…)` },
  { order: 5, key: "waiting", label: "Added, waiting for sync", from: `${FB_AGENDA}/part.tsx:43, :87 · data/sample/states/web-waiting.json (f3 on A11-vz, waiting)`, data: true },
  { order: 6, key: "failed", label: "Add failed", from: `${FB_AGENDA}/control.tsx:174 failed notice` },
  { order: 7, key: "resolving", label: "Resolving", from: `${NX_STATE}/control.tsx:123 acts at once · line.tsx:60 busy word in place` },
  // P91-v3.S3's design: the state line and the state's actions (the next versions; the states are made).
  { order: 8, key: "resolved", label: "Resolved", from: `${NX_STATE}/line.tsx:28 the badge · ${FB}/item/item.tsx:64 the state slot (made)` },
  { order: 9, key: "confirm-drop", label: "Drop confirm", from: `${NX_STATE}/control.tsx:120 · confirm.tsx:77 Reason (optional)` },
  { order: 10, key: "dropped", label: "Dropped, with a reason", from: `${NX_STATE}/line.tsx:29 the reason · Reopen (made)` },
  { order: 11, key: "confirm-delete", label: "Delete confirm (owner)", from: `${NX_STATE}/confirm.tsx:46 its comments and files counted (one of each made)` },
  { order: 12, key: "member", label: "A member's view", from: `${NX_STATE}/model.ts:47 no Delete` },
  { order: 13, key: "no-workspace", label: "No workspace linked", from: `${FB}/item/body.tsx not offered · lib/feedback/agenda.ts canAdd: linked false` },
  { order: 14, key: "no-project", label: "No project", from: `${FB_AGENDA}/part.tsx:38 not offered, no project (made: no recorded feedback is in no project)` },
  { order: 15, key: "loading", label: "Loading", from: `${FB_ROUTE}/loading.tsx` },
  { order: 16, key: "error", label: "Page error", from: `${FB_ROUTE}/error.tsx` },
  { order: 17, key: "not-found", label: "Not found", from: `${FB_ROUTE}/not-found.tsx` },
]);

/** A piece of feedback already on the agenda (f1: a new item and A3-1z; f2: A3-1z): the part names each item. */
export const FEEDBACK_FILED_STATES = pageStates("Feedback item on the agenda", [
  { order: 1, key: "filed", label: "On the agenda", from: `${FB_AGENDA}/part.tsx:43 one row an item · recording.json feedback (GET /app/feedback/{id}/agenda)`, data: true },
  // P91-v3.S3's design (made states): Filed names its item; resolved by the workspace when the item is done.
  { order: 2, key: "resolved", label: "Resolved by its agenda item", from: `${NX_STATE}/line.tsx:29 the agenda kept · by agent:sikstack (made)` },
  { order: 3, key: "confirm-delete", label: "Delete confirm (owner)", from: `${NX_STATE}/confirm.tsx:46 · the agenda items stay` },
  { order: 4, key: "no-workspace", label: "No workspace linked", from: `${FB}/item/body.tsx not offered · lib/feedback/agenda.ts canAdd: linked false, sent() none` },
]);

// ── The org surfaces (P78-s2.S2's design): applied by P78-s2.S4, so each `from` names production's file
// and line (applied: `src/sikstack/shell/shell.tsx`, `src/sikstack/org/`). Their data is made (`org-data.ts`).
const SHELL_NEXT = "src/sikstack/shell/shell.tsx";
const ORG = "src/sikstack/org";

/** The org switcher's lines in production's Shell (P88-ms.S3's line for a shared name, applied by P88-ms.S4). */
const SHELL_P88 = SHELL_NEXT;

// ── Org home: a `from` names production's line that draws it, then the answer (`answers.ts`).
const HOME = "src/app/(app)/dashboard";

/**
 * Org home (`/dashboard`): an owner's view at one project and at ten, a member's view, and the org switcher's open
 * menu (the org switcher's signed states, drawn over org home since this design: the menu closed is `free`).
 */
export const ORG_HOME_STATES = pageStates("Org home", [
  { order: 1, key: "owner", label: "Owner, one project", from: `${HOME}/page.tsx Usage, ProjectsPanel · answers.ts ORG_HOME_RECORDED.usage.one (recorded), DASHBOARD_ONE (made)` },
  { order: 2, key: "many", label: "Owner, ten projects", from: `${HOME}/projects-panel.tsx the table past PROJECTS_CAP rows · ORG_HOME_RECORDED.usage.ten, .dashboard (recorded)` },
  { order: 3, key: "member", label: "A member's view", from: `${HOME}/page.tsx:98 owner false, :148 Keys readOnly` },
  { order: 4, key: "one", label: "Org menu: one org", from: `${SHELL_P88}:237 the menu for one org too, New org · recording shell.org` },
  { order: 5, key: "several", label: "Org menu: several orgs", from: `${SHELL_P88}:237 open === "org", :256 aria-current · org-data.ts OTHER_ORGS (made)` },
  { order: 6, key: "same-name", label: "Org menu: two orgs with the same name", from: `${SHELL_P88}:266 OrgLineText, :448 Owned by · src/sikstack/shell/model.ts:38 orgLine · org-data.ts SAME_NAME_ORG (made; production reads GET /auth/me owner_email)` },
]);
export type OrgHomeState = (typeof ORG_HOME_STATES.list)[number]["key"];

/** New org (`/orgs/new`). */
export const NEW_ORG_STATES = pageStates("New org", [
  { order: 1, key: "ready", label: "Ready", from: `${ORG}/new-org.tsx:100 phase ready` },
  { order: 2, key: "creating", label: "Creating", from: `${ORG}/new-org.tsx:138 busy, Creating…` },
  { order: 3, key: "empty", label: "No name", from: `${ORG}/new-org.tsx:61 phase empty (checkOrgName)` },
  { order: 4, key: "taken", label: "Name taken", from: `${ORG}/new-org.tsx:61 phase taken (the API's answer; made: org-data.ts designCreate)` },
  { order: 5, key: "failed", label: "Create failed", from: `${ORG}/new-org.tsx:101 the notice (no answer)` },
]);

// ── The settings pages (P88-ms.S3's design): applied by P88-ms.S4, so each `from` names production's file and line.
// Their data is made (`org-data.ts`, Settings). `/members` (P78-s2.S2's page) is a part of Org settings now; the
// invite form's phases (P78's Members states) are unchanged and not listed again.
const N = "src/sikstack";

/** Org settings (`/settings`): who is looking, the invites, the delete dialog's phases, the API's refusals. */
export const ORG_SETTINGS_STATES = pageStates("Org settings", [
  { order: 1, key: "fresh", label: "A fresh org: one member, Invite", from: `${N}/org/settings.tsx MembersView for every org, inviting for an owner · ${N}/org/members.tsx:424 Invite primary, :544 no invites · org-data.ts OWNER alone (made)` },
  { order: 2, key: "invite-team", label: "A team and pending invites", from: `${N}/org/settings.tsx:99 inviting · ${N}/org/members.tsx:424 Invite (default, invites pending), :521 the invites · MEMBERS_MANY, INVITES_MANY (made)` },
  { order: 3, key: "two-owners", label: "Owner with another owner", from: `${N}/org/model.ts:106 Step down, Leave on the account's row · org-data.ts MEMBERS_TWO_OWNERS, ORG_SLUG (made)` },
  { order: 4, key: "member", label: "A member's view", from: `${N}/org/settings.tsx:124 NameReadPanel, :129 UrlReadPanel, no Delete org · ${N}/org/members.tsx:386 no Invites` },
  { order: 5, key: "invite-open", label: "Invite form open", from: `${N}/org/members.tsx:441 the form (Email, Cancel, Send invite) · ${N}/org/members.tsx:189 Escape closes it · org-data.ts NEW_ADDRESS (made)` },
  { order: 6, key: "invite-unverified", label: "Invite refused: address not verified", from: `${N}/org/members.tsx:448 phase unverified, Resend link · POST /app/invites 403 unverified (made)` },
  { order: 7, key: "slug-typing", label: "Public URL: a slug off the rule, typed", from: `${N}/org/url-panel.tsx:86 the rule while typing · src/app/(app)/dashboard/org-home-model.ts:204 slugBreaksRule, :196 checkSlug` },
  { order: 8, key: "last-owner", label: "Step down refused: last owner", from: `${N}/org/members.tsx:89 stepDownLastOwner, the toast · POST /app/members/{id}/member 409 last_owner (made)` },
  { order: 9, key: "delete-empty", label: "Delete org: empty", from: `${N}/frame/delete-dialog.tsx:157 Delete off until the name matches` },
  { order: 10, key: "delete-wrong", label: "Delete org: name typed wrong", from: `${N}/frame/delete-dialog.tsx:84 typedNameWrong, :144 the field's error` },
  { order: 11, key: "delete-right", label: "Delete org: name typed right", from: `${N}/frame/delete-dialog.tsx:157 Delete ready (typedNameMatches)` },
  { order: 12, key: "deleting", label: "Deleting", from: `${N}/frame/delete-dialog.tsx:90 phase deleting, Deleting…, locked` },
  { order: 13, key: "delete-failed", label: "Delete failed", from: `${N}/frame/delete-dialog.tsx:105 the notice (no answer)` },
  { order: 14, key: "tenant-one", label: "Refused: the server's own org", from: `${N}/frame/delete-dialog.tsx:82 refused · DELETE /app/tenant 409 tenant_one (made)` },
]);

/** Project settings (`/projects/<id>/settings`): who is looking, the delete dialog's phases, the API's refusals. */
export const PROJECT_SETTINGS_STATES = pageStates("Project settings", [
  { order: 1, key: "owner", label: "Owner, one feedback source", from: `${N}/project/settings.tsx:110 Make public, :322 Keys, :334 Delete project, :206 Feedback sources' rows (the signed design), :264 Add · org-data.ts PROJECT_KEYS, PROJECT_SOURCES (made)` },
  { order: 2, key: "member", label: "A member's view", from: `${N}/project/settings.tsx:110 owner false: the badge alone, no Delete project · ${N}/project/settings.tsx:230 ownerOnly, :212 the sources read, no Remove` },
  // The signed settings design (applied): Feedback sources, each from `SourcesPanel`'s branches.
  { order: 3, key: "sources-none", label: "Feedback sources: none yet", from: `${N}/project/settings.tsx:203 the none line, no rows · org-data.ts (made)` },
  { order: 4, key: "sources-adding", label: "Feedback sources: adding", from: `${N}/project/settings.tsx:264 busy add, Adding…, the pick and every button wait` },
  { order: 5, key: "sources-removing", label: "Feedback sources: removing", from: `${N}/project/settings.tsx:217 busy remove, Removing…` },
  { order: 6, key: "sources-all", label: "Feedback sources: every project added", from: `${N}/project/settings.tsx:234 noOther · org-data.ts ORG_PROJECTS (made)` },
  { order: 7, key: "sources-failed", label: "Feedback sources: refused", from: `${N}/project/settings.tsx:195 failed, the danger notice · POST /app/projects/{id}/feedback-sources refused (made)` },
  { order: 8, key: "delete-empty", label: "Delete project: empty", from: `${N}/frame/delete-dialog.tsx:157 Delete off until the name matches` },
  { order: 9, key: "delete-wrong", label: "Delete project: name typed wrong", from: `${N}/frame/delete-dialog.tsx:84 typedNameWrong, :144 the field's error` },
  { order: 10, key: "delete-right", label: "Delete project: name typed right", from: `${N}/frame/delete-dialog.tsx:157 Delete ready (typedNameMatches)` },
  { order: 11, key: "deleting", label: "Deleting", from: `${N}/frame/delete-dialog.tsx:90 phase deleting, Deleting…, locked` },
  { order: 12, key: "delete-failed", label: "Delete failed", from: `${N}/frame/delete-dialog.tsx:105 the notice (no answer)` },
  { order: 13, key: "install-feedback", label: "Refused: install feedback", from: `${N}/frame/delete-dialog.tsx:82 refused · DELETE /app/projects/{id} 409 install_feedback (made)` },
  { order: 14, key: "tracked-path", label: "Refused: a site folder's name", from: `${N}/frame/delete-dialog.tsx:82 refused · DELETE /app/projects/{id} 409 tracked_path (made)` },
]);

/** The invite link (`/invite?code=…`), in the sign-in frame. */
export const INVITE_STATES = pageStates("Invite", [
  { order: 1, key: "out", label: "Signed out", from: `${ORG}/invite.tsx:102 phase out, the sign-in pair` },
  { order: 2, key: "ready", label: "Signed in, invited address", from: `${ORG}/invite.tsx:148 phase ready, Join` },
  { order: 3, key: "joining", label: "Joining", from: `${ORG}/invite.tsx:148 phase joining, Joining…` },
  { order: 4, key: "other", label: "Another account", from: `${ORG}/invite.tsx:163 phase other (model.ts invitePhase)` },
  { order: 5, key: "member", label: "Already a member", from: `${ORG}/invite.tsx:181 phase member` },
  { order: 6, key: "expired", label: "Expired, revoked or used", from: `${ORG}/invite.tsx:193 phase expired (one state for the three)` },
  { order: 7, key: "failed", label: "Join failed", from: `${ORG}/invite.tsx:95 phase failed, the notice` },
]);

// ── The landing (P87's design, applied: the "sik" mark in its header and the open-source section): production's
// route branches, drawn by production's `Landing` and its header.
const MKT = "src/app/(marketing)/landing-page.tsx";
const LP = "src/sikstack/landing/landing.tsx";
const LP_HEAD = "src/sikstack/landing/header.tsx";

/** The landing (`/`): who reads it, and whether the server holds the feedback control's key. */
export const LANDING_STATES = pageStates("Landing", [
  { order: 1, key: "signed-out", label: "Signed out", from: `${MKT} signedIn false, feedback.configured true (as on sikstack.com) · ${LP} Create account, Sign in; Send feedback under Contribute and in the footer · ${LP_HEAD} Sign in, Create account` },
  { order: 2, key: "signed-in", label: "Signed in", from: `${MKT} optionalIdentity, signedIn true · ${LP} Open dashboard · ${LP_HEAD} Dashboard` },
  { order: 3, key: "menu-open", label: "Phone menu open", from: `${LP_HEAD} open, the Menu's links; under 56em only` },
  { order: 4, key: "korean", label: "Korean (/ko)", from: `src/app/(marketing)/ko/page.tsx landingPage(LANDING_KO) · ${LP} copy; signed out` },
  { order: 5, key: "no-feedback-key", label: "No feedback key", from: `${MKT} feedback.configured false · ${LP} Contribute's three links, the footer's links alone` },
]);
export type LandingState = (typeof LANDING_STATES.list)[number]["key"];

// ── The connect page (P89-v2.S1's design, applied): production's `ConnectColumn` (CX below) on its model and words.
// Each `from` names the column's branch; every view is made (`answers.ts` CONNECT_VIEWS).
const CX = "src/app/(auth)/connect/connect-column.tsx";

/** The connect page (`/connect?code=…`): Decisions 9's fixed set, in the sign-in frame. */
export const CONNECT_STATES = pageStates("Connect", [
  { order: 1, key: "out", label: "Signed out", from: `${CX}:202 signedOut, no project named; phase out, the sign-in pair (made)` },
  { order: 2, key: "ready", label: "Ready, with an address", from: `${CX}:173 target: the project and its org, Connect; phase ready (made)` },
  { order: 3, key: "new", label: "Ready, picking: new project", from: `${CX}:233 the pick, :271 New project's name (the folder's free name) · model.ts firstPick; an install with no email, ${CX}:221 (made)` },
  { order: 4, key: "picking", label: "Ready, picking: a project", from: `${CX}:258 the org's projects, each synced or not; the org radios (made)` },
  { order: 5, key: "picking-synced", label: "Ready, picking: a synced project", from: `${CX}:175 does.join, the workspace synced there (made)` },
  { order: 6, key: "connecting", label: "Connecting", from: `${CX}:314 data-busy, Connecting… (made)` },
  { order: 7, key: "connected", label: "Connected", from: `${CX}:375 connected (made)` },
  { order: 8, key: "design", label: "Design link, ready", from: `${CX}:164 kind design: designTitle, does.design (made)` },
  { order: 9, key: "connected-design", label: "Connected: design link", from: `${CX}:380 connectedDesign (made)` },
  { order: 10, key: "already", label: "Already connected", from: `${CX}:375; phase already (made)` },
  { order: 11, key: "other", label: "Another account: link", from: `${CX}:396 releaseCommand.link; phase other (made)` },
  { order: 12, key: "other-design", label: "Another account: design link", from: `${CX}:396 releaseCommand.design (made)` },
  { order: 13, key: "no-access", label: "No access to the project", from: `${CX}:405 phase no-access · model.ts phaseAfterConnect 404 (made)` },
  { order: 14, key: "waitlisted", label: "Still on the waitlist", from: `${CX}:360; waitlisted (made)` },
  { order: 15, key: "declined", label: "Not connected", from: `${CX}:394; phase declined (made)` },
  { order: 16, key: "expired", label: "Code no longer works", from: `${CX}:420; phase expired (made)` },
  { order: 17, key: "error", label: "Connect failed", from: `${CX}:194 the notice; phase error (made)` },
]);
export type ConnectState = (typeof CONNECT_STATES.list)[number]["key"];

const PH = "src/app/(app)/projects/[projectId]";

/** Project home (`/projects/<id>`), P89-v2.S1 applied: the Workspace panel not linked (the design's subject), and linked. */
export const PROJECT_HOME_STATES = pageStates("Project home", [
  { order: 1, key: "linked", label: "Linked", from: `${PH}/parts.tsx:84 kind phases · ${PH}/model.ts:191 · data/sample/recording.json workspace` },
  { order: 2, key: "unlinked", label: "Not linked", from: `${PH}/parts.tsx:147 kind link: the sentence, the link command's Copy field · ${PH}/model.ts:190 read not ready · data/sample/states/unlinked.json` },
]);
export type ProjectHomeState = (typeof PROJECT_HOME_STATES.list)[number]["key"];

// ── The account page (its signed design, applied): production's `src/app/(app)/account/`. ────────────────────────
const AC = "src/app/(app)/account";

/** Account (`/account`): Sign-in at rest and in each phase of its form, the account menu, the delete dialog's phases. */
export const ACCOUNT_STATES = pageStates("Account", [
  { order: 1, key: "rest", label: "At rest", from: `${AC}/account-view.tsx:38 Sign-in, :39 Delete account · ${AC}/password-panel.tsx:125 Change password in Sign-in's head` },
  { order: 2, key: "account-menu", label: "Account menu open", from: `src/sikstack/shell/shell.tsx:376 open account: the address, Account (current), Sign out` },
  { order: 3, key: "change", label: "Change password open", from: `${AC}/password-panel.tsx:135 the form, :78 Escape closes it` },
  { order: 4, key: "saving", label: "Saving", from: `${AC}/password-panel.tsx:202 busy, Saving… at Save's width` },
  { order: 5, key: "changed", label: "Changed", from: `${AC}/password-panel.tsx:101 the toast, the panel at rest` },
  { order: 6, key: "current-wrong", label: "Current password not right", from: `${AC}/password-panel.tsx:167 phase current (empty, or the API's current refusal)` },
  { order: 7, key: "short", label: "New password too short", from: `${AC}/password-panel.tsx:191 phase short` },
  { order: 8, key: "limited", label: "Too many attempts", from: `${AC}/password-panel.tsx:68 the notice, limited` },
  { order: 9, key: "failed", label: "Change failed", from: `${AC}/password-panel.tsx:68 the notice, failed (no answer)` },
  { order: 10, key: "delete-open", label: "Delete: empty", from: `${AC}/delete-panel.tsx:61 Delete, :169 the dialog, Delete off until the email matches and a password is given` },
  { order: 11, key: "delete-email-wrong", label: "Delete: email typed wrong", from: `${AC}/delete-panel.tsx:130 wrongEmail, :198 the field's error` },
  { order: 12, key: "delete-password", label: "Delete: password not right", from: `${AC}/delete-panel.tsx:131 phase password, :223 the field's error (403 password)` },
  { order: 13, key: "deleting", label: "Deleting", from: `${AC}/delete-panel.tsx:237 busy, Deleting… at its width, the fields and Cancel wait` },
  { order: 14, key: "only-owner", label: "Refused: only owner of a shared org", from: `${AC}/delete-panel.tsx:84 noticeFor only_owner, Delete stays off (409 only_owner)` },
  { order: 15, key: "delete-failed", label: "Delete failed", from: `${AC}/delete-panel.tsx:84 noticeFor failed (503 failed: nothing changed)` },
  { order: 16, key: "unconfirmed", label: "Delete unconfirmed", from: `${AC}/delete-panel.tsx:84 noticeFor unconfirmed (no answer: the delete may have run on)` },
]);

// ── The Backlog (the signed design of its Tasks panel) ─────────────────────────────────────────────────────────────
const BL = "src/sikstack/workspace/backlog";

/** The Backlog (`/projects/<id>/workspace/backlog`): the Tasks panel with every kind of task, its words open, and none. */
export const BACKLOG_STATES = pageStates("Backlog", [
  { order: 1, key: "tasks", label: "Tasks: open, dropped, done", from: `${BL}/parts.tsx:336 BacklogTasks, :273 a row on the phase row's columns (Open; Dropped, Became P1; Done, platform#49 linked, vocky#7 text) · answers.ts BACKLOG_WORKSPACES.tasks (made from the verify run's engine records)` },
  { order: 2, key: "ask-open", label: "A Korean task's words open", from: `${BL}/parts.tsx:326 The ask, a native disclosure across the row, under the state · T2-mx's words as written` },
  { order: 3, key: "no-tasks", label: "No task yet", from: `${BL}/parts.tsx:386 no Tasks panel (the read has none) · ${BL}/model.ts:152` },
]);

/**
 * The design review frame (production's `src/sikstack/design/review-frame.tsx`, served by the design host at
 * `/_review/` through `web/review`; each state names that component and the data it draws). The round
 * is the recorded one (`data/sample/states/design-round.json`), over this build's own pages (`lib/pages.ts`); the
 * notes and pins are made (`answers.ts` REVIEW_FEEDBACK). The states control is one dropdown (:1071), its menu the
 * Shell's `.menu` (:1090).
 */
/** The review frame's own entry: the frame never lists itself among the pages it frames. */
export const FRAME_ENTRY = "/frame/";
const RF = "next/sikstack/design/review-frame.tsx";
const RM = "next/sikstack/design/review-model.ts";
export const REVIEW_FRAME_STATES = pageStates("Review frame", [
  { order: 1, key: "states", label: "A page with states", from: `${RF} round title in bar + states dropdown closed · manifest pages[].states, a round's build, shared` },
  // The page laid out at a tablet's and a phone's width, in the same window (`next/`).
  { order: 2, key: "tablet", label: "At a tablet's width", from: `${RF} .rf-stage data-device, 768 px` },
  { order: 3, key: "phone", label: "At a phone's width", from: `${RF} .rf-stage data-device, 375 px; a page longer than the window` },
  { order: 4, key: "phone-dialog", label: "At a phone's width: a dialog open", from: `${RF} .rf-stage data-device · the framed page's own dialog` },
  { order: 5, key: "phone-pins", label: "At a phone's width: notes and their pins", from: `${RF} .rf-pins on the page's box (made: answers.ts REVIEW_FEEDBACK)` },
  { order: 6, key: "phone-pinning", label: "At a phone's width: pinning", from: `${RF} Add a pin at 375 px (made)` },
  { order: 7, key: "full-states", label: "States: numbered, a page of 15", from: `${RF} stateItem: the number the bar shows once it is open (made: round-data.ts)` },
  { order: 8, key: "full-pages", label: "Pages: numbered, a round of 4", from: `${RF} renderDrawerPage: the number the bar shows once it is open (made: round-data.ts)` },
  { order: 9, key: "states-open", label: "States: the list", from: `${RF} the states menu open, the Shell's .menu · the round's first page, 17 states` },
  { order: 10, key: "states-few", label: "States: a page with a few", from: `${RF} the states menu open · the round's second page, 7 states, on its Shared state` },
  { order: 11, key: "round-open", label: "States: the round's first, the list", from: `${RF} This round / Not in this round (v1 / no changes) · ${RM} stateTiers (made: answers.ts REVIEW_ROUND_STATES)` },
  { order: 12, key: "round-last", label: "States: the round's last", from: `${RF} the steps and the count go through the round's states, 4 / 4 (made)` },
  { order: 13, key: "round-out", label: "States: one not in the round", from: `${RF} the count's place says Not in this round (made)` },
  { order: 14, key: "round-out-open", label: "States: the list, on one not in the round", from: `${RF} the state on screen checked in Not in this round (made)` },
  // P170-v1: per-version changed vs unchanged discovery + titled bar + earlier strip + untitled fallback.
  { order: 15, key: "v3-changes-open", label: "v3: changed alone, the list", from: `${RF} Changed on (its start): the menu lists the changed states alone · ${RM} changedSteps (made)` },
  { order: 16, key: "v3-drawer", label: "v3: changed alone, the pages", from: `${RF} pages sheet with Changed on: the changed page alone · partitionPagesByChanges (made)` },
  { order: 17, key: "v3-all-open", label: "v3: all, the list", from: `${RF} All: 3-tier state dropdown (Changed in v3 → Unchanged in this round → Not in this round) + bar Changed cue · ${RM} stateTiers (made)` },
  { order: 18, key: "v3-all-drawer", label: "v3: all, the pages", from: `${RF} pages sheet on All: Changed in v3 (2 changed), then Unchanged · partitionPagesByChanges (made)` },
  { order: 19, key: "v3-unchanged-page", label: "v3: unchanged page states", from: `${RF} unchanged page in v3: All, though Changed was on; States · Unchanged in v3, no spurious split (made)` },
  { order: 20, key: "v-newest", label: "Versions: the newest of three", from: `${RF} titled bar, Version 3 / 3, Changed on, the steps through its changes (made: answers.ts REVIEW_VERSIONS)` },
  { order: 21, key: "v-list", label: "Versions: the list", from: `${RF} the versions menu with change summaries and notes counts (made)` },
  { order: 22, key: "v-signed", label: "Versions: six, the third signed", from: `${RF} the versions menu, ReviewVersion.signed (made: round-data.ts)` },
  { order: 23, key: "v-earlier-bar", label: "Versions: earlier (Feedback closed)", from: `${RF} earlier-version strip below bar with Open version 3, Feedback closed (made)` },
  { order: 24, key: "v-earlier", label: "Versions: an earlier one, its notes and pins", from: `${RF} Earlier on the control, earlier strip, Feedback read only (made)` },
  { order: 25, key: "v-earlier-hidden", label: "Versions: an earlier one, bar hidden", from: `${RF} Hide on an earlier version: the tab names it (made)` },
  { order: 26, key: "v-one", label: "Versions: only one (v1)", from: `${RF} no version control, titled bar, changes null (no diff noise) (made)` },
  { order: 27, key: "untitled", label: "Untitled legacy build", from: `${RF} fallback Build 54a2288 in mono when build has no title (made)` },
  { order: 28, key: "long", label: "The longest names, the states", from: `${RF} the title, a page and a state at their longest, English (made: round-data.ts)` },
  { order: 29, key: "long-pages", label: "The longest names, the pages", from: `${RF} the pages sheet, English and Korean (made: round-data.ts)` },
  { order: 30, key: "no-states", label: "A page with no states", from: `${RF} no states control · a build with no round, not shared` },
  { order: 31, key: "drawer", label: "Pages: this round (v1)", from: `${RF} the pages sheet with round title, changes null · manifest round (recorded)` },
  { order: 32, key: "all-pages", label: "Pages: a build with no round", from: `${RF} the pages sheet · roundPages null: every page` },
  { order: 33, key: "bar-hidden", label: "Bar hidden", from: `${RF} Hide: no bar, the tab on the design's top edge` },
  { order: 34, key: "bar-hidden-fb", label: "Bar hidden, a note being written", from: `${RF} Hide with Feedback open (made)` },
  { order: 35, key: "fb-empty", label: "Feedback: no notes yet", from: `${RF} Feedback, no note (made)` },
  { order: 36, key: "others", label: "Feedback: other reviewers' notes", from: `${RF} Feedback, notes and pins (made: answers.ts REVIEW_FEEDBACK)` },
  { order: 37, key: "pinning", label: "Feedback: pinning", from: `${RF} Add a pin: the target, a placed pin (made)` },
  { order: 38, key: "writing", label: "Feedback: writing a note", from: `${RF} the note, its @N and their pins (made)` },
  { order: 39, key: "name", label: "Feedback: a visitor gives a name", from: `${RF} Your name, a share-link visitor (made)` },
  { order: 40, key: "sent", label: "Feedback: note sent", from: `${RF} Sent, the note in the list (made)` },
  { order: 41, key: "away", label: "Not covered: a page the build lacks", from: `${RF} the notice, lacks · the rail's Library link (answers.ts REVIEW_AWAY)` },
  { order: 42, key: "away-round", label: "Not covered: a page outside the round", from: `${RF} the notice, round · the rail's Workspace link (answers.ts REVIEW_AWAY)` },
]);
export type ReviewFrameState = (typeof REVIEW_FRAME_STATES.list)[number]["key"];

// ── The Library's reader (P122's design: the text's type, measure, headings, tables and drawings) ──────────────────
const DOC = "src/app/(public)/documents/[id]";
const CH = "src/app/(public)/[org]/[project]/books/[book]/[chapter]";

/** A loose document in the reader (`/documents/<id>`, and its pretty address): who reads it, an earlier version, an
 * old html explainer's notice, and the route's loading screen. Not found and Error draw no text and are not listed. */
export const DOCUMENT_READER_STATES = pageStates("Document", [
  { order: 1, key: "member", label: "Member", from: `${DOC}/page.tsx:210 (a session) · components/reader/document-page.tsx:86 DocumentReader, ChapterBody` },
  { order: 2, key: "visitor", label: "Visitor", from: `src/app/(public)/[org]/[project]/[slug]/page.tsx:220 renderDocument (no session) · ${DOC}/page.tsx:243` },
  { order: 3, key: "older", label: "Older version", from: `${DOC}/page.tsx:214 loadOnce(v) · sikstack/reader/document/document-reader.tsx:321 older, :448 the bar's tag` },
  { order: 4, key: "legacy", label: "Old HTML document", from: "components/reader/document-page.tsx:44 legacy · legacy-notice.tsx:34 LegacyNotice" },
  { order: 5, key: "loading", label: "Loading", from: `${DOC}/loading.tsx · sikstack/reader/document/document-states.tsx:65 DocumentLoading` },
]);
export type DocumentReaderState = (typeof DOCUMENT_READER_STATES.list)[number]["key"];

/** A book's chapter in the reader, the second of three (Previous and Next both drawn): who reads it, an old html
 * chapter's notice, and the route's loading screen. */
export const CHAPTER_READER_STATES = pageStates("Chapter", [
  { order: 1, key: "member", label: "Member", from: `${CH}/page.tsx:185 ChapterReader, :194 ChapterBody (a session: progress, Mark as finished)` },
  { order: 2, key: "visitor", label: "Visitor", from: `${CH}/page.tsx:185 ChapterReader (no session: view.member false, Sign in to save)` },
  { order: 3, key: "legacy", label: "Old HTML chapter", from: `${CH}/page.tsx:158 legacy · components/reader/legacy-notice.tsx:34 LegacyNotice` },
  { order: 4, key: "loading", label: "Loading", from: `${CH}/loading.tsx · sikstack/reader/reader-states.tsx:96 ReaderLoading` },
]);
export type ChapterReaderState = (typeof CHAPTER_READER_STATES.list)[number]["key"];

// ── The phase page: production's phase parts ────────────────────
const SK_PHASE = "src/sikstack/workspace/phase";

/**
 * A phase (`/projects/<id>/workspace/phases/<phase>`): each branch's pull request (`${SK_PHASE}/parts.tsx` BranchFact
 * over `model.ts` pullRequestView). Every phase read is made (`answers.ts` PHASE_ANSWERS): the sample's recorded
 * workspace has no phase. The route's Loading, Not found and Error are unchanged and not listed.
 */
export const PHASE_STATES = pageStates("Phase", [
  { order: 1, key: "draft", label: "Pull request a draft", from: `${SK_PHASE}/parts.tsx BranchFact (made: #98 Draft)` },
  { order: 2, key: "opened", label: "Pull request opened", from: `${SK_PHASE}/parts.tsx BranchFact (made: #102 Open)` },
  { order: 3, key: "two-repos", label: "Two repos", from: `${SK_PHASE}/parts.tsx one BranchFact a branch (made: platform and vocky)` },
  { order: 4, key: "none", label: "Pull request not opened", from: `${SK_PHASE}/parts.tsx BranchFact (made: the phase mid-build)` },
]);
export type PhaseState = (typeof PHASE_STATES.list)[number]["key"];
