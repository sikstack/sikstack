# Changelog

The sikstack plugin's releases, newest first. A version is semver, in `.claude-plugin/plugin.json`; any change under
`plugins/sikstack/**` bumps it in the same pull request (CI checks it), and a user pulls an update only when it moves.
Each entry says what changed and, when an install needs a manual step, a **Migration notes** line.

Older releases are in `changelog/NN.md` (a higher number holds newer releases); the engine reads this file and then those in descending `NN` as one changelog. A branch never moves releases out of this file: the landing does, in one commit on top of its merge, when the landed file is above the read cap's near line (49,152 B, `scripts/wf_caps.py`), moving its oldest releases, cut at a release heading, byte for byte, to the next `changelog/NN.md` until it is at most the soft cap (30,720 B).

Before 1.0.0 the same engine shipped as the agentic workspace's installer (`bootstrap_agentic_workspace.sh`), one
integer version per release, `## v<N>` below; that history continues here.

The plugin is numbered 0.x until it is declared 1.0. Releases 1.0.0, 2.0.0 and 2.1.0 came before this numbering; an
install on any of them updates to 0.3.0, because `claude plugin update` follows a changed version, not a higher one.

## 0.85.0 — 2026-12-24

The end of a phase takes the answer you give, and records nothing you did not say.

- **"Fix 1 and 3, then accept" is one answer.** The fixes you name are made and checked, then your words, as you wrote
  them, are the accept, with no second question. You are asked again only when a named fix fails or cannot be made as you
  named it, or when a blocker or a major turns up first. A new minor finding is filed, and the report names it. "Fix them"
  with no accept in it still asks again.
- **"Drop 2" settles a minor finding.** It is neither fixed nor filed on an agenda. A blocker or a major still needs its
  fix, or, where no acceptance gate is required, your words to file it.
- **No pass while a slice is open.** `review <P> --verdict pass`, and so `close <P>`, refuses while any slice of the phase
  other than its review is neither done nor dropped, and names them. Before, a phase could read passed with a fix you had
  asked for still to do.
- **No pass where the work is not checked out.** `review <P> --verdict pass` and `gate <P> open` refuse in a checkout that
  holds none of the unmerged branches the phase records in that repo, and name the one to switch to; `phase restore <P>`
  names them too. Where one of them is checked out, the review's record decides, as before. Before, a phase restored on
  `main`, or whose checkout was switched to `main` by hand, could pass with no review of its commits.
- **A change you ask for after the pass, before a pull request is open,** has its command named: `phase reopen` still
  refuses, and now prints the `review <P> --verdict changes_requested` that takes the change and the checkout to run it
  in.
- **"Close it as it stands" ends a phase whose work or review is not done.** `phase archive <P> --force --words "<your
  words>"` records your words and what was not done: open slices, the review, the acceptance gate, pull requests not
  opened or not merged. It records no pass and no cleared gate, pushes, merges and closes nothing, and names each branch
  and pull request it leaves as it is. `find` finds the phase by your words, and `phase restore <P>` brings it back. Once
  the phase is archived, nothing of it makes the guard refuse a push, a pull request, Ready or a merge of that work: each
  still needs your word, and the archive says so. A plain `--force` stays for cleanup.
- **An agenda no longer calls an unfinished phase done.** A phase archived with no review passed, in the past too, reads
  "archived, not finished" (or "archived while still planned"), is not counted as done, and does not keep its agenda In
  progress.

Nothing to do on an update. A phase under way with a slice left open is refused its pass until that slice is finished, or
dropped with `slice status <id> dropped --note "<why>"`.

## 0.84.0 — 2026-12-24

After you accept, the close runs through with fewer stops, and it reads done only when everything is merged and written.

- **No wait for CI that cannot start.** `close` reads the repo's workflow files and goes on at once when none of them names
  a push or a pull request, where it used to wait 10 minutes. Right after a Ready flip or its own push it looks again for
  up to a minute for the run, so one `close` is enough where it took two.
- **A red check names both ways on.** The stop says to read the failed job's log first, then, on your word, to rerun a job
  that failed before it tested the change, or to reopen the phase for a real failure.
