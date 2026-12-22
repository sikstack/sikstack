import "server-only";

import { headers } from "next/headers";
import { redirect, unstable_rethrow } from "next/navigation";

import { optionalIdentity } from "./auth-guards";
import { carriesFollowFlag, followHref } from "./follow-org";
import { getJson } from "./knowledge/client";
import { REQUEST_PATH_HEADER } from "./next-path";

// Cross-org links, the page's half. A read that missed in the active org calls `followOrg` just before its
// `notFound()`: when the API's member-scoped lookup (`GET /app/locate/…`, `server/locate_api.py`) names another of
// the reader's orgs, the page is sent to the follow route, which switches to it and comes back here, where the read
// now hits (the active org is the located one, so the page never sends the reader on again). Anything else (no
// session, the lookup's 404, the active org itself, a fault, a path that came back from a refused follow) returns,
// and the page's own not found follows exactly as before.

/**
 * What a page missed: a project, a feedback item, a document by id or by its pretty address (org slug, no `@`), a
 * book or a chapter of one (org slug or tenant id, no `@`, as a book's address allows either).
 */
export type OrgLink =
  | { kind: "project" | "feedback" | "document"; id: string | number }
  | { kind: "document-at"; org: string; project: string; slug: string }
  | { kind: "book"; org: string; project: string; book: string }
  | { kind: "chapter"; org: string; project: string; book: string; chapter: string };

interface Located {
  tenant: { id: string; name: string; slug: string | null };
}

function locatePath(link: OrgLink): string {
  const part = encodeURIComponent;
  if (link.kind === "document-at")
    return `/app/locate/document/${part(link.org)}/${part(link.project)}/${part(link.slug)}`;
  if (link.kind === "book")
    return `/app/locate/book/${part(link.org)}/${part(link.project)}/${part(link.book)}`;
  if (link.kind === "chapter")
    return `/app/locate/chapter/${part(link.org)}/${part(link.project)}/${part(link.book)}/${part(link.chapter)}`;
  return `/app/locate/${link.kind}/${part(String(link.id))}`;
}

/** The follow route's address for this request when `link` lives in another of the reader's orgs, else `null`. */
async function followTarget(link: OrgLink): Promise<string | null> {
  const path = (await headers()).get(REQUEST_PATH_HEADER);
  if (carriesFollowFlag(path)) return null;
  const ctx = await optionalIdentity();
  if (!ctx) return null;
  // No org header: the lookup answers from the reader's memberships, whatever the cookie names.
  const { tenant } = await getJson<Located>(locatePath(link), { token: ctx.token, org: null });
  const active = ctx.identity.tenant?.id.toLowerCase();
  if (!tenant?.id || tenant.id.toLowerCase() === active) return null;
  return followHref(tenant.id.toLowerCase(), path);
}

/**
 * On a read's miss: redirect to the follow route when the thing is in another of the reader's orgs; otherwise
 * return, and the caller's `notFound()` (or its own miss) runs as before. Never throws but a redirect.
 */
export async function followOrg(link: OrgLink): Promise<void> {
  let target: string | null = null;
  try {
    target = await followTarget(link);
  } catch (error) {
    // `optionalIdentity`'s own redirect (a stale org cookie) goes on; a 404 or a fault is the page's miss.
    unstable_rethrow(error);
  }
  if (target) redirect(target);
}
