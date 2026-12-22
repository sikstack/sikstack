/**
 * `next.config.ts`'s rules for the pages sikstack.com dropped when it stopped selling anything: `/pricing` and
 * `/refund` answer a permanent redirect (308) to the landing, so old links and bookmarks land somewhere real. A config
 * redirect answers before the proxy and before any page, like `MEMBERS_REDIRECT`.
 */
export const OLD_PAGES_REDIRECTS = [
  { source: "/pricing", destination: "/", permanent: true },
  { source: "/refund", destination: "/", permanent: true },
] as const;
