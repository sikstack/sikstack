import Link from "next/link";

import { CONTACT_EMAIL, LEGAL_LINKS, SITE_FOOTER } from "@/content/legal";

import { EmailLink } from "./email-link";
import "./legal.css";

/**
 * The plain footer of the front door: the two policy pages, then the one contact. The landing shows it under its
 * own footer and the policy pages at their foot. Words: `@/content/legal`.
 */
export function SiteFooter() {
  return (
    <section className="sf" aria-label={SITE_FOOTER.label} data-site-footer="">
      <div className="center sf-in">
        <nav className="sf-links" aria-label={SITE_FOOTER.nav}>
          {LEGAL_LINKS.map((l) => (
            <Link
              key={l.href}
              className={
                l.href === "/privacy" ? "sf-link is-privacy" : "sf-link"
              }
              href={l.href}
            >
              <span lang="ko">{l.ko}</span>{" "}
              <span className="sf-en">{l.en}</span>
            </Link>
          ))}
        </nav>
        <p className="sf-contact" data-field="contact">
          <span lang="ko">{SITE_FOOTER.contact.ko}</span>{" "}
          <span className="sf-en">{SITE_FOOTER.contact.en}:</span>{" "}
          <EmailLink address={CONTACT_EMAIL} />
        </p>
      </div>
    </section>
  );
}
