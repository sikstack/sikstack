import "server-only";

import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

import { validateChapter } from "@/lib/native";
import type { ChapterRef, DocRef } from "@/lib/native";
import { DEFAULT_READER_SETTINGS } from "@/lib/reader-cookie";
import { bookHref, readerHref, type ReaderTarget } from "@/lib/reader-href";
import { languageName } from "@/lib/reader/language";
import { headingsOf, type LoadedLegacy, type LoadedReader, type ReaderLoad } from "@/lib/reader/load";
import { loadNotes } from "@/lib/reader/notes-load";
import type { ReaderBook, ReaderView, ReaderVersions } from "@/lib/reader/types";
import type { ItemShare } from "@/lib/sharing/model";

/**
 * The reader pages' data (P122's design of the Library's reader). Made, all of it: no API was recorded (the brief asks
 * for new samples, of no real project). The three texts are native documents written for this design
 * (`data/sample/reader/*.md`), checked and read by production's own pipeline (`validateChapter`, `headingsOf`,
 * `loadNotes`), so the body is what `ChapterBody` draws of a stored file. What the reads around a text would answer
 * (the book and its chapters, the versions, a member's progress, the sharing state) is made here, in the shapes
 * `src/lib/reader/load.ts` builds (`loadLooseReader`, `loadChapterReader`). Server-only: build time.
 */
const HERE = existsSync(path.join(process.cwd(), "design", "next.config.ts"))
  ? path.join(process.cwd(), "design")
  : process.cwd();

export const READER_ORG = { slug: "sample", name: "Sample org" };
export const READER_PROJECT = "web-basics";

interface SampleDoc {
  id: number;
  file: string;
  /** The document's stem `<date>-<slug>`. */
  stem: string;
  date: string;
  published: string;
}

/** The two loose documents, by id: Korean first (the page's entry). */
export const SAMPLE_DOCUMENTS: readonly SampleDoc[] = [
  { id: 9001, file: "ko-http-cache.md", stem: "2026-11-28-http-cache", date: "2026-11-28", published: "2026-11-28T05:20:00Z" },
  { id: 9002, file: "en-btree-index.md", stem: "2026-11-30-btree-index", date: "2026-11-30", published: "2026-11-30T02:10:00Z" },
];

/** The book of the sample chapter, and its chapters in order; the second is the one the design draws. */
export const SAMPLE_BOOK: {
  slug: string;
  title: string;
  chapters: readonly { key: string; title: string; summary?: string }[];
} = {
  slug: "web-performance",
  title: "웹 성능 첫걸음",
  chapters: [
    { key: "measuring", title: "느리다는 것은 무엇인가" },
    { key: "rendering", title: "브라우저가 페이지를 그리는 순서" },
    { key: "priorities", title: "무엇부터 고칠 것인가", summary: "측정한 숫자와 렌더링 순서를 바탕으로, 가장 적은 일로 가장 큰 차이를 만드는 순서를 정합니다." },
  ],
};
export const SAMPLE_CHAPTER = { key: "rendering", id: 9010, file: "ko-rendering-chapter.md", stem: "2026-12-01-rendering", date: "2026-12-01", published: "2026-12-01T01:00:00Z" };

function sampleText(file: string): { text: string; title: string; lang: string } {
  const text = readFileSync(path.join(HERE, "data", "sample", "reader", file), "utf8");
  const head = /^---\n([\s\S]*?)\n---\n/.exec(text)?.[1] ?? "";
  const field = (name: string) => new RegExp(`^${name}:\\s*"?(.*?)"?\\s*$`, "m").exec(head)?.[1] ?? "";
  const title = field("title");
  const lang = field("lang");
  if (!title || !lang) throw new Error(`design: ${file} has no title or lang in its header`);
  return { text, title, lang };
}

/** The checked text, as the loader's `validateChapter` gives it. A sample the native format refuses fails the build. */
function checkedSample(file: string) {
  const { text, title, lang } = sampleText(file);
  const checked = validateChapter(text, "native");
  if (checked.refused || checked.violations.length > 0) {
    const lines = checked.violations.map((v) => `  ${file}:${v.line} ${v.code} ${v.message}`).join("\n");
    throw new Error(`design: ${file} is not a valid native document\n${lines}`);
  }
  return { checked, title, lang };
}

/** No `chapter:` or `doc:` link in the samples: nothing resolves. */
const resolveRef = (ref: ChapterRef | DocRef): string | null => {
  void ref;
  return null;
};

function versions(lang: string, newest: number, dates: readonly string[]): ReaderVersions {
  return {
    ok: true,
    label: languageName(lang),
    rows: dates.slice(0, newest).map((date, i) => ({ n: newest - i, date, from: null })),
  };
}

