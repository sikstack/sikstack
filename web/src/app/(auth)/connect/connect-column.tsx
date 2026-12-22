"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { buttonClass, Swap } from "@/sikstack/ui";
import { CONNECT_COPY, LIBRARY_COPY, connectHeading } from "@/content/connect";
import {
  LIBRARY_HREF,
  approveBody,
  codeGroups,
  codeOfNext,
  connectPath,
  firstPick,
  isConfirm,
  newName,
  phaseAfterConnect,
  phaseAfterDecline,
  projectHref,
  splitEmail,
  type ConnectBody,
  type ConnectOrg,
  type ConnectPhase,
  type ConnectPick,
  type ConnectView,
} from "@/lib/connect/model";

// Applied: `../auth-email` (production's, unchanged).
import { useAuthEmail } from "@/app/(auth)/auth-email";

/** The approve or decline, as the BFF answers it: its status, or null when nothing answered. */
export type ConnectSend = (
  action: "approve" | "decline",
  body: ConnectBody,
) => Promise<{
  status: number | null;
  project?: { id: string; name: string };
  org?: { id: string; name: string };
}>;

type Named = { id?: unknown; name?: unknown } | undefined;
const named = (v: Named): { id: string; name: string } | undefined =>
  typeof v?.id === "string" && typeof v.name === "string" ? { id: v.id, name: v.name } : undefined;

/** The page's send: the BFF (`/api/auth/connect`), the code and the pick's body. */
function bffSend(code: string): ConnectSend {
  return async (action, body) => {
    try {
      const res = await fetch("/api/auth/connect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code, action, ...body }),
      });
      let project: { id: string; name: string } | undefined;
      let org: { id: string; name: string } | undefined;
      if (action === "approve" && res.ok) {
        const b = (await res.json().catch(() => null)) as { project?: Named; org?: Named } | null;
        project = named(b?.project);
        org = named(b?.org);
      }
      return { status: res.status, project, org };
    } catch {
      return { status: null };
    }
  };
}

const W = CONNECT_COPY;

/** A sentence with two names at weight 500: `before <a> middle <b> after`. */
function Said({ words, a, b }: { words: { before: string; middle: string; after: string }; a: string; b: string }) {
  return (
    <p>
      {words.before}
      <span className="strong">{a}</span>
      {words.middle}
      <span className="strong">{b}</span>
      {words.after}
    </p>
  );
}

/**
 * The connect page's column (job 09, `ConnectColumn.dc.html`), P89-v2.S1's
 * design. One page for `/sikstack:link` and `sikstack design-link`:
 *
 * - *Confirm* (out, ready, connecting, error): the code first, the server error's notice, the question, the
 *   install (the repo folder first, the plugin, when it was installed, and no install id (P97-x6); the Setup email
 *   row only when setup saved one), then what Connect does, then
 *   the action pair. Signed out the pair is Create account and Sign in, links that carry this page as `next`, and
 *   no project is named; signed in it is Don't connect and Connect.
 * - With an address (`view.target`), or a design link: one sentence names the project and its org.
 * - Without one, the pick, right above the action pair: the org (radios, more than one org only), then one bordered
 *   list, New project first (its name field under it, the repo folder's free name, editable; cleared, the default
 *   is sent), then the org's projects, each saying whether a workspace is synced there. Under the list, one
 *   sentence says what Connect does with the pick. Another org resets the pick to a new project.
 * - Connecting: Connect shows `Connecting…` in its own width (`data-busy`), every control is disabled, the column
 *   is `aria-busy`; a second press does nothing, and an answer applies only to the send that started it.
 * - *Outcomes* (waitlisted, connected, declined, already, other, expired, no-access): the title, focused on
 *   arrival, a panel with one sentence and at most one way on. Another account's names the release command of the
 *   code's kind; it and no-access offer the sign-out, back to this code signed out.
 * - *A Library sign-in* (`sikstack library login`): the machine, not a repo, is signed in. Its own title and words
 *   (`LIBRARY_COPY`, naming `sikstack library`), the facts' first row is the Machine, and the pick is the org alone
 *   (radios only when the account is in more than one), never a project. Its outcomes name the org and lead to the
 *   Library; no-access means the account is in no org.
 */
