# tests/smoke/33-pass-record.sh: the pass record. Test 53.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 53: the pass record (P125) -- topics/review-record.json and its validator (scripts/wf_record.py): a stamped phase with product files passes, opens its gate, closes and records a PR before its pass only on a record that holds (R0 tip, R1 every finding ruled and, but for one its heading tags minor, changed lines fixed by a done slice; nothing else refuses: claims in any form or none, a record of only heads and rulings, an unreadable [review] table); pr check prints no claims=; check reads the shape; a legacy phase, a phase with no product file and by-hand pr check unchanged; the findings parser on P124's real findings =="
newtmp PRC; PRC=$(cd "$PRC" && pwd -P)
RG="$PRC/gh"; mkdir -p "$RG"; printf '#!/bin/sh\nprintf "%%s\\n" "$*" >> "%s/gh.log"\n[ "$1 $2" = "pr view" ] && [ -f "%s/view.json" ] && { cat "%s/view.json"; exit 0; }\necho "stub: no such PR" >&2; exit 1\n' "$RG" "$RG" "$RG" > "$RG/gh"; chmod +x "$RG/gh"
# r <dir> <command...>: the engine (or the adapter) run in <dir> with the stub gh; rsig <dir>: P1's phase.json and the events
r() { local _d=$1; shift; ( cd "$_d" && PATH="$RG:$PATH" python3 "$(wf_entry "$1")" "$@" 2>&1 ); }
rsig() { cat "$1/.sikstack/works/phases/active/P1/phase.json" "$1/.sikstack/works/events.jsonl" | sha_stdin; }
# rnew <dir> [require]: a scratch repo whose app.py holds a, b at the base; its P1 (gate waived, or required) adds c as line 3
rnew() { local _g="gate P1 waive --note toy"; [ "${2:-}" = require ] && _g="gate P1 require"
  mkhost "$1" >/dev/null 2>&1 && printf 'a\nb\n' > "$1/app.py" && mkdir -p "$1/tests" && printf 'def test_blank(): pass\n' > "$1/tests/test_app.py" \
    && printf 'docs\n' > "$1/docs.txt" && git -C "$1" add -A && git -C "$1" commit -qm "chore: base" \
    && ( cd "$1" && python3 "$ENG" phase new --phase P1 --name toy --objective toy && python3 "$ENG" $_g && python3 "$ENG" slice status P1.DECOMP done ) >/dev/null 2>&1 \
    && { [ "${3:-}" = nocommit ] || { printf 'c\n' >> "$1/app.py" && git -C "$1" commit -qam "feat: c"; }; }; }
