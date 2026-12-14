# tests/smoke/33-pass-record.sh: the pass record. Test 53.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 53: the pass record (P125) -- topics/review-record.json and its validator (scripts/wf_record.py): a stamped phase with product files passes, opens its gate, closes and records a PR before its pass only on a record that holds (R0 tip, R1 every finding ruled and changed lines fixed, L2 an adding suggestion's run, R2 surfaces walked, R3 unchanged cases equal, R4 claims, L1 no unread contract); pr check's claims=; route's unchanged and unread-contract advice; check reads the shape; a legacy phase, a phase with no product file and by-hand pr check unchanged; the findings parser on P124's real findings =="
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
# passes. (5) a minor one (C03) fixed by the suggestion slice F2 passes with no fix round recorded. (22) an adding suggestion
# needs its run; a shrinking one does not.
RD="$PRC/d"; rnew "$RD"; rfind "$RD"
up() { printf '{"file": "topics/code-read.md", "id": "%s", "ruling": "upheld", "outcome": "%s"%s}' "$1" "$2" "${3:-}"; }
mkrec "$RD" P1 --merge "{$RCR, \"rulings\": [$(up C01 agenda), $(up C02 agenda), $(rej C03)]}"; o=$(rtry "$RD")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R1: C01 (topics/code-read.md) is upheld in lines the phase changed, app.py:3 (added hunk +3,1), and ruled agenda: fix it in this round' \
  && ! printf '%s\n' "$o" | grep -q 'C02' || p_bad="$p_bad [4 agenda: $o]"
mkrec "$RD" P1 --merge "{$RCR, \"rulings\": [$(up C01 agenda ', "lines": "pre-existing"'), $(rej C02), $(rej C03)]}"; o=$(rtry "$RD")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF '(added hunk +3,1) (the ruling says pre-existing; the diff decides), and ruled agenda' || p_bad="$p_bad [4 said: $o]"
mkrec "$RD" P1 --merge "{$RCR, \"rulings\": [$(up C01 fix ', "by": "P1.F1"'), $(rej C02), $(rej C03)]}"; o=$(rtry "$RD")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R1: C01 (topics/code-read.md) is ruled fix by P1.F1, which is no slice of P1' || p_bad="$p_bad [4 no F1: $o]"
FPLAN='# fix\n\n## Claims and contracts\n\n- Unchanged: none -- a toy fix\n'; FRES='# result\n\n- status: done\n- claims: the toy line is fixed\n'
rslice "$RD" P1.F1 fix "$FPLAN" "$FRES"; rslice "$RD" P1.F2 fix "$FPLAN" "$FRES"
mkrec "$RD" P1 --merge "{$RCR, \"rulings\": [$(up C01 fix ', "by": "P1.F1"'), $(up C02 agenda), $(up C03 fix ', "by": "P1.F2", "change": "add"')]}"; o=$(rtry "$RD")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'L2: C03 (topics/code-read.md) is a suggestion ruled fix with change: add and no run' \
  && [ "$(printf '%s\n' "$o" | grep -c '^  ')" = 1 ] || p_bad="$p_bad [22 add: $o]"
mkrec "$RD" P1 --merge "{$RCR, \"rulings\": [$(up C01 fix ', "by": "P1.F1"'), $(up C02 agenda), $(up C03 fix ', "by": "P1.F2", "change": "shrink"')]}"; o=$(rtry "$RD")
printf '%s\n' "$o" | grep -qx 'rc=0' || p_bad="$p_bad [22 shrink: $o]"
mkrec "$RD" P1 --merge "{$RCR, \"rulings\": [$(up C01 fix ', "by": "P1.F1"'), $(up C02 agenda), $(up C03 fix ', "by": "P1.F2", "change": "add", "run": "python3 app.py -> c"')]}"
fp0=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["review"].get("fix_passes"))' "$RD/.sikstack/works/phases/active/P1/phase.json")
o=$(r "$RD" review P1 --verdict pass); rc=$?
[ "$rc" = 0 ] && [ "$fp0" = None ] && ! grep -q '"verdict": "changes_requested"' "$RD/.sikstack/works/events.jsonl" || p_bad="$p_bad [4/5/22 pass: rc $rc fp $fp0 $o]"
# (6) a changed user surface is walked: unwalked refused naming the file; fresh playwright-cli evidence passes; evidence older
# than the head commit is stale; the operator's words pass. (7) [review] not_surfaces takes promo/ out; surfaces = [] means none.
RE="$PRC/e"; rnew "$RE"; mkdir -p "$RE/web/app" "$RE/promo" "$RE/shots"; printf '<input/>\n' > "$RE/web/app/form.tsx"; printf '<p/>\n' > "$RE/promo/a.html"
git -C "$RE" add web promo && git -C "$RE" commit -qm "feat: form"; cp "$RE/.sikstack/config.toml" "$PRC/config.base"
mkrec "$RE" P1; o=$(rtry "$RE")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R2: web/app/form.tsx is a user surface the phase changed and no surface covers it' \
  && printf '%s\n' "$o" | grep -qF 'R2: promo/a.html is a user surface' || p_bad="$p_bad [6 unwalked: $o]"
