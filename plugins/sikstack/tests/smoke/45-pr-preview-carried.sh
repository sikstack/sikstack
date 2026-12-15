# tests/smoke/45-pr-preview-carried.sh: the private PR preview carried through carved branches, a body the Library
# refuses and the title, from the preview to the open on the word. Tests 82 83.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 82: carved branches through the preview and the open, with no Library key -- a working branch previewed, then carved stacked (web on api): its preview goes with its entry and check stays valid; pr check and pr preview read each carved branch's own body; each local preview holds its own body under the branch's own name and records the title it showed; after gate clear the reread's printed push and create pass the guard and run bottom-up on a stub gh, the upper on the lower, each posted body's sha256 its preview's and the title (quotes and \$) as previewed; a local preview's title edited in its entry reads changed; the reread's re-preview line names the changed branch alone, so the sibling's preview and screenshot stay as they were =="
newtmp CPW; CPW=$(cd "$CPW" && pwd -P); CPH="$CPW/h"; CPG="$CPW/gh"; mkdir -p "$CPW/xdg" "$CPG"
python3 -c 'import base64,sys; open(sys.argv[1],"wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))' "$CPW/shot.png"
git init -q --bare "$CPW/origin.git"
cat > "$CPG/gh" <<'STUB'
#!/bin/sh
D=$(cd "$(dirname "$0")" && pwd); printf '%s\n' "$*" >> "$D/gh.log"
case "$1 $2" in
  "pr create") f=""; p=""; t=""; h=""; for a in "$@"; do [ "$p" = "--body-file" ] && f=$a; [ "$p" = "--title" ] && t=$a; [ "$p" = "--head" ] && h=$a; p=$a; done
    printf 'title=%s\n' "$t" >> "$D/gh.log"
    s=$( (sha256sum "$f" 2>/dev/null || shasum -a 256 "$f") | awk '{print $1}'); printf 'body_sha256 %s=%s\n' "$h" "$s" >> "$D/gh.log"
    echo "https://github.com/acme/toy/pull/$(grep -c '^title=' "$D/gh.log")";;
  *) echo "stub: refused $*" >&2; exit 9;;
esac
STUB
chmod +x "$CPG/gh"
ck() { ( cd "$CPH" && XDG_CONFIG_HOME="$CPW/xdg" PATH="$CPG:$PATH" python3 "$ENG" "$@" 2>&1 ); }
ckg() { git -C "$CPH" "$@"; }
ckk() { python3 -c 'import json,sys; print(json.dumps({"hook_event_name":"PreToolUse","tool_name":"Bash","cwd":sys.argv[1],"tool_input":{"command":sys.argv[2]}}))' "$CPH" "$1" \
  | python3 "$PLUGIN/hooks/guard.py" | python3 -c 'import json,sys; t=sys.stdin.read(); o=json.loads(t)["hookSpecificOutput"] if t.strip() else None; print(o["permissionDecision"] + " " + o["permissionDecisionReason"] if o else "pass")'; }
ckbody() { printf '## Summary\n\nPart %s.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne part.\n\n## Why\n\nAsked.\n\n## Related issue\n\nNone.\n' "$1" > "$2"; }
CPT="$CPH/.sikstack/works/phases/active/P1/topics"; CPJ="$CPH/.sikstack/works/phases/active/P1/phase.json"
# cpm <branch>: the local preview file its entry names
cpm() { pv_md "$CPJ" "" "$1"; }
k_bad=""
{ mkhost "$CPH" && mkdir -p "$CPH/api" "$CPH/web" && echo '{}' > "$CPH/api/package.json" && echo '{}' > "$CPH/web/package.json" \
  && echo a > "$CPH/api/a.txt" && echo w > "$CPH/web/w.txt" && ckg add -A && ckg commit -qm "chore: base" && ckg remote add origin "$CPW/origin.git" \
  && ckg push -q origin main && ck phase new --phase P1 --name "Two parts" --objective toy && ck gate P1 require && ck slice finish P1.DECOMP --outcome cut \
  && ck pr branch P1 --name feat/two && echo b >> "$CPH/api/a.txt" && echo x >> "$CPH/web/w.txt" && ckg commit -qam "feat: both" \
  && mkdir -p "$CPT" && ckbody working "$CPT/pr-body.md" && ck pr components --record --component api=api --component web=web; } > "$CPW/setup.txt" 2>&1 \
  || k_bad="$k_bad [setup: $(tail -3 "$CPW/setup.txt")]"
