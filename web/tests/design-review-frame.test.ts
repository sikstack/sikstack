import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { DesignManifestPage } from "@/sikstack/design/model";
import {
  ReviewFrame,
  switchInPlace,
  type ReviewFeedback,
  type ReviewFrameProps,
} from "@/sikstack/design/review-frame";
import {
  draftPast,
  mentions,
  NOTE_MAX,
  PIN_REFUSED,
  pinPathOk,
  REVIEW,
  reviewHref,
  reviewSrc,
  withMention,
  type ReviewBuild,
  type ReviewNote,
  type ReviewPin,
  type ReviewViewer,
} from "@/sikstack/design/review-model";

import { frameFeedback, readsNotes, type FrameWrites } from "../review/app/feedback";

// The review frame as production draws it on the design host (P121.S4): the signed bar (the pages switch, the states as
// one dropdown, Feedback off with its reason, Hide), the pages sheet in review order, the design framed at its
// state's address, and the notice for a click the design does not cover. Versions and Feedback stay off here.

const PAGES: DesignManifestPage[] = [
  { name: "Design", entry: "/projects/p1/design/" },
  {
    name: "Feedback",
    route: "/feedback",
    entry: "/feedback/",
    states: [
      { key: "open", label: "Open" },
      { key: "filed", label: "Filed" },
      { key: "empty", label: "No feedback yet" },
    ],
  },
];

const frame = (props: Partial<ReviewFrameProps> = {}) =>
  renderToStaticMarkup(
    createElement(ReviewFrame, {
      pages: PAGES,
      round: true,
      open: { entry: "/feedback/", state: "filed" },
      hrefOf: reviewHref,
      srcOf: reviewSrc,
      onOpen: () => {},
      device: "desktop",
      onDevice: () => {},
      feedback: null,
      now: Date.UTC(2026, 11, 10),
      ...props,
    }),
  );

const count = (html: string, part: string) => html.split(part).length - 1;

describe("the bar", () => {
  const html = frame();

  it("names the open page and its place in the round on the pages switch", () => {
    expect(html).toContain('aria-label="Pages: Feedback, 2 of 2"');
    expect(html).toContain('<span class="rf-switch-name">Feedback</span><span class="rf-pos">2 / 2</span>');
  });

  it("draws the page's states as one dropdown: the state on screen, its count, and a step back and on", () => {
    expect(count(html, 'class="rf-pick-btn"')).toBe(1);
    expect(html).toContain(
      '<button type="button" class="rf-pick-btn" aria-expanded="false" aria-label="States of Feedback: Filed, 2 of 3">',
    );
    expect(html).toContain('<span class="rf-pick-name">Filed</span>');
    expect(html).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">2 / 3</span>');
    expect(html).toContain(`aria-label="${REVIEW.states.previous}" aria-disabled="false"`);
    expect(html).toContain(`aria-label="${REVIEW.states.next}" aria-disabled="false"`);
    expect(html).toContain("Filed: state 2 of 3");
    // Closed: no menu, and nothing pressed but the width in use.
    expect(html).not.toContain("rf-pick-menu");
    expect(count(html, 'aria-pressed="true"')).toBe(1);
  });

  it("opens the states menu in review order, the state on screen current, each at the frame's own address", () => {
    const open = frame({ initial: { states: true } });
    expect(open).toContain('aria-expanded="true"');
    expect(open).toContain(`<p class="menu-title">${REVIEW.states.title}</p>`);
    expect(count(open, 'class="menu-item"')).toBe(3);
    const rows = ["Open", "Filed", "No feedback yet"].map((l) =>
      open.indexOf(`<span class="menu-name rf-state-name"><span>${l}</span></span>`),
    );
    expect(rows.every((r, i) => r > 0 && (i === 0 || r > rows[i - 1]))).toBe(true);
    expect(count(open, 'aria-current="true"')).toBe(1);
    expect(open).toMatch(
      /aria-current="true"><span class="menu-check" aria-hidden="true"><\/span><span class="menu-name rf-state-name"><span>Filed</,
    );
  });

  it("keeps Feedback in its place, off, with its reason, and Hide beside it; no version control", () => {
    expect(html).toContain(REVIEW.feedback.notShared);
    expect(html).toMatch(/<button type="button" class="rf-btn" disabled="" aria-describedby="[^"]+">Feedback<\/button>/);
    expect(html).toContain(`>${REVIEW.bar.hide}</button>`);
    expect(html).not.toContain("rf-ver");
  });

  it("frames the design at the state's own address, titled for a screen reader", () => {
    // `src` is the frame's first page; `data-src`, where the frame was last sent (a move replaces the framed window's
    // address and leaves `src` as it was).
    expect(html).toContain('src="/feedback/?state=filed" data-src="/feedback/?state=filed"');
    expect(html).toContain('title="Feedback, the design"');
  });

  it("offers three widths, the one in use pressed, and lays the page out at it", () => {
    const pressed = (h: string) =>
      [...h.matchAll(/data-device="(\w+)" aria-pressed="(\w+)" aria-label="([^"]+)"/g)].map((m) => [m[1], m[2], m[3]]);
    const D = REVIEW.devices;
    expect(html).toContain(`role="group" aria-label="${D.label}"`);
    expect(pressed(html)).toEqual([
      ["desktop", "true", D.desktop],
      ["tablet", "false", D.tablet],
      ["phone", "false", D.phone],
    ]);
    // The window's own width marks nothing on the stage; the page's address never holds the width.
    expect(html).toContain('<div class="rf-stage">');
    const phone = frame({ device: "phone", hrefOf: (entry, state) => reviewHref(entry, state, "phone") });
    expect(pressed(phone).map((p) => p[1])).toEqual(["false", "false", "true"]);
    expect(phone).toContain('<div class="rf-stage" data-device="phone">');
    expect(phone).toContain('data-src="/feedback/?state=filed"');
    expect(phone).toContain('href="/_review/?page=%2Ffeedback%2F&amp;state=open&amp;width=phone"');
  });

  it("has no states control on a page without states", () => {
    const plain = frame({ open: { entry: "/projects/p1/design/", state: null } });
    expect(plain).not.toContain("rf-pick");
    expect(plain).toContain('src="/projects/p1/design/"');
    expect(plain).toContain('aria-label="Pages: Design, 1 of 2"');
  });

  it("hides to a tab that brings it back", () => {
    const hidden = frame({ initial: { hidden: true } });
    expect(hidden).not.toContain("rf-bar");
    expect(hidden).toContain(`aria-label="${REVIEW.bar.show}"`);
  });
});

