import emptyRaw from "../data/sample/states/empty.json";
import manyRaw from "../data/sample/states/many.json";
import orgHomeRaw from "../data/sample/org-home.json";
import neverRaw from "../data/sample/states/never.json";
import unlinkedRaw from "../data/sample/states/unlinked.json";
import waitingRaw from "../data/sample/states/waiting.json";
import webWaitingRaw from "../data/sample/states/web-waiting.json";

import type { FeedbackAgendaItem } from "@/lib/feedback/types";
import type { KbDashboard, KbUsage } from "@/lib/knowledge/types";
import type {
  AgendaItem,
  Branch,
  Phase,
  Unplaced,
  Workspace,
  WorkspaceHead,
} from "@/lib/workspace/types";

import type {
  ConnectAccount,
  ConnectInstall,
  ConnectOrg,
  ConnectPick,
  ConnectTarget,
  ConnectView,
} from "@/lib/connect/model";

import { SHELL } from "@/content/app";
import { railFor } from "@/sikstack/shell/model";

import {
  pathKey,
  type ReviewAway,
  type ReviewNote,
  type ReviewPin,
  type ReviewViewer,
} from "@/sikstack/design/review-model";
import type { DesignChanges } from "@/sikstack/design/model";

import { ROUND_MANIFEST } from "./design-data";
import { mintPool } from "./ids";
import { NOW, PROJECT, RECORDING, type Recording } from "./recording";

/**
 * The answers the pages' state presets read (`screens.tsx`), beside the recording the store starts from.
 * Each file under `data/sample/states/` is the local API's own answer, taken by `design:record --state
 * <name>` from a sample project in that state:
 *
 * - `unlinked`: a project with no linked workspace; `never`: a workspace key that probed the head, no batch;
 * - `empty`: a linked, synced workspace with no agenda; `many`: 46 agendas (14 Proposed, 23 open, 9 ended; the
 *   recording's 14 stored Deferred, which the read now gives as Proposed);
 * - `waiting`: three web changes the engine has not taken yet (an add and two edits: rows marked waiting, their
 *   stored values shown);
 * - `web-waiting` (P61-e9): the recording's project after three web writes the engine has not taken yet: a note on
 *   A3-1z's thread (its entry last, waiting), the third piece of feedback filed on a new item (A11-vz, waiting) and
 *   an accept of A9-hb (the read keeps it Proposed, marked waiting, until the sync).
 *
 * The recording itself (P61-e9) holds three Proposed agendas (A8-sf, folded from an old job by `agent:fold`; A9-hb,
 * opened by `agent:claude-opus-5-5`; A4-jq, stored Deferred, which reads Proposed), A3-1z's items by agents and
 * people (each with its file, ref and state), and three pieces of feedback: f1 filed on a new agenda (A10-3n) and on
 * A3-1z, f2 on A3-1z, f3 on none.
 *
 * Two are made here, because no API answer holds them on demand: `behind` (a sync older than the server's 24
 * hours, which only time makes) and `waiting`'s one open change that no row carries (the engine applies the
 * inbox before any local change it syncs, so the race never shows on demand).
 */

/** A data set the store can hold: a workspace and each item as its own route answered it. */
export type DataSet = Pick<Recording, "workspace" | "items">;

/** An answer whose Workspace may be unlinked or never synced: only its head is read. */
interface HeadAnswer {
  workspace: { linked: boolean } & WorkspaceHead;
}

const asSet = (raw: unknown): DataSet => raw as DataSet;

/** The head of the unlinked and never-synced answers (`page.tsx` draws `WsNav` alone from it). */
export const HEADS: Record<"unlinked" | "never", WorkspaceHead> = {
  unlinked: headOf(unlinkedRaw as HeadAnswer),
  never: headOf(neverRaw as HeadAnswer),
};

function headOf(a: HeadAnswer): WorkspaceHead {
  return { version: a.workspace.version, sync: a.workspace.sync };
}