printf 'png' > "$RE/shots/form.png"
SURF='"surfaces": [{"name": "form", "files": ["web/app/form.tsx", "promo/a.html"], "evidence": ["shots/form.png"]}]'
mkrec "$RE" P1 --merge "{$SURF}"; o=$(rtry "$RE"); printf '%s\n' "$o" | grep -qx 'rc=0' || p_bad="$p_bad [6 walked: $o]"
touch -t 200001010000 "$RE/shots/form.png"; o=$(rtry "$RE")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF "R2: surface 'form' evidence shots/form.png is stale: written before the head commit" || p_bad="$p_bad [6 stale: $o]"
mkrec "$RE" P1 --merge '{"surfaces": [{"name": "form", "files": ["web/app/form.tsx", "promo/a.html"], "not_walked": "operator: \"no browser today\""}]}'
o=$(rtry "$RE"); printf '%s\n' "$o" | grep -qx 'rc=0' || p_bad="$p_bad [6 words: $o]"
printf 'png' > "$RE/shots/form.png"; mkrec "$RE" P1 --merge '{"surfaces": [{"name": "form", "files": ["web/app/form.tsx"], "evidence": ["shots/form.png"]}]}'
o=$(rtry "$RE"); printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R2: promo/a.html' || p_bad="$p_bad [7 promo counted: $o]"
{ cat "$PRC/config.base"; printf '\n[review]\nnot_surfaces = ["promo/**"]\n'; } > "$RE/.sikstack/config.toml"
o=$(rtry "$RE"); printf '%s\n' "$o" | grep -qx 'rc=0' || p_bad="$p_bad [7 not_surfaces: $o]"
{ cat "$PRC/config.base"; printf "\n[review]\nnot_surfaces = [\n  'promo/**', # the promo site\n]\n"; } > "$RE/.sikstack/config.toml"
o=$(rtry "$RE"); printf '%s\n' "$o" | grep -qx 'rc=0' || p_bad="$p_bad [F2 toml: $o]"
{ cat "$PRC/config.base"; printf '\n[review]\nsurfaces = []\n'; } > "$RE/.sikstack/config.toml"; mkrec "$RE" P1
o=$(rtry "$RE"); printf '%s\n' "$o" | grep -qx 'rc=0' || p_bad="$p_bad [7 no surfaces: $o]"
# (8) the unchanged case: route advises a plan with none; at the pass a done slice with no entry is refused, unequal results are
# refused showing both, equal ones pass, and `Unchanged: none -- <why>` needs none. (10) no claims field is refused. (21) route
# names an external contract with no run unread; claims still listing it unread are refused, with its run they pass.
RS="$PRC/s"; rnew "$RS"
rslice "$RS" P1.S1 implementation '# plan\n\n## Claims and contracts\n\n- Claim: c is line 3.\n- External contract: Bash stops a command at 600 s (source: tool description)\n\n## Validate\n\nx\n' '# result\n\n- claims: c is line 3\n'
o_rt=$(r "$RS" route P1.S1)
printf '%s\n' "$o_rt" | grep -q '^advice: plan.md names no unchanged case' \
  && printf '%s\n' "$o_rt" | grep -qF 'advice: external contract unread: "Bash stops a command at 600 s (source: tool description)" -- its source is a tool description or a sibling file' \
  || p_bad="$p_bad [8/21 route: $o_rt]"
