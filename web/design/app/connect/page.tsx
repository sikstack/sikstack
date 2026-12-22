import AuthLayout from "@/app/(auth)/layout";
import "@/app/(auth)/connect.css";

import { CONNECT_COPY } from "@/content/connect";
import { ConnectRoute } from "../../lib/connect-screens";

// The connect page (P89-v2.S1's design), at production's address (`src/app/(auth)/connect/`, `/connect?code=…`),
// in the sign-in frame the `(auth)` layout draws: production's column, sheet and words.
export const metadata = { title: CONNECT_COPY.pageTitle };

export default function ConnectPage() {
  return (
    <AuthLayout>
      <ConnectRoute />
    </AuthLayout>
  );
}
