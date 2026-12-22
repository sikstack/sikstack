import { readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { llmsText } from "@/sikstack/seo/llms";

/**
 * The product is sikstack, and its terminal command is `sikstack library`: no user-visible copy
 * names `knowledge` as the product or a command (the old `knowledge` CLI is a one-release alias).
 * Code comments and the `@/lib/knowledge` API client keep the internal name; this walks only the
 * strings the content modules export, and `/llms.txt`.
 */

const CONTENT = fileURLToPath(new URL("../src/content/", import.meta.url));

/** Every `.ts` module under src/content, as an import path. */
function contentModules(dir = CONTENT, prefix = "@/content/"): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory()
      ? contentModules(`${dir}${e.name}/`, `${prefix}${e.name}/`)
      : e.name.endsWith(".ts")
        ? [`${prefix}${e.name.slice(0, -3)}`]
        : [],
  );
}

/** Every string reachable from a value: object and array members, and a function's answer to sample args. */
function strings(value: unknown, seen = new Set<unknown>()): string[] {
  if (typeof value === "string") return [value];
  if (value === null || typeof value !== "object") {
    if (typeof value !== "function") return [];
  }
  if (seen.has(value)) return [];
  seen.add(value);
  if (typeof value === "function") {
    try {
      const out = (value as (...a: unknown[]) => unknown)("x", "y", 2);
      return strings(out, seen);
    } catch {
      return [];
    }
  }
  return Object.values(value as object).flatMap((v) => strings(v, seen));
}

// "knowledge" as the product or a command: the bare wordmark, `knowledge <verb>`, the old CLI's names, or
// the product spoken of as "knowledge" (reach/sends to knowledge). Plain prose ("knowledge base") is not flagged.
const OLD =
  /^knowledge$|\bknowledge (init|login|signup|logout|whoami|config|guide|save|check|search|list|read|share|projects|usage)\b|knowledge-cli|knowledge-kb|(reach|to|·) knowledge\b/i;

describe("the product name in user-visible copy", () => {
  it("no content string names knowledge as the product or a command", async () => {
    const bad: string[] = [];
    for (const mod of contentModules()) {
      const m = (await import(mod)) as Record<string, unknown>;
      for (const s of strings(m)) if (OLD.test(s)) bad.push(`${mod}: ${s.slice(0, 120)}`);
    }
    expect(bad).toEqual([]);
  });

  it("/llms.txt names no old command", () => {
    const text = llmsText();
    expect(text).toContain("sikstack");
    expect(text).not.toMatch(OLD);
    expect(text).not.toMatch(/\bknowledge\b/i);
  });
});
