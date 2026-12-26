import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { DESIGN } from "@/content/design";
import type { DesignManifestPage } from "@/sikstack/design/model";
import {
  ANCHOR_CSS_MAX,
  ANCHOR_WORDS_MAX,
  anchorWords,
  changedSteps,
  deviceFrom,
  draftPast,
  drawnBy,
  firstState,
  framePages,
  HIDE_DESIGN_STATES,
  isEarlier,
  mentions,
  nearestChange,
  NOTE_MAX,
  openFrom,
  PIN_REFUSED,
  pinPathOk,
  reach,
  refusal,
  REVIEW,
  REVIEW_NOTES,
  reviewHref,
  reviewSrc,
  standsAt,
  stateSections,
  stateTiers,
  versionHref,
  withMention,
  type ReviewBuild,
} from "@/sikstack/design/review-model";

// The review frame's rules on the design host (P121.S4): the pages it moves between, its own addresses, what it opens
// from its address, and what a click on the framed page reaches, decided from the host's read (never a file lookup).

const PAGES: DesignManifestPage[] = [
  { name: "All pages", entry: "/" },
  {
    name: "Feedback",
    route: "/feedback",
    entry: "/feedback/",
    states: [
      { key: "open", label: "Open" },
      { key: "filed", label: "Filed" },
    ],
  },
  { name: "Workspace", entry: "/projects/p1/workspace/" },
  { name: "Design", entry: "/projects/p1/design/" },
];

const BUILD: ReviewBuild = {
  title: "Build c0ffee1",
  pages: PAGES,
  round: { pages: ["/projects/p1/design/", "/feedback/"] },
  options: {
    name: "Header",
    entry: "/options/",
    directions: [{ label: "Calm", entry: "/options/?direction=a" }],
  },
  shared: false,
  viewer: { kind: "guest", name: null },
};

const HOST = "http://quiet-harbor-4k7m2x.sikstackpage.localhost:3061";

describe("the frame's pages", () => {
  it("are the round's in review order, else every page in manifest order", () => {
    const round = framePages({ pages: BUILD.pages, round: BUILD.round ?? undefined });
    expect(round.round).toBe(true);
    expect(round.pages.map((p) => p.entry)).toEqual(["/projects/p1/design/", "/feedback/"]);
    const all = framePages({ pages: BUILD.pages });
    expect(all.round).toBe(false);
    expect(all.pages.map((p) => p.entry)).toEqual(PAGES.map((p) => p.entry));
  });
});

