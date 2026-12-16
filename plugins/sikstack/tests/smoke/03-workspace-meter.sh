# tests/smoke/03-workspace-meter.sh: the meter, the resume card, the typed stop, every --help (on Test 5's workspace). Test 5b.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 5b: on Test 5's workspace: the meter, the resume card, the typed stop and every --help hold =="
# v61 transcript meter (P37.S2), the adapter's `meter` since the thin engine: it meters the main thread and the
# spans from Claude Code's transcripts -- one request per message id with its largest output, spans attributed by
# their `slice:` line, list-priced (an unknown model never guessed), a span ending on a usage limit is `limit` --
# and reads each slice's verdict from its result.md (the status: line) or slice.json. record-dispatch is retired.
rd() { ( cd "$F" && CLAUDE_CONFIG_DIR="$F/.no-claude-config" python3 "$(wf_entry "$1")" "$@" 2>&1 ); }
( cd "$F" && python3 "$ADP" record-dispatch P1.DECOMP --verdict done >/dev/null 2>&1 ); rc1=$?
( cd "$F" && python3 "$ENG" record-dispatch P1.DECOMP --verdict done >/dev/null 2>&1 ); rc2=$?
[ "$rc1" -eq 2 ] && [ "$rc2" -eq 2 ] && ok "record-dispatch is retired: the adapter and the engine both exit 2" || bad "record-dispatch still runs (adapter rc=$rc1, engine rc=$rc2)"
printf -- '- status: escalate\n- summary: probe\n' > "$F/works/phases/active/P1/slices/P1.DECOMP/result.md"
ds_out=$(rd meter --phase P1); ds_rc=$?; ds_one=$(rd meter --slice P1.DECOMP)
rm -f "$F/works/phases/active/P1/slices/P1.DECOMP/result.md"
[ "$ds_rc" -eq 0 ] && printf '%s\n' "$ds_out" | grep -q '^transcripts=none found under ' && printf '%s\n' "$ds_out" | grep -qE '^decomposition +1 +0 +1 +0 +0 +0$' \
  && printf '%s\n' "$ds_one" | grep -qx 'slice=P1.DECOMP kind=decomposition verdict=escalate source=result.md' \
  && ok "meter with no transcripts: one line, then each slice's verdict read from its result.md status: line" || bad "meter without transcripts wrong (rc=$ds_rc): $ds_out / $ds_one"
rd meter --phase P7 >/dev/null; rc1=$?
[ "$rc1" -eq 1 ] && ok "meter --phase: an unknown phase exits 1" || bad "meter --phase P7 rc=$rc1"
newtmp MT
cp -R "$F/.." "$MT/host" && ln -s host/.sikstack "$MT/ws"
( cd "$MT/ws" && python3 "$ENG" slice new --phase P1 --slice P1.S7 --name "meter probe" --kind implementation --risk low >/dev/null 2>&1 )
python3 - "$MT" <<'PY'
import json, os, sys
mt = sys.argv[1]
ev = os.path.join(mt, "ws", "works", "events.jsonl")
with open(ev, "a") as f:
    for ts, old, new in (("2026-01-01T10:00:00+00:00", "todo", "in_progress"), ("2026-01-01T11:00:00+00:00", "in_progress", "done")):
        f.write(json.dumps({"ts": ts, "type": "slice_status_changed", "slice": "P1.S7", "old_status": old, "new_status": new}) + "\n")
proj = os.path.join(mt, "projects", "-fixture")
sub = os.path.join(proj, "sess1", "subagents")
os.makedirs(sub)
def asst(ts, mid, model, out, cr=0, w1h=0, w5=0, inp=0, content=None, stop="end_turn"):
    return {"type": "assistant", "timestamp": ts, "message": {"id": mid, "model": model, "content": content or [], "stop_reason": stop,
            "usage": {"input_tokens": inp, "cache_read_input_tokens": cr, "cache_creation_input_tokens": w1h + w5,
                      "cache_creation": {"ephemeral_1h_input_tokens": w1h, "ephemeral_5m_input_tokens": w5}, "output_tokens": out}}}
def user(ts, text):
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": text}}
def write(path, rows):
    with open(path, "w") as f:
        f.write("".join(json.dumps(r) + "\n" for r in rows))
