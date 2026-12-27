"use client";

/**
 * The design's state widget: a small pill, fixed to the window's bottom left, that names the page and the
 * state on screen and opens to that page's states (and Reset). A state lives in the address (`?state=<key>`),
 * so it can be linked, reloaded and screenshotted; no `state` is the page's default. Usage: the page's list in
 * `page-states.ts` (plain data: the build's front page and manifest read it too), and the widget in its route:
 *
 *   export const STATES = pageStates("Agenda", [
 *     { order: 1, key: "recorded", label: "Recorded", from: "workspace/page.tsx:75", data: true },
 *     { order: 2, key: "loading", label: "Loading", from: "workspace/loading.tsx" },
 *   ]);
 *   <StatePage states={STATES} implied={keyOfTheStoreNow} enter={putDataInPlace} reset={reset}>
 *     {(state, pick, query) => <Screen state={state} retry={() => pick("recorded")} query={query} />}
 *   </StatePage>
 *
 * List only states production draws for this page (`from` names the branch). A `data` state is the page's
 * data: `enter` puts it in place when the address names it (doing nothing when it is there already), and
 * `implied` (what the data is now) is shown as current, so a click on the design itself is never contradicted.
 * A preset never leaves the page. The widget marks the state on screen (`data-design-current`), which the layout
 * check reads to confirm each run shows the state it names.
 *
 * A page's modal dialog (`showModal()`) makes everything outside it inert, the top layer included, so the widget
 * lives inside the topmost open modal dialog while one is open (a portal, re-placed as dialogs open and close) and
 * is a `popover="manual"` in the top layer, so the dialog's box never moves or clips it. Escape with its panel open
 * closes the panel only, never the page's dialog. The scripts that read it (the layout check, the canvas) see the
 * same `[data-design-states]` root, its pill a direct child.
 */
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { createPortal } from "react-dom";
import {
  Suspense,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

import type { PageStates } from "./page-states";
import css from "./states.module.css";

type Render<K extends string> = (
  state: K,
  pick: (key: K) => void,
  query: URLSearchParams | null,
) => ReactNode;

interface Props<K extends string> {
  states: PageStates<K>;
  /** The data state the page's data is in now, when it is one. */
  implied?: K | null;
  /** Put a data state's data in place (the address named it). */
  enter?: (key: K) => void;
  /** Put the design's data back; the widget then drops `state` from the address. */
  reset?: () => void;
  /**
   * Draw no widget, only the mark the scripts read (`StateMark`): for a page that is itself the state control (the
   * review frame, whose own states open from their links, `?state=<key>`, on the build's front page).
   */
  bare?: boolean;
  children: Render<K>;
}

/** The page in the state its address names, with the widget. The build draws the default. */
export function StatePage<K extends string>(props: Props<K>) {
  const fallback = props.implied ?? props.states.list[0].key;
  return (
    <Suspense
      fallback={
        <>
          {props.children(fallback, () => {}, null)}
          {props.bare ? <StateMark current={fallback} /> : <StateWidget states={props.states} current={fallback} />}
        </>
      }
    >
      <Addressed {...props} />
    </Suspense>
  );
}

function Addressed<K extends string>({ states, implied, enter, reset, bare, children }: Props<K>) {
  const query = useSearchParams();
  const router = useRouter();
  const path = usePathname();
  const raw = query.get("state");
  const named = states.list.find((s) => s.key === raw) ?? null;

  // A data state the address names is put in place when the address comes to name it (`enter` decides
  // whether the data is already there).
  const enterRef = useRef(enter);
  useLayoutEffect(() => {
    enterRef.current = enter;
  });
  useLayoutEffect(() => {
    if (named?.data) enterRef.current?.(named.key);
  }, [named]);

  const fallback = implied ?? states.list[0].key;
  const current: K = named && !named.data ? named.key : implied ?? named?.key ?? fallback;

  const go = (next: URLSearchParams) => {
    const q = next.toString();
    router.replace(q ? `${path}?${q}` : path, { scroll: false });
  };
  const pick = (key: K) => {
    const next = new URLSearchParams(query.toString());
    next.set("state", key);
    // The address may name it already (a click on the design changed the data since): put it in place.
    if (raw === key && states.list.find((s) => s.key === key)?.data) enter?.(key);
    go(next);
  };
  const onReset = reset
    ? () => {
        reset();
        const next = new URLSearchParams(query.toString());
        next.delete("state");
        go(next);
      }
    : undefined;

  return (
    <>
      {children(current, pick, query)}
      {bare ? (
        <StateMark current={current} />
      ) : (
        <StateWidget states={states} current={current} pick={pick} reset={onReset} />
      )}
    </>
  );
}

/**
 * The state on screen, with nothing drawn: the same `[data-design-states]` root and `data-design-current` the layout
 * check and the canvas read, hidden and with no pill (so no script opens it; a run's states come from the manifest).
 */
function StateMark({ current }: { current: string }) {
  return <div hidden data-design-states="" data-design-current={current} />;
}

/** The topmost open modal dialog (the last in the document), else `document.body`. */
function modalHost(): HTMLElement {
  let modal: NodeListOf<HTMLDialogElement>;
  try {
    modal = document.querySelectorAll<HTMLDialogElement>("dialog:modal");
  } catch {
    modal = document.querySelectorAll<HTMLDialogElement>("dialog[open]");
  }
  return modal.length ? modal[modal.length - 1] : document.body;
}

/** Shows the widget's root in the top layer when it is in the document and not shown yet. */
function showRoot(el: HTMLElement | null) {
  if (el?.isConnected && el.hasAttribute("popover") && !el.matches(":popover-open")) el.showPopover();
}

/** Where the widget's root goes: null before mount (the build's HTML draws it in place, no popover), then re-read
 * whenever a dialog's `open` changes, a node comes or goes, or a dialog closes. */
function useHost(root: { current: HTMLElement | null }): HTMLElement | null {
  const [host, setHost] = useState<HTMLElement | null>(null);
  useEffect(() => {
    const place = () => {
      setHost(modalHost());
      showRoot(root.current);
    };
    place();
    const watch = new MutationObserver(place);
    watch.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["open"] });
    document.addEventListener("close", place, true);
    return () => {
      watch.disconnect();
      document.removeEventListener("close", place, true);
    };
  }, [root]);
  return host;
}