describe("the pages sheet", () => {
  const html = frame();

  it("lists the round's pages in review order, numbered, the open one current, each at the frame's own address", () => {
    expect(html).toContain(`<h2 id="${html.match(/aria-labelledby="([^"]+)"/)![1]}">This round</h2>`);
    expect(html).toContain('<span class="meta">2 pages</span>');
    const design = html.indexOf('href="/_review/?page=%2Fprojects%2Fp1%2Fdesign%2F"');
    const feedback = html.indexOf('href="/_review/?page=%2Ffeedback%2F&amp;state=open" aria-current="page"');
    expect(design).toBeGreaterThan(-1);
    expect(feedback).toBeGreaterThan(design);
    expect(html).toContain('<span class="rf-page-states">3 states</span>');
  });

  it("is headed Pages on a build with no round", () => {
    expect(frame({ round: false })).toMatch(/<h2 id="[^"]+">Pages<\/h2>/);
  });
});

describe("a click the design does not cover", () => {
  it("shows one notice under the bar with the frame's words, the link's own words and where it leads", () => {
    for (const [kind, word] of [
      ["lacks", "Not in this design"],
      ["round", "Not in this round"],
      ["out", "Outside the design"],
    ] as const) {
      const html = frame({ initial: { away: { kind, label: "Library", where: "/library" } } });
      expect(html).toContain(word);
      expect(html).toContain('<span class="rf-away-where">Library · /library</span>');
      expect(html).toContain(">Dismiss</button>");
    }
    expect(frame()).not.toContain("rf-away\"");
  });
});

// P121.S5: Feedback on a shared build, wired to the design host's notes (`server/design/notes.py`).

const MARKUP = '@1 <script>alert(1)</script> <b>bold</b> & "quotes" 이건 별로고';

const NOTES: ReviewNote[] = [
  { id: "n1", by: { name: '<img src=x onerror="alert(2)">', guest: true }, at: "2026-12-09T10:00:00.000Z", text: MARKUP },
  { id: "n2", by: { name: "design", guest: false }, at: "2026-12-09T11:00:00.000Z", text: "@1 agreed", mine: true },
];
const PINS: ReviewPin[] = [{ n: 1, entry: "/feedback/", state: "filed", anchor: { css: "body > main > h1" } }];

const shared = (viewer: ReviewViewer, extra: Partial<ReviewFeedback> = {}): ReviewFeedback => ({
  viewer,
  notes: NOTES,
  pins: PINS,
  send: async () => {},
  ...extra,
});
const MEMBER: ReviewViewer = { kind: "member", name: "design", account: "design@example.invalid" };
const GUEST: ReviewViewer = { kind: "guest", name: null };

describe("Feedback on a shared build", () => {
  it("is on, with the notes' count, where an unshared build says Not shared", () => {
    const on = frame({ feedback: shared(GUEST) });
    expect(on).not.toContain(REVIEW.feedback.notShared);
    expect(on).toMatch(/<button type="button" class="rf-btn" aria-pressed="false">Feedback<span[^>]*aria-label="2 notes"/);
    const off = frame();
    expect(off).toContain(REVIEW.feedback.notShared);
    expect(off).toMatch(/class="rf-btn" disabled=""/);
  });

  it("draws a note's markup and its writer's name as text, never as elements", () => {
    const html = frame({ feedback: shared(GUEST), initial: { feedback: true, view: "notes" } });
    expect(html).not.toContain("<script>");
    expect(html).not.toContain("<b>bold");
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;script&gt;alert(1)&lt;/script&gt; &lt;b&gt;bold&lt;/b&gt; &amp; &quot;quotes&quot; 이건 별로고");
    expect(html).toContain("&lt;img src=x onerror=&quot;alert(2)&quot;&gt;");
    // The mention is the frame's own link to its pin; the rest of the text stays text.
    expect(html).toContain('class="rf-at" href="/_review/?page=%2Ffeedback%2F&amp;state=filed"');
  });

  it("marks a guest's note Guest and the reader's own You", () => {
    const html = frame({ feedback: shared(GUEST), initial: { feedback: true, view: "notes" } });
    expect(html).toContain(`>${REVIEW.feedback.guest}</span>`);
    expect(html).toContain(`>${REVIEW.feedback.you}</span>`);
  });

  it("gives a member a remove control on every note, and a visitor none", () => {
    const member = frame({ feedback: shared(MEMBER, { remove: async () => {} }), initial: { feedback: true, view: "notes" } });
    expect(count(member, 'class="btn btn-quiet rf-note-remove"')).toBe(2);
    expect(member).toContain('aria-label="Remove the note by design"');
    const guest = frame({ feedback: shared(GUEST), initial: { feedback: true, view: "notes" } });
    expect(guest).not.toContain("rf-note-remove");
    // Nothing anywhere edits a sent note.
    expect(member).not.toMatch(/>Edit</);
  });

  it("asks a visitor for a name and caps the note at the host's length", () => {
    const html = frame({ feedback: shared(GUEST), initial: { feedback: true, view: "write" } });
    expect(html).toContain(`>${REVIEW.feedback.name}</label>`);
    expect(html).toContain('maxLength="60"');
    expect(html).toContain(`maxLength="${NOTE_MAX}"`);
    const member = frame({ feedback: shared(MEMBER), initial: { feedback: true, view: "write" } });
    expect(member).not.toContain(`>${REVIEW.feedback.name}</label>`);
    expect(member).toContain("as design@example.invalid");
    // A visitor who wrote before (the page reads their name off their own notes) is not asked again.
    const again = frame({ feedback: shared({ kind: "guest", name: "Mina Park" }), initial: { feedback: true, view: "write" } });
    expect(again).not.toContain(`>${REVIEW.feedback.name}</label>`);
    expect(again).toContain("as Mina Park");
  });
});

