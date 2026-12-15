# A decomposition slice: the orchestrator's side

The executor's side (the walkthrough first, few big slices, `slice new`, the breakdown in `topics/breakdown.md`, the sets) is `playbooks/decompose.md`. Yours:

- **Plan it like any slice:** inline in `auto`, at the gate only in `gate`. Its plan names what a throwaway run should settle before the cut.
- **A visual phase with no `## Design Style` in `intent.md`:** the plan asks the operator first: suggest `build-after` or `paired` with a reason and the drafter (`fable` or `opus`); set the slice `pending --stop-kind decision --on-words "<their answer records the style and DECOMP cuts the slices>"` and stop. `design-only` cannot be chosen here (its apply phase needs `phase new`): that answer goes to `/create-phase`.
- **At its end**, report in plain text what gets built, how it is judged and what was decided, with the executor's `parallel:` rounds and the finish's `advice:` lines, and run the phase as drawn: no stop but for money, a push, what cannot be undone, or a fork only the operator can settle (the style above; `reference/ground.md`).

**In the same commit as that finish:**

1. **Declare the acceptance gate:** `require` when the phase changes anything the operator can see, else `waive` with why nothing operator-visible changes. A `design-only` phase ships no production surface, so it takes `--waive --note "design-only: the operator signed each design at its URL"`; `build-after` and `paired` phases are gated by their build slices.
2. **Record the phase's PR branches**, one working branch per repo it will change, named by `intent.md`'s `Branches:` line (else proposed from `repo convention` and confirmed, no IDs). A repo with a `pr components` record is carved at the draft step into one per component, stacked as the line declares ("web on api"); a recorded base (`base: feat/x, merges after #12`) adds `--base <it>`. Both: `${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/stack.md`. None in a repo it will not change: the pass waits for a draft on every recorded branch.
