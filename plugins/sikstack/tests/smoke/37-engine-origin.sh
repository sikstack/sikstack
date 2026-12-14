# tests/smoke/37-engine-origin.sh: the engine's origin in a linked checkout (P131), Test 63; the entries following the
# installed version (W1), Test 70.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 63: the engine's origin (P131) -- in a linked checkout an engine Claude Code did not install (no installed_plugins.json row for its root) refuses every write when its version differs from the stamp, later or older, in one line naming SIKSTACK_ENGINE_RAISE, with nothing sent, the web inbox left pending and the stamp kept on disk and in sikstack, and a read runs with one warning line; at the stamp's version it writes and answers the inbox; the installed engine (a scratch installed_plugins.json) raises a later stamp and an older one gets the update refusal; SIKSTACK_ENGINE_RAISE=1 lets a non-installed engine raise it; link refuses a differing disk stamp before any request and a differing stamp sikstack holds after its reads; an unreadable installed_plugins.json counts as not installed; installed_plugins.json is read at the top of CLAUDE_CODE_PLUGIN_CACHE_DIR when it is set, over CLAUDE_CONFIG_DIR's; a local workspace is unchanged =="
# eo_copy <var> <version>: a copy of this plugin whose plugin.json says <version> (a later release than this one,
# listed atop its CHANGELOG); <var> is set to its workflow.py, <var>R to its root as the engine resolves it.
eo_copy() { local _eod; newtmp _eod; cp -R "$PLUGIN/." "$_eod/"; python3 - "$_eod" "$2" <<'PY'
import json, sys
d, v = sys.argv[1:]
p = f"{d}/.claude-plugin/plugin.json"; j = json.load(open(p)); old = j["version"]; j["version"] = v; open(p, "w").write(json.dumps(j, indent=2) + "\n")
c = f"{d}/CHANGELOG.md"; t = open(c).read(); i = t.index(f"## {old} — ")
later = ("0.98.0", "0.99.0", "0.99.5"); newer = later[:later.index(v) + 1]
open(c, "w").write(t[:i] + "".join(f"## {u} — 2099-01-01\n\n- a later release.\n\n" for u in reversed(newer)) + t[i:])
PY
printf -v "$1" '%s' "$_eod/scripts/workflow.py"; printf -v "${1}R" '%s' "$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$_eod")"; }
eo_copy EO98 0.98.0; eo_copy EO99 0.99.0; eo_copy EO995 0.99.5
EO_RUN=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$PLUGIN/.claude-plugin/plugin.json")
EO_RUNR=$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$PLUGIN")
eo_stamp() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$1/works/engine.json" 2>/dev/null || echo none; }
# eo_cfg <dir> <plugin root>: a Claude Code config folder whose installed_plugins.json lists that root for sikstack@sikstack.
eo_cfg() { mkdir -p "$1/plugins" && python3 -c 'import json, sys
row = {"scope": "user", "installPath": sys.argv[2], "version": "x", "installedAt": "2026-12-11T00:00:00.000Z"}
json.dump({"version": 2, "plugins": {"sikstack@sikstack": [row], "other@elsewhere": [{"scope": "user", "installPath": "/nowhere"}]}}, open(sys.argv[1], "w"))' "$1/plugins/installed_plugins.json" "$2"; }
newtmp EO; printf 'origin-key\n' > "$EO/key"; chmod 600 "$EO/key"
EO_NONE="$CLAUDE_CONFIG_DIR"   # the suite's scratch config: no installed_plugins.json, so no engine is installed
eo_cfg "$EO/cfg98" "$(dirname "$(dirname "$EO98")")"; eo_cfg "$EO/cfgrun" "$PLUGIN"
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
# eo_run <checkout> <config> <engine> <args>...: one engine command in $EO/<checkout>/.sikstack, Claude Code's config at <config>.
eo_run() { local _c=$1 _cfg=$2 _e=$3; shift 3; ( cd "$EO/$_c/.sikstack" && CLAUDE_CONFIG_DIR="$_cfg" XDG_CONFIG_HOME="$EO/x$_c" python3 "$_e" "$@" ); }
mkhost "$EO/a" >/dev/null 2>&1
printf 'origin-key\n' | eo_run a "$EO_NONE" "$ENG" link "$EOS/projects/proj-1" --paste-key > "$EO/link-a.txt" 2>&1; eo_la=$?
EOA="$EO/a/.sikstack"
eo_id=$(python3 - "$EOS" <<'PY'
import http.client, json, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1]); c = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
c.request("POST", "/_fake/inbox", json.dumps({"kind": "add", "minted_id": "A3-x2", "items": ["A3-x2"], "fields": {"title": "from the web"}}), {"Content-Type": "application/json"})
print(json.loads(c.getresponse().read())["id"])
PY
)
printf '\na hand edit a refused engine must not send\n' >> "$EOA/docs/current/operations.md"
[ "$eo_la" = 0 ] && [ -n "$eo_id" ] && [ "$(eo_stamp "$EOA")" = "$EO_RUN" ] && [ "$(eo_cloud)" = "$EO_RUN" ] \
  || bad "Test 63's setup failed -- link rc=$eo_la ($(tail -1 "$EO/link-a.txt")) inbox=$eo_id stamp=$(eo_stamp "$EOA") cloud=$(eo_cloud)"
