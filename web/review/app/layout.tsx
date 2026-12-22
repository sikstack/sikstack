import type { Metadata } from "next";

import { fraunces, jetbrains, plexMono, plexSans, plexSansKr, pretendard, source } from "@/lib/fonts";
import "../../src/app/globals.css";
import "@/sikstack/styles/index.css";
import "@/sikstack/shell/shell.css";

// The review frame's root: production's root layout as it draws a page (its sheets, the review frame's among them,
// its faces and body classes), without the app's request-bound parts. Never indexed.
export const metadata: Metadata = {
  title: "Design review",
  robots: { index: false, follow: false },
};

export default function ReviewRoot({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html
      lang="en"
      data-md-color-scheme="default"
      className={`${pretendard.variable} ${source.variable} ${fraunces.variable} ${jetbrains.variable} ${plexSans.variable} ${plexSansKr.variable} ${plexMono.variable}`}
    >
      <body className="font-sans text-ink antialiased">{children}</body>
    </html>
  );
}
