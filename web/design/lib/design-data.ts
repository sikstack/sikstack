import type { StaticImageData } from "next/image";

import emptyRaw from "../data/sample/states/design-empty.json";
import manyRaw from "../data/sample/states/design-many.json";
import oneRaw from "../data/sample/states/design-one.json";
import optionsRoundRaw from "../data/sample/states/design-options-round.json";
import privateRaw from "../data/sample/states/design-private.json";
import roundRaw from "../data/sample/states/design-round.json";
import sharedRaw from "../data/sample/states/design-shared.json";
import shotA from "../data/sample/design/options-a.png";
import shotB from "../data/sample/design/options-b.png";
import shotC from "../data/sample/design/options-c.png";
import type {
  DesignBuild,
  DesignBuildVersion,
  DesignChanges,
  DesignManifest,
  DesignManifestPage,
} from "../next/sikstack/design/model";
import type { PathStep } from "../next/sikstack/design/review-model";

import {
  buildVersions,
  PATH_PAGES,
  pathRead,
  roundOf,
  TWO_PATH,
  TWO_TITLE,
  twoScreens,
  type PathVersion,
} from "./path-data";
import { NOW, RECORDING } from "./recording";

/**
 * The Design service's answers (`design/scripts/record.mjs --design`), recorded from the local stack's members'
 * routes, augmented with **made** P170-v1 fields (`title`, `revises`, `version`, `changes`, `versions`) because the
 * recorded API does not carry round titles, chain summaries, or per-version change metadata yet:
 *
 * - Made titles & chains on `DESIGN_LISTS` (preserving all recorded IDs, branches, commits, sizes and dates):
 *   - `bxuwwi26...` (shared): v3 of "Feedback actions and drop reason" (revises `bjxophow...`, grouped into 1 row)
 *   - `bpmui6gl...` (dirty, options): v2 of "Options directions and share links"
 *   - `bl36hfnq...` (private): v1 of "Workspace agenda sync states"
 *   - `bnhcgusl...` (main, `19ba502`): untitled legacy build (`title: null` → fallback `Build 19ba502`)
 * - Made multi-version round data (`ROUND_BUILD_VERSIONS`, `ROUND_V3_CHANGES`, `ROUND_V2_CHANGES`) for the Build
 *   detail page's states without a path (`round`, `round-all`); a round with one is `path-data.ts`'s.
 */

export interface DesignDetail {
  build: DesignBuild;
  manifest: DesignManifest;
  versions?: readonly DesignBuildVersion[] | null;
  path?: readonly PathStep[] | null;
}

interface DesignPart {
  builds: DesignBuild[];
  details: Record<string, DesignDetail>;
  shareRefused: Record<string, string>;
  gone: { build: string; status: number; detail: string | null };
}

const part = (RECORDING as unknown as { design?: DesignPart }).design;
if (!part || !Array.isArray(part.builds) || !part.details || !part.gone)
  throw new Error("the recording has no design part: record it with design:record --design");
export const DESIGN_PART: DesignPart = part;

const listOf = (raw: unknown): DesignBuild[] => (raw as { design: { builds: DesignBuild[] } }).design.builds;

// Made, not recorded: round titles and version chain metadata attached by recorded build ID.
export const MADE_ROUND_TITLE = "Feedback actions and drop reason";
const MADE_TITLES: Record<string, { title: string | null; version?: { n: number; total: number }; revises?: string }> = {
  bxuwwi26kyuptsszqcenbfrwto: {
    title: MADE_ROUND_TITLE,
    version: { n: 3, total: 3 },
    revises: "bjxophow5wb7hfhobijz4uvmot",
  },
  bpmui6glu7o7hmulujynybh5ci: {
    title: "Options directions and share links",
    version: { n: 2, total: 2 },
  },
  bl36hfnqco2keayp566ce3tu2v: {
    title: "Workspace agenda sync states",
    version: { n: 1, total: 1 },
  },
  // Legacy untitled build: exercises the `Build <short commit>` fallback.
  bnhcguslmzykt6ybjmxehh3nzo: {
    title: null,
    version: { n: 1, total: 1 },
  },
  bjxophow5wb7hfhobijz4uvmot: {
    title: MADE_ROUND_TITLE,
    version: { n: 1, total: 3 },
  },
};

function enrichBuild(b: DesignBuild, overrides?: Partial<DesignBuild>): DesignBuild {
  const made = MADE_TITLES[b.id];
  return {
    ...b,
    ...(made ? { title: made.title, version: made.version, revises: made.revises ?? null } : {}),
    ...overrides,
  };
}

