# tests/smoke/10-pr-lifecycle.sh: the PR lifecycle. Test 20.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 20: P52 PR lifecycle after the draft -- pr sync (all or nothing, ready_at once), pr team (solo/team/unknown, --record), pr_open= on every next path and the card, the archive hold (merged releases it, --force bypasses, rotate still proposes the docs), pr_stack= (moved/merged by ancestry or record, active or archived/gone) and the base re-record, phase reopen (nested worktree on the PR branch, its refusals, -reopen2), review refusing a change request on a done phase with an open PR, and a multi-repo host's --repo; zero GitHub writes =="
# Every remote is a local bare repo and gh is a stub on PATH that answers canned files, logs every call and refuses any write.
lc_t0=$(date +%s)
# stk <repo> <branch>: the temporary worktree the pr_stack= steps add for a branch checked out nowhere (P144: never a switch)
stk() { python3 -c 'import hashlib, os, re, sys, tempfile; p, b = sys.argv[1:]; k = hashlib.sha1(("%s\0%s" % (os.path.realpath(p), b)).encode()).hexdigest()[:8]; print(os.path.join(tempfile.gettempdir(), "sikstack-stack-%s-%s" % (re.sub(r"[^A-Za-z0-9._-]+", "-", b)[:40], k)))' "$1" "$2"; }
newtmp QW; QW=$(cd "$QW" && pwd -P); QG="$QW/gh"; mkdir -p "$QG"   # the engine prints resolved paths (macOS: /private/var)
cat > "$QG/gh" <<'STUB'
#!/bin/sh
# A stub gh: canned answers from its own folder, every call logged, every write refused. Nothing reaches GitHub.
D=$(cd "$(dirname "$0")" && pwd); printf '%s\n' "$*" >> "$D/gh.log"
[ -f "$D/fail" ] && { cat "$D/fail" >&2; exit 1; }
case "$1 $2" in
  "pr view") n=$(basename "$3"); [ -f "$D/pr-$n.json" ] || { echo "GraphQL: Could not resolve to a PullRequest with the number of $n." >&2; exit 1; }; cat "$D/pr-$n.json";;
  "pr checks") cat "$D/checks.txt" 2>/dev/null; exit "$(cat "$D/checks.rc" 2>/dev/null || echo 0)";;
  api\ *) for a in "$@"; do case "$a" in -X|--method|-f|-F|--field|--raw-field) echo "stub: a write refused" >&2; exit 9;; esac; done
    [ -f "$D/collab-403" ] && { echo "gh: Must have push access to view repository collaborators. (HTTP 403)" >&2; exit 1; }; cat "$D/collab.txt" 2>/dev/null;;
  *) echo "stub: refused $*" >&2; exit 9;;
esac
STUB
chmod +x "$QG/gh"
qpr() { printf '{"state":"%s","isDraft":%s,"mergedAt":%s,"baseRefName":"%s","headRefOid":"0123456789abcdef0123456789abcdef01234567","reviewDecision":%s}\n' "$2" "$3" "$4" "${5:-main}" "${6:-null}" > "$QG/pr-$1.json"; }
# --- the nested host: a toy product with a local bare origin, its install committed ---
git init -q --bare "$QW/origin.git"; QH="$QW/host"; mkdir -p "$QH"
qw() { ( cd "$QH" && PATH="$QG:$PATH" python3 "$ENG" "$@" ); }
qg() { git -C "$QH" "$@"; }; qn() { git -C "$QH/.sikstack" "$@"; }
qsig() { { qn rev-parse HEAD; qn status --porcelain; cat "$QH/.sikstack/works/events.jsonl"; } | sha_stdin; }
{ qg init -q . && qg symbolic-ref HEAD refs/heads/main && qg config user.email smoke@example.invalid && qg config user.name smoke \
  && echo a > "$QH/app.txt" && qg add app.txt && qg commit -qm "chore: init" && qg remote add origin "$QW/origin.git" && qg push -q origin main \
  && qg remote set-head origin main && mkhost "$QH" && qn config user.email smoke@example.invalid && qn config user.name smoke \
  && qw repo convention --confirm --text "type(scope): summary" --trailers forbidden && qn add -A && qn commit -qm "chore: install"; } > "$QW/setup.txt" 2>&1 \
  || bad "lifecycle probe: the nested host failed to set up -- $(tail -3 "$QW/setup.txt")"
# a waived-gate phase cut to its review: qnew <P>; driven to done: qpass <P>
qnew() { qw phase new --phase "$1" --name "$1 toy" --objective toy && qw gate "$1" waive --note toy && qw slice status "$1.DECOMP" done; }
qpass() { { qw slice status "$1.REVIEW" in_progress && : > "$QH/.sikstack/works/phases/active/$1/slices/$1.REVIEW/result.md" && qw review "$1" --verdict pass \
  && qn add -A && qn commit -qm "chore: $1 done"; } > "$QW/pass-$1.txt" 2>&1 || bad "lifecycle probe: $1 did not pass -- $(tail -3 "$QW/pass-$1.txt")"; }
# P1: a required-gate phase done with its draft recorded the P51 way (a URL, no lifecycle state).
{ qw phase new --phase P1 --name "Toy" --objective toy && qw gate P1 require && qw slice status P1.DECOMP done \
  && qw pr branch P1 --name feat/one && echo one >> "$QH/app.txt" && qg commit -qam "feat: one" && qg push -q -u origin feat/one \
  && mkrec "$QH" P1 && qw pr record P1 --url https://github.com/acme/toy/pull/1 && qw slice status P1.REVIEW in_progress \
  && : > "$QH/.sikstack/works/phases/active/P1/slices/P1.REVIEW/result.md" && qw gate P1 open --walkthrough probe && qw gate P1 clear --words accept \
  && qw review P1 --verdict pass && qn add -A && qn commit -qm "chore: P1 done"; } > "$QW/p1.txt" 2>&1 || bad "lifecycle probe: P1 failed -- $(tail -3 "$QW/p1.txt")"
