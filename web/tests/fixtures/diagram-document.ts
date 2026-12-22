/**
 * The drawn-layout fixture document: F1 to F4 and the chain from `diagram-graphs.ts`, a 5-actor sequence (fixture
 * S5 of `diagram-fit.test.ts`), a timeline (fixture T1's date axis), a bar chart (fixture C1), a wide author's
 * grid (`at` across 9 columns), G9 (five screens to six backends: 3 crossings at the least), T7 (two axes with ticks
 * close together) and T8 (bars shorter than their labels), as one native chapter. `drawn-layout.md` beside this file
 * is this text, for `library check` and `library render` runs; `diagram-measure.test.ts` keeps the two equal.
 */

import { CHAIN, F1, F2, F3, F4, G9, type GraphFixture } from "./diagram-graphs";

const q = (s: string) => JSON.stringify(s);

function graphBlock(id: string, title: string, f: GraphFixture): string {
  const s = f.spec;
  const out = ["```diagram #" + id, `kind: ${f.kind}`, `title: ${q(title)}`];
  if (s.direction) out.push(`direction: ${s.direction}`);
  if (s.initial) out.push(`initial: ${s.initial}`);
  if (s.final && s.final.length) out.push(`final: [${s.final.join(", ")}]`);
  out.push("nodes:");
  for (const n of s.nodes) {
    const at = n.at ? `, at: [${n.at[0]}, ${n.at[1]}]` : "";
    out.push(`  - {id: ${n.id}, label: ${q(n.label)}${at}}`);
  }
  if (s.groups && s.groups.length) {
    out.push("groups:");
    for (const g of s.groups)
      out.push(
        `  - {id: ${g.id}, label: ${q(g.label)}, nodes: [${g.nodes.join(", ")}]}`,
      );
  }
  out.push("edges:");
  for (const e of s.edges ?? []) {
    const label = e.label ? `, label: ${q(e.label)}` : "";
    out.push(`  - {from: ${e.from}, to: ${e.to}${label}}`);
  }
  out.push("```");
  return out.join("\n");
}

/** A flow the author placed on one row of 9 columns: the grid is drawn as placed, wider than either column. */
const WIDE_GRID: GraphFixture = {
  name: "GRID",
  kind: "flow",
  spec: {
    direction: "right",
    nodes: Array.from({ length: 9 }, (_, i) => ({
      id: `g${i}`,
      label: `Stage ${i + 1}`,
      at: [0, i] as [number, number],
    })),
    edges: Array.from({ length: 8 }, (_, i) => ({
      from: `g${i}`,
      to: `g${i + 1}`,
      label: i === 3 ? "hand over" : null,
    })),
  },
};

const NAMES = [
  "Browser",
  "Web app",
  "API server",
  "Search index",
  "Mail relay",
];

function sequenceBlock(): string {
  const out = [
    "```diagram #s5",
    "kind: sequence",
    'title: "A request through five services"',
    "actors:",
    ...NAMES.map((n, i) => `  - {id: a${i}, label: ${q(n)}}`),
    "steps:",
  ];
  for (let i = 0; i < 11; i++) {
    const note =
      i === 9
        ? `, note: ${q("a note that is long enough to need wrapping in the figure")}`
        : "";
    out.push(
      `  - {from: a${i % 5}, to: a${(i + 1) % 5}, label: ${q(`step ${i + 1}: send the request on`)}${note}}`,
    );
  }
  out.push("```");
  return out.join("\n");
}

const TIMELINE = `\`\`\`diagram #t1
kind: timeline
title: Rollout by date
axis: {kind: date, from: 2026-11-13, to: 2026-12-04, ticks: [2026-11-16, {at: 2026-11-23, label: Freeze}, 2026-11-30]}
lanes:
  - label: Build
    bars:
      - {from: 2026-11-13, to: 2026-11-15, label: Schema}
      - {from: 2026-11-24, to: 2026-11-27, label: Review and the deploy window that follows it}
    marks:
      - {at: 2026-11-13, label: Kickoff}
      - {at: 2026-12-04, label: Ship}
\`\`\``;

/**
 * T7: a time axis and a date axis whose given ticks sit close together (12:28 and 12:30; 11/13 and 11/16), which
 * printed on top of each other ("12:2830", "11/1311/16") at 612 and 358 before the ticks were thinned by width.
 */
const T7 = `\`\`\`diagram #t7
kind: timeline
title: The incident by the minute
axis: {kind: time, from: "11:00", to: "13:00", ticks: ["11:00", "11:30", "12:00", "12:28", "12:30", "13:00"]}
lanes:
  - label: Pages
    bars:
      - {from: "11:30", to: "12:28", label: Degraded}
    marks:
      - {at: "12:30", label: Fixed}
\`\`\`

\`\`\`diagram #t7d
kind: timeline
title: The rollout by date
axis: {kind: date, from: 2026-10-01, to: 2026-12-01, ticks: [2026-10-01, 2026-10-15, 2026-11-01, 2026-11-13, 2026-11-16, 2026-12-01]}
lanes:
  - label: Build
    bars:
      - {from: 2026-10-01, to: 2026-11-13, label: Schema and API}
  - label: Ship
    bars:
      - {from: 2026-11-16, to: 2026-12-01, label: Staged rollout}
\`\`\``;

/** T8: bars shorter than their labels, one with room after it, one only before it. */
const T8 = `\`\`\`diagram #t8
kind: timeline
title: The release week
axis: {kind: number, unit: day, from: 0, to: 100}
lanes:
  - label: Build
    bars:
      - {from: 0, to: 55, label: Implementation}
      - {from: 57, to: 61, label: Deploy freeze window}
  - label: Review
    bars:
      - {from: 20, to: 70, label: Review}
      - {from: 92, to: 96, label: Final sign-off by the owners}
\`\`\``;

const CHART = `\`\`\`diagram #c1
kind: chart
title: Requests by service
type: bar
x: {label: Service, categories: [Search and retrieval, Mail relay, Audit log, Web app]}
y: {label: Requests}
series:
  - {name: Requests, values: [124800, 3200, 870, 56000]}
\`\`\``;

/** The fixture chapter's text (header included). */
export function drawnLayoutDocument(): string {
  return [
    "---",
    "format: native",
    "syntax: 1",
    "title: Drawn layout fixtures",
    "tags: [diagrams, fixtures]",
    "---",
    "## Drawings {#drawings}",
    "",
    "Synthetic diagrams for the drawn-layout check and the render.",
    "",
    graphBlock("f1", "Answering a request", F1),
    "",
    graphBlock("f2", "The mail pipeline", F2),
    "",
    graphBlock("f3", "A document job", F3),
    "",
    graphBlock("f4", "A letter's states", F4),
    "",
    graphBlock("chain", "Seven steps", CHAIN),
    "",
    graphBlock("grid", "Nine stages on a grid", WIDE_GRID),
    "",
    sequenceBlock(),
    "",
    TIMELINE,
    "",
    CHART,
    "",
    graphBlock("g9", "Five screens to six backends", G9),
    "",
    T7,
    "",
    T8,
    "",
  ].join("\n");
}
