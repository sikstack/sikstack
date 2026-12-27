# Changelog

The sikstack plugin's releases, newest first. A version is semver, in `.claude-plugin/plugin.json`; any change under
`plugins/sikstack/**` bumps it in the same pull request (CI checks it), and a user pulls an update only when it moves.
Each entry says what changed and, when an install needs a manual step, a **Migration notes** line.

Older releases are in `changelog/NN.md` (a higher number holds newer releases); the engine reads this file and then those in descending `NN` as one changelog. A branch never moves releases out of this file: the landing does, in one commit on top of its merge, when the landed file is above the read cap's near line (49,152 B, `scripts/wf_caps.py`), moving its oldest releases, cut at a release heading, byte for byte, to the next `changelog/NN.md` until it is at most the soft cap (30,720 B).

Before 1.0.0 the same engine shipped as the agentic workspace's installer (`bootstrap_agentic_workspace.sh`), one
integer version per release, `## v<N>` below; that history continues here.

The plugin is numbered 0.x until it is declared 1.0. Releases 1.0.0, 2.0.0 and 2.1.0 came before this numbering; an
install on any of them updates to 0.3.0, because `claude plugin update` follows a changed version, not a higher one.

## 0.87.0 — 2026-12-25

Design rounds you can judge at a glance.

- **A design stop shows a short path** of 5 to 8 screens in order, asks its questions in plain words with a link each, and
  says what each point you raised looks like on screen. A passing layout check no longer counts as that.
- **A screen's link opens from anywhere.** Clicked in a chat, a mail or a pull request, sikstack asks first, with one
  button, then shows the screen; before, it was refused. A state whose key holds `&`, `=`, `%`, `+` or `#` can be linked
  too. The first part needs the server's update.
- **Drafts are made at the product's real amount of data,** with nothing, full, the longest text and the oldest item, and a
  new page draws its waiting, empty, refused, off and unknown screens. The drafter and the critic do each page's task to
  its end.
- **Every page and state has an `order`,** a whole number from 1, written by hand in the design folder's page list. sikstack
  lists, opens and steps through them by it, and refuses a build without it in one line that names what is missing and
  what to write. A build published before still opens in the order it had.
- **What sikstack stores, it can open.** A build is refused before it is stored when a page has no file, two pages hold one
  address, an address is too long to open, or a state or a round cannot be read, instead of losing that part later
  without a word.
- **A build you signed stays.** `design-sign` marks the slice's last published build and prints it, and no later publish
  removes it. When it cannot be shown to be the build you approved (the design folder changed since the publish, or the
  build was made from uncommitted changes), your words are recorded and one note says why no build was marked. When the
  mark could not be sent, the same command later sends only the mark. `design-builds` shows `signed=yes`, and
  `design-delete` still removes a signed build. Signed builds have no limit on disk: the daily mail to the server's
  operator stays the only watch on it.
- **The review frame shows a page at a tablet's and a phone's width.** Three marks in its bar lay the page out at the
  window's own width, 768 px or 375 px without resizing the browser; the choice stays while you change the page, the state
  or the version. The lists of pages and states, in the frame and on the build's page on sikstack, number each item as the
  bar counts it, and so does the build's own page list (`/_pages` on its address); a version you signed says `Signed`. It
  needs the server's update, not the plugin's.
- **A page whose address is written percent-encoded** (`/my%20page/`: a space, a percent sign, letters outside English)
  takes pins and changes its state in the review frame without loading again. It needs the server's update.
- **A publish with `--revises` is recorded in its slice too,** so the sign-off after it finds the right build.
- **The widths a page is judged at are said once,** in the design folder's `TASTE.md` under `## Widths`; the brief, the
  agents, the review and the layout check read them there.
