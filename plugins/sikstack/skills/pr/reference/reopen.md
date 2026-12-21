# Updating an open PR, and reopening a done phase

## The update step (any fix round on an open PR)

At the fix round's next would-pass: `git push` (never `--force`); rewrite the body if the fix changed what it says, `pr check`, `gh pr edit <n> --body-file <body>`; re-record the PR's state, `pr record <P> --branch <b> --url <url>` (same URL); never a second `gh pr create`.

## Reopening a done phase

**One rule.** A change request on a phase whose pass is recorded (`done`, its PR open) always reopens it (`phase reopen`), its note saying whose: `team-reported: <what>` or `operator-reported: <what>`. Before the pass it is no reopen: `review --verdict changes_requested` (`close.md`).

On the operator's word, the orchestrator:

1. **The checkout first.**
   - **Live worktree phase (before teardown, e.g., `close` stopped on red CI or `CHANGES_REQUESTED`):** run `phase reopen` **in place inside that phase's active worktree** (no `--worktree`, `--slug`, or `--host-branch`; keeps the worktree and lease intact and cuts no second worktree).
   - **After teardown (or no live worktree):** run `phase reopen` from the default checkout (cuts a fresh worktree pair; a multi-repo host recovers the torn-down `host_branch` automatically).
   - **At root:** work where the PR branch is checked out (its record says not `done` on the default branch): stay there, `git switch <branch>` at a slice boundary, or `git worktree add <sibling> <branch>` and `cd` there.
2. `sikstack pr sync <P>`, then `sikstack phase reopen <P> --note "<who>-reported: <what>"`; a carved repo: `--branch` the carved branch of the component the fix changes (`stack.md`); another carved repo is left out, on its `reopen_left=` line. `phase reopen` refuses a PR synced as `closed` without merging: reopen it on GitHub first (`gh pr reopen <url>`), then run `sikstack pr sync <P>` (or `sikstack phase archive <P>`). **At root, commit the reopen with the fix round's first commit**, or root `phase scope` misses the fix.
3. The fix round there, on the same branch (a team's request: `gh pr view <n> --json reviews,comments`; an operator's: their words or the failing checks), then a re-review.
4. At its would-pass, the update step; then the gate if required, and the close again (a team repo's PR, already Ready, is left for the team).
