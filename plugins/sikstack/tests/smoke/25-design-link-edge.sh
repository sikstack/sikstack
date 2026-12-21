# tests/smoke/25-design-link-edge.sh: one design link, the edge's gate and blocks. Tests 39 36 37.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 39: one link for design builds (0.14.0), against the local fake sikstack -- with no [cloud] and no [design] table, design-publish, design-builds and design-delete each refuse in one line naming /sikstack:link (never design-link), before any request; design-link is a stub: with no address, with --release and with a pasted key it prints one line naming /sikstack:link and exits 2, sending nothing and writing no config.toml, key or install id; an old [design] table (left uncommitted in the main checkout by an older engine) still publishes, from the main checkout and from a local-mode phase worktree cut before it, each publish printing one note that it is retired naming /sikstack:link, and next stays local; with a [cloud] link and an old [design] table both present, the link wins and no note is printed (publishing through [cloud] from a leased phase's checkout is Test 43's); the key appears nowhere =="
newtmp DLW; DLX="$DLW/xdg"; DLH="$DLW/dlhost"
dl() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$DLX" python3 "$ENG" "$@" ) 2>&1; }
# dl_install <host>: a nested install with phase P1 in its own worktree pair, cut now (before any table); prints the host worktree.
dl_install() {
  mkhost "$1" >/dev/null && git -C "$1/.sikstack" add -A && git -C "$1/.sikstack" commit -q --allow-empty -m install >/dev/null \
    && ( cd "$1" && python3 "$ENG" phase new --phase P1 --name "Probe" --objective "probe the old design table" >/dev/null ) \
    && git -C "$1/.sikstack" add -A && git -C "$1/.sikstack" commit -q --allow-empty -m p1 >/dev/null \
    && ( cd "$1" && python3 "$ENG" worktree start P1 --host-branch feat/p1 ) | sed -n 's/^host_worktree=//p'
}
DLT=$(dl_install "$DLH" 2>"$DLW/install.txt")
[ -d "$DLT/.sikstack" ] || bad "design table probe: the install or its worktree failed -- $(tail -3 "$DLW/install.txt")"
DLK="design-table-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
printf '%s\n' "$DLK" > "$DLW/key"; chmod 600 "$DLW/key"
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$DLW/fake" --port-file "$DLW/port" --key-file "$DLW/key" \
  --project proj-d --org org-d --lifetime 900 > "$DLW/fake.txt" 2>&1 &
DL_PID=$!
for _ in $(seq 1 100); do [ -s "$DLW/port" ] && break; sleep 0.1; done
DLS="http://127.0.0.1:$(cat "$DLW/port" 2>/dev/null)"
DLL="$DLW/fake/requests.jsonl"
dl_n() { cat "$DLL" 2>/dev/null | grep -c '' | tr -d ' '; }  # every request the fake received
dl_state() { ( for f in "$DLH/.sikstack/config.toml" "$DLT/.sikstack/config.toml"; do sha "$f"; done
  find "$DLX" "$DLW/data" -type f 2>/dev/null | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done ) | sha_stdin; }
