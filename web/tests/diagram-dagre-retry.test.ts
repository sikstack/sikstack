import { describe, expect, it } from "vitest";

import { graphSpec } from "../src/lib/native/diagram-draw";
import { fitLayouts, layoutDagre } from "../src/lib/native/diagram-graph";
import type { GraphSpec, Layout, LGroup } from "../src/lib/native/diagram-layout";
import { diagramBlocks, measureDocument } from "../src/lib/native/diagram-measure";

// dagre's nested (compound) layout throws "Not possible to find intersection inside of the rectangle" on some valid
// grouped graphs (an edge's first bend on a node's centre). Both shapes below threw on the first release of the graph
// layout and took the whole page down; they are synthetic (made from the shape of the failure, not its content).

/** Five groups and six cross-group edges: the stacked-groups candidate throws on dagre's first try. */
const RETRIED = [
  "## Groups {#groups}",
  "",
  "```diagram #nested",
  "kind: flow",
  "title: Five groups whose cross-group edges trip the nested layout",
  "direction: right",
  "groups:",
  "  - {id: g1, label: \"Group 1\", nodes: [n1, n2, n3, n4, n5]}",
  "  - {id: g2, label: \"Group 2\", nodes: [n6, n7, n8, n9, n10, n11, n12]}",
  "  - {id: g3, label: \"Group 3\", nodes: [n13, n14, n15, n16, n17]}",
  "  - {id: g4, label: \"Group 4\", nodes: [n18, n19, n20, n21]}",
  "  - {id: g5, label: \"Group 5\", nodes: [n22, n23]}",
  "nodes:",
  "  - {id: n1, label: \"Box 1 xxxx\", sub: \"yyyyyyyyyyyyyyyyyyyyy\"}",
  "  - {id: n2, label: \"Box 2 x\", sub: \"yyyyyyyyyyyy\"}",
  "  - {id: n3, label: \"Box 3 xx\", sub: \"yyyyyyyyyyyyyyyyyy\"}",
  "  - {id: n4, label: \"Box 4 xxxx\", sub: \"yyyyyyyyyyyyyyy\"}",
  "  - {id: n5, label: \"Box 5 xxxxxxxxxxxxxxx\"}",
  "  - {id: n6, label: \"Box 6 xxxxxxxxxxx\", sub: \"yyyyyyyyyyyyyyyyyy\"}",
  "  - {id: n7, label: \"Box 7 xxxxx\", sub: \"yyyyyyyyyyyy\"}",
  "  - {id: n8, label: \"Box 8 xxxxxxxxx\", sub: \"yyyyyyy\"}",
  "  - {id: n9, label: \"Box 9 xxxxxxxx\", sub: \"yyyyyyyyyyyyyyyyyyyy\"}",
  "  - {id: n10, label: \"Box 10 xxxxxxxxxxxxxxxxx\", sub: \"yyyyyyy\"}",
  "  - {id: n11, label: \"Box 11 xxxxxxxxxxxxx\"}",
  "  - {id: n12, label: \"Box 12 xxxxxxxxxxx\", sub: \"yyyyyyyyyyyyy\"}",
  "  - {id: n13, label: \"Box 13 xx\", sub: \"yyyyyyyyyyyyyyyyyyyyyyy\", shape: store}",
  "  - {id: n14, label: \"Box 14 x\", sub: \"yyyyyyyy\", shape: store}",
  "  - {id: n15, label: \"Box 15 xxxxxxx\", sub: \"yyyyyyyyyyyyyyyyyyyy\", shape: store}",
  "  - {id: n16, label: \"Box 16 x\", sub: \"yyyyyyyyyyyyyyyyy\", shape: store}",
  "  - {id: n17, label: \"Box 17 xxxxxx\", sub: \"yyyyyyyyyyyyyyyyyyyyyyyyy\", shape: store}",
  "  - {id: n18, label: \"Box 18 xxxxxxxx\", sub: \"yyyyyyyyyyyyyyyyyyyyy\"}",
  "  - {id: n19, label: \"Box 19\", sub: \"yyyyyyyyyyyyyyyyyyy\"}",
  "  - {id: n20, label: \"Box 20 xxxxxxxxxxxxxxxxxxxxxxxx\", sub: \"yyyyyyyyyyyyyyy\"}",
  "  - {id: n21, label: \"Box 21 xx\", sub: \"yyyyyyyyyyyyyyyyyyyyyyyyyyyy\"}",
  "  - {id: n22, label: \"Box 22\", shape: pill}",
  "  - {id: n23, label: \"Box 23\", sub: \"yyy\", shape: pill}",
  "edges:",
  "  - {from: n1, to: n9}",
  "  - {from: n18, to: n16}",
  "  - {from: n13, to: n20}",
  "  - {from: n20, to: n19}",
  "  - {from: n19, to: n18}",
  "  - {from: n6, to: n23}",
  "```",
  "",
].join("\n");

