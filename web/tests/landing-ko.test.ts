import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { LANDING, LANDING_KO, type LandingCopy } from "@/content/marketing";
import { Landing } from "@/sikstack/landing/landing";
import { documentLang } from "@/sikstack/seo/lang";

// P97-x6 (decision D2): the Korean landing at `/ko`, its document language, its metadata, and the Korean README.
// The page and the README are read the way a reader meets them: the landing rendered to static markup, the README
// files as they are on disk.

const pathname = vi.hoisted(() => ({ value: "/" }));
vi.mock("next/navigation", async (orig) => ({
  ...(await orig<object>()),
  usePathname: () => pathname.value,
}));

const REPO_ROOT = join(__dirname, "..", "..");

function strings(value: unknown): string[] {
  if (typeof value === "string") return [value];
  if (Array.isArray(value)) return value.flatMap(strings);
  if (value && typeof value === "object")
    return Object.values(value).flatMap(strings);
  return [];
}

function render(copy?: LandingCopy) {
  const html = renderToStaticMarkup(createElement(Landing, { copy }));
  return {
    html,
    main: html.slice(html.indexOf("<main"), html.indexOf("</main>")),
  };
}

const sectionIds = (main: string) =>
  [
    ...main.matchAll(
      /<section class="lp-part"(?: id="([^"]+)")? aria-labelledby="([^"]+)"/g,
    ),
  ].map((m) => `${m[1] ?? ""}#${m[2]}`);
const headings = (main: string) =>
  [...main.matchAll(/<h[23][^>]*>([^<]+)<\/h[23]>/g)].map((m) => m[1]);

describe("the Korean landing's copy", () => {
  it("is LANDING's type: a missing or extra step, or a lost note, does not compile", () => {
    const steps = LANDING_KO.install.steps;
    // @ts-expect-error -- the second step carries the optional-email note (D12)
    const noNote: LandingCopy["install"]["steps"][1] = {
      n: "2",
      title: "",
      command: "",
      what: "",
    };
    // @ts-expect-error -- four steps, never five
    const five: LandingCopy["install"]["steps"] = [...steps, steps[0]];
    // @ts-expect-error -- a status stays a LandingStatus
    const status: LandingCopy["picture"]["workspace"]["phases"][0]["status"] =
      "busy";
    expect([noNote, five, status]).toHaveLength(3);
  });

  it("is Korean, and keeps the English page's links and commands", () => {
    expect(LANDING_KO.lang).toBe("ko");
    expect(LANDING_KO.install.steps.map((s) => s.command)).toEqual(
      LANDING.install.steps.map((s) => s.command),
    );
    expect(LANDING_KO.install.link.command).toBe(LANDING.install.link.command);
    const links = (c: LandingCopy) =>
      strings(c).filter((w) => w.startsWith("https://"));
    expect(links(LANDING_KO)).toEqual(links(LANDING));
    for (const w of [
      LANDING_KO.hero.title,
      LANDING_KO.hero.lede,
      LANDING_KO.install.costs,
      LANDING_KO.install.noAccount,
      LANDING_KO.library.text,
      LANDING_KO.feedback.text,
    ])
      expect(w).toMatch(/[가-힣]/);
  });

  it("says no price, no plan name and no pricing page (D3, D9; nothing is sold)", () => {
    expect("pricing" in LANDING_KO.header).toBe(false);
    const words = strings(LANDING_KO);
    expect(
      words.filter((w) =>
        /\$\s?\d|₩|€|£|원\/|월 \d|\/pricing|\bcap\b/i.test(w),
      ),
    ).toEqual([]);
    expect(
      words.filter((w) => /\b(pro|max|team|enterprise)\b/i.test(w)),
    ).toEqual([]);
    // The waitlist is named once: the install's cost line, as the English page's.
    expect(words.filter((w) => /대기|waitlist|가입이 열/i.test(w))).toEqual([LANDING_KO.install.costs]);
  });
});

describe("/ko renders every section of the English landing, in Korean", () => {
  const en = render();
  const ko = render(LANDING_KO);

  it("draws the same sections in the same order, each headed in Korean where the English is not a product name", () => {
    expect(sectionIds(ko.main)).toEqual(sectionIds(en.main));
    expect(sectionIds(ko.main)).toHaveLength(7);
    expect(headings(ko.main)).toHaveLength(headings(en.main).length);
    expect(headings(ko.main)).toContain("Claude Code에 sikstack 설치하기");
    expect(headings(ko.main)).toContain("오픈 소스");
  });

  it("links the same issues, pull requests and CONTRIBUTING.md as the English page, in Korean", () => {
    const ways = (main: string) =>
      [
        ...main.matchAll(
          /<li><a class="link link-row" href="([^"]+)"[^>]*>([^<]+)<\/a><\/li>/g,
        ),
      ].map((m) => [m[1], m[2]]);
    const repo = LANDING.footer.github.href;
    expect(ways(ko.main)).toEqual([
      [`${repo}/issues`, "이슈 열기"],
      [`${repo}/pulls`, "풀 리퀘스트 열기"],
      [`${repo}/blob/main/CONTRIBUTING.md`, "CONTRIBUTING.md 읽기"],
    ]);
    expect(ways(ko.main).map((w) => w[0])).toEqual(
      ways(en.main).map((w) => w[0]),
    );
  });

  it("marks its root ko, the English page's en", () => {
    expect(ko.html).toMatch(/^<div lang="ko" class="ui"/);
    expect(en.html).toMatch(/^<div lang="en" class="ui"/);
  });

  it("says what it needs and costs, and the Library's prerequisite (D9, T2.12)", () => {
    expect(ko.main).toContain(
      '<p>Claude Code(로그인한 상태), <span class="lp-code-inline">git</span>, <span class="lp-code-inline">python3</span> 3.8 이상이 필요합니다.</p>',
    );
    expect(ko.main).toContain(`<p>${LANDING_KO.install.costs}</p>`);
    expect(ko.main).toContain("sikstack.com은 지금 대기자 명단을 통해 소수에게만 열려 있습니다.");
    const lib = ko.main.slice(
      ko.main.indexOf('id="library"'),
      ko.main.indexOf('id="feedback"'),
    );
    expect(lib).toContain(
      '<span class="lp-code-inline">sikstack library login</span>을 실행해야 합니다.',
    );
    expect(ko.main).toContain(LANDING_KO.install.steps[1].note);
    expect(ko.main).toContain("/sikstack:link");
  });

  it("keeps the hero's one primary action the install", () => {
    const hero = ko.main.slice(0, ko.main.indexOf("</section>"));
    expect(hero).toContain(
      '<a class="btn btn-primary" href="#install">플러그인 설치</a>',
    );
    expect(ko.main.match(/btn-primary/g)).toHaveLength(1);
  });

  it("draws no internal phase id or real project in its pictures", () => {
    expect(ko.main).not.toMatch(/\bP\d+(-[a-z0-9]{2,4})?\b/);
    expect(ko.main).not.toContain("platform");
  });
});

