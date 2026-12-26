import { describe, expect, it } from "vitest";

import { switchInPlace } from "@/sikstack/design/review-frame";

// The layout check (`plugins/sikstack/templates/design/check.mjs`) fails a page whose states the review frame cannot
// switch in place. It tries with a copy of the frame's switch, `switchHere` in `check-run.mjs`, since the check ships
// in the plugin and runs in the page. This holds the two to one behaviour: over each page below, the frame's own
// `switchInPlace` and the check's copy arrive or not alike, press the same things in the same order, read the same
// marks, and leave the same address and history. Change one and this fails until the other follows.

type Switch = (win: Window, entry: string, key: string, limit: number) => Promise<string | null>;
const { switchHere } = (await import(
  /* @vite-ignore */ new URL("../../plugins/sikstack/templates/design/check-run.mjs", import.meta.url).href
)) as { switchHere: Switch };

const LIMIT = 90;

/** A framed page: its widget (the root, the pill its direct child, the state buttons drawn while the list is open). */
interface Page {
  widget?: "whole" | "no-pill" | "none";
  path?: string;
  search?: string;
  readyState?: string;
  /** The list is open already, its buttons drawn now or a while later. */
  open?: "drawn" | "later";
  /** The pill opens nothing. */
  dead?: boolean;
  /** What a pick does: replaces the address, pushes it, pushes by a kept `pushState`, nothing, throws, or loads. */
  pick?: "replace" | "push" | "kept-push" | "nothing" | "throw" | "load";
  /** What of the state a pick shows, when not both. */
  only?: "address" | "mark";
  delay?: number;
  closesOnPick?: boolean;
}

const KEYS = ["open", "filed", "empty"];

function framed(o: Page) {
  const log: string[] = [];
  const read = new Set<string>();
  const location = { pathname: o.path ?? "/feedback/", search: o.search ?? "" };
  const go = (url: string) => (location.search = new URL(url, "http://stub").search);
  class Hist {
    length = 2;
    pushState(_data: unknown, _unused: string, url: string) {
      this.length += 1;
      go(url);
    }
    replaceState(_data: unknown, _unused: string, url: string) {
      go(url);
    }
  }
  const history = new Hist();
  const kept = history.pushState.bind(history);
  let expanded = o.open !== undefined;
  let drawn = o.open === "drawn";
  let current = KEYS[0];
  const page = { document: null as unknown, location, history };

  const element = (name: string, attr: (a: string) => string | null, click: () => void) => ({
    tagName: "BUTTON",
    getAttribute: (a: string) => (read.add(`${name} ${a}`), attr(a)),
    click: () => (log.push(name), click()),
  });
  const pill = element(
    "pill",
    (a) => (a === "aria-expanded" ? String(expanded) : null),
    () => {
      if (!o.dead) drawn = expanded = !expanded;
    },
  );
  const buttons = KEYS.map((key) =>
    element(
      `state ${key}`,
      (a) => (a === "data-design-state" ? key : null),
      () => {
        if (o.pick === "throw") throw new Error("the widget broke");
        if (o.pick === "nothing") return;
        setTimeout(() => {
          if (o.pick === "load") return void (page.document = { readyState: "loading", querySelector: () => null });
          const url = `${location.pathname}?state=${key}`;
          if (o.only !== "mark") {
            if (o.pick === "push") history.pushState(null, "", url);
            else if (o.pick === "kept-push") kept(null, "", url);
            else history.replaceState(null, "", url);
          }
          if (o.only !== "address") current = key;
          if (o.closesOnPick) expanded = false;
        }, o.delay ?? 5);
      },
    ),
  );
  if (o.open === "later") setTimeout(() => (drawn = true), 30);
  const root = {
    tagName: "DIV",
    getAttribute: (a: string) => (read.add(`root ${a}`), a === "data-design-current" ? current : null),
    get children() {
      return o.widget === "no-pill" ? [] : [{ tagName: "SPAN", getAttribute: () => null }, pill];
    },
    querySelectorAll: (sel: string) => (read.add(`all ${sel}`), expanded && drawn && o.widget !== "no-pill" ? buttons : []),
  };
  page.document = {
    readyState: o.readyState ?? "complete",
    querySelector: (sel: string) => (read.add(sel), o.widget === "none" ? null : root),
  };
  return { win: page as unknown as Window, log, read, location, history };
}

