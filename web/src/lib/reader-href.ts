/**
 * P30.S11 — the reader's URL builders, one place for S13 onwards to reuse.
 *
 * Every reader and book URL is built here, on the owner's org segment, so the
 * shape cannot drift between the reader, the book page, the library and the
 * "Sign in to save" round trip:
 *
 *   - a chapter: `/@{org}/{project}/books/{book}/{chapter}` (the route S13 adds;
 *     `01-reader` *Wiring*), with `?lang=` and `?v=` and a `#{block-id}`;
 *   - a book page: `/@{org}/{project}/books/{book}` (S2's `canonical_path`);
 *   - a loose document: the server's `canonical_path` when it has one, else
 *     `/documents/{id}` — the existing contract (`documents_api._canonical_path`),
 *     unchanged here.
 *
 * `{org}` is `orgSegment(tenant)`: the org slug, or the tenant id for a tenant
 * that has not claimed one (OQ26, the rule the retired graph set; the server's book and reader
 * routes resolve either). Deliberately NOT `server-only`: the reader's client
 * islands build these links too.
 */

import { loginHref } from "./next-path";

/** The part of a tenant the org segment is built from. */
export interface OrgOwner {
  id: string;
  slug?: string | null;
}

/**
 * The `{org}` of a reader URL, without the `@`: the tenant's org slug, or its id
 * when the slug is null or empty (`tenants.slug` is nullable with no backfill).
 */
export function orgSegment(tenant: OrgOwner): string {
  const slug = tenant.slug?.trim();
  return slug ? slug : tenant.id;
}

/** Where in the text to land. Each part is optional; omitted parts are omitted. */
export interface ReaderPlace {
  /** `?lang=`, the variant. Omit for the reader's default. */
  lang?: string | null;
  /** `?v=`, an older version. Omit (or pass null) for the newest. */
  version?: number | null;
  /** `#…`, a heading or block id. */
  section?: string | null;
  /**
   * `?note=`, a mark to land on (P30.S21): a highlight, a section note or a bookmark of the
   * reader's own, from the Notes sheet or the book's list. The page lands on it 32 px under
   * the top bar and shows a highlight open; an id it does not hold is ignored.
   */
  note?: string | null;
}

export type ReaderTarget =
  | {
      kind: "chapter";
      /** `orgSegment(owner)`: the slug or the tenant id, without the `@`. */
      org: string;
      project: string;
      book: string;
      chapter: string;
    }
  | {
      kind: "document";
      id: number | string;
      /** The server's `canonical_path` (`/@{org}/{project}/{slug}`), when it has one. */
      canonicalPath?: string | null;
    };

/**
 * One path segment. `@` is a legal path character and is left readable, exactly
 * like the pretty document route (`[org]/[project]/[slug]/page.tsx`).
 */
function seg(value: string): string {
  return encodeURIComponent(value).replaceAll("%40", "@");
}

/** `/@{org}/{project}/books/{book}` — the book page. */
export function bookHref(target: {
  org: string;
  project: string;
  book: string;
}): string {
  return `/@${seg(target.org)}/${seg(target.project)}/books/${seg(target.book)}`;
}

/**
 * The reader URL for a chapter or a loose document, at a language, version and
 * section. The query is `lang` then `v`; the section is the `#hash`.
 */
export function readerHref(
  target: ReaderTarget,
  place: ReaderPlace = {},
): string {
  let path: string;
  if (target.kind === "chapter") {
    path = `${bookHref(target)}/${seg(target.chapter)}`;
  } else {
    const canonical = target.canonicalPath;
    path =
      canonical && canonical.startsWith("/@")
        ? canonical
        : `/documents/${seg(String(target.id))}`;
  }

  const query = new URLSearchParams();
  if (place.lang) query.set("lang", place.lang);
  if (place.version != null) query.set("v", String(place.version));
  if (place.note) query.set("note", place.note);
  const qs = query.toString();
  const search = qs ? `?${qs}` : "";
  const hash = place.section ? `#${encodeURIComponent(place.section)}` : "";
  return `${path}${search}${hash}`;
}

/** What a document's detail read names of its owner. */
export interface DocumentOwner {
  canonical_path?: string | null;
  /** The owning org's slug and name (`GET /app/documents/{id}`'s `org`). */
  org?: { slug?: string | null } | null;
  /**
   * The owning org's segment in reader URLs, the detail read's `org_segment`: its slug, else its tenant id
   * (`orgSegment`'s rule). Absent from an older backend.
   */
  org_segment?: string | null;
}

