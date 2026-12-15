# tests/smoke/39-pr-components.sh: `pr check` names the components a branch touches, by the top-level build-file
# folders with no record, and by the confirmed component record (`pr components`) with the title scope (P144). Tests 72 and 77.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 72: pr check's components with no record (P144) --a scratch monorepo (a root package.json; top-level api, web, ui, worker, each with its own build file, and services/svc/go.mod and web/packages/x/package.json nested): a branch touching all four prints components=4 and component_warn= and ends at warn (exit 0), on the phase route and by hand; one component plus docs/ and a root file prints components=1 and no warning; root files only print components=0; a nested manifest names no component (the top-level rule pr components proposes by); a path with a space and unicode is read; components_of imports and returns the same ordered list; the product tree is left as it was =="
newtmp PCW; PCR="$PCW/mono"
mkhost "$PCR" > "$PCW/install.txt" 2>&1 || bad "components: the fresh install failed"
pcw() { ( cd "$PCR" && python3 "$(wf_entry "$1")" "$@" ); }
pcg() { git -C "$PCR" "$@"; }
pcg config user.email smoke@example.invalid; pcg config user.name smoke
mkdir -p "$PCR/api" "$PCR/web/src" "$PCR/web/packages/x" "$PCR/ui" "$PCR/worker" "$PCR/services/svc" "$PCR/docs" "$PCR/tools/misc"
printf '{}\n' > "$PCR/package.json"; printf '[project]\nname = "api"\n' > "$PCR/api/pyproject.toml"
printf '{}\n' > "$PCR/web/package.json"; printf '{}\n' > "$PCR/web/packages/x/package.json"
printf '{}\n' > "$PCR/ui/package.json"; printf 'module worker\n' > "$PCR/worker/go.mod"; printf 'module svc\n' > "$PCR/services/svc/go.mod"
for f in api/main.py web/src/app.ts web/packages/x/i.ts ui/b.ts worker/w.go services/svc/s.go docs/a.md tools/misc/t.sh README.md; do echo base > "$PCR/$f"; done
( cd "$PCR/.sikstack" && git add -A && git commit -q --allow-empty -m baseline && cd .. && git add -A && git commit -q -m "chore: baseline" ) >/dev/null 2>&1 || bad "components: baseline commit failed"
printf '## Summary\n\nA toy change.\n\n## Review\n\nRead it.\n\n## What is changed\n\nOne file.\n\n## Why\n\nA test.\n\n## Related issue\n\nNone.\n' > "$PCW/body.md"
{ pcg switch -qc feat/wide && for f in api/main.py web/src/app.ts ui/b.ts worker/w.go README.md; do echo wide >> "$PCR/$f"; done \
  && pcg add -A && pcg commit -qm "feat: wide" && pcg switch -q main; } >/dev/null 2>&1
{ pcg switch -qc feat/narrow && echo n >> "$PCR/web/src/app.ts" && echo n >> "$PCR/docs/a.md" && echo n >> "$PCR/README.md" \
  && pcg add -A && pcg commit -qm "feat: narrow" && pcg switch -q main; } >/dev/null 2>&1
{ pcg switch -qc feat/uni && mkdir -p "$PCR/ui/a b" && echo u > "$PCR/ui/a b/caf$(printf '\303\251').ts" \
  && pcg add -A && pcg commit -qm "feat: uni" && pcg switch -q main; } >/dev/null 2>&1
{ pcg switch -qc feat/root && echo r >> "$PCR/README.md" && echo r >> "$PCR/docs/a.md" && echo r >> "$PCR/tools/misc/t.sh" \
  && pcg add -A && pcg commit -qm "docs: root" && pcg switch -q main; } >/dev/null 2>&1
{ pcg switch -qc feat/nested && echo x >> "$PCR/web/packages/x/i.ts" && echo x >> "$PCR/web/src/app.ts" && echo x >> "$PCR/services/svc/s.go" \
  && pcg add -A && pcg commit -qm "feat: nested" && pcg switch -q main; } >/dev/null 2>&1
