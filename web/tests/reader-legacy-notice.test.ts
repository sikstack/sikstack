import { createElement, isValidElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

// P101 — HTML explainers are retired: an old html document (or an html version) opens in the Library's reader
// as a short notice and its extracted text, never a frame of its HTML. The chooser hands it to DocumentReader
// with no marks and no Listen; the load reads no raw HTML at all.

const actions = vi.hoisted(() => ({
  saveReaderPosition: vi.fn(async () => ({ ok: true })),
  saveQuizAttempt: vi.fn(async () => ({ ok: true })),
  saveAnnotation: vi.fn(async () => ({ ok: true })),
  editAnnotation: vi.fn(async () => ({ ok: true })),
  removeAnnotation: vi.fn(async () => ({ ok: true })),
  saveBookmark: vi.fn(async () => ({ ok: true })),
  editBookmark: vi.fn(async () => ({ ok: true })),
  removeBookmark: vi.fn(async () => ({ ok: true })),
}));
vi.mock("@/lib/reader/actions", () => actions);

const app = vi.hoisted(() => ({
  getDocumentVersion: vi.fn(),
  getDocumentVersions: vi.fn(),
}));
vi.mock("@/lib/knowledge/app", async (orig) => ({
  ...(await orig<object>()),
  ...app,
}));
const kbReader = vi.hoisted(() => ({ getReaderDoc: vi.fn() }));
vi.mock("@/lib/knowledge/reader", async (orig) => ({
  ...(await orig<object>()),
  ...kbReader,
}));

import { renderDocument } from "@/components/reader/document-page";
import {
  LEGACY_NOTICE,
  LegacyNotice,
  legacyParagraphs,
} from "@/components/reader/legacy-notice";
import { DocumentReader } from "@/sikstack/reader/document";
import type { KbDocument } from "@/lib/knowledge/types";
import { loadLooseReader, type LoadedLegacy } from "@/lib/reader/load";
import type { ReaderView } from "@/lib/reader/types";
import {
  AppRouterContext,
  type AppRouterInstance,
} from "next/dist/shared/lib/app-router-context.shared-runtime";

const router = {
  push: () => {},
  replace: () => {},
  refresh: () => {},
  back: () => {},
  forward: () => {},
  prefetch: () => {},
} as unknown as AppRouterInstance;
const inApp = (el: ReactElement) =>
  renderToStaticMarkup(
    createElement(AppRouterContext.Provider, { value: router }, el),
  );

const TITLE = "Binary search";
const TEXT = `${TITLE}\nBinary search halves the range each step.\nIt needs a sorted array.`;

function view(over: Partial<ReaderView> = {}): ReaderView {
  return {
    kind: "loose",
    member: true,
    title: TITLE,
    lang: "en",
    langs: [],
    version: 1,
    newest: 1,
    summary: null,
    date: "2026-07-21",
    project: "platform",
    staleSource: null,
    target: {
      kind: "document",
      id: 4,
      canonicalPath: "/@june/platform/binary-search",
    },
    write: { org: "june", project: "platform", doc: "2026-07-21-binary-search" },
    progress: {
      state: "unopened",
      finishedVersion: null,
      maxFraction: 0,
      resume: null,
    },
    versions: { ok: true, label: "English", rows: [] },
    book: null,
    headings: [],
    settings: { size: 3, theme: "system" },
    ...over,
  };
}

const legacy = (v: ReaderView, text: string | null = TEXT): LoadedLegacy => ({
  view: v,
  docId: 4,
  text,
});

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.reject(new Error("no network in this test"))),
  );
});

