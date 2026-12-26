import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

import type { DesignManifestPage } from "@/sikstack/design/model";

import { buildPageIds, DESIGN_PART } from "./design-data";
import {
  ACCOUNT_STATES,
  AGENDA_STATES,
  BACKLOG_STATES,
  CHAPTER_READER_STATES,
  CONNECT_STATES,
  DOCUMENT_READER_STATES,
  DESIGN_BUILD_STATES,
  DESIGN_LIST_STATES,
  FEEDBACK_FILED_STATES,
  FEEDBACK_LIST_STATES,
  FEEDBACK_STATES,
  FRAME_ENTRY,
  inOrder,
  INVITE_STATES,
  ITEM_STATES,
  LANDING_STATES,
  NEW_ORG_STATES,
  ORG_SETTINGS_STATES,
  ORG_HOME_STATES,
  PROJECT_HOME_STATES,
  PHASE_STATES,
  PROJECT_SETTINGS_STATES,
  REVIEW_FRAME_STATES,
  type PageStates,
} from "./page-states";
import { PHASE_ID } from "./answers";
import { CHAPTER_PARAMS, SAMPLE_DOCUMENTS } from "./reader-data";
import { PROJECT, RECORDING } from "./recording";

/**
 * The build's pages, one list: the front page (`app/page.tsx`) draws it with each page's states, and the manifest's
 * `pages` are written from it (`app/pages.json/route.ts`, read by `scripts/build.mjs`). A new page is one entry here
 * with its `order`, its states one list in `page-states.ts`; the front page needs no edit. Server-only (build time).
 */
export interface BuildPage {
  /** Its place in the review, a whole number from 1 (no two alike; the front page holds 1). */
  order: number;
  name: string;
  /** Its route in the product. */
  route: string;
  /** The production route file it stands for, or null when production has none yet. */
  production: string | null;
  /** The path it opens at (its default state). */
  entry: string;
  /** Every path the build holds for it, when it has more than one. */
  entries?: string[];
  /** It reads the recording (the manifest names the file). */
  recording?: true;
  reads: string[];
  /** Its states, the first its default; null for a page without a state widget. */
  states: PageStates<string> | null;
}

const ws = `/projects/${encodeURIComponent(PROJECT)}/workspace/`;
const design = `/projects/${encodeURIComponent(PROJECT)}/design/`;
const recorded = RECORDING.workspace.agenda.map((a) => a.id);
// The item page opens on the item with the longest thread (P61-e9: A3-1z, agents' and people's entries).
const threaded =
  [...RECORDING.workspace.agenda].sort((a, b) => (b.entryCount ?? 0) - (a.entryCount ?? 0))[0]?.id ?? recorded[0];
const fb = `/projects/${encodeURIComponent(PROJECT)}/feedback/`;
const feedback = Object.entries(RECORDING.feedback ?? {});
const fbFiled = feedback.filter(([, f]) => f.agenda.items.length > 0).map(([id]) => id);
const fbFree = feedback.filter(([, f]) => f.agenda.items.length === 0).map(([id]) => id);
const builds = buildPageIds();
// The viewer's entry is a build in its first state (no options: not private, not shared, no options page), so the
// page with no `state` shows the first state its widget lists; every other build page shows its own.
const plain = DESIGN_PART.builds.find((b) => !b.private && !b.share.on && !b.options)?.id ?? builds[0];

// The Library's reader (P122's design): the sample documents and the sample chapter (`reader-data.ts`, made).
const READER_READS = [
  "src/sikstack/reader/body/body.tsx (ChapterBody)",
  "src/lib/native/render.tsx (ChapterView look=library)",
  "data/sample/reader/*.md (made: native documents written for this design)",
  "lib/reader-data.ts (made: the views around the texts)",
];

