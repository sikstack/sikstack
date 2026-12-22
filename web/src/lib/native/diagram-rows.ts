/**
 * The row kinds' numbers (P30.S18; `03-diagrams` round 01, build prompt "Stack", "Timeline", "Chart" and "Size").
 *
 * A port of the signed canvas's `dgrows.js` (`buildStack`, `buildTimeline`, `buildChart`): which layer is lifted,
 * where each timeline bar and mark sits and in which row, the chart's y range and round ticks, where each bar, line
 * point and interval lies as a percentage of its plot, which end labels are pushed apart, and the data table that
 * stands in for the drawing. Plain numbers and strings out; `diagram-kinds.tsx` turns them into HTML. Pure: no DOM, no
 * React, no I/O. Text widths are the faces' advance widths (`diagram-text.ts`), so the same source always gives the
 * same numbers.
 */

import { CHAPTER } from "@/content";

import { r1, TONES } from "./diagram-layout";
import { BROAD_COLUMN, NARROW_COLUMN, WIDE_COLUMN } from "./diagram-score";
import { isKo, measure, SMALL, SMALL_B } from "./diagram-text";

type Rec = Record<string, unknown>;
const isRec = (v: unknown): v is Rec =>
  typeof v === "object" && v !== null && !Array.isArray(v);
const str = (v: unknown): string | null => (typeof v === "string" ? v : null);
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const recs = (v: unknown): Rec[] => arr(v).filter(isRec);
const finite = (n: number): number => (Number.isFinite(n) ? n : 0);
const rr = (n: number): number => r1(finite(n));

/** A tone, or `fallback` (a chart series falls back to `series-<n>` by its position). */
export function toneOr(t: unknown, fallback: string = "default"): string {
  return typeof t === "string" && TONES.includes(t) ? t : fallback;
}
/** Hangul text carries `lang="ko"`, so it takes keep-all and the Hangul face. */
export const langOf = (t: string): "ko" | undefined =>
  isKo(t) ? "ko" : undefined;

/** A value as drawn: a minus is U+2212, thousands take a comma, other values keep one decimal at most. */
export function fmt(v: unknown): string {
  if (v === null || v === undefined || typeof v === "boolean") return "";
  const n = Number(v);
  if (!Number.isFinite(n)) return "";
  const s =
    Math.abs(n) >= 1000
      ? Math.round(n).toLocaleString("en-US")
      : String(Math.round(n * 10) / 10);
  return s.replace("-", "−");
}

function niceStep(span: number, count: number): number {
  const raw = span / Math.max(1, count);
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  const n = raw / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}
/** About `count` round ticks that cover `[lo, hi]`. */
export function niceTicks(lo: number, hi: number, count: number = 5): number[] {
  if (!(hi > lo)) hi = lo + 1;
  const st = niceStep(hi - lo, count);
  const a = Math.floor(lo / st) * st;
  const b = Math.ceil(hi / st) * st;
  const out: number[] = [];
  for (let v = a; v <= b + st / 1e6; v += st) out.push(Math.round(v / st) * st);
  return out;
}

/**
 * Labels at the plot's right end, by height (`endQ`, % of the plot): pushed apart top down so no two overlap (1.1em
 * at the default size is 7.5% of a 13em plot, so 9.5% leaves a gap), then pulled back inside the plot's height.
 */
export function nudge<T extends { endQ: number }>(list: T[]): void {
  const ends = list.slice().sort((a, b) => b.endQ - a.endQ);
  const gap = 9.5;
  for (let k = 1; k < ends.length; k++)
    if (ends[k - 1].endQ - ends[k].endQ < gap)
      ends[k].endQ = ends[k - 1].endQ - gap;
  const low = ends.length ? ends[ends.length - 1].endQ : 0;
  if (low < 0) for (const e of ends) e.endQ -= low;
}

// --- stack -------------------------------------------------------------------------

export interface StackLayer {
  label: string;
  lang: "ko" | undefined;
  tone: string;
  items: { t: string; lang: "ko" | undefined }[];
  /** A muted layer inside a layer of a hue tone draws its border in the default line. */
  lift: boolean;
  /** Nested only: the outer layer's name, for the visually hidden "Inside {outer}: ". */
  inside: string | null;
}
export interface StackModel {
  layers: StackLayer[];
  nested: boolean;
}

export function buildStack(d: Rec): StackModel {
  const nested = d.nested === true;
  const layers: StackLayer[] = recs(d.layers).map((l) => ({
    label: str(l.label) ?? "",
    lang: langOf(str(l.label) ?? ""),
    tone: toneOr(l.tone),
    items: arr(l.items)
      .filter((x): x is string => typeof x === "string")
      .map((t) => ({ t, lang: langOf(t) })),
    lift: false,
    inside: null,
  }));
  layers.forEach((l, k) => {
    // nested, a layer sits on its parent's tint; a muted layer inside a coloured one draws its border in the default
    // line, because the muted line measures under 3:1 on a coloured tint in dark and sepia
    const parent = nested && k > 0 ? layers[k - 1].tone : null;
    l.lift =
      l.tone === "muted" &&
      parent !== null &&
      parent !== "default" &&
      parent !== "muted";
    l.inside = nested && k > 0 ? layers[k - 1].label : null;
  });
  return { layers, nested };
}

// --- timeline ----------------------------------------------------------------------

/** The track's width at the timeline's narrowest (its minimum width), px at the default size. */
const TL_MIN_TRACK = 280;

