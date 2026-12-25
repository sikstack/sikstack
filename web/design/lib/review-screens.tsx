"use client";

import { useCallback, useState } from "react";

import type { DesignChanges, DesignManifestPage } from "@/sikstack/design/model";
import { UiRoot } from "@/sikstack/ui/root";

import { REVIEW } from "../next/sikstack/design/review-model";
import { ReviewFrame, type ReviewFrameProps } from "../next/sikstack/design/review-frame";
import { framePages, pathKey, type ReviewStep, type ReviewVersion } from "../next/sikstack/design/review-model";
import {
  REVIEW_AWAY,
  REVIEW_OPEN,
  REVIEW_ROUND_STATES,
  REVIEW_ROUND_TITLE,
  REVIEW_UNTITLED_FALLBACK,
  REVIEW_VERSIONS,
} from "./answers";
import { ROUND_MANIFEST } from "./design-data";
import { FRAME_ENTRY, REVIEW_FRAME_STATES, type ReviewFrameState } from "./page-states";
import {
  LONG_TITLE,
  longNames,
  PATH_FULL,
  PATH_LATER,
  PATH_PAGES,
  PATH_SIX,
  PATH_TITLE,
  PATH_TWO,
  pathRead,
  roundOf,
  TWO_PATH,
  TWO_TITLE,
  twoScreens,
} from "./path-data";
import { NOW } from "./recording";
import { StatePage } from "./states";

/**
 * The design review frame's screens: its next version (`next/sikstack/design/review-frame.tsx`) around this build's own
 * pages. A round with a path (`path-data.ts`, made) first, with its versions; then the builds without one, as they open
 * today.
 */

interface Version extends ReviewVersion {
  /** The version's own path; none on a version published without one. */
  path?: readonly ReviewStep[] | null;
}

interface Preset {
  /** The round's title (or its fallback when `titleFallback` is true). */
  title: string;
  titleFallback?: boolean;
  /** Which pages the frame lists: the made round with a path, one with the longest names, the round of two screens, the
   * recorded round without a path, or every page of the build. */
  pages: "path" | "long" | "two" | "round" | "every";
  path?: readonly ReviewStep[];
  /** The round names its first page's states (made: REVIEW_ROUND_STATES). */
  named?: boolean;
  /** The screen the frame opens on. */
  open: ReviewStep;
  /** The design's versions (each with its title, changes and path) and the one the frame opens on. */
  versions?: { list: readonly Version[]; open: number };
  /** The person was on another version's path when they came here. */
  fromPath?: boolean;
  initial?: ReviewFrameProps["initial"];
}

const R = REVIEW_OPEN;
const N = REVIEW_ROUND_STATES;
const ROUND = { title: PATH_TITLE, pages: "path", path: PATH_FULL } as const;
const [LIST] = PATH_PAGES;
const V2 = { title: PATH_TITLE, pages: "path", versions: { list: PATH_TWO, open: 2 }, open: PATH_LATER[1] } as const;
const SIX = { title: PATH_TITLE, pages: "path" } as const;
const V3 = {
  title: REVIEW_ROUND_TITLE,
  pages: "round",
  open: { entry: R.first.entry, state: "confirm-drop" },
  versions: { list: REVIEW_VERSIONS, open: 3 },
} as const;
const OLD = {
  title: REVIEW_UNTITLED_FALLBACK,
  titleFallback: true,
  pages: "every",
  open: { entry: "/", state: null },
} as const;

