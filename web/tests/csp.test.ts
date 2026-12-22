import { NextRequest } from "next/server";
import { afterEach, describe, expect, it } from "vitest";

import {
  APP_CSP,
  designPagesSource,
  designViewerBuild,
  designViewerCsp,
  isReaderPath,
  newNonce,
  readerCsp,
} from "@/lib/csp";
import { proxy } from "@/proxy";

// P30.S12 — the app CSP (defense in depth). Core because a wrong policy either
// silently disables the defense or blanks every reader page in production.

describe("app CSP", () => {
  it("blocks plugins, <base> hijack, foreign frames and third-party images everywhere", () => {
    expect(APP_CSP).toBe(
      "object-src 'none'; base-uri 'none'; frame-src 'self'; frame-ancestors 'none'; img-src 'self' data:",
    );
  });

  it("gives the reader routes a nonce'd script-src on top of the app policy", () => {
    const nonce = newNonce();
    expect(nonce).toMatch(/^[A-Za-z0-9+/]{22}==$/);
    expect(newNonce()).not.toBe(nonce);
    const policy = readerCsp(nonce);
    expect(policy.startsWith(`${APP_CSP}; `)).toBe(true);
    expect(policy).toContain(
      `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'`,
    );
    expect(policy).not.toContain("unsafe-eval");
    expect(policy).not.toContain("unsafe-inline");
    // dev: React needs eval, and Next's dev server leaves its chunk tags un-nonced, so
    // same-origin scripts are trusted instead of 'strict-dynamic' (P30.S13)
    const dev = readerCsp(nonce, true);
    expect(dev).toContain("'unsafe-eval'");
    expect(dev).toContain(`script-src 'self' 'nonce-${nonce}'`);
    expect(dev).not.toContain("strict-dynamic");
  });

  it("scopes the nonce policy to the pages that render document bodies", () => {
    expect(isReaderPath("/documents/12")).toBe(true);
    expect(isReaderPath("/documents/12/versions/2")).toBe(true);
    expect(isReaderPath("/@acme/proj/books/b/c")).toBe(true);
    expect(isReaderPath("/documents")).toBe(false);
    expect(isReaderPath("/dashboard")).toBe(false);
    expect(isReaderPath("/")).toBe(false);
  });
});

// P77 — a Design build's viewer frames that build's options directions, from a frame session's host on the
// user-pages domain (P101). Core because one wrong policy either blocks the frames (two policies on the response, or
// the wrong domain) or opens `frame-src` app-wide.
describe("the Design viewer's CSP", () => {
  const build = "babcdefghijklmnopqrstuvwxy";
  const pattern = "http://{label}.sikstackpage.localhost:3061";
  const source = "http://*.sikstackpage.localhost:3061";

  it("names the build of its viewer, and only that route", () => {
    expect(designViewerBuild(`/projects/p1/design/${build}`)).toBe(build);
    expect(designViewerBuild(`/projects/p1/design/${build}/`)).toBe(build);
    for (const path of [
      // P104: the old every-page list only redirects to the viewer; it frames nothing.
      `/projects/p1/design/${build}/pages`,
      "/projects/p1/design",
      "/projects/p1/design/",
      "/projects/p1/design/not-a-build",
      `/projects/p1/design/${build}/more`,
      `/projects/p1/design/${build}/pages/more`,
      "/projects/p1/design/not-a-build/pages",
      `/projects/p1/feedback/${build}`,
      `/design/${build}`,
      "/dashboard",
    ])
      expect(designViewerBuild(path)).toBeNull();
  });

  it("forms the user-pages domain's one wildcard from KB_DESIGN_PAGES_ORIGIN, as the API reads it", () => {
    expect(designPagesSource(pattern)).toBe(source);
    expect(designPagesSource(`${pattern}/`)).toBe(source);
    expect(designPagesSource("https://{label}.sikstack.page")).toBe("https://*.sikstack.page");
    for (const bad of [
      undefined,
      null,
      "",
      "  ",
      "https://sikstack.page", // no {label}
      "https://{label}.{label}.page", // two
      "https://x-{label}.sikstack.page", // not the whole first label
      "https://www.{label}.sikstack.page",
      "https://{label}", // no domain under it
      "https://{label}.page", // one label under it: a whole top-level domain
      "ftp://{label}.sikstack.page",
      "https://{label}.sikstack.page/path",
      "https://{label}.sikstack.page?x=1",
      "https://user@{label}.sikstack.page",
      "https://{label}.sik stack.page",
      "https://d-{build}.sikstack.com", // the legacy pattern
      "not a url {label}",
    ])
      expect(designPagesSource(bad)).toBeNull();
  });

  it("is the app's one policy with frame-src naming that domain's hosts, nothing wider", () => {
    const policy = designViewerCsp(source);
    expect(policy).toBe(
      `object-src 'none'; base-uri 'none'; frame-src 'self' ${source}; frame-ancestors 'none'; img-src 'self' data:`,
    );
    expect(policy).not.toMatch(/frame-src[^;]*\s\*(\s|;|$)/);
    expect(policy).not.toContain("sikstack.localhost");
    expect(policy.match(/frame-src/g)).toHaveLength(1);
  });

  describe("in the proxy", () => {
    const saved = process.env.KB_DESIGN_PAGES_ORIGIN;
    afterEach(() => {
      if (saved === undefined) delete process.env.KB_DESIGN_PAGES_ORIGIN;
      else process.env.KB_DESIGN_PAGES_ORIGIN = saved;
    });
    const csp = (path: string) =>
      proxy(new NextRequest(`http://sikstack.localhost:3030${path}`)).headers.get(
        "content-security-policy",
      );

    it("sets the viewer's one policy, replacing APP_CSP, and leaves every other route to APP_CSP", () => {
      process.env.KB_DESIGN_PAGES_ORIGIN = pattern;
      expect(csp(`/projects/p1/design/${build}`)).toBe(designViewerCsp(source));
      // other routes: the proxy sets none, so next.config's `headers()` APP_CSP is the one policy
      for (const path of ["/projects/p1/design", "/dashboard", "/projects/p1/feedback"])
        expect(csp(path)).toBeNull();
      // the reader's nonce policy stands, with frame-src 'self'
      expect(csp("/documents/12")).toContain("frame-src 'self';");
    });

    it("frames nothing without KB_DESIGN_PAGES_ORIGIN or with a malformed one", () => {
      delete process.env.KB_DESIGN_PAGES_ORIGIN;
      expect(csp(`/projects/p1/design/${build}`)).toBeNull();
      process.env.KB_DESIGN_PAGES_ORIGIN = "http://design.example.com";
      expect(csp(`/projects/p1/design/${build}`)).toBeNull();
    });
  });
});
