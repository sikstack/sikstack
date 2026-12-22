"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { Dialog } from "@/sikstack/frame/dialog";

/**
 * A drawing's full view. A flow, state or sequence drawn wider than its column (it scrolls) or scaled
 * below the reader's text size (its 13 px text is drawn smaller) gets a control beside its title; the control opens
 * the drawing whole in the frame's dialog (`Dialog`), at its natural size, scrolling both ways. Escape or Close shuts
 * it, and focus goes back to the control.
 *
 * Whether a drawing needs it is MEASURED in the figure, after hydration, and again when the figure resizes or the
 * fonts load: the server and the first client render draw the control hidden, so they agree. `children` is the
 * drawing for the dialog, rendered on the server (in its old-look island); it mounts only while the dialog is open.
 */
export function DiagramExpand({
  title,
  open: openText,
  openLabel,
  close,
  pane,
  children,
}: {
  /** The dialog's name: the drawing's title. */
  title: string;
  /** The control's words, and its accessible name. */
  open: string;
  openLabel: string;
  close: string;
  /** The full view's region name. */
  pane: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLButtonElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const [show, setShow] = useState(false);
  const [isOpen, setOpen] = useState(false);

  const measure = useCallback(() => {
    const fig = ref.current?.closest("figure, [role='group']");
    if (!fig) return;
    // the drawing the column shows (of a wide and a narrow pair, the one CSS did not hide)
    const svg = Array.from(
      fig.querySelectorAll<SVGSVGElement>("svg.dg__svg"),
    ).find((s) => !s.closest("dialog") && s.getClientRects().length > 0);
    if (!svg) return setShow(false);
    const W = Number(svg.getAttribute("data-dg-w"));
    const fs = parseFloat(getComputedStyle(svg).fontSize) || 15;
    const natural = (W / 15) * fs;
    const drawn = svg.getBoundingClientRect().width;
    let over = false;
    for (
      let el: HTMLElement | null = svg.parentElement;
      el && el !== fig;
      el = el.parentElement
    )
      if (
        el.scrollWidth > el.clientWidth + 1 &&
        getComputedStyle(el).overflowX !== "visible"
      )
        over = true;
    setShow(over || drawn < natural - 1);
  }, []);

  useEffect(() => {
    const fig = ref.current?.closest("figure, [role='group']");
    if (!fig) return;
    measure();
    const ro =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(measure);
    ro?.observe(fig);
    let alive = true;
    document.fonts?.ready.then(() => alive && measure()).catch(() => {});
    return () => {
      alive = false;
      ro?.disconnect();
    };
  }, [measure]);

  return (
    <>
      <button
        ref={ref}
        type="button"
        className="btn btn-quiet blocks-dg-open"
        hidden={!show}
        aria-haspopup="dialog"
        aria-label={openLabel}
        onClick={() => setOpen(true)}
      >
        <svg
          className="blocks-dg-ico"
          viewBox="0 0 16 16"
          aria-hidden="true"
          focusable="false"
        >
          <path d="M9.5 2.5h4v4M13.5 2.5 9 7M6.5 13.5h-4v-4M2.5 13.5 7 9" />
        </svg>
        <span>{openText}</span>
      </button>
      {isOpen ? (
        <Dialog
          label={title}
          className="blocks-dg-dlg"
          initialFocus={closeRef}
          returnFocus={() => ref.current}
          onClose={() => setOpen(false)}
        >
          <div className="blocks-dg-dlg-top">
            <p className="blocks-dg-dlg-title">{title}</p>
            <button
              ref={closeRef}
              type="button"
              className="btn"
              onClick={() => setOpen(false)}
            >
              {close}
            </button>
          </div>
          <div
            className="blocks-dg-pane"
            role="region"
            aria-label={pane}
            tabIndex={0}
          >
            {children}
          </div>
        </Dialog>
      ) : null}
    </>
  );
}