export const PAGES: readonly BuildPage[] = inOrder("the build's pages", [
  {
    order: 12,
    name: "Document reader",
    route: "/documents/[id]",
    production: "src/app/(public)/documents/[id]/page.tsx",
    entry: `/documents/${SAMPLE_DOCUMENTS[0].id}/`,
    entries: SAMPLE_DOCUMENTS.map((d) => `/documents/${d.id}/`),
    reads: ["src/components/reader/document-page.tsx (renderDocument)", "src/sikstack/reader/document/document-reader.tsx", ...READER_READS],
    states: DOCUMENT_READER_STATES,
  },
  {
    order: 13,
    name: "Chapter reader",
    route: "/[org]/[project]/books/[book]/[chapter]",
    production: "src/app/(public)/[org]/[project]/books/[book]/[chapter]/page.tsx",
    entry: `/${CHAPTER_PARAMS.org}/${CHAPTER_PARAMS.project}/books/${CHAPTER_PARAMS.book}/${CHAPTER_PARAMS.chapter}/`,
    reads: ["src/sikstack/reader/chapter-reader.tsx", ...READER_READS],
    states: CHAPTER_READER_STATES,
  },
  // The landing (P87's design, applied: the "sik" mark and the open-source section): production's `/`, drawn at
  // /landing/ (the build's `/` is its front page). No recording: its words are its data.
  {
    order: 2,
    name: "Landing",
    route: "/",
    production: "src/app/(marketing)/page.tsx",
    entry: "/landing/",
    reads: ["src/sikstack/landing/landing.tsx", "src/content/marketing/landing.ts", "src/sikstack/landing/header.tsx", "src/sikstack/landing/wordmark.tsx", "src/sikstack/landing/landing.css"],
    states: LANDING_STATES,
  },
  {
    order: 8,
    name: "Workspace · Agenda",
    route: "/projects/[projectId]/workspace",
    production: "src/app/(app)/projects/[projectId]/workspace/page.tsx",
    entry: ws,
    recording: true,
    reads: ["workspace"],
    states: AGENDA_STATES,
  },
  // The Backlog (the signed design of its Tasks panel), on a made workspace (`answers.ts` BACKLOG_WORKSPACES): the
  // recording's has no phase and no task.
  {
    order: 10,
    name: "Workspace · Backlog",
    route: "/projects/[projectId]/workspace/backlog",
    production: "src/app/(app)/projects/[projectId]/workspace/backlog/page.tsx",
    entry: `${ws}backlog/`,
    reads: [
      "src/sikstack/workspace/backlog/parts.tsx (signed design: a task's row)",
      "src/sikstack/styles/workspace/backlog.css",
      "src/sikstack/workspace/backlog/model.ts",
      "lib/answers.ts BACKLOG_WORKSPACES (made from the verify run's engine records)",
    ],
    states: BACKLOG_STATES,
  },
  // A phase with each branch's pull request in its head (production's phase parts), on made data.
  {
    order: 11,
    name: "Workspace · Phase",
    route: "/projects/[projectId]/workspace/phases/[phaseId]",
    production: "src/app/(app)/projects/[projectId]/workspace/phases/[phaseId]/page.tsx",
    entry: `${ws}phases/${PHASE_ID}/`,
    reads: [
      "src/sikstack/workspace/phase/parts.tsx (BranchFact)",
      "src/sikstack/styles/workspace/phase.css",
      "lib/answers.ts PHASE_ANSWERS (made: the sample's recorded workspace has no phase)",
    ],
    states: PHASE_STATES,
  },
  {
    order: 9,
    name: "Agenda item",
    route: "/projects/[projectId]/workspace/agenda/[item]",
    production: "src/app/(app)/projects/[projectId]/workspace/agenda/[item]/page.tsx",
    entry: `${ws}agenda/${threaded}/`,
    entries: recorded.map((id) => `${ws}agenda/${id}/`),
    recording: true,
    reads: ["workspace", "items"],
    states: ITEM_STATES,
  },
  // The Feedback list (P91-v3.S3's design, applied in S4): production's list view on made data, no recording.
  {
    order: 14,
    name: "Feedback list",
    route: "/feedback",
    production: "src/app/(app)/feedback/page.tsx",
    entry: "/feedback/",
    reads: ["src/sikstack/feedback/list/view.tsx", "src/sikstack/feedback/state/", "lib/feedback-list-data.ts (made)"],
    states: FEEDBACK_LIST_STATES,
  },
  ...(fbFree.length > 0
    ? [
        {
          order: 15,
          name: "Feedback item",
          route: "/projects/[projectId]/feedback/[feedbackId]",
          production: "src/app/(app)/projects/[projectId]/feedback/[feedbackId]/page.tsx",
          entry: `${fb}${fbFree[0]}/`,
          entries: fbFree.map((id) => `${fb}${id}/`),
          recording: true as const,
          reads: ["feedback", "workspace", "items"],
          states: FEEDBACK_STATES,
        },
      ]
    : []),
  ...(fbFiled.length > 0
    ? [
        {
          order: 16,
          name: "Feedback item on the agenda",
          route: "/projects/[projectId]/feedback/[feedbackId]",
          production: "src/app/(app)/projects/[projectId]/feedback/[feedbackId]/page.tsx",
          entry: `${fb}${fbFiled[0]}/`,
          entries: fbFiled.map((id) => `${fb}${id}/`),
          recording: true as const,
          reads: ["feedback", "workspace", "items"],
          states: FEEDBACK_FILED_STATES,
        },
      ]
    : []),
  {
    order: 17,
    name: "Design",
    route: "/projects/[projectId]/design",
    production: "src/app/(app)/projects/[projectId]/design/page.tsx",
    entry: design,
    recording: true,
    reads: ["design.builds"],
    states: DESIGN_LIST_STATES,
  },
  {
    order: 18,
    name: "Design build",
    route: "/projects/[projectId]/design/[build]",
    production: "src/app/(app)/projects/[projectId]/design/[build]/page.tsx",
    entry: `${design}${plain}/`,
    entries: builds.map((id) => `${design}${id}/`),
    recording: true,
    reads: ["design.details", "design.shareRefused", "design.gone"],
    states: DESIGN_BUILD_STATES,
  },
  // Org home (the signed plan design): production's page on its components, the Projects panel as a next version;
  // the org switcher (P78-s2.S2's design, applied by S4) drawn over it. Recorded usage and dashboard (`answers.ts`,
  // `data/sample/org-home.json`); the org surfaces' data made (`org-data.ts`).
  {
    order: 4,
    name: "Org home",
    route: "/dashboard",
    production: "src/app/(app)/dashboard/page.tsx",
    entry: "/dashboard/",
    reads: [
      "src/app/(app)/dashboard/page.tsx",
      "src/app/(app)/dashboard/projects-panel.tsx",
      "src/sikstack/frame/usage.tsx",
      "src/sikstack/frame/trend.tsx",
      "src/sikstack/frame/keys.tsx",
      "src/sikstack/shell/shell.tsx",
      "data/sample/org-home.json (recorded)",
      "lib/org-data.ts (made)",
    ],
    states: ORG_HOME_STATES,
  },
  {
    order: 5,
    name: "New org",
    route: "/orgs/new",
    production: "src/app/(app)/orgs/new/page.tsx",
    entry: "/orgs/new/",
    reads: ["src/sikstack/org/new-org.tsx", "lib/org-data.ts (made)"],
    states: NEW_ORG_STATES,
  },
  // The settings pages (P88-ms.S3's design, applied by P88-ms.S4): Members (`/members`, P78's) is a part of Org
  // settings, and its route a redirect there. Made data (`org-data.ts`, Settings).
  {
    order: 21,
    name: "Org settings",
    route: "/settings",
    production: "src/app/(app)/settings/page.tsx",
    entry: "/settings/",
    reads: [
      "src/sikstack/org/settings.tsx",
      "data/sample/org-home.json (recorded)",
      "src/sikstack/org/members.tsx",
      "src/sikstack/org/model.ts",
      "src/sikstack/frame/delete-dialog.tsx",
      "src/content/settings.ts",
      "src/sikstack/org/name-panel.tsx",
      "src/sikstack/org/url-panel.tsx",
      "lib/org-data.ts (made)",
    ],
    states: ORG_SETTINGS_STATES,
  },
  {
    order: 20,
    name: "Project settings",
    route: "/projects/[projectId]/settings",
    production: "src/app/(app)/projects/[projectId]/settings/page.tsx",
    entry: `/projects/${encodeURIComponent(PROJECT)}/settings/`,
    reads: [
      "src/sikstack/project/settings.tsx (signed design: Feedback sources)",
      "src/sikstack/project/settings.css",
      "src/sikstack/frame/delete-dialog.tsx",
      "src/content/settings.ts",
      "src/sikstack/frame/keys.tsx",
      "src/app/(app)/projects/[projectId]/model.ts",
      "lib/org-data.ts (made)",
    ],
    states: PROJECT_SETTINGS_STATES,
  },
  // The account page (its signed design): the account menu's Account. Its address is the recording's sample account.
  {
    order: 22,
    name: "Account",
    route: "/account",
    production: "src/app/(app)/account/page.tsx",
    entry: "/account/",
    reads: [
      "src/app/(app)/account/account-view.tsx",
      "src/app/(app)/account/password-panel.tsx (Sign-in)",
      "src/app/(app)/account/delete-panel.tsx",
      "src/app/(app)/account/account.css",
      "src/content/account.ts",
      "src/sikstack/shell/shell.tsx (signed design: the phone rail's fades)",
    ],
    states: ACCOUNT_STATES,
  },
  {
    order: 3,
    name: "Invite",
    route: "/invite?code=…",
    production: "src/app/(auth)/invite/page.tsx",
    entry: "/invite/",
    reads: ["src/sikstack/org/invite.tsx", "lib/org-data.ts (made)"],
    states: INVITE_STATES,
  },
  // The link flow (P89-v2.S1's design): the connect page `/sikstack:link`, `sikstack link` and `sikstack design-link`
  // open, on made views (`answers.ts` CONNECT_VIEWS), and the project home's unlinked panel.
  {
    order: 6,
    name: "Connect",
    route: "/connect?code=…",
    production: "src/app/(auth)/connect/page.tsx",
    entry: "/connect/",
    reads: [
      "src/app/(auth)/connect/connect-column.tsx",
      "src/app/(auth)/connect.css",
      "src/content/connect.ts",
      "src/lib/connect/model.ts",
      "lib/answers.ts CONNECT_VIEWS (made)",
    ],
    states: CONNECT_STATES,
  },
  {
    order: 7,
    name: "Project home",
    route: "/projects/[projectId]",
    production: "src/app/(app)/projects/[projectId]/page.tsx",
    entry: `/projects/${encodeURIComponent(PROJECT)}/`,
    recording: true,
    reads: [
      "workspace",
      "src/app/(app)/projects/[projectId]/parts.tsx",
      "src/content/project.ts",
      "src/content/workspace/frame.ts",
      "lib/project-home-data.ts (made)",
    ],
    states: PROJECT_HOME_STATES,
  },
  // The design review frame: sikstack's chrome around one page of a build, drawn around this build's own pages.
  // Production serves it on the design host at `/_review/` (`web/review/app/page.tsx`); `FRAME_ENTRY` here.
  {
    order: 19,
    name: "Design review frame",
    route: "the design host's /_review/, around a build's page",
    production: "review/app/page.tsx",
    entry: FRAME_ENTRY,
    reads: [
      "next/sikstack/design/review-frame.tsx",
      "next/sikstack/styles/design/review-frame.css",
      "next/sikstack/design/review-model.ts",
      "src/sikstack/design/model.ts roundPages",
      "lib/pages.ts (this build's pages and their states)",
      "data/sample/states/design-round.json (recorded: the round)",
      "lib/answers.ts REVIEW (made: notes and pins)",
      "lib/answers.ts REVIEW_VERSIONS (made: three versions, each with its notes and pins)",
      "lib/round-data.ts (made: a round of 4 pages and 33 states, six versions, the longest names)",
      "lib/answers.ts REVIEW_AWAY (the Shell rail's own links, src/sikstack/shell/model.ts railFor)",
    ],
    states: REVIEW_FRAME_STATES,
  },
  {
    order: 23,
    name: "System",
    route: "/system",
    production: null,
    entry: "/system/",
    reads: ["src/sikstack/styles/tokens.css", "@/sikstack/ui", "@/sikstack/frame", "@/sikstack/states", "@/sikstack/shell"],
    states: null,
  },
]);

