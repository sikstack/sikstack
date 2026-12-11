# tests/smoke/35-find.sh: `sikstack find`, past work as record cards. Test 57.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 57: find (0.40.0) -- record cards over synthetic records (tests/find_test.py, a scratch repo, then linked to the local fake sikstack: every word at a word's start, ANDed; adjacent as typed first, then title words, then newest first; a phase card's agenda, PR merge or head sha and cold fetch line, an agenda card's phases; --versions off and on; --limit; no hit; linked with the archived phase evicted and the cache emptied, the same bytes, no commit op, no doc version fetched without --versions) =="
python3 "$PLUGIN/tests/find_test.py" "$PLUGIN" && ok "find: tests/find_test.py (its lines above)" || bad "find: tests/find_test.py failed (its FAIL lines above)"