- **A waived pull request no longer hides an unmerged branch.** `close` stops before it removes the worktree and names the
  branch and how many commits its base lacks. A merge, a squash or a rebase counts as merged, also when the base has
  changed the same lines since. To leave a branch unmerged, say so: the stop prints the command that records your words,
  its note opening with `unmerged: <branch>`. No other wording of a waive's note counts.
- **Text a review left for the docs is not lost.** While a review's result still holds "Gate sections (written at merge)",
  `close` stops after the teardown and names the file, until the text is in the docs and the section is gone.
- **A series lands in its order.** With more than one pull request left, `close` reads the `Part k/n` line that opens each
  body, lists the lowest part first and lands no part while a lower one is open. When the bodies state no order, it says to
  read it there.
- **Shorter, quicker steps.** A teardown prints one line of counts by kind for the caches it discards, not every path;
  `pr base-in` lets the engine's lock go before it runs the repo's fast check.

**Migration notes:** a phase you already accepted that waits for its close may now stop on an unmerged branch or on text
left for the docs, also when the waive's note already names the branch. Each stop says what to do; nothing else needs a
step.

## 0.83.0 — 2026-12-23

Phases fit any work, the guard stops only what it must, and a pull request sent in the middle of a phase is reviewed and
accepted before anything leaves your machine.

- **The guard refuses only what would break one of the four invariants or valid workflow state,** and each refusal says
  which. While a phase waits for its review, only its own pull request is held from Ready and merge; any other the command
  names passes, piped or chained. The plugin's agents may commit, merge and add worktrees; pushes, pull requests,
  sign-offs, the stash and whole-tree discards stay refused outside temp folders.
- **Work that is not product code runs without the steps for code.** When no product file, committed or not, is found
  in the repos a phase works in, it passes its review and closes with no acceptance gate declared, and one line names each
  repo and branch that was read and each registered repo that was not. Such a phase has no pull request branch, code
  reader, review record or accept stop; its review checks what it made. A repo the phase works in that cannot be read keeps
  the refusal and names why.
- **A write outside your machine waits for your words.** A reply, a comment or a deploy is drafted by a slice, shown to you
  exactly as it will be sent, and made only after you accept.
- **A pull request before a phase's last review waits for a review of its own and your accept.** That review is the same as
  the last one: a blind read of the code, an audit against what you asked, one round of fixes. Until you accept, the push,
  the draft and its screenshots stay on your machine. Your accept covers those commits alone: one more commit waits for its
  own review and accept, and the phase's own acceptance is still asked at the end. That later blind read covers only the
  code since your last accept. A blind read by itself no longer lets a push go.
- **A phase in its own worktree pushes nothing unreviewed under any branch name,** recorded or not, except to a path in a
  temp folder written out in the command, which reaches no one. In a plain checkout, pushing a phase's work on a branch it
  has not recorded passes with one line of advice.
- **The end of a phase is as before:** when its last review passes, the draft opens without a question, and Ready and the
  merge wait for your accept.

Nothing to do on an update. A phase under way that sent a pull request on a blind read alone keeps it, and its record still
reads as valid; its next push before the last review is refused, and the refusal says what to run.

## 0.82.0 — 2026-12-23

A phase review fixes what matters once, uses the product before it asks you, and opens a pull request you can read in a
minute.

- **One round of fixes, for blockers and majors.** A minor finding no longer gets a fix of its own. The fixes are read
  once more; a serious problem still there after that makes the phase promise less, or plan that part again, in place of
  another patch and another read.
- **An audit against what you asked.** Beside the blind read of the code, one agent holds your request and never sees the
  change. It uses the product on real data and asks: does this solve what was asked, does the main path work, what would
  you notice first? What it finds joins the same round, before a pull request opens. It adds one agent run to each review.
- **The accept question lists the open minors,** each with its fix in one line. Answer "fix them" for one fix, after which
  you are asked again; an accept that says nothing about them files them together as one agenda item.
