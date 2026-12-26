// The Design service's rules as pure functions (P77, next version for P170-v1): what a build's row and its viewer
// show, including round titles, grouped version chains, latest-version-first entry, and per-version changed vs
// unchanged page/state partitioning. No React and no I/O.

import { DESIGN } from "@/content/design";

/** Per-version delta relative to the previous version (`design_builds.changes`): null on v1 or when no diff exists. */
export interface DesignChanges {
  pages: string[];
  states?: Record<string, string[]>;
}

/** Chain summary attached to a build in the Design list (`store.list_for_project`). */
export interface DesignVersionSummary {
  n: number;
  total: number;
  latest_id?: string;
}

/** One version in a build's version chain (`GET /app/projects/{id}/design/builds/{build}` → `versions`). */
export interface DesignBuildVersion {
  n: number;
  id: string;
  at: string;
  title?: string | null;
  notes?: number;
  changes?: DesignChanges | null;
  /** The version signed off (`signed_at` on its build). */
  signed?: boolean;
}

/** A build as the members' routes answer it (`_build_json`, `member=True`). */
export interface DesignBuild {
  id: string;
  url: string | null;
  /** Human-readable round title (nullable for legacy/untitled builds). */
  title?: string | null;
  /** Parent build ID in a revision chain, if any. */
  revises?: string | null;
  /** Version chain summary when returned by the server. */
  version?: DesignVersionSummary | null;
  /** Pages and states changed in this version compared to the previous version; null on v1 or no diff data. */
  changes?: DesignChanges | null;
  commit: string | null;
  branch: string | null;
  dirty: boolean | null;
  /** The recording's file in the product repo: `design/data/sample/recording.json`, or one under `design/data/local/`. */
  recording: string | null;
  recording_name: string | null;
  private: boolean;
  size: number;
  files: number;
  pages: number;
  options: boolean;
  published_at: string;
  published_from: string | null;
  share: { on: boolean; url?: string | null };
}

/**
 * A manifest page (`web/design/scripts/build.mjs`): its name, its route in the product, the path it opens at and
 * its states (each a link at `<entry>?state=<key>`; the build's front page lists them). The manifest's first page
 * is the build's front page, `All pages` (`/`). The server answers pages and states in the order their numbers give
 * (`server/design/manifest.py`), and the viewer lists them as they come.
 */
export interface DesignManifestPage {
  name: string;
  route?: string;
  entry: string;
  states?: { key: string; label: string }[];
}

/** A named decision's options page: its entry and each direction, `?direction=<key>` opening one. */
export interface DesignOptions {
  name: string | null;
  entry: string;
  directions: { key: string; label: string; entry: string }[];
}

export interface DesignManifest {
  pages?: DesignManifestPage[];
  options?: DesignOptions;
  /**
   * The pages the round made (`sikstack design-publish --page`): their entries, and the options page's entry last
   * when the round made the options. With one, the build's viewer lists only those pages (and the options only when
   * named), and nothing else of the build; a build published without one has none.
   */
  round?: { pages: string[]; states?: Record<string, string[]>; title?: string | null };
}

/** A build's address in the app: its viewer. Pass `{ exact: true }` when stepping to an earlier version explicitly. */
export function designHref(project: string, build?: string, opts?: { exact?: boolean }): string {
  const list = `/projects/${encodeURIComponent(project)}/design`;
  if (!build) return list;
  const base = `${list}/${encodeURIComponent(build)}`;
  return opts?.exact ? `${base}?exact=1` : base;
}

/**
 * The entries a build's `round` names, in its order (the review order, a repeat dropped), or null when it has no
 * valid one (none, not a list, or no string in it).
 */
function roundNames(manifest: DesignManifest): string[] | null {
  const round = (manifest as { round?: unknown }).round;
  const named =
    round !== null && typeof round === "object" ? (round as { pages?: unknown }).pages : undefined;
  if (!Array.isArray(named)) return null;
  const names = [...new Set(named.filter((e): e is string => typeof e === "string"))];
  return names.length > 0 ? names : null;
}

/**
 * Whether the build's round names its options page (`manifest.options.entry`, which `design-publish --page`
 * records after the pages). Only then does the round's list show the options; a round that does not name them
 * hides them, and a build with no round shows them, as before rounds.
 */
