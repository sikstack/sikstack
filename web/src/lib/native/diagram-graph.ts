/**
 * The graph layout of a flow or state the author did not place: dagre ranks the nodes, our search orders each rank
 * (`diagram-order.ts`: fewest crossings, the author's order on a tie) and dagre gives every node, every long edge's
 * bends and every edge label (a node of its own) a place.
 * This file keeps dagre's geometry and makes its lines orthogonal: each edge leaves its node from a port on the side
 * that faces its next bend, runs straight through dagre's bends, and turns only in the gap between two ranks, on a
 * track of its own there (tracks ordered so lines that run the same way do not cross). The drawing is
 * `diagram-layout.ts`'s, shared with the author's grid. An author's `at` grid never comes here.
 *
 * dagre is run top to bottom; a right-flow is laid out transposed (each box's width and height swapped) and turned
 * back after, so one router serves both directions. The author's order is the tie-break: the search keeps it, or the
 * mirror of an order, whenever that crosses no more (dagre's own order may draw D, C, B for B, C, D), and a drawing
 * left in dagre's own order is mirrored where that keeps every crossing but reads closer to the source order. The
 * searched order is drawn only where it reads no worse than dagre's own (`layoutDagre`). Deterministic: dagre is, and
 * so is everything here (no randomness, no clock, ties broken by source order).
 *
 * The fit (`fitLayouts`): a drawing is laid out again until it fits a column at no less than the 11 px floor: in the
 * author's direction first; then a long right-flow wraps into rows (each group its own band) or turns down; then
 * groups are stacked; only what nothing fits scrolls (and the reader offers it whole). It is done for the broad
 * column (1152, a figure out of the text column on a desktop window), the desktop column (612) and the phone column
 * (358); the reader draws each that differs and lets CSS pick.
 *
 * Pure: no DOM, no React, no I/O.
 */

import { Graph, layout as dagreLayout } from "@dagrejs/dagre";

import {
  drawGraph,
  labelBox,
  layoutGraph,
  M,
  sizeNode,
  toneOf,
  type GraphSpec,
  type Lab,
  type Layout,
  type LEdge,
  type LGroup,
  type LNode,
  type Pt,
  type StartMark,
} from "./diagram-layout";
import { chooseOrder, type LayerGraph } from "./diagram-order";
import {
  BROAD_COLUMN,
  fitsColumn,
  floorWidth,
  NARROW_COLUMN,
  scoreLayout,
  WIDE_COLUMN,
} from "./diagram-score";
import { SMALL_B, wrapBalanced } from "./diagram-text";

type Dir = "right" | "down";

/** Spacing of the graph layout (px at the default size), in the top-to-bottom frame. */
const G = {
  /** Between two boxes side by side in a rank. */
  nodesepDown: M.gapC,
  nodesepRight: M.gapR,
  /** Between two ranks (dagre halves it to fit a rank of edge labels between). */
  ranksepDown: M.gapR + 8,
  ranksepRight: M.gapC + 8,
  /** Between two lines side by side, and a line and a box. */
  edgesep: 14,
  /** Two turns in one gap lie this far apart. */
  track: 8,
  /** A turn keeps this much straight line from a box above or below it (room for a bend and an arrowhead). */
  stub: 12,
  /** A loop leaves its box's side this far. */
  loop: 18,
};

const START_ID = "\u0001start";
const groupKey = (id: string) => `\u0001g:${id}`;

interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** True when any node is placed on the author's grid: then the grid lays the whole drawing out, as before. */
export const placedByAuthor = (spec: GraphSpec): boolean =>
  spec.nodes.some((n) => Array.isArray(n.at) && n.at.length === 2);

interface Options {
  /** Chain the groups one under another (in the source order of their first nodes). */
  stackGroups?: boolean;
  /** Every loop on its box's far side, even when its label lands on another (the twin `candidates` offers). */
  loopsFar?: boolean;
}

/**
 * dagre can fail on a valid graph: its last step throws this when an edge's first or last bend lands on a node's
 * centre (dagre 3.1.4 `lib/util.ts` `intersectRect`, reached from `lib/layout.ts` `assignNodeIntersects`), which its
 * grouped (compound) layout does for some cross-group edges. Only this error is retried; any other is a fault and
 * propagates.
 */
const DAGRE_NO_INTERSECTION =
  "Not possible to find intersection inside of the rectangle";
/**
 * The tries, in order, while dagre throws that error: each ranker places the ranks differently, and the order the
 * nodes and edges are handed in changes how dagre orders each rank (spacing changes rescue nothing). In 600 random
 * grouped graphs, 13% of nested layouts threw on the first try and 4% after all nine; the fit then always had another
 * candidate that drew every group (`pick`).
 */
const RANKERS = ["network-simplex", "tight-tree", "longest-path"] as const;
type Ranker = (typeof RANKERS)[number];
const ORDERS = ["as-written", "edges-reversed", "nodes-reversed"] as const;
type Order = (typeof ORDERS)[number];

/**
 * Lay a flow or state out with dagre, in direction `dir` (by default the author's).
 *
 * Each rank's order is our search's (`diagram-order.ts`: fewest crossings, then the author's order). When that order
 * is not dagre's own, the drawing in dagre's own order (the drawing before the search) is made too, and the searched
 * one is drawn only when it is no worse: no more crossings, edges through nodes, label overlaps or cut labels, and in
 * each column the reader draws (612 and 358) its text no smaller and no scroll where dagre's fitted. A smaller crossing
 * count is thus never paid for with a drawing a reader sees worse. The choice is made on the drawing with its loops
 * where they fit best, and its twin with every loop far (`loopsFar`) takes the same order, so the two differ only in
 * their loops.
 */
export function layoutDagre(
  spec: GraphSpec,
  kind: "flow" | "state",
  dir: Dir = spec.direction === "down" ? "down" : "right",
  opts: Options = {},
  /** The first nested try to use (`ORDERS` × `RANKERS`); a layout whose drawn boxes come out wrong tries the next. */
  fromTry = 0,
): Layout {
  const key = [kind, dir, opts.stackGroups ? 1 : 0, JSON.stringify(spec)].join(
    "\u0000",
  );
  const known = searchWins.get(key);
  if (known !== undefined)
    return drawDagre(spec, kind, dir, opts, fromTry, known, {
      reordered: false,
    });
  const primary = { ...opts, loopsFar: false };
  const seen: Pass = { reordered: false };
  const searched = drawDagre(spec, kind, dir, primary, fromTry, true, seen);
  let wins = true;
  let drawn = searched;
  if (seen.reordered) {
    const own = drawDagre(spec, kind, dir, primary, fromTry, false, seen);
    wins = noWorse(searched, own);
    if (!wins) drawn = own;
  }
  if (searchWins.size >= 256) searchWins.clear();
  searchWins.set(key, wins);
  return opts.loopsFar
    ? drawDagre(spec, kind, dir, opts, fromTry, wins, { reordered: false })
    : drawn;
}

