import type { Metadata } from "next";

import { WS_HEAD } from "@/content/workspace/frame";

import { BacklogRoute } from "../../../../../lib/backlog-screens";
import { PROJECT } from "../../../../../lib/recording";

// The Backlog (the signed design of its Tasks panel), at production's address
// (`src/app/(app)/projects/[projectId]/workspace/backlog/page.tsx`), for the recording's project.
export const metadata: Metadata = { title: WS_HEAD.title };
export const dynamicParams = false;

export function generateStaticParams() {
  return [{ projectId: PROJECT }];
}

export default function BacklogPage() {
  return <BacklogRoute />;
}
