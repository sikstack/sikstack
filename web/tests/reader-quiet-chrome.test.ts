import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { LISTEN } from "@/content/listen";
import { footListenOf, ListenFootButton } from "@/sikstack/listen";
import { ReaderFoot } from "@/sikstack/reader/reader-foot";
import type { Listen, ListenSeed } from "@/lib/listen/types";

// The reader's quiet chrome: while reading, the bars slide away (a transform, the text never moves), nothing of
// Listen floats over the text (its control is in the foot bar; the dock goes with the bars), the progress line is a
// 2 px hairline, the bars one control high, and with reduced motion nothing slides.

const web = join(__dirname, "..");
/** A sheet without its comments, so a selector is only a selector. */
const read = (rel: string) =>
  readFileSync(join(web, rel), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const frameCss = read("src/sikstack/styles/library/frame.css");
const readerCss = read("src/sikstack/styles/library/reader.css");
const listenCss = read("src/sikstack/styles/listen/listen.css");

/** The rule bodies (declarations) of every rule whose selector list matches `selector`. */
function rules(css: string, selector: RegExp): string[] {
  return [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter((m) => selector.test(m[1]))
    .map((m) => m[2]);
}

describe("Listen in a chapter's foot bar, not over the text", () => {
  it("is there while the page has Listen and none is under way, and gives way to the dock or Starting…", () => {
    const playing = { state: "playing" } as unknown as Listen;
    expect(footListenOf({ listen: null, shown: true, starting: false })).toBe(
      true,
    );
    expect(
      footListenOf({ listen: playing, shown: true, starting: false }),
    ).toBe(false);
    expect(footListenOf({ listen: null, shown: true, starting: true })).toBe(
      false,
    );
    expect(footListenOf({ listen: null, shown: false, starting: false })).toBe(
      false,
    );
  });

  it("draws the play mark and Listen, named with the pill's figure for a screen reader", () => {
    const seed = {
      key: { org: "june", project: "platform", doc: "2026-11-02-capture" },
      title: "How capture deduplicates feedback",
      lang: "en",
      state: null,
      href: "/@june/platform/how-capture",
      book: null,
      chapter: null,
    } as unknown as ListenSeed;
    const html = renderToStaticMarkup(
      createElement(ListenFootButton, { seed }),
    );
    expect(html).toMatch(/^<button type="button" class="btn foot-listen"/);
    expect(html).toMatch(new RegExp(`aria-label="${LISTEN.control.listen}`));
    expect(html).toContain('<span aria-hidden="true" class="ico ico-play">');
    expect(html).toContain(
      `<span class="foot-label" aria-hidden="true">${LISTEN.control.listen}</span>`,
    );
  });

  it("sits beside Contents in the foot bar's middle, Previous and Next on either side", () => {
    const html = renderToStaticMarkup(
      createElement(ReaderFoot, {
        n: 4,
        total: 6,
        pct: 42,
        prev: "The rules engine",
        next: "The ledger",
        listen: createElement("button", { className: "btn foot-listen" }),
      }),
    );
    const order = [
      'class="btn foot-prev"',
      'class="foot-group"',
      'class="btn foot-mid"',
      'class="foot-name">Contents</span>',
      'class="foot-where">Chapter 4 of 6,',
      'class="btn foot-listen"',
      'class="btn foot-next"',
    ].map((s) => html.indexOf(s));
    expect(order.every((i) => i >= 0)).toBe(true);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    // the name stays whole for a screen reader where only the place is drawn
    expect(html).toContain('aria-label="Contents. Chapter 4 of 6, 42%"');
  });
});

describe("the bars slide away without moving the text", () => {
  it("hide the top bar, the foot bar and the dock by a transform alone: no height, no display, no visibility", () => {
    const hidden = [
      ...rules(frameCss, /\.is-hidden/),
      ...rules(listenCss, /\.is-away/),
    ];
    expect(hidden.length).toBeGreaterThanOrEqual(4);
    for (const body of hidden)
      expect(body).not.toMatch(/\b(height|display|visibility|margin)\s*:/);
    expect(frameCss).toContain(
      ".bar-wrap.is-hidden .bar { transform: translateY(-100%); }",
    );
    expect(frameCss).toMatch(
      /\.reader-foot\.is-hidden \.foot-bar \{ transform: translateY\(100%\); \}/,
    );
  });

  it("keep hidden controls reachable: no Show reading controls, no visibility hidden on a hidden bar", () => {
    expect(frameCss).not.toMatch(/\.bar-show/);
    for (const body of rules(frameCss, /^\s*\.bar\s*$|\.foot-bar\s*$/))
      expect(body).not.toMatch(/visibility/);
  });

  it("slide nothing with reduced motion: the bars, the line, the foot bar and the dock", () => {
    const reduced = (css: string) =>
      [
        ...css.matchAll(
          /@media \(prefers-reduced-motion: reduce\) \{([^{}]*\{[^{}]*\}[^{}]*)\}/g,
        ),
      ].map((m) => m[1]);
    const frame = reduced(frameCss).join("\n");
    expect(frame).toMatch(
      /\.bar, \.bar-line, \.foot-bar \{ transition: none; \}/,
    );
    expect(reduced(listenCss).join("\n")).toMatch(
      /\.reader \.dock-track \{ transition: none; \}/,
    );
    // every transition the chrome has is one of those
    const moving = [
      ...rules(frameCss, /^\s*(\.bar|\.foot-bar|\.bar-wrap > \.bar-line)\s*$/),
      ...rules(listenCss, /^\s*\.reader \.dock-track\s*$/),
    ].filter((body) => /transition: (?!none)/.test(body));
    expect(moving.length).toBe(4);
  });
});

describe("the calm bars (reading pages only)", () => {
  it("are one control high, with a 2 px progress line in low contrast", () => {
    expect(readerCss).toMatch(/\.app\.reader \{[^}]*--line-h: 2px;/);
    expect(readerCss).toMatch(
      /\.app\.reader \.bar \.top-row \{[^}]*min-height: var\(--control-h\);\s*padding-block: 0;/,
    );
    expect(readerCss).toMatch(
      /\.app\.reader \.foot-row \{\s*min-height: var\(--control-h\);/,
    );
    expect(readerCss).toMatch(
      /\.app\.reader \.bar-line > i \{\s*opacity: 0\.45;/,
    );
  });

  it("leave the foot bar clear of the home indicator", () => {
    expect(frameCss).toMatch(
      /\.foot-bar \{[^}]*padding-bottom: env\(safe-area-inset-bottom, 0px\)/,
    );
    expect(readerCss).toMatch(
      /--reader-foot-h: calc\(var\(--control-h\) \+ 1px \+ env\(safe-area-inset-bottom, 0px\)\)/,
    );
  });

  it("are scoped to the reader, so the book page and the library keep their bar", () => {
    for (const body of rules(readerCss, /\.bar\b|\.foot-/))
      expect(body).toBeTruthy();
    const selectors = [...readerCss.matchAll(/([^{}]+)\{[^{}]*\}/g)]
      .map((m) => m[1].trim())
      .filter(
        (sel) => /\.bar\b|\.bar-line|\.foot-/.test(sel) && !sel.startsWith("@"),
      );
    expect(selectors.length).toBeGreaterThan(0);
    for (const sel of selectors)
      // the selector list's own commas, not those inside `:is(...)`
      for (const part of sel.split(/,(?![^(]*\))/))
        expect(part.trim(), part).toMatch(/^\.(app\.)?reader\b/);
  });
});