/**
 * Where a timeline label sits on its line under the bar (or beside its mark), so it is never cut by the track:
 * `start` starts at the bar's start (or just past the mark), `end` ends at the bar's end (or just before the mark),
 * `shift` starts at the bar's start moved left by `k`% of its own width (a label longer than the room on either
 * side, held inside the track's start), and `wrap` takes the track's whole width and wraps (a label longer than the
 * track). A mark's label too long for either side goes on the line under its diamond instead (`below`, moved back by
 * `k`% of its own width to stay in the track, or `wrap`), since one laid over the mark would hide it.
 *
 * A bar's label longer than its bar is set beside the bar, on the bar's own line, so it never runs across the bar's
 * ends: `after` starts just past the bar's end, `before` ends just before its start. Only when neither side has
 * room does it go under the bar as above (and `library check` names it).
 */
export type TlPlace =
  "start" | "end" | "shift" | "wrap" | "below" | "after" | "before";

/**
 * A mark's geometry at the track's narrowest, %: the diamond's centre is held `MARK_IN` inside either end of the
 * track (the stylesheet's 0.5em, so the whole diamond shows), and its label starts `MARK_GAP` from the centre (the
 * label's 0.65em margin), clear of the diamond's half-width (about 0.5em). Marks on one line keep `MARK_SEP` between
 * one mark's diamond or label and the next's, so neither hides the other.
 */
const MARK_IN = (7.5 / 280) * 100;
const MARK_GAP = (8.45 / 280) * 100;
const MARK_SEP = 1.5;

/**
 * A mark's label: beside the diamond where it fits on either side, else under it. `x0`/`x1` (%) bound the label and
 * the diamond together, for packing the marks into lines.
 */
export function placeMark(
  p: number,
  lt: number,
): { place: TlPlace; x0: number; x1: number; k: number } {
  const c = Math.max(MARK_IN, Math.min(100 - MARK_IN, p));
  const lo = c - MARK_IN;
  const hi = c + MARK_IN;
  if (lt === 0) return { place: "start", x0: lo, x1: hi, k: 0 };
  if (c + MARK_GAP + lt <= 100)
    return { place: "start", x0: lo, x1: c + MARK_GAP + lt, k: 0 };
  if (c - MARK_GAP - lt >= 0)
    return { place: "end", x0: c - MARK_GAP - lt, x1: hi, k: 0 };
  if (lt >= 100) return { place: "wrap", x0: 0, x1: 100, k: 0 };
  // centred under the diamond, held inside the track: the label starts at the mark, moved back by k% of itself
  const x0 = Math.max(0, Math.min(100 - lt, c - lt / 2));
  return {
    place: "below",
    x0: Math.min(x0, lo),
    x1: Math.max(x0 + lt, hi),
    k: ((c - x0) / lt) * 100,
  };
}

/**
 * A label's box along the track, % (`x0`, `x1`) at the track's narrowest, and how to place it. `at` is where the
 * label hangs (the bar's start or the mark), `stop` where an end-placed label ends (the bar's end or the mark), `lw`
 * the label's width, %. A wider track only narrows the label's share, so a box inside at the narrowest stays inside.
 */
export function placeLabel(
  at: number,
  stop: number,
  lw: number,
): { place: TlPlace; x0: number; x1: number; k: number } {
  if (lw >= 100) return { place: "wrap", x0: 0, x1: 100, k: 0 };
  if (at + lw <= 100) return { place: "start", x0: at, x1: at + lw, k: 0 };
  if (stop - lw >= 0) return { place: "end", x0: stop - lw, x1: stop, k: 0 };
  // too long for either side: start where it still ends at the track's end, at the start-anchor minus k% of itself
  const x0 = 100 - lw;
  return { place: "shift", x0, x1: 100, k: ((at - x0) / lw) * 100 };
}

/** The room between a bar and a label set beside it, % at the track's narrowest (0.4em of the figure's 15 px). */
const BESIDE_GAP = (6 / 280) * 100;

/**
 * A bar's label box along the track, % at the track's narrowest, and how to place it there: under the bar, from its
 * start, when it is no longer than the bar (`inFrom` 0: the first band whose narrowest axis holds it under the bar);
 * else beside the bar on its own line, after its end or before its start, so the label never runs across the bar's
 * ends; else (no room on either side) under the bar as `placeLabel` sets it. From band `inFrom` on, a wider track
 * holds it under its bar, and it is drawn there (`reader.css` `is-in-<n>`); the box kept for packing the bars into
 * rows is the one at the narrowest, which holds the box under the bar too. `outside`: the label is longer than its bar
 * at the narrowest.
 */
export function placeBarLabel(
  a: number,
  z: number,
  lw: number,
  inFrom: number,
): {
  place: TlPlace;
  x0: number;
  x1: number;
  k: number;
  outside: boolean;
  inFrom: number;
} {
  if (inFrom === 0) return { ...placeLabel(a, z, lw), outside: false, inFrom };
  if (z + BESIDE_GAP + lw <= 100)
    return {
      place: "after",
      x0: a,
      x1: z + BESIDE_GAP + lw,
      k: 0,
      outside: true,
      inFrom,
    };
  if (a - BESIDE_GAP - lw >= 0)
    return {
      place: "before",
      x0: a - BESIDE_GAP - lw,
      x1: z,
      k: 0,
      outside: true,
      inFrom,
    };
  return { ...placeLabel(a, z, lw), outside: true, inFrom };
}

