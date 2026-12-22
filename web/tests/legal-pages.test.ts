import { describe, expect, it, vi } from "vitest";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { LEGAL_LINKS, PRIVACY, TERMS } from "@/content/legal";
import { LANDING_KO } from "@/content/marketing";
import { Landing } from "@/sikstack/landing/landing";
import { LegalDocument, LegalFrame, SiteFooter } from "@/sikstack/legal";

// The policy pages (`/privacy`, `/terms`), the site footer on them and on the landing, the old `/pricing` and
// `/refund` addresses, and the crawlers' view (sitemap, robots, llms.txt). sikstack sells nothing and names no
// company: one contact, info@sikstack.com. The suite has no DOM: pages render to static markup.

vi.mock("next/server", async (orig) => ({
  ...(await orig<object>()),
  connection: vi.fn(async () => {}),
}));
vi.mock("@/lib/knowledge/sitemap", () => ({
  getPublicSitemap: vi.fn(async () => {
    throw new Error("offline");
  }),
}));

const WEB = join(__dirname, "..");
const ROOT = join(WEB, "..");
const read = (path: string) => readFileSync(join(ROOT, path), "utf8");
const html = (el: React.ReactElement) => renderToStaticMarkup(el);
const page = (children: React.ReactElement) =>
  html(createElement(LegalFrame, null, children));
const DOCS = { privacy: PRIVACY, terms: TERMS } as const;

