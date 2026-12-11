# Playbook: fix (kind `fix`)

**How it usually goes.**
- A fix repairs a whole **problem class**, never one finding: every input or state that fails for the same reason. Start from the plan's acceptance matrix and add any case it missed.
- Reproduce first: each case runs red before your change, in the real runtime (the shell and flags CI uses, the real entry point). A case you cannot make fail is not yet understood.
- Repair at the root, by the correction ladder: in product code first, then a type or lint, then a test or check, and only last in a rule file.
- Then each case runs green. Keep one tiny test per class when it guards core behaviour.
- Change nothing beyond the class. A problem the base already had is one line in `result.md`, never work you take on.
- A user-visible case is driven in `playwright-cli` in the runtime `## Operator Runtime` names.
- The plan's `Unchanged:` case gives the same result on the base and your head; `result.md` shows both.
- A plan's ban on real calls covers paid or quota calls only: a zero-cost probe of real behaviour is allowed, and expected when a claim rests on it.

**What done proves.** Every case of each class, each with its result in `result.md` (red before, green after); a case still failing is not `done`.

**Where it may deviate.** The root cause is not where the plan located it, or the class reaches a core invariant: on the mid row that is an `escalate` with what you found (files, the failing command, its output); on the high row, follow the cause and say so under `deviations`. A class back a second time is fixed by a smaller promise (delete the allowance or guard, narrow the claim), never another guard, and so is each later return; a shrink that would cut what `intent.md` asks goes to `## Operator Questions`.
