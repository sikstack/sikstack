"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";

import { COPY } from "@/content/sikstack-frame";
import { Copy } from "@/sikstack/frame";
import { copyMachine, type CopyResult } from "@/sikstack/frame/copy-state";
import { StateBlock } from "@/sikstack/states";
import { Badge, Button, ButtonLink, buttonClass, FieldError, Panel, Section, SectionHead, Swap } from "@/sikstack/ui";
import { at, bytes } from "@/lib/feedback/format";
import { when } from "@/lib/format";

import { DESIGN } from "../../content/design";
import { changedSteps, stateTiers } from "./review-model";
import { Shown } from "@/sikstack/design/shown";
import {
  changeStats,
  designHref,
  designOpenHref,
  framedHeight,
  pageShareUrl,
  partitionPagesByChanges,
  recordingWord,
  roundPages,
  roundTitle,
  shortCommit,
  shownOptions,
  type DesignBuild,
  type DesignBuildVersion,
  type DesignChanges,
  type DesignManifest,
  type DesignManifestPage,
  type DesignOptions,
} from "./model";

/**
 * A build's viewer (P77, next version for P170-v1), `/projects/<id>/design/<build>`:
 * - Human-readable round title as `h1` (clean fallback to `Build <short commit>` when untitled).
 * - Version switcher in the page head when the chain has > 1 version (`Version 3 / 3`), using the Shell's `.menu`
 *   pattern with timestamps, change summaries, and notes counts.
 * - Clear earlier-version banner with a one-click jump to the newest version when inspecting an earlier build.
 * - Per-version changed vs unchanged page and state discovery on v2+ when `build.changes` is present (and zero
 *   diff noise on v1 / builds without change metadata).
 * - Each page and state after its number: the one the review frame's bar shows once it is open (`stateTiers`' order).
 */
export interface DesignBuildViewProps {
  project: string;
  build: DesignBuild;
  manifest: DesignManifest;
  /** The build's version chain, oldest first; omitted or length <= 1 draws no version switcher. */
  versions?: readonly DesignBuildVersion[] | null;
  /** Optional handler for switching versions in-place (design build); production navigates via `designHref`. */
  onOpenVersion?: (id: string) => void;
  /** Preset for design states: opens the version dropdown initially. */
  initialVersionsOpen?: boolean;
  /** Preset for design states: everything from the start, in place of what the version changed. */
  initialAll?: boolean;
  /** The share link as it is now (the build's, until a change answers). */
  share: { on: boolean; url: string | null };
  /** A share change is on its way: its button shows it and both wait. */
  busy?: boolean;
  onShare?: (on: boolean) => void;
  /** The last change was refused for a private build (the API's 409): the one line, in place of the control. */
  refused?: boolean;
  /** The last change failed otherwise: one line under the control. */
  failed?: boolean;
  origin?: string | null;
  frameOf?: (direction: DesignOptions["directions"][number]) => ReactNode;
  timeZone?: string;
  now?: number;
}

function DirectionFrame({ src, title, origin }: { src: string; title: string; origin: string }) {
  const ref = useRef<HTMLIFrameElement>(null);
  const [height, setHeight] = useState<number | null>(null);
  useEffect(() => {
    const onMessage = (e: MessageEvent) => {
      const h = framedHeight(e, { window: ref.current?.contentWindow ?? null, origin });
      if (h !== null) setHeight(h);
    };
    window.addEventListener("message", onMessage);
    if (ref.current && ref.current.getAttribute("src") !== src) ref.current.setAttribute("src", src);
    return () => window.removeEventListener("message", onMessage);
  }, [origin, src]);
  return (
    <iframe
      ref={ref}
      title={title}
      loading="lazy"
      sandbox="allow-scripts allow-same-origin"
      style={height ? { height } : undefined}
    />
  );
}

