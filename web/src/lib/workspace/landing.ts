import type { Workspace } from "./types";

/**
 * Whether a synced Workspace has work in flight (P97-x6, decision D7), so its landing opens on the backlog: a
 * stream holds a phase (what the backlog's Now draws), or something waits on the operator (a stop or a gate, the
 * backlog's first panel). Otherwise the landing is the Agenda. Pure, so a node test reaches it.
 */
export function inFlight(
  ws: Pick<Workspace, "streams" | "pointer">,
): boolean {
  return (
    ws.streams.some((s) => !!s.phase) || ws.pointer.waiting.length > 0
  );
}