# the working branch previewed before the carve: its entry and its local file go with the carve, and check stays valid
w1=$(ck pr preview P1 --title "Working")
wmd=$(cpm feat/two); [ -f "$wmd" ] && [ "$(phase_field "$CPH" P1 previews.0.branch)" = '"feat/two"' ] || k_bad="$k_bad [the working preview: $w1]"
cv=$(ck pr carve P1 --stack web=api); ck check --no-rebuild > "$CPW/check1.txt" 2>&1 || k_bad="$k_bad [check after the carve: $(tail -3 "$CPW/check1.txt")]"
printf '%s\n' "$cv" | grep -q '^dropped=host:feat/two: .*its preview went with it' && [ "$(phase_field "$CPH" P1 previews)" = '[]' ] && [ ! -e "$wmd" ] \
  || k_bad="$k_bad [the carve kept the preview: $cv / $(phase_field "$CPH" P1 previews)]"
# each carved branch: pr check and pr preview read its own body; each preview holds its own, under its own name
ck pr check P1 > "$CPW/k0.txt" 2>&1
grep -q '^body=missing (topics/pr-body--feat-two-api.md)' "$CPW/k0.txt" || k_bad="$k_bad [pr check's body: $(grep body= "$CPW/k0.txt")]"
nb=$(ck pr preview P1 --branch feat/two-api --title t)
printf '%s\n' "$nb" | grep -q 'has no body file (.sikstack/works/phases/active/P1/topics/pr-body--feat-two-api.md)' || k_bad="$k_bad [no body: $nb]"
ckbody feat/two-api "$CPT/pr-body--feat-two-api.md"; ckbody feat/two-web "$CPT/pr-body--feat-two-web.md"; ckbody WRONG "$CPT/pr-body.md"
ck pr check P1 > "$CPW/k1.txt" 2>&1 || k_bad="$k_bad [pr check: $(grep -v '^\(size\|diff_base\|first_screen\|visible\|whole\|template\|headings\|leak\)' "$CPW/k1.txt")]"
TA='It'"'"'s a "quoted" $HOME `title`'
p1=$(ck pr preview P1 --branch feat/two-api --title "$TA" --asset shot="$CPW/shot.png"); p2=$(ck pr preview P1 --branch feat/two-web --title "Web on api" --asset shot="$CPW/shot.png")
printf '%s\n%s\n' "$p1" "$p2" | grep -q '^pr_preview=host:feat/two-api path=.sikstack/works/phases/active/P1/topics/pr-preview\.[0-9a-f.]*\.md (local)' \
  && printf '%s\n' "$p2" | grep -q '^pr_preview=host:feat/two-web path=.sikstack/works/phases/active/P1/topics/pr-preview\.[0-9a-f.]*\.md (local)' || k_bad="$k_bad [previews: $p1 / $p2]"
grep -q '^Part feat/two-api\.$' "$(cpm feat/two-api)" && grep -q '^Part feat/two-web\.$' "$(cpm feat/two-web)" \
  && ! grep -q WRONG "$CPT"/pr-preview*.md || k_bad="$k_bad [a preview holds another body]"
python3 - "$CPJ" "$TA" <<'PY' || k_bad="$k_bad [entries: $(phase_field "$CPH" P1 previews)]"
import json, sys
d = json.load(open(sys.argv[1])); got = {e["branch"]: e for e in d["previews"]}
assert got["feat/two-api"]["title"] == sys.argv[2] and got["feat/two-web"]["title"] == "Web on api", got
import re
assert got["feat/two-api"]["path"] != got["feat/two-web"]["path"], got
assert all(re.fullmatch(r"topics/pr-preview\.[0-9a-f]{8}\.[0-9a-f]{16}\.md", got[b]["path"]) for b in got), got
PY
ck check --no-rebuild > "$CPW/check2.txt" 2>&1 || k_bad="$k_bad [check with titles: $(tail -3 "$CPW/check2.txt")]"
[ -z "$k_bad" ] && ok "a preview made before the carve goes with the working branch's entry (its local file too) and check stays valid; pr check and pr preview read each carved branch's own body (missing: both name pr-body--<branch>.md); each local preview holds its own body in its own file, never a shared one; each entry records its title (quotes, \$ and backticks kept); check passes" \
  || bad "carved branches' previews --$k_bad"