function textOf(markup: string): string {
  return markup
    .replace(/<[^>]+>/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ");
}

/** The front door's pages, as a visitor reads them: both landings and the two policy pages. */
const FRONT_DOOR: Record<string, string> = {
  "/": html(createElement(Landing, {})),
  "/ko": html(createElement(Landing, { copy: LANDING_KO })),
  "/terms": page(createElement(LegalDocument, { doc: TERMS })),
  "/privacy": page(createElement(LegalDocument, { doc: PRIVACY })),
};

describe("each policy page", () => {
  for (const [name, doc] of Object.entries(DOCS))
    it(`${name}: Korean first, then English, each section with its own lang`, () => {
      const out = page(createElement(LegalDocument, { doc }));
      const ko = out.indexOf('<section class="lg-version" id="ko" lang="ko"');
      const en = out.indexOf('<section class="lg-version" id="en" lang="en"');
      expect(ko).toBeGreaterThan(-1);
      expect(en).toBeGreaterThan(ko);
      expect(out.match(/<h1\b/g)).toHaveLength(1);
    });

  it("has a page.tsx with its own canonical", async () => {
    for (const l of LEGAL_LINKS) {
      const mod = await import(`@/app/(marketing)${l.href}/page`);
      expect(mod.metadata.alternates.canonical).toBe(l.href);
      expect(typeof mod.default).toBe("function");
    }
  });

  it("are the only two: no pricing and no refund page", () => {
    expect(LEGAL_LINKS.map((l) => l.href)).toEqual(["/terms", "/privacy"]);
    for (const gone of ["pricing", "refund"])
      expect(existsSync(join(WEB, `src/app/(marketing)/${gone}`))).toBe(false);
  });
});

describe("privacy", () => {
  const text = textOf(html(createElement(LegalDocument, { doc: PRIVACY })));
  const officer = JSON.stringify(
    [...PRIVACY.ko.sections, ...PRIVACY.en.sections].filter((s) =>
      s.id.endsWith("-officer"),
    ),
  );

  it("names info@sikstack.com as the 개인정보 보호책임자's contact, not a person", () => {
    expect(text).toContain("개인정보 보호책임자");
    expect(officer).toContain("개인정보 보호책임자 연락처: info@sikstack.com");
    expect(officer).toContain("Privacy officer's contact: info@sikstack.com");
    expect(officer).not.toMatch(/성명|Name:|대표자|Representative|전화|Phone/);
  });

  it("places the host in Korea (Chuncheon), outside the transfers abroad", () => {
    expect(text).toContain("춘천");
    expect(text).toContain("Chuncheon");
    const transfers = (v: typeof PRIVACY.ko) =>
      JSON.stringify(v.sections.find((s) => s.id.endsWith("-transfer")));
    expect(transfers(PRIVACY.ko)).not.toContain("Oracle");
    expect(transfers(PRIVACY.en)).not.toContain("Oracle");
  });

  it("names the processors the code and deploy/ show", () => {
    for (const p of [
      "Cloudflare",
      "Resend",
      "Google LLC (Gemini API)",
      "Oracle",
    ])
      expect(text).toContain(p);
  });

  it("states the self-serve delete path and never promises a single-card delete (D7)", () => {
    expect(text).toContain("/account");
    expect(text).toContain("계정 삭제");
    expect(text).toContain("Delete account");
    expect(text).not.toMatch(/review card|리뷰 카드|single card/i);
  });
});

describe("terms", () => {
  const text = textOf(html(createElement(LegalDocument, { doc: TERMS })));

  it("speaks as sikstack, with info@sikstack.com as its contact", () => {
    expect(text).toContain("서비스는 sikstack이 운영합니다. 문의: info@sikstack.com");
    expect(text).toContain("sikstack runs the Service. Contact: info@sikstack.com");
  });

  it("says the Service costs nothing and is open to a few people through the waitlist", () => {
    expect(text).toContain("서비스 이용에는 요금이 없습니다");
    expect(text).toContain("대기자 명단");
    expect(text).toContain("The Service costs nothing to use");
    expect(text).toContain("through the waitlist");
  });

  it("holds acceptable use and the right to remove content", () => {
    expect(text).toContain("Acceptable use");
    expect(text).toContain("right to remove");
    expect(text).toContain("허용되지 않는 이용");
    expect(text).toContain("삭제 권한");
  });
});

describe("nothing sold, no company, one contact (walkthrough 2, 3)", () => {
  it("no front-door page names a plan, a price, a payment processor or a limit's figure", () => {
    for (const [path, out] of Object.entries(FRONT_DOOR)) {
      const t = textOf(out);
      expect(t, path).not.toMatch(
        /Pricing|Free plan|\bTeam\b|Paddle|Merchant of Record|환불|\$\d|₩\s?\d|\d+ MB\b/,
      );
      expect(out, path).not.toMatch(/href="\/(pricing|refund)"/);
    }
  });

  it("no front-door page carries a company's details: 상호, 대표자, 주소, 사업자등록번호, 통신판매업 or a phone", () => {
    for (const [path, out] of Object.entries(FRONT_DOOR)) {
      const t = textOf(out);
      expect(t, path).not.toMatch(
        /컴퍼니|상호|대표자|사업장|(?<!이메일 )주소:|Address:|사업자등록번호|Business registration|통신판매업|Mail-order|회사|Company|Representative/,
      );
      // A Korean phone number (the dispute committee's 1833 line is the government's, not ours).
      expect(t, path).not.toMatch(/\b0\d{1,2}-\d{3,4}-\d{4}\b|\+82-\d/);
      expect(out, path).not.toContain("tel:");
    }
  });

  it("every front-door page ends with Contact: info@sikstack.com beside Terms and Privacy", () => {
    for (const [path, out] of Object.entries(FRONT_DOOR)) {
      expect(out.match(/data-site-footer/g), path).toHaveLength(1);
      const foot = out.slice(out.indexOf("data-site-footer"));
      expect(textOf(foot), path).toContain("Contact: info@sikstack.com");
      expect(foot, path).toContain('href="mailto:info@sikstack.com"');
      expect(foot.indexOf('href="/terms"'), path).toBeGreaterThan(-1);
      expect(foot.indexOf('href="/privacy"'), path).toBeGreaterThan(
        foot.indexOf('href="/terms"'),
      );
    }
  });

  it("the footer sits after the landing's own footer, one insertion in landing.tsx", () => {
    for (const path of ["/", "/ko"]) {
      const landing = FRONT_DOOR[path];
      expect(landing.indexOf("data-site-footer")).toBeGreaterThan(
        landing.indexOf('class="lp-part lp-foot"'),
      );
    }
    const src = readFileSync(
      join(WEB, "src/sikstack/landing/landing.tsx"),
      "utf8",
    );
    expect(src.match(/<SiteFooter \/>/g)).toHaveLength(1);
  });

  it("the footer alone holds the two links and the contact, nothing else", () => {
    const t = textOf(html(createElement(SiteFooter))).trim();
    expect(t).toBe("이용약관 Terms 개인정보처리방침 Privacy 문의 Contact: info@sikstack.com");
  });
});

describe("the build and the deploy need no seller details (walkthrough 4)", () => {
  it("compose, the web image and the deploy scripts name no seller variable", () => {
    for (const path of [
      "compose.prod.yml",
      "web/Dockerfile",
      "deploy/deploy.sh",
      "deploy/oracle-production-deploy-remote.sh",
      "deploy/README.md",
    ])
      expect(read(path), path).not.toMatch(/SELLER|seller/);
  });
});

describe("old pricing and refund links land on the home page (walkthrough 1)", () => {
  it("answer a permanent redirect to /", async () => {
    const nextConfig = (await import("../next.config")).default;
    const rules = (await nextConfig.redirects?.()) ?? [];
    for (const source of ["/pricing", "/refund"])
      expect(rules).toContainEqual({ source, destination: "/", permanent: true });
  });
});

describe("the pages' numbers are the code's", () => {
  const number = (src: string, pattern: RegExp) => {
    const m = src.match(pattern);
    expect(m, String(pattern)).not.toBeNull();
    return Number(m![1]);
  };

  it("Privacy's backup retention is the backups' own: 7 on the server, 30 in the off-server copy", () => {
    const onServer = number(read("compose.prod.yml"), /BACKUP_KEEP: "(\d+)"/);
    const offServer = number(
      read("deploy/backup-pull.sh"),
      /SIKSTACK_BACKUP_KEEP:-(\d+)\}/,
    );
    const text = textOf(html(createElement(LegalDocument, { doc: PRIVACY })));
    expect(text).toContain(
      `kept ${onServer} days on the server and up to ${offServer} days in a separate copy`,
    );
    expect(text).toContain(`서버에 ${onServer}일, sikstack이 관리하는 별도 사본에 ${offServer}일까지`);
    expect(text).toContain(`backups until they roll off (up to ${offServer} days)`);
    expect(text).toContain(`백업(교체될 때까지, 최대 ${offServer}일)`);
    expect(text).not.toMatch(/deleted after 7 days|최대 7일\)/);
  });

  it("Privacy §5 names the email verification codes that go with the account", () => {
    const text = textOf(html(createElement(LegalDocument, { doc: PRIVACY })));
    expect(text).toContain("email verification codes and password-reset codes");
    expect(text).toContain("이메일 인증 코드와 비밀번호 재설정 코드");
  });
});

