# tests/smoke/23-connect-design-publish.sh: connect and the design publish verbs. Tests 32 33.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 32: link through the connect page, and feedback -- link refuses a dirty workflow repo with nothing written; it prints the code and the connect address (never opening a browser with --no-browser), waits while the code is pending (exit 3 after --wait), keeps the same code on the next run, and on approval keeps the key (never printed) in the key file, writes and commits the [cloud] table and uploads the workspace; a declined or expired code ends with one line and nothing written; feedback sends {install_id, message, plugin_version} with no auth, reports the per-install limit in one line, and refuses a report naming a path outside the plugin or the repo, sending nothing; a report sent from a file on stdin (the look-back's form) arrives byte-equal and runs nothing =="
newtmp SIW; printf 'signin-smoke-key\n' > "$SIW/key"
si_fake() {  # si_fake <name>: a fake server logging into $SIW/<name>/; prints its PID
  python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$SIW/$1" --port-file "$SIW/$1.port" --key-file "$SIW/key" --project p-si --org o-si \
    --lifetime 300 > "$SIW/$1.txt" 2>&1 &
  _p=$!; for _ in $(seq 1 100); do [ -s "$SIW/$1.port" ] && break; sleep 0.1; done; echo "$_p"
}
si_up=$(si_fake up); SIS="http://127.0.0.1:$(cat "$SIW/up.port")"
si_eng() { ( cd "$SIW/$1" && XDG_CONFIG_HOME="$SIW/xdg" python3 "$ENG" "${@:2}" ) 2>&1; }
si_decide() { curl -s -X POST "$SIS/_fake/sign-in" -d "{\"code\":\"$1\",\"state\":\"$2\"}" >/dev/null; }
mkhost "$SIW/repo" && git -C "$SIW/repo/.sikstack" add -A && git -C "$SIW/repo/.sikstack" commit -qm "seed" >/dev/null 2>&1
# (b) set up; a dirty workflow repo is refused before any request. (An unset machine is linked, not refused: Test 42.)
( cd "$SIW/repo" && HOME="$SIW/home" CLAUDE_CONFIG_DIR="$SIW/cfg" SIKSTACK_SERVER="$SIS" python3 "$ENG" setup --email s@example.com --data-dir "$SIW/data" ) >/dev/null 2>&1
printf 'x\n' > "$SIW/repo/.sikstack/scratch.txt"
si_dirty=$(si_eng repo link --data-dir "$SIW/data" --no-browser --wait 1; echo "rc=$?")
rm -f "$SIW/repo/.sikstack/scratch.txt"
si_starts0=$(grep -c '"route": "sign-in"' "$SIW/up/requests.jsonl" 2>/dev/null); si_starts0=${si_starts0:-0}
# (c) pending: the code and address, exit 3 after --wait; the next run keeps the same code.
si_eng repo link --data-dir "$SIW/data" --no-browser --wait 2 > "$SIW/c1.txt"; si_rc1=$?
si_eng repo link --data-dir "$SIW/data" --no-browser --wait 2 > "$SIW/c2.txt"; si_rc2=$?
si_c1=$(code_of "$SIW/c1.txt"); si_c2=$(code_of "$SIW/c2.txt")
si_starts=$(grep -c '"route": "sign-in"' "$SIW/up/requests.jsonl")
[ "$(printf '%s\n' "$si_dirty" | tail -1)" = rc=1 ] && printf '%s\n' "$si_dirty" | grep -q 'uncommitted changes' && [ "$si_starts0" = 0 ] \
  && [ "$si_rc1" = 3 ] && [ "$si_rc2" = 3 ] && [ -n "$si_c1" ] && [ "$si_c1" = "$si_c2" ] && [ "$si_starts" = 1 ] \
  && grep -q "^connect page: http://127.0.0.1:$(cat "$SIW/up.port")/connect?code=$si_c1 (open it in your browser)" "$SIW/c1.txt" \
  && grep -q 'still waiting for the connect page' "$SIW/c1.txt" && grep -q '^waiting for the connect page again' "$SIW/c2.txt" \
  && grep -q '"repo": "repo"' "$SIW/up/requests.jsonl" && ! grep -q '"poll_token"' "$SIW/up/requests.jsonl" \
  && ok "link refuses a dirty workflow repo before any request; it prints the code and the connect address, waits (exit 3 after --wait) and keeps the same code on the next run" \
  || bad "link before approval -- dirty=[$si_dirty] rc=$si_rc1/$si_rc2 codes=$si_c1/$si_c2 starts=$si_starts0/$si_starts $(cat "$SIW/c1.txt")"
# (d) approved: the key is kept (0600, never printed), the [cloud] table written and committed, the workspace uploaded.
( si_eng repo link --data-dir "$SIW/data" --no-browser --wait 30 > "$SIW/d.txt"; echo "rc=$?" >> "$SIW/d.txt" ) &
si_bg=$!; sleep 1; si_decide "$si_c1" approved; wait "$si_bg"
si_key=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d[sys.argv[2]]["p-si"]["key"])' "$SIW/xdg/sikstack/workspace-keys.json" "$SIS" 2>/dev/null)
si_mode=$(python3 -c 'import os,stat,sys; print(oct(stat.S_IMODE(os.stat(sys.argv[1]).st_mode)))' "$SIW/xdg/sikstack/workspace-keys.json" 2>/dev/null)
si_head=$(curl -s "$SIS/_fake/state" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("head"))')
grep -q '^rc=0' "$SIW/d.txt" && [ "$si_key" = signin-smoke-key ] && [ "$si_mode" = 0o600 ] && ! grep -q signin-smoke-key "$SIW/d.txt" \
  && grep -qx 'project_id = "p-si"' "$SIW/repo/.sikstack/config.toml" && grep -qx "server = \"$SIS\"" "$SIW/repo/.sikstack/config.toml" \
  && [ "$(git -C "$SIW/repo/.sikstack" status --porcelain)" = " M works/events.jsonl" ] && git -C "$SIW/repo/.sikstack" log -1 --format=%s | grep -q 'link this checkout' \
  && [ "$si_head" -ge 1 ] 2>/dev/null && grep -q '^linked: [0-9]* file(s) sent' "$SIW/d.txt" && grep -q '^on the web: ' "$SIW/d.txt" \
  && [ -z "$(ls "$SIW/data/sign-in" 2>/dev/null)" ] \
  && ok "on approval link keeps the key in the key file (0600, never printed), writes and commits the [cloud] table and uploads the workspace (head r$si_head; the event log's sent lines then leave the disk, its one change in the workflow repo)" \
  || bad "link on approval -- key=$si_key mode=$si_mode head=$si_head $(cat "$SIW/d.txt")"
