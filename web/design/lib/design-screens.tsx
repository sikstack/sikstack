"use client";

import Image from "next/image";
import { useState } from "react";

import { DesignListView } from "@/sikstack/design/list";
import type { DesignManifestPage } from "@/sikstack/design/model";

import { DesignBuildGone, DesignBuildView } from "../next/sikstack/design/viewer";

import {
  DESIGN_LISTS,
  DESIGN_PART,
  DIRECTION_SHOTS,
  detailFor,
  kindOf,
  madeShareUrl,
  oldBuildDetail,
  OPTIONS_ROUND_MANIFEST,
  PATH_BUILD,
  pathVersionDetail,
  ROUND_BUILD_VERSIONS,
  roundVersionDetail,
  twoScreensDetail,
  type BuildKind,
  type DesignDetail,
} from "./design-data";
import { longNames, PATH_LONG, PATH_SIX, PATH_TWO, type PathVersion } from "./path-data";
import { NOW, PROJECT, RECORDING, TIME_ZONE } from "./recording";
import { Frame } from "./screens";
import { DESIGN_BUILD_STATES, DESIGN_LIST_STATES } from "./page-states";
import { StatePage } from "./states";

/**
 * The Design service's screens (P77, updated for P170-v1): the list and a build's viewer, drawn by production's
 * components (`src/sikstack/design/`; a build's page by its next version, `next/sikstack/design/viewer.tsx`) inside the Shell, on recorded + made P170-v1 answers (`design-data.ts`).
 */

type ListState = (typeof DESIGN_LIST_STATES.list)[number]["key"];

export function DesignListRoute() {
  return (
    <StatePage states={DESIGN_LIST_STATES}>
      {(state: ListState) => (
        <Frame>
          <DesignListView project={PROJECT} builds={DESIGN_LISTS[state]} timeZone={TIME_ZONE} now={NOW} />
        </Frame>
      )}
    </StatePage>
  );
}

type BuildState = (typeof DESIGN_BUILD_STATES.list)[number]["key"];

const BAR_SHARE = `${(-139 / 360) * 100}%`;
function shotOf(d: { key: string; label: string }) {
  const shot = DIRECTION_SHOTS[d.key];
  if (!shot) return null;
  return (
    <Image
      src={shot}
      alt={`${d.label}, as the build draws it at 360 px`}
      style={{ display: "block", width: "100%", height: "auto", marginTop: BAR_SHARE }}
    />
  );
}

/** The recorded chain's versions, each a detail of its own; the whole chain stays in the switcher, version 1 too. */
const recordedVersion = (n: number): DesignDetail => ({
  ...roundVersionDetail(n as 1 | 2 | 3),
  versions: ROUND_BUILD_VERSIONS,
});

function Viewer({
  detail,
  versionOf,
  initialVersionsOpen = false,
  initialAll = false,
}: {
  detail: DesignDetail;
  /** The design's other versions, by number: switching draws one in place (production goes to its address). */
  versionOf?: (n: number) => DesignDetail;
  initialVersionsOpen?: boolean;
  initialAll?: boolean;
}) {
  const [active, setActive] = useState(detail);
  const { build, manifest, versions, path } = active;
  // Production posts `…/share {on}` and draws the answer; the design keeps the change in this page.
  const [share, setShare] = useState({ on: build.share.on, url: build.share.url ?? null });
  const handleOpenVersion =
    versions && versionOf
      ? (targetId: string) => {
          const hit = versions.find((v) => v.id === targetId);
          if (!hit) return;
          const next = versionOf(hit.n);
          setActive(next);
          setShare({ on: next.build.share.on, url: next.build.share.url ?? null });
        }
      : undefined;

  return (
    <DesignBuildView
      project={PROJECT}
      build={build}
      manifest={manifest}
      path={path}
      versions={versions}
      onOpenVersion={handleOpenVersion}
      initialVersionsOpen={initialVersionsOpen}
      initialAll={initialAll}
      share={share}
      onShare={(on) => setShare(on ? { on: true, url: madeShareUrl(build) } : { on: false, url: null })}
      frameOf={shotOf}
      timeZone={TIME_ZONE}
      now={NOW}
    />
  );
}

export function DesignBuildRoute({ id, pages }: { id: string; pages: DesignManifestPage[] }) {
  const own = DESIGN_PART.details[id];
  const implied: BuildState = id === PATH_BUILD ? "path" : own ? kindOf(own.build) : "gone";
  const versionIn = (list: readonly PathVersion[], shared = false) => (n: number) =>
    pathVersionDetail(pages, list, n, shared);
  return (
    <StatePage states={DESIGN_BUILD_STATES} implied={implied}>
      {(state: BuildState) => (
        <Frame>
          {state === "gone" ? (
            <DesignBuildGone project={PROJECT} projectName={RECORDING.shell.project.name} />
          ) : state === "path" ? (
            <Viewer key={`${state}:${id}`} detail={pathVersionDetail(pages, PATH_TWO.slice(0, 1), 1)} />
          ) : state === "path-v2" ? (
            <Viewer
              key={`${state}:${id}`}
              detail={pathVersionDetail(pages, PATH_TWO, 2, true)}
              versionOf={versionIn(PATH_TWO, true)}
            />
          ) : state === "path-two" ? (
            <Viewer key={`${state}:${id}`} detail={twoScreensDetail(pages)} />
          ) : state === "versions" || state === "signed" ? (
            <Viewer
              key={`${state}:${id}`}
              detail={pathVersionDetail(pages, PATH_SIX, state === "signed" ? 3 : 6)}
              versionOf={versionIn(PATH_SIX)}
              initialVersionsOpen={state === "versions"}
            />
          ) : state === "long" ? (
            <Viewer
              key={`${state}:${id}`}
              detail={pathVersionDetail(longNames(pages), PATH_LONG, 2, true)}
              versionOf={(n) => pathVersionDetail(longNames(pages), PATH_LONG, n, true)}
            />
          ) : state === "old" ? (
            <Viewer key={`${state}:${id}`} detail={oldBuildDetail(pages)} />
          ) : state === "round" || state === "round-all" ? (
            <Viewer
              key={`${state}:${id}`}
              detail={roundVersionDetail(3)}
              versionOf={recordedVersion}
              initialAll={state === "round-all"}
            />
          ) : state === "options-only" ? (
            <Viewer
              key={`${state}:${id}`}
              detail={{
                build: { ...detailFor("options", id).build, title: "Base look directions" },
                manifest: OPTIONS_ROUND_MANIFEST,
              }}
            />
          ) : (
            <Viewer key={`${state}:${id}`} detail={detailFor(state as BuildKind, id)} />
          )}
        </Frame>
      )}
    </StatePage>
  );
}