P1J="$QH/.sikstack/works/phases/active/P1/phase.json"; QEV="$QH/.sikstack/works/events.jsonl"
# (1) a P51-era entry validates and reads unsynced: the close is due; no active phase, so the line is on the no-phase path and the card.
q_val=$(qw check --no-rebuild 2>&1); q_vrc=$?; q_nx=$(qw next 2>&1); q_card=$(qw next --card 2>&1)
if [ "$q_vrc" -eq 0 ] && printf '%s\n' "$q_nx" | grep -qx 'pr_open=P1 host:feat/one state=unsynced url=https://github.com/acme/toy/pull/1 -- the close is due (close P1)' \
    && printf '%s\n' "$q_nx" | grep -q '^no active slice' && printf '%s\n' "$q_card" | grep -qx 'pr_open: P1 host:feat/one state=unsynced (close due)'; then
  ok "a P51-era pr entry (a URL, no lifecycle state) validates and reads state=unsynced: next's no-active-phase path and the resume card print pr_open= with the close due"
else bad "P51-era entry / pr_open= on the no-phase path wrong (validate rc=$q_vrc) -- $q_val / $q_nx / $q_card"; fi
# (2) pr sync: gh unauthenticated and an unknown PR each exit 1 writing nothing; a draft, then ready (ready_at stamped), then a
# second ready sync keeps ready_at.
s0=$(cat "$P1J" "$QEV" | sha_stdin)
echo "gh: To get started with GitHub CLI, please run:  gh auth login" > "$QG/fail"; q_a=$(qw pr sync P1 2>&1); q_arc=$?; rm -f "$QG/fail"
q_u=$(qw pr sync P1 2>&1); q_urc=$?; s1=$(cat "$P1J" "$QEV" | sha_stdin)
qpr 1 OPEN true null; q_d=$(qw pr sync P1 2>&1); q_dst=$(phase_field "$QH" P1 pr.branches.0.state); q_dra=$(phase_field "$QH" P1 pr.branches.0.ready_at)
qpr 1 OPEN false null main '"REVIEW_REQUIRED"'; q_r=$(qw pr sync P1 2>&1); q_rst=$(phase_field "$QH" P1 pr.branches.0.state); q_rra=$(phase_field "$QH" P1 pr.branches.0.ready_at)
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d["pr"]["branches"][0]["ready_at"]="2026-01-01T00:00:00Z"; json.dump(d,open(sys.argv[1],"w"),indent=2)' "$P1J"
qw pr sync P1 >/dev/null 2>&1; q_rra2=$(phase_field "$QH" P1 pr.branches.0.ready_at)
if [ "$q_arc" -eq 1 ] && printf '%s\n' "$q_a" | grep -q 'gh is not authenticated .*nothing was written$' && [ "$q_urc" -eq 1 ] && printf '%s\n' "$q_u" | grep -q 'Could not resolve.*nothing was written$' && [ "$s0" = "$s1" ] \
    && printf '%s\n' "$q_d" | grep -qx 'pr_sync=host:feat/one state=draft base=main head=0123456 review=none merged_at=none' && [ "$q_dst" = '"draft"' ] && [ "$q_dra" = null ] \
    && printf '%s\n' "$q_r" | grep -qx 'pr_sync=host:feat/one state=ready base=main head=0123456 review=REVIEW_REQUIRED merged_at=none' && [ "$q_rst" = '"ready"' ] && [ "$q_rra" != null ] \
    && [ "$q_rra2" = '"2026-01-01T00:00:00Z"' ]; then
  ok "pr sync: gh unauthenticated and an unknown PR exit 1 naming the cause and write nothing (phase.json and events.jsonl unchanged); a draft records state=draft with no ready_at, Ready stamps ready_at, and a later sync never re-stamps it"
else bad "pr sync lifecycle wrong (rc $q_arc/$q_urc, unchanged=$([ "$s0" = "$s1" ] && echo y)) -- $q_a / $q_u / $q_d / $q_r / ready_at $q_dra $q_rra $q_rra2"; fi
# (3) pr team, bare: solo (one collaborator), team (two, a bot dropped), solo again on a 403 (authors only); --record needs
# --evidence, records, then a re-record replaces; validate refuses a malformed ownership record.
qg remote set-url origin https://github.com/acme/toy.git
printf 'maintainer\n' > "$QG/collab.txt"; q_t1=$(qw pr team 2>&1)
printf 'maintainer\nalice\nrenovate[bot]\n' > "$QG/collab.txt"; q_t2=$(qw pr team 2>&1)
: > "$QG/collab-403"; q_t3=$(qw pr team 2>&1); rm -f "$QG/collab-403"; qg remote set-url origin "$QW/origin.git"
qw pr team --record solo > "$QW/t-noev.txt" 2>&1; q_t4=$?
q_t5=$(qw pr team --record solo --evidence "one login" 2>&1); q_t6=$(qw pr team --record team --evidence "two logins" 2>&1)
QMK="$QH/.sikstack/.agentic-nested.json"; q_own=$(python3 -c 'import json,sys; o=json.load(open(sys.argv[1]))["pr_rules"]["ownership"]; print(len(o), o[0]["mode"], o[0]["repo"])' "$QMK")
cp "$QMK" "$QW/marker.bak"; python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d["pr_rules"]["ownership"][0]["mode"]="duo"; json.dump(d,open(sys.argv[1],"w"),indent=2)' "$QMK"
qw check --no-rebuild > "$QW/val-own.txt" 2>&1; q_t7=$?; cp "$QW/marker.bak" "$QMK"
if printf '%s\n' "$q_t1" | grep -qx 'pr_team=host recorded=none detected=solo evidence="collaborators: 1 (maintainer); authors: 1"' \
    && printf '%s\n' "$q_t2" | grep -qx 'pr_team=host recorded=none detected=team evidence="collaborators: 2 (alice, maintainer); authors: 1"' \
    && printf '%s\n' "$q_t3" | grep -qx 'pr_team=host recorded=none detected=solo evidence="collaborators: unavailable; authors: 1"' \
    && [ "$q_t4" -eq 1 ] && grep -q 'needs --evidence.*nothing was written' "$QW/t-noev.txt" && printf '%s\n' "$q_t5" | grep -q '^pr team: recorded -- host is solo' \
    && printf '%s\n' "$q_t6" | grep -q '^pr team: replaced -- host is team' && [ "$q_own" = "1 team None" ] && [ "$q_t7" -ne 0 ] && grep -q 'duo' "$QW/val-own.txt" && qw check --no-rebuild >/dev/null 2>&1; then
  ok "pr team: detects solo (one collaborator), team (two, a [bot] dropped) and solo from authors when collaborators answer 403; --record without --evidence writes nothing, records solo, then team replaces it (one ownership entry); validate refuses mode duo and passes restored"
