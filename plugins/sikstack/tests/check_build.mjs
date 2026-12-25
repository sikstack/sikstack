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
// Needs node and playwright-cli.
//   node tests/check_build.mjs [<check.mjs>]   (default: the plugin's templates/design/check.mjs)
// Prints "build ok", or each problem and exits 1.
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs";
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

const problems = [];
try {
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
