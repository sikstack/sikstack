# tests/smoke/07-items-scope-design.sh: items, scope, the design row. Tests 10k 10h 11 62 13.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 10k: agenda items (0.6.0) -- the dashboard beside backlog.md in works/ (0.8.0; the root copies an older engine left removed), no Deferred anywhere (an old stored deferred reads Proposed), an item's state on its own file (an older file read open and never rewritten), item references, all-or-none item commands, the auto-close, agenda-split =="
newtmp IKW; IK="$IKW/ws"; mkws IK >/dev/null 2>&1 || bad "items probe: fresh install failed"
ik() { ( cd "$IK" && python3 "$ENG" "$@" ); }
ikg() { git -C "$IK" -c user.email=smoke@example.invalid -c user.name=smoke "$@"; }
ik_tree() { ( cd "$IK" && find works -type f ! -name index.json ! -name state.json ! -name events.jsonl | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done ); }
ik_add() { ik agenda-item add "$1" --kind issue --author agent:smoke --source phase:P1 --body "$2" 2>&1 | sed -n 's/^added item \([^ ]*\) .*/\1/p'; }
ik_file() { ls "$IK/works/agenda/${1%%/*}/entries" | grep -- "-${1##*/}\.json$"; }   # an item ref's file name
ik_state() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get("state", "<absent>"), d.get("state_by", "-"))' "$IK/works/agenda/${1%%/*}/entries/$(ik_file "$1")"; }
# (a) walkthrough 1: check writes agenda.md beside backlog.md, both in works/ and neither at the root; the root copies
# an older engine (0.6.0 to 0.7.0) left are removed by check.
ik check >/dev/null 2>&1; ik_a0=$( [ -f "$IK/works/agenda.md" ] && [ -f "$IK/works/backlog.md" ] && [ ! -e "$IK/agenda.md" ] && [ ! -e "$IK/backlog.md" ] && echo ok )
printf '# Agenda\n\nan older engine wrote this\n' > "$IK/agenda.md"; printf '# Backlog\n\nan older engine wrote this\n' > "$IK/backlog.md"
ik check >/dev/null 2>&1; ik_a1=$?
[ "$ik_a0" = ok ] && [ "$ik_a1" -eq 0 ] && [ ! -e "$IK/agenda.md" ] && [ ! -e "$IK/backlog.md" ] && [ -f "$IK/works/agenda.md" ] && grep -qx '# Agenda' "$IK/works/agenda.md" \
  && grep -qx '# Backlog' "$IK/works/backlog.md" \
  && ok "check writes agenda.md beside backlog.md in works/ and neither at the root; the root copies an older engine left are removed by check" \
  || bad "the dashboards are not in works/, or a stale root agenda.md or backlog.md survived check -- [$ik_a0] rc=$ik_a1 $(ls "$IK" "$IK/works" | tr '\n' ' ')"
# (b) walkthrough 3: an older engine's item file (no state) lists open; check and agenda-show leave its bytes as they were.
ik agenda-add --id A1-ab --title "items" --author person:smoke >/dev/null 2>&1
ik_r1=$(ik_add A1-ab one); ik_r2=$(ik_add 1 two); ik_r3=$(ik_add A1 three)
ik_old=$(ik_file "$ik_r1")
( ikg init -q && ikg add -A && ikg commit -qm base ) >/dev/null 2>&1 || bad "items probe: the base commit failed"
ik check >/dev/null 2>&1; ik_show=$(ik agenda-show A1-ab 2>&1); ik_json=$(ik agenda-show 1 --json 2>&1)
[ -n "$ik_r3" ] && ! grep -q '"state"' "$IK/works/agenda/A1-ab/entries/$ik_old" && ikg diff --exit-code --quiet -- "works/agenda/A1-ab/entries/$ik_old" \
  && printf '%s\n' "$ik_show" | grep -qE "^- $ik_r1  open  issue  by agent:smoke  [0-9]{4}-[0-9]{2}-[0-9]{2}  \(phase:P1\)$" \
  && printf '%s\n' "$ik_show" | grep -qx 'items: 3 (3 open, 0 done, 0 dismissed)' \
  && [ "$(printf '%s\n' "$ik_json" | python3 -c 'import json,sys; print(" ".join(e["ref"] + ":" + e["state"] for e in json.load(sys.stdin)["entries"]))')" = "$ik_r1:open $ik_r2:open $ik_r3:open" ] \
  && ok "an item file with no state lists open (agenda-show: reference, state, kind, author, date, source; --json: ref and state), and check and agenda-show leave its bytes unchanged (git diff --exit-code)" \
  || bad "an item with no state is not read open or was rewritten -- $ik_r1 / $(printf '%s\n' "$ik_show" | head -4 | tr '\n' '|') / $(ikg diff --stat | tail -1)"
# (c) walkthrough 4: a refused item command is one line and writes nothing -- an unknown tail, an unknown agenda, a ref
# off the form, a done item done again, a bulk call with one bad ref; a tail two items share (after a merge) is refused
# naming both, and the full name still works.
ik_t0=$(ik_tree); ik_bad=""
for ik_c in "agenda-item done A1-ab/zzzz --author person:smoke" "agenda-item done A9-zz/${ik_r1##*/} --author person:smoke" \
    "agenda-item dismiss nonsense --author person:smoke" "agenda-item done $ik_r1 A1-ab/zzzz --author person:smoke" \
    "agenda-item reopen $ik_r2 --author person:smoke" "agenda-item done $ik_r1 --author nobody"; do
  ik $ik_c > "$IKW/c.txt" 2>&1; ik_rc=$?
  { [ "$ik_rc" -ne 0 ] && [ "$(grep -c '' "$IKW/c.txt")" = 1 ] && ! grep -q Traceback "$IKW/c.txt" && [ "$(ik_tree)" = "$ik_t0" ]; } || ik_bad="$ik_bad [$ik_c: rc=$ik_rc $(head -2 "$IKW/c.txt")]"
