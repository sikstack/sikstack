// The layout check's in-page programs (check.mjs runs them; split out of check.mjs to keep each file small enough for
// an agent to read whole). No imports: check.mjs fills `__READ_STATE__` with its READ_STATE and hands both programs,
// with the configs of several steps, to one playwright-cli run-code call (or the WebKit driver), which runs them in
// lanes, several steps at once. Copy it with check.mjs.

/** The review frame's state switch, as it runs in the framed page (platform's `web/src/sikstack/design/
 * review-frame.tsx`, `switchInPlace`): the state is picked through the page's own widget, never by a load. It must do
 * what the frame does, step for step: `web/tests/design-switch.test.ts` holds the two to one behaviour. It answers
 * null when the state arrived, else why the frame would load the page again: "no widget", "no pill" (a mark with
 * nothing to press, on purpose) or a sentence. Self-contained: it is sent to the page as text. */
export async function switchHere(win, entry, key, limit) {
  const until = Date.now() + limit;
  const doc = win.document, hist = win.history;
  // the browser's path is always encoded and an entry may be written either way: both are compared decoded
  const plain = (p) => { try { return decodeURIComponent(p); } catch { return null; } };
  const at = plain(win.location.pathname);
  if (entry.includes("?") || at === null || at !== plain(entry)) return "the page on screen is " + (at ?? win.location.pathname) + ", not its entry";
  if (doc.readyState !== "complete") return "the page is still loading";
  const live = () => win.document === doc;
  const root = () => doc.querySelector("[data-design-states]");
  const pill = () => Array.from(root()?.children ?? []).find((c) => c.tagName === "BUTTON") ?? null;
  const button = () => Array.from(root()?.querySelectorAll("[data-design-state]") ?? []).find((b) => b.getAttribute("data-design-state") === key) ?? null;
  const shows = () => new URLSearchParams(win.location.search).get("state") === key
    && doc.querySelector("[data-design-current]")?.getAttribute("data-design-current") === key;
  const wait = async (get) => {
    for (;;) {
      if (!live()) return null;
      const got = get();
      if (got) return got;
      if (Date.now() >= until) return null;
      await new Promise((r) => setTimeout(r, 16));
    }
  };
  if (shows()) return null;
  if (!root()) return "no widget";
  // a pick that pushes to the history replaces instead, once for the document's life
  if (!doc.designCheckStands) {
    doc.designCheckStands = true;
    hist.pushState = (data, unused, url) => hist.replaceState(data, unused, url);
  }
  const length = hist.length;
  let pick = button();
  if (!pick) {
    const p = pill();
    if (!p) return "no pill";
    if (p.getAttribute("aria-expanded") !== "true") p.click();
    pick = await wait(button);
    if (!pick) return live() ? "the widget's open list has no button for it" : "the page loads again";
  }
  try { pick.click(); } catch (e) { return "its button throws: " + (e && e.message || e); }
  if (!(await wait(shows))) return live() ? "picked in the widget, it does not arrive (the address must say ?state=<key>, and the widget's data-design-current name it)" : "the page loads again";
  const p = pill();
  if (p?.getAttribute("aria-expanded") === "true") p.click();
  if (!live()) return "the page loads again";
  return hist.length === length ? null : "picking it adds a step to the browser's history";
}

