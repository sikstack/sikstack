import { railFor } from "@/sikstack/shell/model";
import { workspaceHrefs } from "@/sikstack/workspace/agenda/model";

import { LEGAL_LINKS } from "@/content/legal";
import { LANDING } from "@/content/marketing";

import { ORG_HOME_RECORDED, PHASE_ANSWERS } from "./answers";
import { LIST_ITEM_PATHS } from "./feedback-list-data";
import { LIBRARY_ROWS } from "./project-home-data";
import { readerAwayPaths } from "./reader-data";

// The stub pages' title lives in `mark.ts`, which a client page may import: this file reads the reader's recording
// (`reader-data.ts`, server only).
export { AWAY_TITLE } from "./mark";

/**
 * The addresses the design's pages link to but do not draw (the Shell's rail and menus, the
 * Workspace's other tabs, the Design viewer's open route). Each gets a stub page, so a click lands on a page that says so and a
 * link's prefetch finds a file instead of a 404. Taken from production's own href helpers, so a
 * new link there shows up here; `design/scripts/build.mjs` fails on any link left without a page.
 */
export function awayPaths(project: string): string[] {
  const inDesign = new Set([
    `/projects/${encodeURIComponent(project)}/workspace`,
    `/projects/${encodeURIComponent(project)}/design`,
    // The org surfaces (P78-s2.S2's design) draw org home's address (the org switcher), Members and New org.
    "/dashboard",
    "/members",
    "/orgs/new",
    // The Feedback list (P91-v3.S3's design), the org's.
    "/feedback",
    // The settings pages (P88-ms.S3's design); `/members` above moves the browser on to Org settings.
    "/settings",
    `/projects/${encodeURIComponent(project)}/settings`,
    // Project home (P89-v2.S1's design).
    `/projects/${encodeURIComponent(project)}`,
    // The account page and the Backlog (their signed designs).
    "/account",
    `/projects/${encodeURIComponent(project)}/workspace/backlog`,
  ]);
  const ws = workspaceHrefs(project);
  const projectRail = railFor(`/projects/${encodeURIComponent(project)}/workspace`);
  const orgRail = railFor("/dashboard");
  const hrefs = [
    ws.agenda,
    ws.backlog,
    ws.docs,
    ...projectRail.items.map((i) => i.href),
    projectRail.review.href,
    ...orgRail.items.map((i) => i.href),
    "/dashboard",
    // The Design viewer opens a build on its own host through this route (`src/sikstack/design/model.ts`).
    "/api/design/open",
    // The invite link's sign-in pair (P78-s2.S2's design).
    "/login",
    "/signup",
    // The org's Feedback list links each piece at its org-scoped address, which the design does not draw.
    ...LIST_ITEM_PATHS,
    // Project home's Library rows (made: `project-home-data.ts`), each a document or book the design does not draw.
    ...LIBRARY_ROWS.map((r) => r.href),
    // The landing's other language and the policy pages the landing's footer links.
    LANDING.language.href,
    ...LEGAL_LINKS.map((l) => l.href),
    // Org home's Projects rows (recorded) open their projects' homes: stubs too, but drawn by the project home's
    // own route (`otherProjects`), not here.
    // The Backlog's phase and slices (made: `answers.ts` BACKLOG_WORKSPACES), whose pages the design does
    // not draw: Now's and Phases' links, and the dropped task's Became P1.
    ...["phases/P1", "slices/P1.DECOMP", "slices/P1.REVIEW"].map(
      (p) => `/projects/${encodeURIComponent(project)}/workspace/${p}`,
    ),
    // The phase page's slices (made: `answers.ts` PHASE_ANSWERS), whose pages the design does not draw.
    ...PHASE_ANSWERS.draft.slices.map(
      (s) => `/projects/${encodeURIComponent(project)}/workspace/slices/${s.full}`,
    ),
    // The reader pages' ways out (made: `reader-data.ts`): the book, its other chapters, its notes, the libraries.
    ...readerAwayPaths(),
  ];
  const paths = new Set<string>();
  for (const href of hrefs) {
    if (!href) continue;
    const path = href.split(/[?#]/, 1)[0].replace(/\/+$/, "") || "/";
    if (path !== "/" && !inDesign.has(path)) paths.add(path);
  }
  return [...paths].sort();
}

/**
 * The projects org home's Projects rows link to, other than the recording's: each home is a stub, drawn by the project
 * home's own route (`app/projects/[projectId]`), not the catch-all. The address matches that route, so the browser's
 * app router, prefetching a row's link once the page has moved in place (a state switch in the review frame), asks
 * for that route's files: a catch-all stub has none under that name (a 404 each).
 */
export function otherProjects(project: string): string[] {
  return ORG_HOME_RECORDED.dashboard.projects.map((p) => p.id).filter((id) => id !== project);
}

/** `generateStaticParams` for the catch-all stub route. */
export function awayParams(project: string): { away: string[] }[] {
  return awayPaths(project).map((p) => ({
    away: p.split("/").filter(Boolean).map(decodeURIComponent),
  }));
}
