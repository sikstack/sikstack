import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { createElement, Fragment, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { diagramParts } from "../src/lib/native/diagram-kinds";
import { buildChart, buildTimeline } from "../src/lib/native/diagram-rows";
import {
  layoutSequence,
  type SeqSpec,
} from "../src/lib/native/diagram-sequence";
import { measure, SMALL, SMALL_B } from "../src/lib/native/diagram-text";
import { parseChapter } from "../src/lib/native/parse";

// The small kinds fit the reading column. Fixtures S5 and S6 are sequences of 5 and 6 actors (11 steps, a note on
// step 10), shaped like two that drew 869 and 1,066 px wide before the fit; a timeline label or end mark is never
// cut; a chart's longest value label stays inside its plot.

const NAMES = [
  "Browser",
  "Web app",
  "API server",
  "Search index",
  "Mail relay",
  "Audit log",
];

function seq(k: number): SeqSpec {
  return {
    actors: NAMES.slice(0, k).map((label, i) => ({ id: `a${i}`, label })),
    steps: Array.from({ length: 11 }, (_, i) => ({
      from: `a${i % k}`,
      to: `a${(i + 1) % k}`,
      label: `step ${i + 1}: send the request on`,
      note:
        i === 9
          ? "a note that is long enough to need wrapping in the figure"
          : null,
    })),
  };
}

/** The corners of an absolute M/L/H/V/Z path, as [x, y]. */
function points(d: string): [number, number][] {
  const out: [number, number][] = [];
  let x = 0;
  let y = 0;
  for (const [, cmd, args] of d.matchAll(/([MLHVZ])([^MLHVZ]*)/g)) {
    const n = (args.match(/-?\d+(?:\.\d+)?/g) ?? []).map(Number);
    if (cmd === "H") x = n[0];
    else if (cmd === "V") y = n[0];
    else if (cmd === "M" || cmd === "L") [x, y] = n;
    else continue;
    out.push([x, y]);
  }
  return out;
}

describe("sequence fit", () => {
  for (const k of [5, 6]) {
    it(`S${k}: ${k} actors and 11 steps lay out at most 612 px wide, the note inside`, () => {
      const L = layoutSequence(seq(k));
      expect(L.W).toBeLessThanOrEqual(612);
      const notes = L.prims.shapes.filter((s) => s.cls === "dg-note");
      expect(notes).toHaveLength(1);
      for (const note of notes)
        for (const [x, y] of points(note.d)) {
          expect(x).toBeGreaterThanOrEqual(0);
          expect(x).toBeLessThanOrEqual(L.W);
          expect(y).toBeLessThanOrEqual(L.H);
        }
      // every step is still drawn, its label whole
      expect(L.steps).toHaveLength(11);
      for (const t of L.prims.texts) {
        expect(t.x).toBeGreaterThanOrEqual(0);
        expect(t.x).toBeLessThanOrEqual(L.W);
      }
    });
  }

  it("leaves a sequence that already fits as it was", () => {
    const small: SeqSpec = {
      actors: [
        { id: "u", label: "User" },
        { id: "w", label: "Web" },
      ],
      steps: [{ from: "u", to: "w", label: "sign in" }],
    };
    const L = layoutSequence(small);
    expect(L.W).toBeLessThan(612);
    expect(L.prims.texts.map((t) => t.t)).toContain("sign in");
  });

  it("keeps a note on a step to itself, at the last actor, inside the figure", () => {
    const L = layoutSequence({
      actors: [
        { id: "a", label: "Client" },
        { id: "b", label: "Server" },
      ],
      steps: [
        { from: "a", to: "b", label: "ask" },
        {
          from: "b",
          to: "b",
          label: "think",
          note: "a long note on the last actor's own step, which once ran off the right edge",
        },
      ],
    });
    const note = L.prims.shapes.find((s) => s.cls === "dg-note")!;
    for (const [x] of points(note.d)) expect(x).toBeLessThanOrEqual(L.W);
  });
});

// --- timeline ------------------------------------------------------------------------

const FIXTURES = fileURLToPath(
  new URL("../../tests/fixtures/native/", import.meta.url),
);

/** The diagram blocks of a conformance fixture, by id. */
function diagrams(name: string): Map<string, Record<string, unknown>> {
  const r = parseChapter(readFileSync(`${FIXTURES}${name}.md`, "utf8"));
  expect(r.violations).toEqual([]);
  const out = new Map<string, Record<string, unknown>>();
  for (const b of r.tree.blocks)
    if (b.type === "diagram")
      out.set(String(b.id), b as unknown as Record<string, unknown>);
  return out;
}

/** A diagram's drawing, as the reader's server renders it. */
function draw(d: Record<string, unknown>): string {
  const kind = d.kind as Parameters<typeof diagramParts>[1];
  const node: ReactNode = diagramParts(d, kind, (s) => s, "").drawing;
  return renderToStaticMarkup(createElement(Fragment, null, node));
}

describe("timeline axes and labels", () => {
  const T1 = diagrams("timeline-axes");

  it("draws a date axis as M/D and a time axis as HH:MM, with labelled ticks", () => {
    const byDate = buildTimeline(T1.get("by-date")!);
    expect(byDate.kind).toBe("date");
    expect(byDate.ticks.map((t) => t.label)).toEqual([
      "11/16",
      "Freeze",
      "11/30",
    ]);
    const byTime = buildTimeline(T1.get("by-time")!);
    expect(byTime.ticks.map((t) => t.label)).toEqual([
      "09:00",
      "12:00",
      "Cutoff",
    ]);
    expect(byTime.lanes[0].rows.flat()[0].fromText).toBe("09:30");
    expect(byDate.lanes[0].marks[0].atText).toBe("2026-11-13");
    // no ticks given: round steps in the axis's own kind
    const auto = buildTimeline({
      axis: { kind: "time", from: 480, to: 1080, ticks: null },
      lanes: [],
    });
    expect(auto.ticks.map((t) => t.label)).toEqual([
      "08:00",
      "10:00",
      "12:00",
      "14:00",
      "16:00",
      "18:00",
    ]);
  });

  it("draws a lane of marks only", () => {
    const announce = buildTimeline(T1.get("by-date")!).lanes[1];
    expect(announce.rows).toEqual([]);
    expect(announce.marks.map((mk) => mk.label)).toEqual(["Draft"]);
  });

  it("keeps every bar and mark label's box inside the track", () => {
    for (const d of T1.values()) {
      const m = buildTimeline(d);
      for (const lane of m.lanes) {
        for (const b of lane.rows.flat()) {
          expect(b.x0).toBeGreaterThanOrEqual(0);
          expect(b.x1).toBeLessThanOrEqual(100);
        }
        for (const mk of lane.marks) {
          expect(mk.x0).toBeGreaterThanOrEqual(0);
          expect(mk.x1).toBeLessThanOrEqual(100);
        }
      }
    }
    // "Schema" is longer than its two-day bar, so it sits beside it, past its end; the 11/24 bar's label is too long
    // for the room beside its bar on either side, and longer than the room after its start and before its end (cut at
    // the lane's left edge before), so it goes under the bar, moved back; the last bar's label ends at the axis end
    const bars = buildTimeline(T1.get("by-date")!).lanes[0].rows.flat();
    expect(
      bars.map((b) => [b.label.split(" ")[0], b.place, b.outside]),
    ).toEqual([
      ["Schema", "after", true],
      ["Review", "shift", true],
      ["The", "end", true],
    ]);
  });

  it("thins ticks by their labels' width for each band, keeping the first and the last, and marks each with its band", () => {
    // twelve monthly ticks: all fit the broad box, fewer each narrower band, never two side by side that overlap
    const months = buildTimeline({
      axis: {
        kind: "date",
        from: 20454,
        to: 20789,
        ticks: Array.from({ length: 12 }, (_, i) => ({
          at: 20454 + Math.round((i * 335) / 11),
          label: `Month ${i + 1}`,
        })),
      },
      lanes: [{ label: "Plan", bars: [{ from: 20454, to: 20789 }] }],
    });
    const from = months.ticks.map((t) => t.from);
    expect(from[0]).toBe(0);
    expect(from[from.length - 1]).toBe(0);
    // each band shows a subset of the next wider one's (a tick shown narrow is shown wider)
    for (let b = 0; b < 3; b++)
      expect(from.filter((f) => f <= b).length).toBeLessThanOrEqual(
        from.filter((f) => f <= b + 1).length,
      );
    expect(from.filter((f) => f <= 3).length).toBe(12);
    expect(from.filter((f) => f <= 0).length).toBeLessThan(6);
    const html = draw({
      kind: "timeline",
      title: "Months",
      axis: {
        kind: "date",
        from: 20454,
        to: 20789,
        ticks: Array.from({ length: 12 }, (_, i) => ({
          at: 20454 + Math.round((i * 335) / 11),
          label: `Month ${i + 1}`,
        })),
      },
      lanes: [{ label: "Plan", bars: [{ from: 20454, to: 20789 }] }],
    });
    expect(html).toMatch(/class="dgt__tick is-from-[123]"/);
    expect(html).not.toContain("is-minor");
  });

  it("sets a bar's label beside a bar shorter than it, and back under the bar where a wider track holds it", () => {
    const m = buildTimeline({
      axis: { kind: "number", from: 0, to: 100 },
      lanes: [
        {
          label: "Build",
          bars: [
            { from: 57, to: 61, label: "Deploy freeze window" },
            { from: 0, to: 25, label: "Staged rollout" },
            { from: 92, to: 96, label: "Final sign-off by the owners" },
          ],
        },
      ],
    });
    const bars = m.lanes[0].rows.flat();
    const by = (label: string) => bars.find((b) => b.label === label)!;
    expect([by("Deploy freeze window").place, by("Deploy freeze window").inFrom]).toEqual(["before", 4]);
    expect(by("Final sign-off by the owners").place).toBe("before");
    // longer than its 25% bar on the narrowest track (70 px), held under it from the phone column (89 px)
    expect([by("Staged rollout").place, by("Staged rollout").inFrom]).toEqual(["after", 1]);
    // the label box never crosses the bar's ends where it is beside the bar
    for (const b of bars)
      if (b.place === "before") expect(b.x0).toBeLessThan(b.a);
    const html = draw({
      kind: "timeline",
      title: "T",
      axis: { kind: "number", from: 0, to: 100 },
      lanes: [{ label: "Build", bars: [{ from: 0, to: 25, label: "Staged rollout" }] }],
    });
    expect(html).toContain('class="dgt__blab is-after is-in-1"');
    expect(html).toContain("--dg-a:0");
  });

  it("renders the long labels shifted back and the end marks in the track", () => {
    const html = draw(T1.get("by-date")!);
    expect(html).toContain('class="dgt__blab is-shift"');
    expect(html).toContain('class="dgt__mark" style="--dg-l:0"');
    expect(html).toContain('class="dgt__mark" style="--dg-l:100"');
    // the stylesheet holds a mark's diamond inside the track at either end
    const css = readFileSync(
      fileURLToPath(new URL("../src/app/reader.css", import.meta.url)),
      "utf8",
    );
    expect(css).toContain(
      "left: clamp(0.5em, calc(var(--dg-l) * 1%), calc(100% - 0.5em))",
    );
  });

  it("draws an older numeric timeline as before", () => {
    const m = buildTimeline(diagrams("diagrams-rows").get("rollout")!);
    expect(m.kind).toBe("number");
    expect(m.ticks.map((t) => t.label)).toEqual(["0", "10", "20", "30"]);
    expect(m.lanes[0].rows.flat().map((b) => b.place)).toEqual([
      "start",
      "start",
    ]);
  });
});

// --- chart -----------------------------------------------------------------------------

describe("chart value labels", () => {
  const C1 = {
    kind: "chart",
    title: "Requests by service",
    chart: "bar",
    x: {
      label: "Service",
      categories: [
        "Search and retrieval",
        "Mail relay",
        "Audit log",
        "Web app",
      ],
      numeric: null,
    },
    y: { label: "Requests", min: null, max: null },
    series: [
      { name: "Requests", values: [124800, 3200, 870, 56000], tone: null },
    ],
    rules: null,
  };

  it("C1: keeps room past the plot for the longest bar's value label", () => {
    const m = buildChart(C1);
    expect(m.horizontal).toBe(true);
    const longest = m.rows[0].bars[0];
    expect(longest.v).toBe("124,800");
    // the value hangs past the bar's end, the plot's end: its width with padding fits the room kept there
    expect(longest.vl).toBeGreaterThan(99);
    expect(measure(longest.v, SMALL) / 15 + 0.7).toBeLessThanOrEqual(m.valW);
    expect(draw(C1)).toContain(`--dg-vw:${m.valW}`);
  });

  it("puts a vertical bar's value inside the bar when the bar reaches the plot's top", () => {
    const m = buildChart({
      chart: "bar",
      x: { label: "Day", categories: ["Mon", "Tue"] },
      y: { label: "Reviews", min: 0, max: 50 },
      series: [{ name: "Cards", values: [50, 20] }],
      rules: null,
    });
    expect(m.cats.map((c) => c.bars[0].inside)).toEqual([true, false]);
  });
});

// --- labels and marks never hide one another ---------------------------------------------
//
// A label or mark set inside an HTML plot must not lie over another label or mark. The stylesheet's geometry is
// written out below (and the rules it rests on are checked against reader.css), so the model's numbers can be laid
// out at a track or column width without a browser: the reading column at 612 px, a 390 px phone's 358 and a 375 px
// phone's 343, and a timeline's narrowest track, 280.

const READER_CSS = readFileSync(
  fileURLToPath(new URL("../src/app/reader.css", import.meta.url)),
  "utf8",
);
/** The declarations of the rule whose selector is exactly `sel`. */
function rule(sel: string): string {
  const at = READER_CSS.indexOf(`\n${sel} {`);
  expect(at, `reader.css has a rule for ${sel}`).toBeGreaterThan(-1);
  return READER_CSS.slice(at, READER_CSS.indexOf("}", at));
}

/** px at the reader's default size: the figure's font, a label's, a mark's hold-in, its label's gap, the diamond. */
const EM = 15;
const MARK_IN = 0.5 * EM;
const MARK_GAP = 0.65 * 13;
const HALF = (0.7 * EM) / Math.SQRT2;
const clampIn = (x: number, T: number): number =>
  Math.max(MARK_IN, Math.min(T - MARK_IN, x));

interface Box {
  lane: number;
  line: string;
  what: string;
  x0: number;
  x1: number;
}

/** Every mark's diamond and label laid out on a track `T` px wide, as the stylesheet draws them. */
function markBoxes(d: Record<string, unknown>, T: number): Box[] {
  const m = buildTimeline(d);
  const out: Box[] = [];
  m.lanes.forEach((lane, li) =>
    lane.mrows.forEach((row, ri) => {
      for (const mk of row) {
        const c = clampIn((mk.p / 100) * T, T);
        out.push({
          lane: li,
          line: `${ri}`,
          what: `diamond ${mk.label}`,
          x0: c - HALF,
          x1: c + HALF,
        });
        if (!mk.label) continue;
        const w = measure(mk.label, SMALL_B);
        const label = (x0: number, line: string): Box => ({
          lane: li,
          line,
          what: `label ${mk.label}`,
          x0,
          x1: x0 + Math.min(w, T),
        });
        if (mk.place === "start") out.push(label(c + MARK_GAP, `${ri}`));
        else if (mk.place === "end")
          out.push(
            label(T - clampIn((mk.r / 100) * T, T) - MARK_GAP - w, `${ri}`),
          );
        else if (mk.place === "below")
          out.push(label(c - (mk.k / 100) * w, `${ri}b`));
        else if (mk.place === "wrap") out.push(label(0, `${ri}b`));
        else throw new Error(`a mark's label placed ${mk.place}`);
      }
    }),
  );
  return out;
}

/** The pairs of boxes on one line closer than `min` px (overlapping ones are negative), and boxes off the track. */
function crowded(boxes: Box[], T: number, min: number): string[] {
  const bad: string[] = [];
  for (const b of boxes)
    if (b.x0 < -0.01 || b.x1 > T + 0.01)
      bad.push(`${b.what} off the track: ${b.x0.toFixed(1)}..${b.x1.toFixed(1)}`);
  for (let i = 0; i < boxes.length; i++)
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i];
      const b = boxes[j];
      if (a.lane !== b.lane || a.line !== b.line) continue;
      const gap = Math.max(a.x0 - b.x1, b.x0 - a.x1);
      // a label beside its own diamond sits 1 px off it (the margin less the half-diagonal); any other pair keeps 4
      const own = a.what.slice(a.what.indexOf(" ")) === b.what.slice(b.what.indexOf(" "));
      if (gap < (own ? 1 : min))
        bad.push(`${a.what} ~ ${b.what}: ${gap.toFixed(1)} px`);
    }
  return bad;
}

