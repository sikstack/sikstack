"use client";

import { useLayoutEffect } from "react";

import { useListen } from "@/lib/listen/store";
import { usePressed } from "@/sikstack/listen/starting";

/**
 * A Listen pressed, answering, changing state or ending moves the page itself: the head's slot takes its held height
 * at the press (F206) and its note changes, the dock comes or goes, and the browser's scroll anchoring then moves the
 * page to keep the text in place (48 px at 390 px when Listen was pressed in the foot bar). That move is the page's,
 * not the reader's: without this the bars read it as a read down and hid, taking the dock that had just come with
 * them. So each such change marks the next moments quiet (`quiet`, as a landing does); a position tick does not.
 * The frame re-renders on every change of the Listen store, so the frame's own layout effect sees each one.
 */
export function useListenQuiet(quiet: () => void): void {
  const listen = useListen();
  const pressed = usePressed();
  // the press, the Listen's unit, its state and its chapter: never its position (`chPos`), which ticks while playing
  const phase = `${pressed ?? ""}|${listen ? `${listen.unit}|${listen.state}|${listen.ch ?? ""}` : "none"}`;
  useLayoutEffect(() => {
    quiet();
  }, [phase, quiet]);
}