done
ik_twin="20200101T000000.000000Z-${ik_r2##*/}.json"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d["created_at"]="2020-01-01T00:00:00Z"; open(sys.argv[2],"w").write(json.dumps(d, indent=2)+"\n")' "$IK/works/agenda/A1-ab/entries/$ik_old" "$IK/works/agenda/A1-ab/entries/$ik_twin"
ik_t1=$(ik_tree); ik_amb=$(ik agenda-item done "$ik_r2" --author person:smoke 2>&1); ik_amb_rc=$?; ik_t2=$(ik_tree)
ik_full=$(ik agenda-item delete "A1/$ik_twin" --author person:smoke 2>&1); ik_full_rc=$?
[ -z "$ik_bad" ] && [ "$ik_amb_rc" -eq 1 ] && [ "$(printf '%s\n' "$ik_amb" | grep -c '')" = 1 ] && [ "$ik_t1" = "$ik_t2" ] \
  && printf '%s\n' "$ik_amb" | grep -qF "names 2 items of A1-ab: $ik_twin, $(ik_file "$ik_r2" | grep -v '^2020')" \
  && [ "$ik_full_rc" -eq 0 ] && [ ! -e "$IK/works/agenda/A1-ab/entries/$ik_twin" ] && [ "$(ik_tree | grep -c 'entries/')" = 3 ] \
  && ok "agenda-item refuses an unknown tail or agenda, a ref off the form, a wrong transition, a bad author and a bulk call with one bad ref in one line, nothing written; a tail two items share is refused naming both, and the full name deletes one" \
  || bad "an item reference or a refusal is wrong --$ik_bad / amb rc=$ik_amb_rc $ik_amb / full rc=$ik_full_rc $ik_full"
