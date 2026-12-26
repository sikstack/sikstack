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
 * that; opening anything unchanged is `All` until the reviewer picks `Changed` again. The bar also holds Feedback
 * (for any member on a shared, unshared or private build, and for a visitor on a shared build) and the version
 * switcher (with a compact earlier-version strip below the bar when inspecting an earlier version). In a window wider
 * than a tablet's or a phone's, one control lays the page out at that width inside the same window; pins sit on the page
 * at any width. The number beside a page or a state in the lists is the one the bar shows once it is open.
 */
import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type FocusEvent,
  type FormEvent,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";

import { when } from "@/lib/format";
import { Badge, Button, ButtonLink, Count, Field, FieldError, Input, Label, Say, Textarea } from "@/sikstack/ui";

import {
  changeStats,
  isPageChanged,
  partitionPagesByChanges,
  type DesignChanges,
  type DesignManifestPage,
} from "./model";
import {
  anchorWords,
  changedSteps,
  DEVICES,
  draftPast,
  firstState,
  mentions,
  nameOk,
  nearestChange,
  NOTE_MAX,
  noteParts,
  PIN_REFUSED,
  pinPathOk,
  reach,
  REVIEW,
  stateTiers,
  withMention,
  type PageState,
  type PinAnchor,
  type ReviewAway,
  type ReviewDevice,
  type ReviewNote,
  type ReviewPin,
  type ReviewVersion,
  type ReviewViewer,
  type RoundStates,
} from "./review-model";
import { Shown } from "@/sikstack/design/shown";

/** A design's versions, and the one on screen. */
export interface ReviewVersions {
  /** Oldest first. */
  list: ReviewVersion[];
  open: number;
  /** The frame's own address on a version. */
  hrefOf: (n: number) => string;
  onOpen: (n: number) => void;
}

export interface ReviewFeedback {
  viewer: ReviewViewer;
  notes: ReviewNote[];
  pins: ReviewPin[];
  send: (note: { text: string; pins: ReviewPin[]; name: string }) => Promise<void>;
  remove?: (id: string) => Promise<void>;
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
  /** The width the page is laid out at; it stays over a change of page, state and version. */
  device: ReviewDevice;
  onDevice: (device: ReviewDevice) => void;
  /** Feedback for the viewer, or null when Feedback is off (e.g. an unshared build for a non-member or a preset). */
  feedback: ReviewFeedback | null;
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
    feedback?: boolean;
    view?: "notes" | "write";
    pinning?: boolean;
    text?: string;
    pins?: ReviewPin[];
    target?: PinAnchor;
    sent?: boolean;
  };
  onFramed?: (doc: Document) => void;
}

interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface Mark {
  box: Box;
  tag: { x: number; y: number };
}

const NO_PINS: ReviewPin[] = [];
const NONE_DRAWN = () => false;
const PINNABLE =
  "button,a,input,select,textarea,label,summary,[role='button'],tr,li,h1,h2,h3,h4,p,dl,dt,dd,img,section,header,nav,form";
const CONTROL = "button,a,input,select,textarea,label,summary,img,svg,[role='button']";
const TAG = 24;
const GAP = 3;
const OUT = 3;

function find(doc: Document, anchor: PinAnchor): Element | null {
  try {
    const all = doc.querySelectorAll(anchor.css);
    if (!anchor.text) return all[0] ?? null;
    for (const el of all) if (el.textContent?.replace(/\s+/g, " ").includes(anchor.text)) return el;
    return all[0] ?? null;
  } catch {
    // A selector the page no longer parses marks nothing.
  }
  return null;
}

function pathOf(el: Element): string {
  const parts: string[] = [];
  for (let e: Element | null = el; e && e.parentElement && e.tagName !== "BODY"; e = e.parentElement) {
    const tag = e.tagName.toLowerCase();
    const tagName = e.tagName;
    const same = [...e.parentElement.children].filter((c) => c.tagName === tagName);
    parts.unshift(same.length > 1 ? `${tag}:nth-of-type(${same.indexOf(e) + 1})` : tag);
  }
  return `body > ${parts.join(" > ")}`;
}

function pinnable(target: EventTarget | null): Element | null {
  const el = target as Element | null;
  if (!el || el.nodeType !== 1) return null;
  const hit = el.closest(PINNABLE) ?? el;
  return hit.tagName === "BODY" || hit.tagName === "HTML" ? null : hit;
}