# (e) declined and expired codes end with one line; nothing is written.
mkhost "$SIW/repo2" && git -C "$SIW/repo2/.sikstack" add -A && git -C "$SIW/repo2/.sikstack" commit -qm seed >/dev/null 2>&1
for si_end in denied expired; do
  ( si_eng repo2 link --data-dir "$SIW/data" --no-browser --wait 30 > "$SIW/e-$si_end.txt"; echo "rc=$?" >> "$SIW/e-$si_end.txt" ) &
  si_bg=$!; sleep 1; si_decide "$(code_of "$SIW/e-$si_end.txt")" "$si_end"; wait "$si_bg"
done
grep -q '^rc=1' "$SIW/e-denied.txt" && grep -q 'declined on the connect page: nothing was written' "$SIW/e-denied.txt" \
  && grep -q '^rc=1' "$SIW/e-expired.txt" && grep -q 'no longer works: run /sikstack:link again' "$SIW/e-expired.txt" \
  && ! grep -q '^\[cloud\]' "$SIW/repo2/.sikstack/config.toml" && [ -z "$(git -C "$SIW/repo2/.sikstack" status --porcelain)" ] \
  && ok "a declined or an expired code ends link with one line, the checkout unlinked and clean" \
  || bad "link declined/expired -- $(cat "$SIW/e-denied.txt") / $(cat "$SIW/e-expired.txt")"
# (f) feedback: a second install that never signed in sends; past the per-install limit one line; a path or the repo's
# name is refused before any request.
( cd "$SIW/repo2" && HOME="$SIW/home" CLAUDE_CONFIG_DIR="$SIW/cfg" SIKSTACK_SERVER="$SIS" python3 "$ENG" setup --email t@example.com --data-dir "$SIW/data2" ) >/dev/null 2>&1
si_fb() { ( cd "$SIW/repo2" && python3 "$ENG" feedback --data-dir "$SIW/data2" "$@" ) 2>&1; echo "rc=$?"; }
si_f1=$(printf 'sign-in printed its code twice; expected once. plugin 1.0.0\n' | si_fb)
si_f2=$(si_fb --message "a second report")
si_f3=$(si_fb --message "a third report")
si_f4=$(si_fb --message "it broke at /home/me/app/main.py")
si_f5=$(si_fb --message "the repo2 checkout failed")
si_id2=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["install_id"])' "$SIW/data2/install.json")
si_pv=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$PLUGIN/.claude-plugin/plugin.json")
si_rep=$(curl -s "$SIS/_fake/reports" | python3 -c 'import json,sys; r=json.load(sys.stdin)["reports"]; print(len(r), r[0])')
kill "$si_up" 2>/dev/null; wait "$si_up" 2>/dev/null
printf '%s\n' "$si_f1" | grep -q '^sent: ' && [ "$(printf '%s\n' "$si_f1" | tail -1)" = rc=0 ] && printf '%s\n' "$si_f2" | grep -q '^sent: ' \
  && [ "$(printf '%s\n' "$si_f3" | grep -c '')" = 2 ] && printf '%s\n' "$si_f3" | grep -q 'refused -- this install has sent as many reports as it may for now (HTTP 429)' \
  && printf '%s\n' "$si_f4" | grep -q 'names a path outside the plugin' && [ "$(printf '%s\n' "$si_f4" | tail -1)" = rc=2 ] \
  && printf '%s\n' "$si_f5" | grep -q 'names this repo (repo2)' \
  && [ "$si_rep" = "2 {'install_id': '$si_id2', 'message': 'sign-in printed its code twice; expected once. plugin 1.0.0', 'plugin_version': '$si_pv'}" ] \
  && [ "$(grep -c '"route": "feedback"' "$SIW/up/requests.jsonl")" = 3 ] \
  && ok "feedback sends {install_id, message, plugin_version} from an install that never signed in, reports the per-install limit in one line, and refuses a path or the repo's name before any request" \
  || bad "feedback -- f1=[$si_f1] f2=[$si_f2] f3=[$si_f3] f4=[$si_f4] f5=[$si_f5] reports=[$si_rep]"
# (g) P133: feedback with no --data-dir uses the folder link finds: $CLAUDE_PLUGIN_DATA, else
# $CLAUDE_CONFIG_DIR/plugins/data/sikstack-sikstack (its own fake, so (f)'s counts stay as they were).
si_fbp=$(si_fake fb); SIF="http://127.0.0.1:$(cat "$SIW/fb.port")"; SID3="$SIW/cfg3/plugins/data/sikstack-sikstack"
( cd "$SIW/repo2" && HOME="$SIW/home" CLAUDE_CONFIG_DIR="$SIW/cfg3" SIKSTACK_SERVER="$SIF" python3 "$ENG" setup --data-dir "$SID3" ) >/dev/null 2>&1
si_g1=$( ( cd "$SIW/repo2" && env -u CLAUDE_PLUGIN_DATA CLAUDE_CONFIG_DIR="$SIW/cfg3" python3 "$ENG" feedback --message "the close printed no look-back line" ) 2>&1; echo "rc=$?")
si_g2=$( ( cd "$SIW/repo2" && CLAUDE_PLUGIN_DATA="$SID3" CLAUDE_CONFIG_DIR="$SIW/nowhere" python3 "$ENG" feedback --message "a second look-back report" ) 2>&1; echo "rc=$?")
si_id3=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["install_id"])' "$SID3/install.json" 2>/dev/null)
si_rep3=$(curl -s "$SIF/_fake/reports" | python3 -c 'import json,sys; r=json.load(sys.stdin)["reports"]; print(len(r), [(x["install_id"], x["message"]) for x in r])')
kill "$si_fbp" 2>/dev/null; wait "$si_fbp" 2>/dev/null
printf '%s\n' "$si_g1" | grep -q '^sent: ' && [ "$(printf '%s\n' "$si_g1" | tail -1)" = rc=0 ] && printf '%s\n' "$si_g2" | grep -q '^sent: ' \
  && [ -n "$si_id3" ] && [ "$si_rep3" = "2 [('$si_id3', 'the close printed no look-back line'), ('$si_id3', 'a second look-back report')]" ] \
  && ok "feedback with no --data-dir sends from the plugin's data folder link finds (CLAUDE_CONFIG_DIR's plugins/data/sikstack-sikstack, or CLAUDE_PLUGIN_DATA), and the fake receives exactly those reports" \
  || bad "feedback without --data-dir -- g1=[$si_g1] g2=[$si_g2] id=$si_id3 reports=[$si_rep3]"
