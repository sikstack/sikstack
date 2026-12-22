# tests/smoke/34-guard-hold-base-in.sh: the guard's pass-record hold, pr base-in, the review's rounds, the landing, an
# executor's throwaway base checkout. Tests 54 55 56 66 66b 66c 66d 71.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 54: the guard holds an unread or unpassed PR (P125) -- in every session, a stamped, unpassed phase's recorded PR branch is not pushed (git push in every form: -u, HEAD:<b>, a bare push, -C, cd, --all, --mirror, a glob that matches it, -o -h) or opened as a draft (gh pr create --draft or -d, or gh pr new, --head or the current branch, from /tmp too) until a read (kind read) or review record holds R0 and R1 at its tip (an open decision passes on a waived gate too, an open fix does not; a stack's lower branch is judged at the head it was read with, one that moved since at itself), never opened as anything but a draft before the pass, on a cleared required gate too, and while it is held every gh pr ready and merge in its workspace waits, whatever it names, but for the exact line close prints, as the whole command, for a passed or unstamped phase's own recorded PR URL; a delete, a dry run, another branch, a glob that misses it, --undo / --disable-auto (bare or =true), a phase with no product file, a legacy phase, a corrupt phase.json, no workspace and a missing validator pass; a multi-repo host reads the repo -C names =="
newtmp GHW; GHW=$(cd "$GHW" && pwd -P)
GHB="$GHW/bin"; mkdir -p "$GHB"; printf '#!/bin/sh\necho "stub: no gh here" >&2\nexit 1\n' > "$GHB/gh"; chmod +x "$GHB/gh"
# hw <dir> <command...>: the engine in <dir> with the failing gh stub; gk <cwd> <command> [guard.py]: the guard's decision and
# reason for that Bash call in the main session (no agent_type), "pass" when it prints nothing
hw() { local _d=$1; shift; ( cd "$_d" && PATH="$GHB:$PATH" python3 "$ENG" "$@" 2>&1 ); }
gk() { python3 -c 'import json,sys; print(json.dumps({"hook_event_name":"PreToolUse","tool_name":"Bash","cwd":sys.argv[1],"tool_input":{"command":sys.argv[2]}}))' "$1" "$2" \
  | python3 "${3:-$PLUGIN/hooks/guard.py}" | python3 -c 'import json,sys; t=sys.stdin.read(); o=json.loads(t)["hookSpecificOutput"] if t.strip() else None; print(o["permissionDecision"] + " " + o["permissionDecisionReason"] if o else "pass")'; }
gkd() { gk "$@" | cut -d" " -f1; }
k_bad=""
GHH="$GHW/h"; mkhost "$GHH" >/dev/null 2>&1 && printf 'a\nb\n' > "$GHH/app.py" && git -C "$GHH" add -A && git -C "$GHH" commit -qm "chore: base" \
  && hw "$GHH" phase new --phase P1 --name toy --objective toy >/dev/null && hw "$GHH" gate P1 waive --note toy >/dev/null \
  && hw "$GHH" slice status P1.DECOMP done >/dev/null && hw "$GHH" pr branch P1 --name feat/h >/dev/null || k_bad="$k_bad [setup]"
# a recorded branch with no product file yet: the record does not apply
[ "$(gkd "$GHH" 'git push -u origin feat/h')" = pass ] || k_bad="$k_bad [no product file]"
printf 'c\n' >> "$GHH/app.py"; git -C "$GHH" commit -qam "feat: c"
KDENY=('git push -u origin feat/h' 'git push' 'git push origin' 'git push origin HEAD' 'git push origin HEAD:feat/h' 'git push origin feat/h:refs/heads/feat/h'
  'git push --all origin' 'echo ok; git push origin feat/h' 'gh pr create --draft --head feat/h' 'gh pr create --draft --title t --body b' 'gh pr create -d -H acme:feat/h' 'gh pr new --draft=true --head feat/h'
  'git push origin @' 'git push origin "refs/heads/*:refs/heads/*"' 'git push -oci.skip origin' 'git push --mirror origin' 'git push origin "refs/heads/feat/*"'
  'git push -o -h origin feat/h' 'cd /tmp && gh pr create -R acme/toy --draft --head feat/h')
# no draft: held until the pass, whatever a read says
KPLAIN=('gh pr create --head feat/h' 'gh pr create --title t --body b' 'gh pr new --head feat/h' 'gh pr create --draft=false --head feat/h' 'gh pr create --draft -d=false --head feat/h'
  'gh pr create --head feat/h --title --draft' 'cd /tmp && gh pr create -R acme/toy --head feat/h')
KPASS=('git push origin main' 'git push origin --delete feat/h' 'git push origin :feat/h' 'git push --dry-run origin feat/h' 'git push -n origin feat/h'
  'git push origin feat/other' 'git push -h' 'gh pr create --draft --head feat/other' 'gh pr create --head feat/other' 'gh pr view' 'gh pr list' 'git status'
  'git push origin "refs/heads/release/*:refs/heads/release/*"' 'git push origin "refs/tags/*:refs/tags/*"')
for c in "${KDENY[@]}" "${KPLAIN[@]}"; do [ "$(gkd "$GHH" "$c")" = deny ] || k_bad="$k_bad [deny unread? $c]"; done
for c in "git -C $GHH push -u origin feat/h" "cd $GHH && git push"; do [ "$(gkd "$GHW" "$c")" = deny ] || k_bad="$k_bad [deny elsewhere? $c]"; done
for c in "${KPASS[@]}"; do [ "$(gkd "$GHH" "$c")" = pass ] || k_bad="$k_bad [pass unread? $c]"; done
# from main the head is only what -H names, attached too (gh's own reading of its options)
git -C "$GHH" switch -q main; for c in 'gh pr create --draft -Hfeat/h' 'gh pr create -dH feat/h'; do [ "$(gkd "$GHH" "$c")" = deny ] || k_bad="$k_bad [deny from main? $c]"; done
[ "$(gkd "$GHH" 'gh pr create --draft -Hfeat/other')" = pass ] || k_bad="$k_bad [pass from main? -Hfeat/other]"; git -C "$GHH" switch -q feat/h
k_r0=$(gk "$GHH" 'git push -u origin feat/h')
printf '%s\n' "$k_r0" | grep -q "^deny sikstack guard: git push of feat/h is P1's recorded PR branch and P1's review has not passed: no fresh-eyes read covers its tip $(git -C "$GHH" rev-parse --short=7 HEAD) (topics/review-record.json: R0: no topics/review-record.json" \
  && printf '%s\n' "$k_r0" | grep -q 'Run read-code on the branch' && printf '%s\n' "$k_r0" | grep -qF "The operator's own \`!\` command is outside this hook." \
  && [ "$(printf '%s\n' "$k_r0" | wc -l | tr -d ' ')" = 1 ] || k_bad="$k_bad [reason: $k_r0]"