describe("versions (P121.S6)", () => {
  const list = [
    { n: 1, at: "2026-12-09T00:00:00.000Z", notes: 3 },
    { n: 2, at: "2026-12-09T12:00:00.000Z", notes: 2 },
    { n: 3, at: "2026-12-09T23:48:00.000Z", notes: 0 },
  ];
  const versions = (open: number, rows: { n: number; at: string; notes: number; closed?: boolean; signed?: boolean }[] = list) => ({
    list: rows,
    open,
    hrefOf: (n: number) => `/_review/api/version?build=b${n}&page=%2Ffeedback%2F`,
    onOpen: () => {},
  });

  it("draws no control for a design published once", () => {
    expect(frame({ versions: versions(1, list.slice(0, 1)) })).not.toContain("rf-ver");
  });

  it("names the version on screen among how many, and lists them newest first with their notes", () => {
    const html = frame({ versions: versions(3), initial: { versions: true } });
    expect(html).toContain('aria-label="Versions: version 3 of 3"');
    const names = [...html.matchAll(/class="menu-name rf-ver-name">Version (\d)/g)].map((m) => m[1]);
    expect(names).toEqual(["3", "2", "1"]);
    expect(html).toContain('href="/_review/api/version?build=b1&amp;page=%2Ffeedback%2F"');
    expect(html).toContain(">3 notes<");
    expect(html).not.toContain(`>${REVIEW.versions.earlier}<`);
  });

  it("says Signed on a signed version alone, for a visitor too, and nothing when the host does not say", () => {
    const word = `>${REVIEW.versions.signed}<`;
    const signed = list.map((v) => ({ ...v, signed: v.n === 2 }));
    for (const viewer of [MEMBER, GUEST]) {
      const html = frame({ versions: versions(3, signed), feedback: shared(viewer), initial: { versions: true } });
      expect(count(html, word)).toBe(1);
      expect(html.indexOf(word)).toBeGreaterThan(html.indexOf("Version 2<"));
      expect(html.indexOf(word)).toBeLessThan(html.indexOf("Version 1<"));
    }
    expect(frame({ versions: versions(3), initial: { versions: true } })).not.toContain(word);
  });

  it("shows an earlier version's notes read only, with the way to the newest", () => {
    const html = frame({ versions: versions(2), feedback: shared(MEMBER), initial: { feedback: true } });
    expect(html).toContain(`>${REVIEW.versions.earlier}</span>`);
    expect(html).toContain(REVIEW.versions.closed(2));
    expect(html).toContain(`>${REVIEW.versions.openNewest(3)}</a>`);
    expect(html).not.toContain(`maxLength="${NOTE_MAX}"`);
  });

  it("lists a version the reader cannot open without a link, and no way to a closed newest", () => {
    const rows = list.map((v) => (v.n === 3 ? { ...v, closed: true } : v));
    const html = frame({ versions: versions(2, rows), feedback: shared(GUEST), initial: { versions: true, feedback: true } });
    expect(html).toMatch(/<span class="menu-item" aria-disabled="true">.*?Version 3.*?>Not shared</);
    expect(html).not.toContain("build=b3");
    expect(html).toContain(REVIEW.versions.closed(2));
    expect(html).not.toContain(`>${REVIEW.versions.openNewest(3)}</a>`);
  });
});

// Members write and remove notes on unshared newest builds too; earlier versions stay read only (member removal
// kept), and guests never read or write unshared builds. Rendered with the Feedback the design host's frame hands it
// (`review/app/feedback.ts`, from `review/app/page.tsx`). Remove's one question and what follows it are clicks: the
// design-review verify feature walks them.

describe("member feedback on unshared builds and read-only earlier versions", () => {
  const writes: FrameWrites = { send: async () => {}, remove: async () => {} };
  const LIST = [
    { n: 1, build: "b1", at: "2026-12-09T00:00:00.000Z", notes: 2, frame: "/_review/" },
    { n: 2, build: "b2", at: "2026-12-09T12:00:00.000Z", notes: 0, frame: "/_review/api/version?build=b2" },
  ];
  const build = (viewer: ReviewViewer, extra: Partial<ReviewBuild> = {}): ReviewBuild => ({
    title: "Round",
    pages: PAGES,
    round: null,
    options: null,
    shared: true,
    viewer,
    ...extra,
  });
  const earlierOf = (viewer: ReviewViewer, shared = true) => build(viewer, { shared, versions: { open: 1, list: LIST } });
  const chain = {
    list: LIST.map(({ n, at, notes }) => ({ n, at, notes })),
    open: 1,
    hrefOf: (n: number) => `/_review/api/version?build=b${n}`,
    onOpen: () => {},
  };
  const READ = { notes: NOTES, pins: PINS };
  const opened = (
    b: ReviewBuild,
    read: { notes: ReviewNote[]; pins: ReviewPin[] } | null,
    more: Partial<ReviewFrameProps> = {},
  ) => frame({ feedback: frameFeedback(b, read, writes), initial: { feedback: true }, ...more });
  const removes = (html: string) => count(html, 'class="btn btn-quiet rf-note-remove"');

  it("1. lets a member write, pin, and remove notes on an unshared newest build with existing notes", () => {
    const b = build(MEMBER, { shared: false });
    expect(readsNotes(b)).toBe(true);
    const html = opened(b, READ);
    expect(html).not.toContain(REVIEW.feedback.notShared);
    expect(html).toMatch(/<button type="button" class="rf-btn" aria-pressed="true"[^>]*>Feedback<span[^>]*aria-label="2 notes"/);
    expect(html).not.toContain('data-view="closed"');
    expect(html).not.toContain("rf-foot is-closed");
    expect(count(html, 'class="rf-note"')).toBe(2);
    expect(removes(html)).toBe(2);
    expect(html).toContain("rf-compose");
    expect(html).toContain(`>${REVIEW.feedback.pin}</button>`);
    expect(html).toContain(`maxLength="${NOTE_MAX}"`);
    expect(html).not.toMatch(/class="seg rf-fb-views"[^>]*hidden=""/);
  });

  it("2. enables Feedback with composer and Add a pin on an unshared newest build with no notes (and while loading)", () => {
    const b = build(MEMBER, { shared: false });
    expect(readsNotes(b)).toBe(true);
    for (const read of [{ notes: [], pins: [] }, null]) {
      expect(frameFeedback(b, read, writes)).not.toBeNull();
      const html = opened(b, read);
      expect(html).not.toContain(REVIEW.feedback.notShared);
      expect(html).toMatch(/<button type="button" class="rf-btn" aria-pressed="true"[^>]*>Feedback<\/button>/);
      expect(html).not.toMatch(/class="rf-btn" disabled=""/);
      expect(html).toContain("rf-fb");
      expect(html).toContain("rf-compose");
      expect(html).toContain(`>${REVIEW.feedback.pin}</button>`);
    }
  });

  it("3. gives a member a Remove on each of an earlier version's notes, read only, shared or not", () => {
    for (const shared of [true, false]) {
      const html = opened(earlierOf(MEMBER, shared), READ, { versions: chain });
      expect(removes(html)).toBe(2);
      expect(html).toContain(REVIEW.versions.closed(1));
      expect(html).toContain(`>${REVIEW.versions.openNewest(2)}</a>`);
      expect(html).not.toContain("rf-compose");
      expect(html).not.toContain(`>${REVIEW.feedback.pin}</button>`);
      expect(html).not.toContain(REVIEW.feedback.notShared);
    }
  });

  it("4. never gives a visitor a Remove or unshared Feedback; a shared newest build writes as before", () => {
    const guestEarlier = opened(earlierOf(GUEST), READ, { versions: chain });
    expect(removes(guestEarlier)).toBe(0);
    expect(guestEarlier).toContain(REVIEW.versions.closed(1));
    expect(guestEarlier).not.toContain("rf-compose");
    const guestShared = opened(build(GUEST), READ, { initial: { feedback: true, view: "notes" } });
    expect(removes(guestShared)).toBe(0);
    expect(guestShared).toContain("rf-compose");
    const memberShared = opened(build(MEMBER), READ, { initial: { feedback: true, view: "notes" } });
    expect(removes(memberShared)).toBe(2);
    expect(memberShared).toContain("rf-compose");
    expect(memberShared).not.toContain(REVIEW.feedback.notShared);
    // A visitor never reads an unshared build's notes (newest or earlier), and feedback === null keeps Not shared.
    for (const guestUnshared of [build(GUEST, { shared: false }), earlierOf(GUEST, false)]) {
      expect(readsNotes(guestUnshared)).toBe(false);
      expect(frameFeedback(guestUnshared, READ, writes)).toBeNull();
      const html = opened(guestUnshared, READ);
      expect(html).toContain(REVIEW.feedback.notShared);
      expect(html).toMatch(/<button type="button" class="rf-btn" disabled="" aria-describedby="[^"]+">Feedback<\/button>/);
      expect(html).not.toContain("rf-fb");
    }
  });
});

