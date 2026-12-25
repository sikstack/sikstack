"use client";

import { DESIGN } from "../../content/design";

/**
 * The two ways through a version: its short line (`Path`, or `Changed` on a version without a path) or `All`, each
 * with how many screens it holds, so what the short one leaves out is always in sight. The review frame's bar and, on
 * a version without a path, the build's page share it.
 */
export function Shown({
  kind = "changed",
  changed,
  all,
  only,
  onPick,
  className,
}: {
  kind?: "path" | "changed";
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
      {item(W[kind], changed, only, true)}
      {item(W.all, all, !only, false)}
    </div>
  );
}
