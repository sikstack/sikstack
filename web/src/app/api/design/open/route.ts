import { NextResponse } from "next/server";

import { buildPath, isBuildId, isProjectId, openDesignBuild } from "@/lib/design/open";
import { loginHref } from "@/lib/next-path";
import { openSession, readSessionCookie } from "@/lib/session";

// Open a design build: `GET /api/design/open?project=<id>&build=<id>[&path=/page/][&exact=1]`.
//
// The viewer links this route ("Open in new tab", top level); it asks the API for a ticket to
// that one build for the signed-in member (`lib/design/open.ts`) and answers a 303 to the build's
// friendly address on the user-pages domain, which trades the ticket for its own first-party
// cookie there. The app's session never leaves this origin: only the one-minute, one-use ticket
// rides the redirect. (The viewer's frames do not come here: they load a frame session's host,
// P101.)
//
// No other site, a build's own script included, may make the app mint a ticket by its request
// alone: only a request whose `Sec-Fetch-Site` is `same-origin` or `none` (a typed address) gets
// one. A link clicked on another site (a chat, a pull request) is a top-level navigation: it is
// answered with a page of the app's own whose one link is this same address, and the person's press
// there is a same-origin request, which the `SameSite=Strict` session rides too. That page never
// moves on by itself: a redirect from another site would then be enough for a ticket. Anything else
// from another site (an image, a fetch, a frame) is refused.
//
// Signed out: the sign-in page, back here after. A project or build the member cannot see: 404, as
// the API answers.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

function plain(status: number, line: string): NextResponse {
  return new NextResponse(`${line}\n`, {
    status,
    headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" },
  });
}

/**
 * The press page's look: the sign-in card's (`/login`; `(auth)/layout.tsx`, `signin.css`), light as that page is. A route
 * handler cannot reach the app's sheets, which Next hashes, so the few rules it needs stand here under their own class
 * names, value for value; `tests/design-open.test.ts` holds the tokens equal to `tokens.css`'s and `bundle.css`'s.
 */
const PRESS_STYLE = `
@font-face { font-family: "IBM Plex Sans"; font-weight: 400; font-display: swap; src: url("/fonts/plex/IBMPlexSans-Regular.woff2") format("woff2"); }
@font-face { font-family: "IBM Plex Sans"; font-weight: 500; font-display: swap; src: url("/fonts/plex/IBMPlexSans-Medium.woff2") format("woff2"); }
@font-face { font-family: "IBM Plex Sans"; font-weight: 600; font-display: swap; src: url("/fonts/plex/IBMPlexSans-SemiBold.woff2") format("woff2"); }
:root {
  --bg: #f2f4f7; --surface: #ffffff; --ink: #14171c; --ink-2: #4a5362; --line: #d9dde3; --accent: #1d4ed8; --on-accent: #ffffff;
  --space-2: 8px; --space-4: 16px; --space-5: 24px; --space-6: 32px; --space-7: 48px; --radius-m: 6px;
  --fs-text: 14px; --fs-head: 16px; --fs-title: 22px; --lh-text: calc(20 / 14); --lh-title: calc(28 / 22);
  --control-h: 44px; --top-h: 56px;
  color-scheme: light; -webkit-text-size-adjust: 100%;
}
*, *::before, *::after { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 400 var(--fs-text)/var(--lh-text) "IBM Plex Sans", system-ui, sans-serif; -webkit-font-smoothing: antialiased; }
h1, p { margin: 0; }
h1 { font-size: var(--fs-title); line-height: var(--lh-title); font-weight: 600; text-wrap: balance; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.app { container: app / inline-size; min-height: 100vh; }
.top { container: top / inline-size; background: var(--surface); border-bottom: 1px solid var(--line); }
/* the 2px: the wordmark stands where the sign-in bar's hidden account slot puts it */
.top-row { display: flex; align-items: center; min-height: var(--top-h); padding-bottom: 2px; }
.mark { display: inline-flex; align-items: center; height: var(--control-h); padding: 0 var(--space-4); font-size: var(--fs-head); font-weight: 600; line-height: 1; }
.app-main { padding: var(--space-5) var(--space-4) var(--space-7); }
.signin-col { display: flex; flex-direction: column; gap: var(--space-4); max-width: 26em; margin-inline: auto; }
.panel { border: 1px solid var(--line); border-radius: var(--radius-m); background: var(--surface); }
.panel-body { display: flex; flex-direction: column; gap: var(--space-5); padding: var(--space-4); }
.block-text { color: var(--ink-2); text-wrap: pretty; }
.btn-primary { display: flex; align-items: center; justify-content: center; height: var(--control-h); padding: 0 var(--space-4); border: 1px solid var(--accent); border-radius: var(--radius-m); background: var(--accent); color: var(--on-accent); font-weight: 500; line-height: 1; text-decoration: none; white-space: nowrap; }
.btn-primary:hover { border-color: color-mix(in srgb, var(--accent) 86%, var(--ink)); background: color-mix(in srgb, var(--accent) 86%, var(--ink)); }
@container top (max-width: 26em) { .top-row { min-height: 0; } }
@container app (min-width: 72em) {
  .app-main { padding-inline: var(--space-6); }
  .signin-col { padding-top: var(--space-7); }
  .mark { margin-left: var(--space-2); }
}
`;

