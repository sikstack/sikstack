# A decomposition slice: the orchestrator's side

The executor's side (the walkthrough first, few big slices, the breakdown) is `playbooks/decompose.md`. Its plan names what a throwaway run should settle before the cut.

**A visual phase with no `## Design Style` in `intent.md`:** the plan asks the operator first. Suggest `build-after` or `paired` with a reason, and in one line of the same question name the drafter's and the critic's models (`sikstack-adapter route`), which the operator may change: only then add a `Models:` line to `intent.md` (`Models: critic off; drafter sonnet`, only what departs). Set the slice `pending --stop-kind decision --on-words "<their answer records the style and DECOMP cuts the slices>"` and stop. `design-only` cannot be chosen here (its apply phase needs `phase new`): that answer goes to `/create-phase`.

**The plan's cross-review**, once a phase, when it has a `topics/grounding.md`: after the return of the decomposition that cuts the build slices, before the first of them. The cross-reviewer (`dispatch.md`, step 6) at `HEAD` of the repo the plan changes most, with `--file` for each of `intent.md`, `topics/grounding.md`, `topics/walkthrough.md` and `topics/breakdown.md`; its brief holds what `${CLAUDE_PLUGIN_ROOT}/skills/review-phase/reference/cross.md` says it gives; its output is `<tmp>/plan-read-<sha7>.md`, `<tmp>` its own output folder (`scratch.md`, its last paragraph), then `sikstack-adapter keep-read <file> <phase folder>`. Check each finding by the code or a run, correct what holds in the plan's files and slices, and write one `## Decisions` line: what changed, or the skip's or failure's own line. No second audit.

**At its end**, report in plain text what gets built, how it is judged and what was decided, with the executor's `parallel:` rounds and the finish's `advice:` lines, and run the phase as drawn, with no stop to ask for it.

**In the same commit as that finish**, unless the phase changes no product file (`SKILL.md`, *A phase with no product file*: only a planned outside write declares the gate):

1. **Declare the acceptance gate:** `require` when the operator can see the change, else `waive`, saying why not. A `design-only` phase: `waive --note "design-only: the operator signed each design at its URL"`; `build-after` and `paired` are gated by their build slices.
2. **Record the PR branches** with `pr branch`: one per repo the phase changes, no other, named by `intent.md`'s `Branches:` line, else proposed from `repo convention` and confirmed, no IDs. A recorded base (`base: feat/x, merges after #12`) adds `--base <it>` (`${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/stack.md`).
