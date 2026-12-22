"use client";

import type { ReactNode } from "react";

import { DEFAULT_READER_SETTINGS } from "@/lib/reader-cookie";
import { ReaderLoading, ReaderSegment } from "@/sikstack/reader";
import { DocumentLoading } from "@/sikstack/reader/document";

import { DESIGN_MARK } from "./mark";
import {
  CHAPTER_READER_STATES,
  DOCUMENT_READER_STATES,
  type ChapterReaderState,
  type DocumentReaderState,
  type PageStates,
} from "./page-states";
import { StatePage } from "./states";

/**
 * The Library's reader (P122's design), in the states its routes draw. The reader's text is a server component
 * (`ChapterBody`), so each route (`app/documents/[id]/page.tsx`, `app/[org]/[project]/books/[book]/[chapter]/page.tsx`)
 * draws the reader once per state and this client part shows the one the address names, inside the segment the
 * route's layout gives it (`ReaderSegment`: who reads, the display settings; `documents/[id]/segment.tsx`,
 * `[chapter]/layout.tsx`). Loading is the route's `loading.tsx`, drawn here.
 */
function ReaderRoute<K extends string>({
  states,
  screens,
  member,
}: {
  states: PageStates<K>;
  screens: Readonly<Record<K, ReactNode>>;
  /** Who reads in each state (the segment's `member`). */
  member: (state: K) => boolean;
}) {
  return (
    <StatePage states={states}>
      {(state: K) => (
        // `display: contents`: the mark for the production-exclusion check, with no box of its own.
        <div key={state} data-design={DESIGN_MARK} style={{ display: "contents" }}>
          <ReaderSegment member={member(state)} settings={DEFAULT_READER_SETTINGS}>
            {screens[state]}
          </ReaderSegment>
        </div>
      )}
    </StatePage>
  );
}

export function DocumentReaderRoute({
  screens,
}: {
  screens: Readonly<Record<Exclude<DocumentReaderState, "loading">, ReactNode>>;
}) {
  return (
    <ReaderRoute
      states={DOCUMENT_READER_STATES}
      screens={{ ...screens, loading: <DocumentLoading /> }}
      member={(state) => state !== "visitor"}
    />
  );
}

export function ChapterReaderRoute({
  screens,
}: {
  screens: Readonly<Record<Exclude<ChapterReaderState, "loading">, ReactNode>>;
}) {
  return (
    <ReaderRoute
      states={CHAPTER_READER_STATES}
      screens={{ ...screens, loading: <ReaderLoading /> }}
      member={(state) => state !== "visitor"}
    />
  );
}
