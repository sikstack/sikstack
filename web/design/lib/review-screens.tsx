"use client";

import { useCallback, useState } from "react";

import type { DesignChanges, DesignManifestPage } from "@/sikstack/design/model";
import { UiRoot } from "@/sikstack/ui/root";

import { ReviewFrame, type ReviewFrameProps } from "@/sikstack/design/review-frame";
import {
  framePages,
  pathKey,
  type ReviewNote,
  type ReviewPin,
  type ReviewViewer,
} from "@/sikstack/design/review-model";
import {
  REVIEW_AWAY,
  REVIEW_FEEDBACK,
  REVIEW_ROUND_STATES,
  REVIEW_ROUND_TITLE,
  REVIEW_UNTITLED_FALLBACK,
  REVIEW_VERSIONS,
} from "./answers";
import { ROUND_MANIFEST } from "./design-data";
import { FRAME_ENTRY, REVIEW_FRAME_STATES, type ReviewFrameState } from "./page-states";
import { NOW } from "./recording";
import { StatePage } from "./states";

/**
 * The design review frame's screens (P121 + P170-v1): draws `src/sikstack/design/review-frame.tsx`
 * around this build's own pages, covering human-readable round titles, untitled fallback, version switching with
 * change summaries, earlier-version strip, changed vs unchanged pages in the drawer, and 3-tier changed vs
 * unchanged states in the dropdown.
 */

const NO_SYSTEM = "/system/";

interface Preset {
  /** Human-readable round title (or fallback when `titleFallback` is true); null omits the round title. */
  title?: string | null;
  titleFallback?: boolean;
  /** A round's build (the recorded round), or a build with no round (every page). */
  round: boolean;
  /** The round names its first page's states (made: REVIEW_ROUND_STATES); without it, pages only, as recorded. */
  named?: boolean;
  /** Explicit changes override when `versions` is not supplied. */
  changes?: DesignChanges | null;
  /** The page the frame opens on, and its state. */
  open: { entry: string; state: string | null };
  /** Who looks, on a shared build; null on a build that is not shared. */
  viewer: ReviewViewer | null;
  notes?: ReviewNote[];
  pins?: ReviewPin[];
  /** The design's versions (each with its notes, pins, title and changes) and the one the frame opens on. */
  versions?: { list: typeof REVIEW_VERSIONS; open: number };
  initial?: ReviewFrameProps["initial"];
}

const R = REVIEW_FEEDBACK;
const N = REVIEW_ROUND_STATES;
const V3_FIRST = { entry: R.first.entry, state: "confirm-drop" };
const SENT_NOTE: ReviewNote = {
  id: "n3",
  by: { name: R.namedVisitor.name, guest: true },
  at: new Date(NOW).toISOString(),
  text: R.draft.text,
  mine: true,
};

