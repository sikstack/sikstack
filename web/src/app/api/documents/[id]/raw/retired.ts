/** The one answer of both retired raw relays (P101): no user HTML is served on sikstack.com. */
export const RAW_RETIRED =
  "HTML explainers are retired: sikstack.com no longer serves a document's raw HTML. " +
  "Open the document in the reader to read its text.\n";

export function rawRetired(): Response {
  return new Response(RAW_RETIRED, {
    status: 410,
    headers: {
      "Content-Type": "text/plain; charset=utf-8",
      "X-Content-Type-Options": "nosniff",
      "Cache-Control": "no-store",
    },
  });
}
