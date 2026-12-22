// The design build's `@/lib/sharing/actions` (`next.config.ts` aliases it here): the reader's sharing switch, answered
// in the browser instead of by the server. A change is answered as the API answers a member's (made: nothing is
// kept past the page): the state asked for, with a link's address for Link and Public.
import { asShareTarget, isShareState, shareChangeRefusal, type ShareChange } from "@/lib/sharing/model";

export async function setItemShare(target: unknown, state: unknown): Promise<ShareChange> {
  const t = asShareTarget(target);
  if (!t || !isShareState(state)) return shareChangeRefusal(404);
  await new Promise((resolve) => setTimeout(resolve, 300));
  return {
    ok: true,
    share: {
      state,
      kind: t.kind,
      url: state === "members" ? null : "https://sikstack.com/s/sample-link",
      can_publish: true,
    },
  };
}
