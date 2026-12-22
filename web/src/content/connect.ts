// ── sikstack's connect page (job 09 *Install and connect*, round 01; P76) ─────────
// The words of `/connect?code=…`, read by `src/app/(auth)/connect/`. P89-v2.S1's design:
// one page for `/sikstack:link` (`sikstack link` in a terminal),
// `sikstack design-link` and `sikstack library login` (its words are `LIBRARY_COPY`). A link connects this repo to a project, picked here when the command named none; the
// old sign-in command is gone (it folds into link). Every other word is production's signed board's
// (`ConnectColumn.dc.html`, `SignInCode.dc.html`, `InstallFacts.dc.html`; frame.md F500–F505 and F533).
// "sikstack" is lower case; "on the web" is what a connection gives.

/** The connect page's outcome titles (F533); the confirm's title is `CONNECT_COPY.title`. */
export const CONNECT_TITLES = {
  waitlisted: "Still on the waitlist",
  connected: "Connected",
  declined: "Not connected",
  already: "Already connected",
  other: "Connected to another account",
  expired: "This code no longer works",
  "no-access": "Project not found",
} as const;

/** A Library sign-in's outcome titles where they differ from a link's: it signs a machine in, it links no repo. */
export const LIBRARY_TITLES = {
  connected: "Signed in",
  declined: "Not signed in",
  already: "Already signed in",
  "no-access": "No org to sign in to",
} as const;

/**
 * The words of a Library sign-in (`sikstack library login`, the `library` kind): the machine, not a repo, is signed in
 * to one org's Library, with an org key the account makes. The pick lists every org the account is in (a member's
 * key reaches what the member reaches, and lives while the member stays in the org) and never a project. The
 * command is named in the mono face (`.cmd-inline`).
 */
export const LIBRARY_COPY = {
  title: "Sign this machine in to the Library?",
  /** The command the sign-in is for, named in each sentence. */
  command: "sikstack library",
  /** The command to run again (expired, waitlisted). */
  login: "sikstack library login",
  /** Signed out: "Sign in to let <command> on this machine save to and search your Library." */
  signedOut: { before: "Sign in to let ", after: " on this machine save to and search your Library." },
  /** "Connecting lets <command> on this machine save to and search the Library of <org>." */
  does: { before: "Connecting lets ", middle: " on this machine save to and search the Library of ", after: "." },
  /** The facts' first row: the machine's name, as the command sent it. */
  machine: "Machine",
  /** "<command> on this machine is signed in to <org>. The command finishes the sign-in." */
  connected: { before: " on this machine is signed in to ", after: ". The command finishes the sign-in." },
  /** "<command> on this machine is already signed in to <org>." */
  already: { before: " on this machine is already signed in to ", after: "." },
  declined: { before: "Nothing changed. ", after: " on this machine stays signed out." },
  /** The account is in no org (every account keeps one, so this is a race with a leave or a delete). */
  noAccess: {
    before: "This account is in no org, so there is no Library to sign this machine in to. Use another account, or ask an org’s owner for a key and run ",
    after: " on the machine.",
  },
  pasteKey: "sikstack library login --paste-key",
  openLibrary: "Open the Library on the web",
} as const;

/**
 * The heading a connect page shows, by its code's kind and phase; the tab title is the same words. The confirm's
 * phases (`out`, `ready`, `connecting`, `error`) ask the kind's question; an outcome is its title (a Library
 * sign-in's own where it differs). An expired or unknown code names no kind.
 */
export function connectHeading(kind: "link" | "design" | "library", phase: string): string {
  if (phase === "out" || phase === "ready" || phase === "connecting" || phase === "error") {
    return kind === "library" ? LIBRARY_COPY.title : kind === "design" ? CONNECT_COPY.designTitle : CONNECT_COPY.title;
  }
  if (kind === "library" && phase in LIBRARY_TITLES) return LIBRARY_TITLES[phase as keyof typeof LIBRARY_TITLES];
  return CONNECT_TITLES[phase as keyof typeof CONNECT_TITLES] ?? CONNECT_TITLES.expired;
}

