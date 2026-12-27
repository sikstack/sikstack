#!/usr/bin/env node
// The layout check: drives playwright-cli over a design build's pages and reports ONLY failures, each with a
// cropped screenshot. A clean build prints one `ok` line. It ships only here, in the plugin; run it as
// node "${CLAUDE_PLUGIN_ROOT}/templates/design/check.mjs", or copy it and check-run.mjs (its in-page program, which
// it imports) into a product's design folder. It is not a
// product's production-exclusion check (platform's `pnpm --dir web design:check` proves production holds none of
// the design; it measures no page).
//
// Widths: the operator's ruling, in the design folder's TASTE.md (the one beside the build: <folder>/TASTE.md for
// <folder>/out/manifest.json, or --taste <file>), under `## Widths`, a list:
//   - every page: 1440, 768, 375 — <where this was ruled>    the default
//   - /ops/*: 1440 — <where this was ruled>                  a page's, by its entry
// A pattern starts with `/`; in it `*` matches any run of characters; of the patterns that match a page, the last one
// wins. Words after " — " are the source, which may go on over indented lines right below. Any other line there, a code
// fence too, is exit 2, naming it. A section inside a code fence is an example; a fence never closed is exit 2 too.
// No section: 1440, 768, 375. --widths wins over all.
// Desktop 1440 has a 900 px window, tablet 768 one of 1024 and phone 375 one of 812, the iPhone 13 mini: a page that
// fits it fits every phone. A phone width (under 600) runs twice: in Chrome through playwright-cli, and in WebKit
// 18.2 with the iPhone 13 Mini profile (every iOS browser is WebKit; this old one is pinned because it shows a class
// of grid bug newer WebKit builds do not: an auto-fit grid that is its own size container lays out 0 px columns).
// The WebKit driver is playwright-core 1.49.1 and its WebKit build, installed on first use into one folder outside
// any repo: the user's cache (~/Library/Caches/sikstack/playwright-core-1.49.1 on a Mac, ~/.cache/sikstack/... else),
// or SIKSTACK_WEBKIT_HOME, which moves all of it. The browser goes to its browsers/ (PLAYWRIGHT_BROWSERS_PATH, for the
// install and the launch), never to Playwright's shared cache. Once: a download of about 63 MiB (and npm's few MB),
// about 250 MB on disk. When it cannot be installed or launched the check stops with a driver error; it never skips
// WebKit silently. --no-webkit skips it on purpose, and the ok line says so.
//
// What fails, at every width, on every page and every state the page lists:
//   page       the page itself answers 400 or more (a page served as the build's 404.html); that run is not measured
//   console    a console error or an uncaught page error
//   request    a failed request, or a response of 400 or more
//   overflow   the page scrolls sideways; the crop is the element that sticks out. On WebKit, also a page laid
//              out wider than the phone (no <meta name="viewport">)
//   clipped    an element's own text cut off by overflow hidden or clip (an ellipsis or a line clamp is fine)
//   overlap    two controls that overlap, or a control another element covers; or two runs of text of different
//              elements drawn on one spot (two labels on top of each other)
//   target     a control under 24 x 24 px with less than 24 px of room around it (WCAG 2.5.8; inline text links
//              in a sentence are exempt)
//   state      the page does not show the state its run names (below); that run is not measured
//   switch     the review frame cannot switch the page to a listed state in place (once a state, at the page's first
//              width, in Chrome): the page loads again, or the state does not arrive. The frame picks the state in the
//              page's own widget (check-run.mjs, switchHere); one with no pill (a mark) is loaded again on purpose
// A control or a run of text is measured where it shows: cut by every scroll or clip box around it, so a row
// scrolled out of a capped table is neither overlapping nor a target. A run of text is its own line boxes, so text in
// a 0 x 0 wrapper counts, and a disabled control's label is text. What is not painted is not measured: under an
// opacity: 0 ancestor (a skip link hidden until focused), visibility: hidden, display: none, or clipped away. What
// no one can reach is not measured either (its controls, its text, and as a target's neighbour): under an [inert]
// ancestor, and, while a showModal() dialog is open, everything outside it (the browser makes that inert); the
// controls inside the open dialog are measured in full. An aria-modal box that is not a modal dialog skips nothing.
// The page is measured at rest. An overlap is let pass only when the layer on top is laid over the page on purpose
// and what it covers can be moved off it, for text and controls alike:
//   - an opened layer (a dialog or popover open, an aria-modal box, or the out-of-flow popup of an
//     aria-expanded="true" trigger: the one its aria-controls names, else the box right after it or a menu, listbox
//     or dialog beside it) and the full-window backdrop that goes with it: the reader closes it, with all it draws
//     (a sheet's sticky head, stuck once the sheet scrolls, is the sheet's, never a bar of the page). A box lifted by
//     z-index over its own background is the page unless it is opened, and so is a scrim beside nothing opened.
//   - a fixed box (a header, a foot bar), or a sticky one stuck off its place at rest: fine only where some scroll
//     position shows what it covers whole, in the window and clear of it. A header over the page's first line, a foot
//     bar over its last at the end of the scroll (measured there too), a stray scrim over the whole window: FAIL.
//   - a sticky box in its place at rest is the page; what passes under it once stuck is not measured.
// Each crop outlines what failed (both elements of an overlap, red then blue) and keeps context around it: 48 px each
// side, at least 360 x 220, clamped to the page (to the window scrolled to the end, for what was found there).
// The design-only state widget ([data-design-states]) is never measured.
//
// Pages: the build's out/manifest.json (each pages[].entry; --all-entries adds pages[].entries and presetItems),
// else the URLs given. States: a page's manifest `states` (keys, or {key}), else the keys its state widget lists
// ([data-design-state]); each opens as ?state=<key>. The default run is the page with no state; it must show the
// first listed state. Pages and states go by their `order` (a whole number from 1); a list where one has none keeps
// its place in the file.
//
// Every run (one page, at one width, in one state) opens in a fresh browser context: empty localStorage,
// sessionStorage, cookies and cache, so no run sees what an earlier one stored, and several run at once (--jobs),
// each job in a Chrome of its own (on WebKit they share one browser). What is printed goes by the plan, never by which run ended first: the same lines
// for any --jobs. A page with a state widget must show
// the state its run names: the widget's data-design-current, else the pressed state in its list.
//
// --shots <dir> also saves what a person sees, for the design critic to open: every measured run's page in
// viewport-height tiles from the top (at most 12 a run), <page>-w<width>-<state>-t<n>.png. Without it, none.
//
// Needs playwright-cli (npm install -g @playwright/cli@0.1.25), npm for the WebKit driver's first install, and a
// server already serving the build.
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { availableParallelism, constants, homedir, tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { RUN_PAGE, RUN_SWITCH } from "./check-run.mjs";

/** The widths a design is measured at when none are ruled or named: desktop, tablet, phone (the iPhone 13 mini). */
export const DEFAULT_WIDTHS = [1440, 768, 375];
/** A width under this is a phone: it also runs on WebKit. */
export const PHONE_MAX = 600;
/** The window's height at a width: a phone 812 (the iPhone 13 mini), a tablet 1024, a desktop 900. */
export const viewportHeight = (w) => (w < PHONE_MAX ? 812 : w <= 1024 ? 1024 : 900);
/** The phone engine: WebKit 18.2 (build 2104) from playwright-core 1.49.1, with its iPhone 13 Mini profile. */
export const WEBKIT = { core: "1.49.1", name: "WebKit 18.2", device: "iPhone 13 Mini" };

/** How many runs go at once when --jobs does not say: a core each and one left over, at most 6. Timed on two pages of
 * a build: 4 CPUs took 150 s with one job, 94 with two, 69 with three, 55 with four. Past 6 a 12-core Mac still gains
 * about a quarter with 10, at the cost of the rest of the machine: --jobs 10 asks for it. */
export const defaultJobs = (cores = availableParallelism()) => Math.max(1, Math.min(6, cores - 1));
/** The most runs one playwright-cli call takes: a call costs 0.7 s of its own (its start, and a settle wait), so several
 * share one; the session's idle clock starts with a call, so one must end well inside IDLE_TIMEOUT_MS. */
const CALL_STEPS = 12;
/** How long a state may take to arrive when switched in place. The frame waits 1 s and then loads the page again; the
 * check asks whether it arrives at all, on a machine that is busy measuring. */
const SWITCH_MS = 3000;

/** How long the session lives with no command: a check killed by SIGKILL (no handler runs) leaves a browser that
 * ends itself after this, well above the longest step (a run's loads time out at 30 s each). */
export const IDLE_TIMEOUT_MS = 10 * 60 * 1000;
/** The signals the driver ends cleanly on: the scratch folder removed, the session closed, the `also` steps run,
 * then exit 128 + the signal's number. */
export const END_SIGNALS = ["SIGTERM", "SIGINT", "SIGHUP"];

export const USAGE = `usage: node check.mjs --base <url> [--manifest <out/manifest.json>] [--all-entries] [--taste <TASTE.md>] [--widths <w,w,w>] [--jobs <n>] [--no-webkit] [--out <dir>] [--shots <dir>] [<url-or-path> ...]
  --base         the server the build is served on, e.g. http://127.0.0.1:3042 (paths are joined to it)
  --manifest     the build's manifest; its pages are checked (default: none, the URLs given)
  --all-entries  also check each page's other entries (pages[].entries, presetItems)
  --taste        the taste file whose "## Widths" section rules the widths (default: with --manifest, the TASTE.md
                 of the design folder the build sits in, <folder>/out/manifest.json; URLs alone: none)
  --widths       comma-separated widths, whole numbers, for every page, over what TASTE.md rules (default:
                 TASTE.md's, else 1440,768,375: desktop, tablet, phone)
  --jobs         runs at once, each job in its own Chrome (default here: ${defaultJobs()}, one less than the cores, at most 6); it changes
                 the time, never what is printed
  --no-webkit    do not run the phone widths (under 600) a second time on ${WEBKIT.name} (default: run them; the
                 driver, playwright-core ${WEBKIT.core} and its browser, installs on first use into one folder in
                 the user's cache, or SIKSTACK_WEBKIT_HOME: a download of about 63 MiB, about 250 MB on disk)
  --out          the folder for the cropped screenshots (default: ./design-check)
  --shots        also save every measured run as viewport-height tiles in this folder (default: none)
Each run opens in a fresh browser context (empty storage); a page with a state widget must show the state its run names.
exit 0: nothing failed, one ok line
exit 1: layout failures, one FAIL line each (page, console, request, overflow, clipped, overlap, target, state,
        switch: the review frame cannot switch to the state without loading the page again)
exit 2: a usage error, or a driver error (no server, a playwright-cli failure, WebKit not installed or not
        launching, the check's page script failing or answering no result), printed as "driver error: ...";
        nothing after it is checked. A line under TASTE.md's "## Widths" that does not parse, or a code fence in
        that file never closed, is a usage error naming it
SIGTERM, SIGINT or SIGHUP: its browser sessions, WebKit and scratch folder are closed, then exit 128 + the signal's
        number (143, 130, 129); during the first run's WebKit install, only when that install ends (exit 2 if it
        failed); after a SIGKILL each session ends itself when idle for ${IDLE_TIMEOUT_MS / 60000} minutes`;

/** A manifest list in its `order` (a whole number from 1 on every item); one where any item has none keeps its place. */
const ordered = (list) => (list.every((x) => x && Number.isInteger(x.order) && x.order > 0) ? [...list].sort((a, b) => a.order - b.order) : list);

/** The pages to check, from a build manifest: each page's entry (and, with allEntries, its other entries),
 * with its listed state keys, or null when the manifest lists none (the state widget is read instead). */
export function pagesFromManifest(manifest, allEntries = false) {
  const pages = [];
  for (const p of ordered(manifest.pages ?? [])) {
    const urls = [p.entry, ...(allEntries ? [...(p.entries ?? []), ...(p.presetItems ?? [])] : [])].filter(Boolean);
    const states = Array.isArray(p.states) ? ordered(p.states).map((s) => (typeof s === "string" ? s : s && s.key)).filter(Boolean) : null;
    for (const u of [...new Set(urls)]) pages.push({ name: p.name ?? u, url: u, states });
  }
  return pages;
}

/** Widths as they are written, "1440, 768, 375": whole numbers from 1 with commas between; null when any part is not. */
export const widthList = (text) => (/^\s*[1-9]\d*(?:\s*,\s*[1-9]\d*)*\s*$/.test(text ?? "") ? text.split(",").map(Number) : null);

/** The widths a TASTE.md rules, from its `## Widths` section: { every: widths or null, pages: [{ pattern, widths }] }.
 * A line there that does not parse throws, naming it (`name` is the file as the message says it). */
export function ruledWidths(text, name = "TASTE.md") {
  const rules = { every: null, pages: [] };
  const lines = text.replace(/<!--[^]*?-->/g, (c) => c.replace(/[^\n]/g, "")).split(/\r?\n/);
  let fence = 0; // the line an open code fence starts on
  let inside = false, sourced = false; // sourced: the line above gave a source, so an indented one goes on with it
  const stop = (n, why) => { throw new Error(`${name}:${n}: ${why}: ${lines[n - 1].trim()}`); };
  lines.forEach((line, i) => {
    const bad = (why) => stop(i + 1, why);
    if (!inside && /^\s*(?:```|~~~)/.test(line)) fence = fence ? 0 : i + 1;
    if (fence) return;
    const heading = /^(#{1,6})\s+(.*?)\s*#*$/.exec(line);
    if (heading && /^widths?$/i.test(heading[2]) && line.trimEnd() !== "## Widths") bad('the section that rules the widths is written "## Widths"');
    if (heading && (heading[1].length < 3 || !inside)) { inside = line.trimEnd() === "## Widths"; sourced = false; return; }
    if (!line.trim()) sourced = false;
    // what starts as an item, an address or a fence, or holds a colon and a width, is never words of the source
    if (!inside || !line.trim() || (sourced && /^\s+(?!every page|[-*+|/`~]|\d+[.)]\s|.*: *\d{3})\S/.test(line))) return;
    const m = /^- (`?)(every page|\/[^`\s]*)\1: *([1-9]\d*(?: *, *[1-9]\d*)*)( +—.*)?$/.exec(line.trimEnd());
    if (!m) bad('not a width rule ("- every page: 1440, 768, 375" or "- /ops/*: 1440", then " — " and its source)');
    const widths = [...new Set(m[3].split(",").map(Number))];
    sourced = !!m[4];
    if (m[2] === "every page") rules.every = widths;
    else rules.pages.push({ pattern: m[2], widths });
  });
  if (fence) stop(fence, "a code fence that is never closed hides what follows it");
  return rules;
}

