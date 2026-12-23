# Updating an open PR, and reopening a done phase

## The update step (any fix round on an open PR)

At the fix round's next would-pass: `git push`; rewrite the body where the fix changed what it says or shows (the operator's edit on GitHub taken into the file first; a changed screen's new pictures by `close.md`'s *Screenshots*), `pr check`, `gh pr edit <n> --body-file <body>`; re-record the PR's state, `pr record <P> --branch <b> --url <url>` (same URL); never a second `gh pr create`.

## Reopening a done phase

**One rule.** A change request on a phase whose pass is recorded (`done`, its PR open) always reopens it, its note saying whose: `team-reported: <what>` or `operator-reported: <what>`. Before the pass it is no reopen: `review --verdict changes_requested` (`close.md`).

On the operator's word, the orchestrator:

1. **Goes to the right checkout.**
   - **The phase's worktree still lives** (`close` stopped on red CI or `CHANGES_REQUESTED`): there, in place, with no `--worktree`, `--slug` or `--host-branch`.
   - **After teardown:** the default checkout, where `phase reopen` cuts a fresh worktree pair.
   - **At root:** where the PR branch is checked out (its record says not `done` on the default branch), by `git switch <branch>` at a slice boundary, or `git worktree add <sibling> <branch>` and `cd` there.
2. **Reopens it:** `sikstack pr sync <P>`, then `sikstack phase reopen <P> --note "<who>-reported: <what>"`. It refuses a PR closed without merging: `gh pr reopen <url>` first, then sync again (or `phase archive <P>`). **At root, commit the reopen with the fix round's first commit**, or root `phase scope` misses the fix.
3. **Runs the fix round there**, on the same branch (a team's request: `gh pr view <n> --json reviews,comments`; an operator's: their words or the failing checks), then a re-review.
4. **At its would-pass**, the update step; then the gate if required, and the close again (a team repo's PR, already Ready, is left for the team).