export interface TlBar {
  from: number;
  to: number;
  /** The ends as the axis writes them (a number, a date, a time of day), for the text alternative. */
  fromText: string;
  toText: string;
  label: string;
  lang: "ko" | undefined;
  tone: string;
  /** Start and width, % of the axis. */
  a: number;
  w: number;
  /** The label ends at the bar's end instead of starting at its start. */
  end: boolean;
  /** Where the label sits, and (`shift`) how far it moves back, % of its own width. */
  place: TlPlace;
  k: number;
  /** Distance of the bar's end from the axis end, % (for an `end` label). */
  r: number;
  x0: number;
  x1: number;
  /** The label is longer than its bar at the timeline's narrowest, so it is drawn outside it there (`placeBarLabel`). */
  outside: boolean;
  /**
   * The first band (`TL_BANDS`) from which the label fits under its bar and is drawn there (`is-in-<n>`): 0 when it
   * always does, 4 when it never does.
   */
  inFrom: number;
}
export interface TlMark {
  at: number;
  atText: string;
  label: string;
  lang: "ko" | undefined;
  p: number;
  end: boolean;
  place: TlPlace;
  k: number;
  r: number;
  x0: number;
  x1: number;
}
export interface TlLane {
  label: string;
  lang: "ko" | undefined;
  rows: TlBar[][];
  mrows: TlMark[][];
  /** Bars in reading order (row by row) and marks, for the text alternative. */
  marks: TlMark[];
}
export interface TlTick {
  pct: number;
  label: string;
  first: boolean;
  last: boolean;
  /**
   * The narrowest band its label shows in (`TL_BANDS`: 0 every width, 1 from the phone column, 2 from the desktop
   * column, 3 from the broad box; 4 none): the ticks are thinned by their labels' widths so no two shown overlap.
   */
  from: number;
  /** The label's width (px at the default size). */
  w: number;
}
export interface TimelineModel {
  ticks: TlTick[];
  lanes: TlLane[];
  /** The axis: numbers, ISO dates (drawn `11/16`) or times of day (`09:30`). */
  kind: "number" | "date" | "time";
  unit: string;
  hasUnit: boolean;
  /** The lane-name column at the wide layout, em: as wide as the longest name, 5 to 9. */
  lab: number;
}

const pad2 = (n: number): string => String(n).padStart(2, "0");

/** An axis value as drawn: a date axis holds days since 1970-01-01, a time axis minutes since 00:00. */
export function axisText(
  v: number,
  kind: TimelineModel["kind"],
  long = false,
): string {
  if (!Number.isFinite(v)) return "";
  if (kind === "date") {
    const d = new Date(Math.round(v) * 86400000);
    const m = d.getUTCMonth() + 1;
    return long
      ? `${d.getUTCFullYear()}-${pad2(m)}-${pad2(d.getUTCDate())}`
      : `${m}/${d.getUTCDate()}`;
  }
  if (kind === "time") {
    const t = Math.round(v);
    return `${pad2(Math.floor(t / 60))}:${pad2(t % 60)}`;
  }
  return fmt(v);
}

/** Round steps for a date axis (days) and a time axis (minutes). */
const DATE_STEPS = [1, 2, 7, 14, 28, 56, 91, 182, 364];
const TIME_STEPS = [5, 10, 15, 30, 60, 120, 180, 240, 360, 720];

/** About `count` ticks on round steps of `steps`, inside `[lo, hi]` (a date step of a week or more starts at `lo`). */
function stepTicks(
  lo: number,
  hi: number,
  count: number,
  steps: number[],
  fromLo: number,
): number[] {
  const raw = (hi - lo) / Math.max(1, count);
  const st = steps.find((s) => s >= raw) ?? steps[steps.length - 1];
  const base = st >= fromLo ? lo : Math.ceil(lo / st) * st;
  const out: number[] = [];
  for (let v = base; v <= hi + 1e-9; v += st) out.push(v);
  return out;
}

/**
 * The timeline's bands: the widths of its box (px at the default size; the figure's em is 15 px) from which one set
 * of tick labels shows: its narrowest (`.dgt`'s 18.7em), the phone column, the desktop column, the broad box.
 * `reader.css` shows a tick from its band (`is-from-<n>`) by a container query on the timeline.
 */
export const TL_BANDS = [280.5, NARROW_COLUMN, WIDE_COLUMN, BROAD_COLUMN];
/** From this width of its box (30em) a timeline sets its lane names in a column beside the lanes and the axis. */
const TL_SIDE = 450;
/** The least room between two shown tick labels (px). */
const TICK_GAP = 6;

/** The axis's width (px) in a timeline box `w` px wide whose lane-name column is `lab` em. */
export const axisWidth = (w: number, lab: number): number =>
  w < TL_SIDE ? w : w - (lab + 0.8) * 15;

/** The narrowest axis of band `b`, its box from `TL_BANDS[b]` up to the next band's (the axis narrows at 30em). */
function bandAxis(b: number, lab: number): number {
  const lo = TL_BANDS[b];
  const hi = b + 1 < TL_BANDS.length ? TL_BANDS[b + 1] : Infinity;
  const at = axisWidth(lo, lab);
  return lo < TL_SIDE && hi > TL_SIDE
    ? Math.min(at, axisWidth(TL_SIDE, lab))
    : at;
}

/** A tick label's box on an axis `A` px wide: from the axis's start for the first, to its end for the last, else centred. */
function tickBox(t: TlTick, A: number): [number, number] {
  if (t.first) return [0, t.w];
  if (t.last) return [A - t.w, A];
  const x = (t.pct / 100) * A;
  return [x - t.w / 2, x + t.w / 2];
}

