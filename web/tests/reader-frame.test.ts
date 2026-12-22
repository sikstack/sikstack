import {
  createElement,
  isValidElement,
  type ReactElement,
  type ReactNode,
} from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

// The reader's frame (P63-fk.S8; job 03, Library round 02: `Chapter.dc.html`, frame.md F59, F64, F94,
// F100, F327; operator decision 3 of P63-fk: Ask is not shown until the assistant ships).

vi.mock("@/lib/reader/actions", () => ({
  saveReaderPosition: vi.fn(async () => ({ ok: true })),
}));

import { FIGURE_SPACE, READER_FRAME } from "@/content/reader-frame";
import { Bar } from "@/sikstack/library/bar";
import {
  chromeOf,
  chromePinned,
  endAction,
  endRowsShown,
  endState,
  pillAfterScroll,
  quietBars,
  readerBars,
  scrollBars,
  showBars,
  type ReaderBars,
} from "@/sikstack/reader/model";
import { ReaderEnd } from "@/sikstack/reader/reader-end";
import { ReaderFoot } from "@/sikstack/reader/reader-foot";
import {
  ChapterReader,
  type ChapterReaderProps,
} from "@/sikstack/reader/chapter-reader";
import {
  ReaderLoading,
  ReaderMissing,
  ReaderSegment,
  type ReaderSegmentValue,
} from "@/sikstack/reader/reader-states";
import type { ReaderView } from "@/lib/reader/types";
import {
  AppRouterContext,
  type AppRouterInstance,
} from "next/dist/shared/lib/app-router-context.shared-runtime";

/** Scroll the page through `ys` (one event each) on a page that scrolls `max` px, at time `now`. */
function scrollThrough(
  start: ReaderBars,
  ys: number[],
  max = 10_000,
  now = 10_000,
): ReaderBars {
  return ys.reduce((s, y) => scrollBars(s, { y, max, now }), start);
}

describe("the bars while reading (F59): the thresholds at their boundaries", () => {
  it("stay near the top and hide on a run of 24 px down past it", () => {
    expect(scrollThrough(readerBars(0), [40, 79]).hidden).toBe(false);
    // 80 px is past "near the top" (`y < 80`), but the run must reach 24 px too
    expect(scrollThrough(readerBars(0), [60, 80]).hidden).toBe(true);
    expect(scrollThrough(readerBars(300), [323]).hidden).toBe(false); // 23 px down
    expect(scrollThrough(readerBars(300), [324]).hidden).toBe(true); // 24 px down
  });

  it("come back after a run of 48 px up, not before", () => {
    const down = scrollThrough(readerBars(0), [300, 500]);
    expect(down.hidden).toBe(true);
    expect(scrollThrough(down, [480, 453]).hidden).toBe(true); // 47 px up
    expect(scrollThrough(down, [480, 452]).hidden).toBe(false); // 48 px up
  });

  it("come back near the top (under 80 px), however little the page went up", () => {
    const down = scrollThrough(readerBars(0), [50, 110]);
    expect(down.hidden).toBe(true);
    expect(scrollThrough(down, [80]).hidden).toBe(true);
    expect(scrollThrough(down, [79]).hidden).toBe(false);
  });

  it("come back near the page's end (within 24 px): the chapter's end and its way on", () => {
    const down = scrollThrough(readerBars(0), [500, 900], 1000);
    expect(down.hidden).toBe(true);
    expect(scrollThrough(down, [975], 1000).hidden).toBe(true);
    expect(scrollThrough(down, [976], 1000).hidden).toBe(false);
  });

  it("come back on a tap on the text, and a tap never hides them", () => {
    const down = scrollThrough(readerBars(0), [300, 500]);
    expect(showBars(down).hidden).toBe(false);
    expect(showBars(readerBars(0)).hidden).toBe(false);
    // a tap while they are shown leaves them shown, and a second tap too: no toggle
    const shown = scrollThrough(readerBars(300), [310]);
    expect(shown.hidden).toBe(false);
    expect(showBars(showBars(shown)).hidden).toBe(false);
  });

  it("stay as they are while a sheet is open", () => {
    const s = scrollBars(readerBars(300), {
      y: 600,
      max: 10_000,
      now: 10_000,
      sheetOpen: true,
    });
    expect(s.hidden).toBe(false);
    expect(s.last).toBe(600);
  });
});

/** `n` steps of `step` px each (a slow read: 1 to 4 px a frame), from `y`. */
function steps(y: number, step: number, n: number): number[] {
  return Array.from({ length: n }, (_, i) => y + step * (i + 1));
}

