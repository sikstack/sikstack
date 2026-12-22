import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

// An anonymous server-side read (`getJson` without a session) passes the visitor's address on as
// `X-Real-IP`, so the API's per-address bucket on its anonymous reads (`server/limits.py`) counts each
// reader of a public page, not this server as one client. A signed-in read sends none.

const request = vi.hoisted(() => ({ headers: new Headers() }));

vi.mock("next/headers", () => ({
  cookies: vi.fn(async () => ({ get: () => undefined })),
  headers: vi.fn(async () => request.headers),
}));
vi.mock("@/lib/session", () => ({
  ORG_HEADER: "X-Sikstack-Org",
  getActiveOrg: vi.fn(async () => null),
}));

import { getJson } from "@/lib/knowledge/client";

let fetchMock: ReturnType<typeof vi.fn>;

function sent(): Record<string, string> {
  const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
  return init.headers as Record<string, string>;
}

beforeAll(() => {
  process.env.KB_API_BASE_URL = "http://kb.test";
});
beforeEach(() => {
  request.headers = new Headers({ "x-real-ip": "203.0.113.7" });
  fetchMock = vi.fn(async () => Response.json({ ok: true }));
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe("getJson's visitor address", () => {
  it("forwards the visitor's X-Real-IP on an anonymous read", async () => {
    await getJson("/app/documents/7");
    expect(sent()["X-Real-IP"]).toBe("203.0.113.7");
    expect(sent().Authorization).toBeUndefined();
  });

  it("sends no X-Real-IP on a signed-in read", async () => {
    await getJson("/app/documents/7", { token: "tok" });
    expect(sent()["X-Real-IP"]).toBeUndefined();
    expect(sent().Authorization).toBe("Bearer tok");
  });

  it("sends none when the request has no address, or there is no request", async () => {
    request.headers = new Headers();
    await getJson("/app/documents/7");
    expect(sent()["X-Real-IP"]).toBeUndefined();

    fetchMock.mockClear();
    const { headers } = await import("next/headers");
    vi.mocked(headers).mockRejectedValueOnce(new Error("outside a request"));
    await getJson("/app/sitemap");
    expect(sent()["X-Real-IP"]).toBeUndefined();
  });

  it("lets the caller name the address", async () => {
    await getJson("/app/documents/7", { address: "198.51.100.2" });
    expect(sent()["X-Real-IP"]).toBe("198.51.100.2");
  });
});