function boxOf(el: Element): Box {
  const r = el.getBoundingClientRect();
  return { x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height) };
}

function tagPlaces(b: Box): { x: number; y: number }[] {
  const left = b.x - TAG - GAP;
  const right = b.x + b.w + GAP;
  const over = b.y - TAG - GAP;
  const under = b.y + b.h + GAP;
  return [
    { x: b.x, y: over },
    { x: left, y: b.y },
    { x: b.x, y: under },
    { x: right, y: b.y },
    { x: b.x + b.w - TAG, y: over },
    { x: right, y: under },
    { x: right, y: over },
    { x: left, y: under },
    { x: left, y: over },
  ];
}

function tagsOverlap(a: { x: number; y: number }, b: { x: number; y: number }): number {
  const side = TAG + 6;
  return Math.max(0, side - Math.abs(a.x - b.x)) * Math.max(0, side - Math.abs(a.y - b.y));
}

function covered(doc: Document, at: { x: number; y: number }): number {
  const win = doc.defaultView;
  if (!win) return 0;
  const l = at.x;
  const t = at.y;
  const r = at.x + TAG;
  const b = at.y + TAG;
  if (l < 2 || r > win.innerWidth - 2 || t < 0 || b > win.innerHeight) return Infinity;
  const over = (q: DOMRect) =>
    Math.max(0, Math.min(r, q.right) - Math.max(l, q.left)) * Math.max(0, Math.min(b, q.bottom) - Math.max(t, q.top));
  const seen = new Set<Node>();
  let cost = 0;
  for (const [px, py] of [
    [l + 2, t + 2],
    [r - 2, t + 2],
    [l + 2, b - 2],
    [r - 2, b - 2],
    [(l + r) / 2, (t + b) / 2],
  ]) {
    const hit = doc.elementFromPoint(px, py);
    if (!hit) continue;
    const control = hit.closest(CONTROL);
    if (control && !seen.has(control)) {
      seen.add(control);
      cost += 2 * over(control.getBoundingClientRect());
    }
    for (const node of hit.childNodes) {
      if (node.nodeType !== 3 || seen.has(node) || !node.textContent?.trim()) continue;
      seen.add(node);
      const range = doc.createRange();
      range.selectNodeContents(node);
      for (const q of range.getClientRects()) cost += over(q);
    }
  }
  return cost;
}

