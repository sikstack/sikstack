# tests/smoke/58-review-resume.sh: a review's fix slices are the orchestrator's to dispatch (P158). Test 107.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 107: a review's fix slices are the orchestrator's to dispatch -- slice new --cut-by P1.REVIEW records the review as slice.json's source, provenance only (a slice that is not a review refused, nothing written); with P1.REVIEW in_progress every todo fix slice, cut with --cut-by or without, gets one line, the same from next --card and next's next_action=, with no plan.md and with it: wait while the review's span runs, else the round is the orchestrator's (rounds.md's *After the hand-back* if it returned, *A lost review* if not, both sections of rounds.md, named and not restated), never slice finish or a dispatch; with spans known a running span says wait and none says the round is yours; a second read prints the same and writes nothing; once review --verdict changes_requested is recorded, the slice is a plain slice start and dispatch from its plan.md =="
newtmp RRS; RRH="$RRS/h"; rr_bad=""; RRP="$RRH/.sikstack/works/phases/active/P1/slices"; RRF="$RRP/P1.F2"
rr() { ( cd "$RRH" && python3 "$ENG" "$@" 2>&1 ); }
rrsig() { find "$RRH/.sikstack/works" -type f | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done | sha_stdin; }
RRLINE="if P1.REVIEW's span still runs, wait for its notification; else the round is yours, by review-phase's rounds.md: *After the hand-back* if P1.REVIEW returned (the todo fix slices P1.REVIEW's result.md's fixes names), *A lost review* if it did not"
rrsame() {  # $1 card, $2 next: both print the round's one line, the same, for the pointer's slice $3; the line points
  # to rounds.md's *After the hand-back* and *A lost review* by name and restates none of their steps
  printf '%s\n' "$1" | grep -qxF "next action: $RRLINE" && printf '%s\n' "$2" | grep -qxF "next_action=$RRLINE" \
    && printf '%s\n' "$2" | grep -qx "current_slice=$3" \
    && printf '%s\n' "$2" | grep '^next_action=' | grep -qF '*After the hand-back*' \
    && printf '%s\n' "$2" | grep '^next_action=' | grep -qF '*A lost review*' \
    && ! printf '%s\n' "$1" "$2" | grep -q -e 'slice finish P1.F' -e 'reverse --check' -e 'fix.patch' -e 'dispatch' -e 'git ' -e 'closing run' -e 'Resume'
}
mkhost "$RRH" >/dev/null 2>&1 && rr phase new --phase P1 --name toy --objective toy >/dev/null && rr slice status P1.DECOMP done >/dev/null \
  && rr slice start P1.REVIEW >/dev/null && rr slice new --phase P1 --slice P1.F1 --name fix --kind fix >/dev/null \
  && printf '# P1.F1\n' > "$RRP/P1.F1/plan.md" || rr_bad="$rr_bad [setup]"
# (1) the orchestrator cut it (no --cut-by: the waived gate's "fix them", or the wording precheck's) beside the running review
c0=$(rr next --card); n0=$(rr next); rrsame "$c0" "$n0" P1.F1 || rr_bad="$rr_bad [1: $c0 // $n0]"
# (2) --cut-by names no review slice: refused, nothing written
s_bad=$(rrsig); o_bad=$(rr slice new --phase P1 --slice P1.F9 --name x --kind fix --cut-by P1.F1); rc_bad=$?
[ "$rc_bad" -ne 0 ] && printf '%s\n' "$o_bad" | grep -q 'is not a review slice of P1; nothing was written' && [ "$(rrsig)" = "$s_bad" ] \
  && [ ! -d "$RRP/P1.F9" ] || rr_bad="$rr_bad [2: $rc_bad $o_bad]"
