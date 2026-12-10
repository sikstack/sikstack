# Code read: platform fb5c5422..570d6096 (pathspec `.`)

Blind hostile read of the diff alone (11 files, +253/-56). Scratch: `<scratch>` = a scratchpad folder outside the repo,
holding `git archive 570d6096 plugins/sikstack` and a copy with base's `adapter.py` swapped in. No real `agy` ran; only
fake `agy` scripts on a stripped PATH. Every process a repro started was stopped (checked with `pgrep`: none left).

## What the change does

`sikstack-adapter write` now decides success first, from agy's last result line alone (exit 0, `SUCCESS`, no
`finished_reason`, no `denied_actions`, non-empty `response`). Only on failure does it look for agy's model-selection
error, now a narrower regex searched only in stderr, `result.error` and non-JSON stdout lines. agy now runs under
`Popen(start_new_session=True)`, and a backstop timeout of `timeout + min(60, timeout)` stops its whole process group
(SIGTERM, then SIGKILL). Each failure's `reason=` line now ends with the fallback instruction. The contract card,
template, explain/pr skill text and CHANGELOG limit the writer to PR bodies, docs and Korean copy, and only when a
`[writer]` table exists. New tests cover reply text that mentions models, model-selection errors and a hang that ends
the process group.

## Units

| Unit | State |
|---|---|
| `plugins/sikstack/adapters/claude_code/adapter.py`: `_WRITER_REFUSED_RE`, `WRITER_KILL_GRACE` | probed |
| adapter.py `_writer_agy_errors`, `_writer_error_text` | probed |
| adapter.py `_writer_stop_group` | probed |
| adapter.py `writer_run_agy` (Popen + new session, backstop, success-first decision, classification) | probed |
| adapter.py `cmd_write` (the `then` fallback suffix) | probed |
| `plugins/sikstack/tests/writer_test.py` | probed: ran at head, 28/28 PASS in about 12 s |
| `plugins/sikstack/tests/static_pins.py` | probed: ran at head, exit 0 |
| `plugins/sikstack/contract.md` (3,980 B) | read |
| `plugins/sikstack/skills/explain/SKILL.md`, `skills/explain/reference/writer.md`, `skills/pr/reference/body.md` | read |
| `plugins/sikstack/templates/config.toml`, `plugins/sikstack/CHANGELOG.md` | read |
| `plugins/sikstack/tests/smoke.sh` (Test 52 label), `tests/run_smoke.py` (weight 52: 2.0 -> 13.0) | read |
| `plugins/sikstack/tests/smoke.sh` Test 52's workspace half | not read: not run (needs the whole smoke harness). The diff only changes its label |

The version is fine. main is at 0.29.0, and base and head both carry 0.30.0 in `plugin.json`, so the PR bumps it.

## Findings

### Process lifecycle

### C01 · failure paths / removed behaviour · major · confirmed

**Problem.** The change starts agy with `start_new_session=True` (adapter.py:469-470), so agy leaves the caller's
process group and session. Its new cleanup (`_writer_stop_group`, adapter.py:405-444) runs only on two paths: the
adapter's own backstop `TimeoutExpired`, and a Python exception such as `KeyboardInterrupt` (adapter.py:475-481).
Python's default action for SIGTERM and SIGHUP is to die with no `finally` and no handler. A stop signal sent to the
caller's process group therefore no longer reaches agy at all.

**Effect.** Several things stop the caller by signalling its process group: a shell job being killed, a closed
terminal (SIGHUP) or a harness killing the group. With this change agy survives each of them and keeps running, and
spending model tokens, until its own `--print-timeout` (600 s by default). Its temp folder is never removed. Before the
change, agy shared the caller's group and died with it.

**Evidence.** adapter.py:469-470 (`start_new_session=True`) and adapter.py:473-481 (cleanup only on `TimeoutExpired` or
`BaseException` raised inside Python).

**Reproduction.** `<scratch>/cr/groupkill_repro.py`: a `bash -c "python3 adapter.py write ..."` caller as leader of its
own group, a fake agy that sleeps 200 s, then `killpg(caller, sig)` after 2 s, and a check whether agy is alive 3 s later:

```
head SIGTERM: caller rc=-15 agy pgid=66233 caller pgid=66232 agy alive after 3s=True  temp left=['sikstack-writer-exhtikxj']
head SIGHUP:  caller rc=-1  agy pgid=66288 caller pgid=66286 agy alive after 3s=True  temp left=['sikstack-writer-tuso954t']
head SIGINT:  caller rc=-2                                   agy alive after 3s=False temp left=[]
base SIGTERM: caller rc=-15 agy pgid=66532 caller pgid=66532 agy alive after 3s=False temp left=['sikstack-writer-uw69jl8_']
base SIGHUP:  caller rc=-1  agy pgid=66594 caller pgid=66594 agy alive after 3s=False temp left=['sikstack-writer-outz66hh']
base SIGINT:                                                 agy alive after 3s=False temp left=[]
```

