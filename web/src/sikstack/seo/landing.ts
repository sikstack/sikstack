import type { Metadata } from "next";

import { SITE } from "@/content";
import type { LandingCopy } from "@/content/marketing";

import { LANDING_PATHS, type DocumentLang } from "./lang";

/**
 * The landing's metadata in one language (P97-x6, decision D2): its own title and description (absolute, so the
 * root's title template stays off it), its own canonical, and both landings in `alternates.languages`, English the
 * `x-default` (the Next.js metadata docs, `generateMetadata` > `alternates`,
 * <https://nextjs.org/docs/app/api-reference/functions/generate-metadata#alternates>, read 2026-12-02). P78, F9: a
 * shared link carries the large picture (`(marketing)/opengraph-image.tsx`, `twitter-image.tsx`).
 */
export function landingMetadata(copy: LandingCopy): Metadata {
  const path = LANDING_PATHS[copy.lang as DocumentLang];
  return {
    title: { absolute: copy.meta.title },
    description: copy.meta.description,
    alternates: {
      canonical: path,
      languages: {
        en: LANDING_PATHS.en,
        ko: LANDING_PATHS.ko,
        "x-default": LANDING_PATHS.en,
      },
    },
    openGraph: {
      title: copy.meta.title,
      description: copy.meta.description,
      url: path === LANDING_PATHS.en ? SITE.url : path,
      siteName: copy.meta.siteName,
      type: "website",
      ...(copy.lang === "ko" ? { locale: "ko_KR" } : {}),
    },
    twitter: {
      card: "summary_large_image",
      title: copy.meta.title,
      description: copy.meta.description,
    },
  };
}
