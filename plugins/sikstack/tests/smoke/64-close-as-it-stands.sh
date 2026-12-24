# tests/smoke/64-close-as-it-stands.sh: a phase the operator ends before its work or its review is done. Test 113.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 113: a phase closed as it stands -- tests/close_as_it_stands_test.py: phase archive <P> --force --words stores the operator's words byte for byte with what was not done and each unmerged branch, records no pass and no cleared gate, and touches no origin and no pull request; --words is refused empty, without --force and with --all, nothing written; the same from a worktree set (typed in it or in the main checkout; a refusal's rerun line carries the words) and in a linked checkout, on its default stream and in a worktree phase; find shows the phase by the words, phase restore keeps them in its event; on its agenda only a phase archived after a pass reads done =="
python3 "$PLUGIN/tests/close_as_it_stands_test.py" "$PLUGIN" && ok "a phase closed as it stands: tests/close_as_it_stands_test.py (its lines above)" || bad "a phase closed as it stands: tests/close_as_it_stands_test.py failed (its FAIL lines above)"
