# tests/smoke/18-commits-core-flow.sh: commits and the core flow. Tests 25 26.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 25: a linked checkout's waiting-commit record and update, against the local fake sikstack -- next prints commits_waiting= (the done slices finished since the link with no committed_at, in finish order; none for one done before the link); mark-committed records it in slice.json (synced to sikstack), refuses a slice not done and local mode with nothing written, and leaving done clears it; review records a passing REVIEW itself; local mode prints no line and writes no field; --update on a linked checkout leaves changed works/ files unchanged and uncommitted and prints the update's own paths to stage, never add -A; --to-multi-repo refuses a linked install =="
wc_t0=$(date +%s)
newtmp WCW; WCX="$WCW/xdg"; WCA="$WCW/a"; WCL="$WCW/local"
wc() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$WCX" python3 "$ENG" "$@" ) 2>&1; }
wc_install() { { mkhost "$1" \
  && git -C "$1/.sikstack" config user.email smoke@example.invalid && git -C "$1/.sikstack" config user.name smoke \
  && git -C "$1/.sikstack" add -A && git -C "$1/.sikstack" commit -q --allow-empty -m install; } > "$1.setup.txt" 2>&1 || bad "commit-record probe: the install of $1 failed -- $(tail -3 "$1.setup.txt")"; }
# wc_seed <host>: P1 with its DECOMP done (and committed, as every pre-link slice is) and two declared slices open.
wc_seed() { { wc "$1" phase new --phase P1 --name One --objective toy && wc "$1" slice start P1.DECOMP \
  && wc "$1" slice new --phase P1 --slice P1.S1 --name one --depends-on none && wc "$1" slice new --phase P1 --slice P1.S2 --name two --depends-on none \
  && wc "$1" slice finish P1.DECOMP --outcome cut && git -C "$1/.sikstack" add -A && git -C "$1/.sikstack" commit -qm seed; } > "$1.seed.txt" 2>&1 \
  || bad "commit-record probe: the seed of $1 failed -- $(tail -3 "$1.seed.txt")"; }
wc_install "$WCA"; wc_install "$WCL"; wc_seed "$WCA"; wc_seed "$WCL"
WCK="record-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
printf '%s\n' "$WCK" > "$WCW/key"; chmod 600 "$WCW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$WCW/fake" --port-file "$WCW/port" --key-file "$WCW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$WCW/fake.txt" 2>&1 &
WC_PID=$!
for _ in $(seq 1 100); do [ -s "$WCW/port" ] && break; sleep 0.1; done
WCS="http://127.0.0.1:$(cat "$WCW/port" 2>/dev/null)"
sleep 1  # a second boundary: the link's stamp falls after the seed's finish
printf '%s\n' "$WCK" | ( cd "$WCA" && XDG_CONFIG_HOME="$WCX" python3 "$ENG" link "$WCS/projects/proj-1" --paste-key ) > "$WCW/link.txt" 2>&1 || bad "commit-record probe: the link failed -- $(tail -2 "$WCW/link.txt")"
WCJ="$WCA/.sikstack/works/phases/active/P1/slices"
wc_has() { python3 -c 'import json, sys; print("yes" if "committed_at" in json.load(open(sys.argv[1])) else "no")' "$WCJ/$1/slice.json"; }
wc_cloud_has() { python3 - "$WCS" "$1" <<'PY'
import base64, http.client, json, sys
from urllib.parse import urlparse, quote
u = urlparse(sys.argv[1]); conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
conn.request("GET", "/_fake/file?path=" + quote(sys.argv[2])); resp = conn.getresponse()
print("yes" if resp.status == 200 and "committed_at" in json.loads(base64.b64decode(json.loads(resp.read())["content"])) else "no")
PY
}
# (a) the done-before-link DECOMP never waits; a slice finished since waits until mark-committed records it.
wc_n0=$(wc "$WCA" next | grep '^commits_waiting=')
# 0.24.0: a linked checkout's next says the workflow takes no commit (its history is sikstack's) and what records a
# slice's product commit instead; local mode prints no such line.
wc_wf=$(wc "$WCA" next | grep -cx "workflow_commits=none -- sikstack's revisions are the workflow's history; product commits are unchanged; after a slice's product commit run mark-committed <slice> (a slice finished with no product file uncommitted is recorded at its finish)")
wc_wl=$(wc "$WCL" next | grep -c '^workflow_commits=')
[ "$wc_wf" = 1 ] && [ "$wc_wl" = 0 ] && ok "a linked checkout's next prints workflow_commits=none with what records a product commit (mark-committed); local mode prints none" \
  || bad "the workflow_commits= line is wrong (linked $wc_wf, local $wc_wl) -- $(wc "$WCA" next | head -8)"
