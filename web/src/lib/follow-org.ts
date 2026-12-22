import { safeNextPath } from "./next-path";

// Cross-org links, the pure half (no `server-only`: the landing at the app's root reads the notice too). A member who
// opens a link into another of their orgs is sent by the page's miss (`./follow-org-server.ts`) to the follow route
// (`/api/auth/org/follow`), which switches the active org as the org menu does and, beside the org cookie, sets a
// one-shot notice cookie naming the org. The one landing, mounted at the app's root (`OrgFollowLanding`), reads it on
// the page the follow returns to, shows one toast and clears it. A cookie survives every HTTP redirect on the way and
// every page has the root, so no page has to carry anything for the toast; a redirect after it (a chapter's document
// sent on to its chapter) is decided in a layout, as a 307 before anything streams, so the landing runs only on the
// page the reader lands on.

/** The follow route: under `/api/auth/` so the edge sends it to the web (`deploy/sikstack.conf`). */
export const ORG_FOLLOW_ROUTE = "/api/auth/org/follow";

/**
 * The loop guard: a refused follow returns to `next` with this flag (`org_followed=0`), and a page whose path carries
 * it never follows again, whatever the reads say (`carriesFollowFlag`). A switch adds nothing to the address.
 */
export const FOLLOW_FLAG = "org_followed";
export const NOT_FOLLOWED = "0";

/**
 * The notice: set by the follow route only, together with the org cookie, carrying the org's display name
 * (URI-encoded; the toast renders it as text).
 * - `__Host-`: `Secure`, `Path=/` and no `Domain`, so a design build's host (`<build>.design.<app domain>`, same-site,
 *   running user script) can neither set it for the app nor clear it there.
 * - Not `HttpOnly`: the landing reads and clears it in the browser, so no page reads cookies on the server for it.
 * - `SameSite=Strict`: nothing on the server reads it, so it never needs to ride a request from another site; the
 *   follow is acted on only for the app's own navigations, and the page's script reads a Strict cookie all the same.
 * - `Max-Age` 10 s: the follow's 303 lands at once, so one landing takes it within moments; a notice no page took
 *   (no script, or a `next` that runs no landing) is gone before another tab or a later page could take it.
 */
export const FOLLOW_NOTICE_COOKIE = "__Host-sikstack_org_notice";
export const FOLLOW_NOTICE_MAX_AGE = 10;

export interface FollowNoticeOptions {
  httpOnly: false;
  sameSite: "strict";
  secure: true;
  path: "/";
  maxAge: number;
}

/** The notice cookie's attributes (the follow route's `cookies.set`). */
export function followNoticeOptions(): FollowNoticeOptions {
  return { httpOnly: false, sameSite: "strict", secure: true, path: "/", maxAge: FOLLOW_NOTICE_MAX_AGE };
}

/** The base `URL` parses a relative path against; nothing in the app has its origin. */
const BASE = "https://follow-org.invalid";

/** The follow route's address for switching to `org` and returning to `next` (laundered by `safeNextPath`). */
export function followHref(org: string, next: string | null | undefined): string {
  const query = new URLSearchParams({ org, next: safeNextPath(next) });
  return `${ORG_FOLLOW_ROUTE}?${query.toString()}`;
}

/** `path` (a safe in-app path) marked as a refused follow's return, its query and `#hash` kept. */
export function notFollowedHref(path: string): string {
  const url = new URL(path, BASE);
  url.searchParams.set(FOLLOW_FLAG, NOT_FOLLOWED);
  return `${url.pathname}${url.search}${url.hash}`;
}

/**
 * Whether the request path came back from a refused follow. A page that misses again on that path never follows
 * again (no redirect loop, even when the lookup and the switch disagree): it reads as not found.
 */
export function carriesFollowFlag(path: string | null | undefined): boolean {
  if (!path) return false;
  try {
    return new URL(path, BASE).searchParams.has(FOLLOW_FLAG);
  } catch {
    return false;
  }
}

/** Where the browser keeps the page's cookies: `document` (its `cookie` getter and setter), or a test's stand-in. */
export interface CookieJar {
  cookie: string;
}

/**
 * Take the notice: the org it names, or `null` when there is none, and the cookie cleared at once (with the
 * attributes it was set with, as a `__Host-` cookie must be), so a reload, Back, Forward or another tab never takes
 * it again.
 */
export function takeFollowNotice(jar: CookieJar): string | null {
  const prefix = `${FOLLOW_NOTICE_COOKIE}=`;
  const raw = jar.cookie
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(prefix));
  if (raw === undefined) return null;
  jar.cookie = `${FOLLOW_NOTICE_COOKIE}=; Path=/; Max-Age=0; Secure; SameSite=Strict`;
  try {
    const org = decodeURIComponent(raw.slice(prefix.length)).trim();
    return org || null;
  } catch {
    return null;
  }
}

/**
 * The landing's one act (`OrgFollowLanding`, on mount and on each client route change): when the notice is there,
 * clear it and publish one `Switched to <org>.` toast. The org it toasted, or `null`.
 */
export function landOrgFollow(
  jar: CookieJar,
  publish: (message: string) => void,
  message: (org: string) => string,
): string | null {
  const org = takeFollowNotice(jar);
  if (org === null) return null;
  publish(message(org));
  return org;
}
