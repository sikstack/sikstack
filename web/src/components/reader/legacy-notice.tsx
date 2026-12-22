/**
 * An old HTML explainer in the reader (P101). HTML explainers are retired: sikstack.com serves no user HTML,
 * so the reader never frames one. In the reader's own frame (`DocumentReader` or `ChapterReader`, as the text
 * would be) it shows a short notice, then the explainer's text as the server extracted it, one paragraph per
 * line, when it has any. Plain text only: nothing of the page's own markup, styles or scripts reaches here.
 *
 *   div.blocks-host > div.read[lang]
 *     aside.callout[role=note] > p.callout-kind + p      the notice
 *     p…                                                  the extracted text, when there is some
 */
export const LEGACY_NOTICE = {
  kind: "Old HTML explainer",
  body: (noun: "document" | "chapter", hasText: boolean) =>
    `This ${noun} was saved as an HTML explainer, a format sikstack no longer shows. ` +
    (hasText
      ? "Its text is below, without its layout or quizzes."
      : "It has no text to show."),
} as const;

/**
 * The explainer's lines as paragraphs, without the leading lines that only repeat the title (the page's
 * `<title>` and its `<h1>` both extract to one).
 */
export function legacyParagraphs(text: string | null, title: string): string[] {
  const lines = (text ?? "")
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line !== "");
  let start = 0;
  while (start < lines.length && lines[start] === title.trim()) start += 1;
  return lines.slice(start);
}

export function LegacyNotice({
  text,
  title,
  lang,
  noun,
}: {
  /** The extracted text (`LoadedLegacy.text`), or null. */
  text: string | null;
  title: string;
  lang: string;
  noun: "document" | "chapter";
}) {
  const paragraphs = legacyParagraphs(text, title);
  return (
    <div className="blocks-host" data-legacy-notice="">
      <div className="read" lang={lang}>
        <aside className="callout" role="note">
          <p className="callout-kind">{LEGACY_NOTICE.kind}</p>
          <p>{LEGACY_NOTICE.body(noun, paragraphs.length > 0)}</p>
        </aside>
        {paragraphs.map((p, i) => (
          <p key={i}>{p}</p>
        ))}
      </div>
    </div>
  );
}
