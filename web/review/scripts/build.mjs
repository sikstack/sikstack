#!/usr/bin/env node
// Build the review frame's static export (`next build review`) in a scratch copy of `web/`, never in this checkout
// (its build shares web's Turbopack root with a running dev server), and put the export at `--out <dir>` (replaced).
//
//   node web/review/scripts/build.mjs --out <dir> [--keep]
//
// The design host serves `<dir>` under `/_review/` when `KB_DESIGN_FRAME_DIR` names it
// (`.claude/skills/sikstack-verify/run.sh up` does this). The image builds the export in its own node stage instead
// (`Dockerfile`, target `design`). `--keep` leaves the scratch copy and prints where.
import { spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, renameSync, rmSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const REVIEW = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const WEB = path.dirname(REVIEW);
const SKIP = new Set([
  "node_modules",
  ".next",
  "out",
  "tsconfig.tsbuildinfo",
  "design",
  "tests",
  path.join("review", ".next"),
  path.join("review", "out"),
]);

const argv = process.argv.slice(2);
const at = argv.indexOf("--out");
const keep = argv.includes("--keep");
const die = (line) => {
  console.error(`review:build: ${line}`);
  process.exit(1);
};
if (at < 0 || !argv[at + 1]) die("usage: build.mjs --out <dir> [--keep]");
const out = path.resolve(argv[at + 1]);

const scratch = mkdtempSync(path.join(os.tmpdir(), "review-build-"));
const copy = path.join(scratch, "web");
cpSync(WEB, copy, {
  recursive: true,
  filter: (src) => {
    const rel = path.relative(WEB, src);
    return !SKIP.has(rel) && !/^\.env/.test(path.basename(rel));
  },
});
// node_modules: an APFS clone where it can (no space, a second), else a plain copy. Turbopack refuses a node_modules
// symlink that leaves the project.
const cloned = spawnSync("cp", ["-cR", path.join(WEB, "node_modules"), path.join(copy, "node_modules")]);
if (cloned.status !== 0)
  cpSync(path.join(WEB, "node_modules"), path.join(copy, "node_modules"), { recursive: true, verbatimSymlinks: true });

const built = spawnSync(path.join(copy, "node_modules", ".bin", "next"), ["build", "review"], {
  cwd: copy,
  stdio: "inherit",
  env: { ...process.env, NEXT_TELEMETRY_DISABLED: "1" },
});
const export_ = path.join(copy, "review", "out");
if (built.status !== 0 || !existsSync(path.join(export_, "index.html"))) {
  if (!keep) rmSync(scratch, { recursive: true, force: true });
  die("next build review failed");
}
rmSync(out, { recursive: true, force: true });
mkdirSync(path.dirname(out), { recursive: true });
try {
  renameSync(export_, out);
} catch {
  cpSync(export_, out, { recursive: true });
}
if (keep) console.log(`review:build: kept ${scratch}`);
else rmSync(scratch, { recursive: true, force: true });
console.log(`review:build: the frame's export is at ${out}`);