function CopyPageLink({ text, page }: { text: string; page: string }) {
  const [result, setResult] = useState<CopyResult>("rest");
  const [machine] = useState(() => copyMachine((r) => setResult(r)));
  useEffect(() => () => machine.dispose(), [machine]);
  return (
    <>
      <button
        type="button"
        className={buttonClass("quiet", "design-page-copy")}
        aria-label={DESIGN.share.copyPageLabel(page)}
        data-swap={result === "copied" ? "true" : undefined}
        onClick={() => {
          void machine.press(text, typeof navigator === "undefined" ? undefined : navigator.clipboard);
        }}
      >
        <Swap labels={[DESIGN.share.copyPage, COPY.copied]} />
      </button>
      <span className="sr-only" role="status">
        {result === "copied" ? COPY.copied : ""}
      </span>
      {result === "failed" ? (
        <FieldError role="alert" className="design-page-copy-failed">
          {COPY.failed}
        </FieldError>
      ) : null}
    </>
  );
}

function BackRow({ project }: { project: string }) {
  return (
    <div className="design-top">
      <Link className="back" href={designHref(project)}>
        {DESIGN.back}
      </Link>
    </div>
  );
}

/**
 * A page's states, each opening the page in that state (`<entry>?state=<key>`) on the build's host.
 * When `changes` marks specific states of this page as changed in this version, splits them into `Changed in vN`
 * (with an accent dot + medium weight, never colour alone) followed by `Unchanged` (quieter, full contrast). `only`
 * holds the state keys `Changed` counts on this page, each with its number: nothing else is listed. Without it the
 * states count down the whole list in the review frame's order: changed, the round's others, then the rest.
 */
