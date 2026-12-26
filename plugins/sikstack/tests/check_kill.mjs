// A killed layout check leaves nothing. check.mjs, with three jobs over several pages (SIGTERM, then SIGINT), and
// canvas.mjs (SIGTERM) are started over pages this script serves on loopback that never answer, and each is signalled
// mid-run, once every job waits on a page; then check.mjs again at moments of its start (while its sessions open, and
// between), where a session half open is the one to miss. One signal to the one process: within 30 s (a few seconds on
// an idle machine) it must exit 128 + the signal's number, leave no `design-check-<pid>*` (or `design-canvas-<pid>*`)
// session in `playwright-cli list`, no process of theirs (the sessions' daemons and every process under them), and no
// scratch folder (`design-check-<pid>-*` in the temp folder).
// When the check's WebKit driver is already installed the check also has its WebKit open; nothing is installed here.
// Needs node, ps and playwright-cli (the smoke skips it without playwright-cli).
//   node tests/check_kill.mjs [<templates/design folder>]   (default: the plugin's templates/design)
// Prints "kill ok", or each problem and exits 1.
import { spawn, spawnSync } from "node:child_process";
import { mkdtempSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const design = path.resolve(process.argv[2] ?? path.join(here, "..", "templates", "design"));
const { webkitReady } = await import(pathToFileURL(path.join(design, "check.mjs")).href);
const browsersPath = process.env.PLAYWRIGHT_BROWSERS_PATH;
const noWebkit = webkitReady() ? [] : ["--no-webkit"];
// webkitReady points this process at the check's own store; the check starts with what this script started with
if (browsersPath === undefined) delete process.env.PLAYWRIGHT_BROWSERS_PATH;
else process.env.PLAYWRIGHT_BROWSERS_PATH = browsersPath;
// the pages never answer: a run waiting on one (its load times out at 30 s) is in flight when the signal comes
let waiting = new Set();
const server = createServer((req) => waiting.add(req.url));
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}`;
const work = mkdtempSync(path.join(tmpdir(), "check-kill-"));
writeFileSync(path.join(work, "manifest.json"), JSON.stringify({ pages: [1, 2, 3, 4].map((n) => ({ name: `slow ${n}`, entry: `/slow-${n}/`, states: ["a", "b"] })) }));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const table = () => (spawnSync("ps", ["-eo", "pid=,ppid=,args="], { encoding: "utf8", maxBuffer: 64 << 20 }).stdout ?? "").split("\n")
  .map((l) => /^\s*(\d+)\s+(\d+)\s+(.*)$/.exec(l)).filter(Boolean).map((m) => ({ pid: Number(m[1]), ppid: Number(m[2]), args: m[3] }));
// a run's processes: the sessions' daemons, which name them, what the check itself started, and all under those
const family = (pid, name) => {
  const all = table(), mine = new Map(all.filter((p) => p.ppid === pid || (p.pid !== pid && new RegExp(`(^|[ =])${name}(-\\d+)?( |$)`).test(p.args))).map((p) => [p.pid, p]));
  for (let n = -1; n !== mine.size;) { n = mine.size; for (const p of all) if (mine.has(p.ppid)) mine.set(p.pid, p); }
  return mine;
};
const listed = (name) => (spawnSync("playwright-cli", ["list"], { encoding: "utf8" }).stdout ?? "").match(new RegExp(`^- ${name}(-\\d+)?:`, "gm")) ?? [];

const problems = [];
// signalled once `jobs` pages wait, or, with `after`, that many ms after the start
const kill = async (label, script, args, prefix, signal, code, { jobs = 1, after = null } = {}) => {
  waiting = new Set();
  const p = spawn(process.execPath, [path.join(design, script), "--base", base, "--manifest", path.join(work, "manifest.json"), "--out", path.join(work, "out"), ...args], { stdio: ["ignore", "pipe", "pipe"] });
  let out = "";
  p.stdout.on("data", (d) => (out += d)); p.stderr.on("data", (d) => (out += d));
  const said = () => out.trim().split("\n").slice(0, 3).join(" ");
  const exited = new Promise((r) => p.on("close", (rc, sig) => r(rc ?? sig)));
  const name = `${prefix}-${p.pid}`;
  if (after !== null) await sleep(after);
  else {
    for (let i = 0; i < 300 && waiting.size < jobs && p.exitCode === null; i++) await sleep(200);
    if (waiting.size < jobs) problems.push(`${label}: ${waiting.size} page(s) in flight, not ${jobs} -- ${said()}`);
    if (listed(name).length !== jobs) problems.push(`${label}: ${listed(name).length} session(s) open, not ${jobs}`);
  }
  const before = family(p.pid, name);
  p.kill(signal);
  const rc = await Promise.race([exited, sleep(30000).then(() => "still running after 30 s")]);
  if (rc !== code) {
    p.kill("SIGKILL");
    problems.push(`${label}: wanted exit ${code} within 30 s of ${signal}, got ${rc} -- ${said()}`);
  }
  // a browser told to close is given a moment to be gone
  let left = [];
  for (let i = 0; i < 25; i++) {
    const now = new Map(table().map((q) => [q.pid, q.args]));
    left = [...new Map([...before, ...family(-1, name)]).values()].filter((q) => now.get(q.pid) === q.args);
    if (!left.length) break;
    await sleep(200);
  }
  if (left.length) { problems.push(`${label}: ${left.length} process(es) left after ${signal}: ${left[0].args.slice(0, 160)}`); for (const q of left) try { process.kill(q.pid, "SIGKILL"); } catch {} }
  for (const l of listed(name)) { problems.push(`${label}: ${l.slice(2, -1)} is still in playwright-cli list after ${signal}`); spawnSync("playwright-cli", [`-s=${l.slice(2, -1)}`, "close"], { stdio: "ignore" }); }
  const kept = readdirSync(tmpdir()).filter((f) => f.startsWith(`${name}-`));
  if (kept.length) { problems.push(`${label}: its scratch folder ${kept.join(", ")} is left after ${signal}`); for (const f of kept) rmSync(path.join(tmpdir(), f), { recursive: true, force: true }); }
};

try {
  const three = ["--widths", "375", "--jobs", "3", ...noWebkit];
  await kill("check.mjs SIGTERM", "check.mjs", three, "design-check", "SIGTERM", 143, { jobs: 3 });
  await kill("check.mjs SIGINT", "check.mjs", three, "design-check", "SIGINT", 130, { jobs: 3 });
  for (const after of (process.env.CHECK_KILL_AT ?? "400,900,1500").split(",").map(Number)) await kill(`check.mjs SIGTERM at ${after} ms`, "check.mjs", three, "design-check", "SIGTERM", 143, { after });
  await kill("canvas.mjs SIGTERM", "canvas.mjs", ["--widths", "375"], "design-canvas", "SIGTERM", 143);
} finally {
  server.closeAllConnections();
  server.close();
  rmSync(work, { recursive: true, force: true });
}
for (const p of problems) console.log(p);
if (!problems.length) console.log("kill ok");
process.exit(problems.length ? 1 : 0);
