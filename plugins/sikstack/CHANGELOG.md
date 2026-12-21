# Changelog

The sikstack plugin's releases, newest first. A version is semver, in `.claude-plugin/plugin.json`; any change under
`plugins/sikstack/**` bumps it in the same pull request (CI checks it), and a user pulls an update only when it moves.
Each entry says what changed and, when an install needs a manual step, a **Migration notes** line.

Older releases are in `changelog/NN.md` (a higher number holds newer releases); the engine reads this file and then those in descending `NN` as one changelog. A branch never moves releases out of this file: the landing does, in one commit on top of its merge, when the landed file is above the read cap's near line (49,152 B, `scripts/wf_caps.py`), moving its oldest releases, cut at a release heading, byte for byte, to the next `changelog/NN.md` until it is at most the soft cap (30,720 B).

Before 1.0.0 the same engine shipped as the agentic workspace's installer (`bootstrap_agentic_workspace.sh`), one
integer version per release, `## v<N>` below; that history continues here.

The plugin is numbered 0.x until it is declared 1.0. Releases 1.0.0, 2.0.0 and 2.1.0 came before this numbering; an
install on any of them updates to 0.3.0, because `claude plugin update` follows a changed version, not a higher one.

## 0.75.0 — 2026-12-18

Design round titles, per-version change flags, reliable version chaining, and updated `design-cowork` guidance.

- **Round titles and per-version change flags on `design-publish`.** `--title <text>` validates a single-line,
  non-empty round title (at most 120 characters, no disallowed control characters) before upload and packs it into the
  archive's `manifest.round.title` without modifying `out/manifest.json` on disk; omitting `--title` on a revision
  inherits the parent build's title, while passing `--title` overrides it. `--changed-page <entry|route>` and
  `--changed-state <key>` (attaching to the most recently preceding `--changed-page` or `--page` and automatically
  adding that page to `changes.pages`) validate against `manifest.json` before upload and pack into
  `manifest.round.changes` while keeping `--page` / `--state` for the full round scope. `design-builds` prints
  `version=v<n>/<total>` and `title="<...>"` when present and omits them cleanly when absent.
- **Cloud-safe `--slice` inference and cross-slice chaining.** When `design-publish` omits both `--slice` and
  `--revises`, the engine scopes active phases to the current stream and infers the slice automatically when exactly
  one `in_progress` `co-work` slice exists, crossing the cloud boundary so `design-publishes.json` syncs to sikstack
  (silent on zero matches; one disambiguation note on multiple matches). When a slice has no held publishes yet and
  `--page` is given, `design-publish` chains onto the newest held publish of a sibling slice with overlapping pages
  and prints a note naming `--revises none` to start a fresh chain.
- **`design-cowork` skill guidance.** The `design-cowork` skill and `reference/publish.md` now instruct deriving a
  concise human-readable `--title` on v1 from `brief.md`, passing `--changed-page` / `--changed-state` on revise
  passes while keeping full `--page` / `--state` scope, and committing `design-publishes.json` after `design-publish`
  in local mode.

## 0.74.0 — 2026-12-19

PR lifecycle edges across `phase reopen`, `phase rotate` / `phase archive`, `close`, `pr base-in`, `pr land`, and the publish gate.

- **Reopen refuses a PR closed without merging.** `phase reopen` excludes `state=closed` PRs before writing anything and names `gh pr reopen` and `pr sync <P>`, while keeping closed-unmerged PRs visible in `next` and archive holds; `review --verdict changes_requested` on a done phase whose unmerged PRs are all closed refuses with the same guidance instead of pointing at a refused reopen.
- **Multi-repo reopen recovers `host_branch` after teardown.** When `worktree teardown` has cleared `execution`, `phase reopen` without `--host-branch` recovers the earlier `host_branch` from the event log (in both local and linked checkouts) before cutting the new worktree pair.
- **In-place reopen inside a live worktree phase.** When `close` stops before teardown (such as red CI after `pass`), running `phase reopen` inside the done-but-unlanded phase's own live worktree checkout (local or linked) reopens it in place — keeping its worktree set and lease intact while resetting status, review and any required acceptance gate — and the default checkout's local refusal points straight into that live worktree.
- **One "left to close" across pass, rotate, and archive sweeps.** `review --verdict pass`, `phase rotate` (with or without `--include-open-prs`), and `phase archive --all` share one hold check so a done phase with an unopened recorded PR branch (or product files in scope with no branch recorded) is never swept before `close`; explicit `phase archive <P>` keeps its advice-and-archive path.
- **Every pending CI detail at `close`'s CI stop.** `close` prints every non-empty pending detail (including registered Ready runs with `gh run watch <id>` and pending check names, not only `no run on its tip`), and both `wf_ci`'s docstring and `sikstack close --help` name the two Ready-flip reads (`gh run list --commit <tip>` with `createdAt` and the `ReadyForReviewEvent` GraphQL query).
- **Every `land` stop lists what landed.** When `close` stops at `land` (for a hand-landed PR, a batch wait, or a mid-loop stop, real or `--dry-run`), `do=` prefixes the PRs that landed (or would land) in the same run.
- **Hold stop lists commits as a graph.** Batch landing's head-rule hold prints `git log --oneline --graph origin/<base>..<head>` and still names no head as the branch's own.
- **Older-engine land warning agrees with action.** When the running engine is older than `base`'s plugin, landing still runs without blocking and reports accurately that it applied the older engine's landing rules (such as its changelog roll threshold) and may have missed newer rules on `base`, advising an update and restart before the next landing.
- **`pr base-in` settles the release pair beside real conflicts.** In a persistent checkout where both the release pair and another file conflict, `pr base-in` resolves and stages the settled version file and `CHANGELOG.md`, prints the `release=` and `conflict=` lines, and leaves only the non-release conflicts unmerged (`result=conflicts`, exit 1); in a temporary worktree or during landing it prints the numbering it would have applied and aborts clean (`result=aborted`).
- **`close` states the pass-first order when `main` moved after accept.** When an unopened matched branch is behind its local base ref, `close`'s `reread` stop (and the `pr` skill's `close.md`) states the safe order — open and record `pass` at the reviewed tip first, then take `<base>` in after `pass` lifts R0, never hand-merging `<base>` before `pass` — while leaving the exact `MATCH` line unchanged when the base has not moved.
- **`close` cleanup fast-forwards a clean default branch before `git branch -d`.** `close` fast-forwards clean default checkouts on their default branch to `origin/<default>` (`--ff-only`, skipping dirty checkouts or other branches with a note) after solo landing and teardown, and `close.md` names the fetch and fast-forward before deleting the merged head branch.
- **Publish gate compares the published version.** The publish workflow checks `HEAD`'s `plugin.json` anonymously against the public repository's `main` (`scripts/publish_plugin.py --gate` at `fetch-depth: 1`) before minting any GitHub App token, so a push whose version rise is not its tip still publishes and already-published or superseded runs exit 0 with `publish=false`.

