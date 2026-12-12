# tests/smoke/34-guard-hold-base-in.sh: the guard's pass-record hold, pr base-in, the review's rounds, the landing. Tests 54 55 56 66.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 54: the guard holds an unread or unpassed PR (P125) -- in every session, a stamped, unpassed phase's recorded PR branch is not pushed (git push in every form: -u, HEAD:<b>, a bare push, -C, cd, --all, --mirror, a glob that matches it, -o -h) or opened (gh pr create, --head or the current branch, from /tmp too) until a read (kind read) or review record holds R0 and R1 at its tip, and while it is held every gh pr ready and merge in its workspace waits, whatever it names, but for the exact line close prints, as the whole command, for a passed or unstamped phase's own recorded PR URL; a delete, a dry run, another branch, a glob that misses it, --undo / --disable-auto (bare or =true), a phase with no product file, a legacy phase, a corrupt phase.json, no workspace and a missing validator pass; a multi-repo host reads the repo -C names =="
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
  'git push --all origin' 'echo ok; git push origin feat/h' 'gh pr create --draft --head feat/h' 'gh pr create --draft --title t --body b' 'gh pr create -H acme:feat/h'
  'git push origin @' 'git push origin "refs/heads/*:refs/heads/*"' 'git push -oci.skip origin' 'git push --mirror origin' 'git push origin "refs/heads/feat/*"'
  'git push -o -h origin feat/h' 'cd /tmp && gh pr create -R acme/toy --head feat/h')
KPASS=('git push origin main' 'git push origin --delete feat/h' 'git push origin :feat/h' 'git push --dry-run origin feat/h' 'git push -n origin feat/h'
  'git push origin feat/other' 'git push -h' 'gh pr create --draft --head feat/other' 'gh pr view' 'gh pr list' 'git status'
  'git push origin "refs/heads/release/*:refs/heads/release/*"' 'git push origin "refs/tags/*:refs/tags/*"')
for c in "${KDENY[@]}"; do [ "$(gkd "$GHH" "$c")" = deny ] || k_bad="$k_bad [deny unread? $c]"; done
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
printf '%s\n' "$k_rd" | grep -q "^deny sikstack guard: gh pr ready waits while a phase's review has not passed: P1's https://github.com/acme/toy/pull/7 (feat/h) stays a draft .*whatever PR it names -- run the review, then close P1 flips it Ready" \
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
for c in "${KRDY[@]}" "${KDENY[@]}"; do [ "$(gkd "$GHH" "$c")" = pass ] || k_bad="$k_bad [pass after the pass? $c]"; done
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
[ -z "$k_bad" ] && ok "the guard holds a stamped, unpassed phase's recorded PR branch in the main session: every push form (-u, HEAD:<b>, bare, --all, --mirror, a matching glob, -o -h, -C, cd) and gh pr create (--head or current, from /tmp too) are denied until a read or review record holds R0 and R1 at the tip (no record, an unruled finding, an older head each named, one line, read-code and the operator's ! named), and every gh pr ready / merge in the workspace, whatever its selector, -R or cwd, until the pass (the held PR, close and the exact close line named), but for a whole command that is exactly the close line of a passed or unstamped phase beside it (a quoted value, a redirect, pipe, list, cd, -R or -- waits); a delete, a dry run, another branch, a glob that misses it, --undo / --disable-auto (bare or =true), help, no product file, a corrupt or legacy phase.json, no workspace and a missing validator pass; a multi-repo host reads the repo -C or cd names" \
  || bad "the guard's pass-record hold --$k_bad"