export function roundShowsOptions(manifest: DesignManifest): boolean {
  const names = roundNames(manifest);
  const entry = manifest.options?.entry;
  return names !== null && typeof entry === "string" && names.includes(entry);
}

/**
 * The options page's directions the viewer shows, and so frames: only when the round names the options page, or
 * always when the build has no round. Undefined when the manifest has no options page or the viewer does not show it.
 */
export function shownOptions(manifest: DesignManifest): DesignOptions | undefined {
  if (roundPages(manifest) && !roundShowsOptions(manifest)) return undefined;
  return manifest.options;
}

/**
 * The round's pages: the manifest pages whose entry its `round` names, in the round's order (the review order
 * `design-publish --page` gave; an entry the manifest lacks is ignored); an empty list for a round that names only the options page (`roundShowsOptions`).
 * Null when the build has no round (none, an empty or invalid one, or one naming neither a page the manifest holds
 * nor its options page): then the viewer lists every page, as before rounds.
 */
export function roundPages(manifest: DesignManifest): DesignManifestPage[] | null {
  const names = roundNames(manifest);
  if (names === null) return null;
  const at = (p: DesignManifestPage) => names.indexOf(p.entry);
  const pages = (manifest.pages ?? []).filter((p) => at(p) >= 0).sort((a, b) => at(a) - at(b));
  return pages.length > 0 || roundShowsOptions(manifest) ? pages : null;
}

/**
 * A build's page, opened on the build's own host: the app's open route mints a member ticket and answers a 303
 * there (`src/app/api/design/open/route.ts`). Pass `{ exact: true }` when opening an explicitly selected earlier version.
 */
export function designOpenHref(project: string, build: string, path: string, opts?: { exact?: boolean }): string {
  const q = new URLSearchParams({ project, build, path });
  if (opts?.exact) q.set("exact", "1");
  return `/api/design/open?${q.toString()}`;
}

/**
 * A page's share link: the build's share link (`<design origin>/_share/<token>`), landing on that page
 * (`?next=<entry>`, the entry URL-encoded).
 */
export function pageShareUrl(shareUrl: string, entry: string): string {
  return `${shareUrl}${shareUrl.includes("?") ? "&" : "?"}next=${encodeURIComponent(entry)}`;
}

/** The tallest height a framed direction may ask for, in CSS pixels: a guard against a runaway page. */
export const MAX_FRAME_HEIGHT = 40_000;

/**
 * The height a direction's frame takes from a `message` event, or null to change nothing.
 */
export function framedHeight(
  e: { source: unknown; origin: string; data: unknown },
  own: { window: unknown; origin: string | null },
): number | null {
  if (!own.origin || own.window === null || own.window === undefined) return null;
  if (e.source !== own.window || e.origin !== own.origin) return null;
  const v =
    e.data !== null && typeof e.data === "object"
      ? (e.data as { designHeight?: unknown }).designHeight
      : undefined;
  if (typeof v !== "number" || !Number.isFinite(v) || v <= 0) return null;
  return Math.min(Math.ceil(v), MAX_FRAME_HEIGHT);
}

/** A commit's short form: its first 7 characters. */
export function shortCommit(commit: string | null): string | null {
  return commit ? commit.slice(0, 7) : null;
}

/**
 * A build's display title: its human-readable round title when present (trimmed), else the fallback
 * `Build <short commit>` (or id prefix when commit is absent). `fallback` is true when no title was set.
 */
export function roundTitle(build: Pick<DesignBuild, "id" | "commit" | "title">): {
  text: string;
  fallback: boolean;
} {
  const trimmed = typeof build.title === "string" ? build.title.trim() : "";
  if (trimmed !== "") return { text: trimmed, fallback: false };
  return { text: DESIGN.buildTitle(shortCommit(build.commit) ?? build.id.slice(0, 8)), fallback: true };
}

/** A build's title string: human-readable title when set, else `Build <short commit>`. */
export function buildTitle(build: Pick<DesignBuild, "id" | "commit" | "title">): string {
  return roundTitle(build).text;
}

/** The recording, in a word: the sample's, or Private for a real project's. */
export function recordingWord(build: Pick<DesignBuild, "private" | "recording_name">): string {
  if (build.private) return DESIGN.private;
  if (!build.recording_name || build.recording_name === "sample") return DESIGN.sample;
  return build.recording_name;
}

