# Updating an open PR, and reopening a done phase

## The update step (any fix round on an open PR)

At the fix round's next would-pass: `git push` (never `--force`); rewrite the body if the fix changed what it says, `pr check`, `gh pr edit <n> --body-file <body>`; re-record the draft's state, `pr record <P> --branch <b> --url <url>` (the same URL); never a second `gh pr create`.

## Reopening a done phase

**One rule.** A change request on a phase whose pass is recorded (`done`, its PR open) always reopens it with `phase reopen`, its note saying whose: `team-reported: <what>` or `operator-reported: <what>`. Before the pass it is no reopen: `review --verdict changes_requested` (`close.md`).

On the operator's word, the orchestrator:

1. **The checkout first.** At root: work where the PR branch is checked out (its record says not `done` on the default branch): stay there, `git switch <branch>` at a slice boundary, or `git worktree add <sibling> <branch>` and `cd` there.
2. `sikstack pr sync <P>`, then `sikstack phase reopen <P> --note "<who>-reported: <what>"`; a carved repo: `--branch` the carved branch of the component the fix changes (`stack.md`); another carved repo is left out, on its `reopen_left=` line. **At root, commit the reopen with the fix round's first commit**, or root `phase scope` misses the fix.
3. The fix round there, on the same branch (a team's request: `gh pr view <n> --json reviews,comments`; an operator's: their words or the failing checks), then a re-review.
4. At its would-pass, the update step; then the gate if required, and the close again (a team repo's PR is already Ready, so the close leaves it for the team).
