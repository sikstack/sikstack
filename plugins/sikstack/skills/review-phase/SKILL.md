---
name: review-phase
description: Review a completed phase against its objective and record a pass / changes_requested / blocked verdict.
allowed-tools: Bash(sikstack:*), Read, Edit, Write, Glob, Grep, Bash
user-invocable: false
disable-model-invocation: true
---

**One review per phase** (`REVIEW`): its slices together; no code edits of your own: a round's code fix is a fix slice you dispatch, a wording fix is made in place (`reference/rounds.md`).

**The boundary:** `phase scope <P>`'s files, the surfaces they feed, and the phase's claims (intent, decisions, results). Outside it is an **observation** (the fit lens aside: *Findings*). Every loose end: fix it now, drop it with a reason, or (the exception) an item on its agenda that says what would make it actionable.

**Read** `next`, `intent.md`, the notebook (`section`), `topics/walkthrough.md`, each `result.md`; on a gated phase (`acceptance.required: true`) `## Operator Runtime` and `## Regression Checklist` in `.sikstack/docs/current/`, with the parts each doc's head line names (`qa/*.md`, `operations/*.md`).

1. **The blind read** of product files, first, beside step 2, unless the operator said skip: dispatch `subagent_type: sikstack:code-reader` by `sikstack-adapter route --code`, in the background, one per repo, with only the repo path, `base` and `head` (the range `phase scope` reads), the `pathspec=` verbatim and an absolute output path outside every `.sikstack/`, in a fresh `sikstack-read-XXXXXX` folder per reader (`do-whole-phase/reference/scratch.md`), named by `head` (`<tmp>/code-read-<sha7>.md`, `-<repo>-<sha7>` per repo); never the plan, a result, the notebook or a phase id. On its return, copy the file and its probes into the phase: `sikstack-adapter keep-read <file> <phase folder>` (`<file>`: that output path; exit 1: failed). A closing run or suggestion check reads only its own diff (`base`: the last read's `head`, `head` its last fix commit, not a base-in merge); `diff=words` there gets the light check (`pr check`, your read of each changed sentence). Failed: once more, then `needs_operator`.
2. **Validate:** re-run each slice's validation, every kept `run` (step 10) and `check`; a claim no run could fail is a finding.
3. **Run the walkthrough** line by line (`playwright-cli`, the repo's verification skill) with evidence. Never pass on reports alone. A branch engine uses a `sikstack mirror` copy.
4. **Fresh eyes** (gated): walk the changed surfaces as a newcomer; anything dead, confusing or annoying is a walkthrough line. Re-run in-boundary checklist lines.
5. **Stop what the phase started**, never what the operator or another project runs.
6. **The notebook:** a `result.md` decision missing from `## Decisions` is a finding. Route every `## Operator Questions` entry (walkthrough or agenda); `(resolved → <ref>)` counts; never pass with one unrouted.
7. **Rule each reader finding:** re-run a `confirmed` one's kept probe, probe a `suspected` one; an upheld one with none gets one, written as the reader would, or no `run` and a `why` saying none can exist; reject an `unneeded change` only when `intent.md` or a decision asks for it.
8. **The linked agenda:** items a run shows fixed go in `agenda_items`.
9. **Team rules** per changed repo (`pr check`, its rules files, `repo convention`): failures are findings.
10. **The record:** `topics/review-record.json`, `heads` at the tip and a ruling per finding (fields: `${CLAUDE_PLUGIN_ROOT}/scripts/wf_record.py`'s docstring), until `check --no-rebuild --record <P>` holds; `run`s and carried rulings as that docstring says.

**Suggestions, where they fit** (none required):
- walk the changed surfaces with `playwright-cli`;
- run an unchanged case on the base and the head;
- read an external contract at its source (a run or the vendor's page);
- name the threat model of code that takes input;
- fix a returning class by a smaller promise, never another guard.

## The PR step

Per `pr_branch=` line, write `topics/pr-body.md` (`-<repo>` per repo) from the walkthrough, by `${CLAUDE_PLUGIN_ROOT}/skills/pr/SKILL.md`'s *Write and check*; what it shows wrong is a finding. Reopened: `${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/reopen.md`.

## Findings, verdict

**A finding is a problem class:** name the failed rule, test every case it governs; wording: every place on the phase's branches, by a named search. **fix now** (*Must fix*: the intent fails, something broke, data lost or exposed, or the operator meets it; name its run), **note** (*Suggested*: taken by a Must fix's round, else asked; words-only: its text, checked by a named engine run), **drop** (one line why). A test copying UI logic is a finding; so is a shipped reason or number no run measured. A problem the base already had, or a version clash with it (`pr base-in` settles it), is an observation. **The fit lens:** at head, a second store for state an existing store holds, or a new path bypassing an existing one, is a finding even outside the phase; one against the phase's shared contract proposes a `DECOMP2` (`do-whole-phase`'s `reference/ground.md`).

**Sort by what fixing it needs**, not how bad it sounds:
- **A round can fix it** (one class: a fix slice or a wording fix in place): `reference/rounds.md`, unasked however severe; a severe one (data lost or exposed, the intent fails) heads *Must fix*.
- **A re-plan inside the intent** (the fix spans several slices, needs new work, or the approach is wrong for part of the phase): mark it `re-plan`; the verdict is `changes_requested`.
- **The phase as drawn cannot meet its intent** (the intent misread, the approach wrong at the root, a fix that undoes most of the phase or cuts what `intent.md` asks): `blocked`, with the diagnosis and four ways out, one recommended: re-plan from this branch; restart from the base on a fresh branch, the old one kept; narrow the intent; drop the phase. Revert, delete or drop nothing.
- **Severe but the base's** (data lost or exposed on the base; one the phase made worse is the phase's): an observation that heads the report, in `agenda_items` marked `now`.
- **The review cannot run** (a broken environment, a sign-in): `needs_operator`.

`pass`: no *Must fix* left; `changes_requested`: a `re-plan` finding, or a class whose fix slice did not finish (its cases the acceptance matrix); `blocked`: the diagnosis and the ways out. **The closing run** checks the round's fixes against their matrices, no new hunt; **the suggestion check** runs step 1 once on its slice.

**On a pass**, add headline checks to `## Regression Checklist` and any `## Operator Runtime` change; in a phase worktree (`execution.mode: "parallel"`) edit no doc: put that text in `result.md` under `## Gate sections (written at merge)`.

## Return

`review_verdict` (`blocked`: the diagnosis, the four ways out, the one recommended); `findings` (a severe base problem first, then *Must fix*, then *Suggested*; `re-plan` marked); `walkthrough` (gated, else `none`): line results, routed questions; `agenda_items` (a severe base problem's marked `now`) or `none`; `pr_bodies` or `none — <n> product files, no branch recorded`; `code_read`: upheld / rejected counts, `n/a` or `skipped (operator: "<words>")`; `fixed_in_review`: the fix slice ids in order, then the `fixed in place:` lines, or `none`.