describe("the bars hold steady under a real hand (hysteresis)", () => {
  it("hide on a slow read: 1 to 4 px steps add up to the run", () => {
    // the old rule needed one event of more than 4 px, so a slow read never hid them
    for (const step of [1, 2, 3, 4]) {
      const n = Math.ceil(24 / step);
      expect(
        scrollThrough(readerBars(400), steps(400, step, n - 1)).hidden,
        `${step} px`,
      ).toBe(false);
      expect(
        scrollThrough(readerBars(400), steps(400, step, n)).hidden,
        `${step} px`,
      ).toBe(true);
    }
  });

  it("never flicker on jitter: small moves back and forth cancel out", () => {
    const jitter = Array.from(
      { length: 200 },
      (_, i) => 1_000 + (i % 2 ? 6 : -6),
    );
    expect(scrollThrough(readerBars(1_000), jitter).hidden).toBe(false);
    const down = scrollThrough(readerBars(0), [300, 1_000]);
    expect(scrollThrough(down, jitter).hidden).toBe(true);
  });

  it("start a new run on a change of direction", () => {
    const down = scrollThrough(readerBars(0), [300, 1_000]);
    // 40 px up, 20 px down, 40 px up: no 48 px run up, so they stay hidden
    expect(scrollThrough(down, [960, 980, 940]).hidden).toBe(true);
    // shown again by 48 px up, then 20 px down: not yet hidden; 24 px: hidden
    const up = scrollThrough(down, [952]);
    expect(up.hidden).toBe(false);
    expect(scrollThrough(up, [972]).hidden).toBe(false);
    expect(scrollThrough(up, [976]).hidden).toBe(true);
  });

  it("ignore iOS rubber-banding past either end", () => {
    // pulled past the top: the bars are shown, and the bounce back is no run
    const top = scrollThrough(readerBars(0), [-30, -60, -20, 0, 40]);
    expect(top.hidden).toBe(false);
    expect(top.last).toBe(40);
    // pulled past the end and bounced back: shown at the end, still shown just after it
    const end = scrollThrough(
      readerBars(0),
      [500, 900, 1_000, 1_040, 1_000, 990],
      1_000,
    );
    expect(end.hidden).toBe(false);
    expect(end.last).toBe(990);
  });

  it("start a fresh run after the reader's own move or a sheet", () => {
    const quiet = quietBars(readerBars(300), 1_000, 450);
    const landed = scrollBars(quiet, { y: 5_000, max: 10_000, now: 1_100 });
    expect(landed).toMatchObject({ hidden: false, last: 5_000, run: 0 });
    const sheet = scrollBars(landed, {
      y: 5_200,
      max: 10_000,
      now: 9_000,
      sheetOpen: true,
    });
    expect(sheet).toMatchObject({ hidden: false, last: 5_200, run: 0 });
  });
});

describe("the bars and the focus (no control off screen, no stuck bars)", () => {
  const max = 10_000;
  const now = 10_000;
  /** A slow read down of `px` from `y`, 3 px a step, with the chrome pinned or not. */
  const read = (state: ReaderBars, y: number, px: number, pinned: boolean) =>
    steps(y, 3, Math.ceil(px / 3)).reduce(
      (s, at) => scrollBars(s, { y: at, max, now, pinned }),
      state,
    );

  it("pin the bars only for the keyboard's focus", () => {
    expect(chromePinned({ focusInChrome: true, lastInput: "keyboard" })).toBe(
      true,
    );
    expect(chromePinned({ focusInChrome: true, lastInput: "pointer" })).toBe(
      false,
    );
    expect(chromePinned({ focusInChrome: false, lastInput: "keyboard" })).toBe(
      false,
    );
    expect(chromePinned({ focusInChrome: false, lastInput: "pointer" })).toBe(
      false,
    );
  });

  it("still hide after a click on a control: Next, EN or KO, Notes or Display keeps the focus, not the bars", () => {
    // a click leaves its control focused; the last input is the pointer, so nothing pins
    const pinned = chromePinned({ focusInChrome: true, lastInput: "pointer" });
    const after = read(readerBars(600), 600, 30, pinned);
    expect(after.hidden).toBe(true);
  });

  it("stay while the keyboard's focus is in a bar, and hide on the next read once it leaves", () => {
    const pinned = chromePinned({ focusInChrome: true, lastInput: "keyboard" });
    const held = read(readerBars(600), 600, 300, pinned);
    expect(held).toMatchObject({ hidden: false, run: 0 });
    // the keyboard's focus coming into hidden bars brings them back
    const hidden = read(readerBars(600), 600, 30, false);
    expect(hidden.hidden).toBe(true);
    expect(
      scrollBars(hidden, { y: hidden.last + 3, max, now, pinned }).hidden,
    ).toBe(false);
    // Tab back into the text: the next 24 px of reading hides them again
    expect(read(held, held.last, 21, false).hidden).toBe(false);
    expect(read(held, held.last, 24, false).hidden).toBe(true);
  });

  it("behave as before once a sheet closes: a read down hides them", () => {
    let s = readerBars(600);
    // Display opened from the shown bar; the page moves under the sheet
    s = scrollBars(s, { y: 640, max, now, sheetOpen: true });
    s = scrollBars(s, { y: 700, max, now, sheetOpen: true });
    expect(s).toMatchObject({ hidden: false, run: 0 });
    // closed with a click (the focus back on Display, a pointer's): a slow read down hides them
    const pinned = chromePinned({ focusInChrome: true, lastInput: "pointer" });
    expect(read(s, s.last, 24, pinned).hidden).toBe(true);
  });
});

