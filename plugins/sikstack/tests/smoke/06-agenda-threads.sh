# tests/smoke/06-agenda-threads.sh: agenda threads and the fold, and the commands agents guess. Tests 10j 74 75.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 10j: agenda threads (0.3.0) -- an entry is one new file and never rewrites agenda.json, an item takes two phases, an agent's item waits as Proposed until agenda-accept, agenda-merge is all or none, check names each malformed entry, agenda-fold carries every open deferred job once, two clones' entries merge with no truth-file conflict =="
newtmp THW; TH="$THW/ws"; mkws TH >/dev/null 2>&1 || bad "thread probe: fresh install failed"
th() { ( cd "$TH" && python3 "$ENG" "$@" ); }
th_tree() { ( cd "$TH" && find works -type f ! -name '*.md' ! -name index.json ! -name state.json ! -name events.jsonl | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done ); }
# (a) a person's note and an agent's issue on one item: one new file each, agenda.json byte-identical, both shown in
# time order with kind, author, source and date; the item stays Open.
ta=$(th agenda-add --title "threaded" --author person:smoke 2>&1 | sed -n 's/^added \(A[^:]*\):.*/\1/p')
ta_sha=$(sha "$TH/works/agenda/$ta/agenda.json")
te1=$(th agenda-entry 1 --kind note --author person:smoke --source phase:P1 --body "a person's note" 2>&1); te1_n=$(ls "$TH/works/agenda/$ta/entries" 2>/dev/null | wc -l | tr -d ' ')
te2=$(th agenda-entry "$ta" --kind issue --author agent:claude-opus-5-5 --source slice:P1.S1 --body "an agent's issue" 2>&1); te2_n=$(ls "$TH/works/agenda/$ta/entries" 2>/dev/null | wc -l | tr -d ' ')
tshow=$(th agenda-show 1 2>&1)
tlines=$(printf '%s\n' "$tshow" | grep -E "^- $ta/[0-9a-z]{4}  " | sed -E 's/^- [^ ]+  //; s/  [0-9]{4}-[0-9]{2}-[0-9]{2}  / /')
[ -n "$ta" ] && [ "$te1_n" = 1 ] && [ "$te2_n" = 2 ] && [ "$(sha "$TH/works/agenda/$ta/agenda.json")" = "$ta_sha" ] \
  && printf '%s\n' "$te1" | grep -qE "^added item $ta/([0-9a-z]{4}) \([0-9]{8}T[0-9]{6}\.[0-9]{6}Z-\1\.json\): note by person:smoke \(phase:P1\)$" \
  && printf '%s\n' "$te2" | grep -qE "^added item $ta/.*: issue by agent:claude-opus-5-5 \(slice:P1\.S1\)$" \
  && [ "$tlines" = "$(printf 'open  note  by person:smoke (phase:P1)\nopen  issue  by agent:claude-opus-5-5 (slice:P1.S1)')" ] \
  && printf '%s\n' "$tshow" | grep -qx "$ta  Open  threaded" && printf '%s\n' "$tshow" | grep -qx 'items: 2 (2 open, 0 done, 0 dismissed)' \
  && ok "agenda-entry (agenda-item add's older name) writes exactly one new file under works/agenda/$ta/entries/ per item and leaves agenda.json byte-identical; agenda-show prints both in time order with their reference, state, kind, author, date and source; the agenda stays Open" \
  || bad "agenda entries wrong -- $te1 / $te2 / n=$te1_n,$te2_n / $tshow"
th_bad=""; for tb in "--kind memo --author person:x --source phase:P1 --body b" "--kind note --author someone --source phase:P1 --body b" \
    "--kind note --author person:x --source P1 --body b" "--kind note --author person:x --source phase:P1 --body ' '"; do
  tt0=$(th_tree); eval "th agenda-entry $ta $tb" > "$THW/tb.txt" 2>&1; tb_rc=$?
  { [ "$tb_rc" -ne 0 ] && [ "$(grep -c '' "$THW/tb.txt")" = 1 ] && [ "$(th_tree)" = "$tt0" ]; } || th_bad="$th_bad [$tb: rc=$tb_rc $(head -2 "$THW/tb.txt")]"
done
[ -z "$th_bad" ] && ok "agenda-entry refuses a bad kind, author, source or an empty body in one line, nothing written" || bad "a bad agenda-entry was not refused in one line --$th_bad"
# (b) one item carries two phases: the listing counts both, agenda-show names both.
tp1=$(th phase new --name "First" --objective probe 2>&1 | sed -n 's/^created phase \(P[^:]*\):.*/\1/p')
tp2=$(th phase new --name "Second" --objective probe 2>&1 | sed -n 's/^created phase \(P[^:]*\):.*/\1/p')
th agenda-link 1 --phase "$tp1" >/dev/null 2>&1; th agenda-link "$ta" --phase "$tp2" >/dev/null 2>&1
tl=$(th agenda 2>&1 | grep "^$ta "); ts=$(th agenda-show 1 2>&1 | grep '^phases: ')
printf '%s\n' "$tl" | grep -q 'In progress' && printf '%s\n' "$tl" | grep -qF '(0 of 2 phases done, 2 items, 2 open)' \
  && printf '%s\n' "$ts" | grep -q "$tp1" && printf '%s\n' "$ts" | grep -q "$tp2" \
  && ok "agenda-link takes two phases onto one agenda: agenda shows 0 of 2 phases done (and its 2 items, 2 open), agenda-show names both" \
  || bad "two phases on one item wrong -- $tl / $ts"