## 0.73.0 — 2026-12-18

Daily `pr check`, `pr branch`, and `pr preview` follow-ups.

- **`pr check` honors recorded no-Review PR rules.** When a repo's recorded `pr rules --choice team` decision states that PR bodies omit the `## Review` section (e.g. `no ## Review` or `bodies carry no Review section`), `pr check` drops `Review` from a template-less repo's required default headings and suppresses the `review_heading=missing` warning on a template repo, printing `review_heading=omitted`. Repo-specific decisions take precedence over global ones, and a later `--choice ours` re-enables `## Review`.
- **`pr check` phase-id boundary.** The phase-id leak check requires a boundary that is neither a word character nor `&` before `P`, so ordinary tokens like `S&P500` pass with `leaks=none` while real phase and slice IDs (`P500`, `(P51)`, `phases/P51/`, `P1 & P2`, `P51-b1`, `P12.S3`) still fail.
- **`pr branch` and `pr carve` refuse colliding body-file keys.** Recording or carving two branches in the same repo whose body-file slugs collide (such as `feat/login` and `feat-login`, both mapping to `topics/pr-body--feat-login.md`) is refused before creating any git branch or writing `phase.json`, naming both branches and the shared file.
- **`pr preview` prefers the linked org's saved Library key.** Both `pr preview` and `pr preview --check` probe the linked org's saved key in `library-keys.json` first and save with that resolved credential even when `KB_API_TOKEN` or `SIKSTACK_LIBRARY_KEY` is set for another org. If no saved key exists (or it fails and a different env key is set), the env key is accepted only when its `GET /api/usage` lists the workspace's project. Direct `sikstack library` CLI verbs keep their existing env-override contract.
- **`pr preview` renders `topics/pr-details[-<repo>].md` as `## First comment`.** When a branch has a non-empty details file, `pr preview` appends it under `## First comment {#first-comment}` after `## Screenshots {#screenshots}` in both Library and local previews (omitting it when absent or whitespace-only) and bounds local-preview body extraction before `## Screenshots` so a details file mentioning `## Files changed {#files}` never breaks `close`'s `preview_match`.
- **Advisory note when a linked server does not advertise `phase_previews`.** `CloudSession` reads `capabilities` from `GET /api/workspace/{project_id}/head`; when `phase_previews` is absent (a server deployed without phase-page preview links), `pr preview` (on Library saves), `pr preview --check` (as a separate line after `preview_target=library ...`), and `close` (at `reread` for unopened Library previews) print a non-blocking note that the direct Library URL still works and redeploying the server enables phase-page links.

## 0.72.0 — 2026-12-16

A review's fixes: code by a dispatched fix slice, words in place, and a way out when a round cannot fix it.

- **A code fix is a dispatched fix slice.** Any fix whose diff is code, whatever its size, is a fix slice the review
  plans first (`plan.md` with the class's cases, a kept test failing at the read head, the files it may touch, and
  `## Dispatch` from `sikstack-adapter route`), then dispatches, one class at a time, to its own
  `sikstack:slice-executor` with the fix playbook. Before staging a class, the review checks the changed and untracked
  paths against that executor's `files_changed`, the index first back to the last staged tree: a path outside it,
  one the executor staged included, is never staged. The reviewer no longer edits code itself, and the "the fix is
  small" test is gone.
