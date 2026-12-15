# tests/smoke/56-recipes.sh: the recipes a skill names, run as written. Test 94.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS. (keep-read, the code reader's copy into a phase,
# runs in Test 56: tests/repro_copy_test.py.)

# ---------------------------------------------------------------------------
echo "== Test 94: a contract: return's save and restore -- tests/contract_patch_test.py runs the sikstack-adapter contract-patch command do-whole-phase's reference/ground.md names, as written, in a scratch repo: a modified, deleted, binary, untracked, staged-new and spaced file saved in contract.patch and restored to HEAD while the files it did not name keep their bytes and index state, the patch applied back byte for byte; a second run writes nothing; a taken name goes to contract-2.patch; a path outside the repo exits 2; symlinks acted on as named; the state table (a path HEAD has and one it lacks, by every index and tree state, renames with a shim, copies, git rm and rm --cached, a file like someone else's, a sparse file, a case-drifted name) each restored with git status empty after, the rest untouched and its patch rebuilding the named paths on a clean HEAD, half of an exact staged move refused with nothing written, and a restore left short exiting 1 =="
python3 "$PLUGIN/tests/contract_patch_test.py" "$PLUGIN" && ok "the contract patch: tests/contract_patch_test.py (its lines above)" || bad "the contract patch: tests/contract_patch_test.py failed (its FAIL lines above)"