# An uncommitted product file at the finish: the slice waits for its commit (a finish with none records it, below).
printf 'x\n' > "$WCA/app.txt"
wc "$WCA" slice start P1.S1 >/dev/null; wc "$WCA" slice finish P1.S1 --outcome one >/dev/null
wc_n1=$(wc "$WCA" next | grep '^commits_waiting='); wc_h1=$(wc_has P1.S1)
wc_t1=$(tree_sha "$WCA/.sikstack/works"); wc_o2=$(wc "$WCA" mark-committed P1.S1 P1.S2); wc_rc2=$?; wc_t2=$(tree_sha "$WCA/.sikstack/works")
wc_o3=$(wc "$WCA" mark-committed 1.S1); wc_rc3=$?
wc_n3=$(wc "$WCA" next | grep '^commits_waiting=')
[ "$wc_n0" = "commits_waiting=none" ] && [ "$wc_n1" = "commits_waiting=P1.S1" ] && [ "$wc_h1" = no ] \
  && [ "$wc_rc2" = 1 ] && printf '%s\n' "$wc_o2" | grep -q "P1.S2 is todo, not done" && [ "$wc_t1" = "$wc_t2" ] \
  && [ "$wc_rc3" = 0 ] && printf '%s\n' "$wc_o3" | grep -q "^P1.S1: committed_at=" && [ "$wc_n3" = "commits_waiting=none" ] \
  && [ "$(wc_has P1.S1)" = yes ] && [ "$(wc_cloud_has works/phases/active/P1/slices/P1.S1/slice.json)" = yes ] \
  && ok "a linked checkout's waiting commit: next lists a slice finished since the link (not the DECOMP done before it) in commits_waiting=, mark-committed refuses a slice not done with nothing written, then records committed_at (synced to sikstack) and the line reads none" \
  || bad "the linked waiting-commit record is wrong -- [$wc_n0] [$wc_n1] has=$wc_h1 rc=$wc_rc2/$wc_rc3 [$wc_n3] $(printf '%s' "$wc_o2" | head -2)"
# (b) leaving done clears the record (it waits again once done); a second finish keeps it; review records a REVIEW.
wc "$WCA" slice status P1.S1 in_progress >/dev/null; wc_h4=$(wc_has P1.S1); wc "$WCA" slice finish P1.S1 --outcome again >/dev/null
wc_n4=$(wc "$WCA" next | grep '^commits_waiting='); wc "$WCA" mark-committed P1.S1 >/dev/null; wc "$WCA" slice finish P1.S1 --outcome third >/dev/null
wc_n5=$(wc "$WCA" next | grep '^commits_waiting=')
rm "$WCA/app.txt"  # committed: P1.S2's finish finds nothing uncommitted and records it itself
{ wc "$WCA" slice start P1.S2 && wc "$WCA" slice finish P1.S2 --outcome two && wc "$WCA" mark-committed P1.S2 && wc "$WCA" gate P1 waive --note toy \
  && wc "$WCA" slice start P1.REVIEW && wc "$WCA" review P1 --verdict pass; } > "$WCW/review.txt" 2>&1; wc_rc6=$?
