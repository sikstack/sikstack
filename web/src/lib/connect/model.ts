import { date } from "@/lib/format";

/**
 * The connect page's model.
 * What the API answers for a code and the session (`GET /app/connect/{code}`, `server/installs_api.py`) becomes the
 * column's state. Pure, so it is tested without a server.
 *
 * What changes from production's (P89-v2, `## Decisions` 3, 7–9):
 * - One page for `/sikstack:link` (with or without a project's address), `sikstack link`, `sikstack design-link` and
 *   `sikstack library login`: the read says which (`kind`), and, for an address, the project it names (`target`).
 * - A Library sign-in (`library`) picks an org the account owns and never a project: its orgs carry no projects, the
 *   approve body is `{org_id}`, and its `already` names the org (`org`), not a project.
 * - Without an address the column picks: the org, then one of its projects (each saying whether a workspace is
 *   synced there) or a new one, named the repo folder's free name by default and editable. The approve body is
 *   `{org_id, project_id}` or `{org_id, new_name}` (`approveBody`).
 * - `no-access`: the address's project is unknown, or not in this account's orgs (one answer for both).
 * - The install's email is optional (link registers an install itself; `installs.email` nullable): no email, no
 *   Setup email row. The install's facts carry the repo folder's name (`repo`).
 *
 * - From the server: `out`, `ready`, `already`, `other`, `declined`, `expired`, `no-access`.
 * - Only in the page: `waitlisted` (a sign-up or sign-in that answered "waitlisted", carried in the `(auth)`
 *   layout's memory, never in the address), `connecting`, `error` and `connected` (the send and its answer).
 */
export type ConnectPhase =
  | "out"
  | "waitlisted"
  | "ready"
  | "connecting"
  | "error"
  | "connected"
  | "declined"
  | "already"
  | "other"
  | "expired"
  | "no-access";

/**
 * Which command opened the page: a link (`/sikstack:link`, `sikstack link`), a design link (`sikstack design-link`) or
 * the machine's Library sign-in (`sikstack library login`).
 */
export type ConnectKind = "link" | "design" | "library";

const KINDS: ReadonlySet<string> = new Set(["link", "design", "library"]);

export interface ConnectInstall {
  /** As shown: its first four, an ellipsis, its last four. */
  id: string;
  version: string;
  /** `Nov 20`. */
  setUp: string;
  /** The email setup saved; null on a machine that linked without `/sikstack:setup`. */
  email: string | null;
  /** The repo folder's name, where the command ran. */
  repo: string;
}

/** A project of an org, as the pick list shows it. */
export interface ConnectProjectChoice {
  id: string;
  name: string;
  /** A workspace has synced to it (a second checkout, or one that lost its key, rejoins it). */
  synced: boolean;
}

export interface ConnectOrg {
  id: string;
  name: string;
  /** The org's projects, by name. */
  projects: ConnectProjectChoice[];
  /** A new project's name by default: the repo folder's name, made free in the org (`platform-2`). */
  newName: string;
}

export interface ConnectAccount {
  email: string;
  orgs: ConnectOrg[];
}

/** The project an address names (ready with an address, the design link's ready): never sent signed out. */
export interface ConnectTarget {
  id: string;
  name: string;
  org: string;
}

export interface ConnectProject {
  /** Known once connected (the link to its Workspace). */
  id: string | null;
  /** Connected or already: the project's name. */
  name: string;
}

/** The org a Library sign-in signed the machine in to. */
export interface ConnectOrgRef {
  id: string;
  name: string;
}

export interface ConnectView {
  phase: ConnectPhase;
  kind: ConnectKind;
  code: string;
  install: ConnectInstall | null;
  account: ConnectAccount | null;
  /** The address's project; null when the command named none (the column picks). */
  target: ConnectTarget | null;
  project: ConnectProject;
  /** A Library sign-in's `already`: the org it signed in to. */
  org?: ConnectOrgRef | null;
}

