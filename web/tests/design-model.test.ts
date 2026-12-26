import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { shareRefusal } from "@/lib/design/share";
import {
  buildTitle,
  changeStats,
  designHref,
  designOpenHref,
  framedHeight,
  groupBuildChains,
  isPageChanged,
  MAX_FRAME_HEIGHT,
  pageShareUrl,
  partitionPagesByChanges,
  partitionPageStatesByChanges,
  roundTitle,
  type DesignBuild,
  type DesignManifestPage,
} from "@/sikstack/design/model";
import { DesignBuildView } from "@/sikstack/design/viewer";

// P77 — the Design viewer's rules: a page's share link, the frame height it accepts, and the share
// change's answers.

describe("a page's share link", () => {
  const share = "http://bx.design.sikstack.localhost:3061/_share/tok123";
  it("lands on the page: ?next=<entry>, URL-encoded", () => {
    expect(pageShareUrl(share, "/")).toBe(`${share}?next=%2F`);
    expect(pageShareUrl(share, "/projects/p 1/design/?a=b&c")).toBe(
      `${share}?next=%2Fprojects%2Fp%201%2Fdesign%2F%3Fa%3Db%26c`,
    );
    expect(pageShareUrl(`${share}?x=1`, "/a/")).toBe(`${share}?x=1&next=%2Fa%2F`);
  });
});

describe("a direction frame's height", () => {
  const own = { window: { frame: 1 }, origin: "http://bx.design.sikstack.localhost:3061" };
  const msg = (over: Partial<{ source: unknown; origin: string; data: unknown }> = {}) => ({
    source: own.window,
    origin: own.origin,
    data: { designHeight: 1409.2 },
    ...over,
  });

  it("is taken from its own frame's window and the build's origin", () => {
    expect(framedHeight(msg(), own)).toBe(1410);
  });

  it("ignores a message from any other window or origin", () => {
    expect(framedHeight(msg({ source: { frame: 2 } }), own)).toBeNull();
    expect(framedHeight(msg({ source: null }), own)).toBeNull();
    expect(framedHeight(msg({ origin: "http://sikstack.localhost:3030" }), own)).toBeNull();
    expect(framedHeight(msg({ origin: "http://bother.design.sikstack.localhost:3061" }), own)).toBeNull();
    expect(framedHeight(msg({ origin: "null" }), own)).toBeNull();
    expect(framedHeight(msg(), { window: own.window, origin: null })).toBeNull();
    expect(framedHeight(msg({ source: undefined }), { window: undefined, origin: own.origin })).toBeNull();
  });

  it("takes only a positive, finite designHeight, capped", () => {
    for (const data of [null, "1200", { designHeight: "1200" }, { designHeight: 0 }, { designHeight: -5 }, { designHeight: Infinity }, { designHeight: NaN }, {}])
      expect(framedHeight(msg({ data }), own)).toBeNull();
    expect(framedHeight(msg({ data: { designHeight: 1e9 } }), own)).toBe(MAX_FRAME_HEIGHT);
  });
});

describe("a share change's refusal", () => {
  it("is the private line on 409, else its own reason or failed", () => {
    expect(shareRefusal(409)).toEqual({ ok: false, reason: "private" });
    expect(shareRefusal(404)).toEqual({ ok: false, reason: "not-found" });
    expect(shareRefusal(401)).toEqual({ ok: false, reason: "signed-out" });
    for (const status of [null, 500, 502, 503, 400])
      expect(shareRefusal(status)).toEqual({ ok: false, reason: "failed" });
  });
});

