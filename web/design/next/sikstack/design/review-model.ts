// The design review frame's rules as pure functions (next version for P170-v1): the frame's pages and where the open
// one sits among them, per-version changed vs unchanged state tiers harmonized with round states, a design's versions,
// what the frame makes of an address the framed page asks for, and the frame's own addresses on the design host
// (`/_review/`, `web/review`). No React and no I/O.

import { DESIGN } from "../../content/design";
import {
  isPageChanged,
  roundPages,
  type DesignChanges,
  type DesignManifest,
  type DesignManifestPage,
} from "./model";

/**
 * One published version of a design: a build's place among the builds of the same design (1 is the first; a publish
 * after feedback is the next), when it was published, its optional title, and what changed relative to the previous version (`null` on v1 or unflagged builds).
 */
export interface ReviewVersion {
  n: number;
  at: string;
  title?: string | null;
  changes?: DesignChanges | null;
  /** The design was signed off at this version. */
  signed?: boolean;
  /** The reader cannot open it: a share-link visitor, on a version whose share link is off. */
  closed?: boolean;
}

/**
 * A click the design does not cover, an address naming a screen this version does not have (`gone`), or a move from
 * another version's path to a screen that is on no path here (`off`).
 */
export interface ReviewAway {
  kind: "lacks" | "round" | "out" | "gone" | "off";
  label: string | null;
  where: string;
}

/** What the frame makes of an address the framed page asks for. */
export type Reach =
  | { kind: "own" }
  | { kind: "page"; entry: string; state: string | null }
  | { kind: Exclude<ReviewAway["kind"], "gone" | "off">; where: string };

/** A path as the frame compares it: decoded, with no slash at its end. */
export function pathKey(path: string): string {
  let plain = path;
  try {
    plain = decodeURI(path);
  } catch {
    // A path that does not decode is compared as written.
  }
  return plain.replace(/\/+$/, "") || "/";
}

/** One state of a page, as the manifest lists it. */
export type PageState = NonNullable<DesignManifestPage["states"]>[number];

/**
 * The states a round names, by page entry, each in the round's order (`manifest.round.states`).
 */
export type RoundStates = Readonly<Record<string, readonly string[]>>;

/** A page's states as its menu lists them when the round names some: the round's, then the page's others. */
export interface StateSections {
  round: PageState[];
  rest: PageState[];
}

/**
 * The two sections of a page's states when only round states apply (no per-version change split).
 */
export function stateSections(states: PageState[], named: readonly string[] | null | undefined): StateSections | null {
  if (!Array.isArray(named)) return null;
  const round = [...new Set(named)].flatMap((key) => states.find((s) => s.key === key) ?? []);
  if (round.length === 0) return null;
  return { round, rest: states.filter((s) => !round.includes(s)) };
}

/**
 * Per-version state tiers harmonized with round scope:
 * - `changed`: states changed in the current version (first in menu and walk order when non-empty).
 * - `unchanged`: remaining round states (when `hasRound`), or remaining page states (when `!hasRound`).
 * - `rest`: page states outside the round (populated only when `hasRound`).
 */
export interface StateTiers {
  changed: PageState[];
  unchanged: PageState[];
  rest: PageState[];
  hasRound: boolean;
}

/**
 * Partitions a page's states into up to three tiers (`Changed in vN` → `Unchanged in this round` / `Unchanged` →
 * `Not in this round`). Returns `null` when neither round states nor changed states apply (menu renders one list).
 */
