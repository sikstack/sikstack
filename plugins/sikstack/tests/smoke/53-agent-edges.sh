# tests/smoke/53-agent-edges.sh: the agent-side edges (tests/agent_edges_test.py). Test 99.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 99: the agent-side edges -- tests/agent_edges_test.py: the one scratch form (a detached worktree at <tmp>/sikstack-<P>-XXXXXX holding a scratch install, a plugin copy, a clone and a multi-repo host, removed by git worktree remove --force with nothing left), every shipped text naming mktemp points to it and the guard passes it for the executor class on macOS and Linux temp roots; the hold leads with the bare command for a passed phase's own piped PR call; route's grounding advice= for a decomposition naming no grounding read, its promise advice= for an implementation or fix plan lacking ## Promise (both harnesses), and its branch_ lines for a checkout's changed agent text =="
python3 "$PLUGIN/tests/agent_edges_test.py" "$PLUGIN" && ok "the agent-side edges: tests/agent_edges_test.py (its lines above)" || bad "the agent-side edges: tests/agent_edges_test.py failed (its FAIL lines above)"