describe("round titles and exact links", () => {
  it("uses the trimmed round title when present and falls back to Build <short commit>", () => {
    expect(roundTitle({ id: "b1234567890", commit: "abcdef123456", title: "  Header polish  " })).toEqual({
      text: "Header polish",
      fallback: false,
    });
    expect(buildTitle({ id: "b1234567890", commit: "abcdef123456", title: "Header polish" })).toBe("Header polish");
    expect(roundTitle({ id: "b1234567890", commit: "abcdef123456", title: null })).toEqual({
      text: "Build abcdef1",
      fallback: true,
    });
    expect(roundTitle({ id: "b1234567890", commit: null, title: "   " })).toEqual({
      text: "Build b1234567",
      fallback: true,
    });
  });

  it("encodes exact=1 on designHref and designOpenHref only when asked", () => {
    expect(designHref("p1", "b1")).toBe("/projects/p1/design/b1");
    expect(designHref("p1", "b1", { exact: true })).toBe("/projects/p1/design/b1?exact=1");
    expect(designHref("p1", "b1", { exact: false })).toBe("/projects/p1/design/b1");
    expect(designOpenHref("p1", "b1", "/feedback/")).toBe(
      "/api/design/open?project=p1&build=b1&path=%2Ffeedback%2F",
    );
    expect(designOpenHref("p1", "b1", "/feedback/", { exact: true })).toBe(
      "/api/design/open?project=p1&build=b1&path=%2Ffeedback%2F&exact=1",
    );
  });
});