/**
 * The ticks (indices, in axis order) whose labels show on an axis `A` px wide, out of `from`: the first and the last
 * always, and each other one, left to right, whose label keeps `TICK_GAP` from the last one shown and from the last
 * tick's. Evenly spaced ticks of one width thus keep every n-th.
 */
function thinTicks(ticks: TlTick[], from: number[], A: number): number[] {
  if (from.length < 3) return from;
  const last = from[from.length - 1];
  const lastBox = tickBox(ticks[last], A);
  const keep = [from[0]];
  for (const i of from.slice(1, -1)) {
    const box = tickBox(ticks[i], A);
    const prev = tickBox(ticks[keep[keep.length - 1]], A);
    if (box[0] >= prev[1] + TICK_GAP && box[1] + TICK_GAP <= lastBox[0])
      keep.push(i);
  }
  keep.push(last);
  return keep;
}

/** Each tick's `from`: thinned for the broad box's narrowest axis, then each narrower band out of the wider one's. */
function bandTicks(ticks: TlTick[], lab: number): void {
  let shown = ticks
    .map((_, i) => i)
    .sort((p, q) => ticks[p].pct - ticks[q].pct || p - q);
  for (const t of ticks) t.from = TL_BANDS.length;
  for (let b = TL_BANDS.length - 1; b >= 0; b--) {
    shown = thinTicks(ticks, shown, bandAxis(b, lab));
    for (const i of shown) ticks[i].from = b;
  }
}

/** The band (`TL_BANDS`) a timeline box `column` px wide is in. */
export function bandAt(column: number): number {
  let band = 0;
  TL_BANDS.forEach((w, b) => {
    if (column >= w) band = b;
  });
  return band;
}

/** The room `reader.css` keeps between a bar and a label beside it (px; `BESIDE_GAP` at the narrowest). */
const BESIDE_PX = 6;
/** Two boxes closer than this overlap (px): the rounding of the faces' advance widths. */
const HIT_PX = 0.5;

/**
 * Where a bar and its label draw on an axis `A` px wide in band `band`, px from the track's start: the bar's box, and
 * the label's box and line (`bar`: beside it on the bar's own line; `under`: on the line under the bar), as
 * `reader.css` sets them (`.dgt__bar`, `.dgt__blab` and its `is-*` places).
 */
function drawnBar(
  b: TlBar,
  A: number,
  band: number,
): {
  bar: [number, number];
  label: [number, number] | null;
  line: "bar" | "under";
} {
  const x = (p: number): number => (p / 100) * A;
  const a = x(b.a);
  const z = x(b.a + b.w);
  const bar: [number, number] = [a, a + Math.max(z - a, 3)];
  if (!b.label) return { bar, label: null, line: "under" };
  const lpx = measure(b.label, SMALL);
  if (b.inFrom <= band) return { bar, label: [a, a + lpx], line: "under" };
  switch (b.place) {
    case "after":
      return { bar, label: [z + BESIDE_PX, z + BESIDE_PX + lpx], line: "bar" };
    case "before":
      return { bar, label: [a - BESIDE_PX - lpx, a - BESIDE_PX], line: "bar" };
    case "end":
      return { bar, label: [z - lpx, z], line: "under" };
    case "shift": {
      const x0 = a - (b.k / 100) * lpx;
      return { bar, label: [x0, x0 + lpx], line: "under" };
    }
    case "wrap":
      // a block of the track's whole width that wraps (breaking a word longer than it): never past the track's edge
      return { bar, label: [0, Math.min(lpx, A)], line: "under" };
    default:
      return { bar, label: [a, a + lpx], line: "under" };
  }
}

const overlaps = (p: [number, number], q: [number, number]): boolean =>
  Math.min(p[1], q[1]) - Math.max(p[0], q[0]) > HIT_PX;

/**
 * The bars whose labels a timeline box `column` px wide draws outside them (beside, or under past their ends), and
 * what each such label really runs into there: the drawing's edge (the track's start or end, where the lane names
 * and the axis's ends are), a bar, or another label on its line. Labels beside their bar are packed into rows clear of
 * the others (`buildTimeline`), so `hits` is usually empty: a label only longer than its bar is not a problem.
 */
export function outsideAt(m: TimelineModel, column: number) {
  const band = bandAt(column);
  const A = axisWidth(column, m.lab);
  return m.lanes.flatMap((ln) =>
    ln.rows.flatMap((row) => {
      const drawn = row.map((b) => ({ b, ...drawnBar(b, A, band) }));
      return drawn
        .filter((d) => d.b.outside && d.b.inFrom > band && d.label)
        .map((d) => {
          const box = d.label!;
          const hits: string[] = [];
          if (box[0] < -HIT_PX || box[1] > A + HIT_PX)
            hits.push("the drawing's edge");
          for (const o of drawn) {
            if (d.line === "bar" && overlaps(box, o.bar))
              hits.push(`the bar ${JSON.stringify(o.b.label || o.b.fromText)}`);
            if (o !== d && o.label && o.line === d.line && overlaps(box, o.label))
              hits.push(`the label ${JSON.stringify(o.b.label)}`);
          }
          return {
            lane: ln.label,
            label: d.b.label,
            place: d.b.place,
            collides: hits.length > 0,
            hits,
          };
        });
    }),
  );
}

/**
 * A timeline's axis as the reader shows it in a box `column` px wide: the ticks whose labels show there (their band
 * reached), and the shown labels that still overlap (only the first and the last can: they always show), with the
 * largest overlap in px.
 */
