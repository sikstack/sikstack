import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { DesignManifestPage } from "@/sikstack/design/model";
import { ReviewFrame, switchInPlace, type ReviewFrameProps } from "@/sikstack/design/review-frame";
import { REVIEW, reviewHref, reviewSrc } from "@/sikstack/design/review-model";

// The review frame as production draws it on the design host (P121.S4): the signed bar (the pages switch, the states as
// one dropdown, Hide), the pages sheet in review order, the design framed at its state's address, and the notice for a
// click the design does not cover. Versions stay off here.

const PAGES: DesignManifestPage[] = [
  { name: "Design", entry: "/projects/p1/design/" },
  {
    name: "Feedback",
    route: "/feedback",
    entry: "/feedback/",
    states: [
      { key: "open", label: "Open" },
      { key: "filed", label: "Filed" },
      { key: "empty", label: "No feedback yet" },
    ],
  },
];

const frame = (props: Partial<ReviewFrameProps> = {}) =>
  renderToStaticMarkup(
    createElement(ReviewFrame, {
      pages: PAGES,
      round: true,
      open: { entry: "/feedback/", state: "filed" },
      hrefOf: reviewHref,
      srcOf: reviewSrc,
      onOpen: () => {},
      now: Date.UTC(2026, 11, 10),
      ...props,
    }),
  );

const count = (html: string, part: string) => html.split(part).length - 1;

describe("the bar", () => {
  const html = frame();

  it("names the open page and its place in the round on the pages switch", () => {
    expect(html).toContain('aria-label="Pages: Feedback, 2 of 2"');
    expect(html).toContain('<span class="rf-switch-name">Feedback</span><span class="rf-pos">2 / 2</span>');
  });

  it("draws the page's states as one dropdown: the state on screen, its count, and a step back and on", () => {
    expect(count(html, 'class="rf-pick-btn"')).toBe(1);
    expect(html).toContain(
      '<button type="button" class="rf-pick-btn" aria-expanded="false" aria-label="States of Feedback: Filed, 2 of 3">',
    );
    expect(html).toContain('<span class="rf-pick-name">Filed</span>');
    expect(html).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">2 / 3</span>');
    expect(html).toContain(`aria-label="${REVIEW.states.previous}" aria-disabled="false"`);
    expect(html).toContain(`aria-label="${REVIEW.states.next}" aria-disabled="false"`);
    expect(html).toContain("Filed: state 2 of 3");
    // Closed: no menu, and nothing pressed.
    expect(html).not.toContain("rf-pick-menu");
    expect(html).not.toContain("aria-pressed");
  });

  it("opens the states menu in review order, the state on screen current, each at the frame's own address", () => {
    const open = frame({ initial: { states: true } });
    expect(open).toContain('aria-expanded="true"');
    expect(open).toContain(`<p class="menu-title">${REVIEW.states.title}</p>`);
    expect(count(open, 'class="menu-item"')).toBe(3);
    const rows = ["Open", "Filed", "No feedback yet"].map((l) =>
      open.indexOf(`<span class="menu-name rf-state-name"><span>${l}</span></span>`),
    );
    expect(rows.every((r, i) => r > 0 && (i === 0 || r > rows[i - 1]))).toBe(true);
    expect(count(open, 'aria-current="true"')).toBe(1);
    expect(open).toMatch(
      /aria-current="true"><span class="menu-check" aria-hidden="true"><\/span><span class="menu-name rf-state-name"><span>Filed</,
    );
  });

  it("ends in Hide alone; no version control", () => {
    expect(html).toContain(`<div class="rf-end"><button type="button" class="rf-btn">${REVIEW.bar.hide}</button></div>`);
    expect(html).not.toContain("rf-ver");
  });

  it("frames the design at the state's own address, titled for a screen reader", () => {
    // `src` is the frame's first page; `data-src`, where the frame was last sent (a move replaces the framed window's
    // address and leaves `src` as it was).
    expect(html).toContain('src="/feedback/?state=filed" data-src="/feedback/?state=filed"');
    expect(html).toContain('title="Feedback, the design"');
  });

  it("has no states control on a page without states", () => {
    const plain = frame({ open: { entry: "/projects/p1/design/", state: null } });
    expect(plain).not.toContain("rf-pick");
    expect(plain).toContain('src="/projects/p1/design/"');
    expect(plain).toContain('aria-label="Pages: Design, 1 of 2"');
  });

  it("hides to a tab that brings it back", () => {
    const hidden = frame({ initial: { hidden: true } });
    expect(hidden).not.toContain("rf-bar");
    expect(hidden).toContain(`aria-label="${REVIEW.bar.show}"`);
  });
});

