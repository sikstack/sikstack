import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import {
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";

// Cross-org links: the follow route (`/api/auth/org/follow`), which switches the active org exactly as the org
// menu does and sets the one-shot notice beside it, the page helper (`followOrg`) that sends a miss there only for
// another of the reader's orgs, the loop guard's flag, and the one landing at the root that takes the notice. `next/headers` is mocked: the routes read their own request, the helper the request path.

const nav = vi.hoisted(() => ({ path: null as string | null, fetch: {} as Record<string, string> }));
const auth = vi.hoisted(() => ({ optionalIdentity: vi.fn() }));
vi.mock("next/headers", () => ({
  cookies: vi.fn(async () => ({ get: () => undefined })),
  headers: vi.fn(async () => ({
    get: (name: string) => (name === "x-kb-request-path" ? nav.path : (nav.fetch[name] ?? null)),
  })),
}));
vi.mock("@/lib/auth-guards", () => auth);

const { GET: followGET } = await import("@/app/api/auth/org/follow/route");
const { GET: resetGET, POST: orgPOST } = await import("@/app/api/auth/org/route");
const { followOrg } = await import("@/lib/follow-org-server");
const {
  carriesFollowFlag,
  FOLLOW_NOTICE_COOKIE,
  followHref,
  landOrgFollow,
  notFollowedHref,
  takeFollowNotice,
} = await import("@/lib/follow-org");
const { ORG_FOLLOW } = await import("@/content/org");
const { ORG_COOKIE, SESSION_COOKIE, sealSession } = await import("@/lib/session");

const TOKEN = "0GkQ3vJ8bYd1wZs5RfN7tXcA2eLmPqU9hVjK4oIyB6M";
const ORG_A = "9a8b7c6d-1111-4e5f-9a0b-2c3d4e5f6a7b";
const ORG_B = "2b3c4d5e-2222-4f60-8a1b-3c4d5e6f7a8b";
const USER = { id: "u1", email: "a@b.co", created_at: "2026-01-01T00:00:00+00:00" };
const tenant = (id: string, name: string) => ({
  id,
  name,
  slug: null,
  plan: "free",
  created_at: "2026-01-01T00:00:00+00:00",
});

beforeAll(() => {
  process.env.SESSION_SECRET = "p92-s2-test-secret-not-a-real-one";
  process.env.KB_API_BASE_URL = "http://kb.test:8766";
});
beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn());
  nav.path = null;
  nav.fetch = {};
  auth.optionalIdentity.mockReset();
});
afterEach(() => {
  vi.unstubAllGlobals();
});

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const meIn = (org: string) =>
  json(200, {
    user: USER,
    tenants: [tenant(ORG_A, "A"), tenant(ORG_B, "B")],
    active_tenant_id: org,
  });
const sentHeaders = (n = 0) =>
  (vi.mocked(fetch).mock.calls[n]?.[1] as RequestInit).headers as Record<string, string>;
const setCookies = (res: Response) => res.headers.getSetCookie().map((c) => c.trim());
const orgSetCookie = (res: Response) => setCookies(res).find((c) => c.startsWith(`${ORG_COOKIE}=`));
const noticeSetCookie = (res: Response) =>
  setCookies(res).find((c) => c.startsWith(`${FOLLOW_NOTICE_COOKIE}=`));
/** A switch: the org cookie for `org` AND the notice naming it, nothing else. */
function expectSwitched(res: Response, org: string, name: string, label = "") {
  expect(orgSetCookie(res), label).toContain(`${ORG_COOKIE}=${org}`);
  expect(noticeSetCookie(res), label).toContain(`${FOLLOW_NOTICE_COOKIE}=${encodeURIComponent(name)};`);
  expect(setCookies(res), label).toHaveLength(2);
}
/** No switch: neither cookie (no Set-Cookie at all). */
function expectNothingSet(res: Response, label = "") {
  expect(setCookies(res), label).toEqual([]);
}

const NAVIGATION = {
  "sec-fetch-site": "none",
  "sec-fetch-mode": "navigate",
  "sec-fetch-dest": "document",
};

function followReq(
  query: string,
  { headers = {}, session = true }: { headers?: Record<string, string>; session?: boolean } = {},
) {
  return new Request(`http://localhost:3030/api/auth/org/follow?${query}`, {
    headers: {
      // A typed or pasted address, as a browser sends it.
      ...NAVIGATION,
      ...(session ? { cookie: `${SESSION_COOKIE}=${sealSession(TOKEN)}` } : {}),
      ...headers,
    },
  });
}
const q = (org: string, next: string) =>
  new URLSearchParams({ org, next }).toString();