SP="$RS/.sikstack/works/phases/active/P1/slices/P1.S1"
printf '# plan\n\n## Claims and contracts\n\n- Unchanged: a user with an age set sees it\n- External contract: Bash stops a command at 600 s (run: `bash -c "sleep 1"` -> exit 0)\n' > "$SP/plan.md"
o_rt2=$(r "$RS" route P1.S1); printf '%s\n' "$o_rt2" | grep -q '^advice:' && p_bad="$p_bad [8/21 route advice where none: $o_rt2]"
mkrec "$RS" P1 --merge '{"unchanged": []}'; o=$(rtry "$RS")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R3: P1.S1 has no unchanged entry' || p_bad="$p_bad [8 none: $o]"
mkrec "$RS" P1 --merge '{"unchanged": [{"slice": "P1.S1", "case": "age set", "run": "python3 app.py", "base": "age=7", "head": "age="}]}'; o=$(rtry "$RS")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF "R3: P1.S1's unchanged case 'age set' differs: base='age=7' head='age='" || p_bad="$p_bad [8 differs: $o]"
# check --record reads the same rules with nothing moved: a review runs it before it hands back.
s0=$(rsig "$RS"); o=$(r "$RS" check --no-rebuild --record P1); rc=$?; s1=$(rsig "$RS")
[ "$rc" = 1 ] && [ "$s0" = "$s1" ] && printf '%s\n' "$o" | grep -qx 'record: 1 rule(s) broken for P1:' \
  && printf '%s\n' "$o" | grep -qF "  R3: P1.S1's unchanged case 'age set' differs: base='age=7' head='age='" || p_bad="$p_bad [8 check --record broken: rc $rc $o]"
mkrec "$RS" P1 --merge '{"unchanged": [{"slice": "P1.S1", "case": "age set", "run": "python3 app.py", "base": "age=7", "head": "age=7"}]}'; o=$(rtry "$RS")
printf '%s\n' "$o" | grep -qx 'rc=0' || p_bad="$p_bad [8 equal: $o]"
o=$(r "$RS" check --no-rebuild --record P1); rc=$?
[ "$rc" = 0 ] && printf '%s\n' "$o" | grep -qx 'record: holds for P1 (R0-R4)' || p_bad="$p_bad [8 check --record holds: rc $rc $o]"
printf '# plan\n\n## Steps\n\n- the rule: name a case, or write `Unchanged: none -- <why>`\n\n## Claims and contracts\n\n- Unchanged: a user with an age set sees it\n' > "$SP/plan.md"
mkrec "$RS" P1 --merge '{"unchanged": []}'; o=$(rtry "$RS")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF 'R3: P1.S1 has no unchanged entry' || p_bad="$p_bad [F2 quoted none: $o]"
printf '# plan\n\n## Claims and contracts\n\n- Unchanged: none -- a new file no user reads yet\n' > "$SP/plan.md"; mkrec "$RS" P1 --merge '{"unchanged": []}'; o=$(rtry "$RS")
printf '%s\n' "$o" | grep -qx 'rc=0' || p_bad="$p_bad [8 none-why: $o]"
printf '# result\n\n- status: done\n- validation: ran\n' > "$SP/result.md"; o=$(rtry "$RS")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF "R4: P1.S1's result.md has no claims field" || p_bad="$p_bad [10 no claims: $o]"
printf '# result\n\n- claims:\n  - c is line 3\n  - External contract: Bash stops a command at 600 s (source: tool description) -- unread\n- deviations: none\n' > "$SP/result.md"; o=$(rtry "$RS")
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qF "L1: P1.S1's claims list an external contract still unread" || p_bad="$p_bad [21 unread: $o]"
printf '# result\n\n- claims:\n  - c is line 3\n  - External contract: Bash stops a command at 600 s (run: bash -c "sleep 1" -> exit 0)\n- deviations: none\n' > "$SP/result.md"; o=$(rtry "$RS")
printf '%s\n' "$o" | grep -qx 'rc=0' || p_bad="$p_bad [21 run: $o]"
printf '# result\n\n- claims:\n  - c is line 3 (run: python3 app.py -> c); no external contract is unread\n- deviations: none\n' > "$SP/result.md"; o=$(rtry "$RS")
printf '%s\n' "$o" | grep -qx 'rc=0' || p_bad="$p_bad [F2 the word unread: $o]"
# (F3) the claims field reads in every form its sibling fields take, with the items under it (an unread contract there is
# still flagged), a parenthetical holding colons included; a word that merely contains claims, claims mid-line, a nested
# parenthetical, or a prose line with words between its parenthetical and the colon, is no field and is refused naming
# the form read.
for cf in '- claims (each with its run):' '- **claims**:' '- **claims (each with its run):**' '+ claims:' '1. claims:' '- `claims`:' \
    '- claims (one: a; two: b):'; do
  printf '# result\n\n- status: done\n%s\n  - c is line 3\n  - External contract: Bash stops a command at 600 s (source: tool description) -- unread\n- deviations: none\n' "$cf" > "$SP/result.md"
  o=$(r "$RS" check --no-rebuild --record P1); rc=$?
  [ "$rc" = 1 ] && printf '%s\n' "$o" | grep -qF "L1: P1.S1's claims list an external contract still unread" && ! printf '%s\n' "$o" | grep -q 'R4:' || p_bad="$p_bad [F3 form unread $cf: rc $rc $o]"
  printf '# result\n\n- status: done\n%s\n  - c is line 3 (run: python3 app.py -> c)\n- deviations: none\n' "$cf" > "$SP/result.md"
  o=$(r "$RS" check --no-rebuild --record P1); rc=$?
  [ "$rc" = 0 ] && printf '%s\n' "$o" | grep -qx 'record: holds for P1 (R0-R4)' || p_bad="$p_bad [F3 form $cf: rc $rc $o]"
