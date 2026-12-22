/**
 * P30.S12 — the app's Content-Security-Policy, defense in depth (P29 *Render
 * model*: "the format needs no CSP relaxation … P30 should add one").
 *
 * Two layers:
 *
 * - **`APP_CSP`, every response** (next.config.ts `headers()`, so it also covers
 *   prerendered marketing pages): no plugins, no `<base>` hijack, only
 *   same-origin frames (nothing of ours is framed since HTML explainers were retired;
 *   a Design build's viewer widens this, below), never framed by another site (it
 *   matches `X-Frame-Options: DENY`), and images only from this origin or `data:`.
 *   It sets no `script-src`: a prerendered page cannot carry a per-request nonce, and
 *   Next's inline bootstrap scripts would otherwise be blocked.
 *
 * - **`readerCsp(nonce)`, the reader routes** (`src/proxy.ts`, per request):
 *   `APP_CSP` plus `script-src 'self' 'nonce-…' 'strict-dynamic'`. Next reads the
 *   nonce from the request's CSP header and stamps it on every script it emits,
 *   so a script that did not come from Next — which the render pipeline could
 *   never produce anyway — does not run. Dev adds `'unsafe-eval'`, which React's
 *   development build needs, and trusts same-origin scripts instead of
 *   `'strict-dynamic'` (see `readerCsp`); production never does either.
 *
 * - **`designViewerCsp(source)`, a Design build's viewer only** (P77,
 *   `/projects/<id>/design/<build>`,
 *   `src/proxy.ts`, per request): `APP_CSP` with
 *   `frame-src 'self' <the user-pages domain's hosts>`, one wildcard formed from
 *   `KB_DESIGN_PAGES_ORIGIN` (the API's pattern, `{label}` as the host's whole first label:
 *   `https://{label}.sikstack.page` → `https://*.sikstack.page`) at request time, so the
 *   viewer can frame the build's options directions from the frame session it minted
 *   (`s-<sid>.<pages domain>`, a host the proxy cannot know). It names that one domain's
 *   subdomains and nothing broader: never `*` alone, never the app's own domain. The proxy
 *   SETS the response's one `Content-Security-Policy`, replacing `APP_CSP` from
 *   `headers()` (two policies would both be enforced, and `frame-src 'self'` would
 *   block the frames). Every other route keeps `frame-src 'self'`; without
 *   `KB_DESIGN_PAGES_ORIGIN` (or with a malformed one) the viewer keeps it too and frames
 *   nothing. A CSP is the document's: a client-side navigation keeps the policy of
 *   the page it started from, so the viewer is entered by a full page load.
 *
 * No route serves raw HTML any more: the explainers' raw relays answer a plain-text
 * 410, so the `sandbox` policy they carried left with them. `style-src` is left open:
 * React's `style={…}` props are inline style attributes on existing surfaces; the
 * native pipeline itself emits none.
 */

const APP_DIRECTIVES = [
  "object-src 'none'",
  "base-uri 'none'",
  "frame-src 'self'",
  "frame-ancestors 'none'",
  "img-src 'self' data:",
] as const;

export const APP_CSP = APP_DIRECTIVES.join("; ");

/** The pages that render document bodies: `/documents/…` and the `/@{org}/…` pretty and reader URLs. */
export function isReaderPath(pathname: string): boolean {
  return pathname.startsWith("/documents/") || pathname.startsWith("/@");
}

export function readerCsp(nonce: string, dev = false): string {
  // P30.S13 — in dev, Next 16 (Turbopack) renders the segment's `loading.tsx` and
  // client-chunk `<script src>` tags into the HTML WITHOUT the nonce; under
  // `'strict-dynamic'` (which makes `'self'` inert) the browser blocks them and the
  // reader never hydrates. Production nonces every script it emits (verified), so only
  // dev drops `'strict-dynamic'` and trusts same-origin scripts, beside the
  // `'unsafe-eval'` React's development build already needs.
  const script = dev
    ? `script-src 'self' 'nonce-${nonce}' 'unsafe-eval'`
    : `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'`;
  return [...APP_DIRECTIVES, script].join("; ");
}

/** A fresh per-request nonce: 128 random bits, base64. */
export function newNonce(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  let binary = "";
  for (const b of bytes) binary += String.fromCharCode(b);
  return btoa(binary);
}

/** A design build id: `b` and 25 base32 characters (`server/design/store.py`, `@/lib/design/open`). */
const DESIGN_BUILD_ID = /^b[a-z2-7]{25}$/;

/**
 * A Design build's viewer, `/projects/<id>/design/<build>`; a trailing slash allowed. Its build id, else null. (The
 * old every-page list, `…/<build>/pages`, only redirects to the viewer since P104: it frames nothing.)
 */
export function designViewerBuild(pathname: string): string | null {
  const m = /^\/projects\/[^/]+\/design\/([^/]+)\/?$/.exec(pathname);
  return m && DESIGN_BUILD_ID.test(m[1]) ? m[1] : null;
}

const PLACEHOLDER = "{label}";

/**
 * The user-pages domain's hosts as one CSP source, from the `KB_DESIGN_PAGES_ORIGIN` pattern, read as the API reads it
 * (`server/design/settings.py`): `http(s)://{label}.<domain>[:port]`, `{label}` the whole first label, no path. The
 * label becomes `*`: `https://{label}.sikstack.page` → `https://*.sikstack.page`, and
 * `http://{label}.sikstackpage.localhost:3061` → `http://*.sikstackpage.localhost:3061`. Null when the pattern is unset
 * or malformed.
 */
export function designPagesSource(pattern: string | null | undefined): string | null {
  const raw = (pattern ?? "").trim().replace(/\/+$/, "");
  if (!raw || raw.split(PLACEHOLDER).length !== 2) return null;
  const m = /^(https?):\/\/\{label\}\.([a-z0-9.-]+)(:\d{1,5})?$/i.exec(raw);
  if (!m) return null;
  const domain = m[2].toLowerCase();
  // a real domain under the label: dot-separated labels, at least two, none empty
  if (!/^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$/.test(domain)) return null;
  return `${m[1].toLowerCase()}://*.${domain}${m[3] ?? ""}`;
}

/** The viewer's one policy: the app's, its `frame-src` naming the user-pages domain's hosts. */
export function designViewerCsp(source: string): string {
  return APP_DIRECTIVES.map((d) =>
    d === "frame-src 'self'" ? `frame-src 'self' ${source}` : d,
  ).join("; ");
}
