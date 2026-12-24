# tests/smoke/08-nested-multi-repo.sh: nested and multi-repo hosts. Tests 14 17 105 105b.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 14: P28 nested engine -- .sikstack/.agentic-nested.json: host anchors, host-side phase scope, the paired worktree lifecycle (0.10.0: no detached pair), the convention gate, a malformed marker fails validate =="
# A host repo with one product commit and its workspace made by `sikstack init` at host/.sikstack/, its marker
# rewritten below. Every command runs from the host root, the way a session does.
newtmp NS
NH="$NS/host"
mkhost "$NH" && ( cd "$NH" && mkdir -p src && printf 'print("host")\n' > src/app.py && git add src >/dev/null 2>&1 \
       && git commit -qm "host baseline" >/dev/null 2>&1 ) \
  || bad "nested probe: could not build the host + .sikstack/ fixture"
cat > "$NH/.sikstack/.agentic-nested.json" <<'NESTED'
{"schema": 1, "host_root": "..",
 "commit_convention": {"inferred": "type(scope): summary", "confirmed": false, "text": null, "coauthor_trailers": "unknown"},
 "renames": {"skills": {}, "agents": {"design-drafter": "wf-design-drafter"}}}
NESTED
nw() { ( cd "$NH" && python3 "$(wf_entry "$1")" "$@" ); }
{ nw check && nw phase new --phase P1 --name "Nested probe" --objective "probe the host"; } >/dev/null 2>&1 \
  || bad "nested probe: rebuild / phase new failed"
host_head=$( cd "$NH" && git rev-parse HEAD )
if python3 - "$NH/.sikstack/works/phases/active/P1/phase.json" "$host_head" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
assert data.get("host_anchors") == {"created": sys.argv[2]}, data.get("host_anchors")
PY
then ok "phase new records host_anchors.created = the host HEAD in phase.json"; else bad "phase.json carries no host anchor equal to the host HEAD"; fi
# The host's own docs/ is product; an untracked file inside the nested repo is not.
mkdir -p "$NH/docs" && printf 'guide\n' > "$NH/docs/guide.md" && printf 'print("feature")\n' > "$NH/src/feature.py"
( cd "$NH" && git add src docs >/dev/null 2>&1 && git commit -qm "product change" >/dev/null 2>&1 ) || bad "nested probe: could not commit the product change"
printf 'scratch\n' > "$NH/.sikstack/scratch.txt"
scope_out=$(nw phase scope P1 2>&1); scope_rc=$?
[ "$scope_rc" -eq 0 ] && printf '%s\n' "$scope_out" | grep -q "^mode=nested$" \
  && printf '%s\n' "$scope_out" | grep -q "^base=$host_head (" \
  && printf '%s\n' "$scope_out" | grep -qx "  A src/feature.py" && printf '%s\n' "$scope_out" | grep -qx "  A docs/guide.md" \
  && ! printf '%s\n' "$scope_out" | grep -qE "^  [AMDR] (\.sikstack/|src/app.py)" \
  && ok "phase scope reads the host repo from the anchor: the product commit's files (the host's docs/ included), nothing under .sikstack/" \
  || bad "nested phase scope did not read the host boundary (rc=$scope_rc) -- $scope_out"
printf '%s\n' "$scope_out" | grep -qx "pathspec=. ':(exclude).sikstack'" && [ "$(nw phase scope --pathspec 2>&1)" = "pathspec=. ':(exclude).sikstack'" ] \
  && ok "nested phase scope and phase scope --pathspec print the host pathspec: the .sikstack/ folder excluded, the host's docs/ kept" \
  || bad "nested pathspec= line missing or wrong -- $scope_out"
ps_out=$(nw worktree start P1 2>&1); ps_rc=$?
[ "$ps_rc" -ne 0 ] && printf '%s\n' "$ps_out" | grep -q "^worktree start in a nested install needs --host-branch <name>" \
  && ! grep -q '"execution"' "$NH/.sikstack/works/phases/active/P1/phase.json" \
  && ok "nested worktree start without --host-branch refuses and writes nothing" || bad "nested worktree start did not refuse a missing --host-branch (rc=$ps_rc) -- $ps_out"
nx=$(nw next 2>&1)
printf '%s\n' "$nx" | grep -qF 'commit_style=not agreed yet -- before the first commit to this repo, agree with the operator how its commits, branches and pull requests look: offer the style recorded from this repo (type(scope): summary), or the commit skill'"'"'s (type(scope): summary); then: sikstack repo convention --confirm --text "<the style>" --trailers allowed|forbidden' \
  && [ "$(printf '%s\n' "$nx" | head -1 | cut -c1-27)" = "commit_style=not agreed yet" ] \
  && ! printf '%s\n' "$nx" | grep -qE '^nested_host=|UNCONFIRMED|host_commit_convention' \
  && printf '%s\n' "$nx" | grep -qx "slice_path=.sikstack/works/phases/active/P1/slices/P1.DECOMP" \
  && ok "single-repo next holds the first commit in plain words (commit_style=not agreed yet, the recorded style offered), with no nested_host= or UNCONFIRMED jargon, and prints host-relative paths" || bad "single-repo next's first words wrong -- $nx"
nw repo convention --confirm --text "type(scope): summary" --trailers forbidden >/dev/null 2>&1 || bad "nested probe: repo convention --confirm failed"
nx=$(nw next 2>&1)
if printf '%s\n' "$nx" | grep -qx "commit_style=agreed (Co-Authored-By trailers forbidden) -- follow it for commits, branches and pull requests; read it with: sikstack repo convention" \
    && ! printf '%s\n' "$nx" | grep -qE "not agreed|UNCONFIRMED|^nested_host=" \
    && python3 -c 'import json,sys; c=json.load(open(sys.argv[1]))["commit_convention"]; assert c["confirmed"] is True and c["text"] == "type(scope): summary" and c["inferred"] == "type(scope): summary", c' "$NH/.sikstack/.agentic-nested.json"; then
  ok "repo convention --confirm records the text and the trailer rule, and next stops flagging it"; else bad "repo convention --confirm did not flip the convention -- $nx"; fi
nw check --no-rebuild >/dev/null 2>&1 && ok "validate passes on a well-formed nested install" || bad "validate failed on a well-formed nested install -- $(nw check --no-rebuild 2>&1)"
# v61: the resume card from the host prints host-relative paths, within its 2,048 B.
card=$(nw next --card 2>&1); cr_rc=$?
[ "$cr_rc" -eq 0 ] && [ "$(printf '%s' "$card" | wc -c | tr -d ' ')" -le 2048 ] && printf '%s\n' "$card" | grep -qx 'phase: .sikstack/works/phases/active/P1/phase.md' \
  && printf '%s\n' "$card" | grep -qF 'commands run as `sikstack <command>`' \
  && ok "nested: next --card names host-relative paths and the nested engine command, within 2,048 B" || bad "nested next --card wrong (rc=$cr_rc): $card"
printf '{"schema": 1, "host_root": ".."' > "$NH/.sikstack/.agentic-nested.json"
val_out=$(nw check --no-rebuild 2>&1); val_rc=$?; nx_out=$(nw next 2>&1); nx_rc=$?
[ "$val_rc" -ne 0 ] && printf '%s\n' "$val_out" | grep -Fq ".agentic-nested.json: cannot be read as JSON" \
  && [ "$nx_rc" -ne 0 ] && printf '%s\n' "$nx_out" | grep -Fq ".agentic-nested.json is malformed" \
  && ok "a malformed .agentic-nested.json fails validate and stops every other command (never read as at-root mode)" \
  || bad "a malformed .agentic-nested.json passed validate or ran next (rc=$val_rc/$nx_rc) -- $val_out $nx_out"
cr_out=$(printf '{}' | nw compact-resume 2>&1); cr_rc=$?
[ "$cr_rc" -eq 0 ] && [ "$(printf '%s\n' "$cr_out" | head -1)" = "compaction=done source=compact" ] \
  && ok "a malformed marker never stops the resume hook: the adapter's compact-resume still runs and exits 0" \
  || bad "the resume hook refused on a malformed marker (rc=$cr_rc): $cr_out"