done
for cf in '- disclaims: c is line 3' '- claimset: c is line 3' '- the claims below: c is line 3' '- claims (each with its run (see S2)):' \
    'Claims (C01-C05) are listed in the notes (see below):' '- Claims (all five) hold (each was run):'; do
  printf '# result\n\n- status: done\n%s\n' "$cf" > "$SP/result.md"; o=$(r "$RS" check --no-rebuild --record P1); rc=$?
  [ "$rc" = 1 ] && printf '%s\n' "$o" | grep -qF "R4: P1.S1's result.md has no claims field (a line \`claims:\`, bare or as a list item, with an optional parenthetical (no nested parentheses) before the colon)" \
    || p_bad="$p_bad [F3 not a field $cf: rc $rc $o]"
done
# a prose line of that form, above the real field, does not shadow it: the list's unread contract is still flagged. A line
# the field form matches first (`Claims:`, or `Claims (...):` with the colon right after) is read as the field.
printf '# result\n\n- status: done\nClaims (each with its run) follow (S1 and S2):\n- claims:\n  - c is line 3\n  - External contract: Bash stops a command at 600 s (source: tool description) -- unread\n- deviations: none\n' > "$SP/result.md"
o=$(r "$RS" check --no-rebuild --record P1); rc=$?
[ "$rc" = 1 ] && printf '%s\n' "$o" | grep -qF "L1: P1.S1's claims list an external contract still unread" && ! printf '%s\n' "$o" | grep -q 'R4:' || p_bad="$p_bad [F3 prose above the field: rc $rc $o]"
# check reads the record's shape: a bad ruling fails check, the fixed record passes it.
mkrec "$RS" P1 --merge '{"rulings": [{"file": "topics/code-read.md", "id": "C01", "ruling": "maybe"}]}'
o_ck=$(r "$RS" check --no-rebuild); rc_ck=$?; mkrec "$RS" P1; o_ck2=$(r "$RS" check --no-rebuild); rc_ck2=$?
[ "$rc_ck" = 1 ] && printf '%s\n' "$o_ck" | grep -qF "phase P1 topics/review-record.json rulings[0]: ruling 'maybe': expected upheld or rejected" && [ "$rc_ck2" = 0 ] \
  || p_bad="$p_bad [check: rc $rc_ck/$rc_ck2 $o_ck // $o_ck2]"
