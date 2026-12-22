import { rawRetired } from "../../../raw/retired";

// The version-aware raw-HTML relay, retired with `../../../raw/route.ts` (P101): the same
// plain-text 410 for every id and version, never HTML.
export const dynamic = "force-dynamic";

export function GET(): Response {
  return rawRetired();
}
