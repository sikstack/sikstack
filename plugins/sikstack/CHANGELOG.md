# Changelog

The sikstack plugin's releases, newest first. A version is semver, in `.claude-plugin/plugin.json`; any change under
`plugins/sikstack/**` bumps it in the same pull request (CI checks it), and a user pulls an update only when it moves.
Each entry says what changed and, when an install needs a manual step, a **Migration notes** line.

Older releases are in `changelog/NN.md` (a higher number holds newer releases); the engine reads this file and then those in descending `NN` as one changelog. A branch never moves releases out of this file: the landing does, in one commit on top of its merge, when the landed file is above the read cap's near line (49,152 B, `scripts/wf_caps.py`), moving its oldest releases, cut at a release heading, byte for byte, to the next `changelog/NN.md` until it is at most the soft cap (30,720 B).

Before 1.0.0 the same engine shipped as the agentic workspace's installer (`bootstrap_agentic_workspace.sh`), one
integer version per release, `## v<N>` below; that history continues here.

The plugin is numbered 0.x until it is declared 1.0. Releases 1.0.0, 2.0.0 and 2.1.0 came before this numbering; an
install on any of them updates to 0.3.0, because `claude plugin update` follows a changed version, not a higher one.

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

## 0.62.0 — 2026-12-15

Private PR previews: nothing reaches GitHub before your word. When the review would pass, each branch gets a private,
read-only preview in your Library; your `accept` pushes it and opens a plain PR from exactly what the preview showed.