# (3) the review cut P1.F2 (--cut-by, ordered first) and no plan.md yet: its source names the review, the line is the same
rr slice new --phase P1 --slice P1.F2 --name fix --kind fix --order 5 --cut-by P1.REVIEW >/dev/null || rr_bad="$rr_bad [3: slice new]"
[ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["source"])' "$RRF/slice.json")" = "{'type': 'review', 'id': 'P1.REVIEW'}" ] \
  && [ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["source"])' "$RRP/P1.F1/slice.json")" = "{'type': 'manual', 'id': None}" ] \
  || rr_bad="$rr_bad [3: source]"
c3=$(rr next --card); n3=$(rr next); rrsame "$c3" "$n3" P1.F2 || rr_bad="$rr_bad [3: $c3 // $n3]"
# (4) its plan.md written: the same, and a second read prints the same and no read wrote state
printf '# P1.F2\n\nIts cases: the probe.\n' > "$RRF/plan.md"
s0=$(rrsig); c1=$(rr next --card); n1=$(rr next); s1=$(rrsig)
rrsame "$c1" "$n1" P1.F2 || rr_bad="$rr_bad [4: $c1 // $n1]"
c2=$(rr next --card); n2=$(rr next); s2=$(rrsig)
[ "$c1" = "$c2" ] && [ "$n1" = "$n2" ] && [ "$s0" = "$s1" ] && [ "$s1" = "$s2" ] || rr_bad="$rr_bad [4: a read changed: $c2 // $n2]"
# (5) the two sections the line names are rounds.md's
grep -qF '**After the hand-back**' "$PLUGIN/skills/review-phase/reference/rounds.md" \
  && grep -qF '**A lost review.**' "$PLUGIN/skills/review-phase/reference/rounds.md" || rr_bad="$rr_bad [5: a section the line names is not in rounds.md]"
# (7) spans known (the adapter's compact-resume): a running span says wait, never dispatch; none says the round is yours
sp=$(cd "$RRH" && python3 -c '
import sys; sys.path.insert(0, sys.argv[1]); from wf_card import review_line
ph = {"slices": [{"id": "P1.REVIEW", "kind": "review", "status": "in_progress"}]}
fx = {"id": "P1.F2", "kind": "fix", "status": "todo", "source": {"type": "review", "id": "P1.REVIEW"}}
print(review_line(ph, fx, [{"agent": "slice-executor", "description": "P1.REVIEW"}])); print(review_line(ph, fx, []))
print(review_line({"slices": [{"id": "P1.REVIEW", "kind": "review", "status": "changes_requested"}]}, fx, None))' "$(dirname "$ENG")" 2>&1)
[ "$(printf '%s\n' "$sp" | sed -n 1p)" = "P1.REVIEW is in_progress and an executor is running (see spans): wait for its notification, never dispatch a fix slice or re-dispatch" ] \
  && [ "$(printf '%s\n' "$sp" | sed -n 2p)" = "P1.REVIEW is in_progress and no span runs: ${RRLINE#*else }" ] \
  && [ "$(printf '%s\n' "$sp" | sed -n 3p)" = "None" ] || rr_bad="$rr_bad [7: $sp]"
# (8) the review returned and the orchestrator recorded its verdict: the slice is a plain dispatch from its plan.md
rr review P1 --verdict changes_requested >/dev/null; c5=$(rr next --card); n5=$(rr next)
[ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["status"])' "$RRP/P1.REVIEW/slice.json")" = changes_requested ] \
  && printf '%s\n' "$c5" | grep -q "^next action: slice start P1.F2, then dispatch from plan.md's ## Dispatch" \
  && ! printf '%s\n' "$c5" "$n5" | grep -q -e 'the round is yours' -e 'slice finish P1.F2' -e 'next_action=' || rr_bad="$rr_bad [8: $c5 // $n5]"
[ -z "$rr_bad" ] && ok "every todo fix slice beside a running review gets one line, the same from next --card and next, with or without --cut-by and with or without its plan.md: wait while its span runs, else the round is the orchestrator's, by two sections rounds.md has; a running span says wait; once changes_requested is recorded, slice start and dispatch from plan.md; --cut-by a non-review refused; reads write nothing" \
  || bad "a review's fix slices beside its run:$rr_bad"
