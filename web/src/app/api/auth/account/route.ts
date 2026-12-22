import { z } from "zod";

import { json, publicJsonGate } from "@/lib/bff";
import { deleteAccount } from "@/lib/knowledge/account";
import { ApiError } from "@/lib/knowledge/client";
import {
  clearLegacyCookies,
  clearedOrgCookieOptions,
  clearedSessionCookieOptions,
  openSession,
  ORG_COOKIE,
  readSessionCookie,
  SESSION_COOKIE,
} from "@/lib/session";

// BFF account delete (`/account`'s Delete account): `{email, password}` sent here (same origin, JSON,
// DELETE), the session's token unsealed from the httpOnly cookie and handed to the API (`DELETE /app/account`). A
// route handler, not a server action: `next dev` logs a server action's arguments, and passwords reach no log. On
// success the API has ended every session of the account; this answers `200 {ok: true}` and clears the session and
// org cookies, as logout does. A refusal is `{ok: false, reason}` keyed by the API's status and reason: 409 `email`,
// `only_owner`, `tenant_one`, `install_feedback`; 403 `password`; 429 `limited`. Never the API's `detail`.
//
// A failure (`server/account_api.py`'s 503s): `incomplete` (the account is kept fenced, it cannot sign in) and
// `restored` (it was given back, signed out) are passed on as 503 and clear the cookies, because the delete's fence
// had already ended every session; `failed` (before the fence: nothing changed) is 502 `failed`, the cookies kept,
// as is anything else. 401 (no session, or the API's: it has ended) is `signed_out`, the cookies cleared. No answer
// the API wrote (a 502 or 504 on the way, the connection lost) is 504 `unconfirmed`, the cookies cleared: the delete
// may have run on, and if it passed the fence the session is gone. No timeout of its own: an aborted call could cut
// the API's delete short past the fence; the edge's read timeout (60 s on `/api/auth/`) reaches the browser as its own
// 504, which the dialog reads as `unconfirmed` too (`delete-model.ts`).
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const DELETE_RATE_LIMIT = 10;
const DELETE_RATE_WINDOW_MS = 15 * 60_000;

const REFUSALS = new Set(["email", "only_owner", "tenant_one", "install_feedback"]);
/** The API's failures past the fence: the sessions are gone. */
const PAST_THE_FENCE = new Set(["incomplete", "restored"]);
/** Statuses no API answer has: something on the way answered for it. */
const GATEWAY = new Set([502, 504]);

/** An answer that ends the browser's session too: the API has ended it already. */
function signedOut(status: number, body: Record<string, unknown>) {
  const res = json(status, body);
  res.cookies.set(SESSION_COOKIE, "", clearedSessionCookieOptions());
  res.cookies.set(ORG_COOKIE, "", clearedOrgCookieOptions());
  clearLegacyCookies(res);
  return res;
}

const schema = z.object({
  email: z.string().min(1).max(1000),
  password: z.string().min(1).max(1024),
});

export async function DELETE(req: Request): Promise<Response> {
  const gate = await publicJsonGate(req, {
    bucket: "auth-account-delete",
    limit: DELETE_RATE_LIMIT,
    windowMs: DELETE_RATE_WINDOW_MS,
    schema,
  });
  if ("refused" in gate) return gate.refused;
  const token = openSession(readSessionCookie(req));
  if (!token) return json(401, { ok: false, reason: "signed_out" });
  try {
    await deleteAccount(token, gate.body.email, gate.body.password);
  } catch (error) {
    if (!(error instanceof ApiError)) return signedOut(504, { ok: false, reason: "unconfirmed" });
    if (error.status === 409 && error.reason && REFUSALS.has(error.reason)) {
      return json(409, { ok: false, reason: error.reason });
    }
    if (error.status === 403 && error.reason === "password") return json(403, { ok: false, reason: "password" });
    if (error.status === 429) return json(429, { ok: false, reason: "limited" });
    if (error.status === 401) return signedOut(401, { ok: false, reason: "signed_out" });
    if (error.status === 503 && error.reason && PAST_THE_FENCE.has(error.reason)) {
      return signedOut(503, { ok: false, reason: error.reason });
    }
    if (GATEWAY.has(error.status)) return signedOut(504, { ok: false, reason: "unconfirmed" });
    return json(502, { ok: false, reason: "failed" });
  }
  return signedOut(200, { ok: true });
}