[ -z "$p_bad" ] && ok "the pass record: no record refuses review pass and gate open (nothing written) and stops the close at step=pass; an older head, a missing or unruled finding, a changed-line finding sent to the agenda (even said pre-existing), a fix by no done fix slice, an adding suggestion with no run, an unwalked or stale surface, a missing or unequal unchanged case, no claims field, an unread contract and a findings file R1 cannot place (a repo with no range here, a head that is no commit, in the record or in its file name, the base) are each refused naming the item; each fixed record passes (a base-line finding on the agenda, a read taken before a rebase classified at its own head, a shrink with no run, the operator's words, [review] not_surfaces and surfaces = [], Unchanged: none -- why); route advises the unchanged case and an unread contract; check reads the shape" \
  || bad "the pass record --$p_bad"
# (11) pr check's claims=; (12) a pr record before the pass needs a read of the tip; (14) a Ready PR before the pass is warned; (19) by hand unchanged.
q_bad=""; RH="$PRC/h"; rnew "$RH" waive nocommit
r "$RH" pr branch P1 --name feat/h >/dev/null; printf 'c\n' >> "$RH/app.py"; git -C "$RH" commit -qam "feat: c"
BODY="$RH/.sikstack/works/phases/active/P1/topics/pr-body.md"; mkdir -p "${BODY%/*}"
printf '## Summary\n\nThe field stays blank when the age is unknown.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne line.\n\n## Why\n\nIt was asked.\n\n## Related issue\n\nNone.\n' > "$BODY"
s0=$(rsig "$RH"); o=$(r "$RH" pr record P1 --url https://github.com/acme/toy/pull/1); rc=$?; s1=$(rsig "$RH")
[ "$rc" = 1 ] && [ "$s0" = "$s1" ] && printf '%s\n' "$o" | grep -q '^pr record P1 --url: refused -- host:feat/h is recorded before P1.s review passed, and no read of its tip holds (topics/review-record.json): run read-code' \
  && printf '%s\n' "$o" | grep -qx 'nothing was written' || q_bad="$q_bad [12 no read: rc $rc $o]"
rfind "$RH"; mkrec "$RH" P1 --kind read --merge "{$RCR, \"rulings\": [$(rej C01), $(rej C02)]}"; s0=$(rsig "$RH"); o=$(r "$RH" pr record P1 --url https://github.com/acme/toy/pull/1); rc=$?; s1=$(rsig "$RH")
[ "$rc" = 1 ] && [ "$s0" = "$s1" ] && printf '%s\n' "$o" | grep -qF 'R1: topics/code-read.md: C03 unruled' || q_bad="$q_bad [12 unruled: rc $rc $o]"
printf '{"state":"OPEN","isDraft":false,"headRefOid":"%s","updatedAt":"2026-12-10T00:00:00Z","comments":[]}\n' "$(git -C "$RH" rev-parse HEAD)" > "$RG/view.json"
# (F2) an unreadable [review] is R2's, a rule pr record does not run: no R2: line there
cp "$RH/.sikstack/config.toml" "$PRC/config.h"; printf '\n[review]\nsurfaces = *.tsx\n' >> "$RH/.sikstack/config.toml"
mkrec "$RH" P1 --kind read --merge "{$RCR, \"rulings\": [$(rej C01), $(rej C02), $(rej C03)]}"; o=$(r "$RH" pr record P1 --url https://github.com/acme/toy/pull/1); rc=$?
cp "$PRC/config.h" "$RH/.sikstack/config.toml"
[ "$rc" = 0 ] && printf '%s\n' "$o" | grep -qx 'pr_branch=host:feat/h base=main url=https://github.com/acme/toy/pull/1' \
  && printf '%s\n' "$o" | grep -qx "warning: host:feat/h is Ready on GitHub before P1's review passed; a PR stays a draft until the pass (close P1 flips it): gh pr ready --undo https://github.com/acme/toy/pull/1" \
  && ! printf '%s\n' "$o" | grep -q 'R2:' || q_bad="$q_bad [12/14 read: rc $rc $o]"
pcc() { o=$(r "$RH" pr check P1); printf 'rc=%s\n%s\n' "$?" "$o"; }
rm "$RH/.sikstack/works/phases/active/P1/topics/review-record.json"; o=$(pcc)
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qx 'claims=fail (no topics/review-record.json: each behaviour claim the body makes goes in R.claims with its proof)' \
  && printf '%s\n' "$o" | grep -qx 'pr_check=fail' || q_bad="$q_bad [11 no record: $o]"
mkrec "$RH" P1; o=$(pcc)
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qx 'claims=fail (R.claims has no entry for topics/pr-body.md: quote each behaviour claim the body makes, with its proof; or {"body": "topics/pr-body.md", "none": "<why>"} when it makes none)' || q_bad="$q_bad [11 no entry: $o]"
mkrec "$RH" P1 --merge '{"claims": [{"body": "topics/pr-body.md", "none": "a toy rename"}]}'; o=$(pcc)
printf '%s\n' "$o" | grep -qx 'rc=0' && printf '%s\n' "$o" | grep -qx 'claims=pass none (a toy rename)' || q_bad="$q_bad [F2 none: $o]"
CL='"text": "The field stays blank when the age is unknown."'
mkrec "$RH" P1 --merge "{\"claims\": [{\"body\": \"topics/pr-body.md\", $CL, \"proof\": \"app.py\"}, {$CL, \"proof\": \"tests/test_app.py::test_blank\"}]}"; o=$(pcc)
printf '%s\n' "$o" | grep -qx 'rc=0' && printf '%s\n' "$o" | grep -qx 'claims=pass 2/2 backed' && printf '%s\n' "$o" | grep -qx 'pr_check=pass' || q_bad="$q_bad [11 backed: $o]"
mkrec "$RH" P1 --merge "{\"claims\": [{\"text\": \"The field is filled.\", \"proof\": \"app.py\"}, {$CL, \"proof\": \"nope.py\"}, {$CL, \"proof\": \"docs.txt\"}]}"; o=$(pcc)
printf '%s\n' "$o" | grep -qx 'rc=1' && printf '%s\n' "$o" | grep -qx 'claims=fail 0/3 backed' && printf '%s\n' "$o" | grep -qx "claim_fail=quote not in the body: 'The field is filled.'" \
  && printf '%s\n' "$o" | grep -q "^claim_fail=proof 'nope.py' does not exist at head" && printf '%s\n' "$o" | grep -q '^claim_fail=proof docs.txt is neither a file the branch changed nor a test' \
  || q_bad="$q_bad [11 bad claims: $o]"
o=$(r "$RH" pr check --body "$BODY" --branch feat/h); rc=$?
[ "$rc" = 0 ] && ! printf '%s\n' "$o" | grep -q '^claim' && printf '%s\n' "$o" | grep -qx 'pr_check=pass' || q_bad="$q_bad [19 by hand: rc $rc $o]"
[ -z "$q_bad" ] && ok "pr record before the pass is refused with no read of the tip or an unruled finding (nothing written) and records on a read (kind read) of the tip, warning gh pr ready --undo for a PR already Ready; pr check's phase route prints claims= (no record, no entry, a quote not in the body, a proof missing at head or neither changed nor a test fail it; quoted claims proven by a changed file or a test pass), and by hand prints none" \
  || bad "pr record / pr check claims --$q_bad"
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
root = Path(sys.argv[1]); sys.path.insert(0, str(root / "scripts")); import wf_record as w, wf_record_config as wc, wf_record_git as wg
fx = root / "tests" / "fixtures"
got = [(f["id"], f["severity"], f["path"], f["start"], f["end"]) for f in w.parse_findings((fx / "code-read-p124-fix.md").read_text())]
assert got == [("C01", "major", "adapter.py", 469, 470), ("C02", "minor", "adapter.py", 245, 245), ("C03", "minor", "adapter.py", 378, 384),
               ("C04", "minor", "adapter.py", 491, 495), ("C05", "minor", "adapter.py", 252, 252), ("C06", "minor", "adapter.py", 487, 490)], got
got = [(f["id"], f["path"], f["start"]) for f in w.parse_findings((fx / "code-read-p124-round3.md").read_text())]
assert got[0] == ("C01", "plugins/sikstack/skills/pr/reference/body.md", 34) and got[-1][0] == "C05" and len(got) == 5, got
spans = wg.added_spans("diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1,0 +2,3 @@\n+a\n@@ -9,2 +11,0 @@\n-b\ndiff --git a/y b/y\n--- /dev/null\n+++ b/y\n@@ -0,0 +1 @@\n+c\n")
assert spans == {"x": [(2, 4)], "y": [(1, 1)]}, spans
assert not wc.is_surface(("deploy/nginx.conf.j2",), {}) and wc.is_surface(("templates/page.html.j2",), {}), "R2's default globs"
print("parsed", len(got) + 6, "findings")
PY
# (F5) [review] read by the fallback parser, forced (CI's Python has tomllib, so nothing else runs it there), as TOML 1.0
# reads it (and as tomllib does, where it exists); and a bare findings file on a two-repo phase naming a path both repos
# hold is refused as ambiguous, whatever its ruling's lines say. (F9) The table's lines split on TOML's newlines only:
# the fallback parser refuses a CR, so the CRLF row fails unless the split takes CRLF. (F11) A lone CR is refused only in
# raw text: the engine's caller reads config.toml with universal newlines, so there it is a newline and the file reads.
python3 - "$PLUGIN" "$PRC" <<'PY' && ok "the [review] table splits on TOML's newlines only (a CRLF file reads; in raw text a lone CR or a form feed is refused, while the engine's caller reads a lone CR as a newline; U+2028 and U+0085 stay in their glob), and the fallback parser (forced, no tomllib) reads TOML escapes, multi-line strings and tabs and refuses a JSON-only escape, a control character and a bad \\u, as tomllib does; a bare findings file naming a path of two repos is refused as ambiguous" || bad "the [review] fallback parser or R1's ambiguous path is wrong (its assertion above)"
import subprocess, sys
from pathlib import Path
root, scratch = Path(sys.argv[1]), Path(sys.argv[2]); sys.path.insert(0, str(root / "scripts")); import wf_record as w, wf_record_config as wc, wf_record_git as wg
try:
    import tomllib  # noqa: F401
    paths = (False, True)
except ImportError:
    paths = (False,)
R = "[review]\n"
for text, want in ((R + 'surfaces = ["\\U0001F600.tsx", "caf\\u00e9/*", "a\\tb"]\n', ["\U0001F600.tsx", "caf\u00e9/*", "a\tb"]),
                   (R + "surfaces = ['''\n*.tsx''', \"\"\"web/\\\n    *.html\"\"\", \"\"\"a\"\"\"\"\"]\n", ["*.tsx", "web/*.html", 'a""']),
                   (R + 'surfaces = ["a\tb"] # a tab\tin a comment\r\nnot_surfaces = [\r\n  "x/**",\r\n]\r\n', ["a\tb"]),
                   (R + 'surfaces = [\r"a"]\n', ValueError), (R + 'surfaces = ["a"]\x0c\n', ValueError),
                   (R + 'surfaces = ["x y", "x\x85y"]\n', ["x y", "x\x85y"]),
                   (R + 'surfaces = ["a\\/b"]\n', ValueError), (R + 'surfaces = ["a\x01b"]\n', ValueError),
                   (R + "surfaces = ['a\x7fb']\n", ValueError), (R + 'surfaces = ["\\uD800"]\n', ValueError),
                   (R + 'surfaces = ["a"] # \x01\n', ValueError)):
    for use in paths:
        try:
            got = wc.read_review_config(text, use_tomllib=use)["surfaces"]
        except ValueError:
            got = ValueError
        assert got == want, (use, text, got, want)
import os
os.chdir(scratch / "f5"); import wf_pr_record
crd = scratch / "f11-cr"; crd.mkdir(); (crd / "config.toml").write_bytes((R + 'surfaces = [\r"a"]\n').encode())
wf_pr_record.ROOT = crd
assert wf_pr_record._pass_record_config()["surfaces"] == ["a"], wf_pr_record._pass_record_config()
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
    got = w.check(rec, phase="P1", pdir=pdir, ranges=ranges, slices=[], required_gate=False, config={}, rules=("R1",))
    assert len(got) == 1 and "app.py is a file of api and web and topics/code-read.md names no repo" in got[0], (lines, got)
    rec["code_reader"] = {"files": [{"path": "topics/code-read.md", "repo": "web"}]}
    got = w.check(rec, phase="P1", pdir=pdir, ranges=ranges, slices=[], required_gate=False, config={}, rules=("R1",))
    assert len(got) == 1 and "web/app.py:3 (added hunk +3,1)" in got[0], (lines, got)
PY
