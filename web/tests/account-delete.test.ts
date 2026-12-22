import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), refresh: vi.fn(), push: vi.fn() }),
  usePathname: () => "/account",
  redirect: vi.fn(),
}));

const { DELETE: accountDELETE } = await import("@/app/api/auth/account/route");
const { DeletePanel } = await import("@/app/(app)/account/delete-panel");
const { PasswordPanel } = await import("@/app/(app)/account/password-panel");
const { AccountView } = await import("@/app/(app)/account/account-view");
const { deleteResultFor, emailMatches, emailWrong, sendAccountDelete, STANDING } = await import(
  "@/app/(app)/account/delete-model"
);
const { ORG_COOKIE, SESSION_COOKIE, sealSession } = await import("@/lib/session");
const { ACCOUNT } = await import("@/content/account");

// The account's own delete through the web: the BFF route against a stubbed API (the session's token and both
// fields handed on, the cookies cleared only on success, each refusal passed on by its reason and never the API's
// text), the dialog's checks and answer mapping, and the panel and dialog's first render. The page and the API are
// proven live on the verify stack (`features/account-delete.md`).

const D = ACCOUNT.delete;
const TOKEN = "0GkQ3vJ8bYd1wZs5RfN7tXcA2eLmPqU9hVjK4oIyB6M";

beforeAll(() => {
  process.env.SESSION_SECRET = "account-delete-test-secret-not-a-real-one";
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
      new Response(body === undefined ? null : JSON.stringify(body), {
        status,
        headers: { "content-type": "application/json" },
      }),
    ),
  );
}

function req(body: unknown, ip: string, headers: Record<string, string> = {}) {
  return new Request("http://localhost:3030/api/auth/account", {
    method: "DELETE",
    headers: {
      "content-type": "application/json",
      "sec-fetch-site": "same-origin",
      "x-forwarded-for": ip,
      "x-real-ip": ip,
      ...headers,
    },
    body: JSON.stringify(body),
  });
}

const cookie = () => `${SESSION_COOKIE}=${sealSession(TOKEN)}`;
const body = { email: "sora@example.com", password: "the-password" };
const text = (html: string) =>
  html
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ")
    .trim();