describe("the frame's addresses", () => {
  it("writes its own address as the host's frame_href does, and the framed page's with its state", () => {
    expect(reviewHref("/feedback/", null)).toBe("/_review/?page=%2Ffeedback%2F");
    expect(reviewHref("/feedback/", "filed")).toBe("/_review/?page=%2Ffeedback%2F&state=filed");
    expect(reviewHref("/a b/", "x&y")).toBe("/_review/?page=%2Fa%20b%2F&state=x%26y");
    expect(reviewHref("/feedback/", "filed", "desktop")).toBe(reviewHref("/feedback/", "filed"));
    expect(reviewHref("/feedback/", "filed", "phone")).toBe("/_review/?page=%2Ffeedback%2F&state=filed&width=phone");
    expect(reviewHref("/feedback/", null, "tablet")).toBe("/_review/?page=%2Ffeedback%2F&width=tablet");
    expect(reviewSrc("/feedback/", null)).toBe("/feedback/");
    expect(reviewSrc("/feedback/", "filed")).toBe("/feedback/?state=filed");
    expect(reviewSrc("/x/?a=1", "b c")).toBe("/x/?a=1&state=b%20c");
  });

  // What a browser's `location` says after it loads `src`, or after the page's widget writes its own address.
  const at = (url: string) => new URL(url, HOST);

  it.each([
    ["/my%20page/", "/my%20page/"],
    ["/my page/", "/my%20page/"],
    ["/100%25/", "/100%25/"],
    ["/%ED%95%9C%EA%B8%80/", "/%ED%95%9C%EA%B8%80/"],
    ["/한글/", "/%ED%95%9C%EA%B8%80/"],
    ["/feedback/", "/feedback/"],
    ["/feedback", "/feedback"],
  ])("knows the page %s where the browser is at %s, in each state", (entry, path) => {
    expect(at(entry).pathname).toBe(path);
    expect(standsAt(at(entry), reviewSrc(entry, null))).toBe(true);
    for (const state of ["filed", "in progress", "it's", "가 나"]) {
      const src = reviewSrc(entry, state);
      expect(standsAt(at(src), src)).toBe(true);
      // A widget that writes its address by `URLSearchParams`: a space is "+".
      expect(standsAt(at(`${path}?${new URLSearchParams({ state })}`), src)).toBe(true);
      expect(standsAt(at(entry), src)).toBe(false);
    }
  });

  it("tells another address apart: a path, a slash, a state, a query more, a path that does not decode", () => {
    expect(standsAt(at("/feedback/"), "/settings/")).toBe(false);
    expect(standsAt(at("/feedback"), "/feedback/")).toBe(false);
    expect(standsAt(at("/a%2523/"), "/a%23/")).toBe(false);
    expect(standsAt(at("/feedback/?state=open"), "/feedback/?state=filed")).toBe(false);
    expect(standsAt(at("/feedback/?state=open&tab=a"), "/feedback/?state=open")).toBe(false);
    expect(standsAt(at("/%E0%A4%A/"), "/%E0%A4%A/")).toBe(false);
  });

  it("opens the page its address names, two that decode apart kept apart", () => {
    const pages = ["/a%23/", "/a%2523/", "/my%20page/"].map((entry) => ({ name: entry, entry }));
    for (const { entry } of pages)
      expect(openFrom(pages, at(reviewHref(entry, null)).searchParams)).toEqual({ entry, state: null });
    expect(reach("/my page/", `${HOST}/a%23/`, { entry: "/a%23/", state: null }, pages, () => false)).toEqual({
      kind: "page",
      entry: "/my%20page/",
      state: null,
    });
  });

  it("reads the width its address names, else the window's own", () => {
    const at = (q: string) => deviceFrom(new URLSearchParams(q));
    expect(at("page=%2F&width=tablet")).toBe("tablet");
    expect(at("page=%2F&width=phone")).toBe("phone");
    for (const q of ["page=%2F", "width=", "width=desktop", "width=900", "width=Phone", "width=toString"])
      expect(at(q)).toBe("desktop");
  });

  it("opens the page and state its address names, else the first page and the page's first state", () => {
    const pages = framePages({ pages: BUILD.pages, round: BUILD.round ?? undefined }).pages;
    const at = (q: string) => openFrom(pages, new URLSearchParams(q));
    expect(at("page=%2Ffeedback%2F&state=filed")).toEqual({ entry: "/feedback/", state: "filed" });
    expect(at("page=/feedback")).toEqual({ entry: "/feedback/", state: "open" }); // no slash at the end: the same page
    expect(at("page=%2Ffeedback%2F&state=nope")).toEqual({ entry: "/feedback/", state: "open" });
    expect(at("")).toEqual({ entry: "/projects/p1/design/", state: null });
    expect(at("page=%2F")).toEqual({ entry: "/projects/p1/design/", state: null }); // outside the round: the first
    expect(openFrom([], new URLSearchParams(""))).toBeNull();
  });

  it("hides the design's own state widget by its hook", () => {
    expect(HIDE_DESIGN_STATES).toBe("[data-design-states]{display:none!important}");
  });
});

