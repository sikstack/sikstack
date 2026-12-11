# tests/smoke/05-agenda.sh: the agenda. Test 10i.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 10i: agenda -- agendas, ids, transitions, order, links, the generated page, validate, two branches (the gate's exemption for an added agenda: Test 12) =="
# A fresh install. Agendas live in works/agenda/<AID>/agenda.json; works/agenda.md (beside works/backlog.md, 0.8.0), index.json's
# agenda keys and the backlog's count are generated from them; an agenda never moves `next`.
newtmp AGW; AG="$AGW/ws"
mkws AG >/dev/null 2>&1 || bad "agenda probe: fresh install failed"
ag() { ( cd "$AG" && python3 "$ENG" "$@" ); }
ag_tree() { ( cd "$AG" && find works -type f ! -name '*.md' ! -name index.json ! -name state.json | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done ); }
ag_items() { ( cd "$AG/works/agenda" && for f in */agenda.json; do printf '%s %s\n' "$f" "$(sha "$f")"; done ); }
ag_order() { ag agenda --json | python3 -c 'import json,sys; print(" ".join(i["id"] for i in json.load(sys.stdin)))'; }
tail_re='([a-hjkmnp-tv-z][0-9a-hjkmnp-tv-z]|[0-9][a-hjkmnp-tv-z])'
# (a) the generated page and the index, before any item and after: stable bytes, the keys, the backlog line.
pg0=$(sha "$AG/works/agenda.md" 2>/dev/null); rm -f "$AG/works/agenda.md"; sleep 1  # a stamp would move with the clock
ag check >/dev/null 2>&1; pg1=$(sha "$AG/works/agenda.md" 2>/dev/null)
ag_idx() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); sys.exit(not ("agenda_counts" in d and "agenda" in d))' "$AG/works/index.json"; }
[ -n "$pg0" ] && [ "$pg0" = "$pg1" ] && [ ! -e "$AG/agenda.md" ] && [ ! -e "$AG/backlog.md" ] && ag_idx && grep -qxF -e '- Open agendas: `0`' "$AG/works/backlog.md" \
  && ok "a fresh install has works/agenda.md beside works/backlog.md (neither at the root) with no agenda, byte-identical across rebuilds; index.json has agenda_counts and agenda; backlog.md says Open agendas: 0" \
  || bad "the empty agenda page or index keys missing -- [$pg0] [$pg1] $(grep -F 'agenda' "$AG/works/backlog.md")"
# (b) ids: A1-<tail> first, its own number sequence, an explicit tailed id once, brief forms.
a1=$(ag agenda-add --title "first" --author person:smoke 2>&1 | sed -n 's/^added \(A[^:]*\):.*/\1/p')
a2=$(ag agenda-add --title "second" --author person:smoke 2>&1 | sed -n 's/^added \(A[^:]*\):.*/\1/p')
p1=$(ag phase new --name "Plain" --objective probe 2>&1 | sed -n 's/^created phase \(P[^:]*\):.*/\1/p')
ex1=$(ag agenda-add --id A13-n1 --title "thirteen" --author person:smoke 2>&1); ex2=$(ag agenda-add --id A13-n1 --title "again" --author person:smoke 2>&1); ex2_rc=$?
ag agenda-edit 1 --title "first, by 1" >/dev/null 2>&1; ag agenda-edit A2 --title "second, by A2" >/dev/null 2>&1
printf '%s\n' "$a1" | grep -qxE "A1-$tail_re" && printf '%s\n' "$a2" | grep -qxE "A2-$tail_re" \
  && printf '%s\n' "$p1" | grep -qxE "P1-$tail_re" \
  && [ "$ex1" = "added A13-n1: thirteen" ] && [ "$ex2_rc" -ne 0 ] && [ "$(printf '%s\n' "$ex2" | wc -l | tr -d ' ')" = 1 ] \
  && [ "$(agenda_key "$AG" "$a1" title)" = "first, by 1" ] && [ "$(agenda_key "$AG" "$a2" title)" = "second, by A2" ] \
  && ok "agenda-add mints A1-<tail> then A2-<tail> and spends no phase number (P1- next); --id A13-n1 is taken once and refused in one line after; 1 and A2 name their items" \
  || bad "agenda ids wrong -- $a1 / $a2 / $p1 / $ex1 / $ex2"