# the word: before gate clear the guard holds both; after it, the reread's own printed commands pass the guard and run bottom-up
o_bad=""
{ mkrec "$CPH" P1 && ck slice start P1.REVIEW && : > "$CPH/.sikstack/works/phases/active/P1/slices/P1.REVIEW/result.md" && ck gate P1 open --walkthrough w; } > "$CPW/gate.txt" 2>&1 \
  || o_bad="$o_bad [gate: $(tail -3 "$CPW/gate.txt")]"
[ "$(ckk 'git push -u origin feat/two-api' | cut -d' ' -f1)" = deny ] || o_bad="$o_bad [held before the word]"
ck gate P1 clear --words accept > /dev/null || o_bad="$o_bad [clear]"
ck close P1 > "$CPW/close1.txt"
python3 - "$CPW/close1.txt" "$CPW/cmds" <<'PY' || o_bad="$o_bad [the reread: $(cat "$CPW/close1.txt")]"
import re, sys
line = next(l for l in open(sys.argv[1]).read().splitlines() if l.startswith("stop=reread do="))
found = re.findall(r"(host:feat/two-\w+) matches its preview: on the operator's word \(pr skill: Open on the word\), push it \((git push -u origin \S+), never --force\), open it \((gh pr create .*?): a plain PR, never a draft\)", line)
assert [f[0] for f in found] == ["host:feat/two-api", "host:feat/two-web"], line
open(sys.argv[2], "w").write("\n".join(c for f in found for c in f[1:]) + "\n")
PY
n=0; while IFS= read -r c; do n=$((n + 1))
  v=$(ckk "$c"); [ "$v" = pass ] || o_bad="$o_bad [the guard on printed line $n: $v]"
  ( cd "$CPH" && PATH="$CPG:$PATH" && eval "$c" ) > "$CPW/run-$n.txt" 2>&1 || o_bad="$o_bad [line $n: $c $(cat "$CPW/run-$n.txt")]"
done < "$CPW/cmds"
[ "$n" = 4 ] || o_bad="$o_bad [$n printed commands]"
grep -q -- '--base main --head feat/two-api ' "$CPG/gh.log" && grep -q -- '--base feat/two-api --head feat/two-web ' "$CPG/gh.log" \
  && [ "$(grep -n -- '--head feat/two-api' "$CPG/gh.log" | cut -d: -f1)" -lt "$(grep -n -- '--head feat/two-web' "$CPG/gh.log" | cut -d: -f1)" ] || o_bad="$o_bad [order: $(cat "$CPG/gh.log")]"
grep -qxF "title=$TA" "$CPG/gh.log" && grep -qx 'title=Web on api' "$CPG/gh.log" || o_bad="$o_bad [titles: $(grep title= "$CPG/gh.log")]"
for b in api web; do
  [ "$(sed -n "s/^body_sha256 feat\/two-$b=//p" "$CPG/gh.log")" = "$(sha "$CPT/pr-body--feat-two-$b.md")" ] \
    && [ "\"$(sha "$CPT/pr-body--feat-two-$b.md")\"" = "$(python3 -c 'import json,sys; print(json.dumps(next(e["body_sha256"] for e in json.load(open(sys.argv[1]))["previews"] if e["branch"] == sys.argv[2])))' "$CPJ" "feat/two-$b")" ] \
    || o_bad="$o_bad [feat/two-$b's posted body]"
  [ "$(git -C "$CPW/origin.git" rev-parse -q --verify "refs/heads/feat/two-$b")" = "$(ckg rev-parse "feat/two-$b")" ] || o_bad="$o_bad [feat/two-$b not on the origin]"
done
[ -z "$o_bad" ] && ok "after gate clear (held before it) close's reread prints both carved branches as matching, bottom-up; each printed push and gh pr create passes the guard and runs on the stub: feat/two-api on main, then feat/two-web on feat/two-api, each posting its own body (sha256 its preview's) and its previewed title, quotes, \$ and backticks as written" \
  || bad "carved branches' open on the word --$o_bad"
# a local preview's title edited in its entry opens nothing its file did not show
t_bad=""; cp "$CPJ" "$CPW/p1.keep"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); [e.update(title="Another title") for e in d["previews"] if e["branch"] == "feat/two-api"]; json.dump(d, open(sys.argv[1], "w"), indent=2)' "$CPJ"
c2=$(ck close P1); cp "$CPW/p1.keep" "$CPJ"
printf '%s\n' "$c2" | grep -q '^stop=reread do=host:feat/two-api: its title changed since its preview: preview it again' || t_bad="$t_bad [$c2]"
[ -z "$t_bad" ] && ok "a local preview's title edited in its entry reads changed at the reread (preview it again), never opened under a title the file did not show" \
  || bad "the previewed title's read-back --$t_bad"
