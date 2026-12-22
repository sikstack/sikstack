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
  si_bg=$!; for _ in $(seq 1 150); do grep -q '^code: \|^rc=' "$SIW/e-$si_end.txt" 2>/dev/null && break; sleep 0.1; done
  si_decide "$(code_of "$SIW/e-$si_end.txt")" "$si_end"; wait "$si_bg"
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
echo "== Test 33: the design publish verbs against the local fake sikstack -- design-publish refuses an unlinked checkout with the sign-in line, a folder with no manifest or an unmarked one, and a build over a cap (files, unpacked, compressed) naming the size and the cap, each before any request; it uploads out/ as one tar.gz (manifest.json at its root) with the workspace key as a Bearer (bare design-publish crosses the cloud boundary with 0 workspace commits when no co-work slice is active, while --revises none and design-builds stay outside with 0 workspace requests), and prints the build's viewer on sikstack first (url=, as the server answers it), private= and the build's host last (host=); a second publish is a second row listed first; a local/ recording is private; design-delete removes one (a second delete is the server's 404 line); a wrong key and the server's 403 and 413 are one line each; --page names the round's pages (an entry or a route) into the packed manifest's round, a value no page has refused unsent; --state after a --page names that page's states into round.states, a misplaced or unknown key, or one whose entry is no {key, label}, refused unsent; a build from another commit than its repo's HEAD is refused unsent, a dirty one publishes with a stale: line =="
newtmp DPW; DPX="$DPW/xdg"; DPH="$DPW/prod"; DPU="$DPW/unlinked"
dp() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$DPX" python3 "$ENG" "$@" ) 2>&1; }
{ mkhost "$DPH" && printf 'prod\n' > "$DPH/README.md" && git -C "$DPH" add README.md && git -C "$DPH" commit -qm "chore: product" && git -C "$DPH/.sikstack" add -A && git -C "$DPH/.sikstack" commit -q --allow-empty -m install && mkhost "$DPU"; } > "$DPW/setup.txt" 2>&1 \
  || bad "design publish probe: the installs failed -- $(tail -3 "$DPW/setup.txt")"
dp_build "$DPH/web/design" design/data/sample/recording.json; dp_build "$DPW/private" design/data/local/acme/recording.json
dp_build "$DPW/unmarked" design/data/sample/recording.json nomark; mkdir -p "$DPW/nobuild/out"
DPK="design-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
printf '%s\n' "$DPK" > "$DPW/key"; chmod 600 "$DPW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$DPW/fake" --port-file "$DPW/port" --key-file "$DPW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$DPW/fake.txt" 2>&1 &
DP_PID=$!   # Tests 33c and 33b work on this fake and 33b stops it; in a run without 33b, the suite's exit does (lib.sh's cleanup)
for _ in $(seq 1 100); do [ -s "$DPW/port" ] && break; sleep 0.1; done
DPS="http://127.0.0.1:$(cat "$DPW/port" 2>/dev/null)"
printf '%s\n' "$DPK" | ( cd "$DPH" && XDG_CONFIG_HOME="$DPX" python3 "$ENG" link "$DPS/projects/proj-1" --paste-key ) > "$DPW/link.txt" 2>&1 \
  || bad "design publish probe: the link failed -- $(tail -2 "$DPW/link.txt")"
DPL="$DPW/fake/requests.jsonl"
dp_n() { grep -c "\"route\": \"design\"" "$DPL" 2>/dev/null || true; }
dp_all() { grep -c '' "$DPL" 2>/dev/null || true; }
dp_ws_commits() { grep '"path": "/api/workspace/' "$DPL" 2>/dev/null | grep -c '/commit"' || true; }
# (a) unlinked: the sign-in line, nothing sent.
dp_o1=$(dp "$DPU" design-publish --folder "$DPH/web/design"); dp_rc1=$?
dp_o1b=$(dp "$DPU" design-builds); dp_rc1b=$?
[ "$dp_rc1" = 1 ] && [ "$dp_rc1b" = 1 ] && printf '%s\n' "$dp_o1" | grep -q '^design-publish: this checkout is not linked to sikstack .*run /sikstack:link' \
  && printf '%s\n' "$dp_o1b" | grep -q '^design-builds: this checkout is not linked' && [ "$(printf '%s\n' "$dp_o1" | grep -c '')" = 1 ] \
  && ok "an unlinked checkout is refused with the one sign-in line, publish and list alike" \
  || bad "the unlinked refusal is wrong -- rc=$dp_rc1/$dp_rc1b [$dp_o1] [$dp_o1b]"
