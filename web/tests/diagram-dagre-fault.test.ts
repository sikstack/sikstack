import { afterEach, describe, expect, it, vi } from "vitest";

import { measureDocument } from "../src/lib/native/diagram-measure";

// Only dagre's no-intersection error is retried with another ranker or order; any other error is a fault and keeps
// its own message, and when every try throws dagre's error, the message names it.

const dagre = vi.hoisted(() => ({ fault: null as Error | null, calls: 0 }));

vi.mock("@dagrejs/dagre", async (importOriginal) => {
  const real = await importOriginal<typeof import("@dagrejs/dagre")>();
  return {
    ...real,
    layout: (...args: Parameters<typeof real.layout>) => {
      dagre.calls += 1;
      if (dagre.fault) throw dagre.fault;
      return real.layout(...args);
    },
  };
});

const BODY = [
  "```diagram #f",
  "kind: flow",
  "title: Two boxes",
  "nodes:",
  "  - {id: a, label: Ask}",
  "  - {id: b, label: Answer}",
  "edges:",
  "  - {from: a, to: b}",
  "```",
  "",
].join("\n");

afterEach(() => {
  dagre.fault = null;
  dagre.calls = 0;
});

describe("a layout fault", () => {
  it("that is not dagre's no-intersection error is not retried, and keeps its message", () => {
    dagre.fault = new TypeError("Cannot read properties of undefined (reading 'x')");
    const [block] = measureDocument(BODY).blocks;
    expect(block.failed).toBe("Cannot read properties of undefined (reading 'x')");
    expect(dagre.calls).toBe(1);
  });

  it("that is dagre's no-intersection error on every try is named", () => {
    dagre.fault = new Error("Not possible to find intersection inside of the rectangle");
    const [block] = measureDocument(BODY).blocks;
    expect(block.failed).toBe(
      "dagre could not lay this graph out: Not possible to find intersection inside of the rectangle",
    );
    expect(dagre.calls).toBe(9);
  });
});
