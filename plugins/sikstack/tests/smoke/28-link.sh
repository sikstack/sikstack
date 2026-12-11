# tests/smoke/28-link.sh: one way to link. Test 42.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 42: one way to link (0.13.0), against the local fake sikstack -- link <address> with no --data-dir and the plugin data variable unset finds \${CLAUDE_CONFIG_DIR}/plugins/data/sikstack-sikstack, makes the install id in an empty one and starts with no email (kind link, the address's project), then links on approval with no prompt; a saved key for the project links with no page and no new key, and a refused one falls back to the page; a linked checkout whose key is gone names /sikstack:link on every verb, and link re-keys its own project through the page (the [cloud] table kept, no refusal); the key is saved before the probe, a failing probe names sikstack link <server>/projects/<id>, and that line links as printed with no page and no second key; --paste-key reads one stdin line (an address with a trailing /workspace) and needs an address; --release prints one release line, then a new code; sign-in says it became link and runs it; link with no address offers an old [design] table's project on the connect page and its config commit drops the table, and a pasted address naming another project wins and drops it too; setup takes no email; no shipped text names the retired skill =="
newtmp OLW; OLK="one-link-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$OLK" > "$OLW/key"; chmod 600 "$OLW/key"
OLP=6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$OLW/fake" --port-file "$OLW/port" --key-file "$OLW/key" --project "$OLP" --org o-ol \
  --lifetime 600 > "$OLW/fake.txt" 2>&1 &
OL_PID=$!
for _ in $(seq 1 100); do [ -s "$OLW/port" ] && break; sleep 0.1; done
OLS="http://127.0.0.1:$(cat "$OLW/port" 2>/dev/null)"; OLL="$OLW/fake/requests.jsonl"; OLA="$OLS/projects/$OLP"
OLD="$OLW/cfg/plugins/data/sikstack-sikstack"   # the data folder the engine must find by itself
# A browser opener that only logs: a run that opens the connect page never reaches a real browser.
mkdir -p "$OLW/bin"; for _o in open xdg-open; do printf '#!/bin/sh\necho "$@" >> "%s/opened"\n' "$OLW" > "$OLW/bin/$_o"; chmod +x "$OLW/bin/$_o"; done
# olx <checkout> <xdg> <command...>: a command in $OLW/<checkout>, with no plugin data variable, a scratch config dir and
# the fake as the machine's server (with no address, never sikstack.com).
olx() { local _c=$1 _x=$2; shift 2; ( cd "$OLW/$_c" && env -u CLAUDE_PLUGIN_DATA PATH="$OLW/bin:$PATH" CLAUDE_CONFIG_DIR="$OLW/cfg" SIKSTACK_SERVER="$OLS" \
  XDG_CONFIG_HOME="$OLW/$_x" "$@" ) 2>&1; echo "rc=$?"; }
ol() { local _c=$1 _x=$2; shift 2; olx "$_c" "$_x" python3 "$ENG" "$@"; }
# ol_bg <out> <ol|olx> <checkout> <xdg> <args...>: run it in the background, approve its code on the fake once shown.
ol_bg() { local _o=$1 _f=$2; shift 2; ( "$_f" "$@" < /dev/null > "$OLW/$_o" ) & local _b=$!
  for _ in $(seq 1 150); do grep -q '^code: ' "$OLW/$_o" 2>/dev/null && break; sleep 0.1; done
  curl -s -X POST "$OLS/_fake/sign-in" -d "{\"code\":\"$(sed -n 's/^code: \([A-Z0-9-]*\) .*/\1/p' "$OLW/$_o" | head -1)\",\"state\":\"approved\"}" >/dev/null
  wait "$_b"; }