export type Viewer = "member" | "visitor";

/** A loose document's view, as `loadLooseReader` builds it; `version` under the newest is `?v=n`. */
function documentView(doc: SampleDoc, viewer: Viewer, version: number) {
  const { checked, title, lang } = checkedSample(doc.file);
  const member = viewer === "member";
  const newest = 3;
  // A visitor reads at the pretty address (the id page sends them on), a member at the id's.
  const target: ReaderTarget = {
    kind: "document",
    id: doc.id,
    canonicalPath: null,
  };
  const older = ["2026-11-21T08:00:00Z", "2026-11-14T08:00:00Z"];
  const view: ReaderView = {
    kind: "loose",
    member,
    title,
    lang,
    langs: [],
    version,
    newest,
    summary: checked.tree.summary,
    date: doc.date,
    published: version === newest ? doc.published : older[newest - version - 1],
    project: READER_PROJECT,
    staleSource: null,
    target,
    write: { org: READER_ORG.slug, project: READER_PROJECT, doc: doc.stem },
    progress: member ? { state: "unopened", finishedVersion: null, maxFraction: 0, resume: null } : null,
    versions: versions(lang, newest, [doc.published, ...older]),
    book: null,
    headings: headingsOf(checked, lang),
    settings: DEFAULT_READER_SETTINGS,
  };
  return { checked, view, lang };
}

function sampleDoc(id: number): SampleDoc {
  const doc = SAMPLE_DOCUMENTS.find((d) => d.id === id);
  if (!doc) throw new Error(`design: no sample document ${id}`);
  return doc;
}

/** The document in the reader (`loadLooseReader`'s `kind: "reader"`). */
export function loadSampleDocument(id: number, viewer: Viewer, version = 3): ReaderLoad {
  const doc = sampleDoc(id);
  const { checked, view, lang } = documentView(doc, viewer, version);
  const reader: LoadedReader = {
    view,
    checked,
    docId: doc.id,
    orgName: READER_ORG.name,
    assets: null,
    resolveRef,
    quiz: {},
    notes: loadNotes(checked, null, lang),
  };
  return { kind: "reader", reader };
}

/** The same document as an old html explainer's notice (`loadLooseReader`'s `kind: "legacy"`): its title, and a
 * few lines of extracted text made from the sample's first section. */
export function loadSampleLegacyDocument(id: number): ReaderLoad {
  const doc = sampleDoc(id);
  const { view } = documentView(doc, "member", 3);
  const legacy: LoadedLegacy = {
    view: { ...view, summary: null, headings: [] },
    docId: doc.id,
    orgName: READER_ORG.name,
    text: LEGACY_TEXT[view.lang] ?? LEGACY_TEXT.en,
  };
  return { kind: "legacy", legacy };
}

/** A member's sharing switch for a sample document (`KbDocument.share`, made). */
export const SAMPLE_SHARE: ItemShare = { state: "members", kind: "doc", url: null, can_publish: true };

/** An old explainer's extracted text, one block a line (`LoadedLegacy.text`), made from the samples' openings. */
const LEGACY_TEXT: Record<string, string> = {
  ko: [
    "웹 페이지 하나를 여는 데 필요한 요청은 보통 수십 개에서 수백 개입니다. 그 가운데 대부분은 어제도 받았고 내일도 똑같이 받을 파일입니다.",
    "HTTP 캐시는 이런 응답의 사본을 요청하는 쪽 가까이에 두었다가, 같은 요청이 다시 오면 서버까지 가지 않고 그 사본으로 답하는 장치입니다.",
    "문제는 사본을 언제까지 믿어도 되는가입니다. 너무 오래 믿으면 사용자는 고친 버그를 계속 보게 되고, 너무 짧게 믿으면 캐시를 둔 의미가 없습니다.",
  ].join("\n"),
  en: [
    "A table is stored as a pile of pages in no useful order. To answer a query on one customer, a database with no index has one option: read every page and test every row.",
    "An index is a second, much smaller structure that is kept in order. It holds the indexed values and, beside each one, the place of its row in the table.",
    "Because it is sorted, the database can search it the way you search a dictionary: open near the middle, see which half the word is in, and repeat.",
  ].join("\n"),
};

const chapterTarget = (key: string): ReaderTarget => ({
  kind: "chapter",
  org: READER_ORG.slug,
  project: READER_PROJECT,
  book: SAMPLE_BOOK.slug,
  chapter: key,
});

