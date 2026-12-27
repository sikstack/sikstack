import path from "node:path";

import type { NextConfig } from "next";

/**
 * The design review frame (P121): a third Next project over web's own `src/` and `node_modules`, exported as static
 * files (`out/`) that the design host serves under `/_review/` on every build's own host (`server/design_serve.py`,
 * `KB_DESIGN_FRAME_DIR`), so the frame and the build's pages share one origin and the frame reads the framed page.
 * Its one page renders production's `ReviewFrame` (`src/sikstack/design/review-frame.tsx`) from what the host answers
 * (`/_review/api/build`) and its own address (`?page=&state=&width=`).
 *
 * `basePath` puts every asset under `/_review/_next/...`, where the host looks them up in the export. Build it with
 * `next build review` from `web/`, in a scratch copy of `web/` (never in a checkout whose dev server runs: the build
 * shares web's Turbopack root); the image builds it in its own node stage (`Dockerfile`, target `design`).
 */
const config: NextConfig = {
  output: "export",
  basePath: "/_review",
  trailingSlash: true,
  // `out/` is the export (gitignored, as `design/out/` is).
  distDir: "out",
  agentRules: false,
  images: { unoptimized: true },
  turbopack: { root: path.join(__dirname, "..") },
};

export default config;
