import { describe, expect, it } from "vitest";

import { parseChapter } from "@/lib/native/parse";

// The TS half of the messages `tests/test_native_format.py` checks (the shared `.err` fixtures hold only lines
// and codes): an unquoted comma in a {...} value is one "quote this value" problem, and a timeline's messages speak
// its axis's kind.

const HEADER = "---\nformat: native\nsyntax: 1\n---\n";

const problems = (body: string) =>
  parseChapter(HEADER + body).violations.map((v) => [
    v.line,
    v.code,
    v.message,
  ]);

describe("native messages", () => {
  it("an unquoted comma in a {...} value is one problem, saying to quote it", () => {
    const body =
      "```diagram #d\nkind: flow\ntitle: T\nnodes:\n" +
      "  - {id: a, label: Read, sub: links, titles, dates}\n```\n";
    expect(problems(body)).toEqual([
      [9, "field-value", "nodes[0].sub: quote this value: it contains a comma"],
    ]);
  });

  it("a comma in a quoted or block value is fine", () => {
    const body =
      "```diagram #d\nkind: flow\ntitle: T\nnodes:\n" +
      '  - {id: a, label: Read, sub: "links, titles, dates"}\n' +
      "  - id: b\n    label: Write\n    sub: links, titles, dates\n```\n";
    const r = parseChapter(HEADER + body);
    expect(r.violations).toEqual([]);
    const d = r.tree.blocks[0] as unknown as { nodes: { sub: string }[] };
    expect(d.nodes.map((n) => n.sub)).toEqual([
      "links, titles, dates",
      "links, titles, dates",
    ]);
  });

  it("a timeline's messages name the axis's kind, and a lane needs bars or marks", () => {
    const body =
      "```diagram #t\nkind: timeline\ntitle: T\n" +
      "axis: {kind: date, from: 2026-11-13, to: 2026-11-20}\n" +
      "lanes:\n  - label: L\n    marks:\n      - {at: 2026-12-01, label: Late}\n  - label: Empty\n```\n";
    expect(new Set(problems(body).map((p) => p[2]))).toEqual(
      new Set([
        "lanes[0].marks[0].at: 2026-12-01 is outside the axis (2026-11-13 to 2026-11-20)",
        "lanes[1]: missing required field 'bars' (a lane holds bars, marks or both)",
      ]),
    );
  });
});
