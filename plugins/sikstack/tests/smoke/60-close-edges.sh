# tests/smoke/60-close-edges.sh: close, CI pending details, land stops, post-accept order and cleanup ff. Test 109.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 109: close edges -- tests/close_edges_test.py, tests/close_scope_test.py, and tests/store_ref_test.py against scratch repos and stub gh: close --help names both Ready-flip reads and close's ci stop prints every non-empty pending detail; every land stop lists landed; close's reread keeps exact MATCH when base has not moved and states pass-first order when base moved ahead; close fast-forwards a clean default checkout on <default> (--ff-only) before git branch -d; multi-repo close scope, pre-merge solo landing verification, removed-worktree R0/R1 and store-ref isolation, ref-only fetch hints, and stacked --base re-record =="
python3 "$PLUGIN/tests/close_edges_test.py" "$PLUGIN" && ok "close edges: tests/close_edges_test.py (its lines above)" || bad "close edges: tests/close_edges_test.py failed (its FAIL lines above)"
python3 "$PLUGIN/tests/close_scope_test.py" "$PLUGIN" && ok "close scope: tests/close_scope_test.py (its lines above)" || bad "close scope: tests/close_scope_test.py failed (its FAIL lines above)"
python3 "$PLUGIN/tests/store_ref_test.py" "$PLUGIN" && ok "store ref: tests/store_ref_test.py (its lines above)" || bad "store ref: tests/store_ref_test.py failed (its FAIL lines above)"