/**
 * Whether the searched order won for a graph (by kind, direction, stacking and spec): a pure function of those, kept
 * so the loops-far twin and the fit's other calls do not draw the comparison again.
 */
const searchWins = new Map<string, boolean>();

/** The text scale a drawing of width W is shown at in a column (1: full size), or 0 when it scrolls there. */
const shownAt = (W: number, column: number): number =>
  fitsColumn(W, column) ? Math.min(1, column / W) : 0;

/** `a` reads no worse than `b`: see `layoutDagre`. */
function noWorse(a: Layout, b: Layout): boolean {
  const sa = scoreLayout(a);
  const sb = scoreLayout(b);
  return (
    sa.crossings <= sb.crossings &&
    sa.throughNodes <= sb.throughNodes &&
    sa.labelOverlaps <= sb.labelOverlaps &&
    sa.cutLabels <= sb.cutLabels &&
    (a.undrawnGroups ?? 0) <= (b.undrawnGroups ?? 0) &&
    [WIDE_COLUMN, NARROW_COLUMN].every(
      (c) => shownAt(a.W, c) >= shownAt(b.W, c) - 1e-9,
    )
  );
}

/**
 * What one drawing tells the next of the same graph: whether its order is not dagre's own, and the nested layout
 * (with the try it took), which does not depend on the order search.
 */
interface Pass {
  reordered: boolean;
  nested?: { g: Graph | null; tried: number };
}