echo "== Test 55: pr base-in (0.33.0) -- a phase branch takes its base in and a release-version clash with it settles itself (tests/base_in_test.py, scratch repos with a local bare origin: both at X becomes the next minor above X with the branch's entry on top and no other file rewritten, the base above, the branch already above, a real conflict elsewhere and one in the changelog's older entries aborted clean, uncommitted changes refused, two release folders with one touched, two to settle aborted clean (a second folder's conflict too), up to date; latin-1 and CRLF release files aborted clean with their bytes unchanged, mentions in Korean-named, spaced, latin-1 and CRLF files, a lock file's dependency at the package's version and a line equal to an added one all byte-unchanged, npm's package.json beside its lock file, an ambiguous folder's abort naming --release, an error mid-merge aborted; the branch's entry text byte-unchanged, its heading alone renamed; the base moving after the pass taken in at a solo repo's land as close.md says (merged, the push denied before the pass and allowed after, re-recorded, merging clean; up to date; a conflict aborted clean); pr check's release_clash= info line and no crash on non-UTF-8 files; 0.51.0's rule: the branch's bump level above the base, so a reserved gap closes and a patch stays a patch, a lowered version refused, a reservation over an unmoved base renumbered in one commit) =="
python3 "$PLUGIN/tests/base_in_test.py" "$PLUGIN" && ok "pr base-in: tests/base_in_test.py (its lines above)" || bad "pr base-in: tests/base_in_test.py failed (its FAIL lines above)"
echo "== Test 56: the review's rounds converge (0.38.0) -- the pass record's R5-R7 (tests/record_rounds_test.py, scratch repos: an out-of-model ruling passes only on a done plan's Threat model line naming no visitor whose surface holds the finding's path, no visitor line covering it; a class back in the lines added since its repo's previous read (reads placed by their heads, class names compared case and spacing aside) ruled fix needs change: shrink; an implementation slice created after the review started needs a read marked full (the mark trusted); a phase stamped before 0.38.0 unchanged) =="
python3 "$PLUGIN/tests/record_rounds_test.py" "$PLUGIN" && ok "review rounds converge: tests/record_rounds_test.py (its lines above)" || bad "review rounds converge: tests/record_rounds_test.py failed (its FAIL lines above)"
echo "== Test 66: the landing (0.51.0) -- a solo repo's PR whose branch moved a detected release lands at the close's land step, numbered above current main (tests/land_test.py, scratch repos with a local bare origin and a stub gh answering from it: three closes back to back land 0.44.0, 0.45.0, 0.46.0 from one 0.43.0 main (a reserved 0.49.0 among them), the entry text byte-unchanged, three Merge pull request commits on main's first parents, one heading per number, reads only; a taken number hand-pushed before the verify stops the close at land, never close=done, and its rerun (or a holder killed before its verify) stops again until main holds the number once; a stop after the branch push reruns to land, not reread; a lowered version's fix leads back to land; two worktrees landing at once serialize on the lock in the shared git dir, the waiter naming the holder; two clones race and the second's push is refused (fetch first), it re-numbers and lands above; a dead lock holder taken over, a malformed lock waited on and kept; a protected main falls back to gh pr merge --match-head-commit; an unpassed stamped phase's PR refused by any of its URL's spellings (its host, owner, repo and number, case-folded, percent-escapes not decoded; gh's URL is the one read, its entry recorded as /files, http://, www. or #fragment held too; gh answering a URL with no key a stop; a number of 1 to 9 digits, leading zeros counted (a longer one names no PR)), executors denied pr land; a branch that did not move its version and a team repo unchanged; each landing's pending record (beside the lock, keyed on the PR number, naming gh's URL) written before its push to main, dropped when that push is refused because main moved, and gone once verified; and, in tests/land_merged_test.py, a merged PR re-checked only when an engine landing of it is left unverified, its pending record present, found by any of those spellings of its URL (an entry recorded as /files, http://, www. or #fragment too) and never by another repo's or owner's PR of the same number, every stop naming the record and its rm as the one exit (a stacked base since deleted and a release folder moved read done after the rm; a hand merge after a refused try reads done) (on the record's base: main holds the merge, each recorded number once, main's version held once with no heading of its own changelog file above it: a stray heading, identical or not, a heading above the version, a version raised with no heading, a second JSON file beside it, each stops until a follow-up makes main hold; a changelog/ archive never stops it; a version file main moved later gets the number check only (landed= naming the recorded merge when gh names none); a stale origin/HEAD changes nothing; a failed fetch stops; a stale pre-push record replaced, a malformed one a stop naming it; a retargeted PR's close and pr land agree), and with no record (merged by hand, an untouched package, a live or rewritten stacked base, two JSON or version files) land done and pr land merged= exit 0, and the hand routing of a pre-release, a two-entry branch and an edited older heading) =="
python3 "$PLUGIN/tests/land_test.py" "$PLUGIN" && ok "the landing: tests/land_test.py (its lines above)" || bad "the landing: tests/land_test.py failed (its FAIL lines above)"
python3 "$PLUGIN/tests/land_merged_test.py" "$PLUGIN" && ok "the landing, merged: tests/land_merged_test.py (its lines above)" || bad "the landing, merged: tests/land_merged_test.py failed (its FAIL lines above)"