# (a) a later release, not installed: a write refuses in one line, before any effect.
eo_want_new="sikstack 0.98.0 is a later release than sikstack $EO_RUN, which last wrote this workspace (.sikstack/works/engine.json), and is not the sikstack Claude Code installed, which a linked workspace needs (this one runs from $EO98R; installed: none), so it writes nothing: run the installed \`sikstack\` instead, or set SIKSTACK_ENGINE_RAISE=1 to let this engine raise the stamp to 0.98.0 -- nothing was written"
eo_m=$(fake_mark "$EO"); eo_o=$(eo_run a "$EO_NONE" "$EO98" phase new --phase P1 --name One --objective o 2>&1); eo_rc=$?; eo_s=$(eo_sent "$eo_m")
[ "$eo_rc" = 1 ] && [ "$eo_o" = "$eo_want_new" ] && [ "$eo_s" = 0 ] && [ "$(eo_state "$eo_id")" = pending ] \
  && [ "$(eo_stamp "$EOA")" = "$EO_RUN" ] && [ "$(eo_cloud)" = "$EO_RUN" ] && [ ! -e "$EOA/works/phases/active/P1" ] && [ ! -e "$EOA/.hi2vi/journal.json" ] \
  && ok "linked, a non-installed 0.98.0 over a stamp of $EO_RUN: phase new refuses in one line naming its root, installed: none and SIKSTACK_ENGINE_RAISE; nothing sent (the hand edit kept back), the inbox pending, the stamp kept on disk and in sikstack" \
  || bad "a non-installed later engine wrote -- rc=$eo_rc sent=$eo_s inbox=$(eo_state "$eo_id") stamp=$(eo_stamp "$EOA") cloud=$(eo_cloud) out=[$eo_o]"
# (b) its read runs, with one warning line and nothing sent.
eo_m=$(fake_mark "$EO"); eo_out=$(eo_run a "$EO_NONE" "$EO98" next 2>"$EO/err.txt"); eo_rc=$?; eo_s=$(eo_sent "$eo_m")
[ "$eo_rc" = 0 ] && [ -n "$eo_out" ] && [ "$(grep -c . "$EO/err.txt")" = 1 ] && [ "$eo_s" = 0 ] && [ "$(eo_state "$eo_id")" = pending ] \
  && grep -qxF "warning: sikstack 0.98.0 is a later release than sikstack $EO_RUN, which last wrote this workspace (.sikstack/works/engine.json), and is not the sikstack Claude Code installed, which a linked workspace needs (this one runs from $EO98R; installed: none): this command ran read-only and rebuilt nothing; run the installed \`sikstack\` instead, or set SIKSTACK_ENGINE_RAISE=1 to let this engine raise the stamp to 0.98.0" "$EO/err.txt" \
  && [ "$(eo_stamp "$EOA")" = "$EO_RUN" ] \
  && ok "its next exits 0 with its output and ends with one warning line naming the override; nothing sent, the inbox pending" \
  || bad "a non-installed later engine's read is wrong -- rc=$eo_rc sent=$eo_s inbox=$(eo_state "$eo_id") err=[$(cat "$EO/err.txt")]"
