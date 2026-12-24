# The round

Every `git` command runs in the changed repo, never a multi-repo host's folder.

A phase gets **one blind read, one audit and one cross-review, one round of fixes, and one re-read of those fixes** (the read and the cross-review one run per changed repo; the re-read takes no cross-review). What changes after that is checked by its own run, never by another read or audit.

**A second cross-review**, the last, only for a phase whose review plan says it touches live money or production data: once a review run has nothing left to fix, by `review-phase` step 3 at that tip, unless the first one read that tip, and before the record is written. A blocker or a major there is one found after the re-read (below).

## What opens it

The review rules every finding of the read, the audit and the cross-review (`review-phase`, *Severity*). Then:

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
- **Re-plan** (`review-phase`, *Sort*): new work, so its `DECOMP2`'s slices get a review of their own: one read, one audit, one re-read, and a cross-review if the phase's reviews have had fewer than two.
- **The shrink would cut what `intent.md` asks:** set the `REVIEW` slice `pending --stop-kind decision --on-words "<what each answer does>"` naming that `intent.md` line, and STOP. What the operator chooses to leave is ruled with their words (`wf_record.py`'s docstring).

**The `REVIEW` with no reader** follows a shrink, the operator's "fix them", or their words on what to leave: it runs the fix's failing case and the audit rows the fix touches, hunts nothing new, and writes the record at the tip and the body's Proof.

## The accept question

With no gate declared nothing is asked: the report lists the minors, filed. Else it rides the accept stop: the gate's walkthrough on a required gate; on a waived one the report stop, always before `review --verdict pass`: `sikstack slice status <P>.REVIEW pending --stop-kind decision --on-words "fix them: each fix and its check, then ask again; fix some, then accept: the same, then your words are the accept, unless a fix fails or a blocker or major turns up; drop some: neither fixed nor filed; accept: the other minors filed, the pass, close"` (with no minor open: `accept: the pass, close`). It numbers the open minors, each with its fix in one line, and asks: fix, drop or file each, and accept or not. One answer may mix them; one that does not clearly accept is not an accept.

- **"Fix them":** `sikstack review <P> --verdict changes_requested --note "operator-reported: <what>"`, one fix slice for the minors they named, each then ruled `fix` by it, the orchestrator's (`slice new` with no `--cut-by`), run as *After the hand-back* says, the `REVIEW` with no reader, and the accept is asked again.
- **"Fix 1 and 3, then accept":** the same, the note's `<what>` their literal words, whole; but once every named fix is done and checked, the record holds at the new tip and, with a PR open, the update step (`pr`'s `reference/reopen.md`) has run, those words are the accept, with no second question and never edited. On a required gate, in one step: `sikstack gate <P> open --walkthrough "<what was fixed, as checked>"`, `sikstack gate <P> clear --words "<their literal words>"`; on a waived one `sikstack review <P> --verdict pass --note "operator: <their literal words>"`. No gate is cleared and no pass recorded before that; then `close <P>`, as on any accept.
- **What ends it** before it is recorded: a blocker or a major found (a red full suite too), or a named fix that fails or cannot be made as named (`sikstack slice status <id> dropped --note "<why>"`). Say what ended it and ask for the accept again. A new minor does not end it: it is filed with the ones they did not name, and the report names it.
- **"Drop 2, accept":** a minor they drop is neither fixed nor filed; their words say so. A blocker or a major cannot be dropped: offer its fix, or, on a waived gate, the agenda with their words (`wf_record.py`'s docstring).
- **An accept** files the minors it does not name together, as one agenda item; then the pass is recorded, on a waived gate with their words in its `--note`, as above.
- **A blocker or a major they report** is fixed the same way, with the re-read if the phase has not spent it.
