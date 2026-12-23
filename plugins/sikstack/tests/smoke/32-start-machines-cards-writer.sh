# tests/smoke/32-start-machines-cards-writer.sh: slice start, two machines, the cards' lines, the move notice, the writer. Tests 48 49 50 51 52.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 48: a slice start starts its phase (0.20.0) -- slice start on a planned phase sets phase.json in_progress and stamps started_at once, with one phase_status_changed event; a later start keeps the stamp; a phase in review, pending, blocked or done is never moved (phase.json byte-identical); the started phase is refused by worktree start, and phase new and next hint that the next phase could run beside it =="
newtmp PST; PS="$PST/ws"; mkhost "$PS" >/dev/null 2>&1 || bad "phase status: the fresh install failed"
pst() { ( cd "$PS" && python3 "$ENG" "$@" 2>&1 ); }
pst_get() { python3 -c 'import json,sys; v = json.load(open(sys.argv[1])).get(sys.argv[2]); print("null" if v is None else v)' "$PS/.sikstack/works/phases/active/P1/phase.json" "$1"; }
pst_sha() { sha "$PS/.sikstack/works/phases/active/P1/phase.json"; }
pst phase new --phase P1 --name "Status" --objective "the phase follows its slices" >/dev/null || bad "phase status: phase new failed"
ps0="$(pst_get status)/$(pst_get started_at)"
ps1=$(pst slice start P1.DECOMP); ps1_rc=$?; ps1_st=$(pst_get status); ps1_at=$(pst_get started_at)
ps1_ev=$(grep -c '"type": "phase_status_changed", "phase": "P1", "old_status": "planned", "new_status": "in_progress", "by": "slice start"' "$PS/.sikstack/works/events.jsonl")
[ "$ps0" = planned/null ] && [ "$ps1_rc" = 0 ] && [ "$ps1_st" = in_progress ] && [ "$ps1_at" != null ] && [ "$ps1_ev" = 1 ] \
  && ok "slice start on a planned phase sets it in_progress and stamps started_at ($ps1_at), with one phase_status_changed event" \
  || bad "slice start left the phase as it was (before $ps0, rc $ps1_rc, after $ps1_st/$ps1_at, events $ps1_ev) -- $ps1"
# A later start keeps the first stamp: a sentinel stamp survives a second slice's start and a restart.
python3 - "$PS/.sikstack/works/phases/active/P1/phase.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["started_at"] = "2000-01-01T00:00:00+00:00"
open(sys.argv[1], "w").write(json.dumps(d, indent=2) + "\n")
PY
pst slice new --phase P1 --slice P1.S1 --name probe --kind implementation --risk low >/dev/null || bad "phase status: slice new failed"
ps2=$( { pst slice start P1.S1 && pst slice start P1.S1; } 2>&1 ); ps2_rc=$?
[ "$ps2_rc" = 0 ] && [ "$(pst_get status)" = in_progress ] && [ "$(pst_get started_at)" = "2000-01-01T00:00:00+00:00" ] \
  && [ "$(grep -c '"type": "phase_status_changed"' "$PS/.sikstack/works/events.jsonl")" = 1 ] \
  && ok "a later slice start (another slice, then the same one again) keeps the phase's started_at and writes no second event" \
  || bad "a later slice start moved the phase's stamp (rc $ps2_rc, $(pst_get status)/$(pst_get started_at)) -- $ps2"
# The started phase is in flight: worktree start refuses it (nothing written), and a new phase is hinted to run beside it.
ps3_sha=$(pst_sha); ps3=$(pst worktree start P1 --host-branch feat/p1); ps3_rc=$?
ps4=$(pst phase new --phase P2 --name "Beside" --objective "waits behind P1"); ps5=$(pst next)
[ "$ps3_rc" != 0 ] && printf '%s\n' "$ps3" | grep -q "phase P1 is 'in_progress'; a phase enters its worktree before it starts" && [ "$(pst_sha)" = "$ps3_sha" ] \
  && printf '%s\n' "$ps4" | grep -qx "hint: P1 is in progress -- this phase can run in parallel on its own branch: sikstack worktree start P2 --host-branch <name> -- the default: run it before the phase's first slice start, unless the operator keeps the phase on this checkout" \
  && printf '%s\n' "$ps5" | grep -qx "hint: P2 is waiting behind P1 -- it can run in parallel on its own branch: sikstack worktree start P2 --host-branch <name> -- the default: run it before the phase's first slice start, unless the operator keeps the phase on this checkout" \
  && ok "a started phase is refused by worktree start with phase.json unchanged, and phase new and next hint that the next phase can run beside it" \
  || bad "the readers of a started phase are wrong (worktree start rc $ps3_rc) -- $ps3 / $ps4 / $(printf '%s\n' "$ps5" | grep '^hint' )"
# Never backward: a phase in review, pending, blocked or done keeps its phase.json byte for byte through a slice start.
ps_moved=""
for ps_st in in_review pending blocked done; do
  pst phase status P1 "$ps_st" >/dev/null || ps_moved="$ps_moved $ps_st(phase status failed)"
  ps_sha=$(pst_sha); pst slice start P1.S1 >/dev/null || ps_moved="$ps_moved $ps_st(slice start failed)"
  { [ "$(pst_sha)" = "$ps_sha" ] && [ "$(pst_get status)" = "$ps_st" ]; } || ps_moved="$ps_moved $ps_st->$(pst_get status)"
done
[ -z "$ps_moved" ] && ok "a slice start never moves a phase in review, pending, blocked or done (phase.json byte-identical)" \
  || bad "a slice start moved a phase backward:$ps_moved"