/** The front page itself, first in the manifest so the layout check walks it. */
export const INDEX_PAGE: BuildPage = {
  order: 1,
  name: "All pages",
  route: "/",
  production: null,
  entry: "/",
  reads: ["lib/pages.ts", "lib/page-states.ts"],
  states: null,
};

/** This build's pages as a viewer reads them (production's read of a build): the front page first, each with its states. */
export function viewedPages(): DesignManifestPage[] {
  return [INDEX_PAGE, ...PAGES].map(({ name, route, entry, states }) => ({
    name,
    route,
    entry,
    ...(states ? { states: states.list.map(({ key, label }) => ({ key, label })) } : {}),
  }));
}

/** The source the build was made from, as `scripts/build.mjs` reads it before `next build`; null when it did not. */
export function buildSource(): { commit: string; branch: string | null; dirty: boolean } | null {
  const commit = process.env.DESIGN_COMMIT;
  if (!commit) return null;
  return { commit, branch: process.env.DESIGN_BRANCH || null, dirty: process.env.DESIGN_DIRTY === "1" };
}

/** The options page, when the folder holds one (`templates/design/options.html`, copied into `public/` for a named
 * decision): its title, entry and directions, read from its `DIRECTIONS` as `scripts/build.mjs` reads them. */
export interface OptionsPage {
  name: string | null;
  entry: string;
  directions: { key: string; label: string; entry: string }[];
}

