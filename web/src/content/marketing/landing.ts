// The public landing at `/`: every word and link it shows (job 06, round 01-landing, signed; its
// `## Build` and the ledger F250 to F264). The page (src/sikstack/landing/) holds no copy of its own.
//
// Applied, this file is `src/content/marketing/landing.ts`. P83-8k.S1's design (the landing offers only the Claude
// Code plugin): `connect` is the plugin's sign-in in place of the CLI install, the two variables and the org key;
// `how.label`, `how.agent.line` and `feedback.text` no longer name Codex, REST or MCP. Every other word is production's.
//
// - The picture's data was the frame's fixture F13 (P97-x6: a made-up project, storefront, in place of platform's phases, documents, feedback and
//   counts; times as of its "now", Nov 15, 2026, 10:00), and the landing's made-up items F261.
// - The record's GitHub placeholder is operator decision D5: the install's plugin link and the footer's GitHub.
// - `how` (the diagram's section) is job 08, round 01-landing-diagram-feedback, signed: its `## Build`
//   3a and 3b, verbatim, less the Workspace's Coming mark (job 09).
// - `install` (the install section, between the Workspace and the Library) is job 09, round
//   01-install-and-connect, signed: its `## Build` *The landing's block (S5)*; the commands are the fixture's
//   `SKX.commands`, literal. Job 09 also drops the Workspace's Coming mark everywhere it showed.
// - P89-v2.S1's design : `connect` is gone;
//   its sign-in is the install's fourth step, `/sikstack:link`, and the parts' fourth link goes to the install.
// - Not said here (F262): a price, tiers, the retrieval API, figures, logos, quotes.
// - P97-x6 (one story: plugin first, link optional): the hero's first action is the install; the steps end on
//   `/sikstack:sik-mode` and `/sikstack:link` follows, optional; the install says what it needs and what it costs
//   (the user's own Claude plan, no plan named; sikstack.com sells nothing and lets people in through the
//   waitlist); the Library names its one prerequisite; the
//   pictures hold no internal phase ids or names.

// sikstack's source: the marketplace installs read it, and issues and pull requests go there.
const REPO = "https://github.com/sikstack/sikstack";

export const LANDING_LINKS = {
  signIn: "/login",
  createAccount: "/signup",
  /** The hero's first action (P97-x6): the install steps, on this page. */
  install: "#install",
  /** A signed-in visitor's way on (P78, F8): the header and the hero lead here instead of sign-in. */
  dashboard: "/dashboard",
} as const;

/**
 * The three parts, in the app's rail order, then Install (F250; P89-v2.S1: the Connect section is gone into the
 * install steps, so its link goes to them): the header's and footer's links. Their words are the copy's `parts`.
 */
export const LANDING_PARTS = [
  "workspace",
  "library",
  "feedback",
  "install",
] as const;

export type LandingStatus = "idle" | "live" | "active" | "done";

/**
 * The type every language's copy has (P97-x6): `LANDING`'s own shape with its words any string. Every key stays,
 * every list keeps its length and each item its keys (the install's second step alone has a `note`), a status stays
 * a `LandingStatus` and a flag a boolean.
 */
type Words<T> = T extends string
  ? T extends LandingStatus
    ? LandingStatus
    : string
  : T extends boolean
    ? boolean
    : { readonly [K in keyof T]: Words<T[K]> };