describe("the language switch: each landing links the other once, named in its own language", () => {
  const link = (html: string) =>
    [
      ...html.matchAll(
        /<a class="lp-link" hrefLang="([a-z]+)" lang="([a-z]+)" href="([^"]+)">([^<]+)<\/a>/g,
      ),
    ].map((m) => [m[1], m[2], m[3], m[4]]);

  it("is 한국어 to /ko on the English page and English to / on the Korean one", () => {
    expect(link(render().html)).toEqual([["ko", "ko", "/ko", "한국어"]]);
    expect(link(render(LANDING_KO).html)).toEqual([
      ["en", "en", "/", "English"],
    ]);
  });
});

describe("the document's language", () => {
  it("is ko on /ko alone", () => {
    expect(documentLang("/ko")).toBe("ko");
    expect(documentLang("/ko/")).toBe("ko");
    for (const p of [
      "/",
      "/dashboard",
      "/login",
      "/kor",
      "/ko/x",
      "/@acme/lab/notes",
      null,
    ])
      expect(documentLang(p), String(p)).toBe("en");
  });

  it("is the root layout's <html lang>, from the path", async () => {
    const { DocumentHtml } = await import("@/sikstack/seo/document-html");
    const html = () =>
      renderToStaticMarkup(
        createElement(DocumentHtml, { className: "f" }, createElement("body")),
      );
    pathname.value = "/ko";
    expect(html()).toMatch(/^<html class="f" lang="ko">/);
    pathname.value = "/dashboard";
    expect(html()).toMatch(/^<html class="f" lang="en">/);
    const layout = readFileSync(
      join(__dirname, "../src/app/layout.tsx"),
      "utf8",
    );
    expect(layout).toContain("<DocumentHtml");
    expect(layout).not.toMatch(/^\s*<html\b/m);
  });
});

describe("the landings' metadata", () => {
  const languages = { en: "/", ko: "/ko", "x-default": "/" };

  it("gives /ko a Korean title and description, its own canonical and both languages", async () => {
    const { metadata } = await import("@/app/(marketing)/ko/page");
    expect(metadata.title).toEqual({ absolute: LANDING_KO.meta.title });
    expect(metadata.description).toBe(LANDING_KO.meta.description);
    expect(metadata.alternates).toEqual({ canonical: "/ko", languages });
    expect(metadata.openGraph).toMatchObject({ url: "/ko", locale: "ko_KR" });
  });

  it("keeps / English, its canonical /, and names both languages", async () => {
    const { metadata } = await import("@/app/(marketing)/layout");
    expect(metadata.title).toEqual({ absolute: LANDING.meta.title });
    expect(metadata.alternates).toEqual({ canonical: "/", languages });
    expect(metadata.openGraph).not.toHaveProperty("locale");
  });
});

describe("README.ko.md mirrors README.md", () => {
  const en = readFileSync(join(REPO_ROOT, "README.md"), "utf8");
  const ko = readFileSync(join(REPO_ROOT, "README.ko.md"), "utf8");
  const sections = (t: string) =>
    t.split("\n").filter((l) => l.startsWith("## "));
  const blocks = (t: string) =>
    t.split("\n").filter((l) => l.startsWith("    "));

  it("has every section, the same code blocks and the same links", () => {
    expect(sections(ko)).toHaveLength(sections(en).length);
    expect(blocks(ko)).toEqual(blocks(en));
    const urls = (t: string) =>
      [...t.matchAll(/\]\(([^)]+)\)|<(https:[^>]+)>/g)].map(
        (m) => m[1] ?? m[2],
      );
    expect(urls(ko).filter((u) => u !== "README.md")).toEqual(
      urls(en).filter((u) => u !== "README.ko.md"),
    );
  });

  it("links the other on its first lines", () => {
    expect(en.split("\n").slice(0, 4)).toContain("[한국어](README.ko.md)");
    expect(ko.split("\n").slice(0, 4)).toContain("[English](README.md)");
  });

  it("says the waitlist sentence exactly when README.md says it", () => {
    expect(ko.includes("새 계정은 대기자 명단에서 시작합니다.")).toBe(
      en.includes("New accounts start on a waitlist."),
    );
  });
});
