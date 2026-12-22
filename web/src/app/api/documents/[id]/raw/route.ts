import { rawRetired } from "./retired";

// The raw-HTML relay for an HTML explainer, retired (P101). It used to relay a document's
// raw HTML from the API's `GET /app/documents/{id}/raw` into the reader's sandboxed frame.
// HTML explainers are retired: sikstack.com serves no user HTML, and the reader shows an
// old explainer's extracted text instead. Every request answers the same plain-text 410,
// whatever the id or the caller, so the route reads nothing, calls nothing upstream and
// frames nothing. The next.config raw exemptions went with it: the global
// `X-Frame-Options: DENY` holds here too.
export const dynamic = "force-dynamic";

export function GET(): Response {
  return rawRetired();
}