/**
 * The org segment a document's links and its chapter URL are built on: its `canonical_path`'s `{org}` when it has
 * one, else the owning org's segment its detail read names (the slug, or the tenant id for an org with no slug: the
 * segment the book reader's own URL takes), else its slug. `null` when the read names none.
 */
export function documentOrgSegment(doc: DocumentOwner): string | null {
  const path = doc.canonical_path;
  if (path && path.startsWith("/@")) {
    const raw = path.split("/")[1]?.slice(1) ?? "";
    let org = raw;
    try {
      org = decodeURIComponent(raw);
    } catch {
      // keep the raw segment
    }
    if (org) return org;
  }
  const segment = doc.org_segment?.trim() || doc.org?.slug?.trim();
  return segment ? segment : null;
}

/**
 * P30.F4 (X4 / OQ183): where a document bound as a book chapter goes when it is opened by
 * its loose address (`/documents/{id}` or `/@{org}/{project}/{slug}`), or `null` when it
 * stays where it is (an unbound document, or one whose read names no org at all).
 *
 * The org is `documentOrgSegment`'s: the canonical path's, else the owning org's slug or tenant id, so a
 * chapter of an org with no slug goes to `/@{tenant-id}/{project}/books/…`, as the book reader addresses it.
 * The chapter URL is `readerHref`'s, with the incoming `?v=` and `?lang=` kept (the
 * variant's own language when the link named none); the browser carries the `#fragment`.
 * The caller redirects 307 (never permanent: a later unbinding must not stick in a cache).
 */
export function chapterRedirectHref(
  doc: DocumentOwner & {
    project: string;
    chapter?: { book: string; chapter_key: string; lang: string } | null;
  },
  query: { v?: number | null; lang?: string | null } = {},
): string | null {
  const chapter = doc.chapter;
  if (!chapter) return null;
  const org = documentOrgSegment(doc);
  if (!org) return null;
  return readerHref(
    {
      kind: "chapter",
      org,
      project: doc.project,
      book: chapter.book,
      chapter: chapter.chapter_key,
    },
    { lang: query.lang || chapter.lang, version: query.v ?? null },
  );
}

/** A loose document's `?lang=` as its pages read it: a language tag (the first, when repeated), else `null`. */
export function readerLangOf(raw: string | string[] | null | undefined): string | null {
  const l = Array.isArray(raw) ? raw[0] : raw;
  return l && /^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$/.test(l) ? l : null;
}

/** A loose document's `?v=` as its pages read it: up to six digits (the first, when repeated), else `null`. */
export function readerVersionOf(raw: string | string[] | null | undefined): number | null {
  const v = Array.isArray(raw) ? raw[0] : raw;
  return v && /^\d{1,6}$/.test(v) ? Number(v) : null;
}

function requestSearchParams(
  requestPath: string | null | undefined,
): URLSearchParams {
  try {
    if (requestPath) {
      return new URL(requestPath, "https://reader-href.invalid").searchParams;
    }
  } catch {
    // no query
  }
  return new URLSearchParams();
}

/**
 * The `/documents/{id}` return path for a signed-out visitor's `/login?next=` redirect,
 * preserving a valid positive `?v=<n>` so pinned preview links survive sign-in.
 */
export function documentLoginPath(id: number, v: number | null): string {
  return v !== null && Number.isInteger(v) && v >= 1
    ? `/documents/${id}?v=${v}`
    : `/documents/${id}`;
}

/**
 * `documentLoginPath` for a document layout, which gets no `searchParams` prop: reads `?v=`
 * from `REQUEST_PATH_HEADER` with the same `readerVersionOf` rules as the page.
 */
export function documentLoginPathFor(
  id: number,
  requestPath: string | null | undefined,
): string {
  const v = readerVersionOf(requestSearchParams(requestPath).getAll("v"));
  return documentLoginPath(id, v);
}

/**
 * `chapterRedirectHref` for a loose document's layout, which gets no query as props: `?v=` and `?lang=` read from the
 * request's path and query (`REQUEST_PATH_HEADER`, stamped by `src/proxy.ts`), exactly as the page reads them from
 * its `searchParams`. A missing or unreadable path reads as no query.
 */
export function chapterRedirectFor(
  doc: Parameters<typeof chapterRedirectHref>[0],
  requestPath: string | null | undefined,
): string | null {
  const query = requestSearchParams(requestPath);
  return chapterRedirectHref(doc, {
    v: readerVersionOf(query.getAll("v")),
    lang: readerLangOf(query.getAll("lang")),
  });
}

/**
 * "Sign in to save" (`01-reader` §12; *Wiring*: "the existing auth flow,
 * returning to this chapter, language, version and section"): the sign-in URL
 * whose `?next=` is this reader place. The gate launders it with `safeNextPath`
 * and, after sign-in, the browser lands on the same chapter and block.
 */