/** The list the Design list's states draw, by state key (with made round titles & version chains). */
export const DESIGN_LISTS = {
  many: listOf(manyRaw).map((b) => enrichBuild(b)),
  one: listOf(oneRaw).map((b) =>
    enrichBuild(b, { title: MADE_ROUND_TITLE, version: { n: 1, total: 1 }, revises: null }),
  ),
  shared: listOf(sharedRaw).map((b) =>
    enrichBuild(b, { title: MADE_ROUND_TITLE, version: { n: 3, total: 3 }, revises: null }),
  ),
  private: listOf(privateRaw).map((b) => enrichBuild(b, { revises: null })),
  empty: listOf(emptyRaw),
} as const;

/** A round's manifest (`states/design-round.json`): the viewer's `round` state draws it. */
export const ROUND_MANIFEST: DesignManifest = (roundRaw as unknown as { design: { manifest: DesignManifest } }).design.manifest;

const [ROUND_FIRST, ROUND_SECOND] = ROUND_MANIFEST.round?.pages ?? [];

// Made, not recorded: adds the round's Feedback item states (`resolved`, `confirm-drop`, `dropped`, matching
// `page-states.ts` FEEDBACK_STATES) onto the recorded round manifest so Build detail and Review frame show the
// exact same changed vs unchanged states across v2 and v3.
export const ROUND_WITH_CHANGES_MANIFEST: DesignManifest = {
  ...ROUND_MANIFEST,
  pages: (ROUND_MANIFEST.pages ?? []).map((p) =>
    p.entry === ROUND_FIRST
      ? {
          ...p,
          states: [
            { key: "offered", label: "Open, Add to agenda" },
            { key: "resolved", label: "Resolved" },
            { key: "confirm-drop", label: "Drop confirm" },
            { key: "dropped", label: "Dropped, with a reason" },
            ...(p.states ?? []).filter((s) => s.key !== "offered"),
          ],
        }
      : p,
  ),
};

/** Made, not recorded: per-version changes for v3 (1 page, 2 states changed) and v2 (2 pages, 3 states changed). */
export const ROUND_V3_CHANGES: DesignChanges = {
  pages: ROUND_FIRST ? [ROUND_FIRST] : [],
  states: ROUND_FIRST ? { [ROUND_FIRST]: ["confirm-drop", "dropped"] } : {},
};

export const ROUND_V2_CHANGES: DesignChanges = {
  pages: [ROUND_FIRST, ROUND_SECOND].filter((x): x is string => Boolean(x)),
  states: {
    ...(ROUND_FIRST ? { [ROUND_FIRST]: ["offered", "resolved"] } : {}),
    ...(ROUND_SECOND ? { [ROUND_SECOND]: ["shared"] } : {}),
  },
};

const ago = (minutes: number) => new Date(NOW - minutes * 60_000).toISOString();

/** Made, not recorded: a 3-version chain using existing recorded build IDs (so every link resolves in `out/`). */
export const ROUND_BUILD_VERSIONS: readonly DesignBuildVersion[] = [
  {
    n: 1,
    id: "bjxophow5wb7hfhobijz4uvmot",
    at: ago(26 * 60),
    title: MADE_ROUND_TITLE,
    changes: null,
  },
  {
    n: 2,
    id: "bpmui6glu7o7hmulujynybh5ci",
    at: ago(190),
    title: MADE_ROUND_TITLE,
    changes: ROUND_V2_CHANGES,
  },
  {
    n: 3,
    id: "bxuwwi26kyuptsszqcenbfrwto",
    at: ago(12),
    title: MADE_ROUND_TITLE,
    changes: ROUND_V3_CHANGES,
  },
];

/** An options-only round's manifest: design-round.json's, its round `states/design-options-round.json`'s. */
export const OPTIONS_ROUND_MANIFEST: DesignManifest = {
  ...ROUND_MANIFEST,
  round: (optionsRoundRaw as unknown as { design: { manifest: DesignManifest } }).design.manifest.round,
};

/** The viewer's states: what kind of build a recorded build is. */
export type BuildKind = "no-options" | "options" | "shared" | "private";

export function kindOf(build: DesignBuild): BuildKind {
  if (build.private) return "private";
  if (build.share.on) return "shared";
  return build.options ? "options" : "no-options";
}

