---
name: create-phase
description: Capture operator intent (refine → clarify → confirm), then create one or more phases (intent.md + DECOMP/REVIEW only), phases from the Open agendas, or route to the agenda. Stops before decomposition.
allowed-tools: Bash(sikstack:*), Bash(sikstack-adapter route:*), Bash(sikstack-adapter run-agent:*), Read, Edit, Write, Glob, Grep
---

# create-phase

Turn an operator request into one or more phases, or an agenda or its item, with their intent captured first. **This skill creates phases; it never decomposes or implements them.**

**Who may invoke it.** The operator, or the agent when an approved plan or a direct operator instruction says to create a phase; **never on the agent's own initiative.** Whoever started it, `phase new` runs only after the operator explicitly confirms each phase's name and objective.

## Procedure

1. **Refine.** Restate the request; read only the `.sikstack/docs/current/` sections it touches, and `next`. Keep the operator's exact words. **A request that could mean two or three different problems:** list each with the sign that tells it apart, take the likeliest and say why; the operator corrects it at Confirm. Where the request comes from:
   - **an agenda** (`/create-phase A7-m3`): its title, note and open items (`agenda-show <AID>`); every `phase new` it runs takes `--agenda <AID>`;
   - **the Open agendas** (`/create-phase open agendas`, or bare with no request): *The open-agendas route*;
   - **a task that grew** (`open_task=`): its `words` (`works/tasks/<T>.json`), copied by your file tool, never through a shell; after `phase new`, `task drop <T> --phase <P> --note '<why>'`.
2. **Clarify.** Ask what only the operator can settle (scope, one phase or several, now or later); wait. Run no `sikstack` command yet.
   - **Visual design:** ask the design style (`build-after`, `design-only` or `paired`; `design-only` only here, since `DECOMP` cannot run `phase new`), with your suggestion and its reason (the `design-cowork` skill, *Shaping the phase*).
   - **An explain** ("explain P30", "write a book on X"): not a phase. Hand it to `/sikstack:explain`, which writes in the session.
   - **A full regression sweep** ("QA sweep", "re-run the checklist"): *The QA-sweep route*.
3. **Confirm.** Present each phase's **name** and **objective** (a new agenda: title and note; an item: its agenda and body). For a phase changing product files, also propose its branch names (one per repo it will change), from `repo convention [--repo <name>]`, no phase or slice IDs. For the same phase, one line inside this question, never one of its own, names the models as `sikstack-adapter route` prints them: the code reader's (`code`), and for a visual phase the critic's (`critic`) and the drafter's (`design`); each can be helium, neon, sonnet or opus, and the critic off. When `route` shows `cross` on and `sikstack-adapter run-agent cross-reviewer --check`, run outside any sandbox (`reason=sandboxed` is no answer: run it again there), prints `cross=ready`, the line also names the cross-review, on unless they say off, and that it sends the repo's code to the other provider. No answer to it is the defaults. **One question rides on that confirmation, never a stop of its own:** when `next` lists `pr_open=` or `pr_stack=`, or the operator names an open PR, ask whether the phase builds on one, and propose its branch as the base (`${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/stack.md`). While `next` prints `commit_style=not agreed yet`, ask that too, and record the answer by the command it prints. Never split a phase for size. Wait for the explicit yes.
4. **Route on the operator's choice.**
   - **Not now:** an item on the closely related agenda (`agenda --json`), `sikstack agenda-item add <AID> --kind note --author person:<the operator> --source <where> --body "..."`; only when none is closely related, `agenda-add --title "..." --author person:<the operator> [--note "..."]`. Commit, report, STOP.
   - **Make a phase**, for each in the confirmed order: `sikstack phase new --name "..." --objective "..." [--agenda <AID>]`; use the id it prints. Fill its `intent.md`:
     - *Original Input (verbatim)*: the request word for word;
     - *Confirmed Intent*: the confirmed wording (what the operator wants, never workflow mechanics);
     - *Clarifications Resolved*: the Q/A;
     - for a phase that changes product files, a `Branches:` line: `Branches: <name>`, `Branches: <repo>: <name>; …` on a multi-repo host, `Branches: feat/y (base: feat/x, merges after #12)` when stacked;
     - only when the operator chose a model, a `Models:` line of its own naming what departs from the defaults and nothing else: `Models: reader neon; critic off; drafter sonnet`, any part of it (`cross off` turns the cross-review off); `sikstack-adapter route --code --phase <P>` then reads it back;
     - for a visual phase only, `## Design Style` with the style and its reason.
5. **Commit, then STOP and report.** Commit only what the intake wrote (the new folders and the regenerated `.sikstack/works/` files), in one commit by `${CLAUDE_PLUGIN_ROOT}/skills/commit/SKILL.md`: `chore(P<N>): create <name> and record the operator's intent` (an agenda or item: `chore(agenda): add <title>`). List what you made and stop.

## The open-agendas route

**List** from `agenda --json` the agendas with `shown_status` `Open` (`In progress` has a live phase) and `items_open` above 0; skip Proposed ones (accept them first, `/agenda`). **Propose one phase per agenda**, its objective from its open items (`agenda-show <AID>`); group two only with a stated reason. Then steps 3 and 4, `intent.md` listing the open items as its scope (a grouped phase links one and names the other).

## The QA-sweep route

The list is `docs/current/qa/*.md` in ascending order, then the lines under `qa.md`'s heading. It is an ordinary phase; objective: *"re-run every `## Regression Checklist` line in the manifest runtime and report what no longer holds"*. Write into `intent.md` what its `DECOMP` will cut: `--kind qa --risk low` slices, one per checklist block, and no product code.
