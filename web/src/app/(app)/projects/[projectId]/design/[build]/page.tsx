import type { Metadata } from "next";
import { cookies } from "next/headers";
import { notFound, redirect, unstable_rethrow } from "next/navigation";
import { cache } from "react";

import { DESIGN } from "@/content/design";
import { buildTitle, designHref, shownOptions } from "@/sikstack/design/model";
import { DesignBuildGone } from "@/sikstack/design/viewer";
import { DesignViewer } from "@/sikstack/design/viewer-island";
import { requireIdentity } from "@/lib/auth-guards";
import { getDesignBuild, openDesignFrame } from "@/lib/design/app";
import { getProject } from "@/lib/knowledge/app";
import { ApiError } from "@/lib/knowledge/client";
import { viewerTimeZone } from "@/lib/time-zone";

/**
 * A design build's viewer (P77), the project rail's Design current. Two reads: the project (its name for the
 * gone page; no project of the active org is Not found) and the build with its manifest (`GET …/builds/{id}`;
 * its 404 is the build gone: deleted, or never this project's). The options' directions are
 * framed from a frame session it mints for this member (`openDesignFrame`, P101: a cookie-less host on the user-pages
 * domain), which the proxy's CSP admits (`@/lib/csp`, from `KB_DESIGN_PAGES_ORIGIN`): without one nothing is framed
 * and every page still opens through the open route. The page is entered by a full page load (the list links it so),
 * since the CSP that lets it frame the build is the document's.
 */
const missing = (error: unknown) => error instanceof ApiError && [400, 404, 422].includes(error.status);

/** The build's one read a request (React `cache`): the tab title and the page share it. */
const buildOnce = cache((token: string, project: string, build: string) =>
  getDesignBuild(token, project, build),
);

/** P78, F17: the tab names the build (`Build abc1234 · <project>`), or says it is not found. */
export async function generateMetadata({
  params,
}: {
  params: Promise<{ projectId: string; build: string }>;
}): Promise<Metadata> {
  const { projectId, build } = await params;
  try {
    const { token } = await requireIdentity();
    return { title: buildTitle((await buildOnce(token, projectId, build)).build) };
  } catch (error) {
    unstable_rethrow(error);
    return { title: missing(error) ? DESIGN.gone.title : DESIGN.title };
  }
}

export default async function DesignBuildPage({
  params,
  searchParams,
}: {
  params: Promise<{ projectId: string; build: string }>;
  searchParams: Promise<{ exact?: string | string[] }>;
}) {
  const { projectId, build: buildId } = await params;
  const { exact } = await searchParams;
  const exactParam = Array.isArray(exact) ? exact[0] : exact;
  const { token } = await requireIdentity();
  let projectName: string;
  try {
    projectName = (await getProject(token, projectId)).name;
  } catch (error) {
    unstable_rethrow(error);
    if (missing(error)) notFound();
    throw error;
  }
  let read;
  try {
    read = await buildOnce(token, projectId, buildId);
  } catch (error) {
    unstable_rethrow(error);
    if (missing(error)) return <DesignBuildGone project={projectId} projectName={projectName} />;
    throw error;
  }
  if (read.versions.length > 1 && exactParam !== "1") {
    const newest = read.versions[read.versions.length - 1];
    if (newest && newest.id !== read.build.id) {
      redirect(designHref(projectId, newest.id));
    }
  }
  // P101: the directions are framed from a frame session's own host on the user-pages domain, minted for this member
  // and build only when the list shows them; none (or no user-pages domain) frames nothing.
  const origin = shownOptions(read.manifest)
    ? await openDesignFrame(token, projectId, read.build.id)
    : null;
  const timeZone = viewerTimeZone(await cookies());
  return (
    <DesignViewer
      project={projectId}
      build={read.build}
      manifest={read.manifest}
      versions={read.versions}
      origin={origin}
      timeZone={timeZone}
    />
  );
}
