import { describe, expect, it } from "vitest";

import { graphSpec } from "../src/lib/native/diagram-draw";
import {
  fitLayouts,
  fitScore,
  layoutDagre,
} from "../src/lib/native/diagram-graph";
import type { Layout } from "../src/lib/native/diagram-layout";
import { seqSpec } from "../src/lib/native/diagram-kinds";
import { diagramBlocks } from "../src/lib/native/diagram-measure";
import {
  fitsColumn,
  NARROW_COLUMN,
  scoreLayout,
  WIDE_COLUMN,
} from "../src/lib/native/diagram-score";
import { layoutSequence } from "../src/lib/native/diagram-sequence";
import {
  measure,
  SMALL,
  wrap,
  wrapBalanced,
} from "../src/lib/native/diagram-text";

// Two shapes a published book drew badly (synthetic copies of their shape): a six-actor sequence whose fit, tightening
// its wraps to reach 612 px, broke actor names inside a word; and a state machine whose self-loop label was drawn over
// a parallel edge's label. Keeping words whole and moving a loop never cost a drawing its fit to the column.

const block = (body: string) =>
  diagramBlocks(
    ["## D {#sec}", "", "```diagram #d", body, "```", ""].join("\n"),
  )[0].block;

const SEQUENCE = block(
  [
    "kind: sequence",
    "title: One request through six services",
    "actors:",
    "  - {id: web, label: Storefront web app}",
    "  - {id: api, label: Backend API}",
    "  - {id: queue, label: Task queue}",
    "  - {id: db, label: Database}",
    "  - {id: fn, label: Edge Functions}",
    "  - {id: wr, label: Writer service}",
    "steps:",
    '  - {from: web, to: api, label: "POST a request with the account ids"}',
    '  - {from: api, to: db, label: "a request row (pending) and its snapshot rows"}',
    "  - {from: api, to: queue, label: enqueue the analysis task}",
    '  - {from: queue, to: api, label: "call the worker (up to 3 tries)"}',
    '  - {from: api, to: db, label: "save the payload, then the summary row"}',
    '  - {from: db, to: fn, label: "a trigger on the payload calls the function"}',
    "  - {from: fn, to: wr, label: a webhook with the request id}",
    '  - {from: wr, to: db, label: "the written title and body, status done"}',
    '  - {from: fn, to: web, label: "a message to the customer", style: dashed}',
  ].join("\n"),
);

const STATES = block(
  [
    "kind: state",
    "title: A job is queued, then running, then done; it can be dropped before it is done",
    "direction: right",
    "initial: queued",
    "final: [done]",
    "nodes:",
    "  - {id: queued, label: queued}",
    "  - {id: running, label: running}",
    "  - {id: done, label: done, tone: ok}",
    "  - {id: dropped, label: dropped, tone: muted}",
    "edges:",
    "  - {from: queued, to: queued, label: plan again}",
    "  - {from: queued, to: running, label: start}",
    '  - {from: running, to: running, label: "paused, run start again"}',
    "  - {from: running, to: done, label: every item final}",
    "  - {from: queued, to: dropped, label: drop}",
    "  - {from: running, to: dropped, label: drop}",
    '  - {from: dropped, to: queued, label: "plan, only if never started"}',
  ].join("\n"),
);

describe("a six-actor sequence fitted to the desktop column", () => {
  const L = layoutSequence(seqSpec(SEQUENCE));
  const words = new Set(
    (SEQUENCE.actors as { label: string }[]).flatMap((a) => a.label.split(" ")),
  );
  const actorText = L.prims.texts
    .filter((t) => t.cls.includes("dg-t--label"))
    .map((t) => t.t);

  it("keeps every actor name's words whole", () => {
    expect(actorText.length).toBeGreaterThan(0);
    for (const line of actorText)
      for (const w of line.split(" "))
        expect(words.has(w), `"${w}" in "${line}"`).toBe(true);
  });
});

/** Every drawn line of `cls` whose words are not all whole words of `source`. */
const broken = (
  texts: { t: string; cls: string }[],
  cls: string,
  source: string[],
) => {
  const words = new Set(source.flatMap((s) => s.split(" ")));
  return texts
    .filter((t) => t.cls.includes(cls))
    .map((t) => t.t)
    .filter((line) => line.split(" ").some((w) => !words.has(w)));
};