const PRESETS: Record<ReviewFrameState, Preset> = {
  states: { title: REVIEW_ROUND_TITLE, round: true, open: R.first, viewer: R.member, notes: R.notes, pins: R.pins },
  "states-open": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    open: R.first,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
    initial: { states: true },
  },
  "states-few": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    open: R.second,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
    initial: { states: true },
  },
  "round-open": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: N.first,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
    initial: { states: true },
  },
  "round-last": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: N.last,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
  },
  "round-out": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: N.outside,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
  },
  "round-out-open": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: N.outside,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
    initial: { states: true },
  },
  // v3 newest as it opens, `Changed` on: the states dropdown lists what v3 changed alone.
  "v3-changes-open": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: V3_FIRST,
    viewer: R.member,
    versions: { list: REVIEW_VERSIONS, open: 3 },
    initial: { states: true },
  },
  // v3 newest on `All`: the 3-tier dropdown (`Changed in v3` → `Unchanged in this round` → `Not in this round`).
  "v3-all-open": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: V3_FIRST,
    viewer: R.member,
    versions: { list: REVIEW_VERSIONS, open: 3 },
    initial: { all: true, states: true },
  },
  // v3 newest on `All`, the pages sheet open (`Changed in v3` vs `Unchanged`).
  "v3-all-drawer": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: V3_FIRST,
    viewer: R.member,
    versions: { list: REVIEW_VERSIONS, open: 3 },
    initial: { all: true, drawer: true },
  },
  // v3 newest with the pages sheet open, `Changed` on: the changed page alone.
  "v3-drawer": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: V3_FIRST,
    viewer: R.member,
    versions: { list: REVIEW_VERSIONS, open: 3 },
    initial: { drawer: true },
  },
  // P170-v1: v3 newest on the unchanged page (`Design build`), state dropdown open (`States · Unchanged in v3`).
  "v3-unchanged-page": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: R.second,
    viewer: R.member,
    versions: { list: REVIEW_VERSIONS, open: 3 },
    initial: { states: true },
  },
  "v-newest": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: V3_FIRST,
    viewer: R.member,
    versions: { list: REVIEW_VERSIONS, open: 3 },
  },
  "v-list": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: V3_FIRST,
    viewer: R.member,
    versions: { list: REVIEW_VERSIONS, open: 3 },
    initial: { versions: true },
  },
  // P170-v1: earlier version with Feedback closed — proves the earlier-version strip & jump button stay visible.
  "v-earlier-bar": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: R.first,
    viewer: R.member,
    versions: { list: REVIEW_VERSIONS, open: 2 },
  },
  "v-earlier": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: R.first,
    viewer: R.member,
    versions: { list: REVIEW_VERSIONS, open: 2 },
    initial: { feedback: true },
  },
  "v-earlier-hidden": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: R.first,
    viewer: R.member,
    versions: { list: REVIEW_VERSIONS, open: 2 },
    initial: { hidden: true },
  },
  "v-one": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    named: true,
    open: R.first,
    viewer: R.member,
    versions: { list: [{ ...REVIEW_VERSIONS[0], notes: R.notes, pins: R.pins }], open: 1 },
  },
  // P170-v1: legacy untitled build fallback (`Build 54a2288` in mono).
  untitled: {
    title: REVIEW_UNTITLED_FALLBACK,
    titleFallback: true,
    round: true,
    open: R.first,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
  },
  "no-states": {
    title: REVIEW_UNTITLED_FALLBACK,
    titleFallback: true,
    round: false,
    open: { entry: NO_SYSTEM, state: null },
    viewer: null,
  },
  drawer: {
    title: REVIEW_ROUND_TITLE,
    round: true,
    open: R.first,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
    initial: { drawer: true },
  },
  "all-pages": {
    title: null,
    round: false,
    open: { entry: NO_SYSTEM, state: null },
    viewer: null,
    initial: { drawer: true },
  },
  "bar-hidden": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    open: R.first,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
    initial: { hidden: true },
  },
  "bar-hidden-fb": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    open: R.first,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
    initial: { hidden: true, feedback: true, ...R.draft },
  },
  "fb-empty": { title: REVIEW_ROUND_TITLE, round: true, open: R.first, viewer: R.member, initial: { feedback: true } },
  others: {
    title: REVIEW_ROUND_TITLE,
    round: true,
    open: R.first,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
    initial: { feedback: true },
  },
  pinning: {
    title: REVIEW_ROUND_TITLE,
    round: true,
    open: R.first,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
    initial: { feedback: true, pinning: true, ...R.pinning },
  },
  writing: {
    title: REVIEW_ROUND_TITLE,
    round: true,
    open: R.first,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
    initial: { feedback: true, ...R.draft },
  },
  name: {
    title: REVIEW_ROUND_TITLE,
    round: true,
    open: R.first,
    viewer: R.visitor,
    notes: R.notes,
    pins: R.pins,
    initial: { feedback: true, ...R.draft },
  },
  sent: {
    title: REVIEW_ROUND_TITLE,
    round: true,
    open: R.first,
    viewer: R.namedVisitor,
    notes: [...R.notes, SENT_NOTE],
    pins: [...R.pins, ...R.draft.pins],
    initial: { feedback: true, sent: true, view: "notes" },
  },
  away: {
    title: REVIEW_ROUND_TITLE,
    round: true,
    open: R.first,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
    initial: { away: REVIEW_AWAY.lacks },
  },
  "away-round": {
    title: REVIEW_ROUND_TITLE,
    round: true,
    open: R.first,
    viewer: R.member,
    notes: R.notes,
    pins: R.pins,
    initial: { away: REVIEW_AWAY.round },
  },
};

const hrefOf = (entry: string, state: string | null) =>
  `${FRAME_ENTRY}?page=${encodeURIComponent(entry)}${state ? `&at=${encodeURIComponent(state)}` : ""}`;
const srcOf = (entry: string, state: string | null) =>
  state ? `${entry}?state=${encodeURIComponent(state)}` : entry;

const noSrc = () => "about:blank";

function hideWidget(doc: Document) {
  const style = doc.createElement("style");
  style.textContent = "[data-design-states]{display:none!important}";
  doc.head?.append(style);
}