/** The drawing of `layoutDagre`, with each plain layout's ranks in the searched order (`search`) or dagre's own. */
function drawDagre(
  spec: GraphSpec,
  kind: "flow" | "state",
  dir: Dir,
  opts: Options,
  fromTry: number,
  search: boolean,
  seen: Pass,
): Layout {
  seen.reordered = false;
  const right = dir === "right";
  // --- nodes, sized as on the grid; a repeated id keeps its first node --------------
  const nodes: LNode[] = [];
  const byId = new Map<string, LNode>();
  spec.nodes.forEach((n, i) => {
    const id = String(n.id);
    if (byId.has(id)) return;
    const o: LNode = {
      id,
      i,
      src: n,
      tone: toneOf(n.tone),
      r: 0,
      c: 0,
      ...sizeNode(n, kind),
      w2: 0,
      h2: 0,
      x: 0,
      y: 0,
      cx: 0,
      cy: 0,
      isFinal: false,
      group: null,
    };
    o.w2 = o.w;
    o.h2 = o.h;
    nodes.push(o);
    byId.set(id, o);
  });
  const finals = (spec.final ?? []).map(String);
  for (const n of nodes) n.isFinal = kind === "state" && finals.includes(n.id);
  const init =
    kind === "state" && spec.initial != null
      ? (byId.get(String(spec.initial)) ?? null)
      : null;

  // --- groups: a node in two groups belongs to the last, as on the grid ----------------
  const groups: LGroup[] = [];
  for (const g of spec.groups ?? []) {
    const mem = (g.nodes ?? [])
      .map((id) => byId.get(String(id)))
      .filter((n): n is LNode => !!n);
    if (!mem.length) continue;
    groups.push({
      id: String(g.id),
      label: wrapBalanced(String(g.label ?? ""), SMALL_B, 420),
      rmin: 0,
      rmax: 0,
      cmin: 0,
      cmax: 0,
      mem,
      tone: "muted",
      x: 0,
      y: 0,
      w: 0,
      h: 0,
    });
  }
  for (const n of nodes) {
    n.group = null;
    for (const g of groups) if (g.mem.includes(n)) n.group = g;
  }
  for (const g of groups) g.mem = g.mem.filter((n) => n.group === g);
  const liveGroups = groups.filter((g) => g.mem.length);

  // --- edges ------------------------------------------------------------------------
  const edges: LEdge[] = (spec.edges ?? [])
    .filter((e) => byId.has(String(e.from)) && byId.has(String(e.to)))
    .map((e, i) => {
      const label = e.label != null ? String(e.label) : "";
      return {
        i,
        s: byId.get(String(e.from)) as LNode,
        t: byId.get(String(e.to)) as LNode,
        src: e,
        tone: toneOf(e.tone),
        dashed: e.style === "dashed",
        label,
        route: { k: e.from === e.to ? "self" : "sv" },
        ss: "B",
        ts: "T",
        ps: [0, 0],
        pt: [0, 0],
        pts: [],
        chan: null,
        lab: null,
      } as LEdge;
    });
  const labBox = new Map<LEdge, ReturnType<typeof labelBox>>();
  for (const e of edges) if (e.label) labBox.set(e, labelBox(e.label));

  // --- dagre, top to bottom (a right-flow transposed) ---------------------------------
  const written = (v: string): number | null => byId.get(v)?.i ?? null;
  let lastReordered = false;
  const tw = (w: number, h: number) => (right ? h : w);
  const th = (w: number, h: number) => (right ? w : h);
  const run = (compound: boolean, ranker: Ranker, order: Order) => {
    const g = new Graph({ multigraph: true, compound });
    g.setGraph({
      rankdir: "TB",
      ranker,
      nodesep: right ? G.nodesepRight : G.nodesepDown,
      ranksep: right ? G.ranksepRight : G.ranksepDown,
      edgesep: G.edgesep,
      marginx: 0,
      marginy: 0,
    });
    g.setDefaultEdgeLabel(() => ({}));
    if (init) {
      const d = 2 * M.dotR;
      g.setNode(START_ID, { width: d, height: d });
    }
    for (const n of order === "nodes-reversed" ? nodes.slice().reverse() : nodes)
      g.setNode(n.id, { width: tw(n.w, n.h), height: th(n.w, n.h) });
    if (compound)
      for (const gr of liveGroups) {
        g.setNode(groupKey(gr.id), {});
        for (const n of gr.mem) g.setParent(n.id, groupKey(gr.id));
      }
    if (init) g.setEdge(START_ID, init.id, { minlen: 1 }, "start");
    for (const e of order === "edges-reversed" ? edges.slice().reverse() : edges) {
      const lb = labBox.get(e);
      g.setEdge(
        e.s.id,
        e.t.id,
        {
          minlen: 1,
          weight: 1,
          width: lb ? tw(lb.w, lb.h) : 0,
          height: lb ? th(lb.w, lb.h) : 0,
          labelpos: "c",
        },
        `e${e.i}`,
      );
    }
    if (opts.stackGroups && liveGroups.length > 1) {
      // each group below the one before: an unseen line from the last of one to the first of the next
      const ordered = liveGroups
        .slice()
        .sort((a, b) => a.mem[0].i - b.mem[0].i);
      for (let k = 1; k < ordered.length; k++) {
        const a = ordered[k - 1].mem[ordered[k - 1].mem.length - 1];
        const b = ordered[k].mem[0];
        g.setEdge(a.id, b.id, { minlen: 1, weight: 0 }, `stack${k}`);
      }
    }
    // a plain layout's ranks are ordered by our search (`diagram-order.ts`), after dagre's own step; a nested
    // layout's (group boxes) keep dagre's, whose order phase also keeps each group's members together
    lastReordered = false;
    if (compound || !search) dagreLayout(g);
    else
      dagreLayout(g, {
        customOrder: (lg, dagreOrder) => {
          dagreOrder(lg, {});
          lastReordered = chooseOrder(lg as unknown as LayerGraph, written);
        },
      });
    return g;
  };
  /**
   * dagre's group boxes are right when each holds no other node and no two overlap. A nested layout that does not
   * throw can still break this (with a ranker other than network-simplex, or a reordered graph), so each is checked.
   */
  const nestedRight = (g: Graph): boolean => {
    const boxOfNode = (id: string) => {
      const v = g.node(id) as { x: number; y: number; width: number; height: number };
      return { x0: v.x - v.width / 2, y0: v.y - v.height / 2, x1: v.x + v.width / 2, y1: v.y + v.height / 2 };
    };
    const overlap = (a: ReturnType<typeof boxOfNode>, b: ReturnType<typeof boxOfNode>) =>
      a.x0 < b.x1 - 0.5 && b.x0 < a.x1 - 0.5 && a.y0 < b.y1 - 0.5 && b.y0 < a.y1 - 0.5;
    const boxes = liveGroups.map((gr) => boxOfNode(groupKey(gr.id)));
    for (let i = 0; i < liveGroups.length; i++) {
      for (let j = i + 1; j < liveGroups.length; j++)
        if (overlap(boxes[i], boxes[j])) return false;
      for (const n of nodes)
        if (n.group !== liveGroups[i] && overlap(boxes[i], boxOfNode(n.id))) return false;
      if (init && overlap(boxes[i], boxOfNode(START_ID))) return false;
    }
    return true;
  };
  /**
   * The first try dagre lays the graph out with (nested: with its groups' boxes right), else null; `first` keeps the
   * first no-intersection error, to name when even the plain layout fails.
   */
  let first: Error | null = null;
  let nestedTry = -1;
  const runAny = (compound: boolean): Graph | null => {
    let k = -1;
    for (const order of ORDERS)
      for (const ranker of RANKERS) {
        k += 1;
        if (compound && k < fromTry) continue;
        try {
          const g = run(compound, ranker, order);
          if (!compound) return g;
          if (nestedRight(g)) {
            nestedTry = k;
            return g;
          }
        } catch (error) {
          if (!(error instanceof Error) || error.message !== DAGRE_NO_INTERSECTION)
            throw error;
          first ??= error;
        }
      }
    return null;
  };
  // Groups that each own a run of whole ranks are drawn as layers across the drawing (bands; a right-flow's lanes),
  // as the grid draws a group that owns whole rows; any other grouping is laid out as dagre's nested boxes. When no
  // try lays the nested boxes out right, the plain layout is drawn without the groups' boxes (`undrawnGroups`): a box
  // around a group's members there would hold other groups' nodes, since they share its ranks.
  const plain = runAny(false);
  if (!plain)
    throw new Error(`dagre could not lay this graph out: ${first!.message}`, {
      cause: first,
    });
  const plainReordered = lastReordered;
  let g = plain;
  let framed = liveGroups;
  let bands = liveGroups.length > 0;
  if (bands) {
    const rankY = (id: string) => Math.round((g.node(id) as { y: number }).y);
    for (const gr of liveGroups) {
      const ys = gr.mem.map((n) => rankY(n.id));
      const y0 = Math.min(...ys);
      const y1 = Math.max(...ys);
      const intruder = nodes.some(
        (n) => n.group !== gr && rankY(n.id) >= y0 && rankY(n.id) <= y1,
      );
      if (intruder || (init && rankY(START_ID) >= y0 && rankY(START_ID) <= y1))
        bands = false;
    }
    if (!bands) {
      // the nested layout keeps dagre's order, so a second pass (`layoutDagre`) reuses the first's
      if (!seen.nested) seen.nested = { g: runAny(true), tried: nestedTry };
      nestedTry = seen.nested.tried;
      const nested = seen.nested.g;
      if (nested) g = nested;
      else framed = [];
    }
  }

  seen.reordered = g === plain && plainReordered;

  // --- read the geometry back (top-to-bottom frame) ----------------------------------
  interface TB {
    x: number;
    y: number;
    w: number;
    h: number;
  }
  const at = new Map<string, TB>();
  const nodeTB = (id: string): TB => {
    const v = g.node(id) as {
      x: number;
      y: number;
      width: number;
      height: number;
    };
    return { x: v.x, y: v.y, w: v.width, h: v.height };
  };
  for (const n of nodes) at.set(n.id, nodeTB(n.id));
  if (init) at.set(START_ID, nodeTB(START_ID));
  const grpTB = new Map<LGroup, TB>();
  if (!bands)
    for (const gr of framed) grpTB.set(gr, nodeTB(groupKey(gr.id)));
  interface Raw {
    e: LEdge | null;
    from: string;
    to: string;
    pts: Pt[];
    lab: Pt | null;
  }
  const raws: Raw[] = [];
  const edgeLabel = (name: string, v: string, w: string) =>
    g.edge({ v, w, name }) as {
      points: { x: number; y: number }[];
      x?: number;
      y?: number;
    };
  if (init) {
    const el = edgeLabel("start", START_ID, init.id);
    raws.push({
      e: null,
      from: START_ID,
      to: init.id,
      pts: el.points.map((p) => [p.x, p.y]),
      lab: null,
    });
  }
  for (const e of edges) {
    const el = edgeLabel(`e${e.i}`, e.s.id, e.t.id);
    raws.push({
      e,
      from: e.s.id,
      to: e.t.id,
      pts: el.points.map((p) => [p.x, p.y]),
      lab: e.label && el.x != null && el.y != null ? [el.x, el.y] : null,
    });
  }

  // --- the author's order breaks the tie between a drawing and its mirror ---------------
  // (a searched order has already weighed its mirror, so this turns only a drawing in dagre's own order)
  {
    const rows = new Map<number, LNode[]>();
    for (const n of nodes) {
      const y = Math.round(at.get(n.id)!.y);
      const list = rows.get(y);
      if (list) list.push(n);
      else rows.set(y, [n]);
    }
    let inv = 0;
    let pairs = 0;
    for (const list of rows.values()) {
      const byX = list
        .slice()
        .sort((a, b) => at.get(a.id)!.x - at.get(b.id)!.x);
      for (let a = 0; a < byX.length; a++)
        for (let b = a + 1; b < byX.length; b++) {
          pairs++;
          if (byX[a].i > byX[b].i) inv++;
        }
    }
    if (inv * 2 > pairs) {
      const gw = (g.graph() as { width?: number }).width ?? 0;
      const flip = (x: number) => gw - x;
      for (const v of at.values()) v.x = flip(v.x);
      for (const v of grpTB.values()) v.x = flip(v.x);
      for (const r of raws) {
        r.pts = r.pts.map(([x, y]) => [flip(x), y]);
        if (r.lab) r.lab = [flip(r.lab[0]), r.lab[1]];
      }
    }
  }

  // --- layers: every rank's band, so a turn can be put in the gap between two ----------
  interface Layer {
    y: number;
    half: number;
  }
  const marks: Layer[] = [];
  for (const v of at.values()) marks.push({ y: v.y, half: v.h / 2 });
  for (const r of raws) {
    if (r.e && r.e.s === r.e.t) continue;
    for (let k = 1; k < r.pts.length - 1; k++) {
      const p = r.pts[k];
      const lb = r.e ? labBox.get(r.e) : undefined;
      const isLab =
        !!r.lab &&
        Math.abs(r.lab[0] - p[0]) < 0.5 &&
        Math.abs(r.lab[1] - p[1]) < 0.5;
      marks.push({ y: p[1], half: isLab && lb ? th(lb.w, lb.h) / 2 : 0 });
    }
  }
  for (const v of grpTB.values()) {
    marks.push({ y: v.y - v.h / 2, half: 0 });
    marks.push({ y: v.y + v.h / 2, half: 0 });
  }
  // a band's borders are layers of their own, as thick as its padding (and, down a flow, its name), so nothing turns
  // inside them; a little space is kept between one band's end and the next one's start
  const bandHead = right ? M.grpPad : M.grpPad + M.grpLab;
  const bandFoot = M.grpPad + 10;
  const bandMarks = new Map<LGroup, { top: Layer; bot: Layer }>();
  if (bands)
    for (const gr of liveGroups) {
      const y0 = Math.min(
        ...gr.mem.map((n) => at.get(n.id)!.y - at.get(n.id)!.h / 2),
      );
      const y1 = Math.max(
        ...gr.mem.map((n) => at.get(n.id)!.y + at.get(n.id)!.h / 2),
      );
      // the head starts right after the boxes before the band, so the lines and labels between belong to the band
      const c0 = Math.min(...gr.mem.map((n) => at.get(n.id)!.y));
      let prev = -Infinity;
      for (const v of at.values())
        if (v.y < c0 - 0.5) prev = Math.max(prev, v.y + v.h / 2);
      const top = Number.isFinite(prev)
        ? { y: prev + 2 + bandHead / 2, half: bandHead / 2 }
        : { y: y0 - 1 - bandHead / 2, half: bandHead / 2 };
      const bot = { y: y1 + 1 + bandFoot / 2, half: bandFoot / 2 };
      marks.push(top, bot);
      bandMarks.set(gr, { top, bot });
    }
  marks.sort((a, b) => a.y - b.y);
  const layers: Layer[] = [];
  const layerOfMark = new Map<Layer, Layer>();
  for (const mk of marks) {
    const last = layers[layers.length - 1];
    if (last && Math.abs(last.y - mk.y) < 0.5) {
      last.half = Math.max(last.half, mk.half);
      layerOfMark.set(mk, last);
    } else {
      const l = { ...mk };
      layers.push(l);
      layerOfMark.set(mk, l);
    }
  }
  const layerOf = (y: number): number => {
    let best = 0;
    for (let k = 1; k < layers.length; k++)
      if (Math.abs(layers[k].y - y) < Math.abs(layers[best].y - y)) best = k;
    return best;
  };
  interface Gap {
    top: number;
    bot: number;
    jogs: Jog[];
    extra: number;
  }
  interface Jog {
    edge: Routed;
    seg: number;
    xa: number;
    xb: number;
    up: boolean;
    level: number;
    y: number;
  }
  const gaps: Gap[] = [];
  for (let k = 0; k + 1 < layers.length; k++)
    gaps.push({
      top: layers[k].y + layers[k].half,
      bot: layers[k + 1].y - layers[k + 1].half,
      jogs: [],
      extra: 0,
    });

  // --- ports: the ends on one side of a box share it, in the order of where they go ----
  interface Routed {
    raw: Raw;
    /** Stations: the source port, dagre's bends (and the label's place), the target port. */
    st: Pt[];
    /** Each station's layer. */
    lay: number[];
    srcSide: "T" | "B";
    tgtSide: "T" | "B";
  }
  const routed: Routed[] = [];
  interface End {
    r: Routed;
    src: boolean;
    other: number;
  }
  const sides = new Map<string, End[]>();
  const addEnd = (id: string, side: string, end: End) => {
    const key = `${id}:${side}`;
    const list = sides.get(key);
    if (list) list.push(end);
    else sides.set(key, [end]);
  };
  for (const raw of raws) {
    if (raw.e && raw.e.s === raw.e.t) continue;
    const a = at.get(raw.from)!;
    const b = at.get(raw.to)!;
    const mid = raw.pts.slice(1, -1);
    if (!mid.length) mid.push([(a.x + b.x) / 2, (a.y + b.y) / 2]);
    const first = mid[0];
    const last = mid[mid.length - 1];
    const r: Routed = {
      raw,
      st: [[a.x, a.y], ...mid, [b.x, b.y]],
      lay: [layerOf(a.y), ...mid.map((p) => layerOf(p[1])), layerOf(b.y)],
      srcSide: first[1] >= a.y ? "B" : "T",
      tgtSide: last[1] <= b.y ? "T" : "B",
    };
    routed.push(r);
    addEnd(raw.from, r.srcSide, { r, src: true, other: first[0] });
    addEnd(raw.to, r.tgtSide, { r, src: false, other: last[0] });
  }
  const shapeOf = (id: string) =>
    id === START_ID ? "dot" : byId.get(id)!.shape;
  for (const [key, list] of sides) {
    const id = key.slice(0, key.lastIndexOf(":"));
    const side = key.slice(key.lastIndexOf(":") + 1);
    const v = at.get(id)!;
    list.sort(
      (p, q) =>
        p.other - q.other ||
        (p.r.raw.e?.i ?? -1) - (q.r.raw.e?.i ?? -1) ||
        Number(p.src) - Number(q.src),
    );
    const len = v.w;
    let inset = Math.min(18, len / 4);
    // a pill's round end takes its lines at its middle (a right-flow's ends are its sides here)
    if ((right && shapeOf(id) === "pill") || id === START_ID) inset = len / 2;
    const span = Math.max(0, len - 2 * inset);
    const y = side === "B" ? v.y + v.h / 2 : v.y - v.h / 2;
    list.forEach((end, k) => {
      const lo = v.x - len / 2 + inset + (span * k) / list.length;
      const hi = v.x - len / 2 + inset + (span * (k + 1)) / list.length;
      const x = span <= 0 ? v.x : Math.min(hi, Math.max(lo, end.other));
      const p: Pt = [x, y];
      if (end.src) end.r.st[0] = p;
      else end.r.st[end.r.st.length - 1] = p;
    });
  }

  // --- turns: each in the gap between its two stations, on its own track -------------
  for (const r of routed) {
    for (let k = 1; k < r.st.length; k++) {
      const A = r.st[k - 1];
      const B = r.st[k];
      if (Math.abs(A[0] - B[0]) < 0.5) {
        B[0] = A[0];
        continue;
      }
      // the widest gap between the two stations' layers
      const la = r.lay[k - 1];
      const lb = r.lay[k];
      let gi = -1;
      for (let q = Math.min(la, lb); q < Math.max(la, lb); q++)
        if (gi < 0 || gaps[q].bot - gaps[q].top > gaps[gi].bot - gaps[gi].top)
          gi = q;
      if (gi < 0) gi = Math.min(la, gaps.length - 1);
      if (gi < 0) continue;
      const up = B[1] < A[1];
      gaps[gi].jogs.push({
        edge: r,
        seg: k,
        xa: up ? B[0] : A[0],
        xb: up ? A[0] : B[0],
        up,
        level: 0,
        y: 0,
      });
    }
  }
  for (const gap of gaps) {
    if (!gap.jogs.length) continue;
    // lines that run the same way nest so they do not cross: going right, the one from further left runs lower
    const rightward = gap.jogs
      .filter((j) => j.xb > j.xa)
      .sort((a, b) => b.xa - a.xa || a.xb - b.xb);
    const leftward = gap.jogs
      .filter((j) => j.xb < j.xa)
      .sort((a, b) => a.xa - b.xa || b.xb - a.xb);
    const order = [...rightward, ...leftward];
    const lo = (j: Jog) => Math.min(j.xa, j.xb) - G.track / 2;
    const hi = (j: Jog) => Math.max(j.xa, j.xb) + G.track / 2;
    order.forEach((j, k) => {
      let lev = 0;
      for (let q = 0; q < k; q++) {
        const o = order[q];
        if (lo(o) < hi(j) && lo(j) < hi(o)) lev = Math.max(lev, o.level + 1);
      }
      j.level = lev;
    });
    const levels = Math.max(...gap.jogs.map((j) => j.level)) + 1;
    const need = 2 * G.stub + (levels - 1) * G.track;
    gap.extra = Math.max(0, Math.ceil(need - (gap.bot - gap.top)));
  }
  // a gap with no turn only must not be negative (two layers overlapping: a band's border on its first rank)
  for (const gap of gaps)
    if (!gap.jogs.length) gap.extra = Math.max(0, Math.ceil(gap.top - gap.bot));
  // grow the tight gaps: every layer below a gap moves down by what it grew
  const shiftL: number[] = [0];
  for (let k = 0; k < gaps.length; k++) shiftL.push(shiftL[k] + gaps[k].extra);
  const moved = (y: number) => y + shiftL[layerOf(y)];
  gaps.forEach((gap, k) => {
    if (!gap.jogs.length) return;
    const levels = Math.max(...gap.jogs.map((j) => j.level)) + 1;
    const top = gap.top + shiftL[k];
    const h = gap.bot - gap.top + gap.extra;
    const first = top + (h - (levels - 1) * G.track) / 2;
    for (const j of gap.jogs) j.y = first + j.level * G.track;
  });
  for (const v of at.values()) v.y = moved(v.y);
  for (const [gr, v] of grpTB) {
    const t = moved(v.y - v.h / 2);
    const b = moved(v.y + v.h / 2);
    grpTB.set(gr, { x: v.x, y: (t + b) / 2, w: v.w, h: b - t });
  }
  for (const r of routed) {
    r.st = r.st.map(([x, y], k) => [x, y + shiftL[r.lay[k]]]);
    if (r.raw.lab) r.raw.lab = [r.raw.lab[0], moved(r.raw.lab[1])];
  }
  // a band: from its head border to its foot border, across everything drawn (its name at the start of the band
  // down a flow; at the top of the lane across one)
  if (bands) {
    let x0 = Infinity;
    let x1 = -Infinity;
    for (const v of at.values()) {
      x0 = Math.min(x0, v.x - v.w / 2);
      x1 = Math.max(x1, v.x + v.w / 2);
    }
    for (const r of routed)
      for (const p of r.st) {
        x0 = Math.min(x0, p[0]);
        x1 = Math.max(x1, p[0]);
      }
    for (const e of edges) {
      const raw = raws.find((q) => q.e === e);
      const lb = labBox.get(e);
      if (raw?.lab && lb) {
        x0 = Math.min(x0, raw.lab[0] - tw(lb.w, lb.h) / 2);
        x1 = Math.max(x1, raw.lab[0] + tw(lb.w, lb.h) / 2);
      }
    }
    x0 -= M.grpPad + (right ? M.grpLab : 0);
    x1 += M.grpPad;
    for (const [gr, mk] of bandMarks) {
      const lt = layers.indexOf(layerOfMark.get(mk.top)!);
      const lf = layers.indexOf(layerOfMark.get(mk.bot)!);
      const t = layers[lt].y + shiftL[lt] - mk.top.half;
      const b = layers[lf].y + shiftL[lf] - mk.bot.half + M.grpPad;
      grpTB.set(gr, { x: (x0 + x1) / 2, y: (t + b) / 2, w: x1 - x0, h: b - t });
    }
  }
  // the polyline: through each station, turning on its track
  const lines = new Map<Routed, Pt[]>();
  const jogsOf = new Map<Routed, Jog[]>();
  for (const gap of gaps)
    for (const j of gap.jogs) {
      const list = jogsOf.get(j.edge);
      if (list) list.push(j);
      else jogsOf.set(j.edge, [j]);
    }
  for (const r of routed) {
    const js = jogsOf.get(r) ?? [];
    const out: Pt[] = [r.st[0]];
    for (let k = 1; k < r.st.length; k++) {
      const A = r.st[k - 1];
      const B = r.st[k];
      const j = js.find((q) => q.seg === k);
      if (j) {
        out.push([A[0], j.y], [B[0], j.y]);
      }
      out.push(B);
    }
    // drop repeated points and points on a straight run
    const clean: Pt[] = [];
    for (const p of out) {
      const a = clean[clean.length - 1];
      if (a && Math.abs(a[0] - p[0]) < 0.01 && Math.abs(a[1] - p[1]) < 0.01)
        continue;
      const b = clean[clean.length - 2];
      if (
        a &&
        b &&
        ((Math.abs(b[0] - a[0]) < 0.01 && Math.abs(a[0] - p[0]) < 0.01) ||
          (Math.abs(b[1] - a[1]) < 0.01 && Math.abs(a[1] - p[1]) < 0.01))
      )
        clean[clean.length - 1] = p;
      else clean.push(p);
    }
    lines.set(r, clean);
  }

  // --- loops: out of the box's far side and back, the label beside. A loop whose label would sit on another label or
  // a box there goes out the near side instead, only when nothing is there: no box, label, other loop or edge line
  // (dagre made room on the far side only), and no group frame (a drawing with groups keeps every loop far) ---------
  const loops = new Map<LEdge, { pts: Pt[]; lab: Pt | null }>();
  const labelAt = (c: Pt, lb: { w: number; h: number }): Box => {
    const w = tw(lb.w, lb.h);
    const h = th(lb.w, lb.h);
    return { x: c[0] - w / 2, y: c[1] - h / 2, w, h };
  };
  const hits = (a: Box, b: Box) =>
    a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
  /** Whether the segment p–q touches box b (Liang–Barsky clipping). */
  const crossesBox = (p: Pt, q: Pt, b: Box) => {
    let t0 = 0;
    let t1 = 1;
    const dx = q[0] - p[0];
    const dy = q[1] - p[1];
    for (const [pp, qq] of [
      [-dx, p[0] - b.x],
      [dx, b.x + b.w - p[0]],
      [-dy, p[1] - b.y],
      [dy, b.y + b.h - p[1]],
    ]) {
      if (pp === 0) {
        if (qq < 0) return false;
        continue;
      }
      const r = qq / pp;
      if (pp < 0) t0 = Math.max(t0, r);
      else t1 = Math.min(t1, r);
      if (t0 > t1) return false;
    }
    return true;
  };
  const taken: Box[] = [];
  for (const r of routed) {
    const lb = r.raw.e ? labBox.get(r.raw.e) : undefined;
    if (lb && r.raw.lab) taken.push(labelAt(r.raw.lab, lb));
  }
  for (const v of at.values())
    taken.push({ x: v.x - v.w / 2, y: v.y - v.h / 2, w: v.w, h: v.h });
  const segs: [Pt, Pt][] = [];
  for (const pts of lines.values())
    for (let i = 1; i < pts.length; i++) segs.push([pts[i - 1], pts[i]]);
  const mayMove = !opts.loopsFar && framed.length === 0;
  // every loop's two loopSides, first: a loop moved near must also stay off the loops placed after it (far, until moved)
  const loopSides = raws
    .filter((raw) => raw.e && raw.e.s === raw.e.t)
    .map((raw) => {
      const e = raw.e!;
      const v = at.get(raw.from)!;
      const q = Math.min(10, v.h / 4);
      const lb = labBox.get(e);
      const [far, near] = [1, -1].map((s) => {
        const x1 = v.x + (s * v.w) / 2;
        const xv = x1 + s * G.loop;
        const lab: Pt | null = lb
          ? [xv + s * (4 + tw(lb.w, lb.h) / 2), v.y]
          : null;
        const loop: Box = {
          x: Math.min(x1, xv),
          y: v.y - q,
          w: G.loop,
          h: 2 * q,
        };
        return {
          pts: [
            [x1, v.y - q],
            [xv, v.y - q],
            [xv, v.y + q],
            [x1, v.y + q],
          ] as Pt[],
          lab,
          /** What the loop covers: its line's box and its label's. */
          foot: lab && lb ? [loop, labelAt(lab, lb)] : [loop],
        };
      });
      return { e, lb, far, near, chosen: far };
    });
  let movedLoops = 0;
  loopSides.forEach((s, k) => {
    const others = loopSides.flatMap((o, j) => (j === k ? [] : o.chosen.foot));
    const labelFree =
      !s.far.lab ||
      !s.lb ||
      ![...taken, ...loopSides.slice(0, k).flatMap((o) => o.chosen.foot)].some(
        (b) => hits(labelAt(s.far.lab!, s.lb!), b),
      );
    const nearFree = s.near.foot.every(
      (f) =>
        ![...taken, ...others].some((b) => hits(f, b)) &&
        !segs.some(([p, r]) => crossesBox(p, r, f)),
    );
    if (mayMove && !labelFree && nearFree) {
      s.chosen = s.near;
      movedLoops += 1;
    }
  });
  for (const s of loopSides) loops.set(s.e, { pts: s.chosen.pts, lab: s.chosen.lab });

  // --- back to the author's direction, and into the drawing's own box ------------------
  const T = (p: Pt): Pt => (right ? [p[1], p[0]] : [p[0], p[1]]);
  const boxOf = (v: TB): Box => {
    const c = T([v.x, v.y]);
    const w = right ? v.h : v.w;
    const h = right ? v.w : v.h;
    return { x: c[0] - w / 2, y: c[1] - h / 2, w, h };
  };
  for (const n of nodes) {
    const b = boxOf(at.get(n.id)!);
    n.x = b.x;
    n.y = b.y;
  }
  for (const e of edges) {
    const lb = labBox.get(e);
    let pts: Pt[];
    let lc: Pt | null;
    const loop = loops.get(e);
    if (loop) {
      pts = loop.pts.map(T);
      lc = loop.lab ? T(loop.lab) : null;
    } else {
      const r = routed.find((q) => q.raw.e === e)!;
      pts = lines.get(r)!.map(T);
      lc = r.raw.lab ? T(r.raw.lab) : null;
    }
    e.pts = pts;
    e.ps = pts[0];
    e.pt = pts[pts.length - 1];
    if (lb && lc) {
      const lab: Lab = {
        lines: lb.lines,
        w: lb.w,
        h: lb.h,
        x: lc[0] - lb.w / 2,
        y: lc[1] - lb.h / 2,
        cx: lc[0],
      };
      e.lab = lab;
    } else e.lab = null;
  }
  // a group: dagre's cluster box, grown to hold its name above its first nodes
  for (const gr of framed) {
    const b = boxOf(grpTB.get(gr)!);
    let x0 = b.x;
    let y0 = b.y;
    let x1 = b.x + b.w;
    let y1 = b.y + b.h;
    for (const n of gr.mem) {
      x0 = Math.min(x0, n.x - M.grpPad);
      x1 = Math.max(x1, n.x + n.w2 + M.grpPad);
      y0 = Math.min(y0, n.y - M.grpPad - M.grpLab);
      y1 = Math.max(y1, n.y + n.h2 + M.grpPad);
    }
    gr.x = x0;
    gr.y = y0;
    gr.w = x1 - x0;
    gr.h = y1 - y0;
  }
  let start: StartMark | null = null;
  if (init) {
    const r = routed.find((q) => q.raw.e === null)!;
    const pts = lines.get(r)!.map(T);
    const dotC = T([at.get(START_ID)!.x, at.get(START_ID)!.y]);
    start = { dot: dotC, pts };
  }

  // the drawing's box: everything, then the outer margin
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  const take = (x0: number, y0: number, x1: number, y1: number) => {
    minX = Math.min(minX, x0);
    minY = Math.min(minY, y0);
    maxX = Math.max(maxX, x1);
    maxY = Math.max(maxY, y1);
  };
  for (const n of nodes) take(n.x, n.y, n.x + n.w2, n.y + n.h2);
  for (const gr of framed) take(gr.x, gr.y, gr.x + gr.w, gr.y + gr.h);
  for (const e of edges) {
    for (const p of e.pts as Pt[]) take(p[0], p[1], p[0], p[1]);
    if (e.lab) take(e.lab.x, e.lab.y, e.lab.x + e.lab.w, e.lab.y + e.lab.h);
  }
  if (start)
    take(
      start.dot[0] - M.dotR,
      start.dot[1] - M.dotR,
      start.dot[0] + M.dotR,
      start.dot[1] + M.dotR,
    );
  if (!Number.isFinite(minX)) {
    minX = 0;
    minY = 0;
    maxX = 0;
    maxY = 0;
  }
  const dx = M.outer - minX;
  const dy = M.outer - minY;
  const mv = (p: Pt): Pt => [p[0] + dx, p[1] + dy];
  for (const n of nodes) {
    n.x += dx;
    n.y += dy;
    n.cx = n.x + n.w2 / 2;
    n.cy = n.y + n.h2 / 2;
  }
  for (const gr of framed) {
    gr.x += dx;
    gr.y += dy;
  }
  // the drawn boxes, grown and shifted, must still each hold no other node and no two overlap: else the next try
  if (framed.length && nestedTry >= 0) {
    const apart = (a: Box, b: Box) =>
      a.x + a.w <= b.x + 0.5 || b.x + b.w <= a.x + 0.5 || a.y + a.h <= b.y + 0.5 || b.y + b.h <= a.y + 0.5;
    const wrong = framed.some(
      (gr) =>
        nodes.some((n) => n.group !== gr && !apart(gr, { x: n.x, y: n.y, w: n.w2, h: n.h2 })) ||
        framed.some((o) => o !== gr && !apart(gr, o)),
    );
    if (wrong) return layoutDagre(spec, kind, dir, opts, nestedTry + 1);
  }
  for (const e of edges) {
    e.pts = (e.pts as Pt[]).map(mv);
    e.ps = e.pts[0] as Pt;
    e.pt = e.pts[e.pts.length - 1] as Pt;
    if (e.lab) {
      e.lab.x += dx;
      e.lab.y += dy;
      e.lab.cx += dx;
    }
  }
  if (start) start = { dot: mv(start.dot), pts: start.pts.map(mv) };
  // reading order: rank by rank along the flow, then across it
  const along = (n: LNode) => (right ? n.cx : n.cy);
  const across = (n: LNode) => (right ? n.cy : n.cx);
  const ranks = [...new Set(nodes.map((n) => Math.round(along(n))))].sort(
    (a, b) => a - b,
  );
  for (const n of nodes) {
    n.r = ranks.indexOf(Math.round(along(n)));
    n.c = 0;
  }
  for (const rk of ranks.keys()) {
    nodes
      .filter((n) => n.r === rk)
      .sort((a, b) => across(a) - across(b) || a.i - b.i)
      .forEach((n, k) => (n.c = k));
  }
  const W = Math.ceil(maxX - minX + 2 * M.outer);
  const H = Math.ceil(maxY - minY + 2 * M.outer);
  return {
    W,
    H,
    prims: drawGraph(nodes, edges, framed, start),
    nodes,
    edges,
    init,
    undrawnGroups: liveGroups.length - framed.length,
    movedLoops,
  };
}

