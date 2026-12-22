import { beforeEach, describe, expect, it, vi } from "vitest";

const app = vi.hoisted(() => ({ getDocument: vi.fn() }));
const auth = vi.hoisted(() => ({ optionalIdentity: vi.fn() }));
const nav = vi.hoisted(() => ({ path: null as string | null }));

vi.mock("@/lib/knowledge/app", () => app);
vi.mock("@/lib/auth-guards", () => auth);
vi.mock("@/sikstack/shell/data", () => ({
  requestNonce: vi.fn(async () => undefined),
}));
vi.mock("next/headers", () => ({
  cookies: vi.fn(async () => ({ get: () => undefined })),
  headers: vi.fn(async () => ({
    get: (name: string) =>
      name.toLowerCase() === "x-kb-request-path" ? nav.path : null,
  })),
}));

const { ApiError } = await import("@/lib/knowledge/client");
const { loginHref, safeNextPath } = await import("@/lib/next-path");
const { documentLoginPath, documentLoginPathFor } =
  await import("@/lib/reader-href");
const DocumentLayout = (await import("@/app/(public)/documents/[id]/layout"))
  .default;
const DocumentPage = (await import("@/app/(public)/documents/[id]/page"))
  .default;

const redirectsTo = (location: string) => ({
  digest: `NEXT_REDIRECT;replace;${location};307;`,
});

const runLayout = (id: string) =>
  DocumentLayout({ children: "page", params: Promise.resolve({ id }) });

const runPage = (
  id: string,
  searchParams: Record<string, string | string[] | undefined> = {},
) =>
  DocumentPage({
    params: Promise.resolve({ id }),
    searchParams: Promise.resolve(searchParams),
  });

beforeEach(() => {
  app.getDocument.mockReset();
  auth.optionalIdentity.mockReset();
  auth.optionalIdentity.mockResolvedValue(null);
  nav.path = null;
});

describe("documentLoginPath / documentLoginPathFor", () => {
  it("preserves valid positive versions and round-trips through loginHref + safeNextPath", () => {
    expect(documentLoginPath(41, 1)).toBe("/documents/41?v=1");
    expect(documentLoginPath(41, 2)).toBe("/documents/41?v=2");
    expect(documentLoginPath(41, 999999)).toBe("/documents/41?v=999999");

    const href = loginHref(documentLoginPathFor(41, "/documents/41?v=2"));
    expect(href).toBe("/login?next=%2Fdocuments%2F41%3Fv%3D2");
    const next = new URL(href, "https://kb.test").searchParams.get("next");
    expect(safeNextPath(next)).toBe("/documents/41?v=2");
  });

  it("omits missing, zero, negative, non-integer, or malformed versions", () => {
    for (const v of [null, 0, -1, 1.5, Number.NaN, Number.POSITIVE_INFINITY]) {
      expect(documentLoginPath(41, v), String(v)).toBe("/documents/41");
    }
    for (const path of [
      null,
      undefined,
      "",
      "/documents/41",
      "/documents/41?v=",
      "/documents/41?v=abc",
      "/documents/41?v=0",
      "/documents/41?v=-1",
      "/documents/41?v=1234567",
      "/documents/41?v=abc&v=2",
      "http://[::1",
    ]) {
      expect(documentLoginPathFor(41, path), String(path)).toBe(
        "/documents/41",
      );
    }
  });

  it("handles repeated ?v= like readerVersionOf and drops unrelated query params", () => {
    expect(documentLoginPathFor(41, "/documents/41?v=2&v=3")).toBe(
      "/documents/41?v=2",
    );
    expect(documentLoginPathFor(41, "/documents/41?v=2&from=preview&x=1")).toBe(
      "/documents/41?v=2",
    );
  });
});

describe("signed-out visitor redirect preserves valid ?v= on both DocumentLayout and DocumentPage", () => {
  const CASES: Array<{
    label: string;
    requestPath: string | null;
    searchParams: Record<string, string | string[] | undefined>;
    expected: string;
  }> = [
    {
      label: "valid ?v=2",
      requestPath: "/documents/41?v=2",
      searchParams: { v: "2" },
      expected: "/login?next=%2Fdocuments%2F41%3Fv%3D2",
    },
    {
      label: "valid ?v=1",
      requestPath: "/documents/41?v=1",
      searchParams: { v: "1" },
      expected: "/login?next=%2Fdocuments%2F41%3Fv%3D1",
    },
    {
      label: "valid ?v=2 with unrelated query param",
      requestPath: "/documents/41?v=2&other=ignored",
      searchParams: { v: "2", other: "ignored" },
      expected: "/login?next=%2Fdocuments%2F41%3Fv%3D2",
    },
    {
      label:
        "repeated ?v=2&v=3 uses first value (consistent with readerVersionOf)",
      requestPath: "/documents/41?v=2&v=3",
      searchParams: { v: ["2", "3"] },
      expected: "/login?next=%2Fdocuments%2F41%3Fv%3D2",
    },
    {
      label: "repeated ?v=abc&v=2 drops invalid first value",
      requestPath: "/documents/41?v=abc&v=2",
      searchParams: { v: ["abc", "2"] },
      expected: "/login?next=%2Fdocuments%2F41",
    },
    {
      label: "missing ?v=",
      requestPath: "/documents/41",
      searchParams: {},
      expected: "/login?next=%2Fdocuments%2F41",
    },
    {
      label: "missing request path header",
      requestPath: null,
      searchParams: {},
      expected: "/login?next=%2Fdocuments%2F41",
    },
    {
      label: "empty ?v=",
      requestPath: "/documents/41?v=",
      searchParams: { v: "" },
      expected: "/login?next=%2Fdocuments%2F41",
    },
    {
      label: "non-numeric ?v=abc",
      requestPath: "/documents/41?v=abc",
      searchParams: { v: "abc" },
      expected: "/login?next=%2Fdocuments%2F41",
    },
    {
      label: "zero ?v=0",
      requestPath: "/documents/41?v=0",
      searchParams: { v: "0" },
      expected: "/login?next=%2Fdocuments%2F41",
    },
    {
      label: "negative ?v=-1",
      requestPath: "/documents/41?v=-1",
      searchParams: { v: "-1" },
      expected: "/login?next=%2Fdocuments%2F41",
    },
    {
      label: "overlong ?v=1234567",
      requestPath: "/documents/41?v=1234567",
      searchParams: { v: "1234567" },
      expected: "/login?next=%2Fdocuments%2F41",
    },
  ];

  for (const status of [404, 400] as const) {
    it(`both layout and page redirect identically on API ${status}`, async () => {
      app.getDocument.mockRejectedValue(new ApiError(status, "miss"));
      for (const c of CASES) {
        nav.path = c.requestPath;
        await expect(
          runLayout("41"),
          `layout (${status}): ${c.label}`,
        ).rejects.toMatchObject(redirectsTo(c.expected));
        await expect(
          runPage("41", c.searchParams),
          `page (${status}): ${c.label}`,
        ).rejects.toMatchObject(redirectsTo(c.expected));
      }
    });
  }
});
