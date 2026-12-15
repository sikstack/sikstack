# Changelog

The sikstack plugin's releases, newest first. A version is semver, in `.claude-plugin/plugin.json`; any change under
`plugins/sikstack/**` bumps it in the same pull request (CI checks it), and a user pulls an update only when it moves.
Each entry says what changed and, when an install needs a manual step, a **Migration notes** line.

Older releases are in `changelog/NN.md` (a higher number holds newer releases); the engine reads this file and then those in descending `NN` as one changelog. A branch never moves releases out of this file: the landing does, in one commit on top of its merge, when the landed file is above 32,768 B, moving its oldest releases, cut at a release heading, byte for byte, to the next `changelog/NN.md` until it is at most 20,480 B.

Before 1.0.0 the same engine shipped as the agentic workspace's installer (`bootstrap_agentic_workspace.sh`), one
integer version per release, `## v<N>` below; that history continues here.

The plugin is numbered 0.x until it is declared 1.0. Releases 1.0.0, 2.0.0 and 2.1.0 came before this numbering; an
install on any of them updates to 0.3.0, because `claude plugin update` follows a changed version, not a higher one.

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

## 0.57.0 — 2026-12-15

PRs per component: a phase that changes two components of a monorepo opens one branch, one body and one PR for each.

- **A confirmed component record.** `pr components [--repo <name>]` proposes a repo's components (top-level folders
  holding `pyproject.toml`, `go.mod` or `package.json`; the root a component when it holds one, else shared) and
  compares them with the record; the orchestrator's `--record` stores the operator's list in the marker's optional
  `components` key (`repo: null` on a single-repo host); a nested package is named with `--component NAME=PATH`. A
  repo with no record works as before.
- **Two warnings, never a fail.** `pr check` names the components a branch touches (from the record, else by the
  proposal's one rule: a component is a top-level folder with a build file; a nested manifest names none) and prints
  `component_warn=` at two or more; with a record,
  `scope_warn=` when the `--title`'s `type(scope)` names a component the diff does not touch or leaves out one it
  does. Both end at `pr_check=warn`, exit 0.
- **The carve.** `pr carve <P> [--repo <name>] [--stack <upper>=<lower>] [--name <component>=<branch>]` turns the
  repo's one working branch into one branch per component its commits touched, with no checkout moved: each run
  rebuilds them from scratch by path (a temporary index and `commit-tree`, git 2.40 or later) from a working branch
  that holds its base, each starting at the base's tip (an upper one at its lower's), so a base merged on the working
  branch, conflicts resolved there included, needs nothing more. A commit crossing components splits by path; a stack
  is only what you declare; the carved tops must equal the working tree. It records each branch's PR entry. The carve
  runs before the drafts open, never after: until then, fixes and the base go on the working branch (`pr base-in`
  takes the base there, on the branch the carve reads only), and a commit made on a carved branch stops the carve,
  naming it; once they open, fixes, `pr base-in` and `phase reopen --branch` go on the carved branches (another carved
  repo is left out of that reopen, on a `reopen_left=` line), and `pr carve` refuses once one has a recorded PR.
- **One body per branch.** Once a repo records two or more branches, each reads its own
  `topics/pr-body[-<repo>]--<branch slug>.md` and details file; an upper branch's body opens with the series line the
  carve prints. Carved branches' drafts open after the pass (the guard holds a carved tip's push until then), and
  their CI is read before `close`.
- **A stack lands bottom-up.** The close lands an entry stacked on another of the same phase only after its lower
  merges, then prints the retarget and `pr record`, one command per line. Landing, `pr base-in` and the `pr_stack=`
  steps run in the worktree holding the branch, else in a temporary `git worktree add` removed after: the working
  checkout never switches.
- The guard denies an executor `pr components --record` and `pr carve`. The commit, pr, create-phase and decomposition
  texts say: commit by component, then topic; name one working branch per repo plus its stacks ("web on api") in
  `Branches:`; carve before the review writes the bodies.