# (c) who opens an item: no --author is refused; an agent's item is Proposed, outside the open order, shown apart in
# agenda, works/agenda.md, index.json and backlog.md; it does not move; agenda-accept makes it Open, first.
tn=$(th agenda-add --title "anonymous" 2>&1); tn_rc=$?
tq=$(th agenda-add --title "an agent's idea" --author agent:claude-opus-5-5 2>&1); tq_id=$(printf '%s\n' "$tq" | sed -n 's/^added \(A[^:]*\):.*/\1/p')
tq2=$(th agenda-add --title "a stale idea" --author agent:claude-opus-5-5 2>&1 | sed -n 's/^added \(A[^:]*\):.*/\1/p')
tlist=$(th agenda 2>&1); tmv=$(th agenda-move "$tq_id" --first 2>&1); tmv_rc=$?
tmd=$(sed -n '/^## Proposed/,/^## Open/p' "$TH/works/agenda.md"); tmd_open=$(sed -n '/^## Open/,/^## Solved and dropped/p' "$TH/works/agenda.md")
tix=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); r={x["id"]: x for x in d["agenda"]}; a=r[sys.argv[2]]; t=r[sys.argv[3]]; print(d["agenda_counts"]["proposed"], a["shown_status"], a["proposed"]["by"], t["entries"], t["latest_entry"] is not None)' "$TH/works/index.json" "$tq_id" "$ta")
[ "$tn_rc" -eq 2 ] && [ "$(printf '%s\n' "$tn" | wc -l | tr -d ' ')" = 1 ] && printf '%s\n' "$tn" | grep -q -- '--author' \
  && printf '%s\n' "$tq" | grep -qx "added $tq_id: an agent's idea (Proposed: agenda-accept or agenda-drop it)" \
  && [ "$(printf '%s\n' "$tlist" | head -2 | awk '{print $2}' | tr '\n' ' ')" = "Proposed Proposed " ] \
  && [ "$tmv_rc" -ne 0 ] && printf '%s\n' "$tmv" | grep -q "is Proposed" \
  && printf '%s\n' "$tmd" | grep -qF "| \`$tq_id\` | an agent's idea | agent:claude-opus-5-5 | - |" && ! printf '%s\n' "$tmd_open" | grep -qF "$tq_id" \
  && printf '%s\n' "$tmd_open" | grep -qE "\| \`$ta\` \| In progress \| threaded \| 0 of 2 phases done \| 2 of 2 open \([0-9]{4}-[0-9]{2}-[0-9]{2}\) \|" \
  && [ "$tix" = "2 Proposed agent:claude-opus-5-5 2 True" ] && grep -qxF -e '- Proposed agendas: `2`' "$TH/works/backlog.md" \
  && ! grep -qi 'deferred' "$TH/works/backlog.md" "$TH/works/agenda.md" \
  && ok "agenda-add without --author is refused in one line; an agent's agenda is Proposed: first in agenda, under ## Proposed in agenda.md (not in the open order), shown_status Proposed in index.json, counted in backlog.md; it does not move; the agenda's row shows how many of its items are open and the newest one's date" \
  || bad "Proposed wrong -- $tn / $tq / $(printf '%s\n' "$tlist" | head -3) / $tmv / $tix / $(grep -F 'agendas' "$TH/works/backlog.md")"
tac=$(th agenda-accept "$tq_id" 2>&1); tac_rc=$?; tdr=$(th agenda-drop "$tq2" --reason "a duplicate" 2>&1)
tac2=$(th agenda-accept "$ta" 2>&1); tac2_rc=$?
[ "$tac_rc" -eq 0 ] && printf '%s\n' "$tac" | grep -qx "accepted $tq_id: Open, 1 in the open order" && [ "$(agenda_key "$TH" "$tq_id" proposed)" = "<absent>" ] \
  && th agenda 2>&1 | grep -qE "^$tq_id +Open " && [ "$(th agenda --json | python3 -c 'import json,sys; print([i["id"] for i in json.load(sys.stdin) if i["shown_status"] in ("Open", "In progress")][0])')" = "$tq_id" ] \
  && [ "$(agenda_key "$TH" "$tq2" status)" = dropped ] && [ "$(agenda_key "$TH" "$tq2" reason)" = "a duplicate" ] && [ "$(agenda_key "$TH" "$tq2" proposed)" = "<absent>" ] \
  && [ "$tac2_rc" -ne 0 ] && printf '%s\n' "$tac2" | grep -q "only a Proposed agenda is accepted" \
  && ok "agenda-accept makes a Proposed item Open, first in the open order; agenda-drop --reason drops another; accepting an Open item is refused" \
  || bad "accept or drop of a Proposed item wrong -- $tac / $tdr / $tac2"
# (d) merge: every entry and phase link moves onto the target, each from-item Dropped `merged into`; a bad id changes nothing.
tm=$(th agenda-add --title "merge target" --author person:smoke 2>&1 | sed -n 's/^added \(A[^:]*\):.*/\1/p')
tt0=$(th_tree); tmb=$(th agenda-merge "$tm" "$ta" A99-zz 2>&1); tmb_rc=$?; tt1=$(th_tree)
tmg=$(th agenda-merge "$tm" "$ta" "$tq_id" 2>&1); tmg_rc=$?
tmn=$(ls "$TH/works/agenda/$tm/entries" 2>/dev/null | wc -l | tr -d ' ')
[ "$tmb_rc" -ne 0 ] && [ "$tt0" = "$tt1" ] && [ "$tmg_rc" -eq 0 ] && [ "$tmn" = 2 ] && [ ! -e "$TH/works/agenda/$ta/entries" ] \
  && [ "$(agenda_key "$TH" "$ta" status)" = dropped ] && [ "$(agenda_key "$TH" "$ta" reason)" = "merged into $tm" ] && [ "$(agenda_key "$TH" "$tq_id" reason)" = "merged into $tm" ] \
  && grep -q "\"agenda\": \"$tm\"" "$TH/works/phases/active/$tp1/phase.json" && grep -q "\"agenda\": \"$tm\"" "$TH/works/phases/active/$tp2/phase.json" \
  && printf '%s\n' "$tmg" | grep -qx "merged $ta into $tm: 2 items and 2 phase links moved; $ta is Dropped (merged into $tm)" \
  && th check >/dev/null 2>&1 \
  && ok "agenda-merge moves every entry and phase link onto the target and drops each from-item (merged into $tm); with a bad id it changes nothing" \
  || bad "agenda-merge wrong -- rc=$tmb_rc/$tmg_rc n=$tmn / $tmb / $tmg"
