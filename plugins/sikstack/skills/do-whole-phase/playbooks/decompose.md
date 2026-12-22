# Playbook: decompose (kind `decomposition`)

**How it usually goes.**
- **Finish line first:** write the walkthrough the phase is judged by, `topics/walkthrough.md`, one line each: you can do X, and Y proves it. The slices build against it; the review runs it.
- **A phase linked to an agenda** (`agenda` in `phase.json`): its open items (`agenda-show <A>`) are the scope, beside `intent.md`; each one lands in a slice or in `## Decisions` with why it stays open.
- **Ground it first, by default:** read `../reference/ground.md` (from this file) before you cut. Skip it only when the phase adds or reshapes no table, stored field or state, migration, or API or wire contract (a request, response, event or file others read), and its objective needs nothing remembered across requests; the plan then says why, naming `ground.md` (else `route` advises).
- **Loosen nothing unasked:** loosening a guard or protective rule `intent.md` did not ask to loosen is a scope question under `## Operator Questions`, never a slice.
- **Settle by a run** what a throwaway run can settle before you cut. What only later work can teach becomes a `research` slice (`--risk high`) and a `<P>.DECOMP2` ordered after it.
- **Cut few big slices**, each verifying its own work with the repo's fast check over what runs through its change (callers, the other states of that code, the walkthrough lines through it); the full check runs once per phase, before the PR or in the background on a slice's commit. Each repo names its fast and full commands in its rules or verification skill; no QA slice by default. `--risk low` is the norm; `high` needs a named trigger (open design, a core invariant, an unlocated root cause, a wide blast radius), named beside the slice.
- Create bare slices with `slice new` (`--depends-on <id>` per real dependency or `none`; never on `DECOMP2`, `REVIEW` or a `co-work` slice). Two slices may run together only when no dependency joins them and their sets (files, regenerated files, numbered sequences, runtime resources) are disjoint. A slice that changes a list, enum or set of kinds gets every copy of it in its set: search the whole repo, every package and its tests, for each value. A slice that adds shell commands to skill prose gets one test that runs them as written, on their edge cases (a second run, a name already taken).
- Write `topics/breakdown.md` whole: `## Passes`, `## Estimate` (time from the `[means]` block of `sikstack-adapter meter --phase <a recent phase>`; on `means=none`, from the slices' size, saying so), a join-rebuilt artifact with its rebuild command if any, and one `## <slice id>` block each (goal, set, risk and trigger, `spends money: no` or `yes, ~$X via <service>`, depends on). Add one `Breakdown (<pass>): …` gist line to `## Decisions`.
- **Orchestrator-only commands:** never give a slice one. The guard refuses an executor every command that records or moves workflow state, among them `review`, `gate`, `close`, `mark-committed`, `slice finish`, `phase status`, `pr branch`, `pr record`, `pr carve`, `pr components --record`, `pr team --record`, `repo convention --confirm`, `repo check --fast`, `repo add`, `worktree start` and `agenda-add` (and the other agenda writes). End the slice before that step and name the step in its breakdown block as the orchestrator's.
- A design phase is shaped by the `design-cowork` skill's *Shaping the phase*; applying a design is a later slice of its own.

**What done proves.** `check` passes and `sikstack phase rounds <P>` prints the rounds.

**Carve-out.** `slice new` and `slice deps`, for this phase only.

**Fields.** `parallel`: the rounds `phase rounds` printed; for a chain, why, and what would unlock it.
