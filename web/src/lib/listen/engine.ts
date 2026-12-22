import type HlsType from "hls.js";
import type { ErrorData } from "hls.js";

import { LISTEN } from "@/content/listen";
import type {
  KbListenPlay,
  KbListenState,
  KbListenTimeline,
} from "@/lib/knowledge/listen";

import { listenRead, listenSave, listenStart, listenUpdate } from "./actions";
import {
  chapterN,
  chapterStart,
  chapterTitle,
  spanAt,
  spansOf,
  stallKey,
  unitOfKey,
} from "./book";
import { earlierOf, rememberRead } from "./earlier";
import { segmentAt } from "./follow";
import {
  polls,
  replaced,
  serverKey,
  step,
  switchList,
  type ListenKey,
  type MachineEvent,
} from "./machine";
import {
  getListen,
  getPrefs,
  patchListen,
  setListen,
  setPrefs,
  type ListenEngine,
} from "./store";
import type {
  Listen,
  ListenEntry,
  ListenFrom,
  ListenHeard,
  ListenSeed,
} from "./types";
import {
  holdKey,
  placeOn,
  voicePlace,
  voiceSeek,
  type VoicePlace,
} from "./voice";

// P41-sr.W1 — the player's engine: the one `<audio>` element of the page, created by the
// persistent host (`ListenHost`, mounted above the routes from the root layout), and
// everything that moves a Listen (`11-listen` F19, F33; P41-sr.R3).
//
//  - Native HLS where the element says it plays `application/vnd.apple.mpegurl`; else
//    hls.js (its light build, loaded only then, no worker: a blob worker would fall to
//    the reader's `script-src`). One source per Listen, `play.playlist`, attached once
//    `len` is set; its EVENT form grows under the same URL while the making goes on.
//  - The F19 machine (`./machine`): the server's keys from P41-sr.B1's mapping, every
//    playback key from the element's events and the presses.
//  - A new `play.list` (the audio changed) never takes the source at `ended` or under a
//    sounding element: it waits for a press (Play, Start over, Try again), R3's rule.
//  - The state is polled while the making moves (6 s visible, 30 s hidden); the timeline
//    is re-read while it is incomplete; Media Session carries the lock screen; the
//    position is saved about every 15 s while playing, on pause and on seek, and a
//    `pagehide` beacon posts the last one.
//
// P41-sr.W2 — books: a chapter's Listen is the book from that chapter, one playlist (B2).
// The timeline's entries are its chapters: the chapter heard, the position in it, its
// follow-along segments and every chapter seek come from the timeline's `start` and
// `len`. A stall at the end of a made chapter whose next chapter is not made is
// `next-waiting`; the playlist only grows, so it plays on by itself, never a source swap.
// The position a book saves is the chapter's (`chapter` + seconds into it, F2).
//
// P41-sr.F3 — a book Listen keeps to its own language (B1's `listen.lang`): the title of
// the chapter heard (the dock, the player, the lock screen, the live region) is the
// timeline entry's, the audio's own; before the timeline is read, the page's only in the
// Listen's language, else the chapter's place (`Chapter 2`).
//
// P41-sr.F4 — the press that replaces a stale unit: the press attaches the page's list
// inside its gesture, and start (B1's `ensure_unit`) may replace a unit that list names,
// whose URLs then answer 404 (B2). Start's answer then takes the new list at once, where
// the listener is (`replaced`); a fault met while start is out waits for that answer.
// Every other new list still waits for a press (R3).
//
// The voice (the player's Voice row) is the listener's, like speed: every call names the voice heard, and a
// switch saves the pick with the position, drops the old voice's source and starts the Listen in the new one.
// The place is kept by spoken segment (`./voice`): the segment heard in the old voice's timeline, sought in the
// new voice's once its timeline has it. Until then the Listen shows the making (`holdKey`), never a Play at
// another place; then it plays on from that segment if it was sounding, else waits there, paused.
//
// A place is seconds on one voice's timeline, and the pick is one value. A place heard in another voice than the one
// the Listen plays (Continue listening after a pick made elsewhere, a place kept mid-switch, a switch carried across
// the host's remount) takes the same path: read by segment on its own voice's timeline (`heard`, `readPlace`), then
// sought as a switch's place is. Until it lands, every save keeps it under the voice it was heard in; landed, it is
// saved in the new voice, which saves the pick. Offline, a switch is refused: what is buffered plays on.

const HLS_TYPE = "application/vnd.apple.mpegurl";
const POLL_MS = 6000;
const POLL_HIDDEN_MS = 30000;
const SAVE_MS = 15000;
const SKIP = 15;
const MAX_SECONDS = 14400;

type HlsClass = typeof HlsType;

const SOUNDING: readonly ListenKey[] = [
  "loading",
  "playing",
  "buffering",
  "offline-play",
];

/** Not sounding, but asked to: the stream waits for the making, or a Listen's first audio starts by itself once made. */
const ASKED: readonly ListenKey[] = ["next-waiting", "waiting", "making"];

function clampSeconds(t: number): number {
  return Math.min(MAX_SECONDS, Math.max(0, Math.round(t * 1000) / 1000));
}

/** A state for a key read by the press itself (the page had none for it). */
function blankState(): KbListenState {
  return {
    listen: {
      kind: "doc",
      org: "",
      project: "",
      doc: null,
      book: null,
      from_chapter: null,
      lang: "",
    },
    state: "none",
    old: false,
    updating: false,
    so_far: true,
    len: null,
    made: { parts: 0, of: 0, chapters: [], through: null },
    part: null,
    left_seconds: null,
    waiting: false,
    runner_last_seen: null,
    failure: null,
    entries: [],
    position: null,
    resume: null,
    speed: 1,
    follow: true,
    kept: false,
    play: null,
  };
}

