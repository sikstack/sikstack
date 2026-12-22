---
name: pr
description: "Write, check, open and close a phase's pull requests under PR rule v1: one body per recorded branch, measured by pr check, opened as a draft when the review passes, made Ready and landed on the operator's accept."
allowed-tools: Bash(git status:*), Bash(git diff:*), Bash(git log:*), Bash(git branch --show-current), Bash(git branch --list:*), Bash(git rev-parse:*), Bash(git check-attr:*), Bash(gh pr view:*), Bash(gh pr list:*), Bash(gh pr checks:*), Bash(gh api repos/*/community/profile), Bash(sikstack next), Bash(sikstack pr check:*), Bash(sikstack pr team), Read, Write, Edit, Glob, Grep
user-invocable: false
---

# pr

A phase that changes product files works on **one branch per repo it changed**, **one PR each**. Callers read this file by path:

- the review's executor: *Write and check* below, then it hands back;
- the orchestrator: `reference/close.md`, **the close**, from the review's would-pass (the drafts open) through the operator's accept to the phase's end;
- the operator asking in words ("open a PR for this"), for a change made outside a phase: steps 2 and 3 below, the body in a scratch file, checked by `sikstack pr check --body <file> [--base <branch>] [--branch <b>] [--limit <n>]`; then their ask is the word to push it and open the PR. It lands on their word, by the repo's custom, or `sikstack pr land <url>` when the branch moved a release.

**A draft opens on the operator's standing word; Ready and the merge wait for their `accept`.** A later push to an open PR has their word for a fix round, a base or stack merge, or a change they asked for. A repo recorded `team` (`sikstack pr team`) opens nothing before their word. Waiving the PR (`pr record <P> --waive --note "why"`) is the only opt-out.

## Write and check (the review's body step)

1. **Find the branches** (`next`'s `pr_branch=` lines); write one body per branch.
2. **Read the team rules live**: PR templates (`.github/pull_request_template.md`, `.github/PULL_REQUEST_TEMPLATE/`, the root and `docs/` copies), `CONTRIBUTING*` and `CODEOWNERS`, tracked `AGENTS.md` / `CLAUDE.md` lines and agent skills about PRs (`.agents/skills/*/SKILL.md`, the repo's own `.claude/skills/*/SKILL.md`) and `gh api repos/<owner>/<repo>/community/profile`. **The team wins where it speaks** (headings, title, language, trailers, merge method, a size limit); ours fills the gaps (the budgets, `## Review`, draft-first, the series line). A conflict goes on the "decided as drawn" list.
3. **Write the body** to `topics/pr-body[-<repo>].md` (`--<branch slug>` added once a repo records two branches), depth to `topics/pr-details…`, from the walkthrough as run, the final diff and the decisions, by `reference/body.md`.
4. **Check it.** `sikstack pr check <P> [--repo <name>] [--branch <b>] [--limit <n>]` until `pr_check=pass`. Only a `warn` the body causes (`leak_warn=`, `review_heading=`) or `size_over=`, each justified, may end at `warn`; `body=missing` never does. Never pad, abbreviate or game the counts.

## Beyond the body

- **GitHub refuses the push or the PR**, or takes no drafts, or a stack opens: `reference/open.md`.
- **A phase stacked on an open PR:** `reference/stack.md`. **Changes after the phase is done**: `reference/reopen.md`.
- **Review replies** answer the point raised and link the fixing commit. Names, in a body too, are plain text, never `@`.