# a read with a finding unruled holds it (R1); every finding ruled at the tip lets it go; a commit after the read holds it again (R0)
KT="$GHH/.sikstack/works/phases/active/P1/topics"; mkdir -p "$KT"
printf '### C01 · failure paths · major · confirmed\n\n**Evidence.** `app.py:3`\n\n### C02 · tests · minor · suspected\n\n**Evidence.** `app.py:1`\n' > "$KT/code-read.md"
KREJ='{"file": "topics/code-read.md", "id": "C0N", "ruling": "rejected", "why": "not reproduced"}'
mkrec "$GHH" P1 --kind read --merge "{\"code_reader\": {\"files\": [\"topics/code-read.md\"]}, \"rulings\": [${KREJ/C0N/C01}]}"
k_r1=$(gk "$GHH" 'gh pr create --draft --head feat/h')
printf '%s\n' "$k_r1" | grep -q '^deny sikstack guard: gh pr create of feat/h .*(topics/review-record.json: R1: topics/code-read.md: C02 unruled' || k_bad="$k_bad [R1: $k_r1]"
mkrec "$GHH" P1 --kind read --merge "{\"code_reader\": {\"files\": [\"topics/code-read.md\"]}, \"rulings\": [${KREJ/C0N/C01}, ${KREJ/C0N/C02}]}"
for c in "${KDENY[@]}"; do [ "$(gkd "$GHH" "$c")" = pass ] || k_bad="$k_bad [pass after read? $c]"; done
for c in "${KPLAIN[@]}"; do [ "$(gkd "$GHH" "$c")" = deny ] || k_bad="$k_bad [plain after read? $c]"; done
k_pl=$(gk "$GHH" 'gh pr create --head feat/h')
printf '%s\n' "$k_pl" | grep -qF "deny sikstack guard: feat/h is P1's recorded PR branch and P1's review has not passed: until then its PR opens only as a draft, that flag first (gh pr create --draft --base main --head feat/h ...); close P1 makes it Ready" || k_bad="$k_bad [plain reason: $k_pl]"
[ "$(gkd "$GHW" "git -C $GHH push -u origin feat/h")" = pass ] || k_bad="$k_bad [pass after read -C]"
printf 'd\n' >> "$GHH/app.py"; git -C "$GHH" commit -qam "feat: d"
gk "$GHH" 'git push -u origin feat/h' | grep -q "R0: heads.host is .*: the record is for an older commit" || k_bad="$k_bad [stale read: $(gk "$GHH" 'git push -u origin feat/h')]"
mkrec "$GHH" P1 --kind read; [ "$(gkd "$GHH" 'git push -u origin feat/h')" = pass ] || k_bad="$k_bad [re-read]"
# the PR, recorded on the read: while P1 is held every gh pr ready and merge in the workspace waits, whatever it names (only
# --undo / --disable-auto as a flag, bare or =true, pass); after the pass everything passes
hw "$GHH" pr record P1 --url https://github.com/acme/toy/pull/7 >/dev/null || k_bad="$k_bad [pr record]"
KRDY=('gh pr ready https://github.com/acme/toy/pull/7' 'gh pr merge https://github.com/acme/toy/pull/7 --squash' 'gh pr ready 7' 'gh pr ready acme/toy/pull/7'
  'gh pr merge' 'gh pr merge feat/h --auto' 'gh pr ready -R acme/toy 7' 'gh -R acme/toy pr merge 7 --squash' 'gh pr merge 7 -R git@github.com:acme/toy.git'
  'gh pr ready 7 -R https://github.com/acme/toy' 'gh pr merge 7 -R acme/other --squash' 'gh pr merge 8' 'gh pr ready 7 --undo=false' 'gh pr merge --disable-auto=false'
  'gh pr merge --disable-auto --disable-auto=false 7' 'gh pr merge 7 --subject --disable-auto' 'gh pr merge 7 -t --help' 'gh pr -R acme/toy merge 7' 'cd /tmp && gh pr merge 7')
for c in "${KRDY[@]}"; do [ "$(gkd "$GHH" "$c")" = deny ] || k_bad="$k_bad [deny ready? $c]"; done
for c in 'gh pr ready --undo https://github.com/acme/toy/pull/7' 'gh pr ready --undo=true 7' 'gh pr merge --disable-auto 7' 'gh pr merge --disable-auto' \
    'gh pr view 7' 'gh pr ready --help' 'gh pr merge 7 --help'; do
  [ "$(gkd "$GHH" "$c")" = pass ] || k_bad="$k_bad [pass ready? $c]"
done
# (F7, F10) beside held P1, P2 has passed (PR 8) and P3 is not stamped (PR 9): a whole command that is exactly the line
# close prints passes (gh pr ready <url>, gh pr merge <url> with boolean flags; a trailing slash dropped); a number,
# another form, an option's value, P1's own URL, or the URL inside a quoted value, beside a redirect, pipe, list, comment,
# cd, -R or -- still waits
KA="$GHH/.sikstack/works/phases/active"
python3 -c 'import json,os,sys
d=json.load(open(os.path.join(sys.argv[1], "P1", "phase.json")))
for pid, n in (("P2", 8), ("P3", 9)):
    e=dict(d, id=pid, pr={"branches": [{"branch": "feat/" + pid, "url": "https://github.com/acme/toy/pull/%d" % n}]})
    e.pop("pass_record") if pid == "P3" else e.update(review={"status": "pass"})
    os.makedirs(os.path.join(sys.argv[1], pid)); json.dump(e, open(os.path.join(sys.argv[1], pid, "phase.json"), "w"))' "$KA" || k_bad="$k_bad [P2 setup]"
KU=https://github.com/acme/toy/pull
for c in "gh pr ready $KU/8" "gh pr merge $KU/8 --squash" "gh pr merge --squash $KU/8/" "gh pr merge $KU/8" "gh pr merge '$KU/8' --rebase=true -d" "gh pr ready $KU/9"; do
  [ "$(gkd "$GHH" "$c")" = pass ] || k_bad="$k_bad [pass passed PR? $c]"
done
for c in "${KRDY[@]}" "gh pr ready 8" "gh pr merge ${KU}/8x" "gh pr merge $KU/8//" "gh pr merge 7 --subject $KU/8" "gh pr merge $KU/8 7" "gh pr ready 9" \
    "gh pr merge --squash --body=\"see $KU/8 (follow-up)\"" "gh pr merge --squash --subject=\"Land $KU/8|x\" 7" "gh pr merge --squash --body=\"x $KU/8;\" 7" \
    "gh pr merge $KU/8 --squash > f" "gh pr merge $KU/8 --squash 2>&1" "gh pr merge $KU/8 | cat" "gh pr merge $KU/8;gh pr merge 7" "gh pr merge $KU/8 # x" \
    "gh pr merge $KU/8"$'\n'"gh pr merge 7" "cd /tmp && gh pr merge $KU/8" "gh -R acme/toy pr merge $KU/8" "gh pr merge $KU/8 -R acme/toy" "gh pr merge -- $KU/8" \
    "gh pr ready $KU/8 --squash" "gh pr merge $KU/8 --squash=false"; do
  [ "$(gkd "$GHH" "$c")" = deny ] || k_bad="$k_bad [deny beside a passed PR? $c]"
