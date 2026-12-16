# Grounding a stored state or contract

Every `DECOMP` grounds by default (`playbooks/decompose.md`): it tests the plan against the repo at head before it cuts; the orchestrator's half is *Back to DECOMP*.

## The DECOMP's side

1. **Ground it.** For each state or contract the phase adds or reshapes, find at head every table, store and write path that already holds that state, and who reads it. Search by meaning (what is remembered, by whom, when it changes), not only by the feature's words; a list or enum, by each value in every package and its tests. Then read the owners' open PRs in that area, read-only: `gh pr list --state open --limit 1000 --json number,title,files` (match `files` to its paths), `gh pr view <n>`. Write `topics/grounding.md`: each store and path as `path:line`, the PRs matched beside the command run, or `not read: <why>`.
2. **Two or three approaches**, in `topics/approaches.md` under neutral labels (A, B, C), none marked as yours, your lean not first. One fresh agent (`subagent_type: general-purpose`) judges them against `intent.md`'s *Confirmed Intent* and the grounding: which fits the code at head, what each breaks, what the brief leaves open. Its prompt never says which is yours. Take its pick, or say why not, as a `## Decisions` line. When they diverge because the brief is unclear (the pick turns on what `intent.md` does not say), say so: a fork only the operator can settle is `needs_operator` with the question and your recommendation; one the cut can go on around is an `## Operator Questions` entry.
3. **The spike.** A shared contract that is new or reshaped (what several slices build against: a schema, a stored shape, a wire format) is not settled on paper: cut a `research` slice (`--risk high`) that drives one end-to-end path through the real code in a scratch copy of the repo (a clone in `scratch.md`'s form), and a `<P>.DECOMP2` after it. Every slice that builds on the contract is ordered after the `DECOMP2` or cut by it, and the `DECOMP2` cuts from the spike's findings, grounding again only what they changed. A phase that keeps an existing contract as it is needs no spike; `## Passes` says so.

## Back to DECOMP

A slice that would have to work around the contract (a second store, a bypassed path, a shim) returns `blocked` with a `blocker:` beginning `contract:`; a code reader finding that contradicts the contract is the same signal. It is no stop unless step 1's command fails:

1. Save the slice's uncommitted product edits in its slice folder and restore only those files: `sikstack-adapter contract-patch --repo <repo> --slice-dir <slice folder> <its files>` (its `files_changed`, both sides of a rename; it prints the patch's path; a non-zero exit stops the return here: the slice stays `blocked`, with the command's line). They are agent-made; touch nothing else.
2. `slice status <slice> todo`. Never leave it `blocked`: a `blocked` slice on disk stops every new start.
3. `slice new` a `research` spike, then a `--kind decomposition` slice (`<P>.DECOMP2`, or the next free number), each at a fractional `--order` between the returning slice and the one ordered just before it. For a review's finding against the contract or marked `re-plan` (`reference/review.md`), skip steps 1-2 and take the default order (before the `REVIEW`), in place of its fix slice; that `DECOMP2` cuts `--kind fix` slices, which the rulings name.
4. The `DECOMP2` reads the spike's findings and the patch, then re-plans: `slice deps` re-declares the returning slice.

**The engine's own limit.** When the contract is the workflow engine's (a command or refusal of the installed sikstack that no slice of the phase changes), a spike and a `DECOMP2` have nothing to build: after steps 1-2, re-scope the slice's claim in its `plan.md` to what the engine allows, record the limit as a `## Decisions` line, and offer `/sikstack:feedback` for it.