// P121-q5.F7: pins travel with their note. The frame keeps a draft's pins (numbered by its own guess) and Send is one
// write of the note and its pins; the host numbers them and answers the note with the build's numbers. Nothing places a
// pin on the host on its own.

describe("pins travel with their note", () => {
  const PIN3: ReviewPin = { n: 3, entry: "/feedback/", state: "filed", anchor: { css: "main > ul", text: "Open" } };
  const build = (viewer: ReviewViewer): ReviewBuild => ({
    title: "Round",
    pages: PAGES,
    round: null,
    options: null,
    shared: true,
    viewer,
  });
  const sending = () => {
    const sent: unknown[] = [];
    const writes: FrameWrites = {
      send: async (body) => {
        sent.push(body);
      },
      remove: async () => {},
    };
    return { sent, writes };
  };

  it("sends a visitor's note with its draft pins in one write, and places no pin on its own", async () => {
    const { sent, writes } = sending();
    const feedback = frameFeedback(build(GUEST), { notes: NOTES, pins: PINS }, writes);
    expect(feedback).not.toBeNull();
    expect(Object.keys(feedback ?? {})).not.toContain("place");
    await feedback?.send({ text: "@3 too loud", pins: [PIN3], name: "Mina Park" });
    expect(sent).toEqual([{ text: "@3 too loud", name: "Mina Park", pins: [PIN3] }]);
  });

  it("sends a member's note under their account, with its pins, shared or unshared", async () => {
    for (const isShared of [true, false]) {
      const { sent, writes } = sending();
      await frameFeedback({ ...build(MEMBER), shared: isShared }, null, writes)?.send({
        text: "@3 and @1",
        pins: [PIN3],
        name: "design",
      });
      expect(sent).toEqual([{ text: "@3 and @1", pins: [PIN3] }]);
    }
  });
});

// P121-q5.F9 (finding 12): what the frame does to its draft, in the order `review-frame.tsx` does it. A reread moves the
// draft (`draftPast`) and the caret with its text; the next click puts its mention at that caret (`withMention`). A
// click on an element whose path the host would refuse places nothing (`pinPathOk`, `PIN_REFUSED`). The browser walk
// of both is the `design-review` feature's draft-guard step.

describe("the draft through a reread and the next pin (F9)", () => {
  const at = (n: number, css: string): ReviewPin => ({ n, entry: "/feedback/", state: null, anchor: { css } });
  // The frame: a reread with sent pins 1 and 9 (another reviewer's) while the draft holds pin 9 at `@9 too big`, the
  // caret as the textarea last reported it, then Add a pin (the frame's next number, 11).
  const rereadThenPin = (caret: number) => {
    const moved = draftPast("@9 too big", [at(9, "mine")], [at(1, "a"), at(9, "theirs")]);
    if (!moved) throw new Error("no move");
    const put = withMention(moved.text, moved.caret(caret), 11);
    const said = new Set(mentions(put.text));
    return { text: put.text, live: [...moved.pins, at(11, "next")].filter((p) => said.has(p.n)).map((p) => p.n) };
  };

  it("keeps the moved mention whole with the caret right after it (it was `@1 @11 0 too big`)", () => {
    expect(rereadThenPin(2)).toEqual({ text: "@10 @11 too big", live: [10, 11] });
  });

  it("keeps it whole with the caret before it, inside it and at the note's end, and never names a sent pin", () => {
    expect(rereadThenPin(0)).toEqual({ text: "@11 @10 too big", live: [10, 11] });
    expect(rereadThenPin(1)).toEqual({ text: "@10 @11 too big", live: [10, 11] });
    expect(rereadThenPin(10)).toEqual({ text: "@10 too big @11 ", live: [10, 11] });
  });

  it("refuses at the click an element too deep for the host to keep, with the frame's line", () => {
    expect(pinPathOk(`body > ${"div > ".repeat(170)}p`)).toBe(false);
    expect(pinPathOk(`body > ${"div > ".repeat(30)}p`)).toBe(true);
    expect(PIN_REFUSED).toBe("This element sits too deep in the page to pin. Pin the block around it.");
  });
});

// The in-place state switch (P135): the frame drives the framed page's own hidden widget. A stub of the framed window
// stands in for the page (the tests run without a DOM): its widget is the root, the pill its first child button, the
// state buttons drawn only while the list is open, and a pick that moves the address a tick later through the window's
// history (`router.replace` and `history.replaceState` replace; `router.push` and `history.pushState` push). Real
// builds are the `design-review` feature's switch walk.

