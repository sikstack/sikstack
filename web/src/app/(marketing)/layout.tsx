import type { Metadata } from "next";

import { LANDING } from "@/content/marketing";
import { landingMetadata } from "@/sikstack/seo/landing";

// The public route group: the landing at `/` (src/sikstack/landing/) and the Korean landing at `/ko` (P97-x6,
// `./ko/`). It is public, has no auth gate and indexes (the `(auth)` subtree sets robots noindex). The landing renders
// its own `.ui` root, which follows the system scheme. The metadata is the English landing's (`landingMetadata`: an
// absolute title, so the root's " · knowledge" template stays off it, its canonical and both languages); `/ko` sets
// its own.
export const metadata: Metadata = landingMetadata(LANDING);

export default function MarketingLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
