# The close

The orchestrator runs it, never an executor: the drafts open when the review would pass, and at the operator's `accept` the engine's `close <P>` walks the rest, in order.

## Open the drafts, when the review passes

The review would pass and every body passes `pr check`. With no stop and no word, per recorded branch, bottom-up in a stack or series. **Carved branches** (`stack.md`) open after the pass instead, as the guard holds their push until it (the carve runs before these steps, never after): `review <P> --verdict pass` (after `gate clear` on a gated phase), these steps, then each one's CI read to the end (`gh pr checks <n> --watch --fail-fast`) before `close`, whose ready step comes first; red: `phase reopen` on the operator's word (`reopen.md`).

1. `git push -u origin <b>`, never `--force`.
2. `gh pr create --draft --base <base> --head <b> --title "<title>" --body-file <body>`: that branch's own body (`../SKILL.md` step 3). `<base>` exactly as `pr_branch=` prints it (a branch name, never `origin/…`); the title an imperative "what" in the repo's convention, no phase or slice IDs. A refusal: `open.md`.
3. A details file: `gh pr comment <n> --body-file <details>`, point the body's details link at that comment's URL, re-run `pr check`, then `gh pr edit <n> --body-file <body>`.
4. `sikstack pr record <P> [--repo <name>] --branch <b> --url <url>`. A cross-repo series also updates the wave index in its first PR.
5. **Read the CI:** `gh pr checks <n>` (exit 8: pending). Red (`fail` or `cancel`) becomes a fix round **before the gate opens**, never after the accept: `review <P> --verdict changes_requested --note "operator-reported: CI red: <checks>"`, fix slices, `reopen.md`'s update step. Pending: open the gate and wait with `gh pr checks <n> --watch --fail-fast` while the operator walks. No checks: say "no CI checks". A carved branch is built alone only here.

**Screenshots**, only for a phase that changed a user surface, before that branch's push:

- capture each changed surface with `playwright-cli` (`screenshot --filename=<dir>/<surface>-after.png`, a before where it helps) outside every repo;
- push them to the repo's orphan **`pr-assets`** branch, one folder per PR named by its head branch (`/` as `-`), from a throwaway worktree, so no image enters the product tree: `git fetch origin pr-assets`; then `git worktree add -B pr-assets <tmp> origin/pr-assets`, or `git worktree add --orphan -b pr-assets <tmp>` when the fetch found none; copy the images into `<tmp>/<folder>/`; `git -C <tmp> add <folder>`; `git -C <tmp> commit -m "docs: screenshots for <b>"`; `git -C <tmp> push origin pr-assets` (never `--force`); note `git -C <tmp> rev-parse HEAD` as `<sha>`; `git worktree remove <tmp>`;
- link each as `![<surface>, after](../blob/<sha>/<folder>/<file>.png?raw=true)`: pinned to the commit, it renders for anyone who can read the repo, a private one included.

Then the walkthrough lines (each URL, what to read on GitHub, the CI state) open `gate <P> open`'s walkthrough, or are a waived gate's pass report.

**A PR asked for mid-phase**, before the review: `read-code` on its branch first, its fixes (fix slices, then a read of their diff), then steps 1–4; the guard and `pr record` refuse until a read of the tip holds. The review updates that draft; Ready and the merge wait for the pass.

**An open failure** (no `gh`, auth, the network, a refused push): the `REVIEW` slice `pending --stop-kind operator-action --on-words "<what fixing it resumes>"`, and STOP. Never `--force`. **A draft already open** (a fix round, a mid-phase PR): `reopen.md`'s update step, never a second `gh pr create`.

## At `accept`: run `close`

**A change request is not an accept:** before the pass, `review <P> --verdict changes_requested --note "operator-reported: <what>"` (the gate resets; the fix round runs on the same branch); after it, `phase reopen` (`reopen.md`).

Run `sikstack close <P>`, again after each stop, until `close=done` (then *Look back*, below); do what each `stop=… do=` says, with these judgments:

- **`reread`:** an edited title or body is the operator's version and the record: write it into the body file and run `pr check`; a problem stops (`--stop-kind decision`); never overwrite their words. Skip the workspace's own comments (`## Details for this PR`); judge the rest by content, never by author. A change request stops and is routed as above; a question does not stop the close.
- **`land`** (a solo repo): `close` lands a branch whose release the engine numbers: main taken in, numbered above it, merged, verified (a rerun re-checks main); main's push CI checks the combined tree. Only the landing's own push to main moves the changelog's oldest releases into `changelog/` (a branch never does; its `gh pr merge` fallback moves none). A stop's `do=` is the fix. **A stack lands bottom-up:** an upper entry waits; once its lower reads merged the stop prints its retarget and `pr record`, one command per line, which you run (a temporary `git worktree add`, denied to executors). Any other PR lands by hand: `pr base-in` first, where checked out; a `result=merged` is pushed, re-recorded (`pr record --url`), its CI read, then merged; `result=aborted`: merge by hand, then the same. A team repo's `land` reads `skipped` (the team merges): print, never run, `gh pr edit <n> --add-reviewer <login>` per `## Review` name. Never `--delete-branch`, `--admin` or a force-push.
- **`merge`** (a worktree phase): something staged, or an uncommitted file the merge touches: commit your own workflow state (`.sikstack/works/`) first, anything else STOP and ask, never unstage or discard. A conflict resolved by hand: in `phase.md` the `## Slices` block takes a side, every other section and `topics/*.md` merge entry by entry, keeping both sides.

**A change asked for after Ready**: on the operator's word, `phase reopen <P> --note "operator-reported: <what>"` (or `"team-reported: <what>"`) by `reopen.md`; never `review`, never a second PR. Accepting a phase stacked on an unmerged base defers its close until that base merges (`stack.md`).

## Clean up before the commit

Only what this phase started (the names and ports its slices recorded); never another project's, never the operator's.

- **Processes:** stop the session's own background tasks; for each recorded port, `lsof -ti tcp:<port>` and `kill <pid>` when the pid is the phase's server.
- **Containers:** `docker rm -fv <name>` (with its anonymous volumes); a named volume the phase created, `docker volume rm <name>`. Never a prune.
- **Merged head branches:** once the PR reads merged and `gh pr list --base <b> --state open` lists none, `git branch -d <b>` and `git push origin --delete <b>` (nested: `git -C <repo> …`); a checkout still on `<b>` switches to the default branch first. Never `-D`. `pr-assets` stays: the bodies' images live there.

Each of these commands may ask once (a multi-repo host: once per repo). Report what was stopped and removed.

## Look back, after `close=done`

`feedback=off`: nothing. `feedback=on` or `feedback=send`: look for what sikstack itself (plugin, engine, skills, rules) could do better.

- **Sources:** each slice's `result.md` (status not done, `deviations`, not checked), fix slices, review findings, `## Operator Questions`; then this session's relayed refusals, rules in the way, workarounds.
- **Drafts:** at most 3 (the server takes 30 per install per 15 minutes), by `../../feedback/SKILL.md` step 1, naming no repo (host or product); the version line may go: the engine sends it.
- **Ask once:** every draft as sent, numbered, under one question; send only the yes'd ones, each written to a scratch file by Write and sent as the one command `sikstack feedback < <file>`, never inside a shell argument (the shell would run a backtick and expand `$`); report its line. Never taken as recommended in `auto`.
- **`feedback=send`** (`at_close = "send"`, the operator's standing word): no question; send every draft the same way, then list each as sent with its line.
- **Nothing:** the one line "nothing to report to sikstack from this phase"; no question.