describe("GET /api/auth/org/follow — the follow", () => {
  it("sets the same cookie as the org menu's switch, after the API confirmed the membership", async () => {
    vi.mocked(fetch).mockResolvedValue(meIn(ORG_B));
    const res = await followGET(followReq(q(ORG_B, "/projects/p1/library?page=2")));
    expect(sentHeaders()["X-Sikstack-Org"]).toBe(ORG_B);
    expect(res.status).toBe(303);
    // The address comes back as it was: the notice rides in a cookie, not in the address.
    expect(res.headers.get("location")).toBe("/projects/p1/library?page=2");
    expect(res.headers.get("cache-control")).toBe("no-store");
    expectSwitched(res, ORG_B, "B");

    vi.mocked(fetch).mockResolvedValue(meIn(ORG_B));
    const menu = await orgPOST(
      new Request("http://localhost:3030/api/auth/org", {
        method: "POST",
        headers: {
          "content-type": "application/x-www-form-urlencoded",
          "sec-fetch-site": "same-origin",
          cookie: `${SESSION_COOKIE}=${sealSession(TOKEN)}`,
        },
        body: new URLSearchParams({ org: ORG_B }).toString(),
      }),
    );
    const followed = orgSetCookie(res);
    expect(followed).toContain(`${ORG_COOKIE}=${ORG_B}`);
    expect(followed).toBe(orgSetCookie(menu));
  });

  it("sets the notice as a short-lived __Host- cookie the page's script reads: Secure, Path=/, no Domain, Strict", async () => {
    vi.mocked(fetch).mockResolvedValue(
      json(200, { user: USER, tenants: [tenant(ORG_A, "A"), tenant(ORG_B, "팀 B; <b>x</b>")], active_tenant_id: ORG_B }),
    );
    const res = await followGET(followReq(q(ORG_B, "/documents/4")));
    const notice = noticeSetCookie(res) ?? "";
    const [pair, ...attrs] = notice.split(";").map((a) => a.trim());
    // Encoded: no raw `;`, `<` or non-ASCII in the header; the landing decodes it and renders it as text.
    expect(pair).toBe(`${FOLLOW_NOTICE_COOKIE}=${encodeURIComponent("팀 B; <b>x</b>")}`);
    expect(FOLLOW_NOTICE_COOKIE.startsWith("__Host-")).toBe(true);
    const lower = attrs.map((a) => a.toLowerCase());
    expect(lower).toContain("secure");
    expect(lower).toContain("path=/");
    expect(lower).toContain("samesite=strict");
    expect(lower.some((a) => a.startsWith("domain"))).toBe(false);
    expect(lower).not.toContain("httponly");
    // 10 s: the follow's 303 lands at once; a notice no page took is gone before a later page or tab could take it.
    expect(lower.filter((a) => a.startsWith("max-age="))).toEqual(["max-age=10"]);
  });

  it("answers a cross-site or same-site request with one link, and sets nothing", async () => {
    for (const site of ["cross-site", "same-site"]) {
      const res = await followGET(
        followReq(q(ORG_B, "/documents/4"), { headers: { "sec-fetch-site": site } }),
      );
      expect(res.status).toBe(403);
      expectNothingSet(res, site);
      const body = await res.text();
      expect(body).toContain("Continue to sikstack");
      expect(body).toContain(
        `href="/api/auth/org/follow?org=${ORG_B}&amp;next=%2Fdocuments%2F4"`,
      );
    }
    expect(fetch).not.toHaveBeenCalled();
  });

  it("answers a client navigation or a prefetch with no RSC payload, and sets nothing", async () => {
    const res = await followGET(followReq(q(ORG_B, "/documents/4"), { headers: { rsc: "1" } }));
    expect(res.status).toBe(200);
    expect(res.headers.get("content-type")).toContain("text/html");
    expectNothingSet(res);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("sets neither cookie for an org the API says the user is not in, and marks the return not followed", async () => {
    vi.mocked(fetch).mockResolvedValue(json(403, { detail: "not a member of that org" }));
    const res = await followGET(followReq(q(ORG_B, "/documents/4")));
    expect(res.status).toBe(303);
    expect(res.headers.get("location")).toBe("/documents/4?org_followed=0");
    expectNothingSet(res);
  });

  it("sets neither cookie when the API acted in another org than the one named, or failed", async () => {
    vi.mocked(fetch).mockResolvedValue(meIn(ORG_A));
    const other = await followGET(followReq(q(ORG_B, "/documents/4")));
    expect(other.headers.get("location")).toBe("/documents/4?org_followed=0");
    expectNothingSet(other);
    vi.mocked(fetch).mockResolvedValue(json(500, { detail: "boom" }));
    const failed = await followGET(followReq(q(ORG_B, "/documents/4")));
    expect(failed.headers.get("location")).toBe("/documents/4?org_followed=0");
    expectNothingSet(failed);
  });

  it("refuses a malformed org without asking the API, and never leaves the site", async () => {
    const bad = await followGET(followReq(q("../../etc", "/documents/4")));
    expect(bad.headers.get("location")).toBe("/documents/4?org_followed=0");
    expectNothingSet(bad);
    expect(fetch).not.toHaveBeenCalled();
    for (const next of ["//evil.example", "https://evil.example", "/%2F%2Fevil.example"]) {
      vi.mocked(fetch).mockResolvedValue(meIn(ORG_B));
      const res = await followGET(followReq(q(ORG_B, next)));
      // Laundered to /dashboard, where the root's landing says so.
      expect(res.headers.get("location")).toBe("/dashboard");
      expectSwitched(res, ORG_B, "B", next);
    }
  });

  it("switches for a return to any page, the address as it was (the root's landing says so wherever it ends)", async () => {
    for (const [next, back] of [
      ["/projects/p1", "/projects/p1"],
      ["/projects/p1/design/b1?x=1", "/projects/p1/design/b1?x=1"],
      ["/projects/p1/workspace/deferred/j1", "/projects/p1/workspace/deferred/j1"],
      ["/feedback/f1", "/feedback/f1"],
      ["/documents/4", "/documents/4"],
      ["/documents/abc", "/documents/abc"],
      ["/@acme/notes/a-slug", "/@acme/notes/a-slug"],
      ["/%40acme/notes/a-slug", "/%40acme/notes/a-slug"],
      ["/@acme/notes/books/b1/c1?lang=en", "/@acme/notes/books/b1/c1?lang=en"],
      ["/dashboard", "/dashboard"],
      ["/no-such-page", "/no-such-page"],
      ["/projects/../dashboard", "/dashboard"],
      ["/documents/%2e%2e/dashboard", "/dashboard"],
    ]) {
      vi.mocked(fetch).mockResolvedValue(meIn(ORG_B));
      const res = await followGET(followReq(q(ORG_B, next)));
      expect(res.status, next).toBe(303);
      expect(res.headers.get("location"), next).toBe(back);
      expectSwitched(res, ORG_B, "B", next);
    }
  });

  it("returns to a route handler under /api/ (no page; the reset would clear the org under the toast) unfollowed", async () => {
    for (const next of ["/api/auth/org?next=/", "/api/auth/org/follow?org=x&next=/", "/projects/../api/auth/org"]) {
      const res = await followGET(followReq(q(ORG_B, next)));
      expect(res.status, next).toBe(303);
      expect(res.headers.get("location"), next).toContain("org_followed=0");
      expectNothingSet(res, next);
    }
    expect(fetch).not.toHaveBeenCalled();
  });

  it("sends a visitor with no session to sign in, back to the page", async () => {
    const res = await followGET(followReq(q(ORG_B, "/documents/4"), { session: false }));
    expect(res.status).toBe(303);
    expect(res.headers.get("location")).toBe("/login?next=%2Fdocuments%2F4");
    expect(fetch).not.toHaveBeenCalled();
  });
});

// Every GET that sets or clears the org cookie acts only on a top-level navigation (`orgCookieGet`): a page's
// `<img>`, `<script>`, stylesheet, `<iframe>` or `fetch()` of it, even from the app's own origin, changes nothing
// (a document's same-origin image switched its reader's org: the review's C01).
describe("the org cookie's GETs — navigations only", () => {
  const SUBRESOURCES: Record<string, string>[] = [
    { "sec-fetch-mode": "no-cors", "sec-fetch-dest": "image" },
    { "sec-fetch-mode": "no-cors", "sec-fetch-dest": "script" },
    { "sec-fetch-mode": "no-cors", "sec-fetch-dest": "style" },
    { "sec-fetch-mode": "navigate", "sec-fetch-dest": "iframe" },
    { "sec-fetch-mode": "cors", "sec-fetch-dest": "empty" },
    { "sec-fetch-mode": "no-cors", "sec-fetch-dest": "empty" },
    { "sec-fetch-mode": "same-origin", "sec-fetch-dest": "empty" },
    // A partial set is no navigation either.
    { "sec-fetch-mode": "navigate" },
    { "sec-fetch-dest": "document" },
    {},
  ];
  const resetReq = (headers: Record<string, string>) =>
    new Request("http://localhost:3030/api/auth/org?next=%2Fprojects%2Fp1", {
      headers: { cookie: `${SESSION_COOKIE}=${sealSession(TOKEN)}`, ...headers },
    });

  it("the follow: a same-origin subresource sets no cookie and asks no API", async () => {
    for (const kind of SUBRESOURCES) {
      const res = await followGET(
        followReq(q(ORG_B, "/documents/4"), {
          headers: { "sec-fetch-site": "same-origin", "sec-fetch-mode": "", "sec-fetch-dest": "", ...kind },
        }),
      );
      expect(res.status, JSON.stringify(kind)).toBe(403);
      expectNothingSet(res, JSON.stringify(kind));
      expect(await res.text()).toContain("Continue to sikstack");
    }
    expect(fetch).not.toHaveBeenCalled();
  });

  it("the follow: a top-level navigation from the app or the address bar, or no metadata at all, switches", async () => {
    const navigations: Record<string, string>[] = [
      NAVIGATION,
      { ...NAVIGATION, "sec-fetch-site": "same-origin" },
      { ...NAVIGATION, "sec-fetch-site": "same-origin", "sec-fetch-user": "?1" },
    ];
    for (const headers of navigations) {
      vi.mocked(fetch).mockResolvedValue(meIn(ORG_B));
      const res = await followGET(followReq(q(ORG_B, "/documents/4"), { headers }));
      expect(res.status).toBe(303);
      expect(res.headers.get("location")).toBe("/documents/4");
      expectSwitched(res, ORG_B, "B");
    }
    vi.mocked(fetch).mockResolvedValue(meIn(ORG_B));
    const bare = await followGET(
      new Request(`http://localhost:3030/api/auth/org/follow?${q(ORG_B, "/documents/4")}`, {
        headers: { cookie: `${SESSION_COOKIE}=${sealSession(TOKEN)}` },
      }),
    );
    expect(bare.status).toBe(303);
    expectSwitched(bare, ORG_B, "B");
  });

  it("the follow: the router's own fetch (RSC), as Chromium sends it, still gets the empty page", async () => {
    const res = await followGET(
      followReq(q(ORG_B, "/documents/4"), {
        headers: { "sec-fetch-site": "same-origin", "sec-fetch-mode": "cors", "sec-fetch-dest": "empty", rsc: "1" },
      }),
    );
    expect(res.status).toBe(200);
    expect(await res.text()).toBe("");
    expectNothingSet(res);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("the reset: a same-origin subresource clears nothing and gets the reset's own link", async () => {
    for (const kind of SUBRESOURCES) {
      const res = await resetGET(
        resetReq({ "sec-fetch-site": "same-origin", "sec-fetch-mode": "", "sec-fetch-dest": "", ...kind }),
      );
      expect(res.status, JSON.stringify(kind)).toBe(403);
      expect(orgSetCookie(res), JSON.stringify(kind)).toBeUndefined();
      expect(await res.text()).toContain('href="/api/auth/org?next=%2Fprojects%2Fp1"');
    }
  });

  it("the reset: another site or a same-site host clears nothing, even as a navigation", async () => {
    for (const site of ["cross-site", "same-site"]) {
      const res = await resetGET(resetReq({ ...NAVIGATION, "sec-fetch-site": site }));
      expect(res.status).toBe(403);
      expect(orgSetCookie(res)).toBeUndefined();
      expect(await res.text()).toContain("Continue to sikstack");
    }
  });

  it("the reset: a top-level navigation, or no metadata at all, clears the cookie and returns to next", async () => {
    for (const headers of [NAVIGATION, { ...NAVIGATION, "sec-fetch-site": "same-origin" }, {}]) {
      const res = await resetGET(resetReq(headers));
      expect(res.status).toBe(303);
      expect(res.headers.get("location")).toBe("/projects/p1");
      expect(orgSetCookie(res)).toContain("Max-Age=0");
    }
  });

  it("the reset: the router's own fetch (RSC), as Chromium sends it, is answered as before (cleared, no payload)", async () => {
    const res = await resetGET(
      resetReq({ "sec-fetch-site": "same-origin", "sec-fetch-mode": "cors", "sec-fetch-dest": "empty", rsc: "1" }),
    );
    expect(res.status).toBe(200);
    expect(res.headers.get("location")).toBeNull();
    expect(orgSetCookie(res)).toContain("Max-Age=0");
  });

  it("every GET route that writes the org cookie goes through the gate", () => {
    const app = join(process.cwd(), "src", "app");
    const routes = readdirSync(app, { recursive: true })
      .map(String)
      .filter((file) => /(^|\/)route\.tsx?$/.test(file))
      .map((file) => ({ file, source: readFileSync(join(app, file), "utf8") }))
      .filter(({ source }) => /export\s+(async\s+)?function\s+GET\b/.test(source) && source.includes("ORG_COOKIE"));
    expect(routes.map(({ file }) => file).sort()).toEqual([
      "api/auth/org/follow/route.ts",
      "api/auth/org/route.ts",
    ]);
    for (const { file, source } of routes) expect(source, file).toMatch(/orgCookieGet\(req\)/);
  });

  it("only the follow route sets the notice, and only beside the org cookie", () => {
    const src = join(process.cwd(), "src");
    const writers = readdirSync(src, { recursive: true })
      .map(String)
      .filter((file) => /\.tsx?$/.test(file))
      .filter((file) => /cookies\.set\(\s*FOLLOW_NOTICE_COOKIE/.test(readFileSync(join(src, file), "utf8")));
    expect(writers).toEqual(["app/api/auth/org/follow/route.ts"]);
    const route = readFileSync(join(src, writers[0]), "utf8");
    expect(route.match(/cookies\.set\(/g)).toHaveLength(2);
    expect(route).toMatch(/cookies\.set\(ORG_COOKIE[^\n]*\n\s*res\.cookies\.set\(FOLLOW_NOTICE_COOKIE/);
  });
});

describe("followOrg — a page's miss", () => {
  const member = { token: TOKEN, identity: { user: USER, tenant: tenant(ORG_A, "A"), tenants: [] } };
  const redirectTo = (location: string) => ({
    digest: expect.stringContaining(`NEXT_REDIRECT;replace;${location};307;`),
  });

  it("sends a thing of another of the reader's orgs to the follow route, back to this page", async () => {
    auth.optionalIdentity.mockResolvedValue(member);
    nav.path = "/projects/p1/design/b1";
    vi.mocked(fetch).mockResolvedValue(json(200, { tenant: { id: ORG_B, name: "B", slug: null } }));
    await expect(followOrg({ kind: "project", id: "p1" })).rejects.toMatchObject(
      redirectTo(`/api/auth/org/follow?org=${ORG_B}&next=%2Fprojects%2Fp1%2Fdesign%2Fb1`),
    );
    expect(String(vi.mocked(fetch).mock.calls[0][0])).toBe("http://kb.test:8766/app/locate/project/p1");
    // The lookup names no org: it answers from the memberships, whatever the cookie says.
    expect(sentHeaders()["X-Sikstack-Org"]).toBeUndefined();
    expect(sentHeaders().Authorization).toBe(`Bearer ${TOKEN}`);
  });

  it("asks by the pretty address with each part escaped", async () => {
    auth.optionalIdentity.mockResolvedValue(member);
    vi.mocked(fetch).mockResolvedValue(json(404, { detail: "Not Found" }));
    await followOrg({ kind: "document-at", org: "acme", project: "a/b", slug: "c d" });
    expect(String(vi.mocked(fetch).mock.calls[0][0])).toBe(
      "http://kb.test:8766/app/locate/document/acme/a%2Fb/c%20d",
    );
  });

  it("asks for a book and a chapter by their address (org slug or tenant id), each part escaped", async () => {
    auth.optionalIdentity.mockResolvedValue(member);
    vi.mocked(fetch).mockResolvedValue(json(404, { detail: "Not Found" }));
    await followOrg({ kind: "book", org: ORG_B, project: "guide", book: "a b" });
    await followOrg({ kind: "chapter", org: "acme", project: "guide", book: "g", chapter: "m/1" });
    expect(vi.mocked(fetch).mock.calls.map((c) => String(c[0]))).toEqual([
      `http://kb.test:8766/app/locate/book/${ORG_B}/guide/a%20b`,
      "http://kb.test:8766/app/locate/chapter/acme/guide/g/m%2F1",
    ]);
  });

  it("sends a book of another of the reader's orgs to the follow route, back to the book's address", async () => {
    auth.optionalIdentity.mockResolvedValue(member);
    nav.path = "/@acme/guide/books/guide-book?from=library";
    vi.mocked(fetch).mockResolvedValue(json(200, { tenant: { id: ORG_B, name: "B", slug: "acme" } }));
    await expect(
      followOrg({ kind: "book", org: "acme", project: "guide", book: "guide-book" }),
    ).rejects.toMatchObject(
      redirectTo(
        `/api/auth/org/follow?org=${ORG_B}&next=%2F%40acme%2Fguide%2Fbooks%2Fguide-book%3Ffrom%3Dlibrary`,
      ),
    );
  });

  it("returns, so the page's not found follows, for the active org, a miss, a fault or no session", async () => {
    auth.optionalIdentity.mockResolvedValue(member);
    nav.path = "/documents/4";
    vi.mocked(fetch).mockResolvedValueOnce(json(200, { tenant: { id: ORG_A, name: "A", slug: null } }));
    await expect(followOrg({ kind: "document", id: 4 })).resolves.toBeUndefined();
    vi.mocked(fetch).mockResolvedValueOnce(json(404, { detail: "Not Found" }));
    await expect(followOrg({ kind: "document", id: 4 })).resolves.toBeUndefined();
    vi.mocked(fetch).mockRejectedValueOnce(new TypeError("fetch failed"));
    await expect(followOrg({ kind: "document", id: 4 })).resolves.toBeUndefined();
    auth.optionalIdentity.mockResolvedValue(null);
    await expect(followOrg({ kind: "document", id: 4 })).resolves.toBeUndefined();
    expect(fetch).toHaveBeenCalledTimes(3);
  });

  it("never follows twice: a page that came back from a refused follow reads as not found (the loop guard)", async () => {
    auth.optionalIdentity.mockResolvedValue(member);
    // The lookup would name B (it disagrees with the switch, which refused): without the guard this is a loop.
    vi.mocked(fetch).mockResolvedValue(json(200, { tenant: { id: ORG_B, name: "B", slug: null } }));
    nav.path = "/documents/4?org_followed=0";
    await expect(followOrg({ kind: "document", id: 4 })).resolves.toBeUndefined();
    nav.path = "/documents/4?v=2&org_followed=0#s3";
    await expect(followOrg({ kind: "document", id: 4 })).resolves.toBeUndefined();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("after a switch the active org is the located one, so the page does not send the reader on again", async () => {
    auth.optionalIdentity.mockResolvedValue({ ...member, identity: { ...member.identity, tenant: tenant(ORG_B, "B") } });
    nav.path = "/documents/4";
    vi.mocked(fetch).mockResolvedValue(json(200, { tenant: { id: ORG_B.toUpperCase(), name: "B", slug: null } }));
    await expect(followOrg({ kind: "document", id: 4 })).resolves.toBeUndefined();
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe("the loop guard's flag", () => {
  it("rides a refused follow's return address with its query and hash", () => {
    expect(notFollowedHref("/documents/4?v=2#s3")).toBe("/documents/4?v=2&org_followed=0#s3");
    expect(carriesFollowFlag("/documents/4?v=2&org_followed=0")).toBe(true);
    expect(carriesFollowFlag("/documents/4?v=2")).toBe(false);
    expect(carriesFollowFlag(null)).toBe(false);
  });

  it("launders the return address", () => {
    expect(followHref(ORG_B, "https://evil.example")).toBe(
      `/api/auth/org/follow?org=${ORG_B}&next=%2Fdashboard`,
    );
  });
});

/** A browser's cookie jar as `document.cookie` behaves for one host: the getter lists, the setter adds or removes. */
function jar(initial: Record<string, string> = {}) {
  const store = new Map(Object.entries(initial));
  const writes: string[] = [];
  return {
    store,
    writes,
    get cookie() {
      return [...store].map(([k, v]) => `${k}=${v}`).join("; ");
    },
    set cookie(line: string) {
      writes.push(line);
      const [pair, ...attrs] = line.split(";");
      const at = pair.indexOf("=");
      const name = pair.slice(0, at).trim();
      if (attrs.some((a) => /^\s*max-age=0\s*$/i.test(a))) store.delete(name);
      else store.set(name, pair.slice(at + 1).trim());
    },
  };
}

describe("the notice and the one landing", () => {
  it("is taken once: the org it names, and the cookie cleared with its own attributes", () => {
    const j = jar({ other: "1", [FOLLOW_NOTICE_COOKIE]: encodeURIComponent("팀 B; <b>x</b>") });
    expect(takeFollowNotice(j)).toBe("팀 B; <b>x</b>");
    expect(j.store.has(FOLLOW_NOTICE_COOKIE)).toBe(false);
    expect(j.store.get("other")).toBe("1");
    // A __Host- cookie is cleared only by a write that is itself Secure with Path=/ and no Domain.
    expect(j.writes).toHaveLength(1);
    const attrs = j.writes[0].split(";").map((a) => a.trim().toLowerCase());
    expect(attrs).toEqual(expect.arrayContaining(["path=/", "max-age=0", "secure"]));
    expect(attrs.some((a) => a.startsWith("domain"))).toBe(false);
    expect(takeFollowNotice(j)).toBeNull();
  });

  it("reads nothing when there is no notice, and writes nothing", () => {
    const j = jar({ [`${FOLLOW_NOTICE_COOKIE}x`]: "B", other: "1" });
    expect(takeFollowNotice(j)).toBeNull();
    expect(j.writes).toEqual([]);
  });

  it("clears a malformed or empty notice without a toast", () => {
    for (const value of ["%E0%A4%A", "", "%20"]) {
      const j = jar({ [FOLLOW_NOTICE_COOKIE]: value });
      expect(takeFollowNotice(j), value).toBeNull();
      expect(j.store.has(FOLLOW_NOTICE_COOKIE), value).toBe(false);
    }
  });

  it("shows one toast for one notice, however often the landing runs (a remount, a route change, a reload)", () => {
    const j = jar({ [FOLLOW_NOTICE_COOKIE]: "B" });
    const publish = vi.fn();
    expect(landOrgFollow(j, publish, ORG_FOLLOW.switched)).toBe("B");
    expect(landOrgFollow(j, publish, ORG_FOLLOW.switched)).toBeNull();
    expect(landOrgFollow(j, publish, ORG_FOLLOW.switched)).toBeNull();
    expect(publish.mock.calls).toEqual([["Switched to B."]]);
  });


  it("is mounted exactly once, at the app's root, and runs on mount and on each route change", () => {
    const src = join(process.cwd(), "src");
    const mounts = readdirSync(src, { recursive: true })
      .map(String)
      .filter((file) => /\.tsx?$/.test(file))
      .flatMap((file) =>
        (readFileSync(join(src, file), "utf8").match(/<OrgFollowLanding\b/g) ?? []).map(() => file),
      );
    expect(mounts).toEqual(["app/layout.tsx"]);
    const landing = readFileSync(join(src, "sikstack", "shell", "org-follow.tsx"), "utf8");
    expect(landing).toMatch(/landOrgFollow\(document, publishToast, ORG_FOLLOW\.switched\)/);
    expect(landing).toMatch(/\}, \[pathname\]\);/);
  });

  it("remembers nothing across pages: no storage, no page-leave or history hook, no Navigation API read", () => {
    const src = join(process.cwd(), "src");
    // The code only: comments may name what the landing does not do.
    const code = (file: string) =>
      readFileSync(join(src, file), "utf8")
        .replace(/\/\*[\s\S]*?\*\//g, "")
        .replace(/(^|[^:"'`])\/\/.*$/gm, "$1");
    for (const file of ["sikstack/shell/org-follow.tsx", "lib/follow-org.ts"]) {
      const source = code(file);
      for (const banned of [
        /sessionStorage/,
        /localStorage/,
        /indexedDB/,
        /\bpagehide\b/,
        /\bpageshow\b/,
        /\bbeforeunload\b/,
        /\bunload\b/,
        /(?<!next\/)\bnavigation\b/, // the Navigation API (`window.navigation`), not the `next/navigation` import
        /getEntriesByType/,
        /addEventListener/,
        /Date\.now/,
      ])
        expect(source, `${file}: ${banned}`).not.toMatch(banned);
    }
  });
});

// A document bound as a book chapter goes on to its chapter. A whole-page load (a navigation by its fetch metadata, or
// a request with none) is redirected by a layout, a real 307 before the page streams (above `loading.tsx`), so the
// chapter is the first page that loads and the root's landing announces a switch there. A client navigation or a
// prefetch (the router's own `fetch()`) is redirected by the page, as at base: the project's layout redirecting it sent
// the router into an endless refetch. (The router's `RSC: 1` cannot tell them apart there: Next hides it from `headers()`.)
// The target is the one the page's own redirect gives: `chapterRedirectHref` with the page's `?v=` and `?lang=`.
describe("a chapter's document: who redirects which request", async () => {
  vi.doMock("@/sikstack/shell/data", () => ({ requestNonce: vi.fn(async () => undefined) }));
  vi.doMock("@/lib/library/way-out-read", () => ({ orgLibraryReadsOnce: vi.fn(async () => true) }));
  const ByIdLayout = (await import("@/app/(public)/documents/[id]/layout")).default;
  const PrettyLayout = (await import("@/app/(public)/[org]/[project]/[slug]/layout")).default;
  const PrettyPage = (await import("@/app/(public)/[org]/[project]/[slug]/page")).default;
  // The project's layout sits above `[project]/loading.tsx`, which wraps the pretty address's own layout: a whole-page
  // load of a pretty address is redirected there, before anything streams.
  const ProjectLayout = (await import("@/app/(public)/[org]/[project]/layout")).default;
  const { chapterRedirectAt, isWholePageLoad, prettyParamsOfPath } = await import(
    "@/app/(public)/[org]/[project]/[slug]/read"
  );
  const { chapterRedirectHref } = await import("@/lib/reader-href");

  const chapterDoc = {
    id: 4,
    title: "Chapter note",
    project: "notes",
    slug: "chapter-note",
    canonical_path: "/@acme/notes/chapter-note",
    chapter: { book: "b1", chapter_key: "c1", lang: "en" },
  };
  const looseDoc = { ...chapterDoc, id: 5, slug: "loose", canonical_path: "/@acme/notes/loose", chapter: null };
  /** The API's answers by path: a document by id or by its pretty address; anything else a 404. */
  const serve = (docs: Record<string, unknown>) =>
    vi.mocked(fetch).mockImplementation(async (url) => {
      const path = new URL(String(url)).pathname;
      return path in docs ? json(200, docs[path]) : json(404, { detail: "Not Found" });
    });
  const fetched = () => vi.mocked(fetch).mock.calls.map(([url]) => new URL(String(url)).pathname);
  const member = { token: TOKEN, identity: { user: USER, tenant: tenant(ORG_A, "A"), tenants: [] } };
  const byId = (id: string) => ByIdLayout({ children: "page", params: Promise.resolve({ id }) });
  const pretty = (org: string, project: string, slug: string) =>
    PrettyLayout({ children: "page", params: Promise.resolve({ org, project, slug }) });
  const page = (org: string, project: string, slug: string, query: Record<string, string | string[]> = {}) =>
    PrettyPage({ params: Promise.resolve({ org, project, slug }), searchParams: Promise.resolve(query) });
  const projectLayout = (org: string, project: string) =>
    ProjectLayout({ children: "page", params: Promise.resolve({ org, project }) });
  const redirectsTo = (location: string) => ({
    digest: `NEXT_REDIRECT;replace;${location};307;`,
  });
  const notFoundThrow = { digest: expect.stringMatching(/^NEXT_HTTP_ERROR_FALLBACK;404/) };
  // The fetch metadata Chromium sends (seen on the stack): a whole-page load, and the router's fetch.
  const PAGE_LOAD = { "sec-fetch-site": "none", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document" };
  const ROUTER_FETCH = { "sec-fetch-site": "same-origin", "sec-fetch-mode": "cors", "sec-fetch-dest": "empty" };
  // The Accept a browser's page navigation sends (Chromium's, seen with no fetch metadata on a plain-HTTP origin); the
  // router's own `fetch()` sends `*/*`.
  const PAGE_ACCEPT =
    "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7";
  // The page's own redirect, as it was: the query as Next hands it to the page (a repeated key is an array).
  const pageTarget = (query: Record<string, string | string[]>) => {
    const first = (raw: string | string[] | undefined) => (Array.isArray(raw) ? raw[0] : raw);
    const l = first(query.lang);
    const v = first(query.v);
    return chapterRedirectHref(chapterDoc, {
      v: v && /^\d{1,6}$/.test(v) ? Number(v) : null,
      lang: l && /^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$/.test(l) ? l : null,
    });
  };
  const QUERIES: [string, Record<string, string | string[]>][] = [
    ["", {}],
    ["?v=3", { v: "3" }],
    ["?lang=ko", { lang: "ko" }],
    ["?v=12&lang=ko-KR", { v: "12", lang: "ko-KR" }],
    ["?v=abc&lang=x_y", { v: "abc", lang: "x_y" }],
    ["?v=1&v=2&lang=en&lang=ko", { v: ["1", "2"], lang: ["en", "ko"] }],
    ["?v=1234567&lang=k", { v: "1234567", lang: "k" }],
  ];

  it("by id: a 307 to the page's target for each query, for a member and for a visitor", async () => {
    serve({ "/app/documents/4": chapterDoc });
    for (const who of [member, null]) {
      auth.optionalIdentity.mockResolvedValue(who);
      for (const [search, query] of QUERIES) {
        nav.path = `/documents/4${search}`;
        const target = pageTarget(query);
        expect(target, search).toMatch(/^\/@acme\/notes\/books\/b1\/c1\?lang=/);
        await expect(byId("4"), `${who ? "member" : "visitor"} ${search}`).rejects.toMatchObject(redirectsTo(target!));
      }
    }
    // One example spelled out: the chapter keeps the version and the asked language.
    nav.path = "/documents/4?v=3&lang=ko";
    await expect(byId("4")).rejects.toMatchObject(redirectsTo("/@acme/notes/books/b1/c1?lang=ko&v=3"));
    // No request path (no proxy): the chapter in its own language.
    nav.path = null;
    await expect(byId("4")).rejects.toMatchObject(redirectsTo("/@acme/notes/books/b1/c1?lang=en"));
  });

  it("by pretty address: a whole-page load is the project layout's 307, a client navigation the page's own", async () => {
    serve({ "/app/orgs/acme/notes/chapter-note": chapterDoc });
    for (const who of [member, null]) {
      auth.optionalIdentity.mockResolvedValue(who);
      for (const [search, query] of QUERIES) {
        const label = `${who ? "member" : "visitor"} ${search}`;
        nav.path = `/@acme/notes/chapter-note${search}`;
        nav.fetch = PAGE_LOAD;
        await expect(projectLayout("@acme", "notes"), label).rejects.toMatchObject(redirectsTo(pageTarget(query)!));
        nav.fetch = ROUTER_FETCH;
        await expect(projectLayout("@acme", "notes"), label).resolves.toBeTruthy();
        await expect(page("@acme", "notes", "chapter-note", query), label).rejects.toMatchObject(
          redirectsTo(pageTarget(query)!),
        );
      }
      // `%40` for `@`, as the browser may send it (Next hands the page `%40acme` for `@acme` and `%40acme` alike).
      nav.path = "/%40acme/notes/chapter-note?lang=ko";
      nav.fetch = PAGE_LOAD;
      await expect(projectLayout("%40acme", "notes")).rejects.toMatchObject(
        redirectsTo("/@acme/notes/books/b1/c1?lang=ko"),
      );
      nav.fetch = ROUTER_FETCH;
      await expect(page("%40acme", "notes", "chapter-note", { lang: "ko" })).rejects.toMatchObject(
        redirectsTo("/@acme/notes/books/b1/c1?lang=ko"),
      );
    }
  });

  it("the project's layout redirects only a whole-page load, and reads nothing for the router's fetch", async () => {
    auth.optionalIdentity.mockResolvedValue(member);
    serve({ "/app/orgs/acme/notes/chapter-note": chapterDoc });
    nav.path = "/@acme/notes/chapter-note";
    // The router's own `fetch()`: a client navigation or a prefetch, same-origin (and any other non-navigation).
    // With no fetch metadata (a plain-HTTP origin that is not localhost, a browser before Fetch Metadata), the
    // router's fetch is told apart by its Accept: `*/*` (or none), never `text/html`.
    const fetches: Record<string, string>[] = [
      ROUTER_FETCH,
      { ...ROUTER_FETCH, accept: PAGE_ACCEPT },
      { "sec-fetch-mode": "same-origin" },
      { "sec-fetch-dest": "empty" },
      {},
      { accept: "*/*" },
      { accept: "text/x-component" },
    ];
    for (const meta of fetches) {
      nav.fetch = meta;
      vi.mocked(fetch).mockClear();
      await expect(projectLayout("@acme", "notes"), JSON.stringify(meta)).resolves.toBe("page");
      expect(fetch, JSON.stringify(meta)).not.toHaveBeenCalled();
    }
    // A whole-page load: a navigation from anywhere (typed, a link on another site), or, with no fetch metadata, a
    // request whose Accept names `text/html` (a browser's page navigation there).
    const loads: Record<string, string>[] = [
      PAGE_LOAD,
      { ...PAGE_LOAD, "sec-fetch-site": "cross-site" },
      { "sec-fetch-mode": "navigate" },
      { accept: PAGE_ACCEPT },
      { accept: "text/html" },
    ];
    for (const meta of loads) {
      nav.fetch = meta;
      await expect(projectLayout("@acme", "notes"), JSON.stringify(meta)).rejects.toMatchObject(
        redirectsTo("/@acme/notes/books/b1/c1?lang=en"),
      );
    }
  });

  it("a whole-page load: a navigation by fetch metadata, else (no fetch metadata) an Accept that names text/html", () => {
    const of = (h: Record<string, string>) => isWholePageLoad({ get: (name: string) => h[name] ?? null });
    const rows: [Record<string, string>, boolean][] = [
      [{}, false],
      [{ accept: "*/*" }, false],
      [{ accept: "text/x-component" }, false],
      [{ accept: PAGE_ACCEPT }, true],
      [{ accept: "text/html" }, true],
      [{ "sec-fetch-mode": "navigate", "sec-fetch-dest": "document" }, true],
      [{ "sec-fetch-mode": "navigate", "sec-fetch-dest": "document", accept: "*/*" }, true],
      [{ "sec-fetch-mode": "navigate" }, true],
      [{ "sec-fetch-mode": "cors", "sec-fetch-dest": "empty" }, false],
      [{ "sec-fetch-mode": "cors", "sec-fetch-dest": "empty", accept: PAGE_ACCEPT }, false],
      [{ "sec-fetch-dest": "document", accept: PAGE_ACCEPT }, false],
    ];
    for (const [h, whole] of rows) expect(of(h), JSON.stringify(h)).toBe(whole);
  });

  it("the [slug] layout reads no document and redirects nothing, so a navigation between documents shows the reader's loading", async () => {
    serve({ "/app/orgs/acme/notes/chapter-note": chapterDoc });
    for (const who of [member, null]) {
      auth.optionalIdentity.mockResolvedValue(who);
      for (const meta of [PAGE_LOAD, ROUTER_FETCH]) {
        nav.fetch = meta;
        nav.path = "/@acme/notes/chapter-note";
        vi.mocked(fetch).mockClear();
        await expect(pretty("@acme", "notes", "chapter-note")).resolves.toBeTruthy();
        expect(fetch).not.toHaveBeenCalled();
      }
    }
    const source = readFileSync(
      join(process.cwd(), "src", "app", "(public)", "[org]", "[project]", "[slug]", "layout.tsx"),
      "utf8",
    );
    expect(source).not.toMatch(/from "\.\/read"|resolveDocument|chapterRedirect|redirect\(/);
  });

  it("the layout and the page read one slug: the path's segments still escaped, as Next hands the page `params`", async () => {
    // Next 16 hands the page each segment decoded and escaped again (seen on the stack: `/@acme/x/50%2525off` gives
    // `{ org: "%40acme", slug: "50%2525off" }`), which decodes exactly as the raw segment does.
    expect(prettyParamsOfPath("/%40acme/notes/50%2525off?lang=ko")).toEqual({
      org: "%40acme",
      project: "notes",
      slug: "50%2525off",
    });
    expect(prettyParamsOfPath("/@acme/notes")).toBeNull();
    expect(prettyParamsOfPath("/@acme/notes/books/b1")).toBeNull();
    // The two reads of one whole-page load: the project's layout (from the path) and the page (from `params`).
    auth.optionalIdentity.mockResolvedValue(null);
    serve({});
    for (const [path, params] of [
      ["/@acme/notes/50%2525off", { org: "%40acme", project: "notes", slug: "50%2525off" }],
      ["/%40acme/n%C3%B6tes/a%2520b", { org: "%40acme", project: "n%C3%B6tes", slug: "a%2520b" }],
    ] as const) {
      vi.mocked(fetch).mockClear();
      nav.path = path;
      nav.fetch = PAGE_LOAD;
      await expect(projectLayout(params.org, params.project), path).resolves.toBeTruthy();
      await expect(page(params.org, params.project, params.slug), path).rejects.toMatchObject(notFoundThrow);
      const [layoutRead, pageRead] = fetched();
      expect(layoutRead, path).toBe(pageRead);
    }
    expect(fetched()).toEqual(["/app/orgs/acme/n%C3%B6tes/a%2520b", "/app/orgs/acme/n%C3%B6tes/a%2520b"]);
  });

  it("leaves everything else to the page: a loose document, a slug-less org's chapter, a miss, a fault, a refused address", async () => {
    auth.optionalIdentity.mockResolvedValue(member);
    nav.path = "/x?v=2&lang=ko";
    serve({
      "/app/documents/5": looseDoc,
      "/app/documents/6": { ...chapterDoc, id: 6, canonical_path: null },
      "/app/orgs/acme/notes/loose": looseDoc,
    });
    await expect(byId("5")).resolves.toBeTruthy();
    await expect(byId("6")).resolves.toBeTruthy();
    // The pretty address on a whole-page load, so the project's layout reads, and each of these is still the page's.
    nav.fetch = PAGE_LOAD;
    nav.path = "/@acme/notes/loose?v=2";
    await expect(projectLayout("@acme", "notes")).resolves.toBeTruthy();
    // A miss on the pretty address (the page's `followOrg` and not found) and a fault: the page's.
    nav.path = "/@acme/notes/nope";
    await expect(projectLayout("@acme", "notes")).resolves.toBeTruthy();
    vi.mocked(fetch).mockResolvedValue(json(503, { detail: "down" }));
    nav.path = "/@acme/notes/chapter-note";
    await expect(projectLayout("@acme", "notes")).resolves.toBeTruthy();
    // The guard: no `@`, or an empty part, reads nothing.
    vi.mocked(fetch).mockClear();
    await expect(chapterRedirectAt({ org: "acme", project: "notes", slug: "chapter-note" }, null)).resolves.toBeNull();
    await expect(chapterRedirectAt({ org: "@", project: "notes", slug: "chapter-note" }, null)).resolves.toBeNull();
    await expect(chapterRedirectAt({ org: "@acme", project: "notes", slug: "" }, null)).resolves.toBeNull();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("each redirect is where its request needs it, and the pages read the query alike", () => {
    const src = join(process.cwd(), "src", "app", "(public)");
    const read = (file: string) => readFileSync(join(src, file), "utf8");
    // By id: the layout redirects every request (it ends in one navigation); the page leaves it there.
    expect(read("documents/[id]/page.tsx")).not.toMatch(/redirect\(chapter\)/);
    expect(read("documents/[id]/layout.tsx")).toMatch(
      /chapterRedirectFor\(doc, \(await headers\(\)\)\.get\(REQUEST_PATH_HEADER\)\)/,
    );
    // By pretty address: the project's layout for a whole-page load, the page for the router's fetch.
    expect(read("[org]/[project]/layout.tsx")).toMatch(/chapterRedirectAt\(docAt, path\)/);
    expect(read("[org]/[project]/[slug]/page.tsx")).toMatch(/redirect\(chapter\)/);
    for (const page of ["documents/[id]/page.tsx", "[org]/[project]/[slug]/page.tsx"])
      expect(read(page), page).toMatch(/readerVersionOf\(/);
  });
});
