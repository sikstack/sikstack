# The review: the orchestrator's side

The executor runs the `review-phase` skill; this is your side.

**Before you dispatch it**, run `sikstack-adapter meter --phase <P>` and compare the spend with `topics/breakdown.md`'s `## Estimate`; past about 1.5x, set the slice `pending --stop-kind decision --on-words "<what each answer does>"` and STOP (a go-on and its figure go on `## Decisions`: never ask twice). Do the same before each fix round.

**Plan it** (`sikstack-adapter route <P>.REVIEW`, the high row) naming: `phase scope <P>`'s output, `topics/walkthrough.md` to run line by line, `next`'s `pr_branch=` lines and the `pathspec=` line(s), and the code reader: dispatched by the review executor, or `code reader: n/a (0 product files)`, or `code reader: skipped (operator: "<their words>")` (only the operator's own words skip it, for this round).

## On its verdict

- **A would-pass with PR bodies:** open the drafts by `${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/close.md`, *Open the drafts*, with no stop and no word, after the suggestion check when the pass carries suggestions.
- **A pass on a gated phase:** `gate <P> open --walkthrough "<the walkthrough as run, opened by the draft URLs and CI>"`; write its `agenda_items`: mark the linked agenda's fixed items done, add each new one on its agenda; a new (Proposed) agenda only when none is close; `check`, commit, report by the stop rules, and STOP. The operator's `accept` clears it (their words, or yours on their word). On the resume run `close <P>` by `close.md`; it records the pass **without re-dispatching the review**. A waived gate records the pass once the drafts are open; the PR stays a draft until the operator's `close`.
- **Record it:** on a pass with no gate to open (waived), write the review's `agenda_items` first, then `sikstack review <P> --verdict … --reviewer sikstack:slice-executor --note "…"` and `check`.
- **`changes_requested`:** for each *Must fix* class, a fix slice (`--kind fix`), `high` when it repairs work the mid row did, its case list copied into the fix's `plan.md` as the acceptance matrix. Suggestions are taken unasked: in this round's fix slices, or on a pass in one fix slice that rewrites the PR body; then dispatch the `REVIEW` slice once more as the suggestion check, which returns `review_verdict: pass` and a `revert:` list (empty, or the suggestions whose check failed); the drafts carry its body; a revert is your commit, checked by the validation suite and `pr check`. The pass report lists them. Route every other finding at the pass; an upheld code reader finding in the phase's own lines goes to the walkthrough as a decision, never only to an agenda. A round is the verdict, its fixes, then the closing run.
- **Up to 3 rounds unasked.** A closing run's `fix did not hold` or `new at the closing run` finding gets the next round's fix slices with no stop, each fixing the whole class by a simpler rule or a smaller promise, not another guard. When `review` prints `fix_passes=4`, cut no fix: set the `REVIEW` slice `pending --stop-kind decision --on-words "<what each answer does>"` naming the premise each failed fix rested on, and STOP. The answers: one more round with a simpler rule; accept and drop the rest with a reason (or as an item on its agenda); or cut scope in `intent.md`.
- **Failures the operator reports at the gate:** `review <P> --verdict changes_requested --note "operator-reported: ..."` (it resets the gate), fix slices, then the closing run.

**Nothing is left running** at the gate: check the review's line in `result.md` first.
