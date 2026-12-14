# tests/smoke/35-retire.sh: phase archive retires a phase that has its own worktree set (P130-3g). Tests 61 58.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 61: phase archive retires a worktree phase in a local multi-repo host (P130-3g) -- from the main checkout (an unfinished phase, --force) and from inside its host worktree (handed to the main checkout, then the line to leave the removed folder): every worktree of the set gone, the host branch, the repo branch with a commit and the unmerged phase branch kept and named, notes.local and a temp/ folder (names with spaces) byte-equal in the one saved folder the output names (hidden from the host's status), one archived copy (the phase branch's when only it has commits on the phase folder, this checkout's when the branch has none, a refusal with nothing changed when both sides have), next no longer lists it, check passes; a done phase with a live set archives without --force; a dirty repo worktree refuses with nothing changed; phase archive --all and phase rotate never move a phase with a set and name phase archive <P>; a worktree started and torn down before it ran is not left in flight (A96-y5 3scn); the manifest's saved_files names only what its own run saved (a re-run after a stopped retire, a second lifecycle after phase restore) and the output lists every saved folder of the phase =="
rt_t0=$(date +%s)
newtmp RTW; RTW=$(cd "$RTW" && pwd -P); RTH="$RTW/host"; RTA="$RTH/.sikstack/works/phases"
rt() { ( cd "$RTH" && python3 "$ENG" "$@" ) 2>&1; }
rt_in() { _d=$1; shift; ( cd "$_d" && python3 "$ENG" "$@" ) 2>&1; }
rt_repo() { mkdir -p "$1" && git -C "$1" init -q && printf '%s\n' "$2" > "$1/$2.txt" && git -C "$1" add -A && git -C "$1" commit -qm "feat: $2"; }
rt_pj() { python3 -c 'import json,sys
d = json.load(open(sys.argv[1]))
for k in sys.argv[2].split("."): d = d.get(k) if isinstance(d, dict) else None
print(d if d is not None else "")' "$RTA/active/$1/phase.json" "$2"; }
# rt_wl: every repo's worktree list and branches, the host's and the workflow repo's: a refusal leaves it as it was.
rt_wl() { for r in "$RTH" "$RTH/alpha" "$RTH/beta" "$RTH/.sikstack"; do git -C "$r" worktree list --porcelain | grep '^worktree '; git -C "$r" branch --list; done; }
rt_one() { [ "$(git -C "$1" worktree list | grep -c '')" = 1 ]; }
# rt_saved <output file>: the folder the retire's `saved` line names.
rt_saved() { sed -n 's/^saved [0-9]* ignored, worktree-only path(s) to \(.*\), each at its path in the set: .*/\1/p' "$1"; }
# rt_tree <dir>: each file's relative path and sha, to compare a moved folder byte for byte.
rt_tree() { ( cd "$1" && find . -type f | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done ); }
{ rt_repo "$RTH/alpha" alpha && rt_repo "$RTH/beta" beta && git -C "$RTH" init -q && git -C "$RTH" commit -q --allow-empty -m "chore: start" \
  && mkhost "$RTH" && rt repo add alpha && rt repo add beta && ( cd "$RTH" && python3 "$ENG" init ) \
  && rt phase new --phase P1 --name One --objective one && rt phase new --phase P2 --name Two --objective two \
  && rt phase new --phase P3 --name Three --objective three && rt phase new --phase P4 --name Four --objective four \
  && rt phase new --phase P5 --name Five --objective five \
  && git -C "$RTH/.sikstack" add -A && git -C "$RTH/.sikstack" commit -qm "chore: the phases" \
  && printf '/notes.local\n/temp/\n' >> "$RTH/.git/info/exclude"; } > "$RTW/setup.txt" 2>&1 || bad "retire probe: setup failed -- $(tail -3 "$RTW/setup.txt")"
# rt_start <P> <n>: the set (hb<n>, alpha feat/a<n>, beta feat/b<n>); then a commit in the host worktree and in alpha's,
# an ignored notes.local and a temp/ folder whose names hold spaces in the host worktree.
rt_start() {
  rt worktree start "$1" --host-branch "hb$2" --repo "alpha=feat/a$2" --repo "beta=feat/b$2" --repo-base alpha=main --repo-base beta=main > "$RTW/start-$1.txt" \
    && _w=$(rt_pj "$1" execution.host_worktree) && printf 'w\n' > "$_w/alpha/work.txt" && git -C "$_w/alpha" add work.txt && git -C "$_w/alpha" commit -qm "feat: work" \
    && printf 'h\n' > "$_w/host.txt" && git -C "$_w" add host.txt && git -C "$_w" commit -qm "chore: host file" \
    && printf 'keep-me %s\n' "$1" > "$_w/notes.local" && mkdir -p "$_w/temp/sub dir" && printf 'scratch\n' > "$_w/temp/sub dir/a b.txt" \
    || bad "retire probe: the set of $1 was not cut -- $(tail -3 "$RTW/start-$1.txt")"
}
# (1) from the main checkout: P1, unfinished, its DECOMP started and committed on the phase branch (the record ahead there).
rt_start P1 1; RTW1=$(rt_pj P1 execution.host_worktree); RTB1=$(rt_pj P1 execution.branch)
{ rt_in "$RTW1" slice start P1.DECOMP && git -C "$RTW1/.sikstack" add -A && git -C "$RTW1/.sikstack" commit -qm "chore(works): start P1.DECOMP"; } > "$RTW/p1-work.txt" 2>&1 \
  || bad "retire probe: P1's slice start on its branch failed -- $(tail -3 "$RTW/p1-work.txt")"
mkdir -p "$RTW/expect1" && cp "$RTW1/notes.local" "$RTW/expect1/" && cp -R "$RTW1/temp" "$RTW/expect1/"
rt phase archive P1 --force > "$RTW/a1.txt"; rt_rc=$?
RTS1=$(rt_saved "$RTW/a1.txt"); rt_arc1=$(ls "$RTA/archived" | grep -c '_P1_')
rt_dec1=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["status"])' "$RTA"/archived/*_P1_*/slices/P1.DECOMP/slice.json 2>/dev/null)
rt_mf1=$(python3 -c 'import json,sys
m = json.load(open(sys.argv[1]))["retired"]
print(m["record"], m["saved_files"], " ".join(sorted(k["repo"] + ":" + k["branch"] for k in m["kept_branches"] if k["tip"])))' "$RTA"/archived/*_P1_*/archive_manifest.json 2>/dev/null)
rt_next1=$(rt next)
if [ "$rt_rc" = 0 ] && rt_one "$RTH" && rt_one "$RTH/alpha" && rt_one "$RTH/beta" && rt_one "$RTH/.sikstack" && [ ! -e "$RTW1" ] \
    && [ -n "$(git -C "$RTH" branch --list hb1)" ] && [ -n "$(git -C "$RTH/alpha" branch --list feat/a1)" ] && [ -z "$(git -C "$RTH/beta" branch --list feat/b1)" ] \
    && [ -n "$(git -C "$RTH/.sikstack" branch --list "$RTB1")" ] \
    && grep -q '^kept host branch hb1: it has 1 commit' "$RTW/a1.txt" && grep -q "^kept repo alpha's branch feat/a1: it has 1 commit" "$RTW/a1.txt" \
    && grep -q "^kept branch $RTB1: it is not merged" "$RTW/a1.txt" \
    && grep -q "^record: the phase branch $RTB1's copy: it has 1 commit(s) on the phase folder this checkout lacks, and this checkout has none it lacks; one archive$" "$RTW/a1.txt" \
    && [ "$RTS1" = "$RTH/.claude/retired/P1-one" ] && cmp -s "$RTW/expect1/notes.local" "$RTS1/notes.local" && [ "$(rt_tree "$RTW/expect1/temp")" = "$(rt_tree "$RTS1/temp")" ] \
    && [ -z "$(git -C "$RTH" status --porcelain --untracked-files=all)" ] \
    && [ "$rt_arc1" = 1 ] && [ ! -e "$RTA/active/P1" ] && [ "$rt_dec1" = in_progress ] \
    && [ "$rt_mf1" = "phase branch $RTB1 .claude/retired/P1-one host:hb1 repo alpha:feat/a1 workflow:$RTB1" ] \
    && grep -q "^archived phase P1: .sikstack/works/phases/archived/[^ ]*_P1_one$" "$RTW/a1.txt" \
    && ! printf '%s\n' "$rt_next1" | grep -qE '(^|[^A-Za-z0-9])P1([^0-9]|$)' && rt check > "$RTW/check1.txt"; then
  ok "phase archive P1 --force from the main checkout retires its set: no worktree left in the host, alpha, beta or the workflow repo; hb1, alpha's feat/a1 (a commit each) and the unmerged $RTB1 kept and named, beta's empty feat/b1 deleted; notes.local and temp/ (names with spaces) byte-equal in $RTS1, hidden from the host's status; one archive, the phase branch's copy (P1.DECOMP in_progress), its manifest naming the kept branches; next no longer lists P1; check passes"
else bad "the retire from the main checkout -- rc=$rt_rc saved=[$RTS1] archives=$rt_arc1 DECOMP=$rt_dec1 manifest=[$rt_mf1] host status=[$(git -C "$RTH" status --porcelain | head -3 | tr '\n' ' ')] $(tail -12 "$RTW/a1.txt") / next: $(printf '%s\n' "$rt_next1" | grep -E 'P1' | head -3)"; fi
# (2) from inside the host worktree: P2. The command is handed to the main checkout; the session is told to leave.
rt_start P2 2; RTW2=$(rt_pj P2 execution.host_worktree); RTB2=$(rt_pj P2 execution.branch)
mkdir -p "$RTW/expect2" && cp "$RTW2/notes.local" "$RTW/expect2/" && cp -R "$RTW2/temp" "$RTW/expect2/"
rt_shell=$( cd "$RTW2/alpha" && python3 "$ENG" phase archive P2 --force > "$RTW/a2.txt" 2>&1; echo "rc=$?"; LC_ALL=C git status 2>&1 | head -1 )
rt_rc=$(printf '%s\n' "$rt_shell" | sed -n 's/^rc=//p'); RTS2=$(rt_saved "$RTW/a2.txt")
echo "  (a shell left in the removed folder then sees: $(printf '%s\n' "$rt_shell" | sed -n 2p))"
if [ "$rt_rc" = 0 ] && rt_one "$RTH" && rt_one "$RTH/alpha" && rt_one "$RTH/beta" && rt_one "$RTH/.sikstack" && [ ! -e "$RTW2" ] \
    && [ -n "$(git -C "$RTH" branch --list hb2)" ] && [ -n "$(git -C "$RTH/alpha" branch --list feat/a2)" ] && [ -z "$(git -C "$RTH/.sikstack" branch --list "$RTB2")" ] \
    && grep -q "^phase archive P2: it has its own worktree set, so this runs in the main host checkout, $RTH" "$RTW/a2.txt" \
    && grep -qxF "this session's folder, $RTW2, was removed with the set: leave it now (ExitWorktree (keep), or, when that is a no-op (this session cd'd in, never EnterWorktree), cd $RTH), then work from the main checkout, $RTH" "$RTW/a2.txt" \
    && ! grep -qi 'run it in that checkout\|refused' "$RTW/a2.txt" \
    && grep -q "^record: this checkout's copy: neither it nor the phase branch $RTB2 has a commit on the phase folder the other lacks; one archive$" "$RTW/a2.txt" \
    && [ "$RTS2" = "$RTH/.claude/retired/P2-two" ] && cmp -s "$RTW/expect2/notes.local" "$RTS2/notes.local" && [ "$(rt_tree "$RTW/expect2/temp")" = "$(rt_tree "$RTS2/temp")" ] \
    && [ "$(ls "$RTA/archived" | grep -c '_P2_')" = 1 ] && [ ! -e "$RTA/active/P2" ] && ! rt next | grep -qE '(^|[^A-Za-z0-9])P2([^0-9]|$)' && rt check > /dev/null; then
  ok "phase archive P2 --force run inside the set (from its alpha worktree) runs in the main checkout: the same end state (no worktree left, hb2 and feat/a2 kept, the merged phase branch deleted, notes.local and temp/ byte-equal in $RTS2, one archive, next without P2, check passes), no refusal, and a last line telling the session to leave the removed folder (ExitWorktree, or, when that is a no-op, cd to the main checkout's printed path; P140)"
else bad "the retire from inside the set -- rc=$rt_rc saved=[$RTS2] $(cat "$RTW/a2.txt" | tail -12)"; fi
# (3) a done phase with a live set: P3 passed on its branch; phase archive --all and phase rotate leave it, naming
# phase archive P3; then phase archive P3 without --force retires it.
rt worktree start P3 --host-branch hb3 --repo alpha=feat/a3 --repo-base alpha=main > "$RTW/start-P3.txt" 2>&1; RTW3=$(rt_pj P3 execution.host_worktree)
{ rt_in "$RTW3" gate P3 waive --note toy && rt_in "$RTW3" slice status P3.DECOMP done && rt_in "$RTW3" slice status P3.REVIEW in_progress \
  && : > "$RTW3/.sikstack/works/phases/active/P3/slices/P3.REVIEW/result.md" && rt_in "$RTW3" review P3 --verdict pass \
  && git -C "$RTW3/.sikstack" add -A && git -C "$RTW3/.sikstack" commit -qm "chore(works): P3 done"; } > "$RTW/p3.txt" 2>&1 || bad "retire probe: P3 to done failed -- $(tail -3 "$RTW/p3.txt")"
rt_t1=$(rt_tree "$RTH/.sikstack/works/phases"); rt phase archive --all > "$RTW/all.txt"; rt_arc=$?; rt phase archive --all --force > "$RTW/allf.txt"; rt_arcf=$?
rt phase rotate --archive-only > "$RTW/rot.txt"; rt_rot=$?
rt_t2=$(rt_tree "$RTH/.sikstack/works/phases")
[ "$rt_arc" = 1 ] && [ "$rt_arcf" = 1 ] && grep -q 'phase archive P3 retires it' "$RTW/all.txt" && grep -q 'phase archive P3 retires it' "$RTW/allf.txt" \
  && [ "$rt_rot" = 0 ] && grep -q '^- P3: it has its own worktree set (phase/P3-three); phase archive P3 retires it$' "$RTW/rot.txt" \
  && [ "$rt_t1" = "$rt_t2" ] && [ -d "$RTW3/alpha" ] \
  && ok "phase archive --all (and --force) refuses and phase rotate leaves P3, a phase with its own set, each naming phase archive P3; nothing moved" \
  || bad "--all / rotate with a set -- rc=$rt_arc/$rt_arcf/$rt_rot $(cat "$RTW/all.txt") / $(cat "$RTW/rot.txt")"
rt phase archive P3 > "$RTW/a3.txt"; rt_rc=$?
rt_rv3=$(python3 -c 'import json,sys; d = json.load(open(sys.argv[1])); print(d["status"], d["review"]["status"], "execution" in d)' "$RTA"/archived/*_P3_*/phase.json 2>/dev/null)
[ "$rt_rc" = 0 ] && [ ! -e "$RTW3" ] && rt_one "$RTH" && rt_one "$RTH/alpha" && [ "$rt_rv3" = "done pass False" ] && [ ! -e "$RTA/active/P3" ] \
  && grep -q '"archive_reason": "phase_review_passed"' "$RTA"/archived/*_P3_*/archive_manifest.json \
  && ok "phase archive P3 without --force retires a review-passed phase whose set is still up: the set gone, one archive (done, review pass, no execution block)" \
  || bad "a done phase with a live set -- rc=$rt_rc record=[$rt_rv3] $(tail -6 "$RTW/a3.txt")"
# (4) the guard: a tracked change in a repo worktree refuses, naming it, with nothing removed, moved or written.
rt_start P4 4; RTW4=$(rt_pj P4 execution.host_worktree); printf 'changed\n' >> "$RTW4/alpha/alpha.txt"
rt_w1=$(rt_wl); rt_s1=$(rt_tree "$RTW4"); rt_p1=$(rt_tree "$RTH/.sikstack/works/phases")
rt phase archive P4 --force > "$RTW/a4.txt"; rt_rc=$?
[ "$rt_rc" = 1 ] && grep -q '^phase archive P4 refused -- nothing was removed:$' "$RTW/a4.txt" \
  && grep -q "^[0-9]*\. repo alpha: its worktree $RTW4/alpha has uncommitted work" "$RTW/a4.txt" && grep -q '^ *M alpha.txt$' "$RTW/a4.txt" \
  && [ "$(rt_wl)" = "$rt_w1" ] && [ "$(rt_tree "$RTW4")" = "$rt_s1" ] && [ "$(rt_tree "$RTH/.sikstack/works/phases")" = "$rt_p1" ] && [ ! -e "$RTH/.claude/retired/P4-four" ] \
  && ok "phase archive P4 --force with a tracked change in alpha's worktree refuses naming it; every worktree, branch, file of the set (notes.local in place) and the workflow state unchanged, nothing saved" \
  || bad "the dirty-worktree guard -- rc=$rt_rc $(head -6 "$RTW/a4.txt")"
# (5) A96-y5 3scn: worktree start then teardown with no slice run leaves no execution block, no worktree row, and next picks it.
{ rt worktree start P5 --host-branch hb5 --repo alpha=feat/a5 --repo-base alpha=main && rt worktree teardown P5; } > "$RTW/p5.txt" 2>&1; rt_rc=$?
rt_st=$(rt worktree status); rt_n5=$(rt next)
[ "$rt_rc" = 0 ] && [ -z "$(rt_pj P5 execution)" ] && [ "$(rt_pj P5 status)" = planned ] && ! printf '%s\n' "$rt_st" | grep -q '^== P5' \
  && printf '%s\n' "$rt_st" | grep -qx 'parallel_phases=1' && printf '%s\n' "$rt_st" | grep -q '^== P4' && printf '%s\n' "$rt_n5" | grep -qx 'current_phase=P5' \
  && ok "a worktree started and torn down before any slice ran (3scn): P5 is planned with no execution block, worktree status lists only P4's set (no P5), and next picks P5 up (current_phase=P5)" \
  || bad "3scn -- rc=$rt_rc execution=[$(rt_pj P5 execution)] status=$(rt_pj P5 status) $(printf '%s\n' "$rt_st" | head -4) / $(printf '%s\n' "$rt_n5" | grep current_ | tr '\n' ' ') $(tail -3 "$RTW/p5.txt")"
# (6) the record's side, both directions counted (the (1) and (2) lines are the branch-only and neither cases). Main
# ahead only: P6 done on its branch and merged here, then this checkout records its PR; phase archive P6 takes this
# checkout's copy, the pr block in the archive and its advice: line printed. Both sides ahead: P7 with a slice start on
# its branch and a PR recorded here; refused, nothing removed or changed, naming each side's commit and the merge.
rt_pr() { python3 - "$RTA/active/$1/phase.json" "$2" <<'PY'
import json, sys
p, n = sys.argv[1], sys.argv[2]
d = json.load(open(p))
d["pr"] = {"branches": [{"repo": "alpha", "branch": "feat/a" + n, "base": "main", "url": "https://github.com/acme/alpha/pull/" + n,
                         "recorded_at": "2026-12-01T00:00:00Z", "opened_at": "2026-12-01T00:00:00Z", "state": "ready"}], "waived": None}
open(p, "w").write(json.dumps(d, indent=2) + "\n")
PY
}
{ git -C "$RTH/.sikstack" add -A && git -C "$RTH/.sikstack" commit -qm "chore(works): the retires so far" \
  && rt phase new --phase P6 --name Six --objective six && rt phase new --phase P7 --name Seven --objective seven \
  && git -C "$RTH/.sikstack" add -A && git -C "$RTH/.sikstack" commit -qm "chore(works): P6 P7" \
  && rt worktree start P6 --host-branch hb6 --repo alpha=feat/a6 --repo-base alpha=main && RTW6=$(rt_pj P6 execution.host_worktree) && RTB6=$(rt_pj P6 execution.branch) \
  && rt_in "$RTW6" gate P6 waive --note toy && rt_in "$RTW6" slice status P6.DECOMP done && rt_in "$RTW6" slice status P6.REVIEW in_progress \
  && : > "$RTW6/.sikstack/works/phases/active/P6/slices/P6.REVIEW/result.md" && rt_in "$RTW6" review P6 --verdict pass \
  && git -C "$RTW6/.sikstack" add -A && git -C "$RTW6/.sikstack" commit -qm "chore(works): P6 done" \
  && git -C "$RTH/.sikstack" checkout -q -- works/backlog.md && git -C "$RTH/.sikstack" merge -q --no-edit "$RTB6" \
  && rt_pr P6 6 && git -C "$RTH/.sikstack" add -A && git -C "$RTH/.sikstack" commit -qm "chore(works): record P6's PR"; } > "$RTW/p6.txt" 2>&1 \
  || bad "record-side probe: P6's setup failed -- $(tail -3 "$RTW/p6.txt")"
rt phase archive P6 > "$RTW/a6.txt"; rt_rc=$?
rt_pr6=$(python3 -c 'import json,sys; d = json.load(open(sys.argv[1])); print(d["review"]["status"], [e["url"] for e in d["pr"]["branches"]])' "$RTA"/archived/*_P6_*/phase.json 2>/dev/null)
[ "$rt_rc" = 0 ] && [ ! -e "$RTW6" ] && [ ! -e "$RTA/active/P6" ] && [ "$rt_pr6" = "pass ['https://github.com/acme/alpha/pull/6']" ] \
  && grep -q '^advice: P6: PR alpha:feat/a6 is ready, not merged' "$RTW/a6.txt" \
  && grep -q "^record: this checkout's copy: it has 1 commit(s) on the phase folder the phase branch $RTB6 lacks, and the branch has none it lacks; one archive$" "$RTW/a6.txt" \
  && grep -q '"record": "this checkout"' "$RTA"/archived/*_P6_*/archive_manifest.json \
  && ok "phase archive P6 with only this checkout ahead on the phase folder (the branch merged here, then a PR recorded here) archives this checkout's copy: the pr block in the archive, its advice: line printed, the record line naming the one-sided count" \
  || bad "the main-ahead record -- rc=$rt_rc archived=[$rt_pr6] $(tail -6 "$RTW/a6.txt")"
{ rt worktree start P7 --host-branch hb7 --repo alpha=feat/a7 --repo-base alpha=main && RTW7=$(rt_pj P7 execution.host_worktree) && RTB7=$(rt_pj P7 execution.branch) \
  && printf 'keep-me P7\n' > "$RTW7/notes.local" \
  && rt_in "$RTW7" slice start P7.DECOMP && git -C "$RTW7/.sikstack" add -A && git -C "$RTW7/.sikstack" commit -qm "chore(works): start P7.DECOMP" \
  && rt_pr P7 7 && git -C "$RTH/.sikstack" add -A && git -C "$RTH/.sikstack" commit -qm "chore(works): record P7's PR"; } > "$RTW/p7.txt" 2>&1 \
  || bad "record-side probe: P7's setup failed -- $(tail -3 "$RTW/p7.txt")"
rt_w1=$(rt_wl; git -C "$RTH/.sikstack" rev-parse HEAD "$RTB7"); rt_s1=$(rt_tree "$RTW7"); rt_p1=$(rt_tree "$RTH/.sikstack/works/phases")
rt phase archive P7 --force > "$RTW/a7.txt"; rt_rc=$?
[ "$rt_rc" = 1 ] && grep -q '^phase archive P7 refused -- nothing was removed: the phase folder changed on both sides' "$RTW/a7.txt" \
  && grep -q "^on the phase branch $RTB7, not in this checkout (1):$" "$RTW/a7.txt" && grep -q '^  [0-9a-f]* chore(works): start P7.DECOMP$' "$RTW/a7.txt" \
  && grep -q "^in this checkout, not on $RTB7 (1):$" "$RTW/a7.txt" && grep -q "^  [0-9a-f]* chore(works): record P7's PR$" "$RTW/a7.txt" \
  && grep -q "merge $RTB7 .*then re-run .*phase archive P7 --force$" "$RTW/a7.txt" \
  && [ "$(rt_wl; git -C "$RTH/.sikstack" rev-parse HEAD "$RTB7")" = "$rt_w1" ] && [ "$(rt_tree "$RTW7")" = "$rt_s1" ] \
  && [ "$(rt_tree "$RTH/.sikstack/works/phases")" = "$rt_p1" ] && [ ! -e "$RTH/.claude/retired/P7-seven" ] \
  && ok "phase archive P7 --force with commits on the phase folder on both sides (a slice start on $RTB7, a PR recorded here) is refused naming each side's commit and the merge; every worktree, branch and tip, both copies of the record and notes.local unchanged, nothing saved" \
  || bad "the diverged record -- rc=$rt_rc $(head -8 "$RTW/a7.txt")"
# (7) a resumed retire: the first run saves notes.local, then a locked host worktree stops it. The manifest's saved_files
# names only what its own run saved (null when nothing); the output lists every saved folder of the phase, in name order.
# (a) P8: the re-run saves nothing. (b) P9: a new notes.local appears before the re-run, which saves it to P9-nine_2.
# rt_sv <P>: the archive manifest's retired.saved_files.
rt_sv() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["retired"]["saved_files"])' "$RTA"/archived/*_"$1"_*/archive_manifest.json 2>/dev/null; }
{ rt phase new --phase P8 --name Eight --objective eight && rt phase new --phase P9 --name Nine --objective nine \
  && git -C "$RTH/.sikstack" add -A && git -C "$RTH/.sikstack" commit -qm "chore(works): P8 P9" \
  && rt worktree start P8 --host-branch hb8 --repo alpha=feat/a8 --repo-base alpha=main && RTW8=$(rt_pj P8 execution.host_worktree) \
  && printf 'keep-me P8\n' > "$RTW8/notes.local" && git -C "$RTH" worktree lock "$RTW8" --reason smoke; } > "$RTW/p8.txt" 2>&1 \
  || bad "resume probe: P8's setup failed -- $(tail -3 "$RTW/p8.txt")"
