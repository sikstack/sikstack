import { Fragment, type ReactNode } from "react";

import type { LegalBlock, LegalDoc, LegalVersion } from "@/content/legal";

import { EmailLink } from "./email-link";

/** An email address or an https address in running text, made a link; everything else stays text. */
const LINKABLE = /(https:\/\/[^\s)]+[^\s).,]|[\w.+-]+@[\w-]+\.[\w.-]*\w)/g;

export function linkify(text: string): ReactNode[] {
  return text.split(LINKABLE).map((part, i) => {
    if (i % 2 === 0) return <Fragment key={i}>{part}</Fragment>;
    if (!part.startsWith("https://"))
      return <EmailLink key={i} address={part} />;
    return (
      <a key={i} className="link" href={part}>
        {part}
      </a>
    );
  });
}

function Block({ block }: { block: LegalBlock }) {
  if (typeof block === "string") return <p>{linkify(block)}</p>;
  if ("list" in block)
    return (
      <ul className="lg-list">
        {block.list.map((item) => (
          <li key={item}>{linkify(item)}</li>
        ))}
      </ul>
    );
  return (
    <div className="lg-table-wrap">
      <table className="lg-table">
        <thead>
          <tr>
            {block.table.head.map((h) => (
              <th key={h} scope="col">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {block.table.rows.map((row) => (
            <tr key={row.join("|")}>
              {row.map((cell, i) => (
                <td key={i} data-label={block.table.head[i]}>
                  {linkify(cell)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Version({ version }: { version: LegalVersion }) {
  const h = `lg-${version.lang}-title`;
  return (
    <section
      className="lg-version"
      id={version.lang}
      lang={version.lang}
      aria-labelledby={h}
    >
      <div className="center lg-prose">
        {version.lang === "ko" ? (
          <h1 className="lg-h1" id={h}>
            {version.title}
          </h1>
        ) : (
          <h2 className="lg-h1" id={h}>
            {version.title}
          </h2>
        )}
        <p className="meta">{version.effective}</p>
        {version.intro.map((p) => (
          <p key={p}>{linkify(p)}</p>
        ))}
        {version.sections.map((s) => (
          <section
            key={s.id}
            id={s.id}
            className="lg-section"
            aria-labelledby={`${s.id}-h`}
          >
            <h3 className="lg-h2" id={`${s.id}-h`}>
              {s.heading}
            </h3>
            {s.blocks.map((b, i) => (
              <Block key={i} block={b} />
            ))}
          </section>
        ))}
      </div>
    </section>
  );
}

/** A policy page's body: the Korean version, then the English one, each its own `lang` section. */
export function LegalDocument({ doc }: { doc: LegalDoc }) {
  return (
    <>
      <Version version={doc.ko} />
      <Version version={doc.en} />
    </>
  );
}
