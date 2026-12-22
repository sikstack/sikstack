import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { createElement, Fragment, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { diagramParts, kindOf } from "../src/lib/native/diagram-kinds";
import {
  ALL_COLUMNS,
  diagramBlocks,
  drawnWidth,
  measureDocument,
  type BlockMeasure,
} from "../src/lib/native/diagram-measure";
import { buildTimeline, outsideAt, ticksAt } from "../src/lib/native/diagram-rows";
import { frameId, renderPage } from "../src/lib/native/diagram-page";
import { toStaticMarkup } from "../src/lib/native/static-markup";
import { drawnLayoutDocument } from "./fixtures/diagram-document";

// The numbers `POST /api/documents/layout` answers for a posted document, read with the reader's own
// layout code, and the render page `library render` shoots.

const FIXTURE = fileURLToPath(
  new URL("./fixtures/drawn-layout.md", import.meta.url),
);
const doc = drawnLayoutDocument();
/** The body as `library check` posts it: the header stripped (the server writes its own). */
const body = doc.slice(doc.indexOf("---\n", 4) + 4);

const byId = (blocks: BlockMeasure[]) =>
  new Map(blocks.map((b) => [b.id ?? "", b]));

/** The fixture document's diagram blocks, in order. */
const IDS = [
  "f1",
  "f2",
  "f3",
  "f4",
  "chain",
  "grid",
  "s5",
  "t1",
  "c1",
  "g9",
  "t7",
  "t7d",
  "t8",
];

describe("the drawn-layout fixture", () => {
  it("is the committed drawn-layout.md, which `library check` and `render` runs use", () => {
    expect(readFileSync(FIXTURE, "utf8")).toBe(doc);
  });
});

describe("measureDocument", () => {
  const m = measureDocument(body);
  const b = byId(m.blocks);

  it("measures every diagram block at 612 and 358, with its line in the body as posted", () => {
    expect(m.violations).toEqual([]);
    expect(m.columns).toEqual([612, 358]);
    expect(m.blocks.map((x) => x.id)).toEqual(IDS);
    const lines = body.split("\n");
    for (const x of m.blocks)
      expect(lines[x.line - 1]).toBe("```diagram #" + x.id);
    for (const x of m.blocks)
      expect(x.columns.map((c) => c.column)).toEqual([612, 358]);
  });

  it("the drawn width is the reader's clamp: max(ceil(W × 11/13), min(column, W)), W × 18/15 in a box wider than 612", () => {
    expect(drawnWidth(3691, 612)).toBe(3124);
    expect(drawnWidth(343, 612)).toBe(343);
    expect(drawnWidth(700, 612)).toBe(612);
    expect(drawnWidth(542, 358)).toBe(459);
    // the broad box: a drawing grows until its 15 px labels are the 18 px body text, never past the box
    expect(drawnWidth(343, 1152)).toBe(412);
    expect(drawnWidth(820, 1152)).toBe(984);
    expect(drawnWidth(1060, 1152)).toBe(1152);
    expect(drawnWidth(3691, 1152)).toBe(3124);
  });

  it("F1 fits both columns with nothing to report", () => {
    const f1 = b.get("f1")!;
    for (const c of f1.columns) {
      expect(c.crossings).toBe(0);
      expect(c.throughNodes).toBe(0);
      expect(c.labelOverlaps).toBe(0);
      expect(c.cutLabels).toBe(0);
    }
    expect(f1.columns[0].fits).toBe(true);
  });

  it("F2 is turned down to fit both columns (it drew 3,691 px wide before)", () => {
    const f2 = b.get("f2")!;
    for (const c of f2.columns) {
      expect(c.way).toBe("turned-down");
      expect(c.fits).toBe(true);
      expect(c.W).toBe(333);
      expect(c.crossings).toBeLessThanOrEqual(3);
    }
  });

  it("F3 crosses at most 3 times, with no label overlap, cut label or edge through a node", () => {
    for (const c of b.get("f3")!.columns) {
      expect(c.crossings).toBeLessThanOrEqual(3);
      expect(c.labelOverlaps).toBe(0);
      expect(c.cutLabels).toBe(0);
      expect(c.throughNodes).toBe(0);
    }
  });

  it("an author's grid wider than the column is drawn as placed, and does not fit", () => {
    const grid = b.get("grid")!;
    for (const c of grid.columns) {
      expect(c.way).toBe("grid");
      expect(c.fits).toBe(false);
      expect(c.drawn).toBe(c.floor);
    }
  });

  it("the chain wraps into rows; the sequence fits 612 and still scrolls at 358", () => {
    const chain = b.get("chain")!;
    expect(chain.columns.map((c) => [c.way, c.per])).toEqual([
      ["rows", 5],
      ["rows", 3],
    ]);
    const s5 = b.get("s5")!;
    expect(s5.columns[0].fits).toBe(true);
    expect(s5.columns[1].fits).toBe(false);
    expect(s5.columns[1].drawn).toBe(Math.ceil((s5.columns[1].W! * 11) / 13));
  });

  it("the HTML kinds flow with the column", () => {
    for (const id of ["t1", "c1"])
      for (const c of b.get(id)!.columns) {
        expect(c.way).toBe("html");
        expect(c.drawn).toBe(c.column);
        expect(c.fits).toBe(true);
      }
  });

  it("a body that carries its header measures the same, lines counted from the file", () => {
    const whole = measureDocument(doc);
    expect(whole.blocks.map((x) => x.columns)).toEqual(
      m.blocks.map((x) => x.columns),
    );
    expect(whole.blocks[0].line).toBe(m.blocks[0].line + 6);
  });

  it("measures the broad box (1152) when asked: a wide flow keeps its direction there instead of turning down", () => {
    const all = byId(measureDocument(body, ALL_COLUMNS).blocks);
    const at = (id: string) =>
      all.get(id)!.columns.map((c) => [c.column, c.way, c.W, c.drawn, c.fits]);
    // F4 turns down for 612 and 358 (319 px) but is drawn as written in the broad box, 945 px grown to 1134
    expect(at("f4")).toEqual([
      [1152, "as-written", 945, 1134, true],
      [612, "turned-down", 319, 319, true],
      [358, "turned-down", 319, 319, true],
    ]);
    // the chain: one row in the broad box, rows of 5 and of 3 below
    expect(all.get("chain")!.columns.map((c) => [c.way, c.per])).toEqual([
      ["as-written", null],
      ["rows", 5],
      ["rows", 3],
    ]);
    // G9 scrolls at 612 and 358 (820 px, 694 at the floor) and fits the broad box, with its least crossings
    expect(at("g9")).toEqual([
      [1152, "as-written", 820, 984, true],
      [612, "as-written", 820, 694, false],
      [358, "as-written", 820, 694, false],
    ]);
    for (const c of all.get("g9")!.columns) expect(c.crossings).toBe(3);
  });

  it("a timeline's tick labels never overlap in any column (T7: 12:28 and 12:30, 11/13 and 11/16 printed on top of each other)", () => {
    const all = measureDocument(body, ALL_COLUMNS).blocks;
    for (const t of all.filter((x) => x.kind === "timeline"))
      for (const c of t.columns) {
        expect(c.ticks, `${t.id} ${c.column}`).toBeDefined();
        expect(c.ticks!.overlaps, `${t.id} ${c.column}`).toBe(0);
      }
    const t7 = byId(all).get("t7")!;
    // one of 12:28 and 12:30 gives way, in every column (two minutes apart is under a label's width even at 1152)
    expect(t7.columns.map((c) => [c.ticks!.shown, c.ticks!.total])).toEqual([
      [5, 6],
      [5, 6],
      [5, 6],
    ]);
    // every tick shown again with the old rule (all ticks, odd ones hidden only when more than 6) overlaps at 612 and
    // 358: the same model, each tick's band set to 0
    for (const id of ["t7", "t7d"]) {
      const d = diagramBlocks(body).find((x) => x.id === id)!.block;
      const old = buildTimeline(d);
      for (const t of old.ticks) t.from = 0;
      for (const column of [612, 358])
        expect(
          ticksAt(old, column).overlapPx,
          `${id} ${column}`,
        ).toBeGreaterThan(0);
    }
  });

  it("a timeline names each bar label it draws outside its bar (T8), and keeps one inside where it fits", () => {
    const all = byId(measureDocument(body, ALL_COLUMNS).blocks);
    for (const c of all.get("t8")!.columns)
      expect(c.outsideLabels, String(c.column)).toEqual([
        {
          lane: "Build",
          label: "Deploy freeze window",
          place: "before",
          collides: false,
          hits: [],
        },
        {
          lane: "Review",
          label: "Final sign-off by the owners",
          place: "before",
          collides: false,
          hits: [],
        },
      ]);
    // "Staged rollout" is longer than its bar only below the phone column
    for (const c of all.get("t7d")!.columns)
      expect(c.outsideLabels).toEqual([]);
    // the other kinds carry no timeline numbers
    for (const c of all.get("f1")!.columns) {
      expect(c.ticks).toBeUndefined();
      expect(c.outsideLabels).toBeUndefined();
    }
  });

  it("a bar label outside its bar collides only when it runs into a bar, a label or the drawing's edge", () => {
    const d = {
      kind: "timeline",
      axis: { from: 0, to: 100 },
      lanes: [
        {
          label: "Build",
          bars: [
            { from: 0, to: 4, label: "A label much longer than its bar" },
            { from: 30, to: 70, label: "Next" },
          ],
        },
      ],
    };
    // as laid out, the long label sits beside its bar on a row of its own: outside, colliding with nothing
    const laid = buildTimeline(d);
    for (const column of ALL_COLUMNS)
      expect(outsideAt(laid, column), String(column)).toEqual([
        {
          lane: "Build",
          label: "A label much longer than its bar",
          place: "after",
          collides: false,
          hits: [],
        },
      ]);
    // forced onto one row, the label beside its bar runs over the next bar at the phone column
    const crowded = buildTimeline(d);
    crowded.lanes[0].rows = [crowded.lanes[0].rows.flat()];
    expect(outsideAt(crowded, 358)).toEqual([
      {
        lane: "Build",
        label: "A label much longer than its bar",
        place: "after",
        collides: true,
        hits: ['the bar "Next"'],
      },
    ]);
    // moved to the axis's end, a label set past its bar's end is cut by the drawing's edge
    const cut = buildTimeline(d);
    const bar = cut.lanes[0].rows.flat()[0];
    bar.a = 90;
    bar.w = 4;
    expect(outsideAt(cut, 358)[0]).toMatchObject({
      collides: true,
      hits: ["the drawing's edge"],
    });
  });

  it("a refused block is not measured", () => {
    const broken = "```diagram #bad\nkind: flow\ntitle: x\nnodes: 3\n```\n";
    const r = measureDocument(broken);
    expect(r.blocks).toEqual([]);
    expect(r.violations.length).toBeGreaterThan(0);
  });
});

describe("toStaticMarkup", () => {
  it("writes every drawing of the fixture exactly as react-dom/server does", () => {
    const blocks = diagramBlocks(body);
    expect(blocks).toHaveLength(IDS.length);
    for (const { block } of blocks) {
      const { drawing, alt } = diagramParts(
        block,
        kindOf(block),
        (s) => s,
        "lead",
        "dg__sr",
      );
      for (const node of [drawing, alt]) {
        const want = renderToStaticMarkup(
          createElement(Fragment, null, node as ReactNode),
        );
        expect(toStaticMarkup(node as ReactNode)).toBe(want);
      }
    }
  });

  it("escapes text and attributes as React does, and writes styles the same", () => {
    const node = createElement(
      "div",
      {
        className: `a"b`,
        "data-x": "<&>'",
        style: { width: 612, "--dg-vbw": 343, opacity: 0.5, marginTop: "1em" },
        "aria-hidden": true,
      },
      `<script>"x" & 'y'</script>`,
      0,
      null,
    );
    expect(toStaticMarkup(node)).toBe(renderToStaticMarkup(node));
  });

  it("refuses raw HTML", () => {
    expect(() =>
      toStaticMarkup(
        createElement("div", { dangerouslySetInnerHTML: { __html: "<b/>" } }),
      ),
    ).toThrow();
  });
});

describe("renderPage", () => {
  const html = renderPage({
    markdown: body,
    widths: [612, 358],
    css: [".dg__svg { color: red; }"],
    fonts: [{ family: "Source Sans 3", weight: "200 900", base64: "AAAA" }],
  });

  it("draws one frame per block per width, each its column wide, in the reader's root", () => {
    for (const id of ["f1", "f2", "s5", "t1", "c1"])
      for (const w of [612, 358]) {
        expect(html).toContain(`data-frame="${frameId(id, 0, w)}"`);
      }
    expect(html).toContain('style="width:612px"');
    expect(html).toContain('class="rd-root rd-size-3 lr-root"');
    expect(html.match(/data-frame=/g)).toHaveLength(IDS.length * 2);
  });

  it("is self-contained: the sheets and faces inline, no script, nothing loaded", () => {
    expect(html).toContain(".dg__svg { color: red; }");
    expect(html).toContain("url(data:font/woff2;base64,AAAA)");
    expect(html).not.toContain("<script");
    expect(html).not.toMatch(/\b(src|href)=/);
  });

  it("sets every next/font variable the tokens' font stacks read (one unset makes a whole stack invalid)", () => {
    const tokens = readFileSync(
      fileURLToPath(new URL("../src/app/kb-tokens.css", import.meta.url)),
      "utf8",
    );
    const names = new Set(tokens.match(/--font-[a-z]+(?=\))/g));
    expect(names.size).toBeGreaterThanOrEqual(3);
    for (const name of names) expect(html).toContain(`${name}: "`);
  });

  it("a sheet cannot close the style element", () => {
    const evil = renderPage({
      markdown: body,
      widths: [612],
      css: ["</style><script>1</script>"],
      fonts: [],
    });
    expect(evil).not.toContain("</style><script>");
  });
});