describe("crawlers find the pages", () => {
  it("the sitemap lists both, and neither /pricing nor /refund", async () => {
    const { default: sitemap } = await import("@/app/sitemap");
    const urls = (await sitemap()).map((e) => e.url);
    for (const l of LEGAL_LINKS)
      expect(urls.some((u) => u.endsWith(l.href))).toBe(true);
    expect(urls.filter((u) => /\/(pricing|refund)$/.test(u))).toEqual([]);
  });

  it("robots blocks none of them", async () => {
    const { default: robots } = await import("@/app/robots");
    const r = robots();
    const rules = Array.isArray(r.rules) ? r.rules : [r.rules];
    const disallow = rules.flatMap((x) =>
      Array.isArray(x.disallow) ? x.disallow : x.disallow ? [x.disallow] : [],
    );
    for (const l of LEGAL_LINKS)
      expect(disallow.some((d) => l.href.startsWith(d))).toBe(false);
  });

  it("llms.txt names both under Links, keeping Optional last", async () => {
    const { GET } = await import("@/app/llms.txt/route");
    const text = await GET().text();
    const links = text.slice(
      text.indexOf("## Links"),
      text.indexOf("## Optional"),
    );
    for (const l of LEGAL_LINKS)
      expect(links).toMatch(new RegExp(`\\(https?://[^)]+${l.href}\\)`));
    expect(text).not.toMatch(/\/(pricing|refund)\)/);
    expect(text.lastIndexOf("## ")).toBe(text.indexOf("## Optional"));
  });
});