# the reread's printed re-preview names only the changed branch: the sibling's entry, file and screenshot stay as they were
e_bad=""; printf 'One more line.\n' >> "$CPT/pr-body--feat-two-api.md"
web0=$(sha "$(cpm feat/two-web)"); webs0=$(sha "$CPT/$(shot_copy "" feat/two-web "$CPW/shot.png")")
grep -qx 'src: shot' "$(cpm feat/two-api)" && grep -qx 'src: shot' "$(cpm feat/two-web)" || e_bad="$e_bad [no screenshots to keep]"
cpw() { python3 -c 'import json,sys; e=next(e for e in json.load(open(sys.argv[1]))["previews"] if e["branch"] == sys.argv[2]); print(json.dumps([e[k] for k in sys.argv[3:]]))' "$CPJ" "$@"; }
w0=$(cpw feat/two-web body_sha256 head path rel_path title at)
c3=$(ck close P1); rp=$(printf '%s\n' "$c3" | sed -n 's/^stop=reread do=host:feat\/two-api: its body file changed since its preview: preview it again (sikstack \(pr preview [^)]*\)) .*/\1/p')
[ "$rp" = "pr preview P1 --branch feat/two-api" ] && [ "$(printf '%s\n' "$c3" | grep -o 'pr preview P1[^)]*' | sort -u)" = "pr preview P1 --branch feat/two-api" ] \
  && ck $rp > "$CPW/rp.txt" && [ "$(grep -c '^pr_preview=' "$CPW/rp.txt")" = 1 ] || e_bad="$e_bad [the printed line: $c3 / $(cat "$CPW/rp.txt" 2>/dev/null)]"
[ "$(cpw feat/two-api title)" = "$(python3 -c 'import json,sys; print(json.dumps([sys.argv[1]]))' "$TA")" ] \
  && [ "$(cpw feat/two-web body_sha256 head path rel_path title at)" = "$w0" ] && [ "$(sha "$(cpm feat/two-web)")" = "$web0" ] \
  && [ "$(sha "$CPT/$(shot_copy "" feat/two-web "$CPW/shot.png")")" = "$webs0" ] || e_bad="$e_bad [the sibling: $(phase_field "$CPH" P1 previews) / $(ls "$CPT")]"
# the changed branch re-previewed by that line keeps its screenshot too; passing it again shows the same
grep -qx 'src: shot' "$(cpm feat/two-api)" && cmp -s "$CPW/shot.png" "$CPT/$(shot_copy "" feat/two-api "$CPW/shot.png")" || e_bad="$e_bad [its screenshot dropped: $(ls "$CPT")]"
ck pr preview P1 --branch feat/two-api --asset shot="$CPW/shot.png" > /dev/null
grep -qx 'src: shot' "$(cpm feat/two-api)" && [ -f "$CPT/$(shot_copy "" feat/two-api "$CPW/shot.png")" ] && [ "$(cpw feat/two-web body_sha256 head path rel_path title at)" = "$w0" ] \
  || e_bad="$e_bad [with its --asset: $(ls "$CPT")]"
ck close P1 > "$CPW/close3.txt"
python3 - "$CPW/close3.txt" "$TA" <<'PY' || e_bad="$e_bad [the reread after it: $(cat "$CPW/close3.txt")]"
import re, shlex, sys
line = next(l for l in open(sys.argv[1]).read().splitlines() if l.startswith("stop=reread do="))
got = {h: shlex.split(t)[0] for h, t in re.findall(r"--head (\S+) --title (.*?) --body-file ", line)}
assert got == {"feat/two-api": sys.argv[2], "feat/two-web": "Web on api"} and line.count("matches its preview") == 2, (got, line)
PY
ck pr preview P1 --branch feat/two-web --title "Web renamed" > /dev/null; [ "$(cpw feat/two-web title)" = '["Web renamed"]' ] || e_bad="$e_bad [--title did not replace it]"
[ -z "$e_bad" ] && ok "with a screenshot on both branches, the reread prints the re-preview for the changed branch alone (pr preview P1 --branch feat/two-api); run verbatim it re-saves that branch only, keeping its title: the sibling's entry (at included), file and screenshot are as they were. The changed branch keeps its screenshot too, and passing it again shows the same; the reread then opens both under their titles; an explicit --title still replaces one" \
  || bad "a re-preview by the printed line --$e_bad"

