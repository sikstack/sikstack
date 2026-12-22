"use client";

// The design build's answer to production's beacons: the reader and the player save their place with
// `navigator.sendBeacon` to the app's own routes (`/api/reader/position`, `/api/listen/position`), which a static build
// cannot have, so the design answers them in the browser as it answers the other writes (`reader-actions.ts`): sent,
// nothing kept. Without it a page that lives on across a state switch (the review frame switches a page's state in
// place) shows the host's 405 for each, where a reload's beacon went out unseen as the page unloaded.
const ANSWERED = new Set(["/api/reader/position", "/api/listen/position"]);

function answerBeacons() {
  if (typeof navigator === "undefined" || typeof navigator.sendBeacon !== "function") return;
  const send = navigator.sendBeacon.bind(navigator);
  navigator.sendBeacon = (url: string | URL, data?: BodyInit | null) => {
    try {
      if (ANSWERED.has(new URL(String(url), window.location.href).pathname)) return true;
    } catch {
      // An address that does not parse goes out as given.
    }
    return send(url, data);
  };
}

answerBeacons();

/** Drawn once by the design's root, so every page loads the answer above. */
export function DesignBeacons() {
  return null;
}