/** A flow or state laid out the way the reader draws it: the author's grid when placed, else the graph layout. */
export function layoutAuto(spec: GraphSpec, kind: "flow" | "state"): Layout {
  return placedByAuthor(spec)
    ? layoutGraph(spec, kind)
    : layoutDagre(spec, kind);
}

// --- fitting the column ------------------------------------------------------------------

/** How a candidate was made, for the tests and the drawn-layout check. */
export type FitWay =
  "grid" | "as-written" | "rows" | "turned-down" | "stacked-groups";

export interface Fitted {
  layout: Layout;
  way: FitWay;
  /** Rows of this many nodes, for `rows`. */
  per?: number;
}

export interface FitLayouts {
  /** What the broad column (1152 px and wider) draws. */
  broad: Fitted;
  /** What the desktop column (612 px) draws: the same object as `broad` when one layout serves both. */
  wide: Fitted;
  /** What the phone column (358 px) draws: the same object as `wide` when one layout serves both. */
  narrow: Fitted;
}

/**
 * The order of a right-flow along its ranks when it is a single line (one node a rank, the start of the flow first),
 * else null: only such a flow wraps into rows. A group must be a run of that line, so each starts its own band.
 */
function lineOf(L: Layout): LNode[] | null {
  const byRank = new Map<number, LNode[]>();
  for (const n of L.nodes) {
    const list = byRank.get(n.r);
    if (list) list.push(n);
    else byRank.set(n.r, [n]);
  }
  for (const list of byRank.values()) if (list.length > 1) return null;
  return L.nodes.slice().sort((a, b) => a.r - b.r);
}