# (c) transitions: propose (Open -> Proposed, the stored shape `open` + `proposed`), accept, solve with an outcome,
# reopen, drop with a reason, reopen (both cleared); a refused transition is one line and non-zero; a bulk call with
# one bad id writes nothing; agenda-defer is gone (an unknown command, exit 2).
st=""
for step in "agenda-propose $a2 --author person:smoke" "agenda-accept $a2" "agenda-solve $a2 --outcome shipped" "agenda-reopen $a2" "agenda-drop $a2 --reason dup" "agenda-reopen $a2"; do
  ag $step >/dev/null 2>&1 || st="$st [refused: $step]"
  st="$st $(agenda_key "$AG" "$a2" status)/$(agenda_key "$AG" "$a2" outcome)/$(agenda_key "$AG" "$a2" reason)/$([ "$(agenda_key "$AG" "$a2" proposed)" = "<absent>" ] && echo - || echo P)"
done
rf=$(ag agenda-reopen "$a1" 2>&1); rf_rc=$?
tr0=$(ag_tree); bk=$(ag agenda-propose A13 A99-zz --author person:smoke 2>&1); bk_rc=$?; tr1=$(ag_tree)
df=$(ag agenda-defer A13 2>&1); df_rc=$?; tr2=$(ag_tree)
[ "$st" = " open/None/None/P open/None/None/- solved/shipped/None/- open/None/None/- dropped/None/dup/- open/None/None/-" ] \
  && [ "$rf_rc" -ne 0 ] && [ "$(printf '%s\n' "$rf" | wc -l | tr -d ' ')" = 1 ] \
  && [ "$bk_rc" -ne 0 ] && [ "$tr0" = "$tr1" ] && [ "$(agenda_key "$AG" A13-n1 status)" = open ] \
  && [ "$df_rc" -eq 2 ] && printf '%s\n' "$df" | grep -q "invalid choice: 'agenda-defer'" && [ "$tr1" = "$tr2" ] \
  && ok "propose (stored open + proposed), accept, solve --outcome, reopen, drop --reason, reopen (outcome and reason cleared); reopening an Open agenda is refused in one line; agenda-propose A13 A99-zz changes nothing; agenda-defer is an unknown command" \
  || bad "agenda transitions wrong -- $st / $rf / $bk / rc=$df_rc $(printf '%s\n' "$df" | tail -1)"
uo=$(ag agenda-add --title x --author person:smoke --bogus 2>&1); uo_rc=$?; tr2=$(ag_tree)
[ "$uo_rc" -eq 2 ] && [ "$(printf '%s\n' "$uo" | wc -l | tr -d ' ')" = 1 ] && [ "$tr1" = "$tr2" ] \
  && ok "an unknown option on an agenda command (agenda-add --bogus) is one line, exit 2, nothing written" \
  || bad "an unknown agenda option is not one line and exit 2 (rc=$uo_rc) -- $uo"
# (d) order: the newest item first, a reopened item last, a move rewrites only the moved item's file.
o1=$(ag_order); it0=$(ag_items); ag agenda-move A13 --last >/dev/null 2>&1; it1=$(ag_items)
moved=$(diff <(printf '%s\n' "$it0") <(printf '%s\n' "$it1") | sed -n 's/^> \([^/]*\)\/.*/\1/p' | tr '\n' ' ')
[ "$o1" = "A13-n1 $a1 $a2" ] && [ "$moved" = "A13-n1 " ] && [ "$(ag_order)" = "$a1 $a2 A13-n1" ] \
  && ok "a new item lists first and a reopened one last ($o1); agenda-move --last rewrites only the moved item's agenda.json" \
  || bad "agenda order wrong -- $o1 / moved: $moved / $(ag_order)"
