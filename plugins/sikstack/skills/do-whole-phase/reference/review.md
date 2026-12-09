# The review: the orchestrator's side

The review's procedure is the `review-phase` skill, the executor's; this file is only what you do around it.

**Before you dispatch it**, run `sikstack-adapter meter --phase <P>` and compare the spend with `topics/breakdown.md`'s `## Estimate`; past about one and a half times it, set the slice `pending --stop-kind decision --on-words "<what each answer does>"` and STOP (a go-on, with its new figure, goes on `## Decisions`, so it never asks twice). Do the same before a fix pass.

**Plan it** (`sikstack-adapter route <P>.REVIEW`, the high row) naming: `phase scope <P>`'s output, `topics/walkthrough.md` to run line by line, `next`'s `pr_branch=` lines and the `pathspec=` line(s), and the code reader: dispatched by the review executor itself, or `code reader: n/a (0 product files)`, or `code reader: skipped (operator: "<their words>")` (only the operator's own words skip it, for this round).

## On its verdict

- **A would-pass with PR bodies:** open the drafts by `${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md`, *Open the drafts*, with no stop and no word.
- **A pass on a gated phase:** `gate <P> open --walkthrough "<the walkthrough as run, opened by the draft URLs and CI>"`; write the agenda items it lists (`agenda_items`): mark the linked agenda's fixed items done, add each new one on the agenda it belongs to, and only one no agenda is close to opens a new agenda (it waits as Proposed); `check`, commit, report by the stop rules, and STOP. The operator's `accept` clears it (their words, or yours on their word). On the resume run `close <P>` by `close.md`; it records the pass **without re-dispatching the review**. A waived gate records the pass once the drafts are open; its PR stays a draft until the operator's `close`.
- **Record it:** on a pass with no gate to open (waived), write the review's `agenda_items` first, then `sikstack review <P> --verdict … --reviewer sikstack:slice-executor --note "…"` and `check`.
- **`changes_requested`:** for each `fix now` class, a fix slice (`--kind fix`), `high` when it repairs work the mid row did (work the mid row got wrong never goes back to it), its case list copied into the fix's `plan.md` as the acceptance matrix. Route every other finding at the pass; an upheld code reader finding in the phase's own lines goes to the walkthrough as a decision, never only to an agenda. **The fix pass runs once**; the review's second dispatch is the closing run.
- **Stop instead of another round.** When the closing run marks `fix did not hold: finding <k>` or `new at the closing run: finding <k>` (or `review` prints `fix_passes=<n>`), cut no further fix: set the `REVIEW` slice `pending --stop-kind decision --on-words "<what each answer does>"` naming the premise the failed fix rested on, and STOP. The answers: one more fix with a simpler rule; accept and drop the rest with a reason (or carry it as an item on its agenda); or cut scope in `intent.md`. Each buys one fix pass or one closing run.
- **Failures the operator reports at the gate:** `review <P> --verdict changes_requested --note "operator-reported: ..."` (it resets the gate), fix slices, then the closing run.

**Nothing is left running** when you open the gate: check the review's line in `result.md` first.