t0=$(pcg status --porcelain | sha_stdin)
pcw pr check --body "$PCW/body.md" --branch feat/wide > "$PCW/c-wide.txt" 2>&1; c1=$?
pcw pr check --body "$PCW/body.md" --branch feat/narrow > "$PCW/c-narrow.txt" 2>&1; c2=$?
pcw pr check --body "$PCW/body.md" --branch feat/root > "$PCW/c-root.txt" 2>&1; c3=$?
pcw pr check --body "$PCW/body.md" --branch feat/nested > "$PCW/c-nested.txt" 2>&1; c4=$?
pcw pr check --body "$PCW/body.md" --branch feat/uni > "$PCW/c-uni.txt" 2>&1; c6=$?
pcw phase new --phase P1 --name "Components probe" --objective "toy" >/dev/null 2>&1
pcg switch -q feat/wide; mkrec "$PCR" P1 --merge "{\"claims\": [{\"body\": \"$PCW/body.md\", \"none\": \"a toy body\"}]}"; pcw pr check P1 --body "$PCW/body.md" > "$PCW/c-phase.txt" 2>&1; c5=$?; pcg switch -q main
pcl() { grep -qx "$2" "$PCW/c-$1.txt"; }
WARN4='component_warn=4 components in one branch: consider one branch per component (DECOMP can plan them)'
if [ "$c1" = 0 ] && pcl wide 'components=4 api, ui, web, worker' && pcl wide "$WARN4" && pcl wide 'pr_check=warn' \
    && [ "$c5" = 0 ] && pcl phase 'components=4 api, ui, web, worker' && pcl phase "$WARN4" && pcl phase 'pr_check=warn' \
    && [ "$c2" = 0 ] && pcl narrow 'components=1 web' && ! grep -q '^component_warn=' "$PCW/c-narrow.txt" \
    && [ "$c3" = 0 ] && pcl root 'components=0' && ! grep -q '^component_warn=' "$PCW/c-root.txt" \
    && [ "$c4" = 0 ] && pcl nested 'components=1 web' && ! grep -q '^component_warn=' "$PCW/c-nested.txt" \
    && [ "$c6" = 0 ] && pcl uni 'components=1 ui'; then
  ok "pr check components: 4 components warn (phase route and by hand), one plus docs and root files is 1, root only is 0, a nested manifest names no component, a path with a space and unicode is read, never a fail"
else bad "pr check components wrong -- $(cat "$PCW"/c-*.txt)"; fi
cof=$(cd "$PCR" && python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); from wf_pr_check import components_of; print(components_of(sys.argv[2], "main", "feat/wide")); print(components_of(sys.argv[2], "main", "feat/root")); print(components_of(sys.argv[2], "main", "no/such"))' "$PLUGIN/scripts" "$PCR" 2>&1)
[ "$cof" = "$(printf "%s\n%s\n%s" "['api', 'ui', 'web', 'worker']" "[]" "[]")" ] \
  && ok "components_of imports and returns the ordered list ([] for root-only and an unknown branch)" || bad "components_of wrong: $cof"
[ "$(pcg status --porcelain | sha_stdin)" = "$t0" ] && ok "pr check components: the product tree is untouched" || bad "pr check components: the product tree changed: $(pcg status --porcelain)"

