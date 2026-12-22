import type { LibraryRow } from "@/app/(app)/projects/[projectId]/model";
import type { UsageFigures } from "@/sikstack/frame/usage";

import { RECORDING } from "./recording";

/**
 * Project home's made data (P89-v2.S1's design): the design records no Library listing and no usage, so the Library
 * panel's rows, the usage figures and the 30-day trend are made here. The Workspace panel and the Feedback panel
 * read the recording (its workspace; its three pieces of feedback, through production's `feedbackRows`).
 */
const project = encodeURIComponent(RECORDING.workspace.project);

export const LIBRARY_ROWS: LibraryRow[] = [
  {
    key: "d1",
    title: "How the agenda becomes phases",
    lang: "en",
    book: false,
    sub: null,
    subLang: undefined,
    length: "6 min",
    date: "2026-11-19",
    href: `/projects/${project}/library/d1`,
  },
  {
    key: "b1",
    title: "The sample product handbook",
    lang: "en",
    book: true,
    sub: null,
    subLang: undefined,
    length: "9 chapters",
    date: "2026-11-17",
    href: `/projects/${project}/library/b1`,
  },
  {
    key: "d2",
    title: "내보내기 버튼의 이름",
    lang: "ko",
    book: false,
    sub: null,
    subLang: undefined,
    length: "3 min",
    date: "2026-11-12",
    href: `/projects/${project}/library/d2`,
  },
];

export const LIBRARY_TOTAL = 14;

export const USAGE: UsageFigures = { docs30: 9, searches30: 212, deleted30: 1, docs: LIBRARY_TOTAL };

/** Thirty days of searches, the last on the recording's day. */
export const TREND = {
  series: [3, 5, 2, 8, 6, 4, 9, 7, 5, 11, 6, 3, 4, 8, 10, 7, 6, 12, 9, 5, 4, 7, 8, 6, 9, 11, 7, 5, 6, 4],
  lastDay: RECORDING.now.slice(0, 10),
};