/** A page's address in the build: what a width rule matches, and what the review frame knows it by. */
const entryOf = (url) => (/^https?:/.test(url) ? new URL(url).pathname : url);
const matches = (pattern, entry) => new RegExp(`^${pattern.split("*").map((t) => t.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join("[^]*")}$`).test(entry);

/** Gives each page its `widths` by the rules; answers the default, and one line on what the rules changed (null: every
 * page at 1440, 768, 375). canvas.mjs shoots by the same ruling. */
export function applyWidths(pages, rules, name = "TASTE.md") {
  const every = rules.every ?? DEFAULT_WIDTHS;
  const others = new Map();
  for (const p of pages) {
    p.widths = rules.pages.filter((r) => matches(r.pattern, entryOf(p.url))).at(-1)?.widths ?? every;
    const at = p.widths.join(", ");
    if (at !== every.join(", ")) others.set(at, [...(others.get(at) ?? []), p.url]);
  }
  const said = [...others].map(([at, urls]) => `${urls.join(", ")} at ${at}`);
  if (said.length || every.join() !== DEFAULT_WIDTHS.join()) said.push(`${said.length ? "every other" : "every"} page at ${every.join(", ")}`);
  for (const r of rules.pages) if (!pages.some((p) => matches(r.pattern, entryOf(p.url)))) said.push(`no page here matches ${r.pattern}`);
  return { every, line: said.length ? `widths by ${name}: ${said.join("; ")}` : null };
}