**Cases.** SIGTERM or SIGHUP to the caller's group: a regression, because agy is orphaned. SIGINT: handled through
`KeyboardInterrupt`. A SIGKILL to the adapter alone orphans agy at base too. The temp folder left behind on
SIGTERM/SIGHUP is pre-existing at base, but at head the orphaned agy is still running inside it.

**Confidence.** High for the mechanism. Medium for how often a real caller sends a group signal (see C02).

### C02 · platform semantics · minor · suspected

**Problem.** The new backstop is `timeout + min(60, timeout)` (adapter.py:465): 660 s with the default `timeout`
of 600. This session's Bash tool documents a default timeout of 120 s and a foreground maximum of 600 s (read
2026-12-10 from the tool's own description in this Claude Code session). The documented callers run
`sikstack-adapter write` as a foreground shell command, and neither `skills/explain/reference/writer.md:11` nor
`skills/pr/reference/body.md:34` names a timeout for it.

**Effect.** Under the default config, the caller's tool timeout always fires before the new hang handler can. So the
adapter's group-stop is not the path that ends a hung agy in practice. The stop is external, and C01 shows that the
external stop now leaves agy running. A slow but healthy translation would also be cut at 120 s by a caller that kept
the tool's default.

**Evidence.** adapter.py:245 (`WRITER_TIMEOUT = 600`), adapter.py:465, writer.md:11, body.md:34.

**Reproduction.** Not run, because no real Claude Code Bash-tool timeout was available in a sandbox. Public bug reports
disagree on whether Claude Code signals only the shell or the whole group on a timeout (for example
https://claudeissues.com/issue/84647-bash-tool-timeout-does-not-kill-the-child-an-orphaned-grep-reached-20-gb-rss-and,
read 2026-12-10). Under either behaviour, agy is now outside the reach of a group kill.

**Confidence.** Medium.

### Failure classification

### C03 · failure paths · minor · confirmed

**Problem.** `_writer_agy_errors` (adapter.py:376-386) treats every stdout line that `json.loads` rejects as agy's own
error text. If agy dies mid-write (OOM, SIGKILL, crash), its last stream-json line can be cut off. That line holds reply
or step text, and the refusal regex then searches it. This breaks the CHANGELOG's and docstring's promise that a
failure is classified "never from the reply".

**Effect.** A crashed run whose partial reply mentions "invalid model selection" is reported as `model-refused`, with
the API-key hint. The truncated reply text also appears in the reason line. At base, the same run was `error`.

**Evidence.** adapter.py:378-384 and adapter.py:491-495.

**Reproduction.** `<scratch>/cr/cls.sh`, mode `truncated-reply`: a fake agy writes a cut
`{"type": "step_update", "text": "In agy, invalid model selection is rep` and exits 137.
- head: `reason=model-refused agy refused model gemini-4-hydrogen-high (exit 137): {"type": "step_update", "text": "In agy, invalid model selection is rep -- not retried on another model; agy serves such a model with GEMINI_API_KEY ...`
- base: `reason=error agy exit 137, no result line: {"type": "step_update", ...`

**Cases.** Only failed runs. A whole reply is not affected because success is decided first.

**Confidence.** High that the behaviour is reachable. How often agy is cut mid-line is unknown.

### C04 · failure paths · minor · confirmed

**Problem.** On a failed run, the refusal regex is searched across stderr before `result.error` is considered, and its
match wins (adapter.py:491-495). The change's own fixture `ok-stderr-model-note` (writer_test.py) assumes agy can print
a benign stderr note that contains "is not recognized as a known model". If such a note sits beside an unrelated
failure, the unrelated failure is misreported.

**Effect.** A failed run whose `result.error` says `upstream 503 unavailable`, but whose stderr carries that note, is
reported as `model-refused`. The reason line tells the operator to set up `GEMINI_API_KEY`/ADC, and the real 503 text
is never shown. The change fixed this class only for successful runs.

**Evidence.** adapter.py:491-495, compared with `_writer_error_text`, which prefers `result.error` (adapter.py:389-393)
but runs only after the refusal check.

**Reproduction.** `<scratch>/cr/cls.sh`, mode `503-with-note`:
- head: `reason=model-refused agy refused model gemini-4-hydrogen-high (exit 1): note: model gemini-4-x is not recognized as a known model alias; using the configured one -- not retried ... -- write the text yourself ...`
- base: the same misreport.