# The paired worktree lifecycle (P35): a nested phase runs in a host worktree with the nested worktree inside,
# claims its own stream, shows in the main backlog's Streams view, resumes through the compaction hook's cwd, is
# guarded at teardown and is retired nested-first, keeping the host branch. It runs last: it restores a valid
# marker (the truncated one above is the previous assertion's) and commits the fixture's nested repo.
cat > "$NH/.sikstack/.agentic-nested.json" <<'NESTED'
{"schema": 1, "host_root": "..",
 "commit_convention": {"inferred": "type(scope): summary", "confirmed": true, "text": "type(scope): summary", "coauthor_trailers": "forbidden"},
 "renames": {"skills": {}, "agents": {"design-drafter": "wf-design-drafter"}}}
NESTED
NW="$NH/.sikstack"
printf '/workflow/\n/.claude/agents/\n' >> "$NH/.git/info/exclude"
printf 'temp/\n' >> "$NW/.git/info/exclude"
( cd "$NW" && git config user.email smoke@example.invalid && git config user.name smoke && git branch -M main >/dev/null 2>&1 \
    && git add -A >/dev/null 2>&1 && git commit -qm "nested baseline" >/dev/null 2>&1 ) || bad "paired lifecycle: could not commit the nested fixture"
nw check >/dev/null 2>&1; ( cd "$NW" && git add -A >/dev/null 2>&1 && git commit -qm "rebuild" >/dev/null 2>&1 )
ps_out=$(nw worktree start P1 --host-branch feat/side 2>&1); ps_rc=$?
HWT=$(printf '%s\n' "$ps_out" | sed -n 's/^host_worktree=//p'); PBR=$(printf '%s\n' "$ps_out" | sed -n 's/^branch=//p')
if [ "$ps_rc" -eq 0 ] && [ -d "$HWT/.sikstack" ] && git -C "$NH" worktree list | grep -qF "$HWT" && git -C "$NW" worktree list | grep -qF "$HWT/.sikstack" \
    && [ -z "$(git -C "$NH" status --short)" ]; then
  ok "paired worktree start: both repos list the new worktree, <host-wt>/.sikstack exists and the host's git status is empty"
else bad "paired worktree start (rc=$ps_rc) -- $ps_out -- host status: $(git -C "$NH" status --short)"; fi
wt_next=$( cd "$HWT" && python3 "$ENG" next 2>&1 ); main_next=$(nw next 2>&1)
nw check >/dev/null 2>&1
if printf '%s\n' "$wt_next" | grep -q "^stream=phase/P1-" && ! printf '%s\n' "$main_next" | grep -q "^current_phase=P1" \
    && grep -A8 '^## Streams' "$NW/works/backlog.md" | grep -E '^\|' | grep -F 'P1' | grep -qF 'feat/side'; then
  ok "the worktree's next prints stream=phase/P1-..., the main checkout skips P1, and backlog.md's ## Streams row carries P1 with feat/side"
else bad "stream claim or Streams row wrong -- worktree: $wt_next -- main: $main_next -- $(grep -A8 '^## Streams' "$NW/works/backlog.md")"; fi
# 0.28.0: who the parallel phase waits on, where its row was read from, and stale, in next and in the Streams row.
pr_sha=$(git -C "$NW" rev-parse "$PBR" | cut -c1-7); pr_row() { grep -A8 '^## Streams' "$NW/works/backlog.md" | grep -E '^\|' | grep -F '`P1`'; }
printf '%s\n' "$main_next" | grep -qx "parallel_phases_elsewhere=P1:$PBR (waits=nobody source=$pr_sha) (not in this stream; each runs from its own branch)" \
  && pr_row | grep -qF "| nobody |" && pr_row | grep -qF "| \`$pr_sha\` |" \
  && ok "an untouched parallel phase reads waits=nobody source=<its branch commit> in the default checkout's next and Streams row" \
  || bad "the untouched parallel row -- $(printf '%s\n' "$main_next" | grep '^parallel_') -- $(pr_row)"
# v67: a state change in the worktree refreshes the main checkout's backlog, read from the worktree's files (uncommitted).
( cd "$HWT" && python3 "$ENG" slice status P1.DECOMP in_progress >/dev/null 2>&1 )
grep -F '`P1.DECOMP`' "$NW/works/backlog.md" | grep -qF '`in_progress`' && grep -qF '_Read live from its worktree `' "$NW/works/backlog.md" \
  && ok "a slice status changed in the worktree shows in the main checkout's backlog, with nothing run there" \
  || bad "the main backlog did not follow the worktree -- $(grep -F 'P1.' "$NW/works/backlog.md")"
pr_n1=$(nw next 2>&1 | grep '^parallel_phases_elsewhere='); pr_r1=$(pr_row)
touch -t 202001010000 "$HWT/.sikstack/works/phases/active/P1/slices/P1.DECOMP/"*
pr_n2=$(nw next 2>&1 | grep '^parallel_phases_elsewhere='); pr_r2=$(pr_row)
( cd "$HWT" && python3 "$ENG" slice status P1.DECOMP pending --stop-kind decision --on-words "an answer resumes it" >/dev/null 2>&1 )
pr_n3=$(nw next 2>&1 | grep '^parallel_phases_elsewhere='); pr_r3=$(pr_row)
( cd "$HWT" && python3 "$ENG" slice status P1.DECOMP in_progress >/dev/null 2>&1 )
printf '%s\n' "$pr_n1" | grep -q "^parallel_phases_elsewhere=P1:$PBR (waits=agent source=worktree) " && printf '%s\n' "$pr_r1" | grep -qF '| agent |' && printf '%s\n' "$pr_r1" | grep -qF '| worktree |' \
  && printf '%s\n' "$pr_n2" | grep -q "^parallel_phases_elsewhere=P1:$PBR (waits=agent source=worktree stale) " && printf '%s\n' "$pr_r2" | grep -qF '| agent (stale) |' \
  && printf '%s\n' "$pr_n3" | grep -q "^parallel_phases_elsewhere=P1:$PBR (waits=operator source=worktree) " && printf '%s\n' "$pr_r3" | grep -qF '| operator |' \
  && ok "a slice in_progress in the worktree reads waits=agent source=worktree (uncommitted), stale once its folder has no write for hours, and a pending stop reads waits=operator, in next and the Streams row" \
  || bad "the parallel waits/source/stale fields -- $pr_n1 / $pr_r1 / $pr_n2 / $pr_r2 / $pr_n3 / $pr_r3"
# Every status maps to who it waits on, each set by the worktree's own engine and read by the default checkout's next:
# a blocked slice or phase waits on the operator; a slice in review or with changes requested (its fix due) on an agent;
# ready or todo with nothing running and no stop on nobody.
pr_w() { nw next 2>&1 | sed -n 's/^parallel_phases_elsewhere=P1:[^ ]* (waits=\([a-z]*\)[ )].*/\1/p'; }
pr_got=""
for pr_st in blocked in_review changes_requested ready todo in_progress; do
  ( cd "$HWT" && python3 "$ENG" slice status P1.DECOMP "$pr_st" >/dev/null 2>&1 ); pr_got="$pr_got $pr_st=$(pr_w)"; done
pr_ps=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["status"])' "$HWT/.sikstack/works/phases/active/P1/phase.json")
( cd "$HWT" && python3 "$ENG" phase status P1 blocked >/dev/null 2>&1 ); pr_got="$pr_got phase-blocked=$(pr_w)"
( cd "$HWT" && python3 "$ENG" phase status P1 "$pr_ps" >/dev/null 2>&1 )
[ "$pr_got" = " blocked=operator in_review=agent changes_requested=agent ready=nobody todo=nobody in_progress=agent phase-blocked=operator" ] \
  && ok "a blocked slice or phase reads waits=operator, a slice in_review or changes_requested waits=agent, ready or todo alone waits=nobody" \
  || bad "the waits map --$pr_got"