/** The taste file of the design folder a build's manifest sits in (<folder>/out/manifest.json), read for its widths:
 * { rules, name }, or null when there is no such file. */
export function tasteOf(manifestPath, tastePath = null) {
  const file = tastePath ?? path.join(path.dirname(path.resolve(manifestPath)), "..", "TASTE.md");
  if (tastePath === null && !existsSync(file)) return null;
  const rel = path.relative(process.cwd(), file), name = rel.startsWith("..") ? file : rel;
  return { rules: ruledWidths(readFileSync(file, "utf8"), name), name };
}

/** A page's state run's address: ?state=<key> joined to the page, the default (null) the page itself. */
export function stateUrl(url, base, state) {
  const u = new URL(url, base);
  if (state !== null) u.searchParams.set("state", state);
  return u.href;
}

/** The run plan: every page (its states known: a list, empty when it has no widget) at each of its widths (its own when
 * a rule gave it some, else `widths`), the default first (the page with no state, which must show the first listed
 * state), then each other state, in Chrome. With { switches: true }, one step a page then walks its states by the
 * review frame's switch, at its first width. With { webkit: true }, the page runs at each phone width (under 600)
 * follow, on WebKit. Every step opens in a fresh browser context, so nothing one run stores reaches the next, and any
 * of them may run at once. Pure: no browser, no file. */
