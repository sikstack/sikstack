import type { Metadata } from "next";
import { unstable_rethrow } from "next/navigation";

import { followOrg } from "@/lib/follow-org-server";
import {
  FeedbackItemBody,
  feedbackItemMetadata,
  readFeedbackItem,
} from "@/sikstack/feedback/item/body";

/**
 * One piece of feedback, the org's: `/feedback/<id>`.
 * The page is the shared item (`@/sikstack/feedback/item`); this file only reads the address, and (cross-org links)
 * sends a record the active org does not hold, but another of the reader's orgs does, to that org (`followOrg`)
 * before the item's own Feedback not found. Only here: a project's item address (`/projects/<id>/feedback/<id>`)
 * names its project too, which the project's layout follows; following the record there could pull two ways.
 */
type Params = { feedbackId: string };
type Search = Record<string, string | string[] | undefined>;

export async function generateMetadata({
  params,
}: {
  params: Promise<Params>;
}): Promise<Metadata> {
  const { feedbackId } = await params;
  return feedbackItemMetadata(null, feedbackId);
}

export default async function FeedbackItemPage({
  params,
  searchParams,
}: {
  params: Promise<Params>;
  searchParams: Promise<Search>;
}) {
  const { feedbackId } = await params;
  const { from } = await searchParams;
  let missing = false;
  try {
    missing = (await readFeedbackItem(null, feedbackId)) === null;
  } catch (error) {
    // a fault is the item's to draw (the read is shared, `cache`d); a redirect goes on
    unstable_rethrow(error);
  }
  if (missing) await followOrg({ kind: "feedback", id: feedbackId });
  return <FeedbackItemBody scope={null} feedbackId={feedbackId} from={from} />;
}