# (c) at the stamp's own version a non-installed engine writes as before and answers the inbox.
eo_m=$(fake_mark "$EO"); eo_run a "$EO_NONE" "$ENG" phase new --phase P1 --name One --objective o > "$EO/c1.txt" 2>&1; eo_rc=$?; eo_s=$(eo_sent "$eo_m")
eo_run a "$EO_NONE" "$ENG" next > "$EO/c2.txt" 2>&1; eo_rc2=$?
[ "$eo_rc" = 0 ] && [ "$eo_s" -ge 1 ] && [ "$eo_rc2" = 0 ] && [ "$(eo_state "$eo_id")" = applied ] && [ -f "$EOA/works/agenda/A3-x2/agenda.json" ] && [ "$(eo_stamp "$EOA")" = "$EO_RUN" ] \
  && [ -n "$(fake_get "$EOS" "/_fake/file?path=works/phases/active/P1/phase.json")" ] \
  && ok "a non-installed engine at the stamp's version ($EO_RUN) writes and sends, and its next applies the web's add" \
  || bad "an equal non-installed engine was held back -- rc=$eo_rc sent=$eo_s next rc=$eo_rc2 inbox=$(eo_state "$eo_id") ($(tail -1 "$EO/c1.txt"))"
# (d) the installed engine (installed_plugins.json lists its root) newer than the stamp raises it: the ordinary upgrade.
eo_run a "$EO/cfg98" "$EO98" slice status P1.DECOMP in_progress > "$EO/d1.txt" 2>&1; eo_rc=$?
[ "$eo_rc" = 0 ] && [ "$(eo_stamp "$EOA")" = 0.98.0 ] && [ "$(eo_cloud)" = 0.98.0 ] \
  && ok "the same 0.98.0 copy, listed as installed, writes and raises the stamp to 0.98.0 on disk and in sikstack" \
  || bad "the installed later engine did not raise the stamp -- rc=$eo_rc stamp=$(eo_stamp "$EOA") cloud=$(eo_cloud) ($(tail -2 "$EO/d1.txt" | tr '\n' ' '))"
# (e) older and not installed: refused in the origin's line (the override never lifts it); installed: the update refusal.
eo_m=$(fake_mark "$EO"); eo_o=$(eo_run a "$EO_NONE" "$ENG" section P1 Now --append <<< "- a note" 2>&1); eo_rc=$?
eo_o2=$(SIKSTACK_ENGINE_RAISE=1 eo_run a "$EO_NONE" "$ENG" section P1 Now --append <<< "- a note" 2>&1); eo_rc2=$?
eo_o3=$(eo_run a "$EO/cfgrun" "$ENG" section P1 Now --append <<< "- a note" 2>&1); eo_rc3=$?; eo_s=$(eo_sent "$eo_m")
[ "$eo_rc" = 1 ] && [ "$eo_o" = "sikstack $EO_RUN is older than sikstack 0.98.0, which last wrote this workspace (.sikstack/works/engine.json), and is not the sikstack Claude Code installed, which a linked workspace needs (this one runs from $EO_RUNR; installed: none), so it writes nothing: run the installed \`sikstack\` instead (SIKSTACK_ENGINE_RAISE=1 lets an engine that is not installed raise the stamp, never write under a later one) -- nothing was written" ] \
  && [ "$eo_rc2" = 1 ] && printf '%s\n' "$eo_o2" | grep -q "^sikstack $EO_RUN is older than sikstack 0.98.0, .*restart Claude Code" \
  && [ "$eo_rc3" = 1 ] && [ "$eo_o3" = "$eo_o2" ] && [ "$eo_s" = 0 ] && [ "$(eo_stamp "$EOA")" = 0.98.0 ] && [ "$(eo_cloud)" = 0.98.0 ] \
  && ok "an older engine: not installed, refused in one line naming the override (which never lifts it); with the override or installed, the update refusal; nothing sent" \
  || bad "an older engine's refusal is wrong -- rc=$eo_rc [$eo_o]; override rc=$eo_rc2 [$eo_o2]; installed rc=$eo_rc3 [$eo_o3]; sent=$eo_s"
