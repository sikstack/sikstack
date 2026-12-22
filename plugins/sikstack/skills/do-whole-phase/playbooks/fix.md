# Playbook: fix (kind `fix`)

**How it usually goes.**
- A fix repairs a whole **problem class**, never one finding: every input or state that fails for the same reason. Start from the plan's acceptance matrix and add any case it missed.
- Reproduce first: each case runs red before your change, in the real runtime (CI's shell and flags, the real entry point). A case you cannot make fail is not yet understood.
- Repair at the root, by the correction ladder: in product code first, then a type or lint, then a test or check, and only last in a rule file.
- Then each case runs green. Keep one tiny test per class when it guards core behaviour.
- Run only your fast checks: the orchestrator runs the full suite, once per round at its final tip.
- A problem the base already had is one line in `result.md`, never work you take on.
- Ship no reason or number no run measured: a shrink deletes one.
- A user-visible case is driven in `playwright-cli` in the runtime `## Operator Runtime` names.
- A plan's ban on real calls covers paid or quota calls only: a zero-cost probe of real behaviour is allowed, and expected when a claim rests on it.

**A fix the review cut** touches only the files its plan names. One more is a deviation, and only when `git status --porcelain -- <file>`, run in that file's repo, prints nothing before this slice first touches it: else leave it and return `needs_operator`. `files_changed` lists every path you changed or added, and nothing else: the orchestrator commits only those.

**What done proves.** Every case of each class, each with its result in `result.md`; a case still failing is not `done`.

**Where it may deviate.** The root cause is not where the plan located it, or the class reaches a core invariant: on the mid row that is an `escalate` with what you found; on the high row, follow the cause and say so under `deviations`. A class back in an area already fixed once is fixed by a smaller promise (delete the allowance or guard, narrow the claim; your `## Promise`'s `shrink:` line names it), never another patch (`review-phase`'s `reference/rounds.md`, *No third patch*). A shrink that deletes a check carries every case that check caught into the matrix, each run green after; a shrink that would cut what `intent.md` asks goes to `## Operator Questions`.
