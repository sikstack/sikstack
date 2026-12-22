"use client";

import { useEffect, type ReactNode } from "react";

import { DESIGN_MARK } from "./mark";
import { LANDING_STATES, type LandingState } from "./page-states";
import { StatePage } from "./states";

/**
 * The landing (P89-v2.S1's design: production's `Landing`, its install steps ending in `/sikstack:link` and no Connect
 * section; production's, with P87's design applied: the "sik" mark in its header and the
 * open-source section before its footer), in the states its route draws (`src/app/(marketing)/page.tsx`): signed out with the footer's feedback control (sikstack.com holds its key),
 * signed in, and signed out where the server holds no key. The landing reads no API: its words are its data.
 *
 * The landing is a server component, so the
 * route (`app/landing/page.tsx`) draws it once per state and this client part only picks the one on screen.
 */
export function LandingRoute({ screens }: { screens: Readonly<Record<LandingState, ReactNode>> }) {
  return (
    <StatePage states={LANDING_STATES}>
      {(state: LandingState) => (
        // `display: contents`: the mark for the production-exclusion check, with no box of its own.
        <div key={state} data-design={DESIGN_MARK} style={{ display: "contents" }}>
          {screens[state]}
        </div>
      )}
    </StatePage>
  );
}

/** Opens the header's Menu as a click would, where the header shows it (under 56em): the `menu-open` state. */
export function OpenLandingMenu() {
  useEffect(() => {
    const menu = document.querySelector<HTMLButtonElement>(".lp-menu-btn");
    if (menu && menu.offsetParent !== null && menu.getAttribute("aria-expanded") === "false") menu.click();
  }, []);
  return null;
}
