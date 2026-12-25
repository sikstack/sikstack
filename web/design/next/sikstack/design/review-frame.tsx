"use client";

/**
 * The design review frame: sikstack's own chrome around one page of a design build, the same for every product's
 * build. Above the design, one calm bar (one control high in a wide window, two in a narrow one; Hide takes it away,
 * and a small tab on the design's top edge brings it back). A version is walked along one line at a time, and the
 * bar holds one count, the screen's place on it:
 * - its short line first: the path (`Path`), or, on a version without one, what it changed (`Changed`). The pill names
 *   the screen, page and state, and opens the line's screens under their pages.
 * - `All`, one press away at every width: every screen of the round, page by page. The pages open in a sheet and the
 *   page's states in the pill's menu, both in their own order.
 * The steps come before the names, so Next stays where it is while the names change under it. Opening a screen that is
 * not on the short line is `All` until the reviewer picks the short line again, which goes back to the place they left.
 * A person who comes from another version's path to a screen that is on no path here is told so, and starts this
 * version's path at its first screen: a place on one version's path means nothing on another's.
 * What a version changed is a mark wherever a screen is listed. The bar also holds the version switcher (with a
 * compact strip below the bar on an earlier version).
 */
import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type FocusEvent,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";

import { when } from "@/lib/format";
import { Badge, Button, ButtonLink, Say } from "@/sikstack/ui";

import { changeStats, isPageChanged, type DesignChanges, type DesignManifestPage } from "./model";
import {
  allSteps,
  firstState,
  lineParts,
  nearestChange,
  placeOf,
  reach,
  REVIEW,
  screenChanged,
  shortLine,
  stateTiers,
  type PageState,
  type ReviewAway,
  type ReviewStep,
  type ReviewVersion,
  type RoundStates,
} from "./review-model";
import { Shown } from "./shown";