describe("a round's states", () => {
  const STATES = ["a", "b", "c", "d"].map((key) => ({ key, label: key.toUpperCase() }));
  const PAGE: DesignManifestPage = { name: "Many", entry: "/many/", states: STATES };
  const keys = (got: { key: string }[]) => got.map((s) => s.key);

  it("splits a page's states: the round's in its order, then the page's others in the page's order", () => {
    const got = stateSections(STATES, ["c", "a"])!;
    expect(keys(got.round)).toEqual(["c", "a"]);
    expect(keys(got.rest)).toEqual(["b", "d"]);
  });

  it("drops a repeat and a key the page lacks", () => {
    const got = stateSections(STATES, ["c", "zz", "c", "a"])!;
    expect(keys(got.round)).toEqual(["c", "a"]);
    expect(keys(got.rest)).toEqual(["b", "d"]);
  });

  it("is one list (null) when the round names none of the page's states, or nothing", () => {
    expect(stateSections(STATES, ["zz"])).toBeNull();
    expect(stateSections(STATES, [])).toBeNull();
    expect(stateSections(STATES, null)).toBeNull();
    expect(stateSections(STATES, undefined)).toBeNull();
  });

  it("opens a page on the first state the round names of it, else on its own first", () => {
    expect(firstState(PAGE, { "/many/": ["c", "a"] })).toBe("c");
    expect(firstState(PAGE, { "/many/": ["zz", "b"] })).toBe("b");
    expect(firstState(PAGE, { "/many/": ["zz"] })).toBe("a");
    expect(firstState(PAGE, { "/other/": ["c"] })).toBe("a");
    expect(firstState(PAGE, null)).toBe("a");
    expect(firstState({ name: "Plain", entry: "/plain/" }, { "/plain/": ["a"] })).toBeNull();
  });

  it("opens from an address on the round's first named state when the address names none the page has", () => {
    const named = { "/many/": ["c", "a"] };
    const at = (q: string) => openFrom([PAGE], new URLSearchParams(q), named);
    expect(at("page=%2Fmany%2F")).toEqual({ entry: "/many/", state: "c" });
    expect(at("page=%2Fmany%2F&state=nope")).toEqual({ entry: "/many/", state: "c" });
    expect(at("page=%2Fmany%2F&state=b")).toEqual({ entry: "/many/", state: "b" });
    expect(openFrom([PAGE], new URLSearchParams(""))).toEqual({ entry: "/many/", state: "a" });
  });

  it("follows a link to a round's page on its first named state when the link names none", () => {
    const pages = [{ name: "Home", entry: "/", states: [] }, PAGE];
    const from = `${HOST}/`;
    const go = (href: string, named?: Record<string, string[]>) =>
      reach(href, from, { entry: "/", state: null }, pages, () => false, named);
    expect(go("/many/", { "/many/": ["c", "a"] })).toEqual({ kind: "page", entry: "/many/", state: "c" });
    expect(go("/many/?state=d", { "/many/": ["c", "a"] })).toEqual({ kind: "page", entry: "/many/", state: "d" });
    expect(go("/many/")).toEqual({ kind: "page", entry: "/many/", state: "a" });
  });
});

describe("a click on the framed page", () => {
  const pages = framePages({ pages: BUILD.pages, round: BUILD.round ?? undefined }).pages;
  const drawn = drawnBy(BUILD);
  const open = { entry: "/feedback/", state: "open" };
  const from = `${HOST}/feedback/?state=open`;
  const go = (href: string) => reach(href, from, open, pages, drawn);

  it("follows a link to one of the frame's pages, in the state it names or the page's first", () => {
    expect(go("/projects/p1/design/")).toEqual({ kind: "page", entry: "/projects/p1/design/", state: null });
    expect(go("/feedback/?state=filed")).toEqual({ kind: "page", entry: "/feedback/", state: "filed" });
    expect(go("/feedback/?state=open")).toEqual({ kind: "own" });
    expect(go("#top")).toEqual({ kind: "own" });
  });

  it("says a page outside the round is not in this round, from the read alone", () => {
    expect(go("/projects/p1/workspace/")).toEqual({ kind: "round", where: "/projects/p1/workspace" });
    expect(go("/")).toEqual({ kind: "round", where: "/" });
    expect(go("/options/?direction=a")).toEqual({ kind: "round", where: "/options" });
  });

  it("says a page the read does not name is not in this design, whatever the host would answer for it", () => {
    // Platform's own build answers /library/ with a stub page of its own (200); the frame never asks the host.
    expect(go("/library/")).toEqual({ kind: "lacks", where: "/library" });
    expect(go("/projects/p1/settings")).toEqual({ kind: "lacks", where: "/projects/p1/settings" });
  });

  it("says another host is outside the design", () => {
    expect(go("https://github.com/sikstack/sikstack")).toEqual({ kind: "out", where: "github.com/sikstack/sikstack" });
    expect(go("http://sikstack.localhost:3030/")).toEqual({ kind: "out", where: "sikstack.localhost:3030" });
  });

  it("has one word for each kind, the frame's own", () => {
    expect([REVIEW.away.lacks, REVIEW.away.round, REVIEW.away.out]).toEqual([
      "Not in this design",
      "Not in this round",
      "Outside the design",
    ]);
    expect(REVIEW).toBe(DESIGN.review);
  });
});