// The switch run: one page, at one width, in a fresh browser context; every state it lists is switched to in place, one
// after another in the same document, as a person steps through them in the frame. After a miss the page is loaded at
// the state, as the frame does, and the walk goes on. It returns { failures: [{ kind, state, detail, png }] }.
// A page that answers 400 or more, or has no widget, fails in its own runs (page, state), not here; a widget with no
// pill is loaded again on purpose, so it is no failure.
export const RUN_SWITCH = String.raw`async (sessionPage, C) => {
  const switchHere = ${switchHere.toString()};
  const ctx = await sessionPage.context().browser().newContext(C.ctx);
  const page = await ctx.newPage();
  const failures = [];
  const load = async (url) => {
    const resp = await page.goto(url, { waitUntil: "commit", timeout: 30000 });
    if (!resp || resp.status() >= 400) return false;
    await page.waitForLoadState("networkidle", { timeout: 30000 });
    await page.waitForTimeout(250);
    return true;
  };
  try {
    if (!(await load(C.url))) return { failures };
    for (const s of C.switches) {
      let why;
      try {
        why = await page.evaluate("(" + switchHere + ")(window," + [C.entry, s.key, C.limit].map((v) => JSON.stringify(v)).join() + ")");
      } catch (e) {
        // the document went away under the switch: the pick loaded a page
        if (!/context was destroyed|navigation|Cannot find context/i.test(String(e && e.message))) throw e;
        why = "the page loads again";
      }
      if (why === "no widget" || why === "no pill") break;
      if (why === null) continue;
      await page.waitForLoadState("load", { timeout: 5000 }).catch(() => {});
      await page.screenshot({ path: s.png, scale: "css" });
      failures.push({ kind: "switch", state: s.key, detail: "the review frame cannot switch to this state in place: " + why, png: s.png });
      if (!(await load(s.url))) break;
    }
  } finally {
    await ctx.close();
  }
  return { failures };
}`;