describe("a sequence whose step labels hold long words", () => {
  const labels = [
    "authorization handshake",
    "acknowledgement expected",
    "reconciliation pending",
    "transformation request",
    "notification dispatched",
  ];
  const actors = ["Web", "API", "Queue", "Store", "Worker", "Mailer"].map(
    (label, i) => ({
      id: `a${i}`,
      label,
    }),
  );
  const steps = labels.map((label, i) => ({
    from: `a${i}`,
    to: `a${i + 1}`,
    label,
  }));
  steps.splice(2, 0, { from: "a2", to: "a2", label: "deduplication pass" });
  const L = layoutSequence({ actors, steps } as Parameters<
    typeof layoutSequence
  >[0]);

  it("keeps every step's words whole, a self step's too, while that still fits the column", () => {
    expect(
      broken(
        L.prims.texts,
        "dg-t--edge",
        steps.map((s) => s.label),
      ),
    ).toEqual([]);
    expect(fitsColumn(L.W, WIDE_COLUMN)).toBe(true);
  });
});

describe("a sequence whose whole words would not fit the column", () => {
  it("still breaks them to fit, as before", () => {
    const actors = [
      "Authentication",
      "Authorization",
      "Notifications",
      "Subscriptions",
      "Recommendations",
      "Orchestrator",
      "Observability",
    ].map((l, i) => ({ id: `a${i}`, label: `${l} service` }));
    const L = layoutSequence({
      actors,
      steps: [{ from: "a0", to: "a6", label: "hello" }],
    } as Parameters<typeof layoutSequence>[0]);
    expect(fitsColumn(L.W, WIDE_COLUMN)).toBe(true);
  });
});

describe("a state machine with a self-loop beside a parallel edge's label", () => {
  it("draws no label over another, at either column", () => {
    const fit = fitLayouts(graphSpec(STATES), "state");
    const s = fitScore(fit);
    expect(s.wide.labelOverlaps).toBe(0);
    expect(s.narrow.labelOverlaps).toBe(0);
    expect(fit.wide.layout.W).toBeLessThanOrEqual(WIDE_COLUMN);
    expect(Math.ceil((fit.narrow.layout.W * 11) / 13)).toBeLessThanOrEqual(
      NARROW_COLUMN,
    );
  });

  it("keeps a down-flow with many loops on a phone: a moved loop is drawn only where it still fits", () => {
    const loops = block(
      [
        "kind: state",
        "title: A job moves between states as work happens",
        "direction: down",
        "nodes:",
        ...["s0", "s1", "s2", "s3"].map(
          (id) => `  - {id: ${id}, label: ${id}}`,
        ),
        "edges:",
        '  - {from: s0, to: s3, label: "timeout hit twice"}',
        '  - {from: s2, to: s2, label: "x"}',
        '  - {from: s2, to: s3, label: "drop"}',
        '  - {from: s0, to: s0, label: "timeout hit twice"}',
        '  - {from: s3, to: s2, label: "retry later"}',
        '  - {from: s2, to: s2, label: "timeout hit twice"}',
        '  - {from: s2, to: s2, label: "every item final"}',
        '  - {from: s0, to: s0, label: "paused, run start again"}',
      ].join("\n"),
    );
    const fit = fitLayouts(graphSpec(loops), "state");
    expect(fitsColumn(fit.wide.layout.W, WIDE_COLUMN)).toBe(true);
    expect(fitsColumn(fit.narrow.layout.W, NARROW_COLUMN)).toBe(true);
  });
});