- **A wording fix is made in place.** A fix whose diff is words (prose, comments, docstrings, test titles) gets no
  fix slice: whoever found it makes it, last, with one `fixed in place:` line. In a skill, playbook or agent file it
  is exact replacement text, quoted whole in that line. A
  precheck that moves no branch (chained `git commit-tree`, then `phase scope --base --head`) must print
  `diff=words`, else it goes back and becomes a fix slice. The orchestrator
  commits it on its own after the fix commits and checks `diff=words` again. The accept question's "fix them" on
  words-only suggestions takes the same path, with no fix slice.
- **The pass record takes a fix made in place.** An upheld reader finding in changed lines may be ruled
  `outcome: fix`, `by: <P>.REVIEW` on a review's record, when git shows the fix: the first commit after the read to
  change the finding's lines is `diff=words` in that file (a line added beside them changes none). With no such
  commit, or a code one, R1 refuses it. Every other `fix` still needs a done fix slice, and R1's refusals name the
  new option.
- **When a round cannot fix it.** The review sorts findings by what fixing them needs. A re-plan inside the intent
  is `changes_requested`, a spike and a `DECOMP2`, with no stop. A phase that cannot meet its intent is the review's
  `blocked`: the diagnosis and four ways out (re-plan from this branch; restart from the base on a fresh branch,
  keeping the old one; narrow the intent; drop the phase), set as a typed decision stop on the running phase, with
  no engine `blocked` verdict and nothing reverted before the operator's words. A severe problem the base already had
  heads the report and goes on the agenda at the review's return.
