# Changelog

The sikstack plugin's releases, newest first. A version is semver, in `.claude-plugin/plugin.json`; any change under
`plugins/sikstack/**` bumps it in the same pull request (CI checks it), and a user pulls an update only when it moves.
Each entry says what changed and, when an install needs a manual step, a **Migration notes** line.

Older releases are in `changelog/NN.md` (a higher number holds newer releases); the engine reads this file and then those in descending `NN` as one changelog. When an entry would push this file over the file cap's 40,960 B warning line, move its oldest releases, whole and in order, byte for byte, to the next `changelog/NN.md`.

Before 1.0.0 the same engine shipped as the agentic workspace's installer (`bootstrap_agentic_workspace.sh`), one
integer version per release, `## v<N>` below; that history continues here.

The plugin is numbered 0.x until it is declared 1.0. Releases 1.0.0, 2.0.0 and 2.1.0 came before this numbering; an
install on any of them updates to 0.3.0, because `claude plugin update` follows a changed version, not a higher one.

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

## 0.32.0 — 2026-12-10

- **A review pass needs its record.** A phase created on this version keeps one file its review writes,
  `topics/review-record.json` (its fields and rules: `scripts/wf_record.py`'s docstring). `review --verdict pass`,
  `gate open` and the close's pass step refuse until it holds, one line per broken rule, nothing written: R0 the
  record is the review's and its `heads` is the branch tip; R1 every code-reader finding is ruled, and an upheld one
  in lines the phase changed (the diff decides, not the ruling) is fixed by a done fix slice of the phase, or on a
  required gate a walkthrough decision, never the agenda; R2 each changed user surface is walked, with
  `playwright-cli` evidence newer than the head or the operator's words; R3 each implementation or fix slice's
  unchanged case gave the same result on the base and the head, unless its plan says `Unchanged: none -- <why>`;
  R4 each such slice's `result.md` has a `claims` field, with no external contract still `unread`; and a suggestion
  that adds behaviour carries the run that exercised it. A phase with no product file passes as before; an older
  phase passes as before, with one `pass_record: legacy phase` line.
- **A PR before the pass.** `pr record --url` before the review passes needs a code read of the branch tip with
  every finding ruled (a `kind: read` record from `read-code` serves), and warns with `gh pr ready --undo` when the
  PR is already Ready. The guard holds the same line in every session: `git push` and `gh pr create` of an active
  phase's recorded branch before such a read, and `gh pr ready` and `gh pr merge` of its PR before the pass, are
  denied with the reason (your own `!` commands are outside the hook). Only phases created on this version are held;
  a phase with no product file passes the push hold; a record that cannot be parsed denies. While a phase's PR is
  held, every `gh pr ready` and `gh pr merge` in that workspace is denied, whatever PR or repository it names; only
  its own verb's escape passes (`--undo` on ready, `--disable-auto` on merge, bare or `=true`). A ready or merge that
  names exactly the recorded PR URL of a phase that has passed, or was created before this version, passes too, so
  that phase's `close` finishes, but only as the whole command, the one `close` prints: `gh pr ready <url>`, or
  `gh pr merge <url>` with boolean flags only, and no other option, operand, quote-joined value or shell operator,
  and the hold's reason names that exact form. With several drafts, `close` prints each `gh pr ready <url>` on its
  own line, to run alone. Any other PR waits for your own `!` command. `gh pr create` holds by its head branch
  (`-Hfeat/h` included), also when run from outside the repo, and `git push` holds on `@`, `--all`, `--mirror` and a
  glob refspec that matches the phase branch. A `-h` or `--help` that an option takes as its value no longer counts
  as asking for help.
- **A failed suggestion is the next round's fix.** When any suggestion fails the suggestion check, the check returns
  `changes_requested`. A suggestion that fixed a code-reader finding in lines the phase changed is fixed forward,
  never reverted: the next round's fix slice carries that finding's reproduction in its matrix, which the closing
  run re-runs at the tip. Any other failed suggestion that slice may revert, its finding ruled `agenda` or `drop`;
  every other ruling is `fix` by that slice. The orchestrator no longer reverts a suggestion or rewrites the record
  itself.
- **No phase run stops on its own spend.** The review's pre-dispatch spend check (compare `meter` with the
  breakdown's `## Estimate`, stop past a margin) is gone, before the review and before each fix round; the estimate
  stays time only. A usage or rate limit the harness reports still stops the run.
- **Claims are backed.** On a phase, `pr check` prints `claims=`: each behaviour claim a body makes is a record entry
  quoting it, its proof a file the branch changed or a test at the tip. `pr check --body <file>` by hand is unchanged.
  `sikstack-adapter route` advises on a plan that names no unchanged case, and on an external contract with no
  `run:` and no vendor page.
- **`[review]` in `config.toml`.** `surfaces` replaces the built-in user-surface globs (`surfaces = []`: no browser
  surface) and `not_surfaces` takes paths out. `check` validates the record's shape.
- **The text follows the record.** The review writes the record as its last step, its rulings in place of
  `result.md`'s `## Code reader` lines, and treats a test that copies UI logic instead of rendering it as a finding
  (the code reader gets the same cue, and leads each finding's evidence with one `path:line`). A suggestion that
  shrinks or clarifies is taken unasked; one that adds, only with a real run. An implementation or fix plan names its
  `Unchanged:` case and each `External contract:` item's run or vendor page, and a plan's ban on real calls covers paid or
  quota calls only. `read-code` gains an in-phase form for a PR asked for before the review: it writes
  `topics/code-read-<sha7>.md` and the record (`kind: read`); its fixes and a re-read come before the push, and that
  draft is updated at the review, never opened twice.
- **The record's rules read one range and read meaning.** Each findings file is classified against its own repo and
  the commit it read (`{path, repo, head}`, or named by `code-read-<repo>.md` / `code-read-<sha7>.md`), and the guard
  takes its base from the engine's base rule, so a rebase no longer sets them against each other. The review's record
  names each read `{path, repo, head}`. R1 refuses a read it cannot place, instead of trusting the ruling's own
  `lines`: any repo the phase did not change, or a head that is no commit of that repo or lies outside the phase's
  range. A head named only in the file name (`code-read-<sha7>.md`, upper case read as lower) is held to the same
  rule, and when a repo has no range the refusal names both possible causes. A finding whose path is in more than one repo, in a file that names no repo, is
  refused only where its `lines` decide the outcome (`agenda`, `drop`, or a decision on a gate that is not required).
  A read taken before a rebase is classified against the base at its own head. A body that makes
  no behaviour claim passes with `{body, none: "<why>"}`; L1 refuses only an `External contract` marked `unread`;
  `Unchanged: none` counts only as the plan's own item under `## Claims and contracts`; `[review]` reads any TOML
  list of strings; `pr record` prints no `R2:`; and the default surfaces take `*.html.j2`, not every `.j2`.

## 0.31.0 — 2026-12-10

- **Executors get the writer from the route.** With a `[writer]` table, `sikstack-adapter route <slice>` adds
  `playbook=.../writer.md` for an implementation, fix or docs slice, so prose the slice writes for a reader (a
  runbook, a translation, Korean copy) goes through `sikstack-adapter write` even when its plan forgot to say so. The
  executor drafts, runs the writer with the plan as context, checks every fact survived, and keeps its own draft on a
  failure, naming the fallback in its verdict. No table, no line.
- **The writer's scope.** The playbook says it in full: the writer writes PR bodies, docs and any Korean text for
  others, mail and messages included; English mail and messages go to it only on request; chat with the operator,
  commits and status never do. The contract's line is unchanged: its "Korean copy" already covers Korean mail.

## 0.30.0 — 2026-12-10

- **A default writer for important prose.** `sikstack-adapter write --instruction "<what>" <file>` (or
  `--instruction-file`) hands a text pass to the tool a new `[writer]` table in `.sikstack/config.toml` names:
  `tool = "agy"` (the Antigravity CLI), `model` (default `gemini-4-hydrogen-high`; `--model` overrides one call) and
  an optional `timeout` in seconds (default 480). A call can take minutes. Every documented call names
  `timeout: 600000`, which keeps it in the foreground in the main conversation only: a background subagent's call is
  moved to the background at 180 s whatever it names. So the rule is to wait, not a timeout: a caller reads the
  output only after the call has finished (after its finish notice, when it was moved), and uses it only on exit 0
  with the `usage=` line, which prints after the text. Every call can carry context; the callers always pass it: `--context-file F` and `--context
  "<text>"` (each repeatable, at most 64 KB together, else `reason=context-too-big` before any call) go under
  `## Context`, before `## Instruction` and `## Text`, each body fenced under its file's base name (never its path,
  and its own headings stay inside the fence; a repeated base name gets a number, never a folder name), as background the writer never outputs. The text prints on stdout
  with one `usage=` line on stderr. agy runs in print mode from a temp folder that is removed afterwards, in
  plan mode, the message sent on stdin as one stream-json line, so any size passes. Only a whole reply counts (exit
  0, `SUCCESS`, no `finished_reason`, no `denied_actions`, some text), and its text is never searched. Anything else
  exits 1 with one `reason=` line (`no-writer`, `tool-missing`, `model-refused`, `timeout`, `cut`, `denied`, `empty`,
  `context-too-big`, `error`) and nothing on stdout, its reason taken from agy's own error channels in order
  (`result.error` or `finished_reason`, an `AGY_ERROR` line, the exit code), and the line carries agy's own words
  (`result.error`, as cut JSON text when it is an object, else the `AGY_ERROR` line, else stderr's last line), shown
  and never classified; a cut stdout line is `error`, and only
  agy's model-selection error in its first channel is `model-refused`, never retried on another model. agy stays in
  the caller's process group: a caller stopped by SIGTERM, SIGHUP or SIGINT stops agy, removes the temp folder and
  prints one `reason=error` line naming the signal (never a traceback); whichever
  signal ends the call, it exits 1 with one `reason=` line. A hung agy is killed 60 s after `timeout`, 540 s
  by default; a process agy itself starts is not tracked. No table
  means no writer: Claude writes, as before.
- **Its first callers.** With a `[writer]` table, the contract sends important written prose through the writer: PR
  bodies, documents and their translations, Korean copy such as web text. Chat replies, commit messages and status
  lines stay with Claude, and with no table nothing is sent. A failed call falls back to Claude, which says so. The
  `pr` skill passes a drafted body through it with a short summary and the phase's intent and walkthrough (`pr
  check` still judges it), and explain gets a translation's or a Korean document's body from it with the document's
  summary, audience and glossary, or the brief (`reference/writer.md`), checking every id and fenced block after.
  To use it, add `[writer]` with `tool = "agy"` to `.sikstack/config.toml` on a machine where `agy` is signed in;
  the template `init` seeds documents the table.
- **Review runs up to 3 fix rounds unasked, and keeps must-fix apart from suggestions.** A round is a
  `changes_requested` verdict, its fix slices and a closing run. When a closing run finds a fix that did not hold or
  a new finding, the next round starts without a stop, each reaching for a simpler rule or a smaller promise; the
  stop for the operator's word moves to the round after the third (`review` prints it at `fix_passes=4`). A closing
  run checks only that round's fixes and its diff, with the code reader on that round's fix diff only. The review
  reports two groups: *Must fix* (`fix now` findings, each with its fix slice) and *Suggested* (notes and
  improvements nobody asked for), which are taken unasked too, in that round's fix slices or, on a pass, one fix
  slice before the gate, and listed in the report after the pass. That after-pass slice is checked once on its diff
  (the validation suite, the code reader, `pr check` on the rewritten body); it is not a fix round, and a suggestion
  whose check fails is reverted and listed, never fixed in another round.

## 0.29.0 — 2026-12-10

- **explain writes to teach.** Learning is a document's default purpose: the reader finishes able to do or explain
  something. The *Writing* rules add one reader kept throughout (people named by role, never the operator in the
  third person), the example before the rule, the why beside the what, no release status, change log or incident
  history in the lesson body (Sources only; a refresh rewrites, never appends), nothing said twice, and Korean (or a
  translation into Korean) written as Korean rather than word for word from English. The fresh-eyes reader checks
  each rule and reports a broken one with its place. English stays the default language; the flow is unchanged.

## 0.28.0 — 2026-12-09

- **A reproduced reader finding in new lines is fixed or walked, never only noted.** When review upholds a code
  reader finding it reproduced in lines the phase added, it is fixed now or becomes a decision on the gate
  walkthrough; an agenda note alone no longer closes it.
- **Executors in a worktree get its command rules.** The SubagentStart hook adds the four worktree command rules when
  a dispatch runs under `.claude/worktrees/`. Elsewhere nothing changes.
- **`library check` warns about a bar label only on a real collision.** A label beside its bar no longer warns unless
  it overlaps something, and a broad figure's box now spans its drawing.
- **Parallel phases say who they wait on.** `next`'s `parallel_phases_elsewhere=` entries and the Streams table carry
  `waits=operator|agent|nobody`, the row's source, and `stale` after 4 h without activity: a blocked phase or slice
  waits on the operator, one in review or with changes requested on the agent, and `stale` goes by a `status_at`
  stamp written on every status change.
- **`init` keeps `playwright-cli`'s folder out of git.** It writes `.playwright-cli/` into the host's exclude block,
  matching an existing line as git anchors it (`/.playwright-cli/` covers only the top folder, so it does not count).
- **A large design upload no longer times out at 10 s.** The connect (with the TLS handshake) waits up to 10 s.
  Once connected, the upload waits up to 90 s with no byte moving (`CLOUD_UPLOAD_IDLE`), from sending the body
  through to the answer; every other request keeps 10 s. A connection lost or silent before the whole request is
  handed to the socket says nothing was published; one lost or silent after it says the build may still have been
  published (`design-builds` lists the project's builds). An HTTP error answer (a 502 from the edge, say) keeps its
  0.27.0 line.
- **Migration notes:** an existing install gains the `.playwright-cli/` exclude line by running `sikstack init` once
  from its host folder. Nothing else is needed.

## 0.27.0 — 2026-12-08

- **Intake names the problem a vague request could be, then picks one.** When a request could mean two or three
  different problems, `create-phase`'s Refine step lists each with the sign that tells it apart, takes the likeliest
  and says why; the operator corrects the pick at Confirm instead of answering a question first. Clarify now asks
  only what the operator alone can settle (scope, one phase or several, now or later). The idea is from the first step
  of pstack's `/reframe`; no text is copied.

## 0.26.0 — 2026-12-07

- **An agent cleans up its own temp folders.** The guard now passes an `rm -rf` whose every path resolves strictly
  inside a temp folder (`/tmp`, `/var/tmp`, `/var/folders` and their macOS real paths under `/private`, `$TMPDIR`,
  so a session's scratchpad), or inside the transcript folder of a Claude Code session started in one
  (`~/.claude/projects/-private-tmp-…`). Everywhere else it is still denied: the home folder, a repo, `/tmp` itself,
  a glob straight under `/tmp`, a symlink out of a temp folder, and any path it cannot read (a variable it does not
  know, `$(...)`, targets fed by `xargs`). It reads a path as the shell would: from the session's working folder,
  after a literal `cd` or `NAME=value` earlier in the same command, with `~`, `$HOME` and `$TMPDIR`. A passed delete
  still goes through Claude Code's own permission check.
- **Text that names a command no longer trips the guard.** Quoted text is one word, so a commit message or a search
  pattern that mentions `rm -rf` or `--force` passes, and a heredoc body is data unless a shell reads it
  (`bash <<EOF`). Commands it used to miss are read now: `$(...)` and backticks inside double quotes, `bash -c`,
  `eval`, and a command after a `#` comment holding a quote.
- The temp folders are written out, `/private/tmp` included, so the guard decides the same on a Mac and on a host
  where `/tmp` is not a symlink; an executor's fixture work counts the same temp folders.
- The contract's row reads "No force-push; `rm -rf` only in temp folders".

## 0.25.1 — 2026-12-04

- **A command in a linked checkout reads the workspace from disk twice instead of four times.** A read-only
  command such as `next` scanned `works/` and `docs/` again after an empty inbox step and again before
  eviction; it now scans again only when the inbox step ran an entry, and eviction reuses the commit step's scan
  (sending a batch writes nothing there). Each scan also walks plain strings instead of a `Path` per file
  (39 → 22 ms on a 1,600-file workspace, same files in the same order). About 0.1 s less per command.

