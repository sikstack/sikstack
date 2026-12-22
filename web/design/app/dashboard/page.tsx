import { DASHBOARD } from "@/content/dashboard";

import { OrgHomeRoute } from "../../lib/org-home-screens";

// Org home (the signed plan design), at production's address (`src/app/(app)/dashboard/page.tsx`), on production's
// components with the plan's next versions; the org switcher (P78-s2.S2's design) is drawn over it, its menu open.
export const metadata = { title: DASHBOARD.title };

export default function OrgHomePage() {
  return <OrgHomeRoute />;
}
