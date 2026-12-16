# tests/smoke/49-moving-main-merge.sh: the close makes a worktree phase's merge in the default checkout (runs
# close_merge_generated_test.py). Test mm3.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test mm3: the close makes the merge -- close <P> in the default checkout, the phase branch not merged, restores each changed generated works/ file (and a raised engine stamp) from HEAD and sets aside its own uncommitted event lines (put back after), takes pull --ff-only with an upstream, merges the branch itself (one merge commit, no backlog commit before it) and walks on to close=done; a dirty authored file, a staged file or an untracked one the merge touches, another branch, a GATE CLOSED, no committed pass on the branch, a PR not past land or another merge in progress each stops naming it, nothing touched; after a stop the pass a phase holds prints done (tests/close_merge_generated_test.py) =="
python3 "$PLUGIN/tests/close_merge_generated_test.py" "$PLUGIN" && ok "the close makes the merge: tests/close_merge_generated_test.py (its lines above)" || bad "the close makes the merge: tests/close_merge_generated_test.py failed (its FAIL lines above)"