/** The key a Listen calls with: its own, in the voice heard (absent: the server's stored pick). */
function keyOf(l: Pick<Listen, "key" | "voice">) {
  return l.voice ? { ...l.key, voice: l.voice } : l.key;
}

/** An answer about another voice than the one heard now (a read sent before a switch): not this Listen's. */
function otherVoice(l: Listen | null, s: KbListenState): boolean {
  return !!l?.voice && !!s.voice && s.voice !== l.voice;
}

function entriesOf(s: KbListenState): ListenEntry[] {
  return s.entries.map((e) => ({
    chapter: e.chapter,
    state: e.state,
    len: e.len ?? null,
    part: e.part ? { n: e.part.n, of: e.part.of } : null,
    left: e.left_seconds ?? null,
  }));
}

/**
 * Where `t` (stream seconds) is in a book: the chapter heard, the position in it and its
 * length (made, or its playable prefix). Before the timeline is read, the start chapter.
 * Its title is the audio's (P41-sr.F3, `chapterTitle`), else the chapter's place.
 */
function placeAt(l: Listen, t: number): Partial<Listen> {
  if (l.kind !== "book") {
    return { chPos: t, chLen: l.len, chSoFar: l.soFar };
  }
  const i = spanAt(l.spans, t);
  const ch = i >= 0 ? l.spans[i].chapter : (l.ch ?? l.from);
  const start = i >= 0 ? l.spans[i].start : 0;
  const entry = l.entries.find((e) => e.chapter === ch);
  const made = entry?.state === "made";
  const len =
    made && entry?.len != null
      ? entry.len
      : i >= 0
        ? l.spans[i].len
        : (entry?.len ?? null);
  const named = chapterTitle(l, ch);
  return {
    ch,
    chPos: Math.max(0, t - start),
    chLen: len,
    chSoFar: !made,
    title: named?.title ?? LISTEN.dock.chapter(chapterN(l, ch) ?? 1),
    titleLang: named?.lang ?? null,
  };
}