export function ticksAt(
  m: TimelineModel,
  column: number,
): {
  axis: number;
  total: number;
  shown: number;
  overlaps: number;
  overlapPx: number;
  pairs: [string, string][];
} {
  const band = bandAt(column);
  const A = axisWidth(column, m.lab);
  const shown = m.ticks
    .filter((t) => t.from <= band)
    .sort((p, q) => p.pct - q.pct);
  const pairs: [string, string][] = [];
  let overlapPx = 0;
  for (let i = 0; i < shown.length; i++)
    for (let j = i + 1; j < shown.length; j++) {
      const a = tickBox(shown[i], A);
      const b = tickBox(shown[j], A);
      const o = Math.min(a[1], b[1]) - Math.max(a[0], b[0]);
      if (o > 0.5) {
        pairs.push([shown[i].label, shown[j].label]);
        overlapPx = Math.max(overlapPx, o);
      }
    }
  return {
    axis: Math.round(A),
    total: m.ticks.length,
    shown: shown.length,
    overlaps: pairs.length,
    overlapPx: Math.round(overlapPx),
    pairs,
  };
}

export function buildTimeline(d: Rec): TimelineModel {
  const ax = isRec(d.axis) ? d.axis : {};
  const kind: TimelineModel["kind"] =
    ax.kind === "date" || ax.kind === "time" ? ax.kind : "number";
  const lo = Number(typeof ax.from === "number" ? ax.from : 0);
  let hi = Number(typeof ax.to === "number" ? ax.to : 1);
  if (!(hi > lo)) hi = lo + 1;
  const span = hi - lo;
  const pct = (v: unknown): number =>
    finite(Math.max(0, Math.min(100, ((Number(v) - lo) / span) * 100)));
  // a tick is `{at, label}` (a bare number from an older tree is one with no label)
  const given = arr(ax.ticks)
    .map((t) =>
      typeof t === "number"
        ? { at: t, label: null }
        : isRec(t) && typeof t.at === "number"
          ? { at: t.at, label: str(t.label) }
          : null,
    )
    .filter((t): t is { at: number; label: string | null } => t !== null);
  const auto =
    kind === "date"
      ? stepTicks(lo, hi, 6, DATE_STEPS, 7)
      : kind === "time"
        ? stepTicks(lo, hi, 6, TIME_STEPS, Infinity)
        : niceTicks(lo, hi, 6).filter((v) => v >= lo && v <= hi);
  const tickValues = given.length
    ? given
    : auto.map((at) => ({ at, label: null }));
  const ticks: TlTick[] = tickValues.map((t) => {
    const p = pct(t.at);
    const label = t.label ?? axisText(t.at, kind);
    return {
      pct: rr(p),
      label,
      first: p < 0.5,
      last: p > 99.5,
      from: 0,
      w: measure(label, SMALL),
    };
  });
  // the lane-name column (em), as wide as the longest name, 5 to 9; the axis of each band is what is left of its box
  const longest = recs(d.lanes).reduce(
    (m, ln) => Math.max(m, measure(str(ln.label) ?? "", SMALL_B)),
    0,
  );
  const lab = r1(Math.max(5, Math.min(9, longest / 15 + 0.3)));
  const axes = TL_BANDS.map((_, b) => bandAxis(b, lab));
  const lanes: TlLane[] = recs(d.lanes).map((ln, li) => {
    const bars: TlBar[] = recs(ln.bars).map((b) => {
      const a = pct(b.from);
      const z = pct(b.to);
      let tone = toneOr(b.tone, `series-${(li % 6) + 1}`);
      if (b.tone === null || b.tone === undefined) tone = "accent";
      const label = str(b.label) ?? "";
      // the label's width with its knock-out's room (1.5% of the narrowest track, 4.2 px), px and % at the narrowest
      const lpx = label
        ? measure(label, SMALL) + (1.5 * TL_MIN_TRACK) / 100
        : 0;
      const lw = (lpx / TL_MIN_TRACK) * 100;
      // the first band whose narrowest axis holds the label under its bar (4: none)
      const fitsFrom = axes.findIndex((A) => lpx <= ((z - a) / 100) * A);
      const at = label
        ? placeBarLabel(a, z, lw, fitsFrom < 0 ? TL_BANDS.length : fitsFrom)
        : {
            place: "start" as const,
            x0: a,
            x1: a,
            k: 0,
            outside: false,
            inFrom: 0,
          };
      return {
        from: Number(b.from),
        to: Number(b.to),
        fromText: axisText(Number(b.from), kind, true),
        toText: axisText(Number(b.to), kind, true),
        label,
        lang: langOf(label),
        tone,
        a: rr(a),
        w: rr(z - a),
        end: at.place === "end",
        place: at.place,
        k: rr(at.k),
        r: rr(100 - z),
        x0: at.x0,
        x1: Math.max(z, at.x1),
        outside: at.outside,
        inFrom: at.inFrom,
      };
    });
    bars.sort((p, q) => p.x0 - q.x0);
    const rows: { end: number; bars: TlBar[] }[] = [];
    for (const b of bars) {
      let k = 0;
      while (rows[k] && rows[k].end > b.x0 - 1.5) k++;
      if (!rows[k]) rows[k] = { end: -10, bars: [] };
      rows[k].end = Math.max(rows[k].end, b.x1);
      rows[k].bars.push(b);
    }
    const marks: TlMark[] = recs(ln.marks).map((m) => {
      const p = pct(m.at);
      const label = str(m.label) ?? "";
      // a mark's label is set at weight 600, so it is measured in that face
      const lt = label ? (measure(label, SMALL_B) / TL_MIN_TRACK) * 100 : 0;
      const at = placeMark(p, lt);
      return {
        at: Number(m.at),
        atText: axisText(Number(m.at), kind, true),
        label,
        lang: langOf(label),
        p: rr(p),
        end: at.place === "end",
        place: at.place,
        k: rr(at.k),
        r: rr(100 - p),
        x0: at.x0,
        x1: at.x1,
      };
    });
    const mrows: { end: number; marks: TlMark[] }[] = [];
    for (const m of marks.slice().sort((p, q) => p.x0 - q.x0)) {
      let k = 0;
      while (mrows[k] && mrows[k].end > m.x0 - MARK_SEP) k++;
      if (!mrows[k]) mrows[k] = { end: -10, marks: [] };
      mrows[k].end = Math.max(mrows[k].end, m.x1);
      mrows[k].marks.push(m);
    }
    const label = str(ln.label) ?? "";
    return {
      label,
      lang: langOf(label),
      rows: rows.map((r) => r.bars),
      mrows: mrows.map((r) => r.marks),
      marks: mrows.flatMap((r) => r.marks),
    };
  });
  bandTicks(ticks, lab);
  return {
    ticks,
    lanes,
    kind,
    unit: str(ax.unit) ?? "",
    hasUnit: str(ax.unit) !== null,
    lab,
  };
}

