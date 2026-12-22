# The close

The orchestrator runs it, never an executor. Nothing reaches GitHub before the operator's word: each branch is previewed when the review would pass, opened on their `accept`; `close <P>` walks the rest.

## Preview the branches

The review would pass and every body passes `pr check`. With no stop and no word, per recorded branch (carved branches too, `stack.md`): `sikstack pr preview <P> [--repo <name>] --branch <b> --title "<title>" [--asset <surface>=<png>]...`. It saves a read-only, Members-only document in the workspace's Library project (preferring the linked org's saved Library key over `SIKSTACK_LIBRARY_KEY` / `KB_API_TOKEN`, and appending non-empty `topics/pr-details[-<repo>].md` as `## First comment`) and prints its URL (with a non-blocking note when the linked server does not advertise phase-page preview links yet — the direct URL still works); with no matching key or any failed save, it writes the local `topics/pr-preview…md`, saying why. The title: an imperative "what" in the repo's convention, no phase or slice IDs.

- **Screenshots**, only for a phase that changed a user surface: capture each with `playwright-cli` (`screenshot --filename=<dir>/<surface>-after.png`, a before where it helps) outside every repo; pass each as an `--asset`.
- **A change the operator asks for** goes into the body file or the branch, never into the preview; then preview that branch again (its title and screenshots kept unless `--title`, `--asset` or `--no-assets` replaces them).

Each branch's preview link (or local file) then leads `gate <P> open`'s walkthrough; a waived gate: record the pass (after the word when the accept question is open: `../../review-phase/reference/rounds.md`), report the links, STOP for the word.

## Open on the word

The word is the operator's `accept` (`gate <P> clear --words "<their words>"`; on a waived gate, their word in the session, its literal words onto each ruling the question listed; it files the suggestions it was asked about, a required gate's rulings left `decision`). At `close <P>`'s `reread` stop, each branch that `matches its preview` opens by these steps, bottom-up in a stack, series or carved repo (a changed one: preview, ask again):

1. `git push -u origin <b>`, never `--force`.
2. `gh pr create --base <base> --head <b> --title "<the previewed title>" --body-file <body>`: a plain PR, never a draft, from the previewed body file. `<base>` exactly as `pr_branch=` prints it (a branch name, never `origin/…`). A refusal: `open.md`.
3. A details file: `gh pr comment <n> --body-file <details>`, the first comment, with the screenshots (below). The body is never edited after the open.
4. `sikstack pr record <P> [--repo <name>] --branch <b> --url <url>`. A cross-repo series also updates the wave index in its first PR. Then `close <P>` again: its `ci` step reads the checks (a carved branch is built alone only there).