- **Migration notes:** a phase in flight that records two branches in one repo (a stack through `pr branch`) now
  reads `topics/pr-body[-<repo>]--<branch slug>.md` and its details file: rename them. The dead `works/pr-rules.json`
  root-install path is gone (no install reached it).

## 0.56.1 — 2026-12-14

- **The smoke suite's slow-link checks hold under parallel load.** Test 22b's slow pull, push and resend rows judge
  their 10 s floor by the fake sikstack's own pacing (each paced transfer's span, which a busy machine can only
  lengthen) instead of a wall clock less a start measured once, which a load spike inflated and so failed the rows
  under `run_smoke.py` beside another suite. A new row shows the same judge calls a link too fast for the floor a
  miss. Its upper bounds, and Test 22's held-lock hook row, judge the engine's whole cloud time, not its start-up:
  timed in-process, the whole time from the cloud boundary's entry to its return (the lock wait, every request, the
  command's own run and every wait or write around them), against the hook's 9 s (and 2 s), the stall rows' 22 s, or
  behind the HTTPS proxy an ordinary command's 15 s (one set-up window, never two); the whole command is held under
  the hook's real 15 s. Its in-process rows run on a 0.5 clock, not
  the suite's 0.1 (limits of 0.1-0.2 s of wall time). Rows that judge no wait (22b's 9 MB split, Test 33b) run the
  engine on the shipped clock, so a 1 s stall on a busy machine no longer refuses their requests. The plugin itself is
  unchanged.
- **Two test files are under the 40,960 B warning line again.** Test 29's guard-hook checks moved, byte for byte, to
  Test 29b (`tests/smoke/43-guard.sh`, run after Test 29), and the skill and design-template pins from
  `tests/static_pins.py` to `tests/static_pins_skills.py`, which Test 0 runs in the same namespace.

## 0.56.0 — 2026-12-14

- **The engine refuses only for an invariant or valid workflow state; the rest is advice.** `contract.md` says so in
  one line, and each row of its rules table names what it protects.
- **The pass record keeps R0 and R1 only.** A record of `heads` and `rulings` is enough (`kind` and `code_reader` are
  optional; with no `code_reader` every `topics/code-read*.md` is read). R2-R7, L1 and L2 are gone: a plan or result
  states its claims in any form, or none. An upheld finding in changed lines is still `fix` (or, on a required gate,
  `decision`). The `[review]` table in `config.toml` is no longer read, so an unreadable one refuses nothing. `pr
  check` prints no `claims=` line. The review skill is about half its size and keeps those checks as suggestions.
- **A clean merge of main keeps a review current.** R0 holds when the recorded head's own diff matches the tip's
  (`git patch-id --verbatim`): a merge that touches only other files keeps the record, and so does the guard's hold
  on an unpassed phase's PR branch. A phase commit, a merge commit's own edit or a main change inside the phase hunk's
  context still re-stales it.
- **Guessed commands answer.** `worktree list` runs `worktree status`, and `agenda-list` and `agenda list` run
  `agenda`. `phase list`, `phase show <P>`, `phase status <P>` with no status and `sikstack route <slice>` print the
  right command (exit 2). `slice deps` on a done slice and an `agenda-split` naming every item print `advice:` instead
  of refusing. `task` is an agenda item kind.
- **The engine is held per file.** No line total: each engine `.py`, like every plugin file, stays under the file cap
  (`tests/text_budget.py`: a warning above 40,960 B, a failure above 61,440 B).

## 0.55.0 — 2026-12-14

Parallel phases land without fighting over the changelog archive.