export const LANDING = {
  /** The page's language: its `UiRoot`'s `lang`; the document's is `@/sikstack/seo/lang`'s. */
  lang: "en",
  /** The other language's landing (P97-x6, decision D2): the header's one switch, named in its own language. */
  language: { label: "한국어", lang: "ko", href: "/ko" },
  meta: {
    title: "sikstack — One place for your project’s work with its coding agents",
    /** P87: what sikstack is, plainly, for search results (`SITE.description`'s line); the hero's words stay. */
    description:
      "sikstack is a Claude Code plugin and web app: what your coding agents plan and run, what they write for you to read, and your users’ feedback.",
    siteName: "sikstack",
  },
  wordmark: "sikstack",
  /** The mark: the wordmark's first three letters, the icon's; the dot of its i is in the accent. */
  mark: "sik",
  /** The parts' words, by `LANDING_PARTS` id. */
  parts: {
    workspace: "Workspace",
    library: "Library",
    feedback: "Feedback",
    install: "Install",
  },
  header: {
    nav: "Landing",
    signIn: "Sign in",
    createAccount: "Create account",
    /** Signed in (P78, F8): in place of Sign in and Create account. */
    dashboard: "Dashboard",
    menu: "Menu",
    skip: "Skip to content",
  },
  hero: {
    title: "One place for your project’s work with its coding agents.",
    lede: "What your agents plan and run, what they write for you to read, and what your users said about it.",
    /** The first action (P97-x6): the plugin comes first; an account only to see the work on the web. */
    install: "Install the plugin",
    createAccount: "Create account",
    signIn: "Sign in",
    /** Signed in (P78, F8): in place of Create account and Sign in. */
    dashboard: "Open dashboard",
  },
  /** The hero's picture: a made-up project's overview (F13's shape), static. */
  picture: {
    label:
      "A project in sikstack, storefront: its phases in the Workspace, its documents in the Library, and what its users said in Feedback.",
    org: "Acme",
    project: "storefront",
    visibility: "Private",
    workspace: {
      title: "Workspace",
      meta: "12 on the agenda",
      phases: [
        {
          name: "Fit the top bar on phones",
          word: "In progress",
          status: "live",
          count: "1/4",
        },
        {
          name: "Search by paragraph",
          word: "Planned",
          status: "idle",
          count: "0/3",
        },
        {
          name: "Export highlights to Markdown",
          word: "In review",
          status: "active",
          count: "5/5",
        },
      ],
    },
    library: {
      title: "Library",
      meta: "132 documents",
      docs: [
        {
          title: "How capture deduplicates feedback",
          lang: "en",
          length: "6 min",
        },
        { title: "검색 색인을 다시 만드는 순서", lang: "ko", length: "4 min" },
        { title: "The storefront handbook", lang: "en", length: "14 chapters" },
      ],
    },
    feedback: {
      title: "Feedback",
      meta: "23 this month",
      messages: [
        {
          rating: "3/5",
          text: "Search finds the page but not the paragraph I was after.",
          when: "2h ago",
        },
        {
          rating: "2/5",
          text: "On my phone the top bar runs off the screen.",
          when: "3d ago",
        },
        {
          rating: "4/5",
          text: "Let me export my highlights to Markdown.",
          when: "6d ago",
        },
      ],
    },
  },
  /** The diagram's section, second on the page (job 08): how the parts fit together. */
  how: {
    title: "How the parts fit together",
    text: "Feedback becomes work in the Workspace; finished work becomes documents in the Library.",
    label:
      "How the parts of sikstack fit together. Feedback is what your users said; a piece of it becomes an agenda item in the Workspace. Your coding agent, Claude Code with the sikstack plugin, works the agenda, and the Workspace syncs from the agent’s workspace. The agent writes what it made to the Library, as books and documents for you to read.",
    feedback: { name: "Feedback", line: "What your users said" },
    toWorkspace: "A piece becomes an agenda item",
    workspace: { name: "Workspace", line: "The agenda and its phases" },
    toAgent: "Works the agenda",
    agent: {
      name: "Your coding agent",
      line: "Claude Code, with the sikstack plugin",
    },
    toLibrary: "Writes what it made",
    library: { name: "Library", line: "Books and documents" },
  },
  workspace: {
    title: "Workspace",
    text: "What your agents plan and run: an agenda of things to deal with, the phases each one becomes, their slices and verdicts, and the project’s docs. It syncs from your agents’ workspace.",
    picture: {
      label:
        "The agenda of the project storefront: one item is now a phase, in progress; one is open; one is solved.",
      title: "Agenda",
      meta: "12 items",
      fromFeedback: "From feedback",
      items: [
        {
          title: "On my phone the top bar runs off the screen",
          fromFeedback: true,
          word: "In progress",
          status: "live",
        },
        {
          title: "Search finds the page, not the paragraph",
          fromFeedback: true,
          word: "Open",
          status: "idle",
        },
        {
          title: "Retire the old docs site",
          fromFeedback: false,
          word: "Solved",
          status: "done",
        },
      ],
    },
  },
  /**
   * The install section (job 09): the plugin's commands, then how work starts. P89-v2.S1: setup no longer asks for
   * an email. P97-x6: the fourth step is `/sikstack:sik-mode`; linking the repo (`/sikstack:link`) comes after it,
   * optional, for the web; what it needs and what it costs sit under the title.
   */
  install: {
    title: "Install sikstack in Claude Code",
    noAccount:
      "No account needed: your work stays on your machine until you link a repo.",
    needs: [
      "Needs Claude Code, signed in, ",
      { code: "git" },
      ", and ",
      { code: "python3" },
      " 3.8 or later.",
    ],
    /** Decision D9: the user's own Claude plan; sikstack.com sells nothing and is invite-only, through the waitlist. */
    costs:
      "It runs on your own Claude plan, and a phase runs several agents. sikstack.com is open to a few people for now, through the waitlist.",
    repo: { label: "The plugin on GitHub", href: REPO },
    steps: [
      {
        n: "1",
        title: "Add the marketplace",
        command: "/plugin marketplace add sikstack/sikstack",
        what: "Marketplace command",
      },
      {
        n: "2",
        title: "Install the plugin",
        command: "/plugin install sikstack@sikstack",
        what: "Plugin install command",
        /** Decision D12 (T4.2): Claude Code's "1 userConfig option not yet set" after the install, said optional. */
        note: "An option “not yet set” is the optional email: skip it.",
      },
      {
        n: "3",
        title: "Set up, once per machine",
        command: "/sikstack:setup",
        what: "Setup command",
      },
      {
        n: "4",
        title: "Start in a repo",
        command: "/sikstack:sik-mode",
        what: "sik-mode command",
      },
    ],
    /** After the steps, unnumbered: optional, and the only step that needs an account. */
    link: {
      title: "Optional: see it on the web",
      command: "/sikstack:link",
      what: "Link command",
      needs: "Needs an account.",
    },
    /** An install from the old marketplace (before 0.25.0), which will stop getting releases: the four steps, in a terminal. */
    move: {
      title: "Moving from the old marketplace",
      text: "Installed before 0.25.0? Move it once in a terminal, then restart Claude Code. Your sign-in stays.",
      command: "claude plugin uninstall sikstack@sikstack --keep-data\nclaude plugin marketplace remove sikstack\nclaude plugin marketplace add sikstack/sikstack\nclaude plugin install sikstack@sikstack",
      what: "Move commands",
    },
  },
  library: {
    title: "Library",
    text: "What your agents wrote for you to read: books and documents, grounded in the code.",
    facts: [
      "Read it like a book, listen to it, or review it with a quiz.",
      "Search across English and Korean.",
      "Make a project’s documents public, in your org’s public library.",
    ],
    /** Its one prerequisite (P97-x6, T2.12): since plugin 0.18.0, a sign-in through the connect page. */
    login: [
      "To save to it from Claude Code: an account, and ",
      { code: "sikstack library login" },
      " once per machine, by an org owner. A member pastes a key an owner made.",
    ],
    assistant:
      "Ask about a passage: the assistant answers from the document, the repository and the web.",
    coming: "Coming",
    picture: {
      label:
        "A document of storefront open in the reader, with a highlight and a note.",
      title: "How capture deduplicates feedback",
      project: "storefront",
      length: "6 min",
      date: "Nov 14",
      tools: ["A−", "A+", "Listen"],
      before:
        "Capture keeps the first copy of a message and counts the rest. Two messages are one when they ",
      mark: "come from the same key and carry the same text",
      after: ", within ten minutes of each other.",
      noteLabel: "Your note",
      note: "Ten minutes covers the widget’s retries.",
    },
  },
  feedback: {
    title: "Feedback",
    text: "What your users said, captured from your product with a Capture only key. Search it, read it, and send a piece to the Workspace: it becomes an agenda item.",
    picture: {
      label:
        "A piece of feedback on storefront, rated 2 of 5, sent to the Workspace, where it is on the agenda.",
      rated: "Rated 2/5",
      when: "3d ago",
      text: "On my phone the top bar runs off the screen.",
      onAgenda: "On the agenda",
      sent: "Sent Nov 13",
    },
  },
  /** The open-source section, last before the footer: the licence, the repo, the ways to contribute. */
  openSource: {
    title: "Open source",
    text: "sikstack is MIT licensed. Its code is on GitHub.",
    repo: { label: "sikstack on GitHub", href: REPO },
    contribute: {
      title: "Contribute",
      /** After the feedback control's own trigger, which is there only where the server holds its key. */
      links: [
        { label: "Open an issue", href: `${REPO}/issues` },
        { label: "Open a pull request", href: `${REPO}/pulls` },
        {
          label: "Read CONTRIBUTING.md",
          href: `${REPO}/blob/main/CONTRIBUTING.md`,
        },
      ],
    },
  },
  footer: {
    nav: "Footer",
    github: { label: "GitHub", href: REPO },
  },
} as const;

/** One language's landing copy, `LANDING`'s type (`Words`). The Korean one is `LANDING_KO` (`./landing-ko`). */
export type LandingCopy = Words<typeof LANDING>;
