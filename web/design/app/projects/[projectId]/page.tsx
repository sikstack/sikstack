import type { Metadata } from "next";

import { AWAY_TITLE, otherProjects } from "../../../lib/away";
import { ProjectHomeRoute } from "../../../lib/project-home-screens";
import { PROJECT, RECORDING } from "../../../lib/recording";
import { AwayScreen } from "../../../lib/screens";

// Project home (P89-v2.S1's design), at production's address (`src/app/(app)/projects/[projectId]/page.tsx`), for the
// recording's project. The title is the project's name, as production's folder layout sets it. The other projects org
// home lists are stubs at this route (`otherProjects`), so a prefetch of their links finds this route's files.
export const dynamicParams = false;

export function generateStaticParams() {
  return [PROJECT, ...otherProjects(PROJECT)].map((projectId) => ({ projectId }));
}

export async function generateMetadata({ params }: { params: Promise<{ projectId: string }> }): Promise<Metadata> {
  const { projectId } = await params;
  return { title: projectId === PROJECT ? RECORDING.shell.project.name : AWAY_TITLE };
}

export default async function ProjectHomePage({ params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params;
  if (projectId !== PROJECT) return <AwayScreen path={`/projects/${encodeURIComponent(projectId)}`} />;
  return <ProjectHomeRoute />;
}
