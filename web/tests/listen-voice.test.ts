import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// The listener's voice (the player's Voice row): Maya or Sam, remembered like speed, and a switch that keeps the
// place by spoken segment. The server actions are a recorder; the engine is the real one, on a stand-in element,
// with the timeline served by a stand-in fetch.

const MAYA = "libra-maya";
const SAM = "libra-sam";

const starts: Record<string, unknown>[] = [];
const saves: Record<string, unknown>[] = [];
/** What start and a read answer, by voice. */
const answers: Record<string, unknown> = {};
/** The voices the server offers: a call naming another is a 422. */
const offered = { voices: [MAYA, SAM] };
/** While set, a read waits for it: an answer still on its way. */
const held: { read: Promise<void> | null } = { read: null };
function answer(key: { voice?: string }) {
  return key.voice && !offered.voices.includes(key.voice)
    ? { ok: false, status: 422 }
    : { ok: true, state: answers[key.voice ?? MAYA] };
}
vi.mock("@/lib/listen/actions", () => ({
  listenSave: (input: Record<string, unknown>) => {
    saves.push(input);
    return Promise.resolve({ ok: true, status: 200 });
  },
  listenRead: (key: { voice?: string }) => {
    const res = answer(key);
    return held.read ? held.read.then(() => res) : Promise.resolve(res);
  },
  listenStart: (key: Record<string, unknown>) => {
    starts.push(key);
    return Promise.resolve(answer(key));
  },
  listenUpdate: () => new Promise(() => {}),
}));

const { createEngine } = await import("@/lib/listen/engine");
const { PlayerBody, controlOf, pressPlayer } =
  await import("@/sikstack/listen");
const { bookStartOf } = await import("@/sikstack/listen/book");
const {
  getKept,
  getListen,
  getPrefs,
  listenActions,
  setEngine,
  setKept,
  setListen,
  setPrefs,
} = await import("@/lib/listen/store");
const { playerView } = await import("@/lib/listen/view");
const { step } = await import("@/lib/listen/machine");
const { holdKey, voicePlace, voiceSeek } = await import("@/lib/listen/voice");

import type {
  KbListenPlay,
  KbListenPosition,
  KbListenState,
  KbListenTimeline,
  KbListenTimelineSegment,
} from "@/lib/knowledge/listen";
import type { ListenEngine } from "@/lib/listen/store";
import type { Listen, ListenSeed } from "@/lib/listen/types";

const KEY = { org: "june", project: "platform", doc: "2026-01-01-talk" };

const play = (list: string) => ({
  list,
  playlist: `/api/listen/play/${list}.m3u8`,
  timeline: `/api/listen/play/timeline?list=${list}`,
});

function state(
  voice: string,
  list: string,
  len: number,
  made: boolean,
): KbListenState {
  return {
    listen: {
      kind: "doc",
      org: KEY.org,
      project: KEY.project,
      doc: KEY.doc,
      book: null,
      from_chapter: null,
      lang: "en",
    },
    state: made ? "made" : "making",
    old: false,
    updating: false,
    so_far: !made,
    len,
    made: { parts: made ? 3 : 1, of: 3, chapters: [], through: null },
    part: made ? null : { n: 2, of: 3, chapter: null },
    left_seconds: made ? null : 40,
    waiting: false,
    runner_last_seen: null,
    failure: null,
    entries: [],
    position: null,
    resume: null,
    speed: 1,
    follow: true,
    kept: false,
    voice,
    voices: [MAYA, SAM],
    play: play(list),
  };
}

/** Five spoken segments of `each` seconds, the first `count` of them made. */
function timeline(list: string, each: number, count: number): KbListenTimeline {
  const segments: KbListenTimelineSegment[] = Array.from(
    { length: count },
    (_, i) => ({
      block: null,
      start: i * each,
      dur: each,
    }),
  );
  const len = count * each;
  return {
    list,
    len,
    complete: count === 5,
    entries: [
      {
        unit: list,
        doc: KEY.doc,
        chapter: null,
        title: "Talk",
        lang: "en",
        version: 1,
        start: 0,
        len,
        complete: count === 5,
        parts: [],
        segments,
      },
    ],
  };
}

