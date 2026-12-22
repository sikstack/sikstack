/**
 * The drawn-layout numbers of a posted native document: every top-level diagram block laid out with the
 * reader's own code (the graph layout and its fit, the sequence layout, the rows kinds) and measured at the columns
 * asked: by default the desktop column (612 px) and the phone column (358 px); `library check` and `render` also ask
 * for the broad column (1152 px), where a figure that left the text column draws. `POST /api/documents/layout`
 * answers them, `library check` prints what still does not draw well, and `library render` shoots the blocks at the
 * widths reported here.
 *
 * The drawn width is the reader's `.dg__svg` rule, `clamp(ceil(W × 11/13), column, W/15 em)` at the default text size
 * (the figure's 1 em is 15 px, so `W/15 em` is W), which a box wider than the text column lets grow to W × 18/15
 * (`diagram-score.ts` `drawnWidth`). A drawing fits a column when that is no wider than the column. A flow or state
 * draws the layout fitted to the widest of its columns the box reaches (1152, 612, else 358), as the reader's
 * container queries pick it. A timeline is measured too: the tick labels it shows there (`diagram-rows.ts` thins
 * them by their width), any that still overlap, and the bar labels it had to put outside their bars, each with what it
 * runs into there (`outsideAt`). Pure: no file,
 * no request.
 */

import { graphSpec } from "./diagram-draw";
import { fitLayouts, type FitLayouts, type FitWay } from "./diagram-graph";
import { kindOf, seqSpec, type DiagramKind } from "./diagram-kinds";
import {
  buildTimeline,
  outsideAt,
  ticksAt,
  type TlPlace,
} from "./diagram-rows";
import {
  BROAD_COLUMN,
  drawnWidth,
  floorWidth,
  NARROW_COLUMN,
  scoreLayout,
  WIDE_COLUMN,
} from "./diagram-score";
import { layoutSequence } from "./diagram-sequence";
import { validateChapter } from "./validate";
import type { Violation } from "./errors";

export { drawnWidth };

type Rec = Record<string, unknown>;

/** The columns a block is measured at when none are asked: the desktop's and the phone's. */
export const COLUMNS = [WIDE_COLUMN, NARROW_COLUMN] as const;
/** The columns `library check` and `render` ask for: the broad box, the desktop column and the phone column. */
export const ALL_COLUMNS = [BROAD_COLUMN, WIDE_COLUMN, NARROW_COLUMN] as const;

/** The header a posted body is parsed under when it has none (the server writes the real one on publish). */
const HEADER = "---\nformat: native\nsyntax: 1\n---\n";

/** A timeline's axis in one column: its ticks, those whose labels it shows, and the shown labels that overlap. */
export interface TickMeasure {
  /** The axis's width here (px at the default size). */
  axis: number;
  total: number;
  shown: number;
  /** Pairs of shown tick labels that overlap, and the largest overlap (px). */
  overlaps: number;
  overlapPx: number;
  /** Each overlapping pair's labels, in axis order. */
  pairs: [string, string][];
}

/** How a block draws in one column. */
export interface ColumnMeasure {
  column: number;
  /** The drawing's natural width and height at the default text size (px); null for the HTML kinds. */
  W: number | null;
  H: number | null;
  /** The width it draws at in this column (px): `drawnWidth(W, column)`, the column for the HTML kinds. */
  drawn: number;
  /** The width where its 13 px text has become 11 px (`ceil(W × 11/13)`); null for the HTML kinds. */
  floor: number | null;
  /** Drawn no wider than the column: nothing scrolls sideways. */
  fits: boolean;
  /**
   * The layout this column draws: a flow or state's fit (`grid` for an author's `at`, `as-written`, `rows`,
   * `turned-down`, `stacked-groups`), `sequence`, or `html` (stack, timeline, chart: they flow with the column).
   */
  way: FitWay | "sequence" | "html";
  /** Nodes a row, for `rows`. */
  per: number | null;
  /** A flow or state's counts (`diagram-score.ts`); null for the other kinds. */
  crossings: number | null;
  throughNodes: number | null;
  labelOverlaps: number | null;
  cutLabels: number | null;
  /** A flow or state's groups drawn without their box (the layout could not nest them); null for the other kinds. */
  undrawnGroups: number | null;
  /** A timeline's axis in this column; absent for the other kinds. */
  ticks?: TickMeasure;
  /** A timeline's bar labels drawn outside their bars in this column; absent for the other kinds. */
  outsideLabels?: OutsideLabel[];
}

/** A timeline bar's label drawn outside its bar (it is longer than the bar the column draws). */
export interface OutsideLabel {
  lane: string;
  label: string;
  /** `after` or `before` its bar, on the bar's line; else under it, past its ends (`start`, `end`, `shift`, `wrap`). */
  place: TlPlace;
  /**
   * The label runs into something in this column: the drawing's edge, a bar, or another label on its line (`hits`
   * names each). A label set beside its bar, clear of everything, reads fine: `library check` warns only on these.
   */
  collides: boolean;
  hits: string[];
}

export interface BlockMeasure {
  /** The block's id (`#f2`), or null when it has none. */
  id: string | null;
  /** The block's first line in the body as posted (1-based). */
  line: number;
  kind: DiagramKind;
  title: string;
  /** The block's numbers at each column, in the order asked; none when its layout failed. */
  columns: ColumnMeasure[];
  /** Why the block could not be laid out (the reader draws it as a block that couldn't be shown), else null. */
  failed: string | null;
}