/** What Connect makes of the pick: an existing project, or a new one by this name. */
export type ConnectPick =
  | { kind: "project"; id: string }
  | { kind: "new"; name: string };

const SERVER_PHASES: ReadonlySet<string> = new Set([
  "out",
  "ready",
  "already",
  "other",
  "declined",
  "expired",
  "no-access",
]);

const str = (v: unknown): string | null => (typeof v === "string" ? v : null);
const obj = (v: unknown): Record<string, unknown> | null =>
  v !== null && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null;

/** The code as the address carries it, uppercased; a value that is not one reads as itself, trimmed. */
export function shownCode(raw: string | string[] | undefined): string {
  return typeof raw === "string" ? raw.trim().toUpperCase().slice(0, 20) : "";
}

/** The expired view: the code no longer works (or never did). */
export function expiredView(code: string, kind: ConnectKind = "link"): ConnectView {
  return {
    phase: "expired",
    kind,
    code,
    install: null,
    account: null,
    target: null,
    project: { id: null, name: "" },
  };
}

function installOf(raw: unknown, options: { timeZone?: string; now?: number }): ConnectInstall | null {
  const inst = obj(raw);
  if (!inst) return null;
  const id = str(inst.id);
  const version = str(inst.version);
  const setUp = str(inst.set_up);
  const repo = str(inst.repo);
  if (!id || !version || !setUp || !repo) return null;
  return {
    id,
    version,
    setUp: date(setUp, { timeZone: options.timeZone, now: options.now }),
    email: str(inst.email) || null,
    repo,
  };
}

function orgOf(raw: unknown): ConnectOrg | null {
  const o = obj(raw);
  const id = str(o?.id);
  if (!o || !id) return null;
  const projects = Array.isArray(o.projects)
    ? o.projects.flatMap((p) => {
        const row = obj(p);
        const pid = str(row?.id);
        const name = str(row?.name);
        return row && pid && name ? [{ id: pid, name, synced: row.synced === true }] : [];
      })
    : [];
  return { id, name: str(o.name) ?? "", projects, newName: str(o.new_name) ?? "" };
}

/**
 * The API's answer as the column's view. Anything malformed reads as expired: the page never shows a half-known
 * install.
 */
export function viewFromServer(
  raw: unknown,
  code: string,
  options: { timeZone?: string; now?: number } = {},
): ConnectView {
  const body = obj(raw);
  const phase = str(body?.state);
  const kind: ConnectKind =
    typeof body?.kind === "string" && KINDS.has(body.kind) ? (body.kind as ConnectKind) : "link";
  if (!body || !phase || !SERVER_PHASES.has(phase)) return expiredView(code, kind);
  const shown = str(body.code) ?? code;
  const projectRaw = obj(body.project);
  const project: ConnectProject = { id: str(projectRaw?.id), name: str(projectRaw?.name) ?? "" };
  const install = installOf(body.install, options);
  const t = obj(body.target);
  const target =
    t && str(t.id) && str(t.name) && str(t.org)
      ? { id: str(t.id) as string, name: str(t.name) as string, org: str(t.org) as string }
      : null;
  let account: ConnectAccount | null = null;
  const acct = obj(body.account);
  if (acct && str(acct.email)) {
    const orgs = Array.isArray(acct.orgs) ? acct.orgs.flatMap((o) => orgOf(o) ?? []) : [];
    account = { email: str(acct.email) as string, orgs };
  }
  if ((phase === "out" || phase === "ready") && !install) return expiredView(shown, kind);
  if (phase === "ready" && !account) return expiredView(shown, kind);
  // Ready picks in an org, unless the address named the project (a design link with no address picks too).
  if (phase === "ready" && !target && account?.orgs.length === 0) {
    return expiredView(shown, kind);
  }
  const o = obj(body.org);
  const org = o && str(o.id) && str(o.name) ? { id: str(o.id) as string, name: str(o.name) as string } : null;
  // Already names what the code connected: a Library sign-in's org, anything else's project.
  if (phase === "already" && (kind === "library" ? !org : !project.id)) return expiredView(shown, kind);
  return { phase: phase as ConnectPhase, kind, code: shown, install, account, target, project, org };
}

