---
name: agenda
description: Handle the agendas and the product's users' feedback with the operator. Show them, propose a triage per agenda, per item and per piece of feedback with a reason each, and run only what the operator says.
allowed-tools: Bash(sikstack:*)
disable-model-invocation: true
---

# agenda

An **agenda** is one piece of work not being done now; it holds **items** (a note, task, issue, feedback, question or decision, each `open`, `done` or `dismissed`). An agenda takes many phases and never affects `next`. `sikstack --help` lists the `agenda-*` verbs; `agenda-show <A>` prints an agenda's fields and items.

**Only the operator starts this skill, and it only suggests.** Nothing changes on your own reading: each change runs on the operator's word.

## Show

`/agenda`: `sikstack agenda`, then `agenda-show <A>` for each agenda you propose something on. `/agenda show <A>`: that agenda alone, and stop.

## Triage

Propose one line per agenda that needs a move and per open item that needs one (open, propose, solve, drop, merge, split; per item done, dismiss, delete, reopen), each with a one-line reason and the `agenda-*` command it runs, then wait. Run only the lines the operator says yes to, as they amend them. Then `check` and commit by the `commit` skill (`chore(agenda): <what>`). Never push. Open agendas become phases by `/create-phase open agendas`.

## Feedback

`/agenda feedback`, or after the agendas in a bare `/agenda`: the product's users' feedback, brought onto the agendas. It needs a linked checkout; when `agenda-feedback list` answers that this one is not linked, say so, say that `/sikstack:link` (or `sikstack link <server>/projects/<project-id>`) links it, and stop.

The list reads the linked project's feedback and its **feedback sources'**: other projects of the same org whose feedback the org's owner lets this workspace read, added under Feedback sources on the linked project's settings page on sikstack (the owner's act on the web; no key adds one). A sikstack install's `/sikstack:feedback` reports land in the server's install-feedback project, so they reach a workspace once its owner adds that project as a source. When `next` prints `feedback_untriaged=<n>`, there are pieces waiting: offer `/agenda feedback`.

1. `sikstack agenda-feedback list`. Name the project with each suggestion when more than one was read.
2. Read each piece against the agendas (`agenda`, and `agenda-show <A>` for a likely home) and suggest one line per piece, each with a one-line reason: **file on `<A>`**, the agenda it is closely related to (items first); **propose a new agenda** only when none is; **dismiss** it (noise, a duplicate, already fixed); or **leave it** for later (it lists again next time).
3. Wait. These are suggestions: run only the lines the operator says yes to, as they amend them, and never file or dismiss a piece on your own reading. If `file` ends with a line saying to run it again, run that line as printed.

## Where new things land

A loose end is never parked: fix it now, drop it with a reason, or (the exception) an item on its agenda that says what would make it actionable. **Items first:** closely related to an existing agenda (a phase's linked agenda first) means an item on it (`agenda-item add`), never a new agenda and never a deferral; only something no agenda is closely related to opens a new one (`agenda-add`). A person's new agenda is Open at once; an agent's is **Proposed**, outside the open order, until the operator accepts or drops it. An agent marks an item done when a phase fixes it; the operator dismisses or deletes.