/** Made, not recorded: a sync three days before the recording's clock (the server says behind after 24 h). */
const BEHIND_AT = new Date(NOW - 3 * 86_400_000).toISOString().replace(/\.\d+Z$/, "Z");

/** Made, not recorded: one open change that no row carries, in the shape `GET …/workspace` lists it. */
const UNPLACED: Unplaced = {
  entry: "5d2c7a8e-3f41-4b6a-9c0d-7e2f1a4b8c63",
  kind: "propose",
  items: ["A6-r2"],
  fields: {},
  sync: "waiting",
  refused: null,
  created: (waitingRaw as DataSet).workspace.sync.at,
};

const waiting = asSet(waitingRaw);
const webWaiting = asSet(webWaitingRaw);

/** The data sets the Agenda's presets put in the store, by preset name. */
export const DATA_SETS = {
  recorded: { workspace: RECORDING.workspace, items: RECORDING.items },
  empty: asSet(emptyRaw),
  many: asSet(manyRaw),
  waiting: {
    ...waiting,
    workspace: { ...waiting.workspace, unplaced: [...waiting.workspace.unplaced, UNPLACED] },
  },
  behind: {
    workspace: {
      ...RECORDING.workspace,
      sync: { state: "behind", at: BEHIND_AT },
    } satisfies Workspace,
    items: RECORDING.items,
  },
  "web-waiting": webWaiting,
} satisfies Record<string, DataSet>;

export type DataName = keyof typeof DATA_SETS;

/**
 * Every item page the build makes: each item of every data set, and for each set the ids the store mints
 * for the first items added in the browser (`ids.ts`), so a click on any row the design can draw lands.
 */
export function itemPageIds(): string[] {
  const out = new Set<string>();
  for (const set of Object.values(DATA_SETS)) {
    const ids = set.workspace.agenda.map((a) => a.id);
    for (const id of [...ids, ...mintPool(ids)]) out.add(id);
  }
  return [...out];
}

// -- P61-e9: who writes, and the feedback on the agenda -----------------------------------------------------------

/**
 * The signed-in account as the server writes it on an entry (`person_author`): `person:<handle>`, the handle its
 * email's part before `@`. The design's account is the Shell's (`design@example.invalid`), so a note written in the
 * browser reads `design`; the recorded web notes are the local stack's test account's (`you`).
 */
export const ME = `person:${RECORDING.shell.email.split("@")[0]}`;

/** The recorded pieces of feedback, by sample id (`record.mjs --feedback`). */
export const FEEDBACK = RECORDING.feedback ?? {};

/**
 * The items a piece of feedback is on, as `GET /app/feedback/{id}/agenda` answers them (`feedback_items`): each
 * item whose thread holds an entry with `source: feedback:<id>`, in the Agenda's order. Read from the store's
 * workspace, so an add made in the browser shows; the recorded answers are checked against it below.
 */
export function feedbackItemsIn(
  agenda: readonly AgendaItem[],
  feedbackId: string,
): FeedbackAgendaItem[] {
  const source = `feedback:${feedbackId}`;
  return agenda
    .filter((a) => (a.entries ?? []).some((e) => e.source === source))
    .map((a) => ({
      id: a.id,
      title: a.title,
      lang: a.lang,
      state: a.state,
      sync: (a.sync ?? null) as FeedbackAgendaItem["sync"],
    }));
}

/** Each recorded answer, as the store's rows would give it: the recording's and `web-waiting`'s. */
function checkFeedback(set: DataSet & { feedback?: Recording["feedback"] }, name: string) {
  const rows = set.workspace.agenda.map((r) => ({ ...r, ...(set.items[r.id] ?? {}) }));
  for (const [id, { agenda }] of Object.entries(set.feedback ?? {})) {
    const derived = JSON.stringify(feedbackItemsIn(rows, id));
    if (derived !== JSON.stringify(agenda.items))
      throw new Error(`${name}: feedback ${id}'s recorded agenda is not what its entries say`);
  }
}
checkFeedback(RECORDING, "recording.json");
checkFeedback(webWaiting as DataSet & { feedback?: Recording["feedback"] }, "states/web-waiting.json");