describe("the production-exclusion check's marks", () => {
  const script = readFileSync(path.join(__dirname, "../design/scripts/check-production.mjs"), "utf8");
  const marks = JSON.parse(script.match(/const MARKS = (\[[^\]]*\]);/)![1]) as string[];
  // The stub's title, as the design folder declares it (read, not imported: the folder's modules are not web's).
  const away = readFileSync(path.join(__dirname, "../design/lib/mark.ts"), "utf8");
  const AWAY_TITLE = JSON.parse(away.match(/export const AWAY_TITLE = ("[^"]*");/)![1]) as string;

  it("counts the design's stub title as a mark, and never the frame's words, which production holds", () => {
    expect(marks).toContain(AWAY_TITLE);
    for (const word of [REVIEW.away.lacks, REVIEW.away.round, REVIEW.away.out]) {
      expect(marks.some((m) => m.includes(word) || word.includes(m))).toBe(false);
    }
  });
});

describe("the notes on the design host (P121.S5)", () => {
  it("keeps an element's opening words, folded and cut, as a pin's anchor does", () => {
    expect(anchorWords("  Feedback\n  item\t one  ")).toBe("Feedback item one");
    expect(anchorWords("x".repeat(200))).toHaveLength(ANCHOR_WORDS_MAX);
    expect(anchorWords("   ")).toBeUndefined();
    expect(anchorWords(null)).toBeUndefined();
  });

  it("folds every character the host refuses in a pin's words, so any element can be pinned", () => {
    // `server/design/notes.py`: `BREAK` (every `str.splitlines` boundary) and `_CONTROL`. JS `\s` misses NEL,
    // FS/GS/RS and the controls; the host refuses each with a 422 the reviewer can do nothing about.
    const refused = /[\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029\x00-\x08\x0e-\x1f\x7f]/;
    expect(anchorWords("Price\u0085 list\n  today")).toBe("Price list today");
    for (let c = 0; c < 0xa0; c += 1) {
      const ch = String.fromCharCode(c);
      const words = anchorWords(`Head${ch}line`);
      expect(words === undefined || !refused.test(words), `U+${c.toString(16).padStart(4, "0")}`).toBe(true);
    }
    for (const ch of ["\u2028", "\u2029", "\u001c", "\u001d", "\u001e", "\u0007"]) {
      expect(anchorWords(`Head${ch}line`)).toBe("Head line");
    }
    // What the host takes stays as it is: Korean, emoji, a ZWJ family (the frame folds tab and NBSP to a space).
    expect(anchorWords("디자인 검토 화면")).toBe("디자인 검토 화면");
    expect(anchorWords("Team 👩\u200d👩\u200d👧 🚀")).toBe("Team 👩\u200d👩\u200d👧 🚀");
    expect(anchorWords("Price\tlist\u00a0now")).toBe("Price list now");
    // The cut never splits a character in two (a lone surrogate is no text the host can keep).
    const cut = anchorWords(`${"x".repeat(ANCHOR_WORDS_MAX - 1)}😀😀`) ?? "";
    expect(cut).toBe(`${"x".repeat(ANCHOR_WORDS_MAX - 1)}😀`);
    expect(Array.from(cut)).toHaveLength(ANCHOR_WORDS_MAX);
  });

  it("moves a draft's pins past sent pins a reread brought under the same numbers, and its @N with them (F7)", () => {
    const at = (n: number, css: string) => ({ n, entry: "/feedback/", state: null, anchor: { css } });
    const drafts = [at(3, "mine > a"), at(4, "mine > b")];
    // Nothing collides: the draft stays as written.
    expect(draftPast("@3 and @4", drafts, [at(1, "x"), at(2, "y")])).toBeNull();
    // Another reviewer sent pins 3 and 4 first: the draft's become 5 and 6, in the text too; @1 (a sent pin) stays.
    const moved = draftPast("@3 like @1, @4 and @04 @34", drafts, [at(1, "x"), at(3, "theirs"), at(4, "theirs")]);
    expect(moved?.text).toBe("@5 like @1, @6 and @6 @34");
    expect(moved?.pins.map((p) => [p.n, p.anchor.css])).toEqual([
      [5, "mine > a"],
      [6, "mine > b"],
    ]);
  });

  // P121-q5.F9 (finding 12, C04): the caret moves with the text the move rewrote, so the next pin's mention never
  // lands inside a moved one and a draft pin never turns into another reviewer's.
  describe("maps the note's caret through the move (F9)", () => {
    const at = (n: number, css: string) => ({ n, entry: "/feedback/", state: null, anchor: { css } });
    const sentTo9 = Array.from({ length: 9 }, (_v, i) => at(i + 1, `theirs > ${i + 1}`));

    it("a one-digit mention becoming two: before, inside and after it, and further on", () => {
      const moved = draftPast("@9 too big", [at(9, "mine")], sentTo9);
      expect(moved?.text).toBe("@10 too big");
      expect(moved?.pins.map((p) => p.n)).toEqual([10]);
      // Before the mention stays before it; inside goes to its end; after stays after; later text moves by one.
      expect([0, 1, 2, 3, 6, 10].map((c) => moved?.caret(c))).toEqual([0, 3, 3, 4, 7, 11]);
      for (const c of [0, 1, 2, 10]) {
        const put = withMention(moved?.text ?? "", moved?.caret(c) ?? 0, 11);
        // Both draft pins stay named, and nothing names a sent pin.
        expect(mentions(put.text).sort((a, b) => a - b), `caret ${c}: ${put.text}`).toEqual([10, 11]);
      }
      expect(withMention(moved?.text ?? "", moved?.caret(2) ?? 0, 11).text).toBe("@10 @11 too big");
    });

    it("two mentions renumbered at once, each as a whole token, the caret past both moved by both", () => {
      const sent = [...sentTo9, at(10, "theirs > 10"), at(11, "theirs > 11"), at(12, "theirs > 12")];
      const text = "@9 a @10 b @90 and @9";
      const moved = draftPast(text, [at(9, "mine > a"), at(10, "mine > b")], sent);
      // 9 -> 13 and 10 -> 14; @90 (no pin of the draft) is a token of its own and stays.
      expect(moved?.text).toBe("@13 a @14 b @90 and @13");
      // Caret: inside @10 goes to the end of @14; after `b` moves by the first mention's growth; the end by both.
      expect(moved?.caret(text.indexOf("@10") + 1)).toBe("@13 a @14".length);
      expect(moved?.caret(text.indexOf(" b") + 2)).toBe("@13 a @14 b".length);
      expect(moved?.caret(text.length)).toBe(moved?.text.length);
      const put = withMention(moved?.text ?? "", moved?.caret(text.indexOf("@10") + 2) ?? 0, 15);
      expect(put.text).toBe("@13 a @14 @15 b @90 and @13");
    });

    it("must stay: a move with no digit gained keeps the caret's offsets; no move is no rewrite", () => {
      const moved = draftPast("@3 and @4", [at(3, "a"), at(4, "b")], [at(1, "x"), at(3, "t"), at(4, "t")]);
      expect(moved?.text).toBe("@5 and @6");
      expect([0, 1, 2, 5, 9].map((c) => moved?.caret(c))).toEqual([0, 2, 2, 5, 9]);
      expect(draftPast("@3 and @4", [at(3, "a"), at(4, "b")], [at(1, "x")])).toBeNull();
    });
  });

  // P121-q5.F9 (finding 12, C03): a pin travels with its note, so the frame refuses at the click an element whose path
  // the host would refuse, never the whole note at Send.
  it("takes a pin's CSS path the host takes, and refuses the rest (F9)", () => {
    const deep = `body > ${"div > ".repeat(170)}p`;
    expect(deep.length).toBeGreaterThan(ANCHOR_CSS_MAX);
    expect(pinPathOk(deep)).toBe(false);
    expect(pinPathOk("body > main > h1")).toBe(true);
    expect(pinPathOk("x".repeat(ANCHOR_CSS_MAX))).toBe(true);
    expect(pinPathOk("x".repeat(ANCHOR_CSS_MAX + 1))).toBe(false);
    // Counted in characters, as the host's `len` counts them: a pair is one.
    expect(pinPathOk(`${"x".repeat(ANCHOR_CSS_MAX - 1)}😀`)).toBe(true);
    for (const bad of ["", "   ", "main\n> p", "main\r> p", "main\u2028p", "main\u0085p", "main\u0001p", "main\ud800p"]) {
      expect(pinPathOk(bad), JSON.stringify(bad)).toBe(false);
    }
    expect(pinPathOk("main\t> p")).toBe(true);
    expect(PIN_REFUSED).toMatch(/pin/i);
  });

  it("drops half a character the page's own text holds (a script's cut inside an emoji), so the pin is sent (F7)", () => {
    const cut = "Team 👩".slice(0, 6);
    expect(cut).toHaveLength(6);
    expect(anchorWords(`${cut}…`)).toBe("Team …");
    expect(anchorWords("\udc00 tail")).toBe("tail");
    expect(anchorWords("\ud83d")).toBeUndefined();
    // A whole pair stays the character; JSON then carries no lone escape the host would refuse.
    expect(anchorWords("ok 😀")).toBe("ok 😀");
    for (const words of [anchorWords(`${cut}…`), anchorWords("a\ud800b\udfffc")]) {
      expect(JSON.stringify(words)).not.toMatch(/\\ud[89a-f]/i);
    }
  });

  it("shows the host's own line for a refused write, else the frame's words", async () => {
    const json = new Response(JSON.stringify({ detail: "A note is at most 2,000 characters; this one is 2,001." }), {
      status: 422,
      headers: { "Content-Type": "application/json" },
    });
    expect(await refusal(json, "fallback")).toBe("A note is at most 2,000 characters; this one is 2,001.");
    expect(await refusal(new Response("<p>refused</p>", { status: 403 }), "fallback")).toBe("fallback");
    expect(await refusal(new Response(JSON.stringify({ detail: 3 }), { status: 429 }), "fallback")).toBe("fallback");
  });

  it("reads an @N as the host does: ASCII digits, each number once, in order", () => {
    expect(mentions("@12 and @3, @12 again, @٣ not")).toEqual([12, 3]);
    expect(REVIEW_NOTES).toBe("/_review/api/notes");
    expect(NOTE_MAX).toBe(2000);
  });
});

describe("versions on the design host (P121.S6)", () => {
  const v = (n: number, frame: string | null) => ({ n, build: `b${n}`, at: "2026-12-09T00:00:00.000Z", notes: 0, frame });
  const open = { entry: "/feedback/", state: "filed" };

  it("goes to another version by the host's step route, keeping the page and state; this one by its own address", () => {
    expect(versionHref(v(1, "/_review/api/version?build=b1"), open)).toBe(
      "/_review/api/version?build=b1&page=%2Ffeedback%2F&state=filed",
    );
    expect(versionHref(v(1, "/_review/api/version?build=b1"), { entry: "/a b/", state: null })).toBe(
      "/_review/api/version?build=b1&page=%2Fa%20b%2F",
    );
    expect(versionHref(v(2, "/_review/"), open)).toBe(reviewHref("/feedback/", "filed"));
    expect(versionHref(v(3, null), open)).toBeNull();
  });

  it("keeps the width in use on every version it can open", () => {
    expect(versionHref(v(1, "/_review/api/version?build=b1"), open, "phone")).toBe(
      "/_review/api/version?build=b1&page=%2Ffeedback%2F&state=filed&width=phone",
    );
    expect(versionHref(v(2, "/_review/"), open, "tablet")).toBe(reviewHref("/feedback/", "filed", "tablet"));
    expect(versionHref(v(3, null), open, "phone")).toBeNull();
  });

  it("calls a build earlier only when a newer version of its design exists", () => {
    expect(isEarlier({ versions: null })).toBe(false);
    expect(isEarlier({})).toBe(false);
    expect(isEarlier({ versions: { open: 1, list: [v(1, "/_review/")] } })).toBe(false);
    expect(isEarlier({ versions: { open: 1, list: [v(1, "/_review/"), v(2, "x")] } })).toBe(true);
    expect(isEarlier({ versions: { open: 2, list: [v(1, "x"), v(2, "/_review/")] } })).toBe(false);
  });
});

describe("per-version changed vs unchanged state tiers", () => {
  const STATES = ["a", "b", "c", "d"].map((key) => ({ key, label: key.toUpperCase() }));
  const PAGE: DesignManifestPage = { name: "Many", entry: "/many/", states: STATES };
  const keys = (got: { key: string }[]) => got.map((s) => s.key);

  it("returns null when neither round states nor changed states match", () => {
    expect(stateTiers(STATES, null, null)).toBeNull();
    expect(stateTiers(STATES, ["zz"], ["yy"])).toBeNull();
  });

  it("splits into 3 tiers when both round states and changed states apply", () => {
    const tiers = stateTiers(STATES, ["c", "a", "b"], ["d", "a", "zz", "a"])!;
    expect(tiers.hasRound).toBe(true);
    // Round changed states come first in round order, then any extra changed states.
    expect(keys(tiers.changed)).toEqual(["a", "d"]);
    expect(keys(tiers.unchanged)).toEqual(["c", "b"]);
    expect(keys(tiers.rest)).toEqual([]);

    const withRest = stateTiers(STATES, ["c", "a"], ["a"])!;
    expect(keys(withRest.changed)).toEqual(["a"]);
    expect(keys(withRest.unchanged)).toEqual(["c"]);
    expect(keys(withRest.rest)).toEqual(["b", "d"]);
  });

  it("splits into 2 tiers when only changed states apply without round states", () => {
    const tiers = stateTiers(STATES, null, ["c", "b"])!;
    expect(tiers.hasRound).toBe(false);
    expect(keys(tiers.changed)).toEqual(["c", "b"]);
    expect(keys(tiers.unchanged)).toEqual(["a", "d"]);
    expect(keys(tiers.rest)).toEqual([]);
  });

  it("opens on the first changed state in firstState, openFrom, and reach", () => {
    const roundStates = { "/many/": ["c", "a"] };
    const changes = { pages: ["/many/"], states: { "/many/": ["a"] } };
    expect(firstState(PAGE, roundStates, changes)).toBe("a");
    expect(firstState(PAGE, roundStates, null)).toBe("c");
    expect(openFrom([PAGE], new URLSearchParams("page=%2Fmany%2F"), roundStates, changes)).toEqual({
      entry: "/many/",
      state: "a",
    });
    expect(openFrom([PAGE], new URLSearchParams("page=%2Fmany%2F&state=d"), roundStates, changes)).toEqual({
      entry: "/many/",
      state: "d",
    });
    const pages = [{ name: "Home", entry: "/", states: [] }, PAGE];
    expect(
      reach("/many/", `${HOST}/`, { entry: "/", state: null }, pages, () => false, roundStates, changes),
    ).toEqual({ kind: "page", entry: "/many/", state: "a" });
  });

  it("lands on the first changed page and its first changed state when ?page= is absent or missing from the version", () => {
    const pages: DesignManifestPage[] = [
      { name: "First", entry: "/first/", states: [{ key: "a", label: "A" }, { key: "b", label: "B" }] },
      { name: "Second", entry: "/second/", states: [{ key: "x", label: "X" }, { key: "y", label: "Y" }] },
      { name: "Third", entry: "/third/", states: [{ key: "m", label: "M" }] },
    ];
    const changes = { pages: ["/second/", "/third/"], states: { "/second/": ["y"] } };

    // Missing ?page= or a page removed in the target version both fall back to the first changed page & state.
    expect(openFrom(pages, new URLSearchParams(""), null, changes)).toEqual({ entry: "/second/", state: "y" });
    expect(openFrom(pages, new URLSearchParams("page=%2Fremoved%2F"), null, changes)).toEqual({
      entry: "/second/",
      state: "y",
    });
    // State query from the removed page does not leak onto the fallback changed page.
    expect(openFrom(pages, new URLSearchParams("page=%2Fremoved%2F&state=x"), null, changes)).toEqual({
      entry: "/second/",
      state: "y",
    });
    // Explicit existing page (even unchanged) is still honored with its requested state or firstState.
    expect(openFrom(pages, new URLSearchParams("page=%2Ffirst%2F&state=b"), null, changes)).toEqual({
      entry: "/first/",
      state: "b",
    });
    expect(openFrom(pages, new URLSearchParams("page=%2Fsecond%2F&state=x"), null, changes)).toEqual({
      entry: "/second/",
      state: "x",
    });

    // Matches non-empty changes.states[entry] even when changes.pages is empty; ignores empty state lists.
    expect(
      openFrom(pages, new URLSearchParams(""), null, { pages: [], states: { "/first/": [], "/second/": ["y"] } }),
    ).toEqual({ entry: "/second/", state: "y" });

    // Falls back to pages[0] when changes is null, empty, or matches no page in `pages` (respecting roundStates).
    const roundStates = { "/first/": ["b", "a"] };
    expect(openFrom(pages, new URLSearchParams(""), roundStates, null)).toEqual({ entry: "/first/", state: "b" });
    expect(openFrom(pages, new URLSearchParams("page=%2Fremoved%2F"), roundStates, { pages: [], states: {} })).toEqual(
      { entry: "/first/", state: "b" },
    );
    expect(
      openFrom(pages, new URLSearchParams("page=%2Fremoved%2F"), roundStates, { pages: ["/elsewhere/"], states: {} }),
    ).toEqual({ entry: "/first/", state: "b" });
  });
});

describe("what a version changed, alone", () => {
  const pages: DesignManifestPage[] = [
    { name: "One", entry: "/one/", states: [{ key: "a", label: "A" }, { key: "b", label: "B" }, { key: "c", label: "C" }] },
    { name: "Two", entry: "/two/", states: [{ key: "x", label: "X" }, { key: "y", label: "Y" }] },
    { name: "Three", entry: "/three/" },
  ];

  it("steps through changed pages in review order: their named states, else their round's, else all, or the page", () => {
    const steps = changedSteps(pages, { "/one/": ["c", "a"] }, { pages: ["/one/", "/three/"], states: { "/two/": ["y"] } });
    expect(steps).toEqual({
      changed: [
        { entry: "/one/", state: "c" },
        { entry: "/one/", state: "a" },
        { entry: "/two/", state: "y" },
        { entry: "/three/", state: null },
      ],
      all: 6,
    });
    // A state name the page lacks names nothing: the page counts whole.
    expect(changedSteps(pages, null, { pages: ["/two/"], states: { "/two/": ["gone"] } })!.changed).toEqual([
      { entry: "/two/", state: "x" },
      { entry: "/two/", state: "y" },
    ]);
  });

  it("offers nothing without a change, with none on a listed page, or when every state changed", () => {
    expect(changedSteps(pages, null, null)).toBeNull();
    expect(changedSteps(pages, null, { pages: ["/elsewhere/"] })).toBeNull();
    expect(changedSteps(pages, null, { pages: ["/one/", "/two/", "/three/"] })).toBeNull();
  });

  it("goes back to the page's own change, else the next page's, else the first", () => {
    const { changed } = changedSteps(pages, null, { pages: ["/one/", "/two/"], states: { "/one/": ["b"], "/two/": ["y"] } })!;
    expect(nearestChange(changed, pages, "/one/")).toEqual({ entry: "/one/", state: "b" });
    expect(nearestChange(changed, pages, "/two/")).toEqual({ entry: "/two/", state: "y" });
    expect(nearestChange(changed, pages, "/three/")).toEqual({ entry: "/one/", state: "b" });
  });
});