describe("the chooser sends an old html document to the reader's frame with its notice", () => {
  it("DocumentReader, keyed by the document and its version, no marks, no Listen", () => {
    const el = renderDocument(
      { kind: "legacy", legacy: legacy(view()) },
      { from: null, org: null },
    );
    if (!isValidElement<Record<string, unknown>>(el)) throw new Error("no el");
    expect(el.type).toBe(DocumentReader);
    expect(el.key).toBe("4:1");
    expect(el.props.marks).toBe("none");
    expect("listen" in el.props).toBe(false);
    const child = el.props.children;
    expect(isValidElement(child) && child.type).toBe(LegacyNotice);
  });

  it("a visitor's way back is the address's org, else the document's own", () => {
    const visitor = view({ member: false, progress: null });
    const el = renderDocument(
      { kind: "legacy", legacy: legacy(visitor) },
      { from: null, org: null },
    );
    expect(isValidElement<{ org: string | null }>(el) && el.props.org).toBe(
      "june",
    );
  });

  it("the page draws the notice and the text, and no frame", () => {
    const html = inApp(
      renderDocument(
        { kind: "legacy", legacy: legacy(view()) },
        { from: null, org: "june" },
      ) as ReactElement,
    );
    expect(html).toContain(LEGACY_NOTICE.kind);
    expect(html).toContain(LEGACY_NOTICE.body("document", true));
    expect(html).toContain("<p>Binary search halves the range each step.</p>");
    expect(html).toContain("<p>It needs a sorted array.</p>");
    expect(html).not.toMatch(/<iframe/i);
    expect(html).not.toContain("/raw");
  });
});

describe("the notice", () => {
  it("drops the leading lines that only repeat the title, and blank lines", () => {
    expect(legacyParagraphs(`${TITLE}\n\n a \nb`, TITLE)).toEqual(["a", "b"]);
    expect(legacyParagraphs(`${TITLE}\n${TITLE}\na\n${TITLE}`, TITLE)).toEqual(["a", TITLE]);
    expect(legacyParagraphs("a\nb", TITLE)).toEqual(["a", "b"]);
    expect(legacyParagraphs(null, TITLE)).toEqual([]);
  });

  it("says so when the explainer has no text, and draws only the notice", () => {
    const html = renderToStaticMarkup(
      createElement(LegacyNotice, { text: TITLE, title: TITLE, lang: "en", noun: "chapter" }),
    );
    expect(html).toContain(LEGACY_NOTICE.body("chapter", false));
    expect(html.match(/<p>/g)?.length).toBe(1);
  });

  it("renders the text as text, never as markup", () => {
    const html = renderToStaticMarkup(
      createElement(LegacyNotice, {
        text: "<script>alert(1)</script>",
        title: TITLE,
        lang: "en",
        noun: "document",
      }),
    );
    expect(html).not.toContain("<script>");
    expect(html).toContain("&lt;script&gt;");
  });
});

describe("loadLooseReader on an html document reads its text, never its raw HTML", () => {
  const doc = (over: Partial<KbDocument> = {}) =>
    ({
      id: 4,
      project: "platform",
      rel_path: "platform/2026-07-21-binary-search.html",
      title: TITLE,
      date: "2026-07-21",
      version: 2,
      format: "html",
      markdown: TEXT,
      canonical_path: "/@june/platform/binary-search",
      ...over,
    }) as KbDocument;

  it("the newest version: kind legacy, the document's extracted text", async () => {
    app.getDocumentVersions.mockResolvedValue({ versions: [] });
    kbReader.getReaderDoc.mockResolvedValue(null);
    const out = await loadLooseReader({
      token: "t",
      doc: doc(),
      v: null,
      settings: { size: 3, theme: "system" },
    });
    expect(out.kind).toBe("legacy");
    if (out.kind !== "legacy") return;
    expect(out.legacy.text).toBe(TEXT);
    expect(out.legacy.view.lang).toBe("en");
    expect(Object.keys(out.legacy).sort()).toEqual(["docId", "orgName", "text", "view"]);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("an older version: that version's text; an empty one is no text", async () => {
    app.getDocumentVersions.mockResolvedValue({ versions: [] });
    app.getDocumentVersion.mockResolvedValue({
      format: "html",
      title: TITLE,
      date: "2026-07-01",
      markdown: "Old text.",
    });
    const out = await loadLooseReader({
      token: undefined,
      doc: doc(),
      v: 1,
      settings: { size: 3, theme: "system" },
    });
    expect(out.kind === "legacy" && out.legacy.text).toBe("Old text.");

    app.getDocumentVersion.mockResolvedValue({
      format: "html",
      title: TITLE,
      date: "2026-07-01",
      markdown: "  ",
    });
    const empty = await loadLooseReader({
      token: undefined,
      doc: doc(),
      v: 1,
      settings: { size: 3, theme: "system" },
    });
    expect(empty.kind === "legacy" && empty.legacy.text).toBeNull();
  });
});