# rtry <dir> [command...]: run it (default review P1 --verdict pass), print rc=<n> and its output, then put the workspace back as
# it was (committed first), so one repo tries many records
rtry() { local _d=$1; shift; [ $# -gt 0 ] || set -- review P1 --verdict pass
  git -C "$_d/.sikstack" add -A >/dev/null 2>&1; git -C "$_d/.sikstack" commit -qm snap >/dev/null 2>&1
  local _o _rc; _o=$(r "$_d" "$@"); _rc=$?
  git -C "$_d/.sikstack" reset -q --hard HEAD; git -C "$_d/.sikstack" clean -qfd; printf 'rc=%s\n%s\n' "$_rc" "$_o"; }
# rslice <dir> <id> <kind> <plan> <result>: a slice of P1, done, with that plan.md and result.md
rslice() { r "$1" slice new --phase P1 --slice "$2" --name "$2" --kind "$3" --order 20 >/dev/null; local _s="$1/.sikstack/works/phases/active/P1/slices/$2"
  printf '%b' "$4" > "$_s/plan.md"; printf '%b' "$5" > "$_s/result.md"; r "$1" slice status "$2" done >/dev/null; }
RF='### C01 · failure paths · major · confirmed\n\n**Evidence.** `app.py:3`\n\n### C02 · tests · minor · suspected\n\n**Evidence.** `app.py:1`\n\n### C03 · contract · minor · confirmed\n\n**Evidence:** `app.py:3`\n'
rfind() { mkdir -p "$1/.sikstack/works/phases/active/P1/topics" && printf "$RF" > "$1/.sikstack/works/phases/active/P1/topics/code-read.md"; }
RCR='"code_reader": {"files": ["topics/code-read.md"]}'
REJ='{"file": "topics/code-read.md", "id": "C0N", "ruling": "rejected", "why": "not reproduced"}'
rej() { printf '%s' "$REJ" | sed "s/C0N/$1/"; }
p_bad=""
# (1) a pass needs the record: refused naming it, nothing written; gate open the same; close on a cleared gate stops at step=pass.
RA="$PRC/a"; rnew "$RA"; s0=$(rsig "$RA"); o=$(r "$RA" review P1 --verdict pass); rc=$?; s1=$(rsig "$RA")
[ "$rc" = 1 ] && [ "$s0" = "$s1" ] && printf '%s\n' "$o" | grep -q '^review P1 --verdict pass: refused -- the pass record (topics/review-record.json) does not hold:$' \
  && printf '%s\n' "$o" | grep -qx '  R0: no topics/review-record.json: the review writes it (kind: review, heads at the tip, every finding ruled)' \
  && printf '%s\n' "$o" | grep -qx 'nothing was written' || p_bad="$p_bad [1 pass: rc $rc $o]"
RB="$PRC/b"; rnew "$RB" require; s0=$(rsig "$RB"); o=$(r "$RB" gate P1 open --walkthrough walk); rc=$?; s1=$(rsig "$RB")
[ "$rc" = 1 ] && [ "$s0" = "$s1" ] && printf '%s\n' "$o" | grep -q '^gate P1 open: refused -- the pass record (topics/review-record.json) does not hold:$' || p_bad="$p_bad [1 gate: rc $rc $o]"
mkrec "$RB" P1; o_open=$(r "$RB" gate P1 open --walkthrough walk); rc_open=$?; r "$RB" gate P1 clear --words accept >/dev/null
rm "$RB/.sikstack/works/phases/active/P1/topics/review-record.json"; o=$(r "$RB" close P1)
[ "$rc_open" = 0 ] && printf '%s\n' "$o" | grep -qx 'step=pass state=stop' \
  && printf '%s\n' "$o" | grep -q '^stop=pass do=the pass was refused: review P1 --verdict pass: refused -- the pass record (topics/review-record.json) does not hold: *R0: no topics/review-record.json' \
  && [ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["review"]["status"])' "$RB/.sikstack/works/phases/active/P1/phase.json")" = pending ] \
  || p_bad="$p_bad [1 close: rc_open $rc_open $o_open // $o]"
# (2) the record must match the head: an older commit's record is refused naming both shas; at the tip it passes.
mkrec "$RA" P1; old=$(git -C "$RA" rev-parse HEAD); printf 'd\n' >> "$RA/app.py"; git -C "$RA" commit -qam "feat: d"; new=$(git -C "$RA" rev-parse HEAD)
o=$(rtry "$RA"); printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF "R0: heads.host is ${old:0:12}, the phase's tip is ${new:0:12}: the record is for an older commit" \
  || p_bad="$p_bad [2 stale: $o]"
mkrec "$RA" P1; o=$(rtry "$RA"); printf '%s\n' "$o" | grep -qx 'rc=0' && printf '%s\n' "$o" | grep -qx 'phase P1 review: pass (status -> done)' || p_bad="$p_bad [2 tip: $o]"
# (W8) an unreadable [review] table in config.toml is read by nothing: check --record holds and the pass records
cp "$RA/.sikstack/config.toml" "$PRC/config.a"; printf '\n[review]\nsurfaces = *.tsx\n' >> "$RA/.sikstack/config.toml"
o_ck=$(r "$RA" check --no-rebuild --record P1); rc_ck=$?; o=$(rtry "$RA"); cp "$PRC/config.a" "$RA/.sikstack/config.toml"
[ "$rc_ck" = 0 ] && printf '%s\n' "$o_ck" | grep -qx 'record: holds for P1 (R0-R1)' && printf '%s\n' "$o" | grep -qx 'rc=0' \
  && printf '%s\n' "$o" | grep -qx 'phase P1 review: pass (status -> done)' && ! printf '%s\n' "$o_ck" "$o" | grep -q 'R2:' \
  || p_bad="$p_bad [W8 [review]: rc $rc_ck $o_ck // $o]"
# (3) every finding is ruled: C03 unruled is refused naming it; a listed findings file that is missing is refused; all ruled passes.
rfind "$RA"
mkrec "$RA" P1 --merge '{"code_reader": {"files": ["topics/code-read-x.md"]}}'; o=$(rtry "$RA")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R1: findings file topics/code-read-x.md is missing' || p_bad="$p_bad [3 missing: $o]"
mkrec "$RA" P1 --merge "{$RCR, \"rulings\": [$(rej C01), $(rej C02)]}"; o=$(rtry "$RA")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R1: topics/code-read.md: C03 unruled: rule every finding' || p_bad="$p_bad [3 unruled: $o]"
mkrec "$RA" P1 --merge "{$RCR, \"rulings\": [$(rej C01), $(rej C02), $(rej C03)]}"; o=$(rtry "$RA")
printf '%s\n' "$o" | grep -qx 'rc=0' || p_bad="$p_bad [3 ruled: $o]"
# (F2) a findings file is classified at the head it read: read-code's code-read-<sha7>.md names it, so a later commit that
# moves its lines (a, b deleted: c, d now lines 1-2) leaves C01 at app.py:3 in changed lines; two files of one repo with no
# head are refused, naming each head.
h1=$(git -C "$RA" rev-parse HEAD); s7=${h1:0:7}; RAT="$RA/.sikstack/works/phases/active/P1/topics"; cp "$RAT/code-read.md" "$RAT/code-read-$s7.md"
printf 'c\nd\n' > "$RA/app.py"; git -C "$RA" commit -qam "fix: drop a and b"
RUL7=$(printf '{"file": "topics/code-read-%s.md", "id": "C01", "ruling": "upheld", "outcome": "agenda"}, %s, %s' "$s7" "$(rej C02 | sed "s/code-read/code-read-$s7/")" "$(rej C03 | sed "s/code-read/code-read-$s7/")")
mkrec "$RA" P1 --merge "{\"code_reader\": {\"files\": [\"topics/code-read-$s7.md\"]}, \"rulings\": [$RUL7]}"; o=$(rtry "$RA")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF "R1: C01 (topics/code-read-$s7.md) is upheld in lines the phase changed, app.py:3 (added hunk +3,2 at $s7)" \
  || p_bad="$p_bad [F2 drift: $o]"
mkrec "$RA" P1 --merge "{\"code_reader\": {\"files\": [\"topics/code-read.md\", \"topics/code-read-x.md\"]}}"; cp "$RAT/code-read.md" "$RAT/code-read-x.md"; o=$(rtry "$RA")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R1: topics/code-read.md, topics/code-read-x.md are findings files of host that name no head' \
  || p_bad="$p_bad [F2 headless: $o]"
# (F5) R1 refuses a findings file it cannot place, whatever its ruling's lines say: a repo the phase did not change, a head
# that is no commit, the base itself. A read taken before a rebase onto a newer main is classified at its own head, from
# the base rule's base there: main's edit to line 1 is not the phase's, so it may go to the agenda.
R5="$PRC/f5"; rnew "$R5" waive nocommit; r "$R5" pr branch P1 --name feat/h >/dev/null; f5b=$(git -C "$R5" rev-parse HEAD)
printf 'c\n' >> "$R5/app.py"; git -C "$R5" commit -qam "feat: c"; f5h=$(git -C "$R5" rev-parse HEAD); R5T="$R5/.sikstack/works/phases/active/P1/topics"
mkdir -p "$R5T"; printf '### C01 · failure paths · major · confirmed\n\n**Evidence.** `app.py:3`\n' > "$R5T/code-read.md"
printf '### C01 · failure paths · minor · confirmed\n\n**Evidence.** `app.py:1`\n' > "$R5T/code-read-${f5h:0:7}.md"
f5try() { mkrec "$R5" P1 --merge "{\"code_reader\": {\"files\": [{\"path\": \"topics/code-read.md\", $2}]}, \"rulings\": [{\"file\": \"topics/code-read.md\", \"id\": \"C01\", \"ruling\": \"upheld\", \"outcome\": \"agenda\", \"lines\": \"pre-existing\"}]}"
  o=$(rtry "$R5"); printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF "R1: findings file topics/code-read.md cannot be placed: $3" || p_bad="$p_bad [F5 $1: $o]"; }
f5try typo '"repo": "hsot"' 'it read hsot, which has no range here (host): the phase changed no file of hsot, or this checkout cannot read its range'
f5try unknown '"head": "deadbeefdeadbeef"' 'its head deadbeefdead is not a commit of host'
f5try base "\"head\": \"$f5b\"" "its head ${f5b:0:12} is the phase base in host"
# a sha in the file name is held as a head field is: one that is no commit is refused, never classified at the tip
cp "$R5T/code-read.md" "$R5T/code-read-1234567.md"
mkrec "$R5" P1 --merge '{"code_reader": {"files": ["topics/code-read-1234567.md"]}, "rulings": [{"file": "topics/code-read-1234567.md", "id": "C01", "ruling": "upheld", "outcome": "agenda", "lines": "pre-existing"}]}'
o=$(rtry "$R5"); printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R1: findings file topics/code-read-1234567.md cannot be placed: its head 1234567 is not a commit of host' \
  || p_bad="$p_bad [F9 file-name sha: $o]"; rm "$R5T/code-read-1234567.md"
# (F11) an upper-case sha in the file name is the same head, lower-cased: held, never classified at the tip
cp "$R5T/code-read.md" "$R5T/code-read-BF3B5DE.md"
mkrec "$R5" P1 --merge '{"code_reader": {"files": ["topics/code-read-BF3B5DE.md"]}, "rulings": [{"file": "topics/code-read-BF3B5DE.md", "id": "C01", "ruling": "upheld", "outcome": "agenda", "lines": "pre-existing"}]}'
o=$(rtry "$R5"); printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R1: findings file topics/code-read-BF3B5DE.md cannot be placed: its head bf3b5de is not a commit of host' \
  || p_bad="$p_bad [F11 upper-case sha: $o]"; rm "$R5T/code-read-BF3B5DE.md"
git -C "$R5" switch -q main; printf 'A\nb\n' > "$R5/app.py"; git -C "$R5" commit -qam "fix: A"; git -C "$R5" switch -q feat/h; git -C "$R5" rebase -q main
mkrec "$R5" P1 --merge "{\"code_reader\": {\"files\": [\"topics/code-read-${f5h:0:7}.md\"]}, \"rulings\": [{\"file\": \"topics/code-read-${f5h:0:7}.md\", \"id\": \"C01\", \"ruling\": \"upheld\", \"outcome\": \"agenda\"}]}"
o=$(rtry "$R5"); printf '%s\n' "$o" | grep -qx 'rc=0' || p_bad="$p_bad [F5 rebase: $o]"
# (4) a finding in the phase's own lines never goes to the agenda: C01 (app.py:3, added) ruled agenda is refused naming the hunk,
# and so is the same ruling saying lines: pre-existing; C02 on a base line ruled agenda is allowed; fixed by a done fix slice it
# passes. (5) a minor one (C03) fixed by the suggestion slice F2 passes with no fix round recorded. (22) an adding
# suggestion with no run passes (L2 is gone: its run is the review's judgment), and so does a shrinking one.
RD="$PRC/d"; rnew "$RD"; rfind "$RD"
up() { printf '{"file": "topics/code-read.md", "id": "%s", "ruling": "upheld", "outcome": "%s"%s}' "$1" "$2" "${3:-}"; }
mkrec "$RD" P1 --merge "{$RCR, \"rulings\": [$(up C01 agenda), $(up C02 agenda), $(rej C03)]}"; o=$(rtry "$RD")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R1: C01 (topics/code-read.md) is upheld in lines the phase changed, app.py:3 (added hunk +3,1), and ruled agenda: fix it in this round' \
  && ! printf '%s\n' "$o" | grep -q 'C02' || p_bad="$p_bad [4 agenda: $o]"
mkrec "$RD" P1 --merge "{$RCR, \"rulings\": [$(up C01 agenda ', "lines": "pre-existing"'), $(rej C02), $(rej C03)]}"; o=$(rtry "$RD")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF '(added hunk +3,1) (the ruling says pre-existing; the diff decides), and ruled agenda' || p_bad="$p_bad [4 said: $o]"
mkrec "$RD" P1 --merge "{$RCR, \"rulings\": [$(up C01 fix ', "by": "P1.F1"'), $(rej C02), $(rej C03)]}"; o=$(rtry "$RD")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R1: C01 (topics/code-read.md) is ruled fix by P1.F1, which is no slice of P1' || p_bad="$p_bad [4 no F1: $o]"
FPLAN='# fix\n\nx\n'; FRES='# result\n\nfixed\n'
rslice "$RD" P1.F1 fix "$FPLAN" "$FRES"; rslice "$RD" P1.F2 fix "$FPLAN" "$FRES"
# an older record's `change` on a ruling, any value: it loads and check --record holds, naming it nowhere
for ch in '"add"' '"shrink"' 'null' '["x"]'; do
  mkrec "$RD" P1 --merge "{$RCR, \"rulings\": [$(up C01 fix ', "by": "P1.F1"'), $(up C02 agenda), $(up C03 fix ", \"by\": \"P1.F2\", \"change\": $ch")]}"; o=$(rtry "$RD")
  printf '%s\n' "$o" | grep -qx 'rc=0' && ! printf '%s\n' "$o" | grep -qE 'L2:|expected one of' || p_bad="$p_bad [22 change $ch: $o]"
