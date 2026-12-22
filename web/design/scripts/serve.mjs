#!/usr/bin/env node
// Serve the design build (`design/out/`) on loopback with a plain static file server, finding a file as the
// design host does (`server/design/pages.py`): the raw request target's query (from `?`) and fragment (from `#`)
// dropped, then percent-decoded once as UTF-8 (a malformed escape, bytes that are not UTF-8, a NUL or a decoded
// path over MAX_URL_PATH code points is no file, answered before any filesystem call); then the path as a file,
// then `<path>.html` (a non-empty path not ending in `/`), then `<path>/index.html`, each inside the build and a
// regular file; anything else the build's `404.html` with a 404 (plain text when it has none). `/brands/` is
// only `brands/index.html`. `serve-cases.json` beside this file pins both. No API, no rewrites, nothing written.
//
//   node design/scripts/serve.mjs [--port 3040] [--log]     (pnpm --dir web design:serve)
//
// `--port 0` takes a free port; the line it prints names the one it got.
import { createReadStream, realpathSync, statSync } from "node:fs";
import { createServer } from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

const OUT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "out");
const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".txt": "text/plain; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".ico": "image/x-icon",
  ".woff2": "font/woff2",
  ".woff": "font/woff",
};

const argv = process.argv.slice(2);
const portArg = argv.indexOf("--port");
let port = portArg >= 0 ? Number(argv[portArg + 1]) : Number(process.env.PORT || 3040);
const log = argv.includes("--log");

let ROOT;
try {
  statSync(path.join(OUT, "index.html"));
  ROOT = realpathSync(OUT);
} catch {
  console.error(`serve: no build in ${OUT}: run pnpm --dir web design:build first`);
  process.exit(1);
}

// A regular file inside the build, links followed, or null.
function file(rel) {
  try {
    const real = realpathSync(path.join(ROOT, rel));
    if (real === ROOT || !real.startsWith(ROOT + path.sep)) return null;
    return statSync(real).isFile() ? real : null;
  } catch {
    return null;
  }
}

// The longest decoded path that may name a file: the host's MAX_PATH_CHARS (the longest name a build holds,
// server/design/settings.py) plus "/index.html".
const MAX_URL_PATH = 1024 + "/index.html".length;
const UTF8 = new TextDecoder("utf-8", { fatal: true });

// The path a raw target names, as pages.decode reads it, or null.
function decode(target) {
  const raw = target.split("?", 1)[0].split("#", 1)[0];
  if (/%(?![0-9A-Fa-f]{2})/.test(raw)) return null;
  const bytes = [];
  for (let i = 0; i < raw.length; i += 1) {
    if (raw[i] === "%") {
      bytes.push(Number.parseInt(raw.slice(i + 1, i + 3), 16));
      i += 2;
    } else bytes.push(raw.charCodeAt(i));
  }
  try {
    return UTF8.decode(Uint8Array.from(bytes));
  } catch {
    return null;
  }
}

function resolve(urlPath) {
  if (urlPath === null || urlPath.includes("\0") || [...urlPath].length > MAX_URL_PATH) return null;
  const rel = urlPath.replace(/^\/+/, "");
  if (rel === "" || rel.endsWith("/")) return file(`${rel}index.html`);
  return file(rel) ?? file(`${rel}.html`) ?? file(`${rel}/index.html`);
}

const server = createServer((req, res) => {
  const urlPath = decode(req.url || "/");
  const found = req.method === "GET" || req.method === "HEAD" ? resolve(urlPath) : null;
  const target = found ?? resolve("/404.html");
  const status = found ? 200 : 404;
  if (log) console.log(`${status} ${req.method} ${req.url}`);
  if (!target) {
    res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" });
    return res.end(req.method === "HEAD" ? undefined : "Not found in this build.\n");
  }
  res.writeHead(status, {
    "Content-Type": TYPES[path.extname(target)] ?? "application/octet-stream",
    "Cache-Control": "no-store",
  });
  if (req.method === "HEAD") return res.end();
  createReadStream(target).pipe(res);
});

server.on("error", (e) => {
  if (e.code === "EADDRINUSE" && portArg < 0) {
    port += 1;
    server.listen(port, "127.0.0.1");
  } else {
    console.error(`serve: ${e.message}`);
    process.exit(1);
  }
});
server.listen(port, "127.0.0.1", () => {
  const { port: bound } = server.address();
  console.log(`design build: http://127.0.0.1:${bound}/ (serving ${path.relative(process.cwd(), OUT) || OUT})`);
});
