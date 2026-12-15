# tests/smoke/50-review-fix-split.sh: fixes made inside the review, one commit per class. Test 90.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 90: fixes inside the review split into one commit per class -- tests/review_fix_split_test.py, a scratch repo: two classes fixed in one file plus a new file by the recipe review-phase's reference/rounds.md names (its commands read from it), one commit each holding one class, the last tree the tree the reader read (git diff HEAD empty), the record not holding while the fix slices are todo and holding once they are finished, and the fix read, named as rounds.md names it (with or without its head, or per repo), refusing an agenda ruling with no words on a fix's own line"
python3 "$PLUGIN/tests/review_fix_split_test.py" "$PLUGIN" && ok "fixes inside the review, one commit per class: tests/review_fix_split_test.py (its lines above)" || bad "fixes inside the review, one commit per class: tests/review_fix_split_test.py failed (its FAIL lines above)"
