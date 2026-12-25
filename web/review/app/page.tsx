"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { DESIGN } from "@/content/design";
import { ReviewFrame, type ReviewVersions } from "@/sikstack/design/review-frame";
import {
  drawnBy,
  framePages,
  HIDE_DESIGN_STATES,
  openFrom,
  REVIEW_READ,
  reviewHref,
  reviewSrc,
  versionHref,
  type ReviewBuild,
} from "@/sikstack/design/review-model";
import { UiRoot } from "@/sikstack/ui/root";

type Open = { entry: string; state: string | null };

/** The framed page's own state widget steps back: the frame's bar holds the states. Any product's build. */
function hideWidget(doc: Document) {
  const style = doc.createElement("style");
  style.textContent = HIDE_DESIGN_STATES;
  (doc.head ?? doc.documentElement).append(style);
}

/**
 * The review frame on the design host (`/_review/?page=<entry>&state=<key>`): reads the build from the host, opens
 * the page and state its address names, and keeps the address in step as the reviewer moves (back and forward
 * included). A design published more than once shows its versions (the host's read): choosing another goes through the
 * host's step route to that build's own host, at the same page and state. A read the host refuses (sharing turned off, a
 * member who left) reloads the address, where the host's own refusal page says what happened and links the way back; a
 * build whose round lists no page opens its page list instead.
 */
export default function Review() {
  const [build, setBuild] = useState<ReviewBuild | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState<Open | null>(null);
  const [now] = useState(() => Date.now());

  const listed = useMemo(
    () => (build ? framePages({ pages: build.pages, round: build.round ?? undefined }) : null),
    [build],
  );
  const drawn = useMemo(() => (build ? drawnBy(build) : () => false), [build]);
  const effectiveChanges = useMemo(
    () => ((build?.versions?.open ?? 1) > 1 ? (build?.changes ?? null) : null),
    [build],
  );

  useEffect(() => {
    let live = true;
    fetch(REVIEW_READ, { credentials: "same-origin", cache: "no-store" })
      .then(async (res) => {
        if (res.status === 403) {
          window.location.reload();
          return;
        }
        if (!res.ok) throw new Error(String(res.status));
        const got = (await res.json()) as ReviewBuild;
        if (live) setBuild(got);
      })
      .catch(() => {
        if (live) setFailed(true);
      });
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    if (build?.title) document.title = build.title;
  }, [build]);

  // The address names the page and state; with the build read, it opens them (or the first page).
  useEffect(() => {
    if (!listed) return;
    const at = () =>
      setOpen(openFrom(listed.pages, new URLSearchParams(window.location.search), build?.round?.states, effectiveChanges));
    at();
    if (listed.pages.length === 0) window.location.replace("/_pages");
    window.addEventListener("popstate", at);
    return () => window.removeEventListener("popstate", at);
  }, [listed, build, effectiveChanges]);

  const onOpen = useCallback((entry: string, state: string | null) => {
    setOpen({ entry, state });
    const href = reviewHref(entry, state);
    if (window.location.pathname + window.location.search !== href) window.history.pushState(null, "", href);
  }, []);

  // The design's versions: from the host's read, with the frame's address on each from the page and state on screen.
  const versions = useMemo<ReviewVersions | null>(() => {
    const chain = build?.versions;
    if (!chain || chain.list.length < 2 || !open) return null;
    const href = (n: number) => {
      const v = chain.list.find((x) => x.n === n);
      return v ? versionHref(v, open) : null;
    };
    return {
      list: chain.list.map((v) => ({
        n: v.n,
        at: v.at,
        title: v.title,
        changes: v.n > 1 ? v.changes : null,
        closed: v.frame === null || undefined,
      })),
      open: chain.open,
      hrefOf: (n) => href(n) ?? reviewHref(open.entry, open.state),
      onOpen: (n) => {
        const to = href(n);
        if (to && n !== chain.open) window.location.assign(to);
      },
    };
  }, [build, open]);

  if (failed) {
    return (
      <UiRoot>
        <p className="rf-none dim">{DESIGN.review.unavailable}</p>
      </UiRoot>
    );
  }
  if (!build || !listed || !open || listed.pages.length === 0) return null;
  return (
    <UiRoot>
      <ReviewFrame
        title={build.title}
        titleFallback={build.titleFallback}
        pages={listed.pages}
        round={listed.round}
        roundStates={build.round?.states}
        changes={effectiveChanges}
        open={open}
        hrefOf={reviewHref}
        srcOf={reviewSrc}
        onOpen={onOpen}
        versions={versions}
        drawn={drawn}
        now={now}
        onFramed={hideWidget}
      />
    </UiRoot>
  );
}