write(os.path.join(proj, "sess1.jsonl"), [
    user("2026-01-01T10:29:00.000Z", "go"),
    asst("2026-01-01T10:30:00.000Z", "m1", "claude-opus-5-5", 5, cr=1000000, w1h=100000, inp=10),
    asst("2026-01-01T10:30:01.000Z", "m1", "claude-opus-5-5", 500, cr=1000000, w1h=100000, inp=10),
    asst("2026-01-01T10:31:00.000Z", "m2", "claude-opus-5-5", 100, inp=1000)])
write(os.path.join(sub, "agent-aaa.jsonl"), [
    user("2026-01-01T10:35:00.000Z", "slice: P1.S7\nfolder: works/phases/active/P1/slices/P1.S7"),
    asst("2026-01-01T10:40:00.000Z", "s1", "claude-opus-5-5", 50, inp=2000, content=[{"type": "text", "text": "Done.\n- status: done"}]),
    asst("2026-01-01T10:41:00.000Z", "s3", "claude-opus-5-5", 3, inp=500, stop=None)])  # a stream-start entry: no final usage ever follows
json.dump({"agentType": "slice-executor-high", "model": "opus", "effort": "high", "finished": True}, open(os.path.join(sub, "agent-aaa.meta.json"), "w"))
write(os.path.join(sub, "agent-bbb.jsonl"), [
    user("2026-01-01T10:41:00.000Z", "round: 01-x/01-x\nslice: P1.S7"),
    asst("2026-01-01T10:42:00.000Z", "s2", "claude-mystery-1", 10, inp=100),
    {"type": "assistant", "timestamp": "2026-01-01T10:43:00.000Z", "error": "rate_limit", "isApiErrorMessage": True,
     "message": {"id": "syn1", "model": "<synthetic>", "content": [{"type": "text", "text": "You've hit your session limit · resets 3:10am (Asia/Seoul)"}],
                 "usage": {"input_tokens": 0, "output_tokens": 0}}}])
json.dump({"agentType": "design-drafter", "model": "opus", "effort": "xhigh", "finished": True}, open(os.path.join(sub, "agent-bbb.meta.json"), "w"))
open(os.path.join(mt, "ws", "works", "phases", "active", "P1", "slices", "P1.S7", "result.md"), "w").write("# P1.S7\n\n- status: done\n- summary: probe\n")
PY
mt_json=$( cd "$MT/ws" && python3 "$ADP" meter --phase P1 --json --transcripts "$MT/projects/-fixture" 2>&1 )
printf '%s\n' "$mt_json" | python3 -c '
import json, sys
d = json.load(sys.stdin)["metered"]["slices"]["P1.S7"]
m = d["main"]
assert m["requests"] == 2 and m["output"] == 600, m
spans = {s["agent"]: s for s in d["spans"]}
assert spans["slice-executor-high"]["slice"] == "P1.S7" and spans["slice-executor-high"]["attributed_by"] == "slice-line", spans
assert spans["slice-executor-high"]["outcome"] == "done", spans
assert spans["design-drafter"]["outcome"] == "limit" and spans["design-drafter"]["reset"] == "3:10am (Asia/Seoul)", spans
assert spans["design-drafter"]["usage"]["requests"] == 1 and spans["design-drafter"]["usage"]["unpriced"] == 1, spans
u = spans["slice-executor-high"]["usage"]
assert u["requests"] == 2 and u["no_final"] == 1 and u["output_floor"] is True and spans["design-drafter"]["usage"]["output_floor"] is False, u
assert m["output_floor"] is False, m
' && printf '%s\n' "$mt_json" | python3 -c '
import json, sys
v = json.load(sys.stdin)["verdicts"]
assert v["slices"]["P1.S7"] == {"kind": "implementation", "verdict": "done", "source": "result.md"}, v["slices"]
assert v["by_kind"]["implementation"]["done"] >= 1, v["by_kind"]
' && ok "the meter: two main-thread ids from three entries keep the largest output, spans attributed by their slice: line, a span ending on a usage limit is limit with its reset; a finished slice's result.md reads done" || bad "the transcript meter miscounted: $mt_json"
mt_out=$( cd "$MT/ws" && python3 "$ADP" meter --phase P1 --transcripts "$MT/projects/-fixture" 2>&1 )
printf '%s\n' "$mt_out" | grep -qE '^main +- +2 +1\.10M +600 +1\.02 ' && printf '%s\n' "$mt_out" | grep -qE '^design-drafter +1 +1 +100 +10 +\? ' \
  && ok "meter prices the main thread at list price (\$1.02) and leaves an unknown model unpriced (?)" || bad "meter pricing wrong: $mt_out"