describe("the progress line stays while the bars hide (F59, F100)", () => {
  it("gives the bar its line whether the bars are shown or hidden", () => {
    expect(chromeOf({ hidden: true, pct: 42, pill: false }).bar).toEqual({
      hidden: true,
      progress: 42,
    });
    expect(chromeOf({ hidden: false, pct: 42, pill: false }).bar).toEqual({
      hidden: false,
      progress: 42,
    });
  });

  it("draws the line in a hidden bar (the bar's last 2 px, at the window's top)", () => {
    const html = renderToStaticMarkup(
      createElement(Bar, {
        back: "The platform handbook",
        tools: ["notes", "display"],
        ...chromeOf({ hidden: true, pct: 42, pill: false }).bar,
      }),
    );
    expect(html).toMatch(/class="bar-wrap is-sticky is-hidden"/);
    expect(html).toContain(
      '<div class="bar-line" aria-hidden="true"><i style="width:42%">',
    );
    // hidden, its controls stay in the Tab order (the keyboard's focus brings the bars back): no separate
    // Show reading controls button, nothing inert, nothing aria-hidden but the line
    expect(html).not.toContain("Show reading controls");
    expect(html).not.toMatch(/\sinert\b/);
    expect(html).toContain(">Notes</button>");
  });
});

describe("a kept place opens there, with the pill and both bars shown (F64, F100)", () => {
  // `useReading` lands the page at the kept block, else the kept fraction, and says so (`quiet`)
  it("keeps both bars shown while the page lands, and hides them on the reader's first scroll down", () => {
    const start = quietBars(readerBars(0), 1_000, 450);
    const landed = scrollBars(start, { y: 6_800, max: 10_000, now: 1_050 });
    expect(landed.hidden).toBe(false);
    expect(landed.last).toBe(6_800);
    // a late font moves the lines; the landing runs again, still the page's own move
    const again = scrollBars(quietBars(landed, 1_300, 450), {
      y: 6_820,
      max: 10_000,
      now: 1_320,
    });
    expect(again.hidden).toBe(false);
    // the reader's first scroll down hides them
    expect(
      scrollBars(again, { y: 6_900, max: 10_000, now: 3_000 }).hidden,
    ).toBe(true);
  });

  it("keeps the pill through the landing and an event that moved nothing; the first scroll drops it", () => {
    expect(
      pillAfterScroll(true, { moved: true, now: 1_050, quietUntil: 1_450 }),
    ).toBe(true);
    expect(
      pillAfterScroll(true, { moved: false, now: 5_000, quietUntil: 1_450 }),
    ).toBe(true);
    expect(
      pillAfterScroll(true, { moved: true, now: 5_000, quietUntil: 1_450 }),
    ).toBe(false);
  });

  it("shows the kept figure in the line and the foot, the pill over a shown foot bar", () => {
    const c = chromeOf({ hidden: false, pct: 68, pill: true });
    expect(c.bar.progress).toBe(68);
    expect(c.foot).toEqual({ hidden: false, pill: true, pct: 68 });
    const html = renderToStaticMarkup(
      createElement(ReaderFoot, {
        n: 6,
        total: 14,
        prev: "The search index",
        next: "Sessions and sign-in",
        ...c.foot,
      }),
    );
    expect(html).toMatch(/^<div class="reader-foot">/);
    expect(html).toContain(
      '<div class="pill" role="status"><span>Picked up where you left off</span><button type="button" class="link-row">From the top</button></div>',
    );
    expect(html).toContain("Chapter 6 of 14, " + FIGURE_SPACE + "68%");
  });
});

