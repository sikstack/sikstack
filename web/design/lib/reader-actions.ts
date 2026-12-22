// The design build's `@/lib/reader/actions` (`next.config.ts` aliases it here): the reader's writes (a position, a
// quiz attempt, a highlight or note, a bookmark), with the same exports and the same answers, answered in the browser
// instead of by the server, which a static build cannot have. Every write is answered saved (made: nothing is kept
// past the page), so the reader's marks, quiz and Mark as finished can be tried on the design.
import type {
  AnnotationPatch,
  AnnotationResult,
  AnnotationWrite,
  BookmarkResult,
  BookmarkWrite,
  PositionResult,
  PositionWrite,
  QuizAttemptResult,
  QuizAttemptWrite,
} from "@/lib/reader/actions";

export type {
  AnnotationPatch,
  AnnotationResult,
  AnnotationWrite,
  BookmarkResult,
  BookmarkWrite,
  PositionResult,
  PositionWrite,
  QuizAttemptResult,
  QuizAttemptWrite,
};

const settle = () => new Promise((resolve) => setTimeout(resolve, 200));

export async function saveReaderPosition(input: PositionWrite): Promise<PositionResult> {
  void input;
  return { ok: true };
}

export async function saveQuizAttempt(input: QuizAttemptWrite): Promise<QuizAttemptResult> {
  void input;
  await settle();
  return { ok: true, attempt: 1 };
}

export async function saveAnnotation(input: AnnotationWrite): Promise<AnnotationResult> {
  void input;
  await settle();
  return { ok: true };
}

export async function editAnnotation(input: AnnotationPatch): Promise<AnnotationResult> {
  await settle();
  return { ok: true, review: !!input.review, card: input.review ? "active" : null };
}

export async function removeAnnotation(input: { id: string }): Promise<AnnotationResult> {
  void input;
  await settle();
  return { ok: true };
}

export async function saveBookmark(input: BookmarkWrite): Promise<BookmarkResult> {
  void input;
  await settle();
  return { ok: true };
}

export async function editBookmark(input: { id: string; label: string | null }): Promise<BookmarkResult> {
  void input;
  await settle();
  return { ok: true };
}

export async function removeBookmark(input: { id: string }): Promise<BookmarkResult> {
  void input;
  await settle();
  return { ok: true };
}
