import type { Metadata } from "next";

import { SITE } from "@/content";

/** A policy page's metadata: its title under the site's template, its description and its canonical. */
export function legalMetadata(page: {
  path: string;
  meta: { title: string; description: string };
}): Metadata {
  return {
    title: { absolute: `${page.meta.title} · ${SITE.name}` },
    description: page.meta.description,
    alternates: { canonical: page.path },
    openGraph: {
      title: page.meta.title,
      description: page.meta.description,
      url: `${SITE.url}${page.path}`,
      siteName: SITE.name,
      type: "website",
    },
    twitter: {
      card: "summary_large_image",
      title: page.meta.title,
      description: page.meta.description,
    },
  };
}