printf '%s\n' "$mt_out" | grep -qE '^note=output_floor spans=1/3 \(33%\) main=0/2 ' && printf '%s\n' "$mt_out" | grep -qE '^slice-executor-high +1 +2 +[^ ]+ +≥53 +≥[0-9.]+ ' \
  && ! printf '%s\n' "$mt_out" | grep -E '^(main|design-drafter) ' | grep -q '≥' \
  && ok "meter flags a span request that never logged a final usage: the note= count and the ≥ floor on that group only" || bad "meter floor note/mark wrong: $mt_out"
# v66: a DECOMP estimates time, not session-$; the meter's [means] header says so where the estimate is made.
grep -q 'a DECOMP estimates time from these' "$PLUGIN/adapters/claude_code/adapter_meter_report.py" \
  && ok "the meter's [means] header says a DECOMP estimates time from these" || bad "the [means] header no longer says a DECOMP estimates time"
# v66: one slice-executor runs every slice row, so the meter reads its route from the kind and the model
# (research by kind, haiku as cheap, the high row's family as high, else mid); an old slice-executor-high
# span keeps its reading. v80: on the defaults high and mid are both opus, so the span's effort tells them apart.
rm -f "$MT/ws/config.toml"
python3 - "$MT" <<'PY'
import json, os, sys
proj = os.path.join(sys.argv[1], "projects", "-fixture2")
sub = os.path.join(proj, "sess2", "subagents")
os.makedirs(sub)
def row(ts, kind, payload):
    return json.dumps({"type": kind, "timestamp": ts, "message": payload}) + "\n"
open(os.path.join(proj, "sess2.jsonl"), "w").write(row("2026-01-01T10:29:00.000Z", "user", {"role": "user", "content": "go"}))
for n, (agent, model, sid, effort) in enumerate((("slice-executor", "claude-opus-5-5", "P1.S7", "high"), ("slice-executor", "claude-opus-5-5", "P1.S7", "medium"),
                                                 ("slice-executor", "claude-haiku-5-5", "P1.S7", None), ("slice-executor", "claude-opus-5-5", "P1.S2", None),
                                                 ("slice-executor-high", "claude-opus-5-5", "P1.S7", None), ("slice-executor", "claude-sonnet-5-5", "P1.S7", None))):
    ts = f"2026-01-01T10:3{n}:00.000Z"
    with open(os.path.join(sub, f"agent-x{n}.jsonl"), "w") as f:
        f.write(row(ts, "user", {"role": "user", "content": f"slice: {sid}"}))
        f.write(row(ts, "assistant", {"id": f"x{n}", "model": model, "content": [{"type": "text", "text": "- status: done"}], "stop_reason": "end_turn",
                                      "usage": {"input_tokens": 10, "output_tokens": 5}}))
    json.dump({"agentType": agent, "finished": True, **({"effort": effort} if effort else {})}, open(os.path.join(sub, f"agent-x{n}.meta.json"), "w"))
PY
mt2=$( cd "$MT/ws" && python3 "$ADP" meter --phase P1 --json --transcripts "$MT/projects/-fixture2" 2>&1 )
printf '%s\n' "$mt2" | python3 -c '
import json, sys
slices = json.load(sys.stdin)["metered"]["slices"]
routes = {s["id"]: (s["agent"], s["route"]) for d in slices.values() for s in d["spans"]}
assert routes == {"x0": ("slice-executor", "high"), "x1": ("slice-executor", "mid"), "x2": ("slice-executor", "cheap"),
                  "x3": ("slice-executor", "research"), "x4": ("slice-executor-high", "high"), "x5": ("slice-executor", "mid")}, routes
' && ok "the meter reads slice-executor spans by kind, model and effort (opus@high high, opus@medium mid, haiku cheap, sonnet mid, a research slice research) and still reads an old slice-executor-high span" \
  || bad "the meter misread slice-executor routes: $mt2"