else bad "pr team wrong (noev rc $q_t4, validate rc $q_t7, ownership '$q_own') -- $q_t1 / $q_t2 / $q_t3 / $q_t5 / $q_t6 / $(cat "$QW/val-own.txt" | tail -3)"; fi
# (4) the archive hold is advice now: P2 holds two PRs (a split); a sync whose second read fails writes nothing; once both read
# merged phase archive archives it with no advice. P3's closed PR keeps phase rotate's sweep off it; phase archive P3 archives it
# with one advice: line.
{ qnew P2 && qg switch -q main && qw pr branch P2 --name feat/two && echo two > "$QH/two.txt" && qg add two.txt && qg commit -qm "feat: two" && qg push -q -u origin feat/two \
  && qw pr branch P2 --name feat/three --base feat/two && echo three > "$QH/three.txt" && qg add three.txt && qg commit -qm "feat: three" && qg push -q -u origin feat/three \
  && mkrec "$QH" P2 && qw pr record P2 --branch feat/two --url https://github.com/acme/toy/pull/2 && qw pr record P2 --branch feat/three --url https://github.com/acme/toy/pull/3; } > "$QW/p2.txt" 2>&1 \
  || bad "lifecycle probe: P2 failed -- $(tail -3 "$QW/p2.txt")"
qpass P2; P2J="$QH/.sikstack/works/phases/active/P2/phase.json"
qpr 2 MERGED false '"2026-11-05T08:00:00Z"'; s0=$(cat "$P2J" "$QEV" | sha_stdin); q_h1=$(qw pr sync P2 2>&1); q_h1rc=$?; s1=$(cat "$P2J" "$QEV" | sha_stdin)
qpr 3 MERGED false '"2026-11-05T09:00:00Z"' feat/two
# (4m, 0.40.0) the merge commit: gh's mergeCommit.oid is recorded as merge_sha on the merged entry that has one; a merged
# answer without it and P1's open PR (synced above) keep no merge_sha key; check accepts the key and refuses a malformed one.
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d["mergeCommit"]={"oid":"89abcdef0123456789abcdef0123456789abcdef"}; json.dump(d,open(sys.argv[1],"w"))' "$QG/pr-3.json"
qw pr sync P2 >/dev/null 2>&1; q_ms="$(phase_field "$QH" P2 pr.branches.1.merge_sha) $(phase_field "$QH" P2 pr.branches.0.merge_sha)"
q_mk=$(python3 -c 'import json,sys; print(sum("merge_sha" in b for b in json.load(open(sys.argv[1]))["pr"]["branches"]))' "$P1J")
qw check --no-rebuild > "$QW/ms-ok.txt" 2>&1; q_mrc=$?; cp "$P2J" "$QW/p2.bak"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d["pr"]["branches"][1]["merge_sha"]="89abcdef"; json.dump(d,open(sys.argv[1],"w"),indent=2)' "$P2J"
qw check --no-rebuild > "$QW/ms-bad.txt" 2>&1; q_mrc2=$?; cp "$QW/p2.bak" "$P2J"
[ "$q_ms" = '"89abcdef0123456789abcdef0123456789abcdef" null' ] && [ "$q_mk" = 0 ] && [ "$q_mrc" = 0 ] && [ "$q_mrc2" -ne 0 ] && grep -q 'merge_sha must be a merge commit' "$QW/ms-bad.txt" \
  && ok "pr sync records a merged PR's mergeCommit.oid as merge_sha on its entry; a merged answer without one and an open PR's entry keep no merge_sha key; check accepts the key and refuses a value that is not 40 hex digits" \
  || bad "merge_sha wrong -- [$q_ms] p1 keys=$q_mk check rc=$q_mrc/$q_mrc2 $(tail -2 "$QW/ms-ok.txt") / $(grep merge_sha "$QW/ms-bad.txt" | head -2)"
q_h3=$(qw phase archive P2 2>&1); q_h3rc=$?
{ qnew P3 && qg switch -q main && qw pr branch P3 --name feat/four && echo four > "$QH/four.txt" && qg add four.txt && qg commit -qm "feat: four" && qg push -q -u origin feat/four \
  && mkrec "$QH" P3 && qw pr record P3 --url https://github.com/acme/toy/pull/4; } > "$QW/p3.txt" 2>&1 || bad "lifecycle probe: P3 failed -- $(tail -3 "$QW/p3.txt")"
qpass P3; qpr 4 CLOSED false null; qw pr sync P3 >/dev/null 2>&1
q_h4=$(qw next 2>&1); q_h6=$(qw phase rotate 2>&1); q_h6rc=$?; q_h6a=$([ -d "$QH/.sikstack/works/phases/active/P3" ] && [ -d "$QH/.sikstack/works/phases/active/P1" ] && echo y)
q_h5=$(qw phase archive P3 2>&1); q_h5rc=$?
if [ "$q_h1rc" -eq 1 ] && printf '%s\n' "$q_h1" | grep -q '^pr sync: host:feat/three .*nothing was written$' && [ "$s0" = "$s1" ] \
    && [ "$q_h3rc" -eq 0 ] && printf '%s\n' "$q_h3" | grep -q '^archived phase P2' && ! printf '%s\n' "$q_h3" | grep -q '^advice:' \
    && printf '%s\n' "$q_h4" | grep -qx 'pr_open=P3 host:feat/four state=closed url=https://github.com/acme/toy/pull/4 -- closed without merging: reopen it on GitHub and pr sync P3, or phase archive P3 (archived with advice)' \
    && [ "$q_h6rc" -eq 0 ] && [ "$(printf '%s\n' "$q_h6" | head -1)" = "rotate=archive" ] && [ "$q_h6a" = y ] \
    && [ "$q_h5rc" -eq 0 ] && printf '%s\n' "$q_h5" | grep -qx 'advice: P3: PR host:feat/four is closed, not merged (pr sync P3 reads it); archived anyway, so next no longer lists it' \
    && printf '%s\n' "$q_h5" | grep -q '^archived phase P3' && [ ! -d "$QH/.sikstack/works/phases/active/P3" ]; then
  ok "the archive hold is advice: a split's sync whose second read fails writes nothing; once pr sync reads both merged phase archive archives with no advice; a closed PR prints its pr_open= hint, phase rotate's sweep leaves it (and P1's open PR) active, and phase archive P3 archives it with one advice: line"
else bad "archive hold wrong (rc $q_h1rc/$q_h3rc/$q_h5rc/$q_h6rc, rotate kept '$q_h6a') -- $q_h1 / $q_h3 / $(printf '%s\n' "$q_h4" | grep pr_) / $q_h5 / $q_h6"; fi
# (5) pr_open= on the plain pointer and WAITING paths, then pr_stack=: P5 stacked on P4's feat/lo. A teammate's push to the lower
# branch reads lower=moved; its steps, run as printed, clear it. A true --no-ff landing of feat/lo reads lower=merged by ancestry.
{ qw phase new --phase P4 --name lower --objective toy && qg switch -q main && qw pr branch P4 --name feat/lo && echo lo > "$QH/lo.txt" && qg add lo.txt && qg commit -qm "feat: lo" && qg push -q -u origin feat/lo \
  && mkrec "$QH" P4 && qw pr record P4 --url https://github.com/acme/toy/pull/5 && qw phase new --phase P5 --name upper --objective toy && qw pr branch P5 --name feat/up --base feat/lo \
  && echo up > "$QH/up.txt" && qg add up.txt && qg commit -qm "feat: up" && qg push -q -u origin feat/up && mkrec "$QH" P5 && qw pr record P5 --url https://github.com/acme/toy/pull/6 \
  && qn add -A && qn commit -qm "chore: the stack"; } > "$QW/p45.txt" 2>&1 || bad "lifecycle probe: P4/P5 failed -- $(tail -3 "$QW/p45.txt")"
q_p1=$(qw next 2>&1); qw slice status P4.DECOMP pending --stop-kind decision --on-words "an answer resumes it" >/dev/null 2>&1; q_p2=$(qw next 2>&1); q_p2c=$(qw next --card 2>&1)
qw slice status P4.DECOMP in_progress >/dev/null 2>&1
newtmp QCL; { git clone -q -b main "$QW/origin.git" "$QCL/c" && git -C "$QCL/c" switch -q feat/lo && echo fix >> "$QCL/c/lo.txt" \
  && git -C "$QCL/c" -c user.email=mate@example.invalid -c user.name=mate commit -qam "fix: lo" && git -C "$QCL/c" push -q && qg fetch -q origin; } >/dev/null 2>&1
q_mv=$(qw next 2>&1 | grep '^pr_stack='); ( eval "${q_mv#* -- }" ) >/dev/null 2>&1; q_mvrc=$?; q_mv2=$(qw next 2>&1 | grep -c '^pr_stack=')
{ qg switch -q main && qg merge -q --no-ff feat/lo -m "merge feat/lo" && qg push -q origin main; } >/dev/null 2>&1
q_mg=$(qw next 2>&1 | grep '^pr_stack='); q_mgc=$(qw next --card 2>&1 | grep '^pr_stack:')
if printf '%s\n' "$q_p1" | grep -q '^pr_open=P1 host:feat/one state=ready ' && printf '%s\n' "$q_p1" | grep -qx 'current_slice=P4.DECOMP' \
    && printf '%s\n' "$q_p2" | grep -q '^pr_open=P1 host:feat/one state=ready ' && printf '%s\n' "$q_p2" | grep -q '^WAITING ON OPERATOR' && printf '%s\n' "$q_p2c" | grep -q '^pr_open: P1 host:feat/one state=ready' \
    && [ "$q_mv" = "pr_stack=P5 host:feat/up base=feat/lo lower=moved -- git -C $QH merge --no-ff origin/feat/lo; git -C $QH push" ] && [ "$q_mvrc" -eq 0 ] && [ "$q_mv2" = 0 ] \
    && [ "$q_mg" = "pr_stack=P5 host:feat/up base=feat/lo lower=merged -- git -C $QH fetch origin; git -C $QH worktree add $(stk "$QH" feat/up) feat/up; git -C $(stk "$QH" feat/up) merge --no-ff origin/main; git -C $(stk "$QH" feat/up) push; git -C $QH worktree remove $(stk "$QH" feat/up); gh pr edit 6 --base main; sikstack pr branch P5 --name feat/up --base main" ] \
    && [ "$q_mgc" = 'pr_stack: P5 host:feat/up base=feat/lo lower=merged (`next` prints the steps)' ]; then
  ok "pr_open= prints on next's plain pointer and WAITING paths and the card; pr_stack= reads a teammate's push to the lower branch as lower=moved, whose printed steps (merge, never rebase; push, never --force) clear it, and a true --no-ff landing as lower=merged with the fetch/worktree add/merge/push/worktree remove/gh pr edit/re-record steps (feat/up checked out nowhere: a temporary worktree, never a switch), in next and the card"
else bad "pr_open= paths or pr_stack= moved/merged wrong (steps rc $q_mvrc, after $q_mv2) -- $(printf '%s\n' "$q_p1" "$q_p2" | grep 'pr_\|WAITING\|current_slice') / $q_mv / $q_mg / $q_mgc"; fi
# (6) the base re-record on a not-checked-out branch with a dirty tree: HEAD, branch and status untouched, lifecycle fields kept, no line after.
qpr 6 OPEN true null feat/lo; qw pr sync P5 >/dev/null 2>&1; echo dirty >> "$QH/app.txt"
q_h0=$(qg rev-parse HEAD); q_s0=$(qg status --porcelain); q_b0=$(qg branch --show-current)
q_rr=$(qw pr branch P5 --name feat/up --base main 2>&1); q_rrc=$?
q_same=$([ "$q_h0" = "$(qg rev-parse HEAD)" ] && [ "$q_s0" = "$(qg status --porcelain)" ] && [ "$q_b0" = "$(qg branch --show-current)" ] && echo y)
q_rrs=$(phase_field "$QH" P5 pr.branches.0.state); q_rrn=$(qw next 2>&1 | grep -c '^pr_stack='); qg checkout -q -- app.txt
[ "$q_rrc" -eq 0 ] && printf '%s\n' "$q_rr" | grep -qx 'pr_branch=host:feat/up base=main' && printf '%s\n' "$q_rr" | grep -q '^pr branch: feat/up base re-recorded from feat/lo -- no switch; nothing moved' \
  && [ "$q_same" = y ] && [ "$q_rrs" = '"draft"' ] && [ "$(phase_field "$QH" P5 pr.branches.0.base)" = '"main"' ] && [ "$q_rrn" = 0 ] \
  && ok "pr branch --base on a recorded branch that is not checked out, over a dirty tree, re-records the base only (HEAD, branch and status untouched, state=draft kept), and no pr_stack= line follows" \
  || bad "the base re-record wrong (rc $q_rrc, untouched '$q_same', state $q_rrs, lines $q_rrn) -- $q_rr"
# (7) a squash landing has no ancestry: no line until the lower PR's record reads merged, active and then archived; a vanished
# lower branch reads lower=gone, and an entry with no URL drops the gh step.
{ qnew P6 && qw pr branch P6 --name feat/l2 && echo l2 > "$QH/l2.txt" && qg add l2.txt && qg commit -qm "feat: l2" && qg push -q -u origin feat/l2 && mkrec "$QH" P6 && qw pr record P6 --url https://github.com/acme/toy/pull/7 \
  && qw phase new --phase P7 --name u2 --objective toy && qw pr branch P7 --name feat/u2 --base feat/l2 && echo u2 > "$QH/u2.txt" && qg add u2.txt && qg commit -qm "feat: u2" && qg push -q -u origin feat/u2 \
  && mkrec "$QH" P7 && qw pr record P7 --url https://github.com/acme/toy/pull/8 && qg switch -q main && qg merge -q --squash feat/l2 && qg commit -qm "feat: l2 (squash)" && qg push -q origin main \
  && qn add -A && qn commit -qm "chore: P6 P7"; } > "$QW/p67.txt" 2>&1 || bad "lifecycle probe: P6/P7 failed -- $(tail -3 "$QW/p67.txt")"
q_sq0=$(qw next 2>&1 | grep -c '^pr_stack=P7'); mkrec "$QH" P6; qpass P6; qpr 7 MERGED false '"2026-11-05T10:00:00Z"'; qw pr sync P6 >/dev/null 2>&1
q_sq1=$(qw next 2>&1 | grep '^pr_stack=P7'); qw phase archive P6 >/dev/null 2>&1; q_sq2=$(qw next 2>&1 | grep '^pr_stack=P7')
{ qw phase new --phase P8 --name u3 --objective toy && qg switch -q -c feat/l3 && qw pr branch P8 --name feat/u3 --base feat/l3 && qg branch -q -D feat/l3; } > "$QW/p8.txt" 2>&1 || bad "lifecycle probe: P8 failed -- $(tail -3 "$QW/p8.txt")"
q_gone=$(qw next 2>&1 | grep '^pr_stack=P8')
T7=$(stk "$QH" feat/u2); q_sqx="pr_stack=P7 host:feat/u2 base=feat/l2 lower=merged -- git -C $QH fetch origin; git -C $QH worktree add $T7 feat/u2; git -C $T7 merge --no-ff origin/main; git -C $T7 push; git -C $QH worktree remove $T7; gh pr edit 8 --base main; sikstack pr branch P7 --name feat/u2 --base main"
[ "$q_sq0" = 0 ] && [ "$q_sq1" = "$q_sqx" ] && [ "$q_sq2" = "$q_sqx" ] && [ ! -d "$QH/.sikstack/works/phases/active/P6" ] \
  && [ "$q_gone" = "pr_stack=P8 host:feat/u3 base=feat/l3 lower=gone -- git -C $QH fetch origin; git -C $QH merge --no-ff origin/main; git -C $QH push; sikstack pr branch P8 --name feat/u3 --base main" ] \
  && ok "pr_stack=: a squash landing prints nothing until the lower PR's record reads merged, then lower=merged from the active record and, archived, from the archived one; a vanished lower branch reads lower=gone, and with no URL the gh pr edit step is dropped" \
  || bad "pr_stack= squash/record/gone wrong (no-record lines $q_sq0) -- $q_sq1 / $q_sq2 / $q_gone"
qg switch -q main; qn add -A; qn commit -qm "chore: before the reopen" >/dev/null 2>&1
# (8) the nested reopen's refusals, each writing nothing: review changes_requested on a done phase with an open PR, an empty
# note, a phase not done, an archived phase, the host's main checkout holding the PR branch, and every PR recorded merged.
r0=$(qsig)
q_c1=$(qw review P1 --verdict changes_requested --note x 2>&1); q_c1rc=$?
q_c2=$(qw phase reopen P1 --note "  " 2>&1); q_c2rc=$?
q_c3=$(qw phase reopen P4 --note "team-reported: x" 2>&1); q_c3rc=$?
q_c4=$(qw phase reopen P3 --note "team-reported: x" 2>&1); q_c4rc=$?
qg switch -q feat/one; q_c5=$(qw phase reopen P1 --note "team-reported: x" 2>&1); q_c5rc=$?; qg switch -q main
cp "$P1J" "$QW/p1.bak"; python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d["pr"]["branches"][0]["state"]="merged"; json.dump(d,open(sys.argv[1],"w"),indent=2)' "$P1J"
q_c6=$(qw phase reopen P1 --note "team-reported: x" 2>&1); q_c6rc=$?; cp "$QW/p1.bak" "$P1J"; r1=$(qsig)
if [ "$q_c1rc" -ne 0 ] && printf '%s\n' "$q_c1" | grep -q 'P1 is done and its PR is still open .*phase reopen P1' && [ "$q_c2rc" -ne 0 ] && printf '%s\n' "$q_c2" | grep -q -- '--note is empty.*operator-reported: <what>' \
    && [ "$q_c3rc" -ne 0 ] && printf '%s\n' "$q_c3" | grep -q "P4 is 'planned', not 'done'" && [ "$q_c4rc" -ne 0 ] && printf '%s\n' "$q_c4" | grep -q 'P3 is archived' \
    && [ "$q_c5rc" -ne 0 ] && printf '%s\n' "$q_c5" | grep -q "checked out in the main checkout .* switch main" && [ "$q_c6rc" -ne 0 ] && printf '%s\n' "$q_c6" | grep -q 'every recorded PR reads state=merged .*pr sync P1' \
    && [ "$(printf '%s\n' "$q_c1" "$q_c2" "$q_c3" "$q_c4" "$q_c5" "$q_c6" | grep -c 'nothing was written')" = 6 ] && [ "$r0" = "$r1" ] && [ "$(phase_field "$QH" P1 status)" = '"done"' ]; then
  ok "phase reopen refuses an empty note, a phase not done, an archived phase, the host's main checkout holding the PR branch and every PR recorded merged, and review refuses changes_requested on a done phase with an open PR pointing at phase reopen; each writes nothing (nested HEAD, status and events unchanged)"
else bad "the reopen refusals wrong (rc $q_c1rc/$q_c2rc/$q_c3rc/$q_c4rc/$q_c5rc/$q_c6rc, unchanged=$([ "$r0" = "$r1" ] && echo y)) -- $q_c1 / $q_c2 / $q_c3 / $q_c4 / $q_c5 / $q_c6"; fi
# (9) the nested reopen: one stamp commit, the worktree pair on the PR branch, next in both checkouts, a refusal from the phase's
# own stream, the fix and the pass there with phase scope covering it, host main untouched; a still-stamped pair refuses a second
# reopen until the teardown, and a stale branch name gives -reopen2.
q_m0=$(qg rev-parse main); q_n0=$(qn rev-list --count HEAD)
q_ro=$(qw phase reopen P1 --note "team-reported: rename the toy flag" 2>&1); q_rorc=$?
QWT=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["execution"]["host_worktree"] or "")' "$P1J" 2>/dev/null)
qwt() { [ -n "$QWT" ] || return 1; ( cd "$QWT" && PATH="$QG:$PATH" python3 "$ENG" "$@" ); }
git -C "$QWT/.sikstack" config user.email smoke@example.invalid; git -C "$QWT/.sikstack" config user.name smoke
q_dn=$(qw next 2>&1); q_wn=$(qwt next 2>&1); q_ws=$(qwt phase reopen P1 --note "team-reported: again" 2>&1); q_wsrc=$?
{ qwt slice status P1.REVIEW in_progress && echo fix > "$QWT/fix.py" && git -C "$QWT" add fix.py && git -C "$QWT" commit -qm "fix: rename" \
  && mkrec "$QWT" P1 && qwt gate P1 open --walkthrough again && qwt gate P1 clear --words accept && qwt review P1 --verdict pass && git -C "$QWT/.sikstack" add -A && git -C "$QWT/.sikstack" commit -qm "chore: P1 re-pass"; } > "$QW/repass.txt" 2>&1
q_rprc=$?; q_sc=$(qwt phase scope P1 2>&1)
if [ "$q_rorc" -eq 0 ] && printf '%s\n' "$q_ro" | grep -qx "reopened=P1 branch=host:feat/one worktree=$QH/.claude/worktrees/P1-toy" && [ "$(( $(qn rev-list --count HEAD) - q_n0 ))" = 1 ] \
    && [ "$(qn log -1 --format=%s)" = "chore(works): reopen P1 in its own worktree" ] && [ "$(git -C "$QWT" branch --show-current)" = feat/one ] \
    && [ "$(phase_field "$QH" P1 review.status)" = '"changes_requested"' ] && [ "$(phase_field "$QH" P1 review.note)" = '"team-reported: rename the toy flag"' ] && [ "$(phase_field "$QH" P1 review.fix_passes)" = 1 ] \
    && printf '%s\n' "$q_dn" | grep -q '^parallel_phases_elsewhere=P1:phase/P1-toy ' && printf '%s\n' "$q_wn" | grep -qx 'current_phase=P1' && printf '%s\n' "$q_wn" | grep -qx 'current_slice=P1.REVIEW' \
    && [ "$q_wsrc" -ne 0 ] && printf '%s\n' "$q_ws" | grep -q "P1 is 'in_progress', not 'done'" \
    && [ "$q_rprc" -eq 0 ] && grep -q '^phase P1 review: pass' "$QW/repass.txt" && printf '%s\n' "$q_sc" | grep -qx '  A fix.py' && printf '%s\n' "$q_sc" | grep -qx '  M app.txt' \
    && [ "$q_m0" = "$(qg rev-parse main)" ]; then
  ok "phase reopen on a nested install: one stamp commit, a worktree pair on the PR branch feat/one, the review changes_requested with the team's note; the default stream lists it elsewhere, the worktree's next selects P1.REVIEW and refuses a second reopen there; the fix and the pass land in the worktree, phase scope covers fix.py, and host main is untouched"
else bad "the nested reopen wrong (rc $q_rorc/$q_wsrc/$q_rprc) -- $q_ro / $(printf '%s\n' "$q_dn" | grep parallel_) / $(printf '%s\n' "$q_wn" | grep current_) / $q_ws / $(tail -3 "$QW/repass.txt") / $q_sc"; fi
{ qn add -A && qn commit -qm "chore: rebuild"; qn merge -q --no-ff -m "merge(P1): Toy" phase/P1-toy || { qn checkout -q --theirs works/backlog.md && qn add -A && qn commit -qm "merge(P1): Toy"; }; \
  qw worktree merge-finish && qn add -A && qn commit -qm "chore: integrated"; } > "$QW/merge.txt" 2>&1
q_st=$(qw phase reopen P1 --note "team-reported: again" 2>&1); q_strc=$?
{ qw worktree teardown P1 && qn add -A && qn commit -qm "chore: teardown" && qn branch phase/P1-toy; } > "$QW/teardown.txt" 2>&1
q_r2=$(qw phase reopen P1 --note "operator-reported: again" 2>&1); q_r2rc=$?
if [ "$(phase_field "$QH" P1 status)" != null ] && [ "$q_strc" -ne 0 ] && printf '%s\n' "$q_st" | grep -q 'worktree teardown P1 first' \
    && [ "$q_r2rc" -eq 0 ] && printf '%s\n' "$q_r2" | grep -qx 'branch=phase/P1-toy-reopen2' && printf '%s\n' "$q_r2" | grep -q '^reopened=P1 branch=host:feat/one ' \
    && printf '%s\n' "$q_r2" | grep -q "^next: .* -- read the operator's request (the reopen note 'operator-reported: again', plus any PR comment or failing check it points at), cut fix slices" \
    && ! printf '%s\n' "$q_r2" | grep -q "team's review" && printf '%s\n' "$q_ro" | grep -q "^next: .* -- read the team's review (gh pr view <n> --json reviews,comments), cut fix slices" \
    && [ "$q_m0" = "$(qg rev-parse main)" ] && ! git -C "$QH" merge-base --is-ancestor feat/one main; then
  ok "after the integration a still-stamped pair refuses a second reopen (worktree teardown first); after the teardown, with the old phase branch still present, the second reopen (operator-reported) cuts phase/P1-toy-reopen2 and its next: line reads the operator's request, never the team's review (the first, team-reported, reads the team's); host main never moved and feat/one is not in it"
else bad "the still-stamped refusal or -reopen2 wrong (rc $q_strc/$q_r2rc) -- $q_st / $q_r2 / $(tail -3 "$QW/merge.txt") / $(tail -3 "$QW/teardown.txt")"; fi
# (11) a multi-repo host: pr sync --repo reads one repo's PR; pr team needs --repo there; the pr_stack= steps carry --repo; the
# reopen needs --host-branch and builds its set from the open PR branches.
newtmp QMW; QMW=$(cd "$QMW" && pwd -P); QM="$QMW/host"; mkdir -p "$QM"
for r in api web; do git init -q --bare "$QMW/$r.git"; mkdir -p "$QM/$r"; ( cd "$QM/$r" && git init -q . && git symbolic-ref HEAD refs/heads/main && git config user.email smoke@example.invalid \
  && git config user.name smoke && echo "$r" > "$r.txt" && git add -A && git commit -qm "feat: $r" && git remote add origin "$QMW/$r.git" && git push -q origin main && git remote set-head origin main ) >/dev/null 2>&1; done
qm() { ( cd "$QM" && PATH="$QG:$PATH" python3 "$ENG" "$@" ); }
{ mkhost "$QM" && qm repo add api && qm repo add web && ( cd "$QM" && python3 "$ENG" init ) \
  && git -C "$QM" config user.email smoke@example.invalid && git -C "$QM" config user.name smoke && git -C "$QM/.sikstack" config user.email smoke@example.invalid && git -C "$QM/.sikstack" config user.name smoke \
  && qm phase new --phase P1 --name multi --objective toy && qm gate P1 waive --note toy && qm slice status P1.DECOMP done \
  && qm pr branch P1 --repo api --name feat/api && echo x >> "$QM/api/api.txt" && git -C "$QM/api" commit -qam "feat: x" && git -C "$QM/api" push -q -u origin feat/api \
  && qm pr branch P1 --repo web --name feat/web && echo y >> "$QM/web/web.txt" && git -C "$QM/web" commit -qam "feat: y" && git -C "$QM/web" push -q -u origin feat/web \
  && mkrec "$QM" P1 && qm pr record P1 --repo api --url https://github.com/acme/api/pull/11 && qm pr record P1 --repo web --url https://github.com/acme/web/pull/21 \
  && qm slice status P1.REVIEW in_progress && : > "$QM/.sikstack/works/phases/active/P1/slices/P1.REVIEW/result.md" && qm review P1 --verdict pass \
  && git -C "$QM/.sikstack" add -A && git -C "$QM/.sikstack" commit -qm "P1 done"; } > "$QMW/setup.txt" 2>&1 || bad "multi-repo lifecycle probe: setup failed -- $(tail -3 "$QMW/setup.txt")"
mv "$QG/gh.log" "$QG/gh.log.nested" 2>/dev/null
qpr 11 OPEN false null; q_ms=$(qm pr sync P1 --repo api 2>&1); q_msrc=$?; q_mslog=$(cat "$QG/gh.log" 2>/dev/null)
q_mt0=$(qm pr team 2>&1); q_mt0rc=$?; q_mt=$(qm pr team --repo api 2>&1); q_mtr=$(qm pr team --record solo --repo api --evidence "one author" 2>&1); q_mo=$(qm next 2>&1 | grep '^pr_open=P1 api:')
{ qm phase new --phase P2 --name up --objective toy && qm pr branch P2 --repo api --name feat/api2 --base feat/api && echo z >> "$QM/api/api.txt" && git -C "$QM/api" commit -qam "feat: z" \
  && git -C "$QM/api" push -q -u origin feat/api2 && mkrec "$QM" P2 && qm pr record P2 --repo api --url https://github.com/acme/api/pull/12 && git -C "$QM/api" switch -q main \
  && git -C "$QM/api" merge -q --no-ff feat/api -m "merge feat/api" && git -C "$QM/api" push -q origin main && git -C "$QM/web" switch -q main \
  && git -C "$QM/.sikstack" add -A && git -C "$QM/.sikstack" commit -qm "P2"; } > "$QMW/p2.txt" 2>&1 || bad "multi-repo lifecycle probe: P2 failed -- $(tail -3 "$QMW/p2.txt")"
q_mst=$(qm next 2>&1 | grep '^pr_stack=')
q_mr0=$(qm phase reopen P1 --note "team-reported: x" 2>&1); q_mr0rc=$?
q_mr=$(qm phase reopen P1 --note "team-reported: x" --host-branch hostfix 2>&1); q_mrrc=$?
if [ "$q_msrc" -eq 0 ] && printf '%s\n' "$q_ms" | grep -qx 'pr_sync=api:feat/api state=ready base=main head=0123456 review=none merged_at=none' && ! printf '%s\n' "$q_ms" | grep -q 'web:' \
    && [ "$q_mslog" = "pr view https://github.com/acme/api/pull/11 --json state,isDraft,mergedAt,mergeCommit,baseRefName,headRefOid,reviewDecision,updatedAt,comments,mergeable" ] \
    && [ "$q_mt0rc" -ne 0 ] && printf '%s\n' "$q_mt0" | grep -q 'needs --repo <name> (registered: api, web)' && printf '%s\n' "$q_mt" | grep -q '^pr_team=api recorded=none detected=solo ' \
    && printf '%s\n' "$q_mtr" | grep -q '^pr team: recorded -- api is solo' && printf '%s\n' "$q_mo" | grep -q "the close's merge is due" \
    && [ "$q_mst" = "pr_stack=P2 api:feat/api2 base=feat/api lower=merged -- git -C $QM/api fetch origin; git -C $QM/api worktree add $(stk "$QM/api" feat/api2) feat/api2; git -C $(stk "$QM/api" feat/api2) merge --no-ff origin/main; git -C $(stk "$QM/api" feat/api2) push; git -C $QM/api worktree remove $(stk "$QM/api" feat/api2); gh pr edit 12 --base main; sikstack pr branch P2 --repo api --name feat/api2 --base main" ] \
    && [ "$q_mr0rc" -ne 0 ] && printf '%s\n' "$q_mr0" | grep -q -- '--host-branch <name> -- nothing was written' \
    && [ "$q_mrrc" -eq 0 ] && printf '%s\n' "$q_mr" | grep -qx "reopened=P1 branch=api:feat/api,web:feat/web worktree=$QM/.claude/worktrees/P1-multi"; then
  ok "multi-repo: pr sync --repo api reads only api's PR (one gh call); pr team needs --repo, reads api: and records it solo (its pr_open= hint then says the merge is due); the pr_stack= steps run in a temporary worktree of the api repo (never a switch of its checkout) and re-record with --repo api; the reopen refuses with no --host-branch, then builds the set api:feat/api,web:feat/web"
else bad "multi-repo lifecycle wrong (rc $q_msrc/$q_mt0rc/$q_mr0rc/$q_mrrc) -- $q_ms / log: $q_mslog / $q_mt0 / $q_mt / $q_mtr / $q_mo / $q_mst / $q_mr0 / $q_mr"; fi
# (11b) P144: a reopen whose --branch names one repo's carved branch leaves another carved repo out, listed, never its top picked
q_cv=$( cd "$QM" && python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import wf_reopen
Z = "0" * 40
e = lambda r, b, base, c: {"repo": r, "branch": b, "base": base, "url": "https://github.invalid/" + b, "carved_from": {"component": c, "work": Z, "tip": Z}}
got = wf_reopen._reopen_pick("P9", [e("api", "f-api", "main", "api"), e("api", "f-web", "f-api", "web"), e("web", "g-api", "main", "api"), e("web", "g-web", "g-api", "web")], "f-api")
print("picked=" + " ".join(x["repo"] + ":" + x["branch"] for x in got))' "$PLUGIN/scripts" 2>&1 )
if printf '%s\n' "$q_cv" | grep -qx 'picked=api:f-api' \
    && printf '%s\n' "$q_cv" | grep -qx 'reopen_left=web: web:g-api, web:g-web -- carved, and --branch names none of them, so this reopen leaves web out; a fix there joins from inside the worktree set: sikstack worktree add-repo P9 --repo web=<its component.s carved branch>'; then
  ok "a reopen naming one repo's carved branch leaves the other carved repo out and lists it (reopen_left=), never its stack top"
else bad "the carved reopen pick wrong -- $q_cv"; fi
# (12) zero GitHub writes: every call the stub saw is a read (pr view, the collaborators GET).
cat "$QG/gh.log.nested" "$QG/gh.log" 2>/dev/null > "$QG/gh.all"
q_w=$(grep -cvE '^(pr view https://github\.com/[^ ]+ --json [a-zA-Z,]+|api repos/[^ ]+/collaborators --paginate --jq \.\[\]\.login)$' "$QG/gh.all")
[ "$q_w" = 0 ] && [ "$(grep -c '' "$QG/gh.all")" -gt 10 ] && ok "zero GitHub writes: every one of the $(grep -c '' "$QG/gh.all") calls the stub gh saw is a read (pr view --json, the collaborators GET)" \
  || bad "the stub gh saw a call that is not a read -- $(grep -vE '^(pr view |api repos/)' "$QG/gh.all" | head -3)"
echo "pr lifecycle test runtime: $(( $(date +%s) - lc_t0 ))s"

# The engine counts a review cycle's fix rounds but never caps them: every changes_requested, the fourth too, prints
# the fix-slice hint and no stop (a blocked verdict adds nothing), and a pass ends the cycle (the next change request
# counts one again).
newtmp QRW; QR="$QRW/ws"; mkhost "$QR" >/dev/null 2>&1; qr() { ( cd "$QR" && python3 "$ENG" "$@" ); }
qr phase new --phase P9 --name count --objective count >/dev/null 2>&1
fpn() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["review"].get("fix_passes"))' "$QR/.sikstack/works/phases/active/P9/phase.json"; }
fp_hint() { printf '%s\n' "$1" | grep -q '^create fix slices' && ! printf '%s\n' "$1" | grep -qE 'fix_passes=|stop-kind'; }
fp1=$(qr review P9 --verdict changes_requested --note one 2>&1)
fpb=$(qr review P9 --verdict blocked --note wait 2>&1); fpbn=$(fpn)
fp2=$(qr review P9 --verdict changes_requested --note two 2>&1)
fp3=$(qr review P9 --verdict changes_requested --note three 2>&1); fp3n=$(fpn)
fp4=$(qr review P9 --verdict changes_requested --note four 2>&1); fp4n=$(fpn)
qr gate P9 waive --note probe >/dev/null 2>&1; fpp=$(qr review P9 --verdict pass 2>&1); fppn=$(fpn)
fp5=$(qr review P9 --verdict changes_requested --note five 2>&1); fp5n=$(fpn)
if fp_hint "$fp1" && ! printf '%s\n' "$fpb" | grep -q 'fix_passes=' && [ "$fpbn" = 1 ] && fp_hint "$fp2" && fp_hint "$fp3" && [ "$fp3n" = 3 ] \
    && fp_hint "$fp4" && [ "$fp4n" = 4 ] && [ "$fppn" = None ] \
    && fp_hint "$fp5" && [ "$fp5n" = 1 ]; then
  ok "review counts the cycle's fix rounds and never caps them: the hint and no stop on every changes_requested, the fourth too (fix_passes 4 recorded), a blocked verdict adds none, a pass clears it"
else bad "the fix-round count is wrong ($fpbn/$fp3n/$fp4n/$fppn/$fp5n) -- $fp1 / $fpb / $fp2 / $fp3 / $fp4 / $fpp / $fp5"; fi