function* htmlUnder(dir: string): Generator<string> {
  for (const name of readdirSync(dir)) {
    const p = path.join(dir, name);
    if (statSync(p).isDirectory()) yield* htmlUnder(p);
    else if (name.endsWith(".html")) yield p;
  }
}

const quoted = (body: string, field: string) => {
  const m = new RegExp(`\\b${field}\\s*:\\s*(["'\`])((?:\\\\.|(?!\\1)[^\\\\])*)\\1`).exec(body);
  return m ? m[2].replace(/\\(.)/g, "$1") : null;
};

export function optionsPage(): OptionsPage | null {
  // `next build design` runs from web/; a run from design/ finds it here.
  const here = existsSync(path.join(process.cwd(), "design", "next.config.ts"))
    ? path.join(process.cwd(), "design")
    : process.cwd();
  const pub = path.join(here, "public");
  if (!existsSync(pub)) return null;
  for (const file of htmlUnder(pub)) {
    const html = readFileSync(file, "utf8");
    const at = html.search(/\bconst\s+DIRECTIONS\s*=\s*\[/);
    if (at < 0) continue;
    const list = html.slice(at, html.indexOf("];", at) + 1);
    const rel = path.relative(pub, file).split(path.sep).join("/");
    const entry = rel === "index.html" || rel.endsWith("/index.html") ? `/${rel.slice(0, -"index.html".length)}` : `/${rel}`;
    const directions = [...list.matchAll(/\{[^{}]*\}/g)].flatMap(([object]) => {
      const key = quoted(object, "key");
      const label = quoted(object, "label");
      return key && label ? [{ key, label, entry: `${entry}?direction=${encodeURIComponent(key)}` }] : [];
    });
    if (directions.length === 0) continue;
    return { name: /<title>([^<]*)<\/title>/.exec(html)?.[1]?.trim() || null, entry, directions };
  }
  return null;
}