describe("the pages sheet", () => {
  const html = frame();

  it("lists the round's pages in review order, numbered, the open one current, each at the frame's own address", () => {
    expect(html).toContain(`<h2 id="${html.match(/aria-labelledby="([^"]+)"/)![1]}">This round</h2>`);
    expect(html).toContain('<span class="meta">2 pages</span>');
    const design = html.indexOf('href="/_review/?page=%2Fprojects%2Fp1%2Fdesign%2F"');
    const feedback = html.indexOf('href="/_review/?page=%2Ffeedback%2F&amp;state=open" aria-current="page"');
    expect(design).toBeGreaterThan(-1);
    expect(feedback).toBeGreaterThan(design);
    expect(html).toContain('<span class="rf-page-states">3 states</span>');
  });

  it("is headed Pages on a build with no round", () => {
    expect(frame({ round: false })).toMatch(/<h2 id="[^"]+">Pages<\/h2>/);
  });
});

describe("a click the design does not cover", () => {
  it("shows one notice under the bar with the frame's words, the link's own words and where it leads", () => {
    for (const [kind, word] of [
      ["lacks", "Not in this design"],
      ["round", "Not in this round"],
      ["out", "Outside the design"],
    ] as const) {
      const html = frame({ initial: { away: { kind, label: "Library", where: "/library" } } });
      expect(html).toContain(word);
      expect(html).toContain('<span class="rf-away-where">Library · /library</span>');
      expect(html).toContain(">Dismiss</button>");
    }
    expect(frame()).not.toContain("rf-away\"");
  });
});

describe("versions (P121.S6)", () => {
  const list = [
    { n: 1, at: "2026-12-09T00:00:00.000Z" },
    { n: 2, at: "2026-12-09T12:00:00.000Z" },
    { n: 3, at: "2026-12-09T23:48:00.000Z" },
  ];
  const versions = (open: number, rows: { n: number; at: string; closed?: boolean }[] = list) => ({
    list: rows,
    open,
    hrefOf: (n: number) => `/_review/api/version?build=b${n}&page=%2Ffeedback%2F`,
    onOpen: () => {},
  });

  it("draws no control for a design published once", () => {
    expect(frame({ versions: versions(1, list.slice(0, 1)) })).not.toContain("rf-ver");
  });

  it("names the version on screen among how many, and lists them newest first", () => {
    const html = frame({ versions: versions(3), initial: { versions: true } });
    expect(html).toContain('aria-label="Versions: version 3 of 3"');
    const names = [...html.matchAll(/class="menu-name rf-ver-name">Version (\d)/g)].map((m) => m[1]);
    expect(names).toEqual(["3", "2", "1"]);
    expect(html).toContain('href="/_review/api/version?build=b1&amp;page=%2Ffeedback%2F"');
    expect(html).not.toContain(`>${REVIEW.versions.earlier}<`);
  });

  it("marks an earlier version, with the way to the newest", () => {
    const html = frame({ versions: versions(2) });
    expect(html).toContain(`>${REVIEW.versions.earlier}</span>`);
    expect(html).toContain(`>${REVIEW.versions.openNewest(3)}</a>`);
  });

  it("lists a version the reader cannot open without a link, and no way to a closed newest", () => {
    const rows = list.map((v) => (v.n === 3 ? { ...v, closed: true } : v));
    const html = frame({ versions: versions(2, rows), initial: { versions: true } });
    expect(html).toMatch(/<span class="menu-item" aria-disabled="true">.*?Version 3.*?>Not shared</);
    expect(html).not.toContain("build=b3");
    expect(html).not.toContain(`>${REVIEW.versions.openNewest(3)}</a>`);
  });
});

// The in-place state switch (P135): the frame drives the framed page's own hidden widget. A stub of the framed window
// stands in for the page (the tests run without a DOM): its widget is the root, the pill its first child button, the
// state buttons drawn only while the list is open, and a pick that moves the address a tick later through the window's
// history (`router.replace` and `history.replaceState` replace; `router.push` and `history.pushState` push). Real
// builds are the `design-review` feature's switch walk.

