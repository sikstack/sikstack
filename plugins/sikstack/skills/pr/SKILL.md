---
name: pr
description: "Write, check, preview, open and close a phase's pull requests under PR rule v1: one body per recorded branch, measured by pr check, previewed privately when the review passes, opened as plain PRs on the operator's accept."
allowed-tools: Bash(git status:*), Bash(git diff:*), Bash(git log:*), Bash(git branch --show-current), Bash(git branch --list:*), Bash(git rev-parse:*), Bash(git check-attr:*), Bash(gh pr view:*), Bash(gh pr list:*), Bash(gh pr checks:*), Bash(gh api repos/*/community/profile), Bash(sikstack next), Bash(sikstack pr check:*), Bash(sikstack pr rules), Bash(sikstack pr team), Read, Write, Edit, Glob, Grep
user-invocable: false
---

# pr

A phase that changes product files works on **one branch per repo it changed**, carved into **one per component** where the repo has a `pr components` record (`reference/stack.md`), **one PR each**. This skill writes and checks the bodies; `reference/close.md` is **the close**: each branch's private preview when the review passes, its opening on the operator's accept, then the engine's `close <P>`, step by step to the last commit. Callers read this file by path:

- the review's executor: *Write and check* below, then it hands back;
- the orchestrator: `reference/close.md`, from the review's would-pass to the phase's end;
- the operator asking in words ("open a PR for this"), for a change made outside a phase: steps 2 and 3 below, the body in a scratch file, checked by `sikstack pr check --body <file> [--base <branch>] [--branch <b>] [--limit <n>]`.

**Nothing reaches GitHub before the operator's word**: the run previews each branch privately (`sikstack pr preview <P> --check` says first, read-only, whether it will reach the Library and why not); their `accept` pushes it and opens a plain PR from the previewed body; waiving the PR (`pr record <P> --waive --note "why"`) is the only opt-out.

## Write and check (the review's body step)

1. **Find the branches** (`next`'s `pr_branch=` lines, the carved ones once `pr carve` ran); write one body per branch. Until the branches open, fixes and the base go on the working branch, then a re-carve; after, on the carved branches (`reference/stack.md`).
2. **Read the team rules live**: PR templates (`.github/pull_request_template.md`, `.github/PULL_REQUEST_TEMPLATE/`, the root and `docs/` copies), `CONTRIBUTING*` and `CODEOWNERS`, tracked `AGENTS.md` / `CLAUDE.md` lines and agent skills about PRs (`.agents/skills/*/SKILL.md`, the repo's own `.claude/skills/*/SKILL.md`), `gh api repos/<owner>/<repo>/community/profile`, and the decided conflicts (`pr rules`, bare). **The team wins where it speaks** (headings, title, language, trailers, merge method, a size limit); ours fills the gaps (the budgets, `## Review`, preview-first, the series line). An undecided conflict goes on the "decided as drawn" list; the operator's answer is recorded with `pr rules --rule … --choice team|ours` (for `pr check` to omit `## Review`, `--rule` records explicit heading/section wording such as `"no ## Review"`, `"no Review section"`, `"no Review heading"`, or `"no-review-heading"`, and polarity is strictly `--choice team` to omit vs `--choice ours` to keep, never negated English `--rule` text).
3. **Write the body** to `topics/pr-body[-<repo>].md` (`--<branch slug>` added once a repo records two branches), depth to `topics/pr-details…`, from the walkthrough as run, the final diff and the decisions, by `reference/body.md`.
4. **Check it.** `sikstack pr check <P> [--repo <name>] [--branch <b>] [--limit <n>] [--title <t>]` until `pr_check=pass`. Only a `warn` the body causes (`leak_warn=`, `review_heading=`), `size_over=`, `component_warn=` or `scope_warn=`, each justified, may end at `warn`; `body=missing` never does, and a `component_fail=` (a strict record) is never justified: carve it (`reference/stack.md`). Never pad, abbreviate or game the counts.

## Beyond the body

- **A PR asked for mid-phase:** `read-code` first, its fixes, then its preview; it opens on the operator's word (`reference/close.md`).
- A body's names are plain text, never `@`.
- **If GitHub refuses the push or the PR**, stop for the operator; never `--force`, never a second `gh pr create` (`reference/open.md`).
- **A phase stacked on an open PR:** `reference/stack.md`. **Changes after the phase is done**: `reference/reopen.md`.
- **Review replies** stay at most five lines and link the fixing commit.
