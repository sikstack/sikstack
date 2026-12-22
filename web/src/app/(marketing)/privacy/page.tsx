import { PRIVACY } from "@/content/legal";
import { LegalDocument, LegalFrame } from "@/sikstack/legal";
import { legalMetadata } from "@/sikstack/legal/metadata";

// `/privacy`: the 개인정보처리방침, Korean then English (`@/content/legal`). Public, static, indexed.
export const metadata = legalMetadata(PRIVACY);

export default function PrivacyPage() {
  return (
    <LegalFrame>
      <LegalDocument doc={PRIVACY} />
    </LegalFrame>
  );
}