export function plan(pages, widths, base, { webkit = false, switches = false } = {}) {
  const steps = [];
  const walk = (keep, engine) => {
    for (const p of pages) {
      const states = p.states ?? [];
      for (const width of (p.widths ?? widths).filter(keep)) {
        steps.push({ page: p.url, name: p.name, url: stateUrl(p.url, base, null), width, engine, state: null, expect: states[0] ?? null });
        for (const s of states.slice(1)) steps.push({ page: p.url, name: p.name, url: stateUrl(p.url, base, s), width, engine, state: s, expect: s });
      }
    }
  };
  walk(() => true, "chromium");
  // from the default page to the second state, on to the last, then back to the first: each once, each a real switch.
  // An address with a query is no page of the frame's (an option, its ?direction= given by hand).
  if (switches) for (const p of pages) {
    const states = p.states ?? [];
    if (states.length < 2 || p.url.includes("?")) continue;
    steps.push({ page: p.url, name: p.name, url: stateUrl(p.url, base, null), width: (p.widths ?? widths)[0], engine: "chromium", state: null, expect: null, switches: [...states.slice(1), states[0]] });
  }
  if (webkit) walk((w) => w < PHONE_MAX, "webkit");
  return steps;
}

/** The browser context's options for a run: its width and window height; on WebKit, the iPhone 13 Mini profile
 * (user agent, scale, touch, a mobile viewport) at that width. `devices` is playwright-core's table. */
export function contextOptions(width, engine, devices = null) {
  const viewport = { width, height: viewportHeight(width) };
  if (engine !== "webkit") return { viewport };
  const { defaultBrowserType, ...device } = devices[WEBKIT.device];
  return { ...device, viewport, screen: viewport };
}

/** The discovery run for a page the manifest lists no states for: its state widget's keys, read at one width. */
export function discoverStep(p, width, base) {
  return { page: p.url, name: p.name, url: stateUrl(p.url, base, null), width, engine: "chromium", state: null, expect: null, discover: true };
}

export class DriverError extends Error {}

/** The page-side state reading, shared with canvas.mjs: defines `readState(page, C)`, which returns
 * { states, shows, widget }: the keys the state widget lists (read when C.discover or no mark), the state on screen
 * (the widget's data-design-current, else the pressed state), and whether the page has a widget. */
export const READ_STATE = String.raw`const readState = async (page, C) => {
    let states = [], shows = null;
    // The state on screen: the widget's mark, given a moment to settle on the state the run names.
    const pill = page.locator("[data-design-states] > button[aria-expanded]");
    const widget = (await page.locator("[data-design-states]").count()) > 0;
    if (widget && C.expect !== null)
      await page.waitForFunction((k) => { const v = document.querySelector("[data-design-states]").getAttribute("data-design-current"); return v === null || v === k; }, C.expect, { timeout: 3000 }).catch(() => {});
    if (widget) shows = await page.locator("[data-design-states]").first().getAttribute("data-design-current");
    if (widget && (C.discover || shows === null) && (await pill.count())) {
      await pill.first().click();
      const listed = await page.locator("[data-design-state]").evaluateAll((els) => els.map((e) => [e.getAttribute("data-design-state"), e.getAttribute("aria-pressed")]));
      states = listed.map((s) => s[0]);
      if (shows === null) shows = (listed.find((s) => s[1] === "true") || [null])[0];
      await page.keyboard.press("Escape");
      await page.waitForTimeout(100);
    }
    return { states, shows, widget };
  };`;