interface StubOptions {
  /** The widget's markup: whole, a root with no button (the walk's bare build), or none. */
  widget?: "whole" | "no-pill" | "none";
  /** One product's widget closes its list on a pick, another's leaves it open. */
  closesOnPick?: boolean;
  /** A pick that never shows (a widget that does not replace its address). */
  deaf?: boolean;
  /**
   * How a pick moves the address: replaces it (platform's widget), pushes it through `history.pushState` (another
   * product's), or pushes through a `pushState` it kept from before the pick (a history step taken another way).
   */
  moves?: "replace" | "push" | "kept-push";
  /** How long after its click a pick moves the address, in ms (5 unless given). */
  delay?: number;
  /** The pick throws. */
  throws?: boolean;
  /** The pill opens nothing (a page not hydrated yet). */
  dead?: boolean;
  /** The list says it is open before its buttons are drawn. */
  openNotDrawn?: boolean;
  path?: string;
  readyState?: string;
}

class StubEl {
  readonly tagName: string;
  readonly attrs = new Map<string, string>();
  children: StubEl[] = [];
  clicks = 0;
  onClick: () => void = () => {};
  constructor(tagName: string, attrs: Record<string, string> = {}) {
    this.tagName = tagName;
    for (const [k, v] of Object.entries(attrs)) this.attrs.set(k, v);
  }
  getAttribute(name: string) {
    return this.attrs.get(name) ?? null;
  }
  click() {
    this.clicks += 1;
    this.onClick();
  }
  querySelectorAll(sel: string): StubEl[] {
    const name = sel.slice(1, -1);
    return this.children.filter((c) => c.attrs.has(name));
  }
}

// The framed window's history: its methods on the prototype, as a browser's are (the switch stands in on the object).
class StubHistory {
  length = 2;
  constructor(readonly location: { search: string }) {}
  pushState(_data: unknown, _unused: string, url: string) {
    this.length += 1;
    this.location.search = new URL(url, "http://stub").search;
  }
  replaceState(_data: unknown, _unused: string, url: string) {
    this.location.search = new URL(url, "http://stub").search;
  }
}

function stubFrame(o: StubOptions = {}) {
  const keys = ["open", "filed", "empty"];
  const location = { pathname: o.path ?? "/feedback/", search: "?state=open" };
  const history = new StubHistory(location);
  // What a widget that bound the page's `pushState` when it loaded calls.
  const kept = history.pushState.bind(history);
  const root = new StubEl("DIV", { "data-design-states": "", "data-design-current": "open" });
  const pill = new StubEl("BUTTON", { "aria-expanded": "false" });
  const buttons = keys.map((k) => new StubEl("BUTTON", { "data-design-state": k }));
  let open = o.openNotDrawn ?? false;
  let drawn = false;
  const draw = () => {
    pill.attrs.set("aria-expanded", String(open));
    root.children = o.widget === "no-pill" ? [] : [pill, ...(open && drawn ? buttons : [])];
  };
  pill.onClick = () => {
    if (o.dead) return;
    open = !open;
    drawn = true;
    draw();
  };
  for (const b of buttons)
    b.onClick = () => {
      if (o.throws) throw new Error("the widget broke");
      if (o.deaf) return;
      setTimeout(() => {
        const k = b.getAttribute("data-design-state")!;
        const url = `${location.pathname}?state=${k}`;
        if (o.moves === "push") history.pushState(null, "", url);
        else if (o.moves === "kept-push") kept(null, "", url);
        else history.replaceState(null, "", url);
        root.attrs.set("data-design-current", k);
        if (o.closesOnPick) open = false;
        draw();
      }, o.delay ?? 5);
    };
  if (o.openNotDrawn) setTimeout(() => ((drawn = true), draw()), 30);
  draw();
  const doc = {
    readyState: o.readyState ?? "complete",
    querySelector: (sel: string) =>
      o.widget === "none" ? null : sel === "[data-design-states]" || sel === "[data-design-current]" ? root : null,
  };
  const win = { document: doc as unknown, location, history };
  return { win, root, pill, buttons, location, history, as: win as unknown as Window };
}

/** The framed window's `pushState` still stands in for its `replaceState`: the page's own push adds no step. */
const stands = (h: StubHistory) => {
  const { length } = h;
  h.pushState(null, "", h.location.search);
  return h.length === length;
};

