import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { DESIGN } from "@/content/design";
import { DesignListView } from "@/sikstack/design/list";
import * as model from "@/sikstack/design/model";
import {
  designOpenHref,
  roundPages,
  roundShowsOptions,
  type DesignBuild,
  type DesignBuildVersion,
  type DesignManifest,
} from "@/sikstack/design/model";
import { DesignBuildView } from "@/sikstack/design/viewer";

// P84, P104 — a build's round (`design-publish --page`): the viewer lists only the round's pages, with a count, and
// offers no other list (no whole design, no every-page list). A build without a round lists every page.

const PAGES = [
  { name: "All pages", route: "/", entry: "/" },
  {
    name: "Feedback item",
    route: "/projects/[projectId]/feedback/[feedbackId]",
    entry: "/projects/p/feedback/f1/",
    states: [
      { key: "offered", label: "Offered" },
      { key: "failed", label: "Failed" },
    ],
  },
  { name: "Feedback item on the agenda", route: "/projects/[projectId]/feedback/[feedbackId]", entry: "/projects/p/feedback/f2/" },
  { name: "Design", route: "/projects/[projectId]/design", entry: "/projects/p/design/" },
  { name: "System", route: "/system", entry: "/system/" },
];

const BUILD: DesignBuild = {
  id: "bxuwwi26kyuptsszqcenbfrwto",
  url: "http://bxuwwi26kyuptsszqcenbfrwto.design.sikstack.localhost:3061/",
  commit: "54a2288ee0ee9a3104e75a1b2a2f17bb7a6066aa",
  branch: "main",
  dirty: false,
  recording: "design/data/sample/recording.json",
  recording_name: "sample",
  private: false,
  size: 1000,
  files: 10,
  pages: 5,
  options: false,
  published_at: "2026-11-26T00:00:00Z",
  published_from: null,
  share: { on: false },
};

describe("a build's round", () => {
  it("is the manifest pages its round names, in the round's order (not the manifest's)", () => {
    const m: DesignManifest = { pages: PAGES, round: { pages: ["/projects/p/design/", "/projects/p/feedback/f1/"] } };
    expect(roundPages(m)?.map((p) => p.entry)).toEqual(["/projects/p/design/", "/projects/p/feedback/f1/"]);
  });

  it("keeps a round already in the manifest's order (an old build), and a repeated entry's first place", () => {
    const old: DesignManifest = { pages: PAGES, round: { pages: ["/projects/p/feedback/f1/", "/projects/p/design/"] } };
    expect(roundPages(old)?.map((p) => p.entry)).toEqual(["/projects/p/feedback/f1/", "/projects/p/design/"]);
    const twice: DesignManifest = { pages: PAGES, round: { pages: ["/system/", "/", "/system/"] } };
    expect(roundPages(twice)?.map((p) => p.entry)).toEqual(["/system/", "/"]);
  });

  it("ignores an entry the manifest lacks", () => {
    const m: DesignManifest = { pages: PAGES, round: { pages: ["/gone/", "/system/"] } };
    expect(roundPages(m)?.map((p) => p.entry)).toEqual(["/system/"]);
  });

  it("is no round when absent, empty, invalid or naming no page", () => {
    for (const round of [undefined, null, {}, { pages: [] }, { pages: "x" }, { pages: [1, null] }, { pages: ["/gone/"] }, "x"])
      expect(roundPages({ pages: PAGES, round } as unknown as DesignManifest)).toBeNull();
  });

  it("has no every-page list to link to", () => {
    expect("designPagesHref" in model).toBe(false);
  });
});

const render = (manifest: DesignManifest, more: Partial<Parameters<typeof DesignBuildView>[0]> = {}) =>
  renderToStaticMarkup(
    createElement(DesignBuildView, {
      project: "p",
      build: BUILD,
      manifest,
      share: { on: false, url: null },
      timeZone: "UTC",
      now: Date.parse("2026-11-26T01:00:00Z"),
      ...more,
    }),
  );
/** Each page's number and name, as `1 Design`. */
const numbered = (html: string) =>
  [
    ...html.matchAll(
      /<li class="row design-page[^"]*"><div class="design-page-name"><span class="design-page-n">(\d+)<\/span><a[^>]*>([^<]*)<\/a>/g,
    ),
  ].map((m) => `${m[1]} ${m[2]}`);
const rows = (html: string) => numbered(html).map((r) => r.replace(/^\d+ /, ""));
/** Each state's number and label, down the page. */
const states = (html: string) =>
  [...html.matchAll(/<span class="design-state-n">(\d+)<\/span><a[^>]*>(.*?)<\/a>/g)].map(
    (m) => `${m[1]} ${m[2].replace(/<[^>]*>/g, "")}`,
  );
const everyPage = "/projects/p/design/bxuwwi26kyuptsszqcenbfrwto/pages";
/** Nothing of the whole design: neither its link nor the every-page list's heading or address. */
const noWhole = (html: string) => {
  expect(html).not.toContain("whole design");
  expect(html).not.toContain("Every page");
  expect(html).not.toContain(everyPage);
  expect(html).not.toContain("design-whole");
};