export const CONNECT_COPY = {
  /** The tab title when the code's read was refused (the per-address limit, the API down): it names no kind. */
  pageTitle: "Connect",
  /** The code's line: the command shows it, in Claude Code or a terminal. */
  codeLabel: "Check that the command shows this code",
  title: "Connect this repo?",
  /** A design link's title: it connects publishing, not the workspace. */
  designTitle: "Publish designs from this repo?",
  /** Signed out: never names the project, even when the address did. */
  signedOut: "Sign in to connect this repo and see its work on the web.",
  /**
   * What Connect does, each name at weight 500 (`.strong`): the address's project, the picked one, a picked one
   * a workspace has synced to, or a new one (the free name the field holds), in the org named.
   */
  does: {
    link: { before: "Connecting links this repo to ", middle: " in ", after: ", and its work shows there on the web." },
    join: { before: "Connecting links this repo to ", middle: " in ", after: ", and it picks up the workspace synced there." },
    create: { before: "Connecting creates the project ", middle: " in ", after: ", and this repo’s work shows there on the web." },
    design: {
      before: "Connecting lets this repo publish design builds to ",
      middle: " in ",
      after: ". Its workspace stays on this machine.",
    },
  },
  error: "Could not connect this repo. Try again.",
  /**
   * The install's facts (P97-x6, T4.1): no opaque install id row; the date the install first reached sikstack.com
   * reads as when it was installed.
   */
  facts: {
    repo: "Repo",
    plugin: "Plugin",
    pluginValue: (version: string) => `sikstack ${version}`,
    setUp: "Installed",
    /** Only on a machine whose setup saved an email (link needs no setup). */
    setupEmail: "Setup email",
  },
  /** Signed in: the account a Connect uses, right under the action pair, and the way to switch. */
  signedInAs: "Signed in as",
  useAnotherAccount: "Use another account",
  org: "Org",
  /** The project pick (no address): New project first, then the org's projects by name. */
  project: "Project",
  newProject: "New project",
  newProjectName: "New project’s name",
  synced: "Workspace synced",
  notSynced: "No workspace",
  createAccount: "Create account",
  signIn: "Sign in",
  decline: "Don’t connect",
  connect: "Connect",
  connecting: "Connecting…",
  signOut: "Sign out",
  /** Connected and Already connected: the way on, to the project's Workspace. */
  openProject: (project: string) => `Open ${project} on the web`,
  /** The link command, named in a sentence (`.cmd-inline`). */
  command: "/sikstack:link",
  /** The command that frees an install from the account it is connected to (`.cmd-inline`), by the code's kind. */
  releaseCommand: {
    link: "/sikstack:link release",
    design: "sikstack design-link --release",
    library: "sikstack library login --release",
  },
  outcomes: {
    waitlisted: {
      /** "Your account is still on the waitlist. We will email <address> when sikstack opens. Then run <command> again." */
      before: "Your account is still on the waitlist. We will email ",
      middle: " when sikstack opens. Then run ",
      after: " again.",
    },
    connected: (project: string) => `The command finishes the link and uploads this repo’s earlier work to ${project}.`,
    /** A design link connected: publishing only. */
    connectedDesign: (project: string) => `This repo publishes its design builds to ${project} now.`,
    declined: "Nothing changed. This repo keeps working on this machine as before.",
    already: (project: string) => `This repo is already connected to ${project}. Its work shows there on the web.`,
    /** "This install is connected to another account. To connect it to this one, run <release command> on the install’s machine, then Connect the new code." */
    other: {
      before: "This install is connected to another account. To connect it to this one, run ",
      after: " on the install’s machine, then Connect the new code.",
    },
    /** "Run <command> again." */
    expired: { before: "Run ", after: " again." },
    /** The address's project is unknown or another account's: one sentence for both, naming nothing. */
    noAccess: {
      before: "This account has no project at this address. Use the account that has it, or run ",
      after: " without an address to pick a project.",
    },
  },
} as const;
