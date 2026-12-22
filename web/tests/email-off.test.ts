import { describe, expect, it } from "vitest";

import { createElement, Fragment } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { PRIVACY, TERMS } from "@/content/legal";
import { LANDING_KO } from "@/content/marketing";
import { Landing } from "@/sikstack/landing/landing";
import {
  EmailLink,
  LegalDocument,
  SiteFooter,
  linkify,
} from "@/sikstack/legal";

// Cloudflare's Email Address Obfuscation rewrites a mailto link to `/cdn-cgi/l/email-protection#…`, which 404s
// on this site (Search Console's crawl errors). Every address the front door renders sits inside
// `<!--email_off-->…<!--/email_off-->`, which Cloudflare leaves alone; and robots keeps crawlers off `/cdn-cgi/`.

const html = (el: React.ReactElement) => renderToStaticMarkup(el);
const OFF =
  '<!--email_off--><a class="link" href="mailto:info@sikstack.com">info@sikstack.com</a><!--/email_off-->';

/**
 * Every address Cloudflare would rewrite: the markup minus its email_off runs and the elements it skips
 * (`<script>`, `<noscript>`, `<textarea>`, `<xmp>`, `<head>`), scanned for any address, plain text or in an attribute.
 */
function exposed(markup: string): string[] {
  const rest = markup
    .replace(/<!--email_off-->[\s\S]*?<!--\/email_off-->/g, "")
    .replace(/<(script|noscript|textarea|xmp|head)\b[\s\S]*?<\/\1>/gi, "");
  return rest.match(/[\w.+-]+@[\w-]+\.[\w.-]*\w/g) ?? [];
}

/** Every mailto link in the markup, and whether it sits inside an email_off run. */
function mailtos(markup: string): { inside: boolean }[] {
  const out: { inside: boolean }[] = [];
  for (const m of markup.matchAll(/<a [^>]*href="mailto:/g)) {
    const before = markup.slice(0, m.index);
    out.push({
      inside:
        before.lastIndexOf("<!--email_off-->") >
        before.lastIndexOf("<!--/email_off-->"),
    });
  }
  return out;
}

describe("email addresses are kept from Cloudflare's obfuscation", () => {
  it("the site footer's contact sits in email_off, address and href unchanged", () => {
    const out = html(createElement(SiteFooter));
    expect(out).toContain(OFF);
    expect(mailtos(out)).toEqual([{ inside: true }]);
  });

  it("linkify wraps an address in email_off, leaves https links and text as they were", () => {
    const out = html(
      createElement(
        Fragment,
        null,
        ...linkify(
          "Mail info@sikstack.com or see https://sikstack.com/terms. Done.",
        ),
      ),
    );
    expect(out).toBe(
      `Mail <span>${OFF}</span> or see <a class="link" href="https://sikstack.com/terms">https://sikstack.com/terms</a>. Done.`,
    );
  });

  it("every address on the front door, mailto or plain text, is inside email_off", () => {
    for (const [path, out] of Object.entries({
      "/": html(createElement(Landing, {})),
      "/ko": html(createElement(Landing, { copy: LANDING_KO })),
      "/terms": html(createElement(LegalDocument, { doc: TERMS })),
      "/privacy": html(createElement(LegalDocument, { doc: PRIVACY })),
      footer: html(createElement(SiteFooter)),
    })) {
      expect(exposed(out), path).toEqual([]);
      const links = mailtos(out);
      expect(links.length, path).toBeGreaterThan(0);
      expect(
        links.every((l) => l.inside),
        path,
      ).toBe(true);
    }
  });

  it("escapes the address, so markup in it cannot break out", () => {
    const out = html(createElement(EmailLink, { address: `a"<b>&'@x.io` }));
    expect(out).toBe(
      '<span><!--email_off--><a class="link" href="mailto:a&quot;&lt;b&gt;&amp;&#39;@x.io">a&quot;&lt;b&gt;&amp;&#39;@x.io</a><!--/email_off--></span>',
    );
  });
});

describe("robots", () => {
  it("disallows /cdn-cgi/ beside the private surface, allows /, names the sitemap", async () => {
    const { default: robots } = await import("@/app/robots");
    const { SITE } = await import("@/content");
    const r = robots();
    const rules = Array.isArray(r.rules) ? r.rules[0] : r.rules;
    expect(rules.allow).toBe("/");
    expect(rules.disallow).toEqual(
      expect.arrayContaining([
        "/cdn-cgi/",
        "/dashboard",
        "/projects",
        "/login",
        "/signup",
        "/api/",
      ]),
    );
    expect(r.sitemap).toBe(`${SITE.url}/sitemap.xml`);
  });
});
