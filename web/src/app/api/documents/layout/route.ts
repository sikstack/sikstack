import { measureDocument } from "@/lib/native/diagram-measure";

import { admit, CACHE_CONTROL, widthsOf, WIDTHS_RULE } from "./gate";

// `POST /api/documents/layout[?widths=1152,612,358]`: the drawn-layout numbers of a posted native document, for
// `library check` (and `save`, before it posts). Body: the publish body `POST /api/documents/check` takes. Key and
// body are admitted by that check (`./gate.ts`); then every top-level diagram block is laid out with the reader's
// own code and measured at each asked column, by default 612 and 358 px (`diagram-measure.ts`; the plugin asks for
// the broad 1152 too, so an older plugin, which shoots only 612 and 358, gets the columns it knows). It reads nothing
// by id and writes nothing. deploy/sikstack.conf routes this path to the web app (an `/api/` handler with no location
// reaches knowledge-api).
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function POST(req: Request): Promise<Response> {
  const widths = widthsOf(req.url);
  if (!widths)
    return Response.json(
      { detail: WIDTHS_RULE },
      { status: 400, headers: { "Cache-Control": CACHE_CONTROL } },
    );
  const admitted = await admit(req);
  if (!admitted.ok) return admitted.response;
  return Response.json(measureDocument(admitted.markdown, widths), {
    headers: { "Cache-Control": CACHE_CONTROL },
  });
}
