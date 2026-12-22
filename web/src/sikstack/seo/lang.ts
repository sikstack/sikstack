/**
 * P97-x6 (decision D2): the landing in two languages, English at `/` and Korean at `/ko`, and the document's
 * language for a path. Every page is English (`<html lang="en">`) but the Korean landing.
 */
export const LANDING_PATHS = { en: "/", ko: "/ko" } as const;

export type DocumentLang = keyof typeof LANDING_PATHS;

/** The `<html lang>` of the page at `pathname`: `ko` on the Korean landing alone. */
export function documentLang(pathname: string | null): DocumentLang {
  return pathname?.replace(/\/+$/, "") === LANDING_PATHS.ko ? "ko" : "en";
}