# (f) link: a checkout whose disk stamp differs is refused before any request; one whose disk matches the engine but
# joins a project sikstack holds at another release is refused after its reads (the held stamp, judged the same way).
mkhost "$EO/c" >/dev/null 2>&1; mkhost "$EO/d" >/dev/null 2>&1
printf '{\n  "version": "0.99.0"\n}\n' > "$EO/d/.sikstack/works/engine.json"; git -C "$EO/d/.sikstack" commit -qam "stamp 0.99.0"
eo_m=$(fake_mark "$EO"); eo_f1=$(printf 'origin-key\n' | eo_run c "$EO_NONE" "$EO99" link "$EOS/projects/proj-1" --paste-key 2>&1); eo_rc=$?
eo_n1=$(( $(fake_mark "$EO") - eo_m ))
eo_m=$(fake_mark "$EO"); eo_f2=$(printf 'origin-key\n' | eo_run d "$EO_NONE" "$EO99" link "$EOS/projects/proj-1" --paste-key 2>&1); eo_rc2=$?; eo_s=$(eo_sent "$eo_m")
[ "$eo_rc" = 1 ] && [ "$eo_n1" = 0 ] && printf '%s\n' "$eo_f1" | grep -qx "sikstack 0.99.0 is a later release than sikstack $EO_RUN, which last wrote this workspace (.sikstack/works/engine.json), .*SIKSTACK_ENGINE_RAISE=1 .*" \
  && [ "$eo_rc2" = 1 ] && [ "$eo_s" = 0 ] && printf '%s\n' "$eo_f2" | grep -qx "sikstack 0.99.0 is a later release than sikstack 0.98.0, which last wrote this workspace (works/engine.json in sikstack), .*SIKSTACK_ENGINE_RAISE=1 .*" \
  && [ ! -e "$EO/c/.sikstack/.hi2vi" ] && [ ! -e "$EO/d/.sikstack/.hi2vi" ] && ! grep -q '^\[cloud\]' "$EO/d/.sikstack/config.toml" && [ ! -e "$EO/xd/sikstack/workspace-keys.json" ] \
  && ok "link by a non-installed 0.99.0: a disk stamp of $EO_RUN refuses before any request; a disk at 0.99.0 joining a project held at 0.98.0 refuses after its reads, nothing sent, no key, no .hi2vi/, no [cloud] table" \
  || bad "a non-installed link went ahead -- c rc=$eo_rc requests=$eo_n1 [$eo_f1]; d rc=$eo_rc2 sent=$eo_s [$eo_f2]"
# (g) an unreadable installed_plugins.json, or one of another shape, lists no engine: refused, never a crash.
mkdir -p "$EO/cfgbad/plugins" "$EO/cfgodd/plugins"; printf '{not json' > "$EO/cfgbad/plugins/installed_plugins.json"
printf '{"plugins": {"sikstack@sikstack": {"installPath": "%s"}}}\n' "$(dirname "$(dirname "$EO99")")" > "$EO/cfgodd/plugins/installed_plugins.json"
eo_g1=$(eo_run a "$EO/cfgbad" "$EO99" phase new --phase P2 --name Two --objective o 2>&1); eo_rc=$?
eo_g2=$(eo_run a "$EO/cfgodd" "$EO99" phase new --phase P2 --name Two --objective o 2>&1); eo_rc2=$?
[ "$eo_rc" = 1 ] && [ "$eo_rc2" = 1 ] && [ "$(printf '%s\n' "$eo_g1" | grep -c .)" = 1 ] && [ "$eo_g1" = "$eo_g2" ] \
  && printf '%s\n' "$eo_g1" | grep -q "^sikstack 0.99.0 is a later release than sikstack 0.98.0, .*; installed: none), so it writes nothing" \
  && [ "$(eo_stamp "$EOA")" = 0.98.0 ] \
  && ok "an unreadable installed_plugins.json, and one whose sikstack row is not a list, count as not installed: the same one-line refusal, no traceback" \
  || bad "a bad installed_plugins.json was not read as none -- rc=$eo_rc [$eo_g1] rc=$eo_rc2 [$eo_g2]"
