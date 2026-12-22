"use client";

import { useCallback, useEffect, useRef, type RefObject } from "react";

import { chromePinned } from "./model";

/**
 * The reader's chrome: the top bar, the foot (its bar and the resume pill) and the dock's track. Hidden, each
 * slides away but keeps its controls in the Tab order and in the accessibility tree.
 */
export const CHROME =
  ":scope > .bar-wrap, :scope > .reader-foot, :scope > .dock-track";

function inChrome(
  el: EventTarget | Element | null,
  root: HTMLElement | null,
): boolean {
  if (!root || !(el instanceof Element) || !root.contains(el)) return false;
  return Array.from(root.querySelectorAll(CHROME)).some((part) =>
    part.contains(el),
  );
}

/** Set on the frame's root for the frame a reveal happens in: the chrome is back at once, with no slide. */
export const SNAP = "data-chrome-snap";

/**
 * The chrome back on screen now, in the focus event, with the slide off for one frame: the focused control is seen
 * at once. The frame's state (`show`) then says the same, and React writes the class names it already has.
 */
function revealNow(root: HTMLElement): void {
  root.setAttribute(SNAP, "");
  root
    .querySelectorAll(
      ":scope > .bar-wrap.is-hidden, :scope > .reader-foot.is-hidden",
    )
    .forEach((el) => el.classList.remove("is-hidden"));
  root
    .querySelectorAll(":scope > .dock-track.is-away")
    .forEach((el) => el.classList.remove("is-away"));
  requestAnimationFrame(() =>
    requestAnimationFrame(() => root.removeAttribute(SNAP)),
  );
}

/** A key this recent is the one that moved the focus (Tab, Shift+Tab, Escape closing a sheet). */
const KEY_MS = 1000;

/**
 * The keyboard and the reader's chrome: the keyboard's focus coming into a bar (or the dock) brings the bars back
 * (`revealNow`, then `show`), and while it stays there the bars stay (the returned `pinned()`, for `scrollBars`).
 * Only the keyboard: a click or a tap leaves its control focused too, and the bars must still hide once the reader
 * scrolls on, so the last input is kept here (a key; a pointer, a wheel or a touch) and `chromePinned` decides.
 *
 * The browser scrolls a focused control into view before `focusin` runs, and a control in a hidden bar is off screen,
 * so Tab into hidden bars scrolled the page (445 px up at 390 px). The page is put back where the key found it, in
 * the same task, before anything is painted; `quiet` marks that move as the reader's own.
 */
export function useChromeFocus(
  rootRef: RefObject<HTMLElement | null>,
  show: () => void,
  quiet: () => void,
): () => boolean {
  const lastInput = useRef<"keyboard" | "pointer">("pointer");

  useEffect(() => {
    let keyAt = 0;
    let keyY = 0;
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey) return;
      lastInput.current = "keyboard";
      keyAt = Date.now();
      keyY = window.scrollY;
    };
    const onPointer = () => {
      lastInput.current = "pointer";
    };
    const onFocus = (e: FocusEvent) => {
      const root = rootRef.current;
      if (
        root &&
        chromePinned({
          focusInChrome: inChrome(e.target, root),
          lastInput: lastInput.current,
        })
      ) {
        revealNow(root);
        show();
        if (Date.now() - keyAt < KEY_MS && window.scrollY !== keyY) {
          quiet();
          window.scrollTo({
            top: keyY,
            left: window.scrollX,
            behavior: "instant",
          });
        }
      }
    };
    const capture = { capture: true, passive: true } as const;
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("pointerdown", onPointer, capture);
    window.addEventListener("wheel", onPointer, capture);
    window.addEventListener("touchstart", onPointer, capture);
    document.addEventListener("focusin", onFocus);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("pointerdown", onPointer, capture);
      window.removeEventListener("wheel", onPointer, capture);
      window.removeEventListener("touchstart", onPointer, capture);
      document.removeEventListener("focusin", onFocus);
    };
  }, [rootRef, show, quiet]);

  return useCallback(
    () =>
      chromePinned({
        focusInChrome: inChrome(document.activeElement, rootRef.current),
        lastInput: lastInput.current,
      }),
    [rootRef],
  );
}