ol_starts() { grep -c '"route": "sign-in"' "$OLL" 2>/dev/null || true; }
ol_minted() { curl -s "$OLS/_fake/state" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("keys_minted"))'; }
ol_start() { grep '"route": "sign-in"' "$OLL" | tail -1 | python3 -c 'import json,sys
b = json.loads(sys.stdin.read())["body"]; print(",".join(sorted(b)), b.get("kind"), b.get("project_id"), b.get("release"))'; }
ol_key() { python3 -c 'import json,sys
try: print(json.load(open(sys.argv[1]))[sys.argv[2]][sys.argv[3]]["key"])
except Exception: print("none")' "$OLW/$1/sikstack/workspace-keys.json" "$OLS" "$OLP"; }
ol_drop() { python3 - "$OLW/$1/sikstack/workspace-keys.json" "$OLS" "$OLP" <<'PY'
import json, sys
path, server, project = sys.argv[1:]
data = json.load(open(path)); data[server].pop(project, None); open(path, "w").write(json.dumps(data))
PY
}
for _c in a b c e f g h i; do
  { mkhost "$OLW/$_c" && git -C "$OLW/$_c/.sikstack" add -A && git -C "$OLW/$_c/.sikstack" commit -q --allow-empty -m seed; } >/dev/null 2>&1
done
# (a) the address, no --data-dir, no plugin data variable, an empty data folder: the install id made, no email, no prompt.
ol_bg a.txt ol a x1 link "$OLA" --no-browser --wait 30
ol_a=$(ol_start); ol_aid=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["install_id"])' "$OLD/install.json" 2>/dev/null)
[ "$(tail -1 "$OLW/a.txt")" = rc=0 ] && grep -q '^linked: [0-9]* file(s) sent' "$OLW/a.txt" && grep -q "^store=cloud server=$OLS project=$OLP " "$OLW/a.txt" \
  && ! grep -q 'Paste a workspace key' "$OLW/a.txt" && [ -n "$ol_aid" ] && [ ! -e "$OLD/registration.json" ] \
  && [ "$ol_a" = "install_id,kind,plugin_version,project_id,repo link $OLP None" ] && grep '"route": "sign-in"' "$OLL" | grep -q "\"install_id\": \"$ol_aid\"" \
  && [ "$(ol_key x1)" = "$OLK" ] && [ ! -e "$OLW/opened" ] \
  && ok "link <address> with no --data-dir and the plugin data variable unset finds \${CLAUDE_CONFIG_DIR}/plugins/data/sikstack-sikstack, makes the install id there (no setup, no registration.json), starts with no email (kind link, the address's project) and links on approval with no prompt" \
  || bad "link through the connect page -- start=[$ol_a] install=$ol_aid $(ls "$OLD" 2>&1 | tr '\n' ' ') [$(cat "$OLW/a.txt")]"
# (b) a saved key for the address's project: a second (unused) checkout links with no page and no new key.
ol_s0=$(ol_starts); ol_k0=$(ol_minted)
ol_b=$(ol b x1 link "$OLA" --no-browser --wait 5 < /dev/null)
[ "$(printf '%s\n' "$ol_b" | tail -1)" = rc=0 ] && printf '%s\n' "$ol_b" | grep -q '^linked: joined sikstack' && ! printf '%s\n' "$ol_b" | grep -q '^code: ' \
  && [ "$(ol_starts)" = "$ol_s0" ] && [ "$(ol_minted)" = "$ol_k0" ] \
  && ok "a key saved for the address's project links a second checkout with no connect page and no new key" \
  || bad "link with a saved key -- starts=$ol_s0/$(ol_starts) minted=$ol_k0/$(ol_minted) [$ol_b]"
# (c) a saved key sikstack refuses: the page, for the same project.
mkdir -p "$OLW/x3/sikstack" && chmod 700 "$OLW/x3/sikstack"
printf '{"%s": {"%s": {"key": "not-the-key", "org_id": "o-ol"}}}\n' "$OLS" "$OLP" > "$OLW/x3/sikstack/workspace-keys.json"
chmod 600 "$OLW/x3/sikstack/workspace-keys.json"; ol_s0=$(ol_starts)
ol_bg c.txt ol c x3 link "$OLA" --no-browser --wait 30
[ "$(tail -1 "$OLW/c.txt")" = rc=0 ] && grep -q "^the key saved for $OLS project $OLP was refused" "$OLW/c.txt" && grep -q '^code: ' "$OLW/c.txt" \
  && [ "$(ol_starts)" = "$((ol_s0 + 1))" ] && [ "$(ol_start)" = "install_id,kind,plugin_version,project_id,repo link $OLP None" ] \
  && [ "$(ol_key x3)" = "$OLK" ] && grep -q '^linked: joined sikstack' "$OLW/c.txt" \
  && ok "a saved key sikstack refuses falls back to the connect page for the same project, and the new key replaces it" \
  || bad "link with a refused saved key -- starts=$ol_s0/$(ol_starts) [$(cat "$OLW/c.txt")]"
# (d) a linked checkout whose key entry is gone: every verb names /sikstack:link; link re-keys its own project.
ol_drop x1; ol_cfg0=$(sha "$OLW/a/.sikstack/config.toml")
ol_d1=$(ol a x1 next); ol_d2=$(ol a x1 design-builds); ol_d3=$(ol a x1 agenda-feedback list)
ol_s0=$(ol_starts)
ol_bg d.txt ol a x1 link --no-browser --wait 30
ol_d4=$(ol a x1 next)
ol_dok=1
for ol_o in "$ol_d1" "$ol_d2" "$ol_d3"; do
  { [ "$(printf '%s\n' "$ol_o" | tail -1)" != rc=0 ] && printf '%s\n' "$ol_o" | grep -qF 'run /sikstack:link (in a terminal: sikstack link)'; } || ol_dok=0
done
[ "$ol_dok" = 1 ] && [ "$(tail -1 "$OLW/d.txt")" = rc=0 ] && ! grep -q 'already linked' "$OLW/d.txt" && [ "$(ol_starts)" = "$((ol_s0 + 1))" ] \
  && [ "$(ol_start)" = "install_id,kind,plugin_version,project_id,repo link $OLP None" ] && [ "$(ol_key x1)" = "$OLK" ] \
  && [ "$(sha "$OLW/a/.sikstack/config.toml")" = "$ol_cfg0" ] && grep -q "^store=cloud server=$OLS project=$OLP " "$OLW/d.txt" \
  && [ "$(printf '%s\n' "$ol_d4" | tail -1)" = rc=0 ] \
  && ok "a linked checkout whose key is gone names /sikstack:link at next, design-builds and agenda-feedback; link with no address re-keys its own [cloud] project through the page (no refusal, the table unchanged), and next runs again" \
  || bad "the lost-key re-key -- [$ol_d1] [$ol_d2] [$ol_d3] starts=$ol_s0/$(ol_starts) start=[$(ol_start)] [$(cat "$OLW/d.txt")] next=[$ol_d4]"
# (d2) a linked checkout whose saved key sikstack refuses (revoked, or its account removed from the org): its commands
# say so and name link and unlink --from-disk, the begin step's and the API verbs' alike (design-builds, design-publish,
# design-delete, agenda-feedback list, file and dismiss); link then re-keys through the page instead of answering
# already linked.
python3 - "$OLW/x1/sikstack/workspace-keys.json" "$OLS" "$OLP" <<'PY'
import json, sys
path, server, project = sys.argv[1:]
data = json.load(open(path)); data[server][project]["key"] = "refused-key"; open(path, "w").write(json.dumps(data))
PY
ol_fid=0f1e2d3c-4b5a-4968-8778-695a4b3c2d1e
dp_build "$OLW/dpb" design/data/sample/recording.json
ol_r1=$(ol a x1 next); ol_r2=$(ol a x1 sync)
ol_r5=$(ol a x1 design-builds); ol_r6=$(ol a x1 design-publish --folder "$OLW/dpb")
ol_r7=$(ol a x1 design-delete bnotabuildbutwellformed); ol_r8=$(ol a x1 agenda-feedback list)
ol_r9=$(ol a x1 agenda-feedback file "$ol_fid" --new --title "a probe" --author agent:smoke)
ol_r10=$(ol a x1 agenda-feedback dismiss "$ol_fid" --author agent:smoke)
ol_s0=$(ol_starts)
ol_bg r3.txt ol a x1 link --no-browser --wait 30
ol_r4=$(ol a x1 next)
ol_rok=1
for ol_o in "$ol_r1" "$ol_r2" "$ol_r5" "$ol_r6" "$ol_r7" "$ol_r8" "$ol_r9" "$ol_r10"; do
  { [ "$(printf '%s\n' "$ol_o" | tail -1)" != rc=0 ] && printf '%s\n' "$ol_o" | grep -qF "sikstack refused this checkout's workspace key (HTTP 401 at $OLS): the key was revoked, or its account was removed from the project's org; run \`sikstack link\` to get a new key through the connect page" \
    && printf '%s\n' "$ol_o" | grep -qF '`sikstack unlink --from-disk`' && ! printf '%s\n' "$ol_o" | grep -q 'not reachable'; } || ol_rok=0
done
[ "$ol_rok" = 1 ] && [ "$(tail -1 "$OLW/r3.txt")" = rc=0 ] && ! grep -q 'already linked' "$OLW/r3.txt" \
  && grep -q "^the key saved for this checkout's project $OLP was refused (HTTP 401): a new key for it" "$OLW/r3.txt" \
  && [ "$(ol_starts)" = "$((ol_s0 + 1))" ] && [ "$(ol_key x1)" = "$OLK" ] \
  && [ "$(sha "$OLW/a/.sikstack/config.toml")" = "$ol_cfg0" ] && [ "$(printf '%s\n' "$ol_r4" | tail -1)" = rc=0 ] \
  && ok "a linked checkout whose saved key sikstack refuses (401) reads as the key refused, naming link and unlink --from-disk (never 'not reachable'), at next and sync and at the API verbs (design-builds, design-publish, design-delete, agenda-feedback list, file and dismiss); link then re-keys its own project through the page instead of answering already linked, and next runs again" \
  || bad "the refused-key re-key -- [$ol_r1] [$ol_r2] [$ol_r5] [$ol_r6] [$ol_r7] [$ol_r8] [$ol_r9] [$ol_r10] starts=$ol_s0/$(ol_starts) [$(cat "$OLW/r3.txt")] next=[$ol_r4]"
# (e) jyhe 1: the key is saved before the probe; the probe fails; the line it prints links as printed, with no page.
curl -s -X POST -H 'Content-Type: application/json' -d '{"workspace_answer": {"status": 503, "detail": "down for a moment", "route": "head"}}' "$OLS/_fake/control" >/dev/null
ol_k0=$(ol_minted)
ol_bg e1.txt ol e x5 link "$OLA" --no-browser --wait 30
ol_line=$(grep -o 'run sikstack link [^ ]*' "$OLW/e1.txt" | head -1 | sed 's/^run //'); ol_s0=$(ol_starts)
ol_e2=$(olx e x5 sh -c "$ol_line" < /dev/null)
[ "$(tail -1 "$OLW/e1.txt")" = rc=1 ] && grep -q 'sikstack answered HTTP 503' "$OLW/e1.txt" && [ "$ol_line" = "sikstack link $OLA" ] \
  && [ "$(printf '%s\n' "$ol_e2" | tail -1)" = rc=0 ] && printf '%s\n' "$ol_e2" | grep -q '^linked: ' && ! printf '%s\n' "$ol_e2" | grep -q '^code: ' \
  && [ "$(ol_starts)" = "$ol_s0" ] && [ "$(ol_minted)" = "$((ol_k0 + 1))" ] && [ "$(ol_key x5)" = "$OLK" ] \
  && ok "the approved key is saved before the first probe; a probe that fails (HTTP 503) names sikstack link <server>/projects/<id>, and that line, run as printed, links with no page and no second key" \
  || bad "jyhe 1 -- line=[$ol_line] starts=$ol_s0/$(ol_starts) minted=$ol_k0/$(ol_minted) [$(cat "$OLW/e1.txt")] [$ol_e2]"
# (f) --paste-key: needs an address; reads one stdin line (an address with a trailing section) and links as before.
ol_f1=$(ol f x6 link --paste-key < /dev/null); ol_s0=$(ol_starts)
ol_f2=$(printf '%s\n' "$OLK" | ol f x6 link "$OLA/workspace" --paste-key)
[ "$(printf '%s\n' "$ol_f1" | tail -1)" != rc=0 ] && printf '%s\n' "$ol_f1" | grep -q 'paste-key needs the project.s page address' \
  && [ "$(printf '%s\n' "$ol_f2" | tail -1)" = rc=0 ] && printf '%s\n' "$ol_f2" | grep -q "^store=cloud server=$OLS project=$OLP " \
  && [ "$(ol_starts)" = "$ol_s0" ] && [ "$(ol_key x6)" = "$OLK" ] \
  && ok "link --paste-key refuses with no address; with one (a trailing /workspace taken) it reads one stdin line and links, with no page" \
  || bad "link --paste-key -- [$ol_f1] [$ol_f2] starts=$ol_s0/$(ol_starts)"
# (g) --release: one release line, then a new code; (h) sign-in says it became link, in one line, and runs it.
ol_g=$(ol g x7 link --release --no-browser --wait 1); ol_gs=$(ol_start)
ol_h=$(ol g x7 sign-in --no-browser --wait 1)
[ "$(printf '%s\n' "$ol_g" | tail -1)" = rc=3 ] && [ "$(printf '%s\n' "$ol_g" | grep -c '^releas')" = 1 ] \
  && printf '%s\n' "$ol_g" | grep -qx 'released: this install no longer belongs to its previous account; the next Connect claims it' \
  && [ "$(printf '%s\n' "$ol_g" | grep -n '^releas' | cut -d: -f1)" -lt "$(printf '%s\n' "$ol_g" | grep -n '^code: ' | cut -d: -f1)" ] \
  && [ "$ol_gs" = "install_id,kind,plugin_version,release,repo link None True" ] \
  && [ "$(printf '%s\n' "$ol_h" | head -1)" = "sikstack sign-in became sikstack link (/sikstack:sign""-in is now /sikstack:link): running sikstack link" ] \
  && [ "$(printf '%s\n' "$ol_h" | grep -c 'became')" = 1 ] && printf '%s\n' "$ol_h" | grep -q '^waiting for the connect page again' \
  && [ "$(printf '%s\n' "$ol_h" | tail -1)" = rc=3 ] \
  && ok "link --release prints one released: line, then a new code (release: true); sign-in prints one line saying it became link, then runs it (the same code resumed)" \
  || bad "link --release / the sign-in alias -- start=[$ol_gs] [$ol_g] [$ol_h]"
# (i) an old [design] table (the retired design-link's, committed) and no address: link offers the table's project on the
# connect page (kind link, project_id the table's), links it, and its own config commit drops the table; design-publish
# then goes through [cloud] with no retired note.
printf '\n[design]\nschema = 1\nserver = "%s"\nproject_id = "%s"\nlinked_at = "2026-11-20T00:00:00Z"\n' "$OLS" "$OLP" >> "$OLW/h/.sikstack/config.toml"
git -C "$OLW/h/.sikstack" commit -qam "chore: an older engine's design table"
ol_bg i1.txt ol h x8 link --no-browser --wait 30
ol_i1=$(ol_start)
ol_ih=$(git -C "$OLW/h/.sikstack" log -1 --format=%H -- config.toml)
ol_is=$(git -C "$OLW/h/.sikstack" log -1 --format=%s "$ol_ih"); ol_id=$(git -C "$OLW/h/.sikstack" show --format= "$ol_ih" -- config.toml)
dp_build "$OLW/h/web/design" design/data/sample/recording.json
ol_i2=$(ol h x8 design-publish --folder "$OLW/h/web/design")
[ "$(tail -1 "$OLW/i1.txt")" = rc=0 ] && [ "$ol_i1" = "install_id,kind,plugin_version,project_id,repo link $OLP None" ] \
  && grep -qx "offering project $OLP, the old \[design\] table's, on the connect page: linking drops that table" "$OLW/i1.txt" \
  && grep -qx 'the old \[design\] table is dropped: this link publishes design builds now' "$OLW/i1.txt" && grep -q '^linked: ' "$OLW/i1.txt" \
  && case "$ol_is" in "chore(sikstack): link this checkout to $OLS") true ;; *) false ;; esac \
  && printf '%s\n' "$ol_id" | grep -qx -- '-\[design\]' && printf '%s\n' "$ol_id" | grep -qx -- '+\[cloud\]' \
  && ! grep -q '^\[design\]' "$OLW/h/.sikstack/config.toml" && grep -qx "project_id = \"$OLP\"" "$OLW/h/.sikstack/config.toml" \
  && [ -z "$(git -C "$OLW/h/.sikstack" status --porcelain -- config.toml)" ] \
  && [ "$(printf '%s\n' "$ol_i2" | tail -1)" = rc=0 ] && printf '%s\n' "$ol_i2" | grep -q '^published=' && ! printf '%s\n' "$ol_i2" | grep -q 'retired' \
  && ok "link with no address on a checkout holding an old [design] table offers that table's project (the start sends kind link and its project_id), links it, and its own config commit ($ol_is) drops [design] beside the new [cloud]; design-publish then goes through the link with no retired note" \
  || bad "link and an old [design] table -- start=[$ol_i1] commit=[$ol_is] diff=[$(printf '%s\n' "$ol_id" | grep '^[-+]\[')] [$(cat "$OLW/i1.txt")] publish=[$ol_i2]"
