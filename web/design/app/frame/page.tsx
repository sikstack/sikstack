import type { Metadata } from "next";

import { FRAME_ENTRY } from "../../lib/page-states";
import { INDEX_PAGE, PAGES } from "../../lib/pages";
import { ReviewFrameRoute } from "../../lib/review-screens";

// The design review frame (production's `src/sikstack/design/review-frame.tsx`; its sheet comes with the system's,
// `styles/design/review-frame.css`), drawn around this build's own pages: the pages and their states as the build's
// manifest lists them (`lib/pages.ts`, what `scripts/build.mjs` writes `manifest.pages` from), without the frame's
// own entry. Production serves the frame on the design host at `/_review/` (`web/review`).
export const metadata: Metadata = { title: "Design review" };

export default function FramePage() {
  const pages = [INDEX_PAGE, ...PAGES]
    .filter((p) => p.entry !== FRAME_ENTRY)
    .map(({ name, route, entry, states }) => ({
      name,
      route,
      entry,
      ...(states ? { states: states.list.map(({ key, label }) => ({ key, label })) } : {}),
    }));
  return <ReviewFrameRoute pages={pages} />;
}