describe("version chain grouping and per-version change helpers", () => {
  const mk = (id: string, over: Partial<DesignBuild> = {}): DesignBuild => ({
    id,
    url: null,
    commit: "abcdef1",
    branch: "main",
    dirty: false,
    recording: null,
    recording_name: "sample",
    private: false,
    size: 100,
    files: 2,
    pages: 2,
    options: false,
    published_at: "2026-12-18T00:00:00Z",
    published_from: null,
    share: { on: false },
    ...over,
  });

  it("collapses superseded parents in flat lists and preserves server version summaries", () => {
    expect(groupBuildChains([])).toEqual([]);
    const v1 = mk("b1");
    const v2 = mk("b2", { revises: "b1" });
    const v3 = mk("b3", { revises: "b2" });
    const solo = mk("b4", { version: { n: 1, total: 1 } });
    const grouped = groupBuildChains([v3, solo, v2, v1]);
    expect(grouped.map((r) => [r.build.id, r.version])).toEqual([
      ["b3", { n: 3, total: 3 }],
      ["b4", { n: 1, total: 1 }],
    ]);

    // Branched chain: both branch tips survive with server-provided summaries.
    const branchA = mk("ba", { revises: "b1", version: { n: 2, total: 2 } });
    const branchB = mk("bb", { revises: "b1", version: { n: 2, total: 2 } });
    expect(groupBuildChains([branchB, branchA, v1]).map((r) => r.build.id)).toEqual(["bb", "ba"]);
  });

  it("counts changed pages/states and partitions pages and states cleanly", () => {
    expect(changeStats(null)).toBeNull();
    expect(changeStats({ pages: [] })).toBeNull();
    expect(
      changeStats({ pages: ["/a/", "/a/"], states: { "/a/": ["s1", "s1"], "/b/": ["x"] } }),
    ).toEqual({ pages: 2, states: 2 });

    const pages: DesignManifestPage[] = [
      {
        name: "A",
        entry: "/a/",
        states: [
          { key: "s1", label: "One" },
          { key: "s2", label: "Two" },
        ],
      },
      { name: "B", entry: "/b/" },
    ];
    const changes = { pages: ["/a/"], states: { "/a/": ["s2", "missing"] } };
    expect(isPageChanged("/a/", changes)).toBe(true);
    expect(isPageChanged("/b/", changes)).toBe(false);
    expect(isPageChanged("/a/", null)).toBe(false);

    const partPages = partitionPagesByChanges(pages, changes)!;
    expect(partPages.changed.map((p) => p.entry)).toEqual(["/a/"]);
    expect(partPages.unchanged.map((p) => p.entry)).toEqual(["/b/"]);
    expect(partitionPagesByChanges(pages, { pages: ["/other/"] })).toBeNull();

    const partStates = partitionPageStatesByChanges(pages[0], changes)!;
    expect(partStates.changed.map((s) => s.key)).toEqual(["s2"]);
    expect(partStates.unchanged.map((s) => s.key)).toEqual(["s1"]);
    expect(partitionPageStatesByChanges(pages[0], { pages: ["/a/"], states: { "/a/": ["missing"] } })).toBeNull();
  });

  it("suppresses stale diff UI on v1 in DesignBuildView and never marks a changed page's states as Unchanged", () => {
    const manifest = {
      pages: [
        { name: "Home", entry: "/home/" },
        {
          name: "Checkout",
          entry: "/checkout/",
          states: [
            { key: "empty", label: "Empty" },
            { key: "filled", label: "Filled" },
          ],
        },
      ],
      round: { pages: ["/home/", "/checkout/"] },
    };
    const stale = { pages: ["/checkout/"], states: { "/checkout/": ["empty"] } };
    const v1Solo = mk("bv1aaaaaaaaaaaaaaaaaaaaaaa", {
      title: "Checkout",
      revises: null,
      version: { n: 1, total: 1, latest_id: "bv1aaaaaaaaaaaaaaaaaaaaaaa" },
      changes: stale,
    });
    const soloHtml = renderToStaticMarkup(
      createElement(DesignBuildView, {
        project: "p1",
        build: v1Solo,
        manifest,
        versions: [{ n: 1, id: v1Solo.id, at: "2026-12-18T00:00:00Z", title: "Checkout", notes: 0, changes: stale }],
        share: { on: false, url: null },
        timeZone: "UTC",
        now: Date.UTC(2026, 11, 18),
      }),
    );
    expect(soloHtml).not.toContain("Changed in v1");
    expect(soloHtml).not.toContain("Unchanged");
    expect(soloHtml).not.toContain("1 changed");

    // Multi-version chain viewing v1 with version switcher open: v1 row never shows change stats, v2 row still does.
    const v2 = mk("bv2aaaaaaaaaaaaaaaaaaaaaaa", {
      title: "Checkout",
      revises: v1Solo.id,
      version: { n: 2, total: 2, latest_id: "bv2aaaaaaaaaaaaaaaaaaaaaaa" },
      changes: { pages: ["/checkout/"], states: {} },
    });
    const chain = [
      { n: 1, id: v1Solo.id, at: "2026-12-17T00:00:00Z", title: "Checkout", notes: 0, changes: stale },
      { n: 2, id: v2.id, at: "2026-12-18T00:00:00Z", title: "Checkout", notes: 0, changes: v2.changes },
    ];
    const v1InChainHtml = renderToStaticMarkup(
      createElement(DesignBuildView, {
        project: "p1",
        build: { ...v1Solo, version: { n: 1, total: 2, latest_id: v2.id } },
        manifest,
        versions: chain,
        initialVersionsOpen: true,
        share: { on: false, url: null },
        timeZone: "UTC",
        now: Date.UTC(2026, 11, 18),
      }),
    );
    expect(v1InChainHtml).not.toContain("Changed in v1");
    expect(v1InChainHtml).not.toContain("Unchanged");
    // v2 row still renders "1 page changed", while v1 row omits stale "1 page, 1 state changed".
    expect(v1InChainHtml).toContain("1 page changed");
    expect(v1InChainHtml).not.toContain("1 page, 1 state changed");

    // v2 with page-level change only (no per-state entries): /checkout/ sits under Changed in v2 with plain state links.
    const v2Html = renderToStaticMarkup(
      createElement(DesignBuildView, {
        project: "p1",
        build: v2,
        manifest,
        versions: chain,
        share: { on: false, url: null },
        timeZone: "UTC",
        now: Date.UTC(2026, 11, 18),
      }),
    );
    expect(v2Html).toContain("Changed in v2");
    expect(v2Html).toContain('class="link" href="/api/design/open?project=p1&amp;build=bv2aaaaaaaaaaaaaaaaaaaaaaa&amp;path=%2Fcheckout%2F%3Fstate%3Dempty"');
    expect(v2Html).not.toContain("design-state-unchanged");
  });
});
