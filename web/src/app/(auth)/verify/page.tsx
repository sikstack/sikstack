import type { Metadata } from "next";
import Link from "next/link";
import { headers } from "next/headers";

import { VERIFY_COPY } from "@/content/auth";
import { edgeAddress } from "@/lib/knowledge/connect";
import { verifyEmail } from "@/lib/knowledge/verify";

// `/verify?code=…`: the verification mail's link, in the sign-in frame. Unguarded (the code is the proof; a signed-in
// visitor and a signed-out one land the same). Server component: it verifies with the API on arrival
// (`POST /auth/verify`, the visitor's address for the API's limit) and draws the outcome: verified, or one refusal for
// a link that is used, expired or unknown (or no code). A refused check (the limit, the API down) is the error page.
export const metadata: Metadata = {
  title: VERIFY_COPY.title,
};

/** The one code a link carries, else null (a repeated or blank `code` is no code). */
function codeOf(raw: string | string[] | undefined): string | null {
  if (typeof raw !== "string") return null;
  const code = raw.trim();
  return code && code.length <= 200 ? code : null;
}

export default async function VerifyPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const code = codeOf((await searchParams).code);
  const answer = code ? await verifyEmail(code, edgeAddress(await headers())) : { state: "invalid" as const };
  const done = answer.state === "verified";
  return (
    <div className="signin-col">
      <div className="stack gap-4">
        <h1>{done ? VERIFY_COPY.doneTitle : VERIFY_COPY.refusedTitle}</h1>
        <div className="stack gap-1">
          <div className="panel">
            <div className="panel-body block">
              <p className="block-text" role="status">
                {answer.state === "verified" ? VERIFY_COPY.doneText(answer.email) : VERIFY_COPY.refusedText}
              </p>
            </div>
          </div>
          <p className="cluster gap-1">
            <Link href="/dashboard" className="link link-row signin-alt">
              {VERIFY_COPY.open}
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