done
rm -rf "$KA/P2" "$KA/P3"
git -C "$GHH" switch -q main; for c in 'gh pr merge -m 7' 'gh pr merge -r https://github.com/acme/toy/pull/7' 'gh pr merge -m 8' 'cd /tmp && gh pr merge https://github.com/acme/toy/pull/7'; do
  [ "$(gkd "$GHH" "$c")" = deny ] || k_bad="$k_bad [deny from main? $c]"
done; git -C "$GHH" switch -q feat/h
k_rd=$(gk "$GHH" 'gh pr ready https://github.com/acme/other/pull/3')
printf '%s\n' "$k_rd" | grep -q "^deny sikstack guard: gh pr ready waits while a phase's review has not passed: P1's https://github.com/acme/toy/pull/7 (feat/h) waits for its pass, .*whatever PR it names -- run the review, then close P1 lands it (a draft is made Ready there)" \
  && printf '%s\n' "$k_rd" | grep -qF "A passed phase's own close line still passes: exactly \`gh pr ready <url>\` or \`gh pr merge <url>\` with its method flag, as the whole command" \
  && printf '%s\n' "$k_rd" | grep -qF "For an unrelated PR: The operator's own \`!\` command is outside this hook." || k_bad="$k_bad [ready reason: $k_rd]"
# fail open: a corrupt phase.json, a legacy phase (no stamp), a missing validator, no workspace
KPJ="$GHH/.sikstack/works/phases/active/P1/phase.json"; cp "$KPJ" "$GHW/phase.keep"; printf '{' > "$KPJ"
[ "$(gkd "$GHH" 'gh pr ready 7')" = pass ] || k_bad="$k_bad [corrupt phase.json]"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d.pop("pass_record"); json.dump(d, open(sys.argv[2], "w"), indent=2)' "$GHW/phase.keep" "$KPJ"
[ "$(gkd "$GHH" 'gh pr ready 7')" = pass ] || k_bad="$k_bad [legacy]"
cp "$GHW/phase.keep" "$KPJ"; printf 'e\n' >> "$GHH/app.py"; git -C "$GHH" commit -qam "feat: e"
mkdir -p "$GHW/lone/hooks"; cp "$PLUGIN"/hooks/guard*.py "$GHW/lone/hooks/"
[ "$(gkd "$GHH" 'git push -u origin feat/h')" = deny ] && [ "$(gkd "$GHH" 'git push -u origin feat/h' "$GHW/lone/hooks/guard.py")" = pass ] || k_bad="$k_bad [no validator]"
git init -q "$GHW/plain" && git -C "$GHW/plain" commit -q --allow-empty -m x && git -C "$GHW/plain" switch -q -c feat/h
[ "$(gkd "$GHW/plain" 'git push -u origin feat/h')" = pass ] && [ "$(gkd "$GHW/plain" 'gh pr merge 7')" = pass ] || k_bad="$k_bad [no workspace]"
# (unchanged) the review writes its record (kind: review) at the tip: the push and the draft pass; after the pass so do Ready and merge
mkrec "$GHH" P1; for c in 'git push -u origin feat/h' 'gh pr create --draft --head feat/h'; do [ "$(gkd "$GHH" "$c")" = pass ] || k_bad="$k_bad [review record? $c]"; done
[ "$(gkd "$GHH" 'gh pr ready 7')" = deny ] || k_bad="$k_bad [ready before the pass]"
k_pass=$(hw "$GHH" review P1 --verdict pass) || k_bad="$k_bad [pass: $k_pass]"
for c in "${KRDY[@]}" "${KDENY[@]}" "${KPLAIN[@]}"; do [ "$(gkd "$GHH" "$c")" = pass ] || k_bad="$k_bad [pass after the pass? $c]"; done
# a multi-repo host: -C names the repo; the record's heads name it
GHM="$GHW/m"; mkdir -p "$GHM/api"; { git -C "$GHM/api" init -q && printf 'x\n' > "$GHM/api/api.py" && git -C "$GHM/api" add -A && git -C "$GHM/api" commit -qm "feat: api" \
  && mkhost "$GHM" && hw "$GHM" repo add api && hw "$GHM" init && hw "$GHM" phase new --phase P1 --name multi --objective toy && hw "$GHM" gate P1 waive --note toy \
  && hw "$GHM" slice status P1.DECOMP done && hw "$GHM" pr branch P1 --repo api --name feat/api && printf 'y\n' >> "$GHM/api/api.py" && git -C "$GHM/api" commit -qam "feat: y"; } > "$GHW/m.txt" 2>&1 \
  || k_bad="$k_bad [multi setup: $(tail -3 "$GHW/m.txt")]"
for c in 'git -C api push -u origin feat/api' 'cd api && git push' 'cd api && gh pr create --draft'; do [ "$(gkd "$GHM" "$c")" = deny ] || k_bad="$k_bad [multi deny? $c]"; done
[ "$(gkd "$GHM" 'git push -u origin feat/api')" = pass ] || k_bad="$k_bad [multi: the host's own push]"
mkrec "$GHM" P1 --kind read; for c in 'git -C api push -u origin feat/api' 'cd api && gh pr create --draft'; do [ "$(gkd "$GHM" "$c")" = pass ] || k_bad="$k_bad [multi read? $c]"; done
# (F2) after a rebase onto a newer main the guard takes the engine's base, as pr record does: main's own m.py:1 on the agenda
# passes both; the phase's app.py:3 on the agenda is refused by both
GHR="$GHW/r"; { mkhost "$GHR" && printf 'a\nb\n' > "$GHR/app.py" && git -C "$GHR" add -A && git -C "$GHR" commit -qm "chore: base" \
  && hw "$GHR" phase new --phase P1 --name toy --objective toy && hw "$GHR" gate P1 waive --note toy && hw "$GHR" slice status P1.DECOMP done \
  && hw "$GHR" pr branch P1 --name feat/h && printf 'c\n' >> "$GHR/app.py" && git -C "$GHR" commit -qam "feat: c" && git -C "$GHR" switch -q main \
  && printf 'm\n' > "$GHR/m.py" && git -C "$GHR" add m.py && git -C "$GHR" commit -qm "feat: m" && git -C "$GHR" switch -q feat/h && git -C "$GHR" rebase -q main; } > "$GHW/r.txt" 2>&1 \
  || k_bad="$k_bad [rebase setup: $(tail -3 "$GHW/r.txt")]"