function StateWidget<K extends string>({
  states,
  current,
  pick,
  reset,
}: {
  states: PageStates<K>;
  current: K;
  pick?: (key: K) => void;
  reset?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const panel = useId();
  const root = useRef<HTMLDivElement>(null);
  const pill = useRef<HTMLButtonElement>(null);
  const now = states.list.find((s) => s.key === current) ?? states.list[0];
  const host = useHost(root);

  // A move remounts the root: show it again in the top layer.
  useLayoutEffect(() => {
    showRoot(root.current);
  }, [host]);

  // Escape or a click outside closes it; Escape gives the focus back to the pill. Escape is caught first (the
  // window's capture) and stopped, so a page dialog the widget sits in is not cancelled by it.
  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
      pill.current?.focus();
    };
    const down = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("keydown", key, true);
    document.addEventListener("pointerdown", down);
    return () => {
      window.removeEventListener("keydown", key, true);
      document.removeEventListener("pointerdown", down);
    };
  }, [open]);

  const widget = (
    // The pill comes first, so Tab goes from it into the open list; the list is drawn above it (CSS).
    <div
      ref={root}
      className={css.root}
      popover={host ? "manual" : undefined}
      data-design-states=""
      data-design-current={now.key}
      aria-label="Design states"
      role="region"
    >
      <button
        ref={pill}
        type="button"
        className={css.pill}
        aria-expanded={open}
        aria-controls={open ? panel : undefined}
        aria-label={`Design states: ${states.page}, ${now.label}`}
        title={`${states.page} · ${now.label}`}
        onClick={() => setOpen((o) => !o)}
      >
        <span className={css.tag}>
          <span className={css.long}>Design</span>
          <span className={css.short}>D</span>
        </span>
        <span className={css.page}>{states.page}</span>
        <span className={css.now}>{now.label}</span>
        <span className={css.chev} aria-hidden="true" />
      </button>
      {open ? (
        <div id={panel} className={css.panel}>
          <p className={css.caption}>Design only · states of this page</p>
          <div role="group" aria-label={`${states.page} states`} className={css.list}>
            {states.list.map((s) => (
              <button
                key={s.key}
                type="button"
                className={css.state}
                aria-pressed={s.key === current}
                title={s.from}
                data-design-state={s.key}
                onClick={() => pick?.(s.key)}
              >
                {s.label}
              </button>
            ))}
            {states.list.length === 1 ? <span className={css.note}>Only state</span> : null}
          </div>
          {reset ? (
            <button type="button" className={css.reset} data-design-reset="" onClick={reset}>
              Reset design data
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
  return host ? createPortal(widget, host) : widget;
}
