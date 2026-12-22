import { LANGUAGES } from "@/content/library-frame";

/**
 * The bar outside the Shell's logic (`Bar.dc.html`, frame.md F53, F59, F89, F100, F327), pure so a node
 * test reaches it.
 */
export type BarTool = "notes" | "ask" | "display";
export type BarViewer = "member" | "visitor";

/**
 * Ask is not shown until the assistant ships (operator decision 3 of P63-fk; P68-jf turns it on). When it
 * is, it is a signed-in member's only (frame.md F327): a visitor's bar never has it.
 */
export const ASK_SHOWN = false;

const ORDER: BarTool[] = ["notes", "ask", "display"];

/** The tools the bar draws, in the signed order (`notes ask display`), from a space list. */
export function barTools(
  tools: string | readonly string[] | undefined,
  viewer: BarViewer = "member",
): BarTool[] {
  const asked = new Set(
    (typeof tools === "string" ? tools.split(/\s+/) : (tools ?? [])).filter(
      Boolean,
    ),
  );
  return ORDER.filter(
    (tool) =>
      asked.has(tool) &&
      (tool !== "ask" || (ASK_SHOWN && viewer !== "visitor")),
  );
}

/** The language choice, only when the text has two or more (`EN`, `KO`, each named in full). */
export function barLanguages(
  langs: readonly string[] | undefined,
  lang: string | undefined,
): { code: string; short: string; name: string; pressed: boolean }[] {
  const list = langs ?? [];
  if (list.length < 2) return [];
  const on = lang ?? list[0];
  return list.map((code) => ({
    code,
    short: LANGUAGES[code]?.short ?? code.toUpperCase(),
    name: LANGUAGES[code]?.name ?? code,
    pressed: code === on,
  }));
}

/** The progress line's width, 0 to 100; `null` draws no line. */
export function barProgress(
  progress: number | null | undefined,
): number | null {
  if (progress === undefined || progress === null) return null;
  return Math.max(0, Math.min(100, Number(progress) || 0));
}

/** What the reader's scroll rule keeps between two scroll events. */
export interface BarScroll {
  hidden: boolean;
  /** The last scroll position seen (clamped to the page). */
  last: number;
  /**
   * The current run: how far the page has moved in one direction, positive down, negative up. A change of
   * direction starts a new run, so a slow read's 1 to 4 px steps add up, and jitter cancels out.
   */
  run: number;
}

/** The bars stay while the page is this near its top (px). */
export const BARS_NEAR_TOP = 80;
/** The bars come back this near the page's end (px): the chapter's end and its way on. */
export const BARS_NEAR_END = 24;
/** A run down this long hides the bars (px). */
export const BARS_HIDE_AFTER = 24;
/** A run up this long brings them back (px): a deliberate scroll up, not a nudge. */
export const BARS_SHOW_AFTER = 48;

/**
 * The reader's rule (frame.md F59, reworked so a slow read hides the bars): `y` is the scroll position, `max`
 * how far the page can scroll. The position is clamped to the page first, so iOS's rubber-banding past
 * either end counts as the end itself and never as a run. Then: near the top or the end the bars show; a run
 * of 24 px down hides them; a run of 48 px up brings them back; anything shorter leaves them as they are.
 */
export function barScroll(state: BarScroll, y: number, max: number): BarScroll {
  const end = Math.max(0, max);
  const at = Math.min(Math.max(y, 0), end);
  const dy = at - state.last;
  const run =
    dy === 0
      ? state.run
      : Math.sign(dy) === Math.sign(state.run)
        ? state.run + dy
        : dy;
  let hidden = state.hidden;
  if (at < BARS_NEAR_TOP || at >= end - BARS_NEAR_END) hidden = false;
  else if (run >= BARS_HIDE_AFTER) hidden = true;
  else if (run <= -BARS_SHOW_AFTER) hidden = false;
  return { hidden, last: at, run };
}

/** How far the text has been read, as a whole percentage of the page's scroll (frame.md F59). */
export function readPercent(y: number, max: number): number {
  return max > 0 ? Math.max(0, Math.min(100, Math.round((100 * y) / max))) : 0;
}
