import type { MetadataRoute } from "next";
import { connection } from "next/server";

import { SITE } from "@/content";
import { LEGAL_LINKS } from "@/content/legal";
import { getPublicSitemap } from "@/lib/knowledge/sitemap";
import { LANDING_PATHS } from "@/sikstack/seo/lang";
import { absoluteUrl, sitemapEntries } from "@/sikstack/seo/urls";

// P14.S2 — the sitemap of the public surface: the landing at `/`. The authenticated app (/dashboard, …)
// and the `(auth)` gate are private / noindex, so they are deliberately absent.
//
// P87 — plus every Public document, book and chapter of every org, and each org's public library that
// holds one, read from the anonymous `GET /app/sitemap` (`@/lib/knowledge/sitemap`), which lists only
// Public items (never a Link, Members or no-row one). Each URL is the one that page's canonical tag
// names (`@/sikstack/seo/urls`).
//
// `connection()` renders it per request, never frozen at build time, when the API is unreachable; the
// read itself is kept for an hour in Next's data cache (`SITEMAP_REVALIDATE`), and only a good answer
// is kept. A read that fails lists the landings and the policy pages alone.
//
// P97-x6 (decision D2): the Korean landing `/ko` follows `/`, and each names both languages (`alternates.languages`,
// as the pages' metadata does).
//
// The two policy pages (`/terms`, `/privacy`, `@/content/legal`) follow the landings always. `/pricing` and `/refund`
// are gone: permanent redirects to `/` (`next.config.ts`), so not listed.
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  await connection();
  const languages = {
    en: SITE.url,
    ko: absoluteUrl(LANDING_PATHS.ko),
  };
  const landing = (url: string): MetadataRoute.Sitemap[number] => ({
    url,
    lastModified: new Date(),
    changeFrequency: "monthly",
    priority: 1,
    alternates: { languages },
  });
  const landings = [landing(languages.en), landing(languages.ko)];
  const policies: MetadataRoute.Sitemap = LEGAL_LINKS.map((l) => ({
    url: absoluteUrl(l.href),
    changeFrequency: "monthly",
    priority: 0.5,
  }));
  try {
    return [
      ...landings,
      ...policies,
      ...sitemapEntries(await getPublicSitemap()),
    ];
  } catch {
    return [...landings, ...policies];
  }
}
