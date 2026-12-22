/**
 * P30.S13 — loading what the reader shell shows: a chapter of a book
 * (`/@{org}/{project}/books/{book}/{chapter}`) or a loose native / md document
 * (`/documents/{id}` and its pretty URL), as a `ReaderView` plus the checked chapter.
 *
 * Reads go through the existing BFF seams with the reader's OPTIONAL token, so a
 * private or missing target is the same constant 404 for everyone (404-never-403):
 * every miss ends in `notFound()` with no word about why.
 *
 *  - the book (`getBook`, S2) names the chapters and each chapter's live variants;
 *  - the variant's document (`getDocument`) is the source, and `?v=` reads an older
 *    version (`getDocumentVersion`, which 404s for the CURRENT number — an unreadable
 *    or unknown `?v=` falls back to the newest, not to an error);
 *  - a member's per-chapter state (`getReaderBook`, S8) fills the Contents sheet's
 *    "Started · 38%" lines. It DEGRADES: a fault there never takes down the chapter.
 *
 * Links: `chapter:` and `doc:` references are pre-resolved here with the reader's
 * token and handed to the pipeline as `resolveRef` (OQ50), so a target the reader
 * cannot open stays a missing link and nothing about it leaks.
 */
import "server-only";

import { cache } from "react";
import { cookies } from "next/headers";
import { notFound } from "next/navigation";

import { CHAPTER, SITE } from "@/content";
import {
  getBook,
  getDocument,
  getDocumentVersion,
  getDocumentVersions,
  resolveDocument,
} from "@/lib/knowledge/app";
import { followOrg } from "@/lib/follow-org-server";
import { ApiError } from "@/lib/knowledge/client";
import {
  docStem,
  getReaderBook,
  getReaderChapter,
  getReaderDoc,
  type KbReaderBook,
  type KbVariantState,
} from "@/lib/knowledge/reader";
import type {
  KbAsset,
  KbBook,
  KbBookChapter,
  KbBookVariant,
  KbDocument,
} from "@/lib/knowledge/types";
import {
  validateChapter,
  type ChapterRef,
  type CheckedChapter,
  type DocRef,
} from "@/lib/native";
import { displayText } from "@/lib/native/display-text";
import { headingSlug, IdRegistry } from "@/lib/native/ids";
import { plainText } from "@/lib/native/parse";
import { planTerms } from "@/lib/native/terms";
import { parseReaderCookie, type ReaderSettings } from "@/lib/reader-cookie";
import {
  bookHref,
  documentOrgSegment,
  readerHref,
  type ReaderTarget,
} from "@/lib/reader-href";
import { viewerTimeZone } from "@/lib/time-zone";

import { languageName } from "./language";
import { chromeLangOf, loadNotes } from "./notes-load";
import { loadQuizSaved, type QuizSaved } from "./quiz-saved";
import type {
  ChapterRow,
  ReaderHeading,
  ReaderLanguage,
  ReaderNotes,
  ReaderProgress,
  ReaderVersions,
  ReaderView,
  TranslationSource,
  VersionRow,
} from "./types";

/**
 * The most distinct `chapter:` / `doc:` targets (chapters and documents, not links or sections) one
 * page resolves; a link to a target past it stays "missing".
 */
const MAX_RESOLVED_REFS = 40;

export interface LoadedReader {
  view: ReaderView;
  /** The checked chapter, rendered with `<ChapterView>`. */
  checked: CheckedChapter;
  /** The chapter or document id the asset relay and the links are keyed by. */
  docId: number;
  /**
   * A loose document's org's display name, as its read names it (P63, `KbDocument.org`): a visitor's way back
   * reads it (`documentBack`'s `names.org`). Null when the read carries none; absent on a chapter.
   */
  orgName?: string | null;
  assets: Record<string, KbAsset> | null;
  /** `md` only: the document's absolute URL, which a relative link resolves against. */
  baseUrl?: string;
  resolveRef: (ref: ChapterRef | DocRef) => string | null;
  /**
   * A member's saved quiz answers as the blocks show them on return (P30.S19), keyed
   * `<block>--<item>`; empty when signed out or when none was read.
   */
  quiz: QuizSaved;
  /**
   * The annotation layer's data (P30.S20): the sections and a member's highlights and notes
   * resolved for the version on screen; null for a plain Markdown document.
   */
  notes: ReaderNotes | null;
}