# The map covers every status the engine defines, and stale reads a copy from a branch or sikstack (no folder) by the
# stamp every status change writes: a slice resumed now after a 6 h old start is not stale; idle 5 h by it, it is.
newtmp PRS
( cd "$NW" && python3 - "$PLUGIN/scripts" "$PRS" ) <<'PY' && ok "the waits map covers every phase and slice status; a slice copy read from a branch or sikstack is stale by its last status change, not its first start" || bad "the waits map's cover or the stale stamp"
import json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0, sys.argv[1]); import wf_model, wf_phases as s, wf_streams as w
import wf_cloud_boundary; s.COMMITTED_AT = wf_cloud_boundary.COMMITTED_AT  # bound by the engine entry in a real run
assert set(w.PARALLEL_PHASE_WAITS) == wf_model.PHASE_STATUSES and set(w.PARALLEL_SLICE_WAITS) == wf_model.SLICE_STATUSES
ago = lambda h: (datetime.now(timezone.utc) - timedelta(hours=h)).isoformat(timespec="seconds")
start = ago(6)
d = Path(sys.argv[2]) / "P1" / "slices" / "P1.S1"; d.mkdir(parents=True)
(d / "slice.json").write_text(json.dumps({"id": "P1.S1", "status": "in_progress", "started_at": start}))
s._set_slice_status(d, "pending", {"kind": "decision", "on_words": "x", "since": start}); s._set_slice_status(d, "in_progress")
resumed = json.loads((d / "slice.json").read_text())
assert resumed["started_at"] == start, resumed
assert not w.parallel_stale([resumed], None), resumed
assert w.parallel_stale([{**resumed, "status_at": ago(5)}], None)
assert w.parallel_stale([{"id": "P1.S1", "status": "in_progress", "started_at": ago(5)}], None)  # an older slice.json: started_at
PY
# The same from a real branch read: the slice resumed now after a 6 h old start, committed on the phase branch, its
# folder away from the worktree so the default checkout reads the branch -- not stale; idle 5 h by the stamp -- stale.
pr_sj="$HWT/.sikstack/works/phases/active/P1/slices/P1.DECOMP/slice.json"
pr_age() { python3 -c 'import json,sys
from datetime import datetime, timedelta, timezone
p = sys.argv[1]; d = json.load(open(p))
for k in sys.argv[2:]: d[k] = (datetime.now(timezone.utc) - timedelta(hours={"started_at": 6, "status_at": 5}[k])).isoformat(timespec="seconds")
open(p, "w").write(json.dumps(d, indent=2) + "\n")' "$pr_sj" "$@"; }
pr_branch_read() { git -C "$HWT/.sikstack" add -- works/phases/active/P1/slices/P1.DECOMP/slice.json >/dev/null 2>&1 \
  && git -C "$HWT/.sikstack" commit -qm "probe: slice record" >/dev/null 2>&1 && mv "$HWT/.sikstack/works/phases/active/P1" "$NS/pr-P1-away" \
  && nw next 2>&1 | grep '^parallel_phases_elsewhere='; mv "$NS/pr-P1-away" "$HWT/.sikstack/works/phases/active/P1"; }
pr_age started_at; pr_b1=$(pr_branch_read); pr_s1=$(git -C "$NW" rev-parse "$PBR" | cut -c1-7)
pr_age status_at; pr_b2=$(pr_branch_read); pr_s2=$(git -C "$NW" rev-parse "$PBR" | cut -c1-7)
git -C "$HWT/.sikstack" reset -q HEAD~2 >/dev/null 2>&1 || bad "the branch-read probe: could not drop its two commits"
printf '%s\n' "$pr_b1" | grep -q "^parallel_phases_elsewhere=P1:$PBR (waits=agent source=$pr_s1) " \
  && printf '%s\n' "$pr_b2" | grep -q "^parallel_phases_elsewhere=P1:$PBR (waits=agent source=$pr_s2 stale) " \
  && ok "read from its branch, a slice resumed now after a 6 h old start is not stale, and one idle 5 h by its last status change is" \
  || bad "the branch-read stale -- $pr_b1 / $pr_b2"
hook_out=$(cd "$NS" && printf '{"session_id":"t","source":"compact","cwd":"%s"}' "$HWT" | CLAUDE_PROJECT_DIR="$NH" python3 "$PLUGIN/hooks/session_start.py" 2>&1)
printf '%s\n' "$hook_out" | grep -q "^stream=phase/P1-" && printf '%s\n' "$hook_out" | grep -q "^pointer: phase P1 " \
  && ok "the plugin's SessionStart hook on a compaction, given the worktree's cwd, answers from the worktree's own .sikstack/ stream" \
  || bad "the compaction hook did not follow the worktree cwd -- $hook_out"
printf 'product\n' > "$HWT/src/side.py" && git -C "$HWT" add src/side.py >/dev/null 2>&1 && git -C "$HWT" commit -qm "side" >/dev/null 2>&1
mkdir -p "$HWT/.sikstack/temp" && printf 'note\n' > "$HWT/.sikstack/temp/note.txt"
git -C "$HWT/.sikstack" checkout -q -- . >/dev/null 2>&1   # drop the regenerated works/ files `next` rewrote
printf 'merged\n' > "$HWT/.sikstack/merged.txt" && git -C "$HWT/.sikstack" add -A >/dev/null 2>&1 && git -C "$HWT/.sikstack" commit -qm "phase work" >/dev/null 2>&1
git -C "$NW" add -A >/dev/null 2>&1 && git -C "$NW" commit -qm "regenerated works" >/dev/null 2>&1
git -C "$NW" merge --no-ff -q -m "merge phase" "$PBR" >/dev/null 2>&1 || bad "paired lifecycle: could not merge $PBR into the nested default branch"
td_out=$(nw worktree teardown P1 2>&1); td_rc=$?
[ "$td_rc" -ne 0 ] && printf '%s\n' "$td_out" | grep -qF "worktree teardown P1 refused -- nothing was removed:" \
  && printf '%s\n' "$td_out" | grep -qF "ignored, worktree-only files would be deleted" && printf '%s\n' "$td_out" | grep -qF "temp/" \
  && [ -d "$HWT/.sikstack" ] && git -C "$NH" worktree list | grep -qF "$HWT" \
  && ok "paired worktree teardown refuses first on the ignored worktree-only temp/ and removes nothing" \
  || bad "the teardown guard did not refuse (rc=$td_rc) -- $td_out"
for d in a b c; do mkdir -p "$HWT/.sikstack/tools/$d/__pycache__" && printf 'c\n' > "$HWT/.sikstack/tools/$d/__pycache__/m.pyc"; done
td_out=$(nw worktree teardown P1 --discard-ignored 2>&1); td_rc=$?
nested_at=$(printf '%s\n' "$td_out" | grep -n '^removed nested worktree' | head -1 | cut -d: -f1); host_at=$(printf '%s\n' "$td_out" | grep -n '^removed host worktree' | head -1 | cut -d: -f1)
if [ "$td_rc" -eq 0 ] && [ -n "$nested_at" ] && [ -n "$host_at" ] && [ "$nested_at" -lt "$host_at" ] && printf '%s\n' "$td_out" | grep -q "^kept host branch feat/side:" \
    && printf '%s\n' "$td_out" | grep -qxF 'discarded 3 cache(s) and generated path(s) with the worktrees: 3 __pycache__' && ! printf '%s\n' "$td_out" | grep -qF '/__pycache__' \
    && [ -n "$(git -C "$NH" branch --list feat/side)" ] && [ ! -e "$HWT" ] \
    && ! git -C "$NH" worktree list | grep -qF "$HWT" && ! git -C "$NW" worktree list | grep -qF "$HWT" \
    && ! git -C "$NH" worktree list --porcelain | grep -q '^prunable' && ! git -C "$NW" worktree list --porcelain | grep -q '^prunable' \
    && ! grep -q '"execution"' "$NW/works/phases/active/P1/phase.json" && ! nw worktree status 2>&1 | grep -q '^== P1'; then
  ok "paired worktree teardown --discard-ignored removes the nested worktree before the host worktree, counts the 3 caches it discarded in one line with no path, and keeps the host branch feat/side; it clears the execution block, so worktree status stops listing P1"
else bad "paired teardown wrong (rc=$td_rc) -- $td_out"; fi
# 0.10.0: the explain route is gone, so a phase whose intent.md still carries `## Explain` gets no detached pair:
# worktree start with no --host-branch is refused like any phase's, and writes nothing.
{ nw phase new --phase P2 --name "Old explain probe" --objective "no detached host" \
    && printf '\n## Explain\n\n- unit: document\n' >> "$NW/works/phases/active/P2/intent.md"; } >/dev/null 2>&1 || bad "no detached pair: could not create the probe phase"
hb_before=$(git -C "$NH" branch --list | wc -l | tr -d ' '); nhead_before=$(git -C "$NW" rev-parse HEAD)
ps_out=$(nw worktree start P2 2>&1); ps_rc=$?
if [ "$ps_rc" -ne 0 ] && printf '%s\n' "$ps_out" | grep -q 'worktree start in a nested install needs --host-branch <name>' \
    && ! printf '%s\n' "$ps_out" | grep -qi 'explain' && ! grep -q '"execution"' "$NW/works/phases/active/P2/phase.json" \
    && [ "$(git -C "$NH" branch --list | wc -l | tr -d ' ')" = "$hb_before" ] && [ "$(git -C "$NW" rev-parse HEAD)" = "$nhead_before" ] \
    && ! nw next 2>&1 | grep -q '^explain_unit=' && nw check --no-rebuild >/dev/null 2>&1; then
  ok "nested worktree start with no --host-branch is refused for a phase whose intent.md still has ## Explain (no detached pair, nothing written), and next prints no explain_unit= (0.10.0)"
else bad "old explain phase still gets a detached pair or an explain line (rc=$ps_rc) -- $ps_out"; fi

# ---------------------------------------------------------------------------
echo "== Test 17: multi-repo host -- init and repo add make the host (the repo registry with per-repo conventions, the repos hidden), phase scope reads each repo on its own, pr check never passes a repo with no body, and a worktree set refuses to tear down what it did not stamp and then retires clean =="
# Identity comes from the environment of one call (mr), never from a git config.
mr() { env GIT_AUTHOR_NAME=smoke GIT_AUTHOR_EMAIL=smoke@example.invalid GIT_COMMITTER_NAME=smoke GIT_COMMITTER_EMAIL=smoke@example.invalid "$@"; }
mr_repo() { mkdir -p "$1" && ( cd "$1" && mr git init -q . && mr git symbolic-ref HEAD refs/heads/main && printf '%s\n' "$2" > "$2.txt" \
  && mr git add -A && mr git commit -qm "feat: $2" ) >/dev/null 2>&1 || bad "multi-repo probe: could not build the $2 repo"; }
# A tree's listing, its non-.git file contents and every repo's HEAD and status in it: a refusal or a dry run leaves it unchanged.
mr_sig() { ( cd "$1" && find . -name .git -prune -print -o -print | LC_ALL=C sort; find . -name .git -prune -o -type f -print0 | LC_ALL=C sort -z | xargs -0 cat; \
  find . -name .git -prune -print | while read -r g; do git -C "$(dirname "$g")" rev-parse HEAD 2>&1; git -C "$(dirname "$g")" status --porcelain 2>&1; done ) | sha_stdin; }
pjget() { python3 -c 'import json,sys
d = json.load(open(sys.argv[1]))
for k in sys.argv[2].split("."): d = d[k]
print(d)' "$1" "$2"; }
# (a) a multi-repo host the way a user makes one: a folder of repos given its own git repo (one empty commit), then
# `sikstack init` there, `repo add` for each repo and `init` again, which hides the registered repos in the host's exclude.
newtmp MR; MH="$MR/host"; mr_repo "$MH/alpha" alpha; mr_repo "$MH/beta" beta
hw() { ( cd "$MH" && mr python3 "$ENG" "$@" ); }
out=$( { git -C "$MH" init -q && mr git -C "$MH" commit -q --allow-empty -m "chore: start the host history" && mkhost "$MH" \
  && hw repo add alpha && hw repo add beta && ( cd "$MH" && python3 "$ENG" init ); } 2>&1 ); rc=$?
if [ "$rc" -eq 0 ] && [ "$(git -C "$MH" rev-list --count HEAD)" = 1 ] \
    && [ -z "$(git -C "$MH" status --porcelain --untracked-files=all)" ] && grep -qx '/alpha/' "$MH/.git/info/exclude" && grep -qx '/beta/' "$MH/.git/info/exclude" && grep -qx '/.sikstack/' "$MH/.git/info/exclude" \
    && python3 -c 'import json,sys; r = json.load(open(sys.argv[1]))["repos"]; assert [x["name"] for x in r] == ["alpha", "beta"], r; assert all(not (x["commit_convention"] or {}).get("confirmed") for x in r), r' "$MH/.sikstack/.agentic-nested.json" \
    && hw check --no-rebuild >/dev/null 2>&1 && hw next 2>&1 | grep -q "^repo_conventions=.*UNCONFIRMED"; then
  ok "a multi-repo host made by init and repo add: its one empty commit, both repos registered with unconfirmed conventions, and init's second run hides them (and .sikstack/) with a clean host status"
else bad "a multi-repo host was not made by init and repo add (rc=$rc) -- $out / $(git -C "$MH" status --porcelain | head -3)"; fi
# (a2) 0.20.0 changed only a single-repo install's first words: a multi-repo host's next keeps its two host lines as they were.
mh_next=$(hw next 2>&1)
[ "$(printf '%s\n' "$mh_next" | sed -n 1p)" = "nested_host=$(cd "$MH" && pwd -P)" ] \
  && [ "$(printf '%s\n' "$mh_next" | sed -n 2p)" = 'host_commit_convention=UNCONFIRMED (inferred: nothing) -- confirm the host'"'"'s conventions (commits, branches and pull requests) with the operator before the first product commit, then: sikstack repo convention --confirm --text "<conventions>" --trailers allowed|forbidden' ] \
  && printf '%s\n' "$mh_next" | sed -n 3p | grep -q '^repo_conventions=2 ' && ! printf '%s\n' "$mh_next" | grep -q '^commit_style=' \
  && ok "a multi-repo host's next still opens with nested_host= and host_commit_convention=UNCONFIRMED, then repo_conventions=, and prints no single-repo commit_style= line" \
  || bad "a multi-repo host's next lines moved -- $(printf '%s\n' "$mh_next" | head -3)"
# (c) phase scope reads each repo on its own, from the anchor stamped at phase new.
hw phase new --phase P1 --name "Multi" --objective "probe the host" >/dev/null 2>&1 || bad "multi-repo probe: phase new failed"
printf 'one\n' > "$MH/alpha/one.txt" && mr git -C "$MH/alpha" add one.txt >/dev/null 2>&1 && mr git -C "$MH/alpha" commit -qm "feat: one" >/dev/null 2>&1 || bad "multi-repo probe: could not commit in alpha"
sc=$(hw phase scope P1 2>&1); sc_rc=$?; a_head=$(git -C "$MH/alpha" rev-parse --short HEAD)
[ "$sc_rc" -eq 0 ] && printf '%s\n' "$sc" | grep -q "^repo=alpha path=alpha/ .*head=$a_head .*commits=1$" && printf '%s\n' "$sc" | grep -qx '    A alpha/one.txt' \
  && printf '%s\n' "$sc" | grep -q "^repo=beta path=beta/ commits=0 " \
  && ok "phase scope prints one block per repo: alpha holds its commit and file, beta shows no commits" || bad "multi-repo phase scope wrong (rc=$sc_rc) -- $sc"
printf '%s\n' "$sc" | grep -qx 'repo=alpha pathspec=.' && printf '%s\n' "$sc" | grep -qx 'repo=beta pathspec=.' \
  && printf '%s\n' "$sc" | grep -qx "repo=. (host) pathspec=. ':(exclude).sikstack' ':(exclude)alpha' ':(exclude)beta'" \
  && ok "multi-repo phase scope prints one pathspec per repo and the host's, which excludes .sikstack/ and every repo folder" \
  || bad "multi-repo pathspec lines missing or wrong -- $sc"
# (c2) pr check on a multi-repo host never passes a repo with no body: alpha's lines say body=missing and warn; with no
# branch recorded and no --repo nothing is measured, which warns too.
pc_a=$(hw pr check P1 --repo alpha 2>&1); pc_a_rc=$?; pc_n=$(hw pr check P1 2>&1); pc_n_rc=$?
[ "$pc_a_rc" -eq 0 ] && printf '%s\n' "$pc_a" | grep -qx 'repo=alpha pr_check=alpha:main base=main' && printf '%s\n' "$pc_a" | grep -q '^repo=alpha body=missing (topics/pr-body-alpha.md)$' \
  && printf '%s\n' "$pc_a" | grep -qx 'pr_check=warn' && [ "$pc_n_rc" -eq 0 ] && printf '%s\n' "$pc_n" | grep -q '^pr_branches=none recorded' && printf '%s\n' "$pc_n" | grep -qx 'pr_check=warn' \
  && ok "multi-repo pr check: a repo with no topics/pr-body-<repo>.md prints repo=<name> body=missing and pr_check=warn; no recorded branch and no --repo warns too, never pass" \
  || bad "multi-repo pr check missing-body verdict wrong (rc $pc_a_rc/$pc_n_rc) -- $pc_a / $pc_n"
# (d) a worktree set: worktree start --repo cuts a worktree per repo; teardown refuses a dirty repo worktree and a hand-made one it did not stamp, then retires the set.
git -C "$MH/.sikstack" add -A >/dev/null 2>&1 && mr git -C "$MH/.sikstack" commit -qm "chore: install and create the phase" >/dev/null 2>&1 || bad "multi-repo probe: could not commit the nested repo"
ps_out=$(hw worktree start P1 --host-branch hb --repo alpha=feat/a --repo beta=feat/b --repo-base alpha=main --repo-base beta=main 2>&1); ps_rc=$?
PJ="$MH/.sikstack/works/phases/active/P1/phase.json"; WT=$(pjget "$PJ" execution.host_worktree); PB=$(pjget "$PJ" execution.branch)
wl() { git -C "$MH/alpha" worktree list; git -C "$MH/beta" worktree list; git -C "$MH" worktree list; git -C "$MH/.sikstack" worktree list; }
[ "$ps_rc" -eq 0 ] && [ -f "$WT/alpha/.git" ] && [ -f "$WT/beta/.git" ] && [ "$(pjget "$PJ" execution.repos.beta.branch)" = "feat/b" ] \
  && ok "worktree start --repo cuts a worktree per repo inside the host worktree and stamps each in execution.repos" || bad "worktree start --repo did not cut the set (rc=$ps_rc) -- $ps_out"
wl_before=$(wl); printf 'dirty\n' > "$WT/alpha/dirty.txt"
td_out=$(hw worktree teardown P1 2>&1); td_rc=$?
[ "$td_rc" -ne 0 ] && [ "$(wl)" = "$wl_before" ] && [ -f "$WT/alpha/dirty.txt" ] \
  && ok "worktree teardown refuses a repo worktree with uncommitted work and removes nothing" || bad "teardown did not refuse a dirty repo worktree (rc=$td_rc) -- $td_out"
rm -f "$WT/alpha/dirty.txt"
printf '/vendor/\n' >> "$MH/.git/info/exclude"   # hidden from the host worktree's status, so only the stamp can tell it from the set's own
mr git -C "$MH/alpha" worktree add -q --detach "$WT/vendor" >/dev/null 2>&1 && printf 'wip\n' > "$WT/vendor/wip.txt" || bad "multi-repo probe: could not make the hand-made worktree"
wl_before=$(wl); val_out=$(hw check --no-rebuild 2>&1); val_rc=$?; td_out=$(hw worktree teardown P1 --discard-ignored 2>&1); td_rc=$?
[ "$val_rc" -eq 0 ] && printf '%s\n' "$val_out" | grep -q "^warning: .*/vendor" && [ "$td_rc" -ne 0 ] && [ "$(wl)" = "$wl_before" ] && [ -f "$WT/vendor/wip.txt" ] \
  && [ "$(pjget "$PJ" execution.repos.alpha.worktree)" != None ] \
  && ok "a hand-made worktree in the host worktree: validate warns (rc 0), teardown refuses even with --discard-ignored, its uncommitted file and every worktree list untouched" \
  || bad "the hand-made worktree was not warned about and refused (validate rc=$val_rc, teardown rc=$td_rc) -- $val_out $td_out"
{ mr git -C "$MH/alpha" worktree remove --force "$WT/vendor" && printf 'b\n' > "$WT/beta/b2.txt" && mr git -C "$WT/beta" add b2.txt \
  && mr git -C "$WT/beta" commit -qm "feat: beta work" && mr git -C "$WT/.sikstack" commit -q --allow-empty -m "chore(works): slice work" \
  && mr git -C "$MH/.sikstack" merge -q --no-ff -m "merge: the phase" "$PB"; } >/dev/null 2>&1 || bad "multi-repo probe: could not integrate the set"
td_out=$(hw worktree teardown P1 --discard-ignored 2>&1); td_rc=$?
if [ "$td_rc" -eq 0 ] && [ ! -e "$WT" ] && [ -z "$(git -C "$MH/alpha" branch --list feat/a)" ] && [ -n "$(git -C "$MH/beta" branch --list feat/b)" ] \
    && [ "$(git -C "$MH/alpha" worktree list | wc -l | tr -d ' ')" = 1 ] && [ "$(git -C "$MH/beta" worktree list | wc -l | tr -d ' ')" = 1 ] \
    && ! pjget "$PJ" execution >/dev/null 2>&1 && hw check --no-rebuild >/dev/null 2>&1; then
  ok "with the hand-made worktree gone, teardown removes the repo worktrees, clears the execution block, deletes the created branch with no commits and keeps the one with a commit; validate passes"
else bad "the set did not retire cleanly (rc=$td_rc) -- $td_out"; fi
# (d2) a repo added mid-phase, from inside the set, is stamped on the phase branch only; the default stream's worktree status must still list it.
{ hw phase new --phase P2 --name "Mid" --objective "add a repo mid-phase" && git -C "$MH/.sikstack" add -A && mr git -C "$MH/.sikstack" commit -qm "chore: create the second phase" \
  && hw worktree start P2 --host-branch hb2 --repo alpha=feat/a2 --repo-base alpha=main; } >/dev/null 2>&1 || bad "multi-repo probe: could not cut the second set"
PJ2="$MH/.sikstack/works/phases/active/P2/phase.json"; WT2=$(pjget "$PJ2" execution.host_worktree)
add_out=$( cd "$WT2" && mr python3 "$ENG" worktree add-repo P2 --repo beta=feat/b2 --repo-base main 2>&1 ); add_rc=$?
st_out=$(hw worktree status 2>&1); st_rc=$?
[ "$add_rc" -eq 0 ] && ! pjget "$PJ2" execution.repos.beta >/dev/null 2>&1 && [ "$st_rc" -eq 0 ] && printf '%s\n' "$st_out" | grep -q '^  source=branch phase/P2' \
  && printf '%s\n' "$st_out" | grep -q '^  repo beta: branch=feat/b2 (created) ' \
  && ok "a repo added mid-phase (stamped on the phase branch only) is listed by the default stream's worktree status, which reads the set's repos from the branch it reports" \
  || bad "the default stream's worktree status lost the repo added mid-phase (add rc=$add_rc, status rc=$st_rc) -- $add_out $st_out"
# (e) P105: teardown discards known caches and symlinks itself. A merged set whose host and repo worktrees hold only
# ignored .pytest_cache/, .ruff_cache/, .venv/, a __pycache__/ deeper down and a `data` symlink to a folder outside, plus
# an ignored notes.local: teardown refuses naming only notes.local and changes nothing; with notes.local moved out it
# retires the set without --discard-ignored, counts what it discarded by kind and names no path, and the symlink's target and its file survive.
# P140: P135-dt's set joins them (two next-env.d.ts, tsconfig.tsbuildinfo, web/design/out/ beside web/design/next.config.ts,
# an empty site/, a site2/ of empty folders), discarded too; an out/ with no next.config.* beside it (tools/out/) and a
# folder holding only a symlink (lonely/) are unknown and refused beside notes.local.
newtmp TCD; TCH="$TCD/host"; mr_repo "$TCH/alpha" alpha
tcw() { ( cd "$TCH" && mr python3 "$ENG" "$@" 2>&1 ); }
printf '.pytest_cache/\n.ruff_cache/\n.venv/\n__pycache__/\ndata\n*.local\nnext-env.d.ts\n*.tsbuildinfo\nout/\nsite/\nsite2/\nlonely/\n' > "$TCD/ignore"
{ cp "$TCD/ignore" "$TCH/alpha/.gitignore" && mkdir -p "$TCH/alpha/web/design" && printf 'export default {}\n' > "$TCH/alpha/web/design/next.config.ts" \
  && mr git -C "$TCH/alpha" add -A && mr git -C "$TCH/alpha" commit -qm "chore: ignore" \
  && git -C "$TCH" init -q && mr git -C "$TCH" commit -q --allow-empty -m "chore: start the host history" && mkhost "$TCH" \
  && tcw repo add alpha && ( cd "$TCH" && python3 "$ENG" init ) && cat "$TCD/ignore" >> "$TCH/.git/info/exclude" \
  && tcw phase new --phase P1 --name Caches --objective x && tcw gate P1 waive --note none \
  && git -C "$TCH/.sikstack" add -A && mr git -C "$TCH/.sikstack" commit -qm "chore: the phase" \
  && tcw worktree start P1 --host-branch hb --repo alpha=feat/a --repo-base alpha=main; } >/dev/null 2>&1 || bad "teardown caches: could not build the set"
TCJ="$TCH/.sikstack/works/phases/active/P1/phase.json"; TCW=$(pjget "$TCJ" execution.host_worktree); TCB=$(pjget "$TCJ" execution.branch)
{ mr git -C "$TCW/.sikstack" commit -q --allow-empty -m "chore(works): slice work" && mr git -C "$TCH/.sikstack" merge -q --no-ff -m "merge: the phase" "$TCB"; } >/dev/null 2>&1 \
  || bad "teardown caches: could not merge the phase branch"
mkdir -p "$TCD/outside" && printf 'keep\n' > "$TCD/outside/keep.txt"
for d in "$TCW" "$TCW/alpha"; do
  mkdir -p "$d/.pytest_cache/v" "$d/.ruff_cache" "$d/.venv/bin" && printf 'c\n' > "$d/.pytest_cache/v/x" && printf 'c\n' > "$d/.ruff_cache/x" \
    && printf 'c\n' > "$d/.venv/bin/python" && ln -s "$TCD/outside" "$d/data" || bad "teardown caches: could not fill $d"
done
mkdir -p "$TCW/alpha/src/__pycache__" && printf 'c\n' > "$TCW/alpha/src/__pycache__/m.pyc" && printf 'mine\n' > "$TCW/alpha/notes.local"
{ tca="$TCW/alpha" && printf 'n\n' > "$tca/web/next-env.d.ts" && printf 'n\n' > "$tca/web/design/next-env.d.ts" && printf '{}\n' > "$tca/web/tsconfig.tsbuildinfo" \
  && mkdir -p "$tca/web/design/out/_next" "$tca/site" "$TCW/site2/a/b" "$tca/tools/out" "$TCW/lonely" && printf 'h\n' > "$tca/web/design/out/index.html" \
  && printf 'mine\n' > "$tca/tools/out/report.txt" && ln -s "$TCD/outside" "$TCW/lonely/link"; } || bad "teardown caches: could not add the Next.js set"
tc_wl() { git -C "$TCH/alpha" worktree list; git -C "$TCH" worktree list; git -C "$TCH/.sikstack" worktree list; git -C "$TCH/alpha" branch --list; git -C "$TCH" branch --list; }
tc_sig0=$(mr_sig "$TCW"); tc_wl0=$(tc_wl); tc_pj0=$(sha "$TCJ")
td_out=$(tcw worktree teardown P1); td_rc=$?; td_listed=$(printf '%s\n' "$td_out" | grep '^      /')
[ "$td_rc" -ne 0 ] && [ "$(printf '%s\n' "$td_listed" | grep -c .)" = 3 ] && printf '%s\n' "$td_listed" | grep -q '/alpha/notes\.local$' \
  && printf '%s\n' "$td_listed" | grep -q '/alpha/tools/out/$' && printf '%s\n' "$td_listed" | grep -q '/lonely/$' \
  && printf '%s\n' "$td_out" | grep -qF 'generated build output (next-env.d.ts, *.tsbuildinfo, a Next export out/ beside its next.config.*), empty folders and symlinks itself, but not these:' \
  && [ "$(mr_sig "$TCW")" = "$tc_sig0" ] && [ "$(tc_wl)" = "$tc_wl0" ] && [ "$(sha "$TCJ")" = "$tc_pj0" ] && [ -L "$TCW/data" ] && [ -f "$TCW/alpha/.venv/bin/python" ] \
  && [ -f "$TCW/alpha/web/next-env.d.ts" ] && [ -d "$TCW/alpha/site" ] \
  && ok "teardown with an ignored notes.local, an out/ with no next.config.* beside it and a folder holding only a symlink, beside known caches, a symlink, Next.js output and empty folders, refuses naming only those three, and changes nothing: every file, worktree list, branch and the stamp (P105, P140)" \
  || bad "teardown did not refuse on exactly notes.local, tools/out/ and lonely/ (rc=$td_rc) -- $td_out"
mv "$TCW/alpha/notes.local" "$TCD/notes.local"; mv "$TCW/alpha/tools/out" "$TCD/tools-out"; mv "$TCW/lonely" "$TCD/lonely"
td_out=$(tcw worktree teardown P1); td_rc=$?
if [ "$td_rc" -eq 0 ] && [ ! -e "$TCW" ] && [ "$(cat "$TCD/outside/keep.txt" 2>/dev/null)" = keep ] && [ ! -L "$TCD/outside" ] \
    && printf '%s\n' "$td_out" | grep -qxF 'discarded 15 cache(s) and generated path(s) with the worktrees: 3 generated files, 2 .pytest_cache, 2 .ruff_cache, 2 .venv, 2 empty folders, 2 symlinks, 1 __pycache__, 1 out' \
    && ! printf '%s\n' "$td_out" | grep -q -- '--discard-ignored' && ! pjget "$TCJ" execution >/dev/null 2>&1 \
    && [ "$(git -C "$TCH/alpha" worktree list | wc -l | tr -d ' ')" = 1 ]; then
  ok "teardown without --discard-ignored retires a set whose worktrees hold only known caches, symlinks, Next.js output (two next-env.d.ts, tsconfig.tsbuildinfo, web/design/out/ beside next.config.ts) and empty folders, counts the 15 it discarded in one line by kind, and the symlink's target folder and its file survive (P105, P140)"
else bad "teardown did not discard the caches, symlinks, Next.js output and empty folders itself (rc=$td_rc) -- $td_out"; fi

# ---------------------------------------------------------------------------
echo "== Test 105: a multi-repo host's CLAUDE.local.md block -- repo add, rules --set, remove and check rewrite only its repo lines from the registry, byte for byte elsewhere, its mode kept; no block or no anchor, no write; no file, none made; and what holds a repo in the registry: a recorded PR branch or a worktree, never a bare anchor =="
rb_git() { env GIT_AUTHOR_NAME=smoke GIT_AUTHOR_EMAIL=smoke@example.invalid GIT_COMMITTER_NAME=smoke GIT_COMMITTER_EMAIL=smoke@example.invalid git "$@"; }
rb_repo() { mkdir -p "$1" && git -C "$1" init -q && git -C "$1" symbolic-ref HEAD refs/heads/main && shift_dir=$1 && shift \
  && for f in "$@"; do mkdir -p "$shift_dir/$(dirname "$f")" && printf '%s\n' "$f" > "$shift_dir/$f"; done \
  && rb_git -C "$shift_dir" add -A && rb_git -C "$shift_dir" commit -qm "feat: start"; }
newtmp RBT; RBH="$RBT/host"
rbw() { ( cd "$RBH" && python3 "$ENG" "$@" 2>&1 ); }
{ rb_repo "$RBH/alpha" AGENTS.md docs/CLAUDE.md app.py && rb_repo "$RBH/beta" beta.txt && rb_repo "$RBH/gamma" CLAUDE.md \
  && git -C "$RBH" init -q && rb_git -C "$RBH" commit -q --allow-empty -m "chore: start the host history" && mkhost "$RBH" \
  && rbw repo add alpha --default-branch develop && rbw repo add beta && ( cd "$RBH" && python3 "$ENG" init ); } >/dev/null 2>&1 || bad "host block probe: could not build the host"
rb_chk=$(rbw check); rb_chk_rc=$?
[ "$rb_chk_rc" -eq 0 ] && [ ! -e "$RBH/CLAUDE.local.md" ] && ok "a host with no CLAUDE.local.md: repo add and check make none" || bad "a host with no CLAUDE.local.md got one (rc=$rb_chk_rc) -- $rb_chk"
# rb_file <alpha line> <beta line> [extra line]: the host file, the same bytes around the repo lines every time.
rb_file() { printf '# my own notes, outside the block\r\n\n<!-- BEGIN agentic-workspace (nested) -->\nThis is a private install.\n\nNested-install rules:\n- Start Claude Code at this host folder.\n- The product repos (`sikstack repo list` lists them, with each repo'"'"'s rules files):\n'
  for l in "$@"; do printf '%s\n' "$l"; done
  printf -- '- Records from before 2026-11-13 name product paths relative to `alpha/`.\n- "This repo" in any rule means the repo the change lives in.\n  an indented note the operator wrote\n<!-- END agentic-workspace (nested) -->\n\ntrailing text, no newline at the end'; }
RB_A='  - `alpha/` (default branch `develop`; rules: `AGENTS.md`, `docs/CLAUDE.md`)'; RB_B='  - `beta/`'
rb_file '  - `alpha/` (default branch `main`; rules: `AGENTS.md`)' '  - `beta/` (default branch `main`)' > "$RBH/CLAUDE.local.md"; chmod 640 "$RBH/CLAUDE.local.md"
rb_mode() { python3 -c 'import os,stat,sys; print(oct(stat.S_IMODE(os.stat(sys.argv[1]).st_mode)))' "$RBH/CLAUDE.local.md"; }
rb_mtime() { python3 -c 'import os,sys; print(os.stat(sys.argv[1]).st_mtime_ns)' "$RBH/CLAUDE.local.md"; }
rb_is() { [ "$(sha "$RBH/CLAUDE.local.md")" = "$(rb_file "$@" | sha_stdin)" ] && [ "$(rb_mode)" = 0o640 ]; }
rb_chk=$(rbw check); rb_chk_rc=$?
[ "$rb_chk_rc" -eq 0 ] && rb_is "$RB_A" "$RB_B" \
  && ok "check rewrites a stale block's repo lines (a wrong default branch, a short rules list) from the registry; every other byte (outside the markers, the Records and indented lines after the next top-level bullet, a CRLF line, no final newline) and the mode stay" \
  || bad "check did not regenerate only the repo lines (rc=$rb_chk_rc) -- $rb_chk / $(sed -n '8,12p' "$RBH/CLAUDE.local.md")"
rb_m0=$(rb_mtime); sleep 0.05; rb_chk=$(rbw check); rb_chk_rc=$?
[ "$rb_chk_rc" -eq 0 ] && [ "$(rb_mtime)" = "$rb_m0" ] && rb_is "$RB_A" "$RB_B" && ! printf '%s\n' "$rb_chk" | grep -q 'the managed block' \
  && ok "a check with nothing stale leaves the file untouched (same mtime, same bytes, no note)" || bad "a check with nothing stale wrote the file (rc=$rb_chk_rc) -- $rb_chk"
rb_set=$(rbw repo rules alpha --set AGENTS.md); rb_set_rc=$?; rb_ok1=no; rb_is '  - `alpha/` (default branch `develop`; rules: `AGENTS.md`)' "$RB_B" && rb_ok1=yes
rb_det=$(rbw repo rules alpha --set AGENTS.md,docs/CLAUDE.md); rb_det_rc=$?; rb_ok2=no; rb_is "$RB_A" "$RB_B" && rb_ok2=yes
rb_add=$(rbw repo add gamma --default-branch dev); rb_add_rc=$?; rb_ok3=no; rb_is "$RB_A" "$RB_B" '  - `gamma/` (default branch `dev`; rules: `CLAUDE.md`)' && rb_ok3=yes
rb_rm=$(rbw repo remove gamma); rb_rm_rc=$?; rb_ok4=no; rb_is "$RB_A" "$RB_B" && rb_ok4=yes
rb_list=$(rbw repo list)
[ "$rb_set_rc$rb_det_rc$rb_add_rc$rb_rm_rc" = 0000 ] && [ "$rb_ok1$rb_ok2$rb_ok3$rb_ok4" = yesyesyesyes ] \
  && printf '%s\n' "$rb_list" | grep -q '^repo=alpha path=alpha/ .*default_branch=develop .*rules=2$' && printf '%s\n' "$rb_set" | grep -q 'CLAUDE.local.md: the managed block' \
  && ok "repo rules --set, add and remove each leave the block's repo lines matching repo list, and nothing else in the file moves" \
  || bad "a registry write left the block stale (rc $rb_set_rc$rb_det_rc$rb_add_rc$rb_rm_rc, $rb_ok1$rb_ok2$rb_ok3$rb_ok4) -- $rb_set / $rb_add / $(sed -n '8,12p' "$RBH/CLAUDE.local.md")"
# No anchor line, or no block at all: nothing is written.
printf '<!-- BEGIN agentic-workspace (nested) -->\n- Repos: `alpha/` on main\n<!-- END agentic-workspace (nested) -->\n' > "$RBH/CLAUDE.local.md"; rb_s1=$(sha "$RBH/CLAUDE.local.md"); rb_m1=$(rb_mtime)
sleep 0.05; rbw check >/dev/null; rbw repo rules beta --set '' >/dev/null; rb_noanchor=no; [ "$(sha "$RBH/CLAUDE.local.md")" = "$rb_s1" ] && [ "$(rb_mtime)" = "$rb_m1" ] && rb_noanchor=yes
printf -- '- The product repos:\n  - `alpha/` (default branch `main`)\n' > "$RBH/CLAUDE.local.md"; rb_s2=$(sha "$RBH/CLAUDE.local.md")
rbw check >/dev/null; rb_noblock=no; [ "$(sha "$RBH/CLAUDE.local.md")" = "$rb_s2" ] && rb_noblock=yes
[ "$rb_noanchor$rb_noblock" = yesyes ] && ok "a block with no 'The product repos' anchor line, and an anchor outside any block, get no write" \
  || bad "a file with no anchor or no block was written (no anchor: $rb_noanchor, no block: $rb_noblock) -- $(cat "$RBH/CLAUDE.local.md")"
# Only the engine's lines (the repo-line shape) are rewritten: the operator's lines in the span stay where they are, a
# repo-shaped line for an unregistered repo goes, a missing registered repo is added at the span's end; removing the
# last repo leaves no repo line.
RB_NOTE='    - note: alpha deploys on Fridays only, ask before merging'; RB_OWN='  beta and gamma share the old box'
rb_own() { printf '<!-- BEGIN agentic-workspace (nested) -->\n- The product repos (`sikstack repo list` lists them):\n'
  for l in "$@"; do printf '%s\n' "$l"; done; printf -- '- Records from before.\n<!-- END agentic-workspace (nested) -->\n'; }
rb_own '  - `alpha/` (default branch `main`)' "$RB_NOTE" '  - `zeta/` (default branch `main`)' "$RB_OWN" > "$RBH/CLAUDE.local.md"
rbw check >/dev/null; rb_kept=no; [ "$(sha "$RBH/CLAUDE.local.md")" = "$(rb_own "$RB_A" "$RB_NOTE" "$RB_OWN" "$RB_B" | sha_stdin)" ] && rb_kept=yes
rbw repo remove beta >/dev/null; rbw repo remove alpha >/dev/null; rb_empty=no
[ "$(sha "$RBH/CLAUDE.local.md")" = "$(rb_own "$RB_NOTE" "$RB_OWN" | sha_stdin)" ] && printf '%s\n' "$(rbw repo list)" | grep -q '^repos=none' && rb_empty=yes
[ "$rb_kept$rb_empty" = yesyes ] \
  && ok "check keeps the operator's own lines in the repo span (a note under a repo line, a plain indented line), drops an unregistered repo's line and adds a missing one; removing the last repo leaves no repo line" \
  || bad "the repo span lost the operator's lines or kept a stale repo (kept: $rb_kept, emptied: $rb_empty) -- $(cat "$RBH/CLAUDE.local.md")"
# repo remove: a bare anchor (phase new stamps one per registered repo) holds nothing, and once its repo is gone nothing
# reads it; a recorded PR branch or a worktree-set entry holds, one recorded only on the phase's own branch too.
rm "$RBH/CLAUDE.local.md"; rb_p() { printf '%s' "$RBH/.sikstack/works/phases/active/$1/phase.json"; }; rb_reg() { rbw repo list | sed -n 's/^repo=\([^ ]*\) .*/\1/p' | tr '\n' ' '; }
{ rbw repo add alpha --default-branch main && rbw repo add beta && rbw repo add gamma --default-branch main && rbw phase new --phase P1 --name one --objective o && rbw phase new --phase P2 --name two --objective o; } > "$RBT/setup.txt" 2>&1 || bad "repo remove probe: setup failed -- $(tail -3 "$RBT/setup.txt")"
rb_r1=$(rbw repo remove gamma); rb_r1rc=$?; rb_c1=$(rbw check --no-rebuild; printf 'rc=%s\n' "$?"; rbw next; rbw phase scope P1)
[ "$rb_r1rc" = 0 ] && [ "$(rb_reg)" = "alpha beta " ] && grep -q '"gamma"' "$(rb_p P1)" && printf '%s\n' "$rb_c1" | grep -qx 'rc=0' && ! printf '%s\n' "$rb_c1" | grep -qE 'repo_anchors|^repo=gamma' \
  && ok "repo remove drops a repo that active phases only hold an anchor for; the leftover repo_anchors entry loads, check passes without naming it, and phase scope reads nothing of it" \
  || bad "a bare anchor still holds or is read (rc=$rb_r1rc) -- $rb_r1 / $rb_c1"
rb_set=$( { rbw repo add gamma --default-branch main && rbw init && ( cd "$RBH/.sikstack" && git add -A && git commit -qm phases ) && rbw pr branch P1 --repo beta --name feat/b && rbw worktree start P2 --host-branch hosts/two --repo alpha=feat/a; } 2>&1 )
rb_wt=$(printf '%s\n' "$rb_set" | sed -n 's/^host_worktree=//p'); rb_add=$( cd "$rb_wt" && python3 "$ENG" worktree add-repo P2 --repo gamma=feat/g 2>&1 ) || bad "repo remove probe: add-repo failed -- $rb_set / $rb_add"
rb_bad=""; python3 -c 'import json,sys; r=json.load(open(sys.argv[1]))["execution"]["repos"]; assert list(r) == ["alpha"], r' "$(rb_p P2)" || rb_bad="$rb_bad [the default copy's set]"
for rb_h in beta:P1 alpha:P2 gamma:P2; do
  rb_o=$(rbw repo remove "${rb_h%%:*}"); rb_orc=$?
  [ "$rb_orc" = 1 ] && printf '%s\n' "$rb_o" | grep -q "^repo remove: refused -- active phase(s) ${rb_h#*:} record a PR branch or a worktree in ${rb_h%%:*}; .*nothing was written$" || rb_bad="$rb_bad [$rb_h rc=$rb_orc: $rb_o]"
done
[ -z "$rb_bad" ] && [ "$(rb_reg)" = "alpha beta gamma " ] \
  && ok "repo remove is refused, naming the phase, while an active phase records a PR branch (beta), a worktree-set entry (alpha) or one stamped only on its own branch by worktree add-repo (gamma); the registry stays" \
  || bad "repo remove's hold wrong --$rb_bad / $(rb_reg)"

# ---------------------------------------------------------------------------
echo "== Test 105b: guides that will not load -- with a CLAUDE.local.md at the host and the Project instructions setting at its default, check warns once naming each registered repo's AGENTS.md no CLAUDE.md imports and its .agents/ files, and the setting both ways; with the setting, or no counting file, no warning; exit 0 throughout =="
gd_git() { env GIT_AUTHOR_NAME=smoke GIT_AUTHOR_EMAIL=smoke@example.invalid GIT_COMMITTER_NAME=smoke GIT_COMMITTER_EMAIL=smoke@example.invalid git "$@"; }
newtmp GDT; GDH="$GDT/host"; GDC="$GDT/claude-config"; mkdir -p "$GDC" "$GDH/alpha/sub" "$GDH/alpha/.agents/skills/x" "$GDH/alpha/imp"
printf 'a\n' > "$GDH/alpha/AGENTS.md"; printf 'a\n' > "$GDH/alpha/sub/AGENTS.md"; printf 'skill\n' > "$GDH/alpha/.agents/skills/x/SKILL.md"
printf 'i\n' > "$GDH/alpha/imp/AGENTS.md"; printf '# imp\n\n@AGENTS.md\n' > "$GDH/alpha/imp/CLAUDE.md"
{ git -C "$GDH/alpha" init -q && gd_git -C "$GDH/alpha" add -A && gd_git -C "$GDH/alpha" commit -qm "feat: start" \
  && git -C "$GDH" init -q && gd_git -C "$GDH" commit -q --allow-empty -m "chore: start the host history" && mkhost "$GDH" \
  && ( cd "$GDH" && python3 "$ENG" repo add alpha && python3 "$ENG" init ); } >/dev/null 2>&1 || bad "guides probe: could not build the host"
gdw() { ( cd "$GDH" && CLAUDE_CONFIG_DIR="$GDC" python3 "$ENG" check --no-rebuild 2>&1 ); }
printf 'my own notes\n' > "$GDH/CLAUDE.local.md"
gd_out=$(gdw); gd_rc=$?; gd_w=$(printf '%s\n' "$gd_out" | grep 'will not reach an agent')
[ "$gd_rc" -eq 0 ] && [ "$(printf '%s\n' "$gd_w" | grep -c .)" = 1 ] && printf '%s\n' "$gd_w" | grep -qF '2 AGENTS.md file(s) that no CLAUDE.md beside them imports (alpha/AGENTS.md, alpha/sub/AGENTS.md)' \
  && ! printf '%s\n' "$gd_w" | grep -qF 'alpha/imp/AGENTS.md' && printf '%s\n' "$gd_w" | grep -qF "$GDH/CLAUDE.local.md counts as a CLAUDE.md" \
  && printf '%s\n' "$gd_w" | grep -qF '1 file(s) under .agents/ (alpha/.agents/skills/x/SKILL.md) are never read by Claude Code' \
  && printf '%s\n' "$gd_w" | grep -qF 'set /config Project instructions to claude-md-and-agents-md' \
  && printf '%s\n' "$gd_w" | grep -qF "$GDC/settings.json: \"pluginConfigs\": {\"cc-plugin-agents-md@builtin\": {\"options\": {\"instructionFiles\": \"claude-md-and-agents-md\"}}}" \
  && ok "a CLAUDE.local.md at the host, the setting at its default: check (exit 0) warns once, naming the two unimported AGENTS.md (not the imported one), the .agents/ file, the counts and the setting in /config and settings.json" \
  || bad "the unloaded-guides warning is wrong (rc=$gd_rc) -- $gd_out"
printf '{"pluginConfigs": {"cc-plugin-agents-md@builtin": {"options": {"instructionFiles": "claude-md-and-agents-md"}}}}\n' > "$GDC/settings.json"
gd_set=$(gdw); gd_set_rc=$?
printf '{"pluginConfigs": {"agents-md@builtin": {"options": {"instructionFiles": "claude-md-and-agents-md"}}}}\n' > "$GDC/settings.json"
gd_old=$(gdw); gd_old_rc=$?; rm -f "$GDC/settings.json" "$GDH/CLAUDE.local.md"
gd_none=$(gdw); gd_none_rc=$?
[ "$gd_set_rc$gd_old_rc$gd_none_rc" = 000 ] && ! printf '%s\n%s\n%s\n' "$gd_set" "$gd_old" "$gd_none" | grep -q 'will not reach an agent' \
  && ok "with instructionFiles = claude-md-and-agents-md (under either plugin id), or with no CLAUDE.md / CLAUDE.local.md at the host, check gives no such warning, exit 0" \
  || bad "the unloaded-guides warning fired where it should not (rc $gd_set_rc$gd_old_rc$gd_none_rc) -- $gd_set / $gd_old / $gd_none"