export function stateTiers(
  states: PageState[],
  roundNamed: readonly string[] | null | undefined,
  changedNamed: readonly string[] | null | undefined,
): StateTiers | null {
  const round = Array.isArray(roundNamed)
    ? [...new Set(roundNamed)].flatMap((key) => states.find((s) => s.key === key) ?? [])
    : [];
  const rawChanged = Array.isArray(changedNamed)
    ? [...new Set(changedNamed)].flatMap((key) => states.find((s) => s.key === key) ?? [])
    : [];
  const hasRound = round.length > 0;
  if (!hasRound && rawChanged.length === 0) return null;

  if (rawChanged.length === 0) {
    // Only round states apply: exact existing two-section split (`This round` / `Not in this round`).
    const roundSet = new Set(round.map((s) => s.key));
    return {
      changed: [],
      unchanged: round,
      rest: states.filter((s) => !roundSet.has(s.key)),
      hasRound: true,
    };
  }

  // Order changed states: round states first (in round order), then any extra changed states.
  const changedKeySet = new Set(rawChanged.map((s) => s.key));
  const changed = hasRound
    ? [
        ...round.filter((s) => changedKeySet.has(s.key)),
        ...rawChanged.filter((s) => !round.some((r) => r.key === s.key)),
      ]
    : rawChanged;

  if (hasRound) {
    const roundSet = new Set(round.map((s) => s.key));
    return {
      changed,
      unchanged: round.filter((s) => !changedKeySet.has(s.key)),
      rest: states.filter((s) => !roundSet.has(s.key) && !changedKeySet.has(s.key)),
      hasRound: true,
    };
  }

  return {
    changed,
    unchanged: states.filter((s) => !changedKeySet.has(s.key)),
    rest: [],
    hasRound: false,
  };
}

/** Where a step stops: a page in one of its states, or a page without states. */
export interface ReviewStep {
  entry: string;
  state: string | null;
}

/**
 * What `Changed` walks, in review order: each changed page's changed states, or, when the version names none of them,
 * the states its walk already has (the round's, else all); and how many states the listed pages hold in all. Null when
 * nothing is marked changed or nothing would be left out, so there is no choice to offer.
 */
export function changedSteps(
  pages: readonly DesignManifestPage[],
  roundStates: RoundStates | null | undefined,
  changes: DesignChanges | null | undefined,
): { changed: ReviewStep[]; all: number } | null {
  const changed: ReviewStep[] = [];
  let all = 0;
  for (const page of pages) {
    const states = page.states ?? [];
    all += Math.max(1, states.length);
    if (!isPageChanged(page.entry, changes)) continue;
    const tiers = stateTiers(states, roundStates?.[page.entry], changes?.states?.[page.entry]);
    const marked = tiers ? (tiers.changed.length > 0 ? tiers.changed : tiers.unchanged) : states;
    if (marked.length === 0) changed.push({ entry: page.entry, state: null });
    for (const s of marked) changed.push({ entry: page.entry, state: s.key });
  }
  return changed.length > 0 && changed.length < all ? { changed, all } : null;
}

/** A screen of a build's path, with its page's name and its state's label (the host's read, `path`). */
export interface PathStep extends ReviewStep {
  name: string;
  label: string | null;
}

/** The short line a version is walked by first: its path, or, without one, what it changed. */
export interface ShortLine {
  kind: "path" | "changed";
  steps: readonly ReviewStep[];
}

export function shortLine(
  pages: readonly DesignManifestPage[],
  path: readonly ReviewStep[] | null | undefined,
  roundStates: RoundStates | null | undefined,
  changes: DesignChanges | null | undefined,
): ShortLine | null {
  if (path && path.length > 0) return { kind: "path", steps: path };
  const c = changedSteps(pages, roundStates, changes);
  return c ? { kind: "changed", steps: c.changed } : null;
}

/** What `All` walks: every screen of the listed pages, page by page (the states a stored round names, where it names any). */
export function allSteps(
  pages: readonly DesignManifestPage[],
  roundStates?: RoundStates | null,
): ReviewStep[] {
  return pages.flatMap((page): ReviewStep[] => {
    const states = stateTiers(page.states ?? [], roundStates?.[page.entry], null)?.unchanged ?? page.states ?? [];
    return states.length === 0
      ? [{ entry: page.entry, state: null }]
      : states.map((s) => ({ entry: page.entry, state: s.key }));
  });
}