rt phase archive P8 --force > "$RTW/a8.txt"; rt_rc1=$?; git -C "$RTH" worktree unlock "$RTW8"
rt phase archive P8 --force > "$RTW/a8b.txt"; rt_rc2=$?; rt_sv8=$(rt_sv P8)
[ "$rt_rc1" = 1 ] && [ "$rt_rc2" = 0 ] && grep -q "^saved the ignored, worktree-only files to $RTH/.claude/retired/P8-eight$" "$RTW/a8.txt" \
  && grep -qxF "this phase's saved folders: $RTH/.claude/retired/P8-eight" "$RTW/a8b.txt" && ! grep -q 'earlier run' "$RTW/a8b.txt" \
  && [ "$rt_sv8" = None ] && [ "$(cat "$RTH/.claude/retired/P8-eight/notes.local")" = "keep-me P8" ] && [ ! -e "$RTW8" ] \
  && ok "(a) a retire stopped after saving (a locked host worktree) and re-run saving nothing: the manifest's saved_files is null, the output lists $RTH/.claude/retired/P8-eight as this phase's saved folder; notes.local still there" \
  || bad "the resumed retire saving nothing -- rc=$rt_rc1/$rt_rc2 saved_files=[$rt_sv8] $(tail -4 "$RTW/a8.txt") / $(tail -4 "$RTW/a8b.txt")"
{ rt worktree start P9 --host-branch hb9 --repo alpha=feat/a9 --repo-base alpha=main && RTW9=$(rt_pj P9 execution.host_worktree) \
  && printf 'keep-me P9\n' > "$RTW9/notes.local" && git -C "$RTH" worktree lock "$RTW9" --reason smoke; } > "$RTW/p9.txt" 2>&1 \
  || bad "resume probe: P9's setup failed -- $(tail -3 "$RTW/p9.txt")"