describe("the in-place state switch", () => {
  it("picks the state through the hidden widget, then closes the list the widget left open", async () => {
    const f = stubFrame();
    expect(await switchInPlace(f.as, "/feedback/", "empty")).toBe(true);
    expect(f.location.search).toBe("?state=empty");
    expect(f.root.getAttribute("data-design-current")).toBe("empty");
    expect(f.buttons[2].clicks).toBe(1);
    // Opened once, closed once: the list is closed after.
    expect(f.pill.clicks).toBe(2);
    expect(f.pill.getAttribute("aria-expanded")).toBe("false");
  });

  it("never reopens a list the widget closed on its own pick", async () => {
    const f = stubFrame({ closesOnPick: true });
    expect(await switchInPlace(f.as, "/feedback/", "filed")).toBe(true);
    expect(f.pill.clicks).toBe(1);
    expect(f.pill.getAttribute("aria-expanded")).toBe("false");
  });

  it("does not click the pill of a list that says it is open, and waits for its buttons", async () => {
    const f = stubFrame({ openNotDrawn: true, closesOnPick: true });
    expect(await switchInPlace(f.as, "/feedback/", "filed")).toBe(true);
    expect(f.pill.clicks).toBe(0);
  });

  it("clicks nothing when the page shows the state already", async () => {
    const f = stubFrame();
    expect(await switchInPlace(f.as, "/feedback/", "open")).toBe(true);
    expect(f.pill.clicks + f.buttons.reduce((n, b) => n + b.clicks, 0)).toBe(0);
  });

  it("leaves the move to a reload with no widget, no pill, or no button for the state", async () => {
    expect(await switchInPlace(stubFrame({ widget: "none" }).as, "/feedback/", "filed")).toBe(false);
    const bare = stubFrame({ widget: "no-pill" });
    const started = Date.now();
    expect(await switchInPlace(bare.as, "/feedback/", "filed")).toBe(false);
    // The bare build's miss is at once, not at the limit.
    expect(Date.now() - started).toBeLessThan(100);
    expect(await switchInPlace(stubFrame().as, "/feedback/", "gone", { limit: 80 })).toBe(false);
  });

  it("leaves it to a reload on another page than the entry (a build that redirects it) and while the page loads", async () => {
    const moved = stubFrame({ path: "/settings/" });
    expect(await switchInPlace(moved.as, "/members/", "filed")).toBe(false);
    expect(moved.pill.clicks).toBe(0);
    const loading = stubFrame({ readyState: "interactive" });
    expect(await switchInPlace(loading.as, "/feedback/", "filed")).toBe(false);
    expect(loading.pill.clicks).toBe(0);
    expect(await switchInPlace(stubFrame().as, "/feedback/?tab=a", "filed")).toBe(false);
  });

  it("leaves it to a reload when nothing confirms in time: a page not hydrated, a pick that never shows", async () => {
    expect(await switchInPlace(stubFrame({ dead: true }).as, "/feedback/", "filed", { limit: 80 })).toBe(false);
    const deaf = stubFrame({ deaf: true });
    expect(await switchInPlace(deaf.as, "/feedback/", "filed", { limit: 80 })).toBe(false);
    expect(deaf.buttons[1].clicks).toBe(1);
    expect(stands(deaf.history)).toBe(true);
  });

  it("keeps a push that lands after the limit to no step: it replaces", async () => {
    const late = stubFrame({ moves: "push", delay: 150 });
    expect(await switchInPlace(late.as, "/feedback/", "filed", { limit: 80 })).toBe(false);
    await new Promise((r) => setTimeout(r, 120));
    expect(late.location.search).toBe("?state=filed");
    expect(late.history.length).toBe(2);
  });

  it("gives up when a load replaces the document or a newer move cancels it", async () => {
    const f = stubFrame({ deaf: true });
    setTimeout(() => (f.win.document = { readyState: "loading", querySelector: () => null }), 30);
    let started = Date.now();
    expect(await switchInPlace(f.as, "/feedback/", "filed")).toBe(false);
    // Well before the limit: the load ended it, not the clock.
    expect(Date.now() - started).toBeLessThan(500);
    let newer = false;
    setTimeout(() => (newer = true), 30);
    started = Date.now();
    const cancelled = stubFrame({ deaf: true });
    expect(await switchInPlace(cancelled.as, "/feedback/", "filed", { cancelled: () => newer })).toBe(false);
    expect(Date.now() - started).toBeLessThan(500);
  });

  it("keeps a pick that pushes to one history step, the bar's: the push replaces, for the document's life", async () => {
    const f = stubFrame({ moves: "push" });
    expect(await switchInPlace(f.as, "/feedback/", "empty")).toBe(true);
    expect(f.location.search).toBe("?state=empty");
    expect(f.history.length).toBe(2);
    // After the switch too: the frame moves the framed window only by replace.
    f.history.pushState(null, "", "/feedback/?state=open");
    expect(f.history.length).toBe(2);
    expect(await switchInPlace(f.as, "/feedback/", "filed")).toBe(true);
    expect(f.history.length).toBe(2);
  });

  it("stands in for a pushState the page set on its own history (Next's app router wraps it so)", async () => {
    const f = stubFrame({ moves: "push" });
    const wrapped = function (this: StubHistory, data: unknown, unused: string, url: string) {
      StubHistory.prototype.pushState.call(this, data, unused, url);
    };
    f.history.pushState = wrapped;
    expect(await switchInPlace(f.as, "/feedback/", "filed")).toBe(true);
    expect(f.history.length).toBe(2);
    expect(stands(f.history)).toBe(true);
  });

  it("confirms the newer of two switches that overlap on one window, and the history does not grow", async () => {
    for (const moves of ["replace", "push"] as const) {
      const f = stubFrame({ moves, delay: 50 });
      let newer = false;
      const a = switchInPlace(f.as, "/feedback/", "filed", { cancelled: () => newer });
      // The bar's next move: the effect's cleanup cancels the switch under way, and the next one starts at once.
      await new Promise((r) => setTimeout(r, 1));
      newer = true;
      const b = switchInPlace(f.as, "/feedback/", "empty");
      expect(await Promise.all([a, b])).toEqual([false, true]);
      // Both picks have landed by now: each replaced.
      await new Promise((r) => setTimeout(r, 80));
      expect(f.history.length).toBe(2);
      expect(f.location.search).toBe("?state=empty");
      expect(stands(f.history)).toBe(true);
    }
  });

  it("leaves it to a reload when the history grew another way during the pick", async () => {
    const f = stubFrame({ moves: "kept-push" });
    expect(await switchInPlace(f.as, "/feedback/", "filed")).toBe(false);
    expect(f.history.length).toBe(3);
  });

  it("rejects when the pick throws, the stand-in left in place", async () => {
    const f = stubFrame({ throws: true });
    await expect(switchInPlace(f.as, "/feedback/", "filed")).rejects.toThrow("the widget broke");
    expect(stands(f.history)).toBe(true);
  });
});