/**
 * An html explainer (or an html version of a document). HTML explainers are retired (P101): sikstack.com
 * serves no user HTML, so the reader never frames one. It shows a short notice in the reader's own frame,
 * then the explainer's extracted text when it has one (`LegacyNotice`).
 */
export interface LoadedLegacy {
  view: ReaderView;
  /** The document id the view is keyed by. */
  docId: number;
  /** As `LoadedReader.orgName`: a loose document's org's display name (P63), or null. */
  orgName?: string | null;
  /** The explainer's readable text, as the server extracted it (one block per line); null when it has none. */
  text: string | null;
}

/** The result of loading: the reader (native and md), or an old html explainer's notice. */
export type ReaderLoad =
  | { kind: "reader"; reader: LoadedReader }
  | { kind: "legacy"; legacy: LoadedLegacy };

/**
 * The viewer's zone (D5) for a saved answer's day; UTC (undefined) outside a request, where there are no
 * cookies to read.
 */
async function quizZone(): Promise<string | undefined> {
  try {
    return viewerTimeZone(await cookies());
  } catch {
    return undefined;
  }
}

/** Map knowledge's miss statuses to `undefined`; anything else (an outage) rethrows. */
async function orMiss<T>(run: () => Promise<T>): Promise<T | undefined> {
  try {
    return await run();
  } catch (error) {
    if (
      error instanceof ApiError &&
      (error.status === 404 || error.status === 400)
    ) {
      return undefined;
    }
    throw error;
  }
}

export { languageName };

/**
 * A loose document carries no language (only a chapter's variants do), and the page
 * root is `lang="ko"`, so an English document would inherit Korean typography. Hangul
 * as a fifth or more of the letters in the title and the opening says `ko`; else `en`.
 */
export function guessLang(sample: string): string {
  const letters = sample.match(/\p{L}/gu)?.length ?? 0;
  const hangul = sample.match(/\p{Script=Hangul}/gu)?.length ?? 0;
  return letters > 0 && hangul / letters >= 0.2 ? "ko" : "en";
}

/** A chapter's default variant: English, else the first. */
function defaultVariant(chapter: KbBookChapter): KbBookVariant | undefined {
  return chapter.variants.find((v) => v.lang === "en") ?? chapter.variants[0];
}

/** The `{org}` of a canonical path `/@{org}/…`, or null. */
function orgOfPath(path: string | null | undefined): string | null {
  const m = /^\/@([^/]+)\//.exec(path ?? "");
  if (!m) return null;
  try {
    return decodeURIComponent(m[1]);
  } catch {
    return m[1];
  }
}

/**
 * "Older translation": this variant was translated from a source version, and the source
 * has since moved on. Only on the translation's CURRENT version (`translated_from`
 * describes that version, so an archived one cannot be judged).
 */
function staleSourceOf(
  chapter: KbBookChapter,
  variant: KbBookVariant,
  current: boolean,
): TranslationSource | null {
  const from = variant.translated_from;
  if (!current || !from) return null;
  const source = chapter.variants.find((v) => v.lang === from.lang);
  if (!source || source.version <= from.version) return null;
  return {
    lang: source.lang,
    label: languageName(source.lang),
    from: from.version,
    newest: source.version,
  };
}

/**
 * The chapter's h2s and h3s, for "In this chapter" and the Contents sheet. A heading's text is its
 * display text (P39-hk.F4, OQ10: an inline formula as its linear text; its id is unchanged, the
 * slug of its plain text). OQ16: the Glossary h2 the renderer draws for the glossary block
 * (`render.tsx` `glossary`: the block's id, `CHAPTER.terms.glossary`) is listed at the block's
 * place, like any h2, wherever the renderer draws it: a native chapter not refused whose glossary
 * block is not refused and holds an entry. It counts toward the Toc's two-h2 threshold like any h2.
 * P39-hk.F6: the Glossary entry carries the h2's own `lang`, the renderer's `chromeLang` for the
 * chapter's language `lang` (English in a chapter that is not English, none otherwise).
 */
