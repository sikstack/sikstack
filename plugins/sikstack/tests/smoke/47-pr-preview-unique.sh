# tests/smoke/47-pr-preview-unique.sh: each branch's screenshot copies are its own, by name: branches and repos whose
# names and asset names spell one another's keep apart, locally and in the Library; --no-assets empties a set. Tests
# 86 87. One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 86: each branch's screenshot copies are its own, with no Library key -- a multi-repo host with api (feat/login + page-after, feat/login-page + after) and web, web-admin (feat/x + admin-shot, feat/x + shot): four distinct copies, each its capture; with the capture folder gone each printed line keeps its own image; one branch's --asset replacement leaves the other's copy and entry, its line runs; --no-assets empties a set and its line keeps none; a gone copy's refusal names --no-assets; an entry naming an older copy name re-previews onto the new one =="
newtmp UQW; UQW=$(cd "$UQW" && pwd -P); UQH="$UQW/h"; mkdir -p "$UQW/xdg" "$UQW/cap"
python3 -c 'import base64,sys; open(sys.argv[1],"wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))' "$UQW/cap/base.png"
for t in login page web admin other; do { cat "$UQW/cap/base.png"; printf '%s' "$t"; } > "$UQW/cap/$t.png"; done
uq() { ( cd "$UQH" && XDG_CONFIG_HOME="$UQW/xdg" python3 "$ENG" "$@" 2>&1 ); }
uqbody() { printf '## Summary\n\nPart %s.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne part.\n\n## Why\n\nAsked.\n\n## Related issue\n\nNone.\n' "$1" > "$2"; }
# uqshot <phase.json> <repo> <branch> <name>: the copy the entry records for that screenshot ("" when none)
uqshot() { python3 -c 'import json,sys; e=next(e for e in json.load(open(sys.argv[1]))["previews"] if e["repo"]==sys.argv[2] and e["branch"]==sys.argv[3]); print(next((s["path"] for s in e["shots"] if s["name"]==sys.argv[4]), ""))' "$@"; }
uqentry() { python3 -c 'import json,sys; print(json.dumps(next(e for e in json.load(open(sys.argv[1]))["previews"] if e["repo"]==sys.argv[2] and e["branch"]==sys.argv[3]), sort_keys=True))' "$@"; }
uqline() { printf '%s\n' "$1" | sed -n 's/^pr preview: saved locally -- .*(pick this workspace.s org), then \(.*\)$/\1/p'; }
UQP="$UQH/.sikstack/works/phases/active/P1"; UQT="$UQP/topics"; UQJ="$UQP/phase.json"
u_bad=""
for r in api web web-admin; do mkdir -p "$UQH/$r" && git -C "$UQH/$r" init -q && echo "$r" > "$UQH/$r/f.txt" && git -C "$UQH/$r" add -A && git -C "$UQH/$r" commit -qm "chore: base" || u_bad="$u_bad [$r]"; done
{ git -C "$UQH" init -q && git -C "$UQH" commit -q --allow-empty -m "chore: start" && mkhost "$UQH" && uq repo add api && uq repo add web && uq repo add web-admin && uq init \
  && uq phase new --phase P1 --name "Alike names" --objective toy && uq gate P1 require && uq slice finish P1.DECOMP --outcome cut \
  && uq pr branch P1 --repo api --name feat/login && echo l >> "$UQH/api/f.txt" && git -C "$UQH/api" commit -qam "feat: l" && git -C "$UQH/api" switch -q main \
  && uq pr branch P1 --repo api --name feat/login-page && echo p > "$UQH/api/p.txt" && git -C "$UQH/api" add p.txt && git -C "$UQH/api" commit -qm "feat: p" \
  && uq pr branch P1 --repo web --name feat/x && echo x >> "$UQH/web/f.txt" && git -C "$UQH/web" commit -qam "feat: x" \
  && uq pr branch P1 --repo web-admin --name feat/x && echo x >> "$UQH/web-admin/f.txt" && git -C "$UQH/web-admin" commit -qam "feat: x" && mkdir -p "$UQT" \
  && uqbody login "$UQT/pr-body-api--feat-login.md" && uqbody page "$UQT/pr-body-api--feat-login-page.md" && uqbody web "$UQT/pr-body-web.md" \
  && uqbody admin "$UQT/pr-body-web-admin.md"; } > "$UQW/setup.txt" 2>&1 || u_bad="$u_bad [setup: $(tail -3 "$UQW/setup.txt")]"