- **`pr preview <P> [--repo <name>] [--branch <b>] [--title "<PR title>"] [--asset NAME=PATH]...`** saves one native
  document per recorded branch, Members-only, in the workspace's own Library project (its name read from
  `GET /api/usage` with the linked org's own key): the branch and base, the PR title, the body file `pr check` reads
  byte for byte, the files changed and each screenshot. A re-preview is the next version of the same document, never
  of another phase's or branch's. With no Library key for the linked org (or no link) it writes a local file in
  `topics/` and prints each branch's own line to run once signed in; a Library save
  that fails (a body the native grammar refuses, such as a template's HTML comment, a `<details>` block or a relative
  link; a refused request) gets that local file too, exit 0, the save's own line named, and an earlier Library
  document of the branch is no longer its preview. A linked workspace whose server is down is refused before anything
  is written (exit 1). A re-preview keeps the branch's previewed title and screenshots unless `--title`, `--asset` or
  `--no-assets` (none) replaces them (a first one with no `--title` takes the phase name); the screenshots' copies
  stay through a Library save. Every file a preview records, `topics/pr-preview.<branch tag>.<hash of its bytes>.<ext>`
  (each branch's own whatever the branch, repo and asset names), never changes: a run adds files, writes the entry and
  only then removes what it no longer names. It records a top-level `previews` entry per branch, with the title and
  screenshots it showed and the Library version its save made (`check` validates it; older engines' `check` passes on
  it); the printed URL (`?v=<n>`) and the phase page open exactly that version, so a run stopped anywhere (Ctrl-C, a
  failed save or write) leaves the earlier preview whole: every link the engine prints or the page draws opens the
  recorded version, and a version a stopped run saved is a newer one the reader offers ("Read v2"), never the preview.
  A save answering no Library path or version counts as a failed save. Asset names compare case-blind (`Home` and
  `home` are one name). It never pushes or runs `gh`.
- **The pass pushes nothing.** `next` and the pass print `pr_preview=due` (`pr_draft=due` is gone). The `pr` skill's
  `close.md` has *Preview the branches* (the would-pass, no stop) and *Open on the word*: at `close`'s `reread`, a
  branch whose body file and tip still match its preview is pushed (never `--force`) and opened with one plain
  `gh pr create --title '<the previewed title>' --body-file` (never `--draft`), then `pr record --url`; a changed one
  is previewed again by the line the reread prints for it (`pr preview <P> [--repo <name>] --branch <b>`), which
  leaves every other branch's preview as it was, and asked again.
  The body is never edited after the open; its details line reads "Details and screenshots: the first comment below".
  A waived gate stops after the pass for your word. Carved branches are previewed and opened bottom-up the same way:
  each with its own body, and the guard reads a carved tip the carve wrote as the working head the review read.
  `pr carve` drops the working branch's preview with its entry.
  CI now first runs after the open, so a red run is read by `close`'s `ci` step.
- **The guard holds an unopened branch** of a phase whose gate is required and not cleared: its `git push` and
  `gh pr create` are denied until `gate clear`, whatever a read says. An executor is denied `pr preview`.
- **`pr record --url`** records the PR's state (`ready` for a plain PR); the warning about a Ready PR before the pass is
  gone.
- **The phase page** links each branch's preview at the version it recorded (only a document in the workspace's own
  project; the reader's older-version state when a later version exists), and draws no preview,
  ready, local only (naming the file the engine recorded) and PR opened.
- The texts that said drafts (`pr` skill, `close.md`, `open.md`, `body.md`, `stack.md`, `reopen.md`, `commit`, and
  `do-whole-phase`'s `review.md`, `verdicts.md` and `decomposition.md`) say the preview and the word; `open.md` now
  covers a refused open, a stack's order and a legacy draft. No text cap was raised.
- **Migration notes:** a phase recorded under the old rule (a draft URL) still closes and flips its draft at `ready`.
  If your stored repo convention says PRs open as drafts, rewrite it with `sikstack repo convention --confirm` on your
  own word.

## 0.61.0 — 2026-12-15

Land only onto checked tips: a tip with no run yet, on a ref whose earlier tips had runs, is unconfirmed, never "no CI".

- **A fresh PR tip reads pending.** `gh pr checks` stays the close's `ci` verdict. When it reads no checks, one `gh
  run list --branch <head>` read follows: a tip with no run, on a branch whose earlier tips had runs (or, with none
  there, in a repo with `pull_request` runs), stops at `ci` with the watch command instead of landing. A PR GitHub
  reads `CONFLICTING` (now read in the reread's `gh pr view`) gets no `pull_request` run at all, so its stop names the
  conflict and `pr base-in`, never a wait. A runless tip waits until 10 minutes after the latest event the engine
  recorded for it: its committer date, the `updated_at` `pr record` read (its push) and the Ready flip (`ready_at`,
  stamped by the first read that sees the PR Ready, and stamped again after a read sees it a draft). The stop names
  that time; then it reads `none (no run started in 10 min)` and goes on. The live `updatedAt` never counts, so a
  comment, a label or a review restarts nothing, and a run a label starts is waited on only once GitHub lists it. A
  repo with no runs reads `none` as before. When gh cannot read the CI (`gh pr checks` or that `gh run
  list` fails), the `ci` stop names gh's error and says to fix gh, never a watch command that cannot wait.
- **The land confirms main's tip first.** Each try fetches the base and reads its tip against the workflows its
  earlier tip ran, before the settle: one `gh run list` read per event (`push`, `workflow_run`), so no number of
  `schedule` or `workflow_dispatch` runs hides them, and a `workflow_dispatch` deploy is never waited on. A run of
  that set queued, in progress, failed, or not started yet on the tip stops `close` and `pr land` before that try
  pushes anything. On the first try the PR branch, its recorded head and the base stay as they were, so the rerun once
  main is green reads the PR's CI unchanged; on a later try the stop says this landing pushed its settle onto a
  confirmed tip to the PR branch and names that head (the close records it). The settle takes in the tip it confirmed by its
  sha, so a fetch in another worktree meanwhile never lands an unread tip. The stop names each run and `gh run watch <id> --exit-status` (or the read to make; one
  not started yet also says a `paths:` filter or `[skip ci]` may skip it and the time the stop clears). It is a stop,
  never a wait; one not started 10 minutes after the tip's committer date (not its push) is not waited on (one
  `land:` line). A green set, or a repo with no runs, lands as before. Where main has push CI, the retry after
  another landing moved main stops on the moved tip. The land's own settle merge still lands unchecked: main's push
  CI checks it, and the next landing waits on that.
- **The land says two things it used to leave unsaid.** One `land: warning:` line when the changelog it pushed is
  above the 40,960 B warning line, saying why no roll moved it (no `changelog/` archive, a gap, or the roll's own
  note). One when the base's `.claude-plugin/plugin.json` names the running plugin at a version above this engine's,
  with the update command. Both warn and never stop.
- **A branch that changes `pr check` names its own rule.** On a branch changing the running engine's own pr-check
  rule files (`scripts/wf_pr_check.py`, `scripts/wf_components.py`), `pr check` prints one `pr_check_self=` line.
  The line names this engine's version and the files, says to keep a case the fix accepts out of commit messages and
  the body, and gives the branch engine's exact command, whose `pr_check=pass` counts for this close. The verdict and
  exit stay the installed run's, and the close's reread text names the same command.
- `wf_land.py`'s lock and pending record moved to `wf_land_lock.py` (a pure move), and the landing tests' stub `gh`
  moved to `tests/land_stub.py`.

## 0.60.1 — 2026-12-15

- **The guard stops an EnterWorktree that would fail.** After a Bash `cd` moves the session into another repository
  (a nested product repo), `EnterWorktree` with the path of a worktree of the first one asks Claude Code's safety
  question, takes the operator's yes, and then fails ("is not a registered worktree of"). The guard now also runs on
  `EnterWorktree`: when the path is a worktree of a repository other than the one the session's folder is in, and not
  of one nested inside it, it denies the call at once, before the question, naming the folder to `cd` to; the call
  from there enters without a question. Everything else passes silently, as before: the right folder, a name-only
  call, a non-git folder, a path that is no worktree, and bad input. `ExitWorktree` is not checked: from a folder a
  `cd` moved, it left the worktree with no question in a run.

## 0.60.0 — 2026-12-15

Lookups run on Claude Code's own Explore.

- **`sikstack:Explore` is retired.** The explore row dispatches Claude Code's built-in `Explore`, which is read-only
  (no Edit, Write or NotebookEdit) and starts without CLAUDE.md and the git status snapshot, as the plugin's agent
  did. `route --explore` and the bare route table name it bare (`subagent_type=Explore`); the row's model and effort
  (haiku @ xhigh, sonnet behind a loopback proxy) and its `[claude.explore]` override are unchanged. The built-in
  runs on Opus when no model is passed, so the orchestrator always passes the row's model and effort; it does not
  know the workspace's read commands, so a past-work question names `sikstack find` or `sikstack cold fetch`.
- **The guard no longer limits a lookup's Bash.** The rule that let `sikstack:Explore` run only `sikstack find` and
  `sikstack cold fetch` went with the agent; the built-in's Bash is read-only by its own instructions, as it already
  was for every main-session lookup. The meter still reads old `sikstack:Explore` spans as the explore row.

## 0.59.0 — 2026-12-15

Run-loop and tool rough edges.

- **A wave slice's file outside every set joins its set.** Each wave slice's `## Wave` block lists every product path
  outside its own set that was dirty at its dispatch. A product path a returning slice reports joins that slice's
  `## Wave` set line, with one `advice:` line, only when it was not on that list, no check stop names it and no other
  slice's set holds it, whatever that slice's state (not started, in flight, waiting to commit or committed); the run
  goes on, and its commit and every later `## Wave` block read it as part of that set. Any other reported path is a
  check stop. A dirty path no slice reported is no stop while another slice runs (it may be that slice's edit) and no
  commit takes it; once none runs it is a check stop, as before. The executor edits a file in no set (no breakdown
  block and no `## Wave` set line holds it) and names it in `files_changed`; one on the list or already dirty before
  its edit, or in any other slice's set, started or not, still returns `needs_operator`.
- **DECOMP finds every copy of a list.** A slice that changes a list, enum or set of kinds gets every copy of it in its
  set: DECOMP searches the whole repo, every package and its tests, for each value.
- **`section` takes the text inline.** `section <P> <name> --append "<text>"`, `--replace "<text>"` and
  `--entry K --replace "<text>"` write what the stdin form writes; a bare flag still reads `--file`, else stdin.
  Inline text with `--file` is refused in one line, and so is a text that starts with `-` and has no space (give it
  as `--append=-x`, by `--file` or on stdin). Any argument of exactly `-` (`--replace -`, `--replace - Decisions`,
  `--replace=-`, `--pointer -`, an unquoted name `Risks - open`, in any order or abbreviation) is refused too, writing
  nothing: it is the stdin marker, never a name, value or text, so give text on stdin to the bare flag or by `--file`,
  and a name with spaces in quotes.
- **The code reader's scratch copy is a detached worktree.** It runs `mktemp -d`, then
  `git -C <repo> worktree add --detach <dir> <head>` with the path written out and no redirect, probes inside it and
  ends with `git -C <repo> worktree remove --force <dir>`, after a failed probe too, instead of a `git archive` export
  that only `rm -rf` could remove. The worktree shares the repo's git dir, so a throwaway install, or any probe that
  writes git state, runs in its own `git init` folder inside it.
- **No single smoke test sets CI's time.** The landing test splits into Tests 66, 66b, 66c and 66d (one per test
  file), the shard weights in `tests/run_smoke.py` are CI's measured unit times, and CI runs 4 shards, each 2 units
  at once.

## 0.58.1 — 2026-12-15

- **The post-compaction hook no longer waits on the default checkout.** In a worktree phase's checkout whose pull
  brought files, the resume card ran the default checkout's dashboard refresh (`check` there) and waited for it: up to
  5 s more when that checkout was busy, outside the hook's cloud budget. The hook now skips that refresh, so its wait
  is the cloud budget plus local work; the stream's next ordinary command (`next`, any state change) still refreshes
  the default checkout's `backlog.md` as before.
- **The code reader writes outside the workspace.** The review and `read-code` gave the blind reader an output path in
  the phase's `topics/`, inside the `.sikstack/` it may not read. The reader now writes to a fresh `mktemp -d` folder,
  named by head as before, and the dispatcher copies the file into `topics/` under the same name when it returns; the
  record reads it there unchanged.

## 0.58.0 — 2026-12-15

- **The close's look-back can send without asking.** `[feedback] at_close = "send"` in `.sikstack/config.toml` is the
  operator's standing word: a real `close=done` follows `feedback=send`, and the pr skill's *Look back* drafts its
  reports as before and sends each one, by the same file-on-stdin form, with no question, then lists what it sent.
  `true` (or no setting) still asks once and `false` still turns it off; another value reads as on with a warning
  naming the three.