# (h) P133 C01: close.md's look-back sends each approved report as Write's file on stdin, `sikstack feedback < <file>`.
# The matrix (a backticked command, $N and $VAR, a ", a ', a newline, then all at once) arrives byte-equal and runs
# nothing: `sikstack` is a shim on PATH that logs each run's arguments before the engine, and `touch` leaves no marker.
si_hp=$(si_fake ac); SIA="http://127.0.0.1:$(cat "$SIW/ac.port")"; fake_ctl "$SIA" '{"feedback_limit": 10}'; mkdir -p "$SIW/acbin" "$SIW/ac"
( cd "$SIW/repo2" && HOME="$SIW/home" CLAUDE_CONFIG_DIR="$SIW/cfg4" SIKSTACK_SERVER="$SIA" python3 "$ENG" setup --data-dir "$SIW/data4" ) >/dev/null 2>&1
printf '#!/bin/sh\necho "$*" >> "%s"\nexec python3 "%s" "$@"\n' "$SIW/ac/shim.log" "$ENG" > "$SIW/acbin/sikstack"; chmod +x "$SIW/acbin/sikstack"
printf '%s' 'After close=done the `sikstack check` step printed nothing; expected the `feedback=on` line (`touch acmark`).' > "$SIW/ac/1.txt"
printf '%s' 'Cost: $5 a run, see $HOME and ${HOME}.' > "$SIW/ac/2.txt"
printf '%s' 'the title "Look back" was cut at the ".' > "$SIW/ac/3.txt"
printf '%s' "the operator's yes wasn't read." > "$SIW/ac/4.txt"
printf '%s' $'the first line of a report\nand its second line.' > "$SIW/ac/5.txt"
printf '%s' $'all at once: `sikstack check`, $(touch acmark), $5, $HOME, "double", \'single\'\na second line.' > "$SIW/ac/6.txt"
for si_n in 1 2 3 4 5 6; do
  ( export PATH="$SIW/acbin:$PATH"; cd "$SIW/repo2" && CLAUDE_PLUGIN_DATA="$SIW/data4" SIKSTACK_SERVER="$SIA" sikstack feedback < "$SIW/ac/$si_n.txt" ) >> "$SIW/ac/out.txt" 2>&1
done
si_hm=$(curl -s "$SIA/_fake/reports" | python3 -c 'import json,sys; r=[x["message"] for x in json.load(sys.stdin)["reports"]]; s=[open(f"{sys.argv[1]}/{n}.txt", encoding="utf-8").read() for n in range(1, 7)]; print("equal" if r == s else f"sent={s!r} received={r!r}")' "$SIW/ac")
kill "$si_hp" 2>/dev/null; wait "$si_hp" 2>/dev/null
[ "$si_hm" = equal ] && [ "$(grep -c '^sent: ' "$SIW/ac/out.txt")" = 6 ] && [ "$(sort -u "$SIW/ac/shim.log")" = feedback ] \
  && [ "$(grep -c '' "$SIW/ac/shim.log")" = 6 ] && [ ! -e "$SIW/repo2/acmark" ] \
  && ok "a report sent as close.md's look-back sends it, from a file on stdin, arrives byte-equal and runs nothing: a backticked command, \$5 and \$HOME (literal text, so no path refusal), a \", a ', a newline, and all at once" \
  || bad "the look-back's send form -- [$si_hm] out=[$(cat "$SIW/ac/out.txt")] shim=[$(cat "$SIW/ac/shim.log" 2>/dev/null)] marker=$(ls "$SIW/repo2/acmark" 2>/dev/null)"

# ---------------------------------------------------------------------------
echo "== Test 33: the design publish verbs against the local fake sikstack -- design-publish refuses an unlinked checkout with the sign-in line, a folder with no manifest or an unmarked one, and a build over a cap (files, unpacked, compressed) naming the size and the cap, each before any request; it uploads out/ as one tar.gz (manifest.json at its root) with the workspace key as a Bearer, outside the cloud boundary, and prints the build's viewer on sikstack first (url=, as the server answers it), private= and the build's host last (host=); a second publish is a second row listed first; a local/ recording is private; design-delete removes one (a second delete is the server's 404 line); a wrong key and the server's 403 and 413 are one line each; --page names the round's pages (an entry or a route) into the packed manifest's round, a value no page has refused unsent; a build from another commit than its repo's HEAD is refused unsent, a dirty one publishes with a stale: line =="
newtmp DPW; DPX="$DPW/xdg"; DPH="$DPW/prod"; DPU="$DPW/unlinked"
dp() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$DPX" python3 "$ENG" "$@" ) 2>&1; }
{ mkhost "$DPH" && git -C "$DPH/.sikstack" add -A && git -C "$DPH/.sikstack" commit -q --allow-empty -m install && mkhost "$DPU"; } > "$DPW/setup.txt" 2>&1 \
  || bad "design publish probe: the installs failed -- $(tail -3 "$DPW/setup.txt")"
dp_build "$DPH/web/design" design/data/sample/recording.json; dp_build "$DPW/private" design/data/local/acme/recording.json
dp_build "$DPW/unmarked" design/data/sample/recording.json nomark; mkdir -p "$DPW/nobuild/out"
DPK="design-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
printf '%s\n' "$DPK" > "$DPW/key"; chmod 600 "$DPW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$DPW/fake" --port-file "$DPW/port" --key-file "$DPW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$DPW/fake.txt" 2>&1 &
DP_PID=$!   # Test 33b works on this fake and stops it; in a run without 33b, the suite's exit does (lib.sh's cleanup)
for _ in $(seq 1 100); do [ -s "$DPW/port" ] && break; sleep 0.1; done
DPS="http://127.0.0.1:$(cat "$DPW/port" 2>/dev/null)"
printf '%s\n' "$DPK" | ( cd "$DPH" && XDG_CONFIG_HOME="$DPX" python3 "$ENG" link "$DPS/projects/proj-1" --paste-key ) > "$DPW/link.txt" 2>&1 \
  || bad "design publish probe: the link failed -- $(tail -2 "$DPW/link.txt")"