describe("the foot's percentage keeps one width from 0 to 100 (F94, FG12)", () => {
  it("pads the figure to three with figure spaces, set right", () => {
    const widths = new Set<number>();
    for (let pct = 0; pct <= 100; pct++) {
      const where = READER_FRAME.foot.where(6, 14, pct);
      widths.add(where.length);
      expect(where.endsWith(`${pct}%`)).toBe(true);
      expect(where.startsWith("Chapter 6 of 14, ")).toBe(true);
    }
    expect([...widths]).toEqual(["Chapter 6 of 14, 100%".length]);
    expect(READER_FRAME.foot.where(6, 14, 0)).toBe(
      `Chapter 6 of 14, ${FIGURE_SPACE}${FIGURE_SPACE}0%`,
    );
  });

  it("says the figure without its spaces, and sets it in the tabular slot", () => {
    const html = renderToStaticMarkup(
      createElement(ReaderFoot, { n: 6, total: 14, pct: 7, next: "x" }),
    );
    expect(html).toContain('aria-label="Contents. Chapter 6 of 14, 7%"');
    expect(html).toContain(
      `<span class="foot-where">Chapter 6 of 14, ${FIGURE_SPACE}${FIGURE_SPACE}7%</span>`,
    );
  });
});

/** The element tree's nodes, depth first. */
function nodes(node: ReactNode): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap(nodes);
  if (!isValidElement(node)) return [];
  const props = node.props as { children?: ReactNode };
  return [node, ...nodes(props.children)];
}

/** The end's status button: its click, as `ReaderEnd` wires it. */
function pressStatus(state: Parameters<typeof endAction>[0]) {
  const calls: string[] = [];
  const tree = ReaderEnd({
    kind: "chapter",
    state,
    onFinish: () => calls.push("finish"),
    onUnread: () => calls.push("unread"),
    onAsk: () => calls.push("ask"),
  });
  const button = nodes(tree).find(
    (n) =>
      n.type === "button" &&
      nodes((n.props as { children?: ReactNode }).children).some(
        (c) => (c.props as { className?: string }).className === "swap",
      ),
  );
  (button!.props as { onClick: () => void }).onClick();
  return calls;
}

describe("the end's button (F64): one button, the right write", () => {
  it("is Mark as unread on a finished chapter, else Mark as finished; a visitor's offers Sign in to save", () => {
    expect(pressStatus("not-yet")).toEqual(["finish"]);
    expect(pressStatus("unread")).toEqual(["finish"]);
    expect(pressStatus("finished")).toEqual(["unread"]);
    expect(pressStatus("updated")).toEqual(["unread"]);
    expect(pressStatus("visitor")).toEqual(["ask"]);
  });

  it("reads each state's line, and swaps the label in place", () => {
    const html = (state: Parameters<typeof endAction>[0]) =>
      renderToStaticMarkup(
        createElement(ReaderEnd, { kind: "chapter", state }),
      );
    expect(html("not-yet")).toContain(
      "<strong>Not finished yet.</strong> Reading to here marks this chapter finished.",
    );
    expect(html("finished")).toContain(
      '<strong>Finished.</strong> Saved to your progress.</p><button type="button" class="btn" data-swap="true">',
    );
    expect(html("updated")).toContain(
      "You finished an earlier version. This chapter has changed since.",
    );
    expect(html("unread")).toContain(
      '<strong>Not finished.</strong> Marked as unread.</p><button type="button" class="btn" data-swap="false">',
    );
    expect(html("visitor")).toContain(
      "<strong>Not saved.</strong> Signed-out reading isn’t saved.",
    );
  });

  it("maps the reader's memory to the end's state", () => {
    expect(endState({ member: false, saves: false, state: "started" })).toBe(
      "visitor",
    );
    expect(endState({ member: true, saves: false, state: "started" })).toBe(
      null,
    );
    expect(endState({ member: true, saves: true, state: "started" })).toBe(
      "not-yet",
    );
    expect(endState({ member: true, saves: true, state: "updated" })).toBe(
      "updated",
    );
    expect(endRowsShown({ total: 1, finished: true, last: true })).toBe(false);
    expect(endRowsShown({ total: 14, finished: false, last: false })).toBe(
      false,
    );
    expect(endRowsShown({ total: 14, finished: true, last: false })).toBe(true);
    expect(endRowsShown({ total: 14, finished: false, last: true })).toBe(true);
  });
});