/** Made from `web-waiting`'s answer: the note it holds waiting on A3-1z, put on any item for its Note waiting state. */
export const WAITING_NOTE: string =
  webWaiting.items["A3-1z"]?.entries?.find((e) => e.sync === "waiting")?.body ?? "";

// -- P89-v2.S1: the connect page (`/connect?code=…`) --------------------------------------------------------------

/**
 * Made, not recorded: the connect page's views, one a state (`CONNECT_STATES`). No API answers this design yet (the
 * org and project pick, the address's project, `no-access`, the design link's kind, an install with no email and
 * the repo folder are P89-v2's to build), so every view is made here, in the read's proposed shape
 * (`src/lib/connect/model.ts`). The org, the project behind the address and the account are the recording's Shell
 * (`Sample org`, `sample-product`, `design@example.invalid`); `docs-site`, the second org `Personal`, the install and
 * the code are made.
 */
const CODE = "M7RZ-5G5T";
const CONNECT_INSTALL: ConnectInstall = {
  id: "a3f9…71c2",
  version: "0.13.0",
  setUp: "Nov 18",
  email: "design@example.invalid",
  repo: RECORDING.shell.project.name,
};
/** A machine that linked without `/sikstack:setup` (Decisions 3): no email, so no Setup email row. */
const LINK_ONLY_INSTALL: ConnectInstall = { ...CONNECT_INSTALL, id: "5be0…c94d", setUp: "Nov 20", email: null };
const SYNCED_PROJECT = "00000000-0000-4000-8000-0000000000d5";
const CONNECT_ORGS: ConnectOrg[] = [
  {
    id: RECORDING.shell.org.id,
    name: RECORDING.shell.org.name,
    projects: [
      { id: SYNCED_PROJECT, name: "docs-site", synced: true },
      { id: RECORDING.workspace.project, name: RECORDING.shell.project.name, synced: false },
    ],
    // the folder's name is taken in this org: the free-name rule, as today's `_free_project_name`
    newName: `${RECORDING.shell.project.name}-2`,
  },
  { id: "00000000-0000-4000-8000-0000000000b2", name: "Personal", projects: [], newName: RECORDING.shell.project.name },
];
const CONNECT_ACCOUNT: ConnectAccount = { email: RECORDING.shell.email, orgs: CONNECT_ORGS };
const CONNECT_TARGET: ConnectTarget = {
  id: RECORDING.workspace.project,
  name: RECORDING.shell.project.name,
  org: RECORDING.shell.org.name,
};
const connectView = (over: Partial<ConnectView>): ConnectView => ({
  phase: "ready",
  kind: "link",
  code: CODE,
  install: CONNECT_INSTALL,
  account: CONNECT_ACCOUNT,
  target: CONNECT_TARGET,
  project: { id: null, name: "" },
  ...over,
});
const outcome = (phase: ConnectView["phase"], over: Partial<ConnectView> = {}) =>
  connectView({ phase, install: null, account: null, target: null, ...over });
const LINKED = { id: RECORDING.workspace.project, name: RECORDING.shell.project.name };
const PICKING = connectView({ install: LINK_ONLY_INSTALL, target: null });

