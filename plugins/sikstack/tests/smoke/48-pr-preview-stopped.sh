# tests/smoke/48-pr-preview-stopped.sh: a re-preview stopped at any write point leaves the branch's earlier preview
# whole -- its entry, every file it names and the Library version it records unchanged -- and a finished one leaves
# only what its entry names. Test 88.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 88: a stopped re-preview leaves the earlier one whole -- feat/a previewed with --asset home, then --asset settings (a new name, or home again) stopped at each write point (tests/preview_stop.py: Ctrl-C or SIGKILL during the Library save, phase.json's write failing after the save or after the local file, SIGKILL there, the local file's write failing, a read-only topics/): the entry and every file it names keep their bytes and the reread matches; the replacement run to the end then leaves only the files its entry names; check passes. Against the fake sikstack's versions, a re-preview stopped once its save landed leaves the entry and the printed url (?v=<n>) on the version holding the entry's title and screenshots; a save answering no Library path stays local; case-alike asset names are refused =="
newtmp PSW; PSW=$(cd "$PSW" && pwd -P); mkdir -p "$PSW/cap"
python3 -c 'import base64,sys; open(sys.argv[1],"wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))' "$PSW/cap/base.png"
for t in home settings; do { cat "$PSW/cap/base.png"; printf '%s' "$t"; } > "$PSW/cap/$t.png"; done
ps_bad=""
# psrun <start: lib|local> <stop>...: one host; feat/a previewed with home, each stop then replaces it with settings
# (alternating the new name and home), and the replacement then runs to the end
psrun() { local start=$1 h="$PSW/$1" n=0 stop name s o; shift
  psk() { ( cd "$h" && python3 "$ENG" "$@" 2>&1 ); }
  pss() { ( cd "$h" && python3 "$PLUGIN/tests/preview_stop.py" "$@" 2>&1 ); }
  { mkhost "$h" && echo a > "$h/a.txt" && git -C "$h" add a.txt && git -C "$h" commit -qm "chore: base" \
    && psk phase new --phase P1 --name "Stopped" --objective toy && psk gate P1 require && psk slice finish P1.DECOMP --outcome cut \
    && psk pr branch P1 --name feat/a && echo b >> "$h/a.txt" && git -C "$h" commit -qam "feat: b" && mkdir -p "$h/.sikstack/works/phases/active/P1/topics" \
    && printf '## Summary\n\nPart a.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne.\n\n## Why\n\nAsked.\n\n## Related issue\n\nNone.\n' \
         > "$h/.sikstack/works/phases/active/P1/topics/pr-body.md"; } > "$PSW/setup-$start.txt" 2>&1 || ps_bad="$ps_bad [$start setup: $(tail -3 "$PSW/setup-$start.txt")]"
  pss run "$([ "$start" = lib ] && echo lib_ok || echo local)" P1 --branch feat/a --title "Part a" --asset home="$PSW/cap/home.png" > "$PSW/$start-0.txt"
  pss snap P1 "$PSW/$start.snap"
  for stop in "$@"; do n=$((n + 1)); name=$([ $((n % 2)) = 1 ] && echo settings || echo home)
    T="$h/.sikstack/works/phases/active/P1/topics"
    if [ "$stop" = ro ]; then chmod a-w "$T"; pss run local P1 --branch feat/a --asset "$name=$PSW/cap/settings.png" > "$PSW/$start-$stop.txt"; chmod u+w "$T"
    else { pss run "$stop" P1 --branch feat/a --asset "$name=$PSW/cap/settings.png"; } > "$PSW/$start-$stop.txt" 2>&1; fi
    s=$(pss same P1 "$PSW/$start.snap")
    grep -q '^rc=0$' "$PSW/$start-$stop.txt" && ps_bad="$ps_bad [$start $stop: not stopped]"
    [ "$(printf '%s\n' "$s" | head -1)" = SAME ] && printf '%s\n' "$s" | grep -qx 'preview_match feat/a: match \[\]' || ps_bad="$ps_bad [$start $stop $name: $s]"
  done
  pss run "$([ "$start" = lib ] && echo lib_ok || echo local)" P1 --branch feat/a --asset home="$PSW/cap/settings.png" > "$PSW/$start-end.txt"
  o=$(pss clean P1 "$PSW/$start.snap"); [ "$o" = CLEAN ] && psk check --no-rebuild > "$PSW/check-$start.txt" \
    && [ "$(python3 -c 'import json,sys; print([s["path"] for s in json.load(open(sys.argv[1]))["previews"][0]["shots"]])' "$h/.sikstack/works/phases/active/P1/phase.json")" = "['topics/$(shot_copy "" feat/a "$PSW/cap/settings.png")']" ] \
    || ps_bad="$ps_bad [$start to the end: $o $(cat "$PSW/$start-end.txt" "$PSW/check-$start.txt" | tail -3)]"; }
