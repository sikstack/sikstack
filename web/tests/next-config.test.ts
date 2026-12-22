import { describe, expect, it } from "vitest";

const nextConfig = (await import("../next.config")).default;

// Next 16.3 turns optimistic routing on by default. With it on, a prefetch predicted from a public
// `/@org/...` link carries the raw `@org` segment while the server renders it as `%40org`; the client
// reads that as a dynamic rewrite, invalidates its whole route cache and prefetches every visible
// link again, without end. The browser is what shows the loop; this holds the setting that ends it.
describe("link prefetching", () => {
  it("keeps optimistic routing off, so public /@org links are prefetched once, not in a loop", () => {
    expect(nextConfig.experimental?.optimisticRouting).toBe(false);
  });
});

// P104 — a design build's old every-page list (`…/design/<build>/pages`) answers a redirect to the build's viewer
// before any page renders (a page's own `redirect()` streams under the Design loading boundary: a 200, then a
// client-side redirect, which the browser check caught).
describe("a design build's old every-page address", () => {
  it("redirects to the build's viewer, before any page", async () => {
    const rules = (await nextConfig.redirects?.()) ?? [];
    expect(rules).toContainEqual({
      source: "/projects/:projectId/design/:build/pages",
      destination: "/projects/:projectId/design/:build",
      permanent: true,
    });
  });
});