/** Each connect state's view, and the pick it opens with when it picks (a new project otherwise). */
export const CONNECT_VIEWS: Record<string, { view: ConnectView; pick?: ConnectPick }> = {
  out: { view: connectView({ phase: "out", account: null, target: null }) },
  ready: { view: connectView({}) },
  new: { view: PICKING },
  picking: { view: PICKING, pick: { kind: "project", id: RECORDING.workspace.project } },
  "picking-synced": { view: PICKING, pick: { kind: "project", id: SYNCED_PROJECT } },
  connecting: { view: connectView({ phase: "connecting" }) },
  error: { view: connectView({ phase: "error" }) },
  design: { view: connectView({ kind: "design" }) },
  "no-access": { view: outcome("no-access", { account: CONNECT_ACCOUNT }) },
  already: { view: outcome("already", { project: LINKED }) },
  other: { view: outcome("other") },
  "other-design": { view: outcome("other", { kind: "design" }) },
  declined: { view: outcome("declined") },
  expired: { view: outcome("expired") },
  waitlisted: { view: outcome("waitlisted", { account: { email: "new-user@example.invalid", orgs: [] } }) },
  connected: { view: outcome("connected", { project: LINKED }) },
  "connected-design": { view: outcome("connected", { kind: "design", project: LINKED }) },
};

// ── Org home's answers ────────────────────────────────────────────────────────────────────────────────────────

/** `GET /app/usage` as org home reads it: the 30-day figures and the trend's days. */
export type OrgUsage = Pick<KbUsage, "window" | "totals" | "daily_counts">;

/**
 * **Recorded** (`data/sample/org-home.json`, its `$recorded` says how): the local verify stack's answers for a fresh
 * account (`one`: one project), the same org at ten projects with one document published (`ten`), and
 * `GET /app/dashboard` at ten projects.
 */
export const ORG_HOME_RECORDED = orgHomeRaw as unknown as {
  usage: { one: OrgUsage; ten: OrgUsage };
  dashboard: KbDashboard;
};

/**
 * A fresh org's dashboard: its one project's row (recorded, the dashboard's first project) and its feed, **made**: the
 * recorded feed holds only the eight newest events (`server/dashboard_api.py` `_ACTIVITY_LIMIT`), all nine later
 * projects', so the first project's two events (its creation and its install Feedback key, as a fresh account's org
 * reads) are made from its row.
 */
const firstProject = ORG_HOME_RECORDED.dashboard.projects.find((p) => p.id === RECORDING.workspace.project)!;
export const DASHBOARD_ONE: KbDashboard = {
  projects: [firstProject],
  activity: [
    { type: "key_minted", at: firstProject.created_at, project_name: firstProject.name, credential_name: `${firstProject.name} feedback` },
    { type: "project_created", at: firstProject.created_at, project_name: firstProject.name, credential_name: null },
  ],
};

// ── The Backlog (the signed design): the Tasks panel ───────────────────────────────────────────────────────────

/**
 * The Backlog's workspace, **made**: the sample project's recorded workspace has no phase and no task (its engine never
 * made one), so no recording answers a Backlog. Its tasks are the three the verify run's `workspace-tasks` feature made
 * through the engine on 2026-12-04 (`works/tasks/T1-7h.json`, `T2-mx.json`, `T3-dt.json`: titles, words, notes, pull
 * requests and the phase as the engine stored them, one PR with its GitHub address and one without), and its one phase
 * is the `P1` that run made for the dropped task (`works/phases/active/P1/phase.json`, its two slices). Days are moved
 * to the recording's clock (the day before its sync), so the sync line and the tasks' days agree. The read's order is
 * production's: open first, then newest first.
 */
