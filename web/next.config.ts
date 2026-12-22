import type { NextConfig } from "next";

import { VERSION_REDIRECT } from "./src/app/(app)/documents/legacy";
import { DESIGN_PAGES_REDIRECT } from "./src/app/(app)/projects/[projectId]/design/[build]/pages-redirect";
import { MEMBERS_REDIRECT } from "./src/app/(app)/settings/members-redirect";
import { OLD_PAGES_REDIRECTS } from "./src/app/old-pages-redirect";
import { APP_CSP } from "./src/lib/csp";

/**
 * knowledge web app — Next.js config (P12.S1 scaffold).
 *
 * `output: "standalone"` emits `.next/standalone/server.js` so a later deploy
 * (P14) can run the lean traced Node server in a container. It is build-only:
 * `next dev` / `next start` ignore it, so local dev is unaffected.
 *
 * Only the generic, everywhere-safe security headers ship here, plus (P30.S12)
 * the app-wide CSP from `src/lib/csp.ts`. HSTS and the production edge/nginx
 * wiring are a deploy concern. The BFF proxy + auth boundary land in P12.S2.
 */
const nextConfig: NextConfig = {
  output: "standalone",
  // Next 16.3+ writes `AGENTS.md` and `CLAUDE.md` into web/ when `next dev` runs
  // under an AI coding agent. The repo's agent rules live in the root CLAUDE.md;
  // keep the dev server from adding untracked instruction files beside it.
  agentRules: false,
  experimental: {
    // Off: with it on, Next 16.3 predicts a link's route tree from the URL and puts the raw
    // `@org` segment in its prefetch request, while the server renders that param encoded
    // (`%40org`). The client reads the mismatch as a dynamic rewrite, invalidates the whole route
    // cache and re-prefetches every visible link, forever: an idle Library tab re-requested each
    // public `/@org/...` link many times a second. Off, every link learns its tree from the server
    // once and keeps it (`tests/next-config.test.ts`).
    optimisticRouting: false,
  },
  // P63 (operator decision 4, D152-kw) — an old past-version page opens the document's Versions
  // view, `/documents/<id>?v=<v>`, its query kept. A config redirect answers before the proxy and
  // before any page, so no page script under the reader's nonce CSP does it (`legacy.ts`).
  // P88-ms — Members (`/members`) is a part of Org settings: a permanent redirect there (`members-redirect.ts`).
  // P104 — a design build's old every-page list lands on the build's viewer (`pages-redirect.ts`).
  // Nothing is sold: `/pricing` and `/refund` land on the landing (`old-pages-redirect.ts`).
  async redirects() {
    return [
      { ...VERSION_REDIRECT },
      { ...MEMBERS_REDIRECT },
      { ...DESIGN_PAGES_REDIRECT },
      ...OLD_PAGES_REDIRECTS.map((r) => ({ ...r })),
    ];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          {
            key: "Permissions-Policy",
            value: "camera=(), microphone=(), geolocation=()",
          },
          { key: "X-Frame-Options", value: "DENY" },
          // P30.S12 — the app-wide CSP (defense in depth; `src/lib/csp.ts`). The
          // reader routes get a stricter per-request superset with a script nonce
          // from `src/proxy.ts`. (The raw relays' exemptions left with HTML explainers, P101.)
          { key: "Content-Security-Policy", value: APP_CSP },
        ],
      },
    ];
  },
};

export default nextConfig;
