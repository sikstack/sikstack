# tests/smoke/51-default-refresh.sh: the default checkout's refresh from a phase stream, detached and coalesced. Test 91.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 91: a stream command never waits on the default checkout (tests/default_refresh_test.py: the refresher against a stub engine -- detached, coalesced, bounded, its lock freed by the kernel, the foreground switch, a gone root; then the engine on the shipped clock, linked to the local fake sikstack and in a local multi-repo host -- worktree start's wait lines and no refresh from its join, next and slice status with the default checkout's lock held, at most two refreshers for ten commands, the default backlog following with nothing run there, no network in the refresh) =="
( unset SIKSTACK_REFRESH_SYNC; python3 "$PLUGIN/tests/default_refresh_test.py" "$PLUGIN" ) \
  && ok "default refresh: tests/default_refresh_test.py (its lines above)" || bad "default refresh: tests/default_refresh_test.py failed (its FAIL lines above)"