# ---------------------------------------------------------------------------
echo "== Test 77: the component record (P144) -- in a multi-repo host (mono: api/ and web/ with build files, root files, docs/, deploy/api/; rootc: a root build file beside api/; plain: none) pr components proposes api (with deploy/api/) and web, root shared, recorded=none; --record writes one entry and check passes; a second run says confirmed and the same; an operator-edited record stands, unchanged on disk; a bare folder is stored with its / and reads as the proposal (also from an older record); pr check reads the record: api plus web crosses (warn, exit 0), the title scope (from --title only) warns on feat(web) for an api-only diff and feat with no scope, never on feat(api), docs(web) on a shared-only diff or an unparsed title; a root component's root-only diff draws neither warning and api plus root crosses; a repo with no record prints today's lines; the key survives repo convention --confirm and pr rules and project_facts carries it; bad paths and names and an empty list are refused with nothing written, and a hand-broken record is a check error while next still runs and pr check falls back; a single-repo host's record is repo null, passes check and drives the same warnings =="
newtmp PCX; CH="$PCX/host"; MK="$CH/.sikstack/.agentic-nested.json"
cw() { ( cd "$CH" && python3 "$ENG" "$@" ); }
# cxb <repo dir> <branch> <message> <file>...: a branch off main appending a line to each file, then back on main
cxb() { local d=$1 b=$2 m=$3; shift 3
  { git -C "$d" switch -qc "$b" && for f in "$@"; do mkdir -p "$(dirname "$d/$f")" && echo "$b" >> "$d/$f"; done \
    && git -C "$d" add -- "$@" && git -C "$d" commit -qm "$m" && git -C "$d" switch -q main; } >/dev/null 2>&1 || bad "component record: branch $b in $d failed"; }
cxl() { grep -qxF -- "$2" "$PCX/$1.txt"; }
cxr() { grep -qx -- "$2" "$PCX/$1.txt"; }
cxn() { ! grep -q -- "$2" "$PCX/$1.txt"; }
mkj() { python3 -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1])).get("components"), sort_keys=True))' "$1"; }
for r in mono plain rootc; do mkdir -p "$CH/$r" && git -C "$CH/$r" init -q; done
mkdir -p "$CH/mono/api" "$CH/mono/web" "$CH/mono/docs" "$CH/mono/deploy/api" "$CH/rootc/api" "$CH/rootc/src"
printf '[project]\nname = "api"\n' > "$CH/mono/api/pyproject.toml"; printf '{}\n' > "$CH/mono/web/package.json"
for f in api/main.py web/app.ts README.md docs/guide.md deploy/api/app.yaml deploy/common.yaml; do echo base > "$CH/mono/$f"; done
echo base > "$CH/plain/plain.txt"; printf '{}\n' > "$CH/rootc/package.json"; printf '[project]\nname = "api"\n' > "$CH/rootc/api/pyproject.toml"
for f in api/main.py src/index.ts README.md; do echo base > "$CH/rootc/$f"; done
for r in mono plain rootc; do { git -C "$CH/$r" add -A && git -C "$CH/$r" commit -qm "chore: base"; } >/dev/null 2>&1 || bad "component record: the $r base commit failed"; done
{ git -C "$CH" init -q && git -C "$CH" commit -q --allow-empty -m "chore: start the host history" && mkhost "$CH" \
  && cw repo add mono && cw repo add plain && cw repo add rootc && cw init; } > "$PCX/setup.txt" 2>&1 || bad "component record: the host was not made -- $(tail -3 "$PCX/setup.txt")"
