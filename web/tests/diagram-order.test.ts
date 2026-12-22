import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { graphSpec } from "../src/lib/native/diagram-draw";
import { fitLayouts, layoutDagre } from "../src/lib/native/diagram-graph";
import type { GraphSpec, Layout } from "../src/lib/native/diagram-layout";
import { diagramBlocks } from "../src/lib/native/diagram-measure";
import {
  fitsColumn,
  NARROW_COLUMN,
  scoreLayout,
  WIDE_COLUMN,
} from "../src/lib/native/diagram-score";

import {
  AT,
  AT_STATE,
  CHAIN,
  F1,
  F2,
  F3,
  F4,
  G9,
  G9_BACKENDS,
  G9_DAGRE_CROSSINGS,
  G9_SCREENS,
  type GraphFixture,
} from "./fixtures/diagram-graphs";

// A flow or state the author did not place is drawn with each rank in the order of fewest crossings the search finds,
// and in the author's order whenever that order is no worse (`diagram-order.ts`). G9 is the shape of a reader's report:
// five screens to six backends drawn with 14 crossings where an order with 3 exists.

const clone = (f: GraphFixture): GraphSpec => structuredClone(f.spec);

function permutations<T>(items: T[]): T[][] {
  if (items.length <= 1) return [items.slice()];
  const out: T[][] = [];
  items.forEach((x, i) => {
    const rest = items.slice(0, i).concat(items.slice(i + 1));
    for (const p of permutations(rest)) out.push([x, ...p]);
  });
  return out;
}

/** The crossings of a two-rank drawing in the given orders: pairs of edges whose ends stand in opposite orders. */
function crossingsOf(spec: GraphSpec, top: string[], bottom: string[]): number {
  const at = new Map<string, number>();
  top.forEach((id, i) => at.set(id, i));
  bottom.forEach((id, i) => at.set(id, i));
  const es = spec.edges ?? [];
  let c = 0;
  for (let a = 0; a < es.length; a++)
    for (let b = a + 1; b < es.length; b++) {
      const [s1, t1, s2, t2] = [es[a].from, es[a].to, es[b].from, es[b].to].map(
        (id) => at.get(id)!,
      );
      if ((s1 - s2) * (t1 - t2) < 0) c++;
    }
  return c;
}

/** Every order of both ranks (5! × 6!): the least crossings, and the first pair of orders that has it. */
function bruteForce(spec: GraphSpec, top: string[], bottom: string[]) {
  let least = Infinity;
  let first: [string[], string[]] = [top, bottom];
  const bottoms = permutations(bottom);
  for (const t of permutations(top))
    for (const b of bottoms) {
      const c = crossingsOf(spec, t, b);
      if (c < least) {
        least = c;
        first = [t, b];
      }
    }
  return { least, first };
}

/** The node ids of each rank, left to right (ranks top to bottom). */
function ranksOf(L: Layout): string[][] {
  const rows = new Map<number, Layout["nodes"][number][]>();
  for (const n of L.nodes) {
    const y = Math.round(n.cy);
    rows.set(y, [...(rows.get(y) ?? []), n]);
  }
  return [...rows.keys()]
    .sort((a, b) => a - b)
    .map((y) =>
      rows
        .get(y)!
        .sort((a, b) => a.cx - b.cx)
        .map((n) => n.id),
    );
}

const G9_LEAST = bruteForce(G9.spec, G9_SCREENS, G9_BACKENDS);

describe("the order of each rank", () => {
  it("G9: drawn with the least crossings any order of its two ranks has (dagre's own order: 14)", () => {
    expect(crossingsOf(G9.spec, G9_SCREENS, G9_BACKENDS)).toBe(30);
    expect(G9_LEAST.least).toBe(3);
    expect(G9_DAGRE_CROSSINGS).toBeGreaterThan(G9_LEAST.least);
    const L = layoutDagre(clone(G9), G9.kind);
    expect(scoreLayout(L).crossings).toBe(G9_LEAST.least);
    // the drawing's own orders cross exactly as counted
    const [top, bottom] = ranksOf(L);
    expect(crossingsOf(G9.spec, top, bottom)).toBe(G9_LEAST.least);
    const fit = fitLayouts(clone(G9), G9.kind);
    expect(scoreLayout(fit.wide.layout).crossings).toBe(G9_LEAST.least);
    expect(scoreLayout(fit.narrow.layout).crossings).toBe(G9_LEAST.least);
  });

  it("a flow written in an order with the least crossings is drawn in that order, left to right in each rank", () => {
    const [top, bottom] = G9_LEAST.first;
    const spec = clone(G9);
    const byId = new Map(spec.nodes.map((n) => [n.id, n]));
    spec.nodes = [...top, ...bottom].map((id) => byId.get(id)!);
    const L = layoutDagre(spec, "flow");
    expect(ranksOf(L)).toEqual([top, bottom]);
    expect(scoreLayout(L).crossings).toBe(G9_LEAST.least);
  });

  it("F1: B, C and D keep the author's order (a tie with their mirror)", () => {
    const L = layoutDagre(clone(F1), F1.kind);
    expect(ranksOf(L)).toEqual([["a"], ["b", "c", "d"], ["e"]]);
  });
});

// --- no drawing reads worse than before the search -------------------------------------------

/**
 * The fitted numbers of every existing graph fixture as drawn before the order search (dagre's own order), per column:
 * [way, W, crossings, label overlaps, cut labels, edges through nodes].
 */