done
mkrec "$RD" P1 --merge "{$RCR, \"rulings\": [$(up C01 fix ', "by": "P1.F1"'), $(up C02 agenda), $(up C03 fix ', "by": "P1.F2", "change": "add", "run": "python3 app.py -> c"')]}"
fp0=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["review"].get("fix_passes"))' "$RD/.sikstack/works/phases/active/P1/phase.json")
o=$(r "$RD" review P1 --verdict pass); rc=$?
[ "$rc" = 0 ] && [ "$fp0" = None ] && ! grep -q '"verdict": "changes_requested"' "$RD/.sikstack/works/events.jsonl" || p_bad="$p_bad [4/5/22 pass: rc $rc fp $fp0 $o]"
# (S) the finding's heading decides: upheld on the phase's own line with no outcome (or an open decision, or agenda with no
# words), one tagged exactly `minor` holds and passes on a waived gate and opens a required one; blocker, major, any other
# word, no tag and a heading with no parts to read are refused as a major is, unruled or ruled, and so is a minor beside
# one of them. A minor ruled fix by a slice not done is refused.
RU="$PRC/u"; rnew "$RU"; RUT="$RU/.sikstack/works/phases/active/P1/topics"; mkdir -p "$RUT"
sev() { printf '### C01%s\n\n**Evidence.** `app.py:3`\n' "$2" > "$1/.sikstack/works/phases/active/P1/topics/code-read.md"; }
sup() { printf '{"file": "topics/code-read.md", "id": "C01", "ruling": "upheld"%s}' "${1:-}"; }  # C01 upheld, with these keys
srec() { mkrec "$1" P1 --merge "{$RCR, \"rulings\": [$2]}"; o=$(r "$1" check --no-rebuild --record P1); }
sev "$RU" ' · failure paths · minor · confirmed'
for k in '' ', "outcome": "decision"' ', "outcome": "agenda"'; do srec "$RU" "$(sup "$k")"
  printf '%s\n' "$o" | grep -qx 'record: holds for P1 (R0-R1)' || p_bad="$p_bad [S minor $k: $o]"; done