dp_build "$DLH/web/design" design/data/sample/recording.json
# The key an older engine's design-link kept for the table's project, in the user's key file (0700 folder, 0600 file).
mkdir -p "$DLX/sikstack" && chmod 700 "$DLX/sikstack"
python3 - "$DLX/sikstack/workspace-keys.json" "$DLS" "$DLW/key" <<'PY2'
import json, os, sys
path, server, keyfile = sys.argv[1:]
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.write(fd, json.dumps({server: {"proj-d": {"key": open(keyfile).read().strip(), "org_id": "org-d"}}}).encode())
os.close(fd)
PY2
# (a) no [cloud], no [design]: each verb refuses in one line naming /sikstack:link and never design-link; nothing is sent.
dl_a1=$(dl "$DLH" design-publish --folder "$DLH/web/design"; echo "rc=$?")
dl_a2=$(dl "$DLT" design-builds; echo "rc=$?")
dl_a3=$(dl "$DLT" design-delete bnotabuildbutwellformed; echo "rc=$?")
dl_a_ok=1
for dl_pair in "design-publish|nothing was published|$dl_a1" "design-builds|nothing was read|$dl_a2" "design-delete|nothing was deleted|$dl_a3"; do
  dl_v=${dl_pair%%|*}; dl_rest=${dl_pair#*|}; dl_nw=${dl_rest%%|*}; dl_o=${dl_rest#*|}
  { [ "$(printf '%s\n' "$dl_o" | grep -c '')" = 2 ] && [ "$(printf '%s\n' "$dl_o" | tail -1)" = rc=1 ] \
    && printf '%s\n' "$dl_o" | head -1 | grep -q "^$dl_v: this checkout is not linked to sikstack (no \[cloud\] table in config.toml): run /sikstack:link .*($dl_nw)\$" \
    && ! printf '%s\n' "$dl_o" | grep -q 'design-link'; } || dl_a_ok=0
done
[ "$dl_a_ok" = 1 ] && [ "$(dl_n)" = 0 ] \
  && ok "with no [cloud] and no [design] table, design-publish, design-builds and design-delete (main checkout and a phase's worktree) each refuse in one line naming /sikstack:link, never design-link; the fake receives no request" \
  || bad "the unlinked refusal is wrong -- sent=$(dl_n) [$dl_a1] [$dl_a2] [$dl_a3]"
# (b) the stub: no address, --release, a pasted key with an address; each one line naming /sikstack:link, exit 2, and
# nothing read, written or sent (config.toml in both checkouts, the key file, no data folder made).
dl_s0=$(dl_state); dl_n0=$(dl_n)
dl_b1=$(dl "$DLH" design-link --data-dir "$DLW/data" --no-browser --wait 1 < /dev/null; echo "rc=$?")
dl_b2=$(dl "$DLT" design-link --release --data-dir "$DLW/data" --no-browser --wait 1 < /dev/null; echo "rc=$?")
dl_b3=$(printf '%s\n' "$DLK" | dl "$DLH" design-link "$DLS/projects/proj-d" --paste-key; echo "rc=$?")
dl_b_ok=1
for dl_o in "$dl_b1" "$dl_b2" "$dl_b3"; do
  { [ "$(printf '%s\n' "$dl_o" | grep -c '')" = 2 ] && [ "$(printf '%s\n' "$dl_o" | tail -1)" = rc=2 ] \
    && printf '%s\n' "$dl_o" | head -1 | grep -q '^design-link: retired: there is one link now\. Run /sikstack:link .*(nothing was written)$'; } || dl_b_ok=0
done
[ "$dl_b_ok" = 1 ] && [ "$(dl_n)" = "$dl_n0" ] && [ "$(dl_state)" = "$dl_s0" ] && [ ! -e "$DLW/data" ] \
  && ! grep -q '^\[design\]' "$DLH/.sikstack/config.toml" \
  && ok "design-link is a stub: with no address, with --release and with a pasted key it prints one line naming /sikstack:link and exits 2; no request, and config.toml, the key file and the data folder unchanged (nothing released, no install id)" \
  || bad "the design-link stub is wrong -- sent=$dl_n0/$(dl_n) data=$([ -e "$DLW/data" ] && echo made || echo none) [$dl_b1] [$dl_b2] [$dl_b3]"
# (c) an old [design] table, as an older engine's design-link left it: uncommitted in the main checkout's config.toml.
# The main checkout and the worktree cut before it each publish, with one retired note naming /sikstack:link.
printf '\n[design]\n# The design link (an older engine wrote it)\nschema = 1\nserver = "%s"\nproject_id = "proj-d"\nlinked_at = "2026-11-20T00:00:00Z"\n' "$DLS" >> "$DLH/.sikstack/config.toml"
dl_p1=$(dl "$DLT" design-publish --folder "$DLH/web/design"); dl_prc1=$?
dl_p2=$(dl "$DLH" design-publish --folder "$DLH/web/design"); dl_prc2=$?
dl_id1=$(printf '%s\n' "$dl_p1" | sed -n 's/^published=\([^ ]*\) .*/\1/p'); dl_id2=$(printf '%s\n' "$dl_p2" | sed -n 's/^published=\([^ ]*\) .*/\1/p')
dl_ls=$(dl "$DLT" design-builds); dl_lrc=$?
dl_nx1=$(dl "$DLH" next); dl_nx2=$(dl "$DLT" next)
dl_note="^note: the \[design\] table in .*/dlhost/\.sikstack/config\.toml is retired: run /sikstack:link to link this checkout (it offers project proj-d and drops the table); publishing through it until then\$"
[ "$dl_prc1" = 0 ] && [ "$dl_prc2" = 0 ] && [ -n "$dl_id1" ] && [ -n "$dl_id2" ] && [ "$dl_id1" != "$dl_id2" ] \
  && [ "$(printf '%s\n' "$dl_p1" | grep -c "$dl_note")" = 1 ] && [ "$(printf '%s\n' "$dl_p2" | grep -c "$dl_note")" = 1 ] \
  && printf '%s\n' "$dl_p1" | grep -q "^published=$dl_id1 url=$DLS/projects/proj-d/design/$dl_id1 private=no .* host=http://$dl_id1.design.fake.localhost/\$" \
  && [ "$dl_lrc" = 0 ] && printf '%s\n' "$dl_ls" | grep -qx "builds=2 project=proj-d" \
  && [ "$(grep '"route": "design"' "$DLL" | grep '"method": "POST"' | grep '"/api/design/proj-d/builds"' | grep -c '"auth": "ok"')" = 2 ] \
  && ! grep -q '"/api/workspace/' "$DLL" && ! grep -q '^\[design\]' "$DLT/.sikstack/config.toml" \
  && ! printf '%s\n' "$dl_nx1$dl_nx2" | grep -q 'store=cloud' && printf '%s\n' "$dl_nx2" | grep -q '^stream=phase/P1-' \
  && ok "an old [design] table in the main checkout still publishes, from the main checkout and from the local-mode worktree cut before it, each publish printing one note that the table is retired naming /sikstack:link; design-builds lists both; no workspace request, and next stays local" \
  || bad "publishing through an old [design] table is wrong -- rc=$dl_prc1/$dl_prc2/$dl_lrc [$dl_p1] [$dl_p2] [$dl_ls] next=[$dl_nx2]"
# (d) a [cloud] link beside an old [design] table naming another project: the link wins, and no retired note.
mkhost "$DLW/both" >/dev/null 2>&1 && mkdir -p "$DLW/both/.sikstack/.hi2vi" && set_link "$DLW/both/.sikstack" "$DLS"
sed -i.bak 's/^project_id = "proj-1"$/project_id = "proj-d"/' "$DLW/both/.sikstack/config.toml" && rm -f "$DLW/both/.sikstack/config.toml.bak"
printf '\n[design]\nschema = 1\nserver = "%s"\nproject_id = "proj-elsewhere"\n' "$DLS" >> "$DLW/both/.sikstack/config.toml"
dp_build "$DLW/both/web/design" design/data/sample/recording.json
dl_m0=$(dl_n)
dl_d1=$(dl "$DLW/both" design-publish --folder "$DLW/both/web/design"); dl_drc=$?
dl_d2=$(dl "$DLW/both" design-builds); dl_drc=$dl_drc$?
[ "$dl_drc" = 00 ] && printf '%s\n' "$dl_d1" | grep -q '^published=' && ! printf '%s\n' "$dl_d1$dl_d2" | grep -q 'retired' \
  && printf '%s\n' "$dl_d2" | grep -qx 'builds=3 project=proj-d' \
  && [ "$(tail -n +"$((dl_m0 + 1))" "$DLL" | grep '"route": "design"' | grep -c '"/api/design/proj-d/builds"')" -ge 2 ] \
  && ! grep -q 'proj-elsewhere' "$DLL" \
  && ok "with a [cloud] link and an old [design] table naming another project, design-publish and design-builds use the link (project proj-d) and print no retired note" \
  || bad "the link does not win over an old [design] table -- rc=$dl_drc [$dl_d1] [$dl_d2]"
if grep -rqF "$DLK" "$DLH" "$DLW/both" "$DLW"/*.txt "$DLW/fake" 2>/dev/null; then
  bad "the workspace key leaked into a tree, the output or the request log"
fi
kill "$DL_PID" 2>/dev/null; wait "$DL_PID" 2>/dev/null

# ---------------------------------------------------------------------------
echo "== Test 36: the engine's agent, the block reading and link --release, against the local fake sikstack behind its Cloudflare gate -- a request without a sikstack/ agent is the gate's text 403 (the gate is not vacuous) and the engine's are let through; a non-JSON 403 reads as a block (never as not a workspace key) at link, the cloud session's stop line, a commit and design-builds, and a JSON 403 reads as before; link without --release sends exactly its four fields; --release sends release: true, drops the pending code for a new one, prints the released or the not-connected line, and a server that answers no released is refused with nothing kept; a release that is not a boolean is the fake's 400 =="
newtmp RLW; RLK="release-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$RLK" > "$RLW/key"; chmod 600 "$RLW/key"
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$RLW/fake" --port-file "$RLW/port" --key-file "$RLW/key" --project p-rl --org o-rl \
  --lifetime 300 > "$RLW/fake.txt" 2>&1 &
RL_PID=$!
for _ in $(seq 1 100); do [ -s "$RLW/port" ] && break; sleep 0.1; done
RLS="http://127.0.0.1:$(cat "$RLW/port" 2>/dev/null)"; RLL="$RLW/fake/requests.jsonl"
rl() { _h=$1; shift; ( cd "$RLW/$_h" && XDG_CONFIG_HOME="$RLW/xdg" python3 "$ENG" "$@" ) 2>&1; }
# (a) the gate: urllib's own agent is the block, a sikstack/ agent reaches the API (its 401 here, no key sent).
rl_gate=$(python3 - "$RLS" <<'PY'
import sys, urllib.error, urllib.request
for agent in (None, "sikstack/0.0.0"):
    headers = {"User-Agent": agent} if agent else {}
    try:
        with urllib.request.urlopen(urllib.request.Request(sys.argv[1] + "/api/workspace/p-rl/head", headers=headers)) as r:
            print(r.status)
    except urllib.error.HTTPError as e:
        print(e.code, e.headers.get("Content-Type"), e.read().decode())
PY
)
rl_blocked=$(grep -c '"route": "blocked"' "$RLL" 2>/dev/null)
[ "$(printf '%s\n' "$rl_gate" | sed -n 1p)" = "403 text/plain; charset=UTF-8 error code: 1010" ] \
  && printf '%s\n' "$rl_gate" | sed -n 2p | grep -q '^401 application/json' && [ "$rl_blocked" = 1 ] \
  && grep '"route": "blocked"' "$RLL" | grep -q '"agent": "Python-urllib/' \
  && ok "the fake's gate answers urllib's own agent with the text 403 'error code: 1010' (logged as blocked) and lets a sikstack/ agent through to the API" \
  || bad "the fake's gate -- [$rl_gate] blocked=$rl_blocked"
# (b) link: a block, then the API's JSON 403, each one line with nothing written; then the link lands.
{ mkhost "$RLW/repo" && git -C "$RLW/repo/.sikstack" add -A && git -C "$RLW/repo/.sikstack" commit -q --allow-empty -m seed; } >/dev/null 2>&1
fake_ctl "$RLS" '{"block": "head"}'
rl_l1=$(printf '%s\n' "$RLK" | rl repo link "$RLS/projects/p-rl" --paste-key); rl_lrc1=$?
fake_ctl "$RLS" '{"workspace_answer": {"status": 403, "detail": "a member key cannot reach a workspace", "route": "head"}}'
rl_l2=$(printf '%s\n' "$RLK" | rl repo link "$RLS/projects/p-rl" --paste-key); rl_lrc2=$?
rl_cloud0=$(grep -c '^\[cloud\]' "$RLW/repo/.sikstack/config.toml")
rl_l3=$(printf '%s\n' "$RLK" | rl repo link "$RLS/projects/p-rl" --paste-key); rl_lrc3=$?
[ "$rl_lrc1" = 1 ] && printf '%s\n' "$rl_l1" | grep -q "the request to $RLS was blocked before it reached sikstack (HTTP 403: error code: 1010), by something in front of it: nothing was written" \
  && ! printf '%s\n' "$rl_l1" | grep -q 'not a workspace key' \
  && [ "$rl_lrc2" = 1 ] && printf '%s\n' "$rl_l2" | grep -q 'this key cannot reach a workspace (HTTP 403: it is not a workspace key)' \
  && ! printf '%s\n' "$rl_l2" | grep -q 'blocked before' && [ "$rl_cloud0" = 0 ] && [ "$rl_lrc3" = 0 ] \
  && ok "link reads a non-JSON 403 as a block (HTTP 403 and the body's line, never 'not a workspace key') and the API's JSON 403 as before, each with nothing written; then it links" \
  || bad "link's 403 split -- rc=$rl_lrc1/$rl_lrc2/$rl_lrc3 [$rl_l1] [$rl_l2] cloud=$rl_cloud0 [$(printf '%s\n' "$rl_l3" | tail -2)]"
# (c) a linked command: a block at the begin step's head is the stop line; a block on the commit is its unsent line.
fake_ctl "$RLS" '{"block": "head"}'
rl_n1=$(rl repo next); rl_nrc1=$?
fake_ctl "$RLS" '{"block": "commit"}'
rl_n2=$(rl repo agenda-add --title "blocked commit" --author person:smoke); rl_nrc2=$?
rl_n3=$(rl repo sync); rl_nrc3=$?
[ "$rl_nrc1" != 0 ] && printf '%s\n' "$rl_n1" | grep -q "sikstack is not reachable at $RLS: the request was blocked before it reached sikstack (HTTP 403: error code: 1010), by something in front of it; in cloud mode nothing runs offline, and nothing was changed." \
  && ! printf '%s\n' "$rl_n1" | grep -q 'not a workspace key' \
  && [ "$rl_nrc2" = 1 ] && printf '%s\n' "$rl_n2" | grep -q '^this change is on disk but not in sikstack (the request was blocked before it reached sikstack (HTTP 403: error code: 1010)): run sync$' \
  && [ "$rl_nrc3" = 0 ] \
  && ok "in a linked checkout a block at the begin step stops the command with the block's line, and a block on the commit leaves the change on disk with it (sync then sends it)" \
  || bad "the session's block lines -- rc=$rl_nrc1/$rl_nrc2/$rl_nrc3 [$rl_n1] [$rl_n2] [$rl_n3]"
# (d) design: a block, then the API's JSON scope 403 (the key refused, as the begin step reads it).
fake_ctl "$RLS" '{"block": "builds"}'
rl_d1=$(rl repo design-builds); rl_drc1=$?
fake_ctl "$RLS" '{"design_answer": {"status": 403, "detail": "this key'"'"'s scope is full: workspace routes need a workspace key"}}'
rl_d2=$(rl repo design-builds); rl_drc2=$?
[ "$rl_drc1" = 1 ] && [ "$rl_d1" = "design-builds: the request to $RLS was blocked before it reached sikstack (HTTP 403: error code: 1010), by something in front of it (nothing was read)" ] \
  && [ "$rl_drc2" = 1 ] && printf '%s\n' "$rl_d2" | grep -qxF "design-builds: sikstack refused this checkout's workspace key (HTTP 403 at $RLS): the key was revoked, or its account was removed from the project's org; run \`sikstack link\` to get a new key through the connect page (an account still in the org gets back in), or \`sikstack unlink --from-disk\` to go back to local mode with the disk as it is (nothing was read)" \
  && ok "design-builds reads a non-JSON 403 as a block and the API's JSON scope 403 as the key refused, one line each" \
  || bad "design's 403 split -- rc=$rl_drc1/$rl_drc2 [$rl_d1] [$rl_d2]"
# (e) link --release on a second checkout, through the connect page.
{ mkhost "$RLW/rel" && git -C "$RLW/rel/.sikstack" add -A && git -C "$RLW/rel/.sikstack" commit -q --allow-empty -m seed; } >/dev/null 2>&1
( cd "$RLW/rel" && HOME="$RLW/home" CLAUDE_CONFIG_DIR="$RLW/cfg" SIKSTACK_SERVER="$RLS" python3 "$ENG" setup --email r@example.com --data-dir "$RLW/data" ) >/dev/null 2>&1
rl_si() { rl rel link --data-dir "$RLW/data" --no-browser --wait 1 "$@"; echo "rc=$?"; }
rl_si > "$RLW/s1.txt"                          # plain: four fields, a pending code
rl_si --release > "$RLW/s2.txt"                # not claimed yet: a new code, the not-connected line
curl -s -X POST "$RLS/_fake/sign-in" -d "{\"code\":\"$(code_of "$RLW/s2.txt")\",\"state\":\"approved\"}" >/dev/null   # another account claims it
rl_si --release > "$RLW/s3.txt"                # claimed: released, a new code
fake_ctl "$RLS" '{"no_release": true}'
rl_si --release > "$RLW/s4.txt"                # a server from before release
fake_ctl "$RLS" '{"no_release": false}'
rl_left=$(ls "$RLW/data/sign-in" 2>/dev/null)
rl_bodies=$(python3 - "$RLL" <<'PY'
import json, sys
for line in open(sys.argv[1]):
    e = json.loads(line)
    if e.get("route") == "sign-in":
        b = e["body"]
        print(",".join(sorted(b)) + ("" if "release" not in b else f" release={json.dumps(b['release'])}"))
PY
)
rl_bad=$(python3 - "$RLS" "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["install_id"])' "$RLW/data/install.json")" <<'PY'
import json, sys, urllib.error, urllib.request
for value in ("yes", None, 1):
    body = json.dumps({"install_id": sys.argv[2], "repo": "rel", "plugin_version": "x", "release": value}).encode()
    req = urllib.request.Request(sys.argv[1] + "/api/installs/sign-in", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "sikstack/0.0.0"})
    try:
        urllib.request.urlopen(req)
        print("200")
    except urllib.error.HTTPError as e:
        print(e.code, json.loads(e.read())["detail"])
PY
)
c1=$(code_of "$RLW/s1.txt"); c2=$(code_of "$RLW/s2.txt"); c3=$(code_of "$RLW/s3.txt")
grep -q '^rc=3' "$RLW/s1.txt" && grep -q '^rc=3' "$RLW/s2.txt" && grep -q '^rc=3' "$RLW/s3.txt" \
  && [ -n "$c1" ] && [ -n "$c2" ] && [ -n "$c3" ] && [ "$c1" != "$c2" ] && [ "$c2" != "$c3" ] \
  && ! grep -q '^release' "$RLW/s1.txt" \
  && grep -qx 'release: this install was not connected to an account, so nothing was released' "$RLW/s2.txt" \
  && grep -qx 'released: this install no longer belongs to its previous account; the next Connect claims it' "$RLW/s3.txt" \
  && ! grep -q 'waiting for the connect page again' "$RLW/s2.txt" "$RLW/s3.txt" \
  && grep -q '^rc=1' "$RLW/s4.txt" && grep -qx "sikstack link: $RLS does not support --release yet: nothing was released" "$RLW/s4.txt" \
  && [ -z "$rl_left" ] \
  && [ "$rl_bodies" = "$(printf 'install_id,kind,plugin_version,repo\ninstall_id,kind,plugin_version,release,repo release=true\ninstall_id,kind,plugin_version,release,repo release=true\ninstall_id,kind,plugin_version,release,repo release=true')" ] \
  && [ "$rl_bad" = "$(printf '400 release is not valid\n400 release is not valid\n400 release is not valid')" ] \
  && ok "link sends exactly its four fields (kind link, no project with no address); --release sends release: true, drops the pending code for a new one and prints the not-connected or the released line; a server that answers no released is refused in one line with no pending code kept; the fake's start refuses a release that is not a boolean" \
  || bad "link --release -- codes=$c1/$c2/$c3 left=[$rl_left] bodies=[$rl_bodies] bad=[$rl_bad] [$(cat "$RLW/s1.txt")] [$(cat "$RLW/s2.txt")] [$(cat "$RLW/s3.txt")] [$(cat "$RLW/s4.txt")]"
if grep -rqF "$RLK" "$RLW"/*.txt "$RLW/fake" "$RLW/repo" 2>/dev/null || printf '%s\n' "$rl_l1$rl_l2$rl_n1$rl_n2$rl_d1$rl_d2" | grep -qF "$RLK"; then
  bad "the workspace key leaked into the tree, the output or the request log"
fi
kill "$RL_PID" 2>/dev/null; wait "$RL_PID" 2>/dev/null

# ---------------------------------------------------------------------------
echo "== Test 37: an edge block in every form, against the local fake sikstack -- a 403 is sikstack's own only when it is the API's JSON (Content-Type application/json, an object with detail and none of an RFC 9457 problem's members): Cloudflare's JSON problem for a 1xxx error (what it answers a request that accepts JSON) reads as a block at link and design-builds, never as not a workspace key; a block page that echoes the key across its 80th character prints none of it; link's start and its poll and feedback read a block as one: a blocked start writes nothing, a blocked poll ends the wait with the block's line and keeps the code, and the next run resumes it =="
newtmp BKW; BKK=$(python3 -c 'import secrets; print("vk_" + secrets.token_urlsafe(32))'); printf '%s\n' "$BKK" > "$BKW/key"; chmod 600 "$BKW/key"
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$BKW/fake" --port-file "$BKW/port" --key-file "$BKW/key" --project p-bk --org o-bk \
  --lifetime 300 > "$BKW/fake.txt" 2>&1 &
BK_PID=$!
for _ in $(seq 1 100); do [ -s "$BKW/port" ] && break; sleep 0.1; done
BKS="http://127.0.0.1:$(cat "$BKW/port" 2>/dev/null)"; BKL="$BKW/fake/requests.jsonl"
bk() { _h=$1; shift; ( cd "$BKW/$_h" && XDG_CONFIG_HOME="$BKW/xdg" python3 "$ENG" "$@" ) 2>&1; echo "rc=$?"; }
bk_block="blocked before it reached sikstack (HTTP 403: error code: 1010)"
# (a) the rule, in the engine's own process: only the API's JSON is sikstack's 403.
bk_rule=$(PYTHONPATH="$PLUGIN/scripts" python3 - "$BKK" <<'PY' 2>&1
import json, sys
import wf_setup
key = sys.argv[1]
problem = json.dumps({"type": "https://developers.cloudflare.com/x", "title": "Error 1010: Access denied", "status": 403,
                      "detail": "blocked", "instance": "r", "error_code": 1010, "ray_id": "r", "cloudflare_error": True}).encode()
cases = [
    (403, b'{"detail":"the scope is full: workspace routes need a workspace key"}', "application/json", None),
    (403, b'{"detail":"not a member of that org"}', "application/json; charset=utf-8", None),
    (401, b"error code: 1010", "text/plain", None),
    (403, b'{"detail":"x"}', "application/problem+json", "blocked before it reached sikstack (HTTP 403: x)"),
    (403, b'{"detail":"x"}', "", "blocked before it reached sikstack (HTTP 403: x)"),
    (403, b'{"detail":"x","status":403}', "application/json", "blocked before it reached sikstack (HTTP 403: x)"),
    (403, b'{"message":"no"}', "application/json", "blocked before it reached sikstack (HTTP 403: no)"),
    (403, problem, "application/json; charset=utf-8", "blocked before it reached sikstack (HTTP 403: error code: 1010)"),
    (403, problem, "application/problem+json", "blocked before it reached sikstack (HTTP 403: error code: 1010)"),
    (403, b"error code: 1010", "text/plain; charset=UTF-8", "blocked before it reached sikstack (HTTP 403: error code: 1010)"),
    (403, b"<html>\n<title>Forbidden</title>", "text/html", "blocked before it reached sikstack (HTTP 403: <html>)"),
    (403, b"", "", "blocked before it reached sikstack (HTTP 403)"),
]
for status, raw, kind, want in cases:
    got = wf_setup.block_line(status, raw, kind, key)
    print("ok" if got == want else f"MISS {status} {raw[:40]!r} {kind!r}: {got!r}")
for filler in (0, 20, 41, 60, 75):
    got = wf_setup.block_line(403, b"x" * filler + b" Authorization: Bearer " + key.encode() + b" refused", "text/plain", key)
    leaked = [key[i:i + 6] for i in range(len(key) - 5) if key[i:i + 6] in got]
    print("ok" if not leaked and len(got) <= 127 else f"LEAK {filler}: {got!r}")
PY
)
[ -n "$bk_rule" ] && ! printf '%s\n' "$bk_rule" | grep -qv '^ok$' \
  && ok "a 403 is sikstack's own only as the API's JSON (application/json, an object with detail, no problem members); a problem, problem+json, text, HTML or an empty body is a block, and a body that echoes the key never shows any of it" \
  || bad "the block rule -- [$bk_rule]"
# (b) Cloudflare's JSON problem (the form it answers a request that accepts JSON) at link and at design-builds.
{ mkhost "$BKW/repo" && git -C "$BKW/repo/.sikstack" add -A && git -C "$BKW/repo/.sikstack" commit -q --allow-empty -m seed; } >/dev/null 2>&1
fake_ctl "$BKS" '{"block_form": "json"}'
fake_ctl "$BKS" '{"block": "head"}'
bk_l1=$(printf '%s\n' "$BKK" | bk repo link "$BKS/projects/p-bk" --paste-key)
bk_json=$(grep '"route": "blocked"' "$BKL" | tail -1)
bk_cloud0=$(grep -c '^\[cloud\]' "$BKW/repo/.sikstack/config.toml")
bk_l2=$(printf '%s\n' "$BKK" | bk repo link "$BKS/projects/p-bk" --paste-key)
fake_ctl "$BKS" '{"block": "builds"}'
bk_d1=$(bk repo design-builds)
printf '%s\n' "$bk_json" | grep -q '"form": "json"' && printf '%s\n' "$bk_json" | grep -q '"accept": "application/json"' \
  && [ "$(printf '%s\n' "$bk_l1" | tail -1)" = rc=1 ] && printf '%s\n' "$bk_l1" | grep -qF "the request to $BKS was $bk_block, by something in front of it: nothing was written" \
  && ! printf '%s\n' "$bk_l1" | grep -q 'not a workspace key' && [ "$bk_cloud0" = 0 ] && [ "$(printf '%s\n' "$bk_l2" | tail -1)" = rc=0 ] \
  && [ "$bk_d1" = "$(printf '%s\nrc=1' "design-builds: the request to $BKS was $bk_block, by something in front of it (nothing was read)")" ] \
  && ok "Cloudflare's JSON problem for a 1xxx error (the engine accepts JSON, so that is the form it gets) reads as a block at link and at design-builds, never as not a workspace key; then the link lands" \
  || bad "the JSON problem -- json=[$bk_json] cloud=$bk_cloud0 [$bk_l1] [$(printf '%s\n' "$bk_l2" | tail -2)] [$bk_d1]"
# (c) a block page that echoes the Authorization header with the key across its 80th character.
fake_ctl "$BKS" '{"block_form": "echo"}'
fake_ctl "$BKS" '{"block": "head"}'
bk_e1=$(bk repo next)
fake_ctl "$BKS" '{"block_form": "text"}'
bk_leak=$(python3 - "$BKK" "$bk_e1" <<'PY'
import sys
key, out = sys.argv[1], sys.argv[2]
print(" ".join(key[i:i + 6] for i in range(len(key) - 5) if key[i:i + 6] in out))
PY
)
printf '%s\n' "$bk_e1" | grep -qF "the request was blocked before it reached sikstack (HTTP 403: refused at the edge; it carried Authorization: Bearer <key> and nothing else), by something in front of it" \
  && [ -z "$bk_leak" ] && [ "$(printf '%s\n' "$bk_e1" | tail -1)" != rc=0 ] \
  && ok "a block page that echoes the key across its 80th character prints <key> in its place and none of the key" \
  || bad "the echoed key -- leaked=[$bk_leak] [$bk_e1]"
# (d) link's start, its poll and feedback, each blocked.
{ mkhost "$BKW/si" && git -C "$BKW/si/.sikstack" add -A && git -C "$BKW/si/.sikstack" commit -q --allow-empty -m seed; } >/dev/null 2>&1
( cd "$BKW/si" && HOME="$BKW/home" CLAUDE_CONFIG_DIR="$BKW/cfg" SIKSTACK_SERVER="$BKS" python3 "$ENG" setup --email b@example.com --data-dir "$BKW/data" ) >/dev/null 2>&1
bk_si() { bk si link --data-dir "$BKW/data" --no-browser --wait 1 "$@"; }
fake_ctl "$BKS" '{"block": "sign-in"}'
bk_s1=$(bk_si); bk_left1=$(ls "$BKW/data/sign-in" 2>/dev/null)
fake_ctl "$BKS" '{"block_form": "json"}'
fake_ctl "$BKS" '{"block": "sign-in"}'
bk_s2=$(bk_si --release); bk_left2=$(ls "$BKW/data/sign-in" 2>/dev/null)
fake_ctl "$BKS" '{"block_form": "text"}'
bk_s3=$(bk_si); bk_c3=$(printf '%s\n' "$bk_s3" | sed -n 's/^code: \([A-Z0-9-]*\) .*/\1/p' | head -1)
fake_ctl "$BKS" '{"block": "poll"}'
bk_s4=$(bk_si); bk_left4=$(ls "$BKW/data/sign-in" 2>/dev/null)
bk_s5=$(bk_si)
fake_ctl "$BKS" '{"block": "feedback"}'
bk_f1=$( ( cd "$BKW/si" && python3 "$ENG" feedback --data-dir "$BKW/data" --message "a blocked report" ) 2>&1; echo "rc=$?")
bk_rep=$(curl -s "$BKS/_fake/reports" | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["reports"]))')
bk_start="sikstack link: the request to $BKS was $bk_block, by something in front of it: nothing was written"
[ "$bk_s1" = "$(printf '%s\nrc=1' "$bk_start")" ] && [ -z "$bk_left1" ] \
  && [ "$bk_s2" = "$(printf '%s\nrc=1' "$bk_start")" ] && [ -z "$bk_left2" ] \
  && [ -n "$bk_c3" ] && [ "$(printf '%s\n' "$bk_s3" | tail -1)" = rc=3 ] \
  && printf '%s\n' "$bk_s4" | grep -qx "waiting for the connect page again (code $bk_c3)" \
  && printf '%s\n' "$bk_s4" | grep -qxF "sikstack link: the request to $BKS was $bk_block, by something in front of it: the code $bk_c3 is kept; run \`sikstack link\` again to keep waiting" \
  && [ "$(printf '%s\n' "$bk_s4" | tail -1)" = rc=1 ] && ! printf '%s\n' "$bk_s4" | grep -q 'still waiting' && [ -n "$bk_left4" ] \
  && printf '%s\n' "$bk_s5" | grep -qx "waiting for the connect page again (code $bk_c3)" && [ "$(printf '%s\n' "$bk_s5" | tail -1)" = rc=3 ] \
  && [ "$bk_f1" = "$(printf '%s\nrc=1' "sikstack feedback: the request to $BKS was $bk_block, by something in front of it: nothing was sent")" ] && [ "$bk_rep" = 0 ] \
  && ok "link's start reads a block (text or JSON) as one and writes nothing; a blocked poll ends the wait with the block's line and keeps the code, and the next run resumes it; feedback reads a block as one" \
  || bad "link and feedback under a block -- c3=$bk_c3 left=[$bk_left1|$bk_left2|$bk_left4] reports=$bk_rep [$bk_s1] [$bk_s2] [$bk_s3] [$bk_s4] [$bk_s5] [$bk_f1]"
if grep -rqF "$BKK" "$BKW"/*.txt "$BKW/fake" "$BKW/repo" "$BKW/si" 2>/dev/null || printf '%s\n' "$bk_l1$bk_l2$bk_d1$bk_e1$bk_s1$bk_s2$bk_s3$bk_s4$bk_s5$bk_f1" | grep -qF "$BKK"; then
  bad "the workspace key leaked into the tree, the output or the request log"
fi
kill "$BK_PID" 2>/dev/null; wait "$BK_PID" 2>/dev/null