# (i2) a pasted address naming another project than the table's: the address wins, the table is dropped, one line says so.
ol_q=0a1b2c3d-4e5f-4061-8273-948596a7b8c9
printf '\n[design]\nschema = 1\nserver = "%s"\nproject_id = "%s"\n' "$OLS" "$ol_q" >> "$OLW/i/.sikstack/config.toml"
git -C "$OLW/i/.sikstack" commit -qam "chore: an older engine's design table"
ol_i3=$(printf '%s\n' "$OLK" | ol i x9 link "$OLA" --paste-key)
ol_i3d=$(git -C "$OLW/i/.sikstack" show --format= "$(git -C "$OLW/i/.sikstack" log -1 --format=%H -- config.toml)" -- config.toml)
[ "$(printf '%s\n' "$ol_i3" | tail -1)" = rc=0 ] \
  && [ "$(printf '%s\n' "$ol_i3" | grep -c '\[design\]')" = 1 ] \
  && printf '%s\n' "$ol_i3" | grep -qx "the old \[design\] table named project $ol_q; this link to project $OLP wins, and the table is dropped" \
  && ! grep -q '^\[design\]' "$OLW/i/.sikstack/config.toml" && printf '%s\n' "$ol_i3d" | grep -qx -- '-\[design\]' \
  && [ -z "$(git -C "$OLW/i/.sikstack" status --porcelain -- config.toml)" ] && ! grep '"route": "sign-in"' "$OLL" | grep -q "$ol_q" \
  && ok "a pasted address naming another project than the old [design] table's links the address's project, and the table is dropped in the link's commit, with one line saying the link wins" \
  || bad "a pasted address over an old [design] table -- [$ol_i3] diff=[$(printf '%s\n' "$ol_i3d" | grep '^[-+]\[')]"
