"use client";

import Image from "next/image";
import { useState } from "react";

import { DesignListView } from "@/sikstack/design/list";

import type { DesignManifestPage } from "../next/sikstack/design/model";
import { DesignBuildGone, DesignBuildView } from "../next/sikstack/design/viewer";
import {
  DESIGN_LISTS,
  DESIGN_PART,
  DIRECTION_SHOTS,
  detailFor,
  fullVersionDetail,
  kindOf,
  madeShareUrl,
  OPTIONS_ROUND_MANIFEST,
  ROUND_BUILD_VERSIONS,
  roundVersionDetail,
  untitledBuildDetail,
  wholeBuildDetail,
  type BuildKind,
  type DesignDetail,
} from "./design-data";
import { NOW, PROJECT, RECORDING, TIME_ZONE } from "./recording";
import { Frame } from "./screens";
import { DESIGN_BUILD_STATES, DESIGN_LIST_STATES } from "./page-states";
import { StatePage } from "./states";

/**
 * The Design service's screens (P77, updated for P170-v1): the list and a build's viewer, drawn by production's
 * components (`src/sikstack/design/`; the viewer its next version, `next/sikstack/design/`) inside the Shell, on recorded + made P170-v1 answers (`design-data.ts`).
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

function Viewer({
  detail,
  versionOf,
  initialVersionsOpen = false,
  initialAll = false,
}: {
  detail: DesignDetail;
  /** A version of the design by its number, where it is not the round of three. */
  versionOf?: (n: number) => DesignDetail;
  initialVersionsOpen?: boolean;
  initialAll?: boolean;
}) {
  const [active, setActive] = useState(detail);
  const { build, manifest, versions } = active;
  // Production posts `…/share {on}` and draws the answer; the design keeps the change in this page.
  const [share, setShare] = useState({ on: build.share.on, url: build.share.url ?? null });
  const handleOpenVersion = versions
    ? (targetId: string) => {
        const hit = versions.find((v) => v.id === targetId);
        if (!hit) return;
        const next = versionOf?.(hit.n) ?? roundVersionDetail(hit.n as 1 | 2 | 3);
        // Keep the full version chain visible even when stepping to v1 from the switcher.
        setActive({ ...next, versions: versionOf ? versions : ROUND_BUILD_VERSIONS });
        setShare({ on: next.build.share.on, url: next.build.share.url ?? null });
      }
    : undefined;

  return (
    <DesignBuildView
      project={PROJECT}
      build={build}
      manifest={manifest}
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
  const implied: BuildState = own ? kindOf(own.build) : "gone";
  return (
    <StatePage states={DESIGN_BUILD_STATES} implied={implied}>
      {(state: BuildState) => (
        <Frame>
          {state === "gone" ? (
            <DesignBuildGone project={PROJECT} projectName={RECORDING.shell.project.name} />
          ) : state === "round" || state === "round-all" || state === "round-versions" ? (
            <Viewer
              key={`${state}:${id}`}
              detail={roundVersionDetail(3)}
              initialVersionsOpen={state === "round-versions"}
              initialAll={state === "round-all"}
            />
          ) : state === "round-earlier" ? (
            <Viewer key={`${state}:${id}`} detail={roundVersionDetail(2)} />
          ) : state === "round-v1" ? (
            <Viewer key={`${state}:${id}`} detail={roundVersionDetail(1)} />
          ) : state === "untitled" ? (
            <Viewer key={`${state}:${id}`} detail={untitledBuildDetail()} />
          ) : state === "whole" ? (
            <Viewer key={`${state}:${id}`} detail={wholeBuildDetail(pages)} />
          ) : state === "round-full" || state === "round-signed" || state === "long" ? (
            <Viewer
              key={`${state}:${id}`}
              detail={fullVersionDetail(pages, 6, state === "long")}
              versionOf={(n) => fullVersionDetail(pages, n, state === "long")}
              initialVersionsOpen={state === "round-signed"}
              initialAll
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