# (e) check names each malformed entry in one line: a bad kind, author, source, stamp, file name, empty body.
tv=$(cd "$TH/works/agenda/$tm/entries" && ls | head -1); tvd="$TH/works/agenda/$tm/entries"
python3 - "$tvd/$tv" <<'PY'
import json, sys, os
src = sys.argv[1]; d = json.load(open(src)); folder = os.path.dirname(src); name = os.path.basename(src)
second = name.split(".")[0]
def put(n, **change):
    open(os.path.join(folder, n), "w").write(json.dumps({**d, **change}) + "\n")
put(second + ".000001Z-aaa1.json", kind="memo")
put(second + ".000002Z-aaa2.json", author="nobody")
put(second + ".000003Z-aaa3.json", source="P1")
put(second + ".000004Z-aaa4.json", created_at="2026-11-24 10:00")
put("entry-five.json")
put(second + ".000006Z-aaa6.json", body="   ")
PY
tvc=$(th check --no-rebuild 2>&1); tvc_rc=$?; tvl=$(printf '%s\n' "$tvc" | grep -c "works/agenda/$tm: item ")
for f in "$tvd"/*aaa* "$tvd/entry-five.json"; do rm -f "$f"; done; tvc2=$(th check --no-rebuild 2>&1); tvc2_rc=$?
[ "$tvc_rc" -ne 0 ] && [ "$tvl" = 6 ] && printf '%s\n' "$tvc" | grep -q "aaa1.json: kind 'memo' is not one of" && printf '%s\n' "$tvc" | grep -q "aaa2.json: author must be" \
  && printf '%s\n' "$tvc" | grep -q "aaa3.json: source must be" && printf '%s\n' "$tvc" | grep -q "aaa4.json: created_at must be" \
  && printf '%s\n' "$tvc" | grep -q "entry-five.json: its file name is not" && printf '%s\n' "$tvc" | grep -q "aaa6.json: body must be" \
  && [ "$tvc2_rc" -eq 0 ] \
  && ok "check fails on a malformed entry with one line each (kind, author, source, stamp, file name, empty body) and passes on valid ones" \
  || bad "entry validation wrong -- rc=$tvc_rc/$tvc2_rc lines=$tvl -- $(printf '%s\n' "$tvc" | grep 'item ' | head -6)"
# (e2) every entry input check names a bad value in one line and never raises: a created_at whose UTC second falls
# outside the years 0001-9999, an author past 120 characters, an author or source holding a line break by
# splitlines() (\x0b, \x0c, \x85, U+2028), a Proposed item's `by` holding one; an author of exactly 120 passes. The
# same form holds at agenda-entry and agenda-add.
python3 - "$tvd/$tv" "$TH/works/agenda/$tq_id/agenda.json" <<'PY'
import json, sys, os
src, item = sys.argv[1:]; d = json.load(open(src)); folder = os.path.dirname(src); second = os.path.basename(src).split(".")[0]
def put(n, **change):
    open(os.path.join(folder, f"{second}.{n:06d}Z-bb{n:02d}.json"), "w").write(json.dumps({**d, **change}) + "\n")
put(1, created_at="9999-12-31T23:59:59-01:00"); put(2, created_at="0001-01-01T00:00:00+01:00")
put(3, author="person:" + "x" * 119); put(4, author="person:" + "x" * 114)
for n, brk in enumerate(("\x0b", "\x0c", "\x85", " "), 5):
    put(n, author=f"person:a{brk}b"); put(n + 4, source=f"phase:a{brk}b")
put(13, author="person:" + "x" * 113)
i = json.load(open(item)); i["status"], i["proposed"] = "open", {"by": "agent:a\x0bb", "at": "2026-11-24T00:00:00Z"}
open(item, "w").write(json.dumps(i) + "\n")
PY
tvc=$(th check --no-rebuild 2>&1); tvc_rc=$?; tvl=$(printf '%s\n' "$tvc" | grep -c "works/agenda/$tm: item .*-bb[0-9]*\.json: ")
tvn=""; for n in 01 02 03 04 05 06 07 08 09 10 11 12; do [ "$(printf '%s\n' "$tvc" | grep -c "0000${n}Z-bb$n\.json: ")" = 1 ] || tvn="$tvn $n"; done
tvp=$(printf '%s\n' "$tvc" | grep -c "works/agenda/$tq_id.*proposed must be")
python3 - "$TH/works/agenda/$tq_id/agenda.json" <<'PY'
import json, sys
i = json.load(open(sys.argv[1])); i["status"] = "dropped"; i.pop("proposed", None); open(sys.argv[1], "w").write(json.dumps(i) + "\n")
PY
for f in "$tvd"/*-bb0[1-9].json "$tvd"/*-bb1[0-2].json; do rm -f "$f"; done; tvc2=$(th check --no-rebuild 2>&1); tvc2_rc=$?
[ "$tvc_rc" -eq 1 ] && ! printf '%s\n' "$tvc" | grep -q Traceback && [ "$tvl" = 12 ] && [ -z "$tvn" ] && [ "$tvp" = 1 ] \
  && printf '%s\n' "$tvc" | grep -q "bb01.json: created_at .* outside the years 0001-9999" && ! printf '%s\n' "$tvc" | grep -q "bb13.json" \
  && [ "$tvc2_rc" -eq 0 ] \
  && ok "check names each entry stamp outside the years 0001-9999 in UTC, each author past 120 characters and each author, source or proposed-by holding a splitlines() break in one line, never raising; a 120-character author passes" \
  || bad "entry input checks wrong -- rc=$tvc_rc/$tvc2_rc lines=$tvl missing:$tvn proposed=$tvp -- $(printf '%s\n' "$tvc" | grep -E 'Error|item |proposed' | head -8)"
tvx=$(printf 'x%.0s' $(seq 113)); tl2028=$(printf 'phase:a\342\200\250b')
th_bad=""; for tb in "agenda-entry $tm --kind note --author person:xx$tvx --source phase:P1 --body b" \
    "agenda-entry $tm --kind note --author \$'person:a\\vb' --source phase:P1 --body b" \
    "agenda-entry $tm --kind note --author person:x --source \"\$tl2028\" --body b" \
    "agenda-add --title t --author \$'agent:a\\fb'"; do
  tt0=$(th_tree); eval "th $tb" > "$THW/tb.txt" 2>&1; tb_rc=$?
  { [ "$tb_rc" -ne 0 ] && [ "$(grep -c '' "$THW/tb.txt")" = 1 ] && ! grep -q Traceback "$THW/tb.txt" && [ "$(th_tree)" = "$tt0" ]; } \
    || th_bad="$th_bad [$tb: rc=$tb_rc $(head -2 "$THW/tb.txt")]"
done
tv120=$(th agenda-entry "$tm" --kind note --author "person:$tvx" --source phase:P1 --body "a 120-character author" 2>&1); tv120_rc=$?
[ -z "$th_bad" ] && [ "$tv120_rc" -eq 0 ] && th check --no-rebuild >/dev/null 2>&1 \
  && ok "agenda-entry and agenda-add refuse an author past 120 characters or an author or source holding a line break in one line, nothing written; a 120-character author is taken" \
  || bad "the entry flags' form is not the stated one --$th_bad / $tv120"
# (f) agenda-fold on an install with open, promoted and dropped jobs as an older engine wrote them: check names the
# fold first; then one Proposed item per open job (an entry on its linked item for a linked one) whose first entry
# carries the job, one deferred_folded event per job, works/deferred/ and deferred.md gone; a second run folds nothing.
newtmp FDW; FD="$FDW/ws"; mkws FD >/dev/null 2>&1 || bad "fold probe: fresh install failed"
fd() { ( cd "$FD" && python3 "$ENG" "$@" ); }
fl=$(fd agenda-add --title "linked before" --author person:smoke 2>&1 | sed -n 's/^added \(A[^:]*\):.*/\1/p')
python3 - "$FD/works" "$fl" <<'PY'
import json, os, sys
works, linked = sys.argv[1], sys.argv[2]
T = "# Deferred: __DEFERRED_ID__ __TITLE__\n\n## Context\n\n## Why Deferred\n\n## Trigger to Promote\n\n## Notes\n\n"
def job(place, did, title, source, extra=None, note=""):
    d = os.path.join(works, "deferred", place, did); os.makedirs(d)
    data = {"id": did, "title": title, "status": {"open": "deferred"}.get(place, place), "source": source, "reason": f"why {did}",
            "trigger": f"when {did}", "created_at": "2026-10-01T09:00:00+09:00", "promoted_to": None, "dropped_reason": None, **(extra or {})}
    json.dump(data, open(os.path.join(d, "deferred.json"), "w"), indent=2)
    brief = T.replace("__DEFERRED_ID__", did).replace("__TITLE__", title).replace("## Why Deferred\n", f"## Why Deferred\n\n{data['reason']}\n")
    open(os.path.join(d, "brief.md"), "w").write(brief.replace("## Trigger to Promote\n", f"## Trigger to Promote\n\n{data['trigger']}\n") + note)
