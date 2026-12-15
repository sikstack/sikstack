# tests/smoke/46-pr-preview-kept.sh: a re-preview keeps every value its branch's preview recorded (its title, its
# screenshots, the branch itself) unless a flag replaces it, by each printed preview line run verbatim. Tests 84 85.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 84: a printed preview line run verbatim keeps what the preview showed, with no Library key -- two branches in one repo, each previewed alone with a screenshot: each run's sign-in line names its own branch; with the capture folder gone, that line, the guard's hold line and the reread's changed line each re-preview their branch alone with its title and screenshot kept (the png in topics, the reread matching) and the sibling untouched; --asset replaces the set and leaves no unnamed png; a topics copy (or a link to it) passed back as --asset is no crash; a recorded screenshot that is gone refuses the run; on a multi-repo host the same branch name in two repos keeps each its own =="
newtmp SHW; SHW=$(cd "$SHW" && pwd -P); SHH="$SHW/h"; mkdir -p "$SHW/xdg" "$SHW/cap"
python3 -c 'import base64,sys; open(sys.argv[1],"wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))' "$SHW/cap/shot.png"
{ cat "$SHW/cap/shot.png"; printf b; } > "$SHW/cap/shot-b.png"; { cat "$SHW/cap/shot.png"; printf o; } > "$SHW/cap/other.png"
git init -q --bare "$SHW/origin.git"
shk() { ( cd "$SHH" && XDG_CONFIG_HOME="$SHW/xdg" python3 "$ENG" "$@" 2>&1 ); }
shg() { python3 -c 'import json,sys; print(json.dumps({"hook_event_name":"PreToolUse","tool_name":"Bash","cwd":sys.argv[1],"tool_input":{"command":sys.argv[2]}}))' "$SHH" "$1" \
  | python3 "$PLUGIN/hooks/guard.py" | python3 -c 'import json,sys; t=sys.stdin.read(); o=json.loads(t)["hookSpecificOutput"] if t.strip() else None; print(o["permissionDecision"] + " " + o["permissionDecisionReason"] if o else "pass")'; }
shbody() { printf '## Summary\n\nPart %s.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne part.\n\n## Why\n\nAsked.\n\n## Related issue\n\nNone.\n' "$1" > "$2"; }
# shp <phase.json> <repo or ""> <branch> <field>...: those fields of the branch's previews entry, as JSON
shp() { python3 -c 'import json,sys; e=next(e for e in json.load(open(sys.argv[1]))["previews"] if (e["repo"] or "") == sys.argv[2] and e["branch"] == sys.argv[3]); print(json.dumps([e.get(k) for k in sys.argv[4:]], sort_keys=True))' "$@"; }
# signin_lines <output>: the commands a no-key run says to run once signed in, one per line
signin_lines() { printf '%s\n' "$1" | sed -n 's/^pr preview: saved locally -- .*(pick this workspace.s org), then \(.*\)$/\1/p' | awk '{ gsub(/, then /, "\n"); print }'; }
SHT="$SHH/.sikstack/works/phases/active/P1/topics"; SHJ="$SHH/.sikstack/works/phases/active/P1/phase.json"
SA=$(shot_copy "" feat/a "$SHW/cap/shot.png"); SB=$(shot_copy "" feat/b "$SHW/cap/shot-b.png"); SO=$(shot_copy "" feat/a "$SHW/cap/other.png")
s_bad=""
{ mkhost "$SHH" && echo a > "$SHH/a.txt" && git -C "$SHH" add -A && git -C "$SHH" commit -qm "chore: base" && git -C "$SHH" remote add origin "$SHW/origin.git" \
  && git -C "$SHH" push -q origin main && shk phase new --phase P1 --name "Shots kept" --objective toy && shk gate P1 require && shk slice finish P1.DECOMP --outcome cut \
  && shk pr branch P1 --name feat/a && echo a >> "$SHH/a.txt" && git -C "$SHH" commit -qam "feat: a" && git -C "$SHH" switch -q main \
  && shk pr branch P1 --name feat/b && echo b > "$SHH/b.txt" && git -C "$SHH" add b.txt && git -C "$SHH" commit -qm "feat: b" && mkdir -p "$SHT" \
  && shbody a "$SHT/pr-body--feat-a.md" && shbody b "$SHT/pr-body--feat-b.md"; } > "$SHW/setup.txt" 2>&1 || s_bad="$s_bad [setup: $(tail -3 "$SHW/setup.txt")]"