**Cases.** Not a regression from base, but the same problem class this change set out to fix.

**Confidence.** High for the code path. Whether real agy prints such a note is unknown; the change's own test assumes it can.

### C05 · external contract / removed behaviour · minor · suspected

**Problem.** The refusal patterns shrank from `not recognized as a known model|unknown model|model…not
(available|supported|found)`, searched over all of stdout and stderr, to `invalid model selection|not recognized as a
known model`, searched only in stderr, `result.error` and non-JSON stdout lines (adapter.py:252, 376-386). agy's
headless docs say an unknown `--model` "returns an error envelope on stdout" and exits 1, but they do not give the
wording (https://antigravity.google/docs/cli/headless.md, read 2026-12-10). Only the stderr wording was observed (the
2026-12-10 Neon run cited at adapter.py:249-251). The `envelope-invalid` fixture's `result.error: "invalid model
selection"` is an assumption.

**Effect.**
- An envelope worded otherwise (for example `unknown model: … not available`) becomes `error` instead of
  `model-refused`, and loses the "never retried / API key" hint.
- An error reported as a non-result JSON event on stdout is not searched, and its text is dropped from the reason line
  entirely: `agy exit 1, no result line` with no tail.

Both cases still fall back to Claude, so the cost is a less useful report, not wrong output.

**Evidence.** adapter.py:252, adapter.py:376-386, adapter.py:496-499.

**Reproduction.**
- `<scratch>/cr/bin2/agy` (result.error `unknown model: gemini-4-zz is not available for this account`, exit 1): head
  gives `reason=error agy exit 1: unknown model: …`; base gives `reason=model-refused …`.
- `cls.sh` mode `json-error-event` (`{"type":"error","message":"invalid model selection: …"}` on stdout, exit 1): head
  gives `reason=error agy exit 1, no result line -- write the text yourself …`, with agy's message gone; base gives
  `reason=model-refused … {"type": "error", "message": "invalid model selection: …"}`.

**Cases.** Confirmed against fakes. Whether real agy uses either shape is unverified.

**Confidence.** Medium.

### C06 · external contract · minor · suspected

**Problem.** The success decision trusts two result fields that agy's headless docs do not list: `denied_actions` and
`finished_reason`. It never looks at stderr on a run that looks successful (adapter.py:487-490). The docs list the
result fields as `status`, `response`, `error`, `conversation_id`, `duration_seconds`, `num_turns` and `usage`. They
also say "soft-denied approvals: the run continues, exits 0, and prints a notice to stderr"
(https://antigravity.google/docs/cli/headless.md, read 2026-12-10).

**Effect.** If real agy reports a plan-mode tool denial only as a stderr notice, the reply written after the denied call
(for example "I could not read the file, here is a guess") is printed as a whole reply with exit 0. It then becomes a
PR body or a translation. The `denied` reason never fires. The field reliance existed at base, but this change restates
it as the success rule (CHANGELOG 0.30.0, adapter.py:448-452).

**Evidence.** adapter.py:487-490, adapter.py:509-511.

**Reproduction.** `cls.sh` mode `soft-denied` (stderr notice, `SUCCESS`, exit 0, no `denied_actions`): head and base
both print the reply with rc 0. Real agy's denial shape was not observed.

**Confidence.** Low to medium. It depends on whether agy emits `denied_actions` at all.

### Tests

No test that cannot fail was found:
- The new (k) cases fail against base's regex. `mentions-not-supported` and `ok-stderr-model-note` would be classified
  `model-refused` at base.
- The (m) hang cases check pgid separation and that no group members are left.
- The static pins in `static_pins.py` are text pins and can fail.

No test covers an external stop of the caller (C01), a cut stdout line (C03), or a failed run with a stderr model note
(C04).

## Questions for the author

1. Was moving agy out of the caller's process group and session (`start_new_session=True`) meant to trade away the
   group kill that SIGTERM/SIGHUP to the caller used to deliver? Is anything expected to install a SIGTERM/SIGHUP handler?
2. In a Claude Code Bash call, which stop is expected to end a hung agy, given the 660 s default backstop and the
   tool's 120 s default and 600 s maximum?
3. What does real agy print for an unknown model in stream-json mode: `result.error`, a separate JSON event or only
   stderr? Was `envelope-invalid`'s `"invalid model selection"` in `result.error` observed, or assumed?
4. Does real agy emit `denied_actions` and `finished_reason` on its result line? Neither is in the headless docs, which
   describe soft denials as a stderr notice with exit 0.
5. On a failed run, should `result.error` outrank a stderr line that matches the refusal regex?