/** The confirm's phases: the code still shows, with the install and the action pair. */
export function isConfirm(phase: ConnectPhase): boolean {
  return phase === "out" || phase === "ready" || phase === "connecting" || phase === "error";
}

/** The pick a column opens with: a new project, in the org given. */
export function firstPick(org: ConnectOrg | undefined): ConnectPick {
  return { kind: "new", name: org?.newName ?? "" };
}

/** The name a new project is sent with: the field's, trimmed, or the org's default when it was cleared. */
export function newName(pick: ConnectPick, org: ConnectOrg | undefined): string {
  if (pick.kind !== "new") return "";
  return pick.name.trim() || org?.newName || "";
}

/** What a Connect sends beside the code. */
export interface ConnectBody {
  org_id?: string;
  project_id?: string;
  new_name?: string;
}

/**
 * The approve's body (`POST /app/connect/{code}/approve`, Decisions 9): the address's project as it is, else the
 * org and the picked project, or the org and the new project's name. A Library sign-in sends the org alone.
 */
export function approveBody(
  view: ConnectView,
  org: ConnectOrg | undefined,
  pick: ConnectPick,
): ConnectBody {
  if (view.target) return {};
  if (!org) return {};
  if (view.kind === "library") return { org_id: org.id };
  return pick.kind === "project"
    ? { org_id: org.id, project_id: pick.id }
    : { org_id: org.id, new_name: newName(pick, org) };
}

/**
 * Where a Connect lands, by the BFF's status: 200 connected; 410 the code is gone; 403 another account owns the
 * install; 404 the address's project is not this account's; 401 the session ended (signed out); anything else the
 * error.
 */
export function phaseAfterConnect(status: number | null): ConnectPhase {
  if (status === 200) return "connected";
  if (status === 410) return "expired";
  if (status === 403) return "other";
  if (status === 404) return "no-access";
  if (status === 401) return "out";
  return "error";
}

/** Where Don't connect lands: 200 not connected, else as Connect would. */
export function phaseAfterDecline(status: number | null): ConnectPhase {
  return status === 200 ? "declined" : phaseAfterConnect(status);
}

/** The page's own address for a code, the `next` that Sign in and Create account carry. */
export function connectPath(code: string): string {
  return `/connect?code=${encodeURIComponent(code)}`;
}

/** Whether a laundered `next` returns to a connect page (the waitlist goes there). */
export function isConnectNext(next: string): boolean {
  return next.startsWith("/connect?");
}

/** The Library, the way on after a Library sign-in. */
export const LIBRARY_HREF = "/library";

/** `/projects/<id>/workspace`, the way on after a connection. */
export function projectHref(id: string): string {
  return `/projects/${encodeURIComponent(id)}/workspace`;
}

/** An email as `local` and `@domain`, so a line breaks only before its `@` (F501). */
export function splitEmail(email: string): { local: string; domain: string } {
  const at = email.indexOf("@");
  return at < 0 ? { local: email, domain: "" } : { local: email.slice(0, at), domain: email.slice(at) };
}

/** `KQ4M-7TZP` as its two groups, the hyphen kept on the first: `["KQ4M-", "7TZP"]`. */
export function codeGroups(code: string): [string, string] {
  const at = code.indexOf("-");
  return at < 0 ? [code, ""] : [code.slice(0, at + 1), code.slice(at + 1)];
}

/** The code a connect page's `next` carries, as `shownCode` reads it, or `""`. */
export function codeOfNext(next: string): string {
  if (!isConnectNext(next)) return "";
  const query = next.slice(next.indexOf("?") + 1).split("#")[0];
  return shownCode(new URLSearchParams(query).get("code") ?? undefined);
}