job("open", "D1-ab", "edited job", "P3.REVIEW", note="a hand-written note\n")
job("open", "D2", "plain job", "operator, by hand")
job("open", "D-m3xa", "linked job", "P4", {"agenda": linked})
job("promoted", "D4-cd", "promoted job", "P3.S1", {"status": "promoted", "promoted_to": {"phase_id": "P5", "slice_id": "P5.S1", "path": "x"}})
job("dropped", "D5-ef", "dropped job", "P3.S2", {"status": "dropped", "dropped_reason": "stale"})
open(os.path.join(works, "deferred.md"), "w").write("# Deferred Jobs\n")
PY
fc=$(fd check 2>&1); fc_rc=$?
ff=$(fd agenda-fold 2>&1); ff_rc=$?; ff2=$(fd agenda-fold 2>&1); ff2_rc=$?; fc2=$(fd check 2>&1); fc2_rc=$?
fr=$(python3 - "$FD/works" "$fl" <<'PY'
import json, os, sys, glob
works, linked = sys.argv[1], sys.argv[2]
entries = {}
for f in glob.glob(os.path.join(works, "agenda", "*", "entries", "*.json")):
    e = json.load(open(f)); entries[e["job"]["id"]] = (os.path.basename(os.path.dirname(os.path.dirname(f))), e)
ok = sorted(entries) == ["D-m3xa", "D1-ab", "D2"]
for did, (aid, e) in entries.items():
    item = json.load(open(os.path.join(works, "agenda", aid, "agenda.json")))
    ok = ok and e["kind"] == "issue" and e["author"] == "agent:fold" and all(e["job"][k] for k in ("title", "reason", "trigger", "source", "created_at"))
    ok = ok and all(s in e["body"] for s in (did, e["job"]["title"], f"why {did}", f"when {did}", e["job"]["source"], "2026-10-01"))
    ok = ok and ((aid == linked and "proposed" not in item) if did == "D-m3xa" else (item["proposed"]["by"] == "agent:fold" and item["title"] == e["job"]["title"]))
ok = ok and "a hand-written note" in entries["D1-ab"][1]["body"] and "Brief:" not in entries["D2"][1]["body"]
ok = ok and entries["D1-ab"][1]["source"] == "slice:P3.REVIEW" and entries["D2"][1]["source"] == "deferred:D2" and entries["D-m3xa"][1]["source"] == "phase:P4"
ev = [json.loads(l) for l in open(os.path.join(works, "events.jsonl")) if '"deferred_folded"' in l]
ok = ok and sorted(e["deferred"] for e in ev) == ["D-m3xa", "D1-ab", "D2", "D4-cd", "D5-ef"]
ok = ok and {e["deferred"]: e["end"] for e in ev}["D4-cd"] == "promoted" and {e["deferred"]: e.get("reason") for e in ev}["D5-ef"] == "stale"
print("ok" if ok else f"bad: {sorted(entries)} {[(e['deferred'], e['end']) for e in ev]}")
PY
)
[ "$fc_rc" -eq 1 ] && [ "$(printf '%s\n' "$fc" | grep -c 'agenda-fold')" = 1 ] && printf '%s\n' "$fc" | grep -q 'works/deferred/ holds 3 open deferred jobs' \
  && [ "$ff_rc" -eq 0 ] && printf '%s\n' "$ff" | head -1 | grep -qx 'folded 3 open jobs into the agenda (2 new Proposed agendas, 1 item on linked agendas); 2 closed jobs left with a deferred_folded event; works/deferred/ removed' \
  && [ "$fr" = ok ] && [ ! -e "$FD/works/deferred" ] && [ ! -e "$FD/works/deferred.md" ] \
  && [ "$ff2_rc" -eq 0 ] && [ "$ff2" = "nothing to fold: works/deferred/ is gone" ] && [ "$fc2_rc" -eq 0 ] \
  && [ "$(fd agenda 2>&1 | grep -c ' Proposed ')" = 2 ] \
  && ok "before the fold check fails naming agenda-fold (3 open jobs); agenda-fold makes one Proposed item per open job (the linked one an entry on its item), each first entry carrying the job's id, title, reason, trigger, source, created date and its brief when edited; 5 deferred_folded events; works/deferred/ and deferred.md gone; a second run folds nothing" \
  || bad "agenda-fold wrong -- rc=$fc_rc/$ff_rc/$ff2_rc/$fc2_rc $fr / $(printf '%s\n' "$fc" | grep -i defer) / $(printf '%s\n' "$ff" | head -1) / $ff2"
