# Verdicts, escalation and the commit

**Trust the verdict.** Read the returned block and the head of `result.md` (its durable copy; read further only on a verdict other than `done`), then `sikstack check` (state only; never re-run the slice's tests).

- `done` → `slice finish <slice_id> --outcome "<summary>"`, `check`, commit. A `reported` side effect does not park (*Nothing parks*): it becomes a fix slice or an agenda item.
- `needs_operator` → a typed `pending` stop carrying its `operator_need`, report, STOP. For a sign-in, run the hand-off first (`${CLAUDE_PLUGIN_ROOT}/skills/design-cowork/reference/build.md`, *The hand-off*).
- `blocked` → record the blocker, report, STOP; a `blocker:` beginning `contract:` goes back to DECOMP by `reference/ground.md`, which says when it stops; a review's `blocked` by `reference/review.md`.
- `escalate`, or a failed or empty return from the mid row → append `## Escalation: mid → high` to `plan.md` with its findings, `sikstack-adapter route <slice_id> --retry`, pin, re-dispatch. Once per slice; in `gate` mode the revised plan is approved first.
- a failed or empty return from the high row → the slice is not done: STOP.
- A slice that ends without landing (stopped on the operator's word, superseded, nothing applied) → `slice status <slice_id> dropped --note "<why; what was or was not applied>"`, never `slice finish`: it closes for the rounds, the pass and the close, and never counts as landed (a finding ruled `fix` by it still needs a `done` fix slice).

**The commit**, at every clean slice boundary, by the `commit` skill (`${CLAUDE_PLUGIN_ROOT}/skills/commit/SKILL.md`, read by path): the slice's product changes on the phase's branch, then its workflow state; in a nested pair the product repo first, the workflow state right after, so a `done` slice whose `slice.json` is uncommitted always marks a commit that waits. The trailer is the finishing dispatch's `attribution=` (`Co-Authored-By: <attribution> <noreply@anthropic.com>`); your own carry the session's model.

**The only pushes are a previewed branch's opening on the operator's word** (`pr` skill), **the close's solo landing, and a fix round's or a stack merge's `git push` to an open PR's branch**: their `accept` or `close`, and their run of a reopened phase, are the word. Never a force-push, never a team repo's merge, never a reviewer requested unasked.
