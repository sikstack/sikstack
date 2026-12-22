/**
 * Numbers about a laid-out flow or state drawing: edge crossings, label overlaps, edges through nodes,
 * labels outside the drawing, and how wide it draws in a column. Pure, and read only from the layout's own geometry
 * (node boxes, edge polylines, label boxes), so the layout's tests and the drawn-layout check (`library check`) count
 * the same way.
 */

type Pt = [number, number];
interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}
/** The parts of a `Layout` the score reads (both the grid and the graph layout fill them). */
export interface Scorable {
  W: number;
  H: number;
  nodes: readonly {
    id: string;
    x: number;
    y: number;
    w2: number;
    h2: number;
  }[];
  edges: readonly {
    s: { id: string };
    t: { id: string };
    pts: readonly (Pt | null)[];
    lab: Box | null;
  }[];
}

export interface Score {
  W: number;
  H: number;
  /** Points where two edges' segments cross (a shared end or a touching run is not a crossing). */
  crossings: number;
  /** Edges that pass through a node that is neither of their ends. */
  throughNodes: number;
  /** Pairs of labels that overlap, and labels over a node. */
  labelOverlaps: number;
  /** Labels that reach past the drawing's edge. */
  cutLabels: number;
}

/** The text size a drawing never goes below, and the size it is laid out at (px). */
export const FLOOR_PX = 11;
export const TEXT_PX = 13;
/** The width a drawing of natural width W draws at, at the floor (`ceil(W × 11 / 13)`, the reader's clamp). */
export const floorWidth = (W: number): number =>
  Math.ceil((W * FLOOR_PX) / TEXT_PX);
/** A drawing fits a column when it draws there at no less than the floor without scrolling. */
export const fitsColumn = (W: number, column: number): boolean =>
  floorWidth(W) <= column;

/** The reading column's width at desktop and at a phone (px), which the reader's layouts are fitted to. */
export const WIDE_COLUMN = 612;
export const NARROW_COLUMN = 358;
/**
 * The broad column (px): a wide diagram's box leaves the text column for the reader's width less its gutters, up to
 * this, which a 1440 px window reaches (every window from 1184 px does: `blocks.css`). Its own layout is fitted to
 * it, so a wide flow keeps its direction there instead of being turned down or wrapped for 612.
 */
export const BROAD_COLUMN = 1152;
/**
 * How far a drawing grows past its natural size in a box wider than the text column: until its 15 px labels reach the
 * 18 px body text (`reader.css`: `W/15 × --rd-fs`), never larger.
 */
export const GROW = 18 / 15;

/**
 * The width a drawing of natural width W draws at in a box `column` px wide (the reader's `.dg__svg` clamp at the
 * default text size): the box's width, between the 11 px floor and its natural size, which a box wider than the text
 * column (612) lets grow to `GROW` times.
 */
export const drawnWidth = (W: number, column: number): number =>
  Math.max(
    floorWidth(W),
    Math.min(column, column > WIDE_COLUMN ? Math.round(W * GROW) : W),
  );

const crosses = (p: Pt, q: Pt, r: Pt, s: Pt): boolean => {
  const d = (q[0] - p[0]) * (s[1] - r[1]) - (q[1] - p[1]) * (s[0] - r[0]);
  if (Math.abs(d) < 1e-9) return false;
  const t = ((r[0] - p[0]) * (s[1] - r[1]) - (r[1] - p[1]) * (s[0] - r[0])) / d;
  const u = ((r[0] - p[0]) * (q[1] - p[1]) - (r[1] - p[1]) * (q[0] - p[0])) / d;
  return t > 0.02 && t < 0.98 && u > 0.02 && u < 0.98;
};
const overlaps = (a: Box, b: Box): boolean =>
  a.x < b.x + b.w - 0.5 &&
  b.x < a.x + a.w - 0.5 &&
  a.y < b.y + b.h - 0.5 &&
  b.y < a.y + a.h - 0.5;

const polyline = (pts: readonly (Pt | null)[]): Pt[] =>
  pts.filter((p): p is Pt => p !== null);

export function scoreLayout(L: Scorable): Score {
  const lines = L.edges.map((e) => polyline(e.pts));
  let crossings = 0;
  for (let a = 0; a < lines.length; a++)
    for (let b = a + 1; b < lines.length; b++) {
      const A = lines[a];
      const B = lines[b];
      for (let i = 1; i < A.length; i++)
        for (let j = 1; j < B.length; j++)
          if (crosses(A[i - 1], A[i], B[j - 1], B[j])) crossings++;
    }
  let throughNodes = 0;
  L.edges.forEach((e, k) => {
    const pts = lines[k];
    for (const n of L.nodes) {
      if (n.id === e.s.id || n.id === e.t.id) continue;
      const x0 = n.x + 2;
      const y0 = n.y + 2;
      const x1 = n.x + n.w2 - 2;
      const y1 = n.y + n.h2 - 2;
      let hit = false;
      for (let i = 1; i < pts.length && !hit; i++)
        for (let s = 0; s <= 20; s++) {
          const x = pts[i - 1][0] + ((pts[i][0] - pts[i - 1][0]) * s) / 20;
          const y = pts[i - 1][1] + ((pts[i][1] - pts[i - 1][1]) * s) / 20;
          if (x > x0 && x < x1 && y > y0 && y < y1) {
            hit = true;
            break;
          }
        }
      if (hit) throughNodes++;
    }
  });
  const labels = L.edges.map((e) => e.lab).filter((b): b is Box => !!b);
  let labelOverlaps = 0;
  let cutLabels = 0;
  for (let i = 0; i < labels.length; i++) {
    for (let j = i + 1; j < labels.length; j++)
      if (overlaps(labels[i], labels[j])) labelOverlaps++;
    for (const n of L.nodes)
      if (overlaps(labels[i], { x: n.x, y: n.y, w: n.w2, h: n.h2 }))
        labelOverlaps++;
    const b = labels[i];
    if (
      b.x < -0.5 ||
      b.y < -0.5 ||
      b.x + b.w > L.W + 0.5 ||
      b.y + b.h > L.H + 0.5
    )
      cutLabels++;
  }
  return { W: L.W, H: L.H, crossings, throughNodes, labelOverlaps, cutLabels };
}