KRT="$GHR/.sikstack/works/phases/active/P1/topics"; mkdir -p "$KRT"
for ev in m.py:1 app.py:3; do
  printf '### C01 · failure paths · minor · confirmed\n\n**Evidence.** `%s`\n' "$ev" > "$KRT/code-read.md"
  mkrec "$GHR" P1 --kind read --merge '{"code_reader": {"files": ["topics/code-read.md"]}, "rulings": [{"file": "topics/code-read.md", "id": "C01", "ruling": "upheld", "outcome": "agenda"}]}'
  kg=$(gkd "$GHR" 'git push -u origin feat/h'); git -C "$GHR/.sikstack" add -A >/dev/null 2>&1; git -C "$GHR/.sikstack" commit -qm snap >/dev/null 2>&1
  hw "$GHR" pr record P1 --url https://github.com/acme/toy/pull/9 >/dev/null; kr=$?; git -C "$GHR/.sikstack" reset -q --hard HEAD
  case "$ev:$kg:$kr" in m.py:1:pass:0|app.py:3:deny:1) ;; *) k_bad="$k_bad [rebase $ev: guard $kg, pr record rc $kr]" ;; esac
done
# what a draft needs, on each gate: an open question (decision) lets the push and the draft go and, on a waived gate, still stops
# check --record and the pass; a fix not done holds both; no plain create or Ready before the pass, the gate cleared too
kset() { printf '### C01 · failure paths · minor · confirmed\n\n**Evidence.** `app.py:3`\n' > "$1/.sikstack/works/phases/active/P1/topics/code-read.md" \
  && mkrec "$1" P1 --merge "{\"code_reader\": {\"files\": [\"topics/code-read.md\"]}, \"rulings\": [{\"file\": \"topics/code-read.md\", \"id\": \"C01\", \"ruling\": \"upheld\", $2}]}"; }
for g in "waive --note toy" require; do
  GHD="$GHW/d-${g%% *}"; { mkhost "$GHD" && printf 'a\nb\n' > "$GHD/app.py" && git -C "$GHD" add -A && git -C "$GHD" commit -qm "chore: base" \
    && hw "$GHD" phase new --phase P1 --name toy --objective toy && hw "$GHD" gate P1 $g && hw "$GHD" slice status P1.DECOMP done && hw "$GHD" pr branch P1 --name feat/h \
    && printf 'c\n' >> "$GHD/app.py" && git -C "$GHD" commit -qam "feat: c" && hw "$GHD" slice new --phase P1 --slice P1.F1 --name fix --kind fix --risk low \
    && mkdir -p "$GHD/.sikstack/works/phases/active/P1/topics"; } > "$GHW/d.txt" 2>&1 || k_bad="$k_bad [$g setup: $(tail -3 "$GHW/d.txt")]"
  KDR=('git push -u origin feat/h' 'gh pr create --draft --base main --head feat/h'); KNO=('gh pr create --base main --head feat/h' 'gh pr ready 7' 'gh pr merge 7')
  kset "$GHD" '"outcome": "fix", "by": "P1.F1"'
  for c in "${KDR[@]}" "${KNO[@]}"; do [ "$(gkd "$GHD" "$c")" = deny ] || k_bad="$k_bad [$g, a fix not done? $c]"; done
  kset "$GHD" '"outcome": "decision"'
  for c in "${KDR[@]}"; do [ "$(gkd "$GHD" "$c")" = pass ] || k_bad="$k_bad [$g, decision? $c: $(gk "$GHD" "$c")]"; done
  for c in "${KNO[@]}"; do [ "$(gkd "$GHD" "$c")" = deny ] || k_bad="$k_bad [$g, decision, no draft? $c]"; done
  if [ "$g" = require ]; then
    { hw "$GHD" gate P1 open --walkthrough w && hw "$GHD" gate P1 clear --words accept; } > "$GHW/d.txt" 2>&1 || k_bad="$k_bad [decision on the gate: $(cat "$GHW/d.txt")]"
    for c in "${KDR[@]}"; do [ "$(gkd "$GHD" "$c")" = pass ] || k_bad="$k_bad [cleared? $c]"; done
    for c in "${KNO[@]}"; do [ "$(gkd "$GHD" "$c")" = deny ] || k_bad="$k_bad [cleared, not passed? $c]"; done
  else
    hw "$GHD" check --no-rebuild --record P1 | grep -q 'R1: C01 .*ruled decision, but the gate is not required' && ! hw "$GHD" review P1 --verdict pass >/dev/null || k_bad="$k_bad [decision passed a waived gate]"
  fi
done
# a stack in one phase: the record holds the upper tip, the lower branch was read with it (push, draft, and pr record from the lower
# branch); a lower branch with a commit since is judged at its own tip, and an unruled finding holds both
GHS="$GHW/s"; { mkhost "$GHS" && printf 'a\nb\n' > "$GHS/app.py" && git -C "$GHS" add -A && git -C "$GHS" commit -qm "chore: base" \
  && hw "$GHS" phase new --phase P1 --name toy --objective toy && hw "$GHS" gate P1 waive --note toy && hw "$GHS" slice status P1.DECOMP done \
  && hw "$GHS" pr branch P1 --name feat/lo && printf 'c\n' >> "$GHS/app.py" && git -C "$GHS" commit -qam "feat: c" \
  && hw "$GHS" pr branch P1 --name feat/up --base feat/lo && printf 'd\n' >> "$GHS/app.py" && git -C "$GHS" commit -qam "feat: d" \
  && mkdir -p "$GHS/.sikstack/works/phases/active/P1/topics"; } > "$GHW/s.txt" 2>&1 || k_bad="$k_bad [stack setup: $(tail -3 "$GHW/s.txt")]"
