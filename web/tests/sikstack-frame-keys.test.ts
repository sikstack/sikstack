import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { KEYS } from "@/content/sikstack-frame";
import { keyRow } from "@/app/(app)/dashboard/org-home-model";
import { keyRowOf } from "@/app/(app)/projects/[projectId]/model";
import { Keys } from "@/sikstack/frame/keys";
import {
  accessOptions,
  accessWord,
  initialKeysState,
  keysReducer,
  offersRevoke,
  sendMint,
  type KeysAction,
  type KeysState,
  type MintResult,
} from "@/sikstack/frame/keys-state";

const SECRET = "vk_FAKE00example00key00not00real00";

function run(actions: KeysAction[], from: KeysState = initialKeysState) {
  const states: KeysState[] = [];
  let s = from;
  for (const a of actions) {
    s = keysReducer(s, a);
    states.push(s);
  }
  return states;
}

const shown: KeysAction[] = [
  { type: "toggle-form" },
  { type: "set-draft", draft: "CI ingest" },
  { type: "mint-start" },
  { type: "mint-ok", key: SECRET },
];

describe("Keys' show-once rule", () => {
  it("holds the minted key only while it is shown, and clears it on close", () => {
    const states = run([...shown, { type: "close-key" }]);
    const open = states[3];
    expect(open.phase).toBe("shown");
    expect(open.key).toBe(SECRET);
    const closed = states[4];
    expect(closed.phase).toBe("list");
    expect(closed.key).toBeNull();
  });

  it("no later state carries the key, whatever follows the close", () => {
    const after: KeysAction[] = [
      { type: "close-key" },
      { type: "toggle-form" },
      { type: "mint-start" },
      { type: "mint-failed" },
      { type: "cancel-form" },
      { type: "ask-revoke", id: "k2" },
      { type: "revoke-start" },
      { type: "revoke-ok", id: "k2" },
      { type: "close-key" },
    ];
    const states = run([...shown, ...after]).slice(4);
    for (const s of states) {
      expect(s.key).toBeNull();
      expect(JSON.stringify(s)).not.toContain(SECRET);
    }
  });
});

describe("Keys' form", () => {
  it("refuses an over-long name with the board's error and never calls mint", async () => {
    const mint = vi.fn(async (): Promise<MintResult> => ({
      ok: true,
      key: SECRET,
    }));
    const action = await sendMint("x".repeat(201), "full", mint);
    expect(action).toEqual({ type: "name-invalid" });
    expect(mint).not.toHaveBeenCalled();
    const s = run([{ type: "toggle-form" }, action]).at(-1)!;
    expect(s.phase).toBe("mint");
    expect(s.nameError).toBe(true);
  });

  it("sends an empty name as no name, since the name is optional", async () => {
    const mint = vi.fn(async (): Promise<MintResult> => ({
      ok: true,
      key: SECRET,
    }));
    const action = await sendMint("   ", "capture", mint);
    expect(mint).toHaveBeenCalledWith({ name: null, access: "capture" });
    expect(action).toEqual({ type: "mint-ok", key: SECRET });
  });

  it("keeps the failure notice while the form is sent again, until the answer", () => {
    const states = run([
      { type: "toggle-form" },
      { type: "mint-start" },
      { type: "mint-failed" },
      { type: "mint-start" },
    ]);
    expect(states[2].failed).toBe(true);
    expect(states[3].phase).toBe("minting");
    expect(states[3].failed).toBe(true);
  });

  it("clears the name error when the name is edited", () => {
    const s = run([
      { type: "toggle-form" },
      { type: "name-invalid" },
      { type: "set-draft", draft: "a" },
    ]).at(-1)!;
    expect(s.nameError).toBe(false);
  });
});

describe("Keys' revoke failure", () => {
  const failed: KeysAction[] = [
    { type: "ask-revoke", id: "k2" },
    { type: "revoke-start" },
    { type: "revoke-failed" },
  ];

  it("leaves the confirm open for the same key, not busy, with the notice", () => {
    const s = run(failed).at(-1)!;
    expect(s.phase).toBe("confirm");
    expect(s.target).toBe("k2");
    expect(s.revokeFailed).toBe(true);
  });

  it("clears the notice and closes the confirm when a retry succeeds", () => {
    const states = run([
      ...failed,
      { type: "revoke-start" },
      { type: "revoke-ok", id: "k2" },
    ]);
    expect(states[3].revokeFailed).toBe(true);
    const done = states[4];
    expect(done.phase).toBe("list");
    expect(done.target).toBeNull();
    expect(done.revokeFailed).toBe(false);
    expect(done.revoked).toContain("k2");
  });

  it("opens any later confirm without the notice", () => {
    for (const id of ["k2", "k3"]) {
      const s = run([
        ...failed,
        { type: "cancel-revoke" },
        { type: "ask-revoke", id },
      ]);
      expect(s[3].revokeFailed).toBe(false);
      expect(s[4].phase).toBe("confirm");
      expect(s[4].target).toBe(id);
      expect(s[4].revokeFailed).toBe(false);
    }
  });
});

describe("Keys' Access options", () => {
  it("draws two options on the org page and three on the project page", () => {
    expect(accessOptions(false)).toEqual(["full", "capture"]);
    expect(accessOptions(true)).toEqual(["full", "capture", "workspace"]);
  });

  it("names the third option and its hint in the signed words", () => {
    expect(KEYS.accessWorkspace).toBe("Workspace sync");
    expect(KEYS.accessWorkspaceHint).toBe(
      "A workspace key links one checkout of this project's workspace and reaches nothing else.",
    );
  });

  it("sends the workspace scope when the third option is chosen", async () => {
    const mint = vi.fn(async (): Promise<MintResult> => ({
      ok: true,
      key: SECRET,
    }));
    const s = run([
      { type: "toggle-form" },
      { type: "set-access", access: "workspace" },
    ]).at(-1)!;
    await sendMint("sync", s.access, mint);
    expect(mint).toHaveBeenCalledWith({ name: "sync", access: "workspace" });
  });
});