function Framed({
  stateKey,
  preset,
  pages,
  build,
  asked,
  askedVersion,
  live,
}: {
  stateKey: ReviewFrameState;
  preset: Preset;
  pages: DesignManifestPage[];
  build: ReadonlySet<string>;
  asked: { entry: string; state: string | null } | null;
  askedVersion: number | null;
  live: boolean;
}) {
  const list = preset.versions?.list ?? null;
  const newest = list ? list[list.length - 1] : null;
  const [open, setOpen] = useState(asked ?? preset.open);
  const [version, setVersion] = useState(askedVersion ?? preset.versions?.open ?? null);
  const [notes, setNotes] = useState(newest ? newest.notes : (preset.notes ?? []));
  const [pins, setPins] = useState(newest ? newest.pins : (preset.pins ?? []));
  const activeVersion = list && version !== null ? (list.find((v) => v.n === version) ?? null) : null;
  const old = list && newest && version !== newest.n ? activeVersion : null;
  const drawn = useCallback((path: string) => build.has(path), [build]);
  const viewer = preset.viewer;
  const activeChanges = activeVersion ? activeVersion.changes : (preset.changes ?? null);
  const activeTitle = activeVersion?.title ?? preset.title ?? null;

  return (
    <UiRoot>
      <ReviewFrame
        title={activeTitle}
        titleFallback={preset.titleFallback}
        pages={pages}
        round={preset.round}
        roundStates={preset.named ? N.states : null}
        changes={activeChanges}
        open={open}
        hrefOf={hrefOf}
        srcOf={live ? srcOf : noSrc}
        onOpen={(entry, state) => setOpen({ entry, state })}
        now={NOW}
        initial={preset.initial}
        onFramed={hideWidget}
        drawn={drawn}
        versions={
          list && version !== null
            ? {
                list: list.map((v) => ({
                  n: v.n,
                  at: v.at,
                  title: v.title,
                  changes: v.changes,
                  notes: v === newest ? notes.length : v.notes.length,
                })),
                open: version,
                hrefOf: (n) => `${FRAME_ENTRY}?state=${encodeURIComponent(stateKey)}&v=${n}`,
                onOpen: setVersion,
              }
            : null
        }
        feedback={
          viewer
            ? {
                viewer,
                notes: old ? old.notes : notes,
                pins: old ? old.pins : pins,
                send: async (note) => {
                  await new Promise((done) => setTimeout(done, 600));
                  setNotes((all) => [
                    ...all,
                    {
                      id: `n${all.length + 1}`,
                      by: { name: note.name, guest: viewer.kind === "guest" },
                      at: new Date(NOW).toISOString(),
                      text: note.text,
                      mine: true,
                    },
                  ]);
                  setPins((all) => [...all, ...note.pins]);
                },
              }
            : null
        }
      />
    </UiRoot>
  );
}

export function ReviewFrameRoute({ pages }: { pages: DesignManifestPage[] }) {
  return (
    <StatePage states={REVIEW_FRAME_STATES} bare>
      {(state: ReviewFrameState, _pick, query) => {
        const preset = PRESETS[state];
        const listed = framePages(preset.round ? { pages, round: ROUND_MANIFEST.round } : { pages }).pages;
        if (preset.round && listed.length === pages.length)
          throw new Error("the recorded round names no page of this build");
        const v = Number(query?.get("v"));
        const askedVersion = preset.versions?.list.find((x) => x.n === v)?.n ?? null;
        const page = listed.find((p) => p.entry === query?.get("page"));
        const at = query?.get("at") ?? null;
        const named = preset.named && page ? (N.states[page.entry] ?? []) : [];
        if (preset.named)
          for (const [entry, keys] of Object.entries(N.states)) {
            const has = listed.find((p) => p.entry === entry)?.states ?? [];
            if (keys.some((k) => !has.some((s) => s.key === k)))
              throw new Error("the made round names a state its page lacks");
          }
        const asked = page
          ? {
              entry: page.entry,
              state: page.states?.find((s) => s.key === at)?.key ?? named[0] ?? page.states?.[0]?.key ?? null,
            }
          : null;
        return (
          <Framed
            key={`${state}|${asked?.entry ?? ""}|${asked?.state ?? ""}|${askedVersion ?? ""}|${query ? "live" : "built"}`}
            live={query !== null}
            stateKey={state}
            preset={preset}
            pages={listed}
            build={new Set(pages.map((p) => pathKey(p.entry)))}
            asked={asked}
            askedVersion={askedVersion}
          />
        );
      }}
    </StatePage>
  );
}
