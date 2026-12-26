// The layout check over a whole small design build, in Chrome: its manifest, its TASTE.md and its state widgets, served
// by this script on loopback. The manifest lists pages and states out of their `order`, and the page that comes first
// answers last, so what is printed cannot follow the run that ended first:
//   /slow/     (order 1) FAIL overlap in its state `full` only, at both widths: one line; its first answer takes 1.5 s
//   /ops/a/    ok: a box 1000 px wide, which fails at 375, on a page TASTE.md rules at 1440 alone
//   /reload/   FAIL switch in both states: its widget loads the page again for each pick
//   /dead/     FAIL switch in both states: its widget lists the states and a pick does nothing
//   /push/     ok: its widget pushes each pick to the history, which the frame's switch turns into a replace
//   /mark/     ok: a hidden mark with no pill, which the frame loads again on purpose
//   /first/    FAIL state: it opens on the state its file lists first, and the first by number is the other one
// The check runs over it with --jobs 1 and with --jobs 3, which must print the same bytes, those lines in the pages'
// order; then with --widths 375, which wins over TASTE.md; then with a line in TASTE.md that does not parse, which
// is exit 2 naming it before a browser opens.
// Then, with a stand-in for each driver (no browser), over 16 pages: whatever one call answers, the check prints what
// came before it in the plan, once, then a driver error naming the page and width, exit 2, and closes all it opened.
// Needs node and playwright-cli.
//   node tests/check_build.mjs [<check.mjs>]   (default: the plugin's templates/design/check.mjs)
// Prints "build ok", or each problem and exits 1.
import { spawn } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const check = path.resolve(process.argv[2] ?? path.join(here, "..", "templates", "design", "check.mjs"));

// a page with the state widget: `pick` is what a press on a state's button does with its address (null: only a mark)
const widget = (states, pick, body = "") => `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>f</title><style>body{margin:0;padding:16px;font:16px/1.5 sans-serif} [data-design-states] button{height:44px}</style></head><body><main id="main"></main>
<div data-design-states ${pick === null ? "hidden" : ""}>${pick === null ? "" : `<button aria-expanded="false">States</button><span id="list" hidden>${states.map((s) => `<button data-design-state="${s}">${s}</button>`).join("")}</span>`}</div><script>
const root = document.querySelector("[data-design-states]"), pill = root.querySelector("button"), list = document.querySelector("#list");
const draw = () => { const s = new URLSearchParams(location.search).get("state") ?? "${states[0]}"; root.dataset.designCurrent = s; document.querySelector("#main").innerHTML = "<h1>State " + s + "</h1>" + (${body || "() => ''"})(s); };
draw();
if (pill) pill.onclick = () => { list.hidden = !list.hidden; pill.setAttribute("aria-expanded", String(!list.hidden)); };
for (const b of document.querySelectorAll("[data-design-state]")) b.onclick = () => { const to = "?state=" + b.dataset.designState; (${pick ?? "() => {}"})(to); draw(); };
</script></body></html>`;
const REPLACE = `(to) => history.replaceState(null, "", to)`;
const PAGES = {
  "/slow/": widget(["usual", "full"], REPLACE, `(s) => s === "full" ? '<p style="display:grid"><span style="grid-area:1/1">Documents created</span><b style="grid-area:1/1">Searches run</b></p>' : ""`),
  "/ops/a/": widget(["usual", "none"], REPLACE, `() => '<div style="width:1000px">A wide table</div>'`),
  "/reload/": widget(["usual", "none"], `(to) => { location.href = to; }`),
  "/dead/": widget(["usual", "none"], `() => {}`),
  "/push/": widget(["usual", "none"], `(to) => history.pushState(null, "", to)`),
  "/mark/": widget(["usual", "none"], null),
  "/first/": widget(["none", "usual"], REPLACE),
};
const state = (key, order) => ({ key, label: key, order });
const listed = (entry, order, second = "none") => ({ name: entry, entry, order, states: [state(second, 2), state("usual", 1)] });
const MANIFEST = { pages: [listed("/first/", 70), listed("/mark/", 6), listed("/push/", 5), listed("/dead/", 4), listed("/reload/", 3), listed("/ops/a/", 2), listed("/slow/", 1, "full")] };
const TASTE = `# TASTE: a sample\n\n## Widths\n\n- every page: 1440, 375 — ruled for this test\n- /ops/*: 1440 — ruled for this test, over\n  two lines\n\n## Never\n\n- a line that is no width\n`;
const FRAME = "the review frame cannot switch to this state in place: ";
const WIDE = "widths by TASTE.md: /ops/a/ at 1440; every other page at 1440, 375";
const WANT = [
  WIDE,
  `FAIL overlap /slow/ w=1440 state=full :: text span "Documents created" overlaps text b "Searches run" by <n>px -> slow-w1440-full-overlap-1.png`,
  "  the same at w=375 state=full",
  "FAIL state /first/ w=1440 :: shows none, not usual; not measured -> first-w1440-default-state.png",
  "  the same at w=375",
  `FAIL switch /reload/ w=1440 state=none :: ${FRAME}the page loads again -> reload-w1440-none-switch.png`,
  "  the same at w=1440 state=usual",
  `FAIL switch /dead/ w=1440 state=none :: ${FRAME}picked in the widget, it does not arrive (the address must say ?state=<key>, and the widget's data-design-current name it) -> dead-w1440-none-switch.png`,
  "  the same at w=1440 state=usual",
];

