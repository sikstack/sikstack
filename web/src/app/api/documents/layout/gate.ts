import "server-only";

import { edgeAddress } from "@/lib/client-ip";
import { readKbApiEnv } from "@/lib/env";

// The gate both layout routes share (`POST /api/documents/layout` and `.../layout/render`). The route
// keeps no key logic of its own: the caller's bearer and the posted body go, as they came, to the API's own dry run,
// `POST /api/documents/check` (the same auth, `resolve_api_write`, and the same validation a publish meets). Only a
// 200 there lets the body be laid out; any other answer passes through, status and body. Nothing is read by id: the
// route lays out only what was posted.
//   - no `Authorization: Bearer …`        → 401, and the API is never asked
//   - not JSON                             → 415
//   - over MAX_BODY                        → 413 (the edge's own cap for a document write, `client_max_body_size 20m`)
//   - malformed JSON, or not a native body → 400 / 422
//   - the API unreachable                  → 502

/** The largest body taken: the edge's cap for a document write (a native chapter with its images, base64). */
export const MAX_BODY = 20 * 1024 * 1024;

/**
 * Every answer of both layout routes: never cached, and never rewritten on the way. `no-transform` keeps Cloudflare's
 * Email Address Obfuscation off the render page, which otherwise turns an address drawn in a diagram into its
 * "[email protected]" markup in the page `library render` shoots (deploy/sikstack.conf's layout location adds it at
 * the edge too).
 */
export const CACHE_CONTROL = "no-store, no-transform";

/** The column widths a render page (and the numbers) may ask for (px). */
const MIN_W = 200;
const MAX_W = 2000;
export const WIDTHS_RULE = `widths: up to 4 whole numbers of px, ${MIN_W} to ${MAX_W}, comma-separated`;

/** A layout route's `?widths=1152,612,358` (612,358 when absent), or null when it breaks `WIDTHS_RULE`. */
export function widthsOf(url: string): number[] | null {
  const raw = new URL(url).searchParams.get("widths");
  if (raw === null) return [612, 358];
  const list = raw.split(",").map((w) => Number(w));
  if (!list.length || list.length > 4) return null;
  if (!list.every((w) => Number.isInteger(w) && w >= MIN_W && w <= MAX_W))
    return null;
  return list;
}

const answer = (status: number, detail: string): Response =>
  Response.json(
    { detail },
    { status, headers: { "Cache-Control": CACHE_CONTROL } },
  );

export type Admitted =
  { ok: true; markdown: string } | { ok: false; response: Response };

/** The posted native body, once the API's check has admitted the caller and the document; else the answer to send. */
export async function admit(req: Request): Promise<Admitted> {
  const auth = req.headers.get("authorization") ?? "";
  if (!/^Bearer \S+$/.test(auth))
    return {
      ok: false,
      response: answer(
        401,
        "a Library key is required (Authorization: Bearer <key>)",
      ),
    };
  if (!(req.headers.get("content-type") ?? "").includes("application/json"))
    return { ok: false, response: answer(415, "send the document as JSON") };
  const declared = Number(req.headers.get("content-length") ?? "0");
  if (declared > MAX_BODY)
    return { ok: false, response: answer(413, "the body is too large") };
  const text = await req.text();
  if (Buffer.byteLength(text, "utf8") > MAX_BODY)
    return { ok: false, response: answer(413, "the body is too large") };
  let body: unknown;
  try {
    body = JSON.parse(text);
  } catch {
    return { ok: false, response: answer(400, "the body is not JSON") };
  }
  const rec =
    typeof body === "object" && body !== null && !Array.isArray(body)
      ? (body as Record<string, unknown>)
      : null;
  if (!rec || typeof rec.markdown !== "string" || rec.format !== "native")
    return {
      ok: false,
      response: answer(
        422,
        'only a native document is laid out: send the publish body with "format": "native"',
      ),
    };

  const base = readKbApiEnv().KB_API_BASE_URL.replace(/\/+$/, "");
  const address = edgeAddress(req.headers);
  let res: Response;
  try {
    res = await fetch(`${base}/api/documents/check`, {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        Authorization: auth,
        ...(address ? { "X-Real-IP": address } : {}),
      },
      body: text,
      cache: "no-store",
    });
  } catch {
    return {
      ok: false,
      response: answer(502, "the Library API did not answer"),
    };
  }
  if (res.status !== 200) {
    const raw = await res.text();
    return {
      ok: false,
      response: new Response(raw, {
        status: res.status,
        headers: {
          "Content-Type": res.headers.get("content-type") ?? "application/json",
          "Cache-Control": CACHE_CONTROL,
        },
      }),
    };
  }
  return { ok: true, markdown: rec.markdown };
}