const PRESETS: Record<ReviewFrameState, Preset> = {
  path: { ...ROUND, open: PATH_FULL[0] },
  "path-middle": { ...ROUND, open: PATH_FULL[3] },
  "path-list": { ...ROUND, open: PATH_FULL[3], initial: { list: true } },
  "path-last": { ...ROUND, open: PATH_FULL[6] },
  all: { ...ROUND, open: PATH_FULL[3], initial: { all: true, left: 3 } },
  "off-path": { ...ROUND, open: { entry: LIST, state: "filed" }, initial: { all: true, left: 3 } },
  "all-list": { ...ROUND, open: { entry: LIST, state: "filed" }, initial: { all: true, left: 3, list: true } },
  "all-pages": { ...ROUND, open: { entry: LIST, state: "filed" }, initial: { all: true, left: 3, drawer: true } },
  "v2-path": V2,
  "v2-path-list": { ...V2, initial: { list: true } },
  "v2-all-pages": { ...V2, initial: { all: true, drawer: true } },
  // On version 1's path at its fifth screen, then version 2, whose path does not have it.
  "v2-off": { ...V2, open: PATH_FULL[4], fromPath: true },
  "v4-no-path": { ...SIX, open: PATH_FULL[4], versions: { list: PATH_SIX, open: 4 }, fromPath: true },
  "v-list": { ...SIX, open: PATH_LATER[0], versions: { list: PATH_SIX, open: 6 }, initial: { versions: true } },
  "v-signed": { ...SIX, open: PATH_FULL[0], versions: { list: PATH_SIX, open: 3 } },
  "v-hidden": { ...SIX, open: PATH_FULL[0], versions: { list: PATH_SIX, open: 3 }, initial: { hidden: true } },
  // The address named a state version 2 does not have, so its page opens on the first: a screen off version 2's path.
  gone: {
    ...V2,
    open: PATH_FULL[0],
    initial: { away: { kind: "gone", label: null, where: REVIEW.gone.state(2) } },
  },
  "path-two": { title: TWO_TITLE, pages: "two", path: TWO_PATH, open: TWO_PATH[0] },
  "path-long": { title: LONG_TITLE, pages: "long", path: PATH_FULL, open: PATH_FULL[5], initial: { list: true } },
  changed: V3,
  "changed-list": { ...V3, initial: { list: true } },
  old: OLD,
  "old-pages": { ...OLD, initial: { drawer: true } },
  named: { title: REVIEW_ROUND_TITLE, pages: "round", named: true, open: N.outside, initial: { list: true } },
  "bar-hidden": { ...ROUND, open: PATH_FULL[0], initial: { hidden: true } },
  away: { ...ROUND, open: PATH_FULL[0], initial: { away: REVIEW_AWAY.lacks } },
};

/** The pages a preset's round lists, in the build's order (the recorded round in its own). */
function pagesOf(preset: Preset, pages: DesignManifestPage[]): DesignManifestPage[] {
  if (preset.pages === "every") return pages;
  if (preset.pages === "two") return twoScreens(pages);
  if (preset.pages === "round") {
    const listed = framePages({ pages, round: ROUND_MANIFEST.round }).pages;
    if (listed.length === pages.length) throw new Error("the recorded round names no page of this build");
    return listed;
  }
  const listed = roundOf(pages, PATH_PAGES);
  return preset.pages === "long" ? longNames(listed) : listed;
}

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
  const [open, setOpen] = useState(asked ?? preset.open);
  const [version, setVersion] = useState(askedVersion ?? preset.versions?.open ?? null);
  const [moved, setMoved] = useState(false);
  const [fromPath, setFromPath] = useState(preset.fromPath ?? false);
  const activeVersion = list && version !== null ? (list.find((v) => v.n === version) ?? null) : null;
  const drawn = useCallback((path: string) => build.has(path), [build]);
  const activeChanges: DesignChanges | null = activeVersion?.changes ?? null;
  const path = (activeVersion ? activeVersion.path : preset.path) ?? null;
  const activeTitle = activeVersion?.title ?? preset.title;

  return (
    <UiRoot>
      {/* Production loads another version's own address: the frame starts anew there, told where the person was. */}
      <ReviewFrame
        key={version}
        fromPath={fromPath}
        title={activeTitle}
        titleFallback={preset.titleFallback}
        pages={pages}
        round={preset.pages !== "every"}
        roundStates={preset.named ? N.states : null}
        changes={activeChanges}
        path={path}
        open={open}
        hrefOf={hrefOf}
        srcOf={live ? srcOf : noSrc}
        onOpen={(entry, state) => setOpen({ entry, state })}
        now={NOW}
        initial={moved ? undefined : preset.initial}
        onFramed={hideWidget}
        drawn={drawn}
        versions={
          list && version !== null
            ? {
                list: [...list],
                open: version,
                hrefOf: (n) => `${FRAME_ENTRY}?state=${encodeURIComponent(stateKey)}&v=${n}`,
                onOpen: (n, onPath) => {
                  setMoved(true);
                  setFromPath(onPath);
                  setVersion(n);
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
        const listed = pagesOf(preset, pages);
        for (const p of [preset.path, ...(preset.versions?.list ?? []).map((v) => v.path)]) if (p) pathRead(listed, p);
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