// --- chart -------------------------------------------------------------------------

export type ChartType = "bar" | "line" | "interval";

/** A vertical bar's value label, % of the 13em plot's height (1em at 0.8667em plus 0.2em of padding a side). */
const VAL_H = 10;

export interface ChartSeries {
  name: string;
  lang: "ko" | undefined;
  tone: string;
  /** 1 to 6: the series' pattern (bars, swatches) and dash (lines), by position. */
  pat: number;
  values: unknown[];
}
export interface ChartTick {
  label: string;
  /** Position along the value axis, % of the plot. */
  q: number;
  zero: boolean;
}
export interface ChartRule {
  label: string;
  q: number;
  /** Where the label sits, % (pushed apart from the others at the plot's end). */
  endQ: number;
  /** Past 70% of the axis (rows): the label is right-aligned to the line. */
  end: boolean;
}
export interface VBar {
  v: string;
  l: number;
  w: number;
  b: number;
  h: number;
  neg: boolean;
  /** The value label: shown with one series only. */
  vl: number;
  vb: number;
  vt: number;
  /** The bar reaches the plot's top (or, negative, its bottom): its value sits inside the bar's end, not past it. */
  inside: boolean;
  tone: string;
  pat: number;
}
export interface HBar {
  v: string;
  l: number;
  w: number;
  /** The value label's offset: from the left (a positive value) or the right (a negative one), %. */
  vl: number;
  vr: number;
  neg: boolean;
  tone: string;
  pat: number;
}
export interface IBar {
  l: number;
  w: number;
  tone: string;
  pat: number;
  mid: number | null;
  text: string;
  name: string;
  /** The values text: left-offset, or (past 55%) right-aligned to the range's end. */
  textRight: boolean;
  pl: number;
  pr: number;
}
export interface ChartLine {
  pts: string;
  tone: string;
  pat: number;
  name: string;
  lang: "ko" | undefined;
  endQ: number;
}
export interface ChartModel {
  type: ChartType;
  vertical: boolean;
  horizontal: boolean;
  neg: boolean;
  series: ChartSeries[];
  hasLegend: boolean;
  ylabel: string;
  xlabel: string;
  ticks: ChartTick[];
  /** The y tick label that sets the column's width. */
  ywide: string;
  zero: number | null;
  rules: ChartRule[];
  /** The root's minimum width, em; the room kept past the plot for end names, em. */
  minW: number;
  endW: number | null;
  /** Horizontal rows: the category-name column, em. */
  lab: number;
  /**
   * Horizontal rows: the room kept past the plot's end (and before its start, with negatives) for the widest value
   * label and half the end tick's label, em (3.2 at the least).
   */
  valW: number;
  // vertical bars
  nCat: number;
  cats: { label: string; lang: "ko" | undefined; bars: VBar[] }[];
  // horizontal bars and intervals
  rows: {
    label: string;
    lang: "ko" | undefined;
    bars: HBar[];
    ranges: IBar[];
  }[];
  // lines
  lines: ChartLine[];
  xticks: {
    label: string;
    q: number;
    first: boolean;
    last: boolean;
    minor: boolean;
  }[];
  table: {
    caption: string;
    first: string;
    head: { v: string; lang: "ko" | undefined }[];
    rows: { k: string; lang: "ko" | undefined; cells: string[] }[];
  };
}

