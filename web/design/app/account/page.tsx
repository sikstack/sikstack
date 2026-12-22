import type { Metadata } from "next";

import { AccountRoute } from "../../lib/account-screens";

// The account page (its signed design), at production's address (`src/app/(app)/account/page.tsx`): the account
// menu's Account.
export const metadata: Metadata = { title: "Account" };

export default function AccountPage() {
  return <AccountRoute />;
}
