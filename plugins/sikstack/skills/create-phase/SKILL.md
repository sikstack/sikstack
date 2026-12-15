---
name: create-phase
description: Capture operator intent (refine → clarify → confirm), then create one or more phases (intent.md + DECOMP/REVIEW only), phases from the Open agendas, or route to the agenda. Stops before decomposition.
allowed-tools: Bash(sikstack:*), Read, Edit, Write, Glob, Grep
---

# create-phase

Turn an operator request into one or more phases, or an agenda or its item, with their intent captured first. **This skill creates phases; it never decomposes or implements them** (that is the `DECOMP` slice's job, later).

**Who may invoke it.** The operator, or the agent when instructed (an approved plan or a direct operator instruction says to create a phase). **Never on the agent's own initiative.** Whoever started it, `phase new` runs only after the operator explicitly confirms each phase's name and objective.

## Procedure

1. **Refine.** Restate the request; read only the `.sikstack/docs/current/` sections it touches, and `next`. Keep the operator's exact words. **A request that could mean two or three different problems:** list each with the sign that tells it apart, take the likeliest and say why; the operator corrects it at Confirm. **From an agenda** (`/create-phase A7-m3`): take its title, note and open items (`agenda-show <AID>`) as the request; every `phase new` it runs takes `--agenda <AID>`. **From the Open agendas** (`/create-phase open agendas`, or bare with no request): *The open-agendas route*. **From a task that grew** (`open_task=`): its `words` (`works/tasks/<T>.json`) are the Original Input, copied by your file tool, never through a shell; after `phase new`, `task drop <T> --phase <P> --note '<why>'`.
2. **Clarify.** Ask what only the operator can settle (scope, one phase or several, now or later); wait. Run no `sikstack` command yet.
   - **Visual design:** ask the design style (`build-after`, `design-only` or `paired`; `design-only` only here, since `DECOMP` cannot run `phase new`) and the drafter, each with your suggestion and its reason (the `design-cowork` skill, *Shaping the phase*). A critic runs only if the operator asks for one.
   - **An explain** ("explain P30", "write a book on X"): not a phase. Hand it to `/sikstack:explain`, which writes in the session.
   - **A full regression sweep** ("QA sweep", "re-run the checklist"): *The QA-sweep route*.
3. **Confirm.** Present each phase's **name** and **objective** (a new agenda: title and note; an item: its agenda and body). For a phase changing product files, also propose its branch names (one working branch per repo it will change; `pr carve` makes component branches: name their stacks, "web on api"), from `repo convention [--repo <name>]` (at root, the repo's habits), no phase or slice IDs. **One question rides on that confirmation, never a stop of its own:** when `next` lists `pr_open=` or `pr_stack=`, or the operator names an open PR, ask whether the phase builds on one, and propose its branch as the base (`${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/stack.md`). Never split a phase for size: a large one splits into PRs at its review. Wait for the explicit yes.
4. **Route on the operator's choice.**
   - **Not now:** closely related to an existing agenda (`agenda --json`): an item on it, never a new agenda and never a deferral: `sikstack agenda-item add <AID> --kind note --author person:<the operator> --source <where> --body "..."`. Only when no agenda is closely related: `agenda-add --title "..." --author person:<the operator> [--note "..."]` (the operator's own is Open at once; the engine mints the id). Commit, report, STOP.
   - **Make a phase**, for each in the confirmed order: `sikstack phase new --name "..." --objective "..." [--agenda <AID>]`; use the id it prints. Fill `intent.md`: the request word for word under *Original Input (verbatim)*; the confirmed wording under *Confirmed Intent* (what the operator wants, never workflow mechanics); the Q/A under *Clarifications Resolved*; for a phase that changes product files, a `Branches:` line (`Branches: <name>`, `Branches: <repo>: <name>; …` on a multi-repo host, `mono: feat/x (web on api)` for a carve, `Branches: feat/y (base: feat/x, merges after #12)` when stacked; `DECOMP`'s end records them with `pr branch`); for a visual phase only, `## Design Style` with the style and its reason, then `Drafter: fable` or `Drafter: opus`.
5. **Commit, then STOP and report.** Commit only what the intake wrote (the new folders and the regenerated `.sikstack/works/` files), in one commit by the `commit` skill (`${CLAUDE_PLUGIN_ROOT}/skills/commit/SKILL.md`, read by path): `chore(P<N>): create <name> and record the operator's intent` (an agenda or item: `chore(agenda): add <title>`), then `git -C .sikstack …` for the state. Never push. List what you made and stop: no decomposition, no `plan.md`, no code.

## The open-agendas route

`/create-phase open agendas`, or bare with no request. **List** from `agenda --json` the agendas with `shown_status` `Open` (`In progress` has a live phase) and `items_open` above 0; skip Proposed ones (accept them first, `/agenda`). **Propose one phase per agenda**, its objective from its open items (`agenda-show <AID>`); group two only with a stated reason. Confirm each name and objective by step 3 (the gate), then `phase new ... --agenda <AID>` by step 4, `intent.md` listing the open items as its scope (a grouped phase links one and names the other).

## The QA-sweep route

A review re-runs only its phase's `## Regression Checklist` lines; the whole list runs only on the operator's ask. The list is `docs/current/qa/*.md` in ascending order, then the lines under `qa.md`'s heading (its head line names the parts). An ordinary phase through the procedure; objective: *"re-run every `## Regression Checklist` line in the manifest runtime and report what no longer holds"*. Write into `intent.md` what its `DECOMP` will cut: `--kind qa --risk low` slices, one per checklist block; no product code, so its gate is normally waived.