srec "$RU" "$(sup)"; o=$(rtry "$RU"); printf '%s\n' "$o" | grep -qx 'phase P1 review: pass (status -> done)' || p_bad="$p_bad [S minor pass: $o]"
RUQ="$PRC/uq"; rnew "$RUQ" require; mkdir -p "$RUQ/.sikstack/works/phases/active/P1/topics"; sev "$RUQ" ' · failure paths · minor · confirmed'
srec "$RUQ" "$(sup)"; o=$(r "$RUQ" gate P1 open --walkthrough walk); rc=$?; [ "$rc" = 0 ] || p_bad="$p_bad [S minor gate: $o]"
for h in ' · failure paths · blocker · confirmed' ' · failure paths · major · confirmed' ' · failure paths · Minor · confirmed' ' · failure paths · minor? · confirmed' \
    ' · failure paths · nit · confirmed' ' · failure paths ·  · confirmed' ' · failure paths · confirmed' ': the parser fails' ''; do
  sev "$RU" "$h"; srec "$RU" "$(sup)"; printf '%s\n' "$o" | grep -qF 'R1: C01 (topics/code-read.md) is upheld ' || p_bad="$p_bad [S heading '$h': $o]"
  srec "$RU" ''; printf '%s\n' "$o" | grep -qF 'R1: topics/code-read.md: C01 unruled' || p_bad="$p_bad [S heading '$h' unruled: $o]"
