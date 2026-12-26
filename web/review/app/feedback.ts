import type { ReviewFeedback } from "@/sikstack/design/review-frame";
import type { ReviewBuild, ReviewNotesRead, ReviewNoteWrite } from "@/sikstack/design/review-model";

/**
 * The frame's writes to the design host's notes (`page.tsx`), each refusal thrown as the host's own line: a note with
 * the pins it carries (one write; the host numbers them), and a member's removal. No pin is written on its own.
 */
export interface FrameWrites {
  send: (body: ReviewNoteWrite) => Promise<void>;
  remove: (id: string) => Promise<void>;
}

/**
 * Whether the frame reads the build's notes: every build a member opens (shared, unshared, private, newest or earlier)
 * and every shared build a visitor opens.
 */
export function readsNotes(build: ReviewBuild): boolean {
  return build.shared || build.viewer.kind === "member";
}

/**
 * Feedback as the frame on the design host draws it, from the host's read of the build and its notes. The newest
 * version takes new notes and pins from any member (shared, unshared or private) and from a visitor on a shared build;
 * a draft's pins stay in the frame (numbered by its own guess) until Send carries them with the note. Earlier versions
 * show their notes read only. Any member removes any note, wherever the host shows it (`server/design_serve.py`
 * `_write_gate`: a member's removal needs neither sharing nor the newest version); a visitor removes none.
 */
export function frameFeedback(
  build: ReviewBuild,
  read: ReviewNotesRead | null,
  writes: FrameWrites,
): ReviewFeedback | null {
  if (!readsNotes(build)) return null;
  const member = build.viewer.kind === "member";
  const notes = read?.notes ?? [];
  // A visitor who wrote here before (their share cookie's writer) is not asked for a name again: their last note's.
  const named = notes.findLast((n) => n.mine && n.by.guest)?.by.name ?? null;
  return {
    viewer: build.viewer.kind === "guest" ? { kind: "guest", name: build.viewer.name ?? named } : build.viewer,
    notes,
    pins: read?.pins ?? [],
    send: ({ text, pins, name }) => writes.send(member ? { text, pins } : { text, name, pins }),
    remove: member ? writes.remove : undefined,
  };
}