# (e) links: phase new --agenda links and the item reads In progress; a second item cannot take that phase;
# no agenda command changes `next`; agenda-delete clears the link and the phase stays, with no agenda key.
p2=$(ag phase new --name "Linked" --objective probe --agenda 1 2>&1 | sed -n 's/^created phase \(P[^:]*\):.*/\1/p')
nx1=$(ag next 2>&1); lk=$(ag agenda-link 2 --phase "$p2" 2>&1); lk_rc=$?
shown=$(ag agenda 2>&1 | grep "^$a1 ")
ag agenda-add --title "noise" --author person:smoke >/dev/null 2>&1; ag agenda-propose 14 --author person:smoke >/dev/null 2>&1; ag agenda-move A13 --first >/dev/null 2>&1; nx2=$(ag next 2>&1)
dl=$(ag agenda-delete "$a1" 2>&1); dl_rc=$?; nx3=$(ag next 2>&1)
pj="$AG/works/phases/active/$p2/phase.json"
[ -n "$p2" ] && [ "$lk_rc" -ne 0 ] && printf '%s\n' "$shown" | grep -q 'In progress' \
  && [ "$nx1" = "$nx2" ] && [ "$nx2" = "$nx3" ] \
  && [ "$dl_rc" -eq 0 ] && [ -f "$pj" ] && ! grep -q '"agenda"' "$pj" && [ ! -d "$AG/works/agenda/$a1" ] \
  && ok "phase new --agenda links $p2 and $a1 reads In progress; a second item cannot take it ($lk); agenda commands leave next unchanged; agenda-delete clears the link and the phase stays with no agenda key" \
  || bad "agenda links wrong -- $p2 / $lk / $shown / $dl / next changed: $([ "$nx1" = "$nx2" ] && [ "$nx2" = "$nx3" ] && echo no || echo yes)"
grep -qxF -e '- Open agendas: `2`' "$AG/works/backlog.md" && [ "$(sha "$AG/works/agenda.md")" != "$pg0" ] \
  && ok "the backlog counts Open and In progress agendas, never a Proposed one (2), and agenda.md follows the agendas" \
  || bad "the backlog count or the agenda page did not follow -- $(grep -F 'agenda' "$AG/works/backlog.md")"
# (f) validate: a `Z` stamp (JavaScript's toISOString form) passes on every Python, 3.9 and 3.10 included
# (the engine reads its own stamp form, never fromisoformat); a dangling link is a warning (validate passes);
# a corrupt agenda.json still rebuilds (check, exit 1) and fails validate, naming the folder.
z_dir=$(cd "$AG/works/agenda" && ls -d A*-* | grep -vx 'A13-n1' | head -n 1)
python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d["changed_at"]="2026-11-17T10:00:00.123Z"; open(p,"w").write(json.dumps(d, indent=2)+"\n")' "$AG/works/agenda/$z_dir/agenda.json"
z_val=$(ag check --no-rebuild 2>&1); z_rc=$?
[ -n "$z_dir" ] && [ "$z_rc" -eq 0 ] && ! printf '%s\n' "$z_val" | grep -q "agenda/$z_dir" \
  && ok "an agenda item whose changed_at ends in Z (2026-11-17T10:00:00.123Z) passes validate on $(python3 -V 2>&1)" \
  || bad "a Z changed_at failed validate on $(python3 -V 2>&1) -- $z_dir / $z_rc -- $(printf '%s\n' "$z_val" | grep -i agenda)"
python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d["agenda"]="A77-zz"; open(p,"w").write(json.dumps(d, indent=2)+"\n")' "$pj"
v1=$(ag check --no-rebuild 2>&1); v1_rc=$?
printf '{' > "$AG/works/agenda/A13-n1/agenda.json"
rb=$(ag check 2>&1); rb_rc=$?; v2=$(ag check --no-rebuild 2>&1); v2_rc=$?
[ "$v1_rc" -eq 0 ] && printf '%s\n' "$v1" | grep -q "^warning: .*$p2.*A77-zz" \
  && [ "$rb_rc" -eq 1 ] && printf '%s\n' "$rb" | grep -qx 'rebuilt workflow' && [ "$v2_rc" -ne 0 ] && printf '%s\n' "$v2" | grep -q 'works/agenda/A13-n1' \
  && ok "a dangling agenda link is a validate warning (exit 0); a corrupt agenda.json still rebuilds and fails check naming works/agenda/A13-n1" \
  || bad "agenda validate wrong -- $v1_rc / $rb_rc / $v2_rc -- $(printf '%s\n' "$v1" "$v2" | grep -i agenda)"