**If `<base>` moved after accept:** open and record the PR at the reviewed tip first (steps 1–4) and run `close <P>` so `pass` records while R0 holds; only after `pass` lifts R0 take `<base>` in (`pr base-in`, push, re-record). Never hand-merge `<base>` before `pass` (it changes the branch's own diff and R0 holds the push).

**Screenshots on GitHub** (the first comment), before that branch's push:

- push the images to the repo's orphan **`pr-assets`** branch, one folder per PR named by its head branch (`/` as `-`), from a throwaway worktree at a `<tmp>` named by `${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/scratch.md`, so no image enters the product tree: `git fetch origin pr-assets`; then `git worktree add -B pr-assets <tmp> origin/pr-assets`, or `git worktree add --orphan -b pr-assets <tmp>` when the fetch found none; copy each `previews[].shots` `path` (in the phase folder) to `<tmp>/<folder>/<name><ext>`; `git -C <tmp> add <folder>`, `git -C <tmp> commit -m "docs: screenshots for <b>"`, `git -C <tmp> push origin pr-assets` (never `--force`), note `git -C <tmp> rev-parse HEAD` as `<sha>`; `git worktree remove <tmp>`;
- link each as `![<name>](../blob/<sha>/<folder>/<name><ext>?raw=true)`: pinned to the commit, it renders for every reader, a private repo too.

**A PR asked for mid-phase**, before the review: `read-code` on its branch, its fixes, then its preview; it opens by these steps on the word, once the tip's read holds (a required gate cleared). **A PR already open** (a fix round): `reopen.md`'s update step, never a second `gh pr create`. **A legacy draft**: `open.md`.

## The rest of `close`

**A change request is not an accept:** before the pass, `review <P> --verdict changes_requested --note "operator-reported: <what>"` (the gate resets; the fix round runs on the same branch); after it, `phase reopen` (`reopen.md`).

Run `sikstack close <P>`, again after each stop, until `close=done` (then *Look back*, below); do what each `stop=… do=` says, with these judgments:

- **`reread`:** an unopened branch: *Open on the word*. On an open PR, an edited title or body is the operator's version and the record: write it into the body file and run `pr check`; a problem stops (`--stop-kind decision`); never overwrite their words. Skip the workspace's own comments (`## Details for this PR`); judge the rest by content, never by author. A change request stops and is routed as above; a question does not stop the close.
- **`land`** (a solo repo): `close` lands a branch whose release the engine numbers with every PR queued beside it, one batch: main taken in, each numbered above the one before; the last PR's run checks the combined tip before main moves to it (a stop meanwhile: rerun); then verified. Only the landing moves the changelog's oldest releases into `changelog/`, never a branch's own commit. A stop's `do=` is the fix. **A stack lands bottom-up:** an upper entry waits; once its lower reads merged the stop prints its retarget and `pr record`, one command per line, which you run (a temporary `git worktree add`, denied to executors). Any other PR lands by hand: `pr base-in` first, where checked out; a `result=merged` is pushed, re-recorded (`pr record --url`), its CI read, then merged; `result=conflicts` (release files settled, merge left in progress): resolve the remaining conflicts, `git add`, `git commit --no-edit --cleanup=strip`, then the same; `result=aborted`: merge by hand, then the same. A team repo's `land` reads `skipped` (the team merges): print, never run, `gh pr edit <n> --add-reviewer <login>` per `## Review` name. Never `--delete-branch`, `--admin` or a force-push.
- **`merge`** (a worktree phase): `close` makes it in the main checkout. A stop naming a staged or uncommitted file: STOP and ask, never unstage or discard. A conflict resolved by hand: in `phase.md` the `## Slices` block takes a side, every other section and `topics/*.md` merge entry by entry, keeping both sides.

**A change asked for after Ready**: on the operator's word, `phase reopen <P> --note "operator-reported: <what>"` (or `"team-reported: <what>"`) by `reopen.md`; never `review`, never a second PR. Accepting a phase stacked on an unmerged base defers its close until that base merges (`stack.md`).

## Clean up before the commit

Only what this phase started (the names and ports its slices recorded); never another project's, never the operator's.

- **Processes:** stop the session's own background tasks; for each recorded port, `lsof -ti tcp:<port>` and `kill <pid>` when the pid is the phase's server.
- **Containers:** `docker rm -fv <name>` (with its anonymous volumes); a named volume the phase created, `docker volume rm <name>`. Never a prune.
- **Merged head branches:** once the PR reads merged and `gh pr list --base <b> --state open` lists none, bring a clean default checkout on `<default>` up to `origin` first (`git fetch origin <default>` and `git merge --ff-only origin/<default>`; never touch a dirty checkout — if `close` already fast-forwarded it, note that), then `git branch -d <b>` and `git push origin --delete <b>` (nested: `git -C <repo> …`); a checkout still on `<b>` switches to the default branch first. Never `-D`. `pr-assets` stays: the bodies' images live there.

Each of these commands may ask once (a multi-repo host: once per repo). Report what was stopped and removed.

## Look back, after `close=done`

Under any `feedback=`, tag each fix slice the `rework=` line names: `sikstack section <P> Rework --append "<line>"`, one line each: its origin (the cut, the slice's plan, or the execution), the slice it repaired, the promise involved, shrink or patch; then one workflow commit. `feedback=off`: nothing more. `feedback=on` or `feedback=send`: read `## Rework` first, then look for what sikstack itself (plugin, engine, skills, rules) could do better.

- **Sources:** each slice's `result.md` (status not done, `deviations`, not checked), fix slices, review findings, `## Operator Questions`; then this session's relayed refusals, rules in the way, workarounds.
- **Drafts:** at most 3 (the server takes 30 per install per 15 minutes), by `../../feedback/SKILL.md` step 1, naming no repo (host or product); the version line may go: the engine sends it.
- **Ask once:** every draft as sent, numbered, under one question; send only the yes'd ones, each written to a scratch file by Write and sent as the one command `sikstack feedback < <file>`, never inside a shell argument (the shell would run a backtick and expand `$`); report its line. Never taken as recommended in `auto`.
- **`feedback=send`** (`at_close = "send"`, the operator's standing word): no question; send every draft the same way, then list each as sent with its line.
- **Nothing:** the one line "nothing to report to sikstack from this phase"; no question.