- **The pull request body holds what you decide and what was proven:** Asked and Now, Your call, Proof (each row a run that
  was made, then what is not proven), If it goes wrong, Worth reading yourself, and a folded part for the next agent.
  Before and after screenshots are in the body, no longer in the first comment. `pr check` asks for Proof and checks the
  order of the rest; its `first_screen=` and `review_heading=` lines are gone. A team's own template still decides its
  headings.
- **Any slice that did the fix counts as the fix,** once it is done. One that was not cut as a fix must also have begun
  after the commit the finding was read at; a fix slice's time is not checked. A finding whose heading cannot be read,
  which was passed over before, is held as a major.
- **A reader's temp folder is deleted** once its findings and probes are in the phase. One that holds any other file
  stays, and the line names it.

Nothing to do on an update: a review record an older review wrote still holds, and an open pull request in the old body
format still passes `pr check`.

## 0.81.0 — 2026-12-22

sikstack's whole source is developed in the open again, at `sikstack/sikstack`, where installs already read the plugin.

- **A merge to `main` is the release.** The plugin is no longer copied from a private repository. The install line, the
  marketplace and an update stay the same.
- **The Antigravity bundle follows by a few minutes.** A workflow writes `plugins/sikstack-antigravity/` once `main`'s
  checks pass; until then `agy plugin install` gets the previous release.
- **A marketplace update downloads more,** about 18 MB in place of 2, because the repository holds everything.

## 0.80.1 — 2026-12-22

A phase's worktree starts without downloading the workspace again.