# (h) the override: a non-installed later engine with SIKSTACK_ENGINE_RAISE=1 raises the stamp, an upgrade from source.
SIKSTACK_ENGINE_RAISE=1 eo_run a "$EO_NONE" "$EO99" phase new --phase P2 --name Two --objective o > "$EO/h1.txt" 2>&1; eo_rc=$?
[ "$eo_rc" = 0 ] && [ "$(eo_stamp "$EOA")" = 0.99.0 ] && [ "$(eo_cloud)" = 0.99.0 ] \
  && ok "with SIKSTACK_ENGINE_RAISE=1 the non-installed 0.99.0 writes and raises the stamp to 0.99.0 on disk and in sikstack" \
  || bad "the override did not raise -- rc=$eo_rc stamp=$(eo_stamp "$EOA") cloud=$(eo_cloud) ($(tail -2 "$EO/h1.txt" | tr '\n' ' '))"
# (j) Claude Code's plugins root moved by CLAUDE_CODE_PLUGIN_CACHE_DIR holds installed_plugins.json at its top, and wins
# over CLAUDE_CONFIG_DIR's: an engine listed only there is installed (0.99.5 raises the stamp; under it 0.99.0 gets the
# update refusal), one listed only under CLAUDE_CONFIG_DIR/plugins is not while the variable is set.
eo_cfg "$EO/pc995" "$(dirname "$(dirname "$EO995")")"; eo_cfg "$EO/pc99" "$(dirname "$(dirname "$EO99")")"; eo_cfg "$EO/cfg99" "$(dirname "$(dirname "$EO99")")"
CLAUDE_CODE_PLUGIN_CACHE_DIR="$EO/pc995/plugins" eo_run a "$EO_NONE" "$EO995" phase new --phase P3 --name Three --objective o > "$EO/j1.txt" 2>&1; eo_rc=$?
eo_m=$(fake_mark "$EO")
eo_j2=$(eo_run a "$EO/cfg99" "$EO99" section P1 Now --append <<< "- a note" 2>&1); eo_rc2=$?
eo_j3=$(CLAUDE_CODE_PLUGIN_CACHE_DIR="$EO/pc99/plugins" eo_run a "$EO/cfg98" "$EO99" section P1 Now --append <<< "- a note" 2>&1); eo_rc3=$?
eo_j4=$(CLAUDE_CODE_PLUGIN_CACHE_DIR="$EO/pc995/plugins" eo_run a "$EO/cfg99" "$EO99" section P1 Now --append <<< "- a note" 2>&1); eo_rc4=$?
eo_s=$(eo_sent "$eo_m")
[ "$eo_rc" = 0 ] && [ "$(eo_stamp "$EOA")" = 0.99.5 ] && [ "$(eo_cloud)" = 0.99.5 ] \
  && [ "$eo_rc2" = 1 ] && printf '%s\n' "$eo_j2" | grep -q "^sikstack 0.99.0 is older than sikstack 0.99.5, .*restart Claude Code" \
  && [ "$eo_rc3" = 1 ] && [ "$eo_j3" = "$eo_j2" ] \
  && [ "$eo_rc4" = 1 ] && printf '%s\n' "$eo_j4" | grep -qF "is not the sikstack Claude Code installed, which a linked workspace needs (this one runs from $EO99R; installed: $EO995R)" \
  && [ "$eo_s" = 0 ] && [ "$(eo_stamp "$EOA")" = 0.99.5 ] \
  && ok "CLAUDE_CODE_PLUGIN_CACHE_DIR's installed_plugins.json: 0.99.5 listed only there raises the stamp to 0.99.5; 0.99.0 listed under CLAUDE_CONFIG_DIR alone, or only under the variable with CLAUDE_CONFIG_DIR set too, is installed (the update refusal); listed only under CLAUDE_CONFIG_DIR while the variable names another root, it is not (the origin refusal names that root); nothing sent" \
  || bad "the plugins root variable was not read -- raise rc=$eo_rc stamp=$(eo_stamp "$EOA") cloud=$(eo_cloud) ($(tail -1 "$EO/j1.txt")); config rc=$eo_rc2 [$eo_j2]; cache rc=$eo_rc3 [$eo_j3]; both rc=$eo_rc4 [$eo_j4]; sent=$eo_s"