export function headingsOf(
  checked: CheckedChapter,
  lang?: string,
): ReaderHeading[] {
  // `render.tsx` `chromeLang`: the words the reader writes around a term are English in every chapter.
  const chrome = chromeLangOf(lang);
  const shown =
    checked.format === "md" || checked.refused
      ? []
      : checked.blocks.flatMap((e) => (e.block && !e.refused ? [e.block] : []));
  const glossary = planTerms(shown).terms.size > 0 ? new Set(shown) : null;
  const out: ReaderHeading[] = [];
  for (const block of checked.tree.blocks) {
    if (
      block.type === "heading" &&
      block.id &&
      (block.level === 2 || block.level === 3)
    ) {
      out.push({
        id: block.id,
        level: block.level,
        text: displayText(block.content),
      });
    } else if (block.type === "glossary" && glossary?.has(block)) {
      out.push({
        id: block.id ?? "glossary",
        level: 2,
        text: CHAPTER.terms.glossary,
        ...(chrome ? { lang: chrome } : {}),
      });
    }
  }
  return out;
}

/**
 * A loose Markdown document's sections (P63-fk.S27): the md parse gives no heading an id, so
 * `headingsOf` listed none and the head had no "In this document" and no fold. Each top-level
 * h2, h3 and h4 (the levels a native chapter ids) gets the id the native parse would assign it
 * (`parse.ts` `assign`: `headingSlug` of its plain text, de-duplicated by `IdRegistry.assignSlug`,
 * a heading with no ASCII slug numbered `s-N`), in source order. A heading whose text is blank
 * gets none, so it is never a list entry. Only the loose reader asks for this; every other caller
 * of the md parse keeps its id-less tree. Mutates `checked` (its blocks are the tree's objects).
 */
export function idMarkdownHeadings(checked: CheckedChapter): void {
  if (checked.format !== "md") return;
  const ids = new IdRegistry();
  for (const block of checked.tree.blocks) {
    if (block.type !== "heading" || block.level < 2 || block.level > 4)
      continue;
    const text = plainText(block.content);
    if (!text.trim()) continue;
    const slug = headingSlug(text);
    block.id = slug ? ids.assignSlug(slug) : ids.assignNumbered("s");
  }
}

/** The pieces of one document the reader renders. */
interface NativeBody {
  format: "native" | "md";
  text: string;
  assets: Record<string, KbAsset> | null;
  title: string;
  version: number;
  /** `YYYY-MM-DD`, the version's publication date. */
  date: string;
  /** The version's own publish time (P63): `published`, else `date`. */
  published: string;
  bestEffort: boolean;
}

/** An html version: retired (P101), shown as a notice and its extracted text, never framed. */
interface HtmlBody {
  format: "html";
  title: string;
  /** The server's extracted plain text (`markdown` on an html read). */
  text: string;
  version: number;
  date: string;
  published: string;
  bestEffort: boolean;
}

/** What a read carries of one version's dates: its document's date and its own publish time. */
interface Dated {
  date: string;
  published?: string | null;
  published_best_effort?: boolean;
}

/**
 * A version's own publish time (P63, D171-qk): the `published` its header carries (the server's
 * stamp, or a one-time best-effort fill), else the document's date, as before the stamp existed.
 */
export function versionDate(read: Dated): {
  date: string;
  bestEffort: boolean;
} {
  return read.published
    ? { date: read.published, bestEffort: !!read.published_best_effort }
    : { date: read.date ?? "", bestEffort: false };
}

type Body = NativeBody | HtmlBody;

/**
 * The body at a version. `v` below the current number reads that archived version;
 * the current number, an unreadable one and a bad value all read the current body.
 * An html version is the notice's (`format: "html"`: its extracted text, nothing to render here).
 *
 * `strict` (a loose Markdown or native document, P63-fk.S12: an earlier version is a state of the page,
 * `?v=n`): a version that does not exist, above the newest, below 1 or missing from the archive, is
 * `notFound()` (Document not found) instead of the current body. The chapter route never passes it.
 */
