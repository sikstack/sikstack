import { NextResponse } from "next/server";

import { isBuildId, isProjectId } from "@/lib/design/open";

// The way back from a build's host to its viewer: `GET /api/design/viewer?project=<id>&build=<id>`.
//
// A build lives on the user-pages domain, another site from the app (P101), and the app's session cookie is
// `SameSite=Strict`: a link from the build's refusal page straight to the viewer arrives with no session, so a signed-in
// member would land on the sign-in form. This route answers a page of the app's own that moves on to the viewer
// (`<meta http-equiv="refresh">`, and a link for a browser that does not follow it): that second navigation starts on the
// app, so the session rides it. It reads no cookie and changes nothing; the viewer itself decides who may see the build.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

function plain(status: number, line: string): NextResponse {
  return new NextResponse(`${line}\n`, {
    status,
    headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" },
  });
}

export function GET(req: Request): Response {
  const url = new URL(req.url);
  const project = url.searchParams.get("project");
  const build = url.searchParams.get("build");
  if (!isProjectId(project) || !isBuildId(build)) {
    return plain(400, "This design build address is malformed.");
  }
  // Both ids are checked shapes (a uuid, `b` and base32), so the path needs no escaping in the page.
  const viewer = `/projects/${project}/design/${build}`;
  const page = `<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="0;url=${viewer}">
<title>Opening the design build in sikstack</title></head>
<body><p><a href="${viewer}">Open the design build in sikstack</a></p></body>
</html>
`;
  return new NextResponse(page, {
    status: 200,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "Referrer-Policy": "no-referrer",
    },
  });
}