type Row = [string, number, number, number, number, number];
const BEFORE: Record<string, { wide: Row; narrow: Row }> = {
  F1: {
    wide: ["as-written", 406, 0, 0, 0, 0],
    narrow: ["as-written", 406, 0, 0, 0, 0],
  },
  F2: {
    wide: ["turned-down", 343, 2, 0, 0, 0],
    narrow: ["turned-down", 343, 2, 0, 0, 0],
  },
  F3: {
    wide: ["as-written", 400, 2, 0, 0, 0],
    narrow: ["as-written", 400, 2, 0, 0, 0],
  },
  F4: {
    wide: ["turned-down", 306, 1, 0, 0, 0],
    narrow: ["turned-down", 306, 1, 0, 0, 0],
  },
  CHAIN: { wide: ["rows", 709, 0, 0, 0, 0], narrow: ["rows", 400, 0, 0, 0, 0] },
  AT: { wide: ["grid", 438, 1, 0, 0, 0], narrow: ["grid", 438, 1, 0, 0, 0] },
  AT_STATE: {
    wide: ["grid", 242, 0, 0, 0, 0],
    narrow: ["grid", 242, 0, 0, 0, 0],
  },
  "drawn#grid": {
    wide: ["grid", 1026, 0, 0, 0, 0],
    narrow: ["grid", 1026, 0, 0, 0, 0],
  },
  "native#pipeline": {
    wide: ["grid", 376, 0, 0, 0, 0],
    narrow: ["grid", 376, 0, 0, 0, 0],
  },
  "native#card-states": {
    wide: ["grid", 305, 0, 0, 0, 0],
    narrow: ["grid", 305, 0, 0, 0, 0],
  },
  "native#single-final": {
    wide: ["as-written", 200, 0, 0, 0, 0],
    narrow: ["as-written", 200, 0, 0, 0, 0],
  },
};

/** The fixtures above, with the graph blocks of the drawn-layout document and the native graph fixture. */
function corpus(): { name: string; kind: "flow" | "state"; spec: GraphSpec }[] {
  const out = [F1, F2, F3, F4, CHAIN, AT, AT_STATE].map((f) => ({
    name: f.name,
    kind: f.kind,
    spec: clone(f),
  }));
  for (const [tag, path] of [
    ["drawn", "./fixtures/drawn-layout.md"],
    ["native", "../../tests/fixtures/native/diagrams-graph.md"],
  ]) {
    const text = readFileSync(
      fileURLToPath(new URL(path, import.meta.url)),
      "utf8",
    );
    for (const b of diagramBlocks(text)) {
      const kind = (b.block as { kind?: string }).kind;
      // the drawn-layout document's G9 is G9 itself, pinned at its least crossings above
      if (tag === "drawn" && b.id === "g9") continue;
      if (kind === "flow" || kind === "state")
        out.push({ name: `${tag}#${b.id}`, kind, spec: graphSpec(b.block) });
    }
  }
  return out;
}

/** The text scale a drawing is shown at in a column (1: full size), 0 when it scrolls there. */
const shownAt = (W: number, column: number) =>
  fitsColumn(W, column) ? Math.min(1, column / W) : 0;

describe("no existing graph fixture reads worse", () => {
  const all = corpus();
  // the drawn-layout document's F1 to F4 and chain are the fixtures themselves
  const before = (name: string) =>
    BEFORE[name] ?? BEFORE[name.replace(/^drawn#/, "").toUpperCase()];

  it("covers every graph block of the two documents", () => {
    expect(all.map((x) => x.name)).toEqual([
      "F1",
      "F2",
      "F3",
      "F4",
      "CHAIN",
      "AT",
      "AT_STATE",
      "drawn#f1",
      "drawn#f2",
      "drawn#f3",
      "drawn#f4",
      "drawn#chain",
      "drawn#grid",
      "native#pipeline",
      "native#card-states",
      "native#single-final",
    ]);
    for (const x of all) expect(before(x.name), x.name).toBeDefined();
  });

  for (const x of all)
    it(`${x.name}: no more crossings, overlaps, cut labels or edges through nodes; shown no smaller in either column`, () => {
      const fit = fitLayouts(structuredClone(x.spec), x.kind);
      for (const [col, column] of [
        ["wide", WIDE_COLUMN],
        ["narrow", NARROW_COLUMN],
      ] as const) {
        const L = fit[col].layout;
        const s = scoreLayout(L);
        const [, W, crossings, overlaps, cut, through] = before(x.name)[col];
        const at = `${x.name} ${col}`;
        expect(s.crossings, at).toBeLessThanOrEqual(crossings);
        expect(s.labelOverlaps, at).toBeLessThanOrEqual(overlaps);
        expect(s.cutLabels, at).toBeLessThanOrEqual(cut);
        expect(s.throughNodes, at).toBeLessThanOrEqual(through);
        expect(shownAt(L.W, column), at).toBeGreaterThanOrEqual(
          shownAt(W, column),
        );
        // wider only for fewer crossings (F4: 306 to 319 px for one crossing less, full size in both columns)
        if (s.crossings === crossings) expect(L.W, at).toBeLessThanOrEqual(W);
      }
    });

  it("lays every fixture out the same way twice, with the order chosen afresh each time", () => {
    for (const [k, x] of [
      ...all,
      { name: "G9", kind: G9.kind, spec: clone(G9) },
    ].entries()) {
      // an unread field makes each call decide its order again instead of reusing the first's
      const a = fitLayouts(
        { ...structuredClone(x.spec), probe: `a${k}` } as GraphSpec,
        x.kind,
      );
      const b = fitLayouts(
        { ...structuredClone(x.spec), probe: `b${k}` } as GraphSpec,
        x.kind,
      );
      for (const col of ["wide", "narrow"] as const)
        expect(JSON.stringify(b[col].layout.prims), `${x.name} ${col}`).toBe(
          JSON.stringify(a[col].layout.prims),
        );
    }
  });
});