rt phase archive P9 --force > "$RTW/a9.txt"; rt_rc1=$?; git -C "$RTH" worktree unlock "$RTW9"; printf 'later P9\n' > "$RTW9/notes.local"
rt phase archive P9 --force > "$RTW/a9b.txt"; rt_rc2=$?; rt_sv9=$(rt_sv P9)
[ "$rt_rc1" = 1 ] && [ "$rt_rc2" = 0 ] && [ "$rt_sv9" = .claude/retired/P9-nine_2 ] \
  && grep -qxF "this phase's saved folders: $RTH/.claude/retired/P9-nine, $RTH/.claude/retired/P9-nine_2" "$RTW/a9b.txt" \
  && [ "$(cat "$RTH/.claude/retired/P9-nine/notes.local")" = "keep-me P9" ] && [ "$(cat "$RTH/.claude/retired/P9-nine_2/notes.local")" = "later P9" ] \
  && ok "(b) a resumed retire whose re-run saves a new notes.local: the manifest's saved_files names only the re-run's .claude/retired/P9-nine_2; the output lists P9-nine and P9-nine_2, in name order, each file in place" \
  || bad "the resumed retire saving again -- rc=$rt_rc1/$rt_rc2 saved_files=[$rt_sv9] $(tail -4 "$RTW/a9b.txt")"
