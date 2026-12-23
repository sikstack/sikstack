---
name: review-phase
description: Review a completed phase against its objective and record a pass / changes_requested / blocked verdict.
allowed-tools: Bash(sikstack:*), Read, Edit, Write, Glob, Grep, Bash
user-invocable: false
disable-model-invocation: true
---

**One review per phase** (`REVIEW`): its slices together. You edit no product file: what needs a fix gets a fix slice you cut and hand back (`reference/rounds.md`).

**The boundary:** `phase scope <P>`'s files, the surfaces they feed, and the phase's claims (intent, decisions, results). Outside it is an **observation** (the fit lens aside: *Findings*). Every loose end: fix it now, drop it with a reason, or (the exception) an item on its agenda that says what would make it actionable.

**Read** `next`, `intent.md`, the notebook (`section`), `topics/walkthrough.md`, each `result.md`; on a gated phase (`acceptance.required: true`) `## Operator Runtime` and `## Regression Checklist` in `.sikstack/docs/current/`, with the parts each doc's head line names (`qa/*.md`, `operations/*.md`).

1. **The blind read** of product files, first, beside steps 2 and 3, unless the operator said skip: dispatch `subagent_type: sikstack:code-reader` by `sikstack-adapter route --code`, in the background, one per repo, with only the repo path, `base` and `head` (the range `phase scope` reads), the `pathspec=` verbatim and an absolute output path named by `head` (`<tmp>/code-read-<sha7>.md`, `-<repo>-<sha7>` per repo), `<tmp>` that reader's own output folder (`${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/scratch.md`, its last paragraph); never the plan, a result, the notebook or a phase id. On its return, `sikstack-adapter keep-read <file> <phase folder>` (`<file>`: that output path) copies the file and its probes into the phase and deletes `<tmp>`; exit 1: failed. Failed: once more, then `needs_operator`.
2. **The audit against the intent**, beside step 1, or alone when no code is read: dispatch `subagent_type: sikstack:slice-executor`, model and effort as step 1's, in the background, its prompt opening `Read <absolute path of reference/audit.md> alone, before any other command; never open the diff or the git history.`, then only what that page says it gives: never a plan, a result or what you think. Its regression lines are the in-boundary ones of `## Regression Checklist`; its output path is a step 1 name with `-audit` before `.md` (several repos: one the phase changed), in an output folder of its own; its pictures go in a scratch folder you leave standing (`close <P>` sweeps it). Then `keep-read`, and a failed one, as in step 1. After a fix, `reference/rounds.md` says what of steps 1 and 2 runs again.
3. **Validate:** re-run each slice's validation, the kept `run` of every ruling `fix` (step 10) and `check`; a claim no run could fail is a finding.
4. **Read the audit's `## Runs`:** a walkthrough line with no row there you run yourself, by that page's rules; never pass on a report alone. Its rows fill the body's Proof. Hand back only when both children have returned.
5. **Stop what the phase started**, never what the operator or another project runs.
6. **The notebook:** a `result.md` decision missing from `## Decisions` is a finding. Route every `## Operator Questions` entry (walkthrough or agenda); `(resolved → <ref>)` counts; never pass with one unrouted.
7. **Rule each finding** of the read and the audit by *Severity* below: re-run a `confirmed` one's kept probe, probe a `suspected` one; an upheld one with none gets one, written as the reader would, or no `run` and a `why` saying none can exist.
8. **The linked agenda:** items a run shows fixed go in `agenda_items`.
9. **Team rules** per changed repo (`pr check`, its rules files, `repo convention`): failures are findings.
10. **The record,** written by every review run at its tip: `topics/review-record.json`, by `${CLAUDE_PLUGIN_ROOT}/scripts/wf_record.py`'s docstring, until `check --no-rebuild --record <P>` holds (not yet when it cuts fix slices).

**Optional, where they fit:**
- run an unchanged case on the base and the head;
- read an external contract at its source (a run or the vendor's page);
- name the threat model of code that takes input.

## The PR step

Per `pr_branch=` line, write `topics/pr-body.md` (`-<repo>` per repo) from the walkthrough, by `${CLAUDE_PLUGIN_ROOT}/skills/pr/SKILL.md`'s *Write and check*; what it shows wrong is a finding. Reopened: `${CLAUDE_PLUGIN_ROOT}/skills/pr/reference/reopen.md`.

## Findings, verdict

**A finding is a problem class:** name the failed rule, test every case it governs; wording: every place on the phase's branches, by a named search. Your own take the reader's tags too: a test copying UI logic is one, and so is a shipped reason or number no run measured. A problem the base already had, or a version clash with it (`pr base-in` settles it), is an observation. **The fit lens:** at head, a second store for state an existing store holds, or a new path bypassing an existing one, is a finding even outside the phase; one against the phase's shared contract proposes a `DECOMP2` (`do-whole-phase`'s `reference/ground.md`).

**Severity** is the finder's tag, `blocker`, `major` or `minor`, as `${CLAUDE_PLUGIN_ROOT}/agents/code-reader.md` defines them; `reference/rounds.md` says what each leads to. Uphold a finding or reject it: `rejected` takes a run that shows it false, or a line of `intent.md` or a recorded decision that asks for that behaviour, and its `why` names which. Only you may change what a tag leads to, and the tag in the file stays:
- **Up:** a minor joins the round only on a run showing that the intent or a walkthrough line fails, or that data or someone's work is lost or exposed; rule it `fix` by its slice.
- **Down: never.** "Unlikely" and "a known limit" reject nothing.

**Sort** a blocker or major **by what fixing it needs**, not how bad it sounds:
- **One class, one fix:** the round, by `reference/rounds.md`.
- **A re-plan inside the intent** (the fix spans several slices, needs new work, or the approach is wrong for part of the phase): mark it `re-plan`.
- **The phase as drawn cannot meet its intent** (the intent misread, the approach wrong at the root, a fix that undoes most of the phase or cuts what `intent.md` asks): `blocked`, with the diagnosis and four ways out, one recommended: re-plan from this branch; restart from the base on a fresh branch, the old one kept; narrow the intent; drop the phase. Revert, delete or drop nothing.
- **Severe but the base's** (data lost or exposed on the base; one the phase made worse is the phase's): an observation that heads the report, in `agenda_items` marked `now`.
- **The review cannot run** (a broken environment, a sign-in): `needs_operator`.

`pass`: no blocker or major left, open minors or not; `changes_requested`: the fix slices you cut, or a `re-plan` finding; `blocked`: the diagnosis and the ways out.

**On a pass**, add headline checks to `## Regression Checklist` and any `## Operator Runtime` change; in a phase worktree (`execution.mode: "parallel"`) edit no doc: put that text in `result.md` under `## Gate sections (written at merge)`.

## Return

`review_verdict` (`blocked`: the diagnosis, the four ways out, the one recommended); `findings` (a severe base problem first, then blockers and majors, `re-plan` marked, then the open minors, each with its fix in one line); `walkthrough` (gated, else `none`): line results, routed questions; `audit`: its file, counts and pictures' folder; `agenda_items` (a severe base problem's marked `now`) or `none`; `pr_bodies` or `none — <n> product files, no branch recorded`; `code_read`: upheld / rejected counts, `n/a` or `skipped (operator: "<words>")`; `fixes`: the fix slice ids in order, or `none`.
