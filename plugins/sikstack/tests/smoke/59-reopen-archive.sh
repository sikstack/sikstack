# tests/smoke/59-reopen-archive.sh: PR lifecycle edges across phase reopen, rotate, and archive (A108-tt: mw5g, avfv, 1rat, e3eq). Test 108.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 108: PR lifecycle edges across phase reopen, phase rotate, and phase archive -- tests/reopen_archive_test.py: phase reopen refuses state=closed PRs naming gh pr reopen and pr sync (review changes_requested consistent, _pr_open_entries keeps closed visible in next); multi-repo phase reopen after teardown recovers host_branch via wf_cold.logged_events (local and linked); in-place phase reopen inside a done-but-unlanded live worktree (single-repo, multi-repo, and linked/cloud) preserves execution and lease and resets gate/review/status while default and sibling checkouts point into it; one shared left-to-close helper holds unopened PR branches and unrecorded product files back from rotate, rotate --include-open-prs, and phase archive --all while explicit phase archive <P> keeps advice-and-archive =="
python3 "$PLUGIN/tests/reopen_archive_test.py" "$PLUGIN" && ok "reopen and archive/rotate lifecycle edges: tests/reopen_archive_test.py (its lines above)" || bad "reopen and archive/rotate lifecycle edges: tests/reopen_archive_test.py failed (its FAIL lines above)"