/** Every build page the design draws: each recorded build, and the deleted one (drawn gone). */
export function buildPageIds(): string[] {
  return [...part!.builds.map((b) => b.id), part!.gone.build];
}

/** The build a viewer state draws on a build's page: the page's own when it is in that state, else the first recorded build that is. */
export function detailFor(kind: BuildKind, own: string): DesignDetail {
  const mine = part!.details[own];
  if (mine && kindOf(mine.build) === kind) {
    return { ...mine, build: enrichBuild(mine.build) };
  }
  const b = part!.builds.find((x) => kindOf(x) === kind);
  if (!b) throw new Error(`no recorded build is ${kind}`);
  const d = part!.details[b.id];
  return { ...d, build: enrichBuild(d.build) };
}

/** Made, not recorded: build detail preset for one version of the 3-version titled round (v1, v2, or v3). */
export function roundVersionDetail(versionN: 1 | 2 | 3): DesignDetail {
  const v = ROUND_BUILD_VERSIONS.find((x) => x.n === versionN) ?? ROUND_BUILD_VERSIONS[2];
  const base = part!.details[v.id] ?? part!.details[part!.builds[0].id];
  const single = versionN === 1;
  return {
    build: {
      ...base.build,
      id: v.id,
      title: MADE_ROUND_TITLE,
      published_at: v.at,
      version: single ? { n: 1, total: 1 } : { n: v.n, total: ROUND_BUILD_VERSIONS.length },
      changes: v.changes ?? null,
    },
    manifest: ROUND_WITH_CHANGES_MANIFEST,
    versions: single ? null : ROUND_BUILD_VERSIONS,
  };
}

/** The recorded build whose page shows a path when its address names no state: not private, not shared, no options. */
export const PATH_BUILD = part.builds.find((b) => kindOf(b) === "no-options")?.id ?? part.builds[0].id;

/** Made: one version of a round with a path, on the recorded build's facts, over this build's own pages. */
export function pathVersionDetail(
  pages: DesignManifestPage[],
  list: readonly PathVersion[],
  n: number,
  sharedOn = false,
): DesignDetail {
  const base = part!.details[PATH_BUILD].build;
  const ids = [...new Set([...buildPageIds().filter((id) => id !== PATH_BUILD), PATH_BUILD])].slice(-list.length);
  const versions = buildVersions(list, ids);
  const v = versions.find((x) => x.n === n) ?? versions[versions.length - 1];
  const path = list.find((x) => x.n === v.n)?.path ?? null;
  const build: DesignBuild = {
    ...base,
    id: v.id,
    title: v.title ?? null,
    published_at: v.at,
    version: { n: v.n, total: list.length },
    changes: v.changes ?? null,
  };
  return {
    build: sharedOn ? { ...build, share: { on: true, url: madeShareUrl(build) } } : build,
    manifest: { pages, round: { pages: roundOf(pages, PATH_PAGES).map((p) => p.entry) } },
    versions: list.length > 1 ? versions : null,
    path: path ? pathRead(pages, path) : null,
  };
}

/** Made: a round whose path is all of its two screens. */
export function twoScreensDetail(pages: DesignManifestPage[]): DesignDetail {
  const listed = twoScreens(pages);
  return {
    build: { ...part!.details[PATH_BUILD].build, title: TWO_TITLE, version: { n: 1, total: 1 }, changes: null },
    manifest: { pages: listed, round: { pages: listed.map((p) => p.entry) } },
    versions: null,
    path: pathRead(listed, TWO_PATH),
  };
}

/** An old build, untitled, with no round and no path: every page this build has, and the `Build <short commit>` name. */
export function oldBuildDetail(pages: DesignManifestPage[]): DesignDetail {
  return {
    build: { ...part!.details[PATH_BUILD].build, title: null, version: { n: 1, total: 1 }, changes: null },
    manifest: { pages },
    versions: null,
  };
}

/** Made, not recorded: the share link a turned-on build shows, the recorded links' shape and fixed token. */
export function madeShareUrl(build: DesignBuild): string | null {
  const recorded = part!.builds.find((b) => b.share.url)?.share.url;
  const token = recorded ? recorded.slice(recorded.lastIndexOf("/") + 1) : null;
  return build.url && token ? `${build.url.replace(/\/?$/, "/")}_share/${token}` : null;
}

/** A direction's recorded screenshot, for its frame. */
export const DIRECTION_SHOTS: Record<string, StaticImageData> = { a: shotA, b: shotB, c: shotC };