# The four previews; under the old name (<local file stem>-<asset>) api's two and web's and web-admin's each shared one file
o1=$(uq pr preview P1 --repo api --branch feat/login-page --title "Page" --asset after="$UQW/cap/page.png")
o2=$(uq pr preview P1 --repo api --branch feat/login --title "Login" --asset page-after="$UQW/cap/login.png")
o3=$(uq pr preview P1 --repo web-admin --branch feat/x --title "Admin" --asset shot="$UQW/cap/admin.png")
o4=$(uq pr preview P1 --repo web --branch feat/x --title "Web" --asset admin-shot="$UQW/cap/web.png")
# uqown <cell>: each branch's recorded copy is its own capture, byte for byte, and the four are four files
uqown() { local a b c d; a=$(uqshot "$UQJ" api feat/login-page after); b=$(uqshot "$UQJ" api feat/login page-after)
  c=$(uqshot "$UQJ" web-admin feat/x shot); d=$(uqshot "$UQJ" web feat/x admin-shot)
  [ "$(printf '%s\n' "$a" "$b" "$c" "$d" | grep -c .)" = 4 ] && [ "$(printf '%s\n' "$a" "$b" "$c" "$d" | sort -u | wc -l | tr -d ' ')" = 4 ] \
    && cmp -s "$UQC/page.png" "$UQP/$a" && cmp -s "$UQC/login.png" "$UQP/$b" && cmp -s "$UQC/admin.png" "$UQP/$c" && cmp -s "$UQC/web.png" "$UQP/$d" \
    || u_bad="$u_bad [$1: $a $b $c $d / $(ls "$UQT")]"; }