/** Three groups whose stacked layout no try lays out nested. */
const UNDRAWN: GraphSpec = {
  direction: "down",
  groups: [
    { id: "g0", label: "Group 0", nodes: ["n4", "n3", "n10"] },
    { id: "g1", label: "Group 1", nodes: ["n0", "n1", "n6"] },
    { id: "g2", label: "Group 2", nodes: ["n9", "n5", "n8"] },
  ],
  nodes: [
    { id: "n0", label: "Node 0 xxxxxx", sub: null, at: null, shape: null, fields: null, tone: null },
    { id: "n1", label: "Node 1 xxxxxxxxx", sub: "a sub line", at: null, shape: null, fields: null, tone: null },
    { id: "n2", label: "Node 2 xxxxxxxxxxxx", sub: null, at: null, shape: null, fields: null, tone: null },
    { id: "n3", label: "Node 3 xxxxx", sub: "a sub line", at: null, shape: null, fields: null, tone: null },
    { id: "n4", label: "Node 4 xxxxxxxx", sub: "a sub line", at: null, shape: null, fields: null, tone: null },
    { id: "n5", label: "Node 5 xxxxxxxxxxxx", sub: "a sub line", at: null, shape: null, fields: null, tone: null },
    { id: "n6", label: "Node 6 xxxxxx", sub: null, at: null, shape: null, fields: null, tone: null },
    { id: "n7", label: "Node 7 xxxxxxx", sub: "a sub line", at: null, shape: null, fields: null, tone: null },
    { id: "n8", label: "Node 8 xx", sub: null, at: null, shape: "store", fields: null, tone: null },
    { id: "n9", label: "Node 9 xxxxxxxxx", sub: null, at: null, shape: null, fields: null, tone: null },
    { id: "n10", label: "Node 10 xxxxxxxxxxx", sub: null, at: null, shape: null, fields: null, tone: null },
  ],
  edges: [
    { from: "n4", to: "n8", label: null, style: null, tone: null },
    { from: "n1", to: "n4", label: "a label", style: null, tone: null },
    { from: "n4", to: "n6", label: "a label", style: null, tone: null },
    { from: "n8", to: "n3", label: "a label", style: null, tone: null },
    { from: "n5", to: "n7", label: "a label", style: null, tone: null },
    { from: "n5", to: "n2", label: null, style: null, tone: null },
    { from: "n0", to: "n3", label: "a label", style: null, tone: null },
    { from: "n9", to: "n5", label: "a label", style: null, tone: null },
    { from: "n10", to: "n1", label: null, style: null, tone: null },
    { from: "n3", to: "n0", label: null, style: null, tone: null },
    { from: "n6", to: "n3", label: "a label", style: null, tone: null },
  ],
  initial: null,
  final: null,
};

const box = (b: { x: number; y: number; w: number; h: number }) => b;
const apart = (
  a: { x: number; y: number; w: number; h: number },
  b: { x: number; y: number; w: number; h: number },
) => a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y;

/**
 * A layout's groups are drawn right: each box holds its members whole, no other node, and no other group's box.
 * Returns how many groups were drawn with a box.
 */
function groupsDrawnRight(L: Layout): number {
  const groups = [
    ...new Set(L.nodes.map((n) => n.group).filter((g): g is LGroup => g !== null)),
  ];
  if (L.undrawnGroups) return 0;
  for (const g of groups) {
    for (const n of L.nodes) {
      const inside =
        n.x >= g.x && n.y >= g.y && n.x + n.w2 <= g.x + g.w && n.y + n.h2 <= g.y + g.h;
      if (n.group === g) expect(inside).toBe(true);
      else expect(apart(box({ x: n.x, y: n.y, w: n.w2, h: n.h2 }), g)).toBe(true);
    }
    for (const o of groups) if (o !== g) expect(apart(g, o)).toBe(true);
  }
  return groups.length;
}

/** No two nodes overlap. */
function nodesApart(L: Layout) {
  for (const a of L.nodes)
    for (const b of L.nodes)
      if (a !== b)
        expect(apart({ x: a.x, y: a.y, w: a.w2, h: a.h2 }, { x: b.x, y: b.y, w: b.w2, h: b.h2 })).toBe(true);
}

const retried = graphSpec(diagramBlocks(RETRIED)[0].block);

describe("a grouped flow whose nested layout dagre throws on", () => {
  it("is laid out by a retry, with every group drawn around its members alone", () => {
    const L = layoutDagre(retried, "flow", "down", { stackGroups: true });
    expect(L.undrawnGroups).toBe(0);
    expect(groupsDrawnRight(L)).toBe(5);
    nodesApart(L);
  });

  it("is measured at both columns, and the fit draws every group", () => {
    const m = measureDocument(RETRIED);
    expect(m.violations).toEqual([]);
    expect(m.blocks).toHaveLength(1);
    expect(m.blocks[0].failed).toBeNull();
    expect(m.blocks[0].columns.map((c) => [c.column, c.undrawnGroups])).toEqual([
      [612, 0],
      [358, 0],
    ]);
    const fit = fitLayouts(retried, "flow");
    expect(groupsDrawnRight(fit.wide.layout)).toBe(5);
    expect(groupsDrawnRight(fit.narrow.layout)).toBe(5);
  });
});

describe("a grouping no try lays out nested", () => {
  it("is drawn on the plain layout without the groups' boxes, and says so", () => {
    const L = layoutDagre(UNDRAWN, "state", "down", { stackGroups: true });
    expect(L.undrawnGroups).toBe(3);
    expect(L.prims.regions).toEqual([]);
    expect(L.nodes).toHaveLength(11);
    nodesApart(L);
    // the text alternative still names each node's group
    expect(L.nodes.filter((n) => n.group).map((n) => n.group!.id).sort()).toEqual(
      ["g0", "g0", "g0", "g1", "g1", "g1", "g2", "g2", "g2"],
    );
  });

  it("loses to a candidate that draws every group, even one that scrolls", () => {
    const fit = fitLayouts(UNDRAWN, "state");
    expect(fit.wide.layout.undrawnGroups).toBe(0);
    expect(fit.narrow.layout.undrawnGroups).toBe(0);
    expect(groupsDrawnRight(fit.wide.layout)).toBe(3);
    expect(groupsDrawnRight(fit.narrow.layout)).toBe(3);
  });
});