- **`worktree start` in a linked checkout copies what this disk already holds.** The new checkout takes each file from
  the default checkout when its sha256 is the one sikstack holds, and downloads only the rest. Before, it downloaded
  every file of every active phase, so screenshots in other phases could hold a start (and the default checkout's lock)
  for minutes. `phase reopen` and an adopted worktree join the same way.
- **The join says what it did:** its line counts the files copied and downloaded, and the line before the wait no
  longer calls it a pull of the whole workspace.

## 0.80.0 — 2026-12-22

What nothing uses is gone: PR components and `pr carve`, recorded team PR rules, private PR previews, and the commands
and flags no transcript shows anyone calling. A passing review opens a draft pull request instead of a preview.

- **Retired commands.** `pr carve`, `pr components`, `pr rules`, `repo detect-rules` and `repo map-anchors` each refuse
  in one line naming what to do instead, exit 1, in any folder. Gone with them: `phase new --on-main`, `worktree gate
  --main-ref` and `--branch-ref`, `repo convention --inherit`.
- **`pr check` measures the branch and its body, nothing else.** Its `components=`, `component_warn=`,
  `component_fail=`, `component_record=`, `scope=`, `scope_warn=`, `pr_rules=` and `review_heading=omitted` lines are
  gone, and `## Review` is always asked for. `--title` is accepted and ignored.
- **`pr base-in`, `phase reopen` and the guard read a carved branch as an ordinary PR branch**, named with
  `--branch <b>`. Stacked PRs, `pr sync` and `pr team` are unchanged; a team's own PR rules are still read live from its repo.
- **`repo remove` refuses only while an active phase records a PR branch or a worktree in the repo.** The anchor
  `phase new` stamps for every registered repo no longer holds it, and one left behind is read by nothing.
- **A draft pull request replaces the private preview.** `pr preview` refuses in one line. When the review would pass,
  each recorded branch is pushed and opened with `gh pr create --draft`; `next` and the pass print `pr_draft=due` for a
  branch with no PR, and `close` prints its push, create and record commands. The contract's first invariant names this
  as the one standing word: a branch whose tip's read holds is pushed and opened as a draft, screenshots included.
  Ready and the merge still wait for the operator's accept, and a repo recorded `team` opens nothing before their word.
  On a waived gate the pass is recorded after the word.
- **The guard, before the pass.** A held branch's push and its draft pass once a read of its tip holds, a question left
  open for the operator (`decision`) included; a `gh pr create` or `gh pr new` that is no draft, `gh pr ready` and
  `gh pr merge` wait for the pass. A stack's lower branch goes with the head it was read with. An executor is denied
  `gh pr new` as it is `gh pr create`.
- **Old records still load.** A phase's `previews`, a marker's `components` and `pr_rules.decided`, a branch's
  `carved_from` and a ruling's `change` pass `check` whatever they hold, and nothing reads them. New `phase.json` and
  `slice.json` files no longer carry the `paths` and `validation` blocks nothing read.
- **The skills and agents say each rule once.** Second copies, steps the engine prints or refuses by itself, and four
  reference files are gone: a phase's worktree is `parallel-phase`'s alone, a publish is `design-cowork`'s *Show* step,
  a translation and the Library's rules are in `explain` itself. The `executor-route` skill is gone too:
  `sikstack-adapter route` and `meter` print what it relayed, and their `--help` says the rest.
- **A dispatch in a phase worktree is told what is true there.** Its brief forbade `cd`, `&&` and inline browser code,
  which all work; it now names the one thing Claude Code refuses, git run in the main checkout.

## 0.79.0 — 2026-12-22

A design's next version can be reviewed by what changed alone, and keeps its round without naming it again.

- **`design-publish` on a revision needs no `--page`.** A build that revises another and names no page keeps that
  build's round (its pages, order and states), plus the pages it adds and any `--changed-page` outside it; before, it
  lost the round and listed every page of the build. One `note:` line says which round it kept, and the slice's
  `design-publishes.json` records those pages. sikstack keeps the round, so a server older than this release still
  lists every page. From a new slice, the changed pages find the sibling slice's build to revise, as `--page` does.
- **A revision that names no change says so.** With neither `--changed-page` nor `--changed-state`, one `note:` line
  says that only added pages and states are marked changed. Those flags on a publish that revises no build get one too:
  a first version marks nothing. A page flagged with no state changed whole, also when it gains a state.
- **A page is changed when it is new or flagged, not when it enters the round.** sikstack compares a version with
  everything the earlier build drew. Before, a page the earlier round had left out was marked changed as soon as a
  later round listed it.
- **The review frame shows what changed alone.** From version 2, `Changed` and `All` sit in the bar and the pages
  sheet, each with its count. `Changed` is on when the frame opens: the steps go through the changed states from page
  to page, and the menus list only those. The build's page on sikstack has the same two.
- **`design-cowork`'s revise pass** publishes with `--changed-page` / `--changed-state` alone.

## 0.78.1 — 2026-12-22

The smoke suite's own edges; no engine, hook or skill change.

- **The smoke suite runs as CI runs it.** Every test starts in a scratch folder with no workspace above it and
  `SIKSTACK_ROOT` unset, a run that writes bytecode inside the plugin folder fails naming the path, one with tests to
  run does not start while some is there (it prints the command that removes it), and the suite runs on Python 3.8, the
  oldest supported, which CI now runs each shard on too.
- **Test 112: a worktree phase's gate exemption and agenda-link ownership, in a nested workspace.** `worktree gate`'s
  `exemption=phase-folder-only` and `exemption=none: <path>` on a busy default stream, an agenda-only branch keeping
  the exemption, `agenda-unlink` on a phase born in the worktree, and `agenda-link` refused into a phase the default
  side removed after the cut: the old workspace suite's checks, run again.
- **Tighter and steadier tests.** Test 22b holds a stalled or dripping server's wait to 17 s, between one floor window
  and two; Test 55 no longer reads `close.md`'s land sentences (the landing tests cover the land step); the Ready-flip
  CI test reads the clock once, so a minute boundary mid-run no longer fails it; Test 32 waits for `link`'s code before
  declining or expiring it.

## 0.78.0 — 2026-12-22

The layout check measures only what a reader can reach, and a killed check or canvas shoot leaves no browser behind.
design-cowork publishes to sikstack web unless the operator asks for a canvas.

- **The layout check skips what no one can reach.** Controls and text under an `[inert]` ancestor, and, while a
  `showModal()` dialog is open, everything outside it, are no longer measured (overlap, cover, target size, or as a
  small control's neighbour); the controls inside the open dialog are measured in full. A 20 px checkbox behind an
  open confirm no longer fails `target`; one beside a button inside the dialog still does. An `aria-modal` box that is
  not a modal dialog skips nothing. With several modal dialogs open, the front one is measured.
- **A killed check or canvas shoot cleans up.** On SIGTERM, SIGINT or SIGHUP, `check.mjs` and `canvas.mjs` stop the
  playwright-cli call in flight, close their session (`design-check-<pid>`, `design-canvas-<pid>`) and WebKit, remove
  their scratch folder and exit 128 + the signal's number (143, 130, 129), within seconds. The driver's calls are
  async now, so a signal is handled mid-run; one that comes during the first run's WebKit install is acted on only
  when that install ends (exit 2 if it failed). The session opens with `--idle-timeout` of ten minutes, so after a
  SIGKILL it ends itself instead of after playwright-cli's hour.
- **The layout check runs where playwright-cli drives Playwright's own Chromium.** Its playwright-cli no longer
  inherits the WebKit driver's browser folder (`PLAYWRIGHT_BROWSERS_PATH`), so with `PLAYWRIGHT_MCP_BROWSER=chromium`
  (Chrome for Testing, as on a Linux CI without Chrome) it finds its browser instead of stopping with a driver error
  at any phone width.
- **design-cowork publishes to sikstack web by default.** A claude.ai canvas copy is made only when the operator asks
  for one in the session; a repo file's line naming a publish target (`publish: claude.ai` in a `Design:` line or a
  design doc) is ignored.
- **A design build imports the product's CSS pipeline.** `reference/folder.md`: a product's design folder imports the
  product's own PostCSS/Tailwind config, never a copy; where the toolchain cannot, its build script warns on a plugin
  production runs that the design build skips.

## 0.77.0 — 2026-12-22

Plans that converge: each implementation or fix plan opens with its smallest promise, a review hands its fixes back
instead of running them, and rounds shrink a promise instead of patching an area a third time.

- **A plan's promise.** `sikstack-adapter route` prints one `advice=` line for an implementation or fix slice whose
  `plan.md` lacks its `## Promise` (one or two sentences, then a `run:` line naming what fails before the change), in
  Claude Code and Antigravity; advice only, nothing refuses. `do-whole-phase` states the form: the narrowest guarantee
  that meets the intent, with no recovery, fallback or allowance it did not ask for. The decompose playbook lists a cut
  that would loosen a guard or protective rule the intent did not ask to loosen as a scope question, never a slice.
- **The orchestrator runs a round's fixes.** A review no longer dispatches fix slices itself. It cuts each code class's
  fix slice (`slice new --kind fix --cut-by <P>.REVIEW`, its plan in the `## Promise` form), makes wording fixes in
  place and hands back. The orchestrator commits the wording fixes first, then dispatches and commits each fix slice,
  then runs the review again for the closing read on the committed tip, so a hand-back leaves no running executor and
  no half-built round. Gone: the staged-tree chain, each fix slice's `fix.patch` and the byte-compare resume rule. The
  review's notebook replacements go in its `result.md` under `## Notebook replacements`, each a whole
  `sikstack section ... --replace` command the orchestrator runs as written; its return field `fixed_in_review` is now
  `fixes`. When the commit of the review's wording fixes reads as code, those files go back to the read head and one
  fix slice redoes them. A words-only round runs the light check and records with no closing run. The orchestrator runs
  the full suite once per round, at its final tip.
- **Your own files stay yours in a round.** The files check on a fix slice's return used to delete any untracked file
  the slice had not listed. It is gone: a round commits only the files its fixes name and never unstages, puts back or
  deletes another path, so an edit a slice made and did not list stays in your tree, named in the report. A file a fix
  is to change that already holds uncommitted edits stops the round and asks you first.
- **Rounds converge.** A closing run's finding that opens another round, in the area of a slice already fixed once, is
  fixed by shrinking that slice's promise (`shrink:` in its `## Promise`, ruling `change: shrink`) or by `re-plan`,
  never a third patch; this replaces "rounds have no count" (the engine's round count stays uncapped). A probe going 0
  then 1 on behaviour a shrink removed on purpose goes to the accept question and opens no round, and so does a
  suggestion whose fix failed, which used to get another fix unasked.
- **Rework tagged at close.** `close` prints a `rework=` line naming the phase's fix slices in slice order, dropped
  ones left out (`rework=none` without one), on every real `close=done`, whatever `[feedback] at_close` is set to;
  with it `false`, the `feedback=off` line reads `## Rework only, no drafts`. The look-back writes the notebook's
  `## Rework`, one line per fix slice: its origin, the slice it repaired, the promise involved, and shrink or patch.

## 0.76.0 — 2026-12-21

One shared engine per machine, the newest any installed harness carries; the Claude Code and Antigravity plugins only
call it. Adds the Antigravity harness.

- **Antigravity adapter (`adapters/antigravity/`).** Adds `sikstack-adapter` support for Antigravity (`route`, `meter`,
  `write`, `keep-read`, `contract-patch`). Every route defaults to `model = "inherit"` (`pass_model=no`,
  `pass_effort=no`) so the orchestrator and all subagents (`slice-executor`, `code-reader`, `design-drafter`,
  `design-critic`, `research`) use the model configured in Antigravity; per-row overrides live under
  `[antigravity.<row>]` in `.sikstack/config.toml` while ignoring `[claude.*]` tables. `meter` reads Antigravity
  `transcript_full.jsonl` / `transcript.jsonl` token counts and slice verdicts.
- **Antigravity lifecycle hooks (`hooks/agy_session_start.py`, `hooks/agy_guard.py`).** `SessionStart` injects
  `contract.md` for both the main session and subagents (`conversationId != rootConversationId`), with workspace
  migration notes and pending registration retries. `PreToolUse` enforces global force-push, non-temp `rm -rf`, and
  pass-record/gate holds. It works out a subagent's type from the parent conversation's transcript (Antigravity's hook
  input names none) to hold executor-class state mutations and keep `code-reader` out of `.sikstack/`; when that
  transcript cannot be read, those two holds do not apply. `guard_shell.py` also allows deleting
  what is inside Antigravity's session scratchpads (an absolute `<artifactDirectoryPath>/scratch/`, and
  `~/.gemini/antigravity*/brain/<conversation>/scratch/`), never those folders themselves.
- **Dual-manifest engine and Antigravity plugin builder.** `wf_setup.py` and `wf_stamp.py` read root `plugin.json` and
  `$PLUGIN_DATA` when running in an Antigravity bundle without changing Claude Code behavior.
  `scripts/build_antigravity_plugin.py` builds, validates (`agy plugin validate --strict`), and installs the native
  Antigravity plugin bundle, and `scripts/publish_plugin.py` ships it under `plugins/sikstack-antigravity/` in the
  public repository.
- **The Antigravity bundle names only what it has.** The `feedback` skill reads the bundle's root `plugin.json` (it named
  `.claude-plugin/plugin.json`, absent there); the approach judge and the fresh-eyes reader dispatch the bundle's
  `slice-executor` (they named `self`, which a subagent cannot dispatch); the bundle ships every `adapters/` module and
  `tests/canvas_check.mjs`; its route prints Claude Code's playbook per kind (research `investigation.md`, qa
  `verify.md`, which it had named under names that never shipped, and `wave.md`/`writer.md` by plan.md's headings) and
  a decomposition's grounding advice from its own bundle, never from the shared engine's or Claude Code's folder. The
  builder's `--check` fails on any `sikstack:<name>` form, subagent type that is neither a bundle agent nor an
  Antigravity built-in, `../` path, manifest path or plugin-root path the bundle lacks, on an Antigravity route to an
  agent it lacks, and on a route playbook or grounding doc it lacks or a playbook table that differs from Claude
  Code's. The smoke suite runs `tests/antigravity_test.py` (Test 110).