# A hand-edited field can hold any JSON value: a list-valued status leaves rebuild and next at 0 (no traceback)
# and fails validate, naming the folder and the key.
ls_dir=$(cd "$AG/works/agenda" && ls -d A*-* | grep -vx 'A13-n1' | head -n 1)
python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d["status"]=[1]; open(p,"w").write(json.dumps(d, indent=2)+"\n")' "$AG/works/agenda/$ls_dir/agenda.json"
ls_rb=$(ag check 2>&1); ls_rb_rc=$?; ls_nx=$(ag next 2>&1); ls_nx_rc=$?; ls_v=$(ag check --no-rebuild 2>&1); ls_v_rc=$?
[ -n "$ls_dir" ] && [ "$ls_rb_rc" -eq 1 ] && printf '%s\n' "$ls_rb" | grep -qx 'rebuilt workflow' && [ "$ls_nx_rc" -eq 0 ] && [ "$ls_v_rc" -ne 0 ] \
  && printf '%s\n' "$ls_v" | grep -q "works/agenda/$ls_dir: status \[1\]" && ! printf '%s\n' "$ls_rb" "$ls_nx" "$ls_v" | grep -q Traceback \
  && ok "a list-valued agenda status still rebuilds, leaves next at exit 0 and fails check naming works/agenda/$ls_dir" \
  || bad "a list-valued agenda status broke a read or passed validate -- $ls_dir / $ls_rb_rc / $ls_nx_rc / $ls_v_rc -- $(printf '%s\n' "$ls_rb" "$ls_nx" "$ls_v" | grep -iE 'agenda|Traceback|Error' | tail -3)"
# The same item is refused as unusable, in one line naming its file and agenda-delete, never "reopen it first" (which
# would be refused too); nothing is written. A13-n1 goes first: every agenda command reads every item.
rm -rf "$AG/works/agenda/A13-n1"; ls_t0=$(ag_tree); ls_df=$(ag agenda-propose "$ls_dir" --author person:smoke 2>&1); ls_df_rc=$?
[ -n "$ls_dir" ] && [ "$ls_df_rc" -eq 1 ] && [ "$(printf '%s\n' "$ls_df" | wc -l | tr -d ' ')" = 1 ] \
  && printf '%s\n' "$ls_df" | grep -qF "works/agenda/$ls_dir/agenda.json" && printf '%s\n' "$ls_df" | grep -qF "agenda-delete $ls_dir" \
  && ! printf '%s\n' "$ls_df" | grep -q reopen && [ "$(ag_tree)" = "$ls_t0" ] \
  && ok "agenda-propose of an agenda with a list-valued status is refused in one line naming works/agenda/$ls_dir/agenda.json and agenda-delete, not reopen; nothing written" \
  || bad "an unusable agenda status is refused without its file or way out -- rc=$ls_df_rc -- $(printf '%s\n' "$ls_df" | head -2 | cut -c1-240)"
# (g) two branches each add an item: the merge conflicts in generated files only, and either side + rebuild lists both.
newtmp AGB; AB="$AGB/ws"; mkws AB >/dev/null 2>&1 || bad "agenda probe: second install failed"
ab() { ( cd "$AB" && python3 "$ENG" "$@" ); }
abg() { git -C "$AB" -c user.email=smoke@example.invalid -c user.name=smoke "$@"; }
( abg init -q && abg add -A && abg commit -q --allow-empty -m base \
  && abg checkout -q -b one && ab agenda-add --id A1-ab --title one --author person:smoke && abg add -A && abg commit -qm one \
  && abg checkout -q - && abg checkout -q -b two && ab agenda-add --id A1-ac --title two --author person:smoke && abg add -A && abg commit -qm two ) >/dev/null 2>&1 \
  || bad "agenda two-branch probe: setup failed"
abg merge -q --no-edit one >/dev/null 2>&1; ab_conf=$(abg diff --name-only --diff-filter=U | tr '\n' ' ')
ab_out=$(printf '%s\n' $ab_conf | grep -vxE 'works/(state\.json|index\.json|backlog\.md|agenda\.md)')
( for f in $ab_conf; do abg checkout --theirs -- "$f" || exit 1; done; ab check && abg add -A && abg commit -qm merge ) >/dev/null 2>&1
ab_val=$(ab check --no-rebuild 2>&1); ab_rc=$?
[ -n "$ab_conf" ] && [ -z "$ab_out" ] && [ "$ab_rc" -eq 0 ] && [ -z "$(abg status --porcelain)" ] \
  && [ "$(ab agenda 2>&1 | grep -cE '^A1-a[bc] ')" = 2 ] && grep -q 'A1-ab' "$AB/works/agenda.md" && grep -q 'A1-ac' "$AB/works/agenda.md" \
  && ok "two branches each add an item (A1-ab, A1-ac) and merge with conflicts only in generated files ($ab_conf); either side + rebuild lists both, valid and clean" \
  || bad "agenda two-branch merge wrong -- conflicted: $ab_conf / outside: $ab_out / $ab_val"
