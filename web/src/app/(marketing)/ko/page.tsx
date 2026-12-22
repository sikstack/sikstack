import type { Metadata } from "next";

import { LANDING_KO } from "@/content/marketing";
import { landingMetadata } from "@/sikstack/seo/landing";

import { landingPage } from "../landing-page";

// The Korean landing at `/ko` (P97-x6, decision D2): the landing's page with `LANDING_KO`'s words, its own Korean
// title, description and canonical, both languages in `alternates.languages`. The document's `lang` is `ko` here
// (`@/sikstack/seo/document-html`).
export const metadata: Metadata = landingMetadata(LANDING_KO);

export default async function KoreanLandingPage() {
  return landingPage(LANDING_KO);
}
