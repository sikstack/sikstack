# The PR body

One body per branch. Reviewers read the first screen (safety, their asks), then the diff; depth goes to the first comment or a doc.

## The skeleton

A team template keeps its headings and order: map this content onto them, adding only `## Review`, after the summary. With no template:

1. **Series line**, only in a series (an upper carved branch: its `series=` line): `> Part k/n of <feature> · merges after <repo>#<n> · index: <link>`.
2. **`## Summary`:** what changes and why, one paragraph, at most 60 words.
3. **`## Review`**, on the first screen, parts kept apart: **Please decide** (numbered, each to a named reviewer, plain name, never `@`), **Please check** (a file or area) and **Risks** (each contained), at most 3 each; **Before merging** only for a deploy, migration, secret, env or timing step.
4. **`## What is changed`:** grouped by idea, never file by file; a visual by the rule below; **Tested:** 2–3 lines: what ran, its result, what did not.
5. **`## Why`:** the background the diff cannot show (2–4 sentences, links) and at most 5 bold-lead decisions, each with its alternative and reason.
6. **`## Related issue`:** `Closes #n`, `Refs …` or `None`, a link to any repo doc in the diff, and "Details and screenshots: the first comment below" if one follows.

## The visual rule

- **Required** for a changed flow, a change across components, or over 400 changed lines: one Mermaid diagram or a before/after table, with a one-sentence caption that stands without it (email and `gh pr view` show no Mermaid).
- **A changed user surface** gets screenshots (a before where it helps) in the preview and the first comment, never the body.
- Small fixes: plain text.

## Prose rules

- `pr check` measures the budgets; over one, move depth out, never squeeze words or drop the asks.
- One idea per paragraph; terms defined at first use; shorter wins. The subject, never the records: no work log, no "not run" walls.
- Percentiles lower case (`p95`).
- An older-engine note is version-free ("an engine older than this release"), never a number: landing renumbers it.
- Language: the team's rule, else the repo's recent PRs'. A port PR says "port of <link>; review only these differences".

## The writer

Only on the operator's ask: draft, then run `sikstack-adapter write --context-file <ctx> --instruction "<polish; keep headings, links, code>" <draft> > <out> 2> <err>`; it takes minutes: run it with `timeout: 600000`; if it moves to the background, read its output only after its finish notice. Use `<out>` only on exit 0 with a `usage=` line in `<err>`. Context: what, why, for whom, and a phase's `intent.md` and `topics/walkthrough.md`, else the commit messages. Else keep your draft and report the `reason=`; `pr check` judges either.
