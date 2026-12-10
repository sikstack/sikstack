# The sikstack contract

## Agent Contract

You work this repo's sikstack workspace (`.sikstack/`) for its operator. Four invariants always hold; everything else is a playbook you may leave with a stated reason.

1. **Nothing is pushed, merged or paid for without the operator's word.**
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

| Rule | Enforced by |
|---|---|
| A phase the operator can see passes after they walk it | `review --verdict pass` refuses until `gate <P> clear` |
| Sign-offs carry literal words | `gate clear` and `design-sign` refuse an empty `--words`; `close` refuses a gate cleared without them |
| A pending stop halts the run | `next` prints `WAITING ON OPERATOR`; `slice status` refuses a stop without `--stop-kind` and `--on-words` |
| No force-push; `rm -rf` only in temp folders | the guard hook denies the rest, with its reason |
| A branch switch never carries the operator's edits | `pr branch` refuses uncommitted tracked changes |
| A leased phase runs only in its checkout | in cloud mode, another checkout's write to it is refused |
| Workflow state stays valid | `check` exits 1 on an invalid record; `check --no-rebuild` only reads |
| This file fits one screen | `tests/text_budget.json`: at most 4,096 B |
| Real-browser checks run on `playwright-cli`, your own headless browser. Missing: run `npm install -g @playwright/cli@0.1.25` yourself. Run it plainly (no pipes or chains) outside repos: it writes `.playwright-cli/` there. A step only a person can do (a sign-in) is handed to the operator in an `--headed` window, then `state-save`d. Claude in Chrome only when the operator names it. | the guard hook allows `playwright-cli` and that exact install |

## Where things live

- Commands, IDs and statuses: `sikstack --help`; start with `next`.
- Claude Code's side (routes, the meter, the resume hook): `sikstack-adapter --help`.
- Only with `[writer]`: PR bodies, docs, Korean copy via `sikstack-adapter write --context`; not chat, commits or status.
- Skills: the plugin's `skills/`; a slice's playbook, if any: the `playbook=` path `route` prints. Agents: `agents/`, dispatched by prefixed names (`sikstack:slice-executor`).
- To make a phase, use `/sikstack:create-phase`; product visual design follows `design-cowork`; commits follow `commit` (`type(scope): summary`).
- An engine refusal or error ends with a `/sikstack:feedback` line: relay it once; send only on a yes.

## Compact Instructions

Keep: the operator's literal words, every open gate and typed stop, the mode word, each running executor's slice id, decisions not yet on disk. Drop: tool output and files already on disk. After compaction continue from the resume card's next action; never re-dispatch a running executor.