a1=$(shk pr preview P1 --branch feat/a --title "Part a" --asset shot="$SHW/cap/shot.png")
b1=$(shk pr preview P1 --branch feat/b --title "Part b" --asset shot="$SHW/cap/shot-b.png")
[ "$(signin_lines "$a1")" = "sikstack pr preview P1 --branch feat/a" ] && [ "$(signin_lines "$b1")" = "sikstack pr preview P1 --branch feat/b" ] \
  || s_bad="$s_bad [the sign-in lines: $a1 / $b1]"
B0=$(shp "$SHJ" "" feat/b at body_sha256 head path rel_path title shots); BMD=$(sha "$(pv_md "$SHJ" "" feat/b)"); BPNG=$(sha "$SHT/$SB")
# kept <cell>: feat/a's preview still shows its screenshot (named in the file, the png its bytes, the entry its list) and feat/b is as it was
kept() { grep -qx 'src: shot' "$(pv_md "$SHJ" "" feat/a)" && cmp -s "$SHW/cap.gone/shot.png" "$SHT/$SA" \
    && [ "$(shp "$SHJ" "" feat/a title shots)" = "[\"Part a\", [{\"name\": \"shot\", \"path\": \"topics/$SA\"}]]" ] \
    && [ "$(shp "$SHJ" "" feat/b at body_sha256 head path rel_path title shots)" = "$B0" ] && [ "$(sha "$(pv_md "$SHJ" "" feat/b)")" = "$BMD" ] \
    && [ "$(sha "$SHT/$SB")" = "$BPNG" ] || s_bad="$s_bad [$1: $(shp "$SHJ" "" feat/a title shots) / $(ls "$SHT")]"; }
