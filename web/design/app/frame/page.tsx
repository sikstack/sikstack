import type { Metadata } from "next";

import { FRAME_ENTRY } from "../../lib/page-states";
import { viewedPages } from "../../lib/pages";
import { ReviewFrameRoute } from "../../lib/review-screens";

// The design review frame (`next/sikstack/design/review-frame.tsx`, production's next version; its sheet comes with the
// system's, `next/sikstack/styles/`), drawn around this build's own pages: the pages and their states as the build's
// manifest lists them (`lib/pages.ts`, what `scripts/build.mjs` writes `manifest.pages` from), without the frame's
// own entry. Production serves the frame on the design host at `/_review/` (`web/review`).
export const metadata: Metadata = { title: "Design review" };

export default function FramePage() {
  const pages = viewedPages().filter((p) => p.entry !== FRAME_ENTRY);
  return <ReviewFrameRoute pages={pages} />;
}
