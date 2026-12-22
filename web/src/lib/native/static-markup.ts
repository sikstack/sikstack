/**
 * React elements to static HTML, for a route handler. Next compiles an App Route handler in the server
 * components layer, which may not import `react-dom/server`; the diagram render page needs the drawings' markup as a
 * string, so this writes it. It covers what the drawings are made of (`diagram-kinds.tsx`, `diagram-draw.tsx`): host
 * elements with `className`, `style` (custom properties and plain ones), `viewBox`, `data-*`, `aria-*` and `lang`;
 * fragments; arrays; and function components without hooks, called with their props. Text and attribute values are
 * escaped as React escapes them. `tests/diagram-measure.test.ts` holds its output equal to `renderToStaticMarkup`'s
 * for every drawing of the fixture document. Anything else (a hook, a class component, raw HTML) throws.
 */

import { Fragment, type ReactNode } from "react";

const ESCAPES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#x27;",
};
const escape = (s: string): string => s.replace(/[&<>"']/g, (c) => ESCAPES[c]);

/** Plain style properties React writes without `px` when given a number (the ones a drawing could use). */
const UNITLESS = new Set([
  "opacity",
  "flex",
  "flexGrow",
  "flexShrink",
  "order",
  "zIndex",
  "lineHeight",
  "fontWeight",
  "fillOpacity",
  "strokeOpacity",
  "strokeWidth",
]);
const ATTR: Record<string, string> = { className: "class", htmlFor: "for" };
const VOID = new Set([
  "br",
  "hr",
  "img",
  "input",
  "meta",
  "link",
  "col",
  "wbr",
]);

function styleText(style: Record<string, unknown>): string {
  const parts: string[] = [];
  for (const [k, v] of Object.entries(style)) {
    if (v === null || v === undefined || typeof v === "boolean" || v === "")
      continue;
    const custom = k.startsWith("--");
    const name = custom ? k : k.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);
    const value =
      typeof v === "number" && !custom && v !== 0 && !UNITLESS.has(k)
        ? `${v}px`
        : String(v).trim();
    parts.push(`${name}:${value}`);
  }
  return parts.join(";");
}

interface El {
  $$typeof: symbol;
  type: unknown;
  props: Record<string, unknown>;
}
const isEl = (n: unknown): n is El =>
  typeof n === "object" &&
  n !== null &&
  "$$typeof" in n &&
  "type" in n &&
  "props" in n;

export function toStaticMarkup(node: ReactNode): string {
  if (node === null || node === undefined || typeof node === "boolean")
    return "";
  if (typeof node === "string") return escape(node);
  if (typeof node === "number" || typeof node === "bigint") return String(node);
  if (Array.isArray(node)) return node.map(toStaticMarkup).join("");
  if (!isEl(node)) throw new Error("static markup: an unknown node");
  const { type, props } = node;
  if (type === Fragment) return toStaticMarkup(props.children as ReactNode);
  if (typeof type === "function") {
    if (type.prototype && type.prototype.isReactComponent)
      throw new Error("static markup: a class component");
    return toStaticMarkup((type as (p: unknown) => ReactNode)(props));
  }
  if (typeof type !== "string")
    throw new Error("static markup: an element type it cannot write");
  if ("dangerouslySetInnerHTML" in props)
    throw new Error("static markup: raw HTML is never written");
  let attrs = "";
  for (const [k, v] of Object.entries(props)) {
    if (k === "children" || k === "key" || k === "ref") continue;
    if (v === null || v === undefined || typeof v === "function") continue;
    if (k === "style") {
      const s = styleText(v as Record<string, unknown>);
      if (s) attrs += ` style="${escape(s)}"`;
      continue;
    }
    const name = ATTR[k] ?? k;
    if (typeof v === "boolean") {
      if (name.startsWith("data-") || name.startsWith("aria-"))
        attrs += ` ${name}="${v}"`;
      else if (v) attrs += ` ${name}=""`;
      continue;
    }
    attrs += ` ${name}="${escape(String(v))}"`;
  }
  if (VOID.has(type)) return `<${type}${attrs}/>`;
  return `<${type}${attrs}>${toStaticMarkup(props.children as ReactNode)}</${type}>`;
}
