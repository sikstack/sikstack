# tests/smoke/65-run-agent.sh: one agent run, headless, on agy or the other tool, and the steps that start one. Tests 114, 115.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 114: run-agent -- tests/run_agent_test.py runs sikstack-adapter run-agent on toy repos against a fake agy and a fake claude: a reader's clone (no .sikstack/, no .env, no remote; at a head, or the working tree), a finished file and its probes handed over, a design agent in its real folder, every way a run cannot work told in one reason= line with nothing at --out, the time limit and SIGTERM ending a tool's own child and removing the run's folder, and the cross-reviewer's tools, fallback and skips from both adapters"
python3 "$PLUGIN/tests/run_agent_test.py" "$PLUGIN" && ok "run-agent: tests/run_agent_test.py (its lines above)" || bad "run-agent: tests/run_agent_test.py failed (its FAIL lines above)"

# ---------------------------------------------------------------------------
echo "== Test 115: the steps that dispatch the reader, the critic, the drafter and the cross-reviewer -- tests/agent_steps_test.py reads each command from its skill page and runs it as written, twice, in a scratch workspace from both adapters against the fakes of Test 114: a phase's read and cross-review and the plan's, each kept by keep-read, a skip kept as its one line, read-code's working tree, a design slice's draft, critique and answer, a role turned off, a critic that fails; then where the pages place the cross-review, and that no page offers a model that runs only when named"
python3 "$PLUGIN/tests/agent_steps_test.py" "$PLUGIN" && ok "the agents' steps: tests/agent_steps_test.py (its lines above)" || bad "the agents' steps: tests/agent_steps_test.py failed (its FAIL lines above)"