- **The landing moves old releases.** A branch never writes `changelog/` any more. When the landed `CHANGELOG.md` is
  above 32,768 B and the `changelog/` folder beside it is numbered 01..N, the landing adds one commit on top of its
  merge. That commit moves the oldest releases, cut at a release heading, byte for byte, into the next `changelog/NN.md` until the
  file is at most 20,480 B. Both commits go to main in the same compare-and-swap push. When the push is refused
  because main moved, both are dropped and the retry starts from the fresh main. If a release that would move has a
  heading that is not a release, or one held twice, the landing stops before pushing anything. If the text that would
  move holds a `## ` line inside a fenced block or a link reference definition (`[1.0.0]: <url>`), nothing moves: one
  `land:` line says why and the landing goes on. The verify and a
  rerun's re-check read the merge under its roll. Two branches cut from one main now land back to back with no
  conflict, where two hand rolls into the same `NN.md` used to stop the second.
- **`pr base-in` only warns.** A merge that leaves the changelog above 40,960 B beside an archive prints one
  `warning:` line saying the landing moves the oldest releases. Test 0b's CHANGELOG case now sets its copy to exactly
  41,000 B, so a real changelog above the warning line is a warning there too, not a red.
- **`pr check` reads a wildcard domain as a domain.** A wildcard over sikstack.com subdomains in a body or commit
  message no longer fails `workspace_path`; `.sikstack/works`, `.sikstack` and `(.sikstack)` still do.
- **Text.** `agenda-feedback`'s module text says the server's stored triage row decides Filed, and close's look-back
  says the server takes 30 reports per install per 15 minutes.

## 0.54.1 — 2026-12-14

- **The review skill fits its text cap again.** 0.53.0 and 0.54.0 each stayed under `skills/review-phase/SKILL.md`'s
  12,288 B cap alone and went 36 B over together, so main's text budget failed and 0.54.0 was never published. The
  base checkout's cleanup line says only its two commands. This release carries 0.54.0's changes.

## 0.54.0 — 2026-12-14

- **A running session follows a plugin update.** The engine and adapter entries (`sikstack`, `sikstack-adapter`),
  started from a cache version folder that is no longer installed, run the entry of a newer user-scope install (a
  sibling version folder) instead, with the same arguments and environment. A project or local install alone, an
  older or unparsed version, a checkout's `bin/`, an installed version and any unreadable or missing install record
  run themselves as before. Hook scripts run from the session's own version; an adapter call a hook makes (the
  SessionStart hook's `compact-resume`) follows the installed version like any other adapter call. A session started
  on an older version follows only after one restart.
- **An executor can open the review's base checkout.** The guard lets an executor-class agent run
  `git worktree add --detach <temp path> [<commit>]` and `git worktree remove [--force|-f] <temp path>` in the
  session's repo; every other worktree write keeps its denial and reason. A git call inside a linked worktree in a
  temp folder is judged as the repository it belongs to, so the session repo's stash, branches and worktrees stay
  guarded from there. `review-phase` names the cleanup.
- **The claims field reads in every form its sibling fields take.** The pass record's R4 reads `claims` as a list
  item of any marker (`-`, `*`, `+`, `1.`, `1)`), bold or backticked, with a parenthetical (no nested parentheses)
  before the colon (`- claims (each with its run):`, `- **claims (…):**`). A refusal names the form it reads.

## 0.53.0 — 2026-12-14

A plan is tested against the code it lands in before slices build on it, and a decomposition no longer waits for an
approval in `auto`.

