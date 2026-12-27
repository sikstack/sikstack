# A wave: several slices at once (the orchestrator's side)

*Resume* runs at every session start, after every compaction and before every start or commit; the rest applies when `ready_slices=` lists more than one id, a slice becomes ready while others run, or `next` lists one beside a waiting design (*Stops*). The executor's side is `playbooks/wave.md`.

## Sets

Each slice's **set** is in its `## <slice id>` block of `topics/breakdown.md`: its files, the generated files it regenerates, any numbered sequence it extends, any shared runtime resource it holds; plus each path that later joined it, on the set line of its plan's `## Wave`. Two slices with no dependency path between them have disjoint sets. Two ready slices whose sets overlap anyway: start the lower-ordered one, say so in `## Now`.

**The join-rebuilt artifact**, a build output regenerated from many slices' sources, is in no set: you rebuild it once at the join.

## Start

- **Every ready slice starts; there is no cap.** Plan each, then for each: `sikstack-adapter route`, pin `## Dispatch`, `slice start`; dispatch them all in one message.
- **Each wave slice's `plan.md` carries `## Wave`, before `## Dispatch`:** its set, the slices beside it with their sets, each `done` slice whose commit still waits with its set, the join-rebuilt artifact or `none`, its set-scoped checks, and `dirty at dispatch:` every dirty product path outside its own set (`git status --porcelain --untracked-files=all`) or `none`. Write it afresh at every dispatch; a re-dispatch keeps its first dirty list. A slice dispatched while nothing else runs, is stopped or waits to commit gets none and commits all its changes.
- **Rolling starts.** After each return, start every newly ready slice; one whose set overlaps a waiting commit's set starts once that commit is in. A stopped slice's re-dispatch is not a start.
- While executors run you write only the wave's state commands, a starting slice's `plan.md`, an answered set change, a returned slice's notebook entries and commit, and an answered design's own loop.

## At each return

1. On `done`, **check the tree against the sets** (both sides of a rename; the workflow state and the artifact aside):
   - **A path in its `files_changed` outside its set joins its set** when it is off its `dirty at dispatch:` line, no check stop on disk names it, and no other slice's set holds it, whatever that slice's state. Write it into its set line and one `advice: <path> joined <id>'s set` line into the run's report; no stop. Any other such path fails.
   - **Every other dirty product path** must be in the set of a slice in flight or a waiting commit, or named by a check stop on disk. One that is not may be the operator's own work or a running slice's edit, so it never joins a set and no commit takes it; once no slice is in flight, it fails.
   - **A path that fails is a check stop** naming every such path: `slice status <id> pending --stop-kind decision --on-words "check stop on <path>, …: revert each, or add it to a slice's set"`. Nothing of the slice is finished or committed, and any commit whose set holds that path waits. On the answer, revert the path or write it into a set line, then `slice status <id> in_progress && slice finish <id> --outcome "…"` in one command.
   - Nothing fails: `slice finish <id> --outcome "<summary>"`.
2. Write its `notebook` entries one by one, through `section` only: Operator Questions `--append`ed and numbered `OQ<n>` by you in finish order; Decisions and Notes merged entry by entry (`--append`, `--entry K --replace`, a consumed note `--entry K --remove`); `## Now` rewritten for the whole wave. Run any `notebook_move=` lines here. Then `check`.
3. **One commit per slice: its host paths first, then its workflow state.** Its host paths are every dirty path of its set, read from the tree with `git status --porcelain --untracked-files=all -- <set>` (never without a path); `git add --` only the new ones, then `git commit -- <paths>`.
4. **When it commits.** At once, when no in-flight slice touches the artifact's sources. Else every commit waits until the running set drains; then rebuild the artifact once and commit in finish order, the artifact with the last host commit. A hook failure or a busy index lock while siblings run holds every commit and start until the set drains too.
5. `next`, and start what it lists (`none` under every stop but a waiting design's, *Stops*), unless a held commit holds starts; a barrier starts only once no commit waits.

## Stops

Every stop goes to disk the moment it returns, by `verdicts.md`; a failed high return is `pending --stop-kind other --on-words "re-dispatch <id> on the high row"`. The running siblings finish and are committed, nothing new starts, and the run STOPS with every stop reported. A mid `escalate` re-dispatches on the high row at once: it is that slice's second attempt, not a start.

**One stop holds less: a design slice made with `--depends-on`, waiting as `wave`.** It holds what names it, directly or through another slice, and every barrier (a decomposition, the review, another design, an undeclared slice); `next` lists the rest as ready.
- Start those by *Start*, in the background, and end the turn on the design's own report (`design-cowork`, *Stop*): it is what the operator is shown, and every later report repeats its link and its open questions.
- The run STOPS once nothing is listed or running, or at any other stop beside it.
- **Their answer comes while a slice runs:** the design goes on at once, the running slice finishes and is committed, and nothing new starts until the design waits again or is done.

## Resume

1. **The commits that still wait:** `git status --porcelain --untracked-files=all` on the phase's `slices/` folder (the workflow repo), reading only `slice.json` lines. A `done` slice whose `slice.json` is uncommitted waits (unless its committed copy already says `done`); then read each `pending` slice's `on_words`. Finish each waiting slice in finish order from step 2 (its `result.md` holds its `notebook`), unless a check stop names a path in its set, joined paths included.
2. **Then each slice `in_progress`:** wait for every running span and never re-dispatch one (after a compaction, the card's running spans). At a fresh session's start none is running: a slice whose `result.md` verdict says `done` is finished by *At each return*; any other is re-dispatched from disk, a design goes on inline.

While a wave runs, prepare only the next frontier (slices whose every open dependency is running now), read-only.