/** A design's versions, and the one on screen. */
export interface ReviewVersions {
  /** Oldest first. */
  list: ReviewVersion[];
  open: number;
  /** The frame's own address on a version; `onPath`: the person leaves this one's path for it. */
  hrefOf: (n: number, onPath: boolean) => string;
  onOpen: (n: number, onPath: boolean) => void;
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
  /** The version's path, in the order to look: walked first, in place of what it changed, which is then only marked. */
  path?: readonly ReviewStep[] | null;
  /** The person was on another version's path when they came here (`FROM_PATH` in the address). */
  fromPath?: boolean;
  open: { entry: string; state: string | null };
  hrefOf: (entry: string, state: string | null) => string;
  srcOf: (entry: string, state: string | null) => string;
  onOpen: (entry: string, state: string | null) => void;
  versions?: ReviewVersions | null;
  drawn?: (path: string) => boolean;
  now: number;
  initial?: {
    drawer?: boolean;
    /** Everything from the start, in place of the short line. */
    all?: boolean;
    /** The place on the short line the reviewer left (from 0). */
    left?: number;
    /** The pill's list, open: the short line's screens, or the page's states. */
    list?: boolean;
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

/** Marks the ends of an open list that hold more than it shows (`data-more-start`, `data-more-end`): they fade, as the
 * Shell's rail does, so a list never looks complete when it is not. */
function useMore(list: { current: HTMLElement | null }, open: boolean) {
  useEffect(() => {
    const box = list.current;
    if (!open || !box) return;
    const mark = () => {
      box.toggleAttribute("data-more-start", box.scrollTop > 1);
      box.toggleAttribute("data-more-end", box.scrollTop + box.clientHeight < box.scrollHeight - 1);
    };
    mark();
    const watch = new ResizeObserver(mark);
    watch.observe(box);
    box.addEventListener("scroll", mark, { passive: true });
    return () => {
      watch.disconnect();
      box.removeEventListener("scroll", mark);
    };
  }, [list, open]);
}

export function ReviewFrame({
  title,
  titleFallback = false,
  pages,
  round,
  roundStates,
  changes = null,
  path = null,
  fromPath = false,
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
  const signed = versionList?.find((v) => v.n === version)?.signed ?? false;
  const sheetTitle = `${uid}sheet`;
  const roundTitleId = `${uid}round`;
  const restTitle = `${uid}rest`;
  const listId = `${uid}list`;
  const verListId = `${uid}versions`;
  const at = Math.max(0, pages.findIndex((p) => p.entry === open.entry));
  const page = pages[at];
  const states = page.states ?? [];

  const onScreen = states.find((s) => s.key === open.state) ?? null;
  const screen = onScreen ? `${page.name}, ${onScreen.label}` : page.name;
  const isChanged = screenChanged(open, effectiveChanges);

  // A stored round without a path may name some of a page's states: its menu lists those, then the page's others.
  const named = path ? null : roundStates;
  const tiers = stateTiers(states, named?.[page.entry], null);
  const outside = tiers !== null && onScreen !== null && tiers.rest.includes(onScreen);

  // The short line, or everything. Opening a screen that is not on it, whatever the way there, is `All` from then on, so
  // a step never turns it on by itself; `left` keeps the place to come back to.
  const short = shortLine(pages, path, named, effectiveChanges);
  const all = allSteps(pages, named);
  const shortAt = short ? placeOf(short.steps, open) : -1;
  const [onShort, setOnShort] = useState(!(initial?.all ?? false));
  if (onShort && short && shortAt < 0) setOnShort(false);
  const walked = onShort && shortAt >= 0 ? short : null;
  const onPath = walked?.kind === "path";
  const [left, setLeft] = useState(initial?.left ?? -1);
  if (walked && left !== shortAt) setLeft(shortAt);
  const line: readonly ReviewStep[] = walked
    ? walked.steps
    : outside && tiers
      ? tiers.rest.map((s) => ({ entry: page.entry, state: s.key }))
      : all;
  const lineAt = placeOf(line, open);
  const stepBack = lineAt > 0 ? line[lineAt - 1] : null;
  const stepOn = lineAt < line.length - 1 ? line[lineAt + 1] : null;
  const offRound = outside && !walked;
  // With a path, what changed chooses nothing: a page opens on its first state.
  const walkChanges = path ? null : effectiveChanges;
  const src = srcOf(open.entry, open.state);

  const changedPages = pages.filter((p) => isPageChanged(p.entry, effectiveChanges)).length;

  const [drawer, setDrawer] = useState(initial?.drawer ?? false);
  const [stMenu, setStMenu] = useState(initial?.list ?? false);
  const [verMenu, setVerMenu] = useState(initial?.versions ?? false);
  const [away, setAway] = useState<ReviewAway | null>(
    initial?.away ??
      (fromPath && walked?.kind !== "path"
        ? { kind: "off", label: null, where: path ? REVIEW.off.screen(version) : REVIEW.off.path(version) }
        : null),
  );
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
  const verList = useRef<HTMLDivElement>(null);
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

  const go = (entry: string, state: string | null) => {
    setDrawer(false);
    setStMenu(false);
    setAway(null);
    onOpen(entry, state);
  };
  // Back to the short line: the place left on it, else its first screen (a path) or the nearest change.
  const pickShort = (next: boolean) => {
    setOnShort(next);
    setStMenu(false);
    if (!next || !short) return;
    const to =
      short.steps[left] ??
      (short.kind === "changed" ? nearestChange(short.steps, pages, page.entry) : short.steps[0]);
    if (to.entry !== open.entry || to.state !== open.state) go(to.entry, to.state);
  };

  useEffect(() => {
    if (!stMenu) return;
    const box = stList.current;
    const current = box?.querySelector<HTMLElement>('[aria-current="true"]');
    if (box && current) {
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

  useMore(stList, stMenu);
  useMore(verList, verMenu);

  const toggleStates = () => {
    stFocus.current = !stMenu;
    setStMenu((o) => !o);
  };
  const closeStates = () => {
    setStMenu(false);
    stButton.current?.focus();
  };
  const pickScreen = (entry: string, state: string | null) => {
    go(entry, state);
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
      e.key === "Home" ? 0 : e.key === "End" ? items.length - 1 : on < 0 ? 0 : on + step;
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
    versions?.onOpen(n, onPath);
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
        named,
        walkChanges,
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
  }, [loads, open.entry, open.state, pages, drawn, named, walkChanges]);

  const first = (p: DesignManifestPage) => firstState(p, named, walkChanges);

  const changedMark = (word: string) => (
    <span className="rf-mark">
      <span className="rf-dot" aria-hidden="true" />
      {word}
    </span>
  );

  /** A screen of the pill's list: its place on the line first (the short line's), its marks at the end. */
  const screenItem = (step: ReviewStep, label: string, place: number | null, onPath: number | null = null) => {
    const changed = screenChanged(step, effectiveChanges) && walked?.kind !== "changed";
    return (
      <a
        key={`${step.entry} ${step.state}`}
        className="menu-item"
        href={hrefOf(step.entry, step.state)}
        aria-current={step.entry === open.entry && step.state === open.state ? "true" : undefined}
        onClick={(e) => {
          e.preventDefault();
          pickScreen(step.entry, step.state);
        }}
      >
        <span className="menu-check" aria-hidden="true" />
        <span className="menu-name rf-item">
          {place === null ? null : <span className="rf-item-n">{place}</span>}
          <span className="rf-item-name">{label}</span>
        </span>
        {changed || onPath !== null ? (
          <span className="menu-end rf-item-end">
            {changed ? changedMark(REVIEW.states.changed) : null}
            {onPath === null ? null : <span>{REVIEW.states.onPath(onPath)}</span>}
          </span>
        ) : null}
      </a>
    );
  };
  const stateItem = (s: PageState) => {
    const step = { entry: open.entry, state: s.key };
    const n = path ? placeOf(path, step) : -1;
    return screenItem(step, s.label, null, n < 0 ? null : n + 1);
  };

  const drawerPage = (p: DesignManifestPage) => {
    const here = p.entry === page.entry;
    const changedStates = effectiveChanges?.states?.[p.entry]?.length ?? 0;
    return (
      <li key={p.entry}>
        <a
          className="rf-page"
          href={hrefOf(p.entry, first(p))}
          aria-current={here ? "page" : undefined}
          onClick={(e) => {
            e.preventDefault();
            go(p.entry, here ? open.state : first(p));
          }}
        >
          <span className="rf-page-pill">
            <span className="rf-page-name">{p.name}</span>
            {isPageChanged(p.entry, effectiveChanges)
              ? changedMark(changedStates > 0 ? REVIEW.pages.changedStates(changedStates) : REVIEW.pages.changed)
              : null}
            {p.states && p.states.length > 0 ? (
              <span className="rf-page-states">{REVIEW.pages.states(p.states.length)}</span>
            ) : null}
          </span>
        </a>
      </li>
    );
  };

  const lineWord = walked ? REVIEW.line[walked.kind] : "";
  // The count keeps one width on both lines, so Path and All hold their place under the pointer.
  const digits = String(all.length).length;
  const pill = (
    <button
      ref={stButton}
      type="button"
      className="rf-pick-btn"
      aria-expanded={stMenu}
      aria-controls={stMenu ? listId : undefined}
      aria-label={
        walked
          ? REVIEW.line.openLabel(lineWord, screen, lineAt + 1, line.length)
          : onScreen === null
            ? REVIEW.states.group(page.name)
            : REVIEW.states.openLabel(page.name, onScreen.label)
      }
      onClick={toggleStates}
    >
      <span className="rf-pick-pill">
        <span className={walked ? "rf-pick-names" : "rf-pick-names is-state"}>
          <span className="rf-pick-page">{page.name}</span>
          {walked && !onScreen ? null : <span className="rf-pick-name">{onScreen?.label ?? "—"}</span>}
        </span>
        <span className="rf-chev is-down" aria-hidden="true" />
      </span>
    </button>
  );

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
            </div>
          ) : null}
          {line.length > 1 || (short && short.steps.length < all.length) ? (
            <div className="rf-walk">
              {line.length > 1 ? (
                <div className="rf-steps">
                  <button
                    type="button"
                    className="rf-step"
                    aria-label={REVIEW.walk.previous}
                    aria-disabled={stepBack === null}
                    onClick={() => (stepBack ? go(stepBack.entry, stepBack.state) : undefined)}
                  >
                    <span className="rf-chev is-back" aria-hidden="true" />
                  </button>
                  <span className="rf-pos" style={{ minWidth: `${digits * 2 + 2}ch` }} aria-hidden="true">
                    {offRound ? REVIEW.states.rest : REVIEW.walk.position(lineAt + 1, line.length)}
                  </span>
                  <button
                    type="button"
                    className="rf-step"
                    aria-label={stepOn ? REVIEW.walk.next : REVIEW.walk.lastLabel}
                    aria-disabled={stepOn === null}
                    onClick={() => (stepOn ? go(stepOn.entry, stepOn.state) : undefined)}
                  >
                    {stepOn ? (
                      <span className="rf-chev" aria-hidden="true" />
                    ) : (
                      <span className="rf-step-last">{REVIEW.walk.last}</span>
                    )}
                  </button>
                </div>
              ) : null}
              {short && short.steps.length < all.length ? (
                <Shown
                  className="rf-shown"
                  kind={short.kind}
                  changed={short.steps.length}
                  all={all.length}
                  only={walked !== null}
                  onPick={pickShort}
                />
              ) : null}
              <p className="sr-only" role="status">
                {offRound ? REVIEW.walk.nowRest(screen) : REVIEW.walk.now(screen, lineAt + 1, line.length)}
              </p>
            </div>
          ) : null}
          <div className="rf-screen">
            {walked ? null : (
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
                </button>
              </h1>
            )}
            {walked || states.length > 0 ? (
              <div className="rf-pick-anchor" onKeyDown={onStatesKey} onBlur={onStatesBlur}>
                {walked ? <h1 className="rf-title">{pill}</h1> : pill}
                {stMenu ? (
                  <>
                    <div className="menu-scrim" aria-hidden="true" onClick={closeStates} />
                    <div
                      id={listId}
                      className="menu rf-pick-menu"
                      role="group"
                      aria-label={walked ? lineWord : REVIEW.states.group(page.name)}
                    >
                      <div ref={stList} className="menu-list">
                        {walked ? (
                          lineParts(walked.steps).map((part) => {
                            const p = pages.find((x) => x.entry === part.entry);
                            const partId = `${uid}part${part.screens[0].at}`;
                            return (
                              <div key={part.screens[0].at} className="rf-part" role="group" aria-labelledby={partId}>
                                <p id={partId} className="menu-title">
                                  {p?.name ?? part.entry}
                                </p>
                                {part.screens.map(({ state, at: n }) =>
                                  screenItem(
                                    { entry: part.entry, state },
                                    p?.states?.find((s) => s.key === state)?.label ?? p?.name ?? part.entry,
                                    n + 1,
                                  ),
                                )}
                              </div>
                            );
                          })
                        ) : tiers ? (
                          <>
                            <div className="rf-part" role="group" aria-labelledby={roundTitleId}>
                              <p id={roundTitleId} className="menu-title">
                                {REVIEW.states.round}
                              </p>
                              {tiers.unchanged.map(stateItem)}
                            </div>
                            {tiers.rest.length > 0 ? (
                              <div className="rf-part is-rest" role="group" aria-labelledby={restTitle}>
                                <p id={restTitle} className="menu-title">
                                  {REVIEW.states.rest}
                                </p>
                                {tiers.rest.map(stateItem)}
                              </div>
                            ) : null}
                          </>
                        ) : (
                          <div className="rf-part">
                            <p className="menu-title">{REVIEW.states.title}</p>
                            {states.map(stateItem)}
                          </div>
                        )}
                      </div>
                    </div>
                  </>
                ) : null}
              </div>
            ) : null}
            {isChanged && walked?.kind !== "changed" ? (
              <span className="rf-mark rf-changed-cue">
                <span className="rf-dot" aria-hidden="true" />
                <span className="rf-changed-word">{REVIEW.states.changed}</span>
              </span>
            ) : null}
          </div>
          {versionList && versions && version !== null && newest !== null ? (
            <div className="rf-ver">
              <button
                ref={verButton}
                type="button"
                className="rf-btn rf-ver-btn"
                data-earlier={earlier ? "" : undefined}
                aria-haspopup="true"
                aria-expanded={verMenu}
                aria-controls={verMenu ? verListId : undefined}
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
                  <div id={verListId} className="menu at-end rf-ver-menu" role="group" aria-label={V.title}>
                    <p className="menu-title">{V.title}</p>
                    <div ref={verList} className="menu-list">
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
                              {v.signed ? <Badge>{V.signed}</Badge> : null}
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
                            href={versions.hrefOf(v.n, onPath)}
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
            <span className="dim"> · {V.earlierRest(signed)}</span>
          </p>
          {versions && !versionList?.find((v) => v.n === newest)?.closed ? (
            <ButtonLink
              href={versions.hrefOf(newest, onPath)}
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
              {(away.kind === "off" || away.kind === "gone") && path && !onPath ? (
                <Button className="rf-away-start" onClick={() => pickShort(true)}>
                  {REVIEW.away.start}
                </Button>
              ) : null}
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
              {changedPages > 0
                ? REVIEW.pages.countChanged(pages.length, changedPages, version)
                : REVIEW.pages.count(pages.length)}
            </span>
          </div>
          <Button variant="quiet" onClick={() => setDrawer(false)}>
            {REVIEW.pages.close}
          </Button>
        </div>
        <ol className="rf-pages">{pages.map(drawerPage)}</ol>
      </dialog>
    </div>
  );
}
