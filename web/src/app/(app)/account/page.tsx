import type { Metadata } from "next";

import { ACCOUNT } from "@/content/account";
import { requireIdentity } from "@/lib/auth-guards";

import { AccountView } from "./account-view";

/**
 * Account (`/account`, P78, F10; as signed): a system page in the Shell, reached from the account menu. It
 * reads the session and draws `AccountView`: Sign-in (the address, and Change password, given the current one, through
 * the BFF route `/api/auth/password`, which keeps this session and ends the others), then Delete account (the email
 * typed again and the password, through `/api/auth/account`; signed out after).
 */
export const metadata: Metadata = { title: ACCOUNT.title };

export default async function AccountPage() {
  const { identity } = await requireIdentity();
  return <AccountView email={identity.user.email} />;
}