export interface DocumentMeasure {
  columns: number[];
  blocks: BlockMeasure[];
  /** The posted body's violations, as the render-time gate sees them (a refused block is not measured). */
  violations: Violation[];
}

/** A posted body as the parser reads it: the body under a minimal header when it has none, and its line offset. */
export function withHeader(markdown: string): {
  source: string;
  offset: number;
} {
  if (/^---\r?\n/.test(markdown)) return { source: markdown, offset: 0 };
  return { source: HEADER + markdown, offset: HEADER.split("\n").length - 1 };
}

const str = (v: unknown): string | null => (typeof v === "string" ? v : null);

/** The layout of a fitted set that a box `column` px wide draws (the reader's container queries). */
export const fittedAt = (fit: FitLayouts, column: number) =>
  column >= BROAD_COLUMN
    ? fit.broad
    : column >= WIDE_COLUMN
      ? fit.wide
      : fit.narrow;

function graphColumns(
  d: Rec,
  kind: "flow" | "state",
  columns: readonly number[],
): ColumnMeasure[] {
  const fit = fitLayouts(graphSpec(d), kind);
  return columns.map((column) => {
    const f = fittedAt(fit, column);
    const s = scoreLayout(f.layout);
    const drawn = drawnWidth(s.W, column);
    return {
      column,
      W: s.W,
      H: s.H,
      drawn,
      floor: floorWidth(s.W),
      fits: drawn <= column,
      way: f.way,
      per: f.per ?? null,
      crossings: s.crossings,
      throughNodes: s.throughNodes,
      labelOverlaps: s.labelOverlaps,
      cutLabels: s.cutLabels,
      undrawnGroups: f.layout.undrawnGroups ?? 0,
    };
  });
}

function sequenceColumns(d: Rec, columns: readonly number[]): ColumnMeasure[] {
  const L = layoutSequence(seqSpec(d));
  return columns.map((column) => {
    const drawn = drawnWidth(L.W, column);
    return {
      column,
      W: L.W,
      H: L.H,
      drawn,
      floor: floorWidth(L.W),
      fits: drawn <= column,
      way: "sequence",
      per: null,
      crossings: null,
      throughNodes: null,
      labelOverlaps: null,
      cutLabels: null,
      undrawnGroups: null,
    };
  });
}

const htmlColumns = (columns: readonly number[]): ColumnMeasure[] =>
  columns.map((column) => ({
    column,
    W: null,
    H: null,
    drawn: column,
    floor: null,
    fits: true,
    way: "html",
    per: null,
    crossings: null,
    throughNodes: null,
    labelOverlaps: null,
    cutLabels: null,
    undrawnGroups: null,
  }));

/** A timeline's columns: each an HTML column with its axis and its bar labels as the reader draws them there. */
function timelineColumns(d: Rec, columns: readonly number[]): ColumnMeasure[] {
  const m = buildTimeline(d);
  return htmlColumns(columns).map((c) => ({
    ...c,
    ticks: ticksAt(m, c.column),
    outsideLabels: outsideAt(m, c.column),
  }));
}

/** One diagram block's numbers, at `columns` (by default 612 and 358). */
export function measureBlock(
  d: Rec,
  id: string | null,
  line: number,
  columns: readonly number[] = COLUMNS,
): BlockMeasure {
  const kind = kindOf(d);
  let measured: ColumnMeasure[] = [];
  let failed: string | null = null;
  try {
    if (kind === "flow" || kind === "state")
      measured = graphColumns(d, kind, columns);
    else if (kind === "sequence") measured = sequenceColumns(d, columns);
    else if (kind === "timeline") measured = timelineColumns(d, columns);
    else measured = htmlColumns(columns);
  } catch (error) {
    // one block's failed layout never fails the document's numbers (`diagram-kinds.tsx` `diagramParts`)
    failed = error instanceof Error ? error.message : String(error);
  }
  return {
    id,
    line,
    kind,
    title: str(d.title) ?? "",
    columns: measured,
    failed,
  };
}

/** The diagram blocks of a posted native body, each with its first line in the body as posted. */
export function diagramBlocks(
  markdown: string,
): { block: Rec; id: string | null; line: number }[] {
  return parsed(markdown).found;
}

function parsed(markdown: string) {
  const { source, offset } = withHeader(markdown);
  const checked = validateChapter(source, "native");
  const found: { block: Rec; id: string | null; line: number }[] = [];
  checked.parse.topLevel.forEach((t, i) => {
    const b = t.block;
    if (!b || b.type !== "diagram" || checked.blocks[i]?.refused) return;
    found.push({
      block: b as unknown as Rec,
      id: b.id ?? null,
      line: Math.max(1, t.start - offset),
    });
  });
  const violations = checked.violations.map((v) => ({
    ...v,
    line: Math.max(0, v.line - offset),
  }));
  return { found, violations };
}

/** Every top-level diagram block of a posted native body, laid out and measured at `columns` (by default 612, 358). */
export function measureDocument(
  markdown: string,
  columns: readonly number[] = COLUMNS,
): DocumentMeasure {
  const { found, violations } = parsed(markdown);
  return {
    columns: [...columns],
    blocks: found.map((f) => measureBlock(f.block, f.id, f.line, columns)),
    violations,
  };
}