done
r "$RU" slice new --phase P1 --slice P1.F2 --name F2 --kind fix >/dev/null
sev "$RU" ' · failure paths · minor · confirmed'; srec "$RU" "$(sup ', "outcome": "fix", "by": "P1.F2"')"
printf '%s\n' "$o" | grep -qF 'R1: C01 (topics/code-read.md) is ruled fix by P1.F2, which is todo, not done' || p_bad="$p_bad [S minor by a todo slice: $o]"
# (B) a major's fix: any done slice of the phase but its decomposition; never one not done, dropped, unknown or none. The
# REVIEW (an older review's wording fix, made in place) only when a commit after the read changed the finding's file.
sev "$RU" ' · failure paths · major · confirmed'; rslice "$RU" P1.S1 implementation '# plan\n\nx\n' '# result\n\ndone\n'
r "$RU" slice new --phase P1 --slice P1.F3 --name F3 --kind fix >/dev/null; r "$RU" slice status P1.F3 dropped --note toy >/dev/null
bfix() { srec "$RU" "$(sup ", \"outcome\": \"fix\"$1")"; }
bfix ', "by": "P1.S1"'; printf '%s\n' "$o" | grep -qx 'record: holds for P1 (R0-R1)' || p_bad="$p_bad [B a done implementation slice: $o]"
# ... whose work began at or after the commit the read saw: one begun before it (the slice that caused the finding, for one)
# is no fix. A `fix` slice's times are not read, so an older record's holds.
rslice "$RU" P1.F4 fix '# plan\n\nx\n' '# result\n\ndone\n'; RUD=$(git -C "$RU" show -s --format=%cI HEAD)
while IFS='|' read -r sid made began want; do
  python3 - "$RU/.sikstack/works/phases/active/P1/slices/$sid/slice.json" "$RUD" "$made" "$began" <<'EOF_PY' || { p_bad="$p_bad [B $sid made '$made' begun '$began': its dates were not written]"; continue; }
import datetime, json, sys
path, head, made, began = sys.argv[1:]
at = lambda h: (datetime.datetime.fromisoformat(head.replace("Z", "+00:00")) + datetime.timedelta(hours=int(h))).isoformat() if h.lstrip("-").isdigit() else h or None
d = json.load(open(path)); d.update(created_at=at(made), started_at=at(began)); json.dump(d, open(path, "w"))
EOF_PY
  bfix ", \"by\": \"$sid\""; printf '%s\n' "$o" | grep -qF "$want" || p_bad="$p_bad [B $sid made '$made' begun '$began': $o]"
done <<'EOF_WHEN'
P1.S1|-2|-1|R1: C01 (topics/code-read.md) is ruled fix by P1.S1, which began before
P1.S1|-2||R1: C01 (topics/code-read.md) is ruled fix by P1.S1, which began before
P1.S1|x|y|R1: C01 (topics/code-read.md) is ruled fix by P1.S1, which began before
P1.S1|-2|0|record: holds for P1 (R0-R1)
P1.F4|-2|-1|record: holds for P1 (R0-R1)
EOF_WHEN
while IFS='|' read -r by why; do bfix "$by"; printf '%s\n' "$o" | grep -qF "R1: C01 (topics/code-read.md) is ruled fix $why" || p_bad="$p_bad [B $by: $o]"
done <<'EOF_BY'
, "by": "P1.F2"|by P1.F2, which is todo, not done
, "by": "P1.F3"|by P1.F3, which is dropped, not done
, "by": "P1.F9"|by P1.F9, which is no slice of P1
, "by": "P1.DECOMP"|by P1.DECOMP, a decomposition slice
|with no by
EOF_BY
RH0=$(git -C "$RU" rev-parse HEAD); RCR0=$RCR; RCR="\"code_reader\": {\"files\": [{\"path\": \"topics/code-read.md\", \"head\": \"$RH0\"}]}"
brev() { bfix ', "by": "P1.REVIEW"'; printf '%s\n' "$o" | grep -qF "$2" || p_bad="$p_bad [B by the REVIEW, $1: $o]"; }
brev 'no commit since the read' 'R1: C01 (topics/code-read.md) is ruled fix by P1.REVIEW, but no commit after the read'
printf 'more\n' >> "$RU/docs.txt"; git -C "$RU" commit -qam "docs: more"; brev "a commit that left the finding's file alone" 'is ruled fix by P1.REVIEW, but no commit after the read'
printf 'a\nb\nC\n' > "$RU/app.py"; git -C "$RU" commit -qam "fix: C"; brev "a commit on the finding's file" 'record: holds for P1 (R0-R1)'
mkrec "$RU" P1 --kind read --merge "{$RCR, \"rulings\": [$(sup ', "outcome": "fix", "by": "P1.REVIEW"')]}"; o=$(r "$RU" check --no-rebuild --record P1)
printf '%s\n' "$o" | grep -qF "is ruled fix by P1.REVIEW, but a read's record (kind read) has no review" || p_bad="$p_bad [B a read's record by the REVIEW: $o]"
RCR=$RCR0
# (W4) what only R2-R7, L1 and L2 refused passes: a changed user surface no surface covers, an unchanged entry whose base and
# head differ, an upheld base-line finding ruled out-of-model with no model, and a class on a ruling.
RE="$PRC/e"; rnew "$RE"; rfind "$RE"; mkdir -p "$RE/web/app"; printf '<input/>\n' > "$RE/web/app/form.tsx"
git -C "$RE" add web && git -C "$RE" commit -qm "feat: form"
rslice "$RE" P1.F1 fix '# fix\n\nx\n' '# result\n\nfixed\n'
mkrec "$RE" P1 --merge "{$RCR, \"surfaces\": [], \"unchanged\": [{\"slice\": \"P1.F1\", \"case\": \"age\", \"run\": \"true\", \"base\": \"age=7\", \"head\": \"age=\"}], \"rulings\": [$(up C01 fix ', "by": "P1.F1", "class": "guard", "change": "add"'), $(up C02 out-of-model), $(rej C03)]}"
o=$(rtry "$RE"); printf '%s\n' "$o" | grep -qx 'rc=0' && printf '%s\n' "$o" | grep -qx 'phase P1 review: pass (status -> done)' \
  && ! printf '%s\n' "$o" | grep -qE '(R[2-7]|L[12]):' || p_bad="$p_bad [W4 gone: $o]"