let slowed = false;
const server = createServer((req, res) => {
  const name = new URL(req.url, "http://x").pathname;
  const answer = () => { res.writeHead(name in PAGES ? 200 : 404, { "content-type": "text/html; charset=utf-8" }); res.end(PAGES[name] ?? ""); };
  if (name === "/slow/" && !slowed) { slowed = true; setTimeout(answer, 1500); } else answer();
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}`;
const work = realpathSync(mkdtempSync(path.join(tmpdir(), "check-build-"))), out = path.join(work, "crops");
mkdirSync(path.join(work, "out"));
const manifest = path.join(work, "out", "manifest.json"), taste = path.join(work, "TASTE.md");
writeFileSync(manifest, JSON.stringify(MANIFEST));
writeFileSync(taste, TASTE);
const run = (...args) => new Promise((resolve) => {
  slowed = false;
  const p = spawn(process.execPath, [check, "--base", base, "--manifest", manifest, "--no-webkit", "--out", out, ...args], { cwd: work, stdio: ["ignore", "pipe", "pipe"] });
  let text = "";
  p.stdout.on("data", (d) => (text += d)); p.stderr.on("data", (d) => (text += d));
  p.on("close", (rc) => resolve({ rc, text }));
});
const plain = (text) => text.trim().split("\n").map((l) => l.replace(/-> .*\//, "-> ").replace(/by \d+x\d+px/, "by <n>px"));

// The stand-ins: a playwright-cli on PATH and a playwright-core in a SIKSTACK_WEBKIT_HOME, both answering by one table. A
// run fails `page` on every page; the call of the engine named that holds /p10/, the second of its call, answers badly.
const BAD = {
  good: [0, "all"],
  "[]": [9, "[]"], "{}": [9, "({})"], null: [9, "null"], "a string": [9, "'text'"], "a longer list": [9, "[...all, all[0]]"],
  "a shorter list": [10, "all.slice(0, at)"], "a list holding null": [10, "all.map((r, k) => (k === at ? null : r))"],
  "an empty error": [10, "[...all.slice(0, at), { error: '' }]"], "neither error nor failures": [10, "all.map((r, k) => (k === at ? {} : r))"],
  "a null failure": [10, "all.map((r, k) => (k === at ? { failures: [null] } : r))"],
};
const ANSWER = `const { appendFileSync } = require("node:fs");
exports.log = (line) => appendFileSync(process.env.STUB_LOG, line + "\\n");
exports.answer = (source, engine) => {
  const steps = JSON.parse(/for \\(const C of (\\[.*\\])\\) \\{/.exec(source)[1]), at = steps.findIndex((C) => C.url.endsWith("/p10/"));
  const all = steps.map(() => ({ failures: [{ kind: "page", detail: "planted", png: "x.png" }], states: [], widget: false }));
  return JSON.stringify(engine === process.env.STUB_ENGINE && at >= 0 ? new Function("all", "at", "return " + process.env.STUB_BAD)(all, at) : all);
};`;
const CLI = `#!/usr/bin/env node
const { log, answer } = require("../answer.cjs"), [name, ...a] = process.argv.slice(2);
if (a[0] === "open" || a[0] === "close") log(a[0] + " " + name);
else console.log(answer(require("node:fs").readFileSync(a.find((x) => x.startsWith("--filename=")).slice(11), "utf8"), "chromium"));`;
const CORE = `const { log, answer } = require("../../../answer.cjs");
exports.devices = { "iPhone 13 Mini": {} };
exports.webkit = { executablePath: () => __filename, launch: async () => {
  log("open webkit");
  globalThis.eval = (source) => async () => answer(source, "webkit"); // how the check runs a script on this browser's page
  return { newContext: async () => ({ newPage: async () => ({}) }), version: () => "0", close: async () => log("close webkit") };
} };`;
const standIns = (root) => {
  const core = path.join(root, "wk", "node_modules", "playwright-core");
  for (const d of [path.join(root, "bin"), core]) mkdirSync(d, { recursive: true });
  writeFileSync(path.join(root, "answer.cjs"), ANSWER);
  writeFileSync(path.join(root, "bin", "playwright-cli"), CLI);
  chmodSync(path.join(root, "bin", "playwright-cli"), 0o755);
  writeFileSync(path.join(core, "package.json"), JSON.stringify({ name: "playwright-core", version: "1.49.1", main: "index.js" }));
  writeFileSync(path.join(core, "index.js"), CORE);
  const pages = Array.from({ length: 16 }, (_, i) => ({ name: `p${i + 1}`, entry: `/p${i + 1}/`, order: i + 1 }));
  writeFileSync(path.join(root, "listed.json"), JSON.stringify({ pages: pages.map((p) => ({ ...p, states: [] })) }));
  writeFileSync(path.join(root, "unlisted.json"), JSON.stringify({ pages }));
  writeFileSync(path.join(root, "null.json"), "null");
};
let runs = 0;
const answered = (root, engine, bad, jobs, list = "listed") => new Promise((resolve) => {
  const dir = path.join(root, `run-${++runs}`), tmp = path.join(dir, "tmp"), log = path.join(dir, "log");
  mkdirSync(tmp, { recursive: true });
  writeFileSync(log, "");
  const p = spawn(process.execPath, [check, "--base", "http://127.0.0.1:9", "--manifest", path.join(root, `${list}.json`), "--out", path.join(dir, "crops"), "--jobs", String(jobs), ...(engine === "webkit" ? ["--widths", "375"] : ["--widths", "1440"])],
    { cwd: dir, stdio: ["ignore", "pipe", "pipe"], env: { ...process.env, PATH: `${path.join(root, "bin")}${path.delimiter}${process.env.PATH}`, TMPDIR: tmp, SIKSTACK_WEBKIT_HOME: path.join(root, "wk"), STUB_LOG: log, STUB_ENGINE: engine, STUB_BAD: bad } });
  let out = "", err = "";
  p.stdout.on("data", (d) => (out += d)); p.stderr.on("data", (d) => (err += d));
  p.on("close", (rc) => {
    const said = readFileSync(log, "utf8").split("\n").filter(Boolean), of = (verb) => said.filter((l) => l.startsWith(`${verb} `)).map((l) => l.slice(verb.length + 1)).sort().join();
    resolve({ rc, out: out.trim(), err, open: of("open"), closed: of("close"), left: readdirSync(tmp) });
  });
});
const answers = async (root) => {
  standIns(root);
  const wrong = [];
  const one = async (label, engine, bad, jobs, named, list) => {
    const r = await answered(root, engine, bad, jobs, list), at = engine === "webkit" ? "w=375 webkit" : "w=1440";
    // Chrome's runs come first in the plan, then WebKit's, which fail the same: a line more under each page's
    const want = Array.from({ length: list ? 0 : 16 }, (_, i) => i + 1).flatMap((n) => {
      const before = !named || n < named;
      if (engine === "webkit") return [`FAIL page /p${n}/ w=375 :: planted -> x.png`, ...(before ? ["  the same at w=375 webkit"] : [])];
      return before ? [`FAIL page /p${n}/ w=1440 :: planted -> x.png`] : [];
    }).join("\n");
    const error = named ? r.rc === 2 && r.err.startsWith(`driver error: http://127.0.0.1:9/p${named}/ ${at} :: the page script answered no result`) : r.rc === 1 && !r.err;
    if (!error || r.out !== want || r.open.split(",").length !== jobs + (engine === "webkit" ? 1 : 0) || r.closed !== r.open || r.left.length)
      wrong.push(`${engine}, --jobs ${jobs}, an answer of ${label} (rc ${r.rc}; opened ${r.open}, closed ${r.closed}, left ${r.left}): ${r.err.trim().slice(0, 300)}\nprinted:\n${r.out}`);
  };
  for (const engine of ["chromium", "webkit"]) for (const jobs of [1, 3])
    await Promise.all(Object.entries(BAD).map(([label, [named, bad]]) => one(label, engine, bad, jobs, named)));
  await one("no states where they are asked for", "chromium", "all.map((r, k) => (k === at ? { failures: [], widget: true } : r))", 1, 10, "unlisted");
  const broken = await answered(root, "chromium", "all", 1, "null");
  if (broken.rc !== 2 || !broken.err.startsWith("driver error: ")) wrong.push(`a check that breaks (rc ${broken.rc}): ${broken.err.trim()}`);
  return wrong;
};