DPL="$DPW/fake/requests.jsonl"
dp_n() { grep -c "\"route\": \"design\"" "$DPL" 2>/dev/null || true; }
# (a) unlinked: the sign-in line, nothing sent.
dp_o1=$(dp "$DPU" design-publish --folder "$DPH/web/design"); dp_rc1=$?
dp_o1b=$(dp "$DPU" design-builds); dp_rc1b=$?
[ "$dp_rc1" = 1 ] && [ "$dp_rc1b" = 1 ] && printf '%s\n' "$dp_o1" | grep -q '^design-publish: this checkout is not linked to sikstack .*run /sikstack:link' \
  && printf '%s\n' "$dp_o1b" | grep -q '^design-builds: this checkout is not linked' && [ "$(printf '%s\n' "$dp_o1" | grep -c '')" = 1 ] \
  && ok "an unlinked checkout is refused with the one sign-in line, publish and list alike" \
  || bad "the unlinked refusal is wrong -- rc=$dp_rc1/$dp_rc1b [$dp_o1] [$dp_o1b]"
# (b) two publishes of the same commit: two rows, newest first; the body is one tar.gz with manifest.json at its root;
# no workspace request around them (outside the boundary).
dp_ws0=$(ws_requests "$DPL")
dp_o2=$(dp "$DPH" design-publish --folder web/design); dp_rc2=$?
dp_o3=$(dp "$DPH" design-publish --folder web/design); dp_rc3=$?
dp_id2=$(printf '%s\n' "$dp_o2" | sed -n 's/^published=\([^ ]*\) .*/\1/p'); dp_id3=$(printf '%s\n' "$dp_o3" | sed -n 's/^published=\([^ ]*\) .*/\1/p')
dp_o4=$(dp "$DPH" design-builds); dp_rc4=$?
dp_post=$(grep '"route": "design"' "$DPL" | grep '"method": "POST"' | head -1)
[ "$dp_rc2" = 0 ] && [ "$dp_rc3" = 0 ] && [ -n "$dp_id2" ] && [ -n "$dp_id3" ] && [ "$dp_id2" != "$dp_id3" ] \
  && printf '%s\n' "$dp_o2" | grep -q "^published=$dp_id2 url=$DPS/projects/proj-1/design/$dp_id2 private=no commit=$(git -C "$DPH" rev-parse HEAD | cut -c1-12) branch=main size=[0-9]* files=[0-9]* compressed=[0-9]* host=http://$dp_id2.design.fake.localhost/\$" \
  && [ "$dp_rc4" = 0 ] && [ "$(printf '%s\n' "$dp_o4" | sed -n 1p)" = "builds=2 project=proj-1" ] \
  && printf '%s\n' "$dp_o4" | sed -n 2p | grep -q "^$dp_id3 " && printf '%s\n' "$dp_o4" | sed -n 3p | grep -q "^$dp_id2 url=$DPS/projects/proj-1/design/$dp_id2 published_at=.* private=no share=off host=http://$dp_id2.design.fake.localhost/\$" \
  && printf '%s\n' "$dp_post" | grep -q '"auth": "ok"' && printf '%s\n' "$dp_post" | grep -q '"content_type": "application/gzip"' \
  && printf '%s\n' "$dp_post" | grep -q '"names": \["_next", "_next/static", "_next/static/a.js", "index.html", "manifest.json", "system", "system/index.html"\]' \
  && [ "$(ws_requests "$DPL")" = "$dp_ws0" ] \
  && ok "design-publish uploads out/ as one tar.gz (manifest.json at its root) with the key as a Bearer, prints published= led by the build's viewer on sikstack (url=), private=no and its host last (host=); design-builds leads each row with the id and that url=; a second publish of the same commit is a second row, listed first by design-builds; no workspace request around them" \
  || bad "publish and list are wrong -- rc=$dp_rc2/$dp_rc3/$dp_rc4 [$dp_o2] [$dp_o4] post=[$dp_post] ws=$dp_ws0/$(ws_requests "$DPL")"
# (c) a local/ recording publishes as private, and the verb says so.
dp_o5=$(dp "$DPH" design-publish --folder "$DPW/private"); dp_rc5=$?
[ "$dp_rc5" = 0 ] && printf '%s\n' "$dp_o5" | sed -n 1p | grep -q "^published=b[a-z2-7]* url=$DPS/projects/proj-1/design/b[a-z2-7]* private=yes " \
  && printf '%s\n' "$dp_o5" | sed -n 2p | grep -q '^private: made from a private recording (design/data/local/acme/recording.json), so its share link cannot be turned on$' \
  && ok "a build from a design/data/local/ recording publishes as private=yes, with the one line saying its share link cannot be turned on" \
  || bad "the private publish is wrong -- rc=$dp_rc5 [$dp_o5]"
# (d) refusals before any request: no manifest, an unmarked one, and each cap naming the size and the cap.
mkdir -p "$DPW/files/out" && printf '{"$design": "sikstack-design-build"}' > "$DPW/files/out/manifest.json" \
  && ( cd "$DPW/files/out" && for i in $(seq 1 10000); do : > "f$i"; done )