/** A row in the grouped Design list: the latest build in its version chain, plus its chain's version count. */
export interface DesignListRow {
  build: DesignBuild;
  version: { n: number; total: number };
}

/**
 * Groups builds into one row per version chain (newest first), entering the newest build of each chain.
 * If the server already returned grouped rows carrying `version: { n, total }`, preserves them; if given a flat
 * list linked by `revises`, collapses each chain to its newest build.
 */
export function groupBuildChains(builds: readonly DesignBuild[]): DesignListRow[] {
  if (builds.length === 0) return [];
  const byId = new Map(builds.map((b) => [b.id, b]));
  // Any build that another build revises is superseded in the flat list.
  const revisedBy = new Map<string, string[]>();
  for (const b of builds) {
    if (b.revises && byId.has(b.revises)) {
      const children = revisedBy.get(b.revises) ?? [];
      children.push(b.id);
      revisedBy.set(b.revises, children);
    }
  }
  const rows: DesignListRow[] = [];
  for (const b of builds) {
    if (revisedBy.has(b.id)) continue;
    // Count ancestors if server didn't provide `version`.
    let total = b.version?.total ?? 1;
    let n = b.version?.n ?? total;
    if (!b.version && b.revises) {
      let count = 1;
      const seen = new Set<string>([b.id]);
      let cur: DesignBuild | undefined = b;
      while (cur?.revises && byId.has(cur.revises) && !seen.has(cur.revises)) {
        seen.add(cur.revises);
        cur = byId.get(cur.revises);
        count += 1;
      }
      total = count;
      n = count;
    }
    rows.push({ build: b, version: { n, total } });
  }
  return rows;
}

/** Counts changed pages and changed states in a `DesignChanges` object; null when absent or empty. */
export function changeStats(changes: DesignChanges | null | undefined): { pages: number; states: number } | null {
  if (!changes) return null;
  const pageSet = new Set(changes.pages ?? []);
  let states = 0;
  if (changes.states) {
    for (const [entry, keys] of Object.entries(changes.states)) {
      if (keys.length > 0) {
        pageSet.add(entry);
        states += new Set(keys).size;
      }
    }
  }
  if (pageSet.size === 0) return null;
  return { pages: pageSet.size, states };
}

/** Checks whether a page entry is marked changed in `changes`. */
export function isPageChanged(entry: string, changes: DesignChanges | null | undefined): boolean {
  if (!changes) return false;
  if (changes.pages.includes(entry)) return true;
  return (changes.states?.[entry]?.length ?? 0) > 0;
}

/**
 * Splits pages into `changed` and `unchanged` (each preserving review order) when `changes` marks at least one
 * page in the list; returns null when `changes` is absent or marks no listed page.
 */
export function partitionPagesByChanges(
  pages: readonly DesignManifestPage[],
  changes: DesignChanges | null | undefined,
): { changed: DesignManifestPage[]; unchanged: DesignManifestPage[] } | null {
  if (!changes) return null;
  const changed: DesignManifestPage[] = [];
  const unchanged: DesignManifestPage[] = [];
  for (const p of pages) {
    if (isPageChanged(p.entry, changes)) changed.push(p);
    else unchanged.push(p);
  }
  return changed.length > 0 ? { changed, unchanged } : null;
}

/**
 * Splits a page's states into `changed` and `unchanged` when `changes.states[page.entry]` names at least one valid
 * state of the page; returns null otherwise.
 */
export function partitionPageStatesByChanges(
  page: DesignManifestPage,
  changes: DesignChanges | null | undefined,
): { changed: NonNullable<DesignManifestPage["states"]>; unchanged: NonNullable<DesignManifestPage["states"]> } | null {
  const states = page.states ?? [];
  const keys = changes?.states?.[page.entry];
  if (states.length === 0 || !Array.isArray(keys) || keys.length === 0) return null;
  const changed = [...new Set(keys)].flatMap((k) => states.find((s) => s.key === k) ?? []);
  if (changed.length === 0) return null;
  const changedSet = new Set(changed.map((s) => s.key));
  return { changed, unchanged: states.filter((s) => !changedSet.has(s.key)) };
}
