import { LEGAL_LINKS } from "@/content/legal";
import { llmsText } from "@/sikstack/seo/llms";
import { absoluteUrl } from "@/sikstack/seo/urls";

// P87 — `/llms.txt`, for answer engines: what sikstack is, the plugin's install commands and the key links
// (`@/sikstack/seo/llms`). The landing's words, baked at build like the rest of the site's metadata
// (`SITE.url` is `NEXT_PUBLIC_APP_URL`). `src/proxy.ts`'s matcher skips it, as it does `robots.txt`.
export const dynamic = "force-static";

/** The two policy pages (`@/content/legal`), as items of the file's `## Links`, before `## Optional`. */
function withPolicyLinks(text: string): string {
  const items = LEGAL_LINKS.map(
    (l) =>
      `- [${l.en}](${absoluteUrl(l.href)}): ${l.ko}, in Korean and English`,
  ).join("\n");
  const at = text.indexOf("\n## Optional");
  return at < 0
    ? `${text}${items}\n`
    : `${text.slice(0, at)}${items}\n${text.slice(at)}`;
}

export function GET(): Response {
  return new Response(withPolicyLinks(llmsText()), {
    status: 200,
    headers: { "Content-Type": "text/plain; charset=utf-8" },
  });
}