/** The playwright-cli driver, shared with canvas.mjs: `count` named sessions (<session>, <session>-2, ...), run-code from
 * a file in `scratch`. Every call is async (a child process, never spawnSync), so a signal is handled at once, mid-run.
 *   open()              opens each session on about:blank with --idle-timeout (IDLE_TIMEOUT_MS), all at once; returns
 *                       cli's answer, a failed one when any failed
 *   runCode(src, at, i) runs one page-side script in the i-th session (the first by default) and returns its parsed JSON
 *                       answer; a failure is a DriverError
 *   also(fn)            one more step for the end (the WebKit browser's close)
 *   end()               the normal end: the scratch folder removed, the sessions closed and the `also` steps run, all at
 *                       once, the signal handlers taken off. On SIGTERM, SIGINT or SIGHUP the same runs, then the process
 *                       exits; from the signal on, no call starts or answers, so nothing opens behind the close. */
export function makeDriver(session, scratch, count = 1) {
  const names = Array.from({ length: count }, (_, i) => (i ? `${session}-${i + 1}` : session));
  const calls = new Set(), extras = [], never = new Promise(() => {});
  let signalled = false, ended = null;
  const on = (name, ...a) => signalled ? never : new Promise((resolve) => {
    let stdout = "", stderr = "";
    const p = spawn("playwright-cli", [`-s=${name}`, ...a], { cwd: scratch, stdio: ["ignore", "pipe", "pipe"], env: cliEnv() });
    calls.add(p);
    p.stdout.setEncoding("utf8").on("data", (d) => (stdout += d));
    p.stderr.setEncoding("utf8").on("data", (d) => (stderr += d));
    const answer = (r) => { calls.delete(p); if (!signalled) resolve(r); };
    p.on("error", (error) => answer({ status: null, stdout, stderr, error }));
    p.on("close", (status) => answer({ status, stdout, stderr }));
  });
  const cli = (...a) => on(session, ...a);
  const firstLines = (r) => `${r.error ? r.error.message : ""} ${r.stdout ?? ""} ${r.stderr ?? ""}`.trim().split("\n").slice(0, 3).join(" ");
  const open = async () => {
    const answers = await Promise.all(names.map((name) => on(name, "open", "about:blank", `--idle-timeout=${IDLE_TIMEOUT_MS}`)));
    return answers.find((r) => r.status !== 0) ?? answers[0];
  };
  const runCode = async (source, at, i = 0) => {
    if (signalled) return never;
    const file = path.join(scratch, `run-${i + 1}.js`);
    writeFileSync(file, source);
    const r = await on(names[i], "--raw", "run-code", `--filename=${file}`);
    if (r.status !== 0) throw new DriverError(`${at} :: ${firstLines(r)}`);
    try {
      let v = JSON.parse(r.stdout.trim());
      if (typeof v === "string") v = JSON.parse(v);
      return v;
    } catch {
      throw new DriverError(`${at} :: the page script answered no result: ${firstLines(r)}`);
    }
  };
  const handlers = END_SIGNALS.map((sig) => [sig, () => onSignal(sig)]);
  const within = (ms, step) => Promise.race([step.catch(() => {}), new Promise((r) => setTimeout(r, ms).unref())]);
  // closing a session never opened (or already gone) only answers an error, harmless, so it always runs
  const close = (name) => new Promise((r) => {
    const p = spawn("playwright-cli", [`-s=${name}`, "close"], { cwd: tmpdir(), stdio: "ignore", timeout: 20000, env: cliEnv() });
    p.on("error", r).on("close", r);
  });
  const cleanup = () => {
    rmSync(scratch, { recursive: true, force: true });
    return Promise.all([...names.map((name) => within(21000, close(name))), ...extras.map((fn) => within(5000, Promise.resolve().then(fn)))]);
  };
  const end = () => ended ??= cleanup().then(() => { for (const [sig, h] of handlers) process.off(sig, h); });
  function onSignal(sig) {
    if (ended) return;
    signalled = true;
    // the calls in flight (a run-code each) stop first, so no close is queued behind one
    for (const p of calls) p.kill("SIGTERM");
    ended = cleanup().then(() => process.exit(128 + (constants.signals[sig] ?? 15)));
  }
  for (const [sig, h] of handlers) process.on(sig, h);
  return { cli, open, firstLines, runCode, also: (fn) => extras.push(fn), end };
}

/** Where the WebKit driver lives: SIKSTACK_WEBKIT_HOME, else a folder in the user's cache (never in a repo). */
export function webkitHome(env = process.env) {
  if (env.SIKSTACK_WEBKIT_HOME) return path.resolve(env.SIKSTACK_WEBKIT_HOME);
  const cache = env.XDG_CACHE_HOME || (process.platform === "darwin" ? path.join(homedir(), "Library", "Caches") : path.join(homedir(), ".cache"));
  return path.join(cache, "sikstack", `playwright-core-${WEBKIT.core}`);
}

const coreAt = (home) => path.join(home, "node_modules", "playwright-core");
/** Where the WebKit browser lives: a store inside the driver's home, so one folder holds both and
 * SIKSTACK_WEBKIT_HOME moves both (never Playwright's shared ms-playwright cache). */
export const browsersAt = (home) => path.join(home, "browsers");
// playwright-core reads PLAYWRIGHT_BROWSERS_PATH once, when it loads, for both its install and its launch: set it first
const useStore = (home) => (process.env.PLAYWRIGHT_BROWSERS_PATH = browsersAt(home));
const STARTED_BROWSERS_PATH = process.env.PLAYWRIGHT_BROWSERS_PATH;
/** playwright-cli's environment: this process's, with the PLAYWRIGHT_BROWSERS_PATH it started with (none: unset),
 * never the WebKit store useStore points this process at. A playwright-cli that drives a browser Playwright installs
 * (PLAYWRIGHT_MCP_BROWSER=chromium: Chrome for Testing, as on a Linux CI) looks for it there, not in the store. */
