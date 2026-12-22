import type {
  KbListenState,
  KbListenTimeline,
  KbListenTimelineEntry,
} from "@/lib/knowledge/listen";

import { segmentAt } from "./follow";
import type { ServerKey } from "./machine";
import type { ListenFrom } from "./types";

// The listener's voice (the player's Voice row). A switch keeps the place by spoken segment: one document version
// has one list of segments, in one order, whatever the voice, while each voice's audio has its own length. So the
// place is the segment being heard (its index in its chapter's, or the document's, segments), read on the old
// voice's timeline, and the new voice seeks to that segment's start once its timeline has it. The playlist is a
// playable prefix (each unit's leading made parts), so the segment is reachable only once every part before it is
// made in the new voice. A place saved in one voice and resumed in another (Continue listening, a kept place, a
// switch carried across a remount) is the same: read by segment on its own voice's timeline (`placeOn`), then sought
// as a switch's is. Pure, so the place is checked without a media element.

/** Where a voice switch keeps the listener. */
export interface VoicePlace {
  /** The chapter heard (a book), else null. */
  ch: string | null;
  /** The segment heard: its index in the chapter's (a book) or the document's segments; -1 when none is known. */
  seg: number;
  /** Seconds into the chapter (a book) or the document: the place when no segment is known. */
  at: number;
}

function entryOf(
  timeline: Pick<KbListenTimeline, "entries">,
  kind: "doc" | "book",
  ch: string | null,
): KbListenTimelineEntry | undefined {
  return kind === "book"
    ? timeline.entries.find((e) => e.chapter === ch)
    : timeline.entries[0];
}

/** The place at stream time `t` by segment, on the voice heard until now (`at`: seconds into the chapter). */
export function voicePlace(
  timeline: Pick<KbListenTimeline, "entries"> | null,
  kind: "doc" | "book",
  ch: string | null,
  t: number,
  at: number,
): VoicePlace {
  const e = timeline ? entryOf(timeline, kind, ch) : undefined;
  if (!e || e.segments.length === 0) return { ch, seg: -1, at };
  return { ch, seg: segmentAt(e.segments, t), at };
}

/**
 * A saved place, `at` seconds into its chapter (or the document), by segment on the timeline of the voice it was heard
 * in (any Listen of that voice holding the chapter: its own stream's axis). -1: that timeline does not have it.
 */
export function placeOn(
  timeline: Pick<KbListenTimeline, "entries">,
  kind: "doc" | "book",
  ch: string | null,
  at: number,
): VoicePlace {
  const e = entryOf(timeline, kind, ch);
  return voicePlace(timeline, kind, ch, (e?.start ?? 0) + at, at);
}

/**
 * Where Continue listening starts from a saved place, `at` seconds heard in `voice`, read on `timeline` (the server's
 * link to that voice's audio when it is not the state's voice; else the state's own audio). A place in another voice
 * than the state's with no timeline to read it on is none (null), as a place in another language is. A place in no
 * voice's terms (a state recorded before voices) is its seconds.
 */
export function placeFrom(
  at: number,
  voice: string | null | undefined,
  timeline: string | null | undefined,
  state: Pick<KbListenState, "voice" | "play"> | null | undefined,
): ListenFrom | null {
  if (!voice) return at;
  const read =
    timeline ?? (state?.voice === voice ? state.play?.timeline : null) ?? null;
  if (!read && state?.voice && state.voice !== voice) return null;
  return { at, voice, timeline: read };
}

/**
 * Where `place` starts on another voice's stream, or null while it is not on that stream yet (the part holding it,
 * or a part before it, is still being made). A complete chapter with fewer segments (another version's audio plays)
 * takes its last segment; with no segment known, the same seconds into the chapter, once that much is made.
 */
export function voiceSeek(
  timeline: Pick<KbListenTimeline, "entries">,
  kind: "doc" | "book",
  place: VoicePlace,
): number | null {
  const e = entryOf(timeline, kind, place.ch);
  if (!e || !(e.len > 0)) return null;
  if (place.seg < 0) {
    if (place.at <= e.len) return e.start + Math.max(0, place.at);
    return e.complete ? e.start : null;
  }
  const seg = e.segments[place.seg];
  if (seg) return seg.start;
  const last = e.segments[e.segments.length - 1];
  return e.complete && last ? last.start : null;
}

/**
 * While a switched voice is not yet made to the listener's place, a playable prefix elsewhere is no Play: the
 * Listen shows the making (`ready` and `made` read as `making`) until the place is reached.
 */
export function holdKey(key: ServerKey): ServerKey {
  return key === "ready" || key === "made" ? "making" : key;
}
