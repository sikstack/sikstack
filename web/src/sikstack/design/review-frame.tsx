"use client";

/**
 * The design review frame: sikstack's own chrome around one page of a design build,
 * the same for every product's build. Above the design, one calm bar (one control high in a wide window, two in a
 * narrow one, whatever the page's state count; Hide takes it away, and a small tab on the design's top edge brings
 * it back): the round title (clean mono fallback when untitled), the round's pages (a sheet lists them in review
 * order, grouped into Changed in vN vs Unchanged on v2+) and, on a page with states, its states in one dropdown:
 * the pill of the state on screen opens the Shell's menu of the page's states (Changed in vN -> Unchanged in this
 * round / Unchanged -> Not in this round on v2+). From version 2 the bar and the sheet offer `Changed` or `All`
 * (`./shown.tsx`): `Changed`, on at the start, steps through what the version changed from page to page and lists only
 * that; opening anything unchanged is `All` until the reviewer picks `Changed` again. The bar also holds the version
 * switcher (with a compact earlier-version strip below the bar when inspecting an earlier version).
 */
import {
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type FocusEvent,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";

import { when } from "@/lib/format";
import { Badge, Button, ButtonLink, Say } from "@/sikstack/ui";

import {
  changeStats,
  isPageChanged,
  partitionPagesByChanges,
  type DesignChanges,
  type DesignManifestPage,
} from "./model";
import {
  changedSteps,
  firstState,
  nearestChange,
  reach,
  REVIEW,
  stateTiers,
  type PageState,
  type ReviewAway,
  type ReviewVersion,
  type RoundStates,
} from "./review-model";
import { Shown } from "./shown";

/** A design's versions, and the one on screen. */
export interface ReviewVersions {
  /** Oldest first. */
  list: ReviewVersion[];
  open: number;
  /** The frame's own address on a version. */
  hrefOf: (n: number) => string;
  onOpen: (n: number) => void;
}

export interface ReviewFrameProps {
  /** Human-readable round title (or `Build <short commit>` fallback when untitled). */
  title?: string | null;
  /** True when `title` is a commit fallback rather than a human-readable round title. */
  titleFallback?: boolean;
  /** The pages the frame moves between, in review order, and whether they are a round's. */
  pages: DesignManifestPage[];
  round: boolean;
  /** The states the round names, by page entry, each in the round's order (`manifest.round.states`). */
  roundStates?: RoundStates | null;
  /** Per-version delta vs the previous version; null on v1 or when no diff data exists. */
  changes?: DesignChanges | null;
  open: { entry: string; state: string | null };
  hrefOf: (entry: string, state: string | null) => string;
  srcOf: (entry: string, state: string | null) => string;
  onOpen: (entry: string, state: string | null) => void;
  versions?: ReviewVersions | null;
  drawn?: (path: string) => boolean;
  now: number;
  initial?: {
    drawer?: boolean;
    /** Everything from the start, in place of what the version changed. */
    all?: boolean;
    states?: boolean;
    versions?: boolean;
    away?: ReviewAway;
    hidden?: boolean;
  };
  onFramed?: (doc: Document) => void;
}

const NONE_DRAWN = () => false;

export const SWITCH_LIMIT = 1000;
const standing = new WeakSet<Document>();

export async function switchInPlace(
  win: Window,
  entry: string,
  key: string,
  { limit = SWITCH_LIMIT, cancelled }: { limit?: number; cancelled?: () => boolean } = {},
): Promise<boolean> {
  const until = Date.now() + limit;
  let doc: Document;
  let hist: History;
  try {
    doc = win.document;
    hist = win.history;
    if (entry.includes("?") || decodeURI(win.location.pathname) !== entry || doc.readyState !== "complete") return false;
  } catch {
    return false;
  }
  const live = () => {
    try {
      return win.document === doc && !cancelled?.();
    } catch {
      return false;
    }
  };
  const root = () => doc.querySelector("[data-design-states]");
  const pill = () =>
    (Array.from(root()?.children ?? []).find((c) => c.tagName === "BUTTON") as HTMLElement | undefined) ?? null;
  const button = () =>
    (Array.from(root()?.querySelectorAll("[data-design-state]") ?? []).find(
      (b) => b.getAttribute("data-design-state") === key,
    ) as HTMLElement | undefined) ?? null;
  const shows = () => {
    try {
      return (
        new URLSearchParams(win.location.search).get("state") === key &&
        doc.querySelector("[data-design-current]")?.getAttribute("data-design-current") === key
      );
    } catch {
      return false;
    }
  };
  const wait = async <T,>(get: () => T | null | false): Promise<T | null> => {
    for (;;) {
      if (!live()) return null;
      const got = get();
      if (got) return got;
      if (Date.now() >= until) return null;
      await new Promise((r) => setTimeout(r, 16));
    }
  };

  if (shows()) return true;
  if (!root()) return false;
  if (!standing.has(doc)) {
    standing.add(doc);
    hist.pushState = (data, unused, url) => hist.replaceState(data, unused, url);
  }
  const length = hist.length;
  let pick = button();
  if (!pick) {
    const p = pill();
    if (!p) return false;
    if (p.getAttribute("aria-expanded") !== "true") p.click();
    pick = await wait(button);
    if (!pick) return false;
  }
  pick.click();
  if (!(await wait(shows))) return false;
  const p = pill();
  if (p?.getAttribute("aria-expanded") === "true") p.click();
  return live() && hist.length === length;
}

export function ReviewFrame({
  title,
  titleFallback = false,
  pages,
  round,
  roundStates,
  changes = null,
  open,
  hrefOf,
  srcOf,
  onOpen,
  versions,
  drawn = NONE_DRAWN,
  now,
  initial,
  onFramed,
}: ReviewFrameProps) {
  const uid = useId();
  const V = REVIEW.versions;
  const roundLabel = typeof title === "string" && title.trim() !== "" ? title.trim() : null;
  // The version on screen, among the design's versions: only a design published more than once has the control.
  const versionList = versions && versions.list.length > 1 ? versions.list : null;
  const version = versionList ? (versions?.open ?? null) : null;
  const newest = versionList ? versionList[versionList.length - 1].n : null;
  const earlier = version !== null && newest !== null && version < newest;
  const effectiveChanges = version !== null && version > 1 ? changes : null;
  const sheetTitle = `${uid}sheet`;
  const changedTitle = `${uid}changed`;
  const roundTitleId = `${uid}round`;
  const restTitle = `${uid}rest`;
  const at = Math.max(0, pages.findIndex((p) => p.entry === open.entry));
  const page = pages[at];
  const states = page.states ?? [];

  // Per-version state tiers harmonized with round scope.
  const tiers = stateTiers(states, roundStates?.[page.entry], effectiveChanges?.states?.[page.entry]);
  const primary = tiers ? [...tiers.changed, ...tiers.unchanged] : states;
  const listed = tiers ? [...primary, ...tiers.rest] : states;
  const listAt = listed.findIndex((s) => s.key === open.state);
  const onScreen = listAt < 0 ? null : listed[listAt];
  const outside = tiers !== null && tiers.hasRound && onScreen !== null && tiers.rest.includes(onScreen);
  const isCurrentChanged = tiers !== null && onScreen !== null && tiers.changed.includes(onScreen);
  const walk = tiers ? (outside ? tiers.rest : primary) : states;
  const stateAt = walk.findIndex((s) => s.key === open.state);

  // What changed alone, or everything. Opening anything unchanged, whatever the way there, is `All` from then on, so a
  // step never turns `Changed` on by itself and the bar and the sheet always say the same.
  const [only, setOnly] = useState(!(initial?.all ?? false));
  const steps = changedSteps(pages, roundStates, effectiveChanges);
  const changeAt = steps ? steps.changed.findIndex((s) => s.entry === page.entry && s.state === open.state) : -1;
  if (only && steps && changeAt < 0) setOnly(false);
  const changedOnly = only && changeAt >= 0;
  const changeOf = (key: string | null) =>
    steps ? steps.changed.findIndex((s) => s.entry === page.entry && s.state === key) + 1 : 0;
  const line = changedOnly && steps ? steps.changed : walk.map((s) => ({ entry: open.entry, state: s.key }));
  const lineAt = changedOnly ? changeAt : stateAt;
  const stepBack = lineAt > 0 ? line[lineAt - 1] : null;
  const stepOn = lineAt < line.length - 1 ? line[lineAt + 1] : null;
  const src = srcOf(open.entry, open.state);

  // Per-version page drawer partitioning.
  const drawerPartition = partitionPagesByChanges(pages, effectiveChanges);
  const buildHasChanges = drawerPartition !== null;
  const openPageChanged = isPageChanged(page.entry, effectiveChanges);
  const pageIndexMap = useMemo(() => new Map(pages.map((p, i) => [p.entry, i])), [pages]);

  const [drawer, setDrawer] = useState(initial?.drawer ?? false);
  const [stMenu, setStMenu] = useState(initial?.states ?? false);
  const [verMenu, setVerMenu] = useState(initial?.versions ?? false);
  const [away, setAway] = useState<ReviewAway | null>(initial?.away ?? null);
  const [bar, setBar] = useState(!initial?.hidden);
  const [loads, setLoads] = useState(0);

  const frame = useRef<HTMLIFrameElement>(null);
  const [firstSrc] = useState(src);
  const sentTo = useRef(src);
  useEffect(() => {
    if (sentTo.current === src) return;
    sentTo.current = src;
    const win = frame.current?.contentWindow;
    if (!win) return;
    if (open.state === null) {
      win.location.replace(src);
      return;
    }
    let newer = false;
    const had = document.activeElement;
    void switchInPlace(win, open.entry, open.state, { cancelled: () => newer }).then((ok) => {
      if (!ok) {
        if (!newer) win.location.replace(src);
        return;
      }
      if (!(had instanceof HTMLElement) || had === frame.current || had === document.body) return;
      window.requestAnimationFrame(() =>
        window.requestAnimationFrame(() => {
          if (!newer && document.activeElement === frame.current && had.isConnected) had.focus({ preventScroll: true });
        }),
      );
    });
    return () => {
      newer = true;
    };
  }, [src, open.entry, open.state]);

  const hideButton = useRef<HTMLButtonElement>(null);
  const showButton = useRef<HTMLButtonElement>(null);
  const verButton = useRef<HTMLButtonElement>(null);
  const refocus = useRef(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const stButton = useRef<HTMLButtonElement>(null);
  const stList = useRef<HTMLDivElement>(null);
  const stFocus = useRef(false);
  const showBar = (on: boolean) => {
    refocus.current = true;
    setBar(on);
  };
  useEffect(() => {
    if (!refocus.current) return;
    refocus.current = false;
    (bar ? hideButton : showButton).current?.focus();
  }, [bar]);

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (drawer && !d.open) {
      d.showModal();
      d.querySelector<HTMLElement>("[aria-current]")?.focus();
    }
    if (!drawer && d.open) d.close();
  }, [drawer]);

  const go = (entry: string, state: string | null, keepSheet = false) => {
    if (!keepSheet) setDrawer(false);
    setStMenu(false);
    setAway(null);
    onOpen(entry, state);
  };
  // From the bar or the sheet (which stays open): `Changed` with nothing changed on screen goes to a change.
  const pickShown = (next: boolean) => {
    setOnly(next);
    if (!next || !steps || changeAt >= 0) return;
    const to = nearestChange(steps.changed, pages, page.entry);
    go(to.entry, to.state, true);
  };

  useEffect(() => {
    if (!stMenu) return;
    const box = stList.current;
    const current = box?.querySelector<HTMLElement>('[aria-current="true"]');
    if (box && current) {
      const partTitle = current.closest(".rf-pick-part")?.querySelector(".menu-title");
      if (partTitle) box.scrollTop += partTitle.getBoundingClientRect().top - box.getBoundingClientRect().top;
      const b = box.getBoundingClientRect();
      const c = current.getBoundingClientRect();
      if (c.top < b.top || c.bottom > b.bottom) box.scrollTop += c.top - b.top - (b.height - c.height) / 2;
    }
    if (!stFocus.current) return;
    stFocus.current = false;
    (current ?? box?.querySelector<HTMLElement>(".menu-item"))?.focus({ preventScroll: true });
  }, [stMenu]);

  useEffect(() => {
    if (!stMenu) return;
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setStMenu(false);
      stButton.current?.focus();
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [stMenu]);

  const toggleStates = () => {
    stFocus.current = !stMenu;
    setStMenu((o) => !o);
  };
  const closeStates = () => {
    setStMenu(false);
    stButton.current?.focus();
  };
  const pickState = (key: string) => {
    go(open.entry, key);
    stButton.current?.focus();
  };
  const onStatesKey = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (step === 0 && e.key !== "Home" && e.key !== "End") return;
    if (!stMenu) {
      if (step === 0) return;
      e.preventDefault();
      stFocus.current = true;
      return setStMenu(true);
    }
    const items = [...(stList.current?.querySelectorAll<HTMLElement>(".menu-item") ?? [])];
    if (items.length === 0) return;
    e.preventDefault();
    const on = items.indexOf(document.activeElement as HTMLElement);
    const to =
      e.key === "Home" ? 0 : e.key === "End" ? items.length - 1 : on < 0 ? Math.max(0, listAt) : on + step;
    items[Math.min(items.length - 1, Math.max(0, to))].focus();
  };
  const onStatesBlur = (e: FocusEvent<HTMLDivElement>) => {
    const next = e.relatedTarget;
    if (stMenu && next instanceof Node && !e.currentTarget.contains(next)) setStMenu(false);
  };

  const closeVersions = () => {
    setVerMenu(false);
    verButton.current?.focus();
  };
  useEffect(() => {
    if (!verMenu) return;
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setVerMenu(false);
      verButton.current?.focus();
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [verMenu]);
  const openVersion = (n: number) => {
    setVerMenu(false);
    setAway(null);
    versions?.onOpen(n);
  };

  const follow = useRef(onOpen);
  useLayoutEffect(() => {
    follow.current = onOpen;
  });
  useEffect(() => {
    const doc = frame.current?.contentDocument;
    const win = frame.current?.contentWindow;
    if (!doc || !win) return;
    const click = (e: Event) => {
      const hit = e.target as Element | null;
      const link = hit && hit.nodeType === 1 ? (hit.closest("a[href]") as HTMLAnchorElement | null) : null;
      if (!link) return setAway(null);
      const to = reach(
        link.href,
        win.location.href,
        { entry: open.entry, state: open.state },
        pages,
        drawn,
        roundStates,
        effectiveChanges,
      );
      if (to.kind === "own") return setAway(null);
      e.preventDefault();
      e.stopPropagation();
      if (to.kind === "page") {
        setAway(null);
        return follow.current(to.entry, to.state);
      }
      const words = (link.getAttribute("aria-label") ?? link.textContent ?? "").replace(/\s+/g, " ").trim();
      setAway({ kind: to.kind, label: words === "" ? null : words.length > 40 ? `${words.slice(0, 39)}…` : words, where: to.where });
    };
    doc.addEventListener("click", click, true);
    return () => doc.removeEventListener("click", click, true);
  }, [loads, open.entry, open.state, pages, drawn, roundStates, effectiveChanges]);

  const first = (p: DesignManifestPage) => firstState(p, roundStates, effectiveChanges);

  const stateItem = (s: PageState, n: number | null, changed = false) => (
    <a
      key={s.key}
      className={changed ? "menu-item is-changed" : "menu-item"}
      href={hrefOf(open.entry, s.key)}
      aria-current={s.key === open.state ? "true" : undefined}
      onClick={(e) => {
        e.preventDefault();
        pickState(s.key);
      }}
    >
      <span className="menu-check" aria-hidden="true" />
      <span className="menu-name rf-state-name">
        {changed ? <span className="rf-dot" aria-hidden="true" /> : null}
        <span>{s.label}</span>
      </span>
      {n === null ? null : (
        <span className="menu-end" aria-hidden="true">
          {n}
        </span>
      )}
    </a>
  );

  const renderDrawerPage = (p: DesignManifestPage, isChanged: boolean) => {
    const idx = pageIndexMap.get(p.entry) ?? 0;
    const changedStateCount = effectiveChanges?.states?.[p.entry]?.length ?? 0;
    return (
      <li key={p.entry}>
        <a
          className={isChanged ? "rf-page is-changed" : drawerPartition ? "rf-page is-unchanged" : "rf-page"}
          href={hrefOf(p.entry, first(p))}
          aria-current={idx === at ? "page" : undefined}
          onClick={(e) => {
            e.preventDefault();
            go(p.entry, idx === at ? open.state : first(p));
          }}
        >
          <span className="rf-page-pill">
            <span className="rf-page-n">{idx + 1}</span>
            <span className="rf-page-name">{p.name}</span>
            {isChanged ? (
              <span className="rf-page-states is-changed">
                <span className="rf-dot" aria-hidden="true" />
                {changedStateCount > 0
                  ? REVIEW.pages.changedStates(changedStateCount)
                  : REVIEW.pages.changed}
              </span>
            ) : p.states && p.states.length > 0 ? (
              <span className="rf-page-states">{REVIEW.pages.states(p.states.length)}</span>
            ) : null}
          </span>
        </a>
      </li>
    );
  };

  return (
    <div
      className="app rf"
      data-has-round={roundLabel ? "" : undefined}
      data-earlier-bar={bar && earlier ? "" : undefined}
    >
      {bar ? (
        <header className="rf-bar">
          {roundLabel ? (
            <div className="rf-round" title={roundLabel}>
              <span className={titleFallback ? "rf-round-name mono" : "rf-round-name"}>{roundLabel}</span>
              <span className="rf-round-sep" aria-hidden="true">/</span>
            </div>
          ) : null}
          <h1 className="rf-title">
            <button
              type="button"
              className="rf-switch"
              aria-haspopup="dialog"
              aria-expanded={drawer}
              aria-label={REVIEW.pages.openLabel(page.name, at + 1, pages.length)}
              onClick={() => setDrawer(true)}
            >
              <span className="rf-list" aria-hidden="true" />
              <span className="rf-switch-name">{page.name}</span>
              <span className="rf-pos">{REVIEW.pages.position(at + 1, pages.length)}</span>
            </button>
          </h1>
          {states.length > 0 || steps ? (
            <div className="rf-pick">
              {(changedOnly ? line : states).length > 1 ? (
                <div className="rf-pick-steps">
                  <button
                    type="button"
                    className="rf-pick-step"
                    aria-label={changedOnly ? REVIEW.states.previousChange : REVIEW.states.previous}
                    aria-disabled={stepBack === null}
                    onClick={() => (stepBack ? go(stepBack.entry, stepBack.state) : undefined)}
                  >
                    <span className="rf-chev is-back" aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    className="rf-pick-step"
                    aria-label={changedOnly ? REVIEW.states.nextChange : REVIEW.states.next}
                    aria-disabled={stepOn === null}
                    onClick={() => (stepOn ? go(stepOn.entry, stepOn.state) : undefined)}
                  >
                    <span className="rf-chev" aria-hidden="true" />
                  </button>
                </div>
              ) : null}
              {states.length > 0 ? (
                <div className="rf-pick-anchor" onKeyDown={onStatesKey} onBlur={onStatesBlur}>
                  <button
                    ref={stButton}
                    type="button"
                    className="rf-pick-btn"
                    aria-expanded={stMenu}
                    aria-label={
                      onScreen === null
                        ? REVIEW.states.group(page.name)
                        : changedOnly
                          ? REVIEW.states.openLabelChange(page.name, onScreen.label, lineAt + 1, line.length)
                          : outside
                            ? REVIEW.states.openLabelRest(page.name, onScreen.label)
                            : isCurrentChanged
                              ? REVIEW.states.openLabelChanged(page.name, onScreen.label, stateAt + 1, walk.length, version)
                              : REVIEW.states.openLabel(page.name, onScreen.label, stateAt + 1, walk.length)
                    }
                    onClick={toggleStates}
                  >
                    <span className="rf-pick-pill">
                      <span className="rf-pick-name">{onScreen === null ? "—" : onScreen.label}</span>
                      <span className="rf-chev is-down" aria-hidden="true" />
                    </span>
                  </button>
                  {stMenu ? (
                    <>
                      <div className="menu-scrim" aria-hidden="true" onClick={closeStates} />
                      <div className="menu rf-pick-menu" role="group" aria-label={REVIEW.states.group(page.name)}>
                        {tiers ? (
                          <div ref={stList} className="menu-list">
                            {tiers.changed.length > 0 ? (
                              <>
                                <div className="rf-pick-part is-changed" role="group" aria-labelledby={changedTitle}>
                                  <p id={changedTitle} className="menu-title is-changed">
                                    {REVIEW.states.changedIn(version)}
                                  </p>
                                  {tiers.changed.map((s, i) => stateItem(s, changedOnly ? changeOf(s.key) : i + 1, true))}
                                </div>
                                {tiers.unchanged.length > 0 && !changedOnly ? (
                                  <div className="rf-pick-part is-unchanged" role="group" aria-labelledby={roundTitleId}>
                                    <p id={roundTitleId} className="menu-title">
                                      {tiers.hasRound ? REVIEW.states.unchangedRound : REVIEW.states.unchanged}
                                    </p>
                                    {tiers.unchanged.map((s, i) => stateItem(s, tiers.changed.length + i + 1, false))}
                                  </div>
                                ) : null}
                              </>
                            ) : (
                              <div className="rf-pick-part" role="group" aria-labelledby={roundTitleId}>
                                <p id={roundTitleId} className="menu-title">
                                  {REVIEW.states.round}
                                </p>
                                {tiers.unchanged.map((s, i) => stateItem(s, changedOnly ? changeOf(s.key) : i + 1, false))}
                              </div>
                            )}
                            {tiers.rest.length > 0 && !changedOnly ? (
                              <div className="rf-pick-part is-rest" role="group" aria-labelledby={restTitle}>
                                <p id={restTitle} className="menu-title">
                                  {REVIEW.states.rest}
                                </p>
                                {tiers.rest.map((s) => stateItem(s, null, false))}
                              </div>
                            ) : null}
                          </div>
                        ) : (
                          <>
                            <p className="menu-title">
                              {buildHasChanges && !openPageChanged ? REVIEW.states.titleUnchanged(version) : REVIEW.states.title}
                            </p>
                            <div ref={stList} className="menu-list">
                              {states.map((s, i) => stateItem(s, changedOnly ? changeOf(s.key) : i + 1, false))}
                            </div>
                          </>
                        )}
                      </div>
                    </>
                  ) : null}
                </div>
              ) : null}
              {line.length > 0 ? (
                <span className="rf-pos rf-pick-pos" aria-hidden="true">
                  {outside && !changedOnly ? REVIEW.states.rest : REVIEW.states.position(lineAt + 1, line.length)}
                </span>
              ) : null}
              {steps ? (
                <Shown
                  className="rf-shown"
                  changed={steps.changed.length}
                  all={steps.all}
                  only={changedOnly}
                  onPick={pickShown}
                />
              ) : null}
              {isCurrentChanged && !changedOnly ? (
                <span className="rf-changed-cue" aria-hidden="true">
                  <span className="rf-dot" />
                  {REVIEW.states.changedCue}
                </span>
              ) : null}
              <p className="sr-only" role="status">
                {changedOnly
                  ? REVIEW.states.nowChange(page.name, onScreen?.label ?? null, lineAt + 1, line.length)
                  : onScreen === null
                    ? ""
                    : outside
                      ? REVIEW.states.nowRest(onScreen.label)
                      : isCurrentChanged
                        ? REVIEW.states.nowChanged(onScreen.label, stateAt + 1, walk.length, version)
                        : REVIEW.states.now(onScreen.label, stateAt + 1, walk.length)}
              </p>
            </div>
          ) : null}
          {versionList && versions && version !== null && newest !== null ? (
            <div className="rf-ver">
              <button
                ref={verButton}
                type="button"
                className="rf-btn rf-ver-btn"
                data-earlier={earlier ? "" : undefined}
                aria-haspopup="true"
                aria-expanded={verMenu}
                aria-label={V.openLabel(version, newest)}
                onClick={() => setVerMenu((o) => !o)}
              >
                <span aria-hidden="true">
                  <span className="rf-ver-word">{V.word} </span>
                  <span className="rf-ver-short">{V.short}</span>
                  {V.position(version, newest)}
                </span>
                {earlier ? <Badge>{V.earlier}</Badge> : null}
                <span className="rf-chev is-down" aria-hidden="true" />
              </button>
              {verMenu ? (
                <>
                  <div className="menu-scrim" aria-hidden="true" onClick={closeVersions} />
                  <div className="menu at-end rf-ver-menu" role="group" aria-label={V.title}>
                    <p className="menu-title">{V.title}</p>
                    <div className="menu-list">
                      {[...versionList].reverse().map((v) => {
                        const stats = v.n > 1 ? changeStats(v.changes) : null;
                        const diffTitle =
                          typeof v.title === "string" && v.title.trim() !== "" && v.title.trim() !== roundLabel
                            ? v.title.trim()
                            : null;
                        const parts = (
                          <>
                            <span className="menu-check" aria-hidden="true" />
                            <span className="menu-name rf-ver-name">
                              {V.name(v.n)}
                              {v.n === newest ? <Badge>{V.newest}</Badge> : null}
                            </span>
                            {v.closed ? <span className="menu-end">{V.notShared}</span> : null}
                            <span className="menu-sub">
                              <time dateTime={v.at}>{when(v.at, { now })}</time>
                              {stats ? ` · ${V.changedSummary(stats.pages, stats.states)}` : ""}
                              {diffTitle ? ` · ${diffTitle}` : ""}
                            </span>
                          </>
                        );
                        return v.closed && v.n !== version ? (
                          <span key={v.n} className="menu-item" aria-disabled="true">
                            {parts}
                          </span>
                        ) : (
                          <a
                            key={v.n}
                            className="menu-item"
                            href={versions.hrefOf(v.n)}
                            aria-current={v.n === version ? "true" : undefined}
                            onClick={(e) => {
                              e.preventDefault();
                              openVersion(v.n);
                            }}
                          >
                            {parts}
                          </a>
                        );
                      })}
                    </div>
                  </div>
                </>
              ) : null}
            </div>
          ) : null}
          <div className="rf-end">
            <button ref={hideButton} type="button" className="rf-btn" onClick={() => showBar(false)}>
              {REVIEW.bar.hide}
            </button>
          </div>
        </header>
      ) : null}

      {bar && earlier && version !== null && newest !== null ? (
        <div className="rf-earlier-bar" role="status">
          <p className="rf-earlier-text">
            <span className="strong">{V.earlierLine(version, newest)}</span>
            <span className="dim"> · {V.earlierRest}</span>
          </p>
          {versions && !versionList?.find((v) => v.n === newest)?.closed ? (
            <ButtonLink
              href={versions.hrefOf(newest)}
              onClick={(e) => {
                e.preventDefault();
                openVersion(newest);
              }}
            >
              {V.openNewest(newest)}
            </ButtonLink>
          ) : null}
        </div>
      ) : null}

      <div className="rf-stage">
        <iframe
          ref={frame}
          className="rf-design"
          title={REVIEW.frameTitle(page.name)}
          src={firstSrc}
          data-src={src}
          onLoad={(e) => {
            const doc = e.currentTarget.contentDocument;
            if (doc) onFramed?.(doc);
            setLoads((n) => n + 1);
          }}
        />
        {!bar ? (
          <button
            ref={showButton}
            type="button"
            className="rf-show"
            data-ver={earlier ? "" : undefined}
            aria-label={earlier && version !== null && newest !== null ? V.showLabel(version, newest) : REVIEW.bar.show}
            title={REVIEW.bar.show}
            onClick={() => showBar(true)}
          >
            {earlier && version !== null && newest !== null ? (
              <span className="rf-show-ver" aria-hidden="true">
                {V.word} {V.position(version, newest)}
              </span>
            ) : null}
            <span className="rf-chev is-down" aria-hidden="true" />
          </button>
        ) : null}
        <div className="rf-away-region" role="status">
          {away ? (
            <div className="rf-away">
              <Say
                className="rf-away-say"
                state="idle"
                word={REVIEW.away[away.kind]}
                rest={
                  <span className="rf-away-where">{away.label ? `${away.label} · ${away.where}` : away.where}</span>
                }
              />
              <Button variant="quiet" onClick={() => setAway(null)}>
                {REVIEW.away.dismiss}
              </Button>
            </div>
          ) : null}
        </div>
      </div>

      <dialog
        ref={dialog}
        className="sheet rf-sheet"
        aria-labelledby={sheetTitle}
        onClose={() => setDrawer(false)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setDrawer(false);
        }}
      >
        <div className="sheet-head">
          <div className="rf-sheet-title">
            <h2 id={sheetTitle} className={titleFallback && roundLabel ? "mono" : undefined}>
              {roundLabel ?? (round ? REVIEW.pages.round : REVIEW.pages.all)}
            </h2>
            <span className="meta">
              {drawerPartition
                ? REVIEW.pages.countChanged(pages.length, drawerPartition.changed.length, version)
                : REVIEW.pages.count(pages.length)}
            </span>
          </div>
          <Button variant="quiet" onClick={() => setDrawer(false)}>
            {REVIEW.pages.close}
          </Button>
        </div>
        {drawerPartition ? (
          <div className="rf-pages-wrap">
            {steps ? (
              <Shown
                className="rf-sheet-shown"
                changed={steps.changed.length}
                all={steps.all}
                only={changedOnly}
                onPick={pickShown}
              />
            ) : null}
            <div className="rf-pages-part">
              <p className="menu-title is-changed">{REVIEW.pages.changedIn(version)}</p>
              <ol className="rf-pages">{drawerPartition.changed.map((p) => renderDrawerPage(p, true))}</ol>
            </div>
            {drawerPartition.unchanged.length > 0 && !changedOnly ? (
              <div className="rf-pages-part is-rest">
                <p className="menu-title">{REVIEW.pages.unchanged}</p>
                <ol className="rf-pages">{drawerPartition.unchanged.map((p) => renderDrawerPage(p, false))}</ol>
              </div>
            ) : null}
          </div>
        ) : (
          <ol className="rf-pages">{pages.map((p) => renderDrawerPage(p, false))}</ol>
        )}
      </dialog>
    </div>
  );
}