# (b) two publishes of the same commit: two rows, newest first; the body is one tar.gz with manifest.json at its root;
# bare design-publish crosses the cloud boundary to check for an active co-work slice (0 workspace commits when none
# exists), while --revises none and design-builds stay outside the boundary (0 workspace requests).
dp_ws0=$(ws_requests "$DPL"); dp_wc0=$(dp_ws_commits); dp_hd0=$(fake_head "$DPS")
dp_o2=$(dp "$DPH" design-publish --folder web/design); dp_rc2=$?
dp_ws1=$(ws_requests "$DPL"); dp_wc1=$(dp_ws_commits); dp_hd1=$(fake_head "$DPS")
dp_o3=$(dp "$DPH" design-publish --folder web/design --revises none); dp_rc3=$?
dp_id2=$(printf '%s\n' "$dp_o2" | sed -n 's/^published=\([^ ]*\) .*/\1/p'); dp_id3=$(printf '%s\n' "$dp_o3" | sed -n 's/^published=\([^ ]*\) .*/\1/p')
dp_o4=$(dp "$DPH" design-builds); dp_rc4=$?
dp_post=$(grep '"route": "design"' "$DPL" | grep '"method": "POST"' | head -1)
[ "$dp_rc2" = 0 ] && [ "$dp_rc3" = 0 ] && [ -n "$dp_id2" ] && [ -n "$dp_id3" ] && [ "$dp_id2" != "$dp_id3" ] \
  && printf '%s\n' "$dp_o2" | grep -q "^published=$dp_id2 url=$DPS/projects/proj-1/design/$dp_id2 private=no commit=$(git -C "$DPH" rev-parse HEAD | cut -c1-12) branch=main size=[0-9]* files=[0-9]* compressed=[0-9]* host=http://$dp_id2.design.fake.localhost/\$" \
  && [ "$dp_rc4" = 0 ] && [ "$(printf '%s\n' "$dp_o4" | sed -n 1p)" = "builds=2 project=proj-1" ] \
  && printf '%s\n' "$dp_o4" | sed -n 2p | grep -q "^$dp_id3 " && printf '%s\n' "$dp_o4" | sed -n 3p | grep -q "^$dp_id2 url=$DPS/projects/proj-1/design/$dp_id2 published_at=.* private=no share=off host=http://$dp_id2.design.fake.localhost/\$" \
  && printf '%s\n' "$dp_post" | grep -q '"auth": "ok"' && printf '%s\n' "$dp_post" | grep -q '"content_type": "application/gzip"' \
  && printf '%s\n' "$dp_post" | grep -q '"names": \["_next", "_next/static", "_next/static/a.js", "index.html", "manifest.json", "system", "system/index.html"\]' \
  && [ "$dp_ws1" -gt "$dp_ws0" ] && [ "$dp_wc1" = "$dp_wc0" ] && [ "$dp_hd1" = "$dp_hd0" ] && [ "$(ws_requests "$DPL")" = "$dp_ws1" ] \
  && ok "design-publish uploads out/ as one tar.gz (manifest.json at its root) with the key as a Bearer, prints published= led by the build's viewer on sikstack (url=), private=no and its host last (host=); design-builds leads each row with the id and that url=; a second publish of the same commit is a second row, listed first by design-builds; bare design-publish crosses the cloud boundary with 0 workspace commits when no co-work slice is active, while --revises none and design-builds make 0 workspace requests" \
  || bad "publish and list are wrong -- rc=$dp_rc2/$dp_rc3/$dp_rc4 [$dp_o2] [$dp_o4] post=[$dp_post] ws=$dp_ws0/$dp_ws1/$(ws_requests "$DPL") wc=$dp_wc0/$dp_wc1 hd=$dp_hd0/$dp_hd1"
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
dp_n0=$(dp_n); dp_t0=$(dp_all)
dp_o6=$(dp "$DPH" design-publish --folder "$DPW/nobuild"); dp_rc6=$?
dp_o7=$(dp "$DPH" design-publish --folder "$DPW/unmarked"); dp_rc7=$?
dp_o8=$(dp "$DPH" design-publish --folder "$DPW/files"); dp_rc8=$?
dp_o9=$(dp "$DPH" design-publish --folder "$DPW/big"); dp_rc9=$?
dp_o10=$(dp "$DPH" design-publish --folder "$DPW/packed"); dp_rc10=$?
[ "$dp_rc6$dp_rc7$dp_rc8$dp_rc9$dp_rc10" = 11111 ] && [ "$(dp_n)" = "$dp_n0" ] && [ "$(dp_all)" = "$dp_t0" ] \
  && printf '%s\n' "$dp_o6" | grep -q "^design-publish: refused -- .*nobuild has no build: .*manifest.json is missing" \
  && printf '%s\n' "$dp_o7" | grep -q '^design-publish: refused -- .*manifest.json is not a design build.s manifest (no "\$design": "sikstack-design-build")' \
  && printf '%s\n' "$dp_o8" | grep -q '^design-publish: refused -- the build holds 10,001 files: the cap is 10,000 files (nothing was published)$' \
  && printf '%s\n' "$dp_o9" | grep -q '^design-publish: refused -- the build is 105,906,[0-9,]* bytes (101.0 MB) unpacked: the cap is 100 MB unpacked' \
  && printf '%s\n' "$dp_o10" | grep -q '^design-publish: refused -- the build is [0-9,]* bytes (32.[2-9] MB) compressed: the cap is 32 MB compressed' \
  && ok "a folder with no manifest, an unmarked manifest, and a build over each cap (10,000 files, 100 MB unpacked, 32 MB compressed) are refused naming the size and the cap, before any request" \
  || bad "a pre-upload refusal is wrong -- rc=$dp_rc6$dp_rc7$dp_rc8$dp_rc9$dp_rc10 sent=$dp_n0/$(dp_n) all=$dp_t0/$(dp_all) [$dp_o6] [$dp_o7] [$dp_o8] [$dp_o9] [$dp_o10]"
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
# a wrong key on a big upload: the server refuses before reading the body, so the key is checked before the upload
# (--revises none hits the design API's 1 small GET with 0 workspace requests; bare design-publish hits cloud begin's
# 1 small workspace head request with 0 design requests, both before uploading 4 MB).
mkdir -p "$DPW/wide/out" && cp "$DPW/files/out/manifest.json" "$DPW/wide/out/" && head -c 4000000 /dev/urandom > "$DPW/wide/out/noise"
python3 - "$DPX/sikstack/workspace-keys.json" <<'PY2'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
for projects in d.values():
    for entry in projects.values():
        entry["key"] = "wrong-key"
