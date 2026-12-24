# tests/smoke/54-slice-dropped.sh: a slice that ends dropped, short --depends-on ids, and the guard's rm -rf reader of a
# ${NAME:-word} default (P156). Tests 100, 101.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 100: a slice can end dropped, with a note, and --depends-on takes the bare suffix -- tests/slice_dropped_test.py: slice new --depends-on S1 and slice deps --depends-on S1 --depends-on S2 store full ids; dropped without --note (or --note with another status) is refused, nothing written; dropped --note stores the note as outcome; phase rounds drops it, a slice depending on it is ready, ## Slices and backlog.md show it with the note, check passes; a finding ruled fix by a dropped fix slice is refused, the pass and close --dry-run accept slices each done or dropped, and the pass is refused while any other slice is open, naming it (close at stop=pass), nothing written; check names an unknown status; the meter counts it neither finished nor open =="
python3 "$PLUGIN/tests/slice_dropped_test.py" "$PLUGIN" && ok "a dropped slice and short dependency ids: tests/slice_dropped_test.py (its lines above)" || bad "a dropped slice and short dependency ids: tests/slice_dropped_test.py failed (its FAIL lines above)"

# ---------------------------------------------------------------------------
echo "== Test 101: the guard's rm -rf reader reads \${NAME:-word} as the shell does -- tests/guard_rm_default_test.py: from a session folder inside a temp folder, rm -rf \"\${HOME:-/tmp}/x\", a default of a name the guard does not know, \${#HOME}, \${HOME/a/b} and \$1 are denied (never read as a relative path); a default whose known value or own empty value is a temp folder passes, as do the forms Test 29b passes =="
python3 "$PLUGIN/tests/guard_rm_default_test.py" "$PLUGIN" && ok "the guard's rm -rf reader of a default: tests/guard_rm_default_test.py (its lines above)" || bad "the guard's rm -rf reader of a default: tests/guard_rm_default_test.py failed (its FAIL lines above)"
