# tests/smoke/57-ci-read.sh: the close's CI read right after a Ready flip, and of a tip with no run (wf_ci.pr_ci). Test 102.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS. (The close's CI reads without a flip run in
# Test 66: tests/land_ci_test.py.)

# ---------------------------------------------------------------------------
echo "== Test 102: right after a Ready flip, the close's CI read waits for a run after the flip -- tests/ready_flip_ci_test.py, pr_ci in-process against a stub gh: only the draft run's checks listed reads pending, naming the flip and when the stop clears (10 min after it); the Ready run listed but not completed reads pending; completed, green; with no run after the flip, green 10 min after it; a cancelled draft run reads pending while the run that cancelled it runs, red with none; no recorded ready_at, a PR that opened Ready and a tip with no Actions run read as before; a gh error or no timeline reads unknown; and a tip with no run: none at once when no workflow file at its tip, its base or the default branch can start one, waiting for whatever cannot be told, the Ready flip counted only when a file names ready_for_review, and a run listed within a minute of the flip found by the same read =="
python3 "$PLUGIN/tests/ready_flip_ci_test.py" "$PLUGIN" && ok "the Ready flip's CI read: tests/ready_flip_ci_test.py (its lines above)" || bad "the Ready flip's CI read: tests/ready_flip_ci_test.py failed (its FAIL lines above)"