open(p, "w").write(json.dumps(d))
PY2
dp_n18=$(dp_n); dp_ws18=$(ws_requests "$DPL")
dp_o18=$(dp "$DPH" design-publish --folder "$DPW/wide" --revises none); dp_rc18=$?
dp_n18b=$(dp_n); dp_ws18b=$(ws_requests "$DPL")
dp_o18b=$(dp "$DPH" design-publish --folder "$DPW/wide"); dp_rc18b=$?
dp_n18c=$(dp_n); dp_ws18c=$(ws_requests "$DPL")
cp "$DPW/keys.saved" "$DPX/sikstack/workspace-keys.json"; chmod 600 "$DPX/sikstack/workspace-keys.json"
dp_refused_body() { printf '%s' "sikstack refused this checkout's workspace key (HTTP $1 at $DPS): the key was revoked, or its account was removed from the project's org; run \`sikstack link\` to get a new key through the connect page (an account still in the org gets back in), or \`sikstack unlink --from-disk\` to go back to local mode with the disk as it is ($2)"; }
dp_refused() { printf '%s: %s' "$1" "$(dp_refused_body "$2" "$3")"; }
[ "$dp_rc15$dp_rc16$dp_rc17$dp_rc18$dp_rc18b" = 111111 ] \
  && [ "$dp_o18" = "$(dp_refused design-publish 401 'nothing was published')" ] \
  && [ "$dp_n18b" = "$((dp_n18 + 1))" ] && [ "$dp_ws18b" = "$dp_ws18" ] \
  && [ "$dp_o18b" = "$(dp_refused_body 401 'nothing was changed')" ] \
  && [ "$dp_n18c" = "$dp_n18b" ] && [ "$dp_ws18c" = "$((dp_ws18b + 1))" ] \
  && [ "$dp_o15" = "$(dp_refused design-builds 401 'nothing was read')" ] \
  && [ "$dp_o16s" = "$(dp_refused design-builds 403 'nothing was read')" ] \
  && [ "$dp_o16" = "design-builds: sikstack refused (HTTP 403): this key cannot reach a workspace (nothing was read)" ] \
  && [ "$dp_o17" = "design-publish: sikstack refused (HTTP 413): the build is 104,857,601 bytes (100.0 MB) unpacked: the cap is 100 MB (nothing was published)" ] \
  && ok "a wrong key's 401 and the server's scope 403 read as the workspace key refused, naming link and unlink --from-disk; another 403 and a 413 end the verb in one line naming the status and the server's words; a wrong key on a 4 MB publish is refused in 1 small request before the upload (--revises none via design GET with 0 workspace requests; bare design-publish via cloud begin with 0 design requests)" \
  || bad "the server's refusals are wrong -- rc=$dp_rc15$dp_rc16$dp_rc17$dp_rc18$dp_rc18b n=$dp_n18/$dp_n18b/$dp_n18c ws=$dp_ws18/$dp_ws18b/$dp_ws18c [$dp_o15] [$dp_o16] [$dp_o16s] [$dp_o17] [$dp_o18] [$dp_o18b]"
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
dp_n20=$(dp_n); dp_t20=$(dp_all); dp_o20=$(dp "$DPH" design-publish --folder web/design --page /d/ --page /nope/); dp_rc20=$?
[ "$dp_rc19" = 00 ] && printf '%s\n' "$dp_o19" | grep -q '^published=b' && [ "$dp_r19" = '{"pages": ["/d/", "/f/1/", "/f/2/"]}' ] \
  && [ "$dp_r19b" = '{"pages": ["/f/2/", "/f/1/"]}' ] \
  && [ "$dp_r2" = '"absent"' ] && [ "$(sha_stdin < "$DPH/web/design/out/manifest.json")" = "$dp_sum0" ] \
  && [ "$dp_rc20" = 1 ] && [ "$(dp_n)" = "$dp_n20" ] && [ "$(dp_all)" = "$dp_t20" ] && [ "$(printf '%s\n' "$dp_o20" | grep -c '')" = 1 ] \
  && printf '%s\n' "$dp_o20" | grep -q "^design-publish: refused -- --page '/nope/' is no page of the build.*(nothing was published)\$" \
  && ok "design-publish --page takes a page's entry or route (a route selects both pages that share it): the packed manifest's round.pages are the matched entries, unique, in the order given (a route's pages at its place in the manifest's order, a repeat keeping its first place), and out/manifest.json is unchanged; a publish with no --page uploads no round; --page /nope/ is refused in one line naming it, before any request" \
  || bad "the round's publish is wrong -- rc=$dp_rc19/$dp_rc20 round=[$dp_r19] [$dp_r19b] plain=[$dp_r2] sent=$dp_n20/$(dp_n) all=$dp_t20/$(dp_all) [$dp_o19] [$dp_o20]"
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
dp_n23=$(dp_n); dp_t23=$(dp_all); dp_o23=$(dp "$DPH" design-publish --folder web/design --page /options/); dp_rc23=$?
[ "$dp_rc21" = 0 ] && printf '%s\n' "$dp_o21" | grep -q '^published=b' && [ "$dp_r21" = '{"pages": ["/d/", "/options/"]}' ] \
  && [ "$dp_rc22" = 0 ] && printf '%s\n' "$dp_o22" | grep -q '^published=b' && [ "$dp_r22" = '{"pages": ["/options/"]}' ] \
  && [ "$dp_rc23" = 1 ] && [ "$(dp_n)" = "$dp_n23" ] && [ "$(dp_all)" = "$dp_t23" ] \
  && printf '%s\n' "$dp_o23" | grep -q "^design-publish: refused -- --page '/options/' is no page of the build.*(nothing was published)\$" \
  && ok "design-publish --page takes the options page's entry (manifest options.entry): round.pages records it last, after the pages, even when given first; a round may name only the options page; a build with no options page refuses it unsent" \
  || bad "the options round's publish is wrong -- rc=$dp_rc21/$dp_rc22/$dp_rc23 all=$dp_t23/$(dp_all) round=[$dp_r21] [$dp_r22] [$dp_o21] [$dp_o22] [$dp_o23]"