- **A review owns its fix slices only while its span runs.** While a `REVIEW` is `in_progress`, every `todo` fix
  slice of its phase gets one line, the same from `next --card` and `next`'s `next_action=`: wait while the review's
  span runs; else the round is the orchestrator's, by review-phase's `rounds.md` (*The orchestrator* when the review
  returned, *A lost review* when it did not). No file on disk decides it.
  `slice new --cut-by <P>.REVIEW` records the review as the slice's `slice.json` `source`, which no engine line reads
  (a slice that is not a review is refused). The orchestrator commits the classes in order from their `fix.patch`
  files (`git reset -q`, `git apply --cached`, `git commit`), with `slice finish` right after each commit, so a
  resume can find only the first `todo` class committed and not finished. That one is only finished when
  `git diff --binary --no-color HEAD^ HEAD | cmp -s - <its fix.patch>` exits 0 (`HEAD`'s own diff is its patch byte
  for byte, so a twin class's differs). An apply that fails stops the loop. A fix executor that fails has its
  `result.md` moved aside (`result-failed-<n>.md`), so the next round dispatches the slice from its `plan.md`.
- **A lost review stops.** A review whose span is gone without a return is a failed return: the orchestrator tells
  the operator what it left in the tree and, on their word, cleans up and re-runs it.

## 0.71.0 — 2026-12-16

Ten edges of running a phase in a nested multi-repo install, from one feedback report.

- **Shared paths inside a component.** `pr components --record --shared PATH[,PATH...]` names paths inside a
  component that are shared (`--no-shared` drops them): they join the longest match, so under `--strict` a branch
  that changes `web/` and adds a migration under `api/migrations/` is one component (`web`), and `pr carve` sends that
  migration with the web branch. A record without the key reads as before.
- **`next` follows the running phase.** A phase in progress, in review or pending holds the pointer past an older
  planned one, and its typed pending stop prints `WAITING ON OPERATOR`; the worktree hint names a planned phase that
  can start beside it. A blocked phase never takes the pointer from an older planned one.
- **No commit wait without a product change.** In a linked checkout, a slice finished with no product file
  uncommitted in the phase's repos records its commit at the finish and is never listed in `commits_waiting=`;
  `mark-committed` is needed only after a product commit. A slice finished before this release keeps waiting until
  `mark-committed`.
- **Will the preview reach the Library?** `pr preview <P> [--repo <name>] --check` prints one read-only
  `preview_target=` line from the resolution the save uses: `library` with its server, org and project, or `local`
  with why (not linked, no key for the linked org, the key refused, the project not listed). The `pr_preview=due`
  advice names it.
- **The meter's means from a worktree.** `sikstack-adapter meter` reads the main checkout's transcripts folder and
  every worktree's beside it, so a worktree phase's checkout finds the `[means]` block; with no metered span it prints
  one `means=none` line saying why. The decompose playbook's estimate names both.
- **An engine-limit `contract:` blocker** is re-scoped to what the engine allows and recorded as a decision with the
  feedback offer, never sent to a spike and a second decomposition (`reference/ground.md`).
- **The host's `CLAUDE.local.md` repo lines follow `repo list`.** `repo add`, `remove`, `rules --set`,
  `detect-rules`, a linked checkout's project-facts fold and every `check` rewrite only the managed block's repo lines
  (default branch, rules files), and only on a difference; the rest of the file stays byte for byte; a line the
  operator indented there is kept, and removing the last repo removes every repo line.
- **Guides that will not load.** `check` warns when a registered repo's `AGENTS.md` will not reach an agent because a
  `CLAUDE.md` or `CLAUDE.local.md` sits at or above the host, naming the files, the `.agents/` files Claude Code never
  reads, and the setting that loads them (`/config` *Project instructions* = `claude-md-and-agents-md`). A warning
  only.
- **The moved-entry warning** is given only for a pointer `section --to-topic` wrote; a hand-written line ending in
  `§ 3` is an ordinary entry, and `section --to-topic` can move it.
- **Orchestrator-only commands.** The decompose playbook names the commands the guard refuses a slice executor, so a
  slice ends before one; the guard now refuses an executor `repo check --fast` too, beside `repo convention --confirm`
  and `pr components --record`.

**Migration notes:** an engine older than this release reads a component record holding `shared` as malformed and
treats every repo as having no record: `pr check` falls back to folder components without strict, `pr carve` and
`pr components --record` are refused, and `check` exits 1. It never drops the key. Update every checkout's plugin
before recording `--shared`.

## 0.70.0 — 2026-12-16

A moving main costs no review and no wait: another phase landing no longer costs a phase in review a fresh review,
a broken merge is seen at the merge, and phases accepted together land on one CI run.

- **The pass record keeps a base-in tip.** After `pr base-in`, the pass record still covers the tip when the phase's
  own diff over main is unchanged, or changed only in the number base-in picks at the same bump level (the version
  file's `version`, the changelog heading's number), merge or `chore(release)` commit alike. No new review is
  dispatched. Any other change still breaks it: a bump level changed, a bump added or removed, a release line moved,
  or a main change inside a non-release hunk's context lines. Older-engine notes in changelog entries and PR bodies
  are now written version-free ("an engine older than this release").
- **`pr base-in` runs the repo's fast check after a real merge**, in the merged checkout: `checks=pass`, or
  `checks=failed` with its exit and output tail (exit 1; the merge stays), or one `checks=due` line naming the repo's
  rules files when none is recorded. The new `sikstack repo check --fast "<command>" [--repo <name>]` records it on
  the operator's word (bare: prints it), in the marker's new top-level `fast_checks` key; an engine older than this
  release reads that key with a warning only. Up-to-date, fast-forward and renumber results and the landing's settle
  run no check.
- **`close <P>` in the main checkout makes a worktree phase's merge itself:** it reads the pass committed on the
  branch, the default branch and `worktree gate`, sets aside only what the engine writes (the generated files and a
  raised stamp are restored from HEAD and rebuilt after the merge; its own uncommitted event lines are put back), takes
  `pull --ff-only` with an upstream and merges. A staged file, or an uncommitted or untracked one the merge touches,
  stops it by name with nothing touched. The close playbook no longer says to commit the workflow state before the
  merge (that commit is what conflicted). After a stop, a pass already recorded prints `done`.
- **Accepted phases land as one batch, on one checked tree.** The close's `land` step and `pr land` queue their PR
  beside the landing lock, then land every PR queued onto the same base together: on main's confirmed tip each is
  settled onto the one before (numbered above it) and merged by `commit-tree` with the previous tip as first parent,
  in a temporary detached worktree (no checkout moves but the carrier's, below). The combined tip is pushed to the last
  PR's branch (the carrier) and its run there checks that tree: pending is a stop (rerun), red a stop naming it and
  every PR of the batch, main untouched; green, main moves to it by one fast-forward push, and each PR is verified
  merged. An accept arriving while a batch waits joins it (one wait for accepts that come together); a moved main
  rebuilds it, every head pushed before kept reachable. A lone PR whose settle makes no commit, its head on GitHub
  the one it was queued with, lands at once on its own green run. Main moves only to a tree its carrier's run read
  green, or none as the close's `ci` step reads a PR (no run in the repo, or none started on it in 10 minutes);
  0.61.0's settle merge landed unchecked. The close's reread and `ci` step read a head a waiting batch pushed as the
  engine's own.
- **A PR's head holding merges of PRs not landing with it does not land.** The head rule reads a shape, not who
  made it: `Merge pull request` commits each on the one before (a roll may sit between), the lowest on a commit of
  the base, the shape a batch landing builds. A head holding such merges of PRs not landing with it (a batch member
  left out for a change request, a moved head, a settle stop, closed, retargeted or held by a reopened phase; or
  stacked PRs GitHub merged into a branch with nothing of its own under them) stops at `land`, in `pr land` and the
  close alike, or is left out of the batch with a line. The stop names its branch and those PRs, and the ways
  forward: land them with it unless GitHub reads one merged or closed (a state gh cannot read is named unread), or
  reset the branch on the operator's word after checking which commits are its own (it lists them and names none;
  a reset drops every commit not kept). It prints no reset command, and the engine never force-pushes. A merge on
  a commit of the branch's own, such as GitHub's merge of a stacked PR into a branch with work of its own, is not read. The head is read from any clone,
  fetched when missing as GitHub serves it (`pull/<n>/head`, a fork's too). A head, base or history that cannot be
  read stops too. `close --dry-run` fetches nothing and reads no head rule: for a PR the engine does not land, it stops
  at `land` as the real close does, saying the real close reads the rule on a fetched base, and advises no hand merge.
- **A change request after Ready never lands:** a PR whose `reviewDecision` reads `CHANGES_REQUESTED` stops at `land`
  naming `phase reopen`; a queued one is left out of the batch with a line.
- **A CI stop's clears-at time is never early:** the landing's stop on main's tip now rounds it up to the minute, as
  the PR-tip stop does, so a rerun at the minute shown goes on. The wait texts (close help, `wf_ci`, the `ci` stop)
  name the recorded fields (`updated_at` as `pr record` read it, `ready_at`), not events.
- **Older engines:** an engine older than this release lands one PR at a time as before and ignores the queue and
  batch files beside the lock; run one engine version for landings in a repo.

## 0.69.0 — 2026-12-15

A tree that passed is never run again (a repeat on an unchanged tree runs nothing, in under a second), a diff runs
only what it can affect, the slowest units are rebuilt, and the API suite runs in parallel. Measured on the Mac at
this release's tree: the full smoke suite, 98 units, in 266.6 s with no cache (load 3 rising to 40, other suites
running), and the API suite, 1,662 tests, in 86.3 s (load 29 falling to 18; 321 s serially before).

- **The smoke runner runs a tree once.** `tests/run_smoke.py` stores each unit that passes, with its seconds, in the
  clone's git folder (`sikstack-smoke/results.json`, shared by every worktree), under a key of the plugin's working
  tree (staged, unstaged and untracked files count), the units' tools, the Python and the OS. A repeat on an
  unchanged tree runs nothing and names its key; a rerun runs only the units that did not pass; `--no-cache` runs
  them all. A new `tests/smoke/NN-<area>.sh` file is listed and run with no registry edit.
- **`--since <ref>` runs only what a diff can affect**, and prints each path's class: engine, release, runner or
  shared helper → every unit; an area or test file → its units; prose → the units that read prose; outside the
  plugin's inputs → nothing.
- **The slowest smoke units run in about a fifth of their old time**, with every case kept. The test helpers leave
  the engine's bytecode cached under the suite's pycache prefix instead of turning it off; the landing and base-in
  tests run their cases in parallel processes on a scratch repo built once per file (the landing test is now three
  units, 66, 66e and 66f); the words-or-code tests call the classifier in-process, with a few `phase scope` CLI
  cases kept, one of which compares the CLI with the in-process answer over the whole regex matrix.
- **No test reads a skill's sentence**, so a reword never fails a check. `tests/static_pins*.py` keep only
  structure: sizes, references that resolve (every `${CLAUDE_PLUGIN_ROOT}/` path, `sikstack:<agent>`, and
  `reference/` or `playbooks/` file), frontmatter (new: each skill and agent names itself, and no plain scalar holds
  an unquoted `: `), and the engine lints no run reaches whole. The stale-order walker is now branch-strict.
- **`sikstack-adapter keep-read <file> <phase folder>`** copies a code reader's findings file and probes into the
  phase, replacing an earlier read at the same stem whole and never nesting. It replaces read-code's and
  review-phase's `mkdir`/`mv`/`cp` steps (read-code's allowed tools now allow it).