describe("the viewer with a round", () => {
  const m: DesignManifest = { pages: PAGES, round: { pages: ["/projects/p/design/", "/projects/p/feedback/f1/"] } };

  it("lists only the round's pages, in the round's order, with their count and states, and no link to the whole design", () => {
    const html = render(m);
    expect(rows(html)).toEqual(["Design", "Feedback item"]);
    expect(numbered(html)).toEqual(["1 Design", "2 Feedback item"]);
    expect(states(html)).toEqual(["1 Offered", "2 Failed"]);
    expect(html).toContain("This round");
    expect(html).toContain(">2 pages<");
    noWhole(html);
    expect(html).toContain(`<a class="back" href="/projects/p/design">`); // the way back is the Design list
    const offered = designOpenHref("p", BUILD.id, "/projects/p/feedback/f1/?state=offered").replace(/&/g, "&amp;");
    expect(html).toContain(`href="${offered}"`);
    expect(html).toContain(">Failed<");
  });

  it("never opens a page the round does not name", () => {
    const html = render(m);
    const system = designOpenHref("p", BUILD.id, "/system/").replace(/&/g, "&amp;");
    expect(html).not.toContain(`href="${system}"`);
  });
});

describe("the viewer with a round, in a build with an options page", () => {
  const OPTIONS = {
    name: null,
    entry: "/options/",
    directions: [
      { key: "a", label: "Direction A", entry: "/options/?direction=a" },
      { key: "b", label: "Direction B", entry: "/options/?direction=b" },
    ],
  };
  const two = ["/projects/p/design/", "/projects/p/feedback/f1/"];

  it("hides the options when the round does not name the options page", () => {
    const html = render({ pages: PAGES, options: OPTIONS, round: { pages: two } });
    expect(rows(html)).toEqual(["Design", "Feedback item"]);
    expect(html).not.toContain('id="design-options"');
    expect(html).not.toContain("Direction A");
    expect(html).toContain(">2 pages<");
  });

  it("shows the options when the round names the options page, with the round's pages", () => {
    const m = { pages: PAGES, options: OPTIONS, round: { pages: [...two, "/options/"] } };
    expect(roundShowsOptions(m)).toBe(true);
    const html = render(m);
    expect(html).toContain('id="design-options"');
    expect(html).toContain("2 directions");
    expect(rows(html)).toEqual(["Design", "Feedback item"]);
    expect(html).toContain(">2 pages<");
  });

  it("is an options-only round when it names only the options page: the options alone", () => {
    const m = { pages: PAGES, options: OPTIONS, round: { pages: ["/options/"] } };
    expect(roundPages(m)).toEqual([]);
    const html = render(m);
    expect(html).toContain('id="design-options"');
    expect(html).toContain("Direction B");
    expect(rows(html)).toEqual([]);
    expect(html).toContain("This round");
    expect(html).not.toContain("0 pages");
    noWhole(html);
  });

  it("names the options entry only when the build has an options page", () => {
    expect(roundPages({ pages: PAGES, round: { pages: ["/options/"] } })).toBeNull();
    expect(roundShowsOptions({ pages: PAGES, round: { pages: ["/options/"] } })).toBe(false);
  });

  it("shows the options with every page when the build has no round", () => {
    const html = render({ pages: PAGES, options: OPTIONS });
    expect(rows(html)).toEqual(PAGES.map((p) => p.name));
    expect(html).toContain('id="design-options"');
  });
});

describe("the viewer without a round", () => {
  it("lists every page, as before, with no link to every page", () => {
    const html = render({ pages: PAGES });
    expect(rows(html)).toEqual(PAGES.map((p) => p.name));
    expect(html).toContain(">Pages<");
    expect(html).toContain(">5 pages<");
    expect(html).not.toContain("This round");
    noWhole(html);
  });
});

