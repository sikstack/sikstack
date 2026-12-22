import { readFile } from "node:fs/promises";
import path from "node:path";

import { renderPage } from "@/lib/native/diagram-page";

import { admit, CACHE_CONTROL, widthsOf, WIDTHS_RULE } from "../gate";

// `POST /api/documents/layout/render[?widths=612,358]`: a self-contained HTML page of a posted native
// document's diagram blocks, each in a frame of each asked column width, drawn by the reader's code under the
// reader's sheets and faces (`diagram-page.tsx`), for `library render` to shoot in WebKit. Admitted as
// `POST /api/documents/layout` is (`../gate.ts`). The sheets and faces are the app's own files, read here and put
// in the page.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function POST(req: Request): Promise<Response> {
  const widths = widthsOf(req.url);
  if (!widths)
    return Response.json(
      { detail: WIDTHS_RULE },
      { status: 400, headers: { "Cache-Control": CACHE_CONTROL } },
    );
  const admitted = await admit(req);
  if (!admitted.ok) return admitted.response;
  // One read per file, each path written out whole inside its own read, so the bundler sees exactly these four
  // files and ships them in the standalone server. A read whose path comes from a variable (a list mapped over,
  // a helper's argument) cannot be resolved at build time, and the build then traces the whole project
  // (sources, tests, the design folder) into the server instead.
  const [tokens, reader, sans, mono] = await Promise.all([
    readFile(path.join(process.cwd(), "src/app/kb-tokens.css"), "utf8"),
    readFile(path.join(process.cwd(), "src/app/reader.css"), "utf8"),
    readFile(path.join(process.cwd(), "public/fonts/SourceSans3.woff2")),
    readFile(path.join(process.cwd(), "public/fonts/JetBrainsMono.woff2")),
  ]);
  const css = [tokens, reader];
  const fonts = [
    {
      family: "Source Sans 3",
      weight: "200 900",
      base64: sans.toString("base64"),
    },
    {
      family: "JetBrains Mono",
      weight: "100 800",
      base64: mono.toString("base64"),
    },
  ];
  const html = renderPage({
    markdown: admitted.markdown,
    widths,
    css,
    fonts,
  });
  return new Response(html, {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": CACHE_CONTROL,
      "X-Content-Type-Options": "nosniff",
    },
  });
}