- **The layout check runs several pages at once** (`--jobs`, by default one less than the cores, at most 6): a build of 23
  pages and about 200 states went from 21 minutes to about 3, and what it prints does not depend on the number of jobs.
  It measures each page at its `## Widths` line (`- /ops/*: 1440`); a line there it cannot read, or a code fence in that
  file never closed, stops it. `--widths` still wins; one with a part that is no whole number (`375px`, an empty one) is
  refused, here and in the canvas copy, where that part was dropped before. It walks pages and states by their `order`,
  and fails `switch` when the review page could not go to a state without loading the page again. Exit 1 means layout
  failures alone: an answer from the browser it cannot use is a driver error, exit 2, printed after what was found before
  it. A killed check closes every browser it opened.
- **Work that does not build on a design goes on while the design waits for you.** A design slice made with `--depends-on`
  (now allowed on `co-work`, by `slice new` and `slice deps`) holds, at its design stop, only the slices that name it,
  directly or through another, and every decomposition, review, other design and undeclared slice. `next` and the resume
  card list the rest as ready. Made without the flag it holds everything, as does every other stop. `phase rounds` prints
  `design_stop=`: what may run while such a design waits, and what is held. `gate open` is refused while one waits.

**Migration notes:** once your sikstack server runs this release, every design folder adds the numbers before its next
publish, whatever the plugin's version: in the folder's page list, write `order: 1`, `order: 2` and so on beside each page
and, starting again from 1, beside each state of a page, in the order you want to look at them, and see that the build
writes them into `out/manifest.json` (each page and each state there has its `order`). A page opens on its first state by
number. A server older than this release marks no build: `design-sign` records your words, says so, and marks it when you
run the same command again after the update. An engine older than this release starts nothing while a design made with
`--depends-on` waits, and its `check` warns that the declaration has no effect: ignore that.

## 0.86.0 — 2026-12-25

You choose which model reads your code, critiques a design and drafts it, and the other provider's strong model checks
the plan and the change.

- **New defaults, all at high effort.** The code reader and the design critic run on the provider's efficient model
  (Sonnet in Claude Code, Helium in Antigravity), the drafter on its strong one (Opus, Neon). The review's audit keeps the
  review's own model. `sikstack-adapter route` prints them all.
- **A choice per phase.** One line in the phase's `intent.md`, `Models: reader neon; critic off; drafter sonnet`, names only
  what departs from the defaults: helium, neon, sonnet or opus. `/sikstack:create-phase` shows the defaults inside its
  confirm question; to change one later, say so as the phase starts. A workspace default is a row in
  `.sikstack/config.toml`, and the phase's line wins over it. `Drafter:` lines still work, in Antigravity too.
- **The critic runs without being asked,** once, on a design slice's first draft: one critique, one drafter pass that
  answers it, then you see the draft. `critic off` turns it off.
- **A cross-review by the other provider.** From Claude Code it runs on Neon through the Antigravity CLI (`agy`); from
  Antigravity on Opus, on `agy`'s own Claude quota or, when that is out, through Claude Code. It checks the plan once
  before the first build slice, when the decomposition wrote a grounding, and the change once beside the review's first
  read, one run per changed repo; once more on the final commit when the phase touches live money or production data. It
  works in a throwaway clone and leaves a probe for each serious finding, and the review runs that probe before anything
  is changed on it. It sends the repo's code to the other provider: `cross off` in the phase's line, or `model = "off"`
  under `[cross]` in `config.toml`, turns it off.
- **A run that cannot work says why in one line,** and no other model takes its place. A cross-review whose tool is
  missing, signed out or out of quota is skipped, and the report says so; where you made it a condition, the run stops and
  asks.
- **`sikstack-adapter run-agent`** is the new command behind these runs: one agent, headless, on the model you name. Your
  own `agy` and Claude settings apply to it.

**Migration notes:** nothing is needed to keep working; a row you already set in `config.toml` stays as it is. Before you
put `helium` or `neon`, or `off` for the critic, in a `config.toml` that several machines or both tools share, update the
plugin on all of them: an older one refuses those names. In Antigravity these runs start outside its sandbox: allow
`sikstack-adapter run-agent` to run there when it asks. A `Drafter:` line with more than one word after it is now read as
prose, and `Drafter = fable`, a table row or a quoted line no longer sets it: each gets a warning, and the default runs.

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