mkdir -p "$DPW/big/out" && cp "$DPW/files/out/manifest.json" "$DPW/big/out/" && dd if=/dev/zero of="$DPW/big/out/blob" bs=1048576 count=101 2>/dev/null
mkdir -p "$DPW/packed/out" && cp "$DPW/files/out/manifest.json" "$DPW/packed/out/" && head -c 34000000 /dev/urandom > "$DPW/packed/out/noise"
dp_n0=$(dp_n)
dp_o6=$(dp "$DPH" design-publish --folder "$DPW/nobuild"); dp_rc6=$?
dp_o7=$(dp "$DPH" design-publish --folder "$DPW/unmarked"); dp_rc7=$?
dp_o8=$(dp "$DPH" design-publish --folder "$DPW/files"); dp_rc8=$?
dp_o9=$(dp "$DPH" design-publish --folder "$DPW/big"); dp_rc9=$?
dp_o10=$(dp "$DPH" design-publish --folder "$DPW/packed"); dp_rc10=$?
[ "$dp_rc6$dp_rc7$dp_rc8$dp_rc9$dp_rc10" = 11111 ] && [ "$(dp_n)" = "$dp_n0" ] \
  && printf '%s\n' "$dp_o6" | grep -q "^design-publish: refused -- .*nobuild has no build: .*manifest.json is missing" \
  && printf '%s\n' "$dp_o7" | grep -q '^design-publish: refused -- .*manifest.json is not a design build.s manifest (no "\$design": "sikstack-design-build")' \
  && printf '%s\n' "$dp_o8" | grep -q '^design-publish: refused -- the build holds 10,001 files: the cap is 10,000 files (nothing was published)$' \
  && printf '%s\n' "$dp_o9" | grep -q '^design-publish: refused -- the build is 105,906,[0-9,]* bytes (101.0 MB) unpacked: the cap is 100 MB unpacked' \
  && printf '%s\n' "$dp_o10" | grep -q '^design-publish: refused -- the build is [0-9,]* bytes (32.[2-9] MB) compressed: the cap is 32 MB compressed' \
  && ok "a folder with no manifest, an unmarked manifest, and a build over each cap (10,000 files, 100 MB unpacked, 32 MB compressed) are refused naming the size and the cap, before any request" \
  || bad "a pre-upload refusal is wrong -- rc=$dp_rc6$dp_rc7$dp_rc8$dp_rc9$dp_rc10 sent=$dp_n0/$(dp_n) [$dp_o6] [$dp_o7] [$dp_o8] [$dp_o9] [$dp_o10]"
# (e) delete: gone from the list; a second delete is the server's 404 line; a bad id is refused unsent.
dp_o11=$(dp "$DPH" design-delete "$dp_id2"); dp_rc11=$?
dp_o12=$(dp "$DPH" design-builds)
dp_o13=$(dp "$DPH" design-delete "$dp_id2"); dp_rc13=$?
dp_o14=$(dp "$DPH" design-delete "../x"); dp_rc14=$?
[ "$dp_rc11" = 0 ] && [ "$dp_o11" = "deleted=$dp_id2" ] && [ "$(printf '%s\n' "$dp_o12" | sed -n 1p)" = "builds=2 project=proj-1" ] \
  && ! printf '%s\n' "$dp_o12" | grep -q "^$dp_id2 " && [ "$dp_rc13" = 1 ] \
  && [ "$dp_o13" = "design-delete: sikstack refused (HTTP 404): build not found (nothing was deleted)" ] \
  && [ "$dp_rc14" = 1 ] && printf '%s\n' "$dp_o14" | grep -q "is not a build id" \
  && ok "design-delete removes the build (gone from design-builds); deleting it again relays the server's 404 in one line; a malformed id is refused unsent" \
  || bad "delete is wrong -- rc=$dp_rc11/$dp_rc13/$dp_rc14 [$dp_o11] [$dp_o12] [$dp_o13] [$dp_o14]"
# (f) a wrong key (401) and a key of another scope (the server's scope 403) read as the workspace key refused, naming
# link and unlink --from-disk (as the begin step's do); any other 403 and a 413 are the server's words: one line each.
cp "$DPX/sikstack/workspace-keys.json" "$DPW/keys.saved"
python3 - "$DPX/sikstack/workspace-keys.json" <<'PY2'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
for projects in d.values():
    for entry in projects.values():
        entry["key"] = "wrong-key"
open(p, "w").write(json.dumps(d))
PY2
dp_o15=$(dp "$DPH" design-builds); dp_rc15=$?
cp "$DPW/keys.saved" "$DPX/sikstack/workspace-keys.json"; chmod 600 "$DPX/sikstack/workspace-keys.json"
fake_ctl "$DPS" '{"design_answer": {"status": 403, "detail": "this key cannot reach a workspace"}}'
dp_o16=$(dp "$DPH" design-builds); dp_rc16=$?
fake_ctl "$DPS" '{"design_answer": {"status": 403, "detail": "this key'"'"'s scope is full: workspace routes need a workspace key"}}'
dp_o16s=$(dp "$DPH" design-builds); dp_rc16=$dp_rc16$?
fake_ctl "$DPS" '{"design_answer": {"status": 413, "detail": "the build is 104,857,601 bytes (100.0 MB) unpacked: the cap is 100 MB", "method": "POST"}}'
dp_o17=$(dp "$DPH" design-publish --folder web/design); dp_rc17=$?
# a wrong key on a big upload: the server refuses before reading the body, so the key is checked before the upload.
mkdir -p "$DPW/wide/out" && cp "$DPW/files/out/manifest.json" "$DPW/wide/out/" && head -c 4000000 /dev/urandom > "$DPW/wide/out/noise"
python3 - "$DPX/sikstack/workspace-keys.json" <<'PY2'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
for projects in d.values():
    for entry in projects.values():
        entry["key"] = "wrong-key"
open(p, "w").write(json.dumps(d))
PY2
dp_n18=$(dp_n); dp_o18=$(dp "$DPH" design-publish --folder "$DPW/wide"); dp_rc18=$?
cp "$DPW/keys.saved" "$DPX/sikstack/workspace-keys.json"; chmod 600 "$DPX/sikstack/workspace-keys.json"
dp_refused() { printf '%s' "$1: sikstack refused this checkout's workspace key (HTTP $2 at $DPS): the key was revoked, or its account was removed from the project's org; run \`sikstack link\` to get a new key through the connect page (an account still in the org gets back in), or \`sikstack unlink --from-disk\` to go back to local mode with the disk as it is ($3)"; }
[ "$dp_rc15$dp_rc16$dp_rc17$dp_rc18" = 11111 ] \
  && [ "$dp_o18" = "$(dp_refused design-publish 401 'nothing was published')" ] \
  && [ "$(dp_n)" = "$((dp_n18 + 1))" ] \
  && [ "$dp_o15" = "$(dp_refused design-builds 401 'nothing was read')" ] \
  && [ "$dp_o16s" = "$(dp_refused design-builds 403 'nothing was read')" ] \
  && [ "$dp_o16" = "design-builds: sikstack refused (HTTP 403): this key cannot reach a workspace (nothing was read)" ] \
  && [ "$dp_o17" = "design-publish: sikstack refused (HTTP 413): the build is 104,857,601 bytes (100.0 MB) unpacked: the cap is 100 MB (nothing was published)" ] \
  && ok "a wrong key's 401 and the server's scope 403 read as the workspace key refused, naming link and unlink --from-disk; another 403 and a 413 end the verb in one line naming the status and the server's words; a wrong key on a 4 MB publish is refused by one small request before the upload" \
  || bad "the server's refusals are wrong -- rc=$dp_rc15$dp_rc16$dp_rc17$dp_rc18 [$dp_o15] [$dp_o16] [$dp_o16s] [$dp_o17] [$dp_o18]"