export function createEngine(
  audio: HTMLAudioElement,
): ListenEngine & { destroy(): void } {
  let Hls: HlsClass | null = null;
  let hlsLoading: Promise<HlsClass | null> | null = null;
  let hls: HlsType | null = null;
  let recovered = false;
  /** The list the element plays, and a newer one waiting for a press. */
  let attached: string | null = null;
  let pending: KbListenPlay | null = null;
  /** The element cannot simply resume (a fault, offline, the session): the next press re-attaches. */
  let broken = false;
  /** Where a native source starts once its metadata is in. */
  let startAt = 0;
  let timeline: KbListenTimeline | null = null;
  let timelineBusy = false;
  let pollTimer: ReturnType<typeof setTimeout> | null = null;
  let lastSave = 0;
  let lastPositionState = 0;
  /** A send id: an answer lands only if no newer press was made since. */
  let sid = 0;
  /** The press whose start is out (its send id, else 0), and a fault met meanwhile (F4). */
  let starting = 0;
  let held = false;
  /** The last state read (the chapters' making, for next-waiting). */
  let lastState: KbListenState | null = null;
  /** The last press's seed, for a press made offline. */
  let lastSeed: { seed: ListenSeed; from: ListenFrom } | null = null;
  /**
   * A voice switch's place, until the new voice's timeline has it; `sound`: play on from there. `reading`: the place
   * is still being read on the timeline of the voice it was heard in (`readPlace`).
   */
  let voiceAt: (VoicePlace & { sound: boolean; reading?: boolean }) | null =
    null;
  const offs: (() => void)[] = [];

  // P41-sr.W2: Chromium's own HLS (Chrome answers "maybe") plays an EVENT playlist without
  // ENDLIST as live: it loads only near the live edge and stalls at the first part
  // boundary when more than a few parts lie ahead (seen: a made chapter of four parts
  // stopped at 0:10, `seekable` empty, its middle parts never requested). hls.js plays
  // the same playlist end to end, so a Chromium browser with MSE takes hls.js; WebKit
  // (Safari, every iOS browser) keeps its native HLS, the lock screen's path (R3).
  const chromium = (): boolean => {
    const ua = (
      navigator as { userAgentData?: { brands?: { brand: string }[] } }
    ).userAgentData;
    return !!ua?.brands?.some((b) => /Chromium/i.test(b.brand));
  };
  const mse = (): boolean =>
    typeof MediaSource !== "undefined" &&
    MediaSource.isTypeSupported('audio/mp4; codecs="mp4a.40.2"');
  const native = (): boolean =>
    audio.canPlayType(HLS_TYPE) !== "" && !(chromium() && mse());
  const loadHls = (): Promise<HlsClass | null> => {
    hlsLoading ??= import("hls.js/light")
      .then((m) => (m.default.isSupported() ? (Hls = m.default) : null))
      .catch(() => null);
    return hlsLoading;
  };
  // Ready before the first press, so the press can attach and play inside its gesture.
  if (!native()) void loadHls();

  // ---- the machine -----------------------------------------------------------------
  function mach(e: MachineEvent): void {
    const l = getListen();
    if (!l) return;
    const next = step({ key: l.state, back: l.back }, e);
    if (next.key === l.state && next.back === l.back) return;
    const patch: Partial<Listen> = { state: next.key, back: next.back };
    const stops =
      next.key === "offline-stopped" ||
      next.key === "fail-play" ||
      next.key === "fail-session";
    if (stops) {
      patch.stoppedAt = attached ? audio.currentTime : l.pos;
      broken = true;
    }
    patchListen(patch);
    if (stops && !audio.paused) audio.pause();
    mediaState();
    schedule();
  }

  // ---- the source --------------------------------------------------------------------
  function ahead(): number {
    const t = audio.currentTime;
    const b = audio.buffered;
    for (let i = 0; i < b.length; i += 1) {
      if (b.start(i) <= t + 0.25 && t <= b.end(i)) return b.end(i) - t;
    }
    return 0;
  }

  function detach(): void {
    if (hls) {
      hls.destroy();
      hls = null;
    }
    if (audio.getAttribute("src") !== null) {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
    }
    attached = null;
  }

  function hlsAttach(H: HlsClass, url: string, at: number): void {
    recovered = false;
    hls = new H({
      enableWorker: false,
      startPosition: at,
      lowLatencyMode: false,
      backBufferLength: 90,
    });
    hls.on(H.Events.ERROR, (_e, data) => onHlsError(data));
    hls.loadSource(url);
    hls.attachMedia(audio);
  }

  /** Attach a source at `at` seconds; with `sound`, play it (in the press's gesture when synchronous). */
  function attach(play: KbListenPlay, at: number, sound: boolean): void {
    detach();
    broken = false;
    attached = play.list;
    const speed = getListen()?.speed ?? 1;
    if (native()) {
      startAt = at;
      audio.src = play.playlist;
      audio.defaultPlaybackRate = speed;
      audio.playbackRate = speed;
      if (sound) playNow();
      return;
    }
    if (Hls) {
      hlsAttach(Hls, play.playlist, at);
      audio.defaultPlaybackRate = speed;
      audio.playbackRate = speed;
      if (sound) playNow();
      return;
    }
    // hls.js still loading (rare: the press came first). A refusal after it reads `tap`.
    void loadHls().then((H) => {
      if (attached !== play.list) return;
      if (!H) {
        mach({ t: "error" });
        return;
      }
      hlsAttach(H, play.playlist, at);
      audio.defaultPlaybackRate = speed;
      audio.playbackRate = speed;
      if (sound) playNow();
    });
  }

  function playNow(): void {
    const p = audio.play();
    if (!p) return;
    p.catch((err: unknown) => {
      const name = (err as { name?: string } | null)?.name;
      if (name === "NotAllowedError") mach({ t: "rejected" });
      else if (name === "AbortError") return;
      else void fault();
    });
  }

  /** A fault the element or hls.js could not get past: offline, the session, or a dropped connection. */
  async function fault(): Promise<void> {
    const l = getListen();
    if (!l) return;
    broken = true;
    if (!navigator.onLine) {
      offline();
      return;
    }
    // P41-sr.F4: start's answer decides it; it may have replaced the unit just attached.
    if (starting !== 0 && starting === sid) {
      held = true;
      return;
    }
    const unit = l.unit;
    const res = await listenRead(keyOf(l));
    if (getListen()?.unit !== unit) return;
    mach(!res.ok && res.status === 401 ? { t: "session" } : { t: "error" });
  }

  function onHlsError(data: ErrorData): void {
    if (!data.fatal) return;
    if (data.type === "mediaError" && !recovered && hls) {
      recovered = true;
      hls.recoverMediaError();
      return;
    }
    hls?.stopLoad();
    broken = true;
    const code = (data.response as { code?: number } | undefined)?.code;
    if (code === 401) mach({ t: "session" });
    else void fault();
  }

  function offline(): void {
    const l = getListen();
    if (!l) return;
    if (l.state === "offline-play") mach({ t: "stall" });
    else mach({ t: "offline", loaded: attached ? ahead() : 0 });
  }

  // ---- the server ----------------------------------------------------------------------
  /** A server answer's data (not the key): lengths, the making, where it plays. */
  function absorb(s: KbListenState): void {
    const l = getListen();
    if (!l || otherVoice(l, s)) return;
    const fp = s.failure?.part ?? null;
    const part = fp
      ? { n: fp.n, of: fp.of }
      : s.part
        ? { n: s.part.n, of: s.part.of }
        : l.part;
    lastState = s;
    // P64-3y.F2: what this read says of the book's chapters, for a later Listen that starts after them.
    if (l.kind === "book") rememberRead(l.unit, s, l.lang);
    const before = l.title;
    const patch: Partial<Listen> = {
      old: s.old,
      updating: s.updating || (l.updating && s.old),
      soFar: s.so_far,
      len: s.len,
      part,
      parts: s.made.of || l.parts,
      partsMade: s.made.parts,
      left: s.left_seconds,
      seen: s.runner_last_seen,
      entries: entriesOf(s),
      making: s.part?.chapter ?? null,
      // P41-sr.F3: the language the audio is in, as the server resolved it.
      ...(l.kind === "book" && s.listen.lang ? { lang: s.listen.lang } : {}),
      // The voice heard: the listener's pick on this page, else the server's voice in effect.
      ...(!l.voice && s.voice ? { voice: s.voice } : {}),
      ...(s.voices && s.voices.join() !== l.voices?.join()
        ? { voices: s.voices }
        : {}),
    };
    if (s.play) {
      const verdict = switchList(attached, s.play.list, "sounding");
      if (verdict === "now") patch.play = s.play;
      else if (verdict === "later") pending = s.play;
      else pending = null;
    }
    patchListen(patch);
    const now = getListen();
    if (now) {
      // A voice switch's place is the old voice's until it lands (`land`): no placing on this voice's axis before.
      if (!voiceAt) {
        patchListen(placeAt(now, attached ? audio.currentTime : now.pos));
      }
      retitle(before);
      void readTimeline(attached ? now.play : (s.play ?? now.play), s.len);
    }
  }

  /** The lock screen follows a title the server or the timeline named (P41-sr.F3). */
  function retitle(before: string): void {
    const l = getListen();
    if (l && attached && l.title !== before) metadata();
  }

  function schedule(): void {
    if (pollTimer) clearTimeout(pollTimer);
    pollTimer = null;
    const l = getListen();
    if (!l || !polls(l.state, l.soFar, l.updating)) return;
    pollTimer = setTimeout(
      () => void poll(),
      document.visibilityState === "hidden" ? POLL_HIDDEN_MS : POLL_MS,
    );
  }

  async function poll(): Promise<void> {
    const l = getListen();
    if (!l) return;
    const unit = l.unit;
    if (!navigator.onLine) {
      schedule();
      return;
    }
    const res = await listenRead(keyOf(l));
    if (getListen()?.unit !== unit) return;
    if (res.ok) answer(res.state);
    else if (res.status === 401) mach({ t: "session" });
    schedule();
  }

  /** A poll's or an update's answer: the data, then the key; made in full while waiting starts it. */
  function answer(s: KbListenState): void {
    if (otherVoice(getListen(), s)) return;
    const before = getListen()?.state;
    absorb(s);
    const key = serverKey(s);
    mach({ t: "server", key: voiceAt ? holdKey(key) : key });
    const l = getListen();
    if (l && before !== "loading" && l.state === "loading" && l.play) {
      attach(l.play, l.pos, true);
    }
    land();
  }

  /**
   * A voice switch's place in the new voice (`voiceAt`): once the timeline read has its segment, seek there, and
   * play on if the Listen was sounding (else wait there, paused). Until then the making shows.
   */
  function land(): void {
    if (!voiceAt || voiceAt.reading) return;
    const l = getListen();
    if (!l || !l.play || !timeline || timeline.list !== l.play.list) return;
    const at = voiceSeek(timeline, l.kind, voiceAt);
    if (at === null) {
      if (l.state === "loading") {
        const key = lastState ? holdKey(serverKey(lastState)) : "making";
        mach({ t: "started", key, attached: false });
      }
      return;
    }
    const sound = voiceAt.sound;
    voiceAt = null;
    const spans = spansOf(timeline);
    const placed = placeAt({ ...l, spans }, at);
    const segs = segsOf(placed.ch ?? null);
    patchListen({
      spans,
      ...placed,
      pos: at,
      stoppedAt: null,
      segs,
      seg: segmentAt(segs, at),
      heard: undefined,
    });
    // The place is this voice's now: saved in it, which saves the pick.
    save(true, true);
    if (sound) {
      mach({ t: "press" });
      attach(l.play, at, true);
    } else {
      mach({ t: "placed" });
    }
    schedule();
  }

  /**
   * A place on another voice's timeline than the one the Listen plays (`heard`): read by segment there, once, then
   * sought in this voice as a switch's is (`land`). With no timeline to read it on, no place: the chapter's start.
   */
  function readPlace(sound: boolean): void {
    const l = getListen();
    if (!l?.heard) return;
    const ch = l.kind === "book" ? (l.ch ?? l.from) : null;
    const at = l.chPos;
    const url = l.heard.timeline;
    const mark = { ch, seg: -1, at: 0, sound, reading: true };
    voiceAt = mark;
    const read: Promise<KbListenTimeline | null> = url
      ? fetch(url, { cache: "no-store", credentials: "same-origin" }).then(
          (res) => (res.ok ? (res.json() as Promise<KbListenTimeline>) : null),
        )
      : Promise.resolve(null);
    void read
      .catch(() => null)
      .then((heard) => {
        if (voiceAt !== mark) return;
        const p = heard ? placeOn(heard, l.kind, ch, at) : null;
        voiceAt = {
          ...(p && p.seg >= 0 ? p : { ch, seg: -1, at: 0 }),
          sound: mark.sound,
        };
        land();
      });
  }

  async function readTimeline(
    play: KbListenPlay | null,
    len: number | null,
  ): Promise<void> {
    if (!play || timelineBusy) return;
    if (
      timeline &&
      timeline.list === play.list &&
      (timeline.complete || timeline.len >= (len ?? 0) - 0.01)
    ) {
      return;
    }
    timelineBusy = true;
    try {
      const res = await fetch(play.timeline, {
        cache: "no-store",
        credentials: "same-origin",
      });
      if (!res.ok) return;
      const next = (await res.json()) as KbListenTimeline;
      timeline = next;
      const l = getListen();
      if (!l || l.play?.list !== next.list) return;
      if (voiceAt) {
        land();
        return;
      }
      const t = attached ? audio.currentTime : l.pos;
      const spans = spansOf(next);
      const placed = placeAt({ ...l, spans }, t);
      const segs = segsOf(placed.ch ?? null);
      patchListen({ spans, ...placed, segs, seg: segmentAt(segs, t) });
      retitle(l.title);
    } catch {
      // the next poll reads it again
    } finally {
      timelineBusy = false;
      // P41-sr.F4: the Listen took another list while this read was out (a replaced
      // unit's): read that one's, since a made list is not polled again.
      const cur = getListen();
      if (cur?.play && cur.play.list !== play.list) {
        void readTimeline(cur.play, cur.len);
      }
    }
  }

  /** The heard chapter's follow-along segments (a document: its one entry's). */
  function segsOf(ch: string | null) {
    if (!timeline) return [];
    const l = getListen();
    const e =
      l?.kind === "book"
        ? timeline.entries.find((x) => x.chapter === ch)
        : timeline.entries[0];
    return e?.segments ?? [];
  }

  // ---- the position ----------------------------------------------------------------------
  /** What a position write carries: a book's is the chapter heard and the seconds into it (F2). */
  function where(l: Listen, t: number) {
    // A place not yet landed in the voice picked is the voice heard's: kept there, never another's seconds.
    const key = l.heard ? { ...l.key, voice: l.heard.voice } : keyOf(l);
    if (l.kind !== "book") {
      return {
        ...key,
        seconds: clampSeconds(t),
        speed: l.speed,
        follow: l.follow,
      };
    }
    const p = placeAt(l, t);
    return {
      ...key,
      ...(p.ch ? { chapter: p.ch } : {}),
      seconds: clampSeconds(p.chPos ?? t),
      speed: l.speed,
      follow: l.follow,
    };
  }

  function save(force: boolean, always = false): void {
    const l = getListen();
    if (!l || (!attached && !always)) return;
    const now = Date.now();
    if (!force && now - lastSave < SAVE_MS) return;
    lastSave = now;
    void listenSave(where(l, attached ? audio.currentTime : l.pos))
      .then((res) => {
        // Made parts play on without the session (their keys are the capability), so
        // the save is where an expired session shows first: say it, rather than play on
        // with the position no longer kept (F19 fail-session).
        if (!res.ok && res.status === 401 && getListen()?.unit === l.unit) {
          mach({ t: "session" });
        }
      })
      .catch(() => {});
  }

  function beacon(): void {
    const l = getListen();
    if (!l || !attached) return;
    try {
      navigator.sendBeacon(
        "/api/listen/position",
        JSON.stringify(where(l, audio.currentTime)),
      );
    } catch {
      // a beacon is best effort
    }
  }

  function tick(): void {
    const l = getListen();
    if (!l || !attached) return;
    const t = audio.currentTime;
    const loaded = ahead();
    const placed = placeAt(l, t);
    if (l.kind === "book" && placed.ch !== l.ch) {
      // The next chapter starts: its title, its segments; the lock screen follows (F7).
      const segs = segsOf(placed.ch ?? null);
      patchListen({ ...placed, pos: t, loaded, segs, seg: segmentAt(segs, t) });
      metadata();
    } else {
      const seg = segmentAt(l.segs, t);
      if (
        Math.floor(t) !== Math.floor(l.pos) ||
        seg !== l.seg ||
        Math.floor(loaded) !== Math.floor(l.loaded) ||
        placed.chLen !== l.chLen
      ) {
        patchListen({ ...placed, pos: t, seg, loaded });
      }
    }
    if (l.state === "playing") save(false);
    if (Date.now() - lastPositionState > 5000) positionState();
  }

  // ---- Media Session (the lock screen) ------------------------------------------------------
  function session(): void {
    const ms =
      typeof navigator !== "undefined" ? navigator.mediaSession : undefined;
    const l = getListen();
    if (!ms || !l) return;
    metadata();
    const set = (
      action: MediaSessionAction,
      handler: MediaSessionActionHandler | null,
    ) => {
      try {
        ms.setActionHandler(action, handler);
      } catch {
        // an action this browser does not know
      }
    };
    // ±15 s (F4), the lock screen's own skip; never previous/next beside it (R3).
    set("play", () => engine.play());
    set("pause", () => engine.pause());
    set("seekbackward", () => engine.seek(audio.currentTime - SKIP));
    set("seekforward", () => engine.seek(audio.currentTime + SKIP));
    set("seekto", (d) => {
      if (typeof d.seekTime === "number") engine.seek(d.seekTime);
    });
    set("previoustrack", null);
    set("nexttrack", null);
  }

  /** The lock screen's words: a book's title is the chapter heard, its album the book (W2). */
  function metadata(): void {
    const ms =
      typeof navigator !== "undefined" ? navigator.mediaSession : undefined;
    const l = getListen();
    if (!ms || !l) return;
    try {
      ms.metadata = new MediaMetadata({
        title: l.title,
        album: l.book?.title ?? l.title,
      });
    } catch {
      // no metadata here
    }
  }

  function positionState(): void {
    const ms = navigator.mediaSession;
    const l = getListen();
    if (!ms?.setPositionState || !l || !attached) return;
    lastPositionState = Date.now();
    const position = audio.currentTime;
    const duration = Math.max(l.len ?? 0, position);
    if (!(duration > 0)) return;
    try {
      ms.setPositionState({
        duration,
        playbackRate: audio.playbackRate || 1,
        position: Math.min(position, duration),
      });
    } catch {
      // an inconsistent moment (a seek in flight); the next tick sets it
    }
  }

  function mediaState(): void {
    const ms = navigator.mediaSession;
    const l = getListen();
    if (!ms) return;
    ms.playbackState = !l
      ? "none"
      : l.state === "playing" ||
          l.state === "buffering" ||
          l.state === "offline-play"
        ? "playing"
        : attached
          ? "paused"
          : "none";
  }

  /** The stream waits at the end of a made chapter whose next chapter is not made (F10 next-waiting). */
  function atChapterEnd(): boolean {
    const l = getListen();
    if (!l || l.kind !== "book" || !lastState) return false;
    const t = audio.currentTime;
    const i = spanAt(l.spans, t);
    if (i < 0) return false;
    const sp = l.spans[i];
    if (!sp.complete || t < sp.start + sp.len - 1.5) return false;
    return stallKey(lastState, sp.chapter) === "next-waiting";
  }

  // ---- the element's events --------------------------------------------------------------
  const on = (name: string, fn: () => void, target: EventTarget = audio) => {
    target.addEventListener(name, fn);
    offs.push(() => target.removeEventListener(name, fn));
  };
  on("loadedmetadata", () => {
    if (startAt > 0 && !hls) {
      try {
        audio.currentTime = startAt;
      } catch {
        // seeked once seekable
      }
    }
    startAt = 0;
  });
  on("playing", () => {
    mach({ t: "playing" });
    // iOS forgets handlers registered before the element is Now Playing: set them on every `playing` (R3).
    session();
    positionState();
  });
  on("waiting", () => {
    if (!navigator.onLine) offline();
    else mach({ t: "stall", next: atChapterEnd() });
  });
  on("pause", () => {
    const l = getListen();
    if (!l || audio.ended || !attached) return;
    if (
      l.state === "playing" ||
      l.state === "buffering" ||
      l.state === "offline-play"
    ) {
      mach({ t: "pause" });
      save(true);
    }
    mediaState();
  });
  on("ended", () => {
    // The end of the stream: never a source swap here (R3), whatever is pending.
    const l = getListen();
    if (!l) return;
    patchListen({ pos: audio.currentTime });
    mach({ t: "ended" });
    save(true);
  });
  on("timeupdate", tick);
  on("progress", tick);
  on("seeked", () => {
    tick();
    save(true);
    positionState();
  });
  on("ratechange", positionState);
  on("error", () => {
    if (hls || !attached) return;
    void fault();
  });
  on("offline", offline, window);
  on(
    "online",
    () => {
      const l = getListen();
      if (!l) return;
      const was = l.state;
      mach({ t: "online" });
      if (was !== "offline-start") return;
      // "Listen can start once you're back online" (F10): a press made offline goes on now.
      const cur = getListen();
      if (
        cur?.state === "loading" &&
        !attached &&
        lastSeed &&
        unitOfKey(lastSeed.seed.key) === cur.unit
      ) {
        engine.start(lastSeed.seed, lastSeed.from);
      } else {
        void poll();
      }
    },
    window,
  );
  on("pagehide", beacon, window);
  on(
    "visibilitychange",
    () => {
      if (document.visibilityState === "hidden") beacon();
      schedule();
    },
    document,
  );

  /** Start the Listen in the voice just picked (a switch, or Try again after its start failed). */
  function voiceStart(): void {
    const l = getListen();
    if (!l || !voiceAt) return;
    sid += 1;
    const my = sid;
    starting = 0;
    held = false;
    const unit = l.unit;
    void listenStart(keyOf(l)).then(
      (res) => {
        if (my !== sid || getListen()?.unit !== unit) return;
        if (!res.ok) {
          mach(res.status === 401 ? { t: "session" } : { t: "error" });
          return;
        }
        absorb(res.state);
        // Made to the place already: `loading` holds until the timeline lands it; else the making shows.
        mach({ t: "started", key: serverKey(res.state), attached: false });
        land();
        schedule();
      },
      () => {
        if (my === sid) mach({ t: "error" });
      },
    );
  }

  // ---- the presses -----------------------------------------------------------------------
  const engine: ListenEngine & { destroy(): void } = {
    start(seed: ListenSeed, from: ListenFrom) {
      sid += 1;
      const my = sid;
      starting = my;
      held = false;
      lastSeed = { seed, from };
      const prev = getListen();
      if (prev && attached) save(true);
      detach();
      pending = null;
      timeline = null;
      voiceAt = null;
      const prefs = getPrefs();
      const s0 = seed.state ?? blankState();
      // The listener's voice carries from one Listen to the next, like speed. The page read its state in the
      // voice stored at its load; a voice picked since is other audio, so that state is no place to play from:
      // start's answer brings the picked voice's. A pick the server no longer offers (its voices changed under the
      // page) is none: the voice it offers in effect plays.
      const offered = s0.voices ?? prev?.voices;
      const wanted = prefs?.voice ?? prev?.voice ?? s0.voice;
      const voice =
        wanted && offered && !offered.includes(wanted)
          ? s0.voice && offered.includes(s0.voice)
            ? s0.voice
            : offered[0]
          : wanted;
      const mine = !voice || !s0.voice || s0.voice === voice;
      // A place heard in another voice lands by segment (`readPlace`); with no timeline to read it on, it is none.
      const other =
        typeof from !== "number" && !!voice && from.voice !== voice
          ? { voice: from.voice, timeline: from.timeline }
          : null;
      const placed: ListenHeard | null = other?.timeline ? other : null;
      const at =
        typeof from === "number" ? from : other && !placed ? 0 : from.at;
      const s: KbListenState = mine
        ? s0
        : { ...blankState(), listen: s0.listen, voice, voices: s0.voices };
      lastState = mine ? seed.state : null;
      const fp = s.failure?.part ?? null;
      const book = "book" in seed.key ? seed.book : null;
      const entries = entriesOf(s);
      const fromCh = book
        ? (("book" in seed.key ? seed.key.from_chapter : undefined) ??
          entries.find((e) => e.state !== "unavailable")?.chapter ??
          book.chapters[0]?.key ??
          null)
        : null;
      // P64-3y.F2: the chapters before this Listen's first one, as the reads already made say (F211's rows).
      const unit = unitOfKey(seed.key);
      const heard = s.listen.lang || seed.lang;
      if (book && mine) {
        rememberRead(unit, seed.read, heard);
        rememberRead(unit, seed.state, heard);
      }
      const base: Listen = {
        unit,
        key: seed.key,
        kind: book ? "book" : "doc",
        // A book's title is placed below (`placeAt`): the audio's, never another language's.
        title: seed.title,
        titleLang: seed.lang,
        // P41-sr.F3: the audio's language (the state's), else the language the seed reads.
        lang: s.listen.lang || seed.lang,
        href: seed.href,
        book,
        from: fromCh,
        ch: fromCh,
        chPos: at,
        chLen: null,
        chSoFar: s.so_far,
        making: s.part?.chapter ?? null,
        entries,
        ...(book ? { earlier: earlierOf(unit, heard, book, fromCh) } : {}),
        spans: [],
        state: "loading",
        back: null,
        old: s.old,
        updating: s.updating,
        soFar: s.so_far,
        len: s.len,
        pos: at,
        part: fp
          ? { n: fp.n, of: fp.of }
          : s.part
            ? { n: s.part.n, of: s.part.of }
            : null,
        parts: s.made.of,
        partsMade: s.made.parts,
        left: s.left_seconds,
        seen: s.runner_last_seen,
        loaded: 0,
        stoppedAt: null,
        // F3: the listener's speed and follow along carry from one Listen to the next.
        speed: prefs?.speed ?? prev?.speed ?? s0.speed,
        follow: prefs?.follow ?? prev?.follow ?? s0.follow,
        ...(voice ? { voice } : {}),
        ...((s0.voices ?? prev?.voices)
          ? { voices: s0.voices ?? prev?.voices }
          : {}),
        ...(placed ? { heard: placed } : {}),
        play: s.play,
        segs: [],
        seg: -1,
      };
      const l: Listen = { ...base, ...placeAt(base, at) };
      setListen(l);
      mediaState();
      if (!navigator.onLine) {
        mach({ t: "offline", loaded: 0 });
        return;
      }
      // A place heard in another voice: nothing attached at the press; it lands by segment, as a switch's does.
      if (placed) readPlace(true);
      // Playable now (made, or its first part): sound it inside the press (iOS, R3).
      else if (s.play && s.len !== null && s.len > 0) attach(s.play, at, true);
      // A book's titles are the timeline's (P41-sr.F3): read it now, not after the start's answer.
      if (book && s.play) void readTimeline(s.play, s.len);
      if (placed) {
        voiceStart();
        return;
      }
      void listenStart(voice ? { ...seed.key, voice } : seed.key).then(
        (res) => {
          if (my !== sid) return;
          starting = 0;
          const faulted = held;
          held = false;
          if (!res.ok) {
            if (res.status === 401) mach({ t: "session" });
            else if (faulted) void fault();
            else if (!attached) mach({ t: "error" });
            return;
          }
          // P41-sr.F4: start replaced a unit the attached list names (its URLs now 404):
          // drop that list and go on as if nothing was attached at the press, from where the
          // listener is (nothing heard yet: the press's own place). The answer's list then
          // plays at once, its made prefix, or the making shows; a paused Listen takes it
          // at the next press. Never a false "connection dropped".
          const swap =
            attached !== null &&
            attached === s.play?.list &&
            replaced(s, res.state);
          if (swap) {
            const l = getListen();
            const t = l && l.state !== "loading" ? audio.currentTime : at;
            const sound = !!l && SOUNDING.includes(l.state);
            detach();
            timeline = null;
            patchListen({ pos: t, stoppedAt: null, segs: [], seg: -1 });
            if (sound) mach({ t: "press" });
          }
          absorb(res.state);
          mach({
            t: "started",
            key: serverKey(res.state),
            attached: attached !== null,
          });
          const cur = getListen();
          if (
            cur &&
            cur.state === "loading" &&
            !attached &&
            cur.play &&
            (cur.len ?? 0) > 0
          ) {
            attach(cur.play, cur.pos, true);
          } else if (faulted && !swap) {
            void fault();
          }
          schedule();
        },
        () => {
          // No answer at all (the call failed): a fault it held is decided now (F4).
          if (my !== sid) return;
          starting = 0;
          if (held) {
            held = false;
            void fault();
          }
        },
      );
    },

    play() {
      const l = getListen();
      if (!l) return;
      if (l.state === "finished") {
        engine.startOver();
        return;
      }
      if (!navigator.onLine) {
        offline();
        return;
      }
      if (voiceAt) {
        // A switched voice not yet made to the place: it plays from there once it is. A Listen carried to a new host
        // has read nothing in that voice yet: its timeline, else its start.
        voiceAt.sound = true;
        mach({ t: "press" });
        if (l.play) void readTimeline(l.play, l.len);
        else voiceStart();
        land();
        return;
      }
      if (pending) {
        // The audio changed (Update audio landed): it takes the source now, at a press.
        const next = pending;
        pending = null;
        timeline = null;
        patchListen({ play: next, segs: [], seg: -1 });
        mach({ t: "press" });
        attach(next, l.pos, true);
        void readTimeline(next, l.len);
        return;
      }
      if (!l.play) return;
      if (!attached || broken) {
        mach({ t: "press" });
        attach(l.play, l.stoppedAt ?? l.pos, true);
        void readTimeline(l.play, l.len);
        return;
      }
      if (l.state === "ready" || l.state === "tap") mach({ t: "press" });
      playNow();
    },

    pause() {
      const l = getListen();
      if (!l) return;
      if (!audio.paused) audio.pause();
      if (voiceAt) voiceAt.sound = false;
      if (SOUNDING.includes(l.state)) {
        mach({ t: "pause" });
        save(true);
      }
    },

    retry() {
      const l = getListen();
      if (!l) return;
      if (l.state === "fail-voice" || l.state === "fail-unreadable") {
        sid += 1;
        const my = sid;
        mach({ t: "remake" });
        void listenStart(keyOf(l)).then((res) => {
          if (my !== sid) return;
          if (res.ok) answer(res.state);
          else if (res.status === 401) mach({ t: "session" });
          schedule();
        });
        return;
      }
      if (voiceAt && !l.play) {
        // A voice switch whose start failed: start in that voice again, the place still kept.
        mach({ t: "press" });
        voiceStart();
        return;
      }
      const next = pending ?? l.play;
      if (!next) return;
      pending = null;
      if (next !== l.play) patchListen({ play: next, segs: [], seg: -1 });
      mach({ t: "press" });
      attach(next, l.stoppedAt ?? l.pos, true);
      void readTimeline(next, l.len);
    },

    startOver() {
      const l = getListen();
      if (!l) return;
      const next = pending ?? l.play;
      if (!next) return;
      pending = null;
      // 0:00 is the same place in every voice: a switch waiting for its place has none to keep.
      voiceAt = null;
      patchListen({ pos: 0, stoppedAt: null, play: next, heard: undefined });
      mach({ t: "press" });
      if (attached === next.list && !broken) {
        audio.currentTime = 0;
        playNow();
      } else {
        attach(next, 0, true);
        void readTimeline(next, l.len);
      }
    },

    update() {
      const l = getListen();
      if (!l) return;
      patchListen({ updating: true });
      const unit = l.unit;
      void listenUpdate(keyOf(l)).then((res) => {
        if (getListen()?.unit !== unit) return;
        if (res.ok) answer(res.state);
        else if (res.status === 401) mach({ t: "session" });
        else patchListen({ updating: false });
        schedule();
      });
    },

    seek(seconds: number) {
      const l = getListen();
      if (!l) return;
      const max = l.len ?? Number.POSITIVE_INFINITY;
      const t = Math.max(0, Math.min(seconds, max));
      if (!attached || broken) {
        patchListen({ pos: t, stoppedAt: null });
        return;
      }
      audio.currentTime = t;
    },

    seekChapter(chapter: string) {
      const l = getListen();
      if (!l || l.kind !== "book") return;
      const at = timeline ? chapterStart(timeline, chapter) : null;
      if (at !== null) {
        engine.seek(at);
        return;
      }
      // Not on the stream yet (F30, player-G5): wait at the end of what is made; the
      // stream plays on into it by itself once its first part is made (next-waiting).
      const end = Math.max(0, (timeline?.len ?? l.len ?? 0) - 0.25);
      engine.seek(end);
      if (SOUNDING.includes(l.state)) mach({ t: "stall", next: true });
      else engine.play();
    },

    setSpeed(speed: number) {
      const l = getListen();
      if (!l) return;
      setPrefs({ speed, follow: l.follow, voice: l.voice });
      patchListen({ speed });
      audio.defaultPlaybackRate = speed;
      audio.playbackRate = speed;
      save(true, true);
    },

    setFollow(follow: boolean) {
      const l = getListen();
      if (!l) return;
      setPrefs({ speed: l.speed, follow, voice: l.voice });
      patchListen({ follow });
      save(true, true);
    },

    setVoice(voice: string) {
      const l = getListen();
      const was = l?.voice ?? l?.voices?.[0];
      if (!l || voice === was) return;
      if (l.voices && !l.voices.includes(voice)) return;
      // Offline nothing can be made or read in another voice: the switch is refused, and what is buffered plays on.
      if (!navigator.onLine) return;
      // The place, by segment, on the voice heard until now; a switch still waiting keeps its own. Sounding, or asked
      // to (a Listen whose first audio is still being made starts by itself), it plays on in the new voice.
      const t = attached ? audio.currentTime : (l.stoppedAt ?? l.pos);
      const p = placeAt(l, t);
      voiceAt ??= {
        ...voicePlace(
          timeline,
          l.kind,
          l.kind === "book" ? (p.ch ?? null) : null,
          t,
          p.chPos ?? t,
        ),
        sound: SOUNDING.includes(l.state) || ASKED.includes(l.state),
      };
      // The pick is the listener's: kept on the page for the next Listen, and saved with the place once the place is
      // the new voice's (`land`). Until then the place stays the voice heard's (`heard`): a save keeps it there.
      const heard =
        l.heard ??
        (was ? { voice: was, timeline: l.play?.timeline ?? null } : undefined);
      setPrefs({ speed: l.speed, follow: l.follow, voice });
      detach();
      pending = null;
      timeline = null;
      patchListen({
        ...p,
        voice,
        ...(heard ? { heard } : {}),
        play: null,
        pos: t,
        stoppedAt: null,
        segs: [],
        seg: -1,
      });
      mach({ t: "press" });
      voiceStart();
    },

    stop() {
      const l = getListen();
      if (!l) return;
      sid += 1;
      voiceAt = null;
      const t = attached ? audio.currentTime : l.pos;
      // F17: the place is kept (`kept`), until a Listen starts.
      void listenSave({ ...where(l, t), kept: true }).catch(() => {});
      if (pollTimer) clearTimeout(pollTimer);
      pollTimer = null;
      detach();
      pending = null;
      timeline = null;
      broken = true;
      setListen(null);
      mediaState();
    },

    end() {
      // P64-3y.F1 (F231): leaving the Listen pages with no place to keep. The place is saved once, as a page
      // load's leave saves it (the position, never `kept`), and the Listen ends: nothing is kept.
      const l = getListen();
      if (!l) return;
      sid += 1;
      voiceAt = null;
      if (attached) save(true);
      if (pollTimer) clearTimeout(pollTimer);
      pollTimer = null;
      detach();
      pending = null;
      timeline = null;
      broken = true;
      setListen(null);
      mediaState();
    },

    destroy() {
      for (const off of offs.splice(0)) off();
      if (pollTimer) clearTimeout(pollTimer);
      pollTimer = null;
      voiceAt = null;
      const l = getListen();
      if (l && attached) {
        save(true);
        beacon();
      }
      detach();
      // Off the reader's paths the element is gone: the Listen waits, paused, for the next press.
      if (l && SOUNDING.includes(l.state)) {
        setListen({ ...l, state: "paused", back: null, pos: l.pos });
      }
      broken = true;
      const ms = navigator.mediaSession;
      if (ms) {
        ms.playbackState = "none";
        for (const a of [
          "play",
          "pause",
          "seekbackward",
          "seekforward",
          "seekto",
        ] as MediaSessionAction[]) {
          try {
            ms.setActionHandler(a, null);
          } catch {
            // unknown action
          }
        }
      }
    },
  };

  // A Listen carried over from an earlier host (back on a reader path): poll if its making moves. A place still on
  // another voice's timeline (a switch that had not landed) is read there again, and lands at the next Play.
  const carried = getListen();
  if (carried) {
    broken = true;
    if (carried.heard && carried.heard.voice !== carried.voice) {
      readPlace(false);
    } else if (carried.heard) {
      patchListen({ heard: undefined });
    }
    schedule();
  }
  return engine;
}