export function ConnectColumn({
  initial,
  pick: initialPick,
  send: sendProp,
}: {
  initial: ConnectView;
  /** The pick the column opens with; a new project by default. */
  pick?: ConnectPick;
  /** The approve and decline; the page passes none (the BFF). */
  send?: ConnectSend;
}) {
  const { waitlisted } = useAuthEmail();
  const orgs = initial.account?.orgs ?? [];
  const [phase, setPhase] = useState<ConnectPhase>(initial.phase);
  const [orgId, setOrgId] = useState<string>(orgs[0]?.id ?? "");
  const org: ConnectOrg | undefined = orgs.find((o) => o.id === orgId) ?? orgs[0];
  const [pick, setPick] = useState<ConnectPick>(() => initialPick ?? firstPick(org));
  const [made, setMade] = useState<{ id: string; name: string } | null>(null);
  const [signedInto, setSignedInto] = useState<{ id: string; name: string } | null>(null);
  const library = initial.kind === "library";
  const L = LIBRARY_COPY;
  const libraryCmd = <span className="cmd-inline">{L.command}</span>;
  const sendRef = useRef(0);
  const titleRef = useRef<HTMLHeadingElement>(null);

  const waitEmail =
    phase === "out" && waitlisted && codeOfNext(waitlisted.next) === initial.code ? waitlisted.email : null;
  const shown: ConnectPhase = waitEmail ? "waitlisted" : phase;
  const confirm = isConfirm(shown);

  useEffect(() => {
    // An outcome replaces the column the focus was in: put it on the title.
    if (!isConfirm(shown)) titleRef.current?.focus();
  }, [shown]);

  const busy = shown === "connecting";
  const picked = pick.kind === "project" ? org?.projects.find((p) => p.id === pick.id) : undefined;
  // The project a Connect lands in: the one the server answered, the address's, the picked one, or the new name.
  const projectName =
    made?.name ??
    (initial.project.name || initial.target?.name || picked?.name || newName(pick, org));
  const projectId = made?.id ?? initial.project.id ?? initial.target?.id ?? null;

  async function send(action: "approve" | "decline") {
    const body = action === "approve" ? approveBody(initial, org, pick) : {};
    return (sendProp ?? bffSend(initial.code))(action, body);
  }

  async function connect() {
    if (phase !== "ready" && phase !== "error") return; // a second press does nothing
    const id = ++sendRef.current;
    setPhase("connecting");
    const answer = await send("approve");
    if (sendRef.current !== id) return;
    if (answer.project) setMade(answer.project);
    if (answer.org) setSignedInto(answer.org);
    setPhase(phaseAfterConnect(answer.status));
  }

  async function decline() {
    if (phase !== "ready" && phase !== "error") return;
    const id = ++sendRef.current;
    const answer = await send("decline");
    if (sendRef.current === id) setPhase(phaseAfterDecline(answer.status));
  }

  async function signOut() {
    try {
      await fetch("/api/auth/logout", { method: "POST" });
    } finally {
      window.location.reload();
    }
  }

  if (confirm) {
    const signedIn = shown !== "out";
    const design = initial.kind === "design";
    const [head, tail] = codeGroups(initial.code);
    const next = encodeURIComponent(connectPath(initial.code));
    const install = initial.install;
    const setup = install?.email ? splitEmail(install.email) : null;
    const me = splitEmail(initial.account?.email ?? "");
    const target = initial.target;
    const picking = signedIn && !target;
    let does: ReactNode = null;
    if (library) {
      does =
        signedIn && org ? (
          <p>
            {L.does.before}
            {libraryCmd}
            {L.does.middle}
            <span className="strong">{org.name}</span>
            {L.does.after}
          </p>
        ) : null;
    } else if (signedIn && target) {
      does = <Said words={design ? W.does.design : W.does.link} a={target.name} b={target.org} />;
    } else if (picking && org) {
      // A design link picks like a link, but its sentence stays the publishing one: it never links the workspace.
      does = design ? (
        <Said words={W.does.design} a={pick.kind === "new" ? newName(pick, org) : (picked?.name ?? "")} b={org.name} />
      ) : pick.kind === "new" ? (
          <Said words={W.does.create} a={newName(pick, org)} b={org.name} />
        ) : (
          <Said words={picked?.synced ? W.does.join : W.does.link} a={picked?.name ?? ""} b={org.name} />
        );
    }
    return (
      <div className="signin-col" aria-busy={busy ? "true" : "false"}>
        <div className="stack gap-5">
          <div className="sk-code">
            <p className="sk-code-label">{W.codeLabel}</p>
            <p className="sk-code-value">
              <span className="sk-code-group">{head}</span>
              <wbr />
              <span className="sk-code-group">{tail}</span>
            </p>
          </div>
          {shown === "error" && (
            <p className="notice notice-danger" role="alert">
              {W.error}
            </p>
          )}
          <div className="stack gap-2">
            <h1>{connectHeading(initial.kind, shown)}</h1>
            {!signedIn ? (
              library ? (
                <p>
                  {L.signedOut.before}
                  {libraryCmd}
                  {L.signedOut.after}
                </p>
              ) : (
                <p>{W.signedOut}</p>
              )
            ) : target ? (
              does
            ) : null}
          </div>
          <div className="panel">
            <dl className="sk-facts">
              <div className="row">
                <dt>{library ? L.machine : W.facts.repo}</dt>
                <dd className="strong">{install?.repo}</dd>
              </div>
              <div className="row">
                <dt>{W.facts.plugin}</dt>
                <dd>{W.facts.pluginValue(install?.version ?? "")}</dd>
              </div>
              <div className="row">
                <dt>{W.facts.setUp}</dt>
                <dd>{install?.setUp}</dd>
              </div>
              {setup ? (
                <div className="row">
                  <dt>{W.facts.setupEmail}</dt>
                  <dd>
                    <span>{setup.local}</span>
                    <wbr />
                    <span>{setup.domain}</span>
                  </dd>
                </div>
              ) : null}
            </dl>
          </div>
          {picking ? (
            <div className="stack gap-4">
              {orgs.length > 1 && (
                <fieldset className="field sk-pick">
                  <legend className="label">{W.org}</legend>
                  {orgs.map((o) => (
                    <label className="check" key={o.id}>
                      <input
                        type="radio"
                        name="connect-org"
                        value={o.id}
                        checked={o.id === org?.id}
                        disabled={busy}
                        onChange={() => {
                          setOrgId(o.id);
                          setPick(firstPick(o));
                        }}
                      />
                      <span>{o.name}</span>
                    </label>
                  ))}
                </fieldset>
              )}
              {library ? null : (
                <fieldset className="field sk-pick">
                  <legend className="label">{W.project}</legend>
                  <div className="sk-pick-list">
                    <div className="sk-pick-option">
                      <label className="check">
                        <input
                          type="radio"
                          name="connect-project"
                          value=""
                          checked={pick.kind === "new"}
                          disabled={busy}
                          onChange={() => setPick(firstPick(org))}
                        />
                        <span className="sk-pick-name">{W.newProject}</span>
                      </label>
                      {pick.kind === "new" ? (
                        <input
                          className="input sk-pick-field"
                          aria-label={W.newProjectName}
                          value={pick.name}
                          placeholder={org?.newName}
                          disabled={busy}
                          spellCheck={false}
                          autoComplete="off"
                          onChange={(e) => setPick({ kind: "new", name: e.target.value })}
                        />
                      ) : null}
                    </div>
                    {org?.projects.map((p) => (
                      <div className="sk-pick-option" key={p.id}>
                        <label className="check">
                          <input
                            type="radio"
                            name="connect-project"
                            value={p.id}
                            checked={pick.kind === "project" && pick.id === p.id}
                            disabled={busy}
                            onChange={() => setPick({ kind: "project", id: p.id })}
                          />
                          <span className="sk-pick-name">{p.name}</span>
                          <span className="meta sk-pick-meta">{p.synced ? W.synced : W.notSynced}</span>
                        </label>
                      </div>
                    ))}
                  </div>
                </fieldset>
              )}
              {does}
            </div>
          ) : null}
          {signedIn ? (
            <div className="stack gap-1">
              <div className="sk-actions">
                <button type="button" className={buttonClass()} disabled={busy} onClick={decline}>
                  {W.decline}
                </button>
                <button
                  type="button"
                  className={buttonClass("primary")}
                  data-busy={busy ? "true" : "false"}
                  disabled={busy}
                  onClick={connect}
                >
                  <Swap labels={[W.connect, W.connecting]} />
                </button>
              </div>
              <p className="signin-wait-text">
                <span className="dim">{W.signedInAs}</span>{" "}
                <span className="connect-addr strong">
                  <span>{me.local}</span>
                  <wbr />
                  <span>{me.domain}</span>
                </span>{" "}
                <button type="button" className="link link-row" disabled={busy} onClick={signOut}>
                  {W.useAnotherAccount}
                </button>
              </p>
            </div>
          ) : (
            <div className="sk-actions">
              <Link href={`/signup?next=${next}`} className={buttonClass()}>
                {W.createAccount}
              </Link>
              <Link href={`/login?next=${next}`} className={buttonClass("primary")}>
                {W.signIn}
              </Link>
            </div>
          )}
        </div>
      </div>
    );
  }

  const title = connectHeading(initial.kind, shown);
  const words = W.outcomes;
  const command = <span className="cmd-inline">{library ? L.login : W.command}</span>;
  // The org a Library sign-in signed in to: the server's answer to Connect, or the read's (already).
  const signedOrg = signedInto ?? initial.org ?? null;
  const signOutLink = (
    <p className="cluster gap-1">
      <button type="button" className="link link-row" onClick={signOut}>
        {W.signOut}
      </button>
    </p>
  );
  let sentence: ReactNode = null;
  let wayOn: ReactNode = null;
  if (shown === "waitlisted") {
    const mail = splitEmail(waitEmail ?? initial.account?.email ?? "");
    sentence = (
      <p className="block-text signin-wait-text">
        {words.waitlisted.before}
        <span className="connect-addr">
          <span>{mail.local}</span>
          <wbr />
          <span>{mail.domain}</span>
        </span>
        {words.waitlisted.middle}
        {command}
        {words.waitlisted.after}
      </p>
    );
  } else if (library && (shown === "connected" || shown === "already")) {
    const said = shown === "already" ? L.already : L.connected;
    sentence = (
      <p className="block-text">
        {libraryCmd}
        {said.before}
        <span className="strong">{signedOrg?.name ?? ""}</span>
        {said.after}
      </p>
    );
    wayOn = (
      <p className="cluster gap-1">
        <a className="link link-row" href={LIBRARY_HREF}>
          {L.openLibrary}
        </a>
      </p>
    );
  } else if (library && shown === "declined") {
    sentence = (
      <p className="block-text">
        {L.declined.before}
        {libraryCmd}
        {L.declined.after}
      </p>
    );
  } else if (library && shown === "no-access") {
    sentence = (
      <p className="block-text">
        {L.noAccess.before}
        <span className="cmd-inline">{L.pasteKey}</span>
        {L.noAccess.after}
      </p>
    );
    wayOn = (
      <p className="cluster gap-1">
        <button type="button" className="link link-row" onClick={signOut}>
          {W.useAnotherAccount}
        </button>
      </p>
    );
  } else if (shown === "connected" || shown === "already") {
    sentence = (
      <p className="block-text">
        {shown === "already"
          ? words.already(projectName)
          : initial.kind === "design"
            ? words.connectedDesign(projectName)
            : words.connected(projectName)}
      </p>
    );
    if (projectId) {
      wayOn = (
        <p className="cluster gap-1">
          <a className="link link-row" href={projectHref(projectId)}>
            {W.openProject(projectName)}
          </a>
        </p>
      );
    }
  } else if (shown === "declined") {
    sentence = <p className="block-text">{words.declined}</p>;
  } else if (shown === "other") {
    sentence = (
      <p className="block-text">
        {words.other.before}
        <span className="cmd-inline">{W.releaseCommand[initial.kind]}</span>
        {words.other.after}
      </p>
    );
    wayOn = signOutLink;
  } else if (shown === "no-access") {
    sentence = (
      <p className="block-text">
        {words.noAccess.before}
        {command}
        {words.noAccess.after}
      </p>
    );
    wayOn = (
      <p className="cluster gap-1">
        <button type="button" className="link link-row" onClick={signOut}>
          {W.useAnotherAccount}
        </button>
      </p>
    );
  } else {
    sentence = (
      <p className="block-text">
        {words.expired.before}
        {command}
        {words.expired.after}
      </p>
    );
  }
  return (
    <div className="signin-col">
      <div className="stack gap-4">
        <h1 ref={titleRef} tabIndex={-1}>
          {title}
        </h1>
        <div className="stack gap-1">
          <div className="panel">
            <div className="panel-body block">{sentence}</div>
          </div>
          {wayOn}
        </div>
      </div>
    </div>
  );
}