# (g) the round (--page): entries and routes (a route selects every page with it) give round.pages, unique, in the
# order given (the manifest holds /f/1/, /f/2/, /d/: /d/ first stays first; a route's pages sit at its place in the
# manifest's order; a page named again keeps its first place), in the packed manifest only (out/manifest.json
# unchanged); no --page, no round key; a value no page has is refused in one line before any request.
dp_round() { python3 - "$DPL" "$1" <<'PY2'
import json, sys
posts = [json.loads(l) for l in open(sys.argv[1]) if '"route": "design"' in l and '"method": "POST"' in l]
print(json.dumps(posts[int(sys.argv[2])].get("round", "unlogged")))
PY2
}
dp_sum0=$(sha_stdin < "$DPH/web/design/out/manifest.json")
dp_o19=$(dp "$DPH" design-publish --folder web/design --page /d/ --page '/f/[id]' --page /f/2/); dp_rc19=$?
dp_r19=$(dp_round -1); dp_r2=$(dp_round 0)
dp_o19b=$(dp "$DPH" design-publish --folder web/design --page /f/2/ --page '/f/[id]'); dp_rc19=$dp_rc19$?; dp_r19b=$(dp_round -1)
dp_n20=$(dp_n); dp_o20=$(dp "$DPH" design-publish --folder web/design --page /d/ --page /nope/); dp_rc20=$?
[ "$dp_rc19" = 00 ] && printf '%s\n' "$dp_o19" | grep -q '^published=b' && [ "$dp_r19" = '{"pages": ["/d/", "/f/1/", "/f/2/"]}' ] \
  && [ "$dp_r19b" = '{"pages": ["/f/2/", "/f/1/"]}' ] \
  && [ "$dp_r2" = '"absent"' ] && [ "$(sha_stdin < "$DPH/web/design/out/manifest.json")" = "$dp_sum0" ] \
  && [ "$dp_rc20" = 1 ] && [ "$(dp_n)" = "$dp_n20" ] && [ "$(printf '%s\n' "$dp_o20" | grep -c '')" = 1 ] \
  && printf '%s\n' "$dp_o20" | grep -q "^design-publish: refused -- --page '/nope/' is no page of the build.*(nothing was published)\$" \
  && ok "design-publish --page takes a page's entry or route (a route selects both pages that share it): the packed manifest's round.pages are the matched entries, unique, in the order given (a route's pages at its place in the manifest's order, a repeat keeping its first place), and out/manifest.json is unchanged; a publish with no --page uploads no round; --page /nope/ is refused in one line naming it, before any request" \
  || bad "the round's publish is wrong -- rc=$dp_rc19/$dp_rc20 round=[$dp_r19] [$dp_r19b] plain=[$dp_r2] sent=$dp_n20/$(dp_n) [$dp_o19] [$dp_o20]"
# (g2) an options round: in a build with an options page, --page <options.entry> is the options page, recorded last
# in round.pages (after the pages, even when given first); a round may name only the options page; a build with no
# options page refuses that value, unsent.
dp_build "$DPW/opts" design/data/sample/recording.json && python3 - "$DPW/opts/out/manifest.json" <<'PY2'
import json, sys
m = json.load(open(sys.argv[1]))
m["options"] = {"name": None, "entry": "/options/", "directions": [{"key": "a", "label": "A", "entry": "/options/?direction=a"}]}
json.dump(m, open(sys.argv[1], "w"))
PY2
dp_o21=$(dp "$DPH" design-publish --folder "$DPW/opts" --page /options/ --page /d/); dp_rc21=$?; dp_r21=$(dp_round -1)
dp_o22=$(dp "$DPH" design-publish --folder "$DPW/opts" --page /options/); dp_rc22=$?; dp_r22=$(dp_round -1)
dp_n23=$(dp_n); dp_o23=$(dp "$DPH" design-publish --folder web/design --page /options/); dp_rc23=$?
[ "$dp_rc21" = 0 ] && printf '%s\n' "$dp_o21" | grep -q '^published=b' && [ "$dp_r21" = '{"pages": ["/d/", "/options/"]}' ] \
  && [ "$dp_rc22" = 0 ] && printf '%s\n' "$dp_o22" | grep -q '^published=b' && [ "$dp_r22" = '{"pages": ["/options/"]}' ] \
  && [ "$dp_rc23" = 1 ] && [ "$(dp_n)" = "$dp_n23" ] \
  && printf '%s\n' "$dp_o23" | grep -q "^design-publish: refused -- --page '/options/' is no page of the build.*(nothing was published)\$" \
  && ok "design-publish --page takes the options page's entry (manifest options.entry): round.pages records it last, after the pages, even when given first; a round may name only the options page; a build with no options page refuses it unsent" \
  || bad "the options round's publish is wrong -- rc=$dp_rc21/$dp_rc22/$dp_rc23 round=[$dp_r21] [$dp_r22] [$dp_o21] [$dp_o22] [$dp_o23]"
# (h) the stale-commit check, in a repo of its own: a build from another commit than HEAD is refused (both commits
# named, no request); one from a dirty tree publishes with one stale: line; one with no source is not checked.
DPR="$DPW/stalerepo"; mkdir -p "$DPR" && git -C "$DPR" init -q && git -C "$DPR" commit -q --allow-empty -m one \
  && git -C "$DPR" commit -q --allow-empty -m two
