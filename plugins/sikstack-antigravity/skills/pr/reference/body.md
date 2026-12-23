# The PR body

One body per branch. Any agent can explain the diff on demand, so the body carries only what the operator must decide and what was proven.

## The template

````markdown
> **Asked:** "<the operator's words, cut to the ask>"

**Now:** <what is different for the person using it, 1-3 sentences>

## Your call
1. <the decision, and what each answer costs> **Recommended: <answer>.**

## Proof
| Should be true | Shown by | Result |
|---|---|---|
| <a claim the operator cares about> | <the run, test or screenshot> | <what it showed> |

**Not proven:** <what no run showed, and why>

## If it goes wrong
- **Reaches:** <who or what it touches, and when>
- **Undo:** <the exact way back, or that there is none>

## Worth reading yourself
- `<path>`: <why a person should look>

<details><summary>For the next agent</summary>

<decisions with the option each one beat, constraints, what was tried and dropped>
</details>
````

## What it does not show

- **An empty section is left out.** When nothing needs the operator, `## Your call` holds one line that says so.
- **No claim without a run.** Each Proof row names a run that was made and still holds at the branch's tip; anything else goes under **Not proven**. `pr check` measures form only: whether the run was made is the review's to check.
- **Risk decides how much the operator reads.** Now and Proof are enough for a routine change; Worth reading yourself comes in when it touches data, money, sign-in or what cannot be undone.
- **A changed screen's pictures**, before and after, stand right under Now, each `![<surface>, before](<file>)` by file name alone until `close.md`'s *Screenshots* puts its link there.
- **One PR is one thing that can be undone alone**, never split by line count (a team's own size limit aside).
- **On a public repo** (`gh repo view --json visibility`) Asked restates the ask in plain English instead of quoting it, and the body names no other project, person or private path.
- **Two more lines, when they apply:** a series opens with `> Part k/n of <feature> · merges after <repo>#<n> · index: <link>`, above Asked; `Closes #n` comes last, outside the fold.
- **A team's template** keeps its headings and order: map this content onto them.

## Prose rules

- Over a budget of `pr check`, move detail into the fold, then cut; never squeeze words or drop a decision.
- One idea per paragraph; terms defined at first use; shorter wins. The subject, never the records: no work log.
- Percentiles lower case (`p95`).
- An older-engine note is version-free ("an engine older than this release"), never a number: landing renumbers it.
- Language: the team's rule, else the repo's recent PRs'. A port PR says "port of <link>; review only these differences".

## The writer

Only on the operator's ask: draft, then run `sikstack-adapter write --context-file <ctx> --instruction "<polish; keep headings, links, code>" <draft> > <out> 2> <err>`; it takes minutes: run it with `timeout: 600000`; if it moves to the background, read its output only after its finish notice. Use `<out>` only on exit 0 with a `usage=` line in `<err>`. Context: what, why, for whom, and a phase's `intent.md` and `topics/walkthrough.md`, else the commit messages. Else keep your draft and report the `reason=`; `pr check` judges either.
