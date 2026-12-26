import type { DesignBuildVersion, DesignChanges, DesignManifestPage } from "../next/sikstack/design/model";
import type { ReviewVersion } from "../next/sikstack/design/review-model";
import { NOW, PROJECT, RECORDING } from "./recording";

/**
 * A round at the size a phase's design stop reaches, for the review frame and the build's page: **made**, every line of
 * it, over this build's own pages, so each screen opens for real. Four pages and 33 states of a build of 23 pages; six
 * versions, the third signed off (no API answers `signed` yet; the build's row holds `signed_at`).
 */

const project = `/projects/${encodeURIComponent(PROJECT)}/`;
const filed = Object.entries(RECORDING.feedback ?? {}).find(([, f]) => f.agenda.items.length > 0)?.[0];
if (!filed) throw new Error("the recording has no feedback on the agenda");
const HOME = project;
const AGENDA = `${project}workspace/`;
const LIST = "/feedback/";
const ITEM = `${project}feedback/${filed}/`;

export const FULL_TITLE = "Feedback moves to the agenda";
export const FULL_PAGES: readonly string[] = [HOME, AGENDA, LIST, ITEM];
/** Where the round opens: its fullest page, on a state of two digits. */
export const FULL_OPEN = { entry: LIST, state: "member" };
export const FULL_DIALOG = { entry: LIST, state: "confirm-drop" };

const changed = (states: Record<string, string[]>): DesignChanges => ({ pages: Object.keys(states), states });
const ago = (hours: number) => new Date(NOW - hours * 3_600_000).toISOString();

export const FULL_VERSIONS: readonly ReviewVersion[] = [
  { n: 1, at: ago(24 * 9), changes: null, notes: 2 },
  { n: 2, at: ago(24 * 8), changes: changed({ [AGENDA]: ["web-waiting"], [LIST]: ["open", "several"] }), notes: 1 },
  { n: 3, at: ago(24 * 7), changes: changed({ [ITEM]: ["filed"] }), signed: true, notes: 0 },
  { n: 4, at: ago(30), changes: changed({ [LIST]: ["confirm-drop", "dropped"] }), notes: 2 },
  { n: 5, at: ago(5), changes: changed({ [ITEM]: ["filed", "resolved"] }), notes: 1 },
  { n: 6, at: ago(1), changes: changed({ [LIST]: ["confirm-drop", "member"], [ITEM]: ["resolved"] }), notes: 0 },
].map((v) => ({ ...v, title: FULL_TITLE }));

// ── The longest texts: a title of about 80 characters, a page's name of about 45, a state's label of about 60, English
// and Korean.
export const LONG_TITLE = "Feedback moves to the agenda: picking rows, dropping with a reason, and the way back";
const LONG_PAGES: Record<string, string> = {
  [AGENDA]: "워크스페이스 어젠다: 동기화를 기다리는 메모와 피드백, 승인 목록",
  [ITEM]: "Feedback item already on the agenda, resolved",
};
const LONG_STATES: Record<string, string> = {
  [`${AGENDA} web-waiting`]: "웹에서 남긴 메모와 피드백, 승인이 다음 동기화를 기다리는 상태에서 목록 맨 위에 보일 때",
  [`${ITEM} filed`]: "On the agenda under two items, one of them waiting for sync",
  [`${ITEM} resolved`]: "Resolved by its agenda item after the workspace synced back",
};
export const LONG_OPEN = { entry: ITEM, state: "resolved" };
export function longNames(pages: readonly DesignManifestPage[]): DesignManifestPage[] {
  return pages.map((p) => ({
    ...p,
    name: LONG_PAGES[p.entry] ?? p.name,
    ...(p.states ? { states: p.states.map((s) => ({ ...s, label: LONG_STATES[`${p.entry} ${s.key}`] ?? s.label })) } : {}),
  }));
}

/** The build's page reads the same versions, each by a recorded build's id, so every link resolves in `out/`. */
export function fullBuildVersions(ids: readonly string[]): DesignBuildVersion[] {
  if (ids.length < FULL_VERSIONS.length) throw new Error("fewer recorded builds than made versions");
  return FULL_VERSIONS.map(({ n, at, title, changes, signed, notes }, i) => ({
    n,
    id: ids[i],
    at,
    title,
    changes,
    signed,
    notes,
  }));
}
