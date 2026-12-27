// The design review frame's rules as pure functions: the frame's pages and where the open
// one sits among them, per-version changed vs unchanged state tiers harmonized with round states, a note's plain text
// and the pins it mentions, a design's versions, what the frame makes of an address the framed page asks for, and the
// frame's own addresses on the design host (`/_review/`, `web/review`). No React and no I/O.

import { DESIGN } from "@/content/design";
import {
  isPageChanged,
  roundPages,
  type DesignChanges,
  type DesignManifest,
  type DesignManifestPage,
} from "./model";

/** Where a pin sits: the element a CSS selector finds in the framed page; with `text`, the first match holding it. */
export interface PinAnchor {
  css: string;
  text?: string;
}

/**
 * A pin: its number (`@N`, counted across the whole build, so a number never means two things), the page and the
 * state it was placed on, and the element it marks.
 */
export interface ReviewPin {
  n: number;
  entry: string;
  /** The page's state key, or null on a page without states. */
  state: string | null;
  anchor: PinAnchor;
}

/** Who wrote a note: a member under their account's name, or a share-link visitor under the name they gave. */
export interface ReviewAuthor {
  name: string;
  guest: boolean;
}

/** A sent note: one plain text that mentions pins as `@N`. `mine` marks the reader's own (the API's to say). */
export interface ReviewNote {
  id: string;
  by: ReviewAuthor;
  at: string;
  text: string;
  mine?: boolean;
}

/** Who is looking: a member, or a visitor who may not have given a name yet. */
export type ReviewViewer =
  | { kind: "member"; name: string; account: string }
  | { kind: "guest"; name: string | null };

/**
 * One published version of a design: a build's place among the builds of the same design (1 is the first; a publish
 * after feedback is the next), when it was published, how many notes reviewers left on it, its optional title, and
 * what changed relative to the previous version (`null` on v1 or unflagged builds).
 */
export interface ReviewVersion {
  n: number;
  at: string;
  notes: number;
  title?: string | null;
  changes?: DesignChanges | null;
  /** The reader cannot open it: a share-link visitor, on a version whose share link is off. */
  closed?: boolean;
  /** The version signed off. */
  signed?: boolean;
}

/** The widths the frame lays its page out at: the window's own, a tablet's (768 px) and a phone's (375 px). */
export const DEVICES = ["desktop", "tablet", "phone"] as const;
export type ReviewDevice = (typeof DEVICES)[number];

/**
 * A click the design does not cover.
 */
export interface ReviewAway {
  kind: "lacks" | "round" | "out";
  label: string | null;
  where: string;
}

/** What the frame makes of an address the framed page asks for. */
export type Reach =
  | { kind: "own" }
  | { kind: "page"; entry: string; state: string | null }
  | { kind: ReviewAway["kind"]; where: string };

/**
 * A path decoded once, as the design host reads one (`server/design/pages.py`), or null when it does not decode. A
 * browser's `location` is always encoded and a manifest may write an entry either way, so two paths are compared decoded.
 */
export function plainPath(path: string): string | null {
  try {
    return decodeURIComponent(path);
  } catch {
    return null;
  }
}

/** A path as the frame compares it: decoded (as written when it does not decode), with no slash at its end. */
export function pathKey(path: string): string {
  return (plainPath(path) ?? path).replace(/\/+$/, "") || "/";
}

