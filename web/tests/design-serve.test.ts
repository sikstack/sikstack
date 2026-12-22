import { type ChildProcess, spawn } from "node:child_process";
import {
  copyFileSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { request } from "node:http";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { afterAll, beforeAll, describe, expect, it } from "vitest";

// `design:serve` (`design/scripts/serve.mjs`) answers every row of the case table the design host answers
// (`design/scripts/serve-cases.json`; the host's side is `tests/test_design_pages.py` at the repo root): the
// raw target's query and fragment dropped and the rest decoded once, then the path as a file, then
// `<path>.html`, then `<path>/index.html`, else the build's `404.html` with a 404, and nothing outside the build. The script is copied beside a scratch `out/` (it serves `../out` from its own
// folder) and run on a free port; each row's raw target is sent as is (no client-side normalizing).

const SCRIPTS = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
  "design",
  "scripts",
);

type Row = { path: string; status: number; file?: string };
type Cases = {
  files: string[];
  outside: string[];
  symlinks: Record<string, string>;
  cases: Row[];
  without404: { body: string; cases: Row[] };
};
const CASES = JSON.parse(
  readFileSync(path.join(SCRIPTS, "serve-cases.json"), "utf8"),
) as Cases;

function build(dir: string, with404: boolean): void {
  for (const name of CASES.files) {
    if (name === "404.html" && !with404) continue;
    mkdirSync(path.dirname(path.join(dir, "out", name)), { recursive: true });
    writeFileSync(path.join(dir, "out", name), name);
  }
  for (const name of CASES.outside) {
    mkdirSync(path.dirname(path.join(dir, "outside", name)), {
      recursive: true,
    });
    writeFileSync(path.join(dir, "outside", name), `outside:${name}`);
  }
  for (const [name, target] of Object.entries(CASES.symlinks))
    symlinkSync(target, path.join(dir, "out", name));
  mkdirSync(path.join(dir, "scripts"));
  copyFileSync(
    path.join(SCRIPTS, "serve.mjs"),
    path.join(dir, "scripts", "serve.mjs"),
  );
}

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const probe = createServer();
    probe.once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const { port } = probe.address() as { port: number };
      probe.close(() => resolve(port));
    });
  });
}

async function start(
  dir: string,
): Promise<{ child: ChildProcess; port: number }> {
  const port = await freePort();
  const child = spawn(
    process.execPath,
    [path.join(dir, "scripts", "serve.mjs"), "--port", String(port)],
    {
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  await new Promise<void>((resolve, reject) => {
    child.stdout?.on("data", (chunk: Buffer) => {
      if (chunk.toString().includes("design build: http://")) resolve();
    });
    child.once("exit", (code) => reject(new Error(`serve.mjs exited ${code}`)));
  });
  return { child, port };
}

function get(
  port: number,
  target: string,
): Promise<{ status: number; body: string }> {
  return new Promise((resolve, reject) => {
    const req = request(
      { host: "127.0.0.1", port, path: target, method: "GET" },
      (res) => {
        const chunks: Buffer[] = [];
        res.on("data", (c: Buffer) => chunks.push(c));
        res.on("end", () =>
          resolve({
            status: res.statusCode ?? 0,
            body: Buffer.concat(chunks).toString(),
          }),
        );
      },
    );
    req.on("error", reject);
    req.end();
  });
}

const label = (row: Row) =>
  row.path.length < 60 ? row.path : `${row.path.slice(0, 40)}...`;

describe.each([
  { name: "a build with its 404.html", with404: true },
  { name: "a build without a 404.html", with404: false },
])("design:serve over $name", ({ with404 }) => {
  let dir = "";
  let server: { child: ChildProcess; port: number };

  beforeAll(async () => {
    dir = mkdtempSync(path.join(tmpdir(), "design-serve-"));
    build(dir, with404);
    server = await start(dir);
  });

  afterAll(() => {
    server?.child.kill();
    if (dir) rmSync(dir, { recursive: true, force: true });
  });

  const rows = with404 ? CASES.cases : CASES.without404.cases;
  it.each(rows.map((row) => [label(row), row] as const))(
    "%s",
    async (_label, row) => {
      const got = await get(server.port, row.path);
      expect(got.body).not.toMatch(/^outside:/);
      const body = row.file ?? (with404 ? "404.html" : CASES.without404.body);
      expect({ status: got.status, body: got.body }).toEqual({
        status: row.status,
        body,
      });
    },
  );
});