# the capture folder is gone: only the engine's own copies remain. The sign-in line, run verbatim
mv "$SHW/cap" "$SHW/cap.gone"; printf 'One more line.\n' >> "$SHT/pr-body--feat-a.md"
l1=$(signin_lines "$a1"); shk ${l1#sikstack } > "$SHW/r1.txt"; kept "the sign-in line"
# the guard's hold line before the word, run verbatim
{ mkrec "$SHH" P1 && shk slice start P1.REVIEW && : > "$SHH/.sikstack/works/phases/active/P1/slices/P1.REVIEW/result.md" && shk gate P1 open --walkthrough w; } > "$SHW/gate.txt" 2>&1 \
  || s_bad="$s_bad [gate: $(tail -3 "$SHW/gate.txt")]"
g1=$(shg 'git push -u origin feat/a'); l2=$(printf '%s\n' "$g1" | sed -n 's/^deny .*Preview it (\(sikstack pr preview [^)]*\)).*/\1/p')
[ "$l2" = "$l1" ] || s_bad="$s_bad [the guard's line: $g1]"
WORKFLOW_CMD=wfx shg 'git push -u origin feat/a' | grep -q 'Preview it (wfx pr preview P1 --branch feat/a)' || s_bad="$s_bad [the guard's line ignores WORKFLOW_CMD]"
printf 'Two more lines.\n' >> "$SHT/pr-body--feat-a.md"; shk ${l2#sikstack } > "$SHW/r2.txt"; kept "the guard's line"
# the reread's changed line after the word, run verbatim: it names feat/a alone, and then the reread matches both
shk gate P1 clear --words accept > /dev/null || s_bad="$s_bad [clear]"
printf 'Three more lines.\n' >> "$SHT/pr-body--feat-a.md"; c1=$(shk close P1)
l3=$(printf '%s\n' "$c1" | grep -o 'preview it again (sikstack pr preview [^)]*)' | sed 's/^preview it again (\(.*\))$/\1/')
[ "$l3" = "$l1" ] || s_bad="$s_bad [the reread's line: $c1]"
shk ${l3#sikstack } > "$SHW/r3.txt"; kept "the reread's line"
[ "$(shk close P1 | grep '^stop=reread do=' | grep -o 'matches its preview' | wc -l | tr -d ' ')" = 2 ] || s_bad="$s_bad [the reread after it: $(shk close P1)]"
[ -z "$s_bad" ] && ok "two branches each previewed alone with a screenshot and no key: each sign-in line names its own branch; with the capture folder gone, the sign-in line, the guard's hold line and the reread's changed line (the same command) each re-preview feat/a alone (the guard's names WORKFLOW_CMD as the engine's lines do), its title and screenshot kept (named in the file, the png byte for byte, the entry's shots), feat/b's entry (at included), file and png untouched; the reread then matches both" \
  || bad "a printed preview line keeps the screenshots --$s_bad"
# --asset replaces the set; a topics copy (or a link to it) passed back is no crash; a recorded screenshot gone refuses
r_bad=""; A0=$(shp "$SHJ" "" feat/a at body_sha256 shots)
shk pr preview P1 --branch feat/a --asset other="$SHW/cap.gone/other.png" > "$SHW/r4.txt"
grep -qx 'src: other' "$(pv_md "$SHJ" "" feat/a)" && ! grep -qx 'src: shot' "$(pv_md "$SHJ" "" feat/a)" \
  && cmp -s "$SHW/cap.gone/other.png" "$SHT/$SO" && [ -z "$(ls "$SHT" | grep "^${SA%.*.png}\." | grep -v -e '\.md$' -e "^$SO$")" ] \
  && [ "$(shp "$SHJ" "" feat/a shots)" = "[[{\"name\": \"other\", \"path\": \"topics/$SO\"}]]" ] || r_bad="$r_bad [replaced: $(cat "$SHW/r4.txt") / $(ls "$SHT")]"
printf 'Four.\n' >> "$SHT/pr-body--feat-a.md"; ln -s "$SHT/$SO" "$SHW/link.png"
shk pr preview P1 --branch feat/a --asset other="$SHT/$SO" > "$SHW/r5.txt"; rc5=$?
printf 'Five.\n' >> "$SHT/pr-body--feat-a.md"; shk pr preview P1 --branch feat/a --asset other="$SHW/link.png" > "$SHW/r6.txt"; rc6=$?
[ "$rc5" = 0 ] && [ "$rc6" = 0 ] && ! grep -q Traceback "$SHW/r5.txt" "$SHW/r6.txt" && [ ! -L "$SHT/$SO" ] \
  && cmp -s "$SHW/cap.gone/other.png" "$SHT/$SO" && [ "$(shp "$SHJ" "" feat/a body_sha256)" = "[\"$(sha "$SHT/pr-body--feat-a.md")\"]" ] \
  && shk close P1 | grep '^stop=reread do=' | grep -q 'feat/a matches its preview' || r_bad="$r_bad [its own copy: rc $rc5 $rc6 $(cat "$SHW/r5.txt" "$SHW/r6.txt")]"
rm "$SHT/$SO"; A1=$(shp "$SHJ" "" feat/a at body_sha256 path shots); AMD=$(sha "$(pv_md "$SHJ" "" feat/a)")
printf 'Six.\n' >> "$SHT/pr-body--feat-a.md"; r7=$(shk pr preview P1 --branch feat/a); rc7=$?
[ "$rc7" = 1 ] && printf '%s\n' "$r7" | grep -q 'pass .*--asset.* -- nothing was written$' && [ "$(shp "$SHJ" "" feat/a at body_sha256 path shots)" = "$A1" ] \
  && [ "$(sha "$(pv_md "$SHJ" "" feat/a)")" = "$AMD" ] || r_bad="$r_bad [a screenshot gone: rc $rc7 $r7]"
shk check --no-rebuild > "$SHW/check.txt" 2>&1 || r_bad="$r_bad [check: $(tail -3 "$SHW/check.txt")]"
[ -z "$r_bad" ] && ok "--asset on a re-preview replaces the set (the shot it no longer names gone from the file, other's copy added, the old copy removed, no other copy left); the topics copy passed back under its own name, or a link to it, is no crash and the file, its png and its entry agree (the reread matches); a recorded screenshot that is gone refuses the re-preview, naming --asset, nothing written; check passes" \
  || bad "a re-preview's screenshot set --$r_bad"
# a multi-repo host: the same branch name in two repos, each previewed alone with a screenshot; the printed line keeps each its own
m_bad=""; SMH="$SHW/m"; SMT="$SMH/.sikstack/works/phases/active/P1/topics"; SMJ="$SMH/.sikstack/works/phases/active/P1/phase.json"
smk() { ( cd "$SMH" && XDG_CONFIG_HOME="$SHW/xdg" python3 "$ENG" "$@" 2>&1 ); }
for r in api web; do mkdir -p "$SMH/$r" && git -C "$SMH/$r" init -q && echo "$r" > "$SMH/$r/$r.txt" && git -C "$SMH/$r" add -A && git -C "$SMH/$r" commit -qm "chore: base" || m_bad="$m_bad [$r]"; done
{ git -C "$SMH" init -q && git -C "$SMH" commit -q --allow-empty -m "chore: start" && mkhost "$SMH" && smk repo add api && smk repo add web && smk init \
  && smk phase new --phase P1 --name "Two repos" --objective toy && smk gate P1 require && smk slice finish P1.DECOMP --outcome cut \
  && smk pr branch P1 --repo api --name feat/x && echo x >> "$SMH/api/api.txt" && git -C "$SMH/api" commit -qam "feat: x" \
  && smk pr branch P1 --repo web --name feat/x && echo x >> "$SMH/web/web.txt" && git -C "$SMH/web" commit -qam "feat: x" && mkdir -p "$SMT" \
  && shbody api "$SMT/pr-body-api.md" && shbody web "$SMT/pr-body-web.md"; } > "$SHW/msetup.txt" 2>&1 || m_bad="$m_bad [setup: $(tail -3 "$SHW/msetup.txt")]"
ma=$(smk pr preview P1 --repo api --branch feat/x --title "Api x" --asset shot="$SHW/cap.gone/shot.png")
mw=$(smk pr preview P1 --repo web --branch feat/x --title "Web x" --asset shot="$SHW/cap.gone/shot-b.png")
[ "$(signin_lines "$ma")" = "sikstack pr preview P1 --repo api --branch feat/x" ] && [ "$(signin_lines "$mw")" = "sikstack pr preview P1 --repo web --branch feat/x" ] \
  || m_bad="$m_bad [the sign-in lines: $ma / $mw]"
SMA=$(shot_copy api feat/x "$SHW/cap.gone/shot.png"); SMW=$(shot_copy web feat/x "$SHW/cap.gone/shot-b.png")
W0=$(shp "$SMJ" web feat/x at body_sha256 head path rel_path title shots); WPNG=$(sha "$SMT/$SMW")
printf 'One more line.\n' >> "$SMT/pr-body-api.md"; ml=$(signin_lines "$ma"); smk ${ml#sikstack } > "$SHW/m1.txt"
grep -qx 'src: shot' "$(pv_md "$SMJ" api feat/x)" && cmp -s "$SHW/cap.gone/shot.png" "$SMT/$SMA" \
  && [ "$(shp "$SMJ" api feat/x title shots)" = "[\"Api x\", [{\"name\": \"shot\", \"path\": \"topics/$SMA\"}]]" ] \
  && [ "$(shp "$SMJ" web feat/x at body_sha256 head path rel_path title shots)" = "$W0" ] && [ "$(sha "$SMT/$SMW")" = "$WPNG" ] \
  || m_bad="$m_bad [kept: $(cat "$SHW/m1.txt") / $(ls "$SMT")]"
[ -z "$m_bad" ] && ok "on a multi-repo host, feat/x in api and in web each previewed alone with a screenshot: each sign-in line names its repo and branch; api's, run verbatim, keeps api's title and screenshot and leaves web's entry (at included) and png untouched" \
  || bad "the same branch name in two repos --$m_bad"

# ---------------------------------------------------------------------------
echo "== Test 85: a printed preview line keeps the screenshots through the Library, against the fake sikstack -- linked with no key, two branches each previewed alone with a screenshot, each line naming its own branch; signed in, each line run verbatim gives that branch alone a Library v1 with its screenshot, its png kept beside the removed local file; a re-preview by the line is the next version with the screenshot; a failed save writes the local file with it; the next save carries it on; --asset replaces it =="
shbody() { printf '## Summary\n\nPart %s.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne part.\n\n## Why\n\nAsked.\n\n## Related issue\n\nNone.\n' "$1" > "$2"; }
# shp <phase.json> <repo or ""> <branch> <field>...: those fields of the branch's previews entry, as JSON
shp() { python3 -c 'import json,sys; e=next(e for e in json.load(open(sys.argv[1]))["previews"] if (e["repo"] or "") == sys.argv[2] and e["branch"] == sys.argv[3]); print(json.dumps([e.get(k) for k in sys.argv[4:]], sort_keys=True))' "$@"; }
# signin_lines <output>: the commands a no-key run says to run once signed in, one per line
signin_lines() { printf '%s\n' "$1" | sed -n 's/^pr preview: saved locally -- .*(pick this workspace.s org), then \(.*\)$/\1/p' | awk '{ gsub(/, then /, "\n"); print }'; }
newtmp SLW; SLW=$(cd "$SLW" && pwd -P); SLX="$SLW/xdg"; SLH="$SLW/h"; mkdir -p "$SLW/cap"
python3 -c 'import base64,sys; open(sys.argv[1],"wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))' "$SLW/cap/shot.png"
{ cat "$SLW/cap/shot.png"; printf o; } > "$SLW/other.png"
SLK="sl-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$SLK" > "$SLW/key"; chmod 600 "$SLW/key"
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$SLW/fake" --port-file "$SLW/port" --key-file "$SLW/key" --project proj-1 --org org-1 --lifetime 900 > "$SLW/fake.txt" 2>&1 &
SL_PID=$!
for _ in $(seq 1 100); do [ -s "$SLW/port" ] && break; sleep 0.1; done
SLS="http://127.0.0.1:$(cat "$SLW/port" 2>/dev/null)"
sl() { ( cd "$SLH" && XDG_CONFIG_HOME="$SLX" CLAUDE_PLUGIN_DATA="$SLW/data" SIKSTACK_SERVER="$SLS" python3 "$ENG" "$@" ) 2>&1; }
fake_ctl "$SLS" '{"library_keys": {"vk_org1key0001": "org-1"}, "library_projects": {"org-1": [{"id": "proj-1", "name": "toy-project"}]}}'
SLT="$SLH/.sikstack/works/phases/active/P1/topics"; SLJ="$SLH/.sikstack/works/phases/active/P1/phase.json"; SLA=$(shot_copy "" feat/a "$SLW/cap/shot.png"); SLO=$(shot_copy "" feat/a "$SLW/other.png")
l_bad=""
{ mkhost "$SLH" && echo a > "$SLH/a.txt" && git -C "$SLH" add a.txt && git -C "$SLH" commit -qm base \
  && sl phase new --phase P1 --name "Shots in the Library" --objective toy && sl gate P1 require && sl slice finish P1.DECOMP --outcome cut \
  && sl pr branch P1 --name feat/a && echo a >> "$SLH/a.txt" && git -C "$SLH" commit -qam "feat: a" && git -C "$SLH" switch -q main \
  && sl pr branch P1 --name feat/b && echo b > "$SLH/b.txt" && git -C "$SLH" add b.txt && git -C "$SLH" commit -qm "feat: b" \
  && git -C "$SLH/.sikstack" add -A && git -C "$SLH/.sikstack" commit -qm plan; } > "$SLW/setup.txt" 2>&1 || l_bad="$l_bad [setup: $(tail -3 "$SLW/setup.txt")]"
( sl link --no-browser --wait 30 > "$SLW/link.txt"; echo "rc=$?" >> "$SLW/link.txt" ) &
sl_bg=$!
for _ in $(seq 1 150); do grep -q '^code: \|^rc=' "$SLW/link.txt" 2>/dev/null && break; sleep 0.1; done
sl_code=$(code_of "$SLW/link.txt"); [ -n "$sl_code" ] && curl -s -X POST "$SLS/_fake/sign-in" -d "{\"code\":\"$sl_code\",\"state\":\"approved\"}" >/dev/null
wait "$sl_bg"; grep -qx 'rc=0' "$SLW/link.txt" || l_bad="$l_bad [link: $(cat "$SLW/link.txt")]"
mkdir -p "$SLT"; shbody a "$SLT/pr-body--feat-a.md"; shbody b "$SLT/pr-body--feat-b.md"
# sldoc <branch>: [version count, the last version's asset names] of the branch's Library document
sldoc() { fake_get "$SLS" /_fake/documents | python3 -c 'import json,sys; d={x["rel_path"]: x for x in json.load(sys.stdin)["documents"]}; v=d.get(sys.argv[1], {"versions": []})["versions"]; print(json.dumps([len(v), v[-1]["assets"] if v else None]))' "$(shp "$SLJ" "" "$1" rel_path | python3 -c 'import json,sys; print(json.load(sys.stdin)[0])')"; }
# linked, no key: each branch previewed alone with a screenshot; each sign-in line names its own branch
a1=$(sl pr preview P1 --branch feat/a --title "Part a" --asset shot="$SLW/cap/shot.png"); b1=$(sl pr preview P1 --branch feat/b --title "Part b" --asset shot="$SLW/cap/shot.png")
la=$(signin_lines "$a1"); lb=$(signin_lines "$b1")
[ "$la" = "sikstack pr preview P1 --branch feat/a" ] && [ "$lb" = "sikstack pr preview P1 --branch feat/b" ] && printf '%s\n' "$a1" | grep -q "no Library key for this workspace's org" \
  || l_bad="$l_bad [no key: $a1 / $b1]"
mv "$SLW/cap" "$SLW/cap.gone"
python3 - "$SLX/sikstack/library-keys.json" "$SLS" <<'PY'
import json, os, sys
os.makedirs(os.path.dirname(sys.argv[1]), mode=0o700, exist_ok=True)
org = {"key": "vk_org1key0001", "org_id": "org-1", "org_name": "org-1", "email": "me@example.invalid", "saved_at": "2026-12-10T00:00:00Z"}
fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600); os.write(fd, json.dumps({sys.argv[2]: {**org, "orgs": {"org-1": org}}}).encode()); os.close(fd)
PY
# signed in: feat/a's line, verbatim: feat/a alone goes to the Library with its screenshot; feat/b stays as it was, local
B0=$(shp "$SLJ" "" feat/b at body_sha256 head path rel_path title shots); BMD=$(sha "$(pv_md "$SLJ" "" feat/b)")
sl ${la#sikstack } > "$SLW/s1.txt"
[ "$(sldoc feat/a)" = '[1, ["shot"]]' ] && [ "$(shp "$SLJ" "" feat/a path title shots)" = "[null, \"Part a\", [{\"name\": \"shot\", \"path\": \"topics/$SLA\"}]]" ] \
  && [ -z "$(ls "$SLT" | grep "^${SLA%.*.png}\..*\.md$")" ] && cmp -s "$SLW/cap.gone/shot.png" "$SLT/$SLA" \
  && [ "$(shp "$SLJ" "" feat/b at body_sha256 head path rel_path title shots)" = "$B0" ] && [ "$(sha "$(pv_md "$SLJ" "" feat/b)")" = "$BMD" ] \
  || l_bad="$l_bad [local to the Library: $(cat "$SLW/s1.txt") / $(sldoc feat/a) / $(ls "$SLT")]"
A0=$(shp "$SLJ" "" feat/a at rel_path); sl ${lb#sikstack } > "$SLW/s2.txt"
[ "$(sldoc feat/b)" = '[1, ["shot"]]' ] && [ "$(shp "$SLJ" "" feat/a at rel_path)" = "$A0" ] && [ "$(sldoc feat/a)" = '[1, ["shot"]]' ] || l_bad="$l_bad [feat/b: $(cat "$SLW/s2.txt")]"
# the Library to the Library: the next version keeps it
printf 'One more line.\n' >> "$SLT/pr-body--feat-a.md"; sl ${la#sikstack } > "$SLW/s3.txt"
[ "$(sldoc feat/a)" = '[2, ["shot"]]' ] && [ "$(sldoc feat/b)" = '[1, ["shot"]]' ] || l_bad="$l_bad [v2: $(cat "$SLW/s3.txt") / $(sldoc feat/a)]"
# the Library to local (a failed save): the local file names it, the png beside it; the next save carries it on
fake_ctl "$SLS" '{"block": "documents"}'; printf 'Two.\n' >> "$SLT/pr-body--feat-a.md"; sl ${la#sikstack } > "$SLW/s4.txt"
grep -q 'stayed local' "$SLW/s4.txt" && grep -qx 'src: shot' "$(pv_md "$SLJ" "" feat/a)" && [ -f "$SLT/$SLA" ] \
  && [ "$(shp "$SLJ" "" feat/a rel_path)" = '[null]' ] || l_bad="$l_bad [a failed save: $(cat "$SLW/s4.txt") / $(ls "$SLT")]"
printf 'Three.\n' >> "$SLT/pr-body--feat-a.md"; sl ${la#sikstack } > "$SLW/s5.txt"
[ "$(sldoc feat/a)" = '[3, ["shot"]]' ] && [ -z "$(ls "$SLT" | grep "^${SLA%.*.png}\..*\.md$")" ] && [ -f "$SLT/$SLA" ] || l_bad="$l_bad [back in the Library: $(cat "$SLW/s5.txt") / $(sldoc feat/a)]"
# --asset replaces the set in the Library too
sl pr preview P1 --branch feat/a --asset other="$SLW/other.png" > "$SLW/s6.txt"
[ "$(sldoc feat/a)" = '[4, ["other"]]' ] && cmp -s "$SLW/other.png" "$SLT/$SLO" && [ -z "$(ls "$SLT" | grep "^${SLA%.*.png}\." | grep -v -x "$SLO")" ] \
  && [ "$(sldoc feat/b)" = '[1, ["shot"]]' ] || l_bad="$l_bad [replaced: $(cat "$SLW/s6.txt") / $(sldoc feat/a) / $(ls "$SLT")]"
sl check --no-rebuild > "$SLW/check.txt" 2>&1 || l_bad="$l_bad [check: $(tail -3 "$SLW/check.txt")]"
[ -z "$l_bad" ] && ok "linked with no key, each branch previewed alone with a screenshot prints its own sign-in line; signed in (the capture folder gone), feat/a's line verbatim gives feat/a alone a Library v1 with its screenshot (its local file removed, its png kept), feat/b's entry and file untouched, then feat/b's its own v1; the line again: v2 with the screenshot; a failed save: the local file naming it, the png beside it; the next save: v3 with it; --asset other: v4 with only other, other's copy added and the old one removed, no other copy left; check passes" \
  || bad "the screenshots through the Library --$l_bad"
kill "$SL_PID" 2>/dev/null; wait "$SL_PID" 2>/dev/null