# (g3) the round's states (--state, after its --page): packed as round.states {entry: [keys]} in the order given, a
# repeat dropped, a page with none absent from it (round.pages as before; (g)'s rounds have no states key); a route's
# --state goes to each page it selects. Refused unsent, naming the key and the entry: a --state before any --page, one
# on the options page, a key the page lacks, a key one of a route's pages lacks, and a key whose entry is not a
# {key, label} object (a bare string, a key with no label: the host keeps neither, so it would never show).
dp_build "$DPW/states" design/data/sample/recording.json && python3 - "$DPW/states/out/manifest.json" <<'PY2'
import json, sys
m = json.load(open(sys.argv[1]))
for p in m["pages"]:
    p["states"] = {"/d/": [{"key": "empty", "label": "Empty"}, {"key": "full", "label": "Full"}],
                   "/f/1/": [{"key": "a", "label": "A"}, {"key": "b", "label": "B"}],
                   "/f/2/": [{"key": "a", "label": "A"}]}.get(p["entry"], [])
m["pages"].append({"name": "Odd", "entry": "/odd/", "states": ["bare", {"key": "nolabel"}, {"key": "ok", "label": "OK"}]})
m["options"] = {"name": None, "entry": "/options/", "directions": [{"key": "a", "label": "A", "entry": "/options/?direction=a"}]}
json.dump(m, open(sys.argv[1], "w"))
PY2
dp_o24=$(dp "$DPH" design-publish --folder "$DPW/states" --page /d/ --state full --state empty --state full --page /f/2/); dp_rc24=$?; dp_r24=$(dp_round -1)
dp_o25=$(dp "$DPH" design-publish --folder "$DPW/states" --page '/f/[id]' --state a); dp_rc24=$dp_rc24$?; dp_r25=$(dp_round -1)
dp_n26=$(dp_n); dp_t26=$(dp_all)
dp_o26=$(dp "$DPH" design-publish --folder "$DPW/states" --state full --page /d/); dp_rc26=$?
dp_o27=$(dp "$DPH" design-publish --folder "$DPW/states" --page /d/ --page /options/ --state a); dp_rc26=$dp_rc26$?
dp_o28=$(dp "$DPH" design-publish --folder "$DPW/states" --page /d/ --state nope); dp_rc26=$dp_rc26$?
dp_o29=$(dp "$DPH" design-publish --folder "$DPW/states" --page '/f/[id]' --state b); dp_rc26=$dp_rc26$?
dp_o29b=$(dp "$DPH" design-publish --folder "$DPW/states" --page /odd/ --state bare); dp_rc26=$dp_rc26$?
dp_o29c=$(dp "$DPH" design-publish --folder "$DPW/states" --page /odd/ --state nolabel); dp_rc26=$dp_rc26$?
dp_ref26=$(printf '%s\n' "$dp_o26" "$dp_o27" "$dp_o28" "$dp_o29" "$dp_o29b" "$dp_o29c" | grep -c '^design-publish: refused -- --state .*(nothing was published)$')
dp_odd="(--page '/odd/'): its states are ok in the build's manifest.json (a state is a {key, label} object) (nothing was published)"
[ "$dp_rc24" = 00 ] && printf '%s\n' "$dp_o24" | grep -q '^published=b' \
  && [ "$dp_r24" = '{"pages": ["/d/", "/f/2/"], "states": {"/d/": ["full", "empty"]}}' ] \
  && [ "$dp_r25" = '{"pages": ["/f/1/", "/f/2/"], "states": {"/f/1/": ["a"], "/f/2/": ["a"]}}' ] \
  && [ "$dp_rc26" = 111111 ] && [ "$(dp_n)" = "$dp_n26" ] && [ "$(dp_all)" = "$dp_t26" ] && [ "$dp_ref26" = 6 ] \
  && [ "$dp_o29b" = "design-publish: refused -- --state 'bare' is no state of the page '/odd/' $dp_odd" ] \
  && [ "$dp_o29c" = "design-publish: refused -- --state 'nolabel' is no state of the page '/odd/' $dp_odd" ] \
  && printf '%s\n' "$dp_o26" | grep -q "^design-publish: refused -- --state 'full' comes before any --page" \
  && printf '%s\n' "$dp_o27" | grep -q "^design-publish: refused -- --state 'a' follows --page '/options/', the options page '/options/'" \
  && printf '%s\n' "$dp_o28" | grep -q "^design-publish: refused -- --state 'nope' is no state of the page '/d/' (--page '/d/'): its states are empty, full " \
  && printf '%s\n' "$dp_o29" | grep -q "^design-publish: refused -- --state 'b' is no state of the page '/f/2/' (--page '/f/\[id\]'): its states are a " \
  && ok "design-publish --state names a state of the --page before it: round.states packs each page's keys in the order given, a repeat dropped, a page with none left out, round.pages as before; a route's --state goes to each page it selects; a --state before any --page, on the options page, a key the page lacks, a key one of a route's pages lacks, and a bare-string state or a {key} with no label (the shapes the host drops) are each refused in one line naming the key and the entry, before any request" \
  || bad "the round's states are wrong -- rc=$dp_rc24/$dp_rc26 round=[$dp_r24] [$dp_r25] sent=$dp_n26/$(dp_n) all=$dp_t26/$(dp_all) refused=$dp_ref26 [$dp_o24] [$dp_o26] [$dp_o27] [$dp_o28] [$dp_o29] [$dp_o29b] [$dp_o29c]"
