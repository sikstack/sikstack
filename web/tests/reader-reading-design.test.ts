import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { NativeChapter } from "@/lib/native";

// The reader's design 1 (reading to learn), applied to the Library's sheets, and the operator's one fix at its
// sign-off: a drawing narrower than its box sits in the box's middle, never on its left edge.

const web = fileURLToPath(new URL("..", import.meta.url));
const sheet = (name: string) =>
  readFileSync(join(web, "src/sikstack/styles/library", name), "utf8");
/** A sheet without its comments, so a rule is matched and not its explanation. */
const rules = (name: string) => sheet(name).replace(/\/\*[\s\S]*?\*\//g, "");

const HEADER = "---\nformat: native\nsyntax: 1\n---\n";
const block = (lines: string[]) =>
  ["```diagram", ...lines, "```", ""].join("\n");
const FLOW = block([
  "kind: flow",
  "title: Two steps",
  "nodes:",
  "  - {id: a, label: Ask}",
  "  - {id: b, label: Answer}",
  "edges:",
  "  - {from: a, to: b}",
]);
const STATE = block([
  "kind: state",
  "title: Two states",
  "initial: a",
  "nodes:",
  "  - {id: a, label: Fresh}",
  "  - {id: b, label: Stale}",
  "edges:",
  "  - {from: a, to: b, label: ages}",
]);
const SEQUENCE = block([
  "kind: sequence",
  "title: One request",
  "actors:",
  "  - {id: c, label: Client}",
  "  - {id: s, label: Server}",
  "steps:",
  "  - {from: c, to: s, label: GET}",
  "  - {from: s, to: c, label: 200 OK, style: dashed}",
]);
const TIMELINE = block([
  "kind: timeline",
  "title: A load",
  "axis: {unit: ms, from: 0, to: 100, ticks: [0, 50, 100]}",
  "lanes:",
  "  - label: Network",
  "    bars:",
  "      - {from: 0, to: 40, label: HTML}",
]);

const render = (look: "old" | "library", body: string) =>
  renderToStaticMarkup(
    createElement(NativeChapter, {
      format: "native",
      look,
      source: HEADER + body,
    }),
  );
const CENTRED =
  '<div class="dg__scroll" style="display:flex;flex-direction:column;align-items:safe center">';

describe("a drawing narrower than its box is centred in it (the operator's fix)", () => {
  for (const [kind, body] of [
    ["flow", FLOW],
    ["state", STATE],
    ["sequence", SEQUENCE],
  ] as const)
    it(`the Library centres a ${kind} drawing in its box, safely (a wider one starts at the left edge)`, () => {
      const out = render("library", body);
      // the reading box's `.dg__scroll` is centred (the full view's is drawn in the browser, at natural size)
      expect(out.split(CENTRED)).toHaveLength(2);
    });

  it("leaves a timeline (an html drawing that fills its box) and the old look as they were", () => {
    expect(render("library", TIMELINE)).not.toContain(
      "align-items:safe center",
    );
    for (const body of [FLOW, STATE, SEQUENCE])
      expect(render("old", body)).not.toContain("align-items:safe center");
  });

  it("centres an svg figure's drawing in its box by the Library's sheet (its island adds no box)", () => {
    expect(rules("blocks.css")).toMatch(
      /\.blocks-fig > \.blocks-box:has\(> \[data-island\]\) \{\s*display: flex;\s*flex-direction: column;\s*align-items: safe center;\s*\}/,
    );
  });
});

describe("the signed reading design is production's", () => {
  it("sets Hangul in Pretendard and Latin in IBM Plex Sans across the reader", () => {
    expect(rules("reader.css")).toMatch(
      /--font: var\(--font-plex-sans\), var\(--font-pretendard\), system-ui, sans-serif;\s*font-family: var\(--font\);/,
    );
  });

  it("draws three heading levels in ems of the text (24/20/18 px at 18), each 600", () => {
    const frame = rules("frame.css");
    expect(frame).toMatch(
      /\.read :where\(h2\) \{[^}]*font: 600 1\.3333em\/1\.3/,
    );
    expect(frame).toMatch(
      /\.read :where\(h3\) \{[^}]*font: 600 1\.1111em\/1\.4/,
    );
    expect(frame).toMatch(/\.read :where\(h4\) \{[^}]*font: 600 1em\/1\.5/);
  });

  it("sets 17 px text on a phone at the default step and 24 px between blocks", () => {
    const frame = rules("frame.css");
    expect(frame).toMatch(
      /@container app \(max-width: 30em\) \{\s*\.reader-main \{ --read-fs: 17px;/,
    );
    expect(frame).toMatch(
      /\.read \{ display: flex; flex-direction: column; gap: calc\(var\(--space-5\) \* var\(--read-k\)\);/,
    );
  });

  it("wraps a table to the page on paper, so a wide table never shrinks the printout", () => {
    expect(rules("frame.css")).toMatch(
      /@media print \{\s*\.read \.table \{ width: auto; \}\s*\}/,
    );
  });
});
