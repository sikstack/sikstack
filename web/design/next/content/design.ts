/**
 * The Design service's words (P77, next version for P170-v1): the project's list of design rounds, a build's viewer
 * with version switching and per-version change cues, and the review frame. A viewer only: no comment, pick,
 * sign-off, edit, delete or publish on the web (publishing and deleting are the CLI's).
 */
export const DESIGN = {
  title: "Design",
  /** The list's count line, at the head's end (grouped version chains). */
  count: (n: number) => (n === 1 ? "1 round" : `${n.toLocaleString("en-US")} rounds`),
  columns: {
    round: "Round",
    build: "Build",
    version: "Version",
    branch: "Branch",
    recording: "Recording",
    size: "Size",
    share: "Sharing",
    published: "Published",
  },
  /** The recording a build was made from: the sample, or a real project's (`design/data/local/`), private. */
  sample: "Sample data",
  private: "Private",
  /** A build made from a tree with uncommitted changes. */
  dirty: "Uncommitted changes",
  clean: "Clean",
  shared: "Shared",
  notShared: "Not shared",
  /**
   * No builds yet: where they come from, and how one starts (P97-x6, T4.3): a phase's design stop publishes each build
   * here; a user starts one by asking sik-mode for a change to a page's look, never by the engine's own verb.
   */
  none: {
    before: "No design builds yet. A phase’s design stop publishes them here: ask ",
    command: "/sikstack:sik-mode",
    after: " in the linked repo for a change to how a page looks.",
  },
  /** A build's fallback name when untitled: its commit, short; the id's head when the build has no commit. */
  buildTitle: (short: string) => `Build ${short}`,
  back: "Design",
  facts: {
    commit: "Commit",
    branch: "Branch",
    tree: "Tree",
    recording: "Recording",
    size: "Size",
    published: "Published",
  },
  files: (n: number) => (n === 1 ? "1 file" : `${n.toLocaleString("en-US")} files`),
  /** Version chain labels shared by the Design list and Build viewer. */
  version: {
    short: (n: number) => `v${n}`,
    countLabel: (n: number, total: number) =>
      total > 1 ? `Version ${n} of ${total}, newest` : "Version 1 of 1",
    position: (at: number, of: number) => `Version ${at} / ${of}`,
    openLabel: (at: number, of: number) => `Versions: version ${at} of ${of}`,
    title: "Versions",
    name: (n: number) => `Version ${n}`,
    newest: "Newest",
    earlier: "Earlier",
    /** The version signed off. */
    signed: "Signed",
    earlierNotice: (at: number, of: number) => `Version ${at} of ${of}`,
    earlierRest: "An earlier version.",
    openNewest: (n: number) => `Open version ${n}`,
    notes: (n: number) => (n === 0 ? "No notes" : n === 1 ? "1 note" : `${n} notes`),
    changedSummary: (pages: number, states: number) => {
      const p = pages === 1 ? "1 page" : `${pages} pages`;
      if (states <= 0) return `${p} changed`;
      const s = states === 1 ? "1 state" : `${states} states`;
      return `${p}, ${s} changed`;
    },
  },
  share: {
    label: "Share link",
    off: "Off",
    turnOn: "Turn on",
    turnOff: "Turn off",
    turningOn: "Turning on",
    turningOff: "Turning off",
    copyLabel: "Copy share link",
    /** A private build: the one line, in place of the control (also when the API answers its 409). */
    refused: (file: string) => `Made from a private recording (${file}), so it cannot be shared.`,
    /** Any other failed change: one line under the control, which stays. */
    failed: "Could not change the share link. Try again.",
    /** While sharing is on, each page row copies the share link that lands on that page. */
    copyPage: "Copy link",
    copyPageLabel: (page: string) => `Copy share link to ${page}`,
  },
  options: {
    title: "Options",
    count: (n: number) => `${n} directions`,
  },
  pages: {
    title: "Pages",
    /** A build published with a round (`design-publish --page`): its list holds only the pages the round made. */
    round: "This round",
    count: (n: number) => (n === 1 ? "1 page" : `${n} pages`),
    /** Count line with changed pages count on v2+. */
    countChanged: (total: number, changed: number, v: number | null) => {
      const base = total === 1 ? "1 page" : `${total} pages`;
      return v !== null ? `${base} · ${changed} changed in v${v}` : `${base} · ${changed} changed`;
    },
    changedIn: (v: number | null) => (v !== null ? `Changed in v${v}` : "Changed in this version"),
    changedStates: "Changed states",
    unchanged: "Unchanged",
    changedBadge: "Changed",
    /** A round that made only the options page: in place of its count, over no page list. */
    optionsOnly: "The options above",
    statesLabel: (page: string) => `States of ${page}`,
  },
  /** From version 2: what the version changed, alone, or everything; each word is followed by its count of states. */
  shown: { label: "Show", changed: "Changed", all: "All" },
  /** A page's or a direction's name, its link: it opens the build on its own host, in a new tab. */
  opensLabel: (name: string) => `${name}, opens in a new tab`,
  gone: {
    title: "Build not found",
    text: (project: string) => `This build was deleted, or it isn’t part of ${project}.`,
  },
  /**
   * The design review frame's words (P121, next version for P170-v1): the bar around one page of a build on the
   * design host (`/_review/`), its round title, pages sheet with per-version changes, states dropdown with
   * changed vs unchanged tiers, versions, earlier-version strip, away notice, and Feedback.
   */
  review: {
    pages: {
      round: "This round",
      all: "Pages",
      count: (n: number) => (n === 1 ? "1 page" : `${n} pages`),
      countChanged: (total: number, changed: number, v: number | null) => {
        const base = total === 1 ? "1 page" : `${total} pages`;
        return v !== null ? `${base} · ${changed} changed in v${v}` : `${base} · ${changed} changed`;
      },
      changedIn: (v: number | null) => (v !== null ? `Changed in v${v}` : "Changed in this version"),
      unchanged: "Unchanged",
      changed: "Changed",
      changedStates: (n: number) => `${n} changed`,
      states: (n: number) => (n === 1 ? "1 state" : `${n} states`),
      position: (at: number, of: number) => `${at} / ${of}`,
      openLabel: (page: string, at: number, of: number) => `Pages: ${page}, ${at} of ${of}`,
      close: "Close",
    },
    states: {
      title: "States",
      titleUnchanged: (v: number | null) => (v !== null ? `States · Unchanged in v${v}` : "States · Unchanged"),
      previous: "Previous state",
      next: "Next state",
      previousChange: "Previous change",
      nextChange: "Next change",
      group: (page: string) => `States of ${page}`,
      openLabel: (page: string, state: string, at: number, of: number) =>
        `States of ${page}: ${state}, ${at} of ${of}`,
      openLabelChanged: (page: string, state: string, at: number, of: number, v: number | null) =>
        v !== null
          ? `States of ${page}: ${state}, changed in version ${v}, ${at} of ${of}`
          : `States of ${page}: ${state}, changed, ${at} of ${of}`,
      /** Showing what changed alone: the place is among every page's changes, never this page's states. */
      openLabelChange: (page: string, state: string, at: number, of: number) =>
        `States of ${page}: ${state}, change ${at} of ${of}`,
      position: (at: number, of: number) => `${at} / ${of}`,
      now: (state: string, at: number, of: number) => `${state}: state ${at} of ${of}`,
      nowChanged: (state: string, at: number, of: number, v: number | null) =>
        v !== null
          ? `${state}: changed in version ${v}, state ${at} of ${of}`
          : `${state}: changed, state ${at} of ${of}`,
      /** Showing what changed alone, the steps go from page to page: the place names its page too. */
      nowChange: (page: string, state: string | null, at: number, of: number) =>
        `${state === null ? page : `${page}, ${state}`}: change ${at} of ${of}`,
      changedIn: (v: number | null) => (v !== null ? `Changed in v${v}` : "Changed in this version"),
      changedCue: "Changed",
      unchangedRound: "Unchanged in this round",
      unchanged: "Unchanged",
      // A round that names a page's states: the menu's sections, and the words for a state outside the round.
      round: "This round",
      rest: "Not in this round",
      openLabelRest: (page: string, state: string) => `States of ${page}: ${state}, not in this round`,
      nowRest: (state: string) => `${state}: not in this round`,
    },
    bar: { hide: "Hide", show: "Show the bar" },
    /** The width the framed page is laid out at. */
    devices: {
      label: "Page width",
      desktop: "Desktop, the whole window",
      tablet: "Tablet, 768 px",
      phone: "Phone, 375 px",
    },
    versions: {
      title: "Versions",
      word: "Version",
      short: "v",
      position: (at: number, of: number) => `${at} / ${of}`,
      openLabel: (at: number, of: number) => `Versions: version ${at} of ${of}`,
      name: (n: number) => `Version ${n}`,
      newest: "Newest",
      earlier: "Earlier",
      signed: "Signed",
      earlierLine: (at: number, of: number) => `Version ${at} of ${of}`,
      earlierRest: "Earlier",
      notes: (n: number) => (n === 0 ? "No notes" : n === 1 ? "1 note" : `${n} notes`),
      changedSummary: (pages: number, states: number) => {
        const p = pages === 1 ? "1 page" : `${pages} pages`;
        if (states <= 0) return `${p} changed`;
        const s = states === 1 ? "1 state" : `${states} states`;
        return `${p}, ${s} changed`;
      },
      none: "No notes on this version.",
      closed: (n: number) => `Version ${n} takes no new notes.`,
      openNewest: (n: number) => `Open version ${n}`,
      showLabel: (at: number, of: number) => `Show the bar: version ${at} of ${of}, an earlier one`,
    },
    away: {
      lacks: "Not in this design",
      round: "Not in this round",
      out: "Outside the design",
      dismiss: "Dismiss",
    },
    frameTitle: (page: string) => `${page}, the design`,
    /** The frame's read failed (not refused: a refusal reloads to the host's own page). */
    unavailable: "This design build could not be opened. Reload the page to try again.",
    feedback: {
      title: "Feedback",
      count: (n: number) => (n === 1 ? "1 note" : `${n} notes`),
      close: "Close",
      notShared: "Not shared",
      notes: "Notes",
      write: "Write",
      views: "Feedback, notes or write",
      guest: "Guest",
      you: "You",
      none: "No notes yet. Add a pin to what you mean, then write.",
      name: "Your name",
      note: "Note",
      as: (name: string) => `as ${name}`,
      pin: "Add a pin",
      pinning: "Pick what you mean.",
      cancel: "Cancel",
      send: "Send",
      sending: "Sending",
      sent: "Sent",
      sentRest: "read at the next design stop",
      remove: "Remove",
      removeLabel: (name: string) => `Remove the note by ${name}`,
      removeAsk: "Remove this note?",
      keep: "Keep",
      /** A write the host refused without a line of its own, or a network failure. */
      failed: "Not sent. Try again.",
      removeFailed: "The note could not be removed. Try again.",
      pinLabel: (n: number) => `Pin ${n}`,
      pinElsewhere: (n: number, page: string, state: string | null) =>
        state ? `Pin ${n}, on ${page}, ${state}` : `Pin ${n}, on ${page}`,
    },
  },
} as const;
