import { unstable_rethrow } from "next/navigation";
import { cache } from "react";

import { optionalIdentity } from "@/lib/auth-guards";
import { resolveDocument } from "@/lib/knowledge/app";
import type { KbDocument } from "@/lib/knowledge/types";
import { chapterRedirectFor } from "@/lib/reader-href";

/**
 * The pretty address's one resolver read a request (React `cache`), shared by the project layout's chapter redirect
 * (a whole-page load), the page and its title: the knowledge client is `cache: "no-store"`, so without this each
 * would read again. `org` is the bare slug (no `@`).
 */
export const resolveDocumentOnce = cache(
  (
    token: string | undefined,
    org: string,
    project: string,
    slug: string,
  ): Promise<KbDocument> => resolveDocument(token, org, project, slug),
);

/** `decodeURIComponent` that returns the input unchanged on a malformed escape. */
export function safeDecode(value: string): string {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
}

/**
 * The address's parts as the page's guard accepts them (load-bearing: this route is the catch-all for every
 * three-segment address): an `@`-prefixed org with a slug, a non-empty project and slug; else `null`.
 */
export function prettyAddressOf(params: {
  org: string;
  project: string;
  slug: string;
}): { org: string; project: string; slug: string } | null {
  const org = safeDecode(params.org);
  const project = safeDecode(params.project);
  const slug = safeDecode(params.slug);
  if (!org.startsWith("@") || org.length < 2) return null;
  if (project === "" || slug === "") return null;
  return { org: org.slice(1), project, slug };
}

/**
 * This route's params from the request's path (`REQUEST_PATH_HEADER`), when the path is one it serves: exactly three
 * segments (every three-segment address is this route; `books/` and `notes/` have pages only deeper), each still
 * escaped, as the page gets them: Next 16 hands the page each segment decoded and escaped again (`encodeURIComponent`),
 * which decodes to what the raw segment decodes to, so `prettyAddressOf` reads the slug the page reads. (Its
 * `generateMetadata` gets them decoded: a slug with an escaped `%` reads differently there, as before P92.) Else `null`.
 */
export function prettyParamsOfPath(
  path: string | null | undefined,
): { org: string; project: string; slug: string } | null {
  if (!path || !path.startsWith("/")) return null;
  let pathname: string;
  try {
    pathname = new URL(path, "https://pretty-address.invalid").pathname;
  } catch {
    return null;
  }
  const segments = pathname.split("/").filter(Boolean);
  if (segments.length !== 3) return null;
  const [org, project, slug] = segments;
  return { org, project, slug };
}

/**
 * Whether the request is a whole-page load, which a layout may answer with a real redirect before anything streams,
 * rather than the app router's own fetch (a client navigation or a prefetch), whose redirect is the page's. Read from
 * the request's fetch metadata (W3C Fetch Metadata, as the org cookie's gate, `orgCookieGet` in `@/lib/session`): a
 * navigation (`Sec-Fetch-Mode: navigate`). The router fetches with `fetch()` (`cors`, `empty`). Its own marker,
 * `RSC: 1`, cannot be read here: Next 16 hides it from `headers()`.
 *
 * With no fetch metadata at all (a browser on plain HTTP to a host that is not localhost, or one from before Fetch
 * Metadata), a whole-page load is a request whose `Accept` names `text/html`, as a browser's page navigation does;
 * the router's `fetch()` sends the any-type wildcard. Without this, the layout's redirect of the router's fetch loops
 * there (the router refetches the chapter without end).
 */
export function isWholePageLoad(requestHeaders: { get(name: string): string | null }): boolean {
  const mode = requestHeaders.get("sec-fetch-mode");
  if (mode === null && requestHeaders.get("sec-fetch-dest") === null)
    return (requestHeaders.get("accept") ?? "").includes("text/html");
  return mode === "navigate";
}

/**
 * Where a chapter's document at this pretty address goes (P30.F4, `chapterRedirectFor`, `?v=` and `?lang=` from
 * `requestPath` exactly as the page reads them), else `null`: an address the page's guard refuses (no read), a
 * document that is no chapter, or a read that missed or failed (the page's `followOrg`, not found or error). By the
 * page's own cached read; a redirect of `optionalIdentity`'s own goes on. For the project's layout, on a whole-page
 * load only (`isWholePageLoad`).
 */
export async function chapterRedirectAt(
  params: { org: string; project: string; slug: string },
  requestPath: string | null | undefined,
): Promise<string | null> {
  const address = prettyAddressOf(params);
  if (address === null) return null;
  let doc: KbDocument;
  try {
    const ctx = await optionalIdentity();
    doc = await resolveDocumentOnce(ctx?.token, address.org, address.project, address.slug);
  } catch (error) {
    unstable_rethrow(error);
    return null;
  }
  return doc.chapter ? chapterRedirectFor(doc, requestPath) : null;
}