/** Wrap a single-line right-flow into rows of `per` nodes; with groups, each group starts a band of its own rows. */
function wrapped(
  spec: GraphSpec,
  kind: "flow" | "state",
  line: LNode[],
  per: number,
): Layout | null {
  const groupOf = (n: LNode) => n.group?.id ?? null;
  // a group must be one run of the line
  const seen = new Set<string>();
  let prev: string | null = null;
  for (const n of line) {
    const gid = groupOf(n);
    if (gid !== prev && gid !== null) {
      if (seen.has(gid)) return null;
      seen.add(gid);
    }
    prev = gid;
  }
  const place = new Map<string, [number, number]>();
  let row = 0;
  let col = 0;
  prev = undefined as unknown as string | null;
  let first = true;
  for (const n of line) {
    const gid = groupOf(n);
    if (!first && (gid !== prev || col >= per)) {
      row += 1;
      col = 0;
    }
    place.set(n.id, [row, col]);
    col += 1;
    prev = gid;
    first = false;
  }
  return layoutGraph(
    {
      ...spec,
      direction: "right",
      nodes: spec.nodes.map((n) => ({
        ...n,
        at: place.get(String(n.id)) ?? null,
      })),
    },
    kind,
  );
}

/**
 * The candidates, in the order the fit prefers them: as written; a right-flow wrapped into rows (most nodes a row
 * first) or turned down; the groups stacked; each laid out once.
 */
