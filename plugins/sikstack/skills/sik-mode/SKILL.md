---
name: sik-mode
description: "Start or continue sikstack in this repo: reads `sikstack next` and routes to init, a new phase, the phase in flight, or the operator's waiting stop. Use when the operator says sik-mode, asks to work in phases, or asks what is next."
argument-hint: "[what you want done, in one line]"
allowed-tools: Bash(sikstack:*), Bash(sikstack-adapter:*), Read, Edit, Write, Glob, Grep, Bash, Agent
---

# sik-mode

Read the contract first: `${CLAUDE_PLUGIN_ROOT}/contract.md` (its four invariants always hold). Then run `sikstack next` and route on what it prints. The operator's ask, if any: $ARGUMENTS

- **`no sikstack workspace found`** → offer `sikstack init` (it makes `.sikstack/` here, hidden from git, and commits nothing in the repo); run it on the operator's yes, or at once when they already asked for work here. Then `sikstack next` again.
- **`holds an old workflow/ install`** → relay the line; the move is `sikstack migrate`, the operator's call.
- **`WAITING ON OPERATOR`**, or `acceptance_gate=open` → relay the stop or the walkthrough as `next` prints it, and stop: only the operator's own words clear it.
- **`no active slice`** (nothing planned) with an ask → follow `${CLAUDE_PLUGIN_ROOT}/skills/create-phase/SKILL.md` for it. With no ask, say the workspace is idle and ask what to do.
- **A phase in flight** (a current slice) → follow `${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/SKILL.md`.
- **`open_task=<T>`** → that task is in flight: finish it (below) before new work, unless the operator says otherwise.
- **`commit_style=not agreed yet`** → not a question for now, and never the session's first: the style is proposed with a phase's branch name (`create-phase`), and the first product commit waits for it (`${CLAUDE_PLUGIN_ROOT}/skills/commit/SKILL.md`).

**A task, not a phase.** An ask that is one commit of understood work, or work that changes no code (a deploy, an install), with no decomposition and no review, is a task: write the ask, verbatim, to a file outside every repo with your file tool (never through a shell, which rewrites `$` and runs backticks), run `sikstack task new '<title>' --words-file <path>`, do the work on a branch by the repo's custom, then `sikstack task done <T> --pr <repo>#<n> --note '<what was checked; deployed or not>'` (no `--pr` when no code changed: the note says what was done). A title or note goes in single quotes, an apostrophe written `'\''`. Anything that needs decomposition or a review is a phase (`create-phase`). The operator's word wins over the size: "standalone" or "no phase" in the ask means a task; "phase" (or `/sikstack:create-phase`) means a phase. A task that grows becomes a phase whose `intent.md` carries the task's words as its Original Input, then `sikstack task drop <T> --phase <P> --note '<why>'`. In local mode commit the record with the work's state commit (`git -C .sikstack`). Merges, pushes of main and deploys still wait for the operator's word.

Read a skill named here as a file and follow it; the Skill tool may refuse it (those skills are operator-invoked). The mode word stays the operator's: `auto` (the default) takes your own recommendations and lists them; `gate` stops for each plan. Dispatch agents by their prefixed names (`sikstack:slice-executor`, `sikstack:Explore`), with the model and effort `sikstack-adapter route` prints.

A refused or failed `sikstack` command ends with one line naming `/sikstack:feedback`: relay that offer to the operator once in the session (and offer it once at their frustration); it drafts a short report and sends it only on their yes, so never send one yourself. To see this repo's work on the web, `/sikstack:link` links the repo (with a project's address, that project; with none, the connect page's pick).