# A minted, tailed slice id (P<n>-<tail>.S1) attributes by its `slice:` line, and meter --phase takes the
# brief name (the bare number, while one phase holds it).
mt_tok=$( cd "$MT/ws" && python3 "$ENG" phase new --name "Meter token" --objective probe 2>&1 | sed -n 's/^created phase \(P[^:]*\):.*/\1/p' )
mt_num=$(printf '%s\n' "$mt_tok" | sed -nE 's/^P([0-9]+)-[0-9a-z]{2}$/\1/p')
( cd "$MT/ws" && python3 "$ENG" slice new --phase "$mt_num" --slice S1 --name "token meter" --kind implementation --risk low ) >/dev/null 2>&1 || bad "token meter probe: slice new failed"
python3 - "$MT" "$mt_tok.S1" <<'PY'
import json, os, sys
sub = os.path.join(sys.argv[1], "projects", "-fixture2", "sess2", "subagents")
with open(os.path.join(sys.argv[1], "ws", "works", "events.jsonl"), "a") as f:  # the slice's window, so the phase filter finds the session
    for ts, old, new in (("2026-01-01T10:00:00+00:00", "todo", "in_progress"), ("2026-01-01T10:55:00+00:00", "in_progress", "done")):
        f.write(json.dumps({"ts": ts, "type": "slice_status_changed", "slice": sys.argv[2], "old_status": old, "new_status": new}) + "\n")
with open(os.path.join(sub, "agent-t0.jsonl"), "w") as f:
    f.write(json.dumps({"type": "user", "timestamp": "2026-01-01T10:50:00.000Z", "message": {"role": "user", "content": "slice: " + sys.argv[2]}}) + "\n")
    f.write(json.dumps({"type": "assistant", "timestamp": "2026-01-01T10:51:00.000Z", "message": {"id": "t0", "model": "claude-sonnet-5-5", "content": [{"type": "text", "text": "- status: done"}],
                                                                                              "stop_reason": "end_turn", "usage": {"input_tokens": 10, "output_tokens": 5}}}) + "\n")
json.dump({"agentType": "slice-executor", "finished": True}, open(os.path.join(sub, "agent-t0.meta.json"), "w"))
PY
mt3=$( cd "$MT/ws" && python3 "$ADP" meter --phase "$mt_num" --json --transcripts "$MT/projects/-fixture2" 2>&1 )
printf '%s\n' "$mt3" | python3 -c '
import json, sys
spans = [s for d in json.load(sys.stdin)["metered"]["slices"].values() for s in d["spans"]]
assert [(s["slice"], s["attributed_by"]) for s in spans] == [(sys.argv[1] + ".S1", "slice-line")], spans
' "$mt_tok" && [ -n "$mt_num" ] && ok "the meter attributes a minted, tailed slice id ($mt_tok.S1) by its slice: line, and meter --phase takes the bare number" \
  || bad "the meter did not attribute a minted slice id: $mt3"
# v61 pure compaction (P37.S3): compaction is Claude Code's own -- no PreCompact hook, no compact-gate. After
# a compaction the SessionStart hook runs the adapter's compact-resume, which prints the engine's resume card (`next --card`) with the running spans:
# computed from state, at most 2,048 B, naming files and never asking for a re-read. A pending stop is typed
# (slice status ... pending --stop-kind --on-words), printed by next and the card, cleared on leaving pending.
newtmp CGT
CG="$CGT/ws"
mkws CG >/dev/null 2>&1 \
  && ( cd "$CG" && python3 "$ENG" phase new --phase P1 --name "Card probe" --objective "probe the resume card" >/dev/null 2>&1 ) \
  || bad "resume card: could not build the fixture"
cg_help=$( cd "$CG" && python3 "$ENG" --help 2>&1 ); cg_help_rc=$?
( cd "$CG" && python3 "$ENG" compact-gate </dev/null >/dev/null 2>&1 ); cg_rc=$?
[ "$cg_help_rc" -eq 0 ] && printf '%s\n' "$cg_help" | grep -q 'next' && [ "$cg_rc" -ne 0 ] && ! printf '%s\n' "$cg_help" | grep -q 'compact-gate' && ! engine_src "$CG" | grep -qE 'cmd_compact_gate|AGENTIC_COMPACT_|COMPACT_RESUME_LINE' \
  && ok "compact-gate is gone from the engine (no subcommand, no knobs, no resume line)" || bad "compact-gate still present (rc=$cg_rc)"