# ---------------------------------------------------------------------------
echo "== Test 49: one project on two machines (0.23.0), two default checkouts of one linked project and a phase checkout against one local fake sikstack -- in a linked default checkout the first slice start of a phase while another phase is in flight on the default stream is refused before any write, naming worktree start, which then passes (local mode unchanged); a local divergence in a phase leased to another checkout (a hand edit, an added file, a path both sides changed) is put back from sikstack's copy at the begin step (and by a plain sync) with one line, check and next exit 0, the local copy is kept under .hi2vi/put-back/, and the rebuild (the default-checkout refresh too) never renders that phase's ## Slices block; worktree teardown <P> --lost is refused in the holder and its parent (naming the ordinary teardown) and in local mode, and from the second machine it releases the lost checkout's lease with no git step, recording phase_lease_released by that checkout, after which the phase runs and closes there =="
tm_t0=$(date +%s)
newtmp TMW; TMW=$(cd "$TMW" && pwd -P); TMX="$TMW/xdg"; TMA="$TMW/a"; TMB="$TMW/b"; TML="$TMW/local"
tm() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$TMX" python3 "$ENG" "$@" ) 2>&1; }
# tm_phase <P> <field>: sikstack's copy of P's phase.json -- lease (the holder or none), or a field.
tm_phase() { fake_get "$TMS" "/_fake/file?path=works/phases/active/$1/phase.json" | python3 -c 'import json, sys
d = json.loads(sys.stdin.read() or "{}"); f = sys.argv[1]
print(((d.get("execution") or {}).get("lease") or {}).get("checkout") or "none" if f == "lease" else d.get(f))' "$2"; }
# tm_same <checkout> <rel>: "same" when the checkout's file is byte-identical to sikstack's copy.
tm_same() { fake_get "$TMS" "/_fake/file?path=$2" > "$TMW/cloud.bytes"; cmp -s "$TMW/cloud.bytes" "$1/.sikstack/$2" && echo same || echo differs; }
# (setup) machine A: a host with phases P1 to P4, linked; machine B: a fresh install linked to the same project (it joins).
{ mkhost "$TMA" && tm "$TMA" phase new --phase P1 --name Default --objective default \
  && tm "$TMA" phase new --phase P2 --name Second --objective second && tm "$TMA" phase new --phase P3 --name Third --objective third \
  && tm "$TMA" phase new --phase P4 --name Lost --objective lost \
  && git -C "$TMA/.sikstack" add -A && git -C "$TMA/.sikstack" commit -qm install \
  && mkhost "$TMB" && git -C "$TMB/.sikstack" add -A && git -C "$TMB/.sikstack" commit -q --allow-empty -m install; } > "$TMW/setup.txt" 2>&1 \
  || bad "two machines probe: setup failed -- $(tail -3 "$TMW/setup.txt")"
TMK="tm-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$TMK" > "$TMW/key"; chmod 600 "$TMW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$TMW/fake" --port-file "$TMW/port" --key-file "$TMW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$TMW/fake.txt" 2>&1 &
TM_PID=$!
for _ in $(seq 1 100); do [ -s "$TMW/port" ] && break; sleep 0.1; done
TMS="http://127.0.0.1:$(cat "$TMW/port" 2>/dev/null)"
{ printf '%s\n' "$TMK" | tm "$TMA" link "$TMS/projects/proj-1" --paste-key && printf '%s\n' "$TMK" | tm "$TMB" link "$TMS/projects/proj-1" --paste-key; } > "$TMW/link.txt" \
  || bad "two machines probe: link failed -- $(tail -3 "$TMW/link.txt")"
tm_a=$(sed -n 's/^checkout = "\(.*\)"$/\1/p' "$TMA/.sikstack/config.toml"); tm_b=$(sed -n 's/^checkout = "\(.*\)"$/\1/p' "$TMB/.sikstack/config.toml")
TMT="$TMA/.claude/worktrees/P4-lost"
{ tm "$TMA" slice start P1.DECOMP && tm "$TMA" worktree start P4 --host-branch feat/p4 && tm "$TMT" slice start P4.DECOMP && tm "$TMB" next; } > "$TMW/flight.txt" 2>&1 \
  || bad "two machines probe: P1 in flight and P4 leased failed -- $(tail -3 "$TMW/flight.txt")"
# (C5) machine B, a linked default checkout: P1 is in flight on the default stream, so P3's first slice start is refused.
tm_t1=$(truth_tree "$TMB/.sikstack"); tm_h1=$(fake_head "$TMS"); tm_m=$(fake_mark "$TMW")
tm "$TMB" slice start P3.DECOMP > "$TMW/c5.txt"; tm_r1=$?
tm_t2=$(truth_tree "$TMB/.sikstack"); tm_h2=$(fake_head "$TMS")
tm "$TMB" worktree start P3 --host-branch feat/p3 > "$TMW/c5w.txt"; tm_r2=$?
[ "$tm_r1" = 1 ] && [ "$(grep -c '' "$TMW/c5.txt")" = 1 ] && grep -q '^slice start P3.DECOMP refused: phase P1 is in_progress on this checkout.s default stream.*sikstack worktree start P3 (nothing was written)$' "$TMW/c5.txt" \
  && [ "$tm_t1" = "$tm_t2" ] && [ "$tm_h1" = "$tm_h2" ] && [ -z "$(fake_commits "$TMW" "$tm_m" | grep 'slice start')" ] \
  && [ "$tm_r2" = 0 ] && [ "$(tm_phase P3 lease)" = "$tm_b.P3" ] && [ "$(tm_phase P3 status)" = planned ] \
  && ok "in a linked default checkout, slice start P3.DECOMP while P1 is in flight on the default stream is refused in one line naming worktree start P3, nothing written here or in sikstack (P3 still planned); worktree start P3 then passes, leased to $tm_b.P3" \
  || bad "one phase per linked default stream -- rc=$tm_r1/$tm_r2 head $tm_h1->$tm_h2 P3 lease=$(tm_phase P3 lease) status=$(tm_phase P3 status) [$(head -2 "$TMW/c5.txt" | tr '\n' ' ')] [$(tail -2 "$TMW/c5w.txt" | tr '\n' ' ')] $(diff <(echo "$tm_t1") <(echo "$tm_t2") | head -3)"
{ mkhost "$TML" && tm "$TML" phase new --phase P1 --name One --objective one && tm "$TML" phase new --phase P2 --name Two --objective two \
  && tm "$TML" slice start P1.DECOMP; } > "$TMW/local.txt" 2>&1 || bad "two machines probe: the local host failed -- $(tail -3 "$TMW/local.txt")"
tm "$TML" slice start P2.DECOMP > "$TMW/c5l.txt"; tm_r1=$?
tm "$TML" worktree teardown P1 --lost > "$TMW/c5lost.txt"; tm_r2=$?
[ "$tm_r1" = 0 ] && grep -qx 'started P2.DECOMP' "$TMW/c5l.txt" && [ "$tm_r2" = 1 ] && grep -q '^worktree teardown P1 --lost refused: .*this checkout is not linked' "$TMW/c5lost.txt" \
  && ok "local mode keeps its rule: a second phase's slice start passes beside one in flight, and worktree teardown --lost is refused there in one line (a linked project's release)" \
  || bad "local mode -- rc=$tm_r1/$tm_r2 [$(head -2 "$TMW/c5l.txt" | tr '\n' ' ')] [$(head -1 "$TMW/c5lost.txt")]"
# (C4) machine B's copy of the leased P4: the default-checkout refresh (no pull) never renders P4's block from a stale copy.
TMP4="$TMB/.sikstack/works/phases/active/P4"
tm_edit() { python3 - "$TMP4/slices/P4.DECOMP/slice.json" "$1" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["status"] = sys.argv[2]; d["outcome"] = "a stale copy"
open(sys.argv[1], "w").write(json.dumps(d, indent=2) + "\n")
PY
}
tm_md=$(sha "$TMP4/phase.md"); tm_edit todo
( cd "$TMB" && AGENTIC_WORKSPACE_REFRESHING_DEFAULT=1 XDG_CONFIG_HOME="$TMX" python3 "$ENG" check ) > "$TMW/refresh.txt" 2>&1; tm_r1=$?
[ "$(sha "$TMP4/phase.md")" = "$tm_md" ] \
  && ok "the default-checkout refresh (check with no pull) leaves the ## Slices block of P4, leased to $tm_a.P4, as sikstack holds it, its stale slice.json notwithstanding" \
  || bad "the refresh rendered the leased P4's block from a stale copy -- rc=$tm_r1 $(tm_same "$TMB" works/phases/active/P4/phase.md)"
printf 'a hand note\n' > "$TMP4/notes.md"
tm_m=$(fake_mark "$TMW")
( cd "$TMB" && XDG_CONFIG_HOME="$TMX" python3 "$ENG" check ) > "$TMW/c4.out" 2> "$TMW/c4.err"; tm_r1=$?
tm "$TMB" next > "$TMW/c4n.txt"; tm_r2=$?
[ "$tm_r1" = 0 ] && [ "$tm_r2" = 0 ] && [ "$(grep -c '^put back' "$TMW/c4.err")" = 1 ] \
  && grep -q "^put back 2 file(s) of phase P4 from sikstack's copy (works/phases/active/P4/notes.md and 1 more): it is leased to checkout $tm_a.P4" "$TMW/c4.err" \
  && [ "$(tm_same "$TMB" works/phases/active/P4/slices/P4.DECOMP/slice.json)" = same ] && [ "$(tm_same "$TMB" works/phases/active/P4/phase.md)" = same ] \
  && [ ! -e "$TMP4/notes.md" ] && grep -qx 'a hand note' "$TMB/.sikstack/.hi2vi/put-back/works/phases/active/P4/notes.md" \
  && [ -z "$(fake_commits "$TMW" "$tm_m" | grep 'P4/')" ] \
  && ok "a hand edit of the leased P4's slice.json and an added file in its folder: check and next each exit 0, one line names the put-back, both files are back at sikstack's copy (the added one removed, kept under .hi2vi/put-back/), phase.md is sikstack's and nothing of P4 is sent" \
  || bad "a local divergence in a phase leased elsewhere -- rc=$tm_r1/$tm_r2 err=[$(head -3 "$TMW/c4.err" | tr '\n' ' ')] out=[$(tail -2 "$TMW/c4.out" | tr '\n' ' ')] next=[$(tail -1 "$TMW/c4n.txt")] slice=$(tm_same "$TMB" works/phases/active/P4/slices/P4.DECOMP/slice.json) md=$(tm_same "$TMB" works/phases/active/P4/phase.md) $(fake_commits "$TMW" "$tm_m" | grep 'P4/')"
# (C4) a path both sides changed: B's stale edit of P4.DECOMP, the holder's finish of it.
tm_edit blocked; tm "$TMT" slice finish P4.DECOMP --outcome cut > "$TMW/c4f.txt" 2>&1 || bad "two machines probe: the holder's finish failed -- $(tail -2 "$TMW/c4f.txt")"
( cd "$TMB" && XDG_CONFIG_HOME="$TMX" python3 "$ENG" next ) > "$TMW/c4b.out" 2> "$TMW/c4b.err"; tm_r1=$?
[ "$tm_r1" = 0 ] && grep -q "^put back 1 file(s) of phase P4 from sikstack's copy (works/phases/active/P4/slices/P4.DECOMP/slice.json)" "$TMW/c4b.err" \
  && [ "$(tm_same "$TMB" works/phases/active/P4/slices/P4.DECOMP/slice.json)" = same ] && [ "$(tm_same "$TMB" works/phases/active/P4/phase.md)" = same ] \
  && grep -q '`P4.DECOMP` .* `done` | cut |' "$TMP4/phase.md" \
  && ok "a path both sides changed in the leased P4 (a stale edit here, the holder's slice finish there): next exits 0 with one put-back line and takes sikstack's slice.json and phase.md (P4.DECOMP done, cut)" \
  || bad "a mismatch in a phase leased elsewhere -- rc=$tm_r1 err=[$(head -3 "$TMW/c4b.err" | tr '\n' ' ')] slice=$(tm_same "$TMB" works/phases/active/P4/slices/P4.DECOMP/slice.json) md=$(tm_same "$TMB" works/phases/active/P4/phase.md)"
# (C4) a plain sync puts a hand edit of the leased P4's notebook back the same way, and is in sync.
printf -- '- a hand line\n' >> "$TMP4/phase.md"
tm "$TMB" sync > "$TMW/c4s.txt"; tm_r1=$?
[ "$tm_r1" = 0 ] && grep -q "^put back 1 file(s) of phase P4 from sikstack's copy (works/phases/active/P4/phase.md)" "$TMW/c4s.txt" && grep -q '^in sync: ' "$TMW/c4s.txt" \
  && [ "$(tm_same "$TMB" works/phases/active/P4/phase.md)" = same ] \
  && ok "a plain sync puts a hand edit of the leased P4's phase.md back from sikstack's copy with one line, and ends in sync" \
  || bad "sync and a phase leased elsewhere -- rc=$tm_r1 [$(tail -3 "$TMW/c4s.txt" | tr '\n' ' ' | cut -c1-300)] md=$(tm_same "$TMB" works/phases/active/P4/phase.md)"
# (C2) --lost in the holder and in its parent: refused, naming the ordinary teardown; nothing sent.
tm_m=$(fake_mark "$TMW")
tm "$TMT" worktree teardown P4 --lost > "$TMW/c2h.txt"; tm_r1=$?
tm "$TMA" worktree teardown P4 --lost > "$TMW/c2p.txt"; tm_r2=$?
[ "$tm_r1" = 1 ] && grep -q "^worktree teardown P4 --lost refused: this checkout holds P4's lease, so the ordinary teardown releases it, in its parent, $tm_a: worktree teardown P4" "$TMW/c2h.txt" \
  && [ "$tm_r2" = 1 ] && grep -q "^worktree teardown P4 --lost refused: this checkout ($tm_a) is the parent of P4's holder, $tm_a.P4, so the ordinary teardown releases it here: worktree teardown P4" "$TMW/c2p.txt" \
  && [ "$(tm_phase P4 lease)" = "$tm_a.P4" ] && [ -z "$(fake_commits "$TMW" "$tm_m" | grep '^200 .*P4/')" ] \
  && ok "worktree teardown P4 --lost is refused in the holder ($tm_a.P4) and in its parent ($tm_a), each naming the ordinary teardown; the lease stays and nothing of P4 is sent" \
  || bad "--lost in the holder or its parent -- rc=$tm_r1/$tm_r2 lease=$(tm_phase P4 lease) [$(head -1 "$TMW/c2h.txt")] [$(head -1 "$TMW/c2p.txt")]"
# (C1) machine A is lost: its worktree gone. From machine B the plain teardown is refused (naming --lost), --lost releases it.
/bin/rm -r "$TMT"
tm "$TMB" worktree teardown P4 > "$TMW/c1r.txt"; tm_r0=$?
tm_m=$(fake_mark "$TMW")
tm "$TMB" worktree teardown P4 --lost > "$TMW/c1.txt"; tm_r1=$?
tm_ev=$(fake_get "$TMS" "/_fake/file?path=works/events.jsonl" | python3 -c 'import json, sys
for l in sys.stdin.read().splitlines():
    e = json.loads(l)
    if e.get("type") == "phase_lease_released":
        print(e.get("phase"), e.get("holder"), e.get("by"), e.get("lost"))')
{ tm "$TMB" slice start P4.REVIEW && : > "$TMP4/slices/P4.REVIEW/result.md" \
  && tm "$TMB" gate P4 waive --note toy && tm "$TMB" pr record P4 --waive --note "toy: no PR" \
  && tm "$TMB" review P4 --verdict pass; } > "$TMW/c1run.txt" 2>&1; tm_r2=$?
tm "$TMB" close P4 > "$TMW/c1close.txt"; tm_r3=$?
[ "$tm_r0" = 1 ] && grep -q "worktree teardown P4 --lost releases it from here" "$TMW/c1r.txt" \
  && [ "$tm_r1" = 0 ] && grep -q "^lease released: phase P4 was leased to checkout $tm_a.P4; this checkout, $tm_b, released it (--lost)" "$TMW/c1.txt" \
  && [ "$(fake_commits "$TMW" "$tm_m" | grep -c "^200 $tm_b .*worktree teardown P4 --lost")" = 1 ] \
  && [ "$tm_ev" = "P4 $tm_a.P4 $tm_b True" ] && [ "$(tm_phase P4 lease)" = none ] \
  && [ "$tm_r2" = 0 ] && [ "$tm_r3" = 0 ] && grep -qx 'close=done' "$TMW/c1close.txt" && [ "$(tm_phase P4 status)" = done ] \
  && ok "machine A lost: from machine B the plain teardown of P4 is refused naming --lost, worktree teardown P4 --lost releases the lease in one batch under $tm_b with phase_lease_released (holder $tm_a.P4, by $tm_b), and B then starts P4's review slice, passes it and closes P4 (close=done, P4 done in sikstack)" \
  || bad "the release of a lost checkout's lease -- rc=$tm_r0/$tm_r1/$tm_r2/$tm_r3 lease=$(tm_phase P4 lease) status=$(tm_phase P4 status) ev=[$tm_ev] [$(head -1 "$TMW/c1r.txt" | cut -c1-200)] [$(head -2 "$TMW/c1.txt" | tr '\n' ' ')] run=[$(tail -2 "$TMW/c1run.txt" | tr '\n' ' ')] close=[$(tail -3 "$TMW/c1close.txt" | tr '\n' ' ' | cut -c1-300)]"
if grep -rqF "$TMK" "$TMW"/*.txt "$TMW/fake" "$TMA/.sikstack" "$TMB/.sikstack" 2>/dev/null; then bad "the workspace key leaked into a tree, the output or the request log"; fi
kill "$TM_PID" 2>/dev/null; wait "$TM_PID" 2>/dev/null
echo "two machines test runtime: $(( $(date +%s) - tm_t0 ))s"

echo "== Test 50: the lines that hold the cards' rules (0.24.0) -- a worktree hint says starting it is the default (0.36.0); a barrier's --depends-on is advice; next's stop lines say stop and how an open gate clears; route names each kind's playbook (wave.md beside it when plan.md carries ## Wave) and gives no advice on a plan's form; a decomposition's finish names an undeclared gate and an unrecorded Branches: line =="
newtmp ECW
ec_ws() { mkhost "$ECW/$1" > "$ECW/$1.install.txt" 2>&1 || bad "check lines: the install of $1 failed -- $(tail -2 "$ECW/$1.install.txt")"; }
ec() { _h=$1; shift; ( cd "$ECW/$_h" && python3 "$(wf_entry "$1")" "$@" 2>&1 ); }
EC_TAIL=" -- the default: run it before the phase's first slice start, unless the operator keeps the phase on this checkout"
# (a) NC-3: phase new beside an in-progress phase, and next with a planned phase behind the current one.
ec_ws a; ec a phase new --phase P1 --name One --objective o >/dev/null; ec_planned=$(ec a next); ec a slice start P1.DECOMP >/dev/null
ec_new=$(ec a phase new --phase P2 --name Two --objective o); ec_next=$(ec a next)
# 0.36.0: a planned current phase is due its own worktree; once started here, next names it no more.
printf '%s\n' "$ec_planned" | grep -qx "hint: P1 starts in its own worktree: sikstack worktree start P1 --host-branch <name>$EC_TAIL" \
  && ! printf '%s\n' "$ec_next" | grep -q "P1 starts in its own worktree" \
  && ok "next names a planned phase's worktree start as the default, and drops it once the phase started on this checkout" \
  || bad "the default worktree line is wrong -- $(printf '%s\n' "$ec_planned" "$ec_next" | grep '^hint:')"
printf '%s\n' "$ec_new" | grep -qx "hint: P1 is in progress -- this phase can run in parallel on its own branch: sikstack worktree start P2 --host-branch <name>$EC_TAIL" \
  && printf '%s\n' "$ec_next" | grep -qx "hint: P2 is waiting behind P1 -- it can run in parallel on its own branch: sikstack worktree start P2 --host-branch <name>$EC_TAIL" \
  && ok "the worktree hints (phase new beside an in-progress phase, next with a planned phase behind) end saying it is the default unless the operator keeps the phase here" \
  || bad "a worktree hint lacks whose call it is -- $(printf '%s\n' "$ec_new" "$ec_next" | grep '^hint:')"
# (b) NC-4: a barrier kind with --depends-on gets one advice line (its dependencies gate nothing); another kind none.
ec_rv=$(ec a slice new --phase P1 --slice S8 --name late --kind review --order 50 --depends-on P1.DECOMP)
ec_im=$(ec a slice new --phase P1 --slice S1 --name one --kind implementation --order 10 --depends-on P1.DECOMP)
printf '%s\n' "$ec_rv" | grep -qx 'advice: P1.S8 is a barrier: it runs alone, in order, and its --depends-on is not read (validate warns; the declaration only marks the phase declared)' \
  && ! printf '%s\n' "$ec_im" | grep -q 'barrier' \
  && ok "slice new --depends-on on a review slice prints the barrier advice; on an implementation slice none" \
  || bad "the barrier advice is wrong -- review: $ec_rv / implementation: $ec_im"
# (c) NC-6 and NC-9: route prints the kind's playbook (the absolute path of a file that ships), wave.md beside it when plan.md has ## Wave,
# writer.md when it has ## Writer (the operator asked; a [writer] table alone adds nothing), and no advice on a plan's form: claims in any form, or none.
ec_bad=""
for k in 2:fix 3:research 4:qa 5:docs 6:co-work; do ec a slice new --phase P1 --slice "S${k%%:*}" --name "${k#*:}" --kind "${k#*:}" --order 20 >/dev/null || ec_bad="$ec_bad [new $k]"; done
EP="$ECW/a/.sikstack/works/phases/active/P1/slices"
printf '# plan\n\n## Goal\n\nx\n' > "$EP/P1.S1/plan.md"
printf '# plan\n\n## Claims and contracts\n\n- x\n- Unchanged: none -- a toy\n\n## Wave\n\n- set\n' > "$EP/P1.S2/plan.md"
printf '# plan\n\n## Goal\n\nx\n' > "$EP/P1.S3/plan.md"
printf '# plan\n\n## Goal\n\nx\n\n## Writer\n\n- the runbook\n' > "$EP/P1.S5/plan.md"
printf '\n[writer]\ntool = "agy"\n' >> "$ECW/a/.sikstack/config.toml"
for pair in P1.S2:fix P1.S3:investigation P1.S8:review P1.S4:verify P1.DECOMP:decompose; do
  sid=${pair%%:*}; pb=${pair#*:}; out=$(ec a route "$sid")
  ec_pb=$(printf '%s\n' "$out" | sed -n 's/^playbook=//p' | head -1)
  case $ec_pb in /*/skills/do-whole-phase/playbooks/$pb.md) ;; *) ec_bad="$ec_bad [$sid playbook not an absolute path: $ec_pb]" ;; esac
  test -f "$ec_pb" && cmp -s "$ec_pb" "$PLUGIN/skills/do-whole-phase/playbooks/$pb.md" || ec_bad="$ec_bad [$sid playbook does not open: $ec_pb]"