function candidates(spec: GraphSpec, kind: "flow" | "state"): Fitted[] {
  const out: Fitted[] = [];
  // a dagre layout that moved a loop is followed by its twin with every loop on the far side (the drawing as it was):
  // `pick` draws the twin for a column the moved layout does not fit; when nothing fits, the narrower scrolls unless
  // its labels overlap more (the moved one on a tie, its loops being in clear space)
  const dagre = (way: FitWay, dir?: Dir, opts: Options = {}) => {
    const L = layoutDagre(spec, kind, dir, opts);
    out.push({ layout: L, way });
    if (L.movedLoops)
      out.push({
        layout: layoutDagre(spec, kind, dir, { ...opts, loopsFar: true }),
        way,
      });
    return L;
  };
  const asWritten = dagre("as-written");
  const right = spec.direction !== "down";
  if (right) {
    const line = lineOf(asWritten);
    if (line && line.length > 2) {
      // rows are drawn on the grid, whose router is what makes crossings: a wrap that crosses more than the flow
      // as written is not offered (a plain chain wraps; a chain with many skips turns down instead)
      const most = scoreLayout(asWritten).crossings;
      // a row of more than 9 nodes is wider than the broad column at the floor (a 6-chain is 832 px, about 145 px a
      // node), so wider rows are not tried
      for (let per = Math.min(line.length - 1, 9); per >= 2; per--) {
        const L = wrapped(spec, kind, line, per);
        if (!L) break;
        if (scoreLayout(L).crossings > most) continue;
        out.push({ layout: L, way: "rows", per });
        if (fitsColumn(L.W, NARROW_COLUMN)) break;
      }
    }
    dagre("turned-down", "down");
  }
  if ((spec.groups ?? []).length > 1)
    dagre("stacked-groups", "down", { stackGroups: true });
  return out;
}

