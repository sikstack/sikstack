import type { DesignChanges, DesignManifestPage } from "@/sikstack/design/model";

import type { DesignBuildVersion } from "../next/sikstack/design/model";
import type { PathStep, ReviewStep, ReviewVersion } from "../next/sikstack/design/review-model";
import { NOW, PROJECT, RECORDING } from "./recording";

/**
 * A round with a path, for the review frame and the build's page: **made**, every line of it. No API answers a path or a
 * signed version yet: production's read gives `path` (each screen with its page's name and its state's label) beside
 * `round`, and `signed` on each version. The pages and states are this build's own, so every screen opens for real.
 *
 * The round: four pages and 33 states, the path 7 screens over three of them, back on the first page at its end.
 */

const project = `/projects/${encodeURIComponent(PROJECT)}/`;
const filed = Object.entries(RECORDING.feedback ?? {}).find(([, f]) => f.agenda.items.length > 0)?.[0];
if (!filed) throw new Error("the recording has no feedback on the agenda");
const LIST = "/feedback/";
const ITEM = `${project}feedback/${filed}/`;
const AGENDA = `${project}workspace/`;
const HOME = project;

export const PATH_TITLE = "Feedback moves to the agenda";
/** As `--page` might give them: the viewer lists a round's pages by the build's own order. */
export const PATH_PAGES: readonly string[] = [LIST, ITEM, AGENDA, HOME];

export const PATH_FULL: readonly ReviewStep[] = [
  { entry: LIST, state: "open" },
  { entry: LIST, state: "several" },
  { entry: LIST, state: "confirm-drop" },
  { entry: ITEM, state: "filed" },
  { entry: AGENDA, state: "web-waiting" },
  { entry: ITEM, state: "resolved" },
  { entry: LIST, state: "resolved" },
];

/** A later version's own path: what changed, with the screens around it. */
export const PATH_LATER: readonly ReviewStep[] = [
  { entry: LIST, state: "several" },
  { entry: LIST, state: "confirm-drop" },
  { entry: LIST, state: "dropped" },
  { entry: ITEM, state: "resolved" },
  { entry: LIST, state: "resolved" },
];

const changed = (states: Record<string, string[]>): DesignChanges => ({ pages: Object.keys(states), states });
const LATER_CHANGES = changed({ [LIST]: ["confirm-drop", "dropped"], [ITEM]: ["resolved"] });
const ago = (hours: number) => new Date(NOW - hours * 3_600_000).toISOString();

export interface PathVersion extends ReviewVersion {
  path: readonly ReviewStep[] | null;
}

/** Two versions, each with a path of its own. */
export const PATH_TWO: readonly PathVersion[] = [
  { n: 1, at: ago(27), title: PATH_TITLE, changes: null, path: PATH_FULL },
  { n: 2, at: ago(1), title: PATH_TITLE, changes: LATER_CHANGES, path: PATH_LATER },
];

/** Six versions, the third the one signed off; the fourth came without a path. */
export const PATH_SIX: readonly PathVersion[] = [
  { n: 1, at: ago(24 * 9), title: PATH_TITLE, changes: null, path: PATH_FULL },
  { n: 2, at: ago(24 * 8), title: PATH_TITLE, changes: changed({ [LIST]: ["open", "several"], [AGENDA]: ["web-waiting"] }), path: PATH_FULL },
  { n: 3, at: ago(24 * 7), title: PATH_TITLE, changes: changed({ [ITEM]: ["filed"] }), signed: true, path: PATH_FULL },
  { n: 4, at: ago(30), title: PATH_TITLE, changes: changed({ [LIST]: ["confirm-drop", "dropped"] }), path: null },
  { n: 5, at: ago(5), title: PATH_TITLE, changes: changed({ [ITEM]: ["filed", "resolved"] }), path: PATH_LATER },
  { n: 6, at: ago(1), title: PATH_TITLE, changes: LATER_CHANGES, path: PATH_LATER },
];

// ── The longest texts: a title of about 80 characters, a page's name of about 45, a state's label of about 60, English
// and Korean. Made names over the same pages.
export const LONG_TITLE = "Feedback moves to the agenda: picking rows, dropping with a reason, and the way back";
const LONG_PAGES: Record<string, string> = {
  [ITEM]: "Feedback item already on the agenda, resolved",
  [AGENDA]: "워크스페이스 어젠다: 동기화를 기다리는 메모와 피드백, 승인 목록",
};
const LONG_STATES: Record<string, string> = {
  [`${ITEM} filed`]: "On the agenda under two items, one of them waiting for sync",
  [`${ITEM} resolved`]: "Resolved by its agenda item after the workspace synced back",
  [`${AGENDA} web-waiting`]: "웹에서 남긴 메모와 피드백, 승인이 다음 동기화를 기다리는 상태에서 목록 맨 위에 보일 때",
};
export function longNames(pages: readonly DesignManifestPage[]): DesignManifestPage[] {
  return pages.map((p) => ({
    ...p,
    name: LONG_PAGES[p.entry] ?? p.name,
    ...(p.states ? { states: p.states.map((s) => ({ ...s, label: LONG_STATES[`${p.entry} ${s.key}`] ?? s.label })) } : {}),
  }));
}

// ── A round of two screens in all: one page, its list of feedback shown empty and not.
export const TWO_TITLE = "An empty feedback list says why";
export const TWO_STATES: readonly string[] = ["none", "state-empty"];
export const TWO_PATH: readonly ReviewStep[] = TWO_STATES.map((state) => ({ entry: LIST, state }));
export function twoScreens(pages: readonly DesignManifestPage[]): DesignManifestPage[] {
  return pages
    .filter((p) => p.entry === LIST)
    .map((p) => ({ ...p, states: (p.states ?? []).filter((s) => TWO_STATES.includes(s.key)) }));
}

/** The longest names on a version of its own, for the build's page: what version 2 changed is marked beside them. */
export const PATH_LONG: readonly PathVersion[] = PATH_TWO.map((v) => ({ ...v, title: LONG_TITLE, path: PATH_FULL }));

/** A round's pages in the build's own order, as the host answers them. */
export function roundOf(pages: readonly DesignManifestPage[], entries: readonly string[]): DesignManifestPage[] {
  const listed = pages.filter((p) => entries.includes(p.entry));
  if (listed.length !== entries.length) throw new Error("the made round names a page this build lacks");
  return listed;
}

/** A path as the API reads it: each screen with its page's name and its state's label. A screen the build lacks stops it. */
export function pathRead(pages: readonly DesignManifestPage[], path: readonly ReviewStep[]): PathStep[] {
  return path.map((s) => {
    const page = pages.find((p) => p.entry === s.entry);
    const state = page?.states?.find((x) => x.key === s.state);
    if (!page || (s.state !== null && !state)) throw new Error(`the made path names no screen of the build: ${s.entry} ${s.state}`);
    return { ...s, name: page.name, label: state?.label ?? null };
  });
}

/** The build's page reads the same versions, each by a recorded build's id, so every link resolves in `out/`. */
export function buildVersions(versions: readonly PathVersion[], ids: readonly string[]): DesignBuildVersion[] {
  if (ids.length < versions.length) throw new Error("fewer recorded builds than made versions");
  return versions.map(({ n, at, title, changes, signed }, i) => ({ n, id: ids[i], at, title, changes, signed }));
}
