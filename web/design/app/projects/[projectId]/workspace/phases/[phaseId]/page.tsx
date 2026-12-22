import type { Metadata } from "next";

import { PHASE_PAGE } from "@/content/workspace/phase";

import { PHASE_ANSWERS, PHASE_ID } from "../../../../../../lib/answers";
import { PhaseRoute } from "../../../../../../lib/phase-screens";
import { PROJECT } from "../../../../../../lib/recording";

// A phase, at production's address
// (`src/app/(app)/projects/[projectId]/workspace/phases/[phaseId]/page.tsx`), for the made phase (`answers.ts`
// PHASE_ANSWERS).
export const metadata: Metadata = {
  title: PHASE_PAGE.title(PHASE_ID, PHASE_ANSWERS.draft.name),
};
export const dynamicParams = false;

export function generateStaticParams() {
  return [{ projectId: PROJECT, phaseId: PHASE_ID }];
}

export default function PhasePage() {
  return <PhaseRoute />;
}
