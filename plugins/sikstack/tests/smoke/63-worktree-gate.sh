# tests/smoke/63-worktree-gate.sh: a worktree phase's quiet-point exemption and its agenda-link ownership, in a nested
# workspace. Test 112.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.
#
# Test 112 ports the checks of the workspace suite's old Test 12 (bootstrap_agentic_workspace's
# tests/retrofit_smoke.sh) that still mean something: (i)-(iii) worktree gate's checked exemption, (iv)-(v) which
# stream owns a phase's agenda link. Its at-root install and the at-root-in-a-subfolder variant are gone with the
# plugin's nested .sikstack/, which is its own repo.

# ---------------------------------------------------------------------------
echo "== Test 112: a worktree phase's gate exemption and agenda-link ownership (old Test 12, nested) -- on a busy default stream, worktree gate prints exemption=phase-folder-only ( and GATE OPEN for a phase branch touching only its phase folder and the generated works files, exemption=none: <path> and GATE CLOSED reason=... not quiet for a branch adding another file, and keeps the exemption for a branch that only adds an agenda item; agenda-unlink applies to a phase created in the worktree; agenda-link into a phase that was there at the cut and is removed on the default side since is refused, nothing written =="
newtmp WG; WGS="$WG/.sikstack"; mkhost "$WG" >/dev/null 2>&1 && printf '/.claude/\n' >> "$WG/.git/info/exclude" || bad "Test 112: the install failed"
wg() { ( cd "$1" && shift && python3 "$ENG" "$@" 2>&1 ); }
{ wg "$WGS" phase new --phase P1 --name Side --objective o && wg "$WGS" phase new --phase P2 --name Busy --objective o \
  && wg "$WGS" gate P1 waive --note "no gate" && git -C "$WGS" add -A && git -C "$WGS" commit -qm phases; } >/dev/null || bad "Test 112: the phases failed"
wg_ws=$(wg "$WG" worktree start P1 --host-branch feat/side); WGT=$(printf '%s\n' "$wg_ws" | sed -n 's/^host_worktree=//p')/.sikstack
WG_BR=$(printf '%s\n' "$wg_ws" | sed -n 's/^branch=//p')
# P1 done with a pass on its branch, touching only its phase folder and the generated works files; P2 busy on the default side.
{ wg "$WGT" slice finish P1.DECOMP --outcome cut && wg "$WGT" slice start P1.REVIEW && : > "$WGT/works/phases/active/P1/slices/P1.REVIEW/result.md" \
  && wg "$WGT" pr record P1 --waive --note "no product" && wg "$WGT" slice finish P1.REVIEW --outcome done \
  && wg "$WGT" review P1 --verdict pass --reviewer smoke && git -C "$WGT" add -A && git -C "$WGT" commit -qm "P1 done" \
  && wg "$WGS" phase status P2 in_progress && git -C "$WGS" add -A && git -C "$WGS" commit -qm "P2 busy"; } >/dev/null || bad "Test 112: the branch work failed -- $wg_ws"
# (i) the phase branch itself
wg_g=$(wg "$WGS" worktree gate P1); wg_rc=$?
[ "$wg_rc" = 0 ] && printf '%s\n' "$wg_g" | grep -q "^exemption=phase-folder-only (" && printf '%s\n' "$wg_g" | grep -qx "GATE OPEN" \
  && ok "worktree gate opens on a busy default stream for a branch touching only its phase folder and the generated works files (exemption=phase-folder-only)" \
  || bad "the checked exemption did not open the gate (rc=$wg_rc) -- $wg_g"
# (ii) a branch adding another file
git -C "$WGT" checkout -q -b probe/extra && mkdir -p "$WGT/src" && printf 'x\n' > "$WGT/src/probe.py" && git -C "$WGT" add src/probe.py \
  && git -C "$WGT" commit -qm "probe: another file" && git -C "$WGT" checkout -q "$WG_BR" || bad "Test 112: could not cut probe/extra"
wg_g=$(wg "$WGS" worktree gate P1 --branch-ref probe/extra); wg_rc=$?
[ "$wg_rc" = 0 ] && printf '%s\n' "$wg_g" | grep -q "^exemption=none: src/probe.py" \
  && printf '%s\n' "$wg_g" | grep -q "^GATE CLOSED reason=.*default stream is not quiet: phase P2" \
  && ok "a branch adding any other path gets exemption=none: <path>, and the busy default stream closes the gate (advice, exit 0)" \
  || bad "the exemption let a branch with another file past a busy default stream (rc=$wg_rc) -- $wg_g"
