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
    /** The version the design was signed off at. */
    signed: "Signed",
    earlier: "Earlier",
    earlierNotice: (at: number, of: number) => `Version ${at} of ${of}`,
    earlierRest: (signed: boolean) => (signed ? "An earlier version, signed." : "An earlier version."),
    openNewest: (n: number) => `Open version ${n}`,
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
    /** A page's mark beside a path: how many of its states the version changed. */
    changedMark: (n: number) => (n > 0 ? `${n} changed` : "Changed"),
  },
  /** The short line a version is walked by (its path; without one, what it changed) or everything; each word is
   * followed by its count of screens. */
  shown: { label: "Show", path: "Path", changed: "Changed", all: "All" },
  /** The build's page: the version's path, in the order to look, over the rest of the round. */
  path: {
    title: "Path",
    count: (n: number, all: number) =>
      n >= all ? (n === 1 ? "1 screen" : `${n} screens`) : `${n} of ${all.toLocaleString("en-US")} screens`,
    changed: "Changed",
    /** Opens the build where it lands: the path's first screen, when it has one. */
    open: "Open",
  },
  /** A page's or a direction's name, its link: it opens the build on its own host, in a new tab. */
  opensLabel: (name: string) => `${name}, opens in a new tab`,
  gone: {
    title: "Build not found",
    text: (project: string) => `This build was deleted, or it isn’t part of ${project}.`,
  },
  /**
   * The design review frame's words (P121, next version for P170-v1): the bar around one page of a build on the
   * design host (`/_review/`), its round title, pages sheet with per-version changes, states dropdown with
   * changed vs unchanged tiers, versions, earlier-version strip, and away notice.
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
      changed: "Changed",
      changedStates: (n: number) => `${n} changed`,
      states: (n: number) => (n === 1 ? "1 state" : `${n} states`),
      openLabel: (page: string, at: number, of: number) => `Pages: ${page}, ${at} of ${of}`,
      close: "Close",
    },
    /** The one count in the bar: the screen's place on the line being walked, and the steps along it. */
    walk: {
      previous: "Previous screen",
      next: "Next screen",
      /** At the line's end, in Next's place. */
      last: "Last",
      lastLabel: "Last screen",
      position: (at: number, of: number) => `${at} / ${of.toLocaleString("en-US")}`,
      now: (screen: string, at: number, of: number) =>
        `${screen}: screen ${at} of ${of}${at === of && of > 1 ? ", the last" : ""}`,
      nowRest: (screen: string) => `${screen}: not in this round`,
    },
    /** The short line's list: the path's screens, or the changed ones, under their pages. */
    line: {
      path: "Path",
      changed: "Changed",
      openLabel: (list: string, screen: string, at: number, of: number) => `${list}: ${screen}, ${at} of ${of}`,
    },
    states: {
      title: "States",
      group: (page: string) => `States of ${page}`,
      openLabel: (page: string, state: string) => `States of ${page}: ${state}`,
      changed: "Changed",
      /** A state that is a screen of the path, by its place there. */
      onPath: (n: number) => `Path ${n}`,
      // A stored round that names a page's states: the menu's sections, and the words for a state outside the round.
      round: "This round",
      rest: "Not in this round",
    },
    bar: { hide: "Hide", show: "Show the bar" },
    versions: {
      title: "Versions",
      word: "Version",
      short: "v",
      position: (at: number, of: number) => `${at} / ${of}`,
      openLabel: (at: number, of: number) => `Versions: version ${at} of ${of}`,
      name: (n: number) => `Version ${n}`,
      newest: "Newest",
      signed: "Signed",
      earlier: "Earlier",
      earlierLine: (at: number, of: number) => `Version ${at} of ${of}`,
      earlierRest: (signed: boolean) => (signed ? "Earlier, signed" : "Earlier"),
      /** A version a share-link visitor cannot open. */
      notShared: "Not shared",
      changedSummary: (pages: number, states: number) => {
        const p = pages === 1 ? "1 page" : `${pages} pages`;
        if (states <= 0) return `${p} changed`;
        const s = states === 1 ? "1 state" : `${states} states`;
        return `${p}, ${s} changed`;
      },
      openNewest: (n: number) => `Open version ${n}`,
      showLabel: (at: number, of: number) => `Show the bar: version ${at} of ${of}, an earlier one`,
    },
    away: {
      lacks: "Not in this design",
      round: "Not in this round",
      out: "Outside the design",
      /** The address named a screen this version does not have; the rest says what opened in its place. */
      gone: "That screen is gone",
      /** The person was on a path and came to a version where this screen is on none. */
      off: "You left the path",
      start: "Start the path",
      dismiss: "Dismiss",
    },
    off: {
      screen: (v: number | null) => `This screen is not on ${v !== null ? `version ${v}’s` : "this version’s"} path`,
      path: (v: number | null) => `${v !== null ? `Version ${v}` : "This version"} has no path`,
    },
    gone: {
      state: (v: number | null) =>
        v !== null ? `Version ${v} opens this page on its first state` : "This page opens on its first state",
      page: (v: number | null) => (v !== null ? `Version ${v} opens on its first screen` : "The first screen opens"),
    },
    frameTitle: (page: string) => `${page}, the design`,
    /** The frame's read failed (not refused: a refusal reloads to the host's own page). */
    unavailable: "This design build could not be opened. Reload the page to try again.",
  },
} as const;
