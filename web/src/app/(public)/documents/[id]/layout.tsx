import { headers } from "next/headers";
import { notFound, redirect, unstable_rethrow } from "next/navigation";

import { optionalIdentity } from "@/lib/auth-guards";
import { followOrg } from "@/lib/follow-org-server";
import { ApiError } from "@/lib/knowledge/client";
import type { KbDocument } from "@/lib/knowledge/types";
import { loginHref, REQUEST_PATH_HEADER } from "@/lib/next-path";
import { chapterRedirectFor, documentLoginPathFor } from "@/lib/reader-href";

import { documentIdOf, getDocumentOnce } from "./read";
import { DocumentSegment } from "./segment";

/**
 * The document's segment (`./segment.tsx`: who reads, the nonce, the reader's settings), and (P78, F13) its
 * misses as a real HTTP 404, decided here above the page's `loading.tsx`, before anything streams: an id no
 * document can have (`/documents/abc`), refused before any read, and for a member a document the API does not
 * give them (404 or 400: missing, or another org's private one; ids cannot be probed), by the page's own
 * `cache`d read. Both land on `../not-found.tsx`, Document not found in the bar's frame. A visitor's miss (no
 * document, or a private one: the two read alike) is sent to sign in with the way back (P30.S11), here as a real
 * redirect rather than the page's streamed one; a fault is the page's to draw.
 *
 * Cross-org links: a member's miss on a document another of their orgs holds switches to that org first
 * (`followOrg`); the root's landing says so.
 *
 * A document bound as a book chapter goes on to its chapter (P30.F4, `chapterRedirectFor`: `?v=` and `?lang=` read
 * from the request's path exactly as the page reads them; the browser keeps `#section`), here too as a real 307
 * before anything streams, for a member and a visitor alike. The chapter is then the first page that loads, so the
 * root's landing announces an org switch on it; a streamed redirect would replace a page the landing already
 * announced on, and the toast with it.
 */
export default async function DocumentLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ id: string }>;
}) {
  const id = documentIdOf((await params).id);
  if (id === null) notFound();
  let miss: "member" | "visitor" | null = null;
  let doc: KbDocument | null = null;
  try {
    const ctx = await optionalIdentity();
    try {
      doc = await getDocumentOnce(ctx?.token, id);
    } catch (error) {
      if (
        error instanceof ApiError &&
        (error.status === 404 || error.status === 400)
      )
        miss = ctx ? "member" : "visitor";
      else throw error;
    }
  } catch (error) {
    unstable_rethrow(error);
  }
  if (miss === "member") {
    await followOrg({ kind: "document", id });
    notFound();
  }
  if (miss === "visitor") {
    redirect(
      loginHref(
        documentLoginPathFor(id, (await headers()).get(REQUEST_PATH_HEADER)),
      ),
    );
  }
  // Outside any try: `redirect()` signals by throwing. The request path is read only for a visitor's miss or a chapter's document.
  const chapter = doc?.chapter
    ? chapterRedirectFor(doc, (await headers()).get(REQUEST_PATH_HEADER))
    : null;
  if (chapter) redirect(chapter);
  return <DocumentSegment>{children}</DocumentSegment>;
}
