import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GET as rawGET } from "@/app/api/documents/[id]/raw/route";
import { RAW_RETIRED } from "@/app/api/documents/[id]/raw/retired";
import { GET as versionRawGET } from "@/app/api/documents/[id]/versions/[v]/raw/route";

import nextConfig from "../next.config";

// P101 — HTML explainers are retired, so the two raw-HTML relays serve no HTML to anyone:
// both answer the same plain-text 410, whatever the id, the version or the caller, and
// never call the API (an upstream that would still answer HTML is never asked). The
// next.config exemptions that let the app frame them are gone too, so the global
// `X-Frame-Options: DENY` holds on their paths.

const HTML = "<!DOCTYPE html><html><body><h1>Quiz</h1><script>1</script></body></html>";

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        new Response(HTML, { status: 200, headers: { "content-type": "text/html" } }),
      ),
    ),
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
});

async function expectRetired(res: Response) {
  expect(res.status).toBe(410);
  expect(res.headers.get("content-type")).toBe("text/plain; charset=utf-8");
  expect(res.headers.get("x-content-type-options")).toBe("nosniff");
  expect(res.headers.get("cache-control")).toBe("no-store");
  expect(res.headers.get("content-security-policy")).toBeNull();
  expect(res.headers.get("x-frame-options")).toBeNull();
  const body = await res.text();
  expect(body).toBe(RAW_RETIRED);
  expect(body).not.toContain("<");
}

describe("the retired raw relays (P101)", () => {
  it("/api/documents/[id]/raw is a plain-text 410 and never reads upstream", async () => {
    await expectRetired(rawGET());
    expect(fetch).not.toHaveBeenCalled();
  });

  it("/api/documents/[id]/versions/[v]/raw is the same 410", async () => {
    await expectRetired(versionRawGET());
    expect(fetch).not.toHaveBeenCalled();
  });

  it("next.config no longer exempts either path from the global DENY", async () => {
    const rules = (await nextConfig.headers?.()) ?? [];
    expect(rules.map((r) => r.source).filter((s) => s.includes("/raw"))).toEqual([]);
    const global = rules.find((r) => r.source === "/:path*");
    expect(global?.headers).toContainEqual({ key: "X-Frame-Options", value: "DENY" });
  });
});