dp_old=$(git -C "$DPR" rev-parse HEAD~1); dp_head=$(git -C "$DPR" rev-parse HEAD)
dp_build "$DPR/old" design/data/sample/recording.json "" "$dp_old"
dp_build "$DPR/dirty" design/data/sample/recording.json "" "$dp_head" dirty
dp_build "$DPR/nosource" design/data/sample/recording.json "" none
dp_n21=$(dp_n); dp_o21=$(dp "$DPH" design-publish --folder "$DPR/old"); dp_rc21=$?; dp_n21b=$(dp_n)
dp_o22=$(dp "$DPH" design-publish --folder "$DPR/dirty"); dp_rc22=$?
dp_o23=$(dp "$DPH" design-publish --folder "$DPR/nosource"); dp_rc23=$?
[ "$dp_rc21" = 1 ] && [ "$dp_n21b" = "$dp_n21" ] && [ "$(printf '%s\n' "$dp_o21" | grep -c '')" = 1 ] \
  && printf '%s\n' "$dp_o21" | grep -q "^design-publish: refused -- the build was made from commit ${dp_old:0:7}, but its repo is at ${dp_head:0:7}: build the design folder again after the commit, then publish (nothing was published)\$" \
  && [ "$dp_rc22" = 0 ] && [ "$(printf '%s\n' "$dp_o22" | grep -c '')" = 2 ] && printf '%s\n' "$dp_o22" | sed -n 1p | grep -q '^published=b' \
  && printf '%s\n' "$dp_o22" | sed -n 2p | grep -q "^stale: the build was made from uncommitted changes on ${dp_head:0:7}" \
  && [ "$dp_rc23" = 0 ] && [ "$(printf '%s\n' "$dp_o23" | grep -c '')" = 1 ] && printf '%s\n' "$dp_o23" | grep -q '^published=b.* commit=none ' \
  && ok "the stale-commit check: a build made from a commit that is not its repo's HEAD is refused in one line naming both, before any request; a dirty tree's build publishes with one stale: line; a manifest with no source publishes with no line" \
  || bad "the stale-commit check is wrong -- rc=$dp_rc21/$dp_rc22/$dp_rc23 sent=$dp_n21/$dp_n21b [$dp_o21] [$dp_o22] [$dp_o23]"
# (i) the upload's own idle limit (wf_net.CLOUD_UPLOAD_IDLE, 90 s once connected): a server silent for 30 s after a
# 4 MB upload's last byte (busy with it) still publishes; a listing silent as long still fails at the 10 s every other
# request keeps; an upload silent past its limit after the whole body is one line that cannot say whether the build
# landed and names design-builds (in-process, the limit at 2 s, the server silent for 10 s). Each silence sits at least 8 s, on the suite's clock, from every limit
# it is judged against (30 against 90 and 10, 10 against 2), so a loaded machine's scheduling lag cannot cross it: a
# silence of 3 s against the limit of 2 s once published under the parallel runner.
fake_ctl "$DPS" '{"design_wait": {"seconds": 30, "method": "POST"}}'
dp_o24=$(dp "$DPH" design-publish --folder "$DPW/wide"); dp_rc24=$?
fake_ctl "$DPS" '{"design_wait": {"seconds": 30, "method": "GET"}}'
dp_o25=$(dp "$DPH" design-builds); dp_rc25=$?
fake_ctl "$DPS" '{"design_wait": {"seconds": 10, "method": "POST"}}'
dp_o26=$( cd "$DPH" && XDG_CONFIG_HOME="$DPX" python3 - "$DPW/wide" <<'PY2' 2>&1
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("workflow_engine", os.environ["ENG"])
mod = importlib.util.module_from_spec(spec); sys.modules["workflow_engine"] = mod; spec.loader.exec_module(mod)
net = sys.modules["wf_net"]  # the transport the engine imported: the limit design-publish reads at its upload
net.CLOUD_UPLOAD_IDLE = 2 * net.CLOUD_TIME_SCALE
try:
    sys.exit(mod.main(["design-publish", "--folder", sys.argv[1]]))
except SystemExit as exc:
    print(exc.code if isinstance(exc.code, str) else f"exit {exc.code}")
PY2
)
fake_ctl "$DPS" '{"design_wait": null}'
[ "$dp_rc24" = 0 ] && printf '%s\n' "$dp_o24" | grep -q '^published=b' && [ "$(printf '%s\n' "$dp_o24" | grep -c '')" = 1 ] \
  && [ "$dp_rc25" = 1 ] && [ "$dp_o25" = "design-builds: sikstack is not reachable at $DPS (no byte moved for $(sc 10) s): nothing was read" ] \
  && [ "$dp_o26" = "design-publish: sikstack is not reachable at $DPS (no byte moved for $(sc 2) s): the build may still have been published: design-builds lists the project's builds" ] \
  && ok "a server silent for 30 s after an upload's last byte still publishes it (the upload waits up to 90 s); a listing as silent fails at 10 s in one line; an upload silent past its limit says the build may still have landed and names design-builds" \
  || bad "the upload's idle limit is wrong -- rc=$dp_rc24/$dp_rc25 [$dp_o24] [$dp_o25] [$dp_o26]"
# (j) the line is chosen only by whether the whole request was handed to the socket. Not yet: a body stopped mid-send
# (the server reads 1 MB of about 24 MB, then stays silent 10 s: it fails at the upload's own limit, patched to 2 s), a
# refused connection (at once) and a set-up that stalls (a TLS port that never answers: at the connect's 10 s, the
# upload's 2 s notwithstanding) say nothing was published. Handed over: a server that reads the whole body, then closes
# 0, 0.3 or 0.8 s later (on the suite's clock) with no answer says the build may still have been published, over HTTP
# (the fake) and over TLS (a local server, when openssl makes its certificate). In-process, the refused, stalled and
# TLS targets stand in for the server at the upload only (the key check before it reaches the fake).
mkdir -p "$DPW/heavy/out" && cp "$DPW/files/out/manifest.json" "$DPW/heavy/out/" \
  && head -c 24000000 /dev/urandom > "$DPW/heavy/out/noise"
dp_may="the build may still have been published: design-builds lists the project's builds"
dp_o27=""
for dp_d in 0 0.3 0.8; do
  fake_ctl "$DPS" "{\"design_stall\": {\"after\": 100000000, \"seconds\": $dp_d, \"method\": \"POST\"}}"
  dp_o=$(dp "$DPH" design-publish --folder "$DPW/wide"); dp_o27="$dp_o27$dp_o rc=$?
