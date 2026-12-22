import type { Metadata } from "next";

import { LegacyNotice } from "@/components/reader/legacy-notice";
import { layerOn } from "@/lib/reader/layer";
import type { LoadedReader } from "@/lib/reader/load";
import { ChapterReader } from "@/sikstack/reader";
import { ChapterBody } from "@/sikstack/reader/body/body";
import "@/app/reader-aids.css";

import { ChapterReaderRoute } from "../../../../../../lib/reader-screens";
import { CHAPTER_PARAMS, loadSampleChapter, loadSampleLegacyChapter } from "../../../../../../lib/reader-data";
import { TIME_ZONE } from "../../../../../../lib/recording";

// A book's chapter in the Library's reader (P122's design), at production's address
// (`src/app/(public)/[org]/[project]/books/[book]/[chapter]/`): the page's own two branches (`page.tsx:158` the old
// html chapter's notice, `:185` the reader around `ChapterBody`) on the sample chapter, the second of its book's
// three, once per state (`lib/reader-screens.tsx`). No Listen: the design's root mounts none.
export const dynamicParams = false;

export function generateStaticParams() {
  return [CHAPTER_PARAMS];
}

export function generateMetadata(): Metadata {
  return { title: loadSampleChapter("member").view.title };
}

function chapter(reader: LoadedReader) {
  return (
    <ChapterReader
      key={`${reader.docId}:${reader.view.version}`}
      view={reader.view}
      notes={layerOn(reader)}
      listen={null}
      from={null}
      timeZone={TIME_ZONE}
    >
      <ChapterBody reader={reader} />
    </ChapterReader>
  );
}

export default function ChapterDesignPage() {
  const legacy = loadSampleLegacyChapter();
  return (
    <ChapterReaderRoute
      screens={{
        member: chapter(loadSampleChapter("member")),
        visitor: chapter(loadSampleChapter("visitor")),
        legacy: (
          <ChapterReader key={`${legacy.docId}:${legacy.view.version}`} view={legacy.view} from={null} timeZone={TIME_ZONE}>
            <LegacyNotice text={legacy.text} title={legacy.view.title} lang={legacy.view.lang} noun="chapter" />
          </ChapterReader>
        ),
      }}
    />
  );
}