const timelines: Record<string, KbListenTimeline> = {};

function element(): HTMLAudioElement & { srcs: string[] } {
  const el = new EventTarget() as EventTarget & Record<string, unknown>;
  const srcs: string[] = [];
  Object.assign(el, {
    currentTime: 0,
    paused: true,
    ended: false,
    buffered: { length: 0 },
    playbackRate: 1,
    defaultPlaybackRate: 1,
    srcs,
    canPlayType: () => "maybe",
    getAttribute: () => null,
    removeAttribute: () => {},
    pause: () => {},
    load: () => {},
    play: () => Promise.resolve(),
  });
  Object.defineProperty(el, "src", {
    set: (v: string) => srcs.push(v),
    get: () => srcs[srcs.length - 1] ?? "",
  });
  return el as unknown as HTMLAudioElement & { srcs: string[] };
}

const seed = (s: KbListenState): ListenSeed => ({
  key: KEY,
  title: "Talk",
  lang: "en",
  state: s,
  href: "/@june/platform/2026-01-01-talk",
  book: null,
  chapter: null,
});

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("navigator", { onLine: true, sendBeacon: () => true });
  vi.stubGlobal("window", new EventTarget());
  vi.stubGlobal(
    "document",
    Object.assign(new EventTarget(), { visibilityState: "visible" }),
  );
  vi.stubGlobal("fetch", (url: string) =>
    Promise.resolve({ ok: true, json: () => Promise.resolve(timelines[url]) }),
  );
  starts.length = 0;
  saves.length = 0;
  offered.voices = [MAYA, SAM];
  held.read = null;
  setKept(null);
  // Maya: made in full, five segments of 10 s. Sam: its first part made (two segments of 8 s).
  answers[MAYA] = state(MAYA, "M", 50, true);
  answers[SAM] = state(SAM, "S", 16, false);
  timelines[play("M").timeline] = timeline("M", 10, 5);
  timelines[play("S").timeline] = timeline("S", 8, 2);
});

