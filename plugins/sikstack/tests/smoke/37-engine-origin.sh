# tests/smoke/37-engine-origin.sh: the stamp alone judges an engine in a linked checkout (P172; P131's origin rule is
# gone), Test 63. (The entries no longer follow Claude Code's installed version: they follow the shared engine, Test 111.)
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 63: the stamp alone (P172) -- in a linked checkout an engine is judged by the stamp only, never by where it runs from (copies of this plugin outside any plugin cache, no installed_plugins.json anywhere): a later release writes and raises the stamp on disk and in sikstack; an older one refuses a write in one line naming the update for Claude Code and for Antigravity, with nothing sent, the web inbox left pending and the stamp kept on disk and in sikstack, and its read runs with one warning line; link by a later release than the stamp on its disk joins the project =="
# eo_copy <var> <version>: a copy of this plugin whose plugin.json says <version> (a later release than this one,
# listed atop its CHANGELOG); <var> is set to its workflow.py.
eo_copy() { local _eod; newtmp _eod; cp -R "$PLUGIN/." "$_eod/"; python3 - "$_eod" "$2" <<'PY'
import json, sys
d, v = sys.argv[1:]
p = f"{d}/.claude-plugin/plugin.json"; j = json.load(open(p)); old = j["version"]; j["version"] = v; open(p, "w").write(json.dumps(j, indent=2) + "\n")
c = f"{d}/CHANGELOG.md"; t = open(c).read(); i = t.index(f"## {old} — ")
later = ("0.98.0", "0.99.0"); newer = later[:later.index(v) + 1]
open(c, "w").write(t[:i] + "".join(f"## {u} — 2099-01-01\n\n- a later release.\n\n" for u in reversed(newer)) + t[i:])
PY
printf -v "$1" '%s' "$_eod/scripts/workflow.py"; }
eo_copy EO98 0.98.0; eo_copy EO99 0.99.0
EO_RUN=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$PLUGIN/.claude-plugin/plugin.json")
eo_stamp() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$1/works/engine.json" 2>/dev/null || echo none; }
newtmp EO; printf 'origin-key\n' > "$EO/key"; chmod 600 "$EO/key"
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$EO/fake" --port-file "$EO/port" --key-file "$EO/key" \
  --project proj-1 --org org-1 --lifetime 600 > "$EO/fake.txt" 2>&1 &
EO_PID=$!
for _ in $(seq 1 100); do [ -s "$EO/port" ] && break; sleep 0.1; done
EOS="http://127.0.0.1:$(cat "$EO/port" 2>/dev/null)"
# eo_sent <mark>: how many requests since <mark> change sikstack (anything but head, manifest, fetch, the inbox's list).
eo_sent() { tail -n +"$(( $1 + 1 ))" "$EO/fake/requests.jsonl" 2>/dev/null | python3 -c 'import json, sys
for l in sys.stdin:
    if l.strip():
        e = json.loads(l); print(e.get("method"), e.get("route") or str(e.get("path") or "").rsplit("/", 1)[-1])' \
  | grep -cvE '^(GET head|GET manifest|POST fetch|GET inbox)$'; }
eo_cloud() { fake_get "$EOS" "/_fake/file?path=works/engine.json" | python3 -c 'import json, sys; print(json.load(sys.stdin)["version"])' 2>/dev/null || echo none; }
eo_state() { fake_get "$EOS" /_fake/inbox | python3 -c 'import json, sys; print({e["id"]: e["state"] for e in json.load(sys.stdin)["entries"]}.get(sys.argv[1]))' "$1"; }
# eo_run <checkout> <engine> <args>...: one engine command in $EO/<checkout>/.sikstack.
eo_run() { local _c=$1 _e=$2; shift 2; ( cd "$EO/$_c/.sikstack" && XDG_CONFIG_HOME="$EO/x$_c" python3 "$_e" "$@" ); }
mkhost "$EO/a" >/dev/null 2>&1
printf 'origin-key\n' | eo_run a "$ENG" link "$EOS/projects/proj-1" --paste-key > "$EO/link-a.txt" 2>&1; eo_la=$?
EOA="$EO/a/.sikstack"
eo_id=$(python3 - "$EOS" <<'PY'
import http.client, json, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1]); c = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
c.request("POST", "/_fake/inbox", json.dumps({"kind": "add", "minted_id": "A3-x2", "items": ["A3-x2"], "fields": {"title": "from the web"}}), {"Content-Type": "application/json"})
print(json.loads(c.getresponse().read())["id"])
PY
)
[ "$eo_la" = 0 ] && [ -n "$eo_id" ] && [ "$(eo_stamp "$EOA")" = "$EO_RUN" ] && [ "$(eo_cloud)" = "$EO_RUN" ] \
  || bad "Test 63's setup failed -- link rc=$eo_la ($(tail -1 "$EO/link-a.txt")) inbox=$eo_id stamp=$(eo_stamp "$EOA") cloud=$(eo_cloud)"
