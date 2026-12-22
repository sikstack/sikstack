import { headers } from "next/headers";
import { notFound, redirect, unstable_rethrow } from "next/navigation";
import type { ReactNode } from "react";

import { optionalIdentity } from "@/lib/auth-guards";
import { readProjectPlace } from "@/lib/library/list-place";
import { REQUEST_PATH_HEADER } from "@/lib/next-path";
import {
  exactProjectSearch,
  loadPublicProjectOnce,
  projectAt,
  type ProjectParams,
} from "@/lib/project-library/load";
import { projectLibraryHref } from "@/lib/reader-href";

import { chapterRedirectAt, isWholePageLoad, prettyParamsOfPath } from "./[slug]/read";

/**
 * A member of the org at a public project's address, `/@{org}/{project}`, is sent to the project's library
 * in the Shell, `/projects/{id}/library`, with the place (`?page`, `?q`) kept (P63, OQ7, OQ27): a 307
 * decided here, above the page's `loading.tsx`, so it answers before any byte of the visitor's frame.
 *
 * It decides only on the exact `/@org/project` address (the request's path, `REQUEST_PATH_HEADER`): every
 * nested page (a book, a chapter, notes, a document) passes straight through with no read. On the exact
 * address its reads are the page's own (`projectAt`, then `optionalIdentity` and `loadPublicProjectOnce`,
 * each `cache`d). A fault renders the page, which draws it; a member's answer redirects.
 *
 * P78, F13: the misses answer a real HTTP 404, decided here before anything streams. An address with no `@`
 * (`/sikstack/sikstack`, at any depth) is no public address at all, refused before any read; on the exact
 * address, a project this reader cannot see (private, unknown, an unknown org) is refused by the same read. Both
 * land on `../not-found.tsx` (Page not found, or Project not found in the bar's frame). The page keeps its own
 * redirect and miss for a client navigation that reuses this layout (a book of the project back to its library).
 *
 * P92: on a whole-page load (`isWholePageLoad`, read from the request's fetch metadata), a document's pretty address
 * (`/@{org}/{project}/{slug}`, exactly three segments) bound as a book chapter is sent to its chapter here, for the
 * same reason: a real 307 before this folder's `loading.tsx` streams, so the chapter is the first page that loads and
 * the root's landing announces an org switch there (`chapterRedirectAt`, the document page's own cached read behind
 * its guard; a miss or a fault stays the page's). The router's own fetch (a client navigation or a prefetch) is never
 * redirected here: this layout runs for it whenever the router does not hold the project yet, and a redirect from it
 * sent the router into an endless refetch of the chapter. The document page's own redirect serves those, as before.
 */
export default async function PublicProjectLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<ProjectParams>;
}) {
  const at = projectAt(await params);
  if (!at) notFound();
  const requestHeaders = await headers();
  const path = requestHeaders.get(REQUEST_PATH_HEADER);
  // A whole-page load only: the router's fetch is the page's to redirect.
  const docAt = isWholePageLoad(requestHeaders) ? prettyParamsOfPath(path) : null;
  const chapter = docAt ? await chapterRedirectAt(docAt, path) : null;
  if (chapter) redirect(chapter);
  const search = exactProjectSearch(path);
  if (search) {
    let target: string | null = null;
    let missing = false;
    try {
      const ctx = await optionalIdentity();
      const read = await loadPublicProjectOnce(ctx?.token, at.org, at.project);
      if (!read) missing = true;
      else if (ctx && read.memberId)
        target = projectLibraryHref(read.memberId, readProjectPlace(search));
    } catch (error) {
      // A fault is the page's to draw (its error boundary sits inside this layout); a redirect of
      // `optionalIdentity`'s own (a stale org cookie) goes on.
      unstable_rethrow(error);
    }
    if (missing) notFound();
    if (target) redirect(target);
  }
  return children;
}