export function signInToSaveHref(
  target: ReaderTarget,
  place: ReaderPlace = {},
): string {
  return loginHref(readerHref(target, place));
}

/**
 * The library — "the reader's home" (`01-reader` *Wiring*: the logo, and a loose
 * document's "‹ Library" and "‹ Back to the library"). It is no longer the landing after
 * sign-in (that is org home, `SIGN_IN_LANDING_PATH` in `next-path.ts`).
 */
export const LIBRARY_HREF = "/library";

/**
 * sikstack Library (`03-library` round 02, F321, F324) — a list's place in its address. The library
 * has two views (By project, the default, and All documents); a project's page has `page` and `q`.
 * Each part is optional; an omitted or default part is omitted from the address.
 */
export interface ListPlace {
  /** The library's view: `all` is All documents; `project` (By project) is the default. */
  view?: "project" | "all" | null;
  /** The pager's page, 1-based; page 1 is omitted. */
  page?: number | null;
  /** The search. */
  q?: string | null;
  /** The All documents view's project filter. */
  filter?: string | null;
}

/** The list's query, in one order: `view`, `page`, `q`, `filter`. `keys` limits which parts apply. */
function listQuery(
  place: ListPlace,
  keys: readonly (keyof ListPlace)[],
): string {
  const query = new URLSearchParams();
  if (keys.includes("view") && place.view === "all") query.set("view", "all");
  if (
    keys.includes("page") &&
    place.page != null &&
    Number.isInteger(place.page) &&
    place.page > 1
  ) {
    query.set("page", String(place.page));
  }
  if (keys.includes("q") && place.q) query.set("q", place.q);
  if (keys.includes("filter") && place.filter)
    query.set("filter", place.filter);
  const qs = query.toString();
  return qs ? `?${qs}` : "";
}

const LIBRARY_KEYS = ["view", "page", "q", "filter"] as const;
const PROJECT_KEYS = ["page", "q"] as const;

/** `/library?view=all&page=2&q=…&filter=…` — the member's library at a view and a place. */
export function libraryHref(place: ListPlace = {}): string {
  return `${LIBRARY_HREF}${listQuery(place, LIBRARY_KEYS)}`;
}

/** `/projects/{id}/library?page=…&q=…` — a project's library, for a member (in the Shell). */
export function projectLibraryHref(
  projectId: string | number,
  place: ListPlace = {},
): string {
  return `/projects/${seg(String(projectId))}/library${listQuery(place, PROJECT_KEYS)}`;
}

/** `/@{org}/{project}?page=…&q=…` — a public project's library, for a visitor (the bar's frame). */
export function publicProjectHref(
  target: { org: string; project: string },
  place: ListPlace = {},
): string {
  return `/@${seg(target.org)}/${seg(target.project)}${listQuery(place, PROJECT_KEYS)}`;
}

/** `/@{org}?…` — the org's public library, at a place on its list. */
export function publicLibraryHref(org: string, place: ListPlace = {}): string {
  return `/@${seg(org)}${listQuery(place, LIBRARY_KEYS)}`;
}

/** Where the per-book list was opened from (`05-annotations` round 02, `book-page` 7). */
export type NotesFrom = "chapter" | "book";

/**
 * `/@{org}/{project}/notes/{book}` — the per-book list of marks (P30.S21). It sits beside
 * `books/` rather than under `books/{book}/…` so a chapter keyed `notes` keeps its address
 * (chapter keys are `[a-z0-9-]`, and a static segment would shadow one). `from` is a
 * property of the list: `book` reads "‹ Back to the book"; `chapter` (the default) returns
 * to the chapter named by `chapter`, at the reader's `lang`, `version` and `section`.
 */
export function bookNotesHref(
  target: { org: string; project: string; book: string },
  from: {
    from?: NotesFrom;
    chapter?: string | null;
    lang?: string | null;
    version?: number | null;
    section?: string | null;
  } = {},
): string {
  const path = `/@${seg(target.org)}/${seg(target.project)}/notes/${seg(target.book)}`;
  const query = new URLSearchParams();
  if (from.from === "book") query.set("from", "book");
  if (from.from !== "book" && from.chapter) query.set("ch", from.chapter);
  if (from.from !== "book" && from.lang) query.set("lang", from.lang);
  if (from.from !== "book" && from.version != null)
    query.set("v", String(from.version));
  if (from.from !== "book" && from.section) query.set("at", from.section);
  const qs = query.toString();
  return qs ? `${path}?${qs}` : path;
}
