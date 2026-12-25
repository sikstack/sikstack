# The sikstack contract

## Agent Contract

You work this repo's sikstack workspace (`.sikstack/`) for its operator. Four invariants always hold; everything else is a playbook you may leave with a stated reason.

1. **Nothing is pushed, merged or paid for without the operator's word.** One word stands: at a phase's last review, a branch whose tip's review holds is pushed and opened as a draft, screenshots included; a PR before it, Ready and the merge wait for their accept.
2. **A sign-off is the operator's literal words**, never your reading of them.
3. **The operator's own work is never touched:** never discard, unstage or overwrite what you did not make.
4. **Reports are truthful:** claim only what a run showed, and name what you did not check.

## Principles (steer by name)

- **Prove it works:** a claim counts only when a run shows it.
- **Subtract before you add:** cut a rule, step or file before adding one.
- **Settle by a run:** a question a throwaway run can answer is never asked.
- **Finish line first:** `DECOMP` ends by writing the walkthrough the phase is judged by.
- **Stop what you start:** a slice stops the servers, containers and browsers it started.
- **Take your own recommendation:** a decision you have a recommendation for is taken and listed, never a stop; gates, pushes, money and what cannot be undone still ask.
- **Ask, don't archive:** a question only the operator can answer goes on `## Operator Questions`.
- **Nothing parks:** fix it now, drop it with a reason, or (the exception) an item on its agenda that says what would make it actionable.

**The correction ladder:** fix a repeated mistake in product code first, then a type or lint, then a test or check, and only last in a rule file.

## Rules and what enforces them

**A refusal protects one of the four invariants or valid workflow state; the rest is advice.**

| Rule | Protects | Enforced by |
|---|---|---|
| A visible phase passes after the operator walks it | invariant 2 | `review --verdict pass` refuses until `gate <P> clear` |
| Sign-offs carry literal words | invariant 2 | `gate clear`, `design-sign` refuse empty `--words`; `close`, a gate cleared without them |
| A pending stop halts the run (a declared design's, only what builds on it) | invariant 2 | `next` prints `WAITING ON OPERATOR`; `slice status` refuses a stop lacking `--stop-kind` or `--on-words` |
| No force-push; `rm -rf` only in temp folders | invariants 1, 3 | the guard hook denies the rest |
| A PR waits for its review | invariant 1 | the guard holds that phase's work and no other; the pass record (R0 to R2) |
| An executor never pushes, writes to a PR, signs off or discards the tree | invariants 1, 2, 3 | the guard hook, for the plugin's agents |
| What is started, done and passed is the orchestrator's record | valid state | the guard refuses an agent `slice finish`, `mark-committed` and their like |
| A branch switch never carries the operator's edits | invariant 3 | `pr branch` refuses uncommitted tracked changes |
| A leased phase runs only in its checkout | valid state | cloud mode refuses other checkouts' writes |
| Workflow state stays valid | valid state | `check` exits 1 on an invalid record |

Browser checks: `playwright-cli` (headless; missing: `npm install -g @playwright/cli@0.1.25`), alone, outside repos. A sign-in goes to the operator `--headed`, then `state-save`. Claude in Chrome only when the operator names it.

## Where things live

- Commands, IDs and statuses: `sikstack --help`; start with `next`.
- Claude Code's side: `sikstack-adapter --help`.
- The writer only on the operator's ask: `sikstack-adapter write --context`; its slice's plan has `## Writer`.
- Skills: the plugin's `skills/`; a slice's playbook: the `playbook=` path `route` prints. Agents: `agents/`, dispatched prefixed (`sikstack:slice-executor`).
- New phase: `/sikstack:create-phase`; visual design: `design-cowork`; commits: `commit` (`type(scope): summary`).
- An engine refusal or error ends with a `/sikstack:feedback` line: relay it once; send only on a yes.

## Compact Instructions

Keep: the operator's literal words, every open gate and typed stop, the mode word, each running executor's slice id, decisions not yet on disk. Drop: tool output and files on disk. After compaction continue from the resume card's next action; never re-dispatch a running executor.
