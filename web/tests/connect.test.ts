import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthEmailProvider } from "@/app/(auth)/auth-email";
import { ConnectColumn } from "@/app/(auth)/connect/connect-column";
import { generateMetadata as connectMetadata } from "@/app/(auth)/connect/page";
import { POST as connectPOST } from "@/app/api/auth/connect/route";
import {
  approveBody,
  codeGroups,
  codeOfNext,
  connectPath,
  expiredView,
  firstPick,
  isConnectNext,
  newName,
  phaseAfterConnect,
  phaseAfterDecline,
  splitEmail,
  viewFromServer,
  type ConnectPick,
  type ConnectView,
} from "@/lib/connect/model";
import { ORG_COOKIE, SESSION_COOKIE, sealSession } from "@/lib/session";

// The page's own read (its tab title) runs outside a request here: a signed-out visitor, no address, no zone.
vi.mock("next/headers", () => ({
  cookies: vi.fn(async () => ({ get: () => undefined })),
  headers: vi.fn(async () => new Headers()),
}));

// The connect page (job 09 *Install and connect*, `ConnectColumn.dc.html`): the API's answer
// becomes the column's state, each state renders the board's words and markup, and the BFF
// route relays Connect and Don't connect with its ordered checks.

const NOW = Date.parse("2026-11-21T01:00:00Z");
const CODE = "KQ4M-7TZP";
const INSTALL = {
  id: "3f2a…7f3a",
  version: "1.0.0",
  set_up: "2026-11-20T03:00:00+00:00",
  email: "you@example.com",
  repo: "platform",
};
const P_DOCS = { id: "33333333-3333-4333-8333-333333333333", name: "docs-site", synced: true };
const P_PLAT = { id: "44444444-4444-4444-8444-444444444444", name: "platform", synced: false };
const ORG_A = { id: "11111111-1111-4111-8111-111111111111", name: "Personal", new_name: "platform-2", projects: [P_DOCS, P_PLAT] };
const ORG_B = { id: "22222222-2222-4222-8222-222222222222", name: "Acme", new_name: "platform", projects: [] };
const TARGET = { id: P_PLAT.id, name: "platform", org: "Personal" };

const out = { state: "out", kind: "link", code: CODE, install: INSTALL };
const ready = (
  orgs: unknown[] = [ORG_A],
  email = "you@example.com",
  extra: Record<string, unknown> = {},
) => ({
  state: "ready",
  kind: "link",
  code: CODE,
  install: INSTALL,
  account: { email, orgs },
  target: null,
  ...extra,
});
const withTarget = (kind = "link") => ready([], "you@example.com", { kind, target: TARGET });

function view(raw: unknown): ConnectView {
  return viewFromServer(raw, CODE, { timeZone: "UTC", now: NOW });
}

function render(initial: ConnectView, waitlisted: { email: string; next: string } | null = null): string {
  return renderToStaticMarkup(
    createElement(AuthEmailProvider, { initialWaitlisted: waitlisted }, createElement(ConnectColumn, { initial })),
  );
}