printf '## Summary\n\nA toy change.\n\n## Review\n\nRead it.\n\n## What is changed\n\nOne file.\n\n## Why\n\nA test.\n\n## Related issue\n\nNone.\n' > "$PCX/body.md"
# (a) propose, record, check, propose again (walkthrough line 1)
cw pr components --repo mono > "$PCX/p1.txt" 2>&1; p1=$?
cw pr components --repo mono --record > "$PCX/r1.txt" 2>&1; r1=$?
cw check > "$PCX/k1.txt" 2>&1; k1=$?
cw pr components --repo mono > "$PCX/p2.txt" 2>&1; p2=$?
J1='[{"at": "AT", "components": [{"name": "api", "paths": ["api/", "deploy/api/"]}, {"name": "web", "paths": ["web/"]}], "evidence": "api/pyproject.toml, web/package.json", "repo": "mono", "root": "shared"}]'
j1=$(mkj "$MK" | sed 's/"at": "[^"]*"/"at": "AT"/')
if [ "$p1" = 0 ] && cxl p1 'pr_components=mono components=2 api, web root=shared' && cxl p1 'component=api paths=api/, deploy/api/' \
    && cxl p1 'component=web paths=web/' && cxl p1 'shared=README.md, deploy/, docs/' && cxr p1 'recorded=none -- .* pr components --repo mono --record.*' \
    && [ "$r1" = 0 ] && [ "$j1" = "$J1" ] && [ "$k1" = 0 ] && cxl k1 'Workflow validation passed.' && cxn k1 'unknown field' \
    && [ "$p2" = 0 ] && cxr p2 'recorded=confirmed at [0-9-]\{10\} (the same as this proposal)'; then
  ok "pr components: proposes api (with deploy/api/) and web, root shared, recorded=none; --record writes one mono entry; check passes; a second run says confirmed and the same"
else bad "pr components propose/record wrong -- j1=$j1 k1=$k1 -- $(cat "$PCX/p1.txt" "$PCX/r1.txt" "$PCX/k1.txt" "$PCX/p2.txt")"; fi
# (b) the key survives the other marker writers, and the project facts carry it
jk=$(mkj "$MK")
cw repo convention --repo mono --confirm --text "type(scope): summary" --trailers allowed > "$PCX/cv.txt" 2>&1; cv=$?
cw pr rules --rule "PR headings" --choice ours > "$PCX/ru.txt" 2>&1; ru=$?
pf=$(cd "$CH" && python3 -c 'import json,sys; sys.path.insert(0, sys.argv[1]); from wf_model import project_facts; m = json.load(open(sys.argv[2])); print(project_facts(m).get("components") == m["components"] != None)' "$PLUGIN/scripts" "$MK" 2>&1)
if [ "$cv" = 0 ] && [ "$ru" = 0 ] && [ "$(mkj "$MK")" = "$jk" ] && [ "$pf" = True ]; then
  ok "the components key survives repo convention --confirm and pr rules --rule, and project_facts() carries it"
else bad "components key lost or not a project fact -- cv=$cv ru=$ru pf=$pf $(mkj "$MK") -- $(cat "$PCX/cv.txt" "$PCX/ru.txt")"; fi
# (c) an operator-edited record (web renamed svc, a path added, deploy/api/ dropped) stands
cw pr components --repo mono --record --component api=api/ --component svc=web/,deploy/web/ > "$PCX/r2.txt" 2>&1; r2=$?
s0=$(sha "$MK"); cw pr components --repo mono > "$PCX/p3.txt" 2>&1; p3=$?; s1=$(sha "$MK")
if [ "$r2" = 0 ] && cxr r2 'pr components: replaced -- mono root=shared (.*agentic-nested.json)' \
    && [ "$p3" = 0 ] && cxr p3 'recorded=confirmed at [0-9-]\{10\}, differs from this proposal: the record stands (root=shared)' \
    && cxl p3 'recorded_component=svc paths=web/, deploy/web/' && cxl p3 'recorded_component=api paths=api/' && [ "$s0" = "$s1" ]; then
  ok "an operator-edited record stands: the bare run says it differs from the proposal, shows the record and writes nothing"