interface StubOptions {
  /** The widget's markup: whole, a root with no button (the walk's bare build), or none. */
  widget?: "whole" | "no-pill" | "none";
  /** One product's widget closes its list on a pick, another's leaves it open. */
  closesOnPick?: boolean;
  /** A pick that never shows (a widget that does not replace its address). */
  deaf?: boolean;
  /**
   * How a pick moves the address: replaces it (platform's widget), pushes it through `history.pushState` (another
   * product's), or pushes through a `pushState` it kept from before the pick (a history step taken another way).
   */
  moves?: "replace" | "push" | "kept-push";
  /** How long after its click a pick moves the address, in ms (5 unless given). */
  delay?: number;
  /** The pick throws. */
  throws?: boolean;
  /** The pill opens nothing (a page not hydrated yet). */
  dead?: boolean;
  /** The list says it is open before its buttons are drawn. */
  openNotDrawn?: boolean;
  path?: string;
  readyState?: string;
}

class StubEl {
  readonly tagName: string;
  readonly attrs = new Map<string, string>();
  children: StubEl[] = [];
  clicks = 0;
  onClick: () => void = () => {};
  constructor(tagName: string, attrs: Record<string, string> = {}) {
    this.tagName = tagName;
    for (const [k, v] of Object.entries(attrs)) this.attrs.set(k, v);
  }
  getAttribute(name: string) {
    return this.attrs.get(name) ?? null;
  }
  click() {
    this.clicks += 1;
    this.onClick();
  }
  querySelectorAll(sel: string): StubEl[] {
    const name = sel.slice(1, -1);
    return this.children.filter((c) => c.attrs.has(name));
  }
}

// The framed window's history: its methods on the prototype, as a browser's are (the switch stands in on the object).
class StubHistory {
  length = 2;
  constructor(readonly location: { search: string }) {}
  pushState(_data: unknown, _unused: string, url: string) {
    this.length += 1;
    this.location.search = new URL(url, "http://stub").search;
  }
  replaceState(_data: unknown, _unused: string, url: string) {
    this.location.search = new URL(url, "http://stub").search;
  }
}

function stubFrame(o: StubOptions = {}) {
  const keys = ["open", "filed", "empty"];
  const location = { pathname: o.path ?? "/feedback/", search: "?state=open" };
  const history = new StubHistory(location);
  // What a widget that bound the page's `pushState` when it loaded calls.
  const kept = history.pushState.bind(history);
  const root = new StubEl("DIV", { "data-design-states": "", "data-design-current": "open" });
  const pill = new StubEl("BUTTON", { "aria-expanded": "false" });
  const buttons = keys.map((k) => new StubEl("BUTTON", { "data-design-state": k }));
  let open = o.openNotDrawn ?? false;
  let drawn = false;
  const draw = () => {
    pill.attrs.set("aria-expanded", String(open));
    root.children = o.widget === "no-pill" ? [] : [pill, ...(open && drawn ? buttons : [])];
  };
  pill.onClick = () => {
    if (o.dead) return;
    open = !open;
    drawn = true;
    draw();
  };
  for (const b of buttons)
    b.onClick = () => {
      if (o.throws) throw new Error("the widget broke");
      if (o.deaf) return;
      setTimeout(() => {
        const k = b.getAttribute("data-design-state")!;
        const url = `${location.pathname}?state=${k}`;
        if (o.moves === "push") history.pushState(null, "", url);
        else if (o.moves === "kept-push") kept(null, "", url);
        else history.replaceState(null, "", url);
        root.attrs.set("data-design-current", k);
        if (o.closesOnPick) open = false;
        draw();
      }, o.delay ?? 5);
    };
  if (o.openNotDrawn) setTimeout(() => ((drawn = true), draw()), 30);
  draw();
  const doc = {
    readyState: o.readyState ?? "complete",
    querySelector: (sel: string) =>
      o.widget === "none" ? null : sel === "[data-design-states]" || sel === "[data-design-current]" ? root : null,
  };
  const win = { document: doc as unknown, location, history };
  return { win, root, pill, buttons, location, history, as: win as unknown as Window };
}

/** The framed window's `pushState` still stands in for its `replaceState`: the page's own push adds no step. */
const stands = (h: StubHistory) => {
  const { length } = h;
  h.pushState(null, "", h.location.search);
  return h.length === length;
};

