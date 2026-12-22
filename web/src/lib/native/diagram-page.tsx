/**
 * The render page of `POST /api/documents/layout/render`: a self-contained HTML page of a posted
 * document's diagram blocks, each drawn by the reader's own code (`diagramParts`, the markup the Library's island
 * holds) inside the reader's root, one block per frame at each asked column width. `library render` loads it in
 * WebKit and shoots each frame's drawing. The sheets and the faces come in as text (the route reads them); nothing
 * on the page loads from anywhere, and it runs no script.
 */

import type { ReactNode } from "react";
import { toStaticMarkup } from "./static-markup";

import { diagramParts, kindOf } from "./diagram-kinds";
import { diagramBlocks } from "./diagram-measure";

/** The page's own rules: frames stacked, each its column wide; a drawing wider than its column is painted whole. */
const PAGE_CSS = `
/* the next/font variables the token stacks read: each must be set, or a stack that names it is invalid as a whole */
:root { --font-source: "Source Sans 3"; --font-jetbrains: "JetBrains Mono"; --font-pretendard: "Pretendard"; --font-fraunces: "Fraunces"; }
html, body { margin: 0; padding: 0; background: #fff; }
.lr-root { min-height: 0 !important; padding: 24px; }
.lr-frame { margin: 0 0 32px; }
.lr-frame .dg { margin: 0; }
.lr-frame .dg__scroll { overflow: visible; }
`;

export interface PageInputs {
  /** The posted body (a native chapter, with or without its header). */
  markdown: string;
  /** The column widths to draw each block at (px). */
  widths: readonly number[];
  /** The reader's sheets, in order (the tokens, then the reader's). */
  css: readonly string[];
  /** Faces to declare: a family name and its woff2 bytes, base64. */
  fonts: readonly { family: string; base64: string; weight: string }[];
}

/** The frame id `library render` looks a block up by: `<block id or dg-N>-<width>`. */
export const frameId = (id: string | null, i: number, width: number): string =>
  `${id ?? `dg-${i + 1}`}-${width}`;

export function renderPage({
  markdown,
  widths,
  css,
  fonts,
}: PageInputs): string {
  const blocks = diagramBlocks(markdown);
  const faces = fonts
    .map(
      (f) =>
        `@font-face { font-family: "${f.family}"; font-weight: ${f.weight}; font-style: normal; src: url(data:font/woff2;base64,${f.base64}) format("woff2"); }`,
    )
    .join("\n");
  const frames: ReactNode[] = [];
  blocks.forEach(({ block, id }, i) => {
    const kind = kindOf(block);
    for (const width of widths) {
      const { drawing } = diagramParts(block, kind, (s) => s, "", "dg__sr");
      frames.push(
        <section
          key={frameId(id, i, width)}
          className="lr-frame"
          data-frame={frameId(id, i, width)}
          data-kind={kind}
          style={{ width: `${width}px` }}
        >
          <div className="kb-ch">
            <div className={`dg dg--${kind}`} data-kind={kind}>
              <div className="dg__box">
                <div className="dg__scroll">{drawing}</div>
              </div>
            </div>
          </div>
        </section>,
      );
    }
  });
  // A route handler may not import react-dom/server (Next's server components layer): `static-markup.ts` writes it.
  const body = toStaticMarkup(
    <div className="rd-root rd-size-3 lr-root" data-md-color-scheme="default">
      {frames}
    </div>,
  );
  // The sheets are the app's own files, never an author string; `</` is broken so no sheet can close the element.
  const style = [faces, ...css, PAGE_CSS].join("\n").replace(/<\//g, "<\\/");
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Diagrams</title><style>${style}</style></head><body>${body}</body></html>`;
}