# (W2) claims in any form, or none: a done implementation slice whose plan has no ## Claims and contracts and whose result.md
# holds `## claims`, a `claims:` line or no claims at all: check --record holds, and nothing moves.
RS="$PRC/s"; rnew "$RS"; SP="$RS/.sikstack/works/phases/active/P1/slices/P1.S1"
rslice "$RS" P1.S1 implementation '# plan\n\n## Goal\n\nc\n' '# result\n\n## claims\n\n- c is line 3 (run: cat app.py)\n'
mkrec "$RS" P1
for res in '# result\n\n## claims\n\n- c is line 3 (run: cat app.py)\n' '# result\n\nclaims:\n- c is line 3\n' '# result\n\nDid it.\n'; do
  printf "$res" > "$SP/result.md"; s0=$(rsig "$RS"); o=$(r "$RS" check --no-rebuild --record P1); rc=$?; s1=$(rsig "$RS")
  [ "$rc" = 0 ] && [ "$s0" = "$s1" ] && printf '%s\n' "$o" | grep -qx 'record: holds for P1 (R0-R1)' || p_bad="$p_bad [W2 claims $res: rc $rc $o]"
done
# (W3) a record of only heads and rulings (no kind, no code_reader) passes check, holds and records the pass; beside a
# findings file no ruling names, it is refused naming R1, with nothing moved.
mkrec "$RS" P1 --merge '{"kind": null, "code_reader": null}'
o_ck=$(r "$RS" check --no-rebuild); rc_ck=$?; o=$(r "$RS" check --no-rebuild --record P1); rc=$?
[ "$rc_ck" = 0 ] && [ "$rc" = 0 ] && printf '%s\n' "$o" | grep -qx 'record: holds for P1 (R0-R1)' \
  && [ "$(python3 -c 'import json,sys; print(sorted(json.load(open(sys.argv[1]))))' "$RS/.sikstack/works/phases/active/P1/topics/review-record.json")" = "['heads', 'rulings']" ] \
  || p_bad="$p_bad [W3 heads+rulings: rc $rc_ck/$rc $o_ck // $o]"
rfind "$RS"; s0=$(rsig "$RS"); o=$(r "$RS" check --no-rebuild --record P1); rc=$?; s1=$(rsig "$RS")
[ "$rc" = 1 ] && [ "$s0" = "$s1" ] && printf '%s\n' "$o" | grep -qx 'record: 1 rule(s) broken for P1:' \
  && printf '%s\n' "$o" | grep -qx '  R1: topics/code-read.md: C01, C02, C03 unruled: rule every finding (upheld or rejected with why)' \
  || p_bad="$p_bad [W3 unruled findings file: rc $rc $o]"
o=$(rtry "$RS"); printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R1: topics/code-read.md: C01, C02, C03 unruled' || p_bad="$p_bad [W3 pass refused: $o]"
mkrec "$RS" P1 --merge "{\"kind\": null, \"code_reader\": null, \"rulings\": [$(rej C01), $(rej C02), $(rej C03)]}"
o=$(rtry "$RS"); printf '%s\n' "$o" | grep -qx 'rc=0' && printf '%s\n' "$o" | grep -qx 'phase P1 review: pass (status -> done)' || p_bad="$p_bad [W3 ruled: $o]"
rm "$RS/.sikstack/works/phases/active/P1/topics/code-read.md"; mkrec "$RS" P1 --merge '{"kind": null, "code_reader": null}'
o=$(r "$RS" review P1 --verdict pass); rc=$?
[ "$rc" = 0 ] && printf '%s\n' "$o" | grep -qx 'phase P1 review: pass (status -> done)' || p_bad="$p_bad [W3 pass: rc $rc $o]"
# check reads the record's shape: a bad ruling, heads not an object, a ruling not an object and an unknown kind each fail
# check; the fixed record passes it.
for bad_rec in '{"rulings": [{"file": "topics/code-read.md", "id": "C01", "ruling": "maybe"}]}|rulings[0]: ruling '"'maybe'"': expected upheld or rejected' \
    '{"heads": "abc"}|heads: expected {repo: sha}, at least one' '{"rulings": ["x"]}|rulings[0]: expected an object' \
    '{"kind": "pass"}|kind '"'pass'"': expected review or read'; do
  mkrec "$RS" P1 --merge "${bad_rec%%|*}"; o_ck=$(r "$RS" check --no-rebuild); rc_ck=$?
  [ "$rc_ck" = 1 ] && printf '%s\n' "$o_ck" | grep -qF "phase P1 topics/review-record.json ${bad_rec#*|}" || p_bad="$p_bad [check ${bad_rec%%|*}: rc $rc_ck $o_ck]"
done
mkrec "$RS" P1; o_ck2=$(r "$RS" check --no-rebuild); rc_ck2=$?; [ "$rc_ck2" = 0 ] || p_bad="$p_bad [check fixed: rc $rc_ck2 $o_ck2]"
[ -z "$p_bad" ] && ok "the pass record: no record refuses review pass and gate open (nothing written) and stops the close at step=pass; an older head, a missing or unruled finding (a findings file beside a record with no code_reader included), a changed-line finding sent to the agenda (even said pre-existing), a finding tagged anything but minor with no outcome, a fix by no done slice, by the decomposition or by a REVIEW with no later commit on its file and a findings file R1 cannot place (a repo with no range here, a head that is no commit, in the record or in its file name, the base) are each refused naming the item; each fixed record passes (an open minor, a major by a done implementation slice, a base-line finding on the agenda, a read taken before a rebase classified at its own head, an adding suggestion with or without its run); what only R2-R7, L1 and L2 refused passes (an unwalked surface, an unequal unchanged entry, a base-line finding ruled out-of-model with no model, a class); an unreadable [review] table refuses nothing; claims in any form or none hold; a record of only heads and rulings holds and passes; check reads the shape" \
  || bad "the pass record --$p_bad"