# (j) setup takes no email: it registers {install_id, plugin_version}.
ol_j=$( cd "$OLW/a" && HOME="$OLW/home" CLAUDE_CONFIG_DIR="$OLW/cfg2" SIKSTACK_SERVER="$OLS" python3 "$ENG" setup --data-dir "$OLW/sdata" 2>&1; echo "rc=$?")
ol_jb=$(grep '"route": "installs"' "$OLL" | tail -1 | python3 -c 'import json,sys; print(",".join(sorted(json.loads(sys.stdin.read())["body"])))')
[ "$(printf '%s\n' "$ol_j" | tail -1)" = rc=0 ] && printf '%s\n' "$ol_j" | grep -q "^registration: registered with $OLS" && [ "$ol_jb" = "install_id,plugin_version" ] \
  && ok "setup with no email makes the install id and registers {install_id, plugin_version}" \
  || bad "setup without an email -- body=[$ol_jb] [$ol_j]"
# (k) the retired skill's name: only the alias's own line and the CHANGELOG's history hold it.
ol_old="/sikstack:sign""-in"; ol_readme="$PLUGIN/../../README.md"; [ -f "$ol_readme" ] || ol_readme=""
ol_left=$(grep -rnF "$ol_old" "$PLUGIN" $ol_readme 2>/dev/null | grep -v '/CHANGELOG.md:' | grep -v '/changelog/[0-9]*\.md:' | grep -v 'became sikstack link')
[ -z "$ol_left" ] && [ ! -e "$PLUGIN/skills/sign-in" ] && [ -f "$PLUGIN/skills/link/SKILL.md" ] \
  && ok "no shipped text but the alias's own line and the CHANGELOG names the retired skill; skills/link/ ships and skills/sign-in/ is gone" \
  || bad "the retired skill is still named -- [$ol_left]"
if grep -rqF "$OLK" "$OLW"/*.txt "$OLW/fake" "$OLW/a" "$OLW/h" "$OLW/i" 2>/dev/null; then bad "the workspace key leaked into a tree, the output or the request log"; fi
kill "$OL_PID" 2>/dev/null; wait "$OL_PID" 2>/dev/null
