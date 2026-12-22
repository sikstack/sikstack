"use client";

import { usePathname } from "next/navigation";
import type { HTMLAttributes } from "react";

import { documentLang } from "./lang";

/**
 * The root layout's `<html>` (P97-x6, decision D2), its `lang` the page's (`documentLang`): `ko` on `/ko`, `en`
 * everywhere else.
 *
 * Why here and not a second root layout: the root layout is shared by every route group, and a layout reads no
 * pathname and does not re-render on a client navigation. A Client Component reads it with `usePathname` and does
 * re-render (the Next.js docs' `layout.js` page, "Caveats > Pathname",
 * <https://nextjs.org/docs/app/api-reference/file-conventions/layout>, read 2026-12-02 for next 16.3.8). So the
 * server's HTML already carries the right `lang`, and a client navigation between `/` and `/ko` changes it. A second
 * root layout (route groups) would have moved every route group under a new folder and made each crossing a full
 * page load; reading a request header in the root layout would have made every page dynamic.
 */
export function DocumentHtml({
  children,
  ...rest
}: Omit<HTMLAttributes<HTMLHtmlElement>, "lang">) {
  return (
    <html {...rest} lang={documentLang(usePathname())}>
      {children}
    </html>
  );
}