wc_n6=$(wc "$WCA" next | grep '^commits_waiting=')
[ "$wc_h4" = no ] && [ "$wc_n4" = "commits_waiting=P1.S1" ] && [ "$wc_n5" = "commits_waiting=none" ] && [ "$wc_rc6" = 0 ] \
  && [ "$wc_n6" = "commits_waiting=none" ] && [ "$(wc_has P1.REVIEW)" = yes ] \
  && grep -q '^P1.S2: committed_at=.* -- no product file is uncommitted' "$WCW/review.txt" && grep -q '^P1.S2: already marked' "$WCW/review.txt" \
  && ok "leaving done clears committed_at and the slice waits again once done; a second slice finish keeps it; a finish with no product file uncommitted records it itself (mark-committed then says already marked); review --verdict pass records the REVIEW's commit itself" \
  || bad "the record's lifecycle is wrong -- has=$wc_h4 [$wc_n4] [$wc_n5] rc=$wc_rc6 [$wc_n6] $(tail -2 "$WCW/review.txt")"
# (c) local mode: no line, no field; mark-committed is refused with nothing written.
wc "$WCL" slice start P1.S1 >/dev/null; wc "$WCL" slice finish P1.S1 --outcome one >/dev/null
wc_ln=$(wc "$WCL" next)
wc_t7=$(tree_sha "$WCL/.sikstack"); wc_o7=$(wc "$WCL" mark-committed P1.S1); wc_rc7=$?; wc_t8=$(tree_sha "$WCL/.sikstack")
! printf '%s\n' "$wc_ln" | grep -q 'commits_waiting' && ! grep -rq committed_at "$WCL/.sikstack/works" \
  && [ "$wc_rc7" = 1 ] && printf '%s\n' "$wc_o7" | grep -q "^mark-committed is for a linked checkout" && [ "$wc_t7" = "$wc_t8" ] \
  && ok "local mode: next prints no commits_waiting= line, no slice.json gains committed_at, and mark-committed is refused with nothing written" \
  || bad "local mode leaked the linked record -- rc=$wc_rc7 $(printf '%s\n' "$wc_ln" | grep commits_waiting) $(grep -rl committed_at "$WCL/.sikstack/works" | head -2)"