done
ec_cw=$(ec a route P1.S6); ec_fix=$(ec a route P1.S2); ec_s1=$(ec a route P1.S1); ec_rs=$(ec a route P1.S3); ec_qa=$(ec a route P1.S4)
printf '%s\n' "$ec_cw" | grep -qx 'playbook=none (co-work runs inline on the orchestrator: the design-cowork skill)' || ec_bad="$ec_bad [co-work: $ec_cw]"
for k in S1:implementation S5:docs; do o=$(ec a route "P1.${k%%:*}"); printf '%s\n' "$o" | grep -qx "playbook=none (${k#*:}: no playbook; the plan and its phase are the brief)" || ec_bad="$ec_bad [${k#*:}: $o]"; done
ec_wv=$(printf '%s\n' "$ec_fix" | sed -n 's/^playbook=//p' | tail -1)
[ "$(printf '%s\n' "$ec_fix" | grep -c '^playbook=')" = 2 ] && case $ec_wv in /*/skills/do-whole-phase/playbooks/wave.md) test -f "$ec_wv" ;; *) false ;; esac || ec_bad="$ec_bad [wave: $ec_fix]"
[ "$(printf '%s\n' "$ec_s1" | grep -c '^playbook=')" = 1 ] || ec_bad="$ec_bad [no wave, no writer: $ec_s1]"
ec_s5=$(ec a route P1.S5); ec_wr=$(printf '%s\n' "$ec_s5" | sed -n 's/^playbook=//p' | tail -1)
[ "$(printf '%s\n' "$ec_s5" | grep -c '^playbook=')" = 2 ] && case $ec_wr in /*/skills/do-whole-phase/playbooks/writer.md) test -f "$ec_wr" ;; *) false ;; esac || ec_bad="$ec_bad [writer: $ec_s5]"
for o in "$ec_s1" "$ec_fix" "$ec_rs" "$ec_qa"; do printf '%s\n' "$o" | grep -q '^advice:' && ec_bad="$ec_bad [advice where none: $o]"; done
python3 - "$PLUGIN" <<'PY' || ec_bad="$ec_bad [the map misses a kind]"
import re, sys
from pathlib import Path
root = Path(sys.argv[1]); sys.path.insert(0, str(root / "adapters/claude_code"))
kinds = set(re.findall(r'"([a-z-]+)"', re.search(r"^SLICE_KINDS = \{(.*)\}$", (root / "scripts/wf_model.py").read_text(), re.M).group(1)))
src = (root / "adapters/claude_code/adapter_route.py").read_text()
table = re.search(r"^PLAYBOOKS = \{(.*?)\}$", src, re.M | re.S).group(1)
assert kinds == set(re.findall(r'"([a-z-]+)":', table)), (kinds, table)
for name in set(re.findall(r'"([a-z]+\.md)"', table)) | {"wave.md", "writer.md"}:
    assert (root / "skills/do-whole-phase/playbooks" / name).is_file(), name
