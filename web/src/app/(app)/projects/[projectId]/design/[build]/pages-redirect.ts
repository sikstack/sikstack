/**
 * `next.config.ts`'s rule for a design build's old every-page list (P84), `/projects/<id>/design/<build>/pages`: since
 * P104 a round's build offers only its round, so that address answers a permanent redirect (308) to the build's viewer,
 * `/projects/<id>/design/<build>`, its query kept. A config redirect answers before the proxy and before any page (a
 * page's own `redirect()` would stream under the Design loading boundary and redirect only on the client), so an
 * address shared before lands on the viewer by a full page load, with the viewer's CSP; signed out, the viewer sends
 * the visitor to sign in as every app page does.
 */
export const DESIGN_PAGES_REDIRECT = {
  source: "/projects/:projectId/design/:build/pages",
  destination: "/projects/:projectId/design/:build",
  permanent: true,
} as const;