const TASK_DAY = "2026-11-19";
const P1: Workspace["phases"][number] = {
  id: "P1",
  short: "P1",
  name: "Streamed export",
  objective: "export big projects as a stream",
  status: "planned",
  created: TASK_DAY,
  started: null,
  completed: null,
  archived: false,
  stream: "default",
  done: 0,
  total: 2,
  current: "DECOMP",
  currentRef: { id: "DECOMP", full: "P1.DECOMP", name: "decompose phase", status: "todo" },
  gate: { state: null, note: null, walkthrough: [], words: null, cleared: null },
  review: { verdict: null, note: null },
  branches: [],
  agenda: null,
};
const BACKLOG_BASE: Workspace = {
  ...RECORDING.workspace,
  streams: RECORDING.workspace.streams.map((s) => ({
    ...s,
    phase: "P1",
    slice: "P1.DECOMP",
    sliceRef: P1.currentRef ?? null,
  })),
  pointer: {
    phase: "P1",
    slice: "P1.DECOMP",
    next: "P1.REVIEW",
    sliceRef: P1.currentRef ?? null,
    nextRef: { id: "REVIEW", full: "P1.REVIEW", name: "phase review", status: "todo" },
    waiting: [],
  },
  phases: [P1],
};
export const BACKLOG_WORKSPACES: Record<"tasks" | "no-tasks", Workspace> = {
  tasks: {
    ...BACKLOG_BASE,
    tasks: [
      {
        id: "T2-mx",
        title: "할 일 목록 정리",
        lang: "ko",
        words: "할 일 목록을 정리해 줘.\n완료된 항목은 아래로 내려 줘.",
        wordsLang: "ko",
        status: "open",
        created: TASK_DAY,
        closed: null,
        prs: [],
        note: null,
        phase: null,
      },
      {
        id: "T3-dt",
        title: "Rework the whole export",
        lang: "en",
        words: "make export stream big projects",
        wordsLang: "en",
        status: "dropped",
        created: TASK_DAY,
        closed: TASK_DAY,
        prs: [],
        note: "grew into a phase",
        phase: "P1",
      },
      {
        id: "T1-7h",
        title: "Fix the footer typo",
        lang: "en",
        words: "fix the footer typo on the landing page",
        wordsLang: "en",
        status: "done",
        created: TASK_DAY,
        closed: TASK_DAY,
        prs: [
          { repo: "platform", number: 49, url: "https://github.com/verify-owner/platform/pull/49" },
          { repo: "vocky", number: 7, url: null },
        ],
        note: "checked on the page; not deployed",
        phase: null,
      },
    ],
  },
  // Before the first task: the read has none, and the page draws no Tasks panel.
  "no-tasks": { ...BACKLOG_BASE, tasks: [] },
};

/**
 * The review frame's feedback: made, every line of it. No API answers a build's reviewer notes or pins yet (the
 * frame is new), so the design holds what three reviewers would have left on the recorded round's build
 * (`data/sample/states/design-round.json`, its two pages):
 *
 * - two sent notes, a share-link visitor's (a name she gave, in Korean) and a member's (the account's name as the
 *   Agenda shows a person: the address before the `@`), mentioning four pins: three on the round's first page in
 *   its first state, one on its second page in its `shared` state;
 * - the note being written (the operator's own example sentence, with this build's next two numbers) and its two
 *   pins, and the element the pointer rests on while the second is being placed;
 * - who is looking: the recording's member, or a visitor before and after giving a name.
 *
 * A pin's anchor is a selector into the framed page as this build draws it.
 */
const [REVIEW_FIRST, REVIEW_SECOND] = ROUND_MANIFEST.round?.pages ?? [];
if (!REVIEW_FIRST || !REVIEW_SECOND) throw new Error("the recorded round names fewer than two pages");
const ago = (minutes: number) => new Date(NOW - minutes * 60_000).toISOString();
const FIRST_STATE = "offered";
const COMMENT_PIN: ReviewPin = {
  n: 5,
  entry: REVIEW_FIRST,
  state: FIRST_STATE,
  anchor: { css: "section.panel", text: "Comment" },
};