describe("DELETE /api/auth/account", () => {
  it("hands the session's token, the email and the password to the API, then clears the cookies", async () => {
    stubKb(200, { deleted: { email: "sora@example.com" } });
    const res = await accountDELETE(req(body, "10.6.0.1", { cookie: cookie() }));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true });
    const [url, init] = vi.mocked(fetch).mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://kb.test:8766/app/account");
    expect(init.method).toBe("DELETE");
    expect((init.headers as Record<string, string>).Authorization).toBe(`Bearer ${TOKEN}`);
    expect(JSON.parse(String(init.body))).toEqual(body);
    const cleared = res.headers.getSetCookie().filter((c) => /^[^=]+=;/.test(c) && /Max-Age=0|Expires=Thu, 01 Jan 1970/i.test(c));
    expect(cleared.map((c) => c.split("=")[0])).toEqual(expect.arrayContaining([SESSION_COOKIE, ORG_COOKIE]));
  });

  it("refuses without a session, cross-site and without both fields, before the API", async () => {
    expect((await accountDELETE(req(body, "10.6.0.2"))).status).toBe(401);
    expect((await accountDELETE(req(body, "10.6.0.3", { cookie: cookie(), "sec-fetch-site": "cross-site" }))).status).toBe(403);
    expect((await accountDELETE(req({ email: "a@b.co" }, "10.6.0.4", { cookie: cookie() }))).status).toBe(422);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("passes each refusal on by its reason, never the API's text, and keeps the cookies", async () => {
    for (const [status, reason, ip] of [
      [409, "email", "10.6.1.1"],
      [403, "password", "10.6.1.2"],
      [409, "only_owner", "10.6.1.3"],
      [409, "tenant_one", "10.6.1.4"],
      [409, "install_feedback", "10.6.1.5"],
    ] as const) {
      stubKb(status, { detail: "secret detail text", reason });
      const res = await accountDELETE(req(body, ip, { cookie: cookie() }));
      expect(res.status).toBe(status);
      const answer = await res.json();
      expect(answer).toEqual({ ok: false, reason });
      expect(JSON.stringify(answer)).not.toContain("secret");
      expect(res.headers.getSetCookie()).toEqual([]);
      expect(deleteResultFor(res.status, answer.reason)).toEqual({ ok: false, reason });
    }
    stubKb(429, { detail: "too many" });
    expect(await (await accountDELETE(req(body, "10.6.1.6", { cookie: cookie() }))).json()).toEqual({
      ok: false,
      reason: "limited",
    });
    stubKb(503, { detail: "boom" });
    const failed = await accountDELETE(req(body, "10.6.1.7", { cookie: cookie() }));
    expect(failed.status).toBe(502);
    expect(await failed.json()).toEqual({ ok: false, reason: "failed" });
  });

  // The fence ended every session before a failure past it, so the cookie it holds is dead: the BFF clears it with
  // the answer. Before the fence (`failed`) nothing changed and the session stands: the cookie is kept.
  const cleared = (res: Response) =>
    res.headers
      .getSetCookie()
      .filter((c) => /^[^=]+=;/.test(c) && /Max-Age=0|Expires=Thu, 01 Jan 1970/i.test(c))
      .map((c) => c.split("=")[0]);

  it("passes a failure past the fence on by its reason and clears the cookies; a failure before it keeps them", async () => {
    for (const [reason, ip] of [
      ["incomplete", "10.6.2.1"],
      ["restored", "10.6.2.2"],
    ] as const) {
      stubKb(503, { detail: "secret detail text", reason });
      const res = await accountDELETE(req(body, ip, { cookie: cookie() }));
      expect(res.status).toBe(503);
      const answer = await res.json();
      expect(answer).toEqual({ ok: false, reason });
      expect(cleared(res)).toEqual(expect.arrayContaining([SESSION_COOKIE, ORG_COOKIE]));
      expect(deleteResultFor(res.status, answer.reason)).toEqual({ ok: false, reason });
    }
    stubKb(503, { detail: "could not delete", reason: "failed" });
    const before = await accountDELETE(req(body, "10.6.2.3", { cookie: cookie() }));
    expect(await before.json()).toEqual({ ok: false, reason: "failed" });
    expect(before.headers.getSetCookie()).toEqual([]);
  });

  it("answers unconfirmed to a 504, a 502 or no answer from the API, and clears the cookies", async () => {
    const gateways: Array<[string, () => Promise<Response>]> = [
      ["10.6.3.1", () => Promise.resolve(new Response("<html>504 Gateway Time-out</html>", { status: 504 }))],
      ["10.6.3.2", () => Promise.resolve(new Response("<html>502 Bad Gateway</html>", { status: 502 }))],
      ["10.6.3.3", () => Promise.reject(new TypeError("fetch failed"))],
      ["10.6.3.4", () => Promise.reject(new DOMException("The operation timed out.", "TimeoutError"))],
    ];
    for (const [ip, answer] of gateways) {
      vi.mocked(fetch).mockImplementation(answer);
      const res = await accountDELETE(req(body, ip, { cookie: cookie() }));
      expect(res.status).toBe(504);
      expect(await res.json()).toEqual({ ok: false, reason: "unconfirmed" });
      expect(cleared(res)).toEqual(expect.arrayContaining([SESSION_COOKIE, ORG_COOKIE]));
    }
  });

  it("answers signed_out when the session has ended, and clears the cookies", async () => {
    stubKb(401, { detail: "Unauthorized" });
    const res = await accountDELETE(req(body, "10.6.4.1", { cookie: cookie() }));
    expect(res.status).toBe(401);
    expect(await res.json()).toEqual({ ok: false, reason: "signed_out" });
    expect(cleared(res)).toEqual(expect.arrayContaining([SESSION_COOKIE, ORG_COOKIE]));
    const none = await accountDELETE(req(body, "10.6.4.2"));
    expect(await none.json()).toEqual({ ok: false, reason: "signed_out" });
  });
});