kill "$EO_PID" 2>/dev/null; wait "$EO_PID" 2>/dev/null
# (i) a local workspace is unchanged: a non-installed later engine raises the stamp there, with no config read.
mkhost "$EO/l" >/dev/null 2>&1
eo_run l "$EO/cfgbad" "$EO98" phase new --phase P1 --name One --objective o > "$EO/l1.txt" 2>&1; eo_rc=$?
[ "$eo_rc" = 0 ] && [ "$(eo_stamp "$EO/l/.sikstack")" = 0.98.0 ] \
  && ok "unlinked, a non-installed 0.98.0 writes and raises the stamp from $EO_RUN, as before" \
  || bad "a local workspace changed -- rc=$eo_rc stamp=$(eo_stamp "$EO/l/.sikstack") ($(tail -2 "$EO/l1.txt" | tr '\n' ' '))"

# ---------------------------------------------------------------------------
echo "== Test 70: the entries follow the installed plugin (W1) -- a session's PATH keeps the bin/ of the version it started on: with installed_plugins.json's first user-scope row naming a later sibling version folder (cache/sikstack/sikstack/<version>), the old bin/sikstack-adapter and bin/sikstack run the installed one's entry with argv, env and interpreter flags unchanged; the installed one runs itself once; an old version still listed (any scope) runs itself; project or local rows alone, or a user row naming an older version, never forward; no, an unreadable or empty file, no sikstack row, or an install path missing the entry run the old one as before; a checkout's bin/ never follows =="
# Three copies of this plugin as Claude Code caches them, each made to print which version ran (and its argv, one env
# variable and -I) right after its entry's follow_installed call, then exit; a fourth version folder holds no entry.
newtmp T70; T70C="$T70/plugins/cache/sikstack/sikstack"; mkdir -p "$T70C/0.90.0" "$T70C/0.91.0" "$T70C/0.92.0" "$T70C/0.93.0"
cp -R "$PLUGIN/." "$T70C/0.90.0/"; cp -R "$PLUGIN/." "$T70C/0.91.0/"; cp -R "$PLUGIN/." "$T70C/0.92.0/"
python3 - "$T70C/0.90.0" "$T70C/0.91.0" "$T70C/0.92.0" <<'PY' || bad "Test 70's setup: an entry has no single follow_installed call"
import re, sys
for root in sys.argv[1:]:
    for rel in ("scripts/workflow.py", "adapters/claude_code/adapter.py"):
        p = f"{root}/{rel}"; t = open(p).read()
        t, n = re.subn(r"(\n    wf_setup\.follow_installed\([^)]*\)\n)", r"\1    raise SystemExit(print('ran', wf_setup.PLUGIN_ROOT.name, "
                      r"sys.argv[1:], os.environ.get('T70_ENV'), sys.flags.isolated) or 0)\n", t)
        if n != 1:
            sys.exit(1)
        open(p, "w").write(t)