/** A step's place on a line, or -1. */
export function placeOf(steps: readonly ReviewStep[], open: ReviewStep): number {
  return steps.findIndex((s) => s.entry === open.entry && s.state === open.state);
}

/** A line's screens under their pages: a new part each time the line comes to another page, each screen with its place. */
export function lineParts(
  steps: readonly ReviewStep[],
): { entry: string; screens: { state: string | null; at: number }[] }[] {
  const parts: { entry: string; screens: { state: string | null; at: number }[] }[] = [];
  steps.forEach((s, at) => {
    const last = parts[parts.length - 1];
    if (last?.entry === s.entry) last.screens.push({ state: s.state, at });
    else parts.push({ entry: s.entry, screens: [{ state: s.state, at }] });
  });
  return parts;
}

/** Whether the version changed this screen: its state, or, on a page without states, the page. */
export function screenChanged(step: ReviewStep, changes: DesignChanges | null | undefined): boolean {
  if (step.state === null) return isPageChanged(step.entry, changes);
  return changes?.states?.[step.entry]?.includes(step.state) ?? false;
}

/** The change to go to from a page and state that is none: the page's own first, else the next page's, else the first. */
export function nearestChange(
  steps: readonly ReviewStep[],
  pages: readonly DesignManifestPage[],
  entry: string,
): ReviewStep {
  const at = (e: string) => pages.findIndex((p) => p.entry === e);
  return steps.find((s) => at(s.entry) >= at(entry)) ?? steps[0];
}

/**
 * The state a page opens on: the first state changed in this version when present, else the first the round names
 * of it, else the page's first; null on a page without states.
 */
export function firstState(
  page: DesignManifestPage,
  roundStates?: RoundStates | null,
  changes?: DesignChanges | null,
): string | null {
  const states = page.states ?? [];
  const tiers = stateTiers(states, roundStates?.[page.entry], changes?.states?.[page.entry]);
  const primary = tiers ? [...tiers.changed, ...tiers.unchanged] : states;
  return (primary[0] ?? states[0])?.key ?? null;
}

/**
 * Where a link of the framed page leads.
 */
export function reach(
  href: string,
  from: string,
  open: { entry: string; state: string | null },
  pages: DesignManifestPage[],
  drawn: (path: string) => boolean,
  roundStates?: RoundStates | null,
  changes?: DesignChanges | null,
): Reach {
  let base: URL;
  let to: URL;
  try {
    base = new URL(from);
    to = new URL(href, base);
  } catch {
    return { kind: "own" };
  }
  if (to.protocol === "javascript:") return { kind: "own" };
  if (to.origin !== base.origin) {
    const web = to.protocol === "http:" || to.protocol === "https:";
    return { kind: "out", where: web ? to.host + (to.pathname === "/" ? "" : to.pathname) : to.href };
  }
  const key = pathKey(to.pathname);
  const page = pages.find((p) => pathKey(p.entry) === key);
  if (!page) return { kind: drawn(key) ? "round" : "lacks", where: key };
  const state = page.states?.find((s) => s.key === to.searchParams.get("state"))?.key ?? null;
  if (page.entry !== open.entry)
    return { kind: "page", entry: page.entry, state: state ?? firstState(page, roundStates, changes) };
  return state === null || state === open.state ? { kind: "own" } : { kind: "page", entry: page.entry, state };
}

/**
 * The pages the frame's drawer lists, in review order: the round's when the build has one (`roundPages`), else every
 * page of the manifest.
 */
export function framePages(manifest: DesignManifest): { round: boolean; pages: DesignManifestPage[] } {
  const round = roundPages(manifest);
  return round ? { round: true, pages: round } : { round: false, pages: manifest.pages ?? [] };
}

/** The frame's words (`DESIGN.review`). */
export const REVIEW = DESIGN.review;

// -- the frame on the design host: its read, its addresses, and what the build draws -------------------------------

