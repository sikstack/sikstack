"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { DESIGN } from "@/content/design";
import { ReviewFrame, type ReviewFeedback, type ReviewVersions } from "@/sikstack/design/review-frame";
import {
  deviceFrom,
  drawnBy,
  framePages,
  HIDE_DESIGN_STATES,
  openFrom,
  refusal,
  REVIEW_NOTES,
  REVIEW_READ,
  reviewHref,
  reviewSrc,
  versionHref,
  type ReviewBuild,
  type ReviewDevice,
  type ReviewNotesRead,
} from "@/sikstack/design/review-model";
import { UiRoot } from "@/sikstack/ui/root";

import { frameFeedback, readsNotes } from "./feedback";

type Open = { entry: string; state: string | null };

/** The framed page's own state widget steps back: the frame's bar holds the states. Any product's build. */
function hideWidget(doc: Document) {
  const style = doc.createElement("style");
  style.textContent = HIDE_DESIGN_STATES;
  (doc.head ?? doc.documentElement).append(style);
}

/**
 * A refusal by the host's admission (sharing turned off, a member who left) is its HTML refusal page, never the
 * notes' JSON: the frame reloads, and the host's page says what happened and links the way back.
 */
function refusedByHost(res: Response): boolean {
  return res.status === 403 && !(res.headers.get("content-type") ?? "").includes("application/json");
}

/**
 * One write to the host's notes (`server/design/notes.py`): same-origin, so the browser sends the build's cookie and
 * the host's own `Origin`, which the host requires. A refusal throws the host's own line, shown as plain text.
 */
async function write<T>(method: "POST" | "DELETE", url: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, {
      method,
      credentials: "same-origin",
      cache: "no-store",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error(DESIGN.review.feedback.failed);
  }
  if (refusedByHost(res)) {
    window.location.reload();
    throw new Error(DESIGN.review.feedback.failed);
  }
  if (!res.ok) throw new Error(await refusal(res, DESIGN.review.feedback.failed));
  return (await res.json()) as T;
}

/** The build's notes and the pins they mention; null when the host refused (the frame reloads to its page). */
async function readNotes(): Promise<ReviewNotesRead | null> {
  const res = await fetch(REVIEW_NOTES, { credentials: "same-origin", cache: "no-store" });
  if (res.status === 403) {
    window.location.reload();
    return null;
  }
  if (!res.ok) throw new Error(String(res.status));
  return (await res.json()) as ReviewNotesRead;
}

/**
 * The review frame on the design host (`/_review/?page=<entry>&state=<key>&width=<width>`): reads the build from the
 * host, opens the page and state its address names, at the tablet's or the phone's width when it names one, and keeps
 * the address in step as the reviewer moves (back and forward included; the width in use stays). Feedback reads the build's notes and pins from the host and writes to it for any member (shared, unshared
 * or private builds alike) and for a visitor on a shared build (`./feedback.ts`): a pin stays in the frame while the
 * note is written and travels with it (one write; the host numbers it then and the reread shows the build's numbers), a
 * note is sent under the member's account or the visitor's typed name, and a member may remove any note. A design
 * published more than once shows its versions (the host's read): choosing another goes through the host's step route to
 * that build's own host, at the same page, state and width; an earlier version shows its notes read only (shared or not), the
 * host refuses its new notes and pins, and a member may remove its notes. A read the host refuses (sharing turned off, a
 * member who left) reloads the address, where the host's own refusal page says what happened and links the way back; a
 * build whose round lists no page opens its page list instead.
 */
export default function Review() {
  const [build, setBuild] = useState<ReviewBuild | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState<Open | null>(null);
  const [device, setDevice] = useState<ReviewDevice>();
  const [read, setRead] = useState<ReviewNotesRead | null>(null);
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

  // The build's notes and the pins they mention: read once the build is known to show them, and again after a write.
  const loadNotes = useCallback(async () => {
    const got = await readNotes();
    if (got) setRead(got);
  }, []);
  const reads = build ? readsNotes(build) : false;
  useEffect(() => {
    if (!build || !reads) return;
    let live = true;
    readNotes()
      .then((got) => {
        if (live && got) setRead(got);
      })
      .catch(() => {
        if (live) setRead({ notes: [], pins: [] });
      });
    return () => {
      live = false;
    };
  }, [build, reads]);

  useEffect(() => {
    if (build?.title) document.title = build.title;
  }, [build]);

  // The address names the page and state; with the build read, it opens them (or the first page).
  useEffect(() => {
    if (!listed) return;
    const at = () => {
      const query = new URLSearchParams(window.location.search);
      setOpen(openFrom(listed.pages, query, build?.round?.states, effectiveChanges));
      // The width is the reviewer's, not a step's: read once, and kept over Back and Forward.
      setDevice((now) => now ?? deviceFrom(query));
    };
    at();
    if (listed.pages.length === 0) window.location.replace("/_pages");
    window.addEventListener("popstate", at);
    return () => window.removeEventListener("popstate", at);
  }, [listed, build, effectiveChanges]);

  const hrefOf = useCallback((entry: string, state: string | null) => reviewHref(entry, state, device), [device]);
  const onOpen = useCallback(
    (entry: string, state: string | null) => {
      setOpen({ entry, state });
      const href = hrefOf(entry, state);
      if (window.location.pathname + window.location.search !== href) window.history.pushState(null, "", href);
    },
    [hrefOf],
  );

  // The address names the width too, replaced in place: a new width is not a step to go back over.
  useEffect(() => {
    if (!open || !device || deviceFrom(new URLSearchParams(window.location.search)) === device) return;
    window.history.replaceState(null, "", reviewHref(open.entry, open.state, device));
  }, [open, device]);

  // The design's versions: from the host's read, with the frame's address on each from the page and state on screen.
  const versions = useMemo<ReviewVersions | null>(() => {
    const chain = build?.versions;
    if (!chain || chain.list.length < 2 || !open) return null;
    const href = (n: number) => {
      const v = chain.list.find((x) => x.n === n);
      return v ? versionHref(v, open, device) : null;
    };
    return {
      list: chain.list.map((v) => ({
        n: v.n,
        at: v.at,
        title: v.title,
        notes: v.notes,
        changes: v.n > 1 ? v.changes : null,
        signed: v.signed,
        closed: v.frame === null || undefined,
      })),
      open: chain.open,
      hrefOf: (n) => href(n) ?? hrefOf(open.entry, open.state),
      onOpen: (n) => {
        const to = href(n);
        if (to && n !== chain.open) window.location.assign(to);
      },
    };
  }, [build, open, device, hrefOf]);

  const feedback = useMemo<ReviewFeedback | null>(
    () =>
      build
        ? frameFeedback(build, read, {
            send: async (body) => {
              await write("POST", REVIEW_NOTES, body);
              await loadNotes();
            },
            remove: async (id) => {
              await write("DELETE", `${REVIEW_NOTES}/${encodeURIComponent(id)}`);
              await loadNotes();
            },
          })
        : null,
    [build, read, loadNotes],
  );

  if (failed) {
    return (
      <UiRoot>
        <p className="rf-none dim">{DESIGN.review.unavailable}</p>
      </UiRoot>
    );
  }
  if (!build || !listed || !open || !device || listed.pages.length === 0) return null;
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
        hrefOf={hrefOf}
        srcOf={reviewSrc}
        onOpen={onOpen}
        device={device}
        onDevice={setDevice}
        feedback={feedback}
        versions={versions}
        drawn={drawn}
        now={now}
        onFramed={hideWidget}
      />
    </UiRoot>
  );
}