function PageStates({
  page,
  open,
  changes,
  versionNum,
  roundNamed = null,
  unchangedPage = false,
  only = null,
}: {
  page: DesignManifestPage;
  open: (path: string) => string;
  changes?: DesignChanges | null;
  versionNum: number | null;
  /** The states of this page the round names, in its order (`manifest.round.states`). */
  roundNamed?: readonly string[] | null;
  unchangedPage?: boolean;
  only?: ReadonlyMap<string | null, number> | null;
}) {
  const tiers = stateTiers(page.states ?? [], roundNamed, changes?.states?.[page.entry]);
  const listed = tiers ? [...tiers.changed, ...tiers.unchanged, ...tiers.rest] : (page.states ?? []);
  const states = listed.filter((s) => only === null || only.has(s.key));
  if (states.length === 0) return null;
  const sep = page.entry.includes("?") ? "&" : "?";
  const split =
    tiers && tiers.changed.length > 0
      ? { changed: tiers.changed, unchanged: [...tiers.unchanged, ...tiers.rest] }
      : null;

  const linkFor = (st: { key: string; label: string }, kind: "plain" | "changed" | "unchanged") => (
    <li key={st.key}>
      <span className="design-state-n">{only?.get(st.key) ?? listed.findIndex((s) => s.key === st.key) + 1}</span>
      <a
        className={
          kind === "changed"
            ? "link design-state-changed"
            : kind === "unchanged"
              ? "link design-state-unchanged"
              : "link"
        }
        href={open(`${page.entry}${sep}state=${encodeURIComponent(st.key)}`)}
        target="_blank"
        rel="noopener"
        aria-label={
          kind === "changed"
            ? DESIGN.opensLabel(`${page.name}, ${st.label}, ${DESIGN.pages.changedIn(versionNum)}`)
            : DESIGN.opensLabel(`${page.name}, ${st.label}`)
        }
      >
        {kind === "changed" ? <span className="design-state-dot" aria-hidden="true" /> : null}
        {st.label}
      </a>
    </li>
  );

  if (!split) {
    return (
      <ul className="design-page-states" aria-label={DESIGN.pages.statesLabel(page.name)}>
        {states.map((st) => linkFor(st, unchangedPage ? "unchanged" : "plain"))}
      </ul>
    );
  }

  return (
    <div className="design-page-state-groups">
      <div className="design-state-group">
        <span className="design-state-group-label is-changed">{DESIGN.pages.changedStates}</span>
        <ul className="design-page-states" aria-label={`${DESIGN.pages.statesLabel(page.name)}, ${DESIGN.pages.changedIn(versionNum)}`}>
          {split.changed.map((st) => linkFor(st, "changed"))}
        </ul>
      </div>
      {split.unchanged.length > 0 && only === null ? (
        <div className="design-state-group">
          <span className="design-state-group-label">{DESIGN.pages.unchanged}</span>
          <ul className="design-page-states" aria-label={`${DESIGN.pages.statesLabel(page.name)}, ${DESIGN.pages.unchanged}`}>
            {split.unchanged.map((st) => linkFor(st, "unchanged"))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

export function DesignBuildView({
  project,
  build,
  manifest,
  versions,
  onOpenVersion,
  initialVersionsOpen = false,
  initialAll = false,
  share,
  busy = false,
  onShare,
  refused = false,
  failed = false,
  origin = null,
  frameOf,
  timeZone,
  now,
}: DesignBuildViewProps) {
  const f = DESIGN.facts;
  const V = DESIGN.version;
  const title = roundTitle(build);
  const commit = shortCommit(build.commit);

  const versionList = versions && versions.length > 1 ? versions : null;
  const currentVersion = versionList?.find((v) => v.id === build.id) ?? null;
  const singleVersion = versions && versions.length === 1 && versions[0].id === build.id ? versions[0] : null;
  const newestVersion = versionList ? versionList[versionList.length - 1] : null;
  const versionNum = currentVersion?.n ?? singleVersion?.n ?? build.version?.n ?? null;
  const earlier =
    currentVersion !== null && newestVersion !== null && currentVersion.n < newestVersion.n;
  const isFirstVersion =
    (versionNum !== null && versionNum <= 1) || (versionList === null && versionNum === null && !build.revises);
  const effectiveChanges = isFirstVersion ? null : (build.changes ?? null);

  const [verMenu, setVerMenu] = useState(initialVersionsOpen);
  const verMenuId = useId();
  const verButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!verMenu) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setVerMenu(false);
      verButton.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [verMenu]);

  const closeVersions = () => {
    setVerMenu(false);
    verButton.current?.focus();
  };

  const all = manifest.pages ?? [];
  const round = roundPages(manifest);
  const pages = round ?? all;
  const partitioned = partitionPagesByChanges(pages, effectiveChanges);
  const steps = changedSteps(pages, manifest.round?.states, effectiveChanges);
  const [shownOnly, setShownOnly] = useState(!initialAll);
  const only = steps !== null && shownOnly;
  const options = shownOptions(manifest);
  const optionsOnly = round !== null && round.length === 0;
  // Pass `exact=1` when opening pages from an explicitly selected earlier version so the design host keeps that version.
  const open = (path: string) => designOpenHref(project, build.id, path, { exact: earlier });
  const frame =
    frameOf ??
    (origin
      ? (d: DesignOptions["directions"][number]) => (
          <DirectionFrame src={`${origin}${d.entry}`} title={d.label} origin={origin} />
        )
      : null);
  const shareUrl = !build.private && !refused && share.on ? share.url : null;

  const renderPageRow = (p: DesignManifestPage, unchanged: boolean) => (
    <li
      key={p.entry}
      className={[
        "row",
        "design-page",
        shareUrl ? "has-copy" : "",
        unchanged ? "is-unchanged" : "",
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <div className="design-page-name">
        <span className="design-page-n">{pages.indexOf(p) + 1}</span>
        <a
          className="link-strong"
          href={open(p.entry)}
          target="_blank"
          rel="noopener"
          aria-label={DESIGN.opensLabel(p.name)}
        >
          {p.name}
        </a>
      </div>
      {p.route ? <span className="mono meta">{p.route}</span> : null}
      {shareUrl ? <CopyPageLink text={pageShareUrl(shareUrl, p.entry)} page={p.name} /> : null}
      <PageStates
        page={p}
        open={open}
        changes={unchanged ? null : effectiveChanges}
        versionNum={versionNum}
        unchangedPage={unchanged}
        roundNamed={manifest.round?.states?.[p.entry]}
        only={
          only && steps
            ? new Map(steps.changed.flatMap((s, i) => (s.entry === p.entry ? [[s.state, i + 1] as const] : [])))
            : null
        }
      />
    </li>
  );

  return (
    <div className="column">
      <header className="page-top">
        <BackRow project={project} />
        <div className="page-head">
          <h1 className={title.fallback ? "mono" : undefined}>{title.text}</h1>
          {versionList && currentVersion && newestVersion ? (
            <div className="design-ver">
              <button
                ref={verButton}
                type="button"
                className={buttonClass("default", "design-ver-btn")}
                aria-haspopup="true"
                aria-expanded={verMenu}
                aria-controls={verMenu ? verMenuId : undefined}
                aria-label={V.openLabel(currentVersion.n, newestVersion.n)}
                onClick={() => setVerMenu((o) => !o)}
              >
                <span>{V.position(currentVersion.n, newestVersion.n)}</span>
                {earlier ? <Badge>{V.earlier}</Badge> : null}
                <span className="chev" aria-hidden="true" />
              </button>
              {verMenu ? (
                <>
                  <div className="menu-scrim" aria-hidden="true" onClick={closeVersions} />
                  <div id={verMenuId} className="menu at-end design-ver-menu" role="group" aria-label={V.title}>
                    <p className="menu-title">{V.title}</p>
                    <div className="menu-list">
                      {[...versionList].reverse().map((v) => {
                        const stats = v.n > 1 ? changeStats(v.changes) : null;
                        const isNewest = v.n === newestVersion.n;
                        const isCurrent = v.id === build.id;
                        const href = designHref(project, v.id, { exact: !isNewest });
                        return (
                          <a
                            key={v.id}
                            className="menu-item"
                            href={href}
                            aria-current={isCurrent ? "true" : undefined}
                            onClick={
                              onOpenVersion
                                ? (e) => {
                                    e.preventDefault();
                                    setVerMenu(false);
                                    onOpenVersion(v.id);
                                  }
                                : undefined
                            }
                          >
                            <span className="menu-check" aria-hidden="true" />
                            <span className="menu-name design-ver-name">
                              {V.name(v.n)}
                              {isNewest ? <Badge>{V.newest}</Badge> : null}
                              {v.signed ? <Badge>{V.signed}</Badge> : null}
                            </span>
                            {typeof v.notes === "number" ? (
                              <span className="menu-end">{V.notes(v.notes)}</span>
                            ) : null}
                            <span className="menu-sub">
                              <time dateTime={v.at}>{when(v.at, { now })}</time>
                              {stats ? ` · ${V.changedSummary(stats.pages, stats.states)}` : ""}
                            </span>
                          </a>
                        );
                      })}
                    </div>
                  </div>
                </>
              ) : null}
            </div>
          ) : null}
        </div>

        {earlier && currentVersion && newestVersion ? (
          <div className="design-earlier" role="status">
            <p className="design-earlier-text">
              <span className="strong">{V.earlierNotice(currentVersion.n, newestVersion.n)}</span>
              <span className="dim"> · {V.earlierRest}</span>
            </p>
            <ButtonLink
              href={designHref(project, newestVersion.id)}
              onClick={
                onOpenVersion
                  ? (e) => {
                      e.preventDefault();
                      onOpenVersion(newestVersion.id);
                    }
                  : undefined
              }
            >
              {V.openNewest(newestVersion.n)}
            </ButtonLink>
          </div>
        ) : null}

        <div className="design-head">
          <dl className="facts">
            {commit ? (
              <div className="fact">
                <dt>{f.commit}</dt>
                <dd className="mono">{commit}</dd>
              </div>
            ) : null}
            <div className="fact">
              <dt>{f.branch}</dt>
              <dd>{build.branch ?? "—"}</dd>
            </div>
            <div className="fact">
              <dt>{f.tree}</dt>
              <dd>{build.dirty ? DESIGN.dirty : DESIGN.clean}</dd>
            </div>
            <div className="fact">
              <dt>{f.recording}</dt>
              <dd>{recordingWord(build)}</dd>
            </div>
            <div className="fact">
              <dt>{f.size}</dt>
              <dd>
                {bytes(build.size)} · {DESIGN.files(build.files)}
              </dd>
            </div>
            <div className="fact">
              <dt>{f.published}</dt>
              <dd>
                <time dateTime={build.published_at}>{at(build.published_at, { timeZone, now })}</time>
              </dd>
            </div>
          </dl>
          <dl className="facts">
            <div className="fact design-share">
              <dt>{DESIGN.share.label}</dt>
              <dd>
                {build.private || refused ? (
                  <p className="design-share-line">
                    {DESIGN.share.refused(build.recording ?? DESIGN.private)}
                  </p>
                ) : share.on && share.url ? (
                  <div className="design-share-on">
                    <Copy text={share.url} label={DESIGN.share.copyLabel} />
                    <Button
                      busy={busy}
                      busyLabel={DESIGN.share.turningOff}
                      disabled={busy}
                      onClick={() => onShare?.(false)}
                    >
                      {DESIGN.share.turnOff}
                    </Button>
                  </div>
                ) : (
                  <div className="cluster gap-3">
                    <span className="design-share-line">{DESIGN.share.off}</span>
                    <Button
                      busy={busy}
                      busyLabel={DESIGN.share.turningOn}
                      disabled={busy}
                      onClick={() => onShare?.(true)}
                    >
                      {DESIGN.share.turnOn}
                    </Button>
                  </div>
                )}
                {failed && !build.private && !refused ? (
                  <FieldError role="alert">{DESIGN.share.failed}</FieldError>
                ) : null}
              </dd>
            </div>
          </dl>
        </div>
      </header>

      {options ? (
        <Section aria-labelledby="design-options">
          <SectionHead>
            <h2 id="design-options">{options.name ?? DESIGN.options.title}</h2>
            <p className="meta">{DESIGN.options.count(options.directions.length)}</p>
          </SectionHead>
          <div className="design-directions">
            {options.directions.map((d) => (
              <figure key={d.key} className="design-direction">
                <figcaption className="design-direction-head">
                  <a
                    className="link-strong"
                    href={open(d.entry)}
                    target="_blank"
                    rel="noopener"
                    aria-label={DESIGN.opensLabel(d.label)}
                  >
                    {d.label}
                  </a>
                </figcaption>
                {frame ? <div className="design-frame">{frame(d)}</div> : null}
              </figure>
            ))}
          </div>
        </Section>
      ) : null}

      <Section aria-labelledby="design-pages">
        <SectionHead>
          <h2 id="design-pages">
            {round ? DESIGN.pages.round : DESIGN.pages.title}
          </h2>
          <p className="meta">
            {optionsOnly
              ? DESIGN.pages.optionsOnly
              : partitioned
                ? DESIGN.pages.countChanged(pages.length, partitioned.changed.length, versionNum)
                : DESIGN.pages.count(pages.length)}
          </p>
          {steps ? (
            <Shown changed={steps.changed.length} all={steps.all} only={only} onPick={setShownOnly} />
          ) : null}
        </SectionHead>
        {optionsOnly ? null : (
          <Panel>
            {partitioned ? (
              <div className="design-pages">
                <p className="design-pages-group is-changed">{DESIGN.pages.changedIn(versionNum)}</p>
                <ul className="design-pages-list">
                  {partitioned.changed.map((p) => renderPageRow(p, false))}
                </ul>
                {partitioned.unchanged.length > 0 && !only ? (
                  <>
                    <p className="design-pages-group">{DESIGN.pages.unchanged}</p>
                    <ul className="design-pages-list">
                      {partitioned.unchanged.map((p) => renderPageRow(p, true))}
                    </ul>
                  </>
                ) : null}
              </div>
            ) : (
              <ul className="design-pages">
                {pages.map((p) => renderPageRow(p, false))}
              </ul>
            )}
          </Panel>
        )}
      </Section>
    </div>
  );
}

/** A build that is gone (the API's 404: deleted with the CLI, or never this project's): the way back and one line. */
export function DesignBuildGone({ project, projectName }: { project: string; projectName: string }) {
  return (
    <div className="column">
      <header className="page-top">
        <BackRow project={project} />
        <StateBlock
          state={{
            title: DESIGN.gone.title,
            text: DESIGN.gone.text(projectName),
            actions: [],
            reference: null,
          }}
        />
      </header>
    </div>
  );
}
