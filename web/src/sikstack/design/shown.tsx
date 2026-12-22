"use client";

import { DESIGN } from "@/content/design";

/**
 * What a version from 2 on shows: `Changed` (what this version changed, alone) or `All`, each with how many states it
 * holds (a page without states counts one), so what `Changed` leaves out is always in sight. The review frame's bar
 * and pages sheet, and the build's page, share it.
 */
export function Shown({
  changed,
  all,
  only,
  onPick,
  className,
}: {
  changed: number;
  all: number;
  only: boolean;
  onPick: (only: boolean) => void;
  className?: string;
}) {
  const W = DESIGN.shown;
  const item = (word: string, n: number, on: boolean, value: boolean) => (
    <button type="button" className="seg-item" aria-pressed={on} onClick={() => onPick(value)}>
      {word}
      <span className="design-shown-n">{n}</span>
    </button>
  );
  return (
    <div className={className ? `seg ${className}` : "seg"} role="group" aria-label={W.label}>
      {item(W.changed, changed, only, true)}
      {item(W.all, all, !only, false)}
    </div>
  );
}