assert sorted(p.name for p in (root / "skills/do-whole-phase/playbooks").glob("*.md")) == sorted(set(re.findall(r'"([a-z]+\.md)"', table)) | {"wave.md", "writer.md"})
PY
[ -z "$ec_bad" ] && ok "route prints playbook= for every kind (the absolute path of a file this plugin ships, so a plain Bash or Read opens it; co-work, implementation and docs none; every playbook named once), wave.md beside it when plan.md has ## Wave (writer.md when plan.md has ## Writer, never from a [writer] table alone), and no advice line on any plan (an implementation plan without ## Claims and contracts included)" \
  || bad "route's playbook lines are wrong --$ec_bad"
# (d) NC-5: a pending slice, then an open acceptance gate: next's stop lines say stop, and how the gate clears.
ec a slice start P1.S1 >/dev/null; ec a slice status P1.S1 pending --stop-kind decision --on-words "pick one" >/dev/null
ec_p=$(ec a next); ec a slice status P1.S1 in_progress >/dev/null
ec_ws g; ec g phase new --phase P1 --name G --objective o >/dev/null; ec g gate P1 require >/dev/null; ec g slice start P1.DECOMP >/dev/null
ec g gate P1 open --walkthrough "open the page" >/dev/null; ec_g=$(ec g next)
printf '%s\n' "$ec_p" | grep -qx "WAITING ON OPERATOR: slice P1.S1 is pending \[~\] -- operator co-work needed (validation or an operator-run action) -- stop: start, finish or advance nothing until the operator's words clear it" \
  && printf '%s\n' "$ec_g" | grep -q "^acceptance_gate=open (requested_at=.*) -- the operator must walk what the phase made before this phase's review can pass -- relay the walkthrough; it clears with gate P1 clear --words \"<their words>\", never phase status$" \
  && printf '%s\n' "$ec_g" | grep -q '^WAITING ON OPERATOR: phase P1 is pending .* -- stop: start, finish or advance nothing' \
  && ok "next's WAITING ON OPERATOR line says stop until the operator's words clear it, and an open gate's line says relay the walkthrough and clear it with gate clear --words, never phase status" \
  || bad "next's stop lines are wrong -- $(printf '%s\n' "$ec_p" "$ec_g" | grep -E '^(WAITING|acceptance_gate)')"