# (f2) every open job lands in an active view: a job linked to a Solved or Dropped agenda (or to no agenda) becomes a
# Proposed agenda whose first item names the old link; one linked to an Open agenda or to an older engine's stored
# `deferred` one (hand-written here: 0.6.0 writes none, and reads it as Proposed) is an item on it, and `agenda` lists
# the old record as Proposed; the closed agendas take no item.
newtmp FSW; FS="$FSW/ws"; mkws FS >/dev/null 2>&1 || bad "fold-status probe: fresh install failed"
fs() { ( cd "$FS" && python3 "$ENG" "$@" ); }
fs_add() { fs agenda-add --title "$1" --author person:smoke 2>&1 | sed -n 's/^added \(A[^:]*\):.*/\1/p'; }
fso=$(fs_add "open item"); fss=$(fs_add "solved item"); fsd=$(fs_add "dropped item"); fsf=$(fs_add "deferred item")
{ fs agenda-solve "$fss" && fs agenda-drop "$fsd" --reason stale; } >/dev/null 2>&1 || bad "fold-status probe: could not close the agendas"
python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d.update(status="deferred", order=None); open(p,"w").write(json.dumps(d, indent=2)+"\n")' "$FS/works/agenda/$fsf/agenda.json"
python3 - "$FS/works" "$fso" "$fss" "$fsd" "$fsf" <<'PY'
import json, os, sys
works, links = sys.argv[1], dict(zip(("open", "solved", "dropped", "deferred", "gone"), sys.argv[2:] + ["A9-zz"]))
for word, aid in links.items():
    d = os.path.join(works, "deferred", "open", f"D-{word}"); os.makedirs(d)
    json.dump({"id": f"D-{word}", "title": f"job on {word}", "status": "deferred", "source": "P4", "reason": "why",
               "trigger": "when", "created_at": "2026-10-01T09:00:00+09:00", "promoted_to": None, "dropped_reason": None,
               "agenda": aid}, open(os.path.join(d, "deferred.json"), "w"), indent=2)
PY
fsf_out=$(fs agenda-fold 2>&1); fsf_rc=$?; fsc=$(fs check 2>&1); fsc_rc=$?; fsl=$(fs agenda 2>&1)
fsr=$(python3 - "$FS/works" "$fso" "$fss" "$fsd" "$fsf" <<'PY'
import json, os, sys, glob
works, (o, s, d, f) = sys.argv[1], sys.argv[2:]
entries = {}
for p in glob.glob(os.path.join(works, "agenda", "*", "entries", "*.json")):
    e = json.load(open(p)); entries[e["job"]["id"]] = (os.path.basename(os.path.dirname(os.path.dirname(p))), e)
item = lambda aid: json.load(open(os.path.join(works, "agenda", aid, "agenda.json")))
page = open(os.path.join(works, "agenda.md")).read()
bad = []
if sorted(entries) != ["D-deferred", "D-dropped", "D-gone", "D-open", "D-solved"]: bad.append(f"jobs {sorted(entries)}")
for did, want in (("D-open", o), ("D-deferred", f)):
    if entries.get(did, (None,))[0] != want: bad.append(f"{did} not an entry on {want}")
for did, old, word in (("D-solved", s, "Solved"), ("D-dropped", d, "Dropped"), ("D-gone", "A9-zz", "no such agenda")):
    aid, e = entries.get(did, (None, {}))
    if aid in (o, s, d, f) or aid is None or (item(aid).get("proposed") or {}).get("by") != "agent:fold":
        bad.append(f"{did} landed on {aid}, not a new Proposed item")
    elif f"was linked to {old} ({word})" not in e["body"] or e["job"].get("agenda") != old or f"job on {did[2:]}" not in page:
        bad.append(f"{did} does not name its old link {old} ({word}) or is not on agenda.md")
for closed in (s, d):
    if os.path.isdir(os.path.join(works, "agenda", closed, "entries")): bad.append(f"{closed} took an entry")
print("; ".join(bad) or "ok")
PY
)
[ "$fsf_rc" -eq 0 ] && printf '%s\n' "$fsf_out" | head -1 | grep -qx 'folded 5 open jobs into the agenda (3 new Proposed agendas, 2 items on linked agendas); 0 closed jobs left with a deferred_folded event; works/deferred/ removed' \
  && printf '%s\n' "$fsf_out" | grep -qE "^D-solved -> A[^ ]+ \(Proposed; was linked to $fss \(Solved\)\)$" \
  && printf '%s\n' "$fsf_out" | grep -qE "^D-dropped -> A[^ ]+ \(Proposed; was linked to $fsd \(Dropped\)\)$" \
  && printf '%s\n' "$fsf_out" | grep -qx "D-deferred -> $fsf (its linked agenda, Proposed)" \
  && printf '%s\n' "$fsf_out" | grep -qx "D-open -> $fso (its linked agenda, Open)" \
  && [ "$fsr" = ok ] && [ "$fsc_rc" -eq 0 ] && printf '%s\n' "$fsl" | grep -qE "^$fsf +Proposed +deferred item +\(1 item, 1 open\)$" \
  && [ "$(printf '%s\n' "$fsl" | grep -c ' Proposed ')" = 4 ] && [ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["status"])' "$FS/works/agenda/$fsf/agenda.json")" = deferred ] \
  && ok "agenda-fold lands every open job in an active view: linked to Solved, Dropped or no agenda it is a new Proposed agenda naming the old link; linked to Open or to an older stored deferred agenda it is an item there, agenda lists that old record as Proposed, check passes and leaves it stored as it was" \
  || bad "agenda-fold left a job outside the active views -- rc=$fsf_rc/$fsc_rc $fsr / $(printf '%s\n' "$fsf_out" | tr '\n' '|') / $(printf '%s\n' "$fsl" | tr '\n' '|')"
