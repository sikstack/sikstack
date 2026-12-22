import { z } from "zod";

import { json } from "@/lib/bff";
import { approveConnect, declineConnect } from "@/lib/knowledge/connect";
import { ApiError } from "@/lib/knowledge/client";
import {
  asOrgId,
  assertSameOrigin,
  openSession,
  ORG_COOKIE,
  orgCookieOptions,
  readSessionCookie,
} from "@/lib/session";

// The connect page's two writes (job 09, `/connect?code=…`): Connect (`approve`) and Don't
// connect (`decline`), relayed to the API's `POST /app/connect/{code}/approve|decline`
// (`server/installs_api.py`) with the session's token, which never reaches the browser. Under
// `/api/auth/` because the edge sends only that part of `/api/` to the web app.
//
// The ordered checks, cheapest first: JSON only (415), same origin (403), a session (401), the
// body's shape (422). The body is `{code, action, org_id?, project_id?, new_name?}`: the pick, as
// the column's `approveBody` makes it, relayed to the API as given. The API's meaningful statuses
// pass through bare, so the page maps them (410 the code no longer works, 403 another account
// owns the install, 404 the project is not this account's, 409 the new name is taken, 401 signed
// out, 400 a bad pick); anything else is a 502. No refusal's words pass through: no count refuses
// a new project (an org holds any number). Approve answers `{ok, project: {id, name}}` (a Library
// sign-in: `{ok, org: {id, name}}`) and makes the org it connected in the active one, so the way on (the
// project's Workspace, or the Library) opens there.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const uuid = z.string().regex(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i);

const bodySchema = z
  .object({
    code: z.string().min(1).max(40),
    action: z.enum(["approve", "decline"]),
    org_id: uuid.optional(),
    project_id: uuid.optional(),
    new_name: z.string().min(1).max(200).optional(),
  })
  .strict();

const PASS_THROUGH = [400, 401, 403, 404, 409, 410];

export async function POST(req: Request): Promise<Response> {
  if (!(req.headers.get("content-type") ?? "").includes("application/json")) {
    return json(415, { ok: false });
  }
  if (!assertSameOrigin(req)) {
    return json(403, { ok: false });
  }
  const token = openSession(readSessionCookie(req));
  if (!token) return json(401, { ok: false });

  let raw: unknown;
  try {
    raw = await req.json();
  } catch {
    return json(400, { ok: false });
  }
  const parsed = bodySchema.safeParse(raw);
  if (!parsed.success) return json(422, { ok: false });
  const { code, action, org_id, project_id, new_name } = parsed.data;

  try {
    if (action === "decline") {
      await declineConnect(token, code);
      return json(200, { ok: true });
    }
    const approval = await approveConnect(token, code, {
      ...(org_id ? { org_id: org_id.toLowerCase() } : {}),
      ...(project_id ? { project_id: project_id.toLowerCase() } : {}),
      ...(new_name !== undefined ? { new_name } : {}),
    });
    // A link's answer names its project, a Library sign-in's its org (and no project).
    const res = json(200, {
      ok: true,
      ...(approval.project ? { project: { id: approval.project.id, name: approval.project.name } } : {}),
      ...(approval.org ? { org: { id: approval.org.id, name: approval.org.name } } : {}),
    });
    const connectedOrg = asOrgId(approval.org_id);
    if (connectedOrg) res.cookies.set(ORG_COOKIE, connectedOrg, orgCookieOptions());
    return res;
  } catch (error) {
    if (error instanceof ApiError) {
      return json(PASS_THROUGH.includes(error.status) ? error.status : 502, {
        ok: false,
      });
    }
    return json(500, { ok: false });
  }
}