const sameMarks = (a: Record<string, Mark>, b: Record<string, Mark>) => JSON.stringify(a) === JSON.stringify(b);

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
  device,
  onDevice,
  feedback,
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
  const readOnly = earlier;
  const effectiveChanges = version !== null && version > 1 ? changes : null;
  const fbId = `${uid}fb`;
  const sheetTitle = `${uid}sheet`;
  const nameId = `${uid}name`;
  const noteId = `${uid}note`;
  const whyId = `${uid}why`;
  const changedTitle = `${uid}changed`;
  const roundTitleId = `${uid}round`;
  const restTitle = `${uid}rest`;
  const noteDom = (id: string) => `${uid}n-${id}`;
  const F = REVIEW.feedback;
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
  const notes = feedback?.notes ?? [];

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
  const [fbOpen, setFbOpen] = useState(initial?.feedback ?? false);
  const [view, setView] = useState<"notes" | "write">(
    initial?.view ?? (initial?.text || initial?.pinning || notes.length === 0 ? "write" : "notes"),
  );
  const [pinning, setPinning] = useState(initial?.pinning ?? false);
  const [text, setText] = useState(initial?.text ?? "");
  const [draftPins, setDraftPins] = useState<ReviewPin[]>(initial?.pins ?? NO_PINS);
  const [name, setName] = useState("");
  const [given, setGiven] = useState<string | null>(feedback?.viewer.kind === "guest" ? feedback.viewer.name : null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(initial?.sent ?? false);
  const [sel, setSel] = useState<number | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const [loads, setLoads] = useState(0);
  const [inPlace, setInPlace] = useState(0);
  const [floor, setFloor] = useState(0);
  const [measured, setMeasured] = useState<{ src: string; marks: Record<string, Mark> }>({ src: "", marks: {} });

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
      if (!newer) setInPlace((n) => n + 1);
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
  const list = useRef<HTMLOListElement>(null);
  const caret = useRef<number | null>(null);
  const hover = useRef<Element | null>(null);
  const settled = useRef(new Map<string, number>());

  const showFb = fbOpen && feedback !== null;
  const sentPins = feedback?.pins ?? NO_PINS;
  const viewer = feedback?.viewer ?? null;
  const writer = viewer === null ? null : viewer.kind === "member" ? viewer.name : (given ?? viewer.name);
  const needsName = viewer !== null && writer === null;

  const [readPins, setReadPins] = useState(sentPins);
  const [caretMove, setCaretMove] = useState<((at: number) => number) | null>(null);
  if (readPins !== sentPins) {
    setReadPins(sentPins);
    const moved = draftPast(text, draftPins, sentPins);
    if (moved) {
      setText(moved.text);
      setDraftPins(moved.pins);
      setCaretMove(() => moved.caret);
    }
  }
  const caretMoved = useRef<((at: number) => number) | null>(null);
  useLayoutEffect(() => {
    if (caretMove === null || caretMoved.current === caretMove) return;
    caretMoved.current = caretMove;
    if (caret.current === null) return;
    caret.current = caretMove(caret.current);
    const field = document.getElementById(noteId) as HTMLTextAreaElement | null;
    if (field && field === document.activeElement) field.setSelectionRange(caret.current, caret.current);
  }, [caretMove, noteId]);

  const liveDraft = useMemo(() => {
    const said = new Set(mentions(text));
    return draftPins.filter((p) => said.has(p.n));
  }, [draftPins, text]);
  // The note being written is the newest version's: a read-only Feedback shows none of its pins.
  const drafts = readOnly ? NO_PINS : liveDraft;
  const shown = useMemo(
    () => [...sentPins, ...drafts].filter((p) => p.entry === open.entry && p.state === open.state),
    [sentPins, drafts, open.entry, open.state],
  );
  const known = useMemo(() => new Map(sentPins.map((p) => [p.n, p])), [sentPins]);
  const knownNumbers = useMemo(() => new Set(known.keys()), [known]);
  const draftNumbers = useMemo(() => new Set(drafts.map((p) => p.n)), [drafts]);
  const mineNumbers = useMemo(
    () => new Set((feedback?.notes ?? []).filter((n) => n.mine).flatMap((n) => mentions(n.text))),
    [feedback?.notes],
  );
  const draftHere = drafts.filter((p) => p.entry === open.entry && p.state === open.state);
  const draftHereRef = useRef(draftHere);
  useLayoutEffect(() => {
    draftHereRef.current = draftHere;
  });

  const target = initial?.target;
  const measure = useCallback(() => {
    const el = frame.current;
    const doc = el?.contentDocument;
    const win = el?.contentWindow;
    if (!doc || !win) return;
    let here: string;
    try {
      here = decodeURI(win.location.pathname) + win.location.search;
    } catch {
      return;
    }
    if (here !== src) return;
    const taken: { x: number; y: number }[] = [];
    const markOf = (id: string, found: Element): Mark => {
      const own = boxOf(found);
      const box = { x: own.x - OUT, y: own.y - OUT, w: own.w + 2 * OUT, h: own.h + 2 * OUT };
      const places = tagPlaces(box);
      const key = `${src}|${id}|${box.w}x${box.h}|${win.innerWidth}x${win.innerHeight}`;
      let pick = settled.current.get(key);
      if (pick === undefined) {
        const costs = places.map(
          (p) => covered(doc, p) + taken.reduce((sum, other) => sum + 4 * tagsOverlap(p, other), 0),
        );
        pick = costs.indexOf(Math.min(...costs));
        if ((box.y - TAG - GAP >= 0 || win.scrollY <= 0) && box.y >= 0 && box.y + box.h + TAG + GAP <= win.innerHeight)
          settled.current.set(key, pick);
      }
      const place = places[pick];
      const tag = { x: Math.max(2, place.x), y: place.y };
      taken.push(tag);
      return { box, tag };
    };
    const marks: Record<string, Mark> = {};
    for (const p of shown) {
      const found = find(doc, p.anchor);
      // What this width hides has no box to mark.
      if (found && found.getClientRects().length > 0) marks[p.n] = markOf(String(p.n), found);
    }
    if (pinning) {
      const aim = hover.current?.isConnected ? hover.current : target ? find(doc, target) : null;
      if (aim) marks.target = markOf("next", aim);
    }
    setMeasured((was) => (was.src === src && sameMarks(was.marks, marks) ? was : { src, marks }));
  }, [shown, pinning, target, src]);

  useEffect(() => {
    if (!showFb) return;
    const el = frame.current;
    if (!el) return;
    let win: Window | null = null;
    const unbind = () => {
      win?.removeEventListener("scroll", measure, true);
      win?.removeEventListener("resize", measure);
    };
    const bind = () => {
      unbind();
      win = el.contentWindow;
      win?.addEventListener("scroll", measure, true);
      win?.addEventListener("resize", measure);
      measure();
    };
    bind();
    el.addEventListener("load", bind);
    const timer = window.setInterval(measure, 300);
    return () => {
      el.removeEventListener("load", bind);
      unbind();
      window.clearInterval(timer);
    };
  }, [showFb, measure]);

  const marks = showFb && measured.src === src ? measured.marks : {};

  const bringIntoView = useCallback((els: (Element | null)[]) => {
    const win = frame.current?.contentWindow;
    const found = els.filter((el): el is Element => el !== null);
    if (!win || found.length === 0) return;
    const room = TAG + GAP + OUT + 8;
    const span = (rects: DOMRect[]) => ({
      top: Math.min(...rects.map((r) => r.top)) - room,
      bottom: Math.max(...rects.map((r) => r.bottom)) + room,
    });
    let want = span(found.map((el) => el.getBoundingClientRect()));
    if (want.bottom - want.top > win.innerHeight) {
      want = span([found[found.length - 1].getBoundingClientRect()]);
      want.bottom = Math.min(want.bottom, want.top + win.innerHeight);
    }
    if (want.top >= 0 && want.bottom <= win.innerHeight) return;
    win.scrollBy(0, want.top - (win.innerHeight - (want.bottom - want.top)) / 2);
    const last = found[found.length - 1].getBoundingClientRect();
    if (last.top < 0 || last.top > win.innerHeight - TAG) found[found.length - 1].scrollIntoView({ block: "center" });
  }, []);

  const draftKey = draftHere.map((p) => p.n).join(",");
  useEffect(() => {
    if (!showFb || pinning || !draftKey) return;
    const timer = window.setTimeout(() => {
      const doc = frame.current?.contentDocument;
      if (doc) bringIntoView(draftHereRef.current.map((pin) => find(doc, pin.anchor)));
    }, 60);
    return () => window.clearTimeout(timer);
  }, [showFb, pinning, draftKey, loads, inPlace, view, bringIntoView]);

  const nextPin = Math.max(floor, ...sentPins.map((p) => p.n), ...draftPins.map((p) => p.n)) + 1;
  const place = useCallback(
    (el: Element) => {
      const anchor: PinAnchor = { css: pathOf(el) };
      const words = anchorWords(el.textContent);
      if (words) anchor.text = words;
      const pin = { entry: open.entry, state: open.state, anchor };
      setPinning(false);
      setView("write");
      setSent(false);
      if (!pinPathOk(anchor.css)) {
        setProblem(PIN_REFUSED);
        return;
      }
      setProblem(null);
      const n = nextPin;
      setFloor((was) => Math.max(was, n));
      const field = document.getElementById(noteId) as HTMLTextAreaElement | null;
      const was = field?.value ?? "";
      const put = withMention(was, caret.current ?? was.length, n);
      caret.current = put.caret;
      setDraftPins((pins) => [...pins, { n, ...pin }]);
      setText(put.text);
      window.requestAnimationFrame(() => {
        field?.focus();
        field?.setSelectionRange(put.caret, put.caret);
      });
    },
    [nextPin, noteId, open.entry, open.state],
  );

  useEffect(() => {
    if (!pinning || !showFb) return;
    const doc = frame.current?.contentDocument;
    if (!doc?.head) return;
    const cursor = doc.createElement("style");
    cursor.textContent = "*{cursor:crosshair!important}";
    doc.head.append(cursor);
    const move = (e: Event) => {
      hover.current = pinnable(e.target);
      measure();
    };
    const click = (e: Event) => {
      e.preventDefault();
      e.stopPropagation();
      const el = pinnable(e.target);
      if (el) place(el);
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") setPinning(false);
    };
    doc.addEventListener("pointermove", move, true);
    doc.addEventListener("click", click, true);
    doc.addEventListener("keydown", key, true);
    return () => {
      doc.removeEventListener("pointermove", move, true);
      doc.removeEventListener("click", click, true);
      doc.removeEventListener("keydown", key, true);
      cursor.remove();
      hover.current = null;
    };
  }, [pinning, showFb, loads, place, measure]);

  // A tablet's and a phone's scrollbar takes no room, so the page keeps the whole width it is laid out at.
  useEffect(() => {
    if (device === "desktop") return;
    const doc = frame.current?.contentDocument;
    if (!doc?.head) return;
    const bars = doc.createElement("style");
    bars.textContent = "html{scrollbar-width:none}html::-webkit-scrollbar{display:none}";
    doc.head.append(bars);
    return () => bars.remove();
  }, [device, loads]);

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
    setPinning(false);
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
    setPinning(false);
    setAway(null);
    versions?.onOpen(n);
  };

  const follow = useRef(onOpen);
  useLayoutEffect(() => {
    follow.current = onOpen;
  });
  useEffect(() => {
    if (pinning && showFb) return;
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
  }, [pinning, showFb, loads, open.entry, open.state, pages, drawn, roundStates, effectiveChanges]);

  const first = (p: DesignManifestPage) => firstState(p, roundStates, effectiveChanges);

  const stateItem = (s: PageState, n: number, changed = false) => (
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
      <span className="menu-end" aria-hidden="true">
        {n}
      </span>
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

  const showPin = (pin: ReviewPin) => {
    setSel(pin.n);
    if (pin.entry !== open.entry || pin.state !== open.state) return go(pin.entry, pin.state);
    const doc = frame.current?.contentDocument;
    if (doc) bringIntoView([find(doc, pin.anchor)]);
  };

  const canSend = text.trim() !== "" && text.trim().length <= NOTE_MAX && (!needsName || nameOk(name));
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!feedback || busy || !canSend) return;
    const by = writer ?? name.trim();
    setBusy(true);
    setProblem(null);
    try {
      await feedback.send({ text: text.trim(), pins: liveDraft, name: by });
    } catch (err) {
      setProblem(err instanceof Error && err.message ? err.message : F.failed);
      setBusy(false);
      return;
    }
    setBusy(false);
    setGiven(by);
    setText("");
    setDraftPins(NO_PINS);
    caret.current = null;
    setSent(true);
    setView("notes");
    window.requestAnimationFrame(() => {
      if (list.current) list.current.scrollTop = list.current.scrollHeight;
    });
  };

  const removeNote = async (id: string) => {
    if (!feedback?.remove) return;
    setProblem(null);
    try {
      await feedback.remove(id);
      setRemoving(null);
    } catch (err) {
      setProblem(err instanceof Error && err.message ? err.message : F.removeFailed);
    }
  };

  const onKeyDown = (e: ReactKeyboardEvent) => {
    if (e.key === "Escape" && pinning) setPinning(false);
  };
  const fbView = readOnly ? "closed" : view;
  const problemLine =
    problem !== null ? (
      <FieldError className="rf-problem" role="alert">
        {problem}
      </FieldError>
    ) : null;

  return (
    <div
      className="app rf"
      data-pinning={pinning && showFb ? "" : undefined}
      data-has-round={roundLabel ? "" : undefined}
      data-earlier-bar={bar && earlier ? "" : undefined}
      onKeyDown={onKeyDown}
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
                                {tiers.rest.map((s, i) => stateItem(s, primary.length + i + 1, false))}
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
          <div className="seg rf-devices" role="group" aria-label={REVIEW.devices.label}>
            {DEVICES.map((d) => (
              <button
                key={d}
                type="button"
                className="seg-item rf-device"
                data-device={d}
                aria-pressed={device === d}
                aria-label={REVIEW.devices[d]}
                title={REVIEW.devices[d]}
                onClick={() => onDevice(d)}
              >
                <span className="rf-device-mark" aria-hidden="true" />
              </button>
            ))}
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
                              {v.signed ? <Badge>{V.signed}</Badge> : null}
                            </span>
                            <span className="menu-end">{v.closed ? F.notShared : V.notes(v.notes)}</span>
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
            {feedback ? (
              <button
                type="button"
                className="rf-btn"
                aria-pressed={fbOpen}
                aria-controls={showFb ? fbId : undefined}
                onClick={() => {
                  setFbOpen((o) => !o);
                  setPinning(false);
                }}
              >
                {F.title}
                {notes.length > 0 ? <Count aria-label={F.count(notes.length)}>{notes.length}</Count> : null}
              </button>
            ) : (
              <>
                <span id={whyId} className="meta">
                  {F.notShared}
                </span>
                <button type="button" className="rf-btn" disabled aria-describedby={whyId}>
                  {F.title}
                </button>
              </>
            )}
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

      <div className="rf-body">
        <div className="rf-stage" data-device={device === "desktop" ? undefined : device}>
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
          {showFb ? (
            <div className="rf-pins">
              {marks.target ? <Outline box={marks.target.box} kind="aim" /> : null}
              {shown.map((p) => {
                const mark = marks[p.n];
                if (!mark) return null;
                const draft = draftNumbers.has(p.n);
                return (
                  <span key={p.n}>
                    <Outline box={mark.box} kind={draft || sel === p.n ? "on" : "sent"} />
                    <button
                      type="button"
                      className="rf-pin"
                      data-draft={draft ? "" : undefined}
                      data-mine={mineNumbers.has(p.n) ? "" : undefined}
                      data-on={sel === p.n ? "" : undefined}
                      style={{ left: mark.tag.x, top: mark.tag.y }}
                      aria-label={F.pinLabel(p.n)}
                      onMouseEnter={() => setSel(p.n)}
                      onMouseLeave={() => setSel(null)}
                      onClick={() => {
                        setSel(p.n);
                        const said = notes.find((n) => mentions(n.text).includes(p.n));
                        if (!said) return;
                        setView("notes");
                        window.requestAnimationFrame(() =>
                          document.getElementById(noteDom(said.id))?.scrollIntoView({ block: "nearest" }),
                        );
                      }}
                    >
                      {p.n}
                    </button>
                  </span>
                );
              })}
              {pinning && marks.target ? (
                <span
                  className="rf-pin is-next"
                  aria-hidden="true"
                  style={{ left: marks.target.tag.x, top: marks.target.tag.y }}
                >
                  {nextPin}
                </span>
              ) : null}
            </div>
          ) : null}
        </div>

        {showFb && feedback ? (
          <aside
            id={fbId}
            className="rf-fb"
            aria-label={F.title}
            data-view={fbView}
            data-sent={sent && !readOnly ? "" : undefined}
          >
            <div className="rf-fb-head">
              <h2 className="rf-fb-title">{F.title}</h2>
              {notes.length > 0 ? <span className="rf-fb-count meta">{F.count(notes.length)}</span> : null}
              <div className="seg rf-fb-views" role="group" aria-label={F.views} hidden={readOnly}>
                <button
                  type="button"
                  className="seg-item"
                  aria-pressed={view === "notes"}
                  onClick={() => setView("notes")}
                >
                  {F.notes}
                  {notes.length > 0 ? <span className="rf-view-n">{notes.length}</span> : null}
                </button>
                <button
                  type="button"
                  className="seg-item"
                  aria-pressed={view === "write"}
                  onClick={() => setView("write")}
                >
                  {F.write}
                </button>
              </div>
              <Button variant="quiet" className="rf-fb-close" onClick={() => setFbOpen(false)}>
                {F.close}
              </Button>
            </div>
            {notes.length === 0 ? (
              <p className="rf-none dim">{earlier ? V.none : F.none}</p>
            ) : (
              <ol ref={list} className="rf-notes">
                {notes.map((n) => (
                  <li
                    key={n.id}
                    id={noteDom(n.id)}
                    className="rf-note"
                    data-on={sel !== null && mentions(n.text).includes(sel) ? "" : undefined}
                  >
                    <p className="rf-note-by">
                      <span className="strong">{n.by.name}</span>
                      {n.mine ? <Badge>{F.you}</Badge> : n.by.guest ? <Badge>{F.guest}</Badge> : null}
                      <time className="meta" dateTime={n.at}>
                        {when(n.at, { now })}
                      </time>
                      {feedback.remove && removing !== n.id ? (
                        <Button
                          variant="quiet"
                          className="rf-note-remove"
                          aria-label={F.removeLabel(n.by.name)}
                          onClick={() => setRemoving(n.id)}
                        >
                          {F.remove}
                        </Button>
                      ) : null}
                    </p>
                    {feedback.remove && removing === n.id ? (
                      <div className="rf-note-ask" role="group" aria-label={F.removeLabel(n.by.name)}>
                        <span className="meta">{F.removeAsk}</span>
                        <Button variant="quiet" onClick={() => setRemoving(null)}>
                          {F.keep}
                        </Button>
                        <Button variant="danger" onClick={() => void removeNote(n.id)}>
                          {F.remove}
                        </Button>
                      </div>
                    ) : null}
                    <p className="rf-note-text">
                      {noteParts(n.text, knownNumbers).map((part, i) => {
                        if ("text" in part) return <span key={i}>{part.text}</span>;
                        const pin = known.get(part.pin)!;
                        const there = pages.find((p) => p.entry === pin.entry);
                        const elsewhere = pin.entry !== open.entry || pin.state !== open.state;
                        return (
                          <a
                            key={i}
                            className="rf-at"
                            href={hrefOf(pin.entry, pin.state)}
                            aria-label={
                              elsewhere && there
                                ? F.pinElsewhere(
                                    pin.n,
                                    there.name,
                                    there.states?.find((s) => s.key === pin.state)?.label ?? null,
                                  )
                                : F.pinLabel(pin.n)
                            }
                            onMouseEnter={() => setSel(pin.n)}
                            onMouseLeave={() => setSel(null)}
                            onClick={(e) => {
                              e.preventDefault();
                              showPin(pin);
                            }}
                          >
                            @{pin.n}
                          </a>
                        );
                      })}
                    </p>
                  </li>
                ))}
              </ol>
            )}
            {earlier && versions && version !== null && newest !== null ? (
              <div className="rf-foot is-closed">
                <p className="dim">{V.closed(version)}</p>
                {problemLine}
                {versionList?.find((v) => v.n === newest)?.closed ? null : (
                  <ButtonLink
                    href={versions.hrefOf(newest)}
                    onClick={(e) => {
                      e.preventDefault();
                      openVersion(newest);
                    }}
                  >
                    {V.openNewest(newest)}
                  </ButtonLink>
                )}
              </div>
            ) : (
              <div className="rf-foot">
                {sent && !pinning && problem === null ? (
                  <Say className="rf-sent" state="done" word={F.sent} rest={F.sentRest} />
                ) : null}
                {problemLine}
                <form className="rf-compose" onSubmit={submit} noValidate>
                  {needsName ? (
                    <Field className="rf-name">
                      <Label htmlFor={nameId}>{F.name}</Label>
                      <Input
                        id={nameId}
                        value={name}
                        autoComplete="name"
                        maxLength={60}
                        required
                        onChange={(e) => setName(e.target.value)}
                      />
                    </Field>
                  ) : null}
                  <Field className="rf-write">
                    <div className="rf-write-head">
                      <Label htmlFor={noteId}>{F.note}</Label>
                      {viewer?.kind === "member" ? (
                        <span className="meta">{F.as(viewer.account)}</span>
                      ) : writer !== null ? (
                        <span className="meta">{F.as(writer)}</span>
                      ) : null}
                    </div>
                    <Textarea
                      id={noteId}
                      rows={3}
                      maxLength={NOTE_MAX}
                      value={text}
                      disabled={busy}
                      onChange={(e) => {
                        setText(e.target.value);
                        caret.current = e.target.selectionStart;
                        setSent(false);
                      }}
                      onSelect={(e) => {
                        caret.current = e.currentTarget.selectionStart;
                      }}
                    />
                  </Field>
                  <div className="rf-acts">
                    {pinning ? (
                      <>
                        <p className="rf-mode" role="status">
                          {F.pinning}
                        </p>
                        <Button onClick={() => setPinning(false)}>{F.cancel}</Button>
                      </>
                    ) : (
                      <>
                        <Button disabled={busy} onClick={() => setPinning(true)}>
                          {F.pin}
                        </Button>
                        <Button
                          type="submit"
                          variant="primary"
                          busy={busy}
                          busyLabel={F.sending}
                          disabled={!canSend}
                        >
                          {F.send}
                        </Button>
                      </>
                    )}
                  </div>
                </form>
              </div>
            )}
          </aside>
        ) : null}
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

function Outline({ box, kind }: { box: Box; kind: "sent" | "on" | "aim" }) {
  return (
    <span
      className={kind === "sent" ? "rf-outline is-sent" : kind === "aim" ? "rf-outline is-aim" : "rf-outline"}
      aria-hidden="true"
      style={{ left: box.x, top: box.y, width: box.w, height: box.h }}
    />
  );
}