# (e) NC-10: a decomposition's finish names the undeclared gate and a Branches: line with no recorded branch; once
# both are declared, neither line.
ec_ws d; ec d phase new --phase P1 --name D --objective o >/dev/null
printf '# Intent\n\n- **Branches:** feat/d\n' >> "$ECW/d/.sikstack/works/phases/active/P1/intent.md"
ec d slice start P1.DECOMP >/dev/null; ec_d1=$(ec d slice finish P1.DECOMP --outcome cut)
ec_ws e; ec e phase new --phase P1 --name E --objective o >/dev/null
printf '# Intent\n\nBranches: feat/e\n' >> "$ECW/e/.sikstack/works/phases/active/P1/intent.md"
ec e gate P1 require >/dev/null; ec e pr branch P1 --name feat/e >/dev/null
ec e slice start P1.DECOMP >/dev/null; ec_d2=$(ec e slice finish P1.DECOMP --outcome cut)
ec_ws f; ec f phase new --phase P1 --name F --objective o >/dev/null; ec f gate P1 waive --note "nothing visible" >/dev/null
ec f slice start P1.DECOMP >/dev/null; ec_d3=$(ec f slice finish P1.DECOMP --outcome cut)
printf '%s\n' "$ec_d1" | grep -qx 'advice: the acceptance gate is undeclared: sikstack gate P1 require | waive --note "why" (neither, for a phase that changes no product file and writes nothing outside this machine)' \
  && printf '%s\n' "$ec_d1" | grep -qx 'advice: intent.md names Branches: but no PR branch is recorded: sikstack pr branch P1 --name <b>' \
  && ! printf '%s\n' "$ec_d2" | grep -qE '^advice: (the acceptance gate|intent.md)' && ! printf '%s\n' "$ec_d3" | grep -q '^advice:' \
  && ok "slice finish on a decomposition advises an undeclared gate and a Branches: line with no recorded branch; none once the gate is required (or waived) and the branch recorded, or with no Branches: line" \
  || bad "the decomposition's finish advice is wrong -- $ec_d1 / $ec_d2 / $ec_d3"
