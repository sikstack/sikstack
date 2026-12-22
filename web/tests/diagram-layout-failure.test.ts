import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CHAPTER } from "@/content";
import { NativeChapter } from "@/lib/native";
import { diagramParts, kindOf } from "../src/lib/native/diagram-kinds";
import { measureDocument } from "../src/lib/native/diagram-measure";
import { renderPage } from "../src/lib/native/diagram-page";

// A flow whose layout throws (dagre can, on a valid graph) never takes its page down: the reader and `library
// render`'s page draw the note a block that couldn't be shown gets, inside the figure, and the drawn-layout numbers
// report the block as failed while every other block is measured.

vi.mock("../src/lib/native/diagram-graph", async (importOriginal) => {
  const real =
    await importOriginal<typeof import("../src/lib/native/diagram-graph")>();
  return {
    ...real,
    fitLayouts: () => {
      throw new Error("Not possible to find intersection inside of the rectangle");
    },
  };
});

const BODY = [
  "## Drawings {#drawings}",
  "",
  "```diagram #broken",
  "kind: flow",
  "title: A flow whose layout fails",
  "nodes:",
  "  - {id: a, label: Ask}",
  "  - {id: b, label: Answer}",
  "edges:",
  "  - {from: a, to: b}",
  "```",
  "",
  "```diagram #steps",
  "kind: timeline",
  "title: A timeline beside it",
  "axis: {kind: date, from: 2026-11-13, to: 2026-12-04}",
  "lanes:",
  "  - label: Work",
  "    bars:",
  "      - {from: 2026-11-13, to: 2026-11-20, label: Draft}",
  "```",
  "",
].join("\n");
const SOURCE = `---\nformat: native\nsyntax: 1\ntitle: Drawings\ntags: [a-b, c-d]\n---\n${BODY}`;

/** The note as React writes it into markup (its apostrophe escaped). */
const NOTE = CHAPTER.unshowableBlock.replace("'", "&#x27;");

let logged: ReturnType<typeof vi.spyOn>;
beforeEach(() => {
  logged = vi.spyOn(console, "error").mockImplementation(() => {});
});
afterEach(() => logged.mockRestore());

describe("a diagram whose layout throws", () => {
  it("is drawn as the couldn't-be-shown note, and the error is logged", () => {
    const block = { type: "diagram", kind: "flow", nodes: [{ id: "a", label: "Ask" }], edges: [] };
    const { drawing, alt } = diagramParts(block, kindOf(block), (s) => s, "");
    expect(renderToStaticMarkup(createElement("div", null, drawing))).toContain(
      NOTE,
    );
    expect(alt).toBeNull();
    expect(logged).toHaveBeenCalled();
  });

  it("leaves the rest of the chapter on the page, in both looks, with the figure's title", () => {
    for (const look of ["library", "old"] as const) {
      const html = renderToStaticMarkup(
        createElement(NativeChapter, {
          source: SOURCE,
          format: "native",
          lang: "en",
          look,
          assetUrl: () => "/a.png",
        }),
      );
      expect(html).toContain(NOTE);
      expect(html).toContain("A flow whose layout fails");
      expect(html).toContain("A timeline beside it");
      expect(html).toContain("Draft");
    }
  });

  it("is reported as failed by the drawn-layout numbers, and the other blocks are measured", () => {
    const m = measureDocument(BODY);
    expect(m.blocks.map((b) => b.id)).toEqual(["broken", "steps"]);
    const [broken, steps] = m.blocks;
    expect(broken.failed).toBe(
      "Not possible to find intersection inside of the rectangle",
    );
    expect(broken.columns).toEqual([]);
    expect(steps.failed).toBeNull();
    expect(steps.columns.map((c) => c.column)).toEqual([612, 358]);
  });

  it("still lets `library render`'s page draw every frame", () => {
    const html = renderPage({ markdown: BODY, widths: [612, 358], css: [], fonts: [] });
    expect(html).toContain('data-frame="broken-612"');
    expect(html).toContain('data-frame="steps-358"');
    expect(html).toContain(NOTE);
  });
});