# every subcommand's --help exits 0 (a crash in an argparse help string once hid behind a green suite);
# the list is the engine's own, read from the top-level help
( cd "$CG" && printf '%s\n' "$cg_help" | python3 -c '
import os, re, subprocess, sys
names = re.search(r"\{([^}]+)\}", " ".join(sys.stdin.read().split())).group(1).split(",")
bad = [n for n in names if subprocess.run([sys.executable, __import__("os").environ["ENG"], n, "--help"], capture_output=True).returncode != 0]
assert len(names) > 20 and not bad, bad
' ) && ok "every subcommand's --help exits 0 (the list read from the engine's own top-level help)" || bad "a subcommand's --help fails"
# W1: the engine's --help lists the eleven verbs and the named parts' own commands, 45 in all, and no
# command of the Claude Code adapter (route, sync-agents, meter, compact-resume, nor their old names).
( printf '%s\n' "$cg_help" | python3 -c '
import re, sys
names = re.search(r"\{([^}]+)\}", " ".join(sys.stdin.read().split())).group(1).split(",")
verbs = {"init", "next", "phase", "slice", "section", "review", "gate", "pr", "worktree", "repo", "close", "check"}
design = {"design-sign", "design-publish", "design-feedback", "design-builds", "design-delete", "design-link"}  # 2.0.0 retired the ten canvas commands; 2.1.0 publishes; 0.7.0 design-link, a one-line stub since 0.14.0; 0.33.0 design-feedback
agenda = {"agenda", "agenda-add", "agenda-accept", "agenda-propose", "agenda-item", "agenda-entry", "agenda-show",
          "agenda-split", "agenda-merge", "agenda-fold", "agenda-edit", "agenda-move", "agenda-solve", "agenda-drop",
          "agenda-reopen", "agenda-delete", "agenda-link", "agenda-unlink",
          "agenda-feedback"}  # 0.3.0: the four deferred-job verbs retired; 0.6.0: agenda-defer retired, agenda-feedback added
cloud = {"link", "sign-in", "unlink", "sync", "mark-committed", "cold"}
machine = {"setup", "feedback", "migrate", "library"}  # beside init, run before any workspace is found (0.18.0: library)
task = {"task"}  # 0.17.0: standalone work, task new | done | drop
past = {"find"}  # 0.40.0: past work as record cards
mirror = {"mirror"}  # 0.50.0: a local, unlinked copy of every record
every = verbs | design | agenda | cloud | machine | task | past | mirror
assert len(names) == 50 and set(names) == every, sorted(set(names) ^ every)
' ) && ok "the engine's --help lists 50 commands: init and the eleven verbs, setup, feedback, library (0.18.0) and migrate, plus design-sign, the three publish verbs, design-feedback (0.33.0), design-link (a stub since 0.14.0), task (0.17.0), find (0.40.0), mirror (0.50.0) and the agenda, cloud and cold parts' own, no adapter command" \
  || bad "the engine's command list moved -- $(printf '%s\n' "$cg_help" | sed -n 2p)"
card_ok() { # card_ok <text>: at most 2,048 bytes, no re-read, the pointer, the next action and the file paths
  [ "$(printf '%s' "$1" | wc -c | tr -d ' ')" -le 2048 ] && ! printf '%s\n' "$1" | grep -qi 're-read' \
    && printf '%s\n' "$1" | grep -q '^pointer: phase P1 ' && printf '%s\n' "$1" | grep -q '^next action: ' \
    && printf '%s\n' "$1" | grep -q '^plan: .sikstack/works/phases/active/P1/slices/P1.DECOMP/plan.md' && printf '%s\n' "$1" | grep -q '^result: not yet' \
    && printf '%s\n' "$1" | grep -q '^phase: .sikstack/works/phases/active/P1/phase.md' && printf '%s\n' "$1" | grep -q '^intent: .sikstack/works/phases/active/P1/intent.md'
}
card=$( cd "$CG" && python3 "$ENG" next --card 2>&1 ); cr_rc=$?
[ "$cr_rc" -eq 0 ] && card_ok "$card" && printf '%s\n' "$card" | grep -q '^next action: slice start P1.DECOMP, then plan it' \
  && ! printf '%s\n' "$card" | grep -q '^running spans' && printf '%s\n' "$card" | grep -qF "pin its route (the adapter's \`route P1.DECOMP\`)" \
  && ok "next --card prints the resume card: <= 2,048 B, the pointer, the next action (plan it), the file paths, no re-read, no spans (the engine reads no transcript)" || bad "next --card wrong (rc=$cr_rc): $card"
( cd "$CG" && python3 "$ENG" slice start P1.DECOMP >/dev/null 2>&1 && printf 'the plan\n' > works/phases/active/P1/slices/P1.DECOMP/plan.md ) || bad "resume card: slice start failed"
mkdir -p "$CGT/proj/s1/subagents" && printf '{}\n' > "$CGT/proj/s1.jsonl"
printf '{"agentType":"slice-executor-high","description":"P1.DECOMP decomposition executor"}' > "$CGT/proj/s1/subagents/agent-a.meta.json"
printf '{"agentType":"Explore","description":"an old lookup","finished":true}' > "$CGT/proj/s1/subagents/agent-b.meta.json"
cr_out=$( cd "$CG" && printf '{"source":"compact","transcript_path":"%s","cwd":"%s"}' "$CGT/proj/s1.jsonl" "$CG" | python3 "$ADP" compact-resume 2>&1 ); cr_rc=$?
cr_card=$(printf '%s\n' "$cr_out" | sed 1d)
[ "$cr_rc" -eq 0 ] && [ "$(printf '%s\n' "$cr_out" | head -1)" = "compaction=done source=compact" ] && card_ok "$cr_card" \
  && printf '%s\n' "$cr_card" | grep -qx 'running spans: slice-executor-high: P1.DECOMP decomposition executor' \
  && printf '%s\n' "$cr_card" | grep -q '^next action: an executor is running (see spans): wait for its notification, never re-dispatch' \
  && ok "compact-resume (fake hook stdin) prints the card: running spans from the session's unfinished .meta.json only, wait -- never re-dispatch" || bad "compact-resume card wrong (rc=$cr_rc): $cr_out"
cr_out=$( cd "$CG" && printf 'not json' | python3 "$ADP" compact-resume 2>&1 ); cr_rc=$?
[ "$cr_rc" -eq 0 ] && printf '%s\n' "$cr_out" | head -1 | grep -qx 'compaction=done source=compact' && printf '%s\n' "$cr_out" | grep -q '^pointer: phase P1 ' \
  && ok "compact-resume on garbage stdin still prints the card and exits 0" || bad "compact-resume garbage stdin wrong (rc=$cr_rc): $cr_out"
( cd "$CG" && python3 "$ENG" slice status P1.DECOMP in_progress --stop-kind decision --on-words x >/dev/null 2>&1 ); tp_rc=$?
[ "$tp_rc" -ne 0 ] && ok "slice status refuses --stop-kind/--on-words without pending" || bad "slice status accepted --stop-kind without pending"
tp_set=$( cd "$CG" && python3 "$ENG" slice status P1.DECOMP pending --stop-kind decision --on-words "choose the design style; DECOMP records it and cuts the slices" 2>&1 ); tp_rc=$?
tp_next=$( cd "$CG" && python3 "$ENG" next 2>&1 )
tp_card=$( cd "$CG" && python3 "$ENG" next --card 2>&1 )
( cd "$CG" && python3 "$ENG" check --no-rebuild >/dev/null 2>&1 ); tp_val=$?
[ "$tp_rc" -eq 0 ] && [ "$tp_val" -eq 0 ] && python3 -c 'import json,sys; p=json.load(open(sys.argv[1]))["pending"]; assert set(p)=={"kind","on_words","since"} and p["kind"]=="decision", p' "$CG/works/phases/active/P1/slices/P1.DECOMP/slice.json" \
  && printf '%s\n' "$tp_next" | grep -qx 'stop_kind=decision' && printf '%s\n' "$tp_next" | grep -qx 'on_words=choose the design style; DECOMP records it and cuts the slices' \
  && printf '%s\n' "$tp_card" | grep -q '^stop: decision (since .*) -- the operator.s words will: choose the design style' && [ "$(printf '%s' "$tp_card" | wc -c | tr -d ' ')" -le 2048 ] \
  && ok "a typed pending stop is stored as pending {kind, on_words, since}; next and the card print the kind and the words; validate passes" || bad "typed pending wrong (rc=$tp_rc val=$tp_val): $tp_set / $tp_next / $tp_card"
( cd "$CG" && python3 "$ENG" slice status P1.DECOMP in_progress >/dev/null 2>&1 ) \
  && python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert "pending" not in d and d["status"]=="in_progress", d' "$CG/works/phases/active/P1/slices/P1.DECOMP/slice.json" \
  && ok "leaving pending clears the typed record" || bad "the pending record survived slice status in_progress"
python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d["pending"]={"kind":"nap","on_words":"x","since":"t"}; json.dump(d,open(p,"w"))' "$CG/works/phases/active/P1/slices/P1.DECOMP/slice.json"
tp_val=$( cd "$CG" && python3 "$ENG" check --no-rebuild 2>&1 ); tp_rc=$?
[ "$tp_rc" -ne 0 ] && printf '%s\n' "$tp_val" | grep -q 'carries a pending record' \
  && ok "validate rejects a pending record on a slice that is not pending" || bad "validate missed a stray pending record: $tp_val"

# ---------------------------------------------------------------------------
echo "== Test 106: the meter's means from a worktree (P157) -- from a host worktree's checkout, meter --phase reads the main checkout's transcripts folder and every <slug>--claude-worktrees-* beside it (no other folder), so a phase whose span ran in another worktree prints its [means] block, as it does from the main checkout; with no metered span it prints one means=none line saying why (no transcripts folder; sessions found, none overlapping; sessions read, none matched); the decompose playbook names both as the meter prints them =="
newtmp MWT
mw_host="$MWT/host"
mkhost "$mw_host" \
  && ( cd "$mw_host/.sikstack" && python3 "$ENG" phase new --phase P1 --name "Meter one" --objective "probe" >/dev/null 2>&1 \
       && python3 "$ENG" slice new --phase P1 --slice P1.S1 --name "one" --kind implementation --risk low >/dev/null 2>&1 \
       && python3 "$ENG" phase new --phase P2 --name "Meter two" --objective "probe" >/dev/null 2>&1 \
       && python3 "$ENG" slice new --phase P2 --slice P2.S1 --name "two" --kind implementation --risk low >/dev/null 2>&1 \
       && python3 "$ENG" phase new --phase P3 --name "Meter three" --objective "probe" >/dev/null 2>&1 \
       && python3 "$ENG" slice new --phase P3 --slice P3.S1 --name "three" --kind implementation --risk low >/dev/null 2>&1 ) \
  || bad "Test 106: could not build the fixture"
python3 - "$mw_host/.sikstack/works/events.jsonl" <<'PY'
import json, sys
with open(sys.argv[1], "a") as f:
    # a slice's window runs from the previous finish to its own; P3's, the first, ends before any session starts
    for sid, a, b in (("P3.S1", "07:50", "08:00"), ("P1.S1", "10:00", "11:00"), ("P2.S1", "12:00", "12:10")):
        for ts, old, new in ((a, "todo", "in_progress"), (b, "in_progress", "done")):
            f.write(json.dumps({"ts": f"2026-01-01T{ts}:00+00:00", "type": "slice_status_changed", "slice": sid, "old_status": old, "new_status": new}) + "\n")
PY
mw_wt="$mw_host/.claude/worktrees/wt1"
git -C "$mw_host" worktree add -q "$mw_wt" -b side >/dev/null 2>&1 && cp -R "$mw_host/.sikstack" "$mw_wt/.sikstack" || bad "Test 106: could not add the worktree"
mw_main=$(dirname "$(git -C "$mw_wt" rev-parse --path-format=absolute --git-common-dir)")
mw_slug=$(printf '%s' "$mw_main" | sed 's/[^A-Za-z0-9]/-/g')
mw_cc="$MWT/cc"
python3 - "$mw_cc/projects" "$mw_slug" <<'PY'
import json, os, sys
base, slug = sys.argv[1:3]
def write(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("".join(json.dumps(r) + "\n" for r in rows))
def asst(ts, mid, out=10):
    return {"type": "assistant", "timestamp": f"2026-01-01T{ts}.000Z", "message": {"id": mid, "model": "claude-opus-5-5", "content": [],
            "stop_reason": "end_turn", "usage": {"input_tokens": 100, "output_tokens": out}}}
def user(ts, text):
    return {"type": "user", "timestamp": f"2026-01-01T{ts}.000Z", "message": {"role": "user", "content": text}}
# the main host's session: the orchestrator's main thread, through P1's and P2's windows (no request in P2's)
write(os.path.join(base, slug, "sA.jsonl"), [user("10:20:00", "go"), asst("10:30:00", "a1"), asst("12:30:00", "a2")])
# another worktree's session: the slice executor's span for P1.S1
wt = os.path.join(base, slug + "--claude-worktrees-other")
write(os.path.join(wt, "sB.jsonl"), [user("10:31:00", "go"), asst("10:32:00", "b1")])
write(os.path.join(wt, "sB", "subagents", "agent-x.jsonl"), [user("10:35:00", "slice: P1.S1"), asst("10:45:00", "x1", 50)])
json.dump({"agentType": "slice-executor", "model": "opus", "effort": "medium", "finished": True}, open(os.path.join(wt, "sB", "subagents", "agent-x.meta.json"), "w"))
# a folder whose name only starts with the slug: never read
write(os.path.join(base, slug + "-decoy", "sC.jsonl"), [user("10:40:00", "slice: P1.S1"), asst("10:41:00", "c1")])
PY
mw_m() { ( cd "$1" && CLAUDE_CONFIG_DIR="$2" python3 "$ADP" meter --phase "$3" 2>&1 ); }
mw_from_wt=$(mw_m "$mw_wt/.sikstack" "$mw_cc" P1)
mw_from_main=$(mw_m "$mw_host/.sikstack" "$mw_cc" P1)
mw_want="transcripts=$mw_cc/projects/$mw_slug,$mw_cc/projects/$mw_slug--claude-worktrees-other"
for mw_out in "$mw_from_wt" "$mw_from_main"; do
  printf '%s\n' "$mw_out" | grep -qxF "$mw_want" && printf '%s\n' "$mw_out" | grep -q '^\[means\] ' \
    && printf '%s\n' "$mw_out" | grep -qE '^implementation +1 +1\.0 ' && ! printf '%s\n' "$mw_out" | grep -q '^means=none' \
    || { bad "Test 106: the meter missed the main host's or the other worktree's sessions: $mw_out"; break; }
done
[ "$mw_out" = "$mw_from_main" ] && ok "meter --phase from a worktree's checkout reads the main checkout's folder and its worktrees' (no look-alike folder), so a span run in another worktree prints [means], as from the main checkout"
mw_p2=$(mw_m "$mw_wt/.sikstack" "$mw_cc" P2)
mw_p3=$(mw_m "$mw_wt/.sikstack" "$mw_cc" P3)
mw_no=$(mw_m "$mw_wt/.sikstack" "$MWT/no-cc" P1)
printf '%s\n' "$mw_p2" | grep -qx "means=none (no metered span in the sessions read: 1 sessions read, none ran a span or a main-thread request in the selected slices' windows)" \
  && printf '%s\n' "$mw_p3" | grep -qx "means=none (no metered span in the sessions read: 2 sessions found, none overlapping the selected slices' windows)" \
  && printf '%s\n' "$mw_no" | grep -qx 'means=none (no metered span in the sessions read: no transcripts folder found)' \
  && ! printf '%s\n' "$mw_p2$mw_p3$mw_no" | grep -q '^\[means\]' \
  && ok "with no metered span the meter prints one means=none line saying why: sessions read none matched, sessions found none overlapping, no transcripts folder" \
  || bad "Test 106: means=none wrong: $mw_p2 / $mw_p3 / $mw_no"
mw_pb="$PLUGIN/skills/do-whole-phase/playbooks/decompose.md"
mw_hdr=$(printf '%s\n' "$mw_from_wt" | grep -o '^\[means\]' | head -1); mw_none=$(printf '%s\n' "$mw_p2" | grep -o '^means=none' | head -1)
[ -n "$mw_hdr" ] && [ -n "$mw_none" ] && grep '^- Write `topics/breakdown.md`' "$mw_pb" | grep -qF "$mw_hdr" && grep '^- Write `topics/breakdown.md`' "$mw_pb" | grep -qF "$mw_none" \
  && grep '^- Write `topics/breakdown.md`' "$mw_pb" | grep -qF 'sikstack-adapter meter --phase' \
  && ok "the decompose playbook's Estimate names the meter's [means] block and means=none as the meter prints them" || bad "Test 106: the playbook does not name what the meter prints"