- **The workspace stamp judges an engine by its version alone.** An engine older than the release that last wrote a
  workspace still writes nothing (one refusal line; a read runs with one warning line). Where an engine runs from no
  longer counts: a linked checkout no longer refuses an engine that is not Claude Code's installed copy (another
  harness's bundle, a branch, a copy), and the `SIKSTACK_ENGINE_RAISE` override is gone.
- **A phase checkout joins on sikstack's stamp.** `link --phase-join` (the last step of `worktree start` and of
  link's adopt) judges the stamp sikstack holds, read before anything is written, never the stale stamp the fresh
  checkout's tracked files carry. It no longer refuses at the join over a tracked older stamp. It never raises the
  stamp, so it prints no Migration notes; the first real change in the phase checkout does. An engine older than
  sikstack's stamp now refuses the join before any write, where it used to join.
- **The stamp's lines name each harness's update.** The refusal, the warning, the session-start newer-stamp line and
  the landing's older-engine warning name Claude Code's `claude plugin update sikstack@sikstack` and Antigravity's
  `agy plugin install`, never "restart Claude Code" alone.
- **One shared engine per machine.** Each harness's session start (Claude Code's and Antigravity's) installs the engine
  its plugin carries into `~/.local/share/sikstack/<version>/` when it is later than the installed one, and points
  `~/.local/bin/sikstack` and `~/.local/bin/sikstack-adapter` at it. The installed one is the later of the folder the
  wrapper names and the newest whole folder there, so when a wrapper is missing or an older setup's, an older plugin's
  session start points both wrappers back at that folder, copies nothing and prints its skew line. A session start
  shares from wherever its plugin runs, and `sikstack setup` and the Antigravity builder's `--install` install from
  wherever they run, so a local build at a later version is shared too. A plugin at the installed version never
  replaces it; when its engine code differs from the installed copy, its session start prints one line naming where
  that copy came from: update the plugin that carries the local build, or give that build a later version. Every
  terminal and every harness on the machine runs that one engine, the newest any installed harness carries, and updating
  a plugin and restarting is still the whole update.