else bad "an edited record did not stand -- r2=$r2 $(cat "$PCX/r2.txt" "$PCX/p3.txt")"; fi
# (c2) a bare folder is stored with its `/`, and a record written without it reads as the same proposal
cw pr components --repo mono --record --component api=api,deploy/api --component web=web > "$PCX/r4.txt" 2>&1; r4=$?
j4=$(python3 -c 'import json,sys; print([c["paths"] for r in json.load(open(sys.argv[1]))["components"] if r["repo"] == "mono" for c in r["components"]])' "$MK" 2>&1)
cw pr components --repo mono > "$PCX/p4.txt" 2>&1; p4=$?
python3 -c 'import json,sys; d = json.load(open(sys.argv[1])); [c.update(paths=[p.rstrip("/") for p in c["paths"]]) for r in d["components"] for c in r["components"]]; json.dump(d, open(sys.argv[1], "w"))' "$MK"
cw pr components --repo mono > "$PCX/p5.txt" 2>&1; p5=$?
if [ "$r4" = 0 ] && [ "$j4" = "[['api/', 'deploy/api/'], ['web/']]" ] && [ "$p4" = 0 ] && cxr p4 'recorded=confirmed at [0-9-]\{10\} (the same as this proposal)' \
    && [ "$p5" = 0 ] && cxr p5 'recorded=confirmed at [0-9-]\{10\} (the same as this proposal)'; then
  ok "--component api=api stores api/ (a tracked folder gains its /), and the bare read, also of a record without the /, says the same as the proposal"
else bad "bare folder record wrong -- r4=$r4 j4=$j4 $(cat "$PCX/r4.txt" "$PCX/p4.txt" "$PCX/p5.txt")"; fi
cw pr components --repo mono --record > "$PCX/r3.txt" 2>&1 || bad "component record: re-recording the proposal failed -- $(cat "$PCX/r3.txt")"
# (d) the record drives pr check: the crossing (walkthrough line 5) and the title scope (line 6)
cxb "$CH/mono" feat/both "feat: both" api/main.py web/app.ts
cxb "$CH/mono" feat/api "feat(api): add g" api/main.py deploy/api/app.yaml
cxb "$CH/mono" feat/docs "docs: the guide" docs/guide.md README.md deploy/common.yaml
cxc() { local n=$1; shift; cw pr check --body "$PCX/body.md" "$@" > "$PCX/$n.txt" 2>&1; eval "rc_$n=$?"; }
cxc both --repo mono --branch feat/both
cxc aweb --repo mono --branch feat/api --title "feat(web): add g"
cxc aapi --repo mono --branch feat/api --title "feat(api): add g"
cxc anone --repo mono --branch feat/api --title "feat: add g"
cxc aplain --repo mono --branch feat/api --title "Add g"
cxc dweb --repo mono --branch feat/docs --title "docs(web): the guide"
CW2='component_warn=2 components in one branch: consider one branch per component (DECOMP can plan them)'
if [ "$rc_both" = 0 ] && cxl both 'repo=mono components=2 api, web' && cxl both "repo=mono $CW2" && cxr both 'repo=mono component_record=confirmed at .* root=shared' && cxl both 'pr_check=warn'; then
  ok "pr check with a record: a branch touching api/ and web/ prints components=2 api, web and the crossing warning, warn and exit 0"
else bad "pr check crossing from the record wrong (rc=$rc_both) -- $(cat "$PCX/both.txt")"; fi
if [ "$rc_aweb" = 0 ] && cxl aweb 'repo=mono components=1 api' && cxn aweb 'component_warn' \
    && cxl aweb "repo=mono scope_warn=the title's scope names web, which the diff does not touch; leaves out api, which it touches (the title from --title)" && cxl aweb 'pr_check=warn' \
    && [ "$rc_aapi" = 0 ] && cxl aapi 'repo=mono scope=ok (the title from --title)' && cxn aapi 'scope_warn' && cxl aapi 'pr_check=pass' \
    && [ "$rc_anone" = 0 ] && cxl anone "repo=mono scope_warn=the title's scope leaves out api, which it touches (the title from --title)" && cxl anone 'pr_check=warn' \
    && [ "$rc_aplain" = 0 ] && cxn aplain 'scope' && cxl aplain 'pr_check=pass' \
    && [ "$rc_dweb" = 0 ] && cxl dweb 'repo=mono components=0' && cxn dweb 'scope' && cxn dweb 'component_warn' && cxl dweb 'pr_check=pass'; then
  ok "title scope: feat(web) on an api-only branch and feat with no scope warn (exit 0); feat(api), an unparsed title and docs(web) on a shared-only branch draw none"