/** Whether the framed page is at `src` (`reviewSrc`): the same path decoded, and the same query however it is encoded. */
export function standsAt(at: Pick<Location, "pathname" | "search">, src: string): boolean {
  const [path, ...query] = src.split("?");
  const plain = plainPath(path);
  const pairs = (search: string) => new URLSearchParams(search).toString();
  return plain !== null && plainPath(at.pathname) === plain && pairs(at.search) === pairs(query.join("?"));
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

/** The numbers a note's text mentions, in the order written, each once. */
export function mentions(text: string): number[] {
  return [...new Set([...text.matchAll(/@(\d+)/g)].map((m) => Number(m[1])))];
}

/** A note's text cut at its mentions: runs of text, and the pins `known` holds (an `@N` it lacks stays text). */
export function noteParts(text: string, known: ReadonlySet<number>): ({ text: string } | { pin: number })[] {
  const parts: ({ text: string } | { pin: number })[] = [];
  let from = 0;
  for (const m of text.matchAll(/@(\d+)/g)) {
    const n = Number(m[1]);
    if (!known.has(n)) continue;
    if (m.index > from) parts.push({ text: text.slice(from, m.index) });
    parts.push({ pin: n });
    from = m.index + m[0].length;
  }
  if (from < text.length) parts.push({ text: text.slice(from) });
  return parts;
}

/**
 * A draft's pins moved past the sent ones when a reread of the build's notes brought a sent pin under a number the
 * draft already uses.
 */
export function draftPast(
  text: string,
  drafts: readonly ReviewPin[],
  sent: readonly ReviewPin[],
): { text: string; pins: ReviewPin[]; caret: (at: number) => number } | null {
  const taken = new Set(sent.map((p) => p.n));
  if (!drafts.some((p) => taken.has(p.n))) return null;
  let next = Math.max(0, ...sent.map((p) => p.n), ...drafts.map((p) => p.n)) + 1;
  const moved = new Map<number, number>();
  for (const p of drafts) if (taken.has(p.n)) moved.set(p.n, next++);
  const edits: { from: number; to: number; grew: number }[] = [];
  let out = "";
  let from = 0;
  for (const m of text.matchAll(/@(\d+)/g)) {
    const to = moved.get(Number(m[1]));
    if (to === undefined) continue;
    const put = `@${to}`;
    out += text.slice(from, m.index) + put;
    edits.push({ from: m.index, to: m.index + m[0].length, grew: put.length - m[0].length });
    from = m.index + m[0].length;
  }
  out += text.slice(from);
  const caret = (at: number) => {
    let shift = 0;
    for (const e of edits) {
      if (at <= e.from) break;
      if (at < e.to) return e.to + shift + e.grew;
      shift += e.grew;
    }
    return at + shift;
  };
  return {
    text: out,
    pins: drafts.map((p) => {
      const to = moved.get(p.n);
      return to === undefined ? p : { ...p, n: to };
    }),
    caret,
  };
}

/** The text with `@N` put in at the caret, a space kept on each side of it. */
export function withMention(text: string, caret: number, n: number): { text: string; caret: number } {
  const at = Math.max(0, Math.min(caret, text.length));
  const before = text.slice(0, at);
  const after = text.slice(at);
  const lead = before === "" || /\s$/.test(before) ? "" : " ";
  const tail = /^\s/.test(after) ? "" : " ";
  const put = `${lead}@${n}${tail}`;
  return { text: before + put + after, caret: at + put.length };
}

/** A name of 1 to 60 characters once trimmed (the design host's `MAX_NAME`). */
export function nameOk(draft: string): boolean {
  const name = draft.trim();
  return name.length >= 1 && name.length <= 60;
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
  options: { name: string; entry: string; directions: { label: string; entry: string }[] } | null;
  shared: boolean;
  viewer: ReviewViewer;
  versions?: { open: number; list: ReviewBuildVersion[] } | null;
}

export interface ReviewBuildVersion {
  n: number;
  build: string;
  at: string;
  title?: string | null;
  notes: number;
  changes?: DesignChanges | null;
  signed?: boolean;
  frame: string | null;
}

/** Whether the build on screen is an earlier version of its design: another version is newer. Its notes are read only. */
export function isEarlier(build: Pick<ReviewBuild, "versions">): boolean {
  const versions = build.versions;
  if (!versions || versions.list.length < 2) return false;
  return versions.open < versions.list[versions.list.length - 1].n;
}

/** The frame's address on a version, keeping the page and state on screen and the width in use. */
export function versionHref(
  version: ReviewBuildVersion,
  open: { entry: string; state: string | null },
  device: ReviewDevice = "desktop",
): string | null {
  if (version.frame === null) return null;
  if (version.frame === REVIEW_PREFIX) return reviewHref(open.entry, open.state, device);
  const page = `page=${encodeURIComponent(open.entry)}`;
  const state = open.state === null ? "" : `&state=${encodeURIComponent(open.state)}`;
  return `${version.frame}${version.frame.includes("?") ? "&" : "?"}${page}${state}${widthPart(device)}`;
}

export const REVIEW_PREFIX = "/_review/";
export const REVIEW_READ = "/_review/api/build";

/** The frame's own address: a page, its state, and the width when it is not the window's own. */
export function reviewHref(entry: string, state: string | null, device: ReviewDevice = "desktop"): string {
  const page = `${REVIEW_PREFIX}?page=${encodeURIComponent(entry)}`;
  return `${page}${state === null ? "" : `&state=${encodeURIComponent(state)}`}${widthPart(device)}`;
}

const widthPart = (device: ReviewDevice) => (device === "desktop" ? "" : `&width=${device}`);

/** The width the frame's address names; the window's own when it names none this frame knows. */
export function deviceFrom(query: URLSearchParams): ReviewDevice {
  return DEVICES.find((d) => d === query.get("width")) ?? "desktop";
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
): { entry: string; state: string | null } | null {
  if (pages.length === 0) return null;
  const asked = query.get("page");
  const matched = asked !== null ? pages.find((p) => pathKey(p.entry) === pathKey(asked)) : undefined;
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

// -- reviewers' notes on the design host (`server/design/notes.py`) ----------------------------------------------

export const REVIEW_NOTES = "/_review/api/notes";

export interface ReviewNoteWrite {
  text: string;
  pins: ReviewPin[];
  name?: string;
}

export interface ReviewNotesRead {
  notes: ReviewNote[];
  pins: ReviewPin[];
}

export const NOTE_MAX = 2000;
export const ANCHOR_WORDS_MAX = 80;
export const ANCHOR_CSS_MAX = 1000;

const ANCHOR_FOLD = /[\s\x00-\x1f\x7f\x85]+/g;
const LONE_SURROGATE = /[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/g;

export function anchorWords(text: string | null | undefined): string | undefined {
  const words = (text ?? "").replace(LONE_SURROGATE, "").replace(ANCHOR_FOLD, " ").trim();
  return words === "" ? undefined : Array.from(words).slice(0, ANCHOR_WORDS_MAX).join("");
}

const CSS_REFUSED = /[\x00-\x08\x0a-\x1f\x7f\x85\u2028\u2029]/;

export function pinPathOk(css: string): boolean {
  if (css.trim() === "" || Array.from(css).length > ANCHOR_CSS_MAX || CSS_REFUSED.test(css)) return false;
  return css.replace(LONE_SURROGATE, "") === css;
}

export const PIN_REFUSED = "This element sits too deep in the page to pin. Pin the block around it.";

export async function refusal(res: Response, fallback: string): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === "string" && body.detail.trim() !== "") return body.detail;
  } catch {
    // Not JSON (the host's refusal page): the frame's own words.
  }
  return fallback;
}

export const HIDE_DESIGN_STATES = "[data-design-states]{display:none!important}";