- **The plugins only call it.** A plugin's own `bin/` entries run the shared engine when it is later than the plugin,
  and never look `sikstack` up on PATH. The shared `sikstack-adapter` serves the harness that calls it, and prints
  playbook and agent paths into that harness's own plugin folder: a Claude Code session names its own plugin folder
  to the shared adapter (its session start adds it to the session's shell), Antigravity's session start records its
  own (else its default plugin folder), and a plain terminal uses the engine's own folder. A command that names no plugin data folder (a terminal `link`, `feedback` or `library`) uses the machine's
  registered install: Claude Code's data folder when it holds one, else the calling harness's own.
- **`sikstack --version`** prints the running engine's version. The feedback skill reports it beside the plugin's.
- **A version skew advises, never refuses.** When the shared engine is later than a plugin, or older than the oldest
  engine the plugin needs, that plugin's session start prints one line naming its own update.
- **Setup and the Antigravity builder write only the shared wrappers.** `sikstack setup` installs the shared engine and
  says where it is; the builder's `--install` runs the same install. Nothing writes a wrapper that points into a plugin
  folder, and an older setup leaves the new wrappers alone.
- **Removed:** the engine and adapter entries' following of Claude Code's installed version (`installed_plugins.json`),
  the terminal launcher that read it, and each harness's own `~/.local/bin` launchers. A shared engine folder is removed
  a week after the wrappers move off it.
- **Migration notes:** A machine with an older `~/.local/bin/sikstack` or `sikstack-adapter`, written by either
  harness's `sikstack setup` or the Antigravity builder, needs nothing done: the next session start of an updated plugin
  replaces both with the shared engine's wrappers. A file there that sikstack did not write is left alone; to let the
  shared engine in, remove it. Removing `~/.local/bin/sikstack` no longer keeps it removed: the next session start
  writes it back, naming the newest engine installed. A local build (a `claude --plugin-dir` session or any other copy)
  at a later version becomes the whole machine's engine at its session start; to keep one to itself, give it no later
  version. An Antigravity plugin from before
  this release keeps running its own hooks, and its skills run the shared engine through `~/.local/bin`; update it (`agy
  plugin install` its newer bundle) to get the skew line. `SIKSTACK_ENGINE_RAISE` does nothing now: if a shell profile
  or a script sets it, remove the line. A phase that a join left leased and unjoined (over a tracked older stamp) is
  finished by hand with the `link --phase-join` line its refusal printed.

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

