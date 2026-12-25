import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { DESIGN } from "@/content/design";
import type { DesignManifestPage } from "@/sikstack/design/model";
import {
  changedSteps,
  drawnBy,
  firstState,
  framePages,
  HIDE_DESIGN_STATES,
  nearestChange,
  openFrom,
  reach,
  REVIEW,
  reviewHref,
  reviewSrc,
  stateSections,
  stateTiers,
  versionHref,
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
    expect(reviewSrc("/feedback/", null)).toBe("/feedback/");
    expect(reviewSrc("/feedback/", "filed")).toBe("/feedback/?state=filed");
    expect(reviewSrc("/x/?a=1", "b c")).toBe("/x/?a=1&state=b%20c");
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

describe("versions on the design host (P121.S6)", () => {
  const v = (n: number, frame: string | null) => ({ n, build: `b${n}`, at: "2026-12-09T00:00:00.000Z", frame });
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