# (a) a later release, run from a copy no harness installed: it writes and raises the stamp, the ordinary upgrade.
eo_run a "$EO98" phase new --phase P1 --name One --objective o > "$EO/a1.txt" 2>&1; eo_rc=$?
[ "$eo_rc" = 0 ] && [ "$(eo_stamp "$EOA")" = 0.98.0 ] && [ "$(eo_cloud)" = 0.98.0 ] && [ -n "$(fake_get "$EOS" "/_fake/file?path=works/phases/active/P1/phase.json")" ] \
  && ok "linked, 0.98.0 run from a copy outside any plugin cache over a stamp of $EO_RUN: phase new writes, sends, and raises the stamp to 0.98.0 on disk and in sikstack" \
  || bad "a later engine from an uninstalled copy did not raise the stamp -- rc=$eo_rc stamp=$(eo_stamp "$EOA") cloud=$(eo_cloud) ($(tail -2 "$EO/a1.txt" | tr '\n' ' '))"
printf '\na hand edit a refused engine must not send\n' >> "$EOA/docs/current/operations.md"
# (b) an older engine: a write refuses in one line naming each harness's update, before any effect.
eo_upd="restart the app this sikstack runs in to load the updated plugin, after updating it there first if this machine's install is older (Claude Code: \`claude plugin update sikstack@sikstack\`; Antigravity: \`agy plugin install\` its newer sikstack bundle)"
eo_want="sikstack $EO_RUN is older than sikstack 0.98.0, which last wrote this workspace (.sikstack/works/engine.json), so it writes nothing: $eo_upd -- nothing was written (on a deliberate rollback to $EO_RUN: set that file's version to \"$EO_RUN\" and commit it)"
eo_m=$(fake_mark "$EO"); eo_o=$(eo_run a "$ENG" section P1 Now --append <<< "- a note" 2>&1); eo_rc=$?; eo_s=$(eo_sent "$eo_m")
[ "$eo_rc" = 1 ] && [ "$eo_o" = "$eo_want" ] && [ "$eo_s" = 0 ] && [ "$(eo_state "$eo_id")" = pending ] \
  && [ "$(eo_stamp "$EOA")" = 0.98.0 ] && [ "$(eo_cloud)" = 0.98.0 ] && [ ! -e "$EOA/.hi2vi/journal.json" ] \
  && ok "linked, $EO_RUN under a stamp of 0.98.0: section refuses in one line naming the update for Claude Code and for Antigravity; nothing sent (the hand edit kept back), the inbox pending, the stamp kept on disk and in sikstack" \
  || bad "an older engine's write is wrong -- rc=$eo_rc sent=$eo_s inbox=$(eo_state "$eo_id") stamp=$(eo_stamp "$EOA") cloud=$(eo_cloud) out=[$eo_o]"
# (c) its read runs, with one warning line and nothing sent.
eo_m=$(fake_mark "$EO"); eo_out=$(eo_run a "$ENG" next 2>"$EO/err.txt"); eo_rc=$?; eo_s=$(eo_sent "$eo_m")
[ "$eo_rc" = 0 ] && [ -n "$eo_out" ] && [ "$(grep -c . "$EO/err.txt")" = 1 ] && [ "$eo_s" = 0 ] && [ "$(eo_state "$eo_id")" = pending ] \
  && grep -qxF "warning: sikstack $EO_RUN is older than sikstack 0.98.0, which last wrote this workspace (.sikstack/works/engine.json): this command ran read-only and rebuilt nothing; $eo_upd" "$EO/err.txt" \
  && [ "$(eo_stamp "$EOA")" = 0.98.0 ] \
  && ok "its next exits 0 with its output and ends with one warning line naming both harnesses' update; nothing sent, the inbox pending" \
  || bad "an older engine's read is wrong -- rc=$eo_rc sent=$eo_s inbox=$(eo_state "$eo_id") err=[$(cat "$EO/err.txt")]"
# (d) link by a later release than its disk's stamp joins a project sikstack holds at an older one.
mkhost "$EO/c" >/dev/null 2>&1
eo_f=$(printf 'origin-key\n' | eo_run c "$EO99" link "$EOS/projects/proj-1" --paste-key 2>&1); eo_rc=$?
[ "$eo_rc" = 0 ] && [ -f "$EO/c/.sikstack/.hi2vi/base.json" ] && grep -q '^\[cloud\]' "$EO/c/.sikstack/config.toml" \
  && ok "link by 0.99.0 from a checkout whose disk stamp is $EO_RUN joins the project sikstack holds at 0.98.0" \
  || bad "a later engine's link was refused -- rc=$eo_rc [$eo_f]"
kill "$EO_PID" 2>/dev/null; wait "$EO_PID" 2>/dev/null