KST=('git push -u origin feat/lo' 'git push -u origin feat/up' 'gh pr create --draft --base main --head feat/lo' 'gh pr create --draft --base feat/lo --head feat/up')
for c in "${KST[@]}"; do [ "$(gkd "$GHS" "$c")" = deny ] || k_bad="$k_bad [stack unread? $c]"; done
kset "$GHS" '"outcome": "fix", "by": "P1.F1"'; for c in "${KST[@]}"; do [ "$(gkd "$GHS" "$c")" = deny ] || k_bad="$k_bad [stack, a fix not done? $c]"; done
rm "$GHS/.sikstack/works/phases/active/P1/topics/code-read.md"; mkrec "$GHS" P1
for c in "${KST[@]}"; do [ "$(gkd "$GHS" "$c")" = pass ] || k_bad="$k_bad [stack read? $c: $(gk "$GHS" "$c")]"; done
git -C "$GHS" switch -q feat/lo; hw "$GHS" pr record P1 --branch feat/lo --url https://github.com/acme/toy/pull/11 > "$GHW/s.txt" || k_bad="$k_bad [stack: pr record on the lower branch: $(cat "$GHW/s.txt")]"
printf 'x\n' > "$GHS/x.py"; git -C "$GHS" add x.py; git -C "$GHS" commit -qm "feat: x"
gk "$GHS" "${KST[0]}" | grep -q "^deny .*R0: heads.host is .*: the record is for an older commit" && [ "$(gkd "$GHS" "${KST[2]}")" = deny ] || k_bad="$k_bad [stack: the lower branch moved since: $(gk "$GHS" "${KST[0]}")]"
[ "$(gkd "$GHS" "${KST[1]}")" = pass ] || k_bad="$k_bad [stack: the upper branch as read]"
hw "$GHS" pr record P1 --branch feat/lo --url https://github.com/acme/toy/pull/11 >/dev/null && k_bad="$k_bad [stack: pr record took a moved lower branch]"
[ -z "$k_bad" ] && ok "the guard holds a stamped, unpassed phase's recorded PR branch in the main session: every push form (-u, HEAD:<b>, bare, --all, --mirror, a matching glob, -o -h, -C, cd) and gh pr create --draft (or -d, or gh pr new; --head or current, from /tmp too) are denied until a read or review record holds R0 and R1 at the tip (a decision left open passes on either gate, a fix not done does not, a stack's lower branch goes with the head it was read with; no record, an unruled finding, an older head each named, one line, read-code and the operator's ! named), a create that is no draft until the pass whatever the read says, and every gh pr ready / merge in the workspace, whatever its selector, -R or cwd, until the pass (the held PR, close and the exact close line named), but for a whole command that is exactly the close line of a passed or unstamped phase beside it (a quoted value, a redirect, pipe, list, cd, -R or -- waits); a delete, a dry run, another branch, a glob that misses it, --undo / --disable-auto (bare or =true), help, no product file, a corrupt or legacy phase.json, no workspace and a missing validator pass; a multi-repo host reads the repo -C or cd names" \
  || bad "the guard's pass-record hold --$k_bad"
