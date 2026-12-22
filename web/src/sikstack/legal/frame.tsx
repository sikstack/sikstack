import Link from "next/link";
import type { ReactNode } from "react";

import { LEGAL_FRAME } from "@/content/legal";
import { UiRoot } from "@/sikstack/ui";

import { SiteFooter } from "./site-footer";
import "./legal.css";

/**
 * The frame of the two policy pages (`/privacy`, `/terms`): one `UiRoot` following the
 * system scheme, a top bar with the wordmark home and the jump between the Korean and English versions, the
 * page's `main`, then the site footer. The root is English (the site's chrome); each version marks its own
 * `lang`.
 */
export function LegalFrame({ children }: { children: ReactNode }) {
  return (
    <UiRoot lang="en">
      <div className="lg" id="top">
        <header className="lg-head">
          <div className="center lg-head-row">
            <a className="btn lg-skip" href="#main">
              {LEGAL_FRAME.skip}
            </a>
            <Link
              className="mark lg-mark"
              href="/"
              aria-label={LEGAL_FRAME.home}
            >
              {LEGAL_FRAME.wordmark}
            </Link>
            <nav className="lg-jump" aria-label={LEGAL_FRAME.jump.label}>
              <a className="lg-jump-link" href="#ko" lang="ko">
                {LEGAL_FRAME.jump.ko}
              </a>
              <a className="lg-jump-link" href="#en">
                {LEGAL_FRAME.jump.en}
              </a>
            </nav>
          </div>
        </header>
        <main className="lg-main" id="main" tabIndex={-1}>
          {children}
        </main>
        <footer className="lg-foot">
          <SiteFooter />
        </footer>
      </div>
    </UiRoot>
  );
}