async function readBody(
  token: string | undefined,
  doc: KbDocument,
  v: number | null,
  strict = false,
): Promise<Body> {
  if (strict && v !== null && (v < 1 || v > doc.version)) notFound();
  if (v !== null && v >= 1 && v < doc.version) {
    const old = await orMiss(() => getDocumentVersion(token, doc.id, v));
    if (!old && strict) notFound();
    if (old) {
      const own = versionDate(old);
      if (old.format === "html") {
        return {
          format: "html",
          title: old.title,
          text: old.markdown ?? "",
          version: v,
          date: old.date,
          published: own.date,
          bestEffort: own.bestEffort,
        };
      }
      return toBody(
        old.format,
        old.source,
        old.markdown,
        old.assets,
        old.title,
        v,
        old.date,
        own,
      );
    }
  }
  const own = versionDate(doc);
  if (doc.format === "html") {
    return {
      format: "html",
      title: doc.title,
      text: doc.markdown ?? "",
      version: doc.version,
      date: doc.date,
      published: own.date,
      bestEffort: own.bestEffort,
    };
  }
  return toBody(
    doc.format,
    doc.source,
    doc.markdown,
    doc.assets,
    doc.title,
    doc.version,
    doc.date,
    own,
  );
}

function toBody(
  format: "md" | "native",
  source: string | null | undefined,
  markdown: string | undefined,
  assets: Record<string, KbAsset> | null | undefined,
  title: string,
  version: number,
  date: string,
  own: { date: string; bestEffort: boolean },
): NativeBody {
  // A native document is rendered from its stored file; if the read carried none
  // (an older backend), its plain-text projection is shown as md rather than nothing.
  if (format === "native" && source) {
    return {
      format: "native",
      text: source,
      assets: assets ?? null,
      title,
      version,
      date,
      published: own.date,
      bestEffort: own.bestEffort,
    };
  }
  return {
    format: "md",
    text: markdown ?? "",
    assets: null,
    title,
    version,
    date,
    published: own.date,
    bestEffort: own.bestEffort,
  };
}

// --- progress, versions, the next chapter's lede (P30.S15) --------------------------

/**
 * A member's saved progress from the variant read. `resume` is offered on the newest
 * version only, and only when it has a place to return to: a mapped section, or a
 * fraction past the very top. A chapter marked unread was reset to the top
 * (`block_id: null`, fraction 0), so it has none and opens at the top. (The pill is
 * for a STARTED chapter; a finished one is landed only by a language switch's link.)
 */
function progressOf(
  state: KbVariantState | null,
  onNewest: boolean,
): ReaderProgress {
  if (!state) {
    return {
      state: "unopened",
      finishedVersion: null,
      maxFraction: 0,
      resume: null,
    };
  }
  const r = state.resume;
  const hasPlace = !!r && (r.block_id !== null || r.fraction > 0.01);
  return {
    state: state.chapter.state,
    finishedVersion: state.chapter.finished_version,
    maxFraction: state.position?.max_fraction ?? 0,
    resume:
      onNewest && r && hasPlace
        ? { block: r.block_id, fraction: r.fraction }
        : null,
  };
}

/**
 * The Version history sheet's rows (§14): the live version first, then the superseded
 * ones newest first. The index does not carry an archived version's `translated_from`,
 * so "Translated from English v1" is shown on the current row only. `ok: false` is the
 * sheet's own "Unavailable" state: a fault here never takes down the chapter.
 */
async function loadVersions(
  token: string | undefined,
  doc: KbDocument,
  lang: string,
  from: { lang: string; version: number } | null,
): Promise<ReaderVersions> {
  const label = languageName(lang);
  const current: VersionRow = {
    n: doc.version,
    ...versionDate(doc),
    from: from
      ? { label: languageName(from.lang), version: from.version }
      : null,
  };
  if (doc.version <= 1) return { ok: true, label, rows: [current] };
  try {
    const page = await getDocumentVersions(token, doc.id);
    const older: VersionRow[] = [...page.versions]
      .sort((a, b) => b.version - a.version)
      .map((v) => ({ n: v.version, ...versionDate(v), from: null }));
    return { ok: true, label, rows: [current, ...older] };
  } catch {
    return { ok: false, label, rows: [] };
  }
}

