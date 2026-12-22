---
name: agenda
description: Handle the agendas and the product's users' feedback with the operator. Show them, propose a triage per agenda, per item and per piece of feedback with a reason each, and run only what the operator says.
allowed-tools: Bash(sikstack:*)
disable-model-invocation: true
---

# agenda

An **agenda** is one piece of work not being done now; it holds **items** (a note, task, issue, feedback, question or decision, each `open`, `done` or `dismissed`). An agenda takes many phases and never affects `next`. `sikstack --help` lists the `agenda-*` verbs.

**Only the operator starts this skill, and it only suggests.** Each change runs on the operator's word: run only the lines they say yes to, as they amend them, never on your own reading.

## Show

`/agenda`: `sikstack agenda`, then `agenda-show <A>` (its fields and items) for each agenda you propose something on. `/agenda show <A>`: that agenda alone, and stop.

## Triage

Propose one line per agenda that needs a move and per open item that needs one (open, propose, solve, drop, merge, split; per item done, dismiss, delete, reopen), each with a one-line reason and the `agenda-*` command it runs, then wait. After the yes'd lines ran, `check` and commit by the `commit` skill (`chore(agenda): <what>`). Open agendas become phases by `/create-phase open agendas`.

## Feedback

`/agenda feedback`, or after the agendas in a bare `/agenda`: the product's users' feedback, brought onto the agendas. `next` printing `feedback_untriaged=<n>` means pieces wait: offer it. It needs a linked checkout: when `agenda-feedback list` answers that this one is not, say so, say that `/sikstack:link` links it, and stop.

The list reads the linked project's feedback and its **feedback sources'**: other projects of the same org (the install-feedback project, where `/sikstack:feedback` reports land, among them), which the org's owner adds under Feedback sources on the linked project's settings page.

1. `sikstack agenda-feedback list`. Name the project with each suggestion when more than one was read.
2. Read each piece against the agendas (`agenda`, and `agenda-show <A>` for a likely home) and suggest one line per piece, each with a one-line reason: **file on `<A>`**, the agenda it is closely related to; **propose a new agenda** only when none is; **dismiss** it (noise, a duplicate, already fixed); or **leave it** for later (it lists again next time).
3. Wait. If `file` ends with a line saying to run it again, run that line as printed.

## Where new things land

**Items first:** closely related to an existing agenda (a phase's linked agenda first) means an item on it (`agenda-item add`), never a new agenda and never a deferral; only something no agenda is closely related to opens a new one (`agenda-add`). A person's new agenda is Open at once; an agent's is **Proposed**, outside the open order, until the operator accepts or drops it. An agent marks an item done when a phase fixes it; the operator dismisses or deletes.