# (11) pr check prints no claims=; (12) a pr record before the pass needs a read of the tip; (14) a Ready PR before the pass is warned; (19) by hand unchanged.
q_bad=""; RH="$PRC/h"; rnew "$RH" waive nocommit
r "$RH" pr branch P1 --name feat/h >/dev/null; printf 'c\n' >> "$RH/app.py"; git -C "$RH" commit -qam "feat: c"
BODY="$RH/.sikstack/works/phases/active/P1/topics/pr-body.md"; mkdir -p "${BODY%/*}"
printf '## Summary\n\nThe field stays blank when the age is unknown.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne line.\n\n## Why\n\nIt was asked.\n\n## Related issue\n\nNone.\n' > "$BODY"
s0=$(rsig "$RH"); o=$(r "$RH" pr record P1 --url https://github.com/acme/toy/pull/1); rc=$?; s1=$(rsig "$RH")
[ "$rc" = 1 ] && [ "$s0" = "$s1" ] && printf '%s\n' "$o" | grep -q '^pr record P1 --url: refused -- host:feat/h is recorded before P1.s review passed, and no read of its tip holds (topics/review-record.json): the review writes its record at the tip (mid-phase: run read-code' \
  && printf '%s\n' "$o" | grep -qx 'nothing was written' || q_bad="$q_bad [12 no read: rc $rc $o]"
rfind "$RH"; mkrec "$RH" P1 --kind read --merge "{$RCR, \"rulings\": [$(rej C01), $(rej C02)]}"; s0=$(rsig "$RH"); o=$(r "$RH" pr record P1 --url https://github.com/acme/toy/pull/1); rc=$?; s1=$(rsig "$RH")
[ "$rc" = 1 ] && [ "$s0" = "$s1" ] && printf '%s\n' "$o" | grep -qF 'R1: topics/code-read.md: C03 unruled' || q_bad="$q_bad [12 unruled: rc $rc $o]"
printf '{"state":"OPEN","isDraft":false,"headRefOid":"%s","updatedAt":"2026-12-10T00:00:00Z","comments":[]}\n' "$(git -C "$RH" rev-parse HEAD)" > "$RG/view.json"
# (W8) an unreadable [review] is read by nothing: no R2: line
cp "$RH/.sikstack/config.toml" "$PRC/config.h"; printf '\n[review]\nsurfaces = *.tsx\n' >> "$RH/.sikstack/config.toml"
mkrec "$RH" P1 --kind read --merge "{$RCR, \"rulings\": [$(rej C01), $(rej C02), $(rej C03)]}"; o=$(r "$RH" pr record P1 --url https://github.com/acme/toy/pull/1); rc=$?
cp "$PRC/config.h" "$RH/.sikstack/config.toml"
[ "$rc" = 0 ] && printf '%s\n' "$o" | grep -qx 'pr_branch=host:feat/h base=main url=https://github.com/acme/toy/pull/1' \
  && ! printf '%s\n' "$o" | grep -q 'warning:\|--undo' && [ "$(phase_field "$RH" P1 pr.branches.0.state)" = '"ready"' ] \
  && ! printf '%s\n' "$o" | grep -q 'R2:' || q_bad="$q_bad [12/14 read: rc $rc $o]"
pcc() { o=$(r "$RH" pr check P1); printf 'rc=%s\n%s\n' "$?" "$o"; }
# (11) pr check reads no record: with none, with one, and with an old record's claims key, it passes with no claims= line
rm "$RH/.sikstack/works/phases/active/P1/topics/review-record.json"; o=$(pcc)
printf '%s\n' "$o" | grep -qx 'rc=0' && printf '%s\n' "$o" | grep -qx 'pr_check=pass' && ! printf '%s\n' "$o" | grep -q '^claim' || q_bad="$q_bad [11 no record: $o]"
mkrec "$RH" P1 --merge '{"claims": [{"text": "The field is filled.", "proof": "nope.py"}]}'; o=$(pcc)
printf '%s\n' "$o" | grep -qx 'rc=0' && printf '%s\n' "$o" | grep -qx 'pr_check=pass' && ! printf '%s\n' "$o" | grep -q '^claim' || q_bad="$q_bad [11 old claims: $o]"
o=$(r "$RH" pr check --body "$BODY" --branch feat/h); rc=$?
[ "$rc" = 0 ] && ! printf '%s\n' "$o" | grep -q '^claim' && printf '%s\n' "$o" | grep -qx 'pr_check=pass' || q_bad="$q_bad [19 by hand: rc $rc $o]"
[ -z "$q_bad" ] && ok "pr record before the pass is refused with no read of the tip or an unruled finding (nothing written) and records on a read (kind read) of the tip, an unreadable [review] table refusing nothing, a plain PR (open before the pass, on the word) recorded with its state ready and no gh pr ready --undo warning; pr check prints no claims= on a phase (no record, or an old record's claims) or by hand" \
  || bad "pr record / pr check --$q_bad"
# (16) a phase with no product file passes, opens its gate and closes with no record asked; (17) a legacy phase passes with one line.
u_bad=""; RJ="$PRC/j"; rnew "$RJ" require nocommit
o_g=$(r "$RJ" gate P1 open --walkthrough walk); rc_g=$?; r "$RJ" gate P1 clear --words accept >/dev/null; o_c=$(r "$RJ" close P1)
[ "$rc_g" = 0 ] && printf '%s\n' "$o_c" | grep -qx 'step=pass state=done -- recorded' && ! printf '%s\n' "$o_g" "$o_c" | grep -q 'review-record\|pass_record' || u_bad="$u_bad [16: rc $rc_g $o_g // $o_c]"
RK="$PRC/k"; rnew "$RK"; python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d.pop("pass_record"); json.dump(d, open(sys.argv[1], "w"), indent=2)' "$RK/.sikstack/works/phases/active/P1/phase.json"
o=$(r "$RK" review P1 --verdict pass); rc=$?
[ "$rc" = 0 ] && [ "$(printf '%s\n' "$o" | grep -c '^pass_record: legacy phase -- pass recorded without the record$')" = 1 ] && printf '%s\n' "$o" | grep -qx 'phase P1 review: pass (status -> done)' || u_bad="$u_bad [17: rc $rc $o]"
[ -z "$u_bad" ] && ok "a phase with no product file opens its gate and closes with no record asked; a legacy phase (no pass_record) passes with its one pass_record: legacy line" || bad "the unchanged cases --$u_bad"
# The parser on P124's real findings (copied to tests/fixtures/), and the hunk reader on a -U0 diff with a pure deletion.
python3 - "$PLUGIN" <<'PY' && ok "the findings parser reads P124's real findings (heads with lens, severity and status; the first path:line after Evidence, bare or backticked, on its line or below; section headings skipped) and the hunk reader takes added ranges only" || bad "the findings parser or the hunk reader is wrong (its assertion above)"
import sys
from pathlib import Path
root = Path(sys.argv[1]); sys.path.insert(0, str(root / "scripts")); import wf_record as w, wf_record_git as wg
fx = root / "tests" / "fixtures"
got = [(f["id"], f["severity"], f["path"], f["start"], f["end"]) for f in w.parse_findings((fx / "code-read-p124-fix.md").read_text())]
assert got == [("C01", "major", "adapter.py", 469, 470), ("C02", "minor", "adapter.py", 245, 245), ("C03", "minor", "adapter.py", 378, 384),
               ("C04", "minor", "adapter.py", 491, 495), ("C05", "minor", "adapter.py", 252, 252), ("C06", "minor", "adapter.py", 487, 490)], got
got = [(f["id"], f["path"], f["start"]) for f in w.parse_findings((fx / "code-read-p124-round3.md").read_text())]
assert got[0] == ("C01", "plugins/sikstack/skills/pr/reference/body.md", 34) and got[-1][0] == "C05" and len(got) == 5, got
spans = wg.added_spans("diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1,0 +2,3 @@\n+a\n@@ -9,2 +11,0 @@\n-b\ndiff --git a/y b/y\n--- /dev/null\n+++ b/y\n@@ -0,0 +1 @@\n+c\n")
assert spans == {"x": [(2, 4)], "y": [(1, 1)]}, spans
print("parsed", len(got) + 6, "findings")
PY
# (F5) a bare findings file on a two-repo phase naming a path both repos hold is refused as ambiguous, whatever its
# ruling's lines say.
python3 - "$PLUGIN" "$PRC" <<'PY' && ok "a bare findings file naming a path of two repos is refused as ambiguous" || bad "R1's ambiguous path is wrong (its assertion above)"
import subprocess, sys
from pathlib import Path
root, scratch = Path(sys.argv[1]), Path(sys.argv[2]); sys.path.insert(0, str(root / "scripts")); import wf_record as w, wf_record_git as wg
reps = []
for name in ("api", "web"):
    d = scratch / f"f5-{name}"
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    for body, msg in (("a\nb\n", "base"), ("a\nb\nc\n", "c")):
        (d / "app.py").write_text(body)
        subprocess.run(["git", "-C", str(d), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(d), "commit", "-qm", msg], check=True)
    out = subprocess.run(["git", "-C", str(d), "rev-list", "HEAD"], capture_output=True, text=True, check=True).stdout.split()
    reps.append({"name": name, "cwd": str(d), "base": out[1], "head": out[0], "files": ["app.py"], "prefix": name + "/"})
pdir = scratch / "f5-phase"
(pdir / "topics").mkdir(parents=True)
(pdir / "topics/code-read.md").write_text("### C01 · failure paths · major · confirmed\n\n**Evidence.** `app.py:3`\n")
ranges = wg.scope_ranges(reps)
for lines in (None, "pre-existing"):
    ruling = dict({"file": "topics/code-read.md", "id": "C01", "ruling": "upheld", "outcome": "agenda"}, **({"lines": lines} if lines else {}))
    rec = {"kind": "read", "heads": {"api": reps[0]["head"], "web": reps[1]["head"]}, "code_reader": {"files": ["topics/code-read.md"]}, "rulings": [ruling]}
    got = w.check(rec, phase="P1", pdir=pdir, ranges=ranges, slices=[], required_gate=False, any_kind=True)
    assert len(got) == 1 and "app.py is a file of api and web and topics/code-read.md names no repo" in got[0], (lines, got)
    rec["code_reader"] = {"files": [{"path": "topics/code-read.md", "repo": "web"}]}
    got = w.check(rec, phase="P1", pdir=pdir, ranges=ranges, slices=[], required_gate=False, any_kind=True)
    assert len(got) == 1 and "web/app.py:3 (added hunk +3,1)" in got[0], (lines, got)
PY
