# Code read: platform 370ba1b9..edc6b20d (pathspec `.`)

Read cold on 2026-12-10, from the diff, the repo's files at head (exported with `git archive` to `<scratch>/head`, base to `<scratch>/base`) and Claude Code's public docs. Every run used a fake `agy` on PATH under `<scratch>/probe/`, never a real model call; no process was left running (`pgrep -fl probe/bin/agy`: none).

## What the change does

`sikstack-adapter write` gets a shorter default agy timeout (480 s, plus a 60 s backstop grace, so 540 s), a SIGINT/SIGTERM/SIGHUP handler over the whole command that turns a stop into one `reason=error` line (signals held off while cleaning up and printing), stderr's last line in every failure's reason line, and each context file fenced under its base name instead of its path. The callers' docs (PR body, explain translation, `write --help`, config template, CHANGELOG) now tell the caller to run the writer in a Bash call with `timeout: 600000`; the review docs now run the code reader once more on each closing run's fix diff and take *Suggested* findings unasked into fix slices, including one fix slice after a pass and before the gate.

## Units

| Unit | Status |
|---|---|
| `plugins/sikstack/adapters/claude_code/adapter.py`: `WRITER_TIMEOUT`/`WRITER_GRACE`/`WRITER_STOP_SIGNALS`, `WRITE_HELP`, `writer_fail_reason`, `_writer_fenced`, `writer_message`, `writer_run_agy` finally, `_writer_stopped`, `_writer_hold_signals`, `cmd_write`/`_writer_main` | probed (head `writer_test.py` run: all PASS; own probes below) |
| `plugins/sikstack/tests/writer_test.py` | probed (run on the head export, exit 0) |
| `plugins/sikstack/tests/static_pins.py`, `tests/text_budget.json` | probed (static_pins exit 0; text_budget `problems=0`) |
| `plugins/sikstack/skills/pr/reference/body.md`, `skills/explain/reference/writer.md` | read; their caller's platform semantics probed (C01) |
| `plugins/sikstack/skills/review-phase/SKILL.md`, `skills/do-whole-phase/reference/review.md` | read |
| `plugins/sikstack/templates/config.toml`, `plugins/sikstack/CHANGELOG.md` | read |
| `plugins/sikstack/contract.md` (not in the diff, a caller of the writer) | read |

## Findings

### Platform semantics

### C01 · platform semantics · major · confirmed

**Problem.** The change's fix for "the Bash tool moves a long writer call to the background with its output file still empty" is to run every documented call with `timeout: 600000`. That keeps the call in the foreground only in the main conversation. The PR body, the writer's first-named caller, is written by the review executor, a subagent the orchestrator always dispatches in the background. Claude Code moves a background subagent's foreground command to the background after 180 s whatever its `timeout`.

**Effect.** Any writer call from a background executor that takes over 3 minutes is backgrounded at 180 s with nothing read yet. That is the failure this round set out to remove, and the change says calls "can take minutes" (default `--print-timeout` 480 s). `body.md` says only "use its stdout", so the executor either falls back to its own draft while agy keeps running and spending, or ends its run with agy's output never read. The docs say a command a background subagent started keeps running after its final response.

**Evidence.**
- `plugins/sikstack/skills/pr/reference/body.md:34` ("in a Bash call with `timeout: 600000` (it can take minutes) and use its stdout").
- `plugins/sikstack/skills/review-phase/SKILL.md:35`: the review executor writes the PR bodies.
- `plugins/sikstack/skills/do-whole-phase/playbooks/review.md:5`: its carve-out writes `topics/pr-body*.md`.
- `plugins/sikstack/skills/do-whole-phase/reference/dispatch.md:5`: "Dispatch with the Agent tool, in the background (never pass `run_in_background: false`)".
- `plugins/sikstack/adapters/claude_code/adapter.py:246-250` and `WRITE_HELP` `:268-280`, the premise.
- Claude Code tools reference, https://code.claude.com/docs/en/tools-reference ("Foreground commands that move to the background", read 2026-12-10): "In an interactive session, a background subagent's command can move after 3 minutes, before its timeout. The result then includes `Command was moved to the background (ID: <id>) after running for 180s`". The same page also says a command a background subagent started "keeps running after a final response".