export function buildChart(d: Rec): ChartModel {
  const type: ChartType =
    d.chart === "line" || d.chart === "interval" ? d.chart : "bar";
  const x = isRec(d.x) ? d.x : {};
  const y = isRec(d.y) ? d.y : {};
  const series: ChartSeries[] = recs(d.series).map((s, i) => ({
    name: str(s.name) ?? "",
    lang: langOf(str(s.name) ?? ""),
    tone: toneOr(s.tone, `series-${(i % 6) + 1}`),
    pat: (i % 6) + 1,
    values: arr(s.values),
  }));
  const S = series.length;
  const cats = Array.isArray(x.categories)
    ? x.categories.map((c) => String(c))
    : null;
  const numeric = cats === null;
  const rawRules = recs(d.rules);
  const vals: number[] = [];
  for (const s of series)
    for (const v of s.values) {
      if (Array.isArray(v)) for (const u of v) vals.push(Number(u));
      else if (v !== null && v !== undefined) vals.push(Number(v));
    }
  for (const r of rawRules) vals.push(Number(r.at));
  const finiteVals = vals.filter((v) => Number.isFinite(v));
  let dmin = Math.min(0, ...finiteVals);
  let dmax = Math.max(0, ...finiteVals);
  if ((type === "line" || type === "interval") && finiteVals.length) {
    dmin = Math.min(...finiteVals);
    dmax = Math.max(...finiteVals);
  }
  const yMin = typeof y.min === "number" ? y.min : null;
  const yMax = typeof y.max === "number" ? y.max : null;
  let lo = yMin !== null ? yMin : type === "bar" ? Math.min(0, dmin) : dmin;
  let hi = yMax !== null ? yMax : dmax;
  let ticks = niceTicks(lo, hi, 5);
  if (yMin === null) lo = Math.min(lo, ticks[0]);
  else ticks = ticks.filter((v) => v >= lo);
  if (yMax === null) hi = Math.max(hi, ticks[ticks.length - 1]);
  else ticks = ticks.filter((v) => v <= hi);
  if (yMin === null) lo = ticks[0];
  if (yMax === null) hi = ticks[ticks.length - 1];
  const span = hi - lo || 1;
  const p = (v: unknown): number => finite(((Number(v) - lo) / span) * 100);
  const zero = lo < 0 && hi > 0 ? p(0) : null;
  const nCat = cats ? cats.length : 0;
  const longest = cats ? Math.max(0, ...cats.map((c) => measure(c, SMALL))) : 0;
  const horizontal =
    type === "interval" || (type === "bar" && (nCat > 7 || longest > 64));
  const ylabel = str(y.label) ?? "";
  const xlabel = str(x.label) ?? "";
  const m: ChartModel = {
    type,
    vertical: !horizontal && type === "bar",
    horizontal,
    neg: lo < 0,
    series,
    hasLegend: S > 1 || type === "line",
    ylabel,
    xlabel,
    ticks: ticks.map((v) => ({ label: fmt(v), q: rr(p(v)), zero: v === 0 })),
    ywide: "",
    zero,
    rules: rawRules.map((r) => {
      const q = p(r.at);
      return {
        label: str(r.label) ?? fmt(r.at),
        q: rr(q),
        endQ: q,
        end: q > 70,
      };
    }),
    minW: 0,
    endW: null,
    lab: 9,
    valW: 3.2,
    nCat,
    cats: [],
    rows: [],
    lines: [],
    xticks: [],
    table: { caption: "", first: "", head: [], rows: [] },
  };
  m.ywide = m.ticks.reduce(
    (w, t) => (t.label.length > w.length ? t.label : w),
    "",
  );

  if (type === "bar" && !horizontal) {
    m.cats = (cats ?? []).map((c, ci) => ({
      label: c,
      lang: langOf(c),
      bars: series.map((s, si) => {
        const v = Number(s.values[ci]);
        let a =
          zero !== null ? p(Math.min(0, v)) : p(Math.max(lo, Math.min(0, v)));
        let b = p(Math.max(0, v));
        if (zero === null) {
          a = 0;
          b = p(v);
        }
        const w = 100 / S;
        return {
          v: fmt(v),
          l: rr(si * w + 6 / S),
          w: rr(w - 12 / S),
          b: rr(a),
          h: rr(Math.max(0.6, b - a)),
          neg: v < 0,
          vl: rr(si * w + w / 2),
          vb: rr(b),
          vt: rr(100 - a),
          // a value label is about 1.3em tall, 10% of the 13em plot
          inside: v < 0 ? a < VAL_H : b > 100 - VAL_H,
          tone: s.tone,
          pat: s.pat,
        };
      }),
    }));
    // a rule's label sits past the plot's right edge, level with its line, so no bar ever covers it
    const rw = m.rules.reduce(
      (w, r) => Math.max(w, measure(r.label, SMALL_B)),
      0,
    );
    nudge(m.rules);
    m.minW = r1(
      Math.max(18, nCat * Math.max(1, S) * 1.5 + 3) + (rw ? rw / 15 + 0.9 : 0),
    );
    m.endW = rw ? r1((rw / 13) * 0.8667 + 0.9) : null;
  }
  if (type === "bar" && horizontal) {
    m.rows = (cats ?? []).map((c, ci) => ({
      label: c,
      lang: langOf(c),
      ranges: [],
      bars: series.map((s) => {
        const v = Number(s.values[ci]);
        const a = zero !== null ? p(Math.min(0, v)) : 0;
        const b = zero !== null ? p(Math.max(0, v)) : p(v);
        return {
          v: fmt(v),
          l: rr(a),
          w: rr(Math.max(0.4, b - a)),
          vl: rr(b),
          vr: rr(100 - a),
          neg: v < 0,
          tone: s.tone,
          pat: s.pat,
        };
      }),
    }));
  }
  if (type === "interval") {
    m.rows = (cats ?? []).map((c, ci) => ({
      label: c,
      lang: langOf(c),
      bars: [],
      ranges: series.map((s) => {
        const v = arr(s.values[ci]);
        const a = Number(v[0]);
        const b = Number(v[v.length - 1]);
        const mid = v.length === 3 ? Number(v[1]) : null;
        const pa = p(a);
        const pb = p(b);
        const w = Math.max(0.4, pb - pa);
        return {
          l: rr(pa),
          w: rr(w),
          tone: s.tone,
          pat: s.pat,
          mid: mid !== null ? rr(((p(mid) - pa) / w) * 100) : null,
          text: CHAPTER.diagram.chart.range(
            fmt(a),
            fmt(b),
            mid !== null ? fmt(mid) : null,
          ),
          name: s.name,
          textRight: pa > 55,
          pl: rr(pa),
          pr: rr(100 - pb),
        };
      }),
    }));
  }
  let xAt: ((i: number) => string) | null = null;
  if (type === "line") {
    let n = 0;
    for (const s of series) n = Math.max(n, s.values.length);
    const nx = isRec(x.numeric) ? x.numeric : x;
    let x0 = numeric && typeof nx.from === "number" ? nx.from : 1;
    let x1 = numeric && typeof nx.to === "number" ? nx.to : cats ? nCat : n;
    if (cats) {
      x0 = 0;
      x1 = Math.max(1, nCat - 1);
    }
    const xspan = x1 - x0 || 1;
    const px = (i: number): number =>
      finite(
        (((cats ? i : x0 + (i * (x1 - x0)) / Math.max(1, n - 1)) -
          (cats ? 0 : x0)) /
          xspan) *
          1000,
      );
    m.lines = series.map((s) => {
      const last = s.values[s.values.length - 1];
      return {
        pts: s.values
          .map((v, i) => `${r1(px(i))},${r1(1000 - p(v) * 10)}`)
          .join(" "),
        tone: s.tone,
        pat: s.pat,
        name: s.name,
        lang: s.lang,
        endQ: p(last),
      };
    });
    // end labels: each line's name and each rule's label past the plot's right edge, nudged apart so none overlaps
    nudge([...m.lines, ...m.rules]);
    let xt: { label: string; q: number }[];
    if (cats) {
      xt = cats.map((c, i) => ({ label: c, q: px(i) / 10 }));
    } else {
      const vs = niceTicks(x0, x1, 5).filter((v) => v >= x0 && v <= x1);
      // a numeric axis always names where it starts: the first value is a tick when the round ticks begin later
      if (vs.length && vs[0] > x0 && (vs[0] - x0) / xspan > 0.08)
        vs.unshift(x0);
      xt = vs.map((v) => ({ label: fmt(v), q: ((v - x0) / xspan) * 100 }));
      xAt = (i) => fmt(x0 + (i * (x1 - x0)) / Math.max(1, n - 1));
    }
    m.xticks = xt.map((t, i, all) => ({
      label: t.label,
      q: rr(t.q),
      first: t.q < 1,
      last: t.q > 99,
      minor: all.length > 6 && i % 2 === 1,
    }));
    const endW = [
      ...series.map((s) => s.name),
      ...m.rules.map((r) => r.label),
    ].reduce((w, t) => Math.max(w, measure(t, SMALL_B)), 0);
    m.minW = r1(18 + endW / 15);
    m.endW = r1((endW / 13) * 0.8667 + 0.9);
  }
  if (type === "bar" && horizontal) {
    // the value labels hang past the bar's end: keep room for the widest (0.35em of padding a side, at 0.8667em)
    const vw = m.rows.reduce(
      (w, r) => r.bars.reduce((x, b) => Math.max(x, measure(b.v, SMALL)), w),
      0,
    );
    // rounded up to the tenth `vars` keeps, so the room is never a hair short
    m.valW = Math.max(3.2, Math.ceil((vw / 15 + 0.7) * 10) / 10);
  }
  if (horizontal) {
    // the value axis's end ticks are centred on the plot's ends, as every other tick is, so they never crowd their
    // neighbours: the room past the end (and, with negatives, before the start) holds half of the end tick's label,
    // with a tenth of an em to spare for the labels' 11 px floor
    const half = (t: ChartTick | undefined): number =>
      t ? measure(t.label, SMALL) / 30 + 0.1 : 0;
    const ends = Math.max(
      half(m.ticks[m.ticks.length - 1]),
      m.neg ? half(m.ticks[0]) : 0,
    );
    m.valW = Math.max(m.valW, Math.ceil(ends * 10) / 10);
    const lw = (cats ?? []).reduce((w, c) => Math.max(w, measure(c, SMALL)), 0);
    m.lab = r1(Math.max(5, Math.min(11, lw / 15 + 0.4)));
    // a bar chart re-flows down to its labels plus 6em of bar, never under 12em (a ~180 px figure-row item at size 3)
    m.minW = r1(Math.max(12, m.lab + 6));
  }
  // the chart's data, as a table for assistive technology
  const rowsN = cats
    ? nCat
    : Math.max(0, ...series.map((s) => s.values.length));
  const body: ChartModel["table"]["rows"] = [];
  for (let ri = 0; ri < rowsN; ri++) {
    const k = cats ? cats[ri] : xAt ? xAt(ri) : String(ri + 1);
    body.push({
      k,
      lang: langOf(k),
      cells: series.map((s) => {
        const v = s.values[ri];
        if (!Array.isArray(v)) return fmt(v);
        return v.length >= 3
          ? CHAPTER.diagram.chart.cell(
              fmt(v[0]),
              fmt(v[v.length - 1]),
              fmt(v[1]),
            )
          : v.map(fmt).join("–");
      }),
    });
  }
  m.table = {
    caption: xlabel
      ? CHAPTER.diagram.chart.by(ylabel || CHAPTER.diagram.chart.values, xlabel)
      : ylabel || CHAPTER.diagram.chart.values,
    first: cats ? xlabel : xlabel || CHAPTER.diagram.chart.point,
    head: series.map((s) => ({ v: s.name, lang: s.lang })),
    rows: body,
  };
  return m;
}
