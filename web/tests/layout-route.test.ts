import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { POST as layoutPOST } from "@/app/api/documents/layout/route";
import { POST as renderPOST } from "@/app/api/documents/layout/render/route";

import { drawnLayoutDocument } from "./fixtures/diagram-document";

// The layout routes keep no key logic: the caller's bearer and the posted body go to the API's own dry
// run (`POST /api/documents/check`), and only its 200 lets the body be laid out. They read nothing by id.

const API = "http://api.test";
const doc = drawnLayoutDocument();
const markdown = doc.slice(doc.indexOf("---\n", 4) + 4);
const publish = {
  title: "Drawn layout fixtures",
  markdown,
  project: "demo",
  tags: ["diagrams", "fixtures"],
  source_repo: "demo",
  overwrite: false,
  commit: true,
  format: "native",
};

/** The fixture document's diagram blocks, in order. */
const IDS = [
  "f1",
  "f2",
  "f3",
  "f4",
  "chain",
  "grid",
  "s5",
  "t1",
  "c1",
  "g9",
  "t7",
  "t7d",
  "t8",
];

let checkAnswer: Response;
const fetchMock = vi.fn((url: string | URL | Request, init?: RequestInit) => {
  void url;
  void init;
  return Promise.resolve(checkAnswer);
});

beforeEach(() => {
  vi.stubEnv("KB_API_BASE_URL", `${API}/`);
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockClear();
  checkAnswer = Response.json({ ok: true, rel_path: "demo/x.md" });
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

const post = (
  path: string,
  body: unknown,
  headers: Record<string, string> = {
    authorization: "Bearer vk_good",
    "content-type": "application/json",
  },
) =>
  new Request(`https://sikstack.test${path}`, {
    method: "POST",
    headers,
    body: typeof body === "string" ? body : JSON.stringify(body),
  });

describe("POST /api/documents/layout", () => {
  it("refuses a request with no key, and never asks the API", async () => {
    const res = await layoutPOST(
      post("/api/documents/layout", publish, {
        "content-type": "application/json",
      }),
    );
    expect(res.status).toBe(401);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("refuses a bad key with the API's own answer, and lays nothing out", async () => {
    checkAnswer = Response.json(
      { detail: "invalid credentials" },
      { status: 401 },
    );
    const res = await layoutPOST(post("/api/documents/layout", publish));
    expect(res.status).toBe(401);
    const body = await res.json();
    expect(body).toEqual({ detail: "invalid credentials" });
    expect(body).not.toHaveProperty("blocks");
  });

  it("passes the API's refusal of the document through (a 422)", async () => {
    checkAnswer = Response.json(
      { detail: [{ line: 3, col: 1, code: "x", message: "bad" }] },
      { status: 422 },
    );
    const res = await layoutPOST(post("/api/documents/layout", publish));
    expect(res.status).toBe(422);
  });

  it("forwards the bearer and the body as posted to the API's check, once, and asks nothing else", async () => {
    const res = await layoutPOST(post("/api/documents/layout", publish));
    expect(res.status).toBe(200);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe(`${API}/api/documents/check`);
    expect(init?.method).toBe("POST");
    expect((init?.headers as Record<string, string>).Authorization).toBe(
      "Bearer vk_good",
    );
    expect(init?.body).toBe(JSON.stringify(publish));
    const body = await res.json();
    expect(body.columns).toEqual([612, 358]);
    expect(body.blocks.map((b: { id: string }) => b.id)).toEqual(IDS);
  });

  it("measures at the asked widths (the plugin asks for the broad box too); an older plugin's request is unchanged", async () => {
    const res = await layoutPOST(
      post("/api/documents/layout?widths=1152,612,358", publish),
    );
    expect(res.status).toBe(200);
    const body = await res.json();
    expect(body.columns).toEqual([1152, 612, 358]);
    for (const b of body.blocks as { columns: { column: number }[] }[])
      expect(b.columns.map((c) => c.column)).toEqual([1152, 612, 358]);
    for (const w of ["0", "612,abc", "5000", "1,2,3,4,5"]) {
      const bad = await layoutPOST(
        post(`/api/documents/layout?widths=${w}`, publish),
      );
      expect(bad.status).toBe(400);
    }
  });

  it("is never cached nor rewritten on the way (`no-transform`: Cloudflare leaves an address in it as written)", async () => {
    const ok = await layoutPOST(post("/api/documents/layout", publish));
    expect(ok.headers.get("cache-control")).toBe("no-store, no-transform");
    const refused = await layoutPOST(
      post("/api/documents/layout", publish, {
        "content-type": "application/json",
      }),
    );
    expect(refused.headers.get("cache-control")).toBe("no-store, no-transform");
    checkAnswer = Response.json({ detail: "bad" }, { status: 422 });
    const relayed = await layoutPOST(post("/api/documents/layout", publish));
    expect(relayed.headers.get("cache-control")).toBe("no-store, no-transform");
  });

  it("lays out only the posted body: an empty body has no blocks, whatever the key reads", async () => {
    const res = await layoutPOST(
      post("/api/documents/layout", { ...publish, markdown: "Just text.\n" }),
    );
    expect((await res.json()).blocks).toEqual([]);
  });

  it("refuses a body that is not a native document, not JSON, or too large, before asking the API", async () => {
    const md = await layoutPOST(
      post("/api/documents/layout", { ...publish, format: "md" }),
    );
    expect(md.status).toBe(422);
    const notJson = await layoutPOST(post("/api/documents/layout", "{oops"));
    expect(notJson.status).toBe(400);
    const text = await layoutPOST(
      post("/api/documents/layout", publish, {
        authorization: "Bearer vk_good",
        "content-type": "text/plain",
      }),
    );
    expect(text.status).toBe(415);
    const big = await layoutPOST(
      post("/api/documents/layout", {
        ...publish,
        markdown: "x".repeat(20 * 1024 * 1024 + 1),
      }),
    );
    expect(big.status).toBe(413);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("an API that does not answer is a 502", async () => {
    fetchMock.mockImplementationOnce(() =>
      Promise.reject(new TypeError("fetch failed")),
    );
    const res = await layoutPOST(post("/api/documents/layout", publish));
    expect(res.status).toBe(502);
  });
});

describe("POST /api/documents/layout/render", () => {
  it("answers the self-contained page, one frame per block per asked width", async () => {
    const res = await renderPOST(
      post("/api/documents/layout/render?widths=612,358", publish),
    );
    expect(res.status).toBe(200);
    expect(res.headers.get("content-type")).toBe("text/html; charset=utf-8");
    // an HTML page: `no-transform` keeps Cloudflare's Email Address Obfuscation from rewriting an address in it
    expect(res.headers.get("cache-control")).toBe("no-store, no-transform");
    const html = await res.text();
    expect(html.match(/data-frame=/g)).toHaveLength(IDS.length * 2);
    // the reader's sheet and the face, read from the app's own files
    expect(html).toContain(".dg__svg {");
    expect(html).toContain("url(data:font/woff2;base64,");
    expect(html).not.toContain("<script");
  });

  it("is admitted as the layout is: no key, no page", async () => {
    const res = await renderPOST(
      post("/api/documents/layout/render", publish, {
        "content-type": "application/json",
      }),
    );
    expect(res.status).toBe(401);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("refuses widths outside the rule", async () => {
    for (const w of ["0", "612,abc", "5000", "1,2,3,4,5"]) {
      const res = await renderPOST(
        post(`/api/documents/layout/render?widths=${w}`, publish),
      );
      expect(res.status).toBe(400);
    }
  });
});