function pick(all: Fitted[], column: number): Fitted {
  // a layout that draws every group's box wins over one that could not, even when it scrolls
  const whole = all.filter((c) => !c.layout.undrawnGroups);
  const pool = whole.length ? whole : all;
  const fit = pool.find((c) => fitsColumn(c.layout.W, column));
  if (fit) return fit;
  // nothing fits: the narrowest scrolls (the reader offers it whole), among those whose labels overlap nothing when
  // any does (a loops-far twin can be the narrower by a few px and lay a loop's label over another's)
  const overlaps = new Map(
    pool.map((c) => [c, scoreLayout(c.layout).labelOverlaps]),
  );
  const fewest = Math.min(...overlaps.values());
  return pool
    .filter((c) => overlaps.get(c) === fewest)
    .reduce((a, b) =>
      floorWidth(b.layout.W) < floorWidth(a.layout.W) ? b : a,
    );
}

/**
 * The layouts the reader draws for a flow or state: one for the broad column, one for the desktop column and one for
 * the phone column (the same object where one fits a narrower column too). An author's grid is drawn as placed, in all.
 */
export function fitLayouts(
  spec: GraphSpec,
  kind: "flow" | "state",
): FitLayouts {
  if (placedByAuthor(spec)) {
    const one: Fitted = { layout: layoutGraph(spec, kind), way: "grid" };
    return { broad: one, wide: one, narrow: one };
  }
  const all = candidates(spec, kind);
  const broad = pick(all, BROAD_COLUMN);
  // a drawing that fits a narrower column as the wider one draws it stays one drawing
  const wide = fitsColumn(broad.layout.W, WIDE_COLUMN)
    ? broad
    : pick(all, WIDE_COLUMN);
  const narrow = fitsColumn(wide.layout.W, NARROW_COLUMN)
    ? wide
    : pick(all, NARROW_COLUMN);
  return { broad, wide, narrow };
}

/** The numbers of a fitted pair, for the tests and the drawn-layout check. */
export function fitScore(f: FitLayouts) {
  return {
    broad: {
      way: f.broad.way,
      per: f.broad.per,
      ...scoreLayout(f.broad.layout),
    },
    wide: { way: f.wide.way, per: f.wide.per, ...scoreLayout(f.wide.layout) },
    narrow: {
      way: f.narrow.way,
      per: f.narrow.per,
      ...scoreLayout(f.narrow.layout),
    },
  };
}
