import { beforeEach, describe, expect, it, vi } from "vitest";

// The reader's `chapter:` links (core: a dead link strands the reader). B1, a two-chapter native book whose
// chapter A links 51 times into chapter B (one bare link, 43 section links in a list, 7 in a table): every
// section link into one chapter costs that chapter's one read, so all 51 resolve; the cap counts distinct
// targets. A loose document whose read carries no canonical path (an org with no slug) builds its links on the
// org segment the read names.

const app = vi.hoisted(() => ({
  getBook: vi.fn(),
  getDocumentVersion: vi.fn(),
  getDocumentVersions: vi.fn(),
  resolveDocument: vi.fn(),
}));
vi.mock("@/lib/knowledge/app", async (orig) => ({
  ...(await orig<object>()),
  ...app,
}));

import { validateChapter } from "@/lib/native";
import type { KbBook, KbDocument } from "@/lib/knowledge/types";
import { buildResolver, loadLooseReader } from "@/lib/reader/load";

const HEADER = "---\nformat: native\nsyntax: 1\n---\n";

/** B1's chapter A, as `tests/book_b1.py` writes it. */
function chapterA(book = "demo-book"): string {
  const lines = [
    "Links to the next chapter.",
    "",
    "## Prose links {#prose}",
    "",
    `See [the next chapter](chapter:${book}/b).`,
    "",
  ];
  for (let n = 1; n < 44; n++) lines.push(`- [part ${n}](chapter:${book}/b#part-${n})`);
  lines.push("", "## Table links {#table}", "", "| Part | Link |", "|---|---|");
  for (let n = 44; n <= 50; n++) lines.push(`| ${n} | [part ${n}](chapter:${book}/b#part-${n}) |`);
  return HEADER + lines.join("\n") + "\n";
}

const variant = (doc_id: number) => ({
  lang: "en",
  doc_id,
  rel_path: `demo/${doc_id}.md`,
  title: `Chapter ${doc_id}`,
  slug: `chapter-${doc_id}`,
  version: 1,
  format: "native" as const,
  updated_at: "2026-12-03",
  translated_from: null,
});

function book(keys: string[]): KbBook {
  return {
    project: "demo",
    slug: "demo-book",
    title: "Demo book",
    kind: "subject",
    subject: null,
    description: null,
    canonical_path: "/@t-1/demo/books/demo-book",
    chapters: keys.map((key, i) => ({
      key,
      position: i + 1,
      title: null,
      source: null,
      variants: [variant(i + 1)],
    })),
  };
}

const linksOf = (source: string) =>
  validateChapter(source, "native").parse.refs.flatMap((r) =>
    !r.image && r.ref.kind === "chapter" ? [r.ref] : [],
  );

beforeEach(() => {
  app.getBook.mockReset();
  app.getDocumentVersions.mockReset();
  app.getDocumentVersions.mockResolvedValue({ versions: [] });
});

describe("chapter links resolve per target chapter, not per section", () => {
  it("all 51 of B1's links into chapter b resolve, the table's and the last ones too, on one book read", async () => {
    app.getBook.mockResolvedValue(book(["a", "b"]));
    const source = chapterA();
    const checked = validateChapter(source, "native");
    const resolve = await buildResolver({
      token: undefined,
      org: "t-1",
      project: "demo",
      checked,
    });
    const refs = linksOf(source);
    expect(refs).toHaveLength(51);
    const hrefs = refs.map(resolve);
    expect(hrefs.filter((h) => h === null)).toEqual([]);
    expect(hrefs[0]).toBe("/@t-1/demo/books/demo-book/b");
    expect(hrefs[50]).toBe("/@t-1/demo/books/demo-book/b#part-50");
    expect(app.getBook).toHaveBeenCalledTimes(1);
  });

  it("the cap counts distinct target chapters: the 41st chapter is missing, its sections with it", async () => {
    const keys = Array.from({ length: 41 }, (_, i) => `c${i + 1}`);
    app.getBook.mockResolvedValue(book(keys));
    const source =
      HEADER +
      keys.map((k) => `- [${k}](chapter:demo-book/${k}#top) and [again](chapter:demo-book/${k})`).join("\n") +
      "\n";
    const resolve = await buildResolver({
      token: undefined,
      org: "t-1",
      project: "demo",
      checked: validateChapter(source, "native"),
    });
    const hrefs = linksOf(source).map(resolve);
    expect(hrefs).toHaveLength(82);
    expect(hrefs.slice(0, 80).every((h) => h !== null)).toBe(true);
    expect(hrefs.slice(80)).toEqual([null, null]);
  });
});

describe("a loose document with no canonical path builds its links on the read's org segment", () => {
  const loose = (over: Partial<KbDocument> & { org_segment?: string | null }) =>
    ({
      id: 2,
      project: "demo",
      rel_path: "demo/2026-12-03-chapter-a.md",
      title: "Chapter A",
      date: "2026-12-03",
      version: 1,
      format: "native",
      source: chapterA(),
      markdown: "",
      canonical_path: null,
      org: { slug: null, name: "Personal" },
      ...over,
    }) as KbDocument;
  const settings = { size: 3, theme: "system" } as const;

  it("an org with no slug: every link resolves on the tenant id", async () => {
    app.getBook.mockResolvedValue(book(["a", "b"]));
    const out = await loadLooseReader({
      token: undefined,
      doc: loose({ org_segment: "t-1" }),
      v: null,
      settings,
    });
    expect(out.kind).toBe("reader");
    if (out.kind !== "reader") return;
    const hrefs = linksOf(chapterA()).map(out.reader.resolveRef);
    expect(hrefs.filter((h) => h === null)).toEqual([]);
    expect(app.getBook).toHaveBeenCalledWith(undefined, "t-1", "demo", "demo-book");
  });

  it("a read that names no org (an older backend) keeps every link missing", async () => {
    app.getBook.mockResolvedValue(book(["a", "b"]));
    const out = await loadLooseReader({
      token: undefined,
      doc: loose({ org: null }),
      v: null,
      settings,
    });
    if (out.kind !== "reader") throw new Error("not a reader");
    expect(linksOf(chapterA()).map(out.reader.resolveRef).every((h) => h === null)).toBe(true);
  });
});