describe("the in-place state switch", () => {
  it("picks the state through the hidden widget, then closes the list the widget left open", async () => {
    const f = stubFrame();
    expect(await switchInPlace(f.as, "/feedback/", "empty")).toBe(true);
    expect(f.location.search).toBe("?state=empty");
    expect(f.root.getAttribute("data-design-current")).toBe("empty");
    expect(f.buttons[2].clicks).toBe(1);
    // Opened once, closed once: the list is closed after.
    expect(f.pill.clicks).toBe(2);
    expect(f.pill.getAttribute("aria-expanded")).toBe("false");
  });

  it("never reopens a list the widget closed on its own pick", async () => {
    const f = stubFrame({ closesOnPick: true });
    expect(await switchInPlace(f.as, "/feedback/", "filed")).toBe(true);
    expect(f.pill.clicks).toBe(1);
    expect(f.pill.getAttribute("aria-expanded")).toBe("false");
  });

  it("does not click the pill of a list that says it is open, and waits for its buttons", async () => {
    const f = stubFrame({ openNotDrawn: true, closesOnPick: true });
    expect(await switchInPlace(f.as, "/feedback/", "filed")).toBe(true);
    expect(f.pill.clicks).toBe(0);
  });

  it("clicks nothing when the page shows the state already", async () => {
    const f = stubFrame();
    expect(await switchInPlace(f.as, "/feedback/", "open")).toBe(true);
    expect(f.pill.clicks + f.buttons.reduce((n, b) => n + b.clicks, 0)).toBe(0);
  });

  it("leaves the move to a reload with no widget, no pill, or no button for the state", async () => {
    expect(await switchInPlace(stubFrame({ widget: "none" }).as, "/feedback/", "filed")).toBe(false);
    const bare = stubFrame({ widget: "no-pill" });
    const started = Date.now();
    expect(await switchInPlace(bare.as, "/feedback/", "filed")).toBe(false);
    // The bare build's miss is at once, not at the limit.
    expect(Date.now() - started).toBeLessThan(100);
    expect(await switchInPlace(stubFrame().as, "/feedback/", "gone", { limit: 80 })).toBe(false);
  });

  it("leaves it to a reload on another page than the entry (a build that redirects it) and while the page loads", async () => {
    const moved = stubFrame({ path: "/settings/" });
    expect(await switchInPlace(moved.as, "/members/", "filed")).toBe(false);
    expect(moved.pill.clicks).toBe(0);
    const loading = stubFrame({ readyState: "interactive" });
    expect(await switchInPlace(loading.as, "/feedback/", "filed")).toBe(false);
    expect(loading.pill.clicks).toBe(0);
    expect(await switchInPlace(stubFrame().as, "/feedback/?tab=a", "filed")).toBe(false);
  });

  it("leaves it to a reload when nothing confirms in time: a page not hydrated, a pick that never shows", async () => {
    expect(await switchInPlace(stubFrame({ dead: true }).as, "/feedback/", "filed", { limit: 80 })).toBe(false);
    const deaf = stubFrame({ deaf: true });
    expect(await switchInPlace(deaf.as, "/feedback/", "filed", { limit: 80 })).toBe(false);
    expect(deaf.buttons[1].clicks).toBe(1);
    expect(stands(deaf.history)).toBe(true);
  });

  it("keeps a push that lands after the limit to no step: it replaces", async () => {
    const late = stubFrame({ moves: "push", delay: 150 });
    expect(await switchInPlace(late.as, "/feedback/", "filed", { limit: 80 })).toBe(false);
    await new Promise((r) => setTimeout(r, 120));
    expect(late.location.search).toBe("?state=filed");
    expect(late.history.length).toBe(2);
  });

  it("gives up when a load replaces the document or a newer move cancels it", async () => {
    const f = stubFrame({ deaf: true });
    setTimeout(() => (f.win.document = { readyState: "loading", querySelector: () => null }), 30);
    let started = Date.now();
    expect(await switchInPlace(f.as, "/feedback/", "filed")).toBe(false);
    // Well before the limit: the load ended it, not the clock.
    expect(Date.now() - started).toBeLessThan(500);
    let newer = false;
    setTimeout(() => (newer = true), 30);
    started = Date.now();
    const cancelled = stubFrame({ deaf: true });
    expect(await switchInPlace(cancelled.as, "/feedback/", "filed", { cancelled: () => newer })).toBe(false);
    expect(Date.now() - started).toBeLessThan(500);
  });

  it("keeps a pick that pushes to one history step, the bar's: the push replaces, for the document's life", async () => {
    const f = stubFrame({ moves: "push" });
    expect(await switchInPlace(f.as, "/feedback/", "empty")).toBe(true);
    expect(f.location.search).toBe("?state=empty");
    expect(f.history.length).toBe(2);
    // After the switch too: the frame moves the framed window only by replace.
    f.history.pushState(null, "", "/feedback/?state=open");
    expect(f.history.length).toBe(2);
    expect(await switchInPlace(f.as, "/feedback/", "filed")).toBe(true);
    expect(f.history.length).toBe(2);
  });

  it("stands in for a pushState the page set on its own history (Next's app router wraps it so)", async () => {
    const f = stubFrame({ moves: "push" });
    const wrapped = function (this: StubHistory, data: unknown, unused: string, url: string) {
      StubHistory.prototype.pushState.call(this, data, unused, url);
    };
    f.history.pushState = wrapped;
    expect(await switchInPlace(f.as, "/feedback/", "filed")).toBe(true);
    expect(f.history.length).toBe(2);
    expect(stands(f.history)).toBe(true);
  });

  it("confirms the newer of two switches that overlap on one window, and the history does not grow", async () => {
    for (const moves of ["replace", "push"] as const) {
      const f = stubFrame({ moves, delay: 50 });
      let newer = false;
      const a = switchInPlace(f.as, "/feedback/", "filed", { cancelled: () => newer });
      // The bar's next move: the effect's cleanup cancels the switch under way, and the next one starts at once.
      await new Promise((r) => setTimeout(r, 1));
      newer = true;
      const b = switchInPlace(f.as, "/feedback/", "empty");
      expect(await Promise.all([a, b])).toEqual([false, true]);
      // Both picks have landed by now: each replaced.
      await new Promise((r) => setTimeout(r, 80));
      expect(f.history.length).toBe(2);
      expect(f.location.search).toBe("?state=empty");
      expect(stands(f.history)).toBe(true);
    }
  });

  it("leaves it to a reload when the history grew another way during the pick", async () => {
    const f = stubFrame({ moves: "kept-push" });
    expect(await switchInPlace(f.as, "/feedback/", "filed")).toBe(false);
    expect(f.history.length).toBe(3);
  });

  it("rejects when the pick throws, the stand-in left in place", async () => {
    const f = stubFrame({ throws: true });
    await expect(switchInPlace(f.as, "/feedback/", "filed")).rejects.toThrow("the widget broke");
    expect(stands(f.history)).toBe(true);
  });
});