**Reproduction.** This reader is a background-dispatched subagent. A Bash call `python3 -c "import time; time.sleep(200); print(...)"` with `timeout: 600000` returned after 180 s: "Command was moved to the background (ID: b642nz172) after running for 180s ... No output had been read from it when it was moved." It completed later as a background task.

**Cases.**
- Fails: review executor (background subagent), writer call longer than 180 s, any `timeout`.
- Passes: main-conversation caller with `timeout: 600000` and a call up to about 600 s; any caller whose call ends under 120 s.
- Not covered by the head tests: `writer_test.py` checks only the constants (`480 + 60 <= 540`) and the help text, which cannot see the caller's context.

**Confidence.** High for the platform behaviour (reproduced here). Medium on how often the review executor's call passes 180 s, which no run here could measure with a real agy.

### External contracts

### C02 · external contract · minor · confirmed

**Problem.** The CHANGELOG says "every documented call runs it in a Bash call with `timeout: 600000`". The contract, the only document that reaches every executor through the SubagentStart hook, still documents the call bare. Its third caller, "Korean copy" (web text), gets no timeout from any skill; only `write --help` names it.

**Effect.** An executor polishing Korean web copy from the contract line runs the writer at the Bash tool's 120 s default. The call is moved to the background with nothing read, which is the failure this round fixes for the other two callers. The static pin guards only `body.md` and `explain/reference/writer.md`, so nothing flags the third.

**Evidence.**
- `plugins/sikstack/contract.md:43` ("Only with `[writer]`: PR bodies, docs, Korean copy via `sikstack-adapter write --context`").
- `plugins/sikstack/CHANGELOG.md:18-20`.
- `plugins/sikstack/tests/static_pins.py:171-172`: the pin loop covers two files.

**Reproduction.** `git grep -n "adapter write" edc6b20d -- plugins/sikstack` lists three documented callers (the contract, `pr/reference/body.md`, `explain/reference/writer.md`). Only the last two carry `timeout: 600000`. Static pins pass on the head export.

**Cases.** Fails: Korean web copy via the contract line. Passes: PR body and explain translation (main thread).

**Confidence.** High that the text is missing. Medium that an executor would skip `--help`.

### Signal handling

### C03 · removed behaviour · minor · confirmed

**Problem.** `cmd_write` now installs its own SIGINT handler unconditionally. A process started with SIGINT ignored no longer keeps that ignore. Shells set SIGINT to ignored for `cmd &` without job control (a non-interactive script), and Python keeps an inherited SIG_IGN for SIGINT. agy, started while the Python handler is installed, now also gets the default SIGINT action instead of the inherited ignore. SIGHUP was already overridden at base during the agy run (`nohup` gave no protection then either), but now it is overridden for the whole command.

**Effect.** A writer run that a script deliberately started immune to SIGINT (a `&` job, or a parent that ignores SIGINT) is killed by a terminal ^C. It prints `reason=error stopped by SIGINT` and the reply is lost. At base it ran to completion.

**Evidence.** `plugins/sikstack/adapters/claude_code/adapter.py:253` and `:536` (`signal.signal(sig, _writer_stopped)` for every signal in `WRITER_STOP_SIGNALS`, with no check of the inherited handler).

**Reproduction.** `<scratch>/probe/sigign.py` starts `write` with `preexec_fn` setting SIGINT to SIG_IGN, a fake agy that hangs 40 s and `timeout = 30`, then sends SIGINT after 2.5 s:
- base: "caller still running 5 s after SIGINT (the inherited ignore held)"
- head: "caller exited within 5 s of SIGINT, rc=1, stderr='reason=error stopped by SIGINT; ...'"

