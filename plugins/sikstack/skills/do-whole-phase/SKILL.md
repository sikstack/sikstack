---
name: do-whole-phase
description: Finish the active phase end-to-end, including the review and any fix slices.
allowed-tools: Bash(sikstack:*), Read, Edit, Write, Glob, Grep, Bash, Agent, EnterPlanMode, ExitPlanMode
disable-model-invocation: true
---

# do-whole-phase

**You are the orchestrator.** You plan, dispatch, finish, commit, move state and talk to the operator; every slice runs on `sikstack:slice-executor`. **One exception:** a design slice (`kind: co-work`) runs inline, by `${CLAUDE_PLUGIN_ROOT}/skills/design-cowork/SKILL.md`.

**Read just in time.** `sikstack next` for the pointer; the phase notebook through `section` (`<P> Now` first); `intent.md` when unsure what was asked; `.sikstack/docs/current/` only as the work needs it.

## The loop, slice by slice

**First, a `planned` phase starts in its own worktree** by `${CLAUDE_PLUGIN_ROOT}/skills/parallel-phase/SKILL.md`, unless the operator kept it on this checkout. A model they name as it starts goes on `intent.md`'s `Models:` line (`/sikstack:create-phase`, step 4) before the first dispatch.

1. **Plan** the slice into its `plan.md`: the goal and what must hold; the how is the executor's. Pull context through `section`; never pre-fill another slice's `plan.md`. An `implementation` or `fix` plan opens with `## Promise`: in one or two sentences the narrowest guarantee that meets the intent (no recovery, fallback or allowance it did not ask for), then `run:`, a test or walkthrough step that fails before the change and passes after. A plan bans only paid or quota calls: a zero-cost probe of real behaviour is expected when a claim rests on it.
2. **Dispatch** one executor in the background (`reference/dispatch.md`).
3. **Read the verdict** and act on it (`reference/verdicts.md`).
4. Then `section <P> Now` and only the sections the next plan needs.

While an executor runs you may prepare the **next** slice only, read-only, and drop it on any verdict but `done`; never write to the repo or move state meanwhile. Declared slices (`next` prints `ready_slices=` with more than one id, or with any beside a waiting design) run together by `reference/wave.md`, whose *Resume* runs first at every session start and after every compaction in a declared phase.

A decomposition: `reference/decomposition.md`, and `reference/ground.md` when a contract is new or fails. The review: `reference/review.md`. Scratch made by anyone (an install, a clone, a probe, a draft): `reference/scratch.md`. `next` printing `merge_ready=`: `parallel-phase`'s *Integrate*.

## A phase with no product file

Research, a plan, replies, ops: the intent changes no product file, and `phase scope <P>` ends at `product_files=0`, none uncommitted. The loop and the worktree stay (a host branch, no `--repo`). What exists for code is skipped: gate, PR branch, base-in, fast check, code reader, cross-review, review record, PR body, draft, accept stop. The `REVIEW` audits the output; on a pass, *Record it* (`reference/review.md`), then `close <P>`; your report gives the output.

**The exception, a write outside this machine** (a comment, a reply, a deploy), needs the operator's words. A slice only drafts it; you declare `gate <P> require` with DECOMP's finish, or once one is planned. On the review's pass, `gate <P> open` with a walkthrough of each exact text or command and where it goes, and STOP. On their words, `gate <P> clear`, make each write yourself (one that fails: STOP), then `close <P>`, which records the pass.

## Modes

- **`auto`, the default:** plan inline and `Write` the full `plan.md`, a DECOMP's too; no plan mode, no approval pause. A slice that spends money (vendor models, paid APIs, per-use cloud; never this workspace's dispatches) still plans at the gate unless the operator said `auto` explicitly.
- **`gate`:** `EnterPlanMode`, read-only research, `ExitPlanMode` for the operator's approval, then copy the plan file the harness named for this session (never glob `~/.claude/plans/`, never pick by time) to the slice's `plan.md` after checking its opening lines are the plan just approved; copy before the next `EnterPlanMode`.
- **`plan only`:** ready each plan at the gate, `slice status <slice> ready`, commit; dispatch nothing. Stop before a plan that depends on work not landed yet: the `REVIEW`, a `DECOMP2`, a `paired` apply slice. A `ready` slice later dispatches from its approved plan.

## Stops

**The stop rules**, for every stop and report you make: at most about 5 decisions, and only those that change a contract, contradict the operator's own words, or are costly to undo; the rest, taken as you recommend, in one "decided as drawn" list; about 2k characters plus links; one word ("accept", "moveon") signs everything presented.

**A stop halts the run, but one:** while a design slice made with `--depends-on` waits, go on with the slices `next` lists, by `wave.md`'s *Stops*; the design's report is still what you show the operator.

Do not continue into the next phase: **one session per phase.** Report and end.
