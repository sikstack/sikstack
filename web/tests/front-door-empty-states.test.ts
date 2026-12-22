import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

// P97-x6 (T2.8, T4.3): the first dashboard's empty states name the next step toward the plugin, what Review and org
// keys are for, and the Design list's empty state names the design stop, never the engine's own verb.

vi.mock("next/navigation", async (orig) => ({
  ...(await orig<object>()),
  useRouter: () => ({ refresh: vi.fn() }),
}));

const { ProjectsPanel } = await import("@/app/(app)/dashboard/projects-panel");
const { Keys } = await import("@/sikstack/frame/keys");
const { DesignListView } = await import("@/sikstack/design/list");

const text = (html: string) => html.replace(/<[^>]+>/g, "");
const none = async () => ({ ok: false as const, reason: "failed" as const });

describe("a new org's dashboard", () => {
  it("says the next step when there is no project: install the plugin, sik-mode in the repo, then link", () => {
    const html = renderToStaticMarkup(
      createElement(ProjectsPanel, { rows: [], create: none as never }),
    );
    expect(text(html)).toContain(
      "No projects yet. To see a repo’s work here, install the plugin, run /sikstack:sik-mode in the repo, then /sikstack:link.",
    );
    expect(html).toContain(
      '<a class="link" href="/#install">install the plugin</a>',
    );
    expect(text(html)).toContain(
      "Review, in the menu, brings back the quiz questions you answer while reading the Library.",
    );
  });

  it("says in the org keys' empty state that the plugin needs no key, and what a key is for", () => {
    const html = renderToStaticMarkup(
      createElement(Keys, {
        scope: "org",
        subject: "Personal",
        rows: [],
        mint: none as never,
        revoke: none as never,
      }),
    );
    expect(text(html)).toContain(
      "No org keys yet. The plugin needs none: a key lets your own scripts and services send documents and feedback to this org.",
    );
  });
});

describe("the Design list with no builds", () => {
  it("names the design stop and sik-mode, not design-publish", () => {
    const html = renderToStaticMarkup(
      createElement(DesignListView, { project: "p1", builds: [] }),
    );
    expect(text(html)).toContain(
      "No design builds yet. A phase’s design stop publishes them here: ask /sikstack:sik-mode in the linked repo for a change to how a page looks.",
    );
    expect(html).not.toContain("design-publish");
  });
});