const T2 = {
  kind: "timeline",
  title: "Marks at both ends and the middle",
  axis: { unit: "days", from: 0, to: 10, ticks: null },
  lanes: [
    {
      label: "Plan",
      bars: [{ from: 2, to: 6, label: "Build" }],
      marks: [
        { at: 0, label: "Start" },
        { at: 5, label: "Midway" },
        { at: 10, label: "Done" },
      ],
    },
  ],
};
const T3 = {
  kind: "timeline",
  title: "Crowded and long mark labels",
  axis: { unit: "days", from: 0, to: 100, ticks: null },
  lanes: [
    {
      label: "Close",
      marks: [
        { at: 40, label: "Alpha" },
        { at: 47, label: "Beta" },
        { at: 55, label: "Gamma" },
        { at: 97, label: "Omega" },
        { at: 98.5 },
      ],
    },
    {
      label: "Long",
      marks: [
        { at: 50, label: "A mark label far too long for either side" },
        { at: 1, label: "A mark label far too long for either side too" },
      ],
    },
    {
      label: "Wrap",
      marks: [
        {
          at: 30,
          label:
            "A mark label so long that it is wider than the whole track at its narrowest and wraps",
        },
      ],
    },
  ],
};

describe("timeline marks are never hidden by a label", () => {
  it("hangs a mark's label from its diamond's held-in point, by a margin, never over the diamond", () => {
    // the diamond is held 0.5em inside the track; the label hangs from the same point (0.577em of its 0.8667em)
    expect(rule(".dgt__mark")).toContain(
      "left: clamp(0.5em, calc(var(--dg-l) * 1%), calc(100% - 0.5em))",
    );
    const lab = rule(".dgt__mlab");
    expect(lab).toContain(
      "left: clamp(0.577em, calc(var(--dg-l) * 1%), calc(100% - 0.577em))",
    );
    expect(lab).toContain("margin-left: 0.65em");
    expect(lab).not.toContain("padding");
    const end = rule(".dgt__mlab.is-end");
    expect(end).toContain(
      "right: clamp(0.577em, calc(var(--dg-r) * 1%), calc(100% - 0.577em))",
    );
    expect(end).toContain("margin: 0 0.65em 0 0");
    expect(rule(".dgt__mlab.is-below")).toContain("top: 1.3em");
    expect(rule(".dgt__mlab.is-wrap")).toContain("margin: 1.3em 0 0");
    expect(rule(".dgt__mrow.is-tall")).toContain("display: flow-root");
    // 0.577em of the label's 13 px is the mark's 0.5em of 15 px
    expect(0.577 * 13).toBeCloseTo(MARK_IN, 1);
  });

  it("cuts the mark lines at the track's foot without the track ever scrolling a diamond past its top", () => {
    // `hidden` makes the track a scroll box: bringing a mark or a label into view scrolled it, by 1 to 2 px in a
    // lane of marks only (the diamond's tip cut off) and by up to 52 px in a lane with bars. `clip` cuts the same
    // edges and cannot scroll.
    const track = rule(".dgt__lane .dgt__track");
    expect(track).toContain("overflow: clip");
    expect(track).not.toMatch(/overflow(-[xy])?: (hidden|auto|scroll)/);
    // the cut takes nothing of a diamond at rest: the turned 0.7em square, centred 0.5em down its line, lies
    // inside the line's 1.5em
    const num = (css: string, prop: string): number => {
      const m = css.match(new RegExp(`(?:^|[;{\\s])${prop}: (-?[\\d.]+)em`));
      expect(m, `${prop} in em`).not.toBeNull();
      return Number(m![1]);
    };
    const dot = rule(".dgt__mdot");
    expect(dot).toContain("rotate(45deg)");
    const side = num(dot, "width");
    const mid = num(dot, "top") + side / 2;
    const half = (side * Math.SQRT2) / 2;
    expect(mid - half).toBeGreaterThanOrEqual(0);
    expect(mid + half).toBeLessThanOrEqual(num(rule(".dgt__mrow"), "min-height"));
  });

  const cases: [string, Record<string, unknown>][] = [
    ...[...diagrams("timeline-axes")].map(
      ([id, d]) => [id, d] as [string, Record<string, unknown>],
    ),
    ["rollout", diagrams("diagrams-rows").get("rollout")!],
    ["T2", T2],
    ["T3", T3],
  ];
  for (const [id, d] of cases)
    it(`${id}: every diamond whole, every label clear of every diamond and label, at 280, 343, 358 and 612`, () => {
      for (const T of [280, 343, 358, 612])
        expect(crowded(markBoxes(d, T), T, 4), `track ${T}`).toEqual([]);
    });

  it("T1's end marks take labels beside them; a mark's label too long for either side goes under it", () => {
    const by = buildTimeline(diagrams("timeline-axes").get("by-date")!);
    expect(by.lanes[0].marks.map((mk) => [mk.label, mk.place])).toEqual([
      ["Kickoff", "start"],
      ["Ship", "end"],
    ]);
    const t3 = buildTimeline(T3);
    // the one at 50 has no room on either side; the one at 1 has room after its held-in diamond
    expect(
      t3.lanes[1].marks.map((mk) => [mk.at, mk.place]).sort(),
    ).toEqual([
      [1, "start"],
      [50, "below"],
    ]);
    expect(t3.lanes[2].marks[0].place).toBe("wrap");
    expect(draw(T3)).toContain('class="dgt__mrow is-tall"');
  });
});

