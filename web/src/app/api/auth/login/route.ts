import { handleCredentialRoute } from "@/lib/bff";
import { login } from "@/lib/knowledge/auth";
import { ApiError } from "@/lib/knowledge/client";

/** Answered for a suspended account: the BFF's own status for it (423 Locked), passed through bare. */
const SUSPENDED_STATUS = 423;

/**
 * `login`, with a suspended account's answer (the API's 403 `{detail: "suspended"}`, after the
 * right password; `python -m server.suspend`) turned into the BFF's own 423, so the form can say
 * so while every other 403 stays an upstream fault.
 */
async function loginOrSuspended(...args: Parameters<typeof login>) {
  try {
    return await login(...args);
  } catch (error) {
    if (error instanceof ApiError && error.status === 403 && error.detail === "suspended") {
      throw new ApiError(SUSPENDED_STATUS, null);
    }
    throw error;
  }
}

// P12.S2 — BFF login. The browser POSTs JSON here (same origin); this route calls
// knowledge's `POST /auth/login` server-to-server and seals the returned opaque
// bearer token into the httpOnly cookie. The token never crosses back to the
// browser.
//
// node:crypto (sealing) + a per-request cookie ⇒ nodejs runtime, never statically
// cached. The ordered checks live in `handleCredentialRoute`.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

// Login is the STRICTER throttle of the two auth routes: 5 attempts per IP per 15
// minutes, to blunt naive credential-stuffing. Weak first layer (per-process,
// spoofable IP), and it only covers browser traffic through this BFF — a direct
// call to knowledge's `POST /auth/login` bypasses it entirely. The real limit is
// now knowledge's own SERVER-SIDE per-IP throttle on that route (P13.S5,
// server/auth_api.py), which a direct call cannot skip.
const LOGIN_RATE_LIMIT = 5;
const LOGIN_RATE_WINDOW_MS = 15 * 60_000;

export async function POST(req: Request): Promise<Response> {
  return handleCredentialRoute(req, {
    limit: LOGIN_RATE_LIMIT,
    windowMs: LOGIN_RATE_WINDOW_MS,
    bucket: "auth-login",
    call: loginOrSuspended,
    // 401 = invalid email OR password (knowledge answers an identical generic 401
    // for both so accounts cannot be enumerated — the BFF preserves that property
    // by passing the bare status with no body detail). 400 and 422 = backend
    // validation (knowledge's body check answers 422 for a password under 8).
    // A waitlisted account's 403 is not passed through: `login()` reads it as the
    // waitlist, which the BFF answers `200 {ok:false, waitlisted:true}`, no cookie.
    // A suspended account's 403 becomes 423 (`loginOrSuspended`), passed through bare.
    passThroughStatuses: [401, 400, 422, SUSPENDED_STATUS],
  });
}
