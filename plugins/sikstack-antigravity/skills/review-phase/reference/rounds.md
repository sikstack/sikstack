# The round

Read by the review executor (`review-phase`) and the orchestrator (`do-whole-phase`'s `reference/review.md`). Every `git` command runs in the changed repo, never a multi-repo host's folder.

A phase gets **one blind read and one audit, one round of fixes, and one re-read of those fixes**. What changes after that is checked by its own run, never by another read or audit.

## What opens it

The review rules every finding of the read and the audit (`review-phase`, *Severity*). Then:

- **A blocker or a major, upheld,** or a minor the review raised, opens the round, unasked. The round takes all of them at once, one fix slice per problem class, a class of words only too.
- **Any other minor** gets no fix slice, in the round or beside it. It goes on the accept question with its fix in one line.
- **No blocker or major:** no round; the review passes.

## The fixes

**The review cuts them,** at its read's `head` `<h>`, with no product file changed. Per class: `sikstack slice new --phase <P> --slice <P>.F<n> --name "<class>" --kind fix --risk <risk> --cut-by <P>.REVIEW` (`high` for work the mid row did or a named trigger, else `low`); its `plan.md` opens with `## Promise` and the `run:` that fails at `<h>`, then the class's cases and the files it may touch; then `sikstack-adapter route <P>.F<n>`, pinned as its `## Dispatch` (`do-whole-phase`'s `reference/dispatch.md`, *Pin*). It returns `changes_requested` with `fixes`, their ids in order: nothing committed, nothing running, its record not holding yet.

**After the hand-back**, the orchestrator records `changes_requested` and runs each fix slice, in order, as any slice (`do-whole-phase`'s loop):

1. Before a `todo` one starts, `git status --porcelain -- <the files its plan names>` must print nothing: else the edit may be the operator's, STOP and ask.
2. On its return commit only its `files_changed`: `git add -- <the new ones>`, `git commit -- <its files>`, `sikstack slice finish <id>`. Every other dirty path stays as it is, staged or not, and your report names it; a tracked one makes `pr base-in` refuse: STOP and ask.
3. A failed return leaves its edits too, its `result.md` moved aside: `mv <its slice folder>/result.md <its slice folder>/result-failed-<n>.md` (`<n>` the next free).

**The re-read** is the `REVIEW` once more. Its reader reads only the fixes, `base` `<h>` and `head` the last fix commit (not a base-in merge); where `sikstack phase scope <P> --base <h> --head <head> [--repo <name>]` prints `diff=words`, the light check stands in for it: `pr check`, and your own read of each changed sentence. It reruns the kept `run` of what was fixed and the audit rows the fixes touch (a changed screen's picture too; a row that now fails joins the audit's kept file as its next `Cnn`), rules what is new, and writes the record at the tip. With no product file changed there is nothing to re-read: each fix's own run is the check.

**The full suite** is the orchestrator's, once, at the round's final tip: a test red there and green at `<h>` is a major found after the re-read.

**A lost review.** A review whose span is gone without a return is a failed return from the high row (`do-whole-phase`'s `reference/verdicts.md`): the orchestrator stops and tells the operator what it left (its `todo` fix slices, any uncommitted edit), and on their word cleans up and re-runs it.

## After the re-read

**A blocker or a major left or found now,** by whoever, in the fixes' lines or not, gets no patch. The slice it sits in shrinks or is planned again:

- **Shrink:** a fix slice, cut and run as above, whose `## Promise` is smaller, with a `shrink: <what it removes on purpose>` line and a `run:` that fails before it and passes after.
- **Re-plan** (`review-phase`, *Sort*): new work, so its `DECOMP2`'s slices get a review of their own: one read, one audit, one re-read.
- **The shrink would cut what `intent.md` asks:** set the `REVIEW` slice `pending --stop-kind decision --on-words "<what each answer does>"` naming that `intent.md` line, and STOP. What the operator chooses to leave is ruled with their words (`wf_record.py`'s docstring).

**The `REVIEW` with no reader** follows a shrink, the operator's "fix them", or their words on what to leave: it runs the fix's failing case and the audit rows the fix touches, hunts nothing new, and writes the record at the tip and the body's Proof.

## The accept question

It rides the accept stop the operator already gets: the gate's walkthrough on a required gate; on a waived one the report stop, always before `review --verdict pass`: `sikstack slice status <P>.REVIEW pending --stop-kind decision --on-words "fix them: one fix and its check, ask again; accept: the minors filed, the pass, close"` (with no minor open: `accept: the pass, close`). It lists each open minor with its fix in one line and asks: fix them now, or file them.

- **"Fix them":** `sikstack review <P> --verdict changes_requested --note "operator-reported: <what>"`, one fix slice for the minors they named, each then ruled `fix` by it, the orchestrator's (`slice new` with no `--cut-by`), run as *After the hand-back* says, the `REVIEW` with no reader, and the accept is asked again.
- **An accept with no word on them** files them together, as one agenda item; then the pass is recorded.
- **A blocker or a major they report** is fixed the same way, with the re-read if the phase has not spent it.