afterEach(() => {
  setEngine(null);
  setListen(null);
  setPrefs({ speed: 1, follow: true });
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

/** Maya playing at 25 s: the third segment (index 2). */
async function playingMaya() {
  const audio = element();
  const engine = createEngine(audio);
  setEngine(engine);
  engine.start(seed(answers[MAYA] as KbListenState), 0);
  await vi.advanceTimersByTimeAsync(0);
  audio.dispatchEvent(new Event("playing"));
  audio.currentTime = 25;
  audio.dispatchEvent(new Event("timeupdate"));
  return { audio, engine };
}

describe("a voice switch keeps the place by segment", () => {
  it("plays on from the same segment once the new voice has made it", async () => {
    const { audio, engine } = await playingMaya();
    const before = getListen()!;
    expect([before.voice, before.voices, before.state, before.seg]).toEqual([
      MAYA,
      [MAYA, SAM],
      "playing",
      2,
    ]);
    expect(audio.srcs).toEqual([play("M").playlist]);

    const saved = saves.length;
    engine.setVoice!(SAM);
    // The Listen starts in Sam; the pick is kept on the page, and saved once the place is Sam's (below).
    expect(starts.at(-1)).toEqual({ ...KEY, voice: SAM });
    expect(getPrefs()?.voice).toBe(SAM);
    await vi.advanceTimersByTimeAsync(0);
    // Sam has only made its first two segments: the making shows, nothing plays at another place.
    let l = getListen()!;
    expect([l.voice, l.state, l.play?.list]).toEqual([SAM, "making", "S"]);
    expect(audio.srcs).toEqual([play("M").playlist]);
    expect(playerView(l).lead).not.toBe("play");

    // Sam made in full (five segments of 8 s); the next read lands the place: segment 2, at 16 s in Sam.
    answers[SAM] = state(SAM, "S", 40, true);
    timelines[play("S").timeline] = timeline("S", 8, 5);
    await vi.advanceTimersByTimeAsync(6000);
    l = getListen()!;
    expect([l.pos, l.seg, l.state]).toEqual([16, 2, "loading"]);
    expect(l.seg).toBe(before.seg);
    expect(audio.srcs).toEqual([play("M").playlist, play("S").playlist]);
    // Nothing was saved under Sam before the place was Sam's; landed, the place and the pick are saved in Sam.
    expect(saves.slice(saved)).toEqual([
      expect.objectContaining({ ...KEY, voice: SAM, seconds: 16 }),
    ]);
  });

  it("waits paused at the same segment when nothing was playing", async () => {
    const { audio, engine } = await playingMaya();
    engine.pause();
    answers[SAM] = state(SAM, "S", 40, true);
    timelines[play("S").timeline] = timeline("S", 8, 5);
    engine.setVoice!(SAM);
    await vi.advanceTimersByTimeAsync(0);
    const l = getListen()!;
    expect([l.voice, l.state, l.pos, l.seg]).toEqual([SAM, "paused", 16, 2]);
    expect(audio.srcs).toEqual([play("M").playlist]);
    // Play attaches Sam there.
    engine.play();
    expect(audio.srcs.at(-1)).toBe(play("S").playlist);
  });

  it("starts the next Listen in the picked voice, never the page's other-voice audio", async () => {
    const { audio, engine } = await playingMaya();
    engine.setVoice!(SAM);
    await vi.advanceTimersByTimeAsync(0);
    engine.start(seed(answers[MAYA] as KbListenState), 0);
    expect(starts.at(-1)).toEqual({ ...KEY, voice: SAM });
    expect(getListen()?.voice).toBe(SAM);
    // The page's state was Maya's: its list is not attached.
    expect(audio.srcs).toEqual([play("M").playlist]);
  });
});

/** A saved place: `seconds` heard in `voice`; `heard`, that voice's audio when it is not the state's. */
function place(
  seconds: number,
  voice: string,
  heard?: KbListenPlay,
  chapter: string | null = null,
): KbListenPosition {
  return {
    from_chapter: chapter,
    chapter,
    seconds,
    lang: "en",
    speed: 1,
    follow: true,
    voice,
    kept: false,
    updated_at: "2026-12-04T00:00:00Z",
    ...(heard ? { play: heard } : {}),
  };
}

/** Sam made in full: five segments of 8 s, so Maya's 25 s (segment 2) is Sam's 16 s. */
function samMade() {
  answers[SAM] = state(SAM, "S", 40, true);
  timelines[play("S").timeline] = timeline("S", 8, 5);
}

async function begin(
  s: KbListenState,
  from: Parameters<ListenEngine["start"]>[1],
) {
  const audio = element();
  const engine = createEngine(audio);
  setEngine(engine);
  engine.start(seed(s), from);
  await vi.advanceTimersByTimeAsync(0);
  return { audio, engine };
}

describe("a place and a pick carried across voices", () => {
  it("(a) Continue listening on a place heard in Maya plays Sam from the same segment", async () => {
    samMade();
    // The pick became Sam elsewhere: the page reads Sam, its place is Maya's, with Maya's audio.
    const page: KbListenState = {
      ...(answers[SAM] as KbListenState),
      position: place(25, MAYA, play("M")),
    };
    const control = controlOf(seed(page), null);
    expect(control.form).toBe("resume");
    const { audio } = await begin(page, control.from);
    const l = getListen()!;
    expect([l.voice, l.pos, l.seg, l.state]).toEqual([SAM, 16, 2, "loading"]);
    expect(audio.srcs).toEqual([play("S").playlist]);
  });

  it("(a) the same when the pick was made on this page after it read its Maya place", async () => {
    samMade();
    setPrefs({ speed: 1, follow: true, voice: SAM });
    const page: KbListenState = {
      ...(answers[MAYA] as KbListenState),
      position: place(25, MAYA),
    };
    const { audio } = await begin(page, controlOf(seed(page), null).from);
    const l = getListen()!;
    expect([l.voice, l.pos, l.seg]).toEqual([SAM, 16, 2]);
    expect(audio.srcs).toEqual([play("S").playlist]);
  });

  it("(a) a book chapter's place heard in Maya resumes Sam at the same segment", async () => {
    // One chapter, `c2`, made in both voices; its Maya place 25 s in.
    const ch = (voice: string, list: string, len: number): KbListenState => {
      const s = state(voice, list, len, true);
      return {
        ...s,
        listen: {
          ...s.listen,
          kind: "book",
          doc: null,
          book: "guide",
          from_chapter: "c2",
        },
        entries: [
          {
            chapter: "c2",
            title: "Two",
            doc: "d2",
            lang: "en",
            current_version: 1,
            state: "made",
            len,
            old: false,
            updating: false,
            unit: list,
            update: null,
          },
        ],
      };
    };
    const chTimeline = (list: string, each: number): KbListenTimeline => {
      const t = timeline(list, each, 5);
      return { ...t, entries: [{ ...t.entries[0], chapter: "c2" }] };
    };
    answers[SAM] = ch(SAM, "S", 40);
    timelines[play("S").timeline] = chTimeline("S", 8);
    timelines[play("M").timeline] = chTimeline("M", 10);
    const page: KbListenState = {
      ...(answers[SAM] as KbListenState),
      resume: place(25, MAYA, play("M"), "c2"),
    };
    const book = {
      title: "Guide",
      href: "/g",
      chapters: [{ key: "c2", n: 2, title: "Two", lang: "en", href: "/g/c2" }],
    };
    const s: ListenSeed = {
      key: {
        org: KEY.org,
        project: KEY.project,
        book: "guide",
        from_chapter: "c2",
      },
      title: "Two",
      lang: "en",
      state: page,
      href: "/g/c2",
      book,
      chapter: "c2",
    };
    const control = controlOf(s, null);
    expect(control.form).toBe("resume");
    const audio = element();
    const engine = createEngine(audio);
    setEngine(engine);
    engine.start(s, control.from);
    await vi.advanceTimersByTimeAsync(0);
    const l = getListen()!;
    expect([l.voice, l.ch, l.pos, l.seg]).toEqual([SAM, "c2", 16, 2]);
    expect(audio.srcs).toEqual([play("S").playlist]);
    // The book page's Continue listening carries the same place.
    const go = bookStartOf(
      "resume",
      {
        start: s,
        langs: { en: s },
        place: place(25, MAYA, play("M"), "c2"),
        resume: s,
      },
      null,
    );
    expect(go?.from).toEqual({
      at: 25,
      voice: MAYA,
      timeline: play("M").timeline,
    });
  });

  it("(a, i) with no timeline of the voice it was heard in, a place is none", async () => {
    samMade();
    // A Maya place whose Maya audio the page cannot name (the server offers it with Maya's audio, else not at all).
    const page: KbListenState = {
      ...(answers[SAM] as KbListenState),
      position: place(25, MAYA),
    };
    const control = controlOf(seed(page), null);
    expect([control.form, control.from]).toEqual(["listen", 0]);
    // A carried place with no timeline to read it on lands at the start, never at Maya's seconds.
    const { audio } = await begin(page, {
      at: 25,
      voice: MAYA,
      timeline: null,
    });
    const l = getListen()!;
    expect([l.voice, l.pos]).toEqual([SAM, 0]);
    expect(audio.srcs).toEqual([play("S").playlist]);
  });

  it("(b) Stop before the new voice reaches the place keeps Maya's place under Maya, and resumes it in Sam", async () => {
    const { engine } = await playingMaya();
    const saved = saves.length;
    engine.setVoice!(SAM);
    await vi.advanceTimersByTimeAsync(0);
    expect(getListen()?.state).toBe("making");
    listenActions.stop();
    // No seconds of Maya's under Sam: the kept place is Maya's, saved under Maya.
    expect(saves.slice(saved)).toEqual([
      expect.objectContaining({ ...KEY, voice: MAYA, seconds: 25, kept: true }),
    ]);
    expect(getListen()).toBeNull();
    // Continue listening from the kept place, once Sam is made: Sam's segment 2.
    samMade();
    const page = answers[SAM] as KbListenState;
    const control = controlOf(seed(page), getKept());
    expect(control.form).toBe("resume");
    engine.start(seed(page), control.from);
    await vi.advanceTimersByTimeAsync(0);
    const l = getListen()!;
    expect([l.voice, l.pos, l.seg]).toEqual([SAM, 16, 2]);
  });

  it("(c) a switch while the first audio is still being made starts by itself in the new voice", async () => {
    samMade();
    answers[MAYA] = { ...state(MAYA, "M", 0, false), len: null, play: null };
    const { audio, engine } = await begin(answers[MAYA] as KbListenState, 0);
    expect(getListen()?.state).toBe("making");
    engine.setVoice!(SAM);
    await vi.advanceTimersByTimeAsync(0);
    const l = getListen()!;
    expect([l.voice, l.state, l.pos]).toEqual([SAM, "loading", 0]);
    expect(audio.srcs).toEqual([play("S").playlist]);
  });

  it("(d) a switch while offline is refused: the buffered audio plays on", async () => {
    const { audio, engine } = await playingMaya();
    vi.stubGlobal("navigator", { onLine: false, sendBeacon: () => true });
    const sent = starts.length;
    engine.setVoice!(SAM);
    await vi.advanceTimersByTimeAsync(0);
    const l = getListen()!;
    expect([l.voice, l.state, l.play?.list]).toEqual([MAYA, "playing", "M"]);
    expect(starts.length).toBe(sent);
    expect(audio.srcs).toEqual([play("M").playlist]);
  });

  it("(e) a held pick the server no longer offers falls back to the default it offers", async () => {
    offered.voices = [MAYA];
    setPrefs({ speed: 1, follow: true, voice: SAM });
    const page = { ...(answers[MAYA] as KbListenState), voices: [MAYA] };
    const { audio } = await begin(page, 0);
    const l = getListen()!;
    expect(starts.at(-1)).toEqual({ ...KEY, voice: MAYA });
    expect([l.voice, l.state]).toEqual([MAYA, "loading"]);
    expect(audio.srcs).toEqual([play("M").playlist]);
    expect(playerView(l).voice).toBe(MAYA);
  });

  it("(f) a switch waiting for its place survives the host's remount", async () => {
    const { engine } = await playingMaya();
    engine.setVoice!(SAM);
    await vi.advanceTimersByTimeAsync(0);
    engine.destroy();
    // Back on a reader path: a new host, and Sam made since.
    samMade();
    const audio = element();
    const next = createEngine(audio);
    setEngine(next);
    await vi.advanceTimersByTimeAsync(0);
    next.play();
    await vi.advanceTimersByTimeAsync(0);
    const l = getListen()!;
    expect([l.voice, l.pos, l.seg]).toEqual([SAM, 16, 2]);
    expect(audio.srcs).toEqual([play("S").playlist]);
  });

  it("(h) a read about the old voice answered after the switch is not this Listen's", async () => {
    // Maya still being made: the player polls it.
    answers[MAYA] = state(MAYA, "M", 50, false);
    const { audio, engine } = await begin(answers[MAYA] as KbListenState, 0);
    audio.dispatchEvent(new Event("playing"));
    audio.currentTime = 25;
    audio.dispatchEvent(new Event("timeupdate"));
    let release = () => {};
    held.read = new Promise<void>((r) => (release = r));
    await vi.advanceTimersByTimeAsync(6000); // the poll's Maya read is out
    held.read = null;
    engine.setVoice!(SAM); // Sam has two segments: the switch waits
    await vi.advanceTimersByTimeAsync(0);
    release();
    await vi.advanceTimersByTimeAsync(0);
    const l = getListen()!;
    expect([l.voice, l.play?.list, l.state]).toEqual([SAM, "S", "making"]);
    expect(audio.srcs).toEqual([play("M").playlist]);
  });
});

describe("the place, by segment (pure)", () => {
  const maya = timeline("M", 10, 5);
  it("reads the segment heard and finds its start in another voice once it is made", () => {
    const place = voicePlace(maya, "doc", null, 25, 25);
    expect(place).toEqual({ ch: null, seg: 2, at: 25 });
    expect(voiceSeek(timeline("S", 8, 2), "doc", place)).toBeNull();
    expect(voiceSeek(timeline("S", 8, 3), "doc", place)).toBe(16);
    // A complete audio with fewer segments (another version): its last one.
    expect(
      voiceSeek(
        {
          entries: [
            {
              ...timeline("S", 8, 5).entries[0],
              segments: timeline("S", 8, 2).entries[0].segments,
              complete: true,
            },
          ],
        },
        "doc",
        place,
      ),
    ).toBe(8);
    // No segment known: the same seconds, once that much is made.
    expect(
      voiceSeek(timeline("S", 8, 2), "doc", { ch: null, seg: -1, at: 10 }),
    ).toBe(10);
    expect(
      voiceSeek(timeline("S", 8, 1), "doc", { ch: null, seg: -1, at: 10 }),
    ).toBeNull();
  });

  it("holds a playable prefix as making while the place is not reached, and lands paused", () => {
    expect(
      ["ready", "made", "making", "waiting", "fail-voice"].map((k) =>
        holdKey(k as never),
      ),
    ).toEqual(["making", "making", "making", "waiting", "fail-voice"]);
    expect(step({ key: "making", back: null }, { t: "placed" }).key).toBe(
      "paused",
    );
    expect(step({ key: "loading", back: null }, { t: "placed" }).key).toBe(
      "paused",
    );
    expect(step({ key: "playing", back: null }, { t: "placed" }).key).toBe(
      "playing",
    );
  });
});

describe("the Voice row", () => {
  const listen = (voice?: string): Listen =>
    ({
      unit: "june/platform/2026-01-01-talk",
      key: KEY,
      kind: "doc",
      title: "Talk",
      titleLang: "en",
      lang: "en",
      href: "/x",
      book: null,
      from: null,
      ch: null,
      chPos: 0,
      chLen: 50,
      chSoFar: false,
      making: null,
      entries: [],
      spans: [],
      state: "paused",
      back: null,
      old: false,
      updating: false,
      soFar: false,
      len: 50,
      pos: 10,
      part: null,
      parts: 3,
      partsMade: 3,
      left: null,
      seen: null,
      loaded: 0,
      stoppedAt: null,
      speed: 1,
      follow: true,
      ...(voice ? { voice, voices: [MAYA, SAM] } : {}),
      play: play("M"),
      segs: [],
      seg: -1,
    }) as Listen;

  it("offers Maya and Sam, the voice in effect pressed (the default pick before a state names one)", () => {
    expect(playerView(listen()).voice).toBe(MAYA);
    const v = playerView(listen(SAM));
    expect([v.voice, v.voices]).toEqual([
      SAM,
      [
        { id: MAYA, name: "Maya" },
        { id: SAM, name: "Sam" },
      ],
    ]);
    const html = renderToStaticMarkup(
      createElement(PlayerBody, { view: v, uid: "t", onEvent: () => {} }),
    );
    expect(html).toContain(
      '<span class="label" id="t-voice">Voice</span><div class="choice" role="group" aria-labelledby="t-voice">' +
        '<button type="button" class="btn" aria-pressed="false">Maya</button>' +
        '<button type="button" class="btn" aria-pressed="true">Sam</button></div>',
    );
  });

  it("sends the pressed voice to the engine", () => {
    const picked: string[] = [];
    const engine = {
      setVoice: (v: string) => picked.push(v),
    } as unknown as ListenEngine;
    setEngine(engine);
    pressPlayer(listen(MAYA), { t: "voice", v: SAM }, () => {});
    expect(picked).toEqual([SAM]);
  });
});
