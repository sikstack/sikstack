# The close

The orchestrator runs it, never an executor: each branch opens as a draft when the review would pass; on the operator's `accept`, `close <P>` walks the rest.

## Open the drafts

The review would pass, its record is written for the tip, and every body passes `pr check`. With no stop and no word (a repo recorded `team`: only on their `accept`, at `close <P>`'s `reread` stop), each recorded branch opens by these steps, bottom-up in a stack or series:

1. **Screenshots** (below), only for a phase that changed a user surface.
2. `sikstack pr check <P> [--repo <name>] --branch <b>`, on the body as it will be sent, links included.
3. `git push -u origin <b>`.
4. `gh pr create --draft --base <base> --head <b> --title "<title>" --body-file <body>`, `--draft` first. `<base>` exactly as `pr_branch=` prints it (a branch name, never `origin/…`); the title an imperative "what" in the repo's convention, no phase or slice IDs. A refusal: `open.md`.
5. `sikstack pr record <P> [--repo <name>] --branch <b> --url <url>`. A cross-repo series also updates the wave index in its first PR.

**Screenshots.** The review left the pictures in a folder `<dir>` outside every repo, and the body names them; a missing one is captured with `playwright-cli` (`screenshot --filename=<dir>/<surface>-after.png`). They go to the repo's orphan **`pr-assets`** branch, so no image enters the product tree. In the branch's repo, with `<tmp>` the folder `${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/scratch.md`'s `mktemp` prints and `<folder>` the head branch (`/` as `-`):

```bash
git fetch origin pr-assets
git worktree add -B pr-assets <tmp> origin/pr-assets  # the fetch found it
git worktree add --orphan -b pr-assets <tmp>  # the fetch found none
mkdir -p <tmp>/<folder>
cp <dir>/*.png <tmp>/<folder>/
git -C <tmp> add <folder>
git -C <tmp> commit -m "docs: screenshots for <b>"
git -C <tmp> push origin pr-assets
git -C <tmp> rev-parse HEAD  # <sha>
git worktree remove <tmp>
```

In the body, each file name then becomes its link, `![<surface>, after](../blob/<sha>/<folder>/<file>?raw=true)`: pinned to the commit, it renders for every reader, a private repo too.

**A PR before the last review:** `do-whole-phase`'s `reference/review.md` first. **A PR already open** (a fix round, a change the operator asked for): `reopen.md`'s update step.

## On the accept

The word is the operator's `accept`: `gate <P> clear --words "<their words>"`; on a waived gate, by `review-phase`'s `reference/rounds.md`, *The accept question*; then `do-whole-phase`'s `reference/review.md`, *Record it*. A `<base>` that moved since waits for `land`: `close` records the pass at the reviewed tip first.

**A change request is not an accept;** one that also accepts ("fix 1, then accept") goes by *The accept question*. Before the pass, and after it while no PR is opened: `review <P> --verdict changes_requested --note "operator-reported: <what>"`, in the phase's own checkout (the gate resets; the fix round runs on the same branch). After the pass with a PR open: `phase reopen` (`reopen.md`), never a second PR.

**"Close it as it stands" is not an accept either:** the operator asks to end the phase before its work or its review is done. Only on that ask, in place of `close <P>`: `sikstack phase archive <P> --force --words "<their literal words>"`, a local worktree phase's workflow state committed first. It records their words and what was not done, never a pass or a cleared gate, and pushes, merges and closes nothing. Tell them what it prints: what was not done, and each branch and PR left as it is. Nothing of the phase holds that work any more: say so, and push, open, make Ready or merge none of it on this answer. `phase restore <P>` brings the phase back and names each branch its work is on: go to one first, since no pass and no `gate open` is taken in a checkout that holds none of them.

Run `sikstack close <P>`, again after each stop, until `close=done` (then *Look back*, below). Each `stop=… do=` line says what to do; these judgments are yours:

- **`reread`:** an unopened branch: *Open the drafts*. On an open PR, an edited title or body is the operator's version and the record: write it into the body file and run `pr check`; a problem stops (`--stop-kind decision`); never overwrite their words. Judge a comment by content, never by author. A change request stops and is routed as above; a question does not stop the close.
- **`ci`:** on a red check read the failed job's log first; then, on the operator's word, rerun a job that failed before it tested the change, or reopen the phase for a real failure.
- **`land`** (a solo repo): `close` lands a branch whose release the engine numbers itself, and prints a stack's steps, bottom-up, for you to run. Any other PR lands by hand: `pr base-in` first, where checked out; a `result=merged` is pushed, re-recorded (`pr record --url`), its CI read, then merged by the repo's custom; `result=conflicts` (release files settled, merge left in progress): resolve the remaining conflicts, `git add`, `git commit --no-edit --cleanup=strip`, then the same; `result=aborted`: merge by hand, then the same. A series lands in the order its bodies state, lowest part first. A waived PR's unmerged branch stops here too: merge it, or ask; on the operator's words that it stays unmerged, run the stop's own command: only a note opening `unmerged: <branch>` counts. A team repo's `land` reads `skipped` (the team merges): print, never run, `gh pr edit <n> --add-reviewer <login>` per person the body's *Your call* names. Never `--delete-branch`, `--admin` or a force-push.
- **`merge`** (a worktree phase): `close` makes it in the main checkout. A stop naming a staged or uncommitted file: STOP and ask, never unstage or discard. A conflict is resolved by hand as `parallel-phase`'s *Work* says, keeping both sides.
- **`check`**, a review's *Gate sections*: you write their text into the docs, in the default checkout, once the teardown is done, and take the section out of that `result.md` (in local mode the close's one workflow commit holds both).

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