# (f3) the fold runs once, on the default checkout: on another branch, on a parallel stream's branch and in a linked
# worktree it refuses in one line naming the default checkout and writes nothing, and check there says where to run
# it; on the default checkout it folds, once.
newtmp FWW; FWH="$FWW/host"; FW="$FWH"; mkws FW >/dev/null 2>&1 || bad "fold-stream probe: fresh install failed"
fw() { ( cd "$FW" && python3 "$ENG" "$@" ); }
python3 - "$FW/works" <<'PY'
import json, os, sys
d = os.path.join(sys.argv[1], "deferred", "open", "D1-ab"); os.makedirs(d)
json.dump({"id": "D1-ab", "title": "one job", "status": "deferred", "source": "P4", "reason": "why", "trigger": "when",
           "created_at": "2026-10-01T09:00:00+09:00"}, open(os.path.join(d, "deferred.json"), "w"), indent=2)
PY
( fw phase new --phase P1 --name Side --objective toy && cd "$FW" && git add -A && git commit -qm jobs ) >/dev/null 2>&1 || bad "fold-stream probe: could not commit the job"
fw_refused() {  # <label> <dir to run in> <expected reason, a grep -E pattern>
  local _t1 _t2 _out _rc _chk
  _t1=$(tree_sha "$2"); _out=$( cd "$2" && python3 "$ENG" agenda-fold 2>&1 ); _rc=$?; _t2=$(tree_sha "$2")
  _chk=$( cd "$2" && python3 "$ENG" check 2>&1 ); ( cd "$2" && git reset -q --hard && git clean -qfd ) >/dev/null 2>&1  # each case starts clean
  [ "$_rc" -eq 1 ] && [ "$(printf '%s\n' "$_out" | grep -c '')" = 1 ] && [ "$_t1" = "$_t2" ] \
    && printf '%s\n' "$_out" | grep -qE "^agenda-fold refused, nothing was written: $3; the fold runs once, on the default checkout \(.*branch main\)" \
    && printf '%s\n' "$_chk" | grep -qE 'run sikstack agenda-fold once, on the default checkout \(.*branch main\), never here' \
    && ok "agenda-fold on $1 refuses in one line naming the default checkout and writes nothing; check there says where to run it" \
    || bad "agenda-fold on $1 did not refuse cleanly -- rc=$_rc $_out / $(printf '%s\n' "$_chk" | grep agenda-fold) / $(diff <(echo "$_t1") <(echo "$_t2") | head -3)"
}
git -C "$FW" checkout -q -b side
fw_refused "a branch other than the default" "$FW" "this checkout is on branch side, not the default branch main"
git -C "$FW" checkout -q main
python3 - "$FW/works/phases/active/P1/phase.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["execution"] = {"mode": "parallel", "branch": "phase/P1-side", "worktree": None}
open(sys.argv[1], "w").write(json.dumps(d, indent=2) + "\n")
PY
( cd "$FW" && git add -A && git commit -qm stamp && git checkout -q -b phase/P1-side ) >/dev/null 2>&1 || bad "fold-stream probe: could not stamp the stream"
fw_refused "a parallel stream's branch" "$FW" "this checkout is the parallel stream phase/P1-side"
git -C "$FW" checkout -q main
git -C "$FWH" worktree add -q --detach "$FWW/hwt" >/dev/null 2>&1 && git -C "$FW" worktree add -q --detach "$FWW/hwt/.sikstack" >/dev/null 2>&1 \
  || bad "fold-stream probe: could not add the linked worktrees"
fw_refused "a linked worktree" "$FWW/hwt/.sikstack" "this checkout is a linked worktree, not the default checkout"
fwf=$(fw agenda-fold 2>&1); fwf_rc=$?; fwf2=$(fw agenda-fold 2>&1)
[ "$fwf_rc" -eq 0 ] && printf '%s\n' "$fwf" | head -1 | grep -q '^folded 1 open job into the agenda (1 new Proposed agenda, ' \
  && [ "$fwf2" = "nothing to fold: works/deferred/ is gone" ] \
  && ok "on the default checkout agenda-fold folds the job once; a second run has nothing to fold" \
  || bad "agenda-fold on the default checkout wrong -- rc=$fwf_rc $fwf / $fwf2"
# (f4) the fold reads every input before its first write: a brief.md or a works/templates/deferred_brief.md that is
# not UTF-8 refuses in one line naming the file, nothing written; a job stamp whose UTC instant falls outside the
# years 0001-9999 never raises (the fold sorts the jobs by it) and folds.
newtmp FNW; FN="$FNW/ws"; mkws FN >/dev/null 2>&1 || bad "fold-input probe: fresh install failed"
fn_tree() { ( cd "$FN" && find . -type f | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done ); }
python3 - "$FN/works" <<'PY'
import json, os, sys
for did, at in (("D-m3xa", "9999-12-31T23:59:59-01:00"), ("D-m4xb", "0001-01-01T00:00:00+01:00"), ("D1-ab", "2026-10-01T09:00:00+09:00")):
    d = os.path.join(sys.argv[1], "deferred", "open", did); os.makedirs(d)
    json.dump({"id": did, "title": f"job {did}", "status": "deferred", "source": "P4", "reason": "why", "trigger": "when",
               "created_at": at}, open(os.path.join(d, "deferred.json"), "w"), indent=2)
