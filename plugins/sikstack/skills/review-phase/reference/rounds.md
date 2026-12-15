# Review rounds

Read by the review executor (`review-phase`) and the orchestrator (`do-whole-phase`'s `reference/review.md`). Rounds have no count.

## When a round runs

- **A Must fix runs its round unasked.** A review with at least one *Must fix* runs its fix round with no stop, and the round takes the review's suggestions too (a words-only one's text verbatim).
- **A suggestion-only review passes with no round.** Its suggestions go to the accept question.
- **A re-read reopens only what a fix broke.** A re-read of a fix opens another round only for a regression (a case that passed at the round's start and fails at the tip: its probe exits 0, then 1, one run on each) or a finding over the existing Must-fix bar (`review-phase`'s *Must fix*). The orchestrator, not the fixer, calls the bar from the reader's severity and the probe's exits at the round's start and the tip; exit 2 then 1 on a confirmed blocker or major counts as over it. Anything else the re-read finds in the fix's lines is listed in the accept question, never fixed unasked and never filed without words.

Until the accept, the review rules each open suggestion and leftover in lines the phase changed `decision` (on a waived gate its `check --record` holds only once the words are written).

## The accept question

It rides the accept stop the operator already gets: the gate's walkthrough on a required gate; on a waived gate the report stop, which comes before `review --verdict pass` when suggestions are open: `sikstack slice status <P>.REVIEW pending --stop-kind decision --on-words "fix them: one fix and its check, ask again; accept: the words onto each listed ruling, the pass, close"`. It lists each open suggestion and leftover (its ruling's `file` and `id`, where it has one) and asks: fix them now, or file them.

- **"Fix them"** runs one fix and its check, then the accept is asked again (a required gate: `review <P> --verdict changes_requested --note "operator-reported: <what>"` first). All words-only: no further `REVIEW` dispatch; apply each replacement text verbatim in a `fix` slice the orchestrator runs; once `phase scope` over it prints `diff=words` (else a round), run the light check (the text landed as given; no new hunt), set the record's `heads` to the tip, and ask again. Else one fix slice, then the `REVIEW` once more as the suggestion check.
- **An accept with no word on them files them,** each as an agenda item; then the pass is recorded. On a waived gate its literal words, even a bare "accept", go onto each ruling the question listed, as `outcome: agenda` with `words: operator: "<their words>"`; on a required gate those rulings stay `decision`, settled by the gate's words.

## Fixes inside the review

The review executor fixes a class itself when all three hold: its kept probe exits 1 before the fix and 0 after; the blind reader, not the fixer, reads the fix diff, once, under the re-read rule above; the fix is small: it touches only files the phase already changed, adds no file outside them and changes no shared contract. A finding against the shared contract, one needing a design choice, or a fix outside those files gets its own fix slice.

**The executor**, per repo, from the clean tree at the round's read head `<h>`: `git write-tree` first (`<t0>`). Per class, in order, each staged before the next is edited: `sikstack slice new --phase <P> --slice <P>.F<n> --name "<class>" --kind fix`; its `plan.md` (the class's cases) and `result.md`; the fix, the probe red then green, the fast checks only; `git add -- <its files>` (new files too), `git write-tree` (`<tk>`) and `git diff --binary --output=<its slice folder>/fix.patch <t(k-1)> <tk>` (`fix-<repo>.patch` per repo). Then one reader on `base` `<h>` and `head` `working-tree`, its file `code-read-fix-<P>.F<n>.md` (the first class's id; `code-read-<repo>-fix-<P>.F<n>.md` per repo; no sha, which R1 reads as the head), named in `code_reader.files` as `{path, repo}` (no `head` yet); return each upheld finding with the reader's severity and its probe's exits at `<h>` and on the tree. Then the full suite once. Return `fixed_in_review` (the fix slice ids, in order); the review's own `check --record` need not hold while they are `todo`.

**The orchestrator**, per repo: `git reset -q` (the index back to `HEAD`, the tree kept), then per fix slice in order `git apply --cached <its fix.patch>`, `git commit` (the `commit` skill's message, nothing else staged) and `sikstack slice finish <id>`. After the last, `git diff HEAD` prints nothing. Give that findings file's entry `head`: the last fix commit, and `heads` the tip; call the bar on its findings, then `check --no-rebuild --record <P>`.

## The full suite

A fix, in the review or in a fix slice, runs only its fast checks. The full suite runs once per round, at the round's final tip, after the reader returns.