else bad "title scope wrong -- $(cat "$PCX/aweb.txt" "$PCX/aapi.txt" "$PCX/anone.txt" "$PCX/aplain.txt" "$PCX/dweb.txt")"; fi
# on the phase route the title comes from --title only: a recorded branch with none prints no scope line
{ cw phase new --phase P1 --name "Components" --objective toy && git -C "$CH/mono" switch -q feat/api && cw pr branch P1 --repo mono --name feat/api \
  && git -C "$CH/mono" switch -q main; } > "$PCX/pv-setup.txt" 2>&1 || bad "component record: the phase setup failed -- $(tail -3 "$PCX/pv-setup.txt")"
cw pr check P1 --repo mono > "$PCX/pv1.txt" 2>&1; pv1=$?
cw pr check P1 --repo mono --title "feat(web): add g" > "$PCX/pv2.txt" 2>&1; pv2=$?
if [ "$pv1" = 0 ] && cxl pv1 'repo=mono components=1 api' && cxn pv1 'scope' \
    && [ "$pv2" = 0 ] && cxl pv2 "repo=mono scope_warn=the title's scope names web, which the diff does not touch; leaves out api, which it touches (the title from --title)"; then
  ok "title scope on the phase route: no --title draws no scope line, and --title feat(web) on the recorded api branch warns"
else bad "title scope on the phase route wrong -- $(cat "$PCX/pv1.txt" "$PCX/pv2.txt")"; fi
# (e) a repo whose root is a component, and a repo with no record (walkthrough line 7: today's lines)
cw pr components --repo rootc > "$PCX/rc.txt" 2>&1; cw pr components --repo rootc --record > /dev/null 2>&1
cxb "$CH/rootc" feat/root "chore: root" README.md src/index.ts
cxb "$CH/rootc" feat/mix "feat: mix" api/main.py README.md
cxc root --repo rootc --branch feat/root --title "feat(api): x"
cxc mix --repo rootc --branch feat/mix
cxb "$CH/plain" feat/p "feat: p" plain.txt
cxc plain --repo plain --branch feat/p --title "feat(web): x"
if cxl rc 'pr_components=rootc components=1 api root=component' && cxl rc 'shared=README.md, package.json, src/' \
    && [ "$rc_root" = 0 ] && cxl root 'repo=rootc components=1 root' && cxn root 'component_warn' && cxn root 'scope' && cxl root 'pr_check=pass' \
    && [ "$rc_mix" = 0 ] && cxl mix 'repo=rootc components=2 api, root' && cxl mix "repo=rootc $CW2" && cxl mix 'pr_check=warn' \
    && [ "$rc_plain" = 0 ] && cxl plain 'repo=plain components=0' && cxn plain 'component_record' && cxn plain 'scope' && cxl plain 'pr_check=pass'; then
  ok "a root component: a root-only diff draws neither warning, api plus a root file crosses; a repo with no record prints today's lines"
else bad "root component / no record wrong -- $(cat "$PCX/rc.txt" "$PCX/root.txt" "$PCX/mix.txt" "$PCX/plain.txt")"; fi
# (f) the threat model: bad paths and names are refused, nothing written; a hand-broken record is a check error only
s0=$(sha "$MK"); refused=""
for spec in "a b=api/" "api=../x/" "api=/abs/" "api=" "api" "a=api/|b=api/"; do
  cargs=(); IFS='|' read -ra parts <<< "$spec"; for c in "${parts[@]}"; do cargs+=(--component "$c"); done
  out=$(cw pr components --repo mono --record "${cargs[@]}" 2>&1); rc=$?
  { [ "$rc" != 0 ] && printf '%s\n' "$out" | grep -q 'nothing was written'; } || refused="$refused [$spec: rc=$rc $out]"