psrun lib save_int save_kill lib_entry local_md local_entry
psrun local ro save_int lib_entry local_md local_entry local_kill  # ro first: a later run finds its files added
[ -z "$ps_bad" ] && ok "an --asset re-preview stopped at each write point (Ctrl-C or SIGKILL during the save, phase.json's write failing after the save or the local file, SIGKILL there, the local file's write failing, a read-only topics/), from a Library and from a local preview, under a new name and the same: the entry and every file it names keep their bytes and the reread matches; run to the end, only the new copy and the files the entry names remain; check passes" \
  || bad "a stopped re-preview --$ps_bad"
# The Library's side, against the fake sikstack, which keeps every version: a re-preview stopped once its save landed
# leaves a newer version the reader offers ("Read v2"), never the preview; the entry and the url the first preview
# printed stay on the version whose title and screenshots are the entry's. A save answering no Library path stays local (no refusal after a landed save).
newtmp PLW; PLW=$(cd "$PLW" && pwd -P); PLH="$PLW/h"; PLX="$PLW/xdg"; PLT="$PLH/.sikstack/works/phases/active/P1/topics"
PLK="pl-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$PLK" > "$PLW/key"; chmod 600 "$PLW/key"
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$PLW/fake" --port-file "$PLW/port" --key-file "$PLW/key" --project proj-1 --org org-1 --lifetime 900 > "$PLW/fake.txt" 2>&1 &
PL_PID=$!
for _ in $(seq 1 100); do [ -s "$PLW/port" ] && break; sleep 0.1; done
PLS="http://127.0.0.1:$(cat "$PLW/port" 2>/dev/null)"
pl() { ( cd "$PLH" && XDG_CONFIG_HOME="$PLX" CLAUDE_PLUGIN_DATA="$PLW/data" SIKSTACK_SERVER="$PLS" python3 "$ENG" "$@" ) 2>&1; }
pls() { ( cd "$PLH" && XDG_CONFIG_HOME="$PLX" CLAUDE_PLUGIN_DATA="$PLW/data" SIKSTACK_SERVER="$PLS" python3 "$PLUGIN/tests/preview_stop.py" "$@" ) 2>&1; }
fake_ctl "$PLS" '{"library_keys": {"vk_org1key0001": "org-1"}, "library_projects": {"org-1": [{"id": "proj-1", "name": "toy-project"}]}}'
pl_bad=""
{ mkhost "$PLH" && echo a > "$PLH/a.txt" && git -C "$PLH" add a.txt && git -C "$PLH" commit -qm "chore: base" \
  && pl phase new --phase P1 --name "Pinned" --objective toy && pl gate P1 require && pl slice finish P1.DECOMP --outcome cut \
  && pl pr branch P1 --name feat/a && echo b >> "$PLH/a.txt" && git -C "$PLH" commit -qam "feat: b" \
  && git -C "$PLH/.sikstack" add -A && git -C "$PLH/.sikstack" commit -qm plan; } > "$PLW/setup.txt" 2>&1 || pl_bad="$pl_bad [setup: $(tail -3 "$PLW/setup.txt")]"
( pl link --no-browser --wait 30 > "$PLW/link.txt"; echo "rc=$?" >> "$PLW/link.txt" ) &
pl_bg=$!
for _ in $(seq 1 150); do grep -q '^code: \|^rc=' "$PLW/link.txt" 2>/dev/null && break; sleep 0.1; done
pl_code=$(code_of "$PLW/link.txt"); [ -n "$pl_code" ] && curl -s -X POST "$PLS/_fake/sign-in" -d "{\"code\":\"$pl_code\",\"state\":\"approved\"}" >/dev/null
wait "$pl_bg"; grep -qx 'rc=0' "$PLW/link.txt" || pl_bad="$pl_bad [link: $(cat "$PLW/link.txt")]"
python3 - "$PLX/sikstack/library-keys.json" "$PLS" <<'PY'
import json, os, sys
os.makedirs(os.path.dirname(sys.argv[1]), mode=0o700, exist_ok=True)
org = {"key": "vk_org1key0001", "org_id": "org-1", "org_name": "org-1", "email": "me@example.invalid", "saved_at": "2026-12-10T00:00:00Z"}
fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600); os.write(fd, json.dumps({sys.argv[2]: {**org, "orgs": {"org-1": org}}}).encode()); os.close(fd)
PY
mkdir -p "$PLT"; printf '## Summary\n\nPart a.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne.\n\n## Why\n\nAsked.\n\n## Related issue\n\nNone.\n' > "$PLT/pr-body.md"
o=$(pl pr preview P1 --branch feat/a --title "Part a" --asset home="$PSW/cap/home.png")
printf '%s\n' "$o" | grep -q "^pr_preview=host:feat/a url=$PLS/documents/41?v=1 rel_path=.* version=1 " && [ "$(pls pinned P1 "$PLS")" = "PINNED v1/1" ] \
  || pl_bad="$pl_bad [v1: $o $(pls pinned P1 "$PLS")]"