// ---- no Ask anywhere --------------------------------------------------------------------------------

const router = {
  push: () => {},
  replace: () => {},
  refresh: () => {},
  back: () => {},
  forward: () => {},
  prefetch: () => {},
} as unknown as AppRouterInstance;

function view(over: Partial<ReaderView> = {}): ReaderView {
  const target = {
    kind: "chapter" as const,
    org: "june",
    project: "platform",
    book: "handbook",
    chapter: "c6",
  };
  const row = (n: number) => ({
    key: `c${n}`,
    n,
    title: `Chapter title ${n}`,
    lang: "en",
    format: "native" as const,
    href: `/@june/platform/books/handbook/c${n}`,
    current: n === 6,
  });
  return {
    kind: "chapter",
    member: true,
    title: "How capture deduplicates feedback",
    lang: "en",
    langs: [
      { lang: "en", label: "English" },
      { lang: "ko", label: "한국어" },
    ],
    version: 3,
    newest: 3,
    summary: "A lede.",
    date: "2026-11-02",
    project: "platform",
    staleSource: null,
    target,
    write: { org: "june", project: "platform", doc: "2026-11-02-c6" },
    progress: {
      state: "started",
      finishedVersion: null,
      maxFraction: 0.68,
      resume: { block: null, fraction: 0.68 },
    },
    versions: {
      ok: true,
      label: "English",
      rows: [
        { n: 3, date: "2026-11-02", from: null },
        { n: 2, date: "2026-10-01", from: null },
      ],
    },
    book: {
      title: "The platform handbook",
      backHref: "/@june/platform/books/handbook",
      n: 6,
      total: 14,
      prev: { title: "The search index", lang: "en", href: row(5).href, n: 5 },
      next: {
        title: "Sessions and sign-in",
        lang: "en",
        href: row(7).href,
        n: 7,
        summary: "Next lede.",
      },
      chapters: Array.from({ length: 14 }, (_, i) => row(i + 1)),
      finished: 5,
    },
    headings: [
      { id: "s1", level: 2, text: "One" },
      { id: "s2", level: 2, text: "Two" },
    ],
    settings: { size: 3, theme: "sepia" },
    ...over,
  };
}

const inApp = (el: ReactElement) =>
  renderToStaticMarkup(
    createElement(AppRouterContext.Provider, { value: router }, el),
  );

describe("no Ask anywhere, whatever the props (decision 3, F327)", () => {
  const cases: [string, ReaderView][] = [
    ["a member", view()],
    ["a visitor", view({ member: false, write: null, progress: null })],
    ["one language", view({ langs: [{ lang: "en", label: "English" }] })],
    ["an older version", view({ version: 2 })],
  ];
  for (const [name, v] of cases)
    it(`the chapter's frame for ${name}: Notes and Display, no Ask, no side panel`, () => {
      const html = inApp(
        createElement(
          ChapterReader,
          { view: v, notes: true } as ChapterReaderProps,
          createElement("p", null, "the text"),
        ),
      );
      expect(html).toContain(">Notes</button>");
      expect(html).toContain('<span class="bar-long">Display</span>');
      expect(html).not.toMatch(/>Ask</);
      expect(html).not.toContain("reader-side");
      expect(html).not.toContain("has-side");
    });

  it("the reader's root carries the scheme and the size; System leaves the scheme to the device", () => {
    expect(
      inApp(
        createElement(ChapterReader, { view: view() } as ChapterReaderProps),
      ),
    ).toContain('class="app bare reader" data-scheme="sepia" data-size="3"');
    const system = inApp(
      createElement(ChapterReader, {
        view: view({ settings: { size: 5, theme: "system" } }),
      } as ChapterReaderProps),
    );
    expect(system).toContain('class="app bare reader" data-size="5"');
  });

  it("Loading and Chapter not found: no Ask either", () => {
    for (const member of [true, false]) {
      const seg = (child: ReactElement) =>
        inApp(
          createElement(
            ReaderSegment,
            {
              member,
              settings: { size: 3, theme: "dark" },
            } as ReaderSegmentValue & { children: ReactNode },
            child,
          ),
        );
      const loading = seg(createElement(ReaderLoading));
      expect(loading).toContain('aria-busy="true"');
      expect(loading).toContain('<span class="sr-only">Loading…</span>');
      expect(loading).toContain('data-scheme="dark"');
      expect(loading).not.toMatch(/>Ask</);
      const missing = seg(createElement(ReaderMissing));
      expect(missing).toContain("Chapter not found");
      expect(missing).not.toMatch(/>Ask</);
    }
  });
});
