# The PR body

A reviewer reads the first screen to judge safety and their asks, then opens the diff; depth goes to the details comment or a repo doc.

## The skeleton

A team template keeps its headings and order; map this content onto them and add exactly one section, `## Review`, after the summary. With no template:

1. **Series line**, only in a series: `> Part k/n of <feature> · merges after <repo>#<n> · index: <link>`.
2. **`## Summary`:** what changes and why, one paragraph, at most 60 words.
3. **`## Review`**, on the first screen, its parts kept apart: **Please decide** (at most 3, numbered, each to a named reviewer, plain name, never `@`), **Please check** (at most 3, a file or area each), **Risks** (at most 3, each with its containment), **Before merging** (only for a deploy, migration, secret, env or timing step).
4. **`## What is changed`:** grouped by idea, never file by file; a visual where the rule below asks; **Tested:** 2–3 lines: what ran, its result, what did not run.
5. **`## Why`:** the background the diff cannot show (2–4 sentences, links) and at most 5 bold-lead decisions, each with the alternative and the reason.
6. **`## Related issue`:** `Closes #n`, `Refs …` or `None`, plus links to the details comment and any repo doc in the diff.

## Budgets

`pr check` measures them. Over one, move depth out; never squeeze words or drop the asks.

## The visual rule

- **Required** for a changed flow, a change across components, or more than 400 changed lines: one Mermaid diagram or a before/after table, with a one-sentence prose caption that stands without it (email and `gh pr view` show no Mermaid).
- **A changed user surface** gets its screenshots, before and after where it helps, linked from the `pr-assets` branch (`close.md`). None without a user-visible change.
- Small fixes stay plain text.

## Prose rules

- One idea per paragraph; terms defined at first use; shorter wins. The subject, never the records: no work log, no "not run" walls.
- Percentiles in lower case (`p95`).
- On a phase, each behaviour claim the body makes is an entry in `topics/review-record.json`'s `claims`: `body` (its file), `text` (the quote), `proof` (a file the branch changed or a test at the tip). `pr check`'s `claims=` fails a body without them.
- Language: the team's rule, else that of the repo's recent PRs. A port PR says "port of <link>; review only these differences".

## The writer

Only when the operator asks for it: draft, then run `sikstack-adapter write --context-file <ctx> --instruction "<polish; keep headings, links, code>" <draft> > <out> 2> <err>`; it can take minutes. Run it with `timeout: 600000`; if it moves to the background, read its output only after its finish notice. Use `<out>` only on exit 0 with a `usage=` line in `<err>`. Context: what, why and for whom, plus a phase's `intent.md` and `topics/walkthrough.md`, else the commit messages. Otherwise keep your draft and report the `reason=`. `pr check` judges either.