describe("the dialog's checks and answers", () => {
  it("matches the account's email in any case, and says wrong only once it can no longer match", () => {
    expect(emailMatches("  Sora@Example.com ", "sora@example.com")).toBe(true);
    expect(emailMatches("sora@example.co", "sora@example.com")).toBe(false);
    expect(emailWrong("", "sora@example.com")).toBe(false);
    expect(emailWrong("SORA@ex", "sora@example.com")).toBe(false);
    expect(emailWrong("sorb", "sora@example.com")).toBe(true);
  });

  it("maps the BFF's answers", () => {
    expect(deleteResultFor(200, undefined)).toEqual({ ok: true });
    expect(deleteResultFor(429, null)).toEqual({ ok: false, reason: "limited" });
    expect(deleteResultFor(502, "failed")).toEqual({ ok: false, reason: "failed" });
    expect(deleteResultFor(409, "something-new")).toEqual({ ok: false, reason: "failed" });
    expect(deleteResultFor(500, null)).toEqual({ ok: false, reason: "failed" });
    expect(deleteResultFor(503, "incomplete")).toEqual({ ok: false, reason: "incomplete" });
    expect(deleteResultFor(503, "restored")).toEqual({ ok: false, reason: "restored" });
    expect(deleteResultFor(401, "signed_out")).toEqual({ ok: false, reason: "signed_out" });
    expect(deleteResultFor(401, null)).toEqual({ ok: false, reason: "signed_out" });
    // The edge's own answers, which never reach the BFF's JSON: its read timeout (504), the web unreachable (502),
    // and no answer at all. The delete may have run on.
    expect(deleteResultFor(504, null)).toEqual({ ok: false, reason: "unconfirmed" });
    expect(deleteResultFor(502, null)).toEqual({ ok: false, reason: "unconfirmed" });
    expect(deleteResultFor(null, null)).toEqual({ ok: false, reason: "unconfirmed" });
    expect(deleteResultFor(504, "unconfirmed")).toEqual({ ok: false, reason: "unconfirmed" });
  });

  it("no retry is offered where a retry cannot work: the button stays off", () => {
    for (const phase of ["incomplete", "restored", "unconfirmed", "signed_out"] as const) {
      expect(STANDING.has(phase)).toBe(true);
    }
    for (const phase of ["failed", "limited"] as const) expect(STANDING.has(phase)).toBe(false);
  });

  it("sends the delete to the BFF route and reads its reason", async () => {
    const send = vi.fn(() =>
      Promise.resolve(new Response(JSON.stringify({ ok: false, reason: "only_owner" }), { status: 409 })),
    );
    expect(await sendAccountDelete("sora@example.com", "pw", send as unknown as typeof fetch)).toEqual({
      ok: false,
      reason: "only_owner",
    });
    const [url, init] = send.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/auth/account");
    expect(init.method).toBe("DELETE");
    expect(JSON.parse(String(init.body))).toEqual({ email: "sora@example.com", password: "pw" });
    const down = vi.fn(() => Promise.reject(new Error("offline")));
    expect(await sendAccountDelete("a", "b", down as unknown as typeof fetch)).toEqual({
      ok: false,
      reason: "unconfirmed",
    });
    const edge = vi.fn(() => Promise.resolve(new Response("<html>504 Gateway Time-out</html>", { status: 504 })));
    expect(await sendAccountDelete("a", "b", edge as unknown as typeof fetch)).toEqual({
      ok: false,
      reason: "unconfirmed",
    });
  });
});