- **`sikstack-adapter contract-patch --repo <repo> --slice-dir <slice folder> <files>`** saves a `contract:`
  return's edits as `contract.patch` (or the next free `contract-<n>.patch`) and restores only those files. It
  replaces ground.md's `git add -N` / `diff` / `reset` / `checkout` steps.
- **A slice that adds shell commands to skill prose gets one test that runs them as written** (decompose.md).
- **The close waits for the run after the Ready flip.** A draft head's run may run only the units its diff selected,
  under the same check names, so right after `gh pr ready` the close's `ci` step no longer reads those checks as
  green. With the flip recorded, it reads the runs on the tip (`gh run list --commit`): a run there not completed
  reads pending (the run that cancelled the draft's included, never red), and with no run created after the flip
  (GitHub's time: the PR's `updatedAt`, else its last ReadyForReviewEvent, `gh api graphql`) it reads pending until
  10 min after the flip, naming that time, then as before. A tip none of whose workflows that ran on it names
  `ready_for_review` (read locally with `git grep`) waits for nothing, and a PR recorded Ready reads as before.

## 0.68.0 — 2026-12-15

The engine stops making you wait, and leaves nothing behind.

- **Stream commands never wait on the default checkout.** In a phase worktree, a command that changes state hands
  the default checkout's backlog refresh to a detached refresher and returns. The refresher coalesces a burst of
  changes and catches up once the default checkout's lock frees, so `next` and `slice status` no longer take about
  5 s while that lock is held, and the default checkout's `backlog.md` follows the worktree's changes without a
  command being run there. A refresher that reaches its bound (5 renders or 60 s) with a change it has not rendered
  hands it to one successor. `SIKSTACK_REFRESH_SYNC=1` runs the refresh in the foreground (for tests only).
- **`worktree start` says what it waits on.** In a linked checkout, the phase checkout's join no longer refreshes the
  default checkout (it was waiting 5 s for a lock its own parent held), and a `waiting on sikstack:` line goes to
  stderr before the join.
- **Test and build output are caches at teardown.** An untracked entry is discarded when everything in it is a known
  cache or generated output, judged by the same rule as an ignored one: Playwright's output by what it holds (a
  `test-results/` with its `.last-run.json`, a `playwright-report/` with its `index.html`, a `blob-report/` with a
  `report.zip` or `report-*.zip`, whatever else each holds), `.vite` and `.vitest`, and a Next export `out/` holding
  `_next/` even after its `next.config.*` is gone. A mix of cache and other files still refuses, naming the entry, and
  a rename in either status column is shown as `old -> new`. When `close` stops at the teardown, its line names each
  refused path whole, or says how many lines it left out and that `worktree teardown <P>` prints them all.
