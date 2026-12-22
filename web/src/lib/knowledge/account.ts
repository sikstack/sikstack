import "server-only";

import { sendJson } from "./client";

// The account's own delete (`server/account_api.py`), server to server with the session's token. Callers key off
// the STATUS and the refusal's `reason` (`ApiError`), never the API's `detail` text.

/** `DELETE /app/account {email, password}`: the account goes for good, its sessions with it. Throws `ApiError`. */
export async function deleteAccount(token: string, email: string, password: string): Promise<void> {
  await sendJson<unknown>("/app/account", "DELETE", { email, password }, { token, org: null });
}
