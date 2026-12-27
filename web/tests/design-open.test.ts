import { readFileSync } from "node:fs";
import path from "node:path";

import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { GET } from "@/app/api/design/open/route";
import { SESSION_COOKIE, sealSession } from "@/lib/session";

// The Design service's open route: no other site may make the app mint a ticket by its request alone, and a link clicked
// on another site still opens, by one press on a page of the app's own. The backend is a stub: a call to it is a ticket.

const PROJECT = "33333333-3333-4333-8333-333333333333";
const BUILD = `b${"a".repeat(25)}`;
const TICKETED = "http://calm-otter.pages.test/_open?t=ticket&next=%2Forders%2F";

/** A screen's address as `design-cowork/reference/publish.md` writes it: the key encoded, then the whole path. */
const screen = (entry: string, key: string, more = "") =>
  `/api/design/open?project=${PROJECT}&build=${BUILD}&path=${encodeURIComponent(`${entry}?state=${encodeURIComponent(key)}`)}${more}`;

beforeAll(() => {
  process.env.SESSION_SECRET = "design-open-test-secret-not-a-real-one";
  process.env.KB_API_BASE_URL = "http://kb.test:8766";
});
beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ url: TICKETED })),
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
});

type From = { site?: string; mode?: string; dest?: string; signedIn?: boolean };

function open(address: string, { site, mode = "navigate", dest = "document", signedIn = true }: From) {
  const headers = new Headers();
  if (site) {
    headers.set("sec-fetch-site", site);
    headers.set("sec-fetch-mode", mode);
    headers.set("sec-fetch-dest", dest);
  }
  if (signedIn) headers.set("cookie", `${SESSION_COOKIE}=${sealSession("a-session-token")}`);
  return GET(new Request(`http://app.test${address}`, { headers }));
}

/** The one link of an answered page, as a browser reads it. */
function linkOf(html: string): string {
  const links = [...html.matchAll(/href="([^"]*)"/g)].map((m) => m[1]!);
  expect(links).toHaveLength(1);
  return links[0]!.replaceAll("&amp;", "&");
}

describe("GET /api/design/open", () => {
  it.each(["none", "same-origin", undefined])("opens the build at once from %s", async (site) => {
    const res = await open(screen("/orders/", "usual"), { site });
    expect(res.status).toBe(303);
    expect(res.headers.get("location")).toBe(TICKETED);
  });

  // A session is sent here on purpose: the page must not depend on the cookie staying away.
  it.each(["cross-site", "same-site"])("answers a link clicked %s with a page to press, and no ticket", async (site) => {
    for (const key of ["usual", "q&a", "a=b", "100%", "a b", "a#b", "한글", '"><script>']) {
      const address = screen("/주문/", key, "&exact=1");
      const res = await open(address, { site });
      expect(res.status).toBe(200);
      expect(res.headers.get("content-type")).toContain("text/html");
      expect(res.headers.get("location")).toBeNull();
      expect(res.headers.get("refresh")).toBeNull();
      const html = await res.text();
      expect(html).not.toMatch(/<script|http-equiv/i);
      expect(fetch).not.toHaveBeenCalled();

      const pressed = await open(linkOf(html), { site: "same-origin" });
      expect(pressed.status).toBe(303);
      const [, init] = vi.mocked(fetch).mock.calls[0]!;
      expect(JSON.parse(String(init!.body))).toEqual({ path: `/주문/?state=${encodeURIComponent(key)}`, exact: true });
      vi.mocked(fetch).mockClear();
    }
  });

  it("draws that page as the sign-in card: one heading, one line, one action, in the system's own values", async () => {
    const html = await (await open(screen("/orders/", "usual"), { site: "cross-site" })).text();
    const body = html.slice(html.indexOf("<body>"));
    expect(body.match(/<h1>(.*?)<\/h1>/)?.[1]).toBe("Open this design build?");
    expect(body.match(/<(a|button|form|input)\b/g)).toEqual(["<a"]);
    // Each token the page spells is the system's first of that name: the light scheme's, which the sign-in pages take.
    const sheets = ["tokens.css", "bundle.css"]
      .map((f) => readFileSync(path.resolve(process.cwd(), "src/sikstack/styles", f), "utf8"))
      .join("\n");
    const spelled = [...html.matchAll(/(--[\w-]+): ([^;]+);/g)];
    expect(spelled.length).toBeGreaterThan(15);
    for (const [, name, value] of spelled) expect(sheets.match(new RegExp(`${name}: ([^;]+);`))?.[1], name).toBe(value);
  });

  it.each([
    ["an image", "no-cors", "image"],
    ["a fetch", "cors", "empty"],
    ["a frame", "navigate", "iframe"],
    ["an embed", "navigate", "embed"],
  ])("refuses %s on another site, with no ticket", async (_, mode, dest) => {
    for (const site of ["cross-site", "same-site"]) {
      const res = await open(screen("/orders/", "usual"), { site, mode, dest });
      expect(res.status).toBe(403);
    }
    expect(fetch).not.toHaveBeenCalled();
  });

  it("sends a signed-out person to sign in, and back to the same screen", async () => {
    const res = await open(screen("/주문/", "q&a"), { site: "none", signedIn: false });
    expect(res.status).toBe(303);
    const next = new URL(res.headers.get("location")!, "http://app.test").searchParams.get("next")!;
    expect(new URL(next, "http://app.test").searchParams.get("path")).toBe("/주문/?state=q%26a");
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each(["none", "cross-site"])("refuses a malformed address from %s", async (site) => {
    for (const address of [
      `/api/design/open?project=x&build=${BUILD}`,
      `/api/design/open?project=${PROJECT}&build=x`,
      `/api/design/open?project=${PROJECT}&build=${BUILD}&path=%2F%2Fevil.test`,
    ])
      expect((await open(address, { site })).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });
});
