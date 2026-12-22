// A killed layout check leaves nothing: check.mjs (SIGTERM, then SIGINT) and canvas.mjs (SIGTERM) are started over
// a page this script serves on loopback that never answers, and each is signalled mid-run, while its first
// playwright-cli run-code waits on that page. Each must, within a few seconds (30 s on a loaded machine): exit 128 + the signal's number, leave
// no `design-check-<pid>` (or `design-canvas-<pid>`) session in `playwright-cli list`, and leave no scratch folder
// (the one its run-code's --filename sits in).
// Needs node, ps and playwright-cli (the smoke skips it without playwright-cli).
//   node tests/check_kill.mjs [<templates/design folder>]   (default: the plugin's templates/design)
// Prints "kill ok", or each problem and exits 1.
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const design = path.resolve(process.argv[2] ?? path.join(here, "..", "templates", "design"));
// the page never answers: the run-code waiting on it (its load times out at 30 s) is in flight when the signal comes
const server = createServer(() => {});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}`;
const work = mkdtempSync(path.join(tmpdir(), "check-kill-"));
writeFileSync(path.join(work, "manifest.json"), JSON.stringify({ pages: [{ name: "slow", entry: "/slow/", states: [] }] }));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// the run-code a process has in flight: its scratch folder (where --filename sits), else null
const runCodeOf = (pid) => {
  const ps = spawnSync("ps", ["-eo", "ppid=,args="], { encoding: "utf8" }).stdout ?? "";
  for (const l of ps.split("\n")) {
    const m = l.trim().match(/^(\d+)\s+(.*)$/);
    if (m && Number(m[1]) === pid && / run-code /.test(m[2])) { const f = m[2].match(/--filename=(\S+)/); if (f) return path.dirname(f[1]); }
  }
  return null;
};
const listed = (name) => new RegExp(`^- ${name}:`, "m").test(spawnSync("playwright-cli", ["list"], { encoding: "utf8" }).stdout ?? "");

const problems = [];
const kill = async (label, script, args, prefix, signal, code) => {
  const p = spawn(process.execPath, [path.join(design, script), ...args], { stdio: ["ignore", "pipe", "pipe"] });
  let out = "";
  p.stdout.on("data", (d) => (out += d)); p.stderr.on("data", (d) => (out += d));
  const exited = new Promise((r) => p.on("close", (rc, sig) => r(rc ?? sig)));
  const name = `${prefix}-${p.pid}`;
  let scratch = null;
  for (let i = 0; i < 100 && !scratch && p.exitCode === null; i++) { await sleep(200); scratch = runCodeOf(p.pid); }
  if (!scratch) { p.kill("SIGKILL"); problems.push(`${label}: no run-code in flight -- ${out.trim().split("\n").slice(0, 3).join(" ")}`); return; }
  await sleep(1000);
  p.kill(signal);
  // a few seconds alone; the bound is wide for a loaded machine (the smoke runs a dozen units at once)
  const rc = await Promise.race([exited, sleep(30000).then(() => "still running after 30 s")]);
  if (rc !== code) {
    p.kill("SIGKILL");
    problems.push(`${label}: wanted exit ${code} within 30 s of ${signal}, got ${rc} -- ${out.trim().split("\n").slice(0, 3).join(" ")}`);
  }
  if (listed(name)) { problems.push(`${label}: ${name} is still in playwright-cli list after ${signal}`); spawnSync("playwright-cli", [`-s=${name}`, "close"], { stdio: "ignore" }); }
  if (existsSync(scratch)) { problems.push(`${label}: its scratch folder ${scratch} is left after ${signal}`); rmSync(scratch, { recursive: true, force: true }); }
};

try {
  const check = ["--base", base, "--widths", "375", "--no-webkit", "--out", path.join(work, "out"), "/slow/"];
  await kill("check.mjs SIGTERM", "check.mjs", check, "design-check", "SIGTERM", 143);
  await kill("check.mjs SIGINT", "check.mjs", check, "design-check", "SIGINT", 130);
  await kill("canvas.mjs SIGTERM", "canvas.mjs", ["--base", base, "--manifest", path.join(work, "manifest.json"), "--widths", "375", "--out", path.join(work, "cv")], "design-canvas", "SIGTERM", 143);
} finally {
  server.closeAllConnections();
  server.close();
  rmSync(work, { recursive: true, force: true });
}
for (const p of problems) console.log(p);
if (!problems.length) console.log("kill ok");
process.exit(problems.length ? 1 : 0);