describe("a round that names a page's states", () => {
  // A page of four states; the round names two of them, c then a.
  const MANY: DesignManifestPage[] = [
    { name: "Home", entry: "/" },
    {
      name: "Many",
      entry: "/many/",
      states: ["a", "b", "c", "d"].map((key) => ({ key, label: `State ${key.toUpperCase()}` })),
    },
  ];
  const NAMED = { "/many/": ["c", "a"] };
  const on = (state: string, props: Partial<ReviewFrameProps> = {}) =>
    frame({ pages: MANY, roundStates: NAMED, open: { entry: "/many/", state }, ...props });
  const at = (html: string, label: string) =>
    html.indexOf(`<span class="menu-name rf-state-name"><span>State ${label}</span></span>`);
  const stepOff = (html: string, which: string) => html.includes(`aria-label="${which}" aria-disabled="true"`);

  it("lists the round's states first, numbered in its order, then a rule and the page's others, numbered on", () => {
    const html = on("c", { initial: { states: true } });
    expect(count(html, 'class="rf-pick-part"')).toBe(1);
    expect(count(html, 'class="rf-pick-part is-rest"')).toBe(1);
    expect(html).toContain(`>${REVIEW.states.round}</p>`);
    expect(html).toContain(`>${REVIEW.states.rest}</p>`);
    expect(html).not.toContain(`<p class="menu-title">${REVIEW.states.title}</p>`);
    const order = ["C", "A", "B", "D"].map((l) => at(html, l));
    expect(order.every((r, i) => r > 0 && (i === 0 || r > order[i - 1]))).toBe(true);
    // The rule's section comes after the round's last state.
    expect(html.indexOf("is-rest")).toBeGreaterThan(at(html, "A"));
    expect(html.indexOf("is-rest")).toBeLessThan(at(html, "B"));
    // Numbers: 1 and 2 on the round's; the others count on from there.
    expect(html).toContain('State C</span></span><span class="menu-end" aria-hidden="true">1</span>');
    expect(html).toContain('State A</span></span><span class="menu-end" aria-hidden="true">2</span>');
    expect(html).toContain('State B</span></span><span class="menu-end" aria-hidden="true">3</span>');
    expect(html).toContain('State D</span></span><span class="menu-end" aria-hidden="true">4</span>');
  });

  it("counts and steps over the round's states only: 1 / 2 on c, Previous off; Next off on a", () => {
    const first = on("c");
    expect(first).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">1 / 2</span>');
    expect(first).toContain('aria-label="States of Many: State C, 1 of 2"');
    expect(first).toContain("State C: state 1 of 2");
    expect(stepOff(first, REVIEW.states.previous)).toBe(true);
    expect(stepOff(first, REVIEW.states.next)).toBe(false);
    const last = on("a");
    expect(last).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">2 / 2</span>');
    expect(stepOff(last, REVIEW.states.previous)).toBe(false);
    expect(stepOff(last, REVIEW.states.next)).toBe(true);
  });

  it("says Not in this round on a state outside it, and steps over the page's other states", () => {
    const out = on("b");
    expect(out).toContain(`<span class="rf-pos rf-pick-pos" aria-hidden="true">${REVIEW.states.rest}</span>`);
    expect(out).toContain('aria-label="States of Many: State B, not in this round"');
    expect(out).toContain("State B: not in this round");
    expect(stepOff(out, REVIEW.states.previous)).toBe(true);
    expect(stepOff(out, REVIEW.states.next)).toBe(false);
    const end = on("d");
    expect(stepOff(end, REVIEW.states.previous)).toBe(false);
    expect(stepOff(end, REVIEW.states.next)).toBe(true);
    // Checked in the second section when the menu opens.
    const open = on("b", { initial: { states: true } });
    expect(open).toMatch(
      /aria-current="true"><span class="menu-check" aria-hidden="true"><\/span><span class="menu-name rf-state-name"><span>State B</,
    );
  });

  it("drops a key the page lacks", () => {
    const html = frame({
      pages: MANY,
      roundStates: { "/many/": ["zz", "c", "a"] },
      open: { entry: "/many/", state: "c" },
      initial: { states: true },
    });
    expect(html).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">1 / 2</span>');
    expect(count(html, 'class="menu-item"')).toBe(4);
    expect(html).not.toContain("zz");
  });

  it("keeps one list and counts every state when the round names none of the page's, or no states at all", () => {
    const cases: ReviewFrameProps["roundStates"][] = [{ "/many/": ["zz"] }, { "/other/": ["a"] }, null, undefined];
    for (const roundStates of cases) {
      const html = frame({ pages: MANY, roundStates, open: { entry: "/many/", state: "c" }, initial: { states: true } });
      expect(html).not.toContain("rf-pick-part");
      expect(html).toContain(`<p class="menu-title">${REVIEW.states.title}</p>`);
      expect(html).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">3 / 4</span>');
      expect(count(html, '<span class="menu-end" aria-hidden="true">')).toBe(4);
    }
  });

  it("links the round's page in the pages sheet on its first named state", () => {
    const html = frame({ pages: MANY, roundStates: NAMED, open: { entry: "/", state: null } });
    expect(html).toContain('href="/_review/?page=%2Fmany%2F&amp;state=c"');
  });
});