pls snap P1 "$PLW/snap"; n=1
# plcell <stop> <want> <args...>: stopped once the save landed; the entry and its files as they were, still the version
# the printed url opens (v1), the reread <want>; sync clears the stopped command, keeping a copy it had added
plcell() { local stop=$1 want=$2 s p; shift 2; n=$((n + 1)); pls run "$stop" P1 --branch feat/a "$@" > "$PLW/$stop-$n.txt"
  s=$(pls same P1 "$PLW/snap")
  grep -q '^rc=0$' "$PLW/$stop-$n.txt" && pl_bad="$pl_bad [$stop $*: not stopped]"
  [ "$(pls pinned P1 "$PLS")" = "PINNED v1/$n" ] && [ "$(printf '%s\n' "$s" | head -1)" = SAME ] \
    && printf '%s\n' "$s" | grep -qx "preview_match feat/a: $want" || pl_bad="$pl_bad [$stop $*: $(pls pinned P1 "$PLS") $s]"
  pl sync > "$PLW/sync-$n.txt"
  for p in $(sed -n 's/^interrupted  *\([^ ]*\) .*/\1/p' "$PLW/sync-$n.txt"); do pl sync --keep local "$p" >> "$PLW/sync-$n.txt"; done; }
plcell landed_int "match \[\]" --title "Part a, renamed"
plcell landed_kill "match \[\]" --asset settings="$PSW/cap/settings.png"
plcell landed_entry "match \[\]" --title "Part a, renamed" --asset settings="$PSW/cap/settings.png"
plcell landed_kill "match \[\]" --title "Part a, renamed"
plcell landed_entry "match \[\]" --asset settings="$PSW/cap/settings.png"
plcell landed_int "match \[\]" --title "Part a, renamed" --asset settings="$PSW/cap/settings.png"
cp "$PLT/pr-body.md" "$PLW/body"; printf 'More.\n' >> "$PLT/pr-body.md"
plcell landed_int "changed \['its body file'\]"
cp "$PLW/body" "$PLT/pr-body.md"
# case-alike asset names are refused before any save (close copies each to <name><ext>: one file on a case-blind disk)
o=$(pl pr preview P1 --branch feat/a --asset Home="$PSW/cap/home.png" --asset home="$PSW/cap/settings.png"); o_rc=$?
[ "$o_rc" != 0 ] && printf '%s\n' "$o" | grep -q "'home' is given twice (names compare case-blind) -- nothing was written" \
  && [ "$(pls pinned P1 "$PLS")" = "PINNED v1/$n" ] || pl_bad="$pl_bad [Home and home: rc $o_rc $o]"
# a save answering no Library path is a failed save: the local file, exit 0, the landed version never the preview
o=$(pls run landed_rel P1 --branch feat/a --title "Part a, local"); n=$((n + 1))
printf '%s\n' "$o" | grep -q '^rc=0$' && printf '%s\n' "$o" | grep -q 'stayed local -- the Library save failed (the save answered a path that is no Library path' \
  && [ "$(pls pinned P1 "$PLS")" = LOCAL ] && pls same P1 "$PLW/snap" | grep -qx 'preview_match feat/a: match \[\]' || pl_bad="$pl_bad [no Library path: $o]"
# run to the end: the entry and the printed url name the newest version, which holds its title and screenshot
o=$(pl pr preview P1 --branch feat/a --title "Part a, final" --asset settings="$PSW/cap/settings.png"); n=$((n + 1))
printf '%s\n' "$o" | grep -q "^pr_preview=host:feat/a url=$PLS/documents/41?v=$n rel_path=.* version=$n " && [ "$(pls pinned P1 "$PLS")" = "PINNED v$n/$n" ] \
  && pl check --no-rebuild | grep -q 'Workflow validation passed' || pl_bad="$pl_bad [to the end: $o $(pls pinned P1 "$PLS")]"
kill "$PL_PID" 2>/dev/null; wait "$PL_PID" 2>/dev/null
[ -z "$pl_bad" ] && ok "a Library re-preview (the title, the screenshots, both, the body) stopped once its save landed (Ctrl-C, SIGKILL, phase.json's write failing): the entry, its files and the url the preview printed (?v=1) stay on the version holding the entry's title and screenshots, the newer one only offered by the reader, never the preview; the reread matches (a body change reads changed); case-alike asset names and a save answering no Library path (the local file, exit 0) follow no landed save into a refusal; run to the end, the entry and the url name the newest version; check passes" \
  || bad "a Library re-preview stopped after its save --$pl_bad"