export function cliEnv(env = process.env) {
  const out = { ...env };
  if (STARTED_BROWSERS_PATH === undefined) delete out.PLAYWRIGHT_BROWSERS_PATH;
  else out.PLAYWRIGHT_BROWSERS_PATH = STARTED_BROWSERS_PATH;
  return out;
}
const coreVersion = (home) => {
  try {
    return JSON.parse(readFileSync(path.join(coreAt(home), "package.json"), "utf8")).version;
  } catch {
    return null;
  }
};

/** Whether the WebKit driver is ready without installing anything: the pinned playwright-core in its home and its
 * WebKit build in the home's store. (The smoke runs its WebKit fixture only then.) It points this process's
 * PLAYWRIGHT_BROWSERS_PATH at that store. */
export function webkitReady(env = process.env) {
  const home = webkitHome(env);
  if (coreVersion(home) !== WEBKIT.core) return false;
  useStore(home);
  try {
    return existsSync(createRequire(path.join(home, "package.json"))(coreAt(home)).webkit.executablePath());
  } catch {
    return false;
  }
}

/** The WebKit driver: playwright-core 1.49.1's WebKit 18.2 in this process, installed on first use. Its runCode runs
 * the same page-side script the playwright-cli driver runs, handed a page of its own browser. Every failure to
 * install, launch or run is a DriverError: never a silent skip. log(line) reports an install. With { ownSignals: true } the caller closes it on a signal (makeDriver's
 * `also`); else playwright-core does, and exits, which would cut that caller's own closing short. */
export async function makeWebkitDriver(log = (l) => console.error(l), { ownSignals = false } = {}) {
  const home = webkitHome();
  const store = useStore(home);
  const sh = (cmd, args) => spawnSync(cmd, args, { encoding: "utf8", maxBuffer: 64 << 20, env: { ...process.env, PLAYWRIGHT_BROWSERS_PATH: store } });
  const tail = (r) => `${r.error ? r.error.message : ""} ${r.stderr ?? ""} ${r.stdout ?? ""}`.trim().split("\n").slice(-3).join(" ");
  const by_hand = `install it by hand (npm install --prefix ${home} playwright-core@${WEBKIT.core}, then PLAYWRIGHT_BROWSERS_PATH=${store} node ${coreAt(home)}/cli.js install webkit), or run with --no-webkit`;
  if (coreVersion(home) !== WEBKIT.core) {
    log(`layout check: installing ${WEBKIT.name}'s driver, playwright-core ${WEBKIT.core}, into ${home} (once)`);
    const staging = `${home}.part-${process.pid}`;
    try {
      mkdirSync(path.dirname(home), { recursive: true });
    } catch (e) {
      throw new DriverError(`${WEBKIT.name}: cannot make ${path.dirname(home)}: ${e.message}; ${by_hand}`);
    }
    rmSync(staging, { recursive: true, force: true });
    const r = sh("npm", ["install", "--prefix", staging, "--no-audit", "--no-fund", "--loglevel=error", `playwright-core@${WEBKIT.core}`]);
    if (r.status !== 0 || coreVersion(staging) !== WEBKIT.core) {
      rmSync(staging, { recursive: true, force: true });
      throw new DriverError(`${WEBKIT.name}: npm could not install playwright-core ${WEBKIT.core}: ${tail(r)}; ${by_hand}`);
    }
    rmSync(home, { recursive: true, force: true });
    renameSync(staging, home);
  }
  let pc;
  try {
    pc = createRequire(path.join(home, "package.json"))(coreAt(home));
  } catch (e) {
    throw new DriverError(`${WEBKIT.name}: cannot load playwright-core from ${home}: ${e.message}; ${by_hand}`);
  }
  if (!existsSync(pc.webkit.executablePath())) {
    log(`layout check: installing ${WEBKIT.name} (playwright's WebKit build for playwright-core ${WEBKIT.core}) into ${store} (a download of about 63 MiB, about 240 MB on disk, once)`);
    const r = sh(process.execPath, [path.join(coreAt(home), "cli.js"), "install", "webkit"]);
    if (r.status !== 0) throw new DriverError(`${WEBKIT.name}: the browser install failed: ${tail(r)}; ${by_hand}`);
  }
  let browser;
  try {
    const theirs = !ownSignals;
    browser = await pc.webkit.launch({ handleSIGINT: theirs, handleSIGTERM: theirs, handleSIGHUP: theirs });
  } catch (e) {
    throw new DriverError(`${WEBKIT.name} does not launch here: ${String(e.message).split("\n").slice(0, 3).join(" ")}; run with --no-webkit to skip it`);
  }
  const session = await (await browser.newContext()).newPage();
  const runCode = async (source, at) => {
    let v;
    try {
      // the same `async sessionPage => {...}` text playwright-cli's run-code takes, called on this browser's page
      v = await (0, eval)(`(${source})`)(session);
    } catch (e) {
      throw new DriverError(`${at} :: ${String(e && e.message || e).split("\n").slice(0, 3).join(" ")}`);
    }
    try {
      return JSON.parse(v);
    } catch {
      throw new DriverError(`${at} :: the page script answered no result`);
    }
  };
  return { runCode, devices: pc.devices, version: browser.version(), close: () => browser.close().catch(() => {}) };
}