describe("a round that names a page's states", () => {
  // A page of four states; the round names two of them, c then a.
  const MANY: DesignManifestPage[] = [
    { name: "Home", entry: "/" },
    {
      name: "Many",
      entry: "/many/",
      states: ["a", "b", "c", "d"].map((key) => ({ key, label: `State ${key.toUpperCase()}` })),
    },
  ];
  const NAMED = { "/many/": ["c", "a"] };
  const on = (state: string, props: Partial<ReviewFrameProps> = {}) =>
    frame({ pages: MANY, roundStates: NAMED, open: { entry: "/many/", state }, ...props });
  const at = (html: string, label: string) =>
    html.indexOf(`<span class="menu-name rf-state-name"><span>State ${label}</span></span>`);
  const stepOff = (html: string, which: string) => html.includes(`aria-label="${which}" aria-disabled="true"`);

  it("lists the round's states first, numbered in its order, then a rule and the page's others, unnumbered", () => {
    const html = on("c", { initial: { states: true } });
    expect(count(html, 'class="rf-pick-part"')).toBe(1);
    expect(count(html, 'class="rf-pick-part is-rest"')).toBe(1);
    expect(html).toContain(`>${REVIEW.states.round}</p>`);
    expect(html).toContain(`>${REVIEW.states.rest}</p>`);
    expect(html).not.toContain(`<p class="menu-title">${REVIEW.states.title}</p>`);
    const order = ["C", "A", "B", "D"].map((l) => at(html, l));
    expect(order.every((r, i) => r > 0 && (i === 0 || r > order[i - 1]))).toBe(true);
    // The rule's section comes after the round's last state.
    expect(html.indexOf("is-rest")).toBeGreaterThan(at(html, "A"));
    expect(html.indexOf("is-rest")).toBeLessThan(at(html, "B"));
    // Numbers: 1 and 2 on the round's; none on the others.
    expect(html).toContain('State C</span></span><span class="menu-end" aria-hidden="true">1</span>');
    expect(html).toContain('State A</span></span><span class="menu-end" aria-hidden="true">2</span>');
    expect(html).toContain("State B</span></span></a>");
    expect(html).toContain("State D</span></span></a>");
  });

  it("counts and steps over the round's states only: 1 / 2 on c, Previous off; Next off on a", () => {
    const first = on("c");
    expect(first).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">1 / 2</span>');
    expect(first).toContain('aria-label="States of Many: State C, 1 of 2"');
    expect(first).toContain("State C: state 1 of 2");
    expect(stepOff(first, REVIEW.states.previous)).toBe(true);
    expect(stepOff(first, REVIEW.states.next)).toBe(false);
    const last = on("a");
    expect(last).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">2 / 2</span>');
    expect(stepOff(last, REVIEW.states.previous)).toBe(false);
    expect(stepOff(last, REVIEW.states.next)).toBe(true);
  });

  it("says Not in this round on a state outside it, and steps over the page's other states", () => {
    const out = on("b");
    expect(out).toContain(`<span class="rf-pos rf-pick-pos" aria-hidden="true">${REVIEW.states.rest}</span>`);
    expect(out).toContain('aria-label="States of Many: State B, not in this round"');
    expect(out).toContain("State B: not in this round");
    expect(stepOff(out, REVIEW.states.previous)).toBe(true);
    expect(stepOff(out, REVIEW.states.next)).toBe(false);
    const end = on("d");
    expect(stepOff(end, REVIEW.states.previous)).toBe(false);
    expect(stepOff(end, REVIEW.states.next)).toBe(true);
    // Checked in the second section when the menu opens.
    const open = on("b", { initial: { states: true } });
    expect(open).toMatch(
      /aria-current="true"><span class="menu-check" aria-hidden="true"><\/span><span class="menu-name rf-state-name"><span>State B</,
    );
  });

  it("drops a key the page lacks", () => {
    const html = frame({
      pages: MANY,
      roundStates: { "/many/": ["zz", "c", "a"] },
      open: { entry: "/many/", state: "c" },
      initial: { states: true },
    });
    expect(html).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">1 / 2</span>');
    expect(count(html, 'class="menu-item"')).toBe(4);
    expect(html).not.toContain("zz");
  });

  it("keeps one list and counts every state when the round names none of the page's, or no states at all", () => {
    const cases: ReviewFrameProps["roundStates"][] = [{ "/many/": ["zz"] }, { "/other/": ["a"] }, null, undefined];
    for (const roundStates of cases) {
      const html = frame({ pages: MANY, roundStates, open: { entry: "/many/", state: "c" }, initial: { states: true } });
      expect(html).not.toContain("rf-pick-part");
      expect(html).toContain(`<p class="menu-title">${REVIEW.states.title}</p>`);
      expect(html).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">3 / 4</span>');
      expect(count(html, '<span class="menu-end" aria-hidden="true">')).toBe(4);
    }
  });

  it("links the round's page in the pages sheet on its first named state", () => {
    const html = frame({ pages: MANY, roundStates: NAMED, open: { entry: "/", state: null } });
    expect(html).toContain('href="/_review/?page=%2Fmany%2F&amp;state=c"');
  });
});