export const REVIEW_FEEDBACK = {
  first: { entry: REVIEW_FIRST, state: FIRST_STATE },
  /** The round's second page in the state its pin (3) sits on: a page with a few states. */
  second: { entry: REVIEW_SECOND, state: "shared" },
  member: {
    kind: "member",
    name: RECORDING.shell.email.split("@")[0],
    account: RECORDING.shell.email,
  } satisfies ReviewViewer,
  visitor: { kind: "guest", name: null } satisfies ReviewViewer,
  namedVisitor: { kind: "guest", name: "Hyunwoo Choi" } satisfies ReviewViewer,
  notes: [
    {
      id: "n1",
      by: { name: "Mina Park", guest: true },
      at: ago(125),
      text: "@1 Delete가 Drop 바로 옆이라 잘못 누를 것 같아요. @2 Unrated는 한 번만 보여도 충분해요.",
    },
    {
      id: "n2",
      by: { name: "joon", guest: false },
      at: ago(40),
      text: "@3 The share row reads well now. @4 Half of these facts are empty. Could the page hide what was not recorded?",
    },
  ] satisfies ReviewNote[],
  pins: [
    { n: 1, entry: REVIEW_FIRST, state: FIRST_STATE, anchor: { css: ".fi-acts" } },
    { n: 2, entry: REVIEW_FIRST, state: FIRST_STATE, anchor: { css: ".fi-head .rating" } },
    { n: 3, entry: REVIEW_SECOND, state: "shared", anchor: { css: ".design-share" } },
    { n: 4, entry: REVIEW_FIRST, state: FIRST_STATE, anchor: { css: "dl.facts" } },
  ] satisfies ReviewPin[],
  /** The note being written, one pin placed and the next being aimed. */
  pinning: {
    text: "@5 이건 별로고 ",
    pins: [COMMENT_PIN],
    target: { css: ".fi-send .btn-primary" },
  },
  /** The note written: the operator's example sentence, on this build's numbers. */
  draft: {
    text: "@5 이건 별로고 @6 이건 그대로 갑시다. 나머지는 그대로 괜찮네요.",
    pins: [
      COMMENT_PIN,
      { n: 6, entry: REVIEW_FIRST, state: FIRST_STATE, anchor: { css: ".fi-send .btn-primary" } },
    ] satisfies ReviewPin[],
  },
};

/**
 * The states a round names: made. Nothing records them yet (`design-publish --page` writes `round.pages` only, and
 * the recorded round, `data/sample/states/design-round.json`, holds no more), so the design holds what a publish of
 * the recorded round would name once it can (`round.states`, by page entry, in review order): four of its first
 * page's 17 states, a before and after pair (open, then resolved) and the two a drop goes through, the confirm
 * before its result, so the round's order is not the page's. It names none of its second page's states: that page
 * keeps its one list.
 */
export const REVIEW_ROUND_STATES = {
  states: { [REVIEW_FIRST]: ["offered", "resolved", "confirm-drop", "dropped"] } as Record<string, string[]>,
  /** The round's first state of its first page, and its last. */
  first: { entry: REVIEW_FIRST, state: "offered" },
  last: { entry: REVIEW_FIRST, state: "dropped" },
  /** A state of that page the round does not name, with others of the kind before and after it. */
  outside: { entry: REVIEW_FIRST, state: "waiting" },
};

/**
 * A design's versions: made, every line of it (augmented for P170-v1 with human-readable round titles and
 * per-version `changes`: v1 has `changes: null`, v2 changed both pages / 3 states, v3 changed Feedback item /
 * 2 drop states while leaving Design build unchanged).
 *
 * One thing is a stand-in: every version frames this build's own pages (a design build holds only itself), so an
 * earlier version shows the same page with its own notes, pins and change metadata, not the page as it was drawn then.
 */
export const REVIEW_ROUND_TITLE = "Feedback actions and drop reason";
export const REVIEW_UNTITLED_FALLBACK = "Build 54a2288";