/** One switch or several on one page, and all that is left of them. */
async function trace(o: Page, entry: string, keys: string[], go: (win: Window, key: string) => Promise<boolean>) {
  const f = framed(o);
  const arrived: boolean[] = [];
  for (const key of keys) arrived.push(await go(f.win, key));
  // A pick that lands after the limit still lands.
  await new Promise((r) => setTimeout(r, o.delay && o.delay > LIMIT ? 60 : 10));
  const { length } = f.history;
  f.history.pushState(null, "", `${entry}?state=after`);
  return {
    arrived,
    pressed: f.log,
    read: [...f.read].sort(),
    search: f.location.search,
    length,
    pushReplaces: f.history.length === length,
  };
}

const both = async (o: Page, entry = "/feedback/", keys = ["filed"]) => {
  const [frame, check] = await Promise.all([
    trace(o, entry, keys, (win, key) => switchInPlace(win, entry, key, { limit: LIMIT }).catch(() => false)),
    trace(o, entry, keys, async (win, key) => (await switchHere(win, entry, key, LIMIT)) === null),
  ]);
  return { frame, check };
};

const PAGES: [name: string, arrives: boolean[], page: Page, entry?: string, keys?: string[]][] = [
  ["a widget that replaces the address", [true], {}],
  ["one that closes its own list", [true], { closesOnPick: true }],
  ["a list already open", [true], { open: "drawn" }],
  ["a list open before its buttons are drawn", [true], { open: "later" }],
  ["every state in turn, and the first again", [true, true, true], {}, "/feedback/", ["filed", "empty", "open"]],
  ["a pick that pushes", [true, true], { pick: "push" }, "/feedback/", ["filed", "empty"]],
  ["the state on screen already", [true], { search: "?state=open" }, "/feedback/", ["open"]],
  ["the first state, not yet in the address", [true], {}, "/feedback/", ["open"]],
  ["an encoded address of a plain entry", [true], { path: "/%ED%95%9C/" }, "/한/"],
  ["an encoded entry", [true, true], { path: "/%ED%95%9C/" }, "/%ED%95%9C/", ["filed", "empty"]],
  ["an entry with an encoded space", [true], { path: "/my%20page/" }, "/my%20page/"],
  ["one with the space written plainly", [true], { path: "/my%20page/" }, "/my page/"],
  ["an entry with an encoded percent sign", [true], { path: "/100%25/" }, "/100%25/"],
  ["an entry with no slash at its end", [true], { path: "/feedback" }, "/feedback"],
  ["an address with a slash the entry lacks", [false], {}, "/feedback"],
  ["another page whose name decodes to the entry's", [false], { path: "/a%2523/" }, "/a%23/"],
  ["a push by a kept pushState", [false], { pick: "kept-push" }],
  ["no widget", [false], { widget: "none" }],
  ["a mark with no pill", [false], { widget: "no-pill" }],
  ["a mark that shows the state already", [true], { widget: "no-pill", search: "?state=open" }, "/feedback/", ["open"]],
  ["a pill that opens nothing", [false], { dead: true }],
  ["a list without the state", [false], {}, "/feedback/", ["gone"]],
  ["a pick that does nothing", [false], { pick: "nothing" }],
  ["a pick that throws", [false], { pick: "throw" }],
  ["a pick that loads the page", [false], { pick: "load" }],
  ["a pick that lands too late", [false], { pick: "push", delay: LIMIT + 40 }],
  ["a pick that moves the address alone", [false], { only: "address" }],
  ["a pick that moves the mark alone", [false], { only: "mark" }],
  ["another page than the entry", [false], { path: "/settings/" }],
  ["an entry with a query", [false], {}, "/feedback/?tab=a"],
  ["an address that does not decode", [false], { path: "/%E0%A4%A/" }, "/%E0%A4%A/"],
  ["a page still loading", [false], { readyState: "interactive" }],
];

describe("the layout check's switch is the review frame's", () => {
  it.each(PAGES)("%s", async (_name, arrives, page, entry, keys) => {
    const { frame, check } = await both(page, entry, keys);
    expect(frame.arrived).toEqual(arrives);
    expect(check).toEqual(frame);
  });

  it("the check says why, and tells a mark with nothing to press apart", async () => {
    const why = (o: Page) => switchHere(framed(o).win, "/feedback/", "filed", LIMIT);
    expect(await why({ widget: "none" })).toBe("no widget");
    expect(await why({ widget: "no-pill" })).toBe("no pill");
    expect(await why({ pick: "load" })).toBe("the page loads again");
    expect(await why({ pick: "nothing" })).toMatch(/does not arrive/);
  });
});