- **One removable scratch form.** Every agent text that makes scratch points to
  `skills/do-whole-phase/reference/scratch.md`: a detached worktree at `<tmp>/sikstack-<P>-XXXXXX`, each install in its
  own `git init` subfolder, removed by `git worktree remove --force` (no `rm -rf`). The guard passes that form with
  the printed path written out. `close <P>` removes the phase's leftover scratch worktrees from each
  repo and drops the registration of one whose folder is gone (`--dry-run` only names them).
- **A slice can end dropped.** `slice status <S> dropped --note "<why>"` ends a slice that will not land (stopped on
  the operator's word, superseded). The note is stored as its outcome and shown in `## Slices` and `backlog.md`.
  It is refused without `--note`, and `--note` goes with `dropped` only. A dropped slice is closed: the pointer, the
  rounds, the ready set and progress skip it, a slice depending on it can start, and a phase whose slices are each
  done or dropped passes and closes. It never counts as landed: a finding ruled `fix` by a dropped fix slice is
  still refused, and it gets no `completed_at`, no commit record and no finished meter window.
- **`--depends-on` takes the short id.** `slice new --depends-on S1` and `slice deps --depends-on S1` read a bare
  suffix as `--slice` does: a slice of that phase.
- **The guard leads with the real cause.** A passed phase's own `gh pr ready` or `gh pr merge` that is not the bare
  command is refused with "only the bare command passes for <url>" first, naming what made it not bare (a pipe, a
  redirect, a word before `gh`, an option).
- **A phase can run the agent texts it changes.** For a checkout whose `agents/<name>.md` the phase changed (it
  differs from the checkout's base, its merge-base with the default branch, or has uncommitted edits) and that differs
  from the installed one, `sikstack-adapter route` prints `branch_agent=`, `branch_dispatch=` and `branch_limit=`: a project-scope copy
  under the checkout's `.claude/agents/`, which Claude Code loads at session start only.
- **Decompositions ground by default.** `decompose.md` runs the grounding read by default, and `sikstack-adapter
  route` prints an `advice=` line naming `reference/ground.md` for a decomposition whose plan neither runs nor names
  it.
- **The guard reads a default.** In an `rm -rf` target and in an agent's paths (`git -C`, `cd`, `--git-dir`,
  `SIKSTACK_ROOT`), `${NAME:-word}` reads NAME's value, or the word when that value is empty. A name the hook's
  environment does not hold (the shell may), or any `$` left over (`${#NAME}`, `$1`), makes the path unreadable
  (denied), never the word or a relative path. Before, `rm -rf "${HOME:-/tmp}/x"` run from a temp folder passed.
- **sikstack.com** names a dropped slice's status (Dropped) and counts it in a phase's progress. This ships with the
  next production deploy, on the operator's word.

## 0.67.0 — 2026-12-15

Every size cap comes from a limit Claude Code documents.

- **One caps table.** `scripts/wf_caps.py` holds per kind Claude Code's documented limit as the hard cap, with its
  source page: any file an agent reads 61,440 B (one Read, 25,000 tokens), a `SKILL.md` body 500 lines, a `CLAUDE.md`
  or rules file 200 lines, a description plus `when_to_use` 1,536 characters, hook output 10,000 characters. The soft
  cap is half of it and the near line 80%; both are derived there, and every cap below reads them.
- **No per-file budget.** `tests/text_budget.json`, its `--write` ratchet and the review skill's own byte pin are
  gone, so editing a skill no longer touches a budget file. `tests/text_budget.py` checks each kind: above the hard cap it fails naming file, size and
  cap; above the near line it prints one line asking for a split or a cut to the soft cap, never a trim to just under
  the line. The session-start card is held to the hook kind's soft cap, 5,000 characters (was 4,096 B).
- **The changelog rolls at the table's numbers.** The landing moves the oldest releases when the landed
  `CHANGELOG.md` is above the near line (49,152 B; was 32,768 B), down to at most the soft cap (30,720 B; was
  20,480 B). `pr base-in` and the landing warn above the same near line (was 40,960 B), never below the roll's trigger.
- **The notebook budget is the near line.** A phase notebook warns above 49,152 B (was 40,960 B), and the advice
  names 30,720 B as where the moves should bring it.
- **A durable doc near the cap gets one advice line.** `sikstack check` warns, in any workspace, for each
  `docs/current/**/*.md` (a part file too) above the near line, naming its size, the soft cap and the split layout:
  the doc keeps the headings readers address and its newest text, older whole sections move byte for byte to
  `docs/current/<doc>/NN.md` (a higher number is newer), each at most the soft cap, named in one line at the doc's
  head. The exit is unaffected.
- **A product file near the cap gets one advice line.** `phase scope <P>` prints one `note: size:` line per changed
  product file present at the head (a name git quotes by default included: a Korean name, a quote, a backslash, a control character) above the
  near line or the hard cap (split it, or cut it to the soft cap), and one
  for a file above the near line at the base left between the soft cap and the near line (trimmed, not cut); never a
  failure. Lock files, files git marks `linguist-generated` or `linguist-vendored`, `*.min.*`, `*.map`, binaries and
  deleted files get none. `--json` carries the lines in `notes`; `files` is unchanged.
- **The skills read the parts.** The QA sweep and a gated review read `docs/current/qa/*.md` beside `qa.md`'s
  `## Regression Checklist`; the template `architecture.md` names the layout.

## 0.66.0 — 2026-12-15

Review rounds fix only what must be fixed, where it was found.

- **Rounds run unasked only for a Must fix.** A review with at least one Must fix runs its fix round with no stop,
  and that round takes the review's suggestions too. Suggestions are no longer fixed unasked on their own.
- **A suggestion-only review passes with no round.** The operator is asked once, on the accept stop they already
  get (the gate's walkthrough, or a waived gate's report, which now comes before the pass is recorded), whether to
  fix the suggestions now or file them. "Fix them" runs one fix and its check, then asks again; an accept that says
  nothing about them files them on the agenda.
- **The operator's words file a finding on a waived gate.** A pass-record ruling may carry `words: operator:
  "<their literal words>"`: on a waived gate an upheld finding in lines the phase changed then holds as `agenda`, so
  the gate no longer has to be switched to required to file a suggestion. The accept's words, even a bare "accept",
  go onto each ruling it settles. A required gate keeps the operator's words on the gate (`gate clear --words`): its
  rulings stay `decision`, and `agenda` with words is refused there like `agenda` without them, so a ruling's words
  never stand in for the gate's. `drop` or `out-of-model` with or without words are still
  refused in changed lines; a malformed `words` fails `check`.
- **A re-read reopens only what a fix broke.** A re-read of a fix opens another round only for a regression (its
  probe passes at the round's start and fails at the tip) or a finding over the Must-fix bar, which the orchestrator
  calls, not the fixer. Anything else it finds goes to the accept question.
- **Small fixes run inside the review.** When a finding has a kept probe that fails before and passes after, the
  blind reader reads the fix once, and the fix stays inside the files the phase already changed with no shared
  contract touched, the review fixes it itself. Each class still gets its own fix-slice record and its own commit,
  split by the recipe in `skills/review-phase/reference/rounds.md`. Anything else still gets its own fix slice.
- **The full suite runs once per round,** at the round's final tip; a fix runs only its fast checks. The blind
  reader is dispatched before validation, so the two run side by side.
- **The pass agrees with `phase archive`:** its lines no longer say not to archive a single phase, and name archiving only when nothing is left to close (an unmerged PR branch, a PR still due or a worktree set names the close instead).

## 0.65.0 — 2026-12-15

Words-only fixes take one light check, not a chain of review rounds.

- **Comments in JS/TS and YAML read as words.** `phase scope --base/--head` prints `diff=words` for a range that
  changes only whole-line `//` and `/* */` comments in `.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs`, `.mts` and `.cts`
  files, or whole-line `#` comments in `.yml` and `.yaml` files (blank lines in code count too). Kept as code: a
  template, JSX text, a YAML block or multi-line scalar, a directive comment (`@ts-expect-error`,
  `eslint-disable-next-line`, a JSDoc tag, `renovate:`, `yamllint disable`, ...) and the lines right after it, a
  shebang, and a file the reader cannot follow, such as one with a `/` after `)`, `}`, `of`, `yield` or `await` (in
  TS, after an operand across a line break) whose regex and division readings end its line apart. After a `.`, `?.`
  or `#` the reader makes no claim (a member's dot or a number's, as in `1. in /re/`): a `/` right after it, or after
  a word there that leads apart as a name and as a keyword (`o.new`, `1. in`), is read both ways too, and a `<` there
  makes the file code. A `#!` line in Python now counts as a shebang only on line 1.
- **A test title alone reads as words.** A JS/TS test file whose only change is a plain-string `describe`, `it`,
  `test` or `suite` title reads as words when, at the base and the head, no tracked JS/TS file calls a runner key
  (a call whose name starts `to` or `match` and ends `Snapshot` or `Screenshot`, `snapshotPathTemplate`,
  `customSnapshot…`, `currentTestName`, `testInfo`, `.info()`, `task.name`, `this.test`, `this.currentTest`), no
  other tracked file holds the title's text (a stored
  snapshot, a `grep:` config, a `-t` script) and no twin title is in its file. A title holding `${…}` or `@`, or in a
  file whose text says `snapshot` (any case), stays code, as does a Python test's name.