export const REVIEW_VERSIONS: {
  n: number;
  at: string;
  title: string;
  changes: DesignChanges | null;
  notes: ReviewNote[];
  pins: ReviewPin[];
}[] = [
  {
    n: 1,
    at: ago(26 * 60),
    title: REVIEW_ROUND_TITLE,
    changes: null,
    notes: [
      {
        id: "v1-n1",
        by: { name: "Mina Park", guest: true },
        at: ago(25 * 60),
        text: "@1 Delete가 Drop 바로 옆이라 잘못 누를 것 같아요.",
      },
      {
        id: "v1-n2",
        by: { name: "joon", guest: false },
        at: ago(23 * 60),
        text: "@2 Unrated is here and again under Details. @3 Half of these facts are empty. Could the page hide what was not recorded?",
      },
      {
        id: "v1-n3",
        by: { name: "Hyunwoo Choi", guest: true },
        at: ago(21 * 60),
        text: "@4 휴대폰에서는 공유 링크가 줄 밖으로 넘어가요.",
      },
    ],
    pins: [
      { n: 1, entry: REVIEW_FIRST, state: FIRST_STATE, anchor: { css: ".fi-acts" } },
      { n: 2, entry: REVIEW_FIRST, state: FIRST_STATE, anchor: { css: ".fi-head .rating" } },
      { n: 3, entry: REVIEW_FIRST, state: FIRST_STATE, anchor: { css: "dl.facts" } },
      { n: 4, entry: REVIEW_SECOND, state: "shared", anchor: { css: ".design-share" } },
    ],
  },
  {
    n: 2,
    at: ago(190),
    title: REVIEW_ROUND_TITLE,
    changes: {
      pages: [REVIEW_FIRST, REVIEW_SECOND],
      states: {
        [REVIEW_FIRST]: ["offered", "resolved"],
        [REVIEW_SECOND]: ["shared"],
      },
    },
    notes: [
      {
        id: "v2-n1",
        by: { name: "Mina Park", guest: true },
        at: ago(150),
        text: "@1 Comment가 비어 있으면 이 칸은 안 보여도 될 것 같아요.",
      },
      {
        id: "v2-n2",
        by: { name: "joon", guest: false },
        at: ago(95),
        text: "@2 Add to agenda is the only filled button here. Good.",
      },
    ],
    pins: [
      { n: 1, entry: REVIEW_FIRST, state: FIRST_STATE, anchor: { css: "section.panel", text: "Comment" } },
      { n: 2, entry: REVIEW_FIRST, state: FIRST_STATE, anchor: { css: ".fi-send .btn-primary" } },
    ],
  },
  {
    n: 3,
    at: ago(12),
    title: REVIEW_ROUND_TITLE,
    changes: {
      pages: [REVIEW_FIRST],
      states: {
        [REVIEW_FIRST]: ["confirm-drop", "dropped"],
      },
    },
    notes: [],
    pins: [],
  },
];

/**
 * Clicks the design does not cover, as the frame hears them on the round's first page: the Shell's rail there, its
 * words and addresses production's own (`railFor`, `SHELL.rail`). Library is a page this build does not draw;
 * Workspace is one it draws, outside the recorded round.
 */
const REVIEW_RAIL = railFor(`/projects/${encodeURIComponent(PROJECT)}/feedback`).items;
const railPath = (key: "library" | "workspace") => {
  const item = REVIEW_RAIL.find((i) => i.key === key);
  if (!item?.href) throw new Error(`the project's rail has no ${key} link`);
  return pathKey(item.href);
};
export const REVIEW_AWAY = {
  lacks: { kind: "lacks", label: SHELL.rail.library, where: railPath("library") },
  round: { kind: "round", label: SHELL.rail.workspace, where: railPath("workspace") },
} satisfies Record<string, ReviewAway>;

// ── The phase page: each branch's pull request ────────────────────────────────────────

/**
 * The phase page's phase, **made**: the sample project's recorded workspace has no phase. Its id is the sample's `P2`,
 * its days on the recording's clock.
 */
export const PHASE_ID = "P2";
const PHASE_DAY = "2026-11-19";

const phaseSlice = (
  id: string,
  name: string,
  kind: string,
  status: string,
): Phase["slices"][number] => ({
  id,
  full: `${PHASE_ID}.${id}`,
  phase: PHASE_ID,
  name,
  kind,
  status,
  risk: null,
  deps: [],
  started: status === "todo" ? null : PHASE_DAY,
  completed: status === "done" ? PHASE_DAY : null,
  outcome: null,
  stop: null,
});