# ---------------------------------------------------------------------------
echo "== Test 83: what the Library refuses, and whose document a save versions, against the fake sikstack -- linked, with the org's key: a server down for the whole run is refused (exit 1); a body holding a template's HTML comment, a <details> block or a relative doc link is refused by the native grammar (422) and becomes the local preview with the refusal named, its entry one the reread matches, the posted body the body file byte for byte; a later Library save continues the branch's own document (v2 at its path, the screenshot carried on) and removes the stale local file; another phase reusing the branch name gets its own document, and a repo recording two branches gets one document per branch, each holding its own body =="
newtmp RFW; RFW=$(cd "$RFW" && pwd -P); RFX="$RFW/xdg"; RFH="$RFW/h"
python3 -c 'import base64,sys; open(sys.argv[1],"wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))' "$RFW/shot.png"
RFK="rf-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$RFK" > "$RFW/key"; chmod 600 "$RFW/key"
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$RFW/fake" --port-file "$RFW/port" --key-file "$RFW/key" --project proj-1 --org org-1 --lifetime 900 > "$RFW/fake.txt" 2>&1 &
RF_PID=$!
for _ in $(seq 1 100); do [ -s "$RFW/port" ] && break; sleep 0.1; done
RFS="http://127.0.0.1:$(cat "$RFW/port" 2>/dev/null)"
rf() { ( cd "$RFH" && XDG_CONFIG_HOME="$RFX" CLAUDE_PLUGIN_DATA="$RFW/data" SIKSTACK_SERVER="$RFS" python3 "$ENG" "$@" ) 2>&1; }
rfbody() { printf '## Summary\n\n%s\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne line.\n\n## Why\n\nAsked.\n\n## Related issue\n\nNone.\n' "$1" > "$2"; }
fake_ctl "$RFS" '{"library_keys": {"vk_org1key0001": "org-1"}, "library_projects": {"org-1": [{"id": "proj-1", "name": "toy-project"}]}, "library_refuse": [["<!--", "raw-html"], ["<details>", "raw-html"], ["](docs/", "ref-scheme"]]}'
r_bad=""
{ mkhost "$RFH" && echo a > "$RFH/app.txt" && git -C "$RFH" add app.txt && git -C "$RFH" commit -qm base \
  && rf phase new --phase P1 --name "Toy refused" --objective toy && rf gate P1 require && rf slice finish P1.DECOMP --outcome cut \
  && rf pr branch P1 --name feat/l && echo b >> "$RFH/app.txt" && git -C "$RFH" commit -qam "feat: b" \
  && git -C "$RFH/.sikstack" add -A && git -C "$RFH/.sikstack" commit -qm plan; } > "$RFW/setup.txt" 2>&1 || r_bad="$r_bad [setup: $(tail -3 "$RFW/setup.txt")]"