open(os.path.join(sys.argv[1], "deferred", "open", "D1-ab", "brief.md"), "wb").write(b"# Deferred \xff\xfe not UTF-8\n")
PY
fn_t1=$(fn_tree); fnb=$( cd "$FN" && python3 "$ENG" agenda-fold 2>&1 ); fnb_rc=$?; fn_t2=$(fn_tree)
printf '# Deferred: a brief\n' > "$FN/works/deferred/open/D1-ab/brief.md"; mkdir -p "$FN/works/templates"
printf '# Deferred \377 template\n' > "$FN/works/templates/deferred_brief.md"
fn_t3=$(fn_tree); fnt=$( cd "$FN" && python3 "$ENG" agenda-fold 2>&1 ); fnt_rc=$?; fn_t4=$(fn_tree)
rm -f "$FN/works/templates/deferred_brief.md"; fnf=$( cd "$FN" && python3 "$ENG" agenda-fold 2>&1 ); fnf_rc=$?
[ "$fnb_rc" -eq 1 ] && [ "$(printf '%s\n' "$fnb" | grep -c '')" = 1 ] && [ "$fn_t1" = "$fn_t2" ] \
  && printf '%s\n' "$fnb" | grep -qE '^agenda-fold refused, nothing was written: .*works/deferred/open/D1-ab/brief\.md is not UTF-8 text' \
  && [ "$fnt_rc" -eq 1 ] && [ "$(printf '%s\n' "$fnt" | grep -c '')" = 1 ] && [ "$fn_t3" = "$fn_t4" ] \
  && printf '%s\n' "$fnt" | grep -qE '^agenda-fold refused, nothing was written: .*works/templates/deferred_brief\.md is not UTF-8 text' \
  && [ "$fnf_rc" -eq 0 ] && printf '%s\n' "$fnf" | head -1 | grep -q '^folded 3 open jobs into the agenda (3 new Proposed agendas, ' \
  && ( cd "$FN" && python3 "$ENG" check >/dev/null 2>&1 ) \
  && ok "agenda-fold refuses a brief.md or a deferred_brief.md template that is not UTF-8 in one line naming it, nothing written; jobs stamped outside the years 0001-9999 in UTC fold, never raising" \
  || bad "the fold's input checks wrong -- rc=$fnb_rc/$fnt_rc/$fnf_rc [$(printf '%s\n' "$fnb" | tail -1)] [$(printf '%s\n' "$fnt" | tail -1)] [$(printf '%s\n' "$fnf" | tail -1)] $( [ "$fn_t1" = "$fn_t2" ] || echo 'brief case wrote'; [ "$fn_t3" = "$fn_t4" ] || echo 'template case wrote')"
# (g) two clones each add an entry to one item: no truth file conflicts (each entry is its own new file), the
# generated files are regenerated by check, and both entries are on the merged item.
newtmp TGW; TG="$TGW/ws"; mkws TG >/dev/null 2>&1 || bad "two-clone probe: fresh install failed"
tgc() { git -C "$TG" -c user.email=smoke@example.invalid -c user.name=smoke "$@"; }
tge() { ( cd "$TG" && python3 "$ENG" "$@" ); }
( tge agenda-add --id A1-k2 --title one --author person:smoke && tgc init -q && tgc add -A && tgc commit -qm base \
  && tgc checkout -q -b one && tge agenda-entry A1-k2 --kind note --author person:smoke --source phase:P1 --body one && tgc add -A && tgc commit -qm one \
  && tgc checkout -q - && tgc checkout -q -b two && tge agenda-entry A1-k2 --kind issue --author agent:smoke --source phase:P1 --body two && tgc add -A && tgc commit -qm two ) >/dev/null 2>&1 \
  || bad "two-clone probe: setup failed"
tgc merge -q --no-edit one >/dev/null 2>&1; tg_conf=$(tgc diff --name-only --diff-filter=U | tr '\n' ' ')
tg_truth=$(printf '%s\n' $tg_conf | grep -vxE 'works/(state\.json|index\.json|backlog\.md|agenda\.md)')
( for f in $tg_conf; do tgc checkout --theirs -- "$f" || exit 1; done; tge check && tgc add -A && tgc commit -qm merge ) >/dev/null 2>&1
[ -z "$tg_truth" ] && [ "$(ls "$TG/works/agenda/A1-k2/entries" | wc -l | tr -d ' ')" = 2 ] && tge check --no-rebuild >/dev/null 2>&1 \
  && [ -z "$(tgc status --porcelain)" ] && tge agenda-show A1-k2 | grep -qx 'items: 2 (2 open, 0 done, 0 dismissed)' \
  && ok "two clones each add an entry to A1-k2 and merge with no truth-file conflict (only generated files: ${tg_conf:-none}); after check both entries are on the item, valid and clean" \
  || bad "two clones' entries did not merge clean -- conflicted: $tg_conf / truth: $tg_truth"

