---
name: do-whole-phase
description: Finish the active phase end-to-end, including the review and any fix slices.
allowed-tools: Bash(sikstack:*), Read, Edit, Write, Glob, Grep, Bash, Agent, EnterPlanMode, ExitPlanMode
disable-model-invocation: true
---

# do-whole-phase

**Read just in time.** `sikstack next` for the pointer; the phase notebook through `section` (`<P> Now` first); `intent.md` when unsure what was asked; `.sikstack/docs/current/` only as the work needs it.

**You are the orchestrator.** You plan, dispatch, finish, commit, move state and talk to the operator; every slice runs on `sikstack:slice-executor`. **One exception, `kind: co-work`:** a design slice runs inline: the build, the stop and the operator's words stay inline, the drafting is dispatched to `sikstack:design-drafter`, and the critique to `sikstack:design-critic` only when the operator asked for one (`reference/co-work.md`, with the `design-cowork` skill). A co-work slice stops `pending` once per draft it shows.

## The loop, slice by slice

**First, a `planned` phase starts in its own worktree** (`reference/worktree.md`), unless the operator kept it on this checkout.

1. **Plan** the slice into its `plan.md`: the goal and what must hold; the how is the executor's, which also reads `intent.md` and the walkthrough. Pull context through `section`; never pre-fill another slice's `plan.md`. An `implementation` or `fix` plan opens with `## Promise`: in one or two sentences the narrowest guarantee that meets the intent (no recovery, fallback or allowance it did not ask for), then `run:`, a test or walkthrough step failing before the change and passing after. A plan bans only paid or quota calls: a zero-cost probe of real behaviour is expected when a claim rests on it.
2. **Dispatch** one executor in the background (`reference/dispatch.md`).
3. **Read the verdict** and the head of `result.md`, then act on it (`reference/verdicts.md`).
4. Then `section <P> Now` and only the sections the next plan needs.

While an executor runs you may prepare the **next** slice only, read-only, and drop it on any verdict but `done`; never write to the repo or move state meanwhile. Declared slices (`next` prints `ready_slices=` with more than one id) run together by `reference/wave.md`, whose *Resume* runs first at every session start and after every compaction in a declared phase.

## Modes

- **`auto`, the default:** plan inline and `Write` the full `plan.md`, a DECOMP's too; no plan mode, no approval pause. A slice that spends money (vendor models, paid APIs, per-use cloud; never this workspace's dispatches) still plans at the gate unless the operator said `auto` explicitly.
- **`gate`:** `EnterPlanMode`, read-only research, `ExitPlanMode` for the operator's approval, then copy the plan file the harness named for this session (never glob `~/.claude/plans/`, never pick by time) to the slice's `plan.md` after checking its opening lines are the plan just approved; copy before the next `EnterPlanMode`.
- **`plan only`:** ready each plan at the gate, `slice status <slice> ready`, commit; dispatch nothing. Stop before a plan that depends on work not landed yet: the `REVIEW`, a `DECOMP2`, a `paired` apply slice. A `ready` slice later dispatches from its approved plan.

## Stops

**The stop rules**, for every stop and report you make: at most about 5 decisions, and only those that change a contract, contradict the operator's own words, or are costly to undo; the rest in one "decided as drawn" list; about 2k characters plus links; one word ("accept", "moveon") signs everything presented. Anything else you have a recommendation for, take it and list it.

## Special slices

- decomposition → `reference/decomposition.md` (the gate, the PR branches) and `reference/ground.md`; the review → `reference/review.md` and the `review-phase` skill (its executor reads it by path); co-work → `reference/co-work.md`.
- a worktree's start, and `next` printing `merge_ready=`: `reference/worktree.md`.
- scratch made by anyone (an install, a clone, a probe, a draft): `reference/scratch.md`.

Do not continue into the next phase: **one session per phase.** Report and end; the next phase starts fresh from disk.