/** The page's visible words, tags dropped and the typographic apostrophe kept. */
function text(html: string): string {
  return html.replace(/<[^>]+>/g, " ").replace(/&#x27;|&#39;/g, "'").replace(/\s+/g, " ").replace(/ ([,.])/g, "$1").trim();
}

describe("viewFromServer: the API's answer as the column's state", () => {
  it("reads signed out, with the install's facts, its repo and the date as Nov 20, and never a project", () => {
    const v = view(out);
    expect(v.phase).toBe("out");
    expect(v.kind).toBe("link");
    expect(v.install).toEqual({ id: "3f2a…7f3a", version: "1.0.0", setUp: "Nov 20", email: "you@example.com", repo: "platform" });
    expect(v.account).toBeNull();
    expect(v.target).toBeNull();
  });

  it("reads an install with no setup email (link registered it) as email null", () => {
    expect(view({ ...out, install: { ...INSTALL, email: null } }).install?.email).toBeNull();
  });

  it("reads ready with no address: the account's orgs, each with its projects (synced or not) and its new name", () => {
    const v = view(ready([ORG_A, ORG_B]));
    expect(v.phase).toBe("ready");
    expect(v.target).toBeNull();
    expect(v.account).toEqual({
      email: "you@example.com",
      orgs: [
        { id: ORG_A.id, name: "Personal", newName: "platform-2", projects: [P_DOCS, P_PLAT] },
        { id: ORG_B.id, name: "Acme", newName: "platform", projects: [] },
      ],
    });
  });

  it("reads ready with an address: the target, with no orgs to pick from", () => {
    const v = view(withTarget());
    expect(v.phase).toBe("ready");
    expect(v.target).toEqual(TARGET);
    expect(v.account?.orgs).toEqual([]);
  });

  it("reads a design link's ready with no address as a pick, like a link's", () => {
    const v = view(ready([ORG_A], "you@example.com", { kind: "design" }));
    expect(v.phase).toBe("ready");
    expect(v.kind).toBe("design");
    expect(v.account?.orgs.map((o) => o.id)).toEqual([ORG_A.id]);
  });

  it("reads the outcomes the server decides, no-access among them", () => {
    expect(view({ state: "already", code: CODE, project: { id: "p1", name: "platform" } }).phase).toBe("already");
    expect(view({ state: "other", code: CODE }).phase).toBe("other");
    expect(view({ state: "other", kind: "design", code: CODE }).kind).toBe("design");
    expect(view({ state: "declined", code: CODE }).phase).toBe("declined");
    expect(view({ state: "expired", code: CODE }).phase).toBe("expired");
    expect(view({ state: "no-access", code: CODE, account: { email: "you@example.com" } }).phase).toBe("no-access");
  });

  it("reads anything malformed or half-known as expired, never a half-drawn install", () => {
    for (const raw of [
      null,
      "nope",
      { state: "connected", code: CODE },
      { state: "waitlisted", code: CODE },
      { state: "out", code: CODE },
      { ...out, install: { ...INSTALL, repo: undefined } },
      ready([]),
      ready([], "you@example.com", { kind: "design" }),
      { ...ready(), account: undefined },
      { state: "already", code: CODE, project: { name: "platform" } },
    ]) {
      expect(view(raw).phase).toBe("expired");
    }
  });
});

describe("approveBody: what a Connect sends beside the code", () => {
  const org = (raw: typeof ORG_A) => view(ready([raw])).account!.orgs[0];

  it("sends nothing for an address: the server joins the code's target", () => {
    const v = view(withTarget());
    expect(approveBody(v, undefined, firstPick(undefined))).toEqual({});
  });

  it("sends the org and the picked project, or the org and the new project's name", () => {
    const v = view(ready());
    const o = org(ORG_A);
    expect(approveBody(v, o, { kind: "project", id: P_DOCS.id })).toEqual({ org_id: ORG_A.id, project_id: P_DOCS.id });
    expect(approveBody(v, o, firstPick(o))).toEqual({ org_id: ORG_A.id, new_name: "platform-2" });
    expect(approveBody(v, o, { kind: "new", name: "  my-app  " })).toEqual({ org_id: ORG_A.id, new_name: "my-app" });
    // A cleared field sends the org's free name.
    expect(approveBody(v, o, { kind: "new", name: "   " })).toEqual({ org_id: ORG_A.id, new_name: "platform-2" });
    expect(newName({ kind: "project", id: P_DOCS.id }, o)).toBe("");
  });
});

describe("the column's small rules", () => {
  it("maps a send's status to its outcome", () => {
    expect(phaseAfterConnect(200)).toBe("connected");
    expect(phaseAfterConnect(410)).toBe("expired");
    expect(phaseAfterConnect(403)).toBe("other");
    expect(phaseAfterConnect(404)).toBe("no-access");
    expect(phaseAfterConnect(409)).toBe("error");
    expect(phaseAfterConnect(401)).toBe("out");
    expect(phaseAfterConnect(502)).toBe("error");
    expect(phaseAfterConnect(null)).toBe("error");
    expect(phaseAfterDecline(200)).toBe("declined");
    expect(phaseAfterDecline(410)).toBe("expired");
    expect(phaseAfterDecline(404)).toBe("no-access");
  });

  it("splits the code after its hyphen and an email before its @", () => {
    expect(codeGroups(CODE)).toEqual(["KQ4M-", "7TZP"]);
    expect(splitEmail("you@example.com")).toEqual({ local: "you", domain: "@example.com" });
  });

  it("knows a connect page's next and the code it carries", () => {
    expect(connectPath(CODE)).toBe("/connect?code=KQ4M-7TZP");
    expect(isConnectNext("/connect?code=KQ4M-7TZP")).toBe(true);
    expect(isConnectNext("/dashboard")).toBe(false);
    expect(codeOfNext("/connect?code=kq4m-7tzp")).toBe(CODE);
    expect(codeOfNext("/dashboard")).toBe("");
  });
});

describe("ConnectColumn: each designed state, its words and markup", () => {
  function renderPick(initial: ConnectView, pick: ConnectPick): string {
    return renderToStaticMarkup(
      createElement(AuthEmailProvider, { initialWaitlisted: null }, createElement(ConnectColumn, { initial, pick })),
    );
  }

  it("signed out: the code first, the question, the install with its repo, then Create account and Sign in carrying this page", () => {
    const html = render(view(out));
    expect(html.indexOf("sk-code")).toBeLessThan(html.indexOf("<h1>"));
    expect(html).toContain('<span class="sk-code-group">KQ4M-</span><wbr/><span class="sk-code-group">7TZP</span>');
    expect(text(html)).toBe(
      "Check that the command shows this code KQ4M- 7TZP Connect this repo? Sign in to connect this repo and see its work on the web. Repo platform Plugin sikstack 1.0.0 Installed Nov 20 Setup email you @example.com Create account Sign in",
    );
    expect(html).not.toContain("Signed in as");
    expect(html).not.toContain("connect-project");
    expect(html).toContain('<a class="btn" href="/signup?next=%2Fconnect%3Fcode%3DKQ4M-7TZP">Create account</a>');
    expect(html).toContain('<a class="btn btn-primary" href="/login?next=%2Fconnect%3Fcode%3DKQ4M-7TZP">Sign in</a>');
    expect(html).not.toContain("notice");
  });

  it("a failed Connect: the error notice says its own sentence, and the pick and Connect stay", () => {
    const error = { ...view(ready()), phase: "error" as const };
    const html = render(error);
    expect(html).toContain('<p class="notice notice-danger" role="alert">Could not connect this repo. Try again.</p>');
    // The pick and Connect stay, so the same code can be tried again.
    expect(html).toContain('name="connect-project"');
    expect(html).toContain("Connecting…");
  });

  it("an install that never ran setup: no Setup email row", () => {
    const html = render(view({ ...out, install: { ...INSTALL, email: null } }));
    expect(text(html)).toContain("Installed Nov 20 Create account Sign in");
    expect(html).not.toContain("Setup email");
  });

  it("ready with an address: one sentence names the project and its org, no pick", () => {
    const html = render(view(withTarget()));
    expect(text(html)).toContain(
      "Connect this repo? Connecting links this repo to platform in Personal, and its work shows there on the web. Repo platform",
    );
    expect(html).toContain('<span class="strong">platform</span>');
    expect(html).toContain('<span class="strong">Personal</span>');
    expect(html).not.toContain("<fieldset");
    expect(html).toMatch(/<div class="sk-actions"><button type="button" class="btn">Don’t connect<\/button><button type="button" class="btn btn-primary" data-busy="false"><span class="swap"><span>Connect<\/span><span>Connecting…<\/span><\/span><\/button><\/div>/);
    expect(html).toContain('aria-busy="false"');
  });

  it("ready, picking: New project first with its free name, then the org's projects, each synced or not", () => {
    const html = render(view(ready()));
    expect(html).not.toContain('name="connect-org"');
    expect(html).toContain('<fieldset class="field sk-pick"><legend class="label">Project</legend>');
    expect(html).toContain(
      '<input type="radio" name="connect-project" checked="" value=""/><span class="sk-pick-name">New project</span></label><input class="input sk-pick-field" aria-label="New project’s name" placeholder="platform-2" spellCheck="false" autoComplete="off" value="platform-2"/>',
    );
    expect(html).toContain(
      `<input type="radio" name="connect-project" value="${P_DOCS.id}"/><span class="sk-pick-name">docs-site</span><span class="meta sk-pick-meta">Workspace synced</span>`,
    );
    expect(html).toContain(
      `<input type="radio" name="connect-project" value="${P_PLAT.id}"/><span class="sk-pick-name">platform</span><span class="meta sk-pick-meta">No workspace</span>`,
    );
    expect(text(html)).toContain(
      "Connecting creates the project platform-2 in Personal, and this repo’s work shows there on the web. Don’t connect",
    );
  });

  it("ready, picking a project: the sentence says link, or join when a workspace synced there", () => {
    expect(text(renderPick(view(ready()), { kind: "project", id: P_PLAT.id }))).toContain(
      "Connecting links this repo to platform in Personal, and its work shows there on the web.",
    );
    expect(text(renderPick(view(ready()), { kind: "project", id: P_DOCS.id }))).toContain(
      "Connecting links this repo to docs-site in Personal, and it picks up the workspace synced there.",
    );
  });

  it("ready with two orgs: an Org fieldset of radios, the first picked, its projects listed", () => {
    const html = render(view(ready([ORG_A, ORG_B])));
    expect(html).toContain('<fieldset class="field sk-pick"><legend class="label">Org</legend>');
    expect(html).toContain(`<input type="radio" name="connect-org" checked="" value="${ORG_A.id}"/><span>Personal</span>`);
    expect(html).toContain(`<input type="radio" name="connect-org" value="${ORG_B.id}"/><span>Acme</span>`);
    expect(html.indexOf('name="connect-org"')).toBeLessThan(html.indexOf('name="connect-project"'));
    expect(html).toContain("docs-site");
  });

  it("ready: the account shows once, right under Connect, with Use another account as a link-styled button", () => {
    const html = render(view(withTarget()));
    expect(text(html)).toContain("Installed Nov 20 Setup email you @example.com Don’t connect");
    expect(text(html).match(/Signed in as/g)).toHaveLength(1);
    expect(html.indexOf("Signed in as")).toBeGreaterThan(html.indexOf('class="sk-actions"'));
    expect(text(html)).toMatch(/Connect Connecting… Signed in as you @example\.com Use another account$/);
    expect(html).toContain('<span class="connect-addr strong"><span>you</span><wbr/><span>@example.com</span></span>');
    expect(html).toContain('<button type="button" class="link link-row">Use another account</button>');
    expect(render(view(out))).not.toContain("Use another account");
  });

  it("a design link: its own title; with an address the publishing sentence, without one the same pick", () => {
    const html = render(view(withTarget("design")));
    expect(html).toContain("<h1>Publish designs from this repo?</h1>");
    expect(text(html)).toContain(
      "Connecting lets this repo publish design builds to platform in Personal. Its workspace stays on this machine.",
    );
    const pick = render(view(ready([ORG_A], "you@example.com", { kind: "design" })));
    expect(pick).toContain("<h1>Publish designs from this repo?</h1>");
    expect(pick).toContain('name="connect-project"');
    expect(text(pick)).toContain(
      "Connecting lets this repo publish design builds to platform-2 in Personal. Its workspace stays on this machine.",
    );
    const picked = text(renderPick(view(ready([ORG_A], "you@example.com", { kind: "design" })), { kind: "project", id: P_DOCS.id }));
    expect(picked).toContain(
      "Connecting lets this repo publish design builds to docs-site in Personal. Its workspace stays on this machine.",
    );
    expect(picked).not.toContain("picks up the workspace");
  });

  it("a different setup email: both rows, no mark", () => {
    const html = render(view({ ...withTarget(), account: { email: "me@example.org", orgs: [] } }));
    expect(text(html)).toContain("Setup email you @example.com Don’t connect");
    expect(text(html)).toContain("Signed in as me @example.org Use another account");
    expect(html).not.toContain("notice");
  });

  it("waitlisted (carried from a sign-up sent from this page): the built waitlist's title, the address whole, the command", () => {
    const html = render(view(out), { email: "you@example.com", next: "/connect?code=KQ4M-7TZP" });
    expect(html).toContain('<h1 tabindex="-1">Still on the waitlist</h1>');
    expect(html).toContain('<span class="connect-addr"><span>you</span><wbr/><span>@example.com</span></span>');
    expect(text(html)).toContain(
      "Your account is still on the waitlist. We will email you @example.com when sikstack opens. Then run /sikstack:link again.",
    );
    expect(html).toContain('<span class="cmd-inline">/sikstack:link</span>');
    expect(html).not.toContain("sk-code");
    expect(render(view(out), { email: "you@example.com", next: "/connect?code=AAAA-BBBB" })).toContain("sk-code");
  });

  it("already connected: its sentence and the way on to the project's Workspace", () => {
    const html = render(view({ state: "already", code: CODE, project: { id: "p-1", name: "platform" } }));
    expect(text(html)).toBe(
      "Already connected This repo is already connected to platform. Its work shows there on the web. Open platform on the web",
    );
    expect(html).toContain('<p class="cluster gap-1"><a class="link link-row" href="/projects/p-1/workspace">Open platform on the web</a></p>');
  });

  it("another account: its sentence names the release command of the code's kind, and Sign out", () => {
    const html = render(view({ state: "other", code: CODE }));
    expect(text(html)).toBe(
      "Connected to another account This install is connected to another account. To connect it to this one, run /sikstack:link release on the install’s machine, then Connect the new code. Sign out",
    );
    expect(html).toContain('<span class="cmd-inline">/sikstack:link release</span>');
    expect(html).toContain('<button type="button" class="link link-row">Sign out</button>');
    const design = render(view({ state: "other", kind: "design", code: CODE }));
    expect(design).toContain('<span class="cmd-inline">sikstack design-link --release</span>');
  });

  it("no access to the address's project: one sentence naming nothing, and the way to switch accounts", () => {
    const html = render(view({ state: "no-access", code: CODE, account: { email: "you@example.com" } }));
    expect(text(html)).toBe(
      "Project not found This account has no project at this address. Use the account that has it, or run /sikstack:link without an address to pick a project. Use another account",
    );
    expect(html).not.toContain("sk-code");
  });

  it("not connected and expired: their sentences and no way on", () => {
    const declined = render(view({ state: "declined", code: CODE }));
    expect(text(declined)).toBe("Not connected Nothing changed. This repo keeps working on this machine as before.");
    const expired = render(expiredView(CODE));
    expect(text(expired)).toBe("This code no longer works Run /sikstack:link again.");
    expect(expired).toContain('<div class="stack gap-4"><h1 tabindex="-1">');
    expect(expired).not.toContain("link-row");
  });
});

describe("a Library sign-in (kind library): the machine signs in to an org, never a project", () => {
  const LIB_ORG_A = { id: ORG_A.id, name: "Personal" };
  const LIB_ORG_B = { id: ORG_B.id, name: "Acme" };
  const MACHINE = { ...INSTALL, repo: "mac-mini" };
  const libOut = { state: "out", kind: "library", code: CODE, install: MACHINE };
  const libReady = (orgs: unknown[] = [LIB_ORG_A]) => ({
    state: "ready", kind: "library", code: CODE, install: MACHINE, account: { email: "you@example.com", orgs }, target: null,
  });

  it("reads the kind, orgs with no projects, and already's org", () => {
    const v = view(libReady([LIB_ORG_A, LIB_ORG_B]));
    expect(v.kind).toBe("library");
    expect(v.account?.orgs).toEqual([
      { id: ORG_A.id, name: "Personal", projects: [], newName: "" },
      { id: ORG_B.id, name: "Acme", projects: [], newName: "" },
    ]);
    const already = view({ state: "already", kind: "library", code: CODE, org: LIB_ORG_B });
    expect(already.phase).toBe("already");
    expect(already.org).toEqual(LIB_ORG_B);
    // A Library already with no org is half-known: expired.
    expect(view({ state: "already", kind: "library", code: CODE }).phase).toBe("expired");
    // An unknown kind reads as a link.
    expect(view({ ...out, kind: "sign-in" }).kind).toBe("link");
  });

  it("sends the org alone, whatever the pick", () => {
    const v = view(libReady([LIB_ORG_A, LIB_ORG_B]));
    const org = v.account!.orgs[1];
    expect(approveBody(v, org, firstPick(org))).toEqual({ org_id: ORG_B.id });
    expect(approveBody(v, org, { kind: "project", id: P_DOCS.id })).toEqual({ org_id: ORG_B.id });
  });

  it("signed out: the Library title, the sentence naming sikstack library, the Machine row", () => {
    const html = render(view(libOut));
    expect(html).toContain("<h1>Sign this machine in to the Library?</h1>");
    expect(text(html)).toBe(
      "Check that the command shows this code KQ4M- 7TZP Sign this machine in to the Library? Sign in to let sikstack library on this machine save to and search your Library. Machine mac-mini Plugin sikstack 1.0.0 Installed Nov 20 Setup email you @example.com Create account Sign in",
    );
    expect(html).toContain('<span class="cmd-inline">sikstack library</span>');
    expect(html).not.toContain("Repo");
  });

  it("ready with one owned org: no pick at all, one sentence naming the org", () => {
    const html = render(view(libReady()));
    expect(html).not.toContain("<fieldset");
    expect(html).not.toContain("connect-project");
    expect(html).not.toContain("New project");
    expect(text(html)).toContain(
      "Connecting lets sikstack library on this machine save to and search the Library of Personal. Don’t connect",
    );
  });

  it("ready with two owned orgs: the Org radios and no project list", () => {
    const html = render(view(libReady([LIB_ORG_A, LIB_ORG_B])));
    expect(html).toContain('<fieldset class="field sk-pick"><legend class="label">Org</legend>');
    expect(html).toContain(`<input type="radio" name="connect-org" checked="" value="${ORG_A.id}"/><span>Personal</span>`);
    expect(html).not.toContain("connect-project");
    expect(html).not.toContain("Project");
    expect(text(html)).toContain("save to and search the Library of Personal.");
  });

  it("already, declined, other, expired and no-access: the Library's words and ways on", () => {
    const already = render(view({ state: "already", kind: "library", code: CODE, org: LIB_ORG_B }));
    expect(text(already)).toBe(
      "Already signed in sikstack library on this machine is already signed in to Acme. Open the Library on the web",
    );
    expect(already).toContain('<a class="link link-row" href="/library">Open the Library on the web</a>');
    expect(text(render(view({ state: "declined", kind: "library", code: CODE })))).toBe(
      "Not signed in Nothing changed. sikstack library on this machine stays signed out.",
    );
    const other = render(view({ state: "other", kind: "library", code: CODE }));
    expect(other).toContain('<span class="cmd-inline">sikstack library login --release</span>');
    expect(text(render(expiredView(CODE, "library")))).toBe("This code no longer works Run sikstack library login again.");
    const none = render(view({ state: "no-access", kind: "library", code: CODE, account: { email: "you@example.com" } }));
    expect(text(none)).toBe(
      "No org to sign in to This account is in no org, so there is no Library to sign this machine in to. Use another account, or ask an org’s owner for a key and run sikstack library login --paste-key on the machine. Use another account",
    );
  });
});

describe("POST /api/auth/connect: the BFF's ordered checks and relay", () => {
  const TOKEN = "connect-test-token-not-real";
  beforeAll(() => {
    process.env.SESSION_SECRET = "p76-connect-test-secret-not-real";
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

  function req(body: unknown, { cookie = true, headers = {} }: { cookie?: boolean; headers?: Record<string, string> } = {}) {
    return new Request("http://localhost:3030/api/auth/connect", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "sec-fetch-site": "same-origin",
        ...(cookie ? { cookie: `${SESSION_COOKIE}=${sealSession(TOKEN)}` } : {}),
        ...headers,
      },
      body: typeof body === "string" ? body : JSON.stringify(body),
    });
  }

  it("refuses a non-JSON body, a cross-site request, no session and a bad shape before calling the API", async () => {
    expect((await connectPOST(req({}, { headers: { "content-type": "text/plain" } }))).status).toBe(415);
    expect((await connectPOST(req({}, { headers: { "sec-fetch-site": "cross-site" } }))).status).toBe(403);
    expect((await connectPOST(req({ code: CODE, action: "approve" }, { cookie: false }))).status).toBe(401);
    expect((await connectPOST(req({ code: CODE, action: "steal" }))).status).toBe(422);
    expect((await connectPOST(req({ code: CODE, action: "approve", org_id: "not-an-org" }))).status).toBe(422);
    expect((await connectPOST(req({ code: CODE, action: "approve", project_id: "nope" }))).status).toBe(422);
    expect((await connectPOST(req({ code: CODE, action: "approve", new_name: "" }))).status).toBe(422);
    expect((await connectPOST(req({ code: CODE, action: "approve", new_name: "x".repeat(201) }))).status).toBe(422);
    // The old field name is no longer the body: anything else is refused, never dropped.
    expect((await connectPOST(req({ code: CODE, action: "approve", orgId: ORG_B.id }))).status).toBe(422);
    expect((await connectPOST(req("{"))).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("relays approve with the session and the picked project, and makes that org the active one", async () => {
    stubKb(200, { state: "connected", org_id: ORG_B.id, project: { id: "p-1", name: "platform" } });
    const res = await connectPOST(req({ code: CODE, action: "approve", org_id: ORG_B.id, project_id: P_PLAT.id }));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true, project: { id: "p-1", name: "platform" } });
    const [url, init] = vi.mocked(fetch).mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://kb.test:8766/app/connect/KQ4M-7TZP/approve");
    expect((init.headers as Record<string, string>).Authorization).toBe(`Bearer ${TOKEN}`);
    expect(init.body).toBe(JSON.stringify({ org_id: ORG_B.id, project_id: P_PLAT.id }));
    expect(res.headers.get("set-cookie")).toContain(`${ORG_COOKIE}=${ORG_B.id}`);
  });

  it("relays a new project's name with its org, and an address's approve with an empty body", async () => {
    stubKb(200, { state: "connected", org_id: ORG_A.id, project: { id: "p-2", name: "my-app" } });
    await connectPOST(req({ code: CODE, action: "approve", org_id: ORG_A.id, new_name: "my-app" }));
    expect((vi.mocked(fetch).mock.calls[0] as [string, RequestInit])[1].body).toBe(
      JSON.stringify({ org_id: ORG_A.id, new_name: "my-app" }),
    );
    await connectPOST(req({ code: CODE, action: "approve" }));
    expect((vi.mocked(fetch).mock.calls[1] as [string, RequestInit])[1].body).toBe(JSON.stringify({}));
  });

  it("relays a Library sign-in's approve: the org alone, answered with the org and no project", async () => {
    stubKb(200, { state: "connected", org_id: ORG_B.id, org: { id: ORG_B.id, name: "Acme" } });
    const res = await connectPOST(req({ code: CODE, action: "approve", org_id: ORG_B.id }));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true, org: { id: ORG_B.id, name: "Acme" } });
    expect((vi.mocked(fetch).mock.calls[0] as [string, RequestInit])[1].body).toBe(JSON.stringify({ org_id: ORG_B.id }));
    expect(res.headers.get("set-cookie")).toContain(`${ORG_COOKIE}=${ORG_B.id}`);
  });

  it("relays decline", async () => {
    stubKb(200, { state: "declined" });
    const res = await connectPOST(req({ code: CODE, action: "decline" }));
    expect(res.status).toBe(200);
    expect(vi.mocked(fetch).mock.calls[0][0]).toBe("http://kb.test:8766/app/connect/KQ4M-7TZP/decline");
  });

  it("passes the meaningful statuses through bare and turns anything else into a 502", async () => {
    for (const status of [410, 403, 404, 409, 401, 400]) {
      stubKb(status, { detail: "the API's words, never the browser's" });
      const res = await connectPOST(req({ code: CODE, action: "approve" }));
      expect(res.status).toBe(status);
      expect(JSON.stringify(await res.json())).not.toContain("API's words");
    }
    stubKb(500, { detail: "boom" });
    expect((await connectPOST(req({ code: CODE, action: "approve" }))).status).toBe(502);
  });

  it("passes no refusal's words through, a limit's 429 included, and sets no org", async () => {
    // No count refuses a Connect: any 429 is an upstream fault, its words never echoed.
    stubKb(429, {
      detail: "you made 10 orgs today, the most a day allows: try tomorrow",
      reason: "cap",
      cap: { name: "orgs_per_day", used: 10, limit: 10, unit: "count" },
    });
    const res = await connectPOST(req({ code: CODE, action: "approve", org_id: ORG_A.id, new_name: "my-app" }));
    expect(res.status).toBe(502);
    expect(await res.json()).toEqual({ ok: false });
    expect(res.headers.get("set-cookie")).toBeNull();
  });
});

