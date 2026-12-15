# Changelog

The sikstack plugin's releases, newest first. A version is semver, in `.claude-plugin/plugin.json`; any change under
`plugins/sikstack/**` bumps it in the same pull request (CI checks it), and a user pulls an update only when it moves.
Each entry says what changed and, when an install needs a manual step, a **Migration notes** line.

Older releases are in `changelog/NN.md` (a higher number holds newer releases); the engine reads this file and then those in descending `NN` as one changelog. A branch never moves releases out of this file: the landing does, in one commit on top of its merge, when the landed file is above 32,768 B, moving its oldest releases, cut at a release heading, byte for byte, to the next `changelog/NN.md` until it is at most 20,480 B.

Before 1.0.0 the same engine shipped as the agentic workspace's installer (`bootstrap_agentic_workspace.sh`), one
integer version per release, `## v<N>` below; that history continues here.

The plugin is numbered 0.x until it is declared 1.0. Releases 1.0.0, 2.0.0 and 2.1.0 came before this numbering; an
install on any of them updates to 0.3.0, because `claude plugin update` follows a changed version, not a higher one.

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

## 0.51.0 — 2026-12-12

A release's number is picked when it lands, by the engine, above current main: parallel phases reserve no numbers.

- **The close lands a release itself.** At a solo repo's `land` step, a PR whose branch moved a detected release
  (a `CHANGELOG.md` paired with its version file) is landed with no hand step: under a per-repo lock (a file in the
  repo's shared git dir, so two sessions on one machine take turns; a dead holder is taken over), it takes current
  main in, numbers the release, pushes the branch, and merges by pushing a `Merge pull request #N from <owner>/<branch>`
  commit to main without `--force`. When main moved meanwhile (another machine landed first) the push is refused, so it
  re-fetches, re-numbers and tries again (three times); a push refused for another reason (a protected branch) falls
  back to `gh pr merge --match-head-commit`. Afterwards it checks main: the merge is there, the version rose above the
  previous main's, the changelog holds the number once, and GitHub reads the PR merged; any miss stops the close at
  `land` with the fix. The stop holds: before its push to main the landing writes a pending record beside the lock
  (the PR's number and the URL GitHub gives it, the base, the merge and the numbers it gave), dropped when that push
  is refused because main moved, removed once verified, and a rerun that reads the PR merged (by any of the
  spellings of its URL listed below; another repo's PR of the same number reads no record) re-checks only a landing with such a record: main holds the merge, each recorded number is held once, and main's version is held
  once with no heading in its own changelog file above it. It reads `land` done once main does, and a failed fetch
  stops. Every such stop names the record and the `rm` that ends it, for when main holds the release as it should or
  no push of the landing reached it. A merged PR with no record (merged by hand, already verified, or landed from another clone)
  reads `land` done, as before. A stop after the engine pushed the
  branch records the branch's new head, so the rerun goes back to `land` instead of asking for a re-read of the
  engine's own commits; a stop whose fix is a push to the branch names the re-record. A second session waits on the
  lock for at most 90 s, then stops naming the holder. `sikstack pr land <url>` does the same for a task's PR, with no
  phase and no `ci` step: it reads no checks, so read `gh pr checks <url>` first; on a merged PR it prints `landed=`
  when its record's landing holds, or `merged=` (exit 0) when no engine landing of it is left unverified. A PR whose phase has not passed its review is refused, by any of these spellings
  of its URL (its host, owner, repo and number, case-folded: http or https, a leading `www.` dropped, any tail after
  `/pull/<n>`, the query and the fragment ignored, percent-escapes not decoded; a number of 1 to 9 digits, leading
  zeros counted (a longer one names no PR)), as the guard holds it. A repo with no release folder,
  a branch that did not move its version, a release the engine does not number (below) and a team repo land exactly
  as before, by the repo's custom.
- **The number follows the branch's bump, not a reservation.** `pr base-in` (and so the landing) now gives a moved
  release the branch's bump level, measured from where it branched, on top of main's current version, every time: a
  branch that reserved 0.49.0 while main is at 0.44.0 becomes 0.45.0, and a patch stays a patch (0.43.1 becomes 0.44.1
  over 0.44.0, no longer 0.45.0). A branch already holding main is renumbered in one `chore(release): <new>` commit. A
  version that is not a step above its starting point is refused with the fix (raise it). A release the rule cannot
  number (a pre-release, or a branch adding other than one changelog entry at its version, an edited older heading
  counted as added) is not the engine's:
  `pr base-in` takes main in as before for it (kept when above main, else the next minor). `pr check`'s
  `release_clash=` line names the new number.
- **The close skill's `land` step** says what the engine does: its landing's combined tree is checked by main's push
  CI, and the base-in-first sequence is for a hand landing.

## 0.50.0 — 2026-12-12

A branch engine can no longer re-stamp a linked workspace, and `sikstack mirror` gives it real records to run on.

- **The engine's origin.** In a linked checkout an engine that Claude Code did not install (no
  `installed_plugins.json` row for `sikstack@sikstack` lists its folder: a `--plugin-dir` run, a branch's
  `scripts/workflow.py`) and whose version differs from `works/engine.json` writes nothing and sends nothing: a write
  is refused in one line, a read runs with one warning line. The installed engine keeps the old rule (newer raises the
  stamp, older is refused). `link` applies the same rule to the disk's stamp and the one sikstack holds. Local
  workspaces are unchanged. `installed_plugins.json` is read where Claude Code keeps it: at the top of
  `$CLAUDE_CODE_PLUGIN_CACHE_DIR` when that is set, else under `${CLAUDE_CONFIG_DIR:-~/.claude}/plugins`. A
  `~/.local/bin/sikstack` command that 0.50.0's `setup` writes reads it by the same rule; one written earlier keeps
  the old rule (see Migration notes).
- **`mirror <folder>`.** It writes a local, unlinked copy of every record into `<folder>/.sikstack/`, its own git
  repo with one commit. Linked, the copy holds every path sikstack holds at its head, at sikstack's bytes (from the
  disk or the cache when they match, else fetched), the whole event log, and `config.toml` without `[cloud]`; edits
  not yet sent are left out and counted. When sikstack is ahead of the source, the copy's generated files are the
  source's until a command that rebuilds them (such as `next` or `check`) runs in the copy. Local, the workflow repo's files. The folder must be absent
  or empty and outside the workspace and its host. Mirror writes nothing but the copy and sends nothing, whichever
  engine runs it: it pulls nothing into the source, sends no edit and thins no cold file. A marker file,
  `.sikstack/mirror.json`, marks the copy; `link` refuses it.
- **Reviews use it.** `review-phase` and the orchestrator's review reference say that a walkthrough line which runs
  the branch's engine on real records runs on a `sikstack mirror` copy.

**Migration notes:** a `--plugin-dir` or branch-engine user on a linked checkout sets `SIKSTACK_ENGINE_RAISE=1` to
upgrade the workspace from source. With `CLAUDE_CODE_PLUGIN_CACHE_DIR` set, a `~/.local/bin/sikstack` written
before 0.50.0 does not find the installed plugin: delete it, then run `/sikstack:setup`.

## 0.49.0 — 2026-12-12

A phase with its own worktree set retires with one command, and an archived phase comes back.

- **`phase archive <P>` retires a worktree phase.** On a phase with a worktree set (`--force` while it is unfinished),
  from the main checkout or from inside the set (handed to the main checkout, then a line to leave the removed folder),
  local and linked: the teardown's guards (uncommitted work refuses, naming each), the ignored worktree-only files moved
  to `<main checkout>/.claude/retired/<P>-<slug>/`, every branch with commits kept and named (local: an unmerged phase
  branch too), one record archived, and in a linked checkout the lease released in the same batch. Local, the record is
  the phase branch's copy only when it alone has commits on the phase folder the other side lacks; when both sides have
  such commits the retire is refused, nothing removed, naming each side's commits (merge the branch, then re-run). Its
  `archive_manifest.json` records what was kept (`retired`; `saved_files` is the folder this run saved to, null when it
  saved nothing), and the output lists the phase's folders the engine names, `.claude/retired/<P>-<slug>` and `<P>-<slug>_<N>` (N in ASCII digits), in name order. `phase archive --all` and `phase rotate` never move a
  phase with a set and name `phase archive <P>`. In a linked checkout the archive's line names sikstack's
  `works/phases/archived/<name>/` and `cold fetch <P>`, never a local path that is not there.
- **`phase rotate --include-open-prs`** (with `--archive-only` too) also archives a done, review-passed phase whose only
  holds are open PRs (`pr sync` last read each as draft or ready; a closed-unmerged or never-synced PR still holds),
  printing `phase archive <P>`'s `advice:` line per PR. Plain `phase rotate` is unchanged.
- **`pr sync <P>` on a phase leased to another checkout** (a linked worktree phase, from the main checkout) is a read:
  it prints the `pr_sync=` lines, writes nothing, and a `pr_sync_recorded=no` line names the holder, whose own `pr sync`
  or `close` records it.
- **`phase restore <P>`** brings an archived phase back to `works/phases/active/` as it was archived (status, slices,
  review, pr block; no execution block), its manifest's facts in a `phase_restored` event; in a linked checkout the
  archived folder is fetched from sikstack and moved archived -> active in the command's batch. Refused, nothing
  written, for an id already active, one not archived, or on a parallel stream. `phase reopen` on an archived phase now
  names `phase restore <P>`. Restoring an older archive whose worktree set is still on disk prints the `git worktree
  remove` line of each of its worktrees and names its branches as kept (no delete command: a phase branch may hold
  slice progress the restored record lacks); it runs none of them.

## 0.48.0 — 2026-12-11

At each phase's close, Claude looks back over the run and offers sikstack a few short reports, sent only on your yes.

- **The look-back.** A real `close=done` now follows one `feedback=on` or `feedback=off` line. On, the pr skill's
  close.md has the orchestrator look over the phase's records and the session for what sikstack could do better,
  draft at most 3 reports by the feedback skill's rules (and naming no repo), and ask once which to send. Nothing
  worth a report is one line, and no question. A stop or `--dry-run` prints no line.
- **`[feedback] at_close = false`** in `.sikstack/config.toml` turns it off. A missing table or key is on; a value
  that is not true or false reads as on, with a warning in the same line, and never stops the close. New installs
  get the block, commented; an existing `config.toml` is never rewritten.
- **`sikstack feedback` without `--data-dir`** uses the plugin's data folder, the one `link` finds. With the flag,
  nothing changed.

## 0.47.0 — 2026-12-11

A review's check fits what a fix changed.

- **Words or code.** `phase scope <P> --base X --head Y` (with `--repo <name>` on a multi-repo host) prints one
  `diff=` line: `diff=words` when every changed product file differs only in words, `diff=code` naming the code files
  otherwise, `diff=none` for an empty range; `--json` carries it as `diff`. Words are, judged by a file's structure
  alone: Markdown lines inside paragraphs (CommonMark's blocks, in list items and block quotes too; every other
  block, such as a code block, heading, table or link definition, is code), with front matter and line-leading bold
  labels unchanged (not under a test, template or command folder, nor with `<` leading a line's text outside a code
  block, a BOM, a form feed, an inexact `---` first line or a block whose end the parse cannot settle), Python
  comments, docstrings and blank lines (compared by tokens; not a doctest, a comment after code or led by a `word:` or
  `word key=` directive, a docstring in a file naming `__doc__`, `getdoc` or `get_docstring`, or a shebang or coding
  line), and shell comment and blank lines outside quotes (`$'...'` with its escapes) and here-documents (not a
  directive such as `# shellcheck disable=`).
  Markup inside a Markdown paragraph line, such as inline HTML, counts as words even where a program reads it.
  Anything else is code: a changed string literal, another file kind, an added or deleted file, a mode change, a file
  that is not UTF-8 or does not parse, and a range holding a merge commit (named). Without `--base` or `--head`,
  `phase scope` prints what it did before. New module `scripts/wf_diffkind.py`; smoke Test 62.
- **The check fits the diff.** After a review's first read, a closing run or suggestion check asks `phase scope` for
  its range: `diff=code` gets the code reader and the validation suite as before; `diff=words` gets the light check
  (`pr check`, the review's read of each changed sentence, and the pre-check the repo's rules files name, else the
  validation suite).
- **A words-only suggestion is no round.** One the suggestion check upholds is ruled `fix` and listed; the
  orchestrator applies it in a `fix` slice it runs (plan `Unchanged: none -- words only`), confirms `diff=words`, runs
  the light check, sets the ruling's `by` and the record's `heads` to the tip, re-takes each walked surface's evidence
  there with `playwright-cli`, and records the pass, with no re-dispatch. The pass record's rules are unchanged.
- **No unmeasured reason or number.** A shipped sentence stating a reason or number no run measured is a review
  finding, and a fix's shrink deletes it.

## 0.43.0 — 2026-12-11

A review checks its own record before it hands back, and a linked checkout no longer refuses its own upload.

- **`check --record <P>`.** It runs the pass-record rules (R0-R4) that `review --verdict pass` and `gate open` run,
  and prints `record: holds` or each broken rule (exit 1). With `--no-rebuild` it writes nothing, so a review can run
  it: the review-phase skill now hands back only once it holds. Before, a broken rule surfaced only at `gate open`,
  after the review had reported done.
- **A lagging head no longer blocks this checkout's own change.** When `.hi2vi/base.json`'s head lagged behind this
  checkout's own upload, sikstack's manifest listed that upload as a change; a later edit of the same file here was
  then refused as "files differ … run sync", which an executor may not run. A listed change holding the base's own
  bytes is now read as no change in sikstack, and the edit is sent.

## 0.40.0 — 2026-12-11

Past work in one call: `sikstack find <word>...` prints ranked record cards.

- **`find`.** It looks through every phase (active, and archived through the cache copies a linked checkout already
  keeps), task and agenda item. Every word must hold, and each must start a word (a prefix counts: `voice` finds
  "voices"). Records with the words adjacent as typed come first, then those with more of the words in the title,
  then the newest by date. Each card shows the id, kind, status, date (the record's close stamp when readable, an
  ISO stamp with an offset as the engine writes it, which a reopened phase keeps; else `opened <created date>`) and title, the PRs (`repo#N merged <sha7>`, or `head <sha7>`; a
  phase is found by that label, and by its sha through a word of the sha's first 7 or more hex characters), a
  phase's agenda or an agenda item's phases, a one-line objective
  or note, and how to open the record. `--versions` adds the `docs/versions/` copies that hold every word; without
  it none is read. `--limit` defaults to 10. `find` adds no record of its own; in a linked checkout it runs the same
  sync step as every command, which may send this checkout's pending edits. `cold search` is unchanged.
- **The merge commit.** `pr sync` (and `close`'s read) also asks GitHub for `mergeCommit` and records a merged PR's
  merge commit as `merge_sha` on its branch entry (40 hex digits; `check` refuses any other value). Older entries
  are not backfilled; their cards show the last head.
- **`sikstack:Explore` uses it.** The agent gets Bash, and the guard lets that Bash run only a whole
  `sikstack find` or `sikstack cold fetch` call. The explain skill's records step names `find`.

## 0.38.0 — 2026-12-11

A review's fix rounds converge instead of looping: three new rules in the pass record
(`topics/review-record.json`, checked by `review --verdict pass`, `gate open` and a pre-pass `pr record`), and no
round count.

- **Out of model.** An implementation or fix plan states, per changed surface that takes input,
  `Threat model: <surface>: <actors>; out: <inputs ruled out>`, the actors from `agent | operator | team | visitor |
  main`. The review may rule a reproduced bypass whose actor that line leaves out `outcome: "out-of-model"`, quoting
  the line in `model`: it is listed, never a suggestion, and no fix slice takes it. The pass refuses one that no done
  plan's `## Claims and contracts` holds, one whose line names `visitor` (an anonymous visitor's bypass is always
  fixed), one on a finding that was not upheld, one whose line's surface (a file or folder; on a multi-repo host
  host-relative, `platform/src/`) does not hold the finding's evidence path or that has none, and one on a path
  another done plan's line marks `visitor`, that line's surface matched host- or repo-relative (fails closed: a
  `src/: visitor` line blocks every repo's `src/`) (R5).
- **A second return shrinks.** Each upheld ruling names its problem `class`, the same name in every read (case and
  spacing aside). A finding of a class an earlier read upheld, in any line added since its repo's previous read (a
  mid-review feature's `full` read included), that is ruled `fix` must say `change: shrink` (delete the allowance or
  guard, narrow the claim); another guard is refused (R6). Reads are placed by the commits they read, never by their
  order in the list. R6 compares reads on one line of history; a history rewrite during a review resets it (reads
  before it stop counting): on a record of more than one read, a read naming no head, or two reads of one repo at
  heads not on one line of history, are refused, the refusal naming any read off the tip's line. Two reads at one
  head count as one read. The fix playbook and the review reference move the smaller promise from the third return
  to the second.
- **Fix rounds have no cap; R6 is their bound.** `review --verdict changes_requested` prints the
  fix-slice hint every time; the `fix_passes=4` stop is gone (`fix_passes` is still recorded, and a pass clears it).
  R6 bounds a class's returns over the reads the record lists (the review lists every read); the run stops
  for the operator only when the shrink a class needs would cut what `intent.md` asks. The orchestrator cuts a
  round's fix slices as it judges (one for several classes or one per class), each class with its own matrix.
- **A feature added mid-review gets one full read.** An `implementation` slice created after the review slice started
  needs one first-review read of its whole diff, listed in `code_reader.files` with `full: "<its id>"` (R7); the mark
  is trusted, so a slice with no product commit after it finished still passes. Fix slices are never named.
- **The plugin file cap counts bytes only: a warning above 40,960 B, a failure above 61,440 B.** `tests/text_budget.py`
  (smoke Test 0b) drops 0.34.0's 1,000-line limit and its hard fail at 40,960 B: a hard fail at the edge split cohesive
  code, and the cap only keeps a file about the size an agent reads at once. A file above 40,960 B prints one
  warning line (the exit is unaffected); above 61,440 B it fails, naming the file, its size and the cap. The empty `oversized` exception map
  is gone. CHANGELOG.md still rolls its oldest releases at the 40,960 B line.
- A phase made by `phase new` from this version is stamped `pass_record: 2`. On it a record of more than one read
  needs `class` on every upheld ruling, and R7 applies; a phase stamped before passes exactly as it did.

## 0.37.0 — 2026-12-11

- **The sign-in hand-off names its session at every step.** In `design-cowork`'s `reference/build.md`, every step
  after `open --headed` spells `-s=<name>`: a bare `close` exits 0 and leaves the signed-in window open. The stop's
  `--on-words` names the session and the sign-in file, so both outlive a compaction across the stop.
- **Reuse is the executors'.** An executor that drives the product signed in reads the path from
  `## Operator Runtime`'s `Saved sign-in:` and runs `open`, `state-load`, `goto` and `close` on its own session; the
  `verify` playbook points there. In a worktree phase the path reaches `Saved sign-in:` through the review's pass,
  as an Operator Runtime change, so it outlives the branch. A product whose sign-in lives in IndexedDB or
  sessionStorage uses `open --profile <dir>` in place of the `state-save` file, which keeps cookies and
  localStorage only.
- **`/sikstack:link` run by a background agent** waits for the finish notice: such a call moves to the background
  at 180 s whatever its timeout, so the code is relayed from its output file and the outcome read only after it ends.
- **Migration notes.** An install whose operations doc still has the unfilled pre-0.15.0 `Saved sign-in:`
  placeholder (the one that reads "a file the operator makes once") replaces that line with the current
  seed's (`templates/docs/operations.md`) through `section`; a filled line stays as it is.

## 0.36.0 — 2026-12-11

- **Every phase runs in its own worktree by default.** `do-whole-phase` starts a `planned` phase's worktree
  (`worktree start`, with the branches from `intent.md`'s `Branches:` line) before its first slice, without asking,
  so the default checkout stays free for the next phase. A phase stays on the current checkout only when the
  operator says so for it (`here`, `no worktree`) or when it already started there. v42 had this default and v43
  made worktrees opt-in because a branch per phase was extra; every phase now has its own branch and PR anyway.
- **`next` says it.** On the default stream a planned, unstamped current phase prints
  `hint: <P> starts in its own worktree: sikstack worktree start <P> [--host-branch <name>] -- the default: ...`.
  The worktree hints (`next` with a planned phase behind a running one, `phase new` beside a running phase) end
  with the same tail in place of "the operator's word starts it".
- **Migration notes.** None. A phase already started on its checkout stays there.

## 0.35.0 — 2026-12-11

- **The writer runs only when the operator asks.** A `[writer]` table now sets up the tool and calls nothing on its
  own: the contract, the PR body, explain's translations and Korean documents use `sikstack-adapter write` only on
  the operator's ask, and Claude writes everything else. `route` no longer adds `writer.md` to every implementation,
  fix or docs slice when the table exists; it adds it when the slice's `plan.md` carries `## Writer`, naming the
  texts the operator asked the writer for. `sikstack-adapter write` itself is unchanged.

## 0.34.0 — 2026-12-11

- **Every plugin file fits an agent's read: at most 40,960 B and 1,000 lines.** `tests/text_budget.py` (smoke Test
  0b) now fails any tracked plugin file past that cap, naming the file, its size and the cap; its shrink-only
  `oversized` map in `tests/text_budget.json` is empty.
- **The large engine modules are split into flat sibling modules along their seams.** `wf_git.py`, `wf_store.py`,
  `wf_cloud.py`, `wf_agenda.py`, `workflow.py`'s parsers, `wf_library.py`, `wf_record.py` and `wf_design.py` moved
  into `scripts/wf_*.py` modules (`wf_gitio`, `wf_pr*`, `wf_repos`, `wf_model`, `wf_stamp`, `wf_section`,
  `wf_cloud_*`, `wf_agenda_*`, `wf_cli_*`, `wf_library_core`, `wf_library_docs` and others), the adapter into
  `adapter_meter.py`, `adapter_meter_report.py`, `adapter_route.py` and `adapter_writer.py` beside it, and the guard
  hook into `guard_shell.py` and `guard_hold.py`. Callers import the module that owns a name; there are no facades.
  Three dead names were cut.
- **`tests/smoke.sh` is a thin runner.** Its tests live in `tests/smoke/NN-<area>.sh` area files over
  `tests/smoke/lib.sh`. Tests 5, 22 and 33 were each split
  in two, gaining 5b, 22b and 33b; 5b and 33b run in their parent's unit, and 22b is a unit of its own. The
  oversized test helpers are split the same way (`check-run.mjs`, `fake_routes*.py`, `library_*_b.py`,
  `library_check.py`, `base_in_check.py`, `static_pins_engine.py`), and `tests/check_inventory.py` captures every
  check the suite passes as an id, so a move can be shown to drop none.
- **Older releases moved to `changelog/NN.md`.** This file keeps the newest releases; `changelog/01.md`–`14.md` hold
  the rest, byte for byte, and `wf_stamp.changelog_text()` reads them as one changelog. The Migration notes'
  pointer now names `CHANGELOG.md and changelog/`. A plugin copy without `changelog/`, or with a gap in its
  numbering, reads as an unreadable changelog and falls back to semver order.

## 0.33.0 — 2026-12-10

- **A design round's pages keep their review order.** `design-publish --page` records the round's pages in the order
  the values are given (a route's pages at its place, in the manifest's order; a page named twice keeps its first
  place; the options page still last), and the build's viewer and its share list (`/_pages`) list them in that order
  instead of the manifest's. `design-cowork`'s Show step passes the pages in the brief's review order. A build
  published before keeps its old order.
- **A design's versions.** `design-publish --slice <S>` records each publish in the slice folder
  (`design-publishes.json`: build, url, when, revises, pages) and sends the next publish from that slice as the next
  version of its last build the project still holds (`revises=`); `--revises <build>|none` overrides, and a build the
  project does not hold is refused before the upload. With `--slice` the publish crosses the cloud boundary (it writes
  workspace state); without it nothing changes. The review frame lists a design's versions and steps between them,
  and an earlier version's notes are read only.
- **`design-feedback <build>` (or `--slice <S>`)** pulls every reviewer's notes on a design build into the slice's
  `feedback.md`, appended under a dated heading: grouped by pin (page, state, the element's words), each reviewer's
  words verbatim with their name (`Guest` marked), a pin two or more reviewers wrote on listed as a decision for the
  operator, notes that mention no pin kept; a note pulled before is not written again, and nothing above the new block
  changes. `design-cowork`'s stop runs it before a revise pass, one revise pass answers the batch, and reviewers' notes
  never sign. The guard keeps it to the orchestrator, as `design-sign`. Pulling nothing never fails the stop: unlinked,
  no publish recorded, a build not found in this project or a real error (the server's, a refused key) is one `no
  reviewer notes pulled:` line, exit 0, `feedback.md` unchanged, and the stop's report carries it. A build the project
  does not hold reads as not found in this project (deleted, pruned, or another project's build, as for a relinked
  checkout), never as deleted alone, and its line says reviewers' notes may be waiting unread; a publish whose slice's
  earlier builds are all missing says the same of them.
- **Reviewers' words stay quoted.** `design-feedback` quotes a note line by line on every line break Python's
  `splitlines()` honours (CR and NEL among them), writes a name, a pin's words and a time as one line, opens each
  note's line with `From` so a name never starts one, and counts a pull's marker only on a line of its own.
- **The layout check reads an opened layer's own sticky parts as that layer.** `templates/design/check.mjs` treats a
  sticky head or fixed box inside an opened dialog, popover or menu as part of that layer, so a modal sheet scrolled
  to its open item no longer fails as a bar over the page; a fixed panel nothing opened still fails.
- **`pr base-in <P> [--repo <name>]` takes a PR branch's base in and settles a release-version clash itself.** It
  fetches the base and `git merge`s it into the branch where the branch is checked out (never a rebase or a push;
  uncommitted tracked changes refused). It settles one release folder (a UTF-8 `CHANGELOG.md` of `## <semver>`
  entries beside the one JSON file with a top-level `version`, a lock file such as `package-lock.json` never;
  detected, or named with `--release <version file>:<changelog>`) whose version both sides moved, and only two
  things in it: the version file's `version` becomes the next minor above the base's when the branch's is not above
  it, and the branch's changelog entry moves above the base's newest, its heading alone renamed (`## <old> — `
  becomes `## <new> — `); every other line of both sides is git's merge. No other file or line is rewritten: a
  version mention elsewhere, a lock file's or the entry's own text included (a dependency's `foo@1.1.0` stays as
  written), is its author's. Then the merge is committed with git's merge line alone. Only release files that are
  UTF-8 with LF endings settle. Every check runs before the first write: two folders to settle, any other conflict,
  or any error once the merge started is aborted with the tree as it was and listed (exit 1), saying why a changelog
  there paired with nothing. The orchestrator runs it before each review dispatch, so the reviewed tip holds the
  base, and again at a solo repo's landing (a team repo's PR is the team's to merge), where a base that moved while
  the gate waited is merged (by hand when it aborts), pushed and re-recorded; `pr check` shows a clash it settles as
  an info `release_clash=` line and never fails on a file it cannot read, and a review no longer raises one. A
  closing run's code reader reads to its last fix commit, never a base-in merge.