// One call's page-side script (check-run.mjs's programs): these steps, one after another. It answers one result a step;
// a step that throws answers { error } and is the last.
const RUN = RUN_PAGE.replace("__READ_STATE__", () => READ_STATE);
const script = (cfgs) => `async sessionPage => {
  const page = ${RUN};
  const switches = ${RUN_SWITCH};
  const out = [];
  for (const C of ${JSON.stringify(cfgs)}) {
    try { out.push(await (C.switches ? switches : page)(sessionPage, C)); }
    catch (e) { out.push({ error: String(e && e.message || e) }); break; }
  }
  return JSON.stringify(out);
}`;

/** Whether a step's answer is a result the check can read: the one place that says what a driver must answer. */
const isResult = (r, step) => !!r && r.error === undefined
  && Array.isArray(r.failures) && r.failures.every((f) => typeof f?.kind === "string" && typeof f.detail === "string")
  && (!step.discover || (Array.isArray(r.states) && r.states.every((s) => typeof s === "string")));

const slug = (s) => s.replace(/^https?:\/\/[^/]+/, "").replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(-60) || "root";

async function main(argv) {
  const args = argv.slice(0);
  if (args.includes("--help") || args.includes("-h")) {
    console.log(USAGE);
    return 0;
  }
  const opt = (name, fallback = null) => {
    const i = args.indexOf(name);
    if (i < 0) return fallback;
    const v = args[i + 1];
    args.splice(i, 2);
    return v;
  };
  const flag = (name) => {
    const i = args.indexOf(name);
    if (i >= 0) args.splice(i, 1);
    return i >= 0;
  };
  const usage = (msg) => {
    console.error(`layout check: ${msg}`);
    return 2;
  };
  const base = opt("--base");
  const manifestPath = opt("--manifest");
  const out = path.resolve(opt("--out", "design-check"));
  const widthsArg = opt("--widths"), tasteArg = opt("--taste");
  let widths = widthsArg === null ? DEFAULT_WIDTHS : widthList(widthsArg);
  const jobs = Number(opt("--jobs", defaultJobs()));
  const allEntries = flag("--all-entries");
  const noWebkit = flag("--no-webkit");
  const shotsArg = opt("--shots");
  const shots = shotsArg ? path.resolve(shotsArg) : null;
  if (!base) return usage(`--base is required\n${USAGE}`);
  if (!/^https?:\/\//.test(base)) return usage(`--base must be an http(s) server (playwright-cli blocks file:); serve the folder first`);
  if (args.some((a) => a.startsWith("--"))) return usage(`unknown option ${args.find((a) => a.startsWith("--"))}\n${USAGE}`);
  if (!widths) return usage(`--widths takes comma-separated widths, whole numbers, e.g. ${DEFAULT_WIDTHS.join(",")}`);
  if (tasteArg !== null && !tasteArg) return usage("--taste takes the taste file");
  if (!Number.isInteger(jobs) || jobs < 1) return usage("--jobs takes a whole number from 1");

  let pages = [];
  if (manifestPath) {
    let m;
    try {
      m = JSON.parse(readFileSync(manifestPath, "utf8"));
    } catch (e) {
      return usage(`cannot read the manifest ${manifestPath}: ${e.message}`);
    }
    pages = pagesFromManifest(m, allEntries);
  }
  for (const u of args) pages.push({ name: u, url: u, states: null });
  if (!pages.length) return usage("no pages: give --manifest or one or more URLs");

  let widthsLine = null;
  if (widthsArg === null && (manifestPath || tasteArg)) {
    try {
      const taste = tasteOf(manifestPath, tasteArg);
      if (taste) ({ every: widths, line: widthsLine } = applyWidths(pages, taste.rules, taste.name));
    } catch (e) {
      return usage(e.message);
    }
  }

  const phones = [...new Set(pages.flatMap((p) => p.widths ?? widths))].filter((w) => w < PHONE_MAX);
  const webkit = phones.length > 0 && !noWebkit;
  const session = `design-check-${process.pid}`;
  const scratch = mkdtempSync(path.join(tmpdir(), `${session}-`));
  mkdirSync(out, { recursive: true });
  if (shots) mkdirSync(shots, { recursive: true });
  const driverCli = makeDriver(session, scratch, jobs);
  const { firstLines, runCode } = driverCli;
  let wk = null;
  const cfgOf = (step) => {
    const engine = step.engine === "webkit" ? "-webkit" : "";
    const name = `${slug(step.page)}-w${step.width}${engine}-${step.discover ? "discover" : step.state === null ? "default" : slug(step.state)}`;
    const cfg = { url: step.url, ctx: contextOptions(step.width, step.engine, engine ? wk.devices : null) };
    if (step.switches) return { ...cfg, entry: entryOf(step.page), limit: SWITCH_MS, switches: step.switches.map((key) => ({ key, url: stateUrl(step.page, base, key), png: path.join(out, `${slug(step.page)}-w${step.width}-${slug(key)}-switch.png`) })) };
    return { ...cfg, width: step.width, engine: step.engine, expect: step.expect, discover: !!step.discover, shot: path.join(out, name), tiles: shots && !step.discover ? path.join(shots, name) : null };
  };
  // The steps, `jobs` at once: each job takes the next few not yet taken, fewer near the end so the jobs end together.
  // After a step that failed to run, no job takes more. The results are taken in the plan's order, up to the first
  // such step: what one run at a time would have printed.
  const each = async (steps, take) => {
    const at = (s) => `${s.url} w=${s.width}${s.engine === "webkit" ? " webkit" : ""}${s.state ? ` state=${s.state}` : ""}`;
    const results = [];
    let next = 0, stop = false;
    const job = async (engine, end, i) => {
      while (!stop && next < end) {
        const from = next, call = steps.slice(from, from + Math.min(CALL_STEPS, Math.ceil((end - from) / (2 * jobs))));
        next += call.length;
        let got, failed = null;
        try { got = await (engine === "webkit" ? wk.runCode : runCode)(script(call.map(cfgOf)), at(call[0]), i); }
        catch (e) { if (!(e instanceof DriverError)) throw e; failed = e; }
        const answers = Array.isArray(got) && got.length <= call.length ? got : [];
        for (const [k, step] of call.entries()) {
          const r = answers[k];
          if (isResult(r, step)) { results[from + k] = { r }; continue; }
          const why = r?.error && typeof r.error === "string" ? r.error.split("\n").slice(0, 3).join(" ") : `the page script answered no result for this run: ${String(JSON.stringify(r ?? got)).slice(0, 200)}`;
          results[from + k] = { failed: failed ?? new DriverError(`${at(step)} :: ${why}`) };
          stop = true;
          break;
        }
      }
    };
    for (const engine of ["chromium", "webkit"]) {
      const end = next + steps.slice(next).filter((s) => s.engine === engine).length;
      await Promise.all(Array.from({ length: jobs }, (_, i) => job(engine, end, i)));
    }
    steps.every((step, i) => { if (results[i].failed) throw results[i].failed; take(step, results[i].r); return true; });
  };

  let failures = 0, stateCount = 0, driver = null, tileCount = 0;
  // The same failure on the same page in several states, widths or engines is one line: the first crop, then where else.
  const seen = new Map();
  const report = (page, where, f) => {
    failures += 1;
    const key = `${f.kind}|${page}|${f.detail.replace(/\d+px of \d+/, "")}`;
    if (seen.has(key)) return seen.get(key).where.push(where);
    seen.set(key, { line: `FAIL ${f.kind} ${page} ${where} :: ${f.detail} -> ${f.png}`, where: [where] });
  };
  try {
    // WebKit first: a driver that cannot be installed or launched stops the check before anything is measured
    if (webkit) {
      wk = await makeWebkitDriver(undefined, { ownSignals: true });
      driverCli.also(wk.close);
    }
    const opened = await driverCli.open();
    if (opened.status !== 0) throw new DriverError(`playwright-cli open failed: ${firstLines(opened)}`);
    const unlisted = pages.filter((p) => p.states === null);
    const found = [];
    await each(unlisted.map((p) => discoverStep(p, (p.widths ?? widths)[0], base)), (_, r) => found.push(r.widget ? r.states : []));
    unlisted.forEach((p, i) => (p.states = found[i]));
    for (const p of pages) stateCount += Math.max(0, p.states.length - 1);
    await each(plan(pages, widths, base, { webkit, switches: true }), (step, r) => {
      tileCount += r.tiles ?? 0;
      for (const f of r.failures) {
        const state = f.state ?? step.state;
        report(step.page, `w=${step.width}${step.engine === "webkit" ? " webkit" : ""}${state === null ? "" : ` state=${state}`}`, f);
      }
    });
  } catch (e) {
    if (!(e instanceof DriverError)) throw e;
    driver = e;
  } finally {
    // the sessions, WebKit and the scratch folder (a signal mid-run does the same, then exits 128 + its number)
    await driverCli.end();
  }
  if (widthsLine) console.log(widthsLine);
  for (const { line, where } of seen.values()) {
    console.log(line);
    if (where.length > 1) console.log(`  the same at ${where.slice(1).join("; ")}`);
  }
  if (shots) console.log(`shots: ${tileCount} tile(s) in ${shots}`);
  if (driver) {
    console.error(`driver error: ${driver.message}`);
    console.error("layout check: stopped at the driver error; nothing after it was checked (exit 2)");
    return 2;
  }
  if (failures) return 1;
  const engines = !phones.length ? "" : webkit ? ` (${phones.join(" and ")} also on ${WEBKIT.name}, ${WEBKIT.device})` : ` (WebKit skipped: --no-webkit)`;
  console.log(`ok: ${pages.length} page(s), ${stateCount} state(s) beyond the defaults, at ${widths.join(" and ")} px${engines}, each run from empty storage: no failure`);
  return 0;
}

// Run only as the entry script (`node check.mjs ...`); an import (the plan test) runs nothing.
const entry = () => {
  if (typeof import.meta.main === "boolean") return import.meta.main;
  if (!process.argv[1] || process.execArgv.some((a) => a === "-e" || a === "--eval" || a === "-p" || a === "--print")) return false;
  try {
    return realpathSync(path.resolve(process.argv[1])) === realpathSync(fileURLToPath(import.meta.url));
  } catch {
    return false;
  }
};
// Exit 1 says layout failures: a check that breaks is exit 2 (node's own for an uncaught error is 1).
if (entry()) process.exitCode = await main(process.argv.slice(2)).catch((e) => { console.error(`driver error: ${e?.stack ?? e}`); return 2; });