describe("the tab title: the heading the page opens with, by the code's kind", () => {
  beforeAll(() => {
    process.env.SESSION_SECRET = "p76-connect-test-secret-not-real";
    process.env.KB_API_BASE_URL = "http://kb.test:8766";
  });
  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function answer(status: number, body: unknown) {
    vi.mocked(fetch).mockImplementation(() =>
      Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } })),
    );
  }

  async function title(code: string | undefined): Promise<unknown> {
    const meta = await connectMetadata({ searchParams: Promise.resolve(code === undefined ? {} : { code }) });
    return meta.title;
  }

  /** The column's first heading for the same answer, as the visitor reads it. */
  function heading(raw: unknown): string {
    const html = render(raw === null ? expiredView("") : view(raw));
    return text(/<h1[^>]*>(.*?)<\/h1>/s.exec(html)?.[1] ?? "");
  }

  it("names each kind of code as its heading does: a link, a design link and a Library sign-in", async () => {
    const cases: [string, string][] = [
      ["link", "Connect this repo?"],
      ["design", "Publish designs from this repo?"],
      ["library", "Sign this machine in to the Library?"],
    ];
    for (const [kind, words] of cases) {
      const body = { ...out, kind };
      answer(200, body);
      expect(await title(CODE)).toBe(words);
      expect(heading(body)).toBe(words);
    }
  });

  it("names an outcome the read already knows, in the kind's words", async () => {
    const already = { state: "already", kind: "library", code: CODE, org: { id: ORG_A.id, name: "Personal" } };
    answer(200, already);
    expect(await title(CODE)).toBe("Already signed in");
    expect(heading(already)).toBe("Already signed in");
  });

  it("no code, an unknown one or an expired one: the expired heading, naming no kind, and no read without a code", async () => {
    expect(await title(undefined)).toBe("This code no longer works");
    expect(fetch).not.toHaveBeenCalled();
    expect(heading(null)).toBe("This code no longer works");
    answer(404, { detail: "unknown" });
    expect(await title("ZZZZ-ZZZZ")).toBe("This code no longer works");
    answer(200, { state: "expired", kind: "library", code: CODE });
    expect(await title(CODE)).toBe("This code no longer works");
  });

  it("a refused read (the per-address limit, the API down): a neutral title, never a kind's", async () => {
    answer(429, { detail: "slow down" });
    expect(await title(CODE)).toBe("Connect");
  });
});