/** The page a link on another site opens: the same address again, for the person to press. */
function pressPage(address: string): NextResponse {
  // `address` is `URLSearchParams`' own serialization, so `&` is all there is to escape.
  const href = address.replaceAll("&", "&amp;");
  const page = `<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Open this design build? · sikstack</title>
<style>${PRESS_STYLE}</style></head>
<body><div class="app">
<header class="top"><div class="top-row"><span class="mark">sikstack</span></div></header>
<main class="app-main"><div class="signin-col">
<h1>Open this design build?</h1>
<div class="panel"><div class="panel-body">
<p class="block-text">You clicked this link on another site, so sikstack asks before it opens the build.</p>
<a class="btn-primary" href="${href}">Open the build</a>
</div></div>
</div></main>
</div></body>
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

export async function GET(req: Request): Promise<Response> {
  const site = req.headers.get("sec-fetch-site");
  const elsewhere = site !== null && site !== "same-origin" && site !== "none";
  const clicked =
    req.headers.get("sec-fetch-mode") === "navigate" && req.headers.get("sec-fetch-dest") === "document";
  if (elsewhere && !clicked) {
    return plain(403, "Open a design build from sikstack.");
  }
  const url = new URL(req.url);
  const project = url.searchParams.get("project");
  const build = url.searchParams.get("build");
  const path = buildPath(url.searchParams.get("path"));
  const exact = url.searchParams.get("exact") === "1";
  if (!isProjectId(project) || !isBuildId(build) || path === null) {
    return plain(400, "This design build address is malformed.");
  }

  const here = `/api/design/open?${url.searchParams.toString()}`;
  if (elsewhere) return pressPage(here);

  const token = openSession(readSessionCookie(req));
  if (!token) {
    return new NextResponse(null, {
      status: 303,
      headers: { Location: loginHref(here), "Cache-Control": "no-store" },
    });
  }

  const answer = await openDesignBuild(token, project, build, path, exact);
  if (answer.ok) {
    return new NextResponse(null, {
      status: 303,
      headers: {
        Location: answer.url,
        "Cache-Control": "no-store",
        // The ticket is in the address: never send it on as a referrer.
        "Referrer-Policy": "no-referrer",
      },
    });
  }
  if (answer.status === 401) return plain(401, "Sign in again to open this design build.");
  if (answer.status === 404 || answer.status === 403) return plain(404, "This design build was not found.");
  if (answer.status === 503) return plain(503, "This server does not serve design builds.");
  return plain(502, "The design build could not be opened.");
}