describe("round titles, versions, and per-version changes in list and viewer", () => {
  const m: DesignManifest = { pages: PAGES, round: { pages: ["/projects/p/design/", "/projects/p/feedback/f1/"] } };
  const versions: DesignBuildVersion[] = [
    { n: 1, id: "bv1aaaaaaaaaaaaaaaaaaaaaaa", at: "2026-11-24T00:00:00Z", title: "Feedback polish", notes: 1, changes: null },
    {
      n: 2,
      id: BUILD.id,
      at: "2026-11-25T00:00:00Z",
      title: "Feedback polish",
      notes: 2,
      changes: { pages: ["/projects/p/feedback/f1/"], states: { "/projects/p/feedback/f1/": ["failed"] } },
    },
    { n: 3, id: "bv3aaaaaaaaaaaaaaaaaaaaaaa", at: "2026-11-26T00:00:00Z", title: "Feedback polish", notes: 0, changes: null },
  ];

  it("shows human-readable round title, earlier-version banner, exact=1 open links, and changed page/state groups", () => {
    const html = render(m, {
      build: {
        ...BUILD,
        title: "Feedback polish",
        changes: { pages: ["/projects/p/feedback/f1/"], states: { "/projects/p/feedback/f1/": ["failed"] } },
      },
      versions,
      initialAll: true,
    });
    expect(html).toContain("<h1>Feedback polish</h1>");
    expect(html).toContain("Version 2 / 3");
    expect(html).toContain("design-earlier");
    expect(html).toContain('href="/projects/p/design/bv3aaaaaaaaaaaaaaaaaaaaaaa"');
    expect(html).toContain("Open version 3");
    expect(html).toContain("Changed in v2");
    expect(html).toContain("Changed states");
    expect(html).toContain("Unchanged");
    const exactHref = designOpenHref("p", BUILD.id, "/projects/p/feedback/f1/?state=failed", { exact: true }).replace(
      /&/g,
      "&amp;",
    );
    expect(html).toContain(`href="${exactHref}"`);
  });

  it("lists what the version changed alone until All is picked, with both counts in sight", () => {
    const html = render(m, {
      build: {
        ...BUILD,
        title: "Feedback polish",
        changes: { pages: ["/projects/p/feedback/f1/"], states: { "/projects/p/feedback/f1/": ["failed"] } },
      },
      versions,
    });
    expect(html).toMatch(/aria-pressed="true">Changed<span class="design-shown-n">1<\/span>/);
    expect(html).toMatch(/aria-pressed="false">All<span class="design-shown-n">\d+<\/span>/);
    expect(html).toContain("Changed in v2");
    expect(html).not.toContain("Unchanged");
    expect(html).not.toContain("is-unchanged");
  });

  it("lists as many states as Changed counts when a page changed whole and its round names some of them", () => {
    const page = (entry: string, keys: string[]) => ({
      name: entry,
      entry,
      states: keys.map((key) => ({ key, label: `State ${key}` })),
    });
    const html = render(
      {
        pages: [page("/mail/", ["a", "b", "c", "d"]), page("/web/", ["x"])],
        round: { pages: ["/mail/", "/web/"], states: { "/mail/": ["c", "a"] } },
      } as DesignManifest,
      { build: { ...BUILD, title: "Mail", changes: { pages: ["/mail/"], states: {} } }, versions },
    );
    expect(html).toMatch(/aria-pressed="true">Changed<span class="design-shown-n">2<\/span>/);
    expect(states(html)).toEqual(["1 State c", "2 State a"]);
  });

  it("numbers a page's states as the review frame counts them: changed, the round's others, then the rest", () => {
    const page = { name: "Mail", entry: "/mail/", states: ["a", "b", "c", "d"].map((key) => ({ key, label: `State ${key}` })) };
    const html = render(
      { pages: [page], round: { pages: ["/mail/"], states: { "/mail/": ["c", "a"] } } } as DesignManifest,
      {
        build: { ...BUILD, title: "Mail", changes: { pages: ["/mail/"], states: { "/mail/": ["a"] } } },
        versions,
        initialAll: true,
      },
    );
    expect(states(html)).toEqual(["1 State a", "2 State c", "3 State b", "4 State d"]);
  });

  it("says Signed on a signed version alone, in the version menu", () => {
    const menu = (list: DesignBuildVersion[]) => render(m, { versions: list, initialVersionsOpen: true });
    const word = `>${DESIGN.version.signed}<`;
    const html = menu(versions.map((v) => ({ ...v, signed: v.n === 1 })));
    expect(html.split(word).length - 1).toBe(1);
    expect(html.indexOf(word)).toBeGreaterThan(html.indexOf("Version 1"));
    // An older server says nothing of it.
    expect(menu(versions)).not.toContain(word);
  });

  it("omits version switcher and diff groups on untitled v1 builds", () => {
    const html = render(m, { versions: [versions[0]] });
    expect(html).not.toContain("design-shown-n");
    expect(html).toContain('<h1 class="mono">Build 54a2288</h1>');
    expect(html).not.toContain("design-ver-btn");
    expect(html).not.toContain("design-earlier");
    expect(html).not.toContain("Changed in v");
  });

  it("groups chains in DesignListView with round title, commit metadata, and version badge", () => {
    const v1: DesignBuild = { ...BUILD, id: "bv1aaaaaaaaaaaaaaaaaaaaaaa", title: "Feedback polish" };
    const v2: DesignBuild = {
      ...BUILD,
      id: "bv2aaaaaaaaaaaaaaaaaaaaaaa",
      title: "Feedback polish",
      revises: v1.id,
      version: { n: 2, total: 2, latest_id: "bv2aaaaaaaaaaaaaaaaaaaaaaa" },
    };
    const html = renderToStaticMarkup(
      createElement(DesignListView, {
        project: "p",
        builds: [v2, v1],
        timeZone: "UTC",
        now: Date.parse("2026-11-26T01:00:00Z"),
      }),
    );
    expect(html).toContain("1 round");
    expect(html).toContain('href="/projects/p/design/bv2aaaaaaaaaaaaaaaaaaaaaaa"');
    expect(html).toContain(">Feedback polish<");
    expect(html).toContain(">54a2288<");
    expect(html).toContain(">v2<");
    expect(html).not.toContain(v1.id);
  });
});