describe("round title, earlier-version strip, and changed cues", () => {
  const VERSIONS = {
    open: 3,
    list: [
      { n: 1, at: "2026-12-08T00:00:00.000Z", title: "Feedback actions", changes: null },
      {
        n: 2,
        at: "2026-12-09T00:00:00.000Z",
        title: "Feedback actions",
        changes: { pages: ["/feedback/"], states: { "/feedback/": ["filed"] } },
      },
      {
        n: 3,
        at: "2026-12-10T00:00:00.000Z",
        title: "Feedback actions",
        changes: { pages: ["/feedback/"], states: { "/feedback/": ["filed"] } },
      },
    ],
    hrefOf: (n: number) => `/_review/api/version?build=b${n}`,
    onOpen: () => {},
  };

  it("shows the human-readable round title in the bar and uses mono class for commit fallback", () => {
    const titled = frame({ title: "Feedback actions", titleFallback: false });
    expect(titled).toContain('<div class="rf-round" title="Feedback actions"><span class="rf-round-name">Feedback actions</span>');
    expect(titled).not.toContain("rf-round-name mono");

    const fallback = frame({ title: "Build 54a2288", titleFallback: true });
    expect(fallback).toContain('<div class="rf-round" title="Build 54a2288"><span class="rf-round-name mono">Build 54a2288</span>');
  });

  it("shows the earlier-version strip with a direct jump to the newest version", () => {
    const html = frame({
      title: "Feedback actions",
      versions: { ...VERSIONS, open: 2 },
    });
    expect(html).toContain('class="rf-earlier-bar"');
    expect(html).toContain("Version 2 of 3");
    expect(html).toContain("Open version 3");
    expect(html).toContain('href="/_review/api/version?build=b3"');

    const newest = frame({ title: "Feedback actions", versions: VERSIONS });
    expect(newest).not.toContain('class="rf-earlier-bar"');
  });

  it("renders changed state cue, 3-tier state dropdown, and changed/unchanged page groups in drawer", () => {
    const changes = { pages: ["/feedback/"], states: { "/feedback/": ["filed"] } };
    const html = frame({
      title: "Feedback actions",
      versions: VERSIONS,
      roundStates: { "/feedback/": ["open", "filed"] },
      changes,
      open: { entry: "/feedback/", state: "filed" },
      initial: { all: true, states: true, drawer: true },
    });
    expect(html).toContain("rf-changed-cue");
    expect(html).toContain("Changed in v3");
    expect(html).toContain("Unchanged in this round");
    expect(html).toContain("Not in this round");
    expect(html).toContain("rf-pages-part");
    expect(html).toContain("1 changed");
    expect(html).toContain("Unchanged");
    expect(html).toContain("2 pages · 1 changed in v3");
  });

  // Two changed pages of three (one with a state named, one flagged whole, with no states), and an unchanged one.
  const SPREAD: DesignManifestPage[] = [
    { name: "Mail", entry: "/mail/", states: [{ key: "a", label: "Mail A" }, { key: "b", label: "Mail B" }] },
    { name: "Web", entry: "/web/", states: [{ key: "x", label: "Web X" }] },
    { name: "Lead", entry: "/lead/" },
  ];
  const SPREAD_CHANGES = { pages: ["/mail/", "/lead/"], states: { "/mail/": ["b"] } };
  const spread = (more: Partial<ReviewFrameProps>) =>
    frame({ title: "Newsletter", pages: SPREAD, versions: VERSIONS, changes: SPREAD_CHANGES, ...more });
  const pressed = (html: string) => [...html.matchAll(/aria-pressed="true">(Changed|All)</g)].map((m) => m[1]);

  it("shows what changed alone from the start: its states, its pages, and steps that go from page to page", () => {
    const html = spread({ open: { entry: "/mail/", state: "b" }, initial: { states: true, drawer: true } });
    expect(pressed(html)).toEqual(["Changed", "Changed"]);
    expect(html).toContain('Changed<span class="design-shown-n">2</span>');
    expect(html).toContain('All<span class="design-shown-n">4</span>');
    expect(html).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">1 / 2</span>');
    expect(html).toMatch(/aria-label="Next change" aria-disabled="false"/);
    expect(html).toMatch(/aria-label="Previous change" aria-disabled="true"/);
    expect(html).toContain("Mail, Mail B: change 1 of 2");
    expect(html).toContain('aria-label="States of Mail: Mail B, change 1 of 2"');
    expect(html).not.toContain("Mail A");
    expect(html).not.toContain("Web");
    expect(html).not.toContain("rf-changed-cue");

    // A changed page with no states is a step too: the steps stay, with no states control.
    const last = spread({ open: { entry: "/lead/", state: null } });
    expect(last).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">2 / 2</span>');
    expect(last).toMatch(/aria-label="Next change" aria-disabled="true"/);
    expect(last).toContain("Lead: change 2 of 2");
    expect(last).not.toContain("rf-pick-btn");
  });

  it("is All on anything unchanged, and offers no choice when nothing would be left out", () => {
    const unchanged = spread({ open: { entry: "/mail/", state: "a" }, initial: { states: true } });
    // The bar and the sheet agree, and the sheet lists the page on screen.
    expect(pressed(unchanged)).toEqual(["All", "All"]);
    expect(count(unchanged, 'class="rf-page-name"')).toBe(3);
    expect(unchanged).toContain("Mail A");
    expect(unchanged).toMatch(/aria-label="Next state"/);

    // An unchanged page with no states has nothing to step through, and still offers the way back to the changes.
    const bare = spread({ changes: { pages: ["/mail/"], states: {} }, open: { entry: "/lead/", state: null } });
    expect(pressed(bare)).toEqual(["All", "All"]);
    expect(bare).not.toContain("rf-pick-step");
    expect(bare).not.toContain("rf-pick-pos");

    const whole = { pages: SPREAD.map((p) => p.entry), states: {} };
    expect(spread({ changes: whole, open: { entry: "/mail/", state: "a" } })).not.toContain("design-shown-n");
    expect(spread({ changes: null, open: { entry: "/mail/", state: "a" } })).not.toContain("design-shown-n");
  });

  it("shows zero diff noise on v1 when changes is null or stale changes are passed", () => {
    const stale = { pages: ["/feedback/"], states: { "/feedback/": ["filed"] } };
    const staleVersions = {
      ...VERSIONS,
      open: 1,
      list: VERSIONS.list.map((v) => (v.n === 1 ? { ...v, changes: stale } : v)),
    };
    for (const props of [
      { title: "Feedback actions", changes: null, initial: { states: true, drawer: true } },
      { title: "Feedback actions", changes: stale, initial: { states: true, drawer: true } },
      { title: "Feedback actions", changes: stale, versions: { ...staleVersions, list: staleVersions.list.slice(0, 1) }, initial: { states: true, drawer: true } },
      { title: "Feedback actions", changes: stale, versions: staleVersions, initial: { states: true, drawer: true, versions: true } },
    ]) {
      const html = frame(props);
      expect(html).not.toContain("rf-changed-cue");
      expect(html).not.toContain("Changed in v1");
      expect(html).not.toContain("Unchanged in v1");
      expect(html).not.toContain("rf-pages-part");
      expect(html).toContain(`<p class="menu-title">${REVIEW.states.title}</p>`);
    }
    // In the version switcher, v1 row omits stale change stats while v2/v3 rows keep theirs.
    const withSwitcher = frame({
      title: "Feedback actions",
      changes: stale,
      versions: staleVersions,
      initial: { versions: true },
    });
    const v1Block = withSwitcher.slice(withSwitcher.indexOf("Version 1"));
    expect(v1Block).not.toContain("changed");
    expect(withSwitcher.slice(0, withSwitcher.indexOf("Version 1"))).toContain("1 page, 1 state changed");
  });

  it("renders plain 'States' header on a changed/added page without per-state diff and keeps 'States · Unchanged in vN' on an unchanged page", () => {
    const pages: DesignManifestPage[] = [
      {
        name: "Home",
        entry: "/home/",
        states: [
          { key: "default", label: "Default" },
          { key: "busy", label: "Busy" },
        ],
      },
      {
        name: "New Checkout",
        entry: "/checkout/",
        states: [
          { key: "empty", label: "Empty" },
          { key: "filled", label: "Filled" },
        ],
      },
    ];
    const changes = { pages: ["/checkout/"], states: {} };
    const versions = {
      open: 2,
      list: [
        { n: 1, at: "2026-12-17T00:00:00Z", title: "Checkout", changes: null },
        { n: 2, at: "2026-12-18T00:00:00Z", title: "Checkout", changes },
      ],
      hrefOf: (n: number) => `/_review/api/version?build=b${n}`,
      onOpen: () => {},
    };

    const onChangedPage = frame({
      title: "Checkout",
      pages,
      changes,
      versions,
      open: { entry: "/checkout/", state: "empty" },
      initial: { states: true, drawer: true },
    });
    expect(onChangedPage).toContain(`<p class="menu-title">${REVIEW.states.title}</p>`);
    expect(onChangedPage).not.toContain("Unchanged in v2");
    expect(onChangedPage).toContain("Changed in v2");

    const onUnchangedPage = frame({
      title: "Checkout",
      pages,
      changes,
      versions,
      open: { entry: "/home/", state: "default" },
      initial: { states: true },
    });
    expect(onUnchangedPage).toContain(`<p class="menu-title">${REVIEW.states.titleUnchanged(2)}</p>`);
  });
});