# ---------------------------------------------------------------------------
echo "== Test 74: the agenda commands agents guess (P141) -- agenda-list and agenda list run as agenda (same output, same exit code); agenda-item add --kind task is accepted and agenda-show lists it as task, --kind bogus is still refused, nothing written; agenda-split naming every item of an agenda prints advice: and splits =="
newtmp GAW; GA="$GAW/ws"; mkws GA >/dev/null 2>&1 || bad "guessed-agenda probe: fresh install failed"
ga() { ( cd "$GA" && python3 "$ENG" "$@" ); }
ga_tree() { ( cd "$GA" && find works -type f | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done ); }
ga agenda-add --id A1-ab --title "guessed" --author person:smoke >/dev/null 2>&1 || bad "guessed-agenda probe: agenda-add failed"
ga_a=$(ga agenda 2>&1); ga_a_rc=$?; ga_l=$(ga agenda-list 2>&1); ga_l_rc=$?; ga_s=$(ga agenda list 2>&1); ga_s_rc=$?
ga_t=$(ga agenda-item add A1-ab --kind task --author agent:x --source y:z --body "a task" 2>&1); ga_t_rc=$?
ga_show=$(ga agenda-show A1-ab 2>&1)
ga_t1=$(ga_tree); ga_b=$(ga agenda-item add A1-ab --kind bogus --author agent:x --source y:z --body b 2>&1); ga_b_rc=$?; ga_t2=$(ga_tree)
ga agenda-item add A1-ab --kind note --author agent:x --source y:z --body "a note" >/dev/null 2>&1
ga_refs=$(printf '%s\n' "$(ga agenda-show A1-ab 2>&1)" | sed -nE 's/^- (A1-ab\/[0-9a-z]{4})  .*/\1/p' | tr '\n' ' ')
ga_sp=$(ga agenda-split A1-ab $ga_refs --title "all of it" --author person:smoke --id A2-cd 2>&1); ga_sp_rc=$?
[ "$ga_a_rc" -eq 0 ] && [ "$ga_l_rc" -eq "$ga_a_rc" ] && [ "$ga_s_rc" -eq "$ga_a_rc" ] && [ "$ga_l" = "$ga_a" ] && [ "$ga_s" = "$ga_a" ] \
  && [ "$ga_t_rc" -eq 0 ] && printf '%s\n' "$ga_t" | grep -qE '^added item A1-ab/[0-9a-z]{4} .*: task by agent:x \(y:z\)$' \
  && printf '%s\n' "$ga_show" | grep -qE '^- A1-ab/[0-9a-z]{4}  open  task  by agent:x  .*\(y:z\)$' \
  && [ "$ga_b_rc" -eq 2 ] && printf '%s\n' "$ga_b" | grep -q "invalid choice: 'bogus'" && [ "$ga_t1" = "$ga_t2" ] \
  && [ "$ga_sp_rc" -eq 0 ] && printf '%s\n' "$ga_sp" | grep -q '^advice: agenda-split takes every item of A1-ab' \
  && [ "$(printf '%s\n' "$ga_sp" | grep -c '')" = 2 ] && printf '%s\n' "$ga_sp" | tail -1 | grep -qx 'split 2 items of A1-ab into A2-cd: all of it' \
  && [ "$(ls "$GA/works/agenda/A2-cd/entries" | wc -l | tr -d ' ')" = 2 ] && [ -z "$(ls "$GA/works/agenda/A1-ab/entries")" ] \
  && [ "$(agenda_key "$GA" A1-ab status)" = open ] && ga check >/dev/null 2>&1 \
  && ok "agenda-list and agenda list print what agenda prints, exit 0; --kind task is accepted and listed as task; --kind bogus is refused (exit 2), nothing written; agenda-split of every item prints advice: and moves both items to A2-cd, A1-ab stays Open with none (no auto-close); check passes" \
  || bad "guessed agenda commands wrong -- rc=$ga_a_rc/$ga_l_rc/$ga_s_rc/$ga_t_rc/$ga_b_rc/$ga_sp_rc [$ga_l] [$ga_t] [$ga_b] [$ga_sp] refs=$ga_refs"

# ---------------------------------------------------------------------------
echo "== Test 75: the phase and slice commands agents guess (P141) -- worktree list runs as worktree status (same output, same exit code); phase list, phase show P1, phase status P1 (no status) and route P1.S1 each exit 2 with one line naming the right command, never argparse's invalid choice; an unknown verb still gets argparse's usage; slice deps on a done slice prints advice: and exits 0, nothing written =="
newtmp GPW; GP="$GPW/ws"; mkws GP >/dev/null 2>&1 || bad "guessed-phase probe: fresh install failed"
gp() { ( cd "$GP" && python3 "$ENG" "$@" ); }
gp_tree() { ( cd "$GP" && find works -type f | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done ); }
{ gp phase new --phase P1 --name "Guess probe" --objective "guessed commands" && gp slice new --phase P1 --slice P1.S1 --name s1 \
  && gp slice start P1.S1 && gp slice finish P1.S1 --outcome x; } >/dev/null 2>&1 || bad "guessed-phase probe: setup failed"
gp_ws=$(gp worktree status 2>&1); gp_ws_rc=$?; gp_wl=$(gp worktree list 2>&1); gp_wl_rc=$?
gp_one() {  # <expected text> <argv...>: exit 2, one line holding the text, no invalid choice
  local _want=$1 _out _rc; shift; _out=$(gp "$@" 2>&1); _rc=$?
  [ "$_rc" -eq 2 ] && [ "$(printf '%s\n' "$_out" | grep -c '')" = 1 ] && printf '%s\n' "$_out" | grep -qF -- "$_want" \
    && ! printf '%s\n' "$_out" | grep -q 'invalid choice' || { gp_one_bad="$gp_one_bad [$* -> $_rc: $_out]"; return 1; }
}
gp_one_bad=""
gp_one 'works/backlog.md' phase list; gp_one 'sikstack find P1' phase show P1; gp_one 'sikstack section P1' phase show P1
gp_one 'sikstack find P1' phase status P1; gp_one 'sikstack-adapter route P1.S1' route P1.S1
gp_nv=$(gp nosuchverb 2>&1); gp_nv_rc=$?
gp_t1=$(gp_tree); gp_d=$(gp slice deps P1.S1 --depends-on none 2>&1); gp_d_rc=$?; gp_t2=$(gp_tree)
[ "$gp_wl_rc" -eq "$gp_ws_rc" ] && [ "$gp_wl" = "$gp_ws" ] && [ -z "$gp_one_bad" ] \
  && [ "$gp_nv_rc" -eq 2 ] && printf '%s\n' "$gp_nv" | grep -q "invalid choice: 'nosuchverb'" \
  && [ "$gp_d_rc" -eq 0 ] && printf '%s\n' "$gp_d" | grep -qx 'advice: slice deps P1.S1: the slice is done, so a declaration has no effect; nothing was written' \
  && [ "$gp_t1" = "$gp_t2" ] \
  && ok "worktree list prints what worktree status prints (exit $gp_ws_rc); phase list, phase show, phase status P1 and route each exit 2 with one line naming the right command; nosuchverb still gets argparse's invalid choice (exit 2); slice deps on a done slice prints advice:, exits 0 and writes nothing" \
  || bad "guessed phase commands wrong -- rc=$gp_ws_rc/$gp_wl_rc/$gp_nv_rc/$gp_d_rc pointers:$gp_one_bad [$gp_d] tree $( [ "$gp_t1" = "$gp_t2" ] && echo same || echo changed)"