// The page-side run of one step, in a fresh browser context it opens and closes.
// It returns { failures: [...], states: [...], shows, widget, tiles }.
export const RUN_PAGE = String.raw`async (sessionPage, C) => {
  __READ_STATE__
  const browser = sessionPage.context().browser();
  if (!browser) throw new Error("the session's browser cannot open a fresh context (a persistent profile?)");
  const ctx = await browser.newContext(C.ctx);
  const page = await ctx.newPage();
  const failures = [];
  // A failed load is reported once, as its request; its console twin ("Failed to load resource") is dropped.
  const onConsole = (m) => { if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) failures.push({ kind: "console", detail: m.text().slice(0, 300) }); };
  const onError = (e) => failures.push({ kind: "console", detail: ("uncaught " + (e && e.message || e)).slice(0, 300) });
  const onFailed = (r) => failures.push({ kind: "request", detail: (r.failure() ? r.failure().errorText : "failed") + " " + r.url() });
  const onResponse = (r) => { if (r.status() >= 400) failures.push({ kind: "request", detail: r.status() + " " + r.url() }); };
  page.on("console", onConsole); page.on("pageerror", onError); page.on("requestfailed", onFailed); page.on("response", onResponse);
  let states = [], shows = null, widget = false, tiles = 0;
  try {
    // The document's status is read as soon as it answers, before any wait for the network to settle: an error page
    // (a build's 404.html under a path whose folder exists can keep fetching and never settle) is one "page"
    // failure, and the run is not measured.
    const resp = await page.goto(C.url, { waitUntil: "commit", timeout: 30000 });
    if (!resp || !page.url().startsWith("http")) throw new Error("did not load " + C.url + " (at " + page.url() + ")");
    if (resp.status() >= 400) {
      // where the host looks (server/design/pages.py): the path decoded once, then <path>.html or <path>/index.html;
      // a path ending in "/" is only <path>index.html
      const status = resp.status();
      let route = new URL(C.url).pathname;
      try { route = decodeURIComponent(route); } catch {}
      const hint = status === 404 ? "; is the page's file at " + (route.endsWith("/") ? route + "index.html" : route + ".html or " + route + "/index.html") + " in the build?" : "";
      const png = C.shot + "-page.png";
      await page.waitForLoadState("load", { timeout: 5000 }).catch(() => {});
      await page.screenshot({ path: png, scale: "css" }).catch(() => {});
      return { failures: [{ kind: "page", detail: "the server answered " + status + " for this page; not measured" + hint, png }], states: [], shows: null, widget: false, tiles: 0 };
    }
    await page.waitForLoadState("networkidle", { timeout: 30000 });
    await page.evaluate(() => document.fonts && document.fonts.ready);
    await page.waitForTimeout(250);
    ({ states, shows, widget } = await readState(page, C));
    if (C.discover) return { failures: [], states, shows, widget };
    if (C.expect !== null && shows !== C.expect) {
      const png = C.shot + "-state.png";
      await page.screenshot({ path: png, scale: "css" });
      return { failures: [{ kind: "state", detail: (widget ? "shows " + (shows === null ? "no marked state" : shows) : "has no state widget") + ", not " + C.expect + "; not measured", png }], states, shows, widget, mismatch: true };
    }
    const found = await page.evaluate((C) => {
      const W = innerWidth, out = [];
      const skip = (el) => !!el.closest("[data-design-states]");
      // out of reach: under an [inert] ancestor (or inert itself), or, while a modal dialog is open (showModal), outside
      // it: the browser makes all of that inert, so no one can tap it. With several open, the front one (opened last,
      // wherever it sits in the document): all outside it is inert, so the window's middle hits it or its backdrop,
      // which answers as the dialog. When that hits no modal dialog, the last in document order.
      const modal = (() => { try { const m = [...document.querySelectorAll("dialog:modal")].filter((d) => !skip(d)), hit = document.elementFromPoint(W / 2, innerHeight / 2)?.closest("dialog:modal"); return m.includes(hit) ? hit : m[m.length - 1] || null; } catch { return null; } })();
      const unreachable = (el) => !!el.closest("[inert]") || (modal !== null && !modal.contains(el));
      // faded: under an opacity: 0 ancestor (or itself at 0), so nothing of it is painted (a skip link hidden until focused)
      const fadedMemo = new Map();
      const faded = (el) => {
        if (!el || el === document.documentElement) return false;
        if (fadedMemo.has(el)) return fadedMemo.get(el);
        const v = Number(getComputedStyle(el).opacity) === 0 || faded(el.parentElement);
        fadedMemo.set(el, v);
        return v;
      };
      const visible = (el) => {
        const s = getComputedStyle(el), r = el.getBoundingClientRect();
        return s.visibility !== "hidden" && s.display !== "none" && !faded(el) && r.width > 1 && r.height > 1;
      };
      const box = (r) => ({ x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height });
      const label = (el) => {
        const t = (el.getAttribute("aria-label") || el.textContent || el.getAttribute("title") || "").trim().replace(/\s+/g, " ");
        return el.tagName.toLowerCase() + (t ? ' "' + t.slice(0, 50) + '"' : "");
      };
      // Layers. An overlap is let pass only when the layer on top is laid over the page on purpose AND what it covers
      // can be moved off it. The layer an element is drawn in is its nearest box that is one of:
      //   over    an opened layer: a dialog or popover open, an aria-modal="true" box, or the popup an
      //           aria-expanded="true" trigger names by aria-controls (failing that, the box right after the trigger,
      //           or a visible menu, listbox or dialog beside it), when that popup lies out of flow; and a fixed box
      //           over the whole window that is the backdrop of an opened layer (it holds one, or its parent does).
      //           The reader closes it, so it is never compared with what lies outside it, and neither is a pinned or
      //           stuck box inside it (overOf).
      //   pinned  any other fixed box (a header, a foot bar, a stray scrim), and a sticky box stuck off its place at
      //           rest: what it covers is fine only if some scroll position shows that thing whole, inside the window
      //           and clear of the painted box covering it (seenClear). A header over the page's first line, or a
      //           foot bar over its last at the end of the scroll, never moves off it.
      //   (none)  the page: everything else, a sticky box in its place at rest and a box lifted by z-index included.
      // Measured at rest, and again at the end of the page's scroll for what a fixed box covers there; content passing
      // under a stuck sticky bar while scrolled is not measured.
      const de = document.documentElement;
      const VW = de.clientWidth, VH = de.clientHeight, restX = scrollX, restY = scrollY;
      const maxX = Math.max(0, de.scrollWidth - VW), maxY = Math.max(0, de.scrollHeight - VH);
      const opaque = (c) => !/^(transparent|rgba\(.*,\s*0\))$/.test(c);
      const painted = (e) => { const s = getComputedStyle(e); return opaque(s.backgroundColor) || s.backgroundImage !== "none"; };
      const topLayer = (e) => { try { return e.matches("dialog[open], :popover-open"); } catch { return e.matches("dialog[open]"); } };
      const outOfFlow = (e) => topLayer(e) || /^(absolute|fixed)$/.test(getComputedStyle(e).position);
      const opened = new Set();
      for (const e of document.querySelectorAll('dialog[open], [aria-modal="true"]')) if (!skip(e)) opened.add(e);
      try { for (const e of document.querySelectorAll(":popover-open")) if (!skip(e)) opened.add(e); } catch {}
      for (const t of document.querySelectorAll('[aria-expanded="true"]')) {
        if (skip(t)) continue;
        let pop = (t.getAttribute("aria-controls") || "").split(/\s+/).filter(Boolean).map((id) => document.getElementById(id)).filter(Boolean);
        if (!pop.length && t.nextElementSibling) pop = [t.nextElementSibling];
        if (!pop.some((e) => visible(e) && outOfFlow(e)) && t.parentElement)
          pop = [...t.parentElement.querySelectorAll("[role=menu],[role=listbox],[role=dialog]")];
        for (const e of pop) if (!skip(e) && visible(e) && outOfFlow(e)) opened.add(e);
      }
      const wholeWindow = (e) => { const r = e.getBoundingClientRect(); return r.left <= 1 && r.top <= 1 && r.right >= VW - 1 && r.bottom >= VH - 1; };
      const backdrop = (e) => [...opened].some((o) => e.contains(o) || (e.parentElement && e.parentElement.contains(o)));
      // a sticky box is stuck when it is drawn off the place it holds in the flow (its box as position: static)
      const stuck = (e) => {
        const a = e.getBoundingClientRect(), style = e.getAttribute("style");
        e.style.setProperty("position", "static", "important");
        const b = e.getBoundingClientRect();
        if (style === null) e.removeAttribute("style"); else e.setAttribute("style", style);
        return Math.abs(a.top - b.top) > 1 || Math.abs(a.left - b.left) > 1;
      };
      let pass = "rest", layerMemo = new Map();
      const layerOf = (el) => {
        if (!el || el === document.body || el === de) return null;
        if (layerMemo.has(el)) return layerMemo.get(el);
        const s = getComputedStyle(el);
        const v = opened.has(el) || (s.position === "fixed" && wholeWindow(el) && backdrop(el)) ? { el, kind: "over" }
          : s.position === "fixed" ? { el, kind: "pinned" }
          : s.position === "sticky" && stuck(el) ? { el, kind: pass === "rest" ? "pinned" : "stuck" }
          : layerOf(el.parentElement);
        layerMemo.set(el, v);
        return v;
      };
      // the opened layer an element is drawn in (the nearest), else null: a nearer pinned or stuck box inside it is its
      const overOf = (el) => { for (let l = layerOf(el); l; l = layerOf(l.el.parentElement)) if (l.kind === "over") return l.el; return null; };
      // whether a span [b0, b1] of the page (page px) can be scrolled, by s in [0, max], into [a, z] of the window:
      // whole, or, when it is longer than [a, z], filling it (2 px of slack)
      const into = (b0, b1, a, z, max) => {
        if (z - a < 2) return false;
        const [lo, hi] = b1 - b0 <= z - a ? [b1 - z, b0 - a] : [b0 - a, b1 - z];
        return Math.max(lo - 2, 0) <= Math.min(hi + 2, max);
      };
      // whether a thing that scrolls with the page (m: its box in the window now) is seen whole at some scroll
      // position, inside the window and clear of a box fixed to the window (f)
      const seenClear = (m, f) => {
        const t = m.top + scrollY, b = m.bottom + scrollY, l = m.left + scrollX, r = m.right + scrollX;
        const inX = into(l, r, 0, VW, maxX), inY = into(t, b, 0, VH, maxY);
        const clearY = into(t, b, 0, Math.min(f.top, VH), maxY) || into(t, b, Math.max(f.bottom, 0), VH, maxY);
        const clearX = into(l, r, 0, Math.min(f.left, VW), maxX) || into(l, r, Math.max(f.right, 0), VW, maxX);
        return (clearY && inX) || (clearX && inY);
      };
      // what of a pinned layer covers: the nearest painted box from the thing up to the layer's box, else the thing
      const coverBox = (e, r, L) => {
        for (let a = e; a; a = a.parentElement) { if (painted(a)) return a.getBoundingClientRect(); if (a === L.el) break; }
        return r;
      };
      // whether two overlapping things (elements a and b, ra and rb their boxes in the window) are let pass. At the end
      // of the scroll only a pinned layer against the page is measured; the rest was measured at rest.
      const apart = (a, ra, b, rb) => {
        const la = layerOf(a), lb = layerOf(b);
        if ((la && la.el) === (lb && lb.el)) return pass === "end";
        if (overOf(a) !== overOf(b)) return true;
        if ((la && la.kind === "over") || (lb && lb.kind === "over")) return true;
        if ((la && la.kind === "stuck") || (lb && lb.kind === "stuck")) return true;
        if (la && lb) return pass === "end";
        const [L, fe, fr, mr] = la ? [la, a, ra, rb] : [lb, b, rb, ra];
        return seenClear(mr, coverBox(fe, fr, L));
      };
      // WebKit's phone profile lays a page out 980 px wide unless it says <meta name="viewport" content="width=device-width">
      if (C.engine === "webkit" && document.documentElement.clientWidth > C.width + 1)
        out.push({ kind: "overflow", detail: "the page lays out " + document.documentElement.clientWidth + "px wide in a " + C.width + "px phone window (no <meta name=\"viewport\" content=\"width=device-width\">?)", marks: null });
      const all = [...document.body.querySelectorAll("*")].filter((el) => !skip(el));
      // overflow: the page scrolls sideways; name the leaf-most elements that stick out
      if (document.documentElement.scrollWidth > document.documentElement.clientWidth + 1) {
        const clipsX = (el) => { for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) { const o = getComputedStyle(a).overflowX; if (o !== "visible") return true; } return false; };
        const wide = all.filter((el) => { const r = el.getBoundingClientRect(); return visible(el) && (r.right > W + 1 || r.left < -1) && !clipsX(el); });
        const leaves = wide.filter((el) => !wide.some((o) => o !== el && el.contains(o))).slice(0, 3);
        for (const el of leaves) out.push({ kind: "overflow", detail: label(el) + " reaches " + Math.round(el.getBoundingClientRect().right) + "px of " + W, marks: [box(el.getBoundingClientRect())] });
        if (!leaves.length) out.push({ kind: "overflow", detail: "the page is " + document.documentElement.scrollWidth + "px wide at " + W, marks: null });
      }
      // clipped: an element's own text cut off by its own overflow
      for (const el of all) {
        if (!visible(el) || el.clientWidth <= 1) continue;
        const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
        if (!own) continue;
        const s = getComputedStyle(el);
        if (s.clip !== "auto" && s.clip !== "" || s.clipPath !== "none") continue;
        const cutX = /hidden|clip/.test(s.overflowX) && el.scrollWidth > el.clientWidth + 1 && s.textOverflow !== "ellipsis";
        const cutY = /hidden|clip/.test(s.overflowY) && el.scrollHeight > el.clientHeight + 1 && s.webkitLineClamp === "none" && s.textOverflow !== "ellipsis";
        if (cutX || cutY) out.push({ kind: "clipped", detail: label(el) + " shows " + el.clientWidth + "x" + el.clientHeight + " of " + el.scrollWidth + "x" + el.scrollHeight, marks: [box(el.getBoundingClientRect())] });
      }
      // controls: overlap, cover, and target size
      const CTRL = "a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],[role=checkbox],[role=radio],[role=switch],[role=tab],[role=menuitem],[tabindex]:not([tabindex^='-'])";
      // the part of an element that shows: its box cut by each ancestor that scrolls or clips (a fixed element by none)
      // a box cut by each box, from the one given up, that scrolls or clips, stopping after a fixed one
      const cutBy = (r, from) => {
        let l = r.left, t = r.top, rt = r.right, b = r.bottom;
        for (let a = from; a && a !== document.documentElement; a = a.parentElement) {
          const s = getComputedStyle(a);
          if (s.overflowX !== "visible" || s.overflowY !== "visible") {
            const ar = a.getBoundingClientRect(), x0 = ar.left + a.clientLeft, y0 = ar.top + a.clientTop;
            if (s.overflowX !== "visible") { l = Math.max(l, x0); rt = Math.min(rt, x0 + a.clientWidth); }
            if (s.overflowY !== "visible") { t = Math.max(t, y0); b = Math.min(b, y0 + a.clientHeight); }
          }
          if (s.position === "fixed") break;
        }
        return { left: l, top: t, right: rt, bottom: b, width: rt - l, height: b - t };
      };
      const shown = (el) => {
        const r = el.getBoundingClientRect();
        if (getComputedStyle(el).position === "fixed") return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height };
        return cutBy(r, el.parentElement);
      };
      const hit = (a, b, pad = 0) => a.left - pad < b.right && b.left < a.right + pad && a.top - pad < b.bottom && b.top < a.bottom + pad;
      const said = new Set();
      // a failure found at the end of the scroll is cropped there (a fixed box is drawn where the window is)
      const push = (f) => { if (said.has(f.detail)) return; said.add(f.detail); if (pass === "end") f.end = true; out.push(f); };
      // the controls on screen now: a control scrolled out of its box (or under 2 px of it showing) is skipped
      const controls = () => {
        const cands = [...document.body.querySelectorAll(CTRL)].filter((el) => !skip(el) && !unreachable(el) && visible(el) && !el.disabled);
        const cut = cands.map(shown);
        const keep = cut.map((r) => r.width > 2 && r.height > 2);
        return { ctrls: cands.filter((_, i) => keep[i]), rects: cut.filter((_, i) => keep[i]) };
      };
      const measureControls = ({ ctrls, rects }) => {
        for (let i = 0; i < ctrls.length; i++) for (let j = i + 1; j < ctrls.length; j++) {
          const a = rects[i], b = rects[j];
          if (ctrls[i].contains(ctrls[j]) || ctrls[j].contains(ctrls[i])) continue;
          const w = Math.min(a.right, b.right) - Math.max(a.left, b.left), h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
          if (w > 2 && h > 2 && !apart(ctrls[i], a, ctrls[j], b)) push({ kind: "overlap", detail: label(ctrls[i]) + " overlaps " + label(ctrls[j]) + " by " + Math.round(w) + "x" + Math.round(h) + "px",
            marks: [box(a), box(b)] });
        }
        ctrls.forEach((el, i) => {
          const r = rects[i], cx = r.left + r.width / 2, cy = r.top + r.height / 2;
          if (cx < 0 || cy < 0 || cx > innerWidth || cy > innerHeight) return;
          const top = document.elementFromPoint(cx, cy);
          if (!top || el.contains(top) || top.contains(el) || skip(top) || (top.tagName === "LABEL" && top.control === el)) return;
          const tr = top.getBoundingClientRect();
          if (apart(el, r, top, tr)) return;
          push({ kind: "overlap", detail: label(el) + " is covered by " + label(top), marks: [box(r), box(tr)] });
        });
      };
      const { ctrls, rects } = controls();
      const whole = ctrls.map((el) => el.getBoundingClientRect());
      measureControls({ ctrls, rects });
      ctrls.forEach((el, i) => {
        const r = whole[i];
        if (r.width >= 24 && r.height >= 24) return;
        if (el.tagName === "A" && getComputedStyle(el).display === "inline" && (el.parentElement.textContent || "").trim().length > (el.textContent || "").trim().length) return;
        const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
        const room = { left: cx - 12, right: cx + 12, top: cy - 12, bottom: cy + 12 };
        const near = rects.findIndex((o, j) => j !== i && !ctrls[j].contains(el) && !el.contains(ctrls[j]) && hit(room, o));
        if (near < 0) return;
        out.push({ kind: "target", detail: label(el) + " is " + Math.round(r.width) + "x" + Math.round(r.height) + "px with " + label(ctrls[near]) + " within 24px", marks: [box(r), box(rects[near])] });
      });
      // text: two runs of text of different elements drawn on one spot. A run is a text node's own line boxes (a Range
      // over it, never its wrapper's box: text in a 0 x 0 wrapper is painted), cut by the boxes that scroll or clip
      // it; what is not painted (faded, visibility: hidden, clipped away by clip or clip-path: inset(50%)) is left
      // out. Two runs inside two different controls the control check measures are the controls' overlap above; any
      // other two are compared here (two spans in one link, a disabled button's label). An overlap counts when it is
      // over 2 px wide and at least half the shorter run's height, so a tight line height between a heading and the
      // line under it is not one.
      const hidden = (el) => {
        for (let a = el; a && a !== document.body; a = a.parentElement) {
          const s = getComputedStyle(a);
          if ((s.clip && s.clip !== "auto") || s.clipPath === "inset(50%)") return true;
        }
        return false;
      };
      const ctrlOf = (el) => el.closest(CTRL);
      const pairs = new Set();
      let extra = 0;
      const measureText = (measured) => {
        const runs = [];
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        for (let n = walker.nextNode(); n; n = walker.nextNode()) {
          if (!n.nodeValue.trim()) continue;
          const el = n.parentElement;
          if (!el || el.closest("script,style,noscript,template,textarea,select,svg") || skip(el) || unreachable(el)) continue;
          const s = getComputedStyle(el);
          if (s.visibility === "hidden" || s.display === "none" || faded(el) || hidden(el)) continue;
          const range = document.createRange();
          range.selectNodeContents(n);
          for (const r of range.getClientRects()) {
            if (r.width < 2 || r.height < 2) continue;
            const c = s.position === "fixed" ? r : cutBy(r, el);
            if (c.width >= 2 && c.height >= 2) runs.push({ n, el, r: c });
          }
        }
        runs.sort((a, b) => a.r.top - b.r.top);
        for (let i = 0; i < runs.length; i++) for (let j = i + 1; j < runs.length && runs[j].r.top < runs[i].r.bottom; j++) {
          const a = runs[i], b = runs[j];
          if (a.n === b.n || a.el === b.el) continue;
          const w = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left), h = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
          if (w <= 2 || h < Math.max(2, 0.5 * Math.min(a.r.height, b.r.height))) continue;
          const ca = ctrlOf(a.el), cb = ctrlOf(b.el);
          if (ca && cb && ca !== cb && measured.has(ca) && measured.has(cb)) continue;
          if (apart(a.el, a.r, b.el, b.r)) continue;
          const key = [a.el, b.el];
          if ([...pairs].some((p) => (p[0] === key[0] && p[1] === key[1]) || (p[0] === key[1] && p[1] === key[0]))) continue;
          pairs.add(key);
          if (pairs.size > 8) { extra += 1; continue; }
          const text = (x) => x.el.tagName.toLowerCase() + ' "' + x.n.nodeValue.trim().replace(/\s+/g, " ").slice(0, 40) + '"';
          push({ kind: "overlap", detail: "text " + text(a) + " overlaps text " + text(b) + " by " + Math.round(w) + "x" + Math.round(h) + "px",
            marks: [box(a.r), box(b.r)] });
        }
      };
      measureText(new Set(ctrls));
      // the end of the scroll: what a fixed box covers there (a foot bar over the page's last lines), measured again
      if (maxX > 0 || maxY > 0) {
        pass = "end";
        layerMemo = new Map();
        // instant, so a page's scroll-behavior: smooth does not leave the scroll mid-way while this measures
        scrollTo({ left: maxX, top: maxY, behavior: "instant" });
        try {
          const end = controls();
          measureControls(end);
          measureText(new Set(end.ctrls));
        } finally {
          scrollTo({ left: restX, top: restY, behavior: "instant" });
        }
      }
      if (extra) out.push({ kind: "overlap", detail: "and " + extra + " more overlapping text pair(s) on this page", marks: null });
      return out;
    }, { engine: C.engine, width: C.width });
    failures.push(...found);
    // --shots: the page as a person scrolls it, one viewport-height tile at a time, taken after measuring
    if (C.tiles) {
      const vh = await page.evaluate(() => innerHeight), full = await page.evaluate(() => document.documentElement.scrollHeight);
      for (let k = 0; k < 12 && (k === 0 || k * vh < full); k++) {
        await page.evaluate((y) => scrollTo(0, y), Math.min(k * vh, Math.max(0, full - vh)));
        await page.waitForTimeout(80);
        await page.screenshot({ path: C.tiles + "-t" + (k + 1) + ".png", scale: "css" });
        tiles += 1;
      }
      await page.evaluate(() => scrollTo(0, 0));
    }
    let n = 0;
    for (const f of failures) {
      n += 1;
      f.png = C.shot + "-" + f.kind + "-" + n + ".png";
      const page_w = await page.evaluate(() => document.documentElement.scrollWidth), page_h = await page.evaluate(() => document.documentElement.scrollHeight);
      if (f.marks && f.marks.length) {
        // the crop: the marks' union, 48 px of context each side, grown to 360 x 220 about its centre, kept on the page
        const x0 = Math.min(...f.marks.map((b) => b.x)), y0 = Math.min(...f.marks.map((b) => b.y));
        const x1 = Math.max(...f.marks.map((b) => b.x + b.w)), y1 = Math.max(...f.marks.map((b) => b.y + b.h));
        const span = (lo, hi, min, max, limit) => {
          let a = lo - 48, b = hi + 48;
          if (b - a < min) { const c = (lo + hi) / 2; a = c - min / 2; b = c + min / 2; }
          if (b - a > max) b = a + max;
          if (a < 0) { b -= a; a = 0; }
          if (b > limit) { a = Math.max(0, a - (b - limit)); b = limit; }
          return [a, Math.max(8, b - a)];
        };
        // outline each mark (red, then blue) above the page, without moving anything
        await page.evaluate((marks) => marks.forEach((b, k) => {
          const d = document.createElement("div");
          d.setAttribute("data-design-check-mark", "");
          d.style.cssText = "position:absolute;pointer-events:none;z-index:2147483647;box-sizing:border-box;left:" + (b.x - 2) + "px;top:" + (b.y - 2) + "px;width:" + (b.w + 4) + "px;height:" + (b.h + 4) + "px;border:2px " + (k ? "dashed #2563eb" : "solid #dc2626");
          document.documentElement.appendChild(d);
        }), f.marks);
        if (f.end) {
          // found at the end of the scroll: crop the window scrolled there, where the fixed box covering it is drawn
          const v = await page.evaluate(() => { const de = document.documentElement; scrollTo({ left: de.scrollWidth, top: de.scrollHeight, behavior: "instant" }); return { sx: scrollX, sy: scrollY, vw: de.clientWidth, vh: de.clientHeight }; });
          const [x, width] = span(x0 - v.sx, x1 - v.sx, 360, 1600, v.vw), [y, height] = span(y0 - v.sy, y1 - v.sy, 220, 1200, v.vh);
          await page.screenshot({ path: f.png, clip: { x, y, width, height }, scale: "css" });
          await page.evaluate(() => scrollTo({ left: 0, top: 0, behavior: "instant" }));
        } else {
          const [x, width] = span(x0, x1, 360, 1600, page_w), [y, height] = span(y0, y1, 220, 1200, page_h);
          await page.screenshot({ path: f.png, fullPage: true, clip: { x, y, width, height }, scale: "css" });
        }
        await page.evaluate(() => document.querySelectorAll("[data-design-check-mark]").forEach((d) => d.remove()));
      } else {
        await page.screenshot({ path: f.png, scale: "css" });
      }
      delete f.marks;
      delete f.end;
    }
  } finally {
    page.off("console", onConsole); page.off("pageerror", onError); page.off("requestfailed", onFailed); page.off("response", onResponse);
    await ctx.close();
  }
  return { failures, states, shows, widget, tiles };
}`;