/** The next chapter's lede (its native header's `summary`), or null; never fails the page. */
async function nextSummary(
  token: string | undefined,
  docId: number,
): Promise<string | null> {
  try {
    const doc = await getDocument(token, docId);
    if (doc.format !== "native" || !doc.source) return null;
    return validateChapter(doc.source, "native").tree.summary || null;
  } catch {
    return null;
  }
}

// --- links: chapter: and doc: pre-resolved with the reader's token ------------------

/**
 * The target a reference reads: a chapter of a book, or a document. A link's language and section
 * are not part of it, so every section link into one chapter costs that chapter's one read.
 */
function targetKey(ref: ChapterRef | DocRef): string {
  return ref.kind === "chapter"
    ? `c|${ref.project ?? ""}|${ref.book}|${ref.key}`
    : `d|${ref.project ?? ""}|${ref.slug}`;
}

/** A resolved target: a live chapter (with its languages, for `?lang=`), or a document's href. */
type Target =
  | {
      kind: "chapter";
      project: string;
      book: string;
      chapter: string;
      langs: ReadonlySet<string>;
    }
  | { kind: "document"; href: string };

export async function buildResolver(opts: {
  token: string | undefined;
  /** The org segment hrefs are built on; null = no way to address another document. */
  org: string | null;
  project: string;
  /** The book already in hand, so a link into it needs no second read. */
  here?: KbBook;
  checked: CheckedChapter;
}): Promise<(ref: ChapterRef | DocRef) => string | null> {
  const { token, org, project, here, checked } = opts;
  if (!org) return () => null;

  // At most MAX_RESOLVED_REFS distinct targets; any number of links, sections and languages
  // into a resolved target resolve with it.
  const wanted = new Map<string, ChapterRef | DocRef>();
  for (const rec of checked.parse.refs) {
    if (rec.image) continue;
    if (rec.ref.kind !== "chapter" && rec.ref.kind !== "doc") continue;
    const key = targetKey(rec.ref);
    if (!wanted.has(key) && wanted.size < MAX_RESOLVED_REFS) {
      wanted.set(key, rec.ref);
    }
  }

  const books = new Map<string, Promise<KbBook | undefined>>();
  if (here) books.set(`${here.project}/${here.slug}`, Promise.resolve(here));
  const bookOf = (p: string, b: string) => {
    const k = `${p}/${b}`;
    let hit = books.get(k);
    if (!hit) {
      hit = orMiss(() => getBook(token, org, p, b)).catch(() => undefined);
      books.set(k, hit);
    }
    return hit;
  };

  const targets = new Map<string, Target | null>();
  await Promise.all(
    [...wanted.entries()].map(async ([key, ref]) => {
      try {
        const p = ref.project ?? project;
        if (ref.kind === "chapter") {
          const found = await bookOf(p, ref.book);
          const chapter = found?.chapters.find((c) => c.key === ref.key);
          targets.set(
            key,
            found && chapter && chapter.variants.length > 0
              ? {
                  kind: "chapter",
                  project: p,
                  book: found.slug,
                  chapter: chapter.key,
                  langs: new Set(chapter.variants.map((v) => v.lang)),
                }
              : null,
          );
        } else {
          const target = await orMiss(() =>
            resolveDocument(token, org, p, ref.slug),
          );
          targets.set(
            key,
            target
              ? {
                  kind: "document",
                  href: readerHref({
                    kind: "document",
                    id: target.id,
                    canonicalPath: target.canonical_path,
                  }),
                }
              : null,
          );
        }
      } catch {
        // Any fault is a missing link: the page never fails over a link.
        targets.set(key, null);
      }
    }),
  );
  return (ref) => {
    const target = targets.get(targetKey(ref));
    if (!target) return null;
    if (target.kind === "document") return target.href;
    if (ref.kind !== "chapter") return null;
    const lang = ref.lang && target.langs.has(ref.lang) ? ref.lang : null;
    return readerHref(
      {
        kind: "chapter",
        org,
        project: target.project,
        book: target.book,
        chapter: target.chapter,
      },
      { lang, section: ref.id },
    );
  };
}

// --- an old html explainer (retired, P101) ------------------------------------------------

/** The explainer's extracted text, or null when it has none (an empty or whitespace-only read). */
function textOf(text: string): string | null {
  return text.trim() === "" ? null : text;
}

