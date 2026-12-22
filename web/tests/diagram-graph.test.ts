import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { NativeChapter } from "@/lib/native";
import {
  fitLayouts,
  layoutAuto,
  layoutDagre,
} from "../src/lib/native/diagram-graph";
import { layoutGraph } from "../src/lib/native/diagram-layout";
import {
  ALL_COLUMNS,
  measureDocument,
} from "../src/lib/native/diagram-measure";
import {
  fitsColumn,
  NARROW_COLUMN,
  scoreLayout,
  WIDE_COLUMN,
} from "../src/lib/native/diagram-score";

import {
  AT,
  CHAIN,
  F1,
  F2,
  F3,
  F4,
  type GraphFixture,
} from "./fixtures/diagram-graphs";

// Flows and states the author did not place are laid out by dagre's own geometry, drawn orthogonally, and fitted to
// the reader's two columns. The bars below are what fixtures F1 to F4 must reach: no crossings for F1's side-by-side
// row, at most 3 for F3, both columns for F2 and F4.

const clone = (f: GraphFixture) => structuredClone(f.spec);
const asWritten = (f: GraphFixture) => layoutDagre(clone(f), f.kind);
const hash = (f: GraphFixture) => {
  const fit = fitLayouts(clone(f), f.kind);
  return JSON.stringify([
    fit.wide.layout.W,
    fit.wide.layout.H,
    fit.wide.layout.prims,
    fit.narrow.layout.W,
    fit.narrow.layout.H,
    fit.narrow.layout.prims,
  ]);
};

describe("graph layout", () => {
  it("F1: B, C and D side by side, in the author's order, with no crossings", () => {
    const L = asWritten(F1);
    const at = (id: string) => L.nodes.find((n) => n.id === id)!;
    const [b, c, d] = ["b", "c", "d"].map(at);
    expect(b.cy).toBe(c.cy);
    expect(c.cy).toBe(d.cy);
    expect(b.cx).toBeLessThan(c.cx);
    expect(c.cx).toBeLessThan(d.cx);
    expect(at("a").cy).toBeLessThan(b.cy);
    expect(at("e").cy).toBeGreaterThan(b.cy);
    const s = scoreLayout(L);
    expect(s.crossings).toBe(0);
    expect(s.throughNodes).toBe(0);
  });

  it("F3: at most 3 crossings, no label on a label or a box, no edge through a box", () => {
    const s = scoreLayout(asWritten(F3));
    expect(s.crossings).toBeLessThanOrEqual(3);
    expect(s.labelOverlaps).toBe(0);
    expect(s.throughNodes).toBe(0);
    expect(s.cutLabels).toBe(0);
    // every labelled edge keeps its label
    const L = asWritten(F3);
    expect(L.edges.filter((e) => e.label && e.lab)).toHaveLength(
      F3.spec.edges!.filter((e) => e.label).length,
    );
  });

  it("draws every line orthogonally", () => {
    for (const f of [F1, F2, F3, F4]) {
      for (const L of [
        asWritten(f),
        fitLayouts(clone(f), f.kind).narrow.layout,
      ])
        for (const e of L.edges) {
          const pts = e.pts as [number, number][];
          for (let i = 1; i < pts.length; i++) {
            const dx = Math.abs(pts[i][0] - pts[i - 1][0]);
            const dy = Math.abs(pts[i][1] - pts[i - 1][1]);
            expect(
              Math.min(dx, dy),
              `${f.name} ${e.s.id}>${e.t.id}`,
            ).toBeLessThan(0.01);
          }
        }
    }
  });

  it("F2: one layout fits the 612 px column and one the 358 px column, at the 11 px floor", () => {
    expect(fitsColumn(asWritten(F2).W, WIDE_COLUMN)).toBe(false);
    const fit = fitLayouts(clone(F2), F2.kind);
    expect(fitsColumn(fit.wide.layout.W, WIDE_COLUMN)).toBe(true);
    expect(fitsColumn(fit.narrow.layout.W, NARROW_COLUMN)).toBe(true);
    for (const L of [fit.wide.layout, fit.narrow.layout]) {
      const s = scoreLayout(L);
      expect(s.labelOverlaps).toBe(0);
      expect(s.throughNodes).toBe(0);
      expect(s.cutLabels).toBe(0);
      // the five groups are all still drawn
      expect(L.prims.regions).toHaveLength(5);
    }
  });

  it("F4: every back edge has its own label, apart from the others, fitting both columns", () => {
    const fit = fitLayouts(clone(F4), F4.kind);
    for (const [L, col] of [
      [fit.wide.layout, WIDE_COLUMN],
      [fit.narrow.layout, NARROW_COLUMN],
    ] as const) {
      expect(fitsColumn(L.W, col)).toBe(true);
      const s = scoreLayout(L);
      expect(s.labelOverlaps).toBe(0);
      expect(s.throughNodes).toBe(0);
      expect(s.cutLabels).toBe(0);
      expect(L.edges.every((e) => e.lab !== null)).toBe(true);
      // the start dot and its line are drawn
      expect(L.prims.shapes.some((p) => p.cls === "dg-start")).toBe(true);
    }
  });

  it("is deterministic: two layouts of one spec are the same, drawing for drawing", () => {
    for (const f of [F1, F2, F3, F4]) expect(hash(f), f.name).toBe(hash(f));
  });

  it("keeps an author's grid: any `at` lays out on the grid, as placed", () => {
    expect(JSON.stringify(layoutAuto(clone(AT), AT.kind).prims)).toBe(
      JSON.stringify(layoutGraph(clone(AT), AT.kind).prims),
    );
    const fit = fitLayouts(clone(AT), AT.kind);
    expect(fit.wide.way).toBe("grid");
    expect(fit.narrow).toBe(fit.wide);
  });

  it("a plain long chain wraps into rows; one that fits stays as written", () => {
    const fit = fitLayouts(clone(CHAIN), CHAIN.kind);
    expect(fit.wide.way).toBe("rows");
    expect(fitsColumn(fit.wide.layout.W, WIDE_COLUMN)).toBe(true);
    expect(fitsColumn(fit.narrow.layout.W, NARROW_COLUMN)).toBe(true);
    expect(scoreLayout(fit.narrow.layout).crossings).toBe(0);
    const short = fitLayouts(clone(F1), F1.kind);
    expect(short.wide.way).toBe("as-written");
    expect(short.narrow).toBe(short.wide);
  });
});

