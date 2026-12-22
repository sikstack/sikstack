"use client";

import { usePathname } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";

import { ORG_FOLLOW } from "@/content/org";
import { landOrgFollow } from "@/lib/follow-org";

import { UiRoot } from "../ui/root";
import { publishToast, ToastRegion } from "./toast";

// Whether a notice was taken in this page load: the landing's own region is brought in from then on.
let landed = false;
const listeners = new Set<() => void>();
function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
const isLanded = () => landed;
const notLanded = () => false;

/**
 * The landing of a link that switched the active org (`/api/auth/org/follow`), mounted ONCE, at the app's root
 * (`app/layout.tsx`), so it covers every page whatever redirects the follow went through. On mount and on each client
 * route change it takes the follow's one-shot notice cookie (`landOrgFollow`): when there is one, it clears it at once
 * and publishes one `Switched to <org>.` toast, so a reload, Back, Forward or another page never shows it again. It
 * remembers nothing across pages: every redirect on the way to the page the reader lands on (the follow's 303, a
 * chapter's document's 307 from its layout) is an HTTP one, decided before anything streams, so that page is the first
 * the browser loads and the landing runs there.
 *
 * The toast shows in the Shell's region on a page that has the Shell. A page without one (a document or a chapter in
 * the reader, its not found) gets the landing's own region, brought in only once a notice was taken: the Shell's
 * region and toast in a `.ui` root of their own, pinned to the window's foot, and hidden by CSS wherever the Shell's
 * region is on the page (`shell.css` section 4), so a toast never shows twice. It reads no request data: no page
 * becomes dynamic for it.
 */
export function OrgFollowLanding() {
  const pathname = usePathname();
  const region = useSyncExternalStore(subscribe, isLanded, notLanded);
  useEffect(() => {
    if (landOrgFollow(document, publishToast, ORG_FOLLOW.switched) === null) return;
    if (landed) return;
    landed = true;
    for (const listener of listeners) listener();
  }, [pathname]);
  return region ? (
    <div className="org-follow-region">
      <UiRoot>
        <ToastRegion />
      </UiRoot>
    </div>
  ) : null;
}
