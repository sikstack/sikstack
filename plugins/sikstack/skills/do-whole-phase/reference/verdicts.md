# Verdicts, escalation and the commit

**Trust the verdict.** Read the returned block and the head of `result.md` (its durable copy; read further only on a verdict other than `done`), then `sikstack check` (state only; never re-run the slice's tests).

- `done` → `slice finish <slice_id> --outcome "<summary>"`, `check`, commit. A `reported` side effect becomes a fix slice or an agenda item.
- `needs_operator` → a typed `pending` stop carrying its `operator_need`, report, STOP. For a sign-in, run the hand-off first (`${CLAUDE_PLUGIN_ROOT}/skills/design-cowork/reference/build.md`, *The hand-off*).
- `blocked` → `slice status <slice_id> blocked`, report the blocker, STOP; a `blocker:` beginning `contract:` goes back to DECOMP by `reference/ground.md`, which says when it stops; a review's `blocked` by `reference/review.md`.
- `escalate`, or a failed or empty return from the mid row → append `## Escalation: mid → high` to `plan.md` with its findings, `sikstack-adapter route <slice_id> --retry`, pin, re-dispatch. Once per slice; in `gate` mode the revised plan is approved first.
- a failed or empty return from the high row → the slice is not done: STOP.
- A slice that ends without landing (stopped on the operator's word, superseded, nothing applied) → `slice status <slice_id> dropped --note "<why; what was or was not applied>"`, never `slice finish`. It never counts as landed: a finding ruled `fix` by it still needs a `done` fix slice.

**The commit**, at every clean slice boundary, by `${CLAUDE_PLUGIN_ROOT}/skills/commit/SKILL.md`: the slice's product changes on the phase's branch first, its workflow state right after, so a `done` slice whose `slice.json` is uncommitted always marks a commit that waits. The trailer is the finishing dispatch's `attribution=` (`Co-Authored-By: <attribution> <noreply@anthropic.com>`); your own carry the session's model.