# (8) a second lifecycle: P2 (retired in (2), its files in P2-two) restored, run in a new set and retired again; the
# output lists both lifecycles' folders and the manifest names only the new one.
{ git -C "$RTH/.sikstack" add -A && git -C "$RTH/.sikstack" commit -qm "chore(works): the resumed retires" \
  && rt phase restore P2 && git -C "$RTH/.sikstack" add -A && git -C "$RTH/.sikstack" commit -qm "chore(works): restore P2"; } > "$RTW/p2b.txt" 2>&1 \
  || bad "lifecycle probe: P2's restore failed -- $(tail -3 "$RTW/p2b.txt")"
rt_start P2 2b
rt phase archive P2 --force > "$RTW/a2b.txt"; rt_rc=$?
rt_sv2=$(rt_sv P2)
[ "$rt_rc" = 0 ] && [ "$rt_sv2" = .claude/retired/P2-two_2 ] && [ "$(ls "$RTA/archived" | grep -c '_P2_')" = 1 ] \
  && grep -qxF "this phase's saved folders: $RTH/.claude/retired/P2-two, $RTH/.claude/retired/P2-two_2" "$RTW/a2b.txt" \
  && [ "$(cat "$RTH/.claude/retired/P2-two_2/notes.local")" = "keep-me P2" ] && [ -f "$RTH/.claude/retired/P2-two/notes.local" ] \
  && ok "(c) P2 restored, run in a new set and retired again: the new manifest's saved_files names only .claude/retired/P2-two_2; the output lists both lifecycles' folders, P2-two and P2-two_2" \
  || bad "the second lifecycle's retire -- rc=$rt_rc saved_files=[$rt_sv2] $(tail -6 "$RTW/a2b.txt")"
