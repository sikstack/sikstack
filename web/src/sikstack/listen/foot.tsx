"use client";

import { LISTEN } from "@/content/listen";
import { listenActions, useKept, useListen } from "@/lib/listen/store";
import type { ListenSeed } from "@/lib/listen/types";
import { Ico } from "@/sikstack/ui";

import { controlOf, footListenOf, textOf, trackStartingOf } from "./model";
import { setPressed, usePressed } from "./starting";

/**
 * Listen in a chapter's foot bar (`footListenOf`): the pill's control, docked beside Contents so it never covers
 * the text. The play mark, and **Listen** or **Continue listening** where the bar has room (the word is kept for a
 * screen reader where it has not, with the pill's figure). It does what the head's control does: its press is
 * the head's, Starting… until the Listen answers, and then the dock takes its place.
 */
export function ListenFootButton({ seed }: { seed: ListenSeed }) {
  const listen = useListen();
  const kept = useKept();
  const pressed = usePressed();
  const starting = trackStartingOf({ starting: false, pressed, seed, listen });
  if (!footListenOf({ listen, shown: true, starting })) return null;
  const control = controlOf(seed, kept);
  const label =
    control.form === "resume" ? LISTEN.control.continue : LISTEN.control.listen;
  return (
    <button
      type="button"
      className="btn foot-listen"
      aria-label={control.pillQ ? `${label}, ${control.pillQ}` : label}
      onClick={() => {
        setPressed(textOf(seed));
        listenActions.start(seed, control.from);
      }}
    >
      <Ico name="play" />
      <span className="foot-label" aria-hidden="true">
        {label}
      </span>
    </button>
  );
}