- **A wording mistake is found everywhere at once.** A review finding for a wording mistake lists every place it sits
  on the branch, across the whole phase range and every repo, with the search that found them, so one fix covers all.
- **A words-only suggestion carries its checked text.** The suggestion gives its replacement text, checked against
  the engine by a run it names; the fix applies it verbatim, and the light check confirms it landed as given with no
  new hunt.
- **A passing review's words-only suggestions take the shortcut.** A review that passes with only words-only suggestions (its first run, the suggestion check or a closing run) gets one path: a `fix` slice the orchestrator runs, `diff=words` from `phase scope` (else a round), the light check, `heads` at the tip and the pass recorded, with no further review dispatch.

## 0.64.0 — 2026-12-15

A team's one-component-per-PR rule, opted into per repo; every other repo sees only two new advice lines.

- **A strict component record.** `pr components --record --strict` (on the operator's word) adds `strict: true` to
  a repo's record and keeps its components and root (`--evidence` there replaces only the evidence; only `--component`
  or `--root` re-record them); a re-record keeps it, `--no-strict` removes the key, and only `true` validates.
  `recorded=` and `pr check`'s `component_record=` say ` strict` only when it is on.
- **Under strict, a crossing is a stop.** `pr check` fails a branch touching two or more components
  (`component_fail=`, pointing at `pr carve`, in place of `component_warn=`); `pr carve` stops after its route lines on
  every commit touching two or more components after shared routing, naming each in one message and writing nothing,
  unless `--split` (on the operator's word) splits them by path as before. A base merge's own edits never stop it.
- **Advice lines, in every mode.** `pr carve` prints `crossing=` for each commit split across components (its message
  copied onto each part; after ` -- `, each component's files, shared ones as routed) and `shared_lowest=` for each
  shared-only commit sent to the lowest component; its other lines and carved tips are unchanged.
- **The pr skill's rewrite.** `reference/stack.md` rewrites a crossing commit into one commit per component on the
  unpushed working branch by one script run in one `bash <file>` call, each part's files from its `crossing=` line,
  keeping the author, the trailers and the body as git's whitespace cleanup leaves it (`#` lines included, whatever
  `commit.cleanup` says). The script never touches the operator's checkout: it works in a temporary detached worktree
  at the first crossing commit's parent, and only on success moves the branch (`git reset --soft`) to a tip whose
  tree is byte-identical, so every file, index entry and ignored file stays as it was. It prints the old tip and the
  temporary worktree first; a file that does not parse runs nothing, and after any non-zero exit the agent runs the
  printed `git worktree remove --force <tmp>`. A path holding ` | ` or ` -- ` takes `--split`.
- **Older engines:** an engine older than this release reads a strict record as malformed (`check` errors, `pr carve` is
  refused, its `pr check` falls back to the no-record rule); the stamp a new engine's `--record` raises keeps them
  read-only. Records without the key are unchanged.

## 0.63.0 — 2026-12-15

Slices see the phase, not just the plan.

- **Every slice works from the phase.** The slice executor, of every kind, reads the phase's `intent.md` (its
  *Confirmed Intent*) and `topics/walkthrough.md` as well as its `plan.md`: the plan names the goal and what must hold,
  and the how is the executor's. Before it returns it finds what runs through what it changed (callers, the other
  states of that code, the walkthrough lines through it, the kept reproductions) and reruns them, one that fails on
  the base too, to tell its own side effect from a problem the base already had. A side effect of its
  change is fixed in the slice, or reported when fixing it would leave the goal; its verdict gains `rerun` and
  `side_effects`. A reported side effect does not park: the orchestrator makes it a fix slice or an agenda item.
  `route`'s line for an implementation or docs slice now reads `playbook=none (<kind>: no playbook; the plan and its
  phase are the brief)`.
- **Plans say less.** `do-whole-phase`'s plan step asks for the goal and what must hold, not the how. The fix
  playbook drops its lines holding a fix to its class and to one unchanged case its plan names (the executor's own
  text covers both), and DECOMP's fast check is what runs through a slice's change, not only the tests it touches.
- **The code reader keeps its probes.** It leaves each probe as a file in `repro/` beside its findings file: small,
  the checkout its argument, exiting 0 when the problem is gone, 1 while it shows, 2 when it cannot run (its own
  crash included), with no `.git` and no machine path. It still runs them on the scratch worktree it removes and stays
  blind: it is never told where they are kept. The review (and `read-code` in a phase) gives each reader its own
  output folder, copies the files of its `repro/` into `topics/repro/<findings-file stem>/` by the commands the skills
  name (a test runs them), keeps a probe for each finding it upholds or says why none can exist, and writes the upheld
  ruling's `run` as the command that reruns it (`{<repo>}` for the checkout, so no machine path; `wf_record.py`'s
  docstring). A second read at one head (an in-phase `read-code`, then the review; a failed read retried) replaces the
  first whole: its findings file, its probes (the old folder is moved into the reader's temp folder, so nothing is
  deleted) and its rulings. Every rewrite of the record carries the other rulings' `run` lines verbatim, and the
  review reruns them all, so a closing run sees what a fix reopened.