( rf link --no-browser --wait 30 > "$RFW/link.txt"; echo "rc=$?" >> "$RFW/link.txt" ) &
rf_bg=$!
for _ in $(seq 1 150); do grep -q '^code: \|^rc=' "$RFW/link.txt" 2>/dev/null && break; sleep 0.1; done
rf_code=$(code_of "$RFW/link.txt"); [ -n "$rf_code" ] && curl -s -X POST "$RFS/_fake/sign-in" -d "{\"code\":\"$rf_code\",\"state\":\"approved\"}" >/dev/null
wait "$rf_bg"; grep -qx 'rc=0' "$RFW/link.txt" || r_bad="$r_bad [link: $(cat "$RFW/link.txt")]"
python3 - "$RFX/sikstack/library-keys.json" "$RFS" <<'PY'
import json, os, sys
os.makedirs(os.path.dirname(sys.argv[1]), mode=0o700, exist_ok=True)
org = {"key": "vk_org1key0001", "org_id": "org-1", "org_name": "org-1", "email": "me@example.invalid", "saved_at": "2026-12-10T00:00:00Z"}
fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600); os.write(fd, json.dumps({sys.argv[2]: {**org, "orgs": {"org-1": org}}}).encode()); os.close(fd)
PY
RFT="$RFH/.sikstack/works/phases/active/P1/topics"; mkdir -p "$RFT"
rfdocs() { fake_get "$RFS" /_fake/documents; }
# a body the grammar takes: the Library, v1
rfbody "The toy app says b." "$RFT/pr-body.md"; s0=$(rf pr preview P1 --title "Toy change")
REL1=$(phase_field "$RFH" P1 previews.0.rel_path)
printf '%s\n' "$s0" | grep -q 'version=1 share=members' && [ "$REL1" != null ] || r_bad="$r_bad [v1: $s0]"
# a linked workspace whose server is down for the whole run: refused before anything is written, exit 1
fake_ctl "$RFS" '{"offline": true}'; rfbody "The toy app says b, offline." "$RFT/pr-body.md"; so=$(rf pr preview P1 --title "Toy change"); rc=$?; fake_ctl "$RFS" '{"offline": false}'
[ "$rc" = 1 ] && printf '%s\n' "$so" | grep -q 'nothing was changed' && [ "$(phase_field "$RFH" P1 previews.0.rel_path)" = "$REL1" ] && ! ls "$RFT"/pr-preview*.md > /dev/null 2>&1 \
  || r_bad="$r_bad [offline: rc $rc $so]"
# any failed save, not only a grammar refusal (here the edge's one-shot 403): the local file, its line named, exit 0
fake_ctl "$RFS" '{"block": "documents"}'; rfbody "The toy app says b, blocked." "$RFT/pr-body.md"; sb=$(rf pr preview P1 --title "Toy change"); rc=$?
[ "$rc" = 0 ] && printf '%s\n' "$sb" | grep -q '^pr preview: host:feat/l stayed local -- the Library save failed (.*403.*; .*any earlier Library document of the branch is no longer its preview' \
  && [ "$(phase_field "$RFH" P1 previews.0.rel_path)" = null ] || r_bad="$r_bad [a 403: rc $rc $sb]"
# each refused body: the local file, the refusal named, exit 0
for kind in comment details link; do
  case $kind in
    comment) rfbody "<!-- Describe your change -->The toy app says b." "$RFT/pr-body.md"; code=raw-html;;
    details) rfbody "<details><summary>More</summary>The toy app says b.</details>" "$RFT/pr-body.md"; code=raw-html;;
    link) rfbody "See [the guide](docs/guide.md)." "$RFT/pr-body.md"; code=ref-scheme;;
  esac
  s=$(rf pr preview P1 --title "Toy change" --asset shot="$RFW/shot.png"); rc=$?
  [ "$rc" = 0 ] && printf '%s\n' "$s" | grep -q '^pr_preview=host:feat/l path=.sikstack/works/phases/active/P1/topics/pr-preview\.[0-9a-f.]*\.md (local)' \
    && printf '%s\n' "$s" | grep -q "^pr preview: host:feat/l stayed local -- the Library save failed (.*\[$code\]" && ! printf '%s\n' "$s" | grep -q 'sikstack library login' \
    && [ "$(phase_field "$RFH" P1 previews.0.rel_path)" = null ] && phase_field "$RFH" P1 previews.0.path | grep -qx '"topics/pr-preview\.[0-9a-f.]*\.md"' \
    && [ "$(phase_field "$RFH" P1 previews.1)" = null ] && [ -f "$RFT/$(shot_copy "" feat/l "$RFW/shot.png")" ] || r_bad="$r_bad [$kind: rc $rc $s]"
done
# the last one at the reread: after the word it matches, and its --body-file is the body file, byte for byte
# the record, written in this linked checkout (write_record.py runs the engine: the fake's server and config home)
{ ( cd "$RFH" && CLAUDE_PLUGIN_DATA="$RFW/data" XDG_CONFIG_HOME="$RFX" SIKSTACK_SERVER="$RFS" python3 "$PLUGIN/tests/write_record.py" P1 ) && rf slice start P1.REVIEW && : > "$RFH/.sikstack/works/phases/active/P1/slices/P1.REVIEW/result.md" && rf gate P1 open --walkthrough w \
  && rf gate P1 clear --words accept; } > "$RFW/gate.txt" 2>&1 || r_bad="$r_bad [gate: $(tail -3 "$RFW/gate.txt")]"
