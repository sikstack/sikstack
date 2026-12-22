# The close

The orchestrator runs it, never an executor: each branch opens as a draft when the review would pass; on the operator's `accept`, `close <P>` walks the rest.

## Open the drafts

The review would pass, its record is written for the tip, and every body passes `pr check`. With no stop and no word (a repo recorded `team`: only on their `accept`, at `close <P>`'s `reread` stop), each recorded branch opens by these steps, bottom-up in a stack or series:

1. `git push -u origin <b>`.
2. `gh pr create --draft --base <base> --head <b> --title "<title>" --body-file <body>`, `--draft` first: the guard refuses any other create before the pass. `<base>` exactly as `pr_branch=` prints it (a branch name, never `origin/…`); the title an imperative "what" in the repo's convention, no phase or slice IDs. A refusal: `open.md`.
3. A details file or screenshots (below): `gh pr comment <n> --body-file <details>`, the first comment.
4. `sikstack pr record <P> [--repo <name>] --branch <b> --url <url>`. A cross-repo series also updates the wave index in its first PR.

Each draft's link then leads `gate <P> open`'s walkthrough, or a waived gate's report; STOP for the word.

**Screenshots**, only for a phase that changed a user surface, before step 3:

- capture each changed surface with `playwright-cli` (`screenshot --filename=<dir>/<surface>-after.png`, a before where it helps), `<dir>` outside every repo;
- push the images to the repo's orphan **`pr-assets`** branch, one folder per PR named by its head branch (`/` as `-`), from a throwaway worktree at a `<tmp>` named by `${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/scratch.md`, so no image enters the product tree: `git fetch origin pr-assets`; then `git worktree add -B pr-assets <tmp> origin/pr-assets`, or `git worktree add --orphan -b pr-assets <tmp>` when the fetch found none; copy `<dir>`'s images to `<tmp>/<folder>/`; `git -C <tmp> add <folder>`, `git -C <tmp> commit -m "docs: screenshots for <b>"`, `git -C <tmp> push origin pr-assets`, note `git -C <tmp> rev-parse HEAD` as `<sha>`; `git worktree remove <tmp>`;
- link each as `![<surface>, after](../blob/<sha>/<folder>/<file>?raw=true)`: pinned to the commit, it renders for every reader, a private repo too.

**A PR asked for mid-phase**, before the review: `read-code` on its branch, its fixes, then these steps once the tip's read holds. **A PR already open** (a fix round, a change the operator asked for): `reopen.md`'s update step.

## On the accept

The word is the operator's `accept`: `gate <P> clear --words "<their words>"`; on a waived gate, the words onto each ruling asked about, then `do-whole-phase`'s `reference/review.md`, *Record it*. What it does to the suggestions it was asked about: `review-phase`'s `reference/rounds.md`, *The accept question*. A `<base>` that moved since waits for `land`: `close` records the pass at the reviewed tip first.

**A change request is not an accept:** before the pass, `review <P> --verdict changes_requested --note "operator-reported: <what>"` (the gate resets; the fix round runs on the same branch); after it, on their word, `phase reopen` (`reopen.md`), never a second PR.

Run `sikstack close <P>`, again after each stop, until `close=done` (then *Look back*, below). Each `stop=… do=` line says what to do; these judgments are yours:

- **`reread`:** an unopened branch: *Open the drafts*. On an open PR, an edited title or body is the operator's version and the record: write it into the body file and run `pr check`; a problem stops (`--stop-kind decision`); never overwrite their words. Skip your own details comment; judge the rest by content, never by author. A change request stops and is routed as above; a question does not stop the close.
- **`land`** (a solo repo): `close` lands a branch whose release the engine numbers itself, and prints a stack's steps one command per line, bottom-up; you run them, never an executor. Any other PR lands by hand: `pr base-in` first, where checked out; a `result=merged` is pushed, re-recorded (`pr record --url`), its CI read, then merged by the repo's custom; `result=conflicts` (release files settled, merge left in progress): resolve the remaining conflicts, `git add`, `git commit --no-edit --cleanup=strip`, then the same; `result=aborted`: merge by hand, then the same. A team repo's `land` reads `skipped` (the team merges): print, never run, `gh pr edit <n> --add-reviewer <login>` per `## Review` name. Never `--delete-branch`, `--admin` or a force-push.
- **`merge`** (a worktree phase): `close` makes it in the main checkout. A stop naming a staged or uncommitted file: STOP and ask, never unstage or discard. A conflict is resolved by hand as `parallel-phase`'s *Work* says, keeping both sides.

A phase stacked on an unmerged base is accepted now and closed once that base merges (`stack.md`).

## Clean up before the commit

Only what this phase started (the names and ports its slices recorded); never another project's, never the operator's.

- **Processes:** the session's own background tasks, and what listens on a recorded port when it is the phase's server.
- **Containers**, with their volumes (`docker rm -fv <name>`; a named volume the phase created, `docker volume rm <name>`). Never a prune.
- **Merged head branches:** once the PR reads merged and `gh pr list --base <b> --state open` lists none, bring a clean default checkout on `<default>` up to `origin` first (`git fetch origin <default>` and `git merge --ff-only origin/<default>`, unless `close` said it did; never touch a dirty checkout), then `git branch -d <b>` and `git push origin --delete <b>` (nested: `git -C <repo> …`); a checkout still on `<b>` switches to the default branch first. Never `-D`. `pr-assets` stays: the bodies' images live there.

Report what was stopped and removed.

## Look back, after `close=done`

Under any `feedback=`, tag each fix slice the `rework=` line names: `sikstack section <P> Rework --append "<line>"`, one line each: its origin (the cut, the slice's plan, or the execution), the slice it repaired, the promise involved, shrink or patch; then one workflow commit. `feedback=off`: nothing more. `feedback=on` or `feedback=send`: read `## Rework` first, then look for what sikstack itself (plugin, engine, skills, rules) could do better.

- **Sources:** each slice's `result.md` (status not done, `deviations`, not checked), fix slices, review findings, `## Operator Questions`; then this session's relayed refusals, rules in the way, workarounds.
- **Drafts:** at most 3, by `../../feedback/SKILL.md` step 1, naming no repo (host or product); the version line may go: the engine sends it.
- **`feedback=on`:** show every draft as sent, numbered, under one question, and send only the yes'd ones; never taken as recommended in `auto`. **`feedback=send`** (the operator's standing word): send every draft, no question.
- **Send** each from a scratch file made by Write, as the one command `sikstack feedback < <file>`, never inside a shell argument (the shell would run a backtick and expand `$`); report its line.
- **Nothing:** the one line "nothing to report to sikstack from this phase"; no question.
