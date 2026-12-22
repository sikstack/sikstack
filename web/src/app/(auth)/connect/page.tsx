import type { Metadata } from "next";
import { cookies, headers } from "next/headers";
import { cache } from "react";

import { CONNECT_COPY, connectHeading } from "@/content/connect";
import { expiredView, shownCode, viewFromServer, type ConnectView } from "@/lib/connect/model";
import { edgeAddress, readConnect } from "@/lib/knowledge/connect";
import { getSession } from "@/lib/session";
import { viewerTimeZone } from "@/lib/time-zone";

import "../connect.css";
import { ConnectColumn } from "./connect-column";

// `/connect?code=…` (job 09 *Install and connect*, round 01, `Connect.dc.html`): the page
// `/sikstack:link` (and `sikstack design-link`, `sikstack library login`) opens. It sits in the `(auth)` frame
// (light scheme, the wordmark bar) as one `.signin-col`. Server component: it reads the code's state for this
// session from the API (`GET /app/connect/{code}`, with the session's token when there is one,
// and the visitor's address for the API's per-address limit on signed-out reads) and hands the
// column its first state; the column holds the rest (connecting, the answer, the waitlist).
// A code the API does not know, or no code, is "This code no longer works". Unguarded, like
// `/login`: signed out it shows the install and the way to sign in.

/**
 * The code's first state, read once per request: `generateMetadata` (the tab title) and the page share it through
 * React's `cache`, so the API sees one read. A refused read (the per-address limit, the API down) rejects.
 */
const readView = cache(async (code: string): Promise<ConnectView> => {
  if (!code) return expiredView(code);
  const read = await readConnect(code, await getSession(), edgeAddress(await headers()));
  if (read.ok) return viewFromServer(read.body, code, { timeZone: viewerTimeZone(await cookies()) });
  if (read.status === 404) return expiredView(code);
  throw new Error(`the connect read answered ${read.status}`);
});

type ConnectProps = { searchParams: Promise<Record<string, string | string[] | undefined>> };

/** The tab says what the heading says, by the code's kind; a refused read names no kind. */
export async function generateMetadata({ searchParams }: ConnectProps): Promise<Metadata> {
  try {
    const view = await readView(shownCode((await searchParams).code));
    return { title: connectHeading(view.kind, view.phase) };
  } catch {
    return { title: CONNECT_COPY.pageTitle };
  }
}

export default async function ConnectPage({ searchParams }: ConnectProps) {
  // A refused read is not a state the page draws: the app's error boundary says it, with its way to try again.
  const view = await readView(shownCode((await searchParams).code));
  return <ConnectColumn initial={view} />;
}