echo "== Test 55: pr base-in (0.33.0) -- a phase branch takes its base in and a release-version clash with it settles itself (tests/base_in_test.py, scratch repos with a local bare origin: both at X becomes the next minor above X with the branch's entry on top and no other file rewritten, the base above, the branch already above, a real conflict elsewhere and one in the changelog's older entries aborted clean, uncommitted changes refused, two release folders with one touched, two to settle aborted clean (a second folder's conflict too), up to date; latin-1 and CRLF release files aborted clean with their bytes unchanged, mentions in Korean-named, spaced, latin-1 and CRLF files, a lock file's dependency at the package's version and a line equal to an added one all byte-unchanged, npm's package.json beside its lock file, an ambiguous folder's abort naming --release, an error mid-merge aborted; the branch's entry text byte-unchanged, its heading alone renamed; in tests/base_in_land_test.py, the base moving after the pass taken in at a solo repo's land as close.md says (merged, the push allowed after the pass and, before it, denied after a release clash and allowed after a clean merge, re-recorded, merging clean; up to date; a conflict aborted clean); pr check's release_clash= info line and no crash on non-UTF-8 files; 0.51.0's rule: the branch's bump level above the base, so a reserved gap closes and a patch stays a patch, a lowered version refused, a reservation over an unmoved base renumbered in one commit; and, in tests/base_in_cap_test.py, near the cap (0.55.0), a merge past the 49,152 B near line beside a changelog/ archive warns once that the landing moves the oldest releases and writes nothing under changelog/, one under it prints no warning) =="
python3 "$PLUGIN/tests/base_in_test.py" "$PLUGIN" && ok "pr base-in: tests/base_in_test.py (its lines above)" || bad "pr base-in: tests/base_in_test.py failed (its FAIL lines above)"
python3 "$PLUGIN/tests/base_in_cap_test.py" "$PLUGIN" && ok "pr base-in near the cap: tests/base_in_cap_test.py (its lines above)" || bad "pr base-in near the cap: tests/base_in_cap_test.py failed (its FAIL lines above)"
python3 "$PLUGIN/tests/base_in_land_test.py" "$PLUGIN" && ok "pr base-in at the land: tests/base_in_land_test.py (its lines above)" || bad "pr base-in at the land: tests/base_in_land_test.py failed (its FAIL lines above)"
echo "== Test 56: the pass record refuses only on R0 and R1 -- tests/record_rounds_test.py, scratch repos: out-of-model refused on lines the phase changed and held on pre-existing ones; a changed-line finding ruled fix by the phase's own REVIEW (made in place) holds and passes once the first commit after the read to change its lines is diff=words there, and is refused with no such commit, after a code one, or beside a words change elsewhere in its file; by any other slice that is no done fix slice or by none it is refused; what only R5-R7 and L2 refused passes (an out-of-model ruling with no model, a returning class ruled change: add with no run, an upheld ruling with no class, a late implementation slice with no full read); R0 holds across a clean merge of main (the phase's own diff, git patch-id --verbatim) and is refused after a phase commit, a whitespace-only one, a merge commit's own edit and a main change in the hunk's context; a findings file naming no head is placed at the record's head after such a hold; a head that is no hex sha never reaches git; and, in tests/repro_copy_test.py, the copy read-code and review-phase name for the reader's probes, run as written: each lands at topics/repro/<stem>/<file> unnested, a second read or a retry at one head replaces the read before it whole (no leftover probe, every kept run runs its own finding's probe, another stem untouched), no repro/ fails nothing, two readers keep their own, and a kept run exits its probe's code =="
python3 "$PLUGIN/tests/record_rounds_test.py" "$PLUGIN" && ok "the pass record on R0 and R1: tests/record_rounds_test.py (its lines above)" || bad "the pass record on R0 and R1: tests/record_rounds_test.py failed (its FAIL lines above)"
python3 "$PLUGIN/tests/repro_copy_test.py" "$PLUGIN" && ok "the probes' copy: tests/repro_copy_test.py (its lines above)" || bad "the probes' copy: tests/repro_copy_test.py failed (its FAIL lines above)"
echo "== Test 66: the landing (0.51.0) -- a solo repo's PR whose branch moved a detected release lands at the close's land step, numbered above current main (tests/land_test.py, scratch repos with a local bare origin and a stub gh answering from it: three closes back to back land 0.44.0, 0.45.0, 0.46.0 from one 0.43.0 main (a reserved 0.49.0 among them; main's tip read green each time), the entry text byte-unchanged, three Merge pull request commits on main's first parents, one heading per number, reads only; a taken number hand-pushed before the verify stops the close at land, never close=done, and its rerun (or a holder killed before its verify) stops again until main holds the number once; a stop after the branch push reruns to land, not reread; a lowered version's fix leads back to land; two worktrees landing at once serialize on the lock in the shared git dir, the waiter naming the holder (the slow patch marking that it came while the lock was held); two clones race and the second's push is refused (fetch first), it re-numbers and lands above; a dead lock holder taken over, a malformed lock waited on and kept; a protected main falls back to gh pr merge --match-head-commit; an unpassed stamped phase's PR refused by any of its URL's spellings (its host, owner, repo and number, case-folded, percent-escapes not decoded; gh's URL is the one read, its entry recorded as /files, http://, www. or #fragment held too; gh answering a URL with no key a stop; a number of 1 to 9 digits, leading zeros counted (a longer one names no PR)), executors denied pr land; a branch that did not move its version and a team repo unchanged; each landing's pending record (beside the lock, keyed on the PR number, naming gh's URL) written before its push to main, dropped when that push is refused because main moved, and gone once verified; and, in tests/land_lines_test.py, two warning lines, through pr land and the close: a pushed changelog above the 49,152 B near line gets one line naming its size, the tip and why no roll moved it (no archive, a gap), a 30 KB one none; a base whose .claude-plugin/plugin.json names the running plugin above this engine's version gets one line naming the update, once, and lands (equal, lower or another plugin's: none); and, in tests/land_ci_test.py, a fresh tip reads pending, never no CI: a PR tip gh reads no checks on stops the close at ci with the watch command while its branch's earlier tips (or the repo's pull_request runs) had runs, a conflicting one names pr base-in, never a wait, no run anywhere or 10 min past the latest of its committer date, updated_at as pr record read it and ready_at lands, one dated long ago but pushed now still waits; main's tip with a run of the set its earlier tip ran (push, workflow_run) queued, in progress, failed or not started (or its runs unreadable) stops pr land and the close before any push to main, naming the run and its command, main unchanged, while a green set with a workflow_dispatch deploy running, or one not started 10 min after the tip's commit (a land: line), lands) =="
python3 "$PLUGIN/tests/land_test.py" "$PLUGIN" && ok "the landing: tests/land_test.py (its lines above)" || bad "the landing: tests/land_test.py failed (its FAIL lines above)"
echo "== Test 66b: the landing, merged (0.51.0) -- in tests/land_merged_test.py, a merged PR re-checked only when an engine landing of it is left unverified, its pending record present, found by any of Test 66's spellings of its URL (an entry recorded as /files, http://, www. or #fragment too) and never by another repo's or owner's PR of the same number, every stop naming the record and its rm as the one exit (a stacked base since deleted and a release folder moved read done after the rm; a hand merge after a refused try reads done) (on the record's base: main holds the merge, each recorded number once, main's version held once with no heading of its own changelog file above it: a stray heading, identical or not, a heading above the version, a version raised with no heading, a second JSON file beside it, each stops until a follow-up makes main hold; a changelog/ archive never stops it; a version file main moved later gets the number check only (landed= naming the recorded merge when gh names none); a stale origin/HEAD changes nothing; a failed fetch stops; a stale pre-push record replaced, a malformed one a stop naming it; a retargeted PR's close and pr land agree), and with no record (merged by hand, an untouched package, a live or rewritten stacked base, two JSON or version files) land done and pr land merged= exit 0, and the hand routing of a pre-release, a two-entry branch and an edited older heading =="
python3 "$PLUGIN/tests/land_merged_test.py" "$PLUGIN" && ok "the landing, merged: tests/land_merged_test.py (its lines above)" || bad "the landing, merged: tests/land_merged_test.py failed (its FAIL lines above)"
echo "== Test 66c: the landing's roll (0.55.0) -- in tests/land_roll_test.py, a landed changelog above the 49,152 B near line beside a changelog/ archive numbered 01..N gets one commit on top of the merge moving its oldest releases byte for byte into the next NN.md (at most the 30,720 B soft cap left, every heading once, the reader's text unchanged, none on the PR branch), no archive or a gap lands as before, a non-release or twice-held heading stops it before any push, a link reference definition or a fenced ## line in the text to move rolls nothing (one note line, it lands), two branches from one main land back to back with no conflict, a refused push drops the merge and its roll; a landing killed before its verify with a roll on top of its merge read as the merge's (a duplicate above it stops) =="
python3 "$PLUGIN/tests/land_roll_test.py" "$PLUGIN" && ok "the landing's roll: tests/land_roll_test.py (its lines above)" || bad "the landing's roll: tests/land_roll_test.py failed (its FAIL lines above)"
echo "== Test 66d: the publish gate -- in tests/publish_gate_test.py, the publish workflow's gate shell run in a shallow fetch at fetch-depth 1 against scratch bare public repos via scripts/publish_plugin.py --gate: empty target, plain landing, landing + roll, multi-commit non-bump tip, landing + CI commit all publish; equal and superseded versions skip cleanly (publish=false, exit 0); non-plugin targets, RUN_SHA mismatches and credentials on --gate refuse; workflow_dispatch publishes =="
python3 "$PLUGIN/tests/publish_gate_test.py" "$PLUGIN" && ok "the publish gate: tests/publish_gate_test.py (its lines above)" || bad "the publish gate: tests/publish_gate_test.py failed (its FAIL lines above)"
echo "== Test 71: an executor's throwaway base checkout (P139) -- the executor class runs review-phase's documented base checkout in the session's repo: git worktree add --detach <temp path> [<commit>] (with or without -C, a mktemp or literal variable, a written-out temp path or one relative to -C, -q/--quiet/--checkout/--no-checkout) and git worktree remove [--force|-f] <temp path> pass, and a real add, rev-parse and remove leaves the worktree list and the branches as before with nothing to prune; still denied with today's reason: an add without --detach, with -b/-B/--orphan/-f/--force/--lock/-d/--, into a non-temp folder, into the session's directory, by an unreadable path (an unknown variable, a substitution, a relative path under --git-dir), a move, a remove of a non-temp or session path; worktree prune, list and git archive pass; the main session passes everything; a git call in a linked temp worktree of the session's repo is judged as that repo (its stash, branches and worktree list are the repo's), a mktemp fixture's stays fixture work =="
newtmp WBR; WBR=$(cd "$WBR" && pwd -P); newtmp WBS; WBS=$(cd "$WBS" && pwd -P)
w_bad=""
{ git -C "$WBR" init -q && git -C "$WBR" commit -q --allow-empty -m "chore: base" && git -C "$WBR" commit -q --allow-empty -m "feat: head"; } >/dev/null 2>&1 || w_bad="$w_bad [setup]"
WSHA=$(git -C "$WBR" rev-parse HEAD~1)
# the decisions: decide_agent for the executor class, the session (and the cwd) being the repo $WBR, $WBS a temp folder outside it
w_out=$(python3 - "$PLUGIN/hooks" "$WBR" "$WBS" "$WSHA" <<'PY'
import sys
hooks, r, s, sha = sys.argv[1:]
sys.path.insert(0, hooks)
from guard import decide_agent
reason = ("sikstack guard: {} never runs git worktree: commits, pushes, merges, branches, worktrees and stashes are the "
          "orchestrator's -- leave the tree as it is and say what is ready in your verdict")
allow = [f'T=$(mktemp -d) && git worktree add --detach "$T/base" {sha}', f'T=$(mktemp -d); git -C {r} worktree add --detach "$T/base" {sha}',
         f'T="$(mktemp -d)" && git -C "{r}" worktree add -q --detach "$T/base" {sha}', f'git worktree add --detach {s}/base {sha}',
         f'git -C {r} worktree add --detach {s}/base', f'git worktree add --quiet --no-checkout --detach {s}/base {sha}',
         f'git worktree add --checkout {s}/base --detach', f'B={s}/base; git worktree add --detach "$B" {sha}', f'cd {s} && git -C {r} worktree add --detach ../{s.rsplit("/", 1)[1]}/base {sha}',
         f'git -C {r} worktree remove --force {s}/base', f'git worktree remove {s}/base', f'git worktree remove -f {s}/base',
         'git worktree prune', 'git worktree prune -n -v', 'git worktree list', 'git archive --format=tar HEAD', f'git -C {r} archive -o {s}/a.tar HEAD']
deny = [f'git worktree add {s}/wt HEAD', f'git -C {r} worktree add {s}/wt {sha}', f'git worktree add --detach -b x {s}/wt', f'git worktree add --detach -B x {s}/wt',
        f'git worktree add --detach --orphan {s}/wt', f'git worktree add --detach -f {s}/wt', f'git worktree add --detach --force {s}/wt',
        f'git worktree add --detach --lock {s}/wt', f'git worktree add --detach --lock --reason r {s}/wt', f'git worktree add -d {s}/wt',
        f'git worktree add --detach -- {s}/wt', f'git worktree add --detach --track {s}/wt origin/x', f'git worktree add --detach /opt/sikstack-wt HEAD',
        f'git worktree add --detach {r}/wt HEAD', f'git worktree add --detach wt HEAD', f'cd {s} && git -C {r} worktree add --detach base {sha}', 'git worktree add --detach "$NOPE_UNSET_WB/base" HEAD', f'git -C {r} worktree add --detach $(mktemp -d)/base HEAD',
        f'cd {s} && git --git-dir={r}/.git worktree add --detach base', f'T=/opt/x; git worktree add --detach "$T/base"',
        f'git worktree move {s}/a {s}/b', 'git worktree remove /opt/sikstack-wt', f'git worktree remove --force {r}/wt',
        f'git worktree remove --force {s}/a {s}/b', 'git worktree remove --force', f'git worktree add --detach {s}/a {s}/b HEAD']
bad = []
for who in ("slice-executor", "code-reader", "design-drafter", "design-critic"):
    bad += [f"[pass? {who}: {c} -> {v}]" for c in allow for v in [decide_agent(who, c, r, r)] if v is not None]
    bad += [f"[deny? {who}: {c} -> {v}]" for c in deny for v in [decide_agent(who, c, r, r)] if v != ("deny", reason.format(who))]
print(" ".join(bad))
PY
) || w_bad="$w_bad [decisions crashed]"
w_bad="$w_bad${w_out:+ $w_out}"
# the hook as Claude Code runs it: sikstack:slice-executor denied the add without --detach, passed the throwaway one;
# no agent_type (the main session) passes either
wg() { python3 -c 'import json,sys; h={"hook_event_name":"PreToolUse","tool_name":"Bash","cwd":sys.argv[1],"tool_input":{"command":sys.argv[2]}}
if sys.argv[3]: h["agent_type"]=sys.argv[3]
print(json.dumps(h))' "$WBR" "$1" "$2" | CLAUDE_PROJECT_DIR="$WBR" python3 "$PLUGIN/hooks/guard.py" \
  | python3 -c 'import json,sys; t=sys.stdin.read(); print(json.loads(t)["hookSpecificOutput"]["permissionDecision"] if t.strip() else "pass")'; }
for c in "git worktree add --detach $WBS/base $WSHA" "git -C $WBR worktree remove --force $WBS/base"; do
  [ "$(wg "$c" sikstack:slice-executor)" = pass ] || w_bad="$w_bad [hook pass? $c]"
done
for c in "git worktree add $WBS/wt HEAD" "git worktree add --detach -b x $WBS/wt"; do
  [ "$(wg "$c" sikstack:slice-executor)" = deny ] || w_bad="$w_bad [hook deny? $c]"
  [ "$(wg "$c" "")" = pass ] || w_bad="$w_bad [main session? $c]"
done
# a real add, a read of its head and a remove leave the repo's worktrees and branches as they were, nothing to prune
w_before="$(git -C "$WBR" worktree list --porcelain)|$(git -C "$WBR" branch --list)"
git -C "$WBR" worktree add --detach "$WBS/base" "$WSHA" >/dev/null 2>&1 || w_bad="$w_bad [real add]"
[ "$(git -C "$WBS/base" rev-parse HEAD 2>/dev/null)" = "$WSHA" ] || w_bad="$w_bad [base head]"
git -C "$WBR" worktree remove --force "$WBS/base" >/dev/null 2>&1 || w_bad="$w_bad [real remove]"
[ "$(git -C "$WBR" worktree list --porcelain)|$(git -C "$WBR" branch --list)" = "$w_before" ] || w_bad="$w_bad [list or branches changed]"
[ -z "$(git -C "$WBR" worktree prune -n -v 2>&1)" ] && [ ! -e "$WBS/base" ] || w_bad="$w_bad [left something to prune]"
# (C01) a git call located in a linked worktree in a temp folder is judged as the repository it shares stash, branches and
# worktree list with: the session's (an operator stash entry, a phase worktree op on op-branch); a mktemp fixture repo and
# its linked worktree stay fixture work; a planted .git file or commondir naming the repo, or a gitdir: file that cannot
# be resolved, counts as a repository; the pop idiom in the base checkout, each step run only when the guard passes it,
# leaves the operator's stash entry
newtmp WCR; WCR=$(cd "$WCR" && pwd -P); newtmp WCS; WCS=$(cd "$WCS" && pwd -P)
w_out=$(python3 - "$PLUGIN/hooks" "$WCR" "$WCS" <<'PY' 2>&1
import os, subprocess, sys
hooks, r, s = sys.argv[1:]
sys.path.insert(0, hooks)
from guard import decide_agent
git = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True)
ident = ("-c", "user.email=t@example.invalid", "-c", "user.name=t")
git("-C", r, "init", "-q", "-b", "main"); open(f"{r}/g", "w").write("g\n"); git("-C", r, "add", "g")
git("-C", r, *ident, "commit", "-qm", "base"); git("-C", r, *ident, "commit", "-q", "--allow-empty", "-m", "head")
sha = git("-C", r, "rev-parse", "HEAD~1").stdout.strip()
open(f"{r}/g", "w").write("operator wip\n"); git("-C", r, *ident, "stash", "-q")
git("-C", r, "worktree", "add", "-q", f"{r}/.claude/worktrees/op", "-b", "op-branch")
b, lg, f, fw, op = f"{s}/base", f"{r}/.git/worktrees/base", f"{s}/fix", f"{s}/fixwt", f"{r}/.claude/worktrees/op"
git("init", "-q", "-b", "main", f); git("-C", f, *ident, "commit", "-q", "--allow-empty", "-m", "x")
git("-C", f, "branch", "y"); git("-C", f, "branch", "z"); git("-C", f, "worktree", "add", "-q", "--detach", fw)
for name, text in (("forged", f"gitdir: {r}/.git\n"), ("broken", "gitdir: /nonexistent-sikstack/x\n"), ("plain", "not a gitfile\n")):
    os.makedirs(f"{s}/{name}"); open(f"{s}/{name}/.git", "w").write(text)
os.makedirs(f"{s}/cd/.git/objects"); open(f"{s}/cd/.git/HEAD", "w").write("ref: refs/heads/main\n"); open(f"{s}/cd/.git/commondir", "w").write(f"{r}/.git\n")
d = lambda c: decide_agent("slice-executor", c, r, r)
bad, before = [], git("-C", r, "stash", "list").stdout
add = f"git -C {r} worktree add --detach {b} {sha}"
bad += [f"[pass? {add}]"] if d(add) is not None else []
git("-C", r, "worktree", "add", "-q", "--detach", b, sha)
four = lambda pre: [f"git {pre} stash clear", f"git {pre} branch -D -f op-branch", f"git {pre} worktree remove --force {op}",
                    f"cd {b} && git {pre} stash && python3 -c 'print(1)' && git {pre} stash pop"]
deny = four(f"-C {b}") + four(f"--git-dir={lg}") + four(f"--git-dir {b}/.git") + [c.replace("git ", f"GIT_DIR={lg} git ") for c in four("")] + [
    f"cd {b} && git stash clear", f"export GIT_DIR={b}/.git; git stash clear", f"git -C {b}/sub stash clear",
    f"git -C {r} worktree add --detach {s}/b2 {sha} && git -C {s}/b2 stash clear", "T=$(mktemp -d) && git worktree add --detach $T/b && cd $T/b && git stash",
    f"git -C {r} --work-tree={s}/wt commit -qm x", f"cd {f} && GIT_COMMON_DIR={r}/.git git stash clear", f"git -C {s}/forged stash clear",
    f"git -C {s}/broken stash clear", f"git -C {s}/cd stash clear", f"git --git-dir={s}/forged/.git branch -D -f op-branch"]
allow = [f"git -C {b} rev-parse HEAD", f"git -C {b} log -1", f"git -C {b} diff", f"git -C {b} status", f"cd {b} && python3 -c 'print(1)'",
         f"cd {b} && git stash list", f"git -C {b} worktree remove --force {b}", f"git -C {r} worktree remove --force {b}",
         f"git -C {f} commit -q --allow-empty -m x", f"git -C {f} stash", f"git -C {f} branch -D y", f"git -C {f} worktree add --detach {s}/fixwt2",
         f"git -C {fw} commit -q --allow-empty -m x", f"cd {fw} && git stash && git stash pop", f"git -C {fw} branch -D -f z",
         f"git -C {f} worktree remove --force {fw}", f"git -C {f} worktree add {s}/n -b n && git -C {s}/n commit -q --allow-empty -m n",
         f"git -C {s}/plain stash"]
reason = ("sikstack guard: slice-executor never runs git {}: commits, pushes, merges, branches, worktrees and stashes are the "
          "orchestrator's -- leave the tree as it is and say what is ready in your verdict")
bad += [f"[deny? {c} -> {v}]" for c in deny for v in [d(c)] if v is None or v[0] != "deny" or v[1] not in (reason.format("stash"), reason.format("branch"), reason.format("worktree"), reason.format("commit"))]
bad += [f"[pass? {c} -> {v}]" for c in allow for v in [d(c)] if v is not None]
for c in (f"cd {b} && git stash", f"cd {b} && git stash pop"):  # the stash proof, run for real
    if d(c) is None:
        subprocess.run(c, shell=True, capture_output=True)
git("-C", r, "worktree", "remove", "--force", b)
after = git("-C", r, "stash", "list").stdout
bad += [] if before and after == before else [f"[stash changed: {before!r} -> {after!r}]"]
print(" ".join(bad).replace(s, "<tmp>").replace(r, "<repo>"))
PY
) || w_bad="$w_bad [C01 crashed: $w_out]"
w_bad="$w_bad${w_out:+ $w_out}"
[ -z "$w_bad" ] && ok "an executor's throwaway base checkout: git worktree add --detach <temp path> [<commit>] (-C, a mktemp or literal variable, a written-out path, -q/--checkout/--no-checkout) and git worktree remove [--force|-f] <temp path> pass for the executor class; an add without --detach or with -b/-B/--orphan/-f/--force/--lock/-d/--/--track, into a non-temp or session folder or by an unreadable path, a move and a remove of a non-temp or session path keep today's denial and reason; prune, list and archive pass; the main session passes; a real add/rev-parse/remove leaves the worktree list and branches as before, nothing to prune; a call in a linked temp worktree of the session's repo (-C, cd, --git-dir/GIT_DIR at its gitfile or git dir, a worktree the same call adds, a planted gitdir: file or commondir, GIT_COMMON_DIR, --work-tree alone) is judged as that repo (stash, branch -D, worktree remove of the operator's worktree denied; reads, a test run and its own remove pass; the pop idiom leaves the operator's stash), a mktemp fixture and its linked worktree stay fixture work" \
  || bad "an executor's throwaway base checkout --$w_bad"
echo "== Test 66e: the landing's warning lines -- Test 66's tests/land_lines_test.py, run as its own unit (its cases are in Test 66's header) =="
python3 "$PLUGIN/tests/land_lines_test.py" "$PLUGIN" && ok "the landing's warning lines: tests/land_lines_test.py (its lines above)" || bad "the landing's warning lines: tests/land_lines_test.py failed (its FAIL lines above)"
echo "== Test 66f: the landing's CI reads -- Test 66's tests/land_ci_test.py, run as its own unit (its cases are in Test 66's header) =="
python3 "$PLUGIN/tests/land_ci_test.py" "$PLUGIN" && ok "the landing's CI reads: tests/land_ci_test.py (its lines above)" || bad "the landing's CI reads: tests/land_ci_test.py failed (its FAIL lines above)"