"
done
dp_whole=$(python3 -c 'import json, sys
print(sum(1 for l in open(sys.argv[1]) for e in [json.loads(l)] if e.get("status") == "stalled" and e.get("bytes") and e.get("bytes") == e.get("length")))' "$DPL")
dp_tls=""
if command -v openssl >/dev/null 2>&1 && openssl req -x509 -newkey rsa:2048 -nodes -keyout "$DPW/tls.key" -out "$DPW/tls.crt" -days 2 \
     -subj /CN=localhost -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" > "$DPW/openssl.txt" 2>&1; then
  dp_tls="$DPW/tls"
else
  echo "note: no openssl to make a test certificate: the TLS close rows are skipped ($(tail -1 "$DPW/openssl.txt" 2>/dev/null))"
fi
fake_ctl "$DPS" '{"design_stall": {"after": 1000000, "seconds": 10, "method": "POST"}}'
dp_o28=$( cd "$DPH" && XDG_CONFIG_HOME="$DPX" python3 - "$DPW/heavy" "$DPW/wide" "$dp_tls" <<'PY2' 2>&1
import importlib.util, os, socket, ssl, sys, threading, time
spec = importlib.util.spec_from_file_location("workflow_engine", os.environ["ENG"])
mod = importlib.util.module_from_spec(spec); sys.modules["workflow_engine"] = mod; spec.loader.exec_module(mod)
net, wf_cloud_lease = sys.modules["wf_net"], sys.modules["wf_cloud_lease"]  # the transport and the module the design verbs call
net.CLOUD_UPLOAD_IDLE = 2 * net.CLOUD_TIME_SCALE
real = wf_cloud_lease.api_call
heavy, wide, tls = sys.argv[1:4]
def publish(name, folder, server=None):
    def call(link, prog, nothing, method, path, **kw):
        if method == "POST" and server:
            link.server = server
        return real(link, prog, nothing, method, path, **kw)
    wf_cloud_lease.api_call = call
    try:
        code = mod.main(["design-publish", "--folder", folder])
    except SystemExit as exc:
        code = exc.code
    line = code if isinstance(code, str) else f"exit {code}"
    print(f"{name}: " + (line.replace(server, "<server>") if server else line))
def tls_close(delay, whole):  # reads the whole body over TLS, then closes `delay` s later (the suite's clock), unanswered
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tls + ".crt", tls + ".key")
    ls = socket.socket(); ls.bind(("127.0.0.1", 0)); ls.listen(4)
    def run():
        raw, _ = ls.accept()
        try:
            c = ctx.wrap_socket(raw, server_side=True)
            buf = b""
            while b"\r\n\r\n" not in buf:
                piece = c.recv(65536)
                if not piece:
                    return
                buf += piece
            head, rest = buf.split(b"\r\n\r\n", 1)
            length = int([h for h in head.split(b"\r\n") if h.lower().startswith(b"content-length:")][0].split(b":")[1])
            got = len(rest)
            while got < length:
                piece = c.recv(65536)
                if not piece:
                    break
                got += len(piece)
            whole.append(got == length)
            time.sleep(delay * net.CLOUD_TIME_SCALE)
        except (OSError, ssl.SSLError):
            pass
        finally:
            raw.close(); ls.close()
    threading.Thread(target=run, daemon=True).start()
    return f"https://127.0.0.1:{ls.getsockname()[1]}"
publish("mid-send", heavy)
dead = socket.socket(); dead.bind(("127.0.0.1", 0)); dead_port = dead.getsockname()[1]; dead.close()
publish("refused", wide, f"http://127.0.0.1:{dead_port}")
mute = socket.socket(); mute.bind(("127.0.0.1", 0)); mute.listen(4)  # the kernel accepts; nothing ever answers
publish("set-up", wide, f"https://127.0.0.1:{mute.getsockname()[1]}")
if tls:
    ssl._create_default_https_context = lambda *a, **k: ssl.create_default_context(cafile=tls + ".crt")
    whole = []
    for delay in (0, 0.3, 0.8):
        publish(f"tls-{delay:g}", wide, tls_close(delay, whole))
    print(f"tls-whole: {sum(whole)}")
PY2
)
fake_ctl "$DPS" '{"design_stall": null}'
dp_st28=$(grep '"status": "stalled"' "$DPL" | grep -c '"bytes": 1000000,')
dp_x28='design-publish: sikstack is not reachable at <server> '
dp_tls_ok=1
if [ -n "$dp_tls" ]; then
  [ "$(printf '%s\n' "$dp_o28" | grep -c "^tls-[0-9.]*: $dp_x28(.*): $dp_may\$")" = 3 ] \
    && [ "$(printf '%s\n' "$dp_o28" | sed -n 7p)" = "tls-whole: 3" ] || dp_tls_ok=0
fi
[ "$(printf '%s' "$dp_o27" | grep -c "^design-publish: sikstack is not reachable at $DPS (.*): $dp_may rc=1\$")" = 3 ] \
  && [ "$dp_whole" = 3 ] && [ "$dp_st28" = 1 ] && [ "$dp_tls_ok" = 1 ] \
  && [ "$(printf '%s\n' "$dp_o28" | sed -n 1p)" = "mid-send: design-publish: sikstack is not reachable at $DPS (no byte moved for $(sc 2) s): nothing was published" ] \
  && printf '%s\n' "$dp_o28" | sed -n 2p | grep -q "^refused: $dp_x28(.*[Cc]onnection refused): nothing was published\$" \
  && printf '%s\n' "$dp_o28" | sed -n 3p | grep -Eq "^set-up: $dp_x28\((no byte moved for|fewer than 1024 bytes moved in) $(sc 10) s\): nothing was published\$" \
  && ok "only whether the whole request was handed to the socket picks the line: a body stopped mid-send (at the upload's own limit), a refused connection and a set-up that stalls (at the connect's 10 s) say nothing was published; a server that reads the whole body and closes 0, 0.3 or 0.8 s later says the build may still have been published, over HTTP and over TLS$([ -n "$dp_tls" ] || printf ' (TLS skipped: no openssl)')" \
  || bad "the upload's failure line is wrong -- whole=$dp_whole stalled=$dp_st28 tls=$dp_tls_ok [$dp_o27] [$dp_o28]"
