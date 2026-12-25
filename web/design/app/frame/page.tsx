import type { Metadata } from "next";

import { FRAME_ENTRY } from "../../lib/page-states";
import { viewedPages } from "../../lib/pages";
import { ReviewFrameRoute } from "../../lib/review-screens";

// The design review frame (the next version of production's `src/sikstack/design/review-frame.tsx`; its sheet comes with
// the system's), drawn around this build's own pages, without the frame's own entry. Production serves the frame on the
// design host at `/_review/` (`web/review`).
export const metadata: Metadata = { title: "Design review" };

export default function FramePage() {
  return <ReviewFrameRoute pages={viewedPages().filter((p) => p.entry !== FRAME_ENTRY)} />;
}