// --- a chapter of a book --------------------------------------------------------------

export async function loadChapterReader(args: {
  token: string | undefined;
  /** The `{org}` of the URL, without its `@`. */
  org: string;
  project: string;
  book: string;
  chapter: string;
  lang: string | null;
  v: number | null;
  settings: ReaderSettings;
}): Promise<ReaderLoad> {
  const { token, project, settings } = args;
  const book = await orMiss(() => getBook(token, args.org, project, args.book));
  if (!book) {
    // Cross-org links: a member's miss on a chapter another of their orgs holds switches to that org first.
    if (token)
      await followOrg({
        kind: "chapter",
        org: args.org,
        project,
        book: args.book,
        chapter: args.chapter,
      });
    notFound();
  }

  // Hrefs are built on the canonical org (the slug when the tenant has one), even
  // when the reader arrived on the tenant-id path.
  const org = orgOfPath(book.canonical_path) ?? args.org;
  const live = book.chapters.filter((c) => c.variants.length > 0);
  const idx = live.findIndex((c) => c.key === args.chapter);
  if (idx < 0) notFound();
  const chapter = live[idx];
  const fallback = defaultVariant(chapter);
  const variant =
    (args.lang && chapter.variants.find((v) => v.lang === args.lang)) ||
    fallback;
  if (!variant) notFound();

  // An html variant (or an html version of it) is an old explainer: its notice, never a frame (P101).
  const doc = await orMiss(() => getDocument(token, variant.doc_id));
  if (!doc) notFound();
  const body = await readBody(token, doc, args.v);
  const legacy = body.format === "html";

  const target: ReaderTarget = {
    kind: "chapter",
    org,
    project,
    book: book.slug,
    chapter: chapter.key,
  };
  const checked =
    body.format === "html" ? null : validateChapter(body.text, body.format);

  // A member's state: degrade, never fail the chapter over it. The book read fills the
  // chapter list; the variant read carries this chapter's progress and `resume`; the
  // history and the next chapter's lede are read alongside (none can fail the page).
  const nextRow = live[idx + 1];
  const nextPick = nextRow
    ? (nextRow.variants.find((v) => v.lang === variant.lang) ??
      defaultVariant(nextRow))
    : undefined;
  const [state, variantState, versions, nextLede] = await Promise.all([
    token
      ? getReaderBook(token, org, project, book.slug).catch(() => null)
      : Promise.resolve<KbReaderBook | null>(null),
    token
      ? getReaderChapter(
          token,
          { org, project, book: book.slug, key: chapter.key },
          variant.lang,
          undefined,
          // An older version on screen: its annotations resolve for it (P30.S20).
          body.version < doc.version ? body.version : undefined,
        ).catch(() => null)
      : Promise.resolve<KbVariantState | null>(null),
    loadVersions(token, doc, variant.lang, variant.translated_from),
    !legacy && nextPick && nextPick.format !== "html"
      ? nextSummary(token, nextPick.doc_id)
      : Promise.resolve<string | null>(null),
  ]);
  const stateOf = new Map((state?.chapters ?? []).map((c) => [c.key, c]));

  const rows: ChapterRow[] = live.map((c, i) => {
    const pick =
      c.variants.find((v) => v.lang === variant.lang) ?? defaultVariant(c)!;
    const own = defaultVariant(c)!;
    const st = stateOf.get(c.key);
    return {
      key: c.key,
      n: i + 1,
      title: pick.title,
      lang: pick.lang,
      format: pick.format === "html" ? "legacy" : pick.format,
      href: readerHref(
        {
          kind: "chapter",
          org,
          project,
          book: book.slug,
          chapter: c.key,
        },
        { lang: pick.lang === own.lang ? null : pick.lang },
      ),
      current: i === idx,
      ...(st
        ? {
            state: st.state,
            percent: st.position
              ? Math.round(st.position.max_fraction * 100)
              : 0,
            updated: st.updated,
          }
        : {}),
    };
  });

  const neighbour = (row: ChapterRow | undefined, summary?: string | null) =>
    row
      ? {
          title: row.title,
          lang: row.lang,
          href: row.href,
          n: row.n,
          ...(summary ? { summary } : {}),
        }
      : undefined;

  const langs: ReaderLanguage[] = [...chapter.variants]
    .sort((a, b) => a.lang.localeCompare(b.lang))
    .map((v) => ({ lang: v.lang, label: languageName(v.lang) }));

  const view: ReaderView = {
    kind: "chapter",
    member: !!token,
    title: body.title,
    lang: variant.lang,
    langs,
    version: body.version,
    newest: doc.version,
    summary: checked?.tree.summary ?? null,
    date: body.date,
    published: body.published,
    publishedBestEffort: body.bestEffort,
    project,
    staleSource: staleSourceOf(chapter, variant, body.version === doc.version),
    target,
    write: { org, project, doc: docStem(project, variant.rel_path) },
    progress: token
      ? progressOf(variantState, body.version === doc.version)
      : null,
    versions,
    book: {
      title: book.title,
      backHref: bookHref({ org, project, book: book.slug }),
      n: idx + 1,
      total: live.length,
      prev: neighbour(rows[idx - 1]),
      next: neighbour(rows[idx + 1], nextLede),
      chapters: rows,
      finished: state ? state.progress.finished : null,
    },
    headings: checked ? headingsOf(checked, variant.lang) : [],
    settings,
  };

  if (body.format === "html" || !checked) {
    return {
      kind: "legacy",
      legacy: {
        view,
        docId: doc.id,
        text: body.format === "html" ? textOf(body.text) : null,
      },
    };
  }

  const resolveRef = await buildResolver({
    token,
    org,
    project,
    here: book,
    checked,
  });

  const quiz = await loadQuizSaved({
    token,
    attempts: variantState?.quiz ?? [],
    checked,
    project,
    here: {
      stem: docStem(project, variant.rel_path),
      lang: variant.lang,
      version: body.version,
      docId: doc.id,
      newest: doc.version,
    },
    loose: false,
    variants: chapter.variants
      .filter((v) => v.lang !== variant.lang && v.format === "native")
      .map((v) => ({
        stem: docStem(project, v.rel_path),
        docId: v.doc_id,
        version: v.version,
      })),
    langName: languageName,
    timeZone: await quizZone(),
  }).catch((): QuizSaved => ({}));

  return {
    kind: "reader",
    reader: {
      view,
      checked,
      docId: doc.id,
      assets: body.assets,
      baseUrl:
        body.format === "md"
          ? `${SITE.url}${doc.canonical_path ?? `/documents/${doc.id}`}`
          : undefined,
      resolveRef,
      quiz,
      notes: loadNotes(checked, variantState, variant.lang),
    },
  };
}