/** The phase after its review passed: every slice done, the gate cleared. */
const PASSED: Phase = {
  id: PHASE_ID,
  short: PHASE_ID,
  name: "Open a draft PR when the review passes",
  objective: "A passing review opens a draft per branch, linked from this page; the accept makes it ready",
  status: "in_progress",
  created: PHASE_DAY,
  started: PHASE_DAY,
  completed: null,
  archived: false,
  stream: "default",
  done: 6,
  total: 6,
  current: null,
  currentRef: null,
  gate: { state: "cleared", note: null, walkthrough: [], words: "accept", cleared: PHASE_DAY },
  review: { verdict: "pass", note: null },
  branches: [],
  agenda: null,
  intent: {
    original: "draft PRs are fine. I read them there, and my accept makes them ready.",
    confirmed: [
      "- **A draft at the pass.** A passing review pushes each branch and opens a draft pull request.",
      "- **Linked from the phase page.** Each branch shows its pull request and its state.",
      "- **Nothing merges before the accept.** The accept marks the draft ready.",
    ].join("\n"),
  },
  slices: [
    phaseSlice("DECOMP", "decompose phase", "decomposition", "done"),
    phaseSlice("S1", "design: the phase page's pull request line", "co-work", "done"),
    phaseSlice("S2", "spike: one branch from the pass to its draft", "research", "done"),
    phaseSlice("DECOMP2", "cut the build from the signed design and the spike", "decomposition", "done"),
    phaseSlice("S3", "build: the draft at the pass, the ready on the accept", "implementation", "done"),
    phaseSlice("REVIEW", "phase review", "review", "done"),
  ],
  notebook: {
    now: null,
    questions: [],
    decisions: [
      { id: "D1", text: "The draft opens from the branch's body file, as the review read it.", slice: "S2" },
    ],
    docImpact: [],
    notes: [],
    topics: [],
  },
  explain: null,
};

/** The phase mid-way, before its review: the build is running, nothing is pushed. */
const BUILDING: Phase = {
  ...PASSED,
  done: 4,
  current: "S3",
  currentRef: { id: "S3", full: `${PHASE_ID}.S3`, name: PASSED.slices[4].name, status: "in_progress" },
  gate: { state: "required", note: null, walkthrough: [], words: null, cleared: null },
  review: { verdict: null, note: null },
  slices: PASSED.slices.map((s) =>
    s.id === "S3" ? { ...s, status: "in_progress", completed: null } : s.id === "REVIEW" ? { ...s, status: "todo", started: null, completed: null } : s,
  ),
};

const PLATFORM = { repo: "platform", branch: "feat/draft-pr" };
const withBranches = (phase: Phase, branches: Branch[]): Phase => ({ ...phase, branches });

/** The phase read in each state the page lists (`page-states.ts` PHASE_STATES). */
export const PHASE_ANSWERS = {
  draft: withBranches(PASSED, [
    { ...PLATFORM, pr: { number: 98, state: "draft", url: "https://github.com/sample-owner/platform/pull/98" } },
  ]),
  none: withBranches(BUILDING, [{ ...PLATFORM, pr: null }]),
  opened: withBranches(PASSED, [
    { ...PLATFORM, pr: { number: 102, state: "open", url: "https://github.com/sample-owner/platform/pull/102" } },
  ]),
  "two-repos": withBranches(PASSED, [
    { ...PLATFORM, pr: { number: 98, state: "draft", url: "https://github.com/sample-owner/platform/pull/98" } },
    { repo: "vocky", branch: "feat/phase-draft-links", pr: { number: 12, state: "draft", url: "https://github.com/sample-owner/vocky/pull/12" } },
  ]),
} satisfies Record<string, Phase>;