// --- the reader's markup: both layouts drawn on the server, CSS picks ------------------------

const q = (s: string | null | undefined) => JSON.stringify(s ?? "");
function source(id: string, f: GraphFixture): string {
  const s = f.spec;
  const lines = [
    `\`\`\`diagram #${id}`,
    `kind: ${f.kind}`,
    `title: ${f.name}`,
    `direction: ${s.direction ?? "right"}`,
  ];
  if (s.initial) lines.push(`initial: ${s.initial}`);
  if (s.final?.length) lines.push(`final: [${s.final.join(", ")}]`);
  lines.push("nodes:");
  for (const n of s.nodes)
    lines.push(`  - {id: ${n.id}, label: ${q(n.label)}}`);
  if (s.groups?.length) {
    lines.push("groups:");
    for (const g of s.groups)
      lines.push(
        `  - {id: ${g.id}, label: ${q(g.label)}, nodes: [${g.nodes.join(", ")}]}`,
      );
  }
  lines.push("edges:");
  for (const e of s.edges ?? [])
    lines.push(
      `  - {from: ${e.from}, to: ${e.to}${e.label ? `, label: ${q(e.label)}` : ""}}`,
    );
  lines.push("```", "");
  return lines.join("\n");
}

describe("the reader draws the fitted layouts", () => {
  const HEADER = "---\nformat: native\nsyntax: 1\n---\n";
  const html = (look: "old" | "library") =>
    renderToStaticMarkup(
      createElement(NativeChapter, {
        format: "native",
        look,
        source: HEADER + source("f1", F1) + "\n" + source("chain", CHAIN),
      }),
    );

  for (const look of ["old", "library"] as const) {
    it(`${look}: a drawing that fits every column is one svg; one that does not is one svg a layout, marked with its columns`, () => {
      const out = html(look);
      expect(out).not.toContain("kb-ch-unshowable");
      const svgs = out.match(/<svg class="dg__svg[^"]*"/g) ?? [];
      // F1 once; the chain three times (in one row in the broad box, rows of 5, rows of 3); the library's full view
      // mounts only when opened
      expect(svgs).toEqual([
        '<svg class="dg__svg"',
        '<svg class="dg__svg dg__svg--broad"',
        '<svg class="dg__svg dg__svg--wide"',
        '<svg class="dg__svg dg__svg--narrow"',
      ]);
      // deterministic markup: the server draws the same twice (no hydration mismatch from the layout)
      expect(html(look)).toBe(out);
    });
  }

  // A plain unlabelled right chain is drawn as the fitted svg in both looks: the drawing `check` measures and
  // `render` shoots is the one the reader shows, so a long chain wraps instead of scrolling as a row of boxes.
  const plainChain = (id: string, count: number): string => {
    const lines = [
      `\`\`\`diagram #${id}`,
      "kind: flow",
      `title: "A chain of ${count}"`,
      "direction: right",
      "nodes:",
    ];
    for (let i = 0; i < count; i += 1)
      lines.push(`  - {id: n${i}, label: "Step ${i + 1}"}`);
    lines.push("edges:");
    for (let i = 1; i < count; i += 1)
      lines.push(`  - {from: n${i - 1}, to: n${i}}`);
    lines.push("```", "");
    return lines.join("\n");
  };
  for (const count of [3, 5, 7, 8, 12, 23]) {
    it(`a plain chain of ${count} is the measured svg in both looks, with the full-view control in the library`, () => {
      const body = plainChain(`c${count}`, count);
      const [block] = measureDocument(body, ALL_COLUMNS).blocks;
      const measured = [...new Set(block.columns.map((c) => c.W))];
      for (const look of ["old", "library"] as const) {
        const out = renderToStaticMarkup(
          createElement(NativeChapter, {
            format: "native",
            look,
            source: HEADER + body,
          }),
        );
        expect(out).not.toContain("blocks-dg-draw");
        const drawn = [...out.matchAll(/data-dg-w="(\d+(?:\.\d+)?)"/g)].map(
          (m) => Number(m[1]),
        );
        expect(drawn).toEqual(measured);
        if (look === "library") {
          expect(out.match(/blocks-dg-open"[^>]*hidden=""/g)).toHaveLength(1);
          // the screen reader still gets one line a box
          const alt = out.match(/<div class="sr-only">.*?<\/div>/)?.[0] ?? "";
          expect(alt.match(/<li>/g)).toHaveLength(count);
        }
      }
    });
  }

  it("library: a drawn graph has the full-view control, hidden until measured", () => {
    const out = html("library");
    expect(
      out.match(/class="btn btn-quiet blocks-dg-open"[^>]*hidden=""/g),
    ).toHaveLength(2);
    expect(out).not.toContain("<dialog");
  });
});