No fake agy was left (`pgrep`).

**Cases.**
- Changed: SIGINT inherited as ignored.
- Unchanged from base in kind: SIGHUP under `nohup`, now for a longer span.
- Passes: a plain foreground run, where the new single `reason=` line is an improvement (the head test's four signal cases all PASS).

**Confidence.** High that it is reproduced. Low that it occurs, since the documented callers run in the foreground.

### Context message

### C04 · failure path · minor · confirmed

**Problem.** Context files are now named by their base name only, so two context files with the same base name arrive under identical `### <name>` headings. The writer cannot tell which background belongs to which source. Intent files, `README.md` and `walkthrough.md` share names across phases, repos and folders: on a multi-repo host the PR step works per repo.

**Effect.** For example, two `intent.md` files describing different audiences reach the model as two indistinguishable sections. The model may mix them into a text written for the wrong reader. Nothing warns the caller.

**Evidence.** `plugins/sikstack/adapters/claude_code/adapter.py:458` (`Path(name).name`).

**Reproduction.** `<scratch>/probe/dup.sh head` passes `--context-file ctx/a/intent.md --context-file ctx/b/intent.md`. The fake agy's recorded stdin shows `### intent.md` twice, with "Audience: operators of service A" and "Audience: users of library B" under them and nothing else telling them apart.

**Cases.** Fails: two or more context files with one base name. Passes: distinct base names, and `--context` notes (all `### Note`, which base already had).

**Confidence.** High that it is reproduced. Medium on harm.

### Review process (docs)

### C05 · removed behaviour · major · suspected

**Problem.** *Suggested* findings are now "taken unasked: in this round's fix slices, or on a pass in one fix slice before the gate". Neither review document says that this after-pass fix slice gets a closing run or a code read. The pass was judged on, and the PR bodies were written from, "the walkthrough as it ran and the final diff" before that slice existed. The review skill still says "`pass` when no `fix now` finding is left" and "Each checker runs once", and its own code-reader step now covers only "that round's fix diff" on a closing run.

**Effect.** Product code can reach the operator's gate and the draft PR without being reviewed:
- no validation re-run, no walkthrough line and no code reader saw it;
- the PR body and `size=` describe a diff that is no longer final;
- the gate's walkthrough evidence predates it.

Any defect the after-pass slice brings in is found by the operator at the gate, if at all.

**Evidence.**
- `plugins/sikstack/skills/do-whole-phase/reference/review.md:14` ("or on a pass in one fix slice before the gate; the pass report lists them").
- `plugins/sikstack/skills/review-phase/SKILL.md:41` (note "taken unasked in a fix slice, listed at the pass").
- `:43` (`pass` when no `fix now` is left).
- `:45` (the closing run follows "a fix round" only).
- `:35` (the PR body is written from "the final diff" at the review).
- `plugins/sikstack/CHANGELOG.md:50-51`.

**Reproduction.** Not run: it needs a whole phase run through the engine and an orchestrator session, which this read cannot drive blind. The quoted lines are the only text on the after-pass slice, and none names a check after it.

**Cases.**
- Unclear: a pass that has *Suggested* findings, gated or waived.
- Covered: a `changes_requested` round whose fix slices carry suggestions; its closing run and the round's code read see them.

**Confidence.** Medium. The orchestrator may in practice re-run the review, but nothing written says to.

## Questions for the author

1. Does the review executor (a background subagent) ever run the writer for PR bodies in practice, and how should it collect a call Claude Code moves to the background after 180 s?
2. After the after-pass *Suggested* fix slice, what checks its diff before the gate, and who rewrites the PR body?
3. Should the contract's writer line carry the Bash `timeout: 600000`, or is `write --help` meant to be read before every call?
4. Should `write` keep an inherited SIG_IGN for SIGINT/SIGHUP (the `nohup` and `&` conventions)?
5. Should context files sharing a base name be told apart, for example by a parent folder name, still never a full path?
