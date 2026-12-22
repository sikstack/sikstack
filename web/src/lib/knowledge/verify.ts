import "server-only";

import { ApiError, sendJson } from "./client";

// Email verification calls to the API (`server/verification.py`), server to server. The check is public: the
// visitor's address goes with it as `X-Real-IP` (`edgeAddress`), for the API's per-client limit. The resend carries
// the session's token. Callers key off the STATUS (and `reason`), never the API's `detail` text.

/**
 * `POST /auth/verify`: `verified` (the account's address is confirmed now), or `invalid` for a code that is unknown,
 * used or expired (the API's 410; a malformed code's 422 too). Any other refusal (the limit, the API down) throws.
 */
export async function verifyEmail(
  code: string,
  address: string | null,
): Promise<{ state: "verified"; email: string } | { state: "invalid" }> {
  try {
    const body = await sendJson<{ email?: unknown }>("/auth/verify", "POST", { code }, { address });
    return { state: "verified", email: typeof body?.email === "string" ? body.email : "" };
  } catch (error) {
    if (error instanceof ApiError && (error.status === 410 || error.status === 422)) return { state: "invalid" };
    throw error;
  }
}

/** What a resend answered: a new link went, the account is verified already, the day's resends are spent. */
export type ResendOutcome = "sent" | "verified" | "limit";

/** `POST /auth/verify/resend` (the session): one new link to the account's address. Throws `ApiError` otherwise. */
export async function resendVerification(token: string): Promise<ResendOutcome> {
  try {
    const body = await sendJson<{ status?: unknown }>("/auth/verify/resend", "POST", undefined, { token, org: null });
    return body?.status === "verified" ? "verified" : "sent";
  } catch (error) {
    if (error instanceof ApiError && error.status === 429) return "limit";
    throw error;
  }
}
