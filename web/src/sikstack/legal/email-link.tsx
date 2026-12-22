/** HTML-escapes text for an attribute or text node: the address goes into raw markup below. */
function escapeHtml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/**
 * A `mailto:` link inside `<!--email_off-->…<!--/email_off-->`, so Cloudflare's Email Address Obfuscation leaves
 * it alone (its rewrite points at `/cdn-cgi/l/email-protection`, which 404s here). React cannot render a comment,
 * so the link is raw markup in an inline `span`; the `a.link` inside is the same as before.
 */
export function EmailLink({ address }: { address: string }) {
  const a = escapeHtml(address);
  return (
    <span
      dangerouslySetInnerHTML={{
        __html: `<!--email_off--><a class="link" href="mailto:${a}">${a}</a><!--/email_off-->`,
      }}
    />
  );
}