# (f) NC-14: pr check reads the branch's commits as well as the body: a workspace id or path in a subject or body is a
# leak= naming the commit (a fail), a Co-Authored-By trailer where the convention forbids one is trailer=forbidden (a
# fail), and a branch whose tree holds .sikstack is tracked_workspace= (a fail); a clean branch passes.
ec_ws c; EG="$ECW/c"; egit() { git -C "$EG" "$@"; }
printf '## Summary\n\nAdds a line.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne line.\n\n## Why\n\nIt was asked.\n\n## Related issue\n\nNone.\n' > "$ECW/body.md"
{ egit switch -qc feat/clean main && echo a > "$EG/a.txt" && egit add a.txt && egit commit -qm "feat: add a" \
  && egit switch -qc feat/leak main && echo b > "$EG/b.txt" && egit add b.txt && egit commit -qm "fix: the parser per P12.S3" -m "Notes moved out of .sikstack/works." \
  && egit switch -qc feat/trail main && echo c > "$EG/c.txt" && egit add c.txt && egit commit -qm "feat: add c" -m "Co-Authored-By: Someone <x@example.invalid>" \
  && egit switch -qc feat/tracked main && egit add -f .sikstack && egit commit -qm "chore: add notes" && egit switch -q main; } > "$ECW/c.git.txt" 2>&1 || bad "pr check commits: the fixture branches failed -- $(tail -3 "$ECW/c.git.txt")"