const problems = [];
try {
  problems.push(...(await answers(path.join(work, "stand-ins"))));
  const one = await run("--jobs", "1"), three = await run("--jobs", "3");
  if (one.rc !== 1 || plain(one.text).join("\n") !== WANT.join("\n")) problems.push(`--jobs 1 (rc ${one.rc}) printed:\n${one.text.trim()}\nwanted:\n${WANT.join("\n")}`);
  if (three.rc !== one.rc || three.text !== one.text) problems.push(`--jobs 3 (rc ${three.rc}) does not print what --jobs 1 does:\n${three.text.trim()}`);
  const wins = await run("--widths", "375");
  if (wins.text.includes("widths by") || !wins.text.includes("FAIL overflow /ops/a/ w=375")) problems.push(`--widths 375 does not win over TASTE.md: ${wins.text.trim()}`);
  writeFileSync(taste, TASTE.replace("- /ops/*: 1440", "- /ops/*: desktop"));
  const bad = await run();
  if (bad.rc !== 2 || !/^layout check: TASTE\.md:6: not a width rule .*: - \/ops\/\*: desktop/.test(bad.text)) problems.push(`a width line that does not parse (rc ${bad.rc}): ${bad.text.trim()}`);
} finally {
  server.closeAllConnections();
  server.close();
  rmSync(work, { recursive: true, force: true });
}
for (const p of problems) console.log(p);
if (!problems.length) console.log("build ok");
process.exit(problems.length ? 1 : 0);