# (d) only the names the engine makes are listed: P10-ten_² and P10-ten_한 (not <P>-<slug>_<ASCII digits>) and P10-ten
# already there; under an ASCII-only stdout the retire completes, its manifest has its retired block, and the output
# lists P10-ten and P10-ten_2 only, in name order.
{ rt phase new --phase P10 --name Ten --objective ten && git -C "$RTH/.sikstack" add -A && git -C "$RTH/.sikstack" commit -qm "chore(works): P10" \
  && mkdir -p "$RTH/.claude/retired/P10-ten_²" "$RTH/.claude/retired/P10-ten_한" "$RTH/.claude/retired/P10-ten"; } > "$RTW/p10.txt" 2>&1 \
  || bad "name probe: P10's setup failed -- $(tail -3 "$RTW/p10.txt")"
rt_start P10 10
PYTHONIOENCODING=ascii rt phase archive P10 --force > "$RTW/a10.txt"; rt_rc=$?; rt_sv10=$(rt_sv P10)
[ "$rt_rc" = 0 ] && [ "$rt_sv10" = .claude/retired/P10-ten_2 ] && [ "$(cat "$RTH/.claude/retired/P10-ten_2/notes.local")" = "keep-me P10" ] \
  && grep -qxF "this phase's saved folders: $RTH/.claude/retired/P10-ten, $RTH/.claude/retired/P10-ten_2" "$RTW/a10.txt" \
  && [ ! -e "$RTA/active/P10" ] && ! grep -q Traceback "$RTW/a10.txt" \
  && ok "(d) P10-ten_² and P10-ten_한 folders present, stdout ASCII-only: the retire completes, its manifest's saved_files names .claude/retired/P10-ten_2, the output lists only P10-ten and P10-ten_2, in name order" \
  || bad "a folder name the engine did not make -- rc=$rt_rc saved_files=[$rt_sv10] $(tail -6 "$RTW/a10.txt")"