/** A horizontal chart's value-axis tick labels laid out in a column `W` px wide, as the stylesheet draws them. */
function axisTicks(d: Record<string, unknown>, W: number) {
  const m = buildChart(d);
  const html = draw(d);
  const axis = html.slice(html.indexOf('class="dgc__haxis"'));
  const ticks = [
    ...axis.matchAll(
      /<span class="(dgt__tick[^"]*)" style="--dg-l:(-?[\d.]+)">([^<]*)<\/span>/g,
    ),
  ].map(([, cls, l, label]) => ({ cls, q: Number(l), label }));
  const room = m.valW * EM;
  // the label column sits beside the rows from 30em, above them below it
  const A =
    W - room - (m.neg ? room : 0) - (W > 30 * EM ? (m.lab + 0.8) * EM : 0);
  const boxes = ticks.map((t) => {
    const w = measure(t.label, SMALL);
    const x = (t.q / 100) * A;
    const x0 = t.cls.includes("is-first")
      ? x
      : t.cls.includes("is-last")
        ? x - w
        : x - w / 2;
    return { label: t.label, x0, x1: x0 + w };
  });
  return { m, A, room, boxes };
}

describe("a horizontal chart's axis labels keep apart", () => {
  const C1 = {
    kind: "chart",
    title: "Requests by service",
    chart: "bar",
    x: {
      label: "Service",
      categories: [
        "Search and retrieval",
        "Mail relay",
        "Audit log",
        "Web app",
      ],
    },
    y: { label: "Requests" },
    series: [{ name: "Requests", values: [124800, 3200, 870, 56000] }],
  };
  const NEG = {
    ...C1,
    series: [{ name: "Change", values: [-12400, 45000, 98000, 3000] }],
  };

  for (const [id, d] of [
    ["C1", C1],
    ["a chart with negatives", NEG],
  ] as const)
    for (const W of [612, 358, 343])
      it(`${id} at ${W}: neighbouring tick labels at least 4 px apart, the end labels inside the chart`, () => {
        const { A, room, m, boxes } = axisTicks(d, W);
        expect(boxes.length).toBeGreaterThan(3);
        for (let i = 1; i < boxes.length; i++)
          expect(
            boxes[i].x0 - boxes[i - 1].x1,
            `${boxes[i - 1].label} ~ ${boxes[i].label}`,
          ).toBeGreaterThanOrEqual(4);
        expect(boxes[0].x0).toBeGreaterThanOrEqual(m.neg ? -room : 0);
        expect(boxes[boxes.length - 1].x1).toBeLessThanOrEqual(A + room);
        // the longest value label still ends inside the room past the plot
        const top = m.rows
          .flatMap((r) => r.bars)
          .reduce((a, b) => (b.vl > a.vl ? b : a));
        expect(
          (top.vl / 100) * A + measure(top.v, SMALL) + 0.7 * 13,
        ).toBeLessThanOrEqual(A + room);
      });

  it("C1 keeps its plot as it was: the room is still the value label's", () => {
    const m = buildChart(C1);
    expect(m.valW).toBe(
      Math.max(3.2, Math.ceil((measure("124,800", SMALL) / 15 + 0.7) * 10) / 10),
    );
  });
});