describe("Keys' table", () => {
  const credential = (scope: "full" | "capture" | "workspace") =>
    keyRowOf({
      id: `k-${scope}`,
      name: scope,
      token_prefix: "vk_91c4e7",
      created_at: "2026-11-01T00:00:00Z",
      last_used_at: null,
      revoked_at: null,
      scope,
    } as Parameters<typeof keyRowOf>[0]);

  it("reads Workspace for a workspace key, never Full access", () => {
    const row = credential("workspace");
    expect(row.access).toBe("workspace");
    expect(accessWord(row.access)).toBe("Workspace");
    const html = renderToStaticMarkup(
      createElement(Keys, {
        scope: "project",
        workspace: true,
        subject: "Docs",
        rows: [row, credential("full"), credential("capture")],
        mint: async (): Promise<MintResult> => ({
          ok: false,
          reason: "failed",
        }),
        revoke: async () => ({ ok: false }) as const,
      }),
    );
    expect(html).toContain(">Workspace</td>");
    expect(html.match(/>Full access<\/td>/g)).toHaveLength(1);
    expect(html).toContain(">Capture only</td>");
  });

  it("names each key's maker, and a key with none reads as made before makers were recorded and can be revoked", () => {
    const made = keyRowOf({
      id: "k-made",
      project_id: null,
      name: "CI",
      token_prefix: "vk_aa11bb",
      created_at: "2026-11-01T00:00:00Z",
      last_used_at: null,
      revoked_at: null,
      scope: "full",
      made_by: { id: "u-1", email: "jun.lee@example.com" },
    });
    const old = keyRowOf({
      id: "k-old",
      project_id: null,
      name: "Old",
      token_prefix: "vk_cc22dd",
      created_at: "2026-06-01T00:00:00Z",
      last_used_at: null,
      revoked_at: null,
      scope: "full",
      made_by: null,
    });
    expect(made.madeBy).toBe("jun.lee@example.com");
    expect(old.madeBy).toBeNull();
    const html = renderToStaticMarkup(
      createElement(Keys, {
        scope: "org",
        subject: "Acme",
        rows: [made, old],
        mint: async (): Promise<MintResult> => ({ ok: false, reason: "failed" }),
        revoke: async () => ({ ok: true }) as const,
      }),
    );
    expect(html).toContain(`<th scope="col">${KEYS.columns.madeBy}</th>`);
    expect(html).toMatch(/<td class="is-maker">.*jun\.lee@example\.com<\/td>/);
    expect(html).toContain(`<td class="is-maker dim">${KEYS.noMaker}</td>`);
    expect(KEYS.noMaker).toBe("Made before makers were recorded");
    // The maker-less key keeps its Revoke, as every live key does.
    expect(html).toContain(`aria-label="${KEYS.revokeLabel("Old")}"`);
    expect(html).toContain(`aria-label="${KEYS.revokeLabel("CI")}"`);
  });
});

describe("a member's org Keys list", () => {
  const orgKey = (id: string, name: string, maker: { id: string; email: string } | null, revoked = false) =>
    keyRow({
      id,
      project_id: null,
      name,
      token_prefix: `vk_${id}`,
      created_at: "2026-11-01T00:00:00Z",
      last_used_at: null,
      revoked_at: revoked ? "2026-11-02T00:00:00Z" : null,
      scope: "full",
      made_by: maker,
    });
  const me = { id: "u-me", email: "me@example.com" };
  const owner = { id: "u-owner", email: "owner@example.com" };
  const rows = [
    orgKey("mine", "sikstack library (laptop)", me),
    orgKey("theirs", "ci", owner),
    orgKey("old", "Old", null),
    orgKey("gone", "sikstack library (lost)", me, true),
  ];
  const render = (props: { readOnly?: boolean; viewer?: string | null }) =>
    renderToStaticMarkup(
      createElement(Keys, {
        scope: "org",
        subject: "Acme",
        rows,
        mint: async (): Promise<MintResult> => ({ ok: false, reason: "failed" }),
        revoke: async () => ({ ok: true }) as const,
        ...props,
      }),
    );
  const revokes = (html: string) =>
    rows.map((r) => r.name ?? "").filter((name) => html.includes(`aria-label="${KEYS.revokeLabel(name)}"`));

  it("carries each org key's maker id from the API's made_by", () => {
    expect(rows.map((r) => r.makerId)).toEqual(["u-me", "u-owner", null, "u-me"]);
  });

  it("offers Revoke on the member's own live keys only, and no New key", () => {
    const html = render({ readOnly: true, viewer: me.id });
    expect(revokes(html)).toEqual(["sikstack library (laptop)"]);
    expect(html).not.toContain(KEYS.newKey);
  });

  it("offers no Revoke to a member whose account is not known", () => {
    expect(revokes(render({ readOnly: true }))).toEqual([]);
  });

  it("keeps Revoke on every live key for an owner", () => {
    expect(revokes(render({ viewer: owner.id }))).toEqual(["sikstack library (laptop)", "ci", "Old"]);
  });

  it("decides it per row: never a revoked key, a member's own, an owner's any", () => {
    const [mine, theirs, old, gone] = rows;
    expect([mine, theirs, old, gone].map((r) => offersRevoke(r, true, me.id))).toEqual([true, false, false, false]);
    expect([mine, theirs, old, gone].map((r) => offersRevoke(r, false, me.id))).toEqual([true, true, true, false]);
  });
});