describe("round title, earlier-version strip, and changed cues", () => {
  const VERSIONS = {
    open: 3,
    list: [
      { n: 1, at: "2026-12-08T00:00:00.000Z", notes: 1, title: "Feedback actions", changes: null },
      {
        n: 2,
        at: "2026-12-09T00:00:00.000Z",
        notes: 2,
        title: "Feedback actions",
        changes: { pages: ["/feedback/"], states: { "/feedback/": ["filed"] } },
      },
      {
        n: 3,
        at: "2026-12-10T00:00:00.000Z",
        notes: 0,
        title: "Feedback actions",
        changes: { pages: ["/feedback/"], states: { "/feedback/": ["filed"] } },
      },
    ],
    hrefOf: (n: number) => `/_review/api/version?build=b${n}`,
    onOpen: () => {},
  };

  it("shows the human-readable round title in the bar and uses mono class for commit fallback", () => {
    const titled = frame({ title: "Feedback actions", titleFallback: false });
    expect(titled).toContain('<div class="rf-round" title="Feedback actions"><span class="rf-round-name">Feedback actions</span>');
    expect(titled).not.toContain("rf-round-name mono");

    const fallback = frame({ title: "Build 54a2288", titleFallback: true });
    expect(fallback).toContain('<div class="rf-round" title="Build 54a2288"><span class="rf-round-name mono">Build 54a2288</span>');
  });

  it("shows the earlier-version strip with a direct jump to the newest version even with Feedback closed", () => {
    const html = frame({
      title: "Feedback actions",
      versions: { ...VERSIONS, open: 2 },
    });
    expect(html).toContain('class="rf-earlier-bar"');
    expect(html).toContain("Version 2 of 3");
    expect(html).toContain("Open version 3");
    expect(html).toContain('href="/_review/api/version?build=b3"');

    const newest = frame({ title: "Feedback actions", versions: VERSIONS });
    expect(newest).not.toContain('class="rf-earlier-bar"');
  });

  it("renders changed state cue, 3-tier state dropdown, and changed/unchanged page groups in drawer", () => {
    const changes = { pages: ["/feedback/"], states: { "/feedback/": ["filed"] } };
    const html = frame({
      title: "Feedback actions",
      versions: VERSIONS,
      roundStates: { "/feedback/": ["open", "filed"] },
      changes,
      open: { entry: "/feedback/", state: "filed" },
      initial: { all: true, states: true, drawer: true },
    });
    expect(html).toContain("rf-changed-cue");
    expect(html).toContain("Changed in v3");
    expect(html).toContain("Unchanged in this round");
    expect(html).toContain("Not in this round");
    expect(html).toContain("rf-pages-part");
    expect(html).toContain("1 changed");
    expect(html).toContain("Unchanged");
    expect(html).toContain("2 pages · 1 changed in v3");
  });

  // Two changed pages of three (one with a state named, one flagged whole, with no states), and an unchanged one.
  const SPREAD: DesignManifestPage[] = [
    { name: "Mail", entry: "/mail/", states: [{ key: "a", label: "Mail A" }, { key: "b", label: "Mail B" }] },
    { name: "Web", entry: "/web/", states: [{ key: "x", label: "Web X" }] },
    { name: "Lead", entry: "/lead/" },
  ];
  const SPREAD_CHANGES = { pages: ["/mail/", "/lead/"], states: { "/mail/": ["b"] } };
  const spread = (more: Partial<ReviewFrameProps>) =>
    frame({ title: "Newsletter", pages: SPREAD, versions: VERSIONS, changes: SPREAD_CHANGES, ...more });
  const pressed = (html: string) => [...html.matchAll(/aria-pressed="true">(Changed|All)</g)].map((m) => m[1]);

  it("shows what changed alone from the start: its states, its pages, and steps that go from page to page", () => {
    const html = spread({ open: { entry: "/mail/", state: "b" }, initial: { states: true, drawer: true } });
    expect(pressed(html)).toEqual(["Changed", "Changed"]);
    expect(html).toContain('Changed<span class="design-shown-n">2</span>');
    expect(html).toContain('All<span class="design-shown-n">4</span>');
    expect(html).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">1 / 2</span>');
    expect(html).toMatch(/aria-label="Next change" aria-disabled="false"/);
    expect(html).toMatch(/aria-label="Previous change" aria-disabled="true"/);
    expect(html).toContain("Mail, Mail B: change 1 of 2");
    expect(html).toContain('aria-label="States of Mail: Mail B, change 1 of 2"');
    expect(html).not.toContain("Mail A");
    expect(html).not.toContain("Web");
    expect(html).not.toContain("rf-changed-cue");

    // A changed page with no states is a step too: the steps stay, with no states control.
    const last = spread({ open: { entry: "/lead/", state: null } });
    expect(last).toContain('<span class="rf-pos rf-pick-pos" aria-hidden="true">2 / 2</span>');
    expect(last).toMatch(/aria-label="Next change" aria-disabled="true"/);
    expect(last).toContain("Lead: change 2 of 2");
    expect(last).not.toContain("rf-pick-btn");
  });

  it("is All on anything unchanged, and offers no choice when nothing would be left out", () => {
    const unchanged = spread({ open: { entry: "/mail/", state: "a" }, initial: { states: true } });
    // The bar and the sheet agree, and the sheet lists the page on screen.
    expect(pressed(unchanged)).toEqual(["All", "All"]);
    expect(count(unchanged, 'class="rf-page-name"')).toBe(3);
    expect(unchanged).toContain("Mail A");
    expect(unchanged).toMatch(/aria-label="Next state"/);

    // An unchanged page with no states has nothing to step through, and still offers the way back to the changes.
    const bare = spread({ changes: { pages: ["/mail/"], states: {} }, open: { entry: "/lead/", state: null } });
    expect(pressed(bare)).toEqual(["All", "All"]);
    expect(bare).not.toContain("rf-pick-step");
    expect(bare).not.toContain("rf-pick-pos");

    const whole = { pages: SPREAD.map((p) => p.entry), states: {} };
    expect(spread({ changes: whole, open: { entry: "/mail/", state: "a" } })).not.toContain("design-shown-n");
    expect(spread({ changes: null, open: { entry: "/mail/", state: "a" } })).not.toContain("design-shown-n");
  });

  it("shows zero diff noise on v1 when changes is null or stale changes are passed", () => {
    const stale = { pages: ["/feedback/"], states: { "/feedback/": ["filed"] } };
    const staleVersions = {
      ...VERSIONS,
      open: 1,
      list: VERSIONS.list.map((v) => (v.n === 1 ? { ...v, changes: stale } : v)),
    };
    for (const props of [
      { title: "Feedback actions", changes: null, initial: { states: true, drawer: true } },
      { title: "Feedback actions", changes: stale, initial: { states: true, drawer: true } },
      { title: "Feedback actions", changes: stale, versions: { ...staleVersions, list: staleVersions.list.slice(0, 1) }, initial: { states: true, drawer: true } },
      { title: "Feedback actions", changes: stale, versions: staleVersions, initial: { states: true, drawer: true, versions: true } },
    ]) {
      const html = frame(props);
      expect(html).not.toContain("rf-changed-cue");
      expect(html).not.toContain("Changed in v1");
      expect(html).not.toContain("Unchanged in v1");
      expect(html).not.toContain("rf-pages-part");
      expect(html).toContain(`<p class="menu-title">${REVIEW.states.title}</p>`);
    }
    // In the version switcher, v1 row omits stale change stats while v2/v3 rows keep theirs.
    const withSwitcher = frame({
      title: "Feedback actions",
      changes: stale,
      versions: staleVersions,
      initial: { versions: true },
    });
    const v1Block = withSwitcher.slice(withSwitcher.indexOf("Version 1"));
    expect(v1Block).not.toContain("changed");
    expect(withSwitcher.slice(0, withSwitcher.indexOf("Version 1"))).toContain("1 page, 1 state changed");
  });

  it("renders plain 'States' header on a changed/added page without per-state diff and keeps 'States · Unchanged in vN' on an unchanged page", () => {
    const pages: DesignManifestPage[] = [
      {
        name: "Home",
        entry: "/home/",
        states: [
          { key: "default", label: "Default" },
          { key: "busy", label: "Busy" },
        ],
      },
      {
        name: "New Checkout",
        entry: "/checkout/",
        states: [
          { key: "empty", label: "Empty" },
          { key: "filled", label: "Filled" },
        ],
      },
    ];
    const changes = { pages: ["/checkout/"], states: {} };
    const versions = {
      open: 2,
      list: [
        { n: 1, at: "2026-12-17T00:00:00Z", notes: 0, title: "Checkout", changes: null },
        { n: 2, at: "2026-12-18T00:00:00Z", notes: 0, title: "Checkout", changes },
      ],
      hrefOf: (n: number) => `/_review/api/version?build=b${n}`,
      onOpen: () => {},
    };

    const onChangedPage = frame({
      title: "Checkout",
      pages,
      changes,
      versions,
      open: { entry: "/checkout/", state: "empty" },
      initial: { states: true, drawer: true },
    });
    expect(onChangedPage).toContain(`<p class="menu-title">${REVIEW.states.title}</p>`);
    expect(onChangedPage).not.toContain("Unchanged in v2");
    expect(onChangedPage).toContain("Changed in v2");

    const onUnchangedPage = frame({
      title: "Checkout",
      pages,
      changes,
      versions,
      open: { entry: "/home/", state: "default" },
      initial: { states: true },
    });
    expect(onUnchangedPage).toContain(`<p class="menu-title">${REVIEW.states.titleUnchanged(2)}</p>`);
  });
});