// --- a loose document -------------------------------------------------------------------

/**
 * A loose document that the page has already read (by id or by its pretty URL): native
 * and md in the reader with no book navigation, noun "document", back to the library. An html one (or an
 * html version) is an old explainer (`kind: "legacy"`): retired in P101, it opens as a notice and its
 * extracted text in the reader's frame, never a frame of its HTML.
 */
export async function loadLooseReader(args: {
  token: string | undefined;
  doc: KbDocument;
  v: number | null;
  settings: ReaderSettings;
  /** The `{org}` of the URL read through (the pretty route), when it has one. */
  org?: string | null;
  /**
   * P63-fk.S12: `?v=` names a version that must exist (Document not found otherwise), for a Markdown or
   * native document; an html document keeps today's reading (the newest for a version it cannot read).
   */
  strictVersion?: boolean;
}): Promise<ReaderLoad> {
  const { token, doc, settings } = args;
  const body = await readBody(
    token,
    doc,
    args.v,
    !!args.strictVersion && doc.format !== "html",
  );
  // The canonical path's org, else the address's, else the owning org's slug or tenant id as the read
  // names it, so a document of an org with no slug still resolves its links and keeps its progress.
  const org =
    orgOfPath(doc.canonical_path) ??
    args.org ??
    documentOrgSegment(doc) ??
    null;
  const stem = docStem(doc.project, doc.rel_path);

  if (body.format === "html") {
    const variantState =
      token && org
        ? await getReaderDoc(
            token,
            { org, project: doc.project, doc: stem },
            undefined,
            body.version < doc.version ? body.version : undefined,
          ).catch(() => null)
        : null;
    const lang = guessLang(`${body.title}\n${body.text.slice(0, 4000)}`);
    const versions = await loadVersions(token, doc, lang, null);
    const view: ReaderView = {
      kind: "loose",
      member: !!token,
      title: body.title,
      lang,
      langs: [],
      version: body.version,
      newest: doc.version,
      summary: null,
      date: body.date,
      published: body.published,
      publishedBestEffort: body.bestEffort,
      project: doc.project,
      staleSource: null,
      target: {
        kind: "document",
        id: doc.id,
        canonicalPath: doc.canonical_path,
      },
      write: org ? { org, project: doc.project, doc: stem } : null,
      progress:
        token && org
          ? progressOf(variantState, body.version === doc.version)
          : null,
      versions,
      book: null,
      headings: [],
      settings,
    };
    return {
      kind: "legacy",
      legacy: {
        view,
        docId: doc.id,
        orgName: doc.org?.name || null,
        text: textOf(body.text),
      },
    };
  }

  const checked = validateChapter(body.text, body.format);
  idMarkdownHeadings(checked);
  const lang = guessLang(`${body.title}\n${body.text.slice(0, 4000)}`);
  // The member's saved progress and the history, beside the link resolution. `org` is
  // the slug or the tenant id (the read's `org_segment`); a read that names
  // neither (an older backend) has nowhere to address a save, so that reader keeps no progress.
  const [resolveRef, variantState, versions] = await Promise.all([
    buildResolver({ token, org, project: doc.project, checked }),
    token && org
      ? getReaderDoc(
          token,
          { org, project: doc.project, doc: stem },
          undefined,
          body.version < doc.version ? body.version : undefined,
        ).catch(() => null)
      : Promise.resolve<KbVariantState | null>(null),
    loadVersions(token, doc, lang, null),
  ]);

  const quiz = await loadQuizSaved({
    token,
    attempts: variantState?.quiz ?? [],
    checked,
    project: doc.project,
    here: {
      stem,
      lang,
      version: body.version,
      docId: doc.id,
      newest: doc.version,
    },
    loose: true,
    variants: [],
    langName: languageName,
    timeZone: await quizZone(),
  }).catch((): QuizSaved => ({}));

  const view: ReaderView = {
    kind: "loose",
    member: !!token,
    title: body.title,
    lang,
    langs: [],
    version: body.version,
    newest: doc.version,
    summary: checked.tree.summary,
    date: body.date,
    published: body.published,
    publishedBestEffort: body.bestEffort,
    project: doc.project,
    staleSource: null,
    target: {
      kind: "document",
      id: doc.id,
      canonicalPath: doc.canonical_path,
    },
    write: org ? { org, project: doc.project, doc: stem } : null,
    progress:
      token && org
        ? progressOf(variantState, body.version === doc.version)
        : null,
    versions,
    book: null,
    headings: headingsOf(checked, lang),
    settings,
  };
  return {
    kind: "reader",
    reader: {
      view,
      checked,
      docId: doc.id,
      orgName: doc.org?.name || null,
      assets: body.assets,
      baseUrl:
        body.format === "md"
          ? `${SITE.url}${doc.canonical_path ?? `/documents/${doc.id}`}`
          : undefined,
      resolveRef,
      quiz,
      notes: loadNotes(checked, variantState, lang),
    },
  };
}

/**
 * `loadChapterReader`, deduped per request for `generateMetadata` (the page <title>
 * is the chapter's title) and the page itself: the knowledge client is `no-store`, so
 * without this the title would cost a second set of upstream reads. Every argument is
 * a primitive (React's `cache` keys on identity); the settings arrive as the raw
 * cookie value.
 */
export const loadChapterReaderOnce = cache(
  async (
    token: string | undefined,
    org: string,
    project: string,
    book: string,
    chapter: string,
    lang: string | null,
    v: number | null,
    cookie: string | undefined,
  ): Promise<ReaderLoad> =>
    loadChapterReader({
      token,
      org,
      project,
      book,
      chapter,
      lang,
      v,
      settings: parseReaderCookie(cookie),
    }),
);
