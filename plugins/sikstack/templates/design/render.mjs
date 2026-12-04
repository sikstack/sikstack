#!/usr/bin/env node
// The diagram render's driver (`sikstack library render`): loads the render page the Library's
// POST /api/documents/layout/render answered (a self-contained HTML page: the reader's sheets and faces inline, one
// frame per diagram block per column width) into WebKit, and shoots each frame's drawing into <out>/<frame>.png.
// The WebKit is the layout check's (check.mjs): playwright-core 1.49.1 and its WebKit 18.2 build, installed on first
// use by the same installer into the same folder (the user's cache, or SIKSTACK_WEBKIT_HOME). No sign-in: the page
// comes from a file, and loads nothing.
//
//   node render.mjs --html <page.html> --frames <frames.json> --out <dir>
//
// frames.json: [{ "frame": "f2-612", "width": 612 }, ...]. Prints one JSON line: { engine, shots: [{ frame, file,
// width, height }], missing: [frame, ...] }. Exit 0 when every frame was shot, 1 when some frame was not on the page,
// 2 on a usage or driver error ("driver error: ..." on stderr).
import { mkdirSync, readFileSync, realpathSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { DriverError, makeWebkitDriver, WEBKIT } from "./check.mjs";

/** The page-side run: the page set from the HTML, the faces loaded, then each frame's drawing marked and shot. */
export function renderSource({ html, frames, out, viewport }) {
  const cfg = JSON.stringify({ html, frames, out, viewport });
  return `async page => {
    const C = ${cfg};
    await page.setViewportSize(C.viewport);
    await page.setContent(C.html, { waitUntil: "load" });
    await page.evaluate(() => document.fonts.ready.then(() => true));
    const shots = [], missing = [];
    for (const f of C.frames) {
      const box = await page.evaluate((id) => {
        const frame = document.querySelector('[data-frame="' + id + '"]');
        if (!frame) return null;
        // the drawing the column shows: the visible svg of a flow, state or sequence; the box of an HTML kind
        const svg = [...frame.querySelectorAll(".dg__svg")].find((el) => getComputedStyle(el).display !== "none");
        const el = svg || frame.querySelector(".dg__scroll");
        if (!el) return null;
        el.setAttribute("data-shoot", id);
        const r = el.getBoundingClientRect();
        return { width: r.width, height: r.height };
      }, f.frame);
      if (!box) { missing.push(f.frame); continue; }
      const file = C.out + "/" + f.frame + ".png";
      await page.locator('[data-shoot="' + f.frame + '"]').screenshot({ path: file });
      shots.push({ frame: f.frame, file, width: Math.round(box.width * 100) / 100, height: Math.round(box.height * 100) / 100 });
    }
    return JSON.stringify({ shots, missing });
  }`;
}

/** The viewport: wide enough for the widest frame (a drawing wider than its column is painted whole beside it). */
export function viewportFor(frames, drawnMax = 0) {
  const widest = Math.max(0, drawnMax, ...frames.map((f) => f.width));
  return { width: Math.max(800, Math.ceil(widest) + 96), height: 900 };
}

async function main(argv) {
  const opt = (name) => {
    const i = argv.indexOf(name);
    return i === -1 ? null : argv[i + 1] ?? null;
  };
  const htmlPath = opt("--html");
  const framesPath = opt("--frames");
  const out = opt("--out");
  if (!htmlPath || !framesPath || !out) {
    console.error("usage: node render.mjs --html <page.html> --frames <frames.json> --out <dir>");
    return 2;
  }
  const html = readFileSync(htmlPath, "utf8");
  const frames = JSON.parse(readFileSync(framesPath, "utf8"));
  const dir = path.resolve(out);
  mkdirSync(dir, { recursive: true });
  const drawnMax = Math.max(0, ...frames.map((f) => Number(f.drawn) || 0));
  let wk = null;
  try {
    wk = await makeWebkitDriver((line) => console.error(line.replace(/^layout check:/, "library render:")));
    const res = await wk.runCode(renderSource({ html, frames, out: dir, viewport: viewportFor(frames, drawnMax) }), "render");
    console.log(JSON.stringify({ engine: `${WEBKIT.name} (${wk.version})`, ...res }));
    return res.missing.length ? 1 : 0;
  } catch (e) {
    if (!(e instanceof DriverError)) throw e;
    console.error(`driver error: ${e.message}`);
    return 2;
  } finally {
    if (wk) await wk.close();
  }
}

const entry = () => {
  if (!process.argv[1]) return false;
  try {
    return realpathSync(path.resolve(process.argv[1])) === realpathSync(fileURLToPath(import.meta.url));
  } catch {
    return false;
  }
};
if (entry()) process.exitCode = await main(process.argv.slice(2));
