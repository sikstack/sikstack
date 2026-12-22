import "server-only";

import { ApiError, getJson, sendJson } from "@/lib/knowledge/client";
import type { DesignBuild, DesignBuildVersion, DesignManifest } from "@/sikstack/design/model";

// The Design service's members' reads (`server/design_api.py`), server to server with the
// member's session: a project's builds, newest first, one build with its manifest, and a frame
// session for the viewer. A
// project or build the member cannot see is the API's 404 (`ApiError`), the caller's to map.

/** `GET /app/projects/{id}/design/builds` → `{builds}`, newest first. */
export async function listDesignBuilds(token: string, projectId: string): Promise<DesignBuild[]> {
  const body = await getJson<{ builds?: DesignBuild[] }>(
    `/app/projects/${encodeURIComponent(projectId)}/design/builds`,
    { token },
  );
  return Array.isArray(body?.builds) ? body.builds : [];
}

/** `GET /app/projects/{id}/design/builds/{build}` → `{build, manifest, versions}`. */
export async function getDesignBuild(
  token: string,
  projectId: string,
  buildId: string,
): Promise<{ build: DesignBuild; manifest: DesignManifest; versions: DesignBuildVersion[] }> {
  const body = await getJson<{
    build: DesignBuild;
    manifest: DesignManifest | null;
    versions?: DesignBuildVersion[];
  }>(
    `/app/projects/${encodeURIComponent(projectId)}/design/builds/${encodeURIComponent(buildId)}`,
    { token },
  );
  const manifest = body.manifest && typeof body.manifest === "object" ? body.manifest : {};
  const versions = Array.isArray(body.versions) ? body.versions : [];
  return { build: body.build, manifest, versions };
}

/**
 * `POST /app/projects/{id}/design/builds/{build}/frame` → the origin of a fresh frame session for this member and build
 * (`s-<sid>.<pages domain>`, P101): the viewer frames the build's directions from it, with no cookie, as a cross-site
 * frame needs. Null when the server has none to give (no user-pages domain: its 503) or answers something else: the
 * viewer then frames nothing. A project or build the member cannot see is the API's 404 (`ApiError`), as for the read.
 */
export async function openDesignFrame(
  token: string,
  projectId: string,
  buildId: string,
): Promise<string | null> {
  let body: { origin?: unknown };
  try {
    body = await sendJson<{ origin?: unknown }>(
      `/app/projects/${encodeURIComponent(projectId)}/design/builds/${encodeURIComponent(buildId)}/frame`,
      "POST",
      undefined,
      { token },
    );
  } catch (error) {
    if (error instanceof ApiError) return null;
    throw error;
  }
  if (typeof body?.origin !== "string") return null;
  try {
    const url = new URL(body.origin);
    if ((url.protocol !== "http:" && url.protocol !== "https:") || url.origin !== body.origin) return null;
    return url.origin;
  } catch {
    return null;
  }
}