describe("the panel and its dialog", () => {
  const email = "sora@example.com";

  it("at rest: the heading, Delete in its head (labelled for what goes), and the sentence one text measure wide; no dialog", () => {
    const html = renderToStaticMarkup(createElement(DeletePanel, { email }));
    expect(html).toContain(`<h2>${D.heading}</h2>`);
    expect(D.open).toBe("Delete");
    expect(html).toMatch(new RegExp(`<button[^>]*aria-label="${D.openLabel}"[^>]*>.*?${D.open}.*?</button>`));
    expect(html).toContain(`<p class="account-text">${D.text.replace(/'/g, "&#x27;")}</p>`);
    expect(html).not.toContain("<dialog");
  });

  it("the dialog's first states: open and empty, deleting", () => {
    const open = text(renderToStaticMarkup(createElement(DeletePanel, { email, dialog: { phase: "typing" } })));
    expect(open).toContain(D.title);
    expect(open).toContain(D.lead);
    expect(open).toContain(D.confirm);
    const deleting = text(
      renderToStaticMarkup(createElement(DeletePanel, { email, dialog: { phase: "deleting", typed: email } })),
    );
    expect(deleting).toContain(D.deleting);
  });

  it("a standing refusal is the notice with what to do", () => {
    for (const phase of ["only_owner", "tenant_one", "install_feedback"] as const) {
      const html = renderToStaticMarkup(createElement(DeletePanel, { email, dialog: { phase, typed: email } }));
      expect(text(html)).toContain(D.refused[phase]);
    }
  });

  it("a failure says what happened and the path that works, never only try again", () => {
    const shown = (phase: "incomplete" | "restored" | "unconfirmed" | "signed_out" | "failed") =>
      text(renderToStaticMarkup(createElement(DeletePanel, { email, dialog: { phase, typed: email } })));
    const incomplete = shown("incomplete");
    expect(incomplete).toContain(D.incomplete);
    expect(D.incomplete).toContain("info@sikstack.com");
    expect(D.incomplete).not.toMatch(/try again/i);
    const unconfirmed = shown("unconfirmed");
    expect(unconfirmed).toContain(D.unconfirmed);
    expect(D.unconfirmed).toMatch(/may have finished/i);
    expect(D.unconfirmed).toMatch(/sign(ing)? in/i);
    expect(D.unconfirmed).toContain("info@sikstack.com");
    expect(D.unconfirmed).not.toMatch(/try again/i);
    expect(shown("restored")).toContain(D.restored);
    expect(D.restored).toMatch(/sign in again, then try again/i);
    expect(shown("signed_out")).toContain(D.signedOut);
    expect(D.signedOut).toMatch(/sign in again/i);
    expect(shown("failed")).toContain(D.failed);
  });

  it("a wrong email or password is its field's error", () => {
    const wrongEmail = renderToStaticMarkup(createElement(DeletePanel, { email, dialog: { phase: "email" } }));
    expect(text(wrongEmail)).toContain(D.refused.email);
    const wrongPassword = renderToStaticMarkup(
      createElement(DeletePanel, { email, dialog: { phase: "password", typed: email } }),
    );
    expect(text(wrongPassword)).toContain(D.refused.password);
    expect(text(wrongPassword)).not.toContain(D.refused.email);
  });
});

describe("the account page: Sign-in and Delete account", () => {
  const email = "sora@example.com";
  const N = ACCOUNT.signIn;
  const P = ACCOUNT.password;
  const signIn = (phase?: "rest" | "change" | "saving" | "current" | "short" | "limited" | "failed") =>
    renderToStaticMarkup(createElement(PasswordPanel, { email, phase }));

  it("draws two panels, Sign-in then Delete account, and no Email or Password panel", () => {
    const html = renderToStaticMarkup(createElement(AccountView, { email }));
    expect(html).toContain(`<h1>${ACCOUNT.title}</h1>`);
    const headings = [...html.matchAll(/<h2>([^<]+)<\/h2>/g)].map((m) => m[1]);
    expect(headings).toEqual(["Sign-in", "Delete account"]);
    expect([N.heading, D.heading]).toEqual(headings);
  });

  it("Sign-in at rest: the address, and Change password in its head; no form", () => {
    const html = signIn();
    expect(html).toMatch(new RegExp(`<h2>${N.heading}</h2><button[^>]*>.*?${N.change}.*?</button>`));
    expect(html).toContain(email);
    expect(html).not.toContain("<form");
  });

  it("Change password: the form one text measure wide, its fields, Cancel and Save; Change password gone from the head", () => {
    const html = signIn("change");
    expect(html).toMatch(new RegExp(`<form class="[^"]*account-form[^"]*" aria-label="${N.formLabel}"`));
    for (const words of [P.current, P.next, P.hint, P.cancel, P.save]) expect(text(html)).toContain(words);
    expect(html).not.toMatch(new RegExp(`<h2>${N.heading}</h2><button`));
  });

  it("each phase's words: current wrong, short, saving, limited, failed", () => {
    expect(text(signIn("current"))).toContain(P.errors.current);
    expect(text(signIn("short"))).toContain(P.errors.short);
    expect(text(signIn("saving"))).toContain(P.saving);
    expect(text(signIn("limited"))).toContain(P.limited);
    expect(text(signIn("failed"))).toContain(P.failed);
    expect(text(signIn("change"))).not.toContain(P.failed);
  });
});
