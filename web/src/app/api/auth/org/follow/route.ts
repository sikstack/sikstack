import { NextResponse } from "next/server";

import { ORG_FOLLOW } from "@/content/org";
import {
  FOLLOW_NOTICE_COOKIE,
  followHref,
  followNoticeOptions,
  notFollowedHref,
} from "@/lib/follow-org";
import { me } from "@/lib/knowledge/auth";
import { ApiError } from "@/lib/knowledge/client";
import { loginHref, safeNextPath } from "@/lib/next-path";
import {
  asOrgId,
  openSession,
  ORG_COOKIE,
  orgCookieGet,
  orgCookieOptions,
  readSessionCookie,
} from "@/lib/session";

// The follow: a link into another of the member's orgs switches the active org (`GET /api/auth/org/follow?org=
// <tenant id>&next=<path>`). A page whose read missed sends the reader here when the API's lookup named another of
// their orgs (`@/lib/follow-org-server`). It sets `__Host-sikstack_org` exactly as the org menu's switch does
// (`POST /api/auth/org`: the same value and attributes, ONLY after `GET /auth/me` with that org named confirmed the
// membership), and beside it the one-shot notice cookie naming the org (`FOLLOW_NOTICE_COOKIE`), which the one landing
// at the app's root turns into one toast wherever the browser ends up; then it returns to `next` (laundered by
// `safeNextPath`, so never off-site) as it is. A refused or failed switch sets neither cookie and returns to `next`
// with the loop guard's flag (`org_followed=0`): the page, seeing it, does not follow again, so it reads as not found.
//
// A GET with a side effect, so it acts only on a navigation (`orgCookieGet`, the reset's gate too): a top-level
// navigation from the app itself or a typed or pasted address. A request from another site or a same-site host (a
// design build), and a page's `<img>`, `<script>`, stylesheet, `<iframe>` or `fetch()` of this route even from the
// app's own origin (a document's same-origin image), set nothing and get a page whose one link repeats the follow
// as a navigation from the app itself. A client-side navigation (RSC) or a prefetch gets a response that is no RSC
// payload and sets nothing, so the router loads this URL as a whole page, which is answered below.
//
// `next` is a page: one under `/api/` (a route handler, such as the reset, which would clear the org just switched
// to under the toast) is returned to unfollowed.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

/** A 303 with a RELATIVE `Location` (see `../route.ts`: behind the edge, `req.url` may carry the internal host). */
function seeOther(location: string): NextResponse {
  return new NextResponse(null, {
    status: 303,
    headers: { Location: location, "Cache-Control": "no-store" },
  });
}

function html(status: number, body: string): NextResponse {
  return new NextResponse(body, {
    status,
    headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
  });
}

const escape = (value: string) => value.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");

/** The base a relative path is parsed against, for its pathname with dot segments resolved as a browser does. */
const BASE = "https://follow-route.invalid";

/** Whether `next` (already laundered) is a page, not a route handler under `/api/`. */
function isPage(next: string): boolean {
  try {
    return !/^\/api(\/|$)/.test(new URL(next, BASE).pathname);
  } catch {
    return false;
  }
}

export async function GET(req: Request): Promise<Response> {
  const params = new URL(req.url).searchParams;
  const next = safeNextPath(params.get("next"));
  const org = asOrgId(params.get("org"));

  const gate = orgCookieGet(req);
  if (gate === "refused") {
    const href = org ? followHref(org, next) : next;
    return html(
      403,
      `<!doctype html><meta charset="utf-8"><title>sikstack</title><p><a href="${escape(href)}">${escape(ORG_FOLLOW.continue)}</a></p>\n`,
    );
  }
  if (gate === "rsc") return html(200, "");

  const token = openSession(readSessionCookie(req));
  if (!token) return seeOther(loginHref(next));
  if (!org || !isPage(next)) return seeOther(notFollowedHref(next));

  try {
    const identity = await me(token, { org });
    // Belt and braces: the API acted in exactly the org we named.
    if (identity.tenant?.id.toLowerCase() !== org) return seeOther(notFollowedHref(next));
    const res = seeOther(next);
    res.cookies.set(ORG_COOKIE, org, orgCookieOptions());
    res.cookies.set(FOLLOW_NOTICE_COOKIE, identity.tenant.name, followNoticeOptions());
    return res;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      return seeOther(loginHref(next));
    }
    // 403 (not a member) or anything else: set nothing.
    return seeOther(notFollowedHref(next));
  }
}