/** The sample chapter's address parts, as the route's params hold them (`@` and the org's slug). */
export const CHAPTER_PARAMS = {
  org: `@${READER_ORG.slug}`,
  project: READER_PROJECT,
  book: SAMPLE_BOOK.slug,
  chapter: SAMPLE_CHAPTER.key,
};

/** The paths the reader pages link to and the design does not draw (`away.ts`): the book, its other chapters, the
 * book's notes, the libraries, and the sign-in a visitor's Sign in to save opens. */
export function readerAwayPaths(): string[] {
  const book = bookHref({ org: READER_ORG.slug, project: READER_PROJECT, book: SAMPLE_BOOK.slug });
  return [
    book,
    ...SAMPLE_BOOK.chapters.filter((c) => c.key !== SAMPLE_CHAPTER.key).map((c) => readerHref(chapterTarget(c.key))),
    "/library",
    `/@${READER_ORG.slug}`,
    `/@${READER_ORG.slug}/${READER_PROJECT}`,
    `/@${READER_ORG.slug}/${READER_PROJECT}/notes/${SAMPLE_BOOK.slug}`,
    "/login",
  ];
}

function bookOf(viewer: Viewer): ReaderBook {
  const member = viewer === "member";
  const rows = SAMPLE_BOOK.chapters.map((c, i) => ({
    key: c.key,
    n: i + 1,
    title: c.title,
    lang: "ko",
    format: "native" as const,
    href: readerHref(chapterTarget(c.key)),
    current: c.key === SAMPLE_CHAPTER.key,
    // A member has finished the first chapter and started this one.
    ...(member ? (i === 0 ? { state: "finished" as const, percent: 100 } : i === 1 ? { state: "started" as const, percent: 0 } : { state: "unopened" as const, percent: 0 }) : {}),
  }));
  const at = rows.findIndex((r) => r.current);
  const prev = rows[at - 1];
  const next = rows[at + 1];
  return {
    title: SAMPLE_BOOK.title,
    backHref: bookHref({ org: READER_ORG.slug, project: READER_PROJECT, book: SAMPLE_BOOK.slug }),
    n: at + 1,
    total: rows.length,
    prev: prev ? { title: prev.title, lang: prev.lang, href: prev.href, n: prev.n } : undefined,
    next: next
      ? { title: next.title, lang: next.lang, href: next.href, n: next.n, summary: SAMPLE_BOOK.chapters[at + 1].summary ?? null }
      : undefined,
    chapters: rows,
    finished: member ? 1 : null,
  };
}

function chapterView(viewer: Viewer) {
  const c = SAMPLE_CHAPTER;
  const { checked, title, lang } = checkedSample(c.file);
  const member = viewer === "member";
  const view: ReaderView = {
    kind: "chapter",
    member,
    title,
    lang,
    langs: [{ lang, label: languageName(lang) }],
    version: 2,
    newest: 2,
    summary: checked.tree.summary,
    date: c.date,
    published: c.published,
    project: READER_PROJECT,
    staleSource: null,
    target: chapterTarget(c.key),
    write: { org: READER_ORG.slug, project: READER_PROJECT, doc: c.stem },
    progress: member ? { state: "started", finishedVersion: null, maxFraction: 0, resume: null } : null,
    versions: versions(lang, 2, [c.published, "2026-11-24T08:00:00Z"]),
    book: bookOf(viewer),
    headings: headingsOf(checked, lang),
    settings: DEFAULT_READER_SETTINGS,
  };
  return { checked, view, lang };
}

/** The chapter in the reader (`loadChapterReader`'s `kind: "reader"`), the second of the book's three. */
export function loadSampleChapter(viewer: Viewer): LoadedReader {
  const { checked, view, lang } = chapterView(viewer);
  return {
    view,
    checked,
    docId: SAMPLE_CHAPTER.id,
    assets: null,
    resolveRef,
    quiz: {},
    notes: loadNotes(checked, null, lang),
  };
}

/** The chapter as an old html explainer's notice (`loadChapterReader`'s `kind: "legacy"`). */
export function loadSampleLegacyChapter(): LoadedLegacy {
  const { view } = chapterView("member");
  return {
    view: { ...view, summary: null, headings: [] },
    docId: SAMPLE_CHAPTER.id,
    text: [
      "앞 장에서는 느리다는 것을 숫자로 재는 법을 다뤘습니다. 이 장은 그 숫자가 왜 그렇게 나오는지를 설명합니다.",
      "브라우저는 HTML을 받자마자 화면을 그리지 않습니다. 정해진 순서로 몇 가지 구조를 만든 다음에야 첫 픽셀을 찍습니다.",
    ].join("\n"),
  };
}