export interface ReviewBuild {
  title: string;
  /** True when `title` is the `Build <short commit>` fallback (no human-readable title was set). */
  titleFallback?: boolean;
  pages: DesignManifestPage[];
  round: { pages: string[]; states?: Record<string, string[]> } | null;
  /** Per-version changed pages & states vs the previous version; null on v1 or unflagged builds. */
  changes?: DesignChanges | null;
  /** The version's path, each screen one the build has, or null. */
  path?: PathStep[] | null;
  options: { name: string; entry: string; directions: { label: string; entry: string }[] } | null;
  versions?: { open: number; list: ReviewBuildVersion[] } | null;
}

export interface ReviewBuildVersion {
  n: number;
  build: string;
  at: string;
  title?: string | null;
  changes?: DesignChanges | null;
  signed?: boolean;
  frame: string | null;
}

/** Marks an address that moves a person from one version's path to another version (`fromPath` of the frame). */
export const FROM_PATH = "walked";

/** The frame's address on a version, keeping the page and state on screen, and that they were on the path. */
export function versionHref(
  version: ReviewBuildVersion,
  open: { entry: string; state: string | null },
  onPath = false,
): string | null {
  if (version.frame === null) return null;
  const walked = onPath ? `&${FROM_PATH}=1` : "";
  if (version.frame === REVIEW_PREFIX) return `${reviewHref(open.entry, open.state)}${walked}`;
  const page = `page=${encodeURIComponent(open.entry)}`;
  const state = open.state === null ? "" : `&state=${encodeURIComponent(open.state)}`;
  return `${version.frame}${version.frame.includes("?") ? "&" : "?"}${page}${state}${walked}`;
}

export const REVIEW_PREFIX = "/_review/";
export const REVIEW_READ = "/_review/api/build";

export function reviewHref(entry: string, state: string | null): string {
  const page = `${REVIEW_PREFIX}?page=${encodeURIComponent(entry)}`;
  return state === null ? page : `${page}&state=${encodeURIComponent(state)}`;
}

export function reviewSrc(entry: string, state: string | null): string {
  if (state === null) return entry;
  return `${entry}${entry.includes("?") ? "&" : "?"}state=${encodeURIComponent(state)}`;
}

/**
 * The default page to land on: the first page marked changed in `changes` (matching `changes.pages` or non-empty
 * `changes.states[entry]` in review order), else `pages[0]`; mirrors `server/design/review.py`'s `_first_page`.
 */
export function defaultPage(pages: DesignManifestPage[], changes?: DesignChanges | null): DesignManifestPage | null {
  if (pages.length === 0) return null;
  return pages.find((p) => isPageChanged(p.entry, changes)) ?? pages[0];
}

export function openFrom(
  pages: DesignManifestPage[],
  query: URLSearchParams,
  roundStates?: RoundStates | null,
  changes?: DesignChanges | null,
  path?: readonly ReviewStep[] | null,
): { entry: string; state: string | null } | null {
  if (pages.length === 0) return null;
  const asked = query.get("page");
  const matched = asked !== null ? pages.find((p) => pathKey(p.entry) === pathKey(asked)) : undefined;
  if (matched === undefined && path && path.length > 0) return { entry: path[0].entry, state: path[0].state };
  const page = matched ?? defaultPage(pages, changes)!;
  const states = page.states ?? [];
  const askedState = matched !== undefined ? query.get("state") : null;
  const state =
    (askedState !== null ? states.find((s) => s.key === askedState)?.key : undefined) ??
    firstState(page, roundStates, changes);
  return { entry: page.entry, state };
}

export function drawnBy(build: Pick<ReviewBuild, "pages" | "options">): (path: string) => boolean {
  const paths = new Set<string>();
  const add = (entry: string) => paths.add(pathKey(entry.split(/[?#]/, 1)[0]));
  for (const p of build.pages) add(p.entry);
  if (build.options) {
    add(build.options.entry);
    for (const d of build.options.directions) add(d.entry);
  }
  return (path) => paths.has(path);
}

export const HIDE_DESIGN_STATES = "[data-design-states]{display:none!important}";