if grep -rqF "$WCK" "$WCA" "$WCL" "$WCW"/*.txt "$WCW/fake" 2>/dev/null; then bad "the workspace key leaked into the tree, the output or the request log"; fi
kill "$WC_PID" 2>/dev/null; wait "$WC_PID" 2>/dev/null
echo "commit-record test runtime: $(( $(date +%s) - wc_t0 ))s"
unset -f wc   # this test's wc() wrapper would shadow wc(1) for the tests after it

# ---------------------------------------------------------------------------
echo "== Test 26: the core flow -- a toy phase through the verbs that stay: phase and slice lifecycle, a section read and append, a typed stop that halts next and releases, the pass refused while the gate is required and uncleared, --waive needing --note, pr branch refusing a dirty switch, validate exiting 1 on a broken slice.json, the pass and the archive =="
# The pin a command rename must keep green: each verb is called only through its wrapper below, so a rename
# touches one line here. A fresh workspace (`sikstack init`) in its own repo; no other test's state is read.
newtmp CFT; CW="$CFT/ws"
mkws CW > "$CFT/install.txt" 2>&1 || bad "core flow: the fresh install failed"
CH="$CFT/ws"; cfg() { git -C "$CH" "$@"; }  # the product repo; CW is its .sikstack/
wf() { ( cd "$CW" && python3 "$ENG" "$@" 2>&1 ); }
wf_next() { wf next; }
wf_new_phase() { wf phase new "$@"; }
wf_new_slice() { wf slice new "$@"; }
wf_slice_start() { wf slice start "$1"; }
wf_slice_finish() { wf slice finish "$1" --outcome "$2"; }
wf_slice_status() { wf slice status "$@"; }
wf_section() { wf section "$@"; }
wf_gate_require() { wf gate "$1" require; }
wf_gate_waive() { wf gate "$1" waive "${@:2}"; }
wf_gate_open() { wf gate "$1" open --walkthrough "$2"; }
wf_gate_clear() { wf gate "$1" clear "${@:2}"; }
wf_review_pass() { wf review "$1" --verdict pass; }
wf_pr_branch() { wf pr branch "$1" --name "$2"; }
wf_check() { wf check --no-rebuild; }
wf_archive() { wf phase archive "$1"; }
cf_status() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["status"])' "$CW/works/phases/active/$1"; }
{ printf 'a\n' > "$CH/app.txt" && cfg add -A && cfg commit -qm base; } >/dev/null 2>&1 \
  || bad "core flow: the base commit failed"
# (1) the phase and slice lifecycle: a phase is made with DECOMP and REVIEW, a slice is made, started and finished with its outcome.
c1=$(wf_new_phase --phase P1 --name "Core" --objective "the core flow"); c1_rc=$?
c2=$(wf_slice_finish P1.DECOMP "planned"); c2_rc=$?
c3=$(wf_new_slice --phase P1 --slice P1.S1 --name "probe" --kind implementation --risk low); c3_rc=$?
c4=$(wf_slice_start P1.S1); c4_rc=$?; c4_st=$(cf_status P1/slices/P1.S1/slice.json)
[ "$c1_rc$c2_rc$c3_rc$c4_rc" = 0000 ] && [ -d "$CW/works/phases/active/P1/slices/P1.DECOMP" ] && [ -d "$CW/works/phases/active/P1/slices/P1.REVIEW" ] \
  && [ "$(cf_status P1/slices/P1.DECOMP/slice.json)" = done ] && [ "$c4_st" = in_progress ] \
  && grep -q '| planned |' "$CW/works/phases/active/P1/phase.md" \
  && ok "core flow: a new phase carries DECOMP and REVIEW; DECOMP finishes with its outcome in the ## Slices row; a new slice starts in_progress" \
  || bad "core flow: phase and slice lifecycle broke (rc $c1_rc/$c2_rc/$c3_rc/$c4_rc, S1 $c4_st) -- $c1 / $c2 / $c3 / $c4"
# (2) a section read and an append, one section at a time.
c5=$(wf_section P1 Now); c5_rc=$?
c6=$(printf -- '- core: a settled point\n' | wf_section P1 Decisions --append --file /dev/stdin); c6_rc=$?
c7=$(wf_section P1 Decisions); c7_rc=$?
[ "$c5_rc$c6_rc$c7_rc" = 000 ] && [ "$(printf '%s\n' "$c5" | head -1)" = '## Now' ] && ! printf '%s\n' "$c5" | grep -q '^## Decisions' \
  && printf '%s\n' "$c7" | grep -qx -- '- core: a settled point' && grep -qx -- '- core: a settled point' "$CW/works/phases/active/P1/phase.md" \
  && ok "core flow: section reads one section (## Now alone) and appends an entry that the next read and phase.md both show" \
  || bad "core flow: the section read or append broke (rc $c5_rc/$c6_rc/$c7_rc) -- $c5 / $c6 / $c7"
# (3) a typed stop: bare or half-typed is refused; typed, next prints WAITING ON OPERATOR and no dispatchable slice; leaving pending releases it.
c8b=$(wf_slice_status P1.S1 pending); c8b_rc=$?; c8b_st=$(cf_status P1/slices/P1.S1/slice.json)
c8=$(wf_slice_status P1.S1 pending --stop-kind decision); c8_rc=$?; c8_st=$(cf_status P1/slices/P1.S1/slice.json)
c9=$(wf_slice_status P1.S1 pending --stop-kind decision --on-words "the operator picks one"); c9_rc=$?
c10=$(wf_next); c10_rc=$?
c11=$(wf_slice_status P1.S1 in_progress); c11_rc=$?
c12=$(wf_next)
[ "$c8b_rc" = 1 ] && [ "$c8b_st" = in_progress ] && [ "$c8_rc" = 1 ] && [ "$c8_st" = in_progress ] && [ "$c9_rc$c10_rc$c11_rc" = 000 ] \
  && printf '%s\n' "$c10" | grep -q '^WAITING ON OPERATOR: slice P1.S1 is pending' && printf '%s\n' "$c10" | grep -qx 'waiting_on_operator=P1.S1' \
  && printf '%s\n' "$c10" | grep -qx 'stop_kind=decision' && printf '%s\n' "$c10" | grep -qx 'on_words=the operator picks one' \
  && ! printf '%s\n' "$c10" | grep -q '^current_slice=' \
  && ! printf '%s\n' "$c12" | grep -q 'WAITING ON OPERATOR' && printf '%s\n' "$c12" | grep -qx 'current_slice=P1.S1' \
  && ok "core flow: a bare or half-typed pending stop is refused unwritten; a typed pending stop makes next print WAITING ON OPERATOR with its kind and words and no slice, and in_progress releases it" \
  || bad "core flow: the typed stop did not halt and release next (rc $c8b_rc/$c8_rc/$c9_rc/$c10_rc/$c11_rc) -- $c8 / $c10 / $c12"
c13=$(wf_slice_finish P1.S1 "did the probe"); c13_rc=$?
[ "$c13_rc" = 0 ] && [ "$(cf_status P1/slices/P1.S1/slice.json)" = done ] && grep -q '| did the probe |' "$CW/works/phases/active/P1/phase.md" \
  && ok "core flow: slice finish marks the slice done and lands its outcome in the ## Slices row" || bad "core flow: finishing P1.S1 broke (rc $c13_rc) -- $c13"
# (4) the pass is refused while the gate is required and not cleared; (5) gate waive without --note is refused.
c14=$(wf_gate_require P1); c14_rc=$?
c15=$(wf_slice_start P1.REVIEW); c16=$(wf_review_pass P1); c16_rc=$?
c17=$(wf_gate_waive P1); c17_rc=$?
pj_req=$(python3 -c 'import json,sys; a=json.load(open(sys.argv[1])).get("acceptance") or {}; print(a.get("required"), a.get("note"))' "$CW/works/phases/active/P1/phase.json")
[ "$c14_rc" = 0 ] && [ "$c16_rc" = 1 ] && printf '%s\n' "$c16" | grep -q 'requires operator acceptance and the gate is not cleared' \
  && [ "$(cf_status P1/phase.json)" != done ] \
  && ok "core flow: review --verdict pass is refused while the gate is required and uncleared, and the phase stays open" \
  || bad "core flow: the pass was not refused behind the required gate (rc $c14_rc/$c16_rc, phase $(cf_status P1/phase.json)) -- $c14 / $c16"
[ "$c17_rc" = 1 ] && printf '%s\n' "$c17" | grep -q 'gate P1 waive requires --note' && [ "$pj_req" = "True None" ] \
  && ok "core flow: gate waive without --note is refused and the gate stays required" \
  || bad "core flow: gate waive without --note was not refused (rc $c17_rc, acceptance $pj_req) -- $c17"
# (6) pr branch refuses a switch that would carry uncommitted tracked changes: the branch and phase.json stay as they were.
c18_h0=$(sha "$CW/works/phases/active/P1/phase.json"); printf 'b\n' >> "$CH/app.txt"
c18=$(wf_pr_branch P1 feat/core); c18_rc=$?
c18_br=$(cfg branch --show-current); c18_h1=$(sha "$CW/works/phases/active/P1/phase.json"); cfg checkout -q -- app.txt
[ "$c18_rc" = 1 ] && printf '%s\n' "$c18" | grep -q 'uncommitted tracked changes a switch would carry onto feat/core: app.txt' \
  && [ "$c18_br" = main ] && [ "$c18_h0" = "$c18_h1" ] && ! cfg rev-parse -q --verify refs/heads/feat/core >/dev/null \
  && ok "core flow: pr branch refuses a dirty tracked tree, cutting no branch and leaving phase.json byte-identical" \
  || bad "core flow: pr branch did not refuse the dirty switch (rc $c18_rc, on $c18_br) -- $c18"
# (7) validate exits 1 on a broken slice.json, and 0 again once it is restored.
c19_sj="$CW/works/phases/active/P1/slices/P1.S1/slice.json"; cp "$c19_sj" "$CFT/slice.json.keep"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d["status"]="no-such-status"; json.dump(d, open(sys.argv[1], "w"))' "$c19_sj"
c19=$(wf_check); c19_rc=$?
cp "$CFT/slice.json.keep" "$c19_sj"; c20=$(wf_check); c20_rc=$?
[ "$c19_rc" = 1 ] && printf '%s\n' "$c19" | grep -q '^Workflow validation failed' && printf '%s\n' "$c19" | grep -q 'no-such-status' \
  && [ "$c20_rc" = 0 ] && printf '%s\n' "$c20" | grep -q '^Workflow validation passed' \
  && ok "core flow: validate exits 1 naming a slice.json with an unknown status, and passes once it is restored" \
  || bad "core flow: validate did not catch the broken slice.json (rc $c19_rc, then $c20_rc) -- $(printf '%s\n' "$c19" | tail -3)"
# (8) the pass after the gate is opened and cleared with the operator's words (a clear without them is refused, nothing
# written; a waive with its note passes a second phase), then the archive.
c21=$(wf_gate_open P1 "walk the toy"); c21_rc=$?; c22=$(wf_next)
c23_h0=$(sha "$CW/works/phases/active/P1/phase.json"); c23n=$(wf_gate_clear P1 --note "walked it"); c23n_rc=$?; c23_h1=$(sha "$CW/works/phases/active/P1/phase.json")
c23=$(wf_gate_clear P1 --words "accept" --note "walked it"); c23_rc=$?
c23_w=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["acceptance"].get("words"))' "$CW/works/phases/active/P1/phase.json")
[ "$c23n_rc" = 1 ] && printf '%s\n' "$c23n" | grep -q -- "--words \"<the operator's literal words>\" is required" && [ "$c23_h0" = "$c23_h1" ] \
  && [ "$c23_rc" = 0 ] && [ "$c23_w" = accept ] \
  && ok "core flow: gate clear without --words is refused with phase.json byte-identical; with --words \"accept\" it records the words" \
  || bad "core flow: gate clear's words guard broke (rc $c23n_rc/$c23_rc, words $c23_w) -- $c23n / $c23"
c24=$(wf_slice_finish P1.REVIEW "reviewed"); c25=$(wf_review_pass P1); c25_rc=$?; c25_st=$(cf_status P1/phase.json)
c26=$(wf_archive P1); c26_rc=$?
[ "$c21_rc$c23_rc$c25_rc$c26_rc" = 0000 ] && printf '%s\n' "$c22" | grep -q '^WAITING ON OPERATOR: phase P1 is pending' \
  && [ "$c25_st" = done ] && [ ! -d "$CW/works/phases/active/P1" ] && ls -d "$CW"/works/phases/archived/*_P1_* >/dev/null 2>&1 \
  && ok "core flow: an open gate halts next; cleared, the pass sets the phase done and phase archive moves it to archived/" \
  || bad "core flow: the cleared pass or the archive broke (rc $c21_rc/$c23_rc/$c25_rc/$c26_rc, phase $c25_st) -- $c22 / $c25 / $c26"
c27=$( { wf_new_phase --phase P2 --name "Waived" --objective "a waived pass" && wf_slice_finish P2.DECOMP "planned" \
  && wf_gate_waive P2 --note "nothing the operator can see" && wf_slice_start P2.REVIEW && wf_slice_finish P2.REVIEW "reviewed" && wf_review_pass P2; } 2>&1 ); c27_rc=$?
c28=$(wf_check); c28_rc=$?
[ "$c27_rc" = 0 ] && [ "$(cf_status P2/phase.json)" = done ] && [ "$c28_rc" = 0 ] \
  && ok "core flow: a gate waived with its note passes the second phase, and the workspace validates after the archive" \
  || bad "core flow: the waived pass or the final validate broke (rc $c27_rc/$c28_rc) -- $(printf '%s\n' "$c27" | tail -3) / $c28"