ec_leak_sha=$(egit rev-parse --short=7 feat/leak)
ec_c0=$(ec c pr check --body "$ECW/body.md" --branch feat/clean); ec_c0_rc=$?
ec_c1=$(ec c pr check --body "$ECW/body.md" --branch feat/leak); ec_c1_rc=$?
ec_c2=$(ec c pr check --body "$ECW/body.md" --branch feat/trail); ec_c2_rc=$?
ec c repo convention --confirm --text "type(scope): summary" --trailers forbidden >/dev/null
ec_c3=$(ec c pr check --body "$ECW/body.md" --branch feat/trail); ec_c3_rc=$?
ec_c4=$(ec c pr check --body "$ECW/body.md" --branch feat/tracked); ec_c4_rc=$?
[ "$ec_c0_rc" = 0 ] && printf '%s\n' "$ec_c0" | grep -qx 'commits=1 read' && printf '%s\n' "$ec_c0" | grep -qx 'pr_check=pass' \
  && [ "$ec_c1_rc" = 1 ] && printf '%s\n' "$ec_c1" | grep -qx "leak=slice_id:P12.S3 (commit $ec_leak_sha)" && printf '%s\n' "$ec_c1" | grep -qx "leak=workspace_path:.sikstack (commit $ec_leak_sha)" && printf '%s\n' "$ec_c1" | grep -qx 'pr_check=fail' \
  && [ "$ec_c2_rc" = 0 ] && ! printf '%s\n' "$ec_c2" | grep -q '^trailer=' && printf '%s\n' "$ec_c2" | grep -qx 'pr_check=pass' \
  && [ "$ec_c3_rc" = 1 ] && printf '%s\n' "$ec_c3" | grep -qx "trailer=forbidden (commit $(egit rev-parse --short=7 feat/trail)): the repo's convention forbids Co-Authored-By trailers" && printf '%s\n' "$ec_c3" | grep -qx 'pr_check=fail' \
  && [ "$ec_c4_rc" = 1 ] && printf '%s\n' "$ec_c4" | grep -q '^tracked_workspace=.sikstack ' && printf '%s\n' "$ec_c4" | grep -qx 'pr_check=fail' \
  && ok "pr check reads the branch's commits: a slice id and a .sikstack path in a commit are leak= lines naming it, a Co-Authored-By trailer fails only where the convention forbids it, a tree holding .sikstack is tracked_workspace=; a clean branch passes" \
  || bad "pr check's commit scan is wrong (rc $ec_c0_rc/$ec_c1_rc/$ec_c2_rc/$ec_c3_rc/$ec_c4_rc) -- $ec_c0 // $ec_c1 // $ec_c3 // $ec_c4"
# ---------------------------------------------------------------------------
echo "== Test 51: the move notice (0.25.0) -- the SessionStart hook of an installed copy prints the four move steps once when its sikstack marketplace is a GitHub repo other than sikstack/sikstack (a github source or a github.com git URL), and nothing for sikstack/sikstack (any case), a local path, no known_marketplaces.json, a compaction, or a dev checkout; that copy holds only hooks/ and contract.md, and inside a workspace it prints the card, its caps falling back to numbers equal to the table's hook kind, while a full copy reads the table =="
newtmp MV
MVC="$MV/cfg"; MVP="$MVC/plugins/cache/sikstack/sikstack/0.25.0"
mkdir -p "$MVP" "$MV/none" && cp -R "$PLUGIN/hooks" "$MVP/hooks" && cp "$PLUGIN/contract.md" "$MVP/contract.md"
mv_known() { printf '{"sikstack": {"source": %s, "installLocation": "%s/plugins/marketplaces/sikstack"}}\n' "$1" "$MVC" > "$MVC/plugins/known_marketplaces.json"; }
mv_hook() { printf '{"source":"%s","cwd":"%s"}' "${2:-startup}" "$MV/none" | env -u CLAUDE_PROJECT_DIR -u CLAUDE_PLUGIN_DATA CLAUDE_CONFIG_DIR="$MVC" python3 "$1/hooks/session_start.py"; }
mv_steps() { printf '%s\n' "$1" | grep -c -x -e '  claude plugin uninstall sikstack@sikstack --keep-data' -e '  claude plugin marketplace remove sikstack' \
  -e '  claude plugin marketplace add sikstack/sikstack' -e '  claude plugin install sikstack@sikstack'; }
mv_known '{"source": "github", "repo": "acme/old-home"}'; mv_old=$(mv_hook "$MVP"); mv_dev=$(mv_hook "$PLUGIN"); mv_cmp=$(mv_hook "$MVP" compact)
mv_resume=$(mv_hook "$MVP" resume)
mv_known '{"source": "git", "url": "https://github.com/acme/old-home.git"}'; mv_git=$(mv_hook "$MVP")
mv_known '{"source": "github", "repo": "sikstack/sikstack"}'; mv_home=$(mv_hook "$MVP")
mv_known '{"source": "github", "repo": "SikStack/SikStack"}'; mv_case=$(mv_hook "$MVP")
mv_known '{"source": "git", "url": "git@github.com:sikstack/sikstack.git"}'; mv_ssh=$(mv_hook "$MVP")
mv_known "{\"source\": \"directory\", \"path\": \"$MV/checkout\"}"; mv_dir=$(mv_hook "$MVP")
rm -f "$MVC/plugins/known_marketplaces.json"; mv_none=$(mv_hook "$MVP")
mv_quiet=0; for o in "$mv_dev" "$mv_cmp" "$mv_home" "$mv_case" "$mv_ssh" "$mv_dir" "$mv_none"; do
  printf '%s\n' "$o" | grep -q 'sikstack moved' && mv_quiet=$((mv_quiet + 1)); done
