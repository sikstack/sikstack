import type { Metadata } from "next";

import { renderDocument } from "@/components/reader/document-page";
import { withDocumentShare } from "@/sikstack/reader/document/with-phases";
import "@/app/reader-aids.css";

import { DocumentReaderRoute } from "../../../lib/reader-screens";
import {
  loadSampleDocument,
  loadSampleLegacyDocument,
  READER_ORG,
  SAMPLE_DOCUMENTS,
  SAMPLE_SHARE,
} from "../../../lib/reader-data";
import { TIME_ZONE } from "../../../lib/recording";

// A loose document in the Library's reader (P122's design), at production's address (`src/app/(public)/documents/[id]/`):
// production's own `renderDocument` (`DocumentReader` around `ChapterBody`) on the two sample documents, Korean
// (9001) and English (9002), once per state (`lib/reader-screens.tsx`). The segment's sheet (`reader-aids.css`) is
// imported as production's `segment.tsx` imports it.
export const dynamicParams = false;

export function generateStaticParams() {
  return SAMPLE_DOCUMENTS.map((d) => ({ id: String(d.id) }));
}

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  const loaded = loadSampleDocument(Number((await params).id), "member");
  return { title: loaded.kind === "reader" ? loaded.reader.view.title : "Document" };
}

export default async function DocumentDesignPage({ params }: { params: Promise<{ id: string }> }) {
  const id = Number((await params).id);
  const at = { from: null, org: READER_ORG.slug, timeZone: TIME_ZONE };
  return (
    <DocumentReaderRoute
      screens={{
        // A member's read carries the sharing switch (`withDocumentShare`); no Listen (the design's root mounts none).
        member: withDocumentShare(renderDocument(loadSampleDocument(id, "member"), at), { id, share: SAMPLE_SHARE }),
        visitor: renderDocument(loadSampleDocument(id, "visitor"), at),
        older: renderDocument(loadSampleDocument(id, "member", 2), at),
        legacy: renderDocument(loadSampleLegacyDocument(id), at),
      }}
    />
  );
}
