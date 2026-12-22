/**
 * Why the account was not deleted: the API's refusals, the limit, or a failure. The failures (`server/account_api.py`'s
 * 503s, then what the way there answers):
 * - `failed`: before the delete's fence, nothing changed and the session stands: try again;
 * - `restored`: past the fence, the account was given back and signed out: sign in again, then try again;
 * - `incomplete`: past the fence, the account is kept fenced (it cannot sign in) for the operator to finish;
 * - `unconfirmed`: no answer the API wrote (the edge's 504 or 502, the connection lost): the delete may have finished;
 * - `signed_out`: the session has ended (401): sign in again, then try again.
 */
export type DeleteAccountReason =
  | "email"
  | "password"
  | "only_owner"
  | "tenant_one"
  | "install_feedback"
  | "limited"
  | "failed"
  | "restored"
  | "incomplete"
  | "unconfirmed"
  | "signed_out";

/** What the delete answers: deleted (the page signs out), or why not. */
export type DeleteAccountResult = { ok: true } | { ok: false; reason: DeleteAccountReason };

/** The dialog's phase: typing, the send under way, or a refusal it shows. */
export type DeleteAccountPhase = "typing" | "deleting" | DeleteAccountReason;

/**
 * The answers no retry from this dialog can pass (the refusals that stand, and every answer after which the session is
 * gone): the dialog's button stays off once one is shown.
 */
export const STANDING: ReadonlySet<DeleteAccountPhase> = new Set([
  "only_owner",
  "tenant_one",
  "install_feedback",
  "restored",
  "incomplete",
  "unconfirmed",
  "signed_out",
]);

/** The typed email is the account's: any case, outer spaces aside (as `server/account_deletion.py`'s `email_matches`). */
export function emailMatches(typed: string, email: string): boolean {
  return typed.trim().toLowerCase() === email.trim().toLowerCase();
}

/**
 * The typed email can no longer become the account's by typing on: not empty, and not the start of it (any case).
 * Only then does the field say so, so an address half typed is never an error.
 */
export function emailWrong(typed: string, email: string): boolean {
  const t = typed.trimStart().toLowerCase();
  return t.trim() !== "" && !email.trim().toLowerCase().startsWith(t) && !emailMatches(typed, email);
}

const REASONS = new Set<DeleteAccountReason>([
  "email",
  "password",
  "only_owner",
  "tenant_one",
  "install_feedback",
  "limited",
  "failed",
  "restored",
  "incomplete",
  "unconfirmed",
  "signed_out",
]);

/**
 * The BFF's answer (`/api/auth/account`) as a result, by its status and `reason`. With no reason of the BFF's, a 504
 * or 502 is the edge's own (its 60 s read timeout on `/api/auth/`, or the web unreachable) and no answer at all is the
 * connection lost: the delete may have run on, so `unconfirmed`, never a plain failure.
 */
export function deleteResultFor(status: number | null, reason: unknown): DeleteAccountResult {
  if (status !== null && status >= 200 && status < 300) return { ok: true };
  if (typeof reason === "string" && REASONS.has(reason as DeleteAccountReason)) {
    return { ok: false, reason: reason as DeleteAccountReason };
  }
  if (status === 429) return { ok: false, reason: "limited" };
  if (status === 401) return { ok: false, reason: "signed_out" };
  if (status === null || status === 502 || status === 504) return { ok: false, reason: "unconfirmed" };
  return { ok: false, reason: "failed" };
}

/**
 * Send the delete to the BFF route (`DELETE /api/auth/account`), which reads the session from its cookie and clears
 * it on success. A route, not a server action: `next dev` logs a server action's arguments, and passwords reach no
 * log.
 */
export async function sendAccountDelete(
  email: string,
  password: string,
  send: typeof fetch = fetch,
): Promise<DeleteAccountResult> {
  try {
    const res = await send("/api/auth/account", {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    let reason: unknown = null;
    try {
      reason = ((await res.json()) as { reason?: unknown }).reason;
    } catch {
      // no JSON body: the status alone
    }
    return deleteResultFor(res.status, reason);
  } catch {
    return deleteResultFor(null, null);
  }
}