# (iii) a branch that only adds an agenda item
{ git -C "$WGT" checkout -q -b probe/agenda && wg "$WGT" agenda-add --title "gate probe" --author person:smoke && git -C "$WGT" add -A works \
  && git -C "$WGT" commit -qm "probe: an agenda item" && git -C "$WGT" checkout -q "$WG_BR"; } >/dev/null || bad "Test 112: could not cut probe/agenda"
wg_g=$(wg "$WGS" worktree gate P1 --branch-ref probe/agenda); wg_rc=$?
[ "$wg_rc" = 0 ] && printf '%s\n' "$wg_g" | grep -q "^exemption=phase-folder-only (" && printf '%s\n' "$wg_g" | grep -qx "GATE OPEN" \
  && ok "a branch that only adds an agenda item keeps the exemption: the gate opens on a busy default stream" \
  || bad "an added agenda item lost the exemption (rc=$wg_rc) -- $wg_g"
# (iv) a phase created inside the worktree is that stream's own: agenda-unlink applies there (its files dropped after)
wg_aid=$(wg "$WGT" agenda-add --title "born probe" --author person:smoke | sed -n 's/^added \([^:]*\):.*/\1/p')
wg_b=$(wg "$WGT" phase new --phase P9 --name "Born here" --objective o --agenda "$wg_aid" >/dev/null && wg "$WGT" agenda-unlink --phase P9); wg_rc=$?
git -C "$WGT" checkout -q -- works && git -C "$WGT" clean -fdq works
[ -n "$wg_aid" ] && [ "$wg_rc" = 0 ] && printf '%s\n' "$wg_b" | grep -q "^unlinked P9 from $wg_aid" \
  && ok "a phase created inside the worktree is that stream's own: agenda-unlink applies there" \
  || bad "the worktree refused its own new phase's link (rc=$wg_rc, item ${wg_aid:-none}) -- $wg_b"
# (v) its own fixture: P2 there at the cut, removed on the default side since. Ownership is read from the cut, never
# from the default side as it is now: the worktree refuses the link, writes nothing and names no command.
newtmp GW; GWS="$GW/.sikstack"; mkhost "$GW" >/dev/null 2>&1 && printf '/.claude/\n' >> "$GW/.git/info/exclude" || bad "Test 112: the second install failed"
{ wg "$GWS" phase new --phase P1 --name Par --objective o && wg "$GWS" phase new --phase P2 --name Gone --objective o \
  && git -C "$GWS" add -A && git -C "$GWS" commit -qm phases; } >/dev/null || bad "Test 112: the second fixture's phases failed"
GWT=$(wg "$GW" worktree start P1 --host-branch feat/par | sed -n 's/^host_worktree=//p')/.sikstack
{ git -C "$GWS" rm -rq works/phases/active/P2 && wg "$GWS" check && git -C "$GWS" add -A && git -C "$GWS" commit -qm "drop P2"; } >/dev/null || bad "Test 112: could not drop P2"
wg_aid=$(wg "$GWT" agenda-add --title "gone probe" --author person:smoke | sed -n 's/^added \([^:]*\):.*/\1/p'); wg_p2=$(sha "$GWT/works/phases/active/P2/phase.json")
wg_l=$(wg "$GWT" agenda-link "$wg_aid" --phase P2); wg_rc=$?
[ -n "$wg_aid" ] && [ "$wg_rc" = 1 ] && printf '%s\n' "$wg_l" | grep -q "^agenda-link refused, nothing was written: P2 has been removed from the default checkout" \
  && ! printf '%s\n' "$wg_l" | grep -q "run: .*agenda-" && [ "$(sha "$GWT/works/phases/active/P2/phase.json")" = "$wg_p2" ] \
  && git -C "$GWT" diff --quiet -- works/phases/active/P2 \
  && ok "a phase there at the cut and removed on the default side since stays another stream's: the worktree refuses its link, writes nothing, names no command" \
  || bad "the worktree took a link into a phase the default side removed after the cut (rc=$wg_rc, item ${wg_aid:-none}) -- $wg_l"