done
out=$(cw pr components --repo plain --record 2>&1); rc=$?
{ [ "$rc" != 0 ] && printf '%s\n' "$out" | grep -q 'components is empty (a repo with no component folder is one component' && printf '%s\n' "$out" | grep -q 'nothing was written'; } || refused="$refused [plain empty: rc=$rc $out]"
cp "$MK" "$PCX/marker.bak"
python3 -c 'import json,sys; d = json.load(open(sys.argv[1])); d["components"][0]["components"][0]["paths"] = ["../x"]; json.dump(d, open(sys.argv[1], "w"))' "$MK"
cw check --no-rebuild > "$PCX/k2.txt" 2>&1; k2=$?; cw next > /dev/null 2>&1; nx=$?
cxc fall --repo mono --branch feat/both
cp "$PCX/marker.bak" "$MK"
if [ -z "$refused" ] && [ "$s0" = "$(sha "$PCX/marker.bak")" ] && [ "$k2" = 1 ] && grep -q "components\[0\].components\[0\].paths: '../x' holds" "$PCX/k2.txt" && [ "$nx" = 0 ] \
    && cxl fall 'repo=mono components=2 api, web' && cxn fall 'component_record'; then
  ok "bad names and paths (a space, .., absolute, empty, none, a repeat) and an empty component list are refused with nothing written; a hand-broken record fails check, next still runs, pr check falls back"
else bad "record refusals wrong -- $refused k2=$k2 nx=$nx $(cat "$PCX/k2.txt" "$PCX/fall.txt")"; fi
# (g) a single-repo host's record is repo null (walkthrough line 8)
SH="$PCX/single"; sw() { ( cd "$SH" && python3 "$ENG" "$@" ); }
mkdir -p "$SH/api" "$SH/web" && git -C "$SH" init -q && printf '[project]\nname = "api"\n' > "$SH/api/pyproject.toml" && printf '{}\n' > "$SH/web/package.json"
echo base > "$SH/api/main.py"; echo base > "$SH/web/app.ts"
{ git -C "$SH" add -A && git -C "$SH" commit -qm "chore: base" && mkhost "$SH"; } > "$PCX/s-setup.txt" 2>&1 || bad "component record: the single-repo host was not made"
sw pr components --record > "$PCX/s-r.txt" 2>&1; sr=$?
sw check > "$PCX/s-k.txt" 2>&1; sk=$?
cxb "$SH" feat/both "feat: both" api/main.py web/app.ts
cxb "$SH" feat/api "feat(api): a" api/main.py
( cd "$SH" && python3 "$ENG" pr check --body "$PCX/body.md" --branch feat/both ) > "$PCX/s-both.txt" 2>&1; sb=$?
( cd "$SH" && python3 "$ENG" pr check --body "$PCX/body.md" --branch feat/api --title "feat(web): a" ) > "$PCX/s-api.txt" 2>&1; sa=$?
sj=$(python3 -c 'import json,sys; r = json.load(open(sys.argv[1]))["components"]; print(len(r), r[0]["repo"], r[0]["root"], [c["name"] for c in r[0]["components"]])' "$SH/.sikstack/.agentic-nested.json" 2>&1)
if [ "$sr" = 0 ] && [ "$sj" = "1 None shared ['api', 'web']" ] && [ "$sk" = 0 ] && cxl s-k 'Workflow validation passed.' \
    && [ "$sb" = 0 ] && cxl s-both 'components=2 api, web' && cxl s-both "$CW2" && cxl s-both 'pr_check=warn' \
    && [ "$sa" = 0 ] && cxl s-api "scope_warn=the title's scope names web, which the diff does not touch; leaves out api, which it touches (the title from --title)"; then
  ok "a single-repo host's record is repo null: check passes, and it drives the crossing and the title scope"
else bad "single-repo host record wrong -- sj=$sj sk=$sk $(cat "$PCX/s-r.txt" "$PCX/s-k.txt" "$PCX/s-both.txt" "$PCX/s-api.txt")"; fi