describe("a self-loop moved to its node's near side", () => {
  type Spec = Parameters<typeof layoutDagre>[0];
  type Box = { x: number; y: number; w: number; h: number };

  it("never moves in a drawing with groups (a frame there was sized for the far side)", () => {
    const spec = {
      direction: "right",
      nodes: [
        { id: "s0", label: "s0" },
        { id: "s1", label: "state 1" },
        { id: "s2", label: "state 2" },
      ],
      edges: [
        { from: "s1", to: "s2", label: "ok" },
        { from: "s1", to: "s1", label: "every item final" },
        { from: "s1", to: "s1", label: "ok" },
        { from: "s2", to: "s2", label: "every item final" },
      ],
      groups: [
        { id: "g1", label: "first group", nodes: ["s0"] },
        { id: "g2", label: "second", nodes: ["s1", "s2"] },
      ],
    } as unknown as Spec;
    const fit = fitLayouts(spec, "state");
    expect(fit.wide.layout.movedLoops ?? 0).toBe(0);
    expect(fit.narrow.layout.movedLoops ?? 0).toBe(0);
  });

  it("is never worse than its far-side twin, in 300 seeded random state machines", () => {
    // mulberry32: a 32-bit generator that stays exact in floating point
    let seed = 7;
    const rnd = () => {
      seed = (seed + 0x6d2b79f5) | 0;
      let r = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      r = (r + Math.imul(r ^ (r >>> 7), 61 | r)) ^ r;
      return ((r ^ (r >>> 14)) >>> 0) / 4294967296;
    };
    const words = [
      "retry",
      "drop",
      "plan again",
      "timeout hit twice",
      "paused, run start again",
      "ok",
      "x",
    ];
    const touches = (p: number[], q: number[], b: Box) => {
      for (let s = 0; s <= 40; s++) {
        const x = p[0] + ((q[0] - p[0]) * s) / 40;
        const y = p[1] + ((q[1] - p[1]) * s) / 40;
        if (
          x > b.x + 1 &&
          x < b.x + b.w - 1 &&
          y > b.y + 1 &&
          y < b.y + b.h - 1
        )
          return true;
      }
      return false;
    };
    /** Loop labels on another edge's line, across a group's frame, or outside the loop's own group. */
    const loopTrouble = (L: Layout) => {
      let n = 0;
      const groups = new Set(
        L.nodes.map((v) => v.group).filter((g) => g && g.w),
      );
      for (const e of L.edges) {
        if (e.s !== e.t || !e.lab) continue;
        const lab = e.lab;
        for (const o of L.edges)
          if (
            o !== e &&
            o.pts.some((p, i) => {
              const q = o.pts[i - 1];
              return i > 0 && !!p && !!q && touches(q, p, lab);
            })
          )
            n++;
        for (const g of groups) {
          const inside =
            lab.x >= g!.x &&
            lab.y >= g!.y &&
            lab.x + lab.w <= g!.x + g!.w &&
            lab.y + lab.h <= g!.y + g!.h;
          const over =
            lab.x < g!.x + g!.w &&
            g!.x < lab.x + lab.w &&
            lab.y < g!.y + g!.h &&
            g!.y < lab.y + lab.h;
          if ((over && !inside) || (e.s.group === g && !inside)) n++;
        }
      }
      return n;
    };
    let moved = 0;
    for (let k = 0; k < 300; k++) {
      const n = 3 + Math.floor(rnd() * 5);
      const nodes = Array.from({ length: n }, (_, i) => ({
        id: `s${i}`,
        label: i % 3 ? `state ${i}` : `s${i}`,
      }));
      const edges = Array.from({ length: n + Math.floor(rnd() * n) }, () => {
        const a = Math.floor(rnd() * n);
        const b = rnd() < 0.35 ? a : Math.floor(rnd() * n);
        return {
          from: `s${a}`,
          to: `s${b}`,
          label: words[Math.floor(rnd() * words.length)],
        };
      });
      const spec: Record<string, unknown> = {
        direction: rnd() < 0.5 ? "down" : "right",
        nodes,
        edges,
      };
      if (rnd() < 0.4) {
        const cut = 1 + Math.floor(rnd() * (n - 1));
        spec.groups = [
          {
            id: "g1",
            label: "first group",
            nodes: nodes.slice(0, cut).map((x) => x.id),
          },
          {
            id: "g2",
            label: "second",
            nodes: nodes.slice(cut).map((x) => x.id),
          },
        ];
      }
      const L = layoutDagre(spec as unknown as Spec, "state");
      if (!L.movedLoops) continue;
      moved++;
      const F = layoutDagre(spec as unknown as Spec, "state", undefined, {
        loopsFar: true,
      });
      const a = scoreLayout(L);
      const b = scoreLayout(F);
      expect(a.crossings, `#${k} crossings`).toBeLessThanOrEqual(b.crossings);
      expect(a.throughNodes, `#${k} through nodes`).toBeLessThanOrEqual(
        b.throughNodes,
      );
      expect(a.labelOverlaps, `#${k} label overlaps`).toBeLessThan(
        b.labelOverlaps,
      );
      expect(a.cutLabels, `#${k} cut labels`).toBeLessThanOrEqual(b.cutLabels);
      expect(
        loopTrouble(L),
        `#${k} loop labels on lines or frames`,
      ).toBeLessThanOrEqual(loopTrouble(F));
    }
    expect(moved).toBeGreaterThan(20);
  });
});

describe("a word with its dot, at the end of a line", () => {
  it("is never parted from it: a word that fits stays whole, a longer one breaks inside the width", () => {
    const dot = measure(" ·", SMALL);
    for (const text of [
      "Orchestrationserviceregistrycontroller ·",
      "go Orchestrationserviceregistrycontroller · next",
      "save the message · then",
    ])
      for (let W = 24; W <= 220; W += 2)
        for (const lines of [
          wrap(text, SMALL, W),
          wrapBalanced(text, SMALL, W),
        ]) {
          expect(
            lines.filter((l) => l.trim().startsWith("·")),
            `W=${W}`,
          ).toEqual([]);
          if (text.includes("message") && W >= measure("message", SMALL))
            expect(
              lines.some((l) => l.includes("message ·")),
              `W=${W} ${lines}`,
            ).toBe(true);
          for (const l of lines)
            if (l.length > 1)
              expect(measure(l, SMALL), `"${l}" at W=${W}`).toBeLessThanOrEqual(
                W + (l.endsWith(" ·") ? dot : 0) + 0.01,
              );
        }
  });
});
