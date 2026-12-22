import { StackTable } from "@/sikstack/feedback";
import { Badge, Status } from "@/sikstack/ui";
import { at } from "@/lib/feedback/format";

import { DESIGN } from "@/content/design";
import {
  designHref,
  groupBuildChains,
  recordingWord,
  roundTitle,
  shortCommit,
  type DesignBuild,
} from "./model";

/**
 * The project's Design list (P77, next version for P170-v1): the head (`h1` Design, the round count at its end),
 * then one panel holding grouped version chains newest first, in Feedback's table that stacks under 48em. Each row
 * leads with its human-readable round title (linking to the newest version in the chain, falling back to
 * `Build <short commit>` when untitled), secondary commit/dirty metadata, version indicator (`v3` for multi-version
 * chains, `v1` for single-version rounds), branch, recording, sharing state and latest publish time. Read only.
 */
export interface DesignListViewProps {
  project: string;
  builds: readonly DesignBuild[];
  /** The reader's zone and clock, for `Published`. */
  timeZone?: string;
  now?: number;
}

export function DesignListView({ project, builds, timeZone, now }: DesignListViewProps) {
  const c = DESIGN.columns;
  const rows = groupBuildChains(builds);
  return (
    <div className="column">
      <header className="page-top">
        <div className="page-head">
          <h1>{DESIGN.title}</h1>
          {rows.length > 0 ? <p className="meta">{DESIGN.count(rows.length)}</p> : null}
        </div>
      </header>
      <section className="panel" aria-label={DESIGN.title}>
        {rows.length === 0 ? (
          <div className="block">
            <p className="block-text">
              {DESIGN.none.before}
              <code className="mono design-command">{DESIGN.none.command}</code>
              {DESIGN.none.after}
            </p>
          </div>
        ) : (
          <StackTable className="design-builds">
            <thead>
              <tr>
                <th scope="col">{c.round}</th>
                <th scope="col">{c.version}</th>
                <th scope="col">{c.branch}</th>
                <th scope="col">{c.recording}</th>
                <th scope="col">{c.share}</th>
                <th scope="col" className="num">
                  {c.published}
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ build: b, version }) => {
                const title = roundTitle(b);
                const commit = shortCommit(b.commit);
                return (
                  <tr key={b.id}>
                    <td className="has-control is-main">
                      <div className="design-build">
                        {/* A plain link, a full page load: the viewer's CSP, which lets it frame the build, is the
                            document's, and a client-side navigation would keep this list's (`@/lib/csp`). */}
                        <a
                          className={title.fallback ? "link-strong mono" : "link-strong"}
                          href={designHref(project, b.id)}
                        >
                          {title.text}
                        </a>
                        {!title.fallback && commit ? (
                          <span className="mono meta design-commit">{commit}</span>
                        ) : null}
                        {b.dirty ? <Badge>{DESIGN.dirty}</Badge> : null}
                      </div>
                    </td>
                    <td className="nowrap design-ver-cell">
                      {version.total > 1 ? (
                        <Badge
                          className="is-ink"
                          aria-label={DESIGN.version.countLabel(version.n, version.total)}
                        >
                          {DESIGN.version.short(version.n)}
                        </Badge>
                      ) : (
                        <span
                          className="dim"
                          aria-label={DESIGN.version.countLabel(version.n, version.total)}
                        >
                          {DESIGN.version.short(version.n)}
                        </span>
                      )}
                    </td>
                    <td className="stack-wrap">{b.branch ?? "—"}</td>
                    <td>{b.private ? <Badge>{DESIGN.private}</Badge> : recordingWord(b)}</td>
                    {b.share.on ? (
                      <td className="nowrap design-sharing">
                        <Status state="live">{DESIGN.shared}</Status>
                      </td>
                    ) : (
                      <td className="nowrap dim design-sharing">{DESIGN.notShared}</td>
                    )}
                    <td className="num dim to-end">
                      <time dateTime={b.published_at}>{at(b.published_at, { timeZone, now })}</time>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </StackTable>
        )}
      </section>
    </div>
  );
}
