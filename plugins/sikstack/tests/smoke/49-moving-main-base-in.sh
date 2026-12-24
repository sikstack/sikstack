# tests/smoke/49-moving-main-base-in.sh: pr base-in runs the repo's fast check after a real merge. Test mm2.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test mm2: pr base-in runs the repo's fast check after a real merge (tests/base_in_checks_test.py, scratch repos with a local bare origin: a recorded check prints checks=pass and where it ran, in the checkout and in a temporary worktree before its removal; a failing one checks=failed with its exit and output tail, exit 1, the merge kept; none recorded one checks=due line naming the rules files; up-to-date, fast-forward, renumbered and the land's settle run none; in a checkout linked to the local fake sikstack a second engine command run by the check itself is not held by base-in's lock, and a conflict or a batch that does not land runs no check; repo check records, replaces and reads it on single- and multi-repo hosts, check validates it; the engine at the merge-base with origin/main reads the key with a warning only) =="
python3 "$PLUGIN/tests/base_in_checks_test.py" "$PLUGIN" && ok "base-in's fast check: tests/base_in_checks_test.py (its lines above)" || bad "base-in's fast check: tests/base_in_checks_test.py failed (its FAIL lines above)"
