import { LANDING, LANDING_KO } from "@/content/marketing";
import { Landing } from "@/sikstack/landing/landing";
import { LandingRoute, OpenLandingMenu } from "../../lib/landing-screens";
import { DESIGN_FEEDBACK_LIMIT } from "../../lib/send-feedback-actions";

// The landing (P83-8k.S1's design), production's `/` (`src/app/(marketing)/page.tsx`): the build's own `/` is its
// front page, so the landing is drawn here. The title is absolute, as production's `(marketing)` layout sets it.
// The landing is a server component, so this page draws it once per state and
// the client `LandingRoute` shows the one the address names.
export const metadata = { title: { absolute: LANDING.meta.title } };

export default function LandingDesignPage() {
  const feedback = { limit: DESIGN_FEEDBACK_LIMIT };
  return (
    <LandingRoute
      screens={{
        "signed-out": <Landing signedIn={false} sendFeedback={feedback} />,
        "signed-in": <Landing signedIn sendFeedback={feedback} />,
        "no-feedback-key": <Landing signedIn={false} sendFeedback={undefined} />,
        // `/ko` (revise 1): the Korean landing.
        korean: <Landing copy={LANDING_KO} signedIn={false} sendFeedback={feedback} />,
        "menu-open": (
          <>
            <Landing signedIn={false} sendFeedback={feedback} />
            <OpenLandingMenu />
          </>
        ),
      }}
    />
  );
}