- **Grounding.** When a phase adds or reshapes a table, a stored field or state, a migration, or an API or wire
  contract, or its objective needs something remembered across requests (when unsure, ground), the `DECOMP` first
  finds every table, store and write path that already holds that state at head, and the owners' open PRs in that
  area (`gh pr list --limit 1000 --json files` matched against the area's paths, `gh pr view`; read-only), in
  `topics/grounding.md`: the PRs matched beside the command run, or `not read: <why>`. The procedure is the
  new `do-whole-phase/reference/ground.md`; `decompose.md` keeps the trigger and a pointer, so other phases cut as
  before.
- **Approaches, judged blind.** It writes two or three approaches under neutral labels, and one fresh agent judges
  them against the intent and the grounding without being told which is the `DECOMP`'s own. A pick that turns on
  what the brief does not say is a fork for the operator.
- **Contract by spike.** A new or reshaped shared contract is settled by a `research` spike (one end-to-end path in a
  scratch copy of the repo) and a `DECOMP2`, not on paper.
- **Back to DECOMP.** An executor that could build on the contract only by working around it returns `blocked` with a
  `blocker: contract: …`; the orchestrator, in a wave too, saves the slice's edits, staged or not, as a binary-safe
  patch against `HEAD` in its folder, restores only the slice's own files to `HEAD`, sets it back to `todo` (a
  `blocked` slice on disk stops every new start), and inserts a spike and a `DECOMP2` just before it. A code-reader finding that contradicts the contract goes
  to a spike and a `DECOMP2` that cuts the round's `fix` slices, so the review record can name them. No engine
  change: these are existing verbs.
- **The fit lens.** The review and the code reader treat a second store for state an existing store holds, or a new
  path that bypasses an existing one, as a finding even outside the phase's files. The reader leads its evidence
  with the change's own line, then the existing one's, so the review record binds it like any changed-line finding.
  The reader's blindness is unchanged.
- **No plan gate by default.** In `auto` a decomposition plans inline like any slice; `gate` still gates it, and a
  slice that spends money still plans at the gate. Its end report carries a plain-text summary (what gets built, how
  it is judged, what was decided), not a stop.
- **Text caps raised** for the new lens and trigger, after cutting what could go: `agents/code-reader.md` 2,816 →
  3,072 B, `playbooks/decompose.md` 2,304 → 2,816 B, `review-phase/SKILL.md` 12,032 → 12,288 B; the new
  `reference/ground.md` is capped at 3,328 B.

## 0.52.0 — 2026-12-14

- **A publish names its round's states.** `sikstack design-publish --state '<key>'`, repeatable, names a state of the
  `--page` given most recently before it: the packed manifest's round gains `states: {<page entry>: [keys]}` in the
  order given, a repeat dropped, beside `pages` (no `--state`, no `states` key; a route's `--state` goes to each page
  it selects). A `--state` before any `--page`, on the options page, or a key the page's manifest `states` lack (for a
  route, any of its pages; only a `{key, label}` entry is a state, the one shape the host shows) is refused before
  anything is sent. `design-cowork`'s Show step tells a stop to name the states its round made or changed after
  their `--page`.

## 0.51.2 — 2026-12-14

- **Closing a worktree phase never dead-ends.** Wherever close or retire tells a session to `ExitWorktree` (the
  linked teardown stop, both merge stops, retire's last line, and the `worktree.md` and `parallel-phase` skill text),
  it now says what to do when that is a no-op because the session changed directory into the worktree instead of
  entering it: `cd` to the default checkout, named by its absolute path, and run the same command there.
- **Teardown clears generated build output and empty folders by itself.** Beside known caches and symlinks, an
  ignored `next-env.d.ts`, a `*.tsbuildinfo` file, an `out/` whose folder holds a `next.config.{js,mjs,ts,mts}` (a Next
  static export) and an empty folder (no file and no symlink anywhere under it, links never followed) are discarded
  without `--discard-ignored` and listed as discarded. Anything else still stops the teardown (an `out/` with no Next
  config beside it, a folder holding a symlink), and a retire still saves it. The rule moved to `scripts/wf_discard.py`.

## 0.51.1 — 2026-12-12

- **A design's state switches in place in the review frame.** `design-cowork`'s `folder.md` *States* now says what
  sikstack's review frame relies on in a build's state widget: the pill is the root's first child button and opens the
  list (`aria-expanded`), and a pick moves the address in place (`?state=<key>`, no reload). The frame clicks that
  hidden widget to change the framed page's state without reloading it (a pick that pushes adds no history step past
  the bar's own); a widget that does not move in place is still framed, by a reload.