[ "$(mv_steps "$mv_old")" = 4 ] && [ "$(printf '%s\n' "$mv_old" | grep -c '^sikstack moved: ')" = 1 ] \
  && [ "$(mv_steps "$mv_git")" = 4 ] && [ "$(mv_steps "$mv_resume")" = 4 ] \
  && printf '%s\n' "$mv_old" | head -1 | grep -q '^sikstack is installed, but no .sikstack/ workspace is here' \
  && ! printf '%s\n' "$mv_old" | grep -q 'acme' && [ "$mv_quiet" = 0 ] \
  && [ "$(printf '%s\n' "$mv_home" | grep -c '')" = 1 ] && [ "$(printf '%s\n' "$mv_dev" | grep -c '')" = 1 ] \
  && ok "the move notice: an installed copy on another GitHub marketplace (a github source, a github.com git URL; startup and resume) prints the four steps once after its line; sikstack/sikstack (github, any case, or its SSH URL), a local path, no known_marketplaces.json, a compaction and a dev checkout print nothing more" \
  || bad "the move notice -- old=[$mv_old] git=[$(mv_steps "$mv_git")] resume=[$(mv_steps "$mv_resume")] quiet-but-printed=$mv_quiet home=[$mv_home] dev=[$mv_dev]"
# That copy holds only hooks/ and contract.md: a layout the hook survives (the card is the session's contract, and a
# failed import never costs it). Inside a workspace it prints the card, its caps fall back to FALLBACK_CAPS, which
# equal the table's hook kind; a full copy reads the table (a copy whose table says 12,000 moves its caps with it).
mkdir -p "$MV/ws/.sikstack" "$MV/full/scripts" && cp -R "$PLUGIN/hooks" "$MV/full/hooks" && cp "$PLUGIN/contract.md" "$MV/full/contract.md"
sed 's/^HOOK_OUTPUT = Cap("hook_output", "characters", 10_000,/HOOK_OUTPUT = Cap("hook_output", "characters", 12_000,/' "$PLUGIN/scripts/wf_caps.py" > "$MV/full/scripts/wf_caps.py"
mv_card=$(printf '{"source":"startup","cwd":"%s"}' "$MV/ws" | env -u CLAUDE_PROJECT_DIR -u CLAUDE_PLUGIN_DATA CLAUDE_CONFIG_DIR="$MVC" python3 "$MVP/hooks/session_start.py" 2>&1); mv_card_rc=$?
mv_caps() { (cd "$MV" && python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import session_start as s; print(*'"$2"')' "$1/hooks" 2>&1); }
mv_table=$(python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import wf_caps as c; print(c.HOOK_OUTPUT.soft, c.HOOK_OUTPUT.hard)' "$PLUGIN/scripts")
mv_ho=$(mv_caps "$MVP" "(s.CARD_MAX, s.HOOK_CAP)"); mv_fb=$(mv_caps "$PLUGIN" s.FALLBACK_CAPS); mv_tdev=$(mv_caps "$PLUGIN" "(s.CARD_MAX, s.HOOK_CAP)")
mv_full=$(mv_caps "$MV/full" "(s.CARD_MAX, s.HOOK_CAP)")
[ "$mv_card_rc" = 0 ] && [ "$mv_card" = "$(cat "$PLUGIN/contract.md")

$(python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import session_start as s; print(s.START_LINE)' "$PLUGIN/hooks")" ] \
  && [ -n "$mv_table" ] && [ "$mv_fb" = "$mv_table" ] && [ "$mv_ho" = "$mv_table" ] && [ "$mv_tdev" = "$mv_table" ] && [ "$mv_full" = "6000 12000" ] \
  && ok "a copy holding only hooks/ and contract.md prints the card inside a workspace (no traceback), its caps falling back to FALLBACK_CAPS ($mv_fb), equal to the table's hook kind ($mv_table); a full copy reads the table ($mv_tdev, and $mv_full from a table saying 12,000)" \
  || bad "the hook without scripts/ -- rc=$mv_card_rc card=[$(printf '%s\n' "$mv_card" | tail -3)] table=[$mv_table] fallback=[$mv_fb] hooks-only=[$mv_ho] dev=[$mv_tdev] full=[$mv_full]"

echo "== Test 52: the writer (0.30.0, on request since 0.35.0) -- sikstack-adapter write against a fake agy (tests/writer_test.py: success, no [writer], agy missing, empty, denied, cut, non-zero exit, a refused --model, the temp folder gone, a 200 KB input on stdin, a good reply that talks about models, agy's model-selection errors, a 503 beside a model note, a cut stdout line, context in order and an oversize one refused, a hung agy killed by the backstop, a SIGTERM'd caller leaving no agy); a workspace whose config.toml holds [writer] still routes with no warning and checks clean; init's config.toml documents the table =="
python3 "$PLUGIN/tests/writer_test.py" "$PLUGIN" && ok "sikstack-adapter write: tests/writer_test.py (its lines above)" || bad "sikstack-adapter write: tests/writer_test.py failed (its FAIL lines above)"
newtmp WRT
mkhost "$WRT/repo" && printf '\n[writer]\ntool = "agy"\nmodel = "gemini-4-hydrogen-high"\ntimeout = 300\n' >> "$WRT/repo/.sikstack/config.toml"
wr_route=$(cd "$WRT/repo" && python3 "$ADP" route 2>&1); wr_route_rc=$?
wr_check=$(cd "$WRT/repo" && python3 "$ENG" check --no-rebuild 2>&1); wr_check_rc=$?
[ "$wr_route_rc" = 0 ] && ! printf '%s\n' "$wr_route" | grep -q '^warning=' && [ "$wr_check_rc" = 0 ] \
  && grep -q '^# \[writer\]' "$PLUGIN/templates/config.toml" \
  && ok "a config.toml holding [writer]: route exits 0 with no warning= line, check --no-rebuild passes; the template documents [writer]" \
  || bad "[writer] beside the route rows -- route rc=$wr_route_rc [$wr_route] check rc=$wr_check_rc [$wr_check]"