PY
# t70_cfg <dir> <rows>: a Claude Code config folder whose installed_plugins.json is <rows> as given (raw text).
t70_cfg() { mkdir -p "$1/plugins" && printf '%s' "$2" > "$1/plugins/installed_plugins.json"; }
t70_rows() { printf '{"version": 2, "plugins": {"sikstack@sikstack": [%s], "other@elsewhere": [{"scope": "user", "installPath": "%s"}]}}' "$1" "$T70C/0.90.0"; }
# t70_row <scope> <installPath> [<projectPath>]: one row as Claude Code writes it (project and local rows name their clone).
t70_row() { printf '{"scope": "%s", "installPath": "%s", "version": "%s", "installedAt": "2026-12-14T00:00:00.000Z"%s}' "$1" "$2" "${2##*/}" "${3:+, \"projectPath\": \"$3\"}"; }
# t70 <config> <command>...: one run under that config, T70_ENV=e; prints its output and its exit code.
t70() { local _c=$1; shift; ( CLAUDE_CONFIG_DIR="$_c" T70_ENV=e "$@" 2>&1; echo "rc=$?" ); }
t70_cfg "$T70" "$(t70_rows "$(t70_row project "$T70/elsewhere/0.89.0"), $(t70_row user "$T70C/0.91.0")")"
# (a) the old version's entries run the installed one's, argv and env unchanged, -I kept.
t70_a1=$(t70 "$T70" "$T70C/0.90.0/bin/sikstack-adapter" route 'two words' --x)
t70_a2=$(t70 "$T70" "$T70C/0.90.0/bin/sikstack" next 'two words')
t70_a3=$(t70 "$T70" python3 -I "$T70C/0.90.0/scripts/workflow.py" next)
[ "$t70_a1" = "$(printf "ran 0.91.0 ['route', 'two words', '--x'] e 0\nrc=0")" ] \
  && [ "$t70_a2" = "$(printf "ran 0.91.0 ['next', 'two words'] e 0\nrc=0")" ] \
  && [ "$t70_a3" = "$(printf "ran 0.91.0 ['next'] e 1\nrc=0")" ] \
  && ok "installed 0.91.0 (the user row, after a project row): 0.90.0's bin/sikstack-adapter and bin/sikstack run 0.91.0's entries with argv and env unchanged; python3 -I on 0.90.0's workflow.py runs 0.91.0's under -I" \
  || bad "the old entries did not follow the installed version -- adapter [$t70_a1] engine [$t70_a2] -I [$t70_a3]"
# (b) the installed version runs itself, once; an old version still listed (here as the project row) runs itself.
t70_b1=$(t70 "$T70" "$T70C/0.91.0/bin/sikstack-adapter" route); t70_b2=$(t70 "$T70" "$T70C/0.91.0/bin/sikstack" next)
t70_cfg "$T70/both" "$(t70_rows "$(t70_row user "$T70C/0.91.0"), $(t70_row project "$T70C/0.90.0")")"
t70_b3=$(t70 "$T70/both" "$T70C/0.90.0/bin/sikstack" next)
[ "$t70_b1" = "$(printf "ran 0.91.0 ['route'] e 0\nrc=0")" ] && [ "$t70_b2" = "$(printf "ran 0.91.0 ['next'] e 0\nrc=0")" ] \
  && [ "$t70_b3" = "$(printf "ran 0.90.0 ['next'] e 0\nrc=0")" ] \
  && ok "0.91.0's own entries run themselves, once (no forward loop); 0.90.0 still listed in another scope runs itself" \
  || bad "the installed or a still-listed version forwarded -- [$t70_b1] [$t70_b2] listed [$t70_b3]"