c1=$(rf close P1); bf=$(printf '%s\n' "$c1" | sed -n 's/.* --body-file \([^:]*\): a plain PR.*/\1/p')
printf '%s\n' "$c1" | grep -q "^stop=reread do=host:feat/l matches its preview: .* --title 'Toy change' --body-file " && [ "$bf" = "$(cd "$RFT" && pwd -P)/pr-body.md" ] \
  && [ "\"$(sha "$bf")\"" = "$(phase_field "$RFH" P1 previews.0.body_sha256)" ] || r_bad="$r_bad [reread: $c1]"
[ -z "$r_bad" ] && ok "a linked workspace whose server is down is refused (exit 1, nothing changed); any failed Library save (the edge's 403; a body the native grammar refuses: a template's HTML comment, a <details> block, a relative doc link, the fake's 422) becomes the local preview, its line saying an earlier Library document is no longer the preview, its screenshot beside it, with the refusal named and no sign-in advice, exit 0; after the word the reread matches it and opens --body-file the body file itself, its sha256 the entry's" \
  || bad "a body the Library refuses --$r_bad"
# a body the grammar takes again: the branch's own document goes on (v2 at its path, the screenshot carried on), the stale local file goes
v_bad=""; rfbody "The toy app says b, again." "$RFT/pr-body.md"; s5=$(rf pr preview P1 --title "Toy change")
printf '%s\n' "$s5" | grep -q "rel_path=${REL1//\"/} version=2 share=members" && [ "$(phase_field "$RFH" P1 previews.0.rel_path)" = "$REL1" ] \
  && [ "$(phase_field "$RFH" P1 previews.0.path)" = null ] && ! ls "$RFT"/pr-preview*.md > /dev/null 2>&1 && [ -f "$RFT/$(shot_copy "" feat/l "$RFW/shot.png")" ] \
  && rfdocs | python3 -c 'import json,sys; d = {x["rel_path"]: x for x in json.load(sys.stdin)["documents"]}; assert d[sys.argv[1]]["versions"][-1]["assets"] == ["shot"]' "${REL1//\"/}" || v_bad="$v_bad [$s5 / $(ls "$RFT")]"
# another phase reusing the branch name, beside a second branch of the same repo: its own documents, each its own body
{ rf phase new --phase P2 --name "Toy again" --objective toy && rf gate P2 require && rf slice finish P2.DECOMP --outcome cut \
  && rf pr branch P2 --name feat/l && git -C "$RFH" switch -q main && rf pr branch P2 --name feat/m && echo c >> "$RFH/app.txt" \
  && git -C "$RFH" commit -qam "feat: c"; } > "$RFW/p2.txt" 2>&1 \
  || v_bad="$v_bad [P2: $(tail -3 "$RFW/p2.txt")]"
R2T="$RFH/.sikstack/works/phases/active/P2/topics"; mkdir -p "$R2T"
rfbody "Phase two, l." "$R2T/pr-body--feat-l.md"; rfbody "Phase two, m." "$R2T/pr-body--feat-m.md"
mv "$RFX/sikstack/library-keys.json" "$RFW/keys.off"; s6l=$(rf pr preview P2); mv "$RFW/keys.off" "$RFX/sikstack/library-keys.json"
[ "$(printf '%s\n' "$s6l" | grep -c '^pr_preview=host:feat/[lm] path=.* (local) ')" = 2 ] && printf '%s\n' "$s6l" | grep -q 'sign in: sikstack library login (pick this workspace.s org), then sikstack pr preview P2 --branch feat/l, then sikstack pr preview P2 --branch feat/m$' \
  || v_bad="$v_bad [P2 with no key: $s6l]"