# (h) the stale-commit check, in a repo of its own: a build from another commit than HEAD is refused (both commits
# named, no request); one from a dirty tree publishes with one stale: line; one with no source is not checked.
DPR="$DPW/stalerepo"; mkdir -p "$DPR" && git -C "$DPR" init -q && git -C "$DPR" commit -q --allow-empty -m one \
  && git -C "$DPR" commit -q --allow-empty -m two
dp_old=$(git -C "$DPR" rev-parse HEAD~1); dp_head=$(git -C "$DPR" rev-parse HEAD)
dp_build "$DPR/old" design/data/sample/recording.json "" "$dp_old"
dp_build "$DPR/dirty" design/data/sample/recording.json "" "$dp_head" dirty
dp_build "$DPR/nosource" design/data/sample/recording.json "" none
dp_n21=$(dp_n); dp_t21=$(dp_all); dp_o21=$(dp "$DPH" design-publish --folder "$DPR/old"); dp_rc21=$?; dp_n21b=$(dp_n); dp_t21b=$(dp_all)
dp_o22=$(dp "$DPH" design-publish --folder "$DPR/dirty"); dp_rc22=$?
dp_o23=$(dp "$DPH" design-publish --folder "$DPR/nosource"); dp_rc23=$?
[ "$dp_rc21" = 1 ] && [ "$dp_n21b" = "$dp_n21" ] && [ "$dp_t21b" = "$dp_t21" ] && [ "$(printf '%s\n' "$dp_o21" | grep -c '')" = 1 ] \
  && printf '%s\n' "$dp_o21" | grep -q "^design-publish: refused -- the build was made from commit ${dp_old:0:7}, but its repo is at ${dp_head:0:7}: build the design folder again after the commit, then publish (nothing was published)\$" \
  && [ "$dp_rc22" = 0 ] && [ "$(printf '%s\n' "$dp_o22" | grep -c '')" = 2 ] && printf '%s\n' "$dp_o22" | sed -n 1p | grep -q '^published=b' \
  && printf '%s\n' "$dp_o22" | sed -n 2p | grep -q "^stale: the build was made from uncommitted changes on ${dp_head:0:7}" \
  && [ "$dp_rc23" = 0 ] && [ "$(printf '%s\n' "$dp_o23" | grep -c '')" = 1 ] && printf '%s\n' "$dp_o23" | grep -q '^published=b.* commit=none ' \
  && ok "the stale-commit check: a build made from a commit that is not its repo's HEAD is refused in one line naming both, before any request; a dirty tree's build publishes with one stale: line; a manifest with no source publishes with no line" \
  || bad "the stale-commit check is wrong -- rc=$dp_rc21/$dp_rc22/$dp_rc23 sent=$dp_n21/$dp_n21b all=$dp_t21/$dp_t21b [$dp_o21] [$dp_o22] [$dp_o23]"
