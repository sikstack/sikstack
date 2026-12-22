import { TERMS } from "@/content/legal";
import { LegalDocument, LegalFrame } from "@/sikstack/legal";
import { legalMetadata } from "@/sikstack/legal/metadata";

// `/terms`: the 이용약관, Korean then English (`@/content/legal`). Public, static, indexed.
export const metadata = legalMetadata(TERMS);

export default function TermsPage() {
  return (
    <LegalFrame>
      <LegalDocument doc={TERMS} />
    </LegalFrame>
  );
}