s6=$(rf pr preview P2); s6_rc=$?
[ "$s6_rc" = 0 ] && [ "$(printf '%s\n' "$s6" | grep -c 'version=1 share=members')" = 2 ] && [ -z "$(ls "$R2T" | grep '^pr-preview')" ] || v_bad="$v_bad [P2's previews: rc $s6_rc $s6 / $(ls "$R2T")]"
rfdocs | python3 -c 'import json,sys
d = {x["rel_path"]: x for x in json.load(sys.stdin)["documents"]}
p1, l2, m2 = sys.argv[1], sys.argv[2], sys.argv[3]
assert len(d) == 3 and len(d[p1]["versions"]) == 2 and len(d[l2]["versions"]) == 1 and len(d[m2]["versions"]) == 1, {k: len(v["versions"]) for k, v in d.items()}
assert "Phase two, l." in d[l2]["versions"][0]["markdown"] and "Phase two, m." in d[m2]["versions"][0]["markdown"]
assert "Phase two" not in "".join(v["markdown"] for v in d[p1]["versions"])' "${REL1//\"/}" "$(phase_field "$RFH" P2 previews.0.rel_path | tr -d '"')" "$(phase_field "$RFH" P2 previews.1.rel_path | tr -d '"')" \
  || v_bad="$v_bad [documents: $(rfdocs | head -c 800)]"
M2=$(phase_field "$RFH" P2 previews.1); rfbody "Phase two, l, again." "$R2T/pr-body--feat-l.md"; s7=$(rf pr preview P2 --branch feat/l)
printf '%s\n' "$s7" | grep -q '^pr_preview=host:feat/l .*version=2 share=members' && [ "$(phase_field "$RFH" P2 previews.1)" = "$M2" ] \
  && [ "$(rfdocs | python3 -c 'import json,sys; print(sorted(len(x["versions"]) for x in json.load(sys.stdin)["documents"]))')" = "[1, 2, 2]" ] || v_bad="$v_bad [one branch alone: $s7]"
[ -z "$v_bad" ] && ok "a body the grammar takes again continues the branch's own document (v2 at its Library path, its screenshot carried on) and removes the stale local preview, its png kept; another phase reusing the branch name gets its own document, and a repo recording two branches one per branch, each holding its own body: with no key both stay local, each named in the sign-in line, then signed in pr preview P2 moves both to the Library; one branch re-previewed alone gets v2 and its sibling's entry and document stay as they were" \
  || bad "whose document a Library save versions --$v_bad"
# one branch: the reread's printed re-preview keeps the previewed title (entry, document, --title); --title replaces it
k_bad=""; rfbody "The toy app says b, a third time." "$RFT/pr-body.md"
c5=$(rf close P1); rp=$(printf '%s\n' "$c5" | sed -n 's/^stop=reread do=host:feat\/l: its body file changed since its preview: preview it again (sikstack \(pr preview [^)]*\)) .*/\1/p')
[ "$rp" = "pr preview P1 --branch feat/l" ] && rf $rp > "$RFW/rp.txt" && grep -q 'version=3 share=members' "$RFW/rp.txt" || k_bad="$k_bad [the printed line: $c5 / $(cat "$RFW/rp.txt" 2>/dev/null)]"
[ "$(phase_field "$RFH" P1 previews.0.title)" = '"Toy change"' ] || k_bad="$k_bad [entry: $(phase_field "$RFH" P1 previews.0.title)]"
rfdocs | python3 -c 'import json,sys; d = {x["rel_path"]: x for x in json.load(sys.stdin)["documents"]}; v = d[sys.argv[1]]["versions"][-1]; assert v["title"] == "PR preview: Toy change" and v["assets"] == ["shot"], v["title"]' "${REL1//\"/}" \
  || k_bad="$k_bad [the document's title or screenshot]"
rf close P1 | grep -q "^stop=reread do=host:feat/l matches its preview: .* --title 'Toy change' --body-file " || k_bad="$k_bad [the reread: $(rf close P1)]"
rf pr preview P1 --title "Toy renamed" > /dev/null; [ "$(phase_field "$RFH" P1 previews.0.title)" = '"Toy renamed"' ] || k_bad="$k_bad [--title did not replace it]"
[ "$(phase_field "$RFH" P2 previews.0.title)" = '"Toy again"' ] && [ "$(phase_field "$RFH" P2 previews.1.title)" = '"Toy again"' ] || k_bad="$k_bad [a first preview's title: $(phase_field "$RFH" P2 previews)]"
[ -z "$k_bad" ] && ok "one branch re-previewed by the reread's own printed line (pr preview P1 --branch feat/l) keeps the previewed title in its entry, its next Library version (its screenshot too) and the reread's --title; an explicit --title still replaces it, and a first preview with no --title takes the phase name" \
  || bad "a re-preview keeps the previewed title --$k_bad"
kill "$RF_PID" 2>/dev/null; wait "$RF_PID" 2>/dev/null