echo "retire test runtime: $(( $(date +%s) - rt_t0 ))s"

# ---------------------------------------------------------------------------
echo "== Test 58: phase archive retires a leased worktree phase in a linked multi-repo checkout (P130-3g), two checkouts against one local fake sikstack -- from the default checkout (the holder's parent) and from inside the phase checkout (handed to the default checkout): the set gone, the branches with commits kept, notes.local saved byte-equal, and in one batch under the parent's id the lease released and the phase moved to archived/ in sikstack; the archive's lines name no local path that is not on disk (the archived folder only as sikstack's); a checkout that is neither the holder nor its parent is refused naming --lost, nothing sent =="
rc_t0=$(date +%s)
newtmp RCW; RCW=$(cd "$RCW" && pwd -P); RCX="$RCW/xdg"; RCH="$RCW/host"
rc() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$RCX" python3 "$ENG" "$@" ) 2>&1; }
# rc_file <rel>: sikstack's copy of a file ("" when it holds none); rc_lease <P>: the active phase's holder, none, or gone.
rc_file() { fake_get "$RCS" "/_fake/file?path=$1"; }
rc_lease() { rc_file "works/phases/active/$1/phase.json" | python3 -c 'import json, sys
t = sys.stdin.read()
print((((json.loads(t).get("execution") or {}).get("lease") or {}).get("checkout") or "none") if t.strip() else "gone")'; }
rc_one() { [ "$(git -C "$1" worktree list | grep -c '')" = 1 ]; }
{ mkdir -p "$RCH/alpha" && git -C "$RCH/alpha" init -q && git -C "$RCH/alpha" commit -q --allow-empty -m start \
  && mkhost "$RCH" && rc "$RCH" repo add alpha && rc "$RCH" init \
  && rc "$RCH" phase new --phase P1 --name One --objective one && rc "$RCH" phase new --phase P2 --name Two --objective two \
  && rc "$RCH" phase new --phase P3 --name Three --objective three \
  && git -C "$RCH/.sikstack" add -A && git -C "$RCH/.sikstack" commit -qm install && printf '/notes.local\n' >> "$RCH/.git/info/exclude"; } > "$RCW/setup.txt" 2>&1 \
  || bad "linked retire probe: setup failed -- $(tail -3 "$RCW/setup.txt")"
RCK="rt-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$RCK" > "$RCW/key"; chmod 600 "$RCW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$RCW/fake" --port-file "$RCW/port" --key-file "$RCW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$RCW/fake.txt" 2>&1 &
RC_PID=$!
for _ in $(seq 1 100); do [ -s "$RCW/port" ] && break; sleep 0.1; done
RCS="http://127.0.0.1:$(cat "$RCW/port" 2>/dev/null)"
printf '%s\n' "$RCK" | rc "$RCH" link "$RCS/projects/proj-1" --paste-key > "$RCW/link.txt" || bad "linked retire probe: link failed -- $(tail -2 "$RCW/link.txt")"
rc_id=$(sed -n 's/^checkout = "\(.*\)"$/\1/p' "$RCH/.sikstack/config.toml")
# rc_start <P> <slug>: the leased set, a commit in its host worktree and in alpha's, an ignored notes.local in the host worktree.
rc_start() {
  rc "$RCH" worktree start "$1" --host-branch "feat/$2" --repo "alpha=feat/$2" --repo-base alpha=main > "$RCW/start-$1.txt" \
    && _w="$RCH/.claude/worktrees/$1-$2" && printf 'w\n' > "$_w/alpha/w.txt" && git -C "$_w/alpha" add w.txt && git -C "$_w/alpha" commit -qm "feat: w" \
    && printf 'h\n' > "$_w/h.txt" && git -C "$_w" add h.txt && git -C "$_w" commit -qm "chore: h" && printf 'keep-me %s\n' "$1" > "$_w/notes.local" \
    && cp "$_w/notes.local" "$RCW/expect-$1" || bad "linked retire probe: the set of $1 was not cut -- $(tail -3 "$RCW/start-$1.txt")"
}
# rc_paths <output>: every path a line names as on this disk (the archived line's and the saved line's), each that is missing.
rc_paths() { sed -n -e 's/^archived phase [^:]*: \(.*\)$/\1/p' -e 's/^saved [0-9]* ignored, worktree-only path(s) to \([^,]*\),.*/\1/p' "$1" \
  | tr ' ' '\n' | grep -E '^(/|\.sikstack/)' | while read -r p; do p=${p%,}; p=${p%;}; case "$p" in /*) [ -e "$p" ] ;; *) [ -e "$RCH/$p" ] ;; esac || echo "missing:$p"; done; }
# rc_check <P> <slug> <output> <mark>: the end state of a retire; "ok" or what is wrong.
rc_check() {
  _w="$RCH/.claude/worktrees/$1-$2"; _b="feat/$2"; _bad=""; set -- "$1" "$3" "$4"
  _arc=$(sed -n "s/^archived phase $1: sikstack holds it at \(works\/phases\/archived\/[^ ]*\)\/, off this disk .*cold fetch $1$/\1/p" "$2")
  [ -n "$_arc" ] || _bad="$_bad [no sikstack archived line]"
  [ -n "$_arc" ] && [ -z "$(rc_file "$_arc/phase.json")" ] && _bad="$_bad [sikstack holds no $_arc/phase.json]"
  [ -n "$_arc" ] && rc_file "$_arc/phase.json" | grep -q '"execution"' && _bad="$_bad [the archived record keeps its execution block]"
  [ -n "$_arc" ] && [ -e "$RCH/.sikstack/$_arc" ] && _bad="$_bad [the archived folder is still on disk]"
  [ "$(rc_lease "$1")" = gone ] || _bad="$_bad [sikstack's active $1: $(rc_lease "$1")]"
  [ -e "$_w" ] && _bad="$_bad [the set's folder is still there]"
  rc_one "$RCH" && rc_one "$RCH/alpha" && rc_one "$RCH/.sikstack" || _bad="$_bad [a worktree is left]"
  [ -n "$(git -C "$RCH/alpha" branch --list "$_b")" ] && [ -n "$(git -C "$RCH" branch --list "$_b")" ] || _bad="$_bad [a branch with a commit is gone]"
  [ -z "$(git -C "$RCH/.sikstack" branch --list "phase/$1*")" ] || _bad="$_bad [the phase branch is left]"
  cmp -s "$RCW/expect-$1" "$RCH/.claude/retired/$(basename "$_w")/notes.local" || _bad="$_bad [notes.local not saved byte-equal]"
  grep -q "^lease released: $rc_id.$1 held it" "$2" || _bad="$_bad [no lease line]"
  grep -q '\.sikstack/works/phases/archived' "$2" && _bad="$_bad [a local archived path is named]"
  _miss=$(rc_paths "$2"); [ -z "$_miss" ] || _bad="$_bad [$_miss]"
  _c=$(fake_commits "$RCW" "$3"); [ "$(printf '%s\n' "$_c" | grep -c "^200 $rc_id phase archive $1 --force | ")" = 1 ] && [ "$(printf '%s\n' "$_c" | grep -c '^200 ')" = 1 ] \
    || _bad="$_bad [commits: $(printf '%s\n' "$_c" | cut -c1-200 | tr '\n' ';')]"
  rc "$RCH" next | grep -qE "(^|[^A-Za-z0-9])$1([^0-9]|\$)" && _bad="$_bad [next still lists $1]"
  echo "${_bad:-ok}"
}
# (1) from the default checkout, the holder's parent.
rc_start P1 one; rc_m=$(fake_mark "$RCW")
rc "$RCH" phase archive P1 --force > "$RCW/a1.txt"; rc_rc=$?
rc_r=$(rc_check P1 one "$RCW/a1.txt" "$rc_m")
[ "$rc_rc" = 0 ] && [ "$rc_r" = ok ] && rc "$RCH" check > /dev/null \
  && ok "phase archive P1 --force from the default checkout retires the leased set: worktrees gone, feat/one kept in the host and alpha (a commit each), the phase branch deleted, notes.local saved byte-equal; one batch under this checkout's id releases the lease and moves P1 to archived/ in sikstack (off this disk, the line naming sikstack's path and cold fetch); every path its lines name as on this disk exists; check passes" \
  || bad "the linked retire from the parent -- rc=$rc_rc $rc_r $(tail -8 "$RCW/a1.txt")"
# (2) from inside the phase checkout: handed to the default checkout, so the batch is the parent's.
rc_start P2 two; rc_m=$(fake_mark "$RCW")
rc "$RCH/.claude/worktrees/P2-two" phase archive P2 --force > "$RCW/a2.txt"; rc_rc=$?
rc_r=$(rc_check P2 two "$RCW/a2.txt" "$rc_m")
[ "$rc_rc" = 0 ] && [ "$rc_r" = ok ] && grep -q "^phase archive P2: it has its own worktree set, so this runs in the main host checkout, $RCH" "$RCW/a2.txt" \
  && grep -qF "leave it now (ExitWorktree (keep), or, when that is a no-op (this session cd'd in, never EnterWorktree), cd $RCH)" "$RCW/a2.txt" && ! grep -q "refused" "$RCW/a2.txt" \
  && ok "phase archive P2 --force typed in the phase checkout runs in the default checkout: the same end state, the one batch under the parent's id (none under the phase checkout's), no refusal, and the line to leave the removed folder" \
  || bad "the linked retire from inside the set -- rc=$rc_rc $rc_r $(tail -8 "$RCW/a2.txt")"
# (3) a checkout that is neither the holder nor its parent: P3 leased to another machine's checkout.
rc_race=$(python3 - "$RCH/.sikstack/works/phases/active/P3/phase.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
d["execution"] = {"mode": "parallel", "branch": "phase/P3-elsewhere", "worktree": "/Users/other/host/.claude/worktrees/x/.sikstack",
                  "host_worktree": "/Users/other/host/.claude/worktrees/x", "host_branch": "feat/elsewhere", "lease": {"checkout": "othermac-9f9f.P3", "at": "now"}}
print(json.dumps({"race": {"path": "works/phases/active/P3/phase.json", "content": json.dumps(d, indent=2) + "\n"}}))
PY
)
fake_post "$RCS" /_fake/control "$rc_race"
rc "$RCH" phase new --phase P4 --name Four --objective carrier > /dev/null; rc "$RCH" next > /dev/null  # the race lands at the first commit; the next pull brings it
rc_m=$(fake_mark "$RCW"); rc_t1=$(truth_tree "$RCH/.sikstack")
rc "$RCH" phase archive P3 --force > "$RCW/a3.txt"; rc_rc=$?
[ "$rc_rc" = 1 ] && grep -q '^phase archive refused: phase P3 is leased to checkout othermac-9f9f.P3' "$RCW/a3.txt" && grep -q 'worktree teardown P3 --lost' "$RCW/a3.txt" \
  && [ -z "$(fake_commits "$RCW" "$rc_m")" ] && [ "$rc_t1" = "$(truth_tree "$RCH/.sikstack")" ] && [ "$(rc_lease P3)" = othermac-9f9f.P3 ] \
  && ok "phase archive P3 --force from a checkout that is neither P3's holder nor its parent is refused naming the holder and worktree teardown P3 --lost; nothing is sent and the lease stays" \
  || bad "the retire from a non-parent -- rc=$rc_rc lease=$(rc_lease P3) $(cat "$RCW/a3.txt" | head -3) $(fake_commits "$RCW" "$rc_m")"
if grep -rqF "$RCK" "$RCW"/*.txt "$RCW/fake" "$RCH/.sikstack" 2>/dev/null; then bad "the workspace key leaked into a tree, the output or the request log"; fi
kill "$RC_PID" 2>/dev/null; wait "$RC_PID" 2>/dev/null
echo "linked retire test runtime: $(( $(date +%s) - rc_t0 ))s"