UQC="$UQW/cap"; uqown "the first previews"
mv "$UQW/cap" "$UQW/cap.gone"; UQC="$UQW/cap.gone"
for f in api--feat-login api--feat-login-page web web-admin; do printf 'More.\n' >> "$UQT/pr-body-$f.md"; done
for o in "$o1" "$o2" "$o3" "$o4"; do l=$(uqline "$o"); uq ${l#sikstack } > "$UQW/l.txt" || u_bad="$u_bad [${l}: $(cat "$UQW/l.txt")]"; done
uqown "each printed line"
grep -qx 'src: after' "$(pv_md "$UQJ" api feat/login-page)" && grep -qx 'src: page-after' "$(pv_md "$UQJ" api feat/login)" \
  && grep -qx 'src: shot' "$(pv_md "$UQJ" web-admin feat/x)" && grep -qx 'src: admin-shot' "$(pv_md "$UQJ" web feat/x)" || u_bad="$u_bad [the local files]"
[ -z "$u_bad" ] && ok "api's feat/login (page-after) and feat/login-page (after), web's (admin-shot) and web-admin's (shot) feat/x: four distinct copies, each its capture byte for byte; with the capture folder gone each printed line keeps its own image" \
  || bad "alike names share a screenshot copy --$u_bad"
# One branch's replacement leaves the other's copy and entry; the other's line runs
r_bad=""; P0=$(uqentry "$UQJ" api feat/login-page); A0=$(uqentry "$UQJ" web-admin feat/x)
uq pr preview P1 --repo api --branch feat/login --asset other="$UQC/other.png" > "$UQW/r1.txt" || r_bad="$r_bad [api: $(cat "$UQW/r1.txt")]"
uq pr preview P1 --repo web --branch feat/x --asset other="$UQC/other.png" > "$UQW/r2.txt" || r_bad="$r_bad [web: $(cat "$UQW/r2.txt")]"
[ "$(uqentry "$UQJ" api feat/login-page)" = "$P0" ] && [ "$(uqentry "$UQJ" web-admin feat/x)" = "$A0" ] \
  && cmp -s "$UQC/page.png" "$UQP/$(uqshot "$UQJ" api feat/login-page after)" && cmp -s "$UQC/admin.png" "$UQP/$(uqshot "$UQJ" web-admin feat/x shot)" \
  || r_bad="$r_bad [a sibling touched: $(ls "$UQT")]"
printf 'Again.\n' >> "$UQT/pr-body-api--feat-login-page.md"; printf 'Again.\n' >> "$UQT/pr-body-web-admin.md"
l1=$(uqline "$o1"); l3=$(uqline "$o3"); uq ${l1#sikstack } > "$UQW/r3.txt" && uq ${l3#sikstack } >> "$UQW/r3.txt" || r_bad="$r_bad [their lines: $(cat "$UQW/r3.txt")]"
cmp -s "$UQC/page.png" "$UQP/$(uqshot "$UQJ" api feat/login-page after)" && cmp -s "$UQC/admin.png" "$UQP/$(uqshot "$UQJ" web-admin feat/x shot)" || r_bad="$r_bad [after their lines]"
uq check --no-rebuild > "$UQW/check.txt" 2>&1 || r_bad="$r_bad [check: $(tail -3 "$UQW/check.txt")]"
[ -z "$r_bad" ] && ok "api feat/login's and web's --asset replacements leave api feat/login-page's and web-admin's entries and copies as they were; each one's printed line then runs (rc 0) and keeps its own image; check passes" \
  || bad "a replacement reaches a sibling --$r_bad"
# --no-assets empties the set; the line keeps none; with --asset it is refused; a gone copy's refusal names it
n_bad=""; old=$(uqshot "$UQJ" api feat/login-page after); printf 'None.\n' >> "$UQT/pr-body-api--feat-login-page.md"
uq pr preview P1 --repo api --branch feat/login-page --no-assets > "$UQW/n1.txt" || n_bad="$n_bad [--no-assets: $(cat "$UQW/n1.txt")]"
grep -qx 'None for this branch.' "$(pv_md "$UQJ" api feat/login-page)" && [ ! -e "$UQP/$old" ] \
  && [ "$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["shots"])' "$(uqentry "$UQJ" api feat/login-page)")" = '[]' ] || n_bad="$n_bad [emptied: $(ls "$UQT")]"
printf 'Still none.\n' >> "$UQT/pr-body-api--feat-login-page.md"; uq ${l1#sikstack } > "$UQW/n2.txt"
grep -qx 'None for this branch.' "$(pv_md "$UQJ" api feat/login-page)" || n_bad="$n_bad [its line: $(cat "$UQW/n2.txt")]"
E0=$(uqentry "$UQJ" api feat/login); uq pr preview P1 --repo api --branch feat/login --asset x="$UQC/base.png" --no-assets > "$UQW/n3.txt" 2>&1
[ $? != 0 ] && [ "$(uqentry "$UQJ" api feat/login)" = "$E0" ] || n_bad="$n_bad [--asset with --no-assets: $(cat "$UQW/n3.txt")]"
rm "$UQP/$(uqshot "$UQJ" api feat/login other)"; printf 'Gone.\n' >> "$UQT/pr-body-api--feat-login.md"; l2=$(uqline "$o2")
g1=$(uq ${l2#sikstack }); g1rc=$?; [ "$g1rc" = 1 ] && printf '%s\n' "$g1" | grep -q 'is gone: .*--asset NAME=PATH, or --no-assets for none -- nothing was written$' \
  && [ "$(uqentry "$UQJ" api feat/login)" = "$E0" ] || n_bad="$n_bad [gone: rc $g1rc $g1]"
uq pr preview P1 --repo api --branch feat/login --no-assets > "$UQW/n4.txt" || n_bad="$n_bad [out of a gone copy: $(cat "$UQW/n4.txt")]"
uq pr preview P1 --help | grep -q -- '--no-assets' || n_bad="$n_bad [help]"
[ -z "$n_bad" ] && ok "--no-assets re-previews a branch with a recorded screenshot to none (None for this branch., its copy removed, shots []) and its printed line then keeps none; with --asset it is refused, nothing written; a gone copy's refusal names --asset or --no-assets, and --no-assets gets out of it; --help names it" \
  || bad "--no-assets --$n_bad"
# An entry naming a copy by the older name (<local file stem>-<asset>) re-previews from it onto the new name
o_bad=""; cur=$(uqshot "$UQJ" web-admin feat/x shot); mv "$UQP/$cur" "$UQT/pr-preview-web-admin-shot.png"
python3 - "$UQJ" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for e in d["previews"]:
    if e["repo"] == "web-admin":
        e["shots"] = [{"name": "shot", "path": "topics/pr-preview-web-admin-shot.png"}]
json.dump(d, open(sys.argv[1], "w"), indent=2)
PY
printf 'Older.\n' >> "$UQT/pr-body-web-admin.md"; uq ${l3#sikstack } > "$UQW/o1.txt" || o_bad="$o_bad [rc: $(cat "$UQW/o1.txt")]"
[ "$(uqshot "$UQJ" web-admin feat/x shot)" = "$cur" ] && cmp -s "$UQC/admin.png" "$UQP/$cur" && [ ! -e "$UQT/pr-preview-web-admin-shot.png" ] \
  && grep -qx 'src: shot' "$(pv_md "$UQJ" web-admin feat/x)" || o_bad="$o_bad [moved: $(uqentry "$UQJ" web-admin feat/x) / $(ls "$UQT")]"
uq check --no-rebuild > "$UQW/check2.txt" 2>&1 || o_bad="$o_bad [check: $(tail -3 "$UQW/check2.txt")]"
[ -z "$o_bad" ] && ok "an entry whose shots name a copy by the older name re-previews by its line from that copy: the image kept, recorded under the new name, the older file removed; check passes" \
  || bad "an older copy name --$o_bad"

# ---------------------------------------------------------------------------
echo "== Test 87: each branch's screenshots are its own in the Library, against the fake sikstack -- the same multi-repo host linked: with no key each branch previewed with a screenshot whose name spells a sibling's old copy name; signed in, with the capture folder gone, each printed line run verbatim gives that branch's Library version its own image (the asset's sha256); one branch's --asset replacement leaves the sibling's document, and the sibling's line gives its next version its own image =="
newtmp ULW; ULW=$(cd "$ULW" && pwd -P); ULX="$ULW/xdg"; ULH="$ULW/h"; mkdir -p "$ULW/cap"
python3 -c 'import base64,sys; open(sys.argv[1],"wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))' "$ULW/cap/base.png"
for t in login page web admin other; do { cat "$ULW/cap/base.png"; printf '%s' "$t"; } > "$ULW/cap/$t.png"; done
ulbody() { printf '## Summary\n\nPart %s.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne part.\n\n## Why\n\nAsked.\n\n## Related issue\n\nNone.\n' "$1" > "$2"; }
ulentry() { python3 -c 'import json,sys; e=next(e for e in json.load(open(sys.argv[1]))["previews"] if e["repo"]==sys.argv[2] and e["branch"]==sys.argv[3]); print(e[sys.argv[4]])' "$@"; }
ulline() { printf '%s\n' "$1" | sed -n 's/^pr preview: saved locally -- .*(pick this workspace.s org), then \(.*\)$/\1/p'; }
ULK="sl-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$ULK" > "$ULW/key"; chmod 600 "$ULW/key"
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$ULW/fake" --port-file "$ULW/port" --key-file "$ULW/key" --project proj-1 --org org-1 --lifetime 900 > "$ULW/fake.txt" 2>&1 &
UL_PID=$!
for _ in $(seq 1 100); do [ -s "$ULW/port" ] && break; sleep 0.1; done
ULS="http://127.0.0.1:$(cat "$ULW/port" 2>/dev/null)"
ul() { ( cd "$ULH" && XDG_CONFIG_HOME="$ULX" CLAUDE_PLUGIN_DATA="$ULW/data" SIKSTACK_SERVER="$ULS" python3 "$ENG" "$@" ) 2>&1; }
fake_ctl "$ULS" '{"library_keys": {"vk_org1key0001": "org-1"}, "library_projects": {"org-1": [{"id": "proj-1", "name": "toy-project"}]}}'
ULT="$ULH/.sikstack/works/phases/active/P1/topics"; ULJ="$ULH/.sikstack/works/phases/active/P1/phase.json"
v_bad=""
for r in api web web-admin; do mkdir -p "$ULH/$r" && git -C "$ULH/$r" init -q && echo "$r" > "$ULH/$r/f.txt" && git -C "$ULH/$r" add -A && git -C "$ULH/$r" commit -qm "chore: base" || v_bad="$v_bad [$r]"; done
{ git -C "$ULH" init -q && git -C "$ULH" commit -q --allow-empty -m "chore: start" && mkhost "$ULH" && ul repo add api && ul repo add web && ul repo add web-admin && ul init \
  && ul phase new --phase P1 --name "Alike names in the Library" --objective toy && ul gate P1 require && ul slice finish P1.DECOMP --outcome cut \
  && ul pr branch P1 --repo api --name feat/login && echo l >> "$ULH/api/f.txt" && git -C "$ULH/api" commit -qam "feat: l" && git -C "$ULH/api" switch -q main \
  && ul pr branch P1 --repo api --name feat/login-page && echo p > "$ULH/api/p.txt" && git -C "$ULH/api" add p.txt && git -C "$ULH/api" commit -qm "feat: p" \
  && ul pr branch P1 --repo web --name feat/x && echo x >> "$ULH/web/f.txt" && git -C "$ULH/web" commit -qam "feat: x" \
  && ul pr branch P1 --repo web-admin --name feat/x && echo x >> "$ULH/web-admin/f.txt" && git -C "$ULH/web-admin" commit -qam "feat: x" \
  && git -C "$ULH/.sikstack" add -A && git -C "$ULH/.sikstack" commit -qm plan; } > "$ULW/setup.txt" 2>&1 || v_bad="$v_bad [setup: $(tail -3 "$ULW/setup.txt")]"
( ul link --no-browser --wait 30 > "$ULW/link.txt"; echo "rc=$?" >> "$ULW/link.txt" ) &
ul_bg=$!
for _ in $(seq 1 150); do grep -q '^code: \|^rc=' "$ULW/link.txt" 2>/dev/null && break; sleep 0.1; done
ul_code=$(code_of "$ULW/link.txt"); [ -n "$ul_code" ] && curl -s -X POST "$ULS/_fake/sign-in" -d "{\"code\":\"$ul_code\",\"state\":\"approved\"}" >/dev/null
wait "$ul_bg"; grep -qx 'rc=0' "$ULW/link.txt" || v_bad="$v_bad [link: $(cat "$ULW/link.txt")]"
mkdir -p "$ULT"; ulbody login "$ULT/pr-body-api--feat-login.md"; ulbody page "$ULT/pr-body-api--feat-login-page.md"; ulbody web "$ULT/pr-body-web.md"; ulbody admin "$ULT/pr-body-web-admin.md"
# uldoc <repo> <branch> <name>: [version count, the last version's sha256 of that asset] of the branch's Library document
uldoc() { fake_get "$ULS" /_fake/documents | python3 -c 'import json,sys; d={x["rel_path"]: x for x in json.load(sys.stdin)["documents"]}; v=d.get(sys.argv[1], {"versions": []})["versions"]; print(json.dumps([len(v), (v[-1].get("asset_sha256") or {}).get(sys.argv[2]) if v else None]))' "$(ulentry "$ULJ" "$1" "$2" rel_path)" "$3"; }
o1=$(ul pr preview P1 --repo api --branch feat/login-page --title "Page" --asset after="$ULW/cap/page.png")
o2=$(ul pr preview P1 --repo api --branch feat/login --title "Login" --asset page-after="$ULW/cap/login.png")
o3=$(ul pr preview P1 --repo web-admin --branch feat/x --title "Admin" --asset shot="$ULW/cap/admin.png")
o4=$(ul pr preview P1 --repo web --branch feat/x --title "Web" --asset admin-shot="$ULW/cap/web.png")
mv "$ULW/cap" "$ULW/cap.gone"; ULC="$ULW/cap.gone"
python3 - "$ULX/sikstack/library-keys.json" "$ULS" <<'PY'
import json, os, sys
os.makedirs(os.path.dirname(sys.argv[1]), mode=0o700, exist_ok=True)
org = {"key": "vk_org1key0001", "org_id": "org-1", "org_name": "org-1", "email": "me@example.invalid", "saved_at": "2026-12-10T00:00:00Z"}
fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600); os.write(fd, json.dumps({sys.argv[2]: {**org, "orgs": {"org-1": org}}}).encode()); os.close(fd)
PY
for o in "$o1" "$o2" "$o3" "$o4"; do l=$(ulline "$o"); [ -n "$l" ] && ul ${l#sikstack } > "$ULW/l.txt" || v_bad="$v_bad [${l:-no line}: $(cat "$ULW/l.txt")]"; done
[ "$(uldoc api feat/login-page after)" = "[1, \"$(sha "$ULC/page.png")\"]" ] && [ "$(uldoc api feat/login page-after)" = "[1, \"$(sha "$ULC/login.png")\"]" ] \
  && [ "$(uldoc web-admin feat/x shot)" = "[1, \"$(sha "$ULC/admin.png")\"]" ] && [ "$(uldoc web feat/x admin-shot)" = "[1, \"$(sha "$ULC/web.png")\"]" ] \
  || v_bad="$v_bad [v1: $(uldoc api feat/login-page after) $(uldoc api feat/login page-after) $(uldoc web-admin feat/x shot) $(uldoc web feat/x admin-shot) / $(ls "$ULT")]"
ul pr preview P1 --repo api --branch feat/login --asset other="$ULC/other.png" > "$ULW/r1.txt"; ul pr preview P1 --repo web --branch feat/x --asset other="$ULC/other.png" >> "$ULW/r1.txt"
[ "$(uldoc api feat/login-page after)" = "[1, \"$(sha "$ULC/page.png")\"]" ] && [ "$(uldoc web-admin feat/x shot)" = "[1, \"$(sha "$ULC/admin.png")\"]" ] \
  || v_bad="$v_bad [a sibling's document moved: $(cat "$ULW/r1.txt")]"
printf 'More.\n' >> "$ULT/pr-body-api--feat-login-page.md"; printf 'More.\n' >> "$ULT/pr-body-web-admin.md"
l1=$(ulline "$o1"); l3=$(ulline "$o3"); ul ${l1#sikstack } > "$ULW/r2.txt" && ul ${l3#sikstack } >> "$ULW/r2.txt" || v_bad="$v_bad [their lines: $(cat "$ULW/r2.txt")]"
[ "$(uldoc api feat/login-page after)" = "[2, \"$(sha "$ULC/page.png")\"]" ] && [ "$(uldoc web-admin feat/x shot)" = "[2, \"$(sha "$ULC/admin.png")\"]" ] \
  || v_bad="$v_bad [v2: $(uldoc api feat/login-page after) $(uldoc web-admin feat/x shot)]"
ul check --no-rebuild > "$ULW/check.txt" 2>&1 || v_bad="$v_bad [check: $(tail -3 "$ULW/check.txt")]"
[ -z "$v_bad" ] && ok "linked, the four alike-named branches each previewed with a screenshot and no key; signed in with the capture folder gone, each printed line gives its own Library v1 its own image (the asset's sha256); api feat/login's and web's --asset replacements leave api feat/login-page's and web-admin's documents at v1, and their lines then give each a v2 with its own image; check passes" \
  || bad "alike names in the Library --$v_bad"
kill "$UL_PID" 2>/dev/null; wait "$UL_PID" 2>/dev/null