# (c) no file, an unreadable one, an empty one, no sikstack row, an install path missing the entry: the old one runs.
t70_cfg "$T70/bad" '{not json'; t70_cfg "$T70/empty" ''; t70_cfg "$T70/norow" '{"plugins": {"other@elsewhere": []}}'
t70_cfg "$T70/gone" "$(t70_rows "$(t70_row user "$T70C/0.93.0")")"; t70_cfg "$T70/odd" "{\"plugins\": {\"sikstack@sikstack\": {\"installPath\": \"$T70C/0.91.0\"}}}"
t70_c=""
for _c in none bad empty norow gone odd; do
  for _e in sikstack sikstack-adapter; do
    _o=$(t70 "$T70/$_c" "$T70C/0.90.0/bin/$_e" next)
    [ "$_o" = "$(printf "ran 0.90.0 ['next'] e 0\nrc=0")" ] || t70_c="$t70_c $_c/$_e=[$_o]"
  done
done
[ -z "$t70_c" ] \
  && ok "no installed_plugins.json, an unreadable or empty one, no sikstack row, a row that is not a list, or an install path with no entry: 0.90.0's bin/sikstack and bin/sikstack-adapter run 0.90.0, silently" \
  || bad "an unusable install record changed what runs --$t70_c"
# (d) a checkout's bin/ (not a cache version folder) runs itself while 0.91.0 is installed: the same output and exit
# code as with no install record, and never 0.91.0's.
t70_d1=$(t70 "$T70" "$SK" setup --help); t70_d2=$(t70 "$T70/none" "$SK" setup --help)
t70_d3=$(t70 "$T70" "$SKA" usage --help); t70_d4=$(t70 "$T70/none" "$SKA" usage --help)
[ "$t70_d1" = "$t70_d2" ] && [ "$t70_d3" = "$t70_d4" ] && [ "${t70_d1##*rc=}" = 0 ] && [ "${t70_d3##*rc=}" = 0 ] \
  && ! printf '%s\n%s\n' "$t70_d1" "$t70_d3" | grep -q '^ran ' \
  && ok "this checkout's bin/sikstack and bin/sikstack-adapter run themselves with 0.91.0 installed: output and exit code as with no install record" \
  || bad "a checkout's bin/ followed the install -- engine [$(printf '%s' "$t70_d1" | tail -2)] vs [$(printf '%s' "$t70_d2" | tail -2)]; adapter [$(printf '%s' "$t70_d3" | tail -2)] vs [$(printf '%s' "$t70_d4" | tail -2)]"
# (e) only a newer user-scope row is followed: 0.91.0, no longer listed, runs itself under project rows alone (another
# clone's 0.90.0 first, its own clone's 0.92.0 after) and under a local 0.92.0 beside a user 0.90.0; a user 0.92.0 is
# followed; a user 0.90.0 alone is older, so 0.91.0 runs itself.
t70_cfg "$T70/proj" "$(t70_rows "$(t70_row project "$T70C/0.90.0" "$T70/repoB"), $(t70_row project "$T70C/0.92.0" "$T70/repoA")")"
t70_cfg "$T70/local" "$(t70_rows "$(t70_row local "$T70C/0.92.0" "$T70/repoA"), $(t70_row user "$T70C/0.90.0")")"
t70_cfg "$T70/user92" "$(t70_rows "$(t70_row user "$T70C/0.92.0")")"; t70_cfg "$T70/user90" "$(t70_rows "$(t70_row user "$T70C/0.90.0")")"
t70_e=""
for _c in proj:0.91.0 local:0.91.0 user92:0.92.0 user90:0.91.0; do
  for _e in sikstack sikstack-adapter; do
    _o=$(t70 "$T70/${_c%%:*}" "$T70C/0.91.0/bin/$_e" next)
    [ "$_o" = "$(printf "ran %s ['next'] e 0\nrc=0" "${_c##*:}")" ] || t70_e="$t70_e ${_c%%:*}/$_e=[$_o]"
  done
done
[ -z "$t70_e" ] \
  && ok "from 0.91.0: project rows alone (0.90.0 first, 0.92.0 after) run 0.91.0; local 0.92.0 with user 0.90.0 runs 0.91.0; user 0.92.0 runs 0.92.0; user 0.90.0 alone runs 0.91.0 -- bin/sikstack and bin/sikstack-adapter alike" \
  || bad "the forward picked a row other than a newer user one --$t70_e"
