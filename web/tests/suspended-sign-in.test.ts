import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), refresh: vi.fn(), push: vi.fn() }),
  usePathname: () => "/login",
  redirect: vi.fn(),
}));

const { POST: loginPOST } = await import("@/app/api/auth/login/route");
const { errorFor } = await import("@/app/(auth)/sign-in-form");
const { SIGN_IN_COPY } = await import("@/content/auth");

// The operator's stop button (`python -m server.suspend`): the API answers a suspended
// account's right password with 403 `{detail: "suspended"}` and no token. The BFF passes
// it on as its own 423 with no cookie (a bare status, never the API's text), and the
// sign-in form shows one plain line for it. Every other 403 stays an upstream fault.

beforeAll(() => {
  process.env.SESSION_SECRET = "s3-suspend-test-secret-not-a-real-one";
  process.env.KB_API_BASE_URL = "http://kb.test:8766";
});
beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn());
});
afterEach(() => {
  vi.unstubAllGlobals();
});

function stubKb(status: number, body: unknown) {
  vi.mocked(fetch).mockImplementation(() =>
    Promise.resolve(
      new Response(JSON.stringify(body), {
        status,
        headers: { "content-type": "application/json" },
      }),
    ),
  );
}

function login(ip: string) {
  return loginPOST(
    new Request("http://localhost:3030/api/auth/login", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "sec-fetch-site": "same-origin",
        "x-forwarded-for": ip,
      },
      body: JSON.stringify({ email: "abuser@example.com", password: "correct-horse" }),
    }),
  );
}

describe("a suspended account's sign-in", () => {
  it("is a bare 423 with no cookie", async () => {
    stubKb(403, { detail: "suspended", status: "suspended", email: "abuser@example.com" });
    const res = await login("10.9.3.1");
    expect(res.status).toBe(423);
    expect(res.headers.get("set-cookie")).toBeNull();
    await expect(res.json()).resolves.toEqual({ ok: false });
  });

  it("leaves every other 403 an upstream fault (502)", async () => {
    stubKb(403, { detail: "forbidden" });
    const res = await login("10.9.3.2");
    expect(res.status).toBe(502);
    expect(res.headers.get("set-cookie")).toBeNull();
  });

  it("reads as the one suspended line on sign-in", () => {
    expect(errorFor("sign-in", 423)).toBe("suspended");
    expect(errorFor("sign-up", 423)).toBe("failed");
    expect(errorFor("sign-in", 403)).toBe("failed");
    expect(SIGN_IN_COPY.errors.suspended).toBe("This account is suspended.");
  });
});
