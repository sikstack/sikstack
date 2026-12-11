# Playbook: verify (kind `qa`)

**How it usually goes.**
- A qa slice checks behaviour; it does not build it. Use the repo's own verification skill when it ships one; otherwise drive each surface the plan lists yourself.
- Run where and with what `${CLAUDE_PLUGIN_ROOT}/skills/design-cowork/reference/build.md` says (*Where it runs*, *How to call it*; a signed-in surface: *The hand-off*'s reuse).
- Each check proves an observable end state (the saved row, the changed count, the page after the action), never that a page loaded. Prove a match with an expect: `find` exits 0 with no match. Send a secret's `fill` to `/dev/null` and snapshot only after the page moved on.
- Keep the evidence (screenshots, logs) outside every repo's tree, and name its paths in `result.md`.
- A failing check is a finding with its reproduction, written for a fix slice; you do not fix product code here unless the plan says so.

**What done proves.** Each check's result with its evidence path, and nothing left running.

**Where it may deviate.** A check the plan names that the product cannot reach (the surface moved, a step changed) is recorded as such with what you saw, never skipped silently.