# (d) walkthrough 4: done and dismiss (brief agenda forms, a tail in capitals) rewrite only the named items' files, one
# event each; reopen puts one back; the agenda stays Open while an item is open.
ik_t3=$(ik_tree); ik_e0=$(grep -c '' "$IK/works/events.jsonl")
ik_d=$(ik agenda-item done "1/$(printf '%s' "${ik_r1##*/}" | tr '[:lower:]' '[:upper:]')" "A1/${ik_r2##*/}" --author agent:smoke 2>&1); ik_d_rc=$?
ik_changed=$(diff <(printf '%s\n' "$ik_t3") <(ik_tree) | sed -n 's/^> works\/agenda\/A1-ab\/entries\/\([^ ]*\) .*/\1/p' | LC_ALL=C sort | tr '\n' ' ')
ik_events=$(tail -n +"$((ik_e0 + 1))" "$IK/works/events.jsonl" | python3 -c 'import json,sys; print(" ".join(json.loads(l)["type"] for l in sys.stdin))')
ik_ro=$(ik agenda-item reopen "$ik_r2" --author person:smoke 2>&1)
[ "$ik_d_rc" -eq 0 ] && [ "$ik_d" = "$(printf 'done %s\ndone %s' "$ik_r1" "$ik_r2")" ] \
  && [ "$ik_changed" = "$(printf '%s\n' "$(ik_file "$ik_r1")" "$(ik_file "$ik_r2")" | LC_ALL=C sort | tr '\n' ' ')" ] \
  && [ "$ik_events" = "agenda_item_done agenda_item_done" ] && [ "$(ik_state "$ik_r1")" = "done agent:smoke" ] \
  && [ "$ik_ro" = "reopened $ik_r2" ] && [ "$(ik_state "$ik_r2")" = "open person:smoke" ] && [ "$(agenda_key "$IK" A1-ab status)" = open ] \
  && ik check >/dev/null 2>&1 \
  && ok "agenda-item done (1/<TAIL>, A1/<tail>) rewrites only the two named items' files (state, state_by), one agenda_item_done event each; reopen puts one back open; the agenda stays Open; check passes" \
  || bad "agenda-item done or reopen wrong -- rc=$ik_d_rc $ik_d / changed: $ik_changed / events: $ik_events / $ik_ro / $(ik_state "$ik_r2")"
# (e) walkthrough 5: the last open item done closes the agenda Solved, naming the counts; adding an item never reopens
# it (the listing shows its open item); an agenda whose items are all dismissed or deleted closes Dropped; an agenda
# with no items never closes by itself.
ik_s=$(ik agenda-item dismiss "$ik_r2" "$ik_r3" --author person:smoke 2>&1)
ik_sj=$(ik agenda --json | python3 -c 'import json,sys; r={x["id"]: x for x in json.load(sys.stdin)}["A1-ab"]; print(r["shown_status"], r["outcome"], r["items_open"])')
ik_ra=$(ik_add A1-ab four); ik_sl=$(ik agenda 2>&1 | grep '^A1-ab ')
ik agenda-add --id A2-cd --title "to drop" --author person:smoke >/dev/null 2>&1; ik_q1=$(ik_add A2-cd x); ik_q2=$(ik_add A2-cd y)
ik_dr=$(ik agenda-item dismiss "$ik_q1" --author person:smoke 2>&1; ik agenda-item delete "$ik_q2" --author person:smoke 2>&1)
ik agenda-add --id A3-ef --title "no items" --author person:smoke >/dev/null 2>&1; ik check >/dev/null 2>&1
ik_ev=$(grep -cE '"agenda_(solved|dropped)"' "$IK/works/events.jsonl")
[ "$ik_s" = "$(printf 'dismissed %s\ndismissed %s\nA1-ab is Solved: all items dealt with: 1 done, 2 dismissed' "$ik_r2" "$ik_r3")" ] \
  && [ "$ik_sj" = "Solved all items dealt with: 1 done, 2 dismissed 0" ] \
  && [ -n "$ik_ra" ] && printf '%s\n' "$ik_sl" | grep -qE '^A1-ab +Solved +items +\(4 items, 1 open\)$' && [ "$(agenda_key "$IK" A1-ab status)" = solved ] \
  && printf '%s\n' "$ik_dr" | grep -qx 'A2-cd is Dropped: every item dismissed or deleted' && [ "$(agenda_key "$IK" A2-cd status)" = dropped ] \
  && [ "$(agenda_key "$IK" A2-cd reason)" = "every item dismissed or deleted" ] && [ "$(agenda_key "$IK" A3-ef status)" = open ] && [ "$ik_ev" = 2 ] \
  && ok "the last open item dismissed after one done closes A1-ab Solved (all items dealt with: 1 done, 2 dismissed; agenda --json says so); a new item leaves it Solved with 1 open; dismiss then delete closes A2-cd Dropped (every item dismissed or deleted); A3-ef with no items stays Open; one event per close" \
  || bad "the auto-close is wrong -- $ik_s / $ik_sj / $ik_sl / $ik_dr / $(agenda_key "$IK" A3-ef status) events=$ik_ev"
# (f) walkthrough 6: agenda-split moves exactly the named items, files whole with their state, into a new agenda (Open
# for a person); refused for none; the agenda split from keeps the rest. A split of every item (P141) prints advice:
# and runs, the emptied agenda staying Open with none.
ik agenda-add --id A4-gh --title "to split" --author person:smoke >/dev/null 2>&1
ik_p1=$(ik_add A4-gh p); ik_p2=$(ik_add A4-gh q); ik_p3=$(ik_add A4-gh r)
ik agenda-item done "$ik_p2" --author agent:smoke >/dev/null 2>&1
ik_f2=$(ik_file "$ik_p2"); ik_f3=$(ik_file "$ik_p3"); ik_sha2=$(sha "$IK/works/agenda/A4-gh/entries/$ik_f2")
ik_t4=$(ik_tree)
ik_none=$(ik agenda-split A4-gh zzzz --title none --author person:smoke 2>&1); ik_none_rc=$?; ik_t5=$(ik_tree); ik_n5=$(ls "$IK/works/agenda" | tr '\n' ' ')
ik_sp=$(ik agenda-split 4 "${ik_p2##*/}" "$ik_f3" --title "split out" --author person:smoke --id A5-jk 2>&1); ik_sp_rc=$?
ik_a5=$(ls "$IK/works/agenda/A5-jk/entries" | tr '\n' ' '); ik_a5sha=$(sha "$IK/works/agenda/A5-jk/entries/$ik_f2")
ik_a5st=$(agenda_key "$IK" A5-jk status)/$(agenda_key "$IK" A5-jk proposed)
ik_all=$(ik agenda-split A5-jk "${ik_p2##*/}" "${ik_p3##*/}" --title all --author person:smoke --id A6-mn 2>&1); ik_all_rc=$?
[ "$ik_all_rc" -eq 0 ] && [ "$(printf '%s\n' "$ik_all" | grep -c '')" = 2 ] && printf '%s\n' "$ik_all" | head -1 | grep -q '^advice: agenda-split takes every item of A5-jk' \
  && printf '%s\n' "$ik_all" | tail -1 | grep -qx 'split 2 items of A5-jk into A6-mn: all' \
  && [ "$(ls "$IK/works/agenda/A6-mn/entries" | tr '\n' ' ')" = "$ik_f2 $ik_f3 " ] && [ -z "$(ls "$IK/works/agenda/A5-jk/entries")" ] \
  && [ "$(agenda_key "$IK" A5-jk status)" = open ] \
  && [ "$ik_none_rc" -eq 1 ] && [ "$ik_t4" = "$ik_t5" ] && [ "$ik_n5" = "A1-ab A2-cd A3-ef A4-gh " ] || ik_split_bad=1
[ -z "${ik_split_bad:-}" ] && [ "$ik_sp_rc" -eq 0 ] && [ "$ik_sp" = "split 2 items of A4-gh into A5-jk: split out" ] \
  && [ "$ik_a5" = "$ik_f2 $ik_f3 " ] && [ "$(ls "$IK/works/agenda/A4-gh/entries")" = "$(ik_file "$ik_p1")" ] \
  && [ "$ik_a5sha" = "$ik_sha2" ] && [ "$ik_a5st" = "open/<absent>" ] \
  && [ "$(agenda_key "$IK" A4-gh status)" = open ] && ik check >/dev/null 2>&1 \
  && ok "agenda-split moves exactly the named items (a tail and a full name) into A5-jk, Open for a person, each file whole with its state (byte-equal); A4-gh keeps the rest and stays Open; a split of none is refused in one line, nothing written; a split of every item of A5-jk prints advice: and moves both to A6-mn, A5-jk staying Open with none" \
  || bad "agenda-split wrong -- all rc=$ik_all_rc $ik_all / none rc=$ik_none_rc $ik_none / rc=$ik_sp_rc $ik_sp / $(ls "$IK/works/agenda/A5-jk/entries" 2>&1 | tr '\n' ' ')"
# (g) walkthrough 2: an Open agenda proposed back reads Proposed (stored open + proposed, out of the open order) and
# accept returns it; an older engine's stored `deferred` lists as Proposed and check passes, leaving it stored; no
# generated file and no listing names Deferred.
ik_pr=$(ik agenda-propose A4 --author person:smoke 2>&1); ik_pk=$(agenda_key "$IK" A4-gh status)/$(agenda_key "$IK" A4-gh proposed)
ik_po=$(ik agenda --json | python3 -c 'import json,sys; print([x["id"] for x in json.load(sys.stdin) if x["shown_status"] in ("Open", "In progress")])')
python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d.update(status="deferred", order=None); open(p,"w").write(json.dumps(d, indent=2)+"\n")' "$IK/works/agenda/A3-ef/agenda.json"
ik_c=$(ik check 2>&1); ik_c_rc=$?; ik_l=$(ik agenda 2>&1); ik_lj=$(ik agenda --json 2>&1); ik_sh=$(ik agenda-show A3-ef 2>&1)
ik_dg=$(cd "$IK" && /usr/bin/grep -ril deferred works/agenda.md works/backlog.md works/index.json works/state.json); ik_dl=$(printf '%s\n' "$ik_l" "$ik_lj" "$ik_sh" | grep -ci deferred)
ik_ac=$(ik agenda-accept A3-ef A4-gh 2>&1); ik_ac_rc=$?
[ "$ik_pr" = "proposed A4-gh: Proposed, out of the open order (sikstack agenda-accept A4-gh puts it back)" ] && printf '%s\n' "$ik_pk" | grep -q "^open/{'by': 'person:smoke', 'at': " \
  && ! printf '%s\n' "$ik_po" | grep -q A4-gh && [ "$ik_c_rc" -eq 0 ] && printf '%s\n' "$ik_l" | grep -qE '^A3-ef +Proposed +no items$' \
  && [ -z "$ik_dg" ] && [ "$ik_dl" = 0 ] && [ "$ik_ac_rc" -eq 0 ] && [ "$(agenda_key "$IK" A3-ef status)" = open ] && [ "$(agenda_key "$IK" A4-gh proposed)" = "<absent>" ] \
  && ok "agenda-propose moves an Open agenda back to Proposed (stored open + proposed, out of the open order); an older stored deferred lists as Proposed and passes check; no generated file and no listing names Deferred; agenda-accept returns both" \
  || bad "propose or the old deferred record wrong -- $ik_pr / $ik_pk / $ik_po / rc=$ik_c_rc / $(printf '%s\n' "$ik_l" | grep A3-ef) / grep: $ik_dg $ik_dl / $ik_ac"

# ---------------------------------------------------------------------------
echo "== Test 10h: v74 a read leaves the tree clean -- next, rebuild and validate on a committed install change no tracked file; a real change still moves the stamps =="
# Before v74 every rebuild rewrote state.json's updated_at and both index.json stamps, so a plain
# `next` dirtied the tree. The sleep makes a rewritten stamp differ from the committed one.
newtmp RCW; RC="$RCW/ws"; mkws RC >/dev/null 2>&1 || bad "read-clean probe: the fresh install failed"
rcw() { ( cd "$RC" && python3 "$ENG" "$@" ); }
rc_stamp() { python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["updated_at"])' "$RC/works/state.json" 2>/dev/null; }
( cd "$RC" && git init -q . >/dev/null 2>&1 && git add -A >/dev/null 2>&1 \
    && git -c user.email=smoke@example.invalid -c user.name=smoke commit -q --allow-empty -m "read-clean baseline" >/dev/null 2>&1 ) \
  || bad "read-clean probe: could not make the fixture a git repo"
sleep 1
for rc_cmd in next check "check --no-rebuild"; do rcw $rc_cmd >/dev/null 2>&1; done  # shellcheck disable=SC2086
rc_dirty=$(git -C "$RC" status --porcelain 2>&1)
[ -z "$rc_dirty" ] && ok "next, check and check --no-rebuild leave a committed install's tree clean (no stamp-only write)" \
  || bad "a read dirtied the tree -- $rc_dirty"
rc_before=$(rc_stamp); sleep 1
rcw phase new --name "Read clean probe" --objective "a real change" >/dev/null 2>&1
rc_after=$(rc_stamp); rc_dirty=$(git -C "$RC" status --porcelain 2>&1)
[ -n "$rc_before" ] && [ "$rc_before" != "$rc_after" ] && printf '%s\n' "$rc_dirty" | grep -q '^ M works/state.json$' && printf '%s\n' "$rc_dirty" | grep -q '^ M works/index.json$' \
  && ok "a real change (phase new) still rewrites state.json and index.json with a new stamp" \
  || bad "a real change did not move the stamps ($rc_before -> $rc_after) -- $rc_dirty"

# ---------------------------------------------------------------------------
echo "== Test 11: v41 phase scope -- the phase's boundary is read from git, advisory everywhere =="
# $F is the workspace; its product repo is $F/.. (FH). A phase created (it records the repo's HEAD), then one product
# file committed after it: the boundary is exactly that file, and nothing of .sikstack/.
FH=$(cd "$F/.." && pwd)
( cd "$F" && python3 "$ENG" phase new --phase P3 --name "Scope probe" --objective "probe the boundary" >/dev/null 2>&1 \
    && git add -A >/dev/null 2>&1 && git commit -qm "create P3" >/dev/null 2>&1 ) \
  || bad "phase scope probe: could not create and commit P3"
p3_created=$( cd "$FH" && git rev-parse HEAD 2>/dev/null )
mkdir -p "$FH/src" && printf 'print("probe")\n' > "$FH/src/probe.py"
( cd "$FH" && git add src >/dev/null 2>&1 && git commit -qm "P3 product change" >/dev/null 2>&1 ) \
  || bad "phase scope probe: could not commit the product change"
scope_out=$( cd "$F" && python3 "$ENG" phase scope P3 2>&1 ); scope_rc=$?
[ "$scope_rc" -eq 0 ] && printf '%s\n' "$scope_out" | grep -q "^creation_commit=$p3_created" \
  && printf '%s\n' "$scope_out" | grep -q "^  A src/probe.py$" \
  && ! printf '%s\n' "$scope_out" | grep -qE "^  [AMDR] \.sikstack/" \
  && ok "phase scope names the creation commit (the repo's HEAD at phase new) and the changed product file, and excludes .sikstack/" \
  || bad "phase scope did not print the boundary (rc=$scope_rc) -- $scope_out"
( cd "$F" && python3 "$ENG" phase scope P3 --json 2>/dev/null | python3 -c '
import json, sys
d = json.load(sys.stdin)
assert d["mode"] == "nested" and d["creation_commit"] == sys.argv[1] and d["commits"] == 1, d
assert {"status": "A", "path": "src/probe.py"} in d["files"], d
' "$p3_created" ) \
  && ok "phase scope --json parses and carries the same creation commit, mode and file list" \
  || bad "phase scope --json is not the same answer as the text form"
# F2: it prints the pathspec it read with, paste-ready after `--` (a guessed `.` would list works/), the same in
# --json and from the phase-less `phase scope --pathspec` that the read-code skill runs.
p3_spec=$(printf '%s\n' "$scope_out" | sed -n 's/^pathspec=//p')
p3_diff=$( cd "$FH" && eval "git diff --name-only $p3_created HEAD -- $p3_spec" 2>&1 )
p3_json=$( cd "$F" && python3 "$ENG" phase scope P3 --json 2>/dev/null | python3 -c 'import json, shlex, sys; print(json.load(sys.stdin)["pathspec"] == shlex.split(sys.argv[1]))' "$p3_spec" 2>&1 )
[ "$p3_spec" = ". ':(exclude).sikstack'" ] && [ "$p3_diff" = "src/probe.py" ] && [ "$p3_json" = True ] \
  && [ "$( cd "$F" && python3 "$ENG" phase scope --pathspec 2>&1 )" = "pathspec=$p3_spec" ] \
  && ok "phase scope prints pathspec=, which pasted after -- lists only the product file; --json and phase scope --pathspec carry the same value" \
  || bad "phase scope pathspec= missing or wrong (spec=$p3_spec json=$p3_json) -- $p3_diff"
nogit_py=$( command -v python3 )
nogit_scope=$( cd "$F" && PATH="/var/empty" "$nogit_py" "$ENG" phase scope P3 2>&1 ); nogit_rc=$?
[ "$nogit_rc" -eq 0 ] && printf '%s\n' "$nogit_scope" | grep -q "^phase scope: no git history readable in the host " \
  && ok "phase scope without git is advisory: the no-history line and exit 0" \
  || bad "phase scope failed or was silent without git (rc=$nogit_rc) -- $nogit_scope"

# ---------------------------------------------------------------------------
echo "== Test 62: words or code (0.47.0) -- phase scope --base/--head prints diff=words for prose, a Python comment or docstring, a shell comment, a JS/TS whole-line comment, a YAML # line or a JS/TS test file's plain-string title change and diff=code naming the files for code, a test, a string literal, a shell command, JSON, a \${} or .each title or a snapshot-keyed file's, a title another file, a twin or a snapshot folder names, a regex after ) } of yield or await that a division reading would desync, a // line in a template or JSX text, a # line in a block or quoted YAML scalar, a JS/TS or YAML directive, a --- | document, a JS/TS file the reader cannot follow, a mixed diff, an unparseable or non-UTF-8 file, a deleted docstring beside code, front matter, a test fixture, a here-document or quoted # line, a __doc__ reader, a shebang, a mode change, a range holding a merge, and code by structure (a Markdown line outside a paragraph: a fence, a heading with all of a Setext heading, indented code, a table, a link definition; a bold label, a <-led line, a template or command folder, an added or deleted file, a BOM or inexact --- first line, a doctest, a getdoc or __doc__ file's docstring, a comment after code or led by a directive, a # line in a multi-line \$'...') (tests/diff_kind_test.py, tests/diff_kind_js_test.py); --json carries it, no range prints none, a multi-repo host prints it in the repo's block =="
python3 "$PLUGIN/tests/diff_kind_test.py" "$PLUGIN" && ok "words or code: tests/diff_kind_test.py (its lines above)" || bad "words or code: tests/diff_kind_test.py failed (its FAIL lines above)"
python3 "$PLUGIN/tests/diff_kind_js_test.py" "$PLUGIN" && ok "words or code: tests/diff_kind_js_test.py (its lines above)" || bad "words or code: tests/diff_kind_js_test.py failed (its FAIL lines above)"

# ---------------------------------------------------------------------------
echo "== Test 62b: size advice (0.66.0) -- check warns once for a durable doc or part file over the read cap's near line (its size, the soft cap, the split layout), silent once split, exit 0; phase scope prints one note: size: line per changed product file over near or hard and one for a file trimmed under near, none for a lock, generated, vendored, minified, map, binary or deleted file, exit 0; --json carries them in notes, files unchanged; a multi-repo host names the repo path; a name git quotes (a Korean name, a quote, a backslash, a tab, a newline) gets its line in a single repo, a repo block and the host block (tests/size_advice_test.py) =="
python3 "$PLUGIN/tests/size_advice_test.py" "$PLUGIN" && ok "size advice: tests/size_advice_test.py (its lines above)" || bad "size advice: tests/size_advice_test.py failed (its FAIL lines above)"

# ---------------------------------------------------------------------------
echo "== Test 13: design-sign, the one design command left (2.0.0) -- the ten canvas commands are gone from --help; an empty --words and a missing design folder refuse with nothing written; a real sign-off records the words verbatim, the product repo's HEAD, the folder's last commit and its uncommitted paths in the slice folder, and a second one is appended; the retired canvas record on disk is read by nothing (check passes over a broken one); in a linked checkout it marks the slice's last recorded build on sikstack and prints it, and a mark that cannot be sent, or a build that cannot be the approved one, leaves the words recorded and one note =="
newtmp DS
mkhost "$DS/prod" || bad "design-sign probe: mkhost failed"
dw() { ( cd "$DS/prod/.sikstack" && python3 "$ENG" "$@" ); }
dw phase new --phase P1 --name design --objective design >/dev/null 2>&1 && dw slice new --phase P1 --slice P1.S1 --name look --kind co-work >/dev/null 2>&1 \
  || bad "design-sign probe: phase or slice new failed"
SO="$DS/prod/.sikstack/works/phases/active/P1/slices/P1.S1/design-signoff.json"
help_out=$(dw --help 2>&1)
gone=""
for c in design-init design-system design-open design-check design-canvas design-publish-plan design-preview design-readback design-close design-migrate; do
  printf '%s\n' "$help_out" | grep -q -- "$c\b" && gone="$gone $c"
done
[ -z "$gone" ] && printf '%s\n' "$help_out" | grep -q 'design-sign' \
  && ok "--help lists design-sign and none of the ten retired design commands" || bad "--help still lists:$gone"
e_out=$(dw design-sign --slice P1.S1 --words "  " --folder web/design 2>&1); e_rc=$?
mkdir -p "$DS/prod/web"
f_out=$(dw design-sign --slice P1.S1 --words "approved" --folder web/design 2>&1); f_rc=$?
x_out=$(dw design-sign --slice P1.S1 --words "approved" --folder ../elsewhere 2>&1); x_rc=$?
[ "$e_rc" = 1 ] && printf '%s\n' "$e_out" | grep -Fq -- "--words must carry the operator's literal words" \
  && [ "$f_rc" = 1 ] && printf '%s\n' "$f_out" | grep -Fq 'refused -- no design folder web/design' \
  && [ "$x_rc" = 1 ] && [ ! -e "$SO" ] \
  && ok "design-sign refuses empty --words, a missing design folder and a path outside the repo, writing nothing" \
  || bad "design-sign refusals wrong (rc=$e_rc/$f_rc/$x_rc) -- $e_out / $f_out / $x_out"
mkdir -p "$DS/prod/web/design/app" && printf 'page\n' > "$DS/prod/web/design/app/page.tsx" \
  && git -C "$DS/prod" add web && git -C "$DS/prod" commit -qm "feat: design folder" \
  && git -C "$DS/prod" commit -q --allow-empty -m "chore: later" && printf 'draft\n' > "$DS/prod/web/design/app/new.tsx"
s_out=$(dw design-sign --slice P1.S1 --words 'approved, ship it "as is"' --folder web/design/ 2>&1); s_rc=$?
s2_out=$(dw design-sign --slice P1.S1 --words "second look: yes" --folder web/design 2>&1); s2_rc=$?
HEADC=$(git -C "$DS/prod" rev-parse HEAD); FOLDERC=$(git -C "$DS/prod" rev-parse HEAD~1)
[ "$s_rc" = 0 ] && [ "$s2_rc" = 0 ] && printf '%s\n' "$s_out" | grep -q "^signed=P1.S1 repo=prod folder=web/design commit=${HEADC:0:12} folder_commit=${FOLDERC:0:12} uncommitted=1 signoffs=1 " \
  && python3 - "$SO" "$HEADC" "$FOLDERC" <<'PY' && ok "design-sign records the words verbatim, HEAD, the folder's last commit and its uncommitted path in the slice's design-signoff.json; a second sign-off is appended" || bad "the sign-off record is wrong -- $s_out / $s2_out / $(cat "$SO" 2>&1)"
import json, sys
rec = json.load(open(sys.argv[1]))
first, second = rec["signoffs"]
assert rec["schema"] == 1 and rec["slice"] == "P1.S1", rec
assert first["words"] == 'approved, ship it "as is"' and first["repo"] == "prod" and first["folder"] == "web/design", first
assert first["commit"] == sys.argv[2] and first["folder_commit"] == sys.argv[3], first
assert first["uncommitted"] == ["web/design/app/new.tsx"] and first["signed_at"], first
assert second["words"] == "second look: yes", second
PY
# The uncommitted paths are the paths on disk (porcelain v1 -z, never C-quoted): a name with a space, a Korean name,
# and a staged rename recorded as its new path, with the path it came from under `renamed`.
printf 'edit\n' > "$DS/prod/web/design/app/page.tsx" && git -C "$DS/prod" mv web/design/app/page.tsx "web/design/app/pa ge.tsx" \
  && printf 'ko\n' > "$DS/prod/web/design/app/한글 이름.tsx" && printf 'sp\n' > "$DS/prod/web/design/app/c d.tsx"
p_out=$(dw design-sign --slice P1.S1 --words "paths: ok" --folder web/design 2>&1); p_rc=$?
[ "$p_rc" = 0 ] && python3 - "$SO" "$DS/prod" <<'PY' && ok "design-sign records real paths: a space name, a Korean name and a rename's new path as on disk (unquoted), the rename's old path under renamed" || bad "design-sign recorded quoted or arrowed paths (rc=$p_rc) -- $p_out / $(cat "$SO" 2>&1)"
import json, os, sys
last = json.load(open(sys.argv[1], encoding="utf-8"))["signoffs"][-1]
want = ["web/design/app/c d.tsx", "web/design/app/new.tsx", "web/design/app/pa ge.tsx", "web/design/app/한글 이름.tsx"]
assert last["uncommitted"] == want, last["uncommitted"]
assert last["renamed"] == [{"path": "web/design/app/pa ge.tsx", "from": "web/design/app/page.tsx"}], last.get("renamed")
assert all(os.path.exists(os.path.join(sys.argv[2], p)) for p in last["uncommitted"]), last["uncommitted"]
PY
# An unlinked checkout has nothing to mark: with no recorded publish one note says so, and with one (an older link's)
# the words are recorded and the note names the link.
printf '%s\n' "$s_out" | grep -q "^note: no build is marked as signed: this slice has no recorded publish" \
  && printf '{"schema": 1, "slice": "P1.S1", "publishes": [{"build": "baaaaaaaaaaaaaaaaaaaaaaaaa"}]}' > "$(dirname "$SO")/design-publishes.json" \
  && u_out=$(dw design-sign --slice P1.S1 --words "unlinked: yes" --folder web/design 2>&1) && rm "$(dirname "$SO")/design-publishes.json" \
  && grep -q '"unlinked: yes"' "$SO" && ! grep -q marked_at "$SO" \
  && printf '%s\n' "$u_out" | grep -q "^note: build baaaaaaaaaaaaaaaaaaaaaaaaa is not marked as signed yet: this checkout is not linked to sikstack .* The same command again sends only the mark\$" \
  && ok "unlinked, design-sign records the words and says in one note that no build is marked, and why" \
  || bad "design-sign in an unlinked checkout is wrong -- [$s_out] [$u_out]"
# The mark, in a checkout linked to a fake sikstack of its own (tests/fake_sikstack.py).
newtmp SGW; SGH="$SGW/prod"; SGX="$SGW/xdg"; SGK="sign-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
sg_scale0=$SIKSTACK_TEST_TIME_SCALE; export SIKSTACK_TEST_TIME_SCALE=1
sg() { ( cd "$SGH" && XDG_CONFIG_HOME="$SGX" python3 "$ENG" "$@" ) 2>&1; }
sg_build() { dp_build "$SGH/web/design" design/data/sample/recording.json "" "" "${1:-}"; }
sg_commit() { printf '%s\n' "$1" > "$SGH/web/design/page.txt" && git -C "$SGH" add web && git -C "$SGH" commit -qm "$1"; }
sg_id() { printf '%s\n' "$1" | sed -n 's/^published=\([^ ]*\) .*/\1/p'; }
sg_sign() { sg design-sign --slice "${2:-P1.S1}" --words "$1" --folder web/design; }
printf '%s\n' "$SGK" > "$SGW/key"; chmod 600 "$SGW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$SGW/fake" --port-file "$SGW/port" --key-file "$SGW/key" \
  --project proj-sg --org org-sg --lifetime 600 > "$SGW/fake.txt" 2>&1 &
SG_PID=$!
for _ in $(seq 1 100); do [ -s "$SGW/port" ] && break; sleep 0.1; done
SGS="http://127.0.0.1:$(cat "$SGW/port" 2>/dev/null)"; SGO="$SGH/.sikstack/works/phases/active/P1/slices/P1.S1/design-signoff.json"
sg_posts() { grep '"route": "design"' "$SGW/fake/requests.jsonl" | grep -c '/sign"' || true; }
{ mkhost "$SGH" && mkdir -p "$SGH/web/design" && printf 'out/\n' > "$SGH/web/design/.gitignore" && sg_commit one \
  && git -C "$SGH/.sikstack" add -A && git -C "$SGH/.sikstack" commit -q --allow-empty -m install \
  && printf '%s\n' "$SGK" | sg link "$SGS/projects/proj-sg" --paste-key \
  && sg phase new --phase P1 --name design --objective design && sg slice new --phase P1 --slice P1.S1 --name look --kind co-work \
  && sg slice new --phase P1 --slice P1.S2 --name other --kind co-work && sg slice start P1.S1 && sg_build; } > "$SGW/setup.txt" 2>&1 \
  || bad "design-sign mark probe: setup failed -- $(tail -3 "$SGW/setup.txt")"
# (a) the last recorded publish is marked, also when it was made with --revises and no --slice; the same command again adds
# nothing, other words are appended.
sg_1=$(sg_id "$(sg design-publish --folder web/design)"); sg_2=$(sg_id "$(sg design-publish --folder web/design --revises none)")
sg_a=$(sg_sign "approved"); sg_arc=$?; sg_a1=$(sg_sign "approved"); sg_a2=$(sg_sign "approved again"); sg_ls=$(sg design-builds)
sg_held=$(curl -s "$SGS/_fake/file?path=works/phases/active/P1/slices/P1.S1/design-signoff.json" | python3 -c 'import base64,json,sys; print(" ".join(str(e.get("build")) + ("+" if e.get("marked_at") else "-") for e in json.loads(base64.b64decode(json.load(sys.stdin)["content"]))["signoffs"]))' 2>/dev/null)
[ "$sg_arc" = 0 ] && [ -n "$sg_1" ] && [ -n "$sg_2" ] && [ "$sg_1" != "$sg_2" ] \
  && printf '%s\n' "$sg_a" | sed -n 2p | grep -q "^marked=$sg_2 url=$SGS/projects/proj-sg/design/$sg_2 (later publishes no longer remove it)\$" \
  && [ "$(printf '%s\n' "$sg_a" | grep -c '')" = 2 ] && printf '%s\n' "$sg_a1" | grep -q " signoffs=1 " && printf '%s\n' "$sg_a2" | grep -q " signoffs=2 " \
  && printf '%s\n' "$sg_ls" | grep -q "^$sg_2 .* signed=yes " && ! printf '%s\n' "$sg_ls" | grep "^$sg_1 " | grep -q signed \
  && [ "$sg_held" = "$sg_2+ $sg_2+" ] \
  && ok "design-sign marks the slice's last publish (one made with --revises none and no --slice is recorded too), prints it, and sikstack holds the build's id and the mark's time in design-signoff.json; design-builds shows signed=yes" \
  || bad "design-sign did not mark the last publish -- rc=$sg_arc builds=[$sg_1 $sg_2] held=[$sg_held] [$sg_a] [$sg_a1] [$sg_a2] [$sg_ls]"
# (b) an older server, then a failed request: the words are recorded and the same command later sends only the mark.
sg_3=$(sg_id "$(sg design-publish --folder web/design)"); fake_ctl "$SGS" '{"design_older": true}'
sg_b=$(sg_sign "ship it"); sg_brc=$?; fake_ctl "$SGS" '{"design_older": false}'
fake_ctl "$SGS" '{"design_answer": {"status": 503, "detail": "the design builds store is unavailable", "method": "POST"}}'
sg_b2=$(sg_sign "ship it"); sg_brc=$sg_brc$?; sg_b3=$(sg_sign "ship it"); sg_brc=$sg_brc$?
[ "$sg_brc" = 000 ] && printf '%s\n' "$sg_b" | grep -q " signoffs=3 " && printf '%s\n' "$sg_b2$sg_b3" | grep -c " signoffs=3 " | grep -q 2 \
  && printf '%s\n' "$sg_b" | grep -q "^note: build $sg_3 is not marked as signed yet: this sikstack server is older and marks no build. The same command again sends only the mark\$" \
  && printf '%s\n' "$sg_b2" | grep -q "^note: build $sg_3 is not marked as signed yet: sikstack refused (HTTP 503): the design builds store is unavailable (the words are recorded). The same" \
  && printf '%s\n' "$sg_b3" | grep -q "^note: these words are recorded already: nothing is added but the build's mark\$" \
  && printf '%s\n' "$sg_b3" | grep -q "^marked=$sg_3 " \
  && ok "an older server or a failed request leaves the words recorded with one note, and the same command later appends nothing and sends only the mark" \
  || bad "a mark that could not be sent is wrong -- rc=$sg_brc [$sg_b] [$sg_b2] [$sg_b3]"
# (c) the mark still waiting when the folder and HEAD have moved on: the sign-off that approved the build marks it.
sg_4=$(sg_id "$(sg design-publish --folder web/design)"); fake_ctl "$SGS" '{"design_older": true}'; sg_sign "good" >/dev/null
fake_ctl "$SGS" '{"design_older": false}'; sg_commit "a rule after the sign-off"; sg_c=$(sg_sign "good"); sg_crc=$?
[ "$sg_crc" = 0 ] && printf '%s\n' "$sg_c" | grep -q " signoffs=5 " && printf '%s\n' "$sg_c" | grep -q "^marked=$sg_4 " \
  && printf '%s\n' "$sg_c" | grep -q "^note: it is marked by the sign-off of .*, not by this one: web/design changed between the build's commit" \
  && ok "a mark that waited is sent by a later sign-off, judged by where the design stood when its words were said" \
  || bad "the waiting mark was not sent -- rc=$sg_crc [$sg_c]"
# (d) a build that cannot be shown to be the approved one: recorded, unmarked, one note with the reason, nothing sent.
sg_build; sg_5=$(sg_id "$(sg design-publish --folder web/design)"); sg_n=$(sg_posts)
printf 'edit\n' >> "$SGH/web/design/page.txt"; sg_d1=$(sg_sign "yes 1"); sg_drc=$?
sg_commit "changed after the publish"; sg_d2=$(sg_sign "yes 2"); sg_drc=$sg_drc$?
sg_build dirty; sg_6=$(sg_id "$(sg design-publish --folder web/design)"); sg_d3=$(sg_sign "yes 3"); sg_drc=$sg_drc$?
sg_build; sg_7=$(sg_id "$(sg design-publish --folder web/design)"); sg_8=$(sg_id "$(sg design-publish --folder web/design --slice P1.S2 --revises "$sg_7")")
sg_d4=$(sg_sign "yes 4"); sg_drc=$sg_drc$?; sg design-delete "$sg_7" >/dev/null; sg_d5=$(sg_sign "yes 5"); sg_drc=$sg_drc$?
sg_no() { printf '%s\n' "$1" | sed -n 2p | grep -q "^note: build $2 was not marked as signed: $3. A later publish may remove it: " && [ "$(printf '%s\n' "$1" | grep -c '')" = 2 ]; }
[ "$sg_drc" = 00000 ] && [ "$(sg_posts)" = "$sg_n" ] \
  && sg_no "$sg_d1" "$sg_5" "web/design had uncommitted changes at the sign-off (web/design/page.txt)" \
  && sg_no "$sg_d2" "$sg_5" "web/design changed between the build's commit [0-9a-f]* and the sign-off" \
  && sg_no "$sg_d3" "$sg_6" "it was made from uncommitted changes" \
  && sg_no "$sg_d4" "$sg_7" "its next version $sg_8 was out by then, and this slice has no record of it" \
  && sg_no "$sg_d5" "$sg_7" "the project holds no such build any more" \
  && python3 - "$SGO" <<'PY' && ok "design-sign marks no build when the folder changed after the publish, had uncommitted changes, the build was dirty, a next version was out or the build is gone: the words are recorded and one note says why" || bad "a build that cannot be the approved one is wrong -- rc=$sg_drc posts=$sg_n/$(sg_posts) [$sg_d1] [$sg_d2] [$sg_d3] [$sg_d4] [$sg_d5]"
import json, sys
last = json.load(open(sys.argv[1]))["signoffs"][-5:]
assert [e["words"] for e in last] == [f"yes {n}" for n in range(1, 6)], last
assert all(e["unmarked"] and "marked_at" not in e for e in last), last
PY
# (e) linked and offline: refused before anything is written, as every command is; the same command signs later.
sg_sum=$(sha "$SGO"); fake_ctl "$SGS" '{"offline": true}'; sg_e=$(sg_sign "offline"); sg_erc=$?; sg_sum2=$(sha "$SGO")
fake_ctl "$SGS" '{"offline": false}'; sg_e2=$(sg_sign "offline"); sg_e2rc=$?
[ "$sg_erc" = 1 ] && [ "$sg_sum" = "$sg_sum2" ] && printf '%s\n' "$sg_e" | grep -q "nothing was changed" && [ "$sg_e2rc" = 0 ] \
  && grep -q '"offline"' "$SGO" && ok "linked and offline, design-sign is refused with nothing written, and the same command signs later" \
  || bad "the offline sign-off is wrong -- rc=$sg_erc/$sg_e2rc [$sg_e] [$sg_e2]"
kill "$SG_PID" 2>/dev/null; wait "$SG_PID" 2>/dev/null
export SIKSTACK_TEST_TIME_SCALE="$sg_scale0"
mkdir -p "$DS/prod/.sikstack/docs/reference/design/jobs/01-x" && printf '{broken' > "$DS/prod/.sikstack/docs/reference/design/design.json" \
  && printf '{' > "$DS/prod/.sikstack/docs/reference/design/jobs/01-x/job.json"
c_out=$(dw check 2>&1); c_rc=$?
[ "$c_rc" = 0 ] && ! printf '%s\n' "$c_out" | grep -qi 'design' \
  && ok "check passes over a broken retired design record: nothing reads docs/reference/design/ any more" || bad "check read the retired design record (rc=$c_rc) -- $c_out"
