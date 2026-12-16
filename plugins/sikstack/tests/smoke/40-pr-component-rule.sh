# tests/smoke/40-pr-component-rule.sh: a team's one-component rule (P150) -- the strict component record, pr check's
# component_fail=, pr carve's crossing= and shared_lowest= advice lines, its strict stop and --split, and the pr skill's
# rewrite of a crossing commit (skills/pr/reference/stack.md, run as written). Test 78b.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 78b: the strict component record (P150) -- a multi-repo host (mono: api/, web/, docs/, README.md, workflows/export.json; recorded api, web and the single-file wf) and a working branch of four commits ((a) feat(api) on api/ and web/ with a body and a Signed-off-by: trailer, (b) docs on docs/, (c) docs(web) on docs/, (d) feat(web) on api/ and README.md): without strict pr carve exits 0 with crossing= lines for (a) and (d), each naming every component's files, and a shared_lowest= line for (b) only, and pr check warns; --record --strict adds only strict: true (kept by a re-record, removed by --no-strict, only true validates) and shows on recorded= and component_record=; without --component or --root a strict toggle keeps the components and root, --evidence replacing only evidence, while --component, --root or no record re-record; under strict pr check fails the crossing branch naming pr carve, a one-component branch with a scope mismatch only warns, pr carve stops naming (a) and (d) with every ref and phase.json unchanged, and --split carves the same route, carved, tree_equal and pr_branch lines and tips as without strict; the skill's rewrite script, read whole from stack.md, filled with each part's files and subject from the crossing= lines (a ' written '\'') and run by one bash call under commit.cleanup=strip in a dirty checkout (an unstaged edit, a staged one, an untracked file), keeps each part's body (# lines included) and trailers, the tree byte-identical and every checkout file and status as they were, and the carve then exits 0 with no crossing line, each carved branch passing the rule; an ignored api/.env the range adds and a later commit untracks keeps the operator's copy; a fill that does not parse runs nothing and adds no worktree, and a mistyped path, a dropped part, a conflicted cherry-pick, a rejecting or a formatter pre-commit hook (each also under status.showUntrackedFiles=no with an untracked file) exit non-zero after printing the old tip and its scratch checkout, the checkout's HEAD, branch, files and status untouched, and the printed git worktree remove --force leaves one worktree; a single-file component routes by longest prefix and is one component, and pr check <P> names that phase in component_fail=; a base merge whose own edits cross prints the advice line and never stops =="
newtmp SRT; SRT=$(cd "$SRT" && pwd -P); SH="$SRT/host"; SM="$SH/mono"; SMK="$SH/.sikstack/.agentic-nested.json"
srw() { ( cd "$SH" && python3 "$ENG" "$@" ); }
smg() { git -C "$SM" "$@"; }
# src <message> <file>=<line>...: append <line> to each file, then commit
src() { local m=$1; shift; local a
  for a in "$@"; do mkdir -p "$(dirname "$SM/${a%%=*}")" && echo "${a#*=}" >> "$SM/${a%%=*}" && smg add -- "${a%%=*}"; done
  smg commit -qm "$m" >/dev/null 2>&1 || bad "strict: commit '$m' failed"; }
srl() { grep -qxF -- "$2" "$SRT/$1.txt"; }
srr() { grep -q -- "$2" "$SRT/$1.txt"; }
srn() { ! grep -q -- "$2" "$SRT/$1.txt"; }
srefs() { smg for-each-ref --format='%(refname) %(objectname)' refs/heads | sha_stdin; }
srec() { python3 -c 'import json,sys; r = [r for r in json.load(open(sys.argv[1]))["components"] if r["repo"] == "mono"][0]; r.pop("at"); print(json.dumps(r, sort_keys=True))' "$SMK"; }
skeep() { grep -E '^(route|carved|tree_equal|pr_branch)=' "$SRT/$1.txt"; }
stips() { smg rev-parse feat/p1-api feat/p1-web | tr '\n' ' '; }
SPJ="$SH/.sikstack/works/phases/active/P1/phase.json"
mkdir -p "$SM" && git -C "$SM" init -q -b main && smg config user.email smoke@example.invalid && smg config user.name smoke
mkdir -p "$SM/api" "$SM/web" "$SM/docs" "$SM/workflows"
printf '[project]\nname = "api"\n' > "$SM/api/pyproject.toml"; printf '{}\n' > "$SM/web/package.json"
for f in api/main.py web/app.ts docs/guide.md README.md workflows/export.json workflows/other.json; do echo base > "$SM/$f"; done; echo .env > "$SM/.gitignore"
{ smg add -A && smg commit -qm "chore: base"; } >/dev/null 2>&1 || bad "strict: the base commit failed"
{ git -C "$SH" init -q && git -C "$SH" commit -q --allow-empty -m "chore: start the host history" && mkhost "$SH" \
  && git -C "$SH/.sikstack" config user.email smoke@example.invalid && git -C "$SH/.sikstack" config user.name smoke \
  && srw repo add mono && srw init \
  && srw pr components --repo mono --record --component api=api/ --component web=web/ --component wf=workflows/export.json \
  && for p in P1 P2 P3; do srw phase new --phase $p --name "strict $p" --objective toy || exit 1; done; } > "$SRT/setup.txt" 2>&1 \
  || bad "strict: the host was not made -- $(tail -3 "$SRT/setup.txt")"
printf '## Summary\n\nA toy change.\n\n## Review\n\nRead it.\n\n## What is changed\n\nOne file.\n\n## Why\n\nA test.\n\n## Related issue\n\nNone.\n' > "$SRT/body.md"
R0=$(srec)
smg switch -qc feat/p1
src "feat(api): add x to both"$'\n\n# Why\nBoth sides need x.\n\nSigned-off-by: smoke <smoke@example.invalid>' api/main.py=x web/app.ts=x
src "docs: extend the guide" docs/guide.md=more
src "docs(web): add the web guide"$'\n\n#12 asked for it' docs/web.md=web
src "feat(web): don't call y from the readme" api/main.py=y README.md=y
SA=$(smg rev-parse --short=7 HEAD~3); SB=$(smg rev-parse --short=7 HEAD~2); SC=$(smg rev-parse --short=7 HEAD~1); SD=$(smg rev-parse --short=7 HEAD)
# (1) without strict: the advice lines, nothing else new; pr check warns
cp "$SPJ" "$SRT/pj1.bak"; sr0=$(srefs)
srw pr carve P1 --repo mono > "$SRT/c1.txt" 2>&1; c1=$?; T1=$(stips)
srw pr check --body "$SRT/body.md" --repo mono --branch feat/p1 > "$SRT/k1.txt" 2>&1; k1=$?
if [ "$c1" = 0 ] && srl c1 "route=$SA feat(api): add x to both -> api, web (split by path)" && srl c1 "route=$SB docs: extend the guide -> api (shared, lowest)" \
    && srl c1 "route=$SC docs(web): add the web guide -> web (shared, scope)" && srl c1 "route=$SD feat(web): don't call y from the readme -> api, web (split by path)" \
    && srl c1 "crossing=$SA feat(api): add x to both -> api, web: one commit touching 2 components, so its message is copied onto each part -- api: api/main.py | web: web/app.ts" \
    && srl c1 "crossing=$SD feat(web): don't call y from the readme -> api, web: one commit touching 2 components, so its message is copied onto each part -- api: api/main.py | web: README.md" \
    && srl c1 "shared_lowest=$SB docs: extend the guide -> api: it touches only shared files and its scope names no component, so it went to the lowest one" \
    && [ "$(grep -c '^crossing=' "$SRT/c1.txt")" = 2 ] && [ "$(grep -c '^shared_lowest=' "$SRT/c1.txt")" = 1 ] && srr c1 '^tree_equal=yes' \
    && [ "$k1" = 0 ] && srl k1 'repo=mono component_warn=2 components in one branch: consider one branch per component (DECOMP can plan them)' \
    && srn k1 'component_fail' && srr k1 '^repo=mono component_record=confirmed at [0-9-]\{10\} root=shared$' && srl k1 'pr_check=warn'; then
  ok "without strict: carve exits 0, crossing= for (a) and (d) naming each component's files ((d)'s shared README.md on web), shared_lowest= for (b) only, none for (c); pr check warns (exit 0)"
else bad "strict (1) wrong (c=$c1 k=$k1) -- $(cat "$SRT/c1.txt" "$SRT/k1.txt")"; fi
smg branch -qD feat/p1-api feat/p1-web; cp "$SRT/pj1.bak" "$SPJ"
[ "$(srefs)" = "$sr0" ] || bad "strict (1): the undo left refs behind"
# (2) the opt-in: --strict adds only the key, a re-record keeps it, --no-strict removes it, only true validates
srw pr components --repo mono --record --strict > "$SRT/r1.txt" 2>&1; r1=$?; R1=$(srec)
srw check > "$SRT/v1.txt" 2>&1; v1=$?
srw pr components --repo mono > "$SRT/b1.txt" 2>&1; b1=$?
srw pr components --repo mono --record --component api=api/ --component web=web/ --component wf=workflows/export.json > "$SRT/r2.txt" 2>&1; r2=$?; R2=$(srec)
srw pr components --repo mono --record --no-strict > "$SRT/r3.txt" 2>&1; r3=$?; R3=$(srec)
srw pr components --repo mono > "$SRT/b3.txt" 2>&1
srw pr components --repo mono --strict > "$SRT/b4.txt" 2>&1; b4=$?
python3 -c 'import json,sys; d = json.load(open(sys.argv[1])); d["components"][0]["strict"] = False; json.dump(d, open(sys.argv[1], "w"), indent=2)' "$SMK"
srw check --no-rebuild > "$SRT/v2.txt" 2>&1; v2=$?
python3 -c 'import json,sys; d = json.load(open(sys.argv[1])); d["components"][0].pop("strict"); json.dump(d, open(sys.argv[1], "w"), indent=2)' "$SMK"
srw pr components --repo mono --record --strict > "$SRT/r4.txt" 2>&1; r4=$?
if [ "$r1" = 0 ] && [ "$R1" = "$(python3 -c 'import json,sys; r = json.loads(sys.argv[1]); r["strict"] = True; print(json.dumps(r, sort_keys=True))' "$R0")" ] \
    && srr r1 '^pr components: strict on -- mono root=shared strict, its components and root kept (' && [ "$v1" = 0 ] && srl v1 'Workflow validation passed.' \
    && [ "$b1" = 0 ] && srr b1 '^recorded=confirmed at [0-9-]\{10\} strict, differs from this proposal: the record stands (root=shared)$' \
    && srl b1 'recorded_component=wf paths=workflows/export.json' \
    && [ "$r2" = 0 ] && [ "$R2" = "$R1" ] && [ "$r3" = 0 ] && [ "$R3" = "$R0" ] && srr r3 '^pr components: strict off -- mono root=shared, its components and root kept (' && srn b3 ' strict' \
    && [ "$b4" != 0 ] && srr b4 'belong to --record' && [ "$v2" != 0 ] && srr v2 "components\[0\].strict False must be true" && [ "$r4" = 0 ]; then
  ok "--record --strict adds only strict: true (the single-file wf kept), check passes, recorded= says strict; a re-record keeps it, --no-strict removes the key; strict: false fails check; --strict without --record is refused"
else bad "strict (2) wrong (r1=$r1 v1=$v1 b1=$b1 r2=$r2 r3=$r3 b4=$b4 v2=$v2 r4=$r4) R0=$R0 R1=$R1 R2=$R2 R3=$R3 -- $(cat "$SRT/r1.txt" "$SRT/b1.txt" "$SRT/r3.txt" "$SRT/b4.txt" "$SRT/v2.txt" | tail -20)"; fi
# (2b) the toggle matrix: without --component or --root, --strict / --no-strict keep the components and root (--evidence
# replaces only evidence); --component, --root or no record re-record; a bare --record is 0.58.0's (strict kept)
ssum() { python3 -c 'import json,sys; r = [r for r in json.load(open(sys.argv[1])).get("components", []) if r["repo"] == "mono"]
print("none" if not r else "%s %s strict=%s evidence=%s" % (r[0]["root"], " ".join(c["name"] + "=" + "+".join(c["paths"]) for c in r[0]["components"]), r[0].get("strict"), r[0]["evidence"]))' "$SMK"; }
sedit() { python3 -c 'import json,sys; d = json.load(open(sys.argv[1])); exec(sys.argv[2]); json.dump(d, open(sys.argv[1], "w"), indent=2)' "$SMK" "$1"; }
SHAND="shared api=api/ web=web/ wf=workflows/export.json"; SPROP="shared api=api/ web=web/"
sm() { local n=$1; shift; srw pr components --repo mono --record "$@" > "$SRT/m$n.txt" 2>&1 || echo "m$n exit $?" >> "$SRT/mx.txt"; echo "$(ssum)" > "$SRT/s$n.txt"; }
: > "$SRT/mx.txt"
sedit 'd["components"][0]["at"] = "2020-01-01T00:00:00+00:00"'
sm 1 --strict; MAT1=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["components"][0]["at"])' "$SMK")
sm 2 --no-strict
sm 3 --strict --evidence "CONTRIBUTING.md: one component per PR"
sm 4 --no-strict --evidence "the team dropped it"
sm 5 --strict --component api=api/ --component web=web/
sm 6 --strict --root component
sedit 'd.pop("components")'; sm 7 --strict
srw pr components --repo mono --record --component api=api/ --component web=web/ --component wf=workflows/export.json >> "$SRT/mx.txt" 2>&1
sm 8 --evidence "a plain re-record"
srw pr components --repo mono --record --component api=api/ --component web=web/ --component wf=workflows/export.json >> "$SRT/mx.txt" 2>&1
smat() { [ "$(cat "$SRT/s$1.txt")" = "$2" ] && srr "m$1" "$3"; }
if ! grep -q exit "$SRT/mx.txt" && [ "$MAT1" != "2020-01-01T00:00:00+00:00" ] \
    && smat 1 "$SHAND strict=True evidence=the operator's components" '^pr components: strict on -- mono root=shared strict, its components and root kept (' \
    && smat 2 "$SHAND strict=None evidence=the operator's components" '^pr components: strict off -- mono root=shared, its components and root kept (' \
    && smat 3 "$SHAND strict=True evidence=CONTRIBUTING.md: one component per PR" '^pr components: strict on -- mono root=shared strict, its components and root kept, evidence replaced (' \
    && smat 4 "$SHAND strict=None evidence=the team dropped it" '^pr components: strict off -- mono root=shared, its components and root kept, evidence replaced (' \
    && smat 5 "$SPROP strict=True evidence=the operator's components" '^pr components: replaced -- mono root=shared strict (' \
    && smat 6 "component api=api/ web=web/ strict=True evidence=api/pyproject.toml, web/package.json" '^pr components: replaced -- mono root=component strict (' \
    && smat 7 "$SPROP strict=True evidence=api/pyproject.toml, web/package.json" '^pr components: recorded -- mono root=shared strict (' \
    && smat 8 "$SPROP strict=True evidence=a plain re-record" '^pr components: replaced -- mono root=shared strict (' \
    && [ "$(srec)" = "$R1" ]; then
  ok "the toggle matrix: --strict / --no-strict, each with --evidence, keep the hand-given components (wf) and root and say so (at updated, evidence replaced only when given); --component, --root and no record re-record with strict on; a bare --record re-records from the proposal and keeps strict"
else bad "strict (2b) wrong (at=$MAT1) -- $(cat "$SRT/mx.txt"; for n in 1 2 3 4 5 6 7 8; do echo "m$n: $(cat "$SRT/s$n.txt") / $(head -1 "$SRT/m$n.txt")"; done)"; fi
# (3) under strict pr check fails the crossing branch; one component plus shared files with a scope mismatch only warns
smg switch -qc feat/one main; src "feat(web): a web change" web/app.ts=one README.md=one; smg switch -q feat/p1
srw pr check --body "$SRT/body.md" --repo mono --branch feat/p1 > "$SRT/k2.txt" 2>&1; k2=$?
srw pr check --body "$SRT/body.md" --repo mono --branch feat/one --title "feat(api): a web change" > "$SRT/k3.txt" 2>&1; k3=$?
if [ "$k2" = 1 ] && srl k2 'repo=mono component_fail=2 components in one branch (api, web), and this repo'"'"'s record is strict (one component per PR): carve it into one branch per component (sikstack pr carve <P> --repo mono; pr skill: reference/stack.md)' \
    && srr k2 '^repo=mono component_record=confirmed at [0-9-]\{10\} root=shared strict$' && srn k2 'component_warn' && srl k2 'pr_check=fail' \
    && [ "$k3" = 0 ] && srl k3 'repo=mono components=1 web' && srn k3 'component_fail' && srr k3 '^repo=mono scope_warn=' && srl k3 'pr_check=warn'; then
  ok "under strict: pr check fails a branch touching api and web (component_fail= naming pr carve, exit 1); one component plus shared files passes the rule and scope_warn= stays a warning"
else bad "strict (3) wrong (k2=$k2 k3=$k3) -- $(cat "$SRT/k2.txt" "$SRT/k3.txt")"; fi
# (4) under strict pr carve stops naming (a) and (d), writing nothing; --split carves as without strict
sr1=$(srefs); sp1=$(sha "$SPJ")
srw pr carve P1 --repo mono > "$SRT/c2.txt" 2>&1; c2=$?; sr2=$(srefs); sp2=$(sha "$SPJ")
srw pr carve P1 --repo mono --split > "$SRT/c3.txt" 2>&1; c3=$?; T3=$(stips)
if [ "$c2" = 1 ] && srl c2 "route=$SA feat(api): add x to both -> api, web (split by path)" \
    && srr c2 "^carve=stop mono's component record is strict (one component per PR), and 2 commit(s) touch more than one: $SA feat(api): add x to both (api, web); $SD feat(web): don't call y from the readme (api, web) -- .*(pr skill: reference/stack.md, \"Rewrite a crossing commit\").*sikstack pr carve P1 --repo mono --split.*(nothing was written)$" \
    && [ "$sr2" = "$sr1" ] && [ "$sp2" = "$sp1" ] && srn c2 '^carved=' \
    && [ "$c3" = 0 ] && [ "$(skeep c3)" = "$(skeep c1)" ] && [ "$T3" = "$T1" ] && [ "$(grep -c '^crossing=' "$SRT/c3.txt")" = 2 ]; then
  ok "under strict: carve stops naming (a) and (d) with their components, the skill's rewrite and --split, every ref and phase.json unchanged; --split carves the same route/carved/tree_equal/pr_branch lines and tips as without strict"
else bad "strict (4) wrong (c2=$c2 c3=$c3 T1=$T1 T3=$T3) -- $(cat "$SRT/c2.txt" "$SRT/c3.txt")"; fi
smg branch -qD feat/p1-api feat/p1-web; cp "$SRT/pj1.bak" "$SPJ"
# (5) the pr skill's rewrite (reference/stack.md, "Rewrite a crossing commit"), run as written on the unpushed branch
# under commit.cleanup=strip: the doc's whole script, filled only where it says (X, and one case arm per crossing= line
# of the strict stop: each part's subject, a ' written '\'' as the doc says, and its files as the line gives them),
# written to a file and run by one plain bash call. It works in a scratch worktree and never touches the checkout: a
# fill that does not parse (a raw ' in (d)'s subject, a stray ") runs nothing; a mistyped path, a dropped part, a
# rejecting or a formatter pre-commit hook and a conflicted cherry-pick exit non-zero with the checkout as it was, each
# from a clean tree and again under status.showUntrackedFiles=no with an untracked notes.txt, and the printed cleanup
# removes the scratch worktree; an ignored file the range adds then untracks (C01) and a dirty checkout keep every byte
SDOC="$PLUGIN/skills/pr/reference/stack.md"
RCP=$(awk '/[*][*]Rewrite a crossing commit[*][*]/ { f = 1 } f && /^```bash$/ { b = 1; next } b && /^```$/ { exit } b' "$SDOC")
{ [ "$(printf '%s\n' "$RCP" | grep -c -e 'X=<' -e 'cd <')" = 2 ] && printf '%s\n' "$RCP" | grep -q '# <sha>[*])'; } || bad "strict (5): stack.md's rewrite script was not found -- $RCP"
# sarms <commit:component to drop> <esc|raw>: the case arms the crossing= lines give, one part per component in the
# line's order, a ' in the subject written '\'' (esc) or left raw
sarms() { local line C s rest part k t; grep '^crossing=' "$SRT/c2.txt" | while IFS= read -r line; do
    C=${line#crossing=}; C=${C%% *}; s=${line#crossing=* }; s=${s%% -> *}; rest=${line##* -- }; echo "    $C*)"
    while [ -n "$rest" ]; do
      part=${rest%% | *}; if [ "$part" = "$rest" ]; then rest=; else rest=${rest#* | }; fi
      k=${part%%: *}; t="${s%%[(:]*}($k): ${s#*: }"; [ "$2" = raw ] || t=$(printf '%s' "$t" | sed "s/'/'\\\\''/g")
      [ "$C:$k" = "$1" ] || echo "      part \"\$C\" '$t' ${part#*: }"
    done; echo "      ;;"; done; }
sfill() { local l; printf '%s\n' "$RCP" | while IFS= read -r l; do
    case $l in *'cd <'*) echo "cd '$SM'" ;; *'X=<'*) echo "X=$SA" ;; *'# <sha>*)'*) sarms "$1" "$2" ;; *) printf '%s\n' "$l" ;; esac; done > "$3"; }
sfill "" esc "$SRT/rw.sh"; sfill "$SA:web" esc "$SRT/rw-drop.sh"; sfill "" raw "$SRT/rw-quote.sh"
sed "s/'feat(api): add x to both'/\"feat(api): add x to both'/" "$SRT/rw.sh" > "$SRT/rw-dq.sh"
sed 's# web/app.ts$# web/apps.ts#' "$SRT/rw.sh" > "$SRT/rw-path.sh"
for f in hook fmt env; do cp "$SRT/rw.sh" "$SRT/rw-$f.sh"; done
smg config commit.cleanup strip; w0=$(smg rev-parse HEAD)
# srun <fill>: run it, then (after a non-zero exit) the cleanup its first line prints. <fill>.res holds <exit> <HEAD,
# branch and checkout files as before the run: same, else moved> <the checkout's files and status (untracked and
# ignored ones included) as before: same, else changed> <the first line is the old tip and its scratch checkout: first,
# else -> <the cleanup's exit, - if none ran> <a cherry-pick in the checkout: pick, else -> <worktrees listed after>
# <the scratch folder: gone, left, - if none printed>
sfiles() { ( cd "$SM" && find . -path ./.git -prune -o -type f -print | LC_ALL=C sort | xargs cksum ); }
sst() { smg status --porcelain --untracked-files=all --ignored; sfiles; }
sco() { smg rev-parse HEAD; smg symbolic-ref -q HEAD; sst; }
spk() { if [ -e "$SM/.git/CHERRY_PICK_HEAD" ]; then echo pick; else echo -; fi; }
srun() { local rc h0 c0 s0 co st tmp cmd fl=- rr=- gone=-
  h0=$(smg rev-parse HEAD); c0=$(sco); s0=$(sst)
  bash "$SRT/$1.sh" > "$SRT/$1.txt" 2>&1; rc=$?
  if [ "$(sco)" = "$c0" ]; then co=same; else co=moved; fi; if [ "$(sst)" = "$s0" ]; then st=same; else st=changed; fi
  tmp=$(sed -n '1s/^old tip: [0-9a-f]*, scratch checkout: \([^ ]*\) (.*/\1/p' "$SRT/$1.txt")
  cmd="git -C $SM worktree remove --force $tmp"
  [ -n "$tmp" ] && [ "$(head -1 "$SRT/$1.txt")" = "old tip: $h0, scratch checkout: $tmp (after any non-zero exit: $cmd)" ] && fl=first
  [ "$fl" = - ] || [ "$rc" = 0 ] || { $cmd >> "$SRT/$1.txt" 2>&1; rr=$?; }
  [ -z "$tmp" ] || { if [ -e "$tmp" ]; then gone=left; else gone=gone; fi; }
  echo "$rc $co $st $fl $rr $(spk) $(smg worktree list | wc -l | tr -d ' ') $gone" > "$SRT/$1.res"; }
sres() { grep -qx -- "$2" "$SRT/$1.res"; }
# sstop <fill>: exited non-zero after printing the old tip and its scratch checkout first, the checkout untouched (HEAD,
# branch, files, status), and the printed cleanup exited 0 leaving one worktree and no scratch folder
sstop() { sres "$1" "[1-9][0-9]* same same first 0 - 1 gone"; }
for f in rw-quote rw-dq; do srun $f; done
SHK="$SM/.git/hooks/pre-commit"
for m in "" no; do
  [ -z "$m" ] || { smg config status.showUntrackedFiles no; echo mine > "$SM/notes.txt"; }
  for f in rw-path rw-drop rw-hook rw-fmt; do
    case $f in
      rw-hook) printf '#!/bin/sh\nexit 1\n' > "$SHK" ;;
      rw-fmt) printf '#!/bin/sh\ngit diff --cached --quiet -- README.md && exit 0\necho formatted >> README.md\nexit 1\n' > "$SHK" ;;
    esac; [ -e "$SHK" ] && chmod +x "$SHK"
    [ -z "$m" ] || cp "$SRT/$f.sh" "$SRT/$f$m.sh"; srun "$f$m"; rm -f "$SHK"
  done
  # a conflict: a dropped part whose file a later, only cherry-picked commit changes
  smg switch -qc feat/p1-stop; src "feat(web): extend the app" web/app.ts=e
  cp "$SRT/rw-drop.sh" "$SRT/rw-pick$m.sh"; srun "rw-pick$m"; smg switch -q feat/p1; smg branch -qD feat/p1-stop
done
snotes=$(cat "$SM/notes.txt"); rm -f "$SM/notes.txt"; smg config --unset status.showUntrackedFiles
# (5f) C01: a commit force-adds the ignored api/.env (the base's .gitignore: .env), a later one untracks it; the
# operator's live copy is ignored
smg switch -qc feat/p1-env; echo TOKEN=committed > "$SM/api/.env"
{ smg add -f api/.env && smg commit -qm "chore: add the api env" && smg rm -q --cached api/.env && smg commit -qm "chore: untrack the api env"; } >/dev/null 2>&1 || bad "strict (5f): the env commits failed"
printf 'TOKEN=operators-live-value\n' > "$SM/api/.env"; e0=$(smg rev-parse HEAD); srun rw-env
senv=$(cat "$SM/api/.env" 2>&1); esubs=$(smg log --format=%s main..HEAD | tr '\n' '|'); etree=$(smg rev-parse HEAD^{tree} "$e0^{tree}" | uniq | wc -l | tr -d ' ')
smg switch -q feat/p1; rm -f "$SM/api/.env"; smg branch -qD feat/p1-env
SRULE='Any non-zero exit: the checkout and its branch were never touched; run the printed `git worktree remove --force <tmp>` and report the branch unchanged, with the script'"'"'s output.'
if sres rw-quote "[1-9][0-9]* same same - - - 1 -" && srr rw-quote 'syntax error' && sres rw-dq "[1-9][0-9]* same same - - - 1 -" && srn rw-quote '^old tip:' && srn rw-dq '^old tip:'; then
  ok "a fill that does not parse (a raw ' in a subject, a stray \") exits non-zero having run nothing: no old-tip line, no worktree, the checkout as it was"
else bad "strict (5b) wrong: a fill that does not parse ran -- $(for f in rw-quote rw-dq; do echo "$f: $(cat "$SRT/$f.res") / $(cat "$SRT/$f.txt")"; done)"; fi
if sstop rw-path && sstop rw-drop && sstop rw-hook && sstop rw-fmt && sstop rw-pick && grep -qF -- "$SRULE" "$SDOC"; then
  ok "a mistyped path, a dropped part (a different tree), a rejecting and a formatter pre-commit hook and a conflicted cherry-pick exit non-zero after printing the old tip and its scratch checkout first; the checkout's HEAD, branch, files and status are untouched, and the printed git worktree remove --force leaves one worktree"
else bad "strict (5c) wrong (w0=$w0) -- $(for f in rw-path rw-drop rw-hook rw-fmt rw-pick; do echo "$f: $(cat "$SRT/$f.res") / $(cat "$SRT/$f.txt")"; done)"; fi
if sstop rw-pathno && sstop rw-dropno && sstop rw-hookno && sstop rw-fmtno && sstop rw-pickno && [ "$snotes" = mine ]; then
  ok "the same five under status.showUntrackedFiles=no with an untracked notes.txt: each stops with the checkout untouched, notes.txt kept"
else bad "strict (5d) wrong under status.showUntrackedFiles=no (notes=$snotes) -- $(for f in rw-pathno rw-dropno rw-hookno rw-fmtno rw-pickno; do echo "$f: $(cat "$SRT/$f.res") / $(head -3 "$SRT/$f.txt")"; done)"; fi
if sres rw-env "0 moved same first - - 1 gone" && [ "$senv" = TOKEN=operators-live-value ] && [ "$etree" = 1 ] \
    && [ "$esubs" = "chore: untrack the api env|chore: add the api env|feat(web): don't call y from the readme|feat(api): don't call y from the readme|docs(web): add the web guide|docs: extend the guide|feat(web): add x to both|feat(api): add x to both|" ]; then
  ok "an ignored api/.env the range adds and a later commit untracks: exit 0, the operator's live copy byte-identical, the branch rewritten with the old tip's tree"
else bad "strict (5f) wrong: the operator's ignored file must survive -- rw-env: $(cat "$SRT/rw-env.res") / .env=$senv / tree=$etree / $esubs / $(cat "$SRT/rw-env.txt")"; fi
# (5) the good path, from a dirty checkout: an unstaged edit, a staged one and an untracked file
echo dirty >> "$SM/README.md"; echo staged >> "$SM/docs/guide.md"; smg add docs/guide.md; echo mine > "$SM/notes.txt"
srun rw; rw=$(cut -d' ' -f1 "$SRT/rw.res"); smg config --unset commit.cleanup
sdirty=$(smg status --porcelain --untracked-files=all | tr '\n' '|'); sdtail=$(tail -1 "$SM/README.md")$(tail -1 "$SM/docs/guide.md")$(cat "$SM/notes.txt")
smg restore -q --source=HEAD --staged --worktree -- README.md docs/guide.md; rm -f "$SM/notes.txt"
srw pr carve P1 --repo mono > "$SRT/c4.txt" 2>&1; c4=$?
srw pr check P1 --repo mono --branch feat/p1-api > "$SRT/k4.txt" 2>&1
srw pr check P1 --repo mono --branch feat/p1-web > "$SRT/k5.txt" 2>&1
subs=$(smg log --format=%s main..feat/p1 | tr '\n' '|'); sbody=$(smg log -1 --format=%b "$SA"); scbody=$(smg log -1 --format=%b "$SC")
if sres rw "0 moved same first - - 1 gone" && [ "$(smg symbolic-ref HEAD)" = refs/heads/feat/p1 ] && [ "$(smg rev-parse feat/p1^{tree})" = "$(git -C "$SM" rev-parse "$SD^{tree}")" ] \
    && [ "$sdirty" = " M README.md|M  docs/guide.md|?? notes.txt|" ] && [ "$sdtail" = dirtystagedmine ] \
    && [ "$subs" = "feat(web): don't call y from the readme|feat(api): don't call y from the readme|docs(web): add the web guide|docs: extend the guide|feat(web): add x to both|feat(api): add x to both|" ] \
    && printf '%s\n' "$sbody" | grep -qx '# Why' && [ "$(smg log -1 --format=%b feat/p1~5)" = "$sbody" ] && [ "$(smg log -1 --format=%b feat/p1~4)" = "$sbody" ] \
    && [ "$(smg cat-file commit feat/p1~5 | sed '1,/^$/d' | sed 1d | cksum)" = "$(smg cat-file commit "$SA" | sed '1,/^$/d' | sed 1d | cksum)" ] \
    && printf '%s\n' "$scbody" | grep -qx '#12 asked for it' && [ "$(smg log -1 --format=%b feat/p1~2)" = "$scbody" ] \
    && [ "$(smg log -1 --format=%an feat/p1~5)" = smoke ] \
    && [ "$c4" = 0 ] && srn c4 '^crossing=' && srr c4 '^tree_equal=yes' && srl k4 'repo=mono components=1 api' && srl k5 'repo=mono components=1 web' \
    && srn k4 'component_fail' && srn k5 'component_fail'; then
  ok "the skill's rewrite script, read whole from stack.md, filled from the crossing= lines ((d)'s ' written '\\'') and run by one bash call under commit.cleanup=strip in a dirty checkout: (a) and (d) become one commit per component with their own subjects, (a)'s body (a # line and Signed-off-by: included) kept on both parts byte for byte, (c)'s # body line kept, the tree byte-identical, the unstaged edit, the staged one and the untracked file kept, no worktree left; carve then exits 0 with no crossing line and each carved branch passes the rule"
else bad "strict (5) wrong (rw=$rw c4=$c4 subs=$subs dirty=$sdirty/$sdtail) -- $(cat "$SRT/rw.res" "$SRT/rw.txt" "$SRT/c4.txt"; smg log --format='%h %s%n%b' main..feat/p1) $(grep -e components= -e component_ "$SRT/k4.txt" "$SRT/k5.txt")"; fi
# (6) a single-file component: routed by the longest prefix, one component under strict
smg switch -qc feat/p2 main; src "chore: export the workflow" workflows/export.json=v2; smg branch feat/wf
src "fix: web and readme" web/app.ts=f README.md=f
srw pr check --body "$SRT/body.md" --repo mono --branch feat/wf > "$SRT/k6.txt" 2>&1; k6=$?
srw pr check P2 --repo mono > "$SRT/k7.txt" 2>&1; k7=$?
srw pr carve P2 --repo mono > "$SRT/c6.txt" 2>&1; c6=$?
if [ "$k6" = 0 ] && srl k6 'repo=mono components=1 wf' && srn k6 'component_fail' \
    && [ "$k7" = 1 ] && srr k7 '^repo=mono component_fail=2 components in one branch (web, wf).*(sikstack pr carve P2 --repo mono; pr skill: reference/stack.md)$' \
    && [ "$c6" = 0 ] && srr c6 '^route=[0-9a-f]\{7\} chore: export the workflow -> wf (component)$' && srr c6 '^route=[0-9a-f]\{7\} fix: web and readme -> web (component)$' \
    && srn c6 '^crossing=' && srn c6 '^shared_lowest='; then
  ok "a single-file component: workflows/export.json routes to wf and is one component under strict (no fail, no stop); pr check P2 on wf plus web fails naming pr carve P2; a commit whose own component took its shared files draws no advice line"
else bad "strict (6) wrong (k6=$k6 k7=$k7 c6=$c6) -- $(cat "$SRT/k6.txt" "$SRT/k7.txt" "$SRT/c6.txt")"; fi
# (7) a base merge whose own edits cross: the advice line, never the stop
smg switch -qc feat/p3 main; src "feat(web): tweak" web/app.ts=t
smg switch -q main; src "feat(api): main moves" api/main.py=m; smg switch -q feat/p3
{ smg merge -q --no-ff --no-commit main; echo merged >> "$SM/api/extra.py"; echo merged >> "$SM/web/extra.ts"; smg add -A; smg commit -qm "Merge main into feat/p3"; } >/dev/null 2>&1 || bad "strict (7): the merge failed"
srw pr carve P3 --repo mono > "$SRT/c7.txt" 2>&1; c7=$?
if [ "$c7" = 0 ] && srr c7 '^crossing=[0-9a-f]\{7\} Merge main into feat/p3 -> api, web: one commit touching 2 components, so its message is copied onto each part (a merge of main: its own edits, never a stop) -- api: api/extra.py | web: web/extra.ts$' \
    && srr c7 '^tree_equal=yes'; then
  ok "a base merge whose own edits touch api and web prints the crossing line and never stops the strict carve"
else bad "strict (7) wrong (c7=$c7) -- $(cat "$SRT/c7.txt")"; fi
smg switch -q main

# ---------------------------------------------------------------------------
echo "== Test 103: shared paths inside a component (P157) -- a multi-repo host (mono: api/ holding every service's migrations and a generated schema, web/; rootc: a root package.json beside api/ and db/migrations/): --record --strict --component api=api/ --component web=web/ --shared api/migrations/,api/schema.gen.json writes the record's shared list (recorded_shared=, the proposal's shared= unchanged) and check passes; a branch changing web/ with a commit adding api/migrations/002.sql gets components=1 web and no component_fail=, and pr carve sends that commit to web (shared, scope) and writes no api branch; a branch on api/app.py and web/ still fails; a deeper component path inside the shared folder wins it back; a shared path in a root-component repo is shared, not root; a re-record and a strict toggle keep the list, --shared alone replaces it, --no-shared drops the key; an absolute, .. or repeated path, or one equal to a component's, is refused writing nothing =="
newtmp SHT; SHT=$(cd "$SHT" && pwd -P); SHH="$SHT/host"; SHM="$SHH/mono"; SHR="$SHH/rootc"; SHK="$SHH/.sikstack/.agentic-nested.json"
shw() { ( cd "$SHH" && python3 "$ENG" "$@" ); }
# shc <repo dir> <message> <file>=<line>...: append <line> to each file, then commit
shc() { local d=$1 m=$2; shift 2; local a
  for a in "$@"; do mkdir -p "$(dirname "$d/${a%%=*}")" && echo "${a#*=}" >> "$d/${a%%=*}" && git -C "$d" add -- "${a%%=*}"; done
  git -C "$d" commit -qm "$m" >/dev/null 2>&1 || bad "shared: commit '$m' failed"; }
shl() { grep -qxF -- "$2" "$SHT/$1.txt"; }
shr() { grep -q -- "$2" "$SHT/$1.txt"; }
shn() { ! grep -q -- "$2" "$SHT/$1.txt"; }
# shrec <repo>: the repo's record, its `at` dropped
shrec() { python3 -c 'import json,sys; r = [r for r in json.load(open(sys.argv[1]))["components"] if r["repo"] == sys.argv[2]][0]; r.pop("at"); print(json.dumps(r, sort_keys=True))' "$SHK" "$1"; }
for r in mono rootc; do mkdir -p "$SHH/$r" && git -C "$SHH/$r" init -q -b main; done
mkdir -p "$SHM/api/migrations" "$SHM/web" "$SHR/api" "$SHR/db/migrations"
printf '[project]\nname = "api"\n' > "$SHM/api/pyproject.toml"; printf '{}\n' > "$SHM/web/package.json"
for f in api/app.py api/migrations/001.sql api/schema.gen.json web/index.ts README.md; do echo base > "$SHM/$f"; done
printf '{}\n' > "$SHR/package.json"; printf '[project]\nname = "api"\n' > "$SHR/api/pyproject.toml"
for f in api/app.py db/migrations/001.sql index.ts; do echo base > "$SHR/$f"; done
for r in mono rootc; do { git -C "$SHH/$r" add -A && git -C "$SHH/$r" commit -qm "chore: base"; } >/dev/null 2>&1 || bad "shared: the $r base commit failed"; done
{ git -C "$SHH" init -q && git -C "$SHH" commit -q --allow-empty -m "chore: start the host history" && mkhost "$SHH" \
  && git -C "$SHH/.sikstack" config user.email smoke@example.invalid && git -C "$SHH/.sikstack" config user.name smoke \
  && shw repo add mono && shw repo add rootc && shw init && shw phase new --phase P1 --name "shared P1" --objective toy; } > "$SHT/setup.txt" 2>&1 \
  || bad "shared: the host was not made -- $(tail -3 "$SHT/setup.txt")"
printf '## Summary\n\nA toy change.\n\n## Review\n\nRead it.\n\n## What is changed\n\nOne file.\n\n## Why\n\nA test.\n\n## Related issue\n\nNone.\n' > "$SHT/body.md"
# (1) the walkthrough's record, then the first branch: one component, no fail; the carve sends the migration with web
shw pr components --repo mono --record --strict --component api=api/ --component web=web/ --shared api/migrations,api/schema.gen.json > "$SHT/r1.txt" 2>&1; r1=$?
shw check > "$SHT/v1.txt" 2>&1; v1=$?
shw pr components --repo mono > "$SHT/b1.txt" 2>&1; b1=$?
git -C "$SHM" switch -qc feat/p1
shc "$SHM" "feat(web): a web column" web/index.ts=col
shc "$SHM" "feat(web): the web column's migration" api/migrations/002.sql=alter api/schema.gen.json=col
SH2=$(git -C "$SHM" rev-parse --short=7 HEAD)
shw pr check --body "$SHT/body.md" --repo mono --branch feat/p1 > "$SHT/k1.txt" 2>&1; k1=$?
shw pr carve P1 --repo mono > "$SHT/c1.txt" 2>&1; c1=$?
if [ "$r1" = 0 ] && shl r1 'recorded_shared=api/migrations/, api/schema.gen.json' && shr r1 '^pr components: recorded -- mono root=shared strict (' \
    && [ "$(shrec mono)" = '{"components": [{"name": "api", "paths": ["api/"]}, {"name": "web", "paths": ["web/"]}], "evidence": "the operator'"'"'s components", "repo": "mono", "root": "shared", "shared": ["api/migrations/", "api/schema.gen.json"], "strict": true}' ] \
    && [ "$v1" = 0 ] && shl v1 'Workflow validation passed.' \
    && [ "$b1" = 0 ] && shl b1 'shared=README.md' && shl b1 'recorded_shared=api/migrations/, api/schema.gen.json' \
    && [ "$k1" = 0 ] && shl k1 'repo=mono components=1 web' && shn k1 'component_fail' && shn k1 'component_warn' \
    && [ "$c1" = 0 ] && shl c1 "route=$SH2 feat(web): the web column's migration -> web (shared, scope)" && shn c1 '^crossing=' \
    && shr c1 '^carved=feat/p1-web ' && shr c1 '^tree_equal=yes' && ! git -C "$SHM" rev-parse -q --verify refs/heads/feat/p1-api >/dev/null \
    && [ "$(git -C "$SHM" show feat/p1-web:api/migrations/002.sql)" = alter ]; then
  ok "the walkthrough's record writes shared (a folder gains its /) and recorded_shared=, the proposal's shared= stays the complement, check passes; web plus its migration and schema is components=1 web with no component_fail; pr carve routes the migration commit to web (shared, scope) and writes no api branch"
else bad "shared (1) wrong (r1=$r1 v1=$v1 b1=$b1 k1=$k1 c1=$c1) rec=$(shrec mono) -- $(cat "$SHT/r1.txt" "$SHT/b1.txt" "$SHT/k1.txt" "$SHT/c1.txt" | tail -30)"; fi
# (2) the other states: a crossing still fails, a deeper component path wins back, a root component's shared path
git -C "$SHM" switch -qc feat/cross main; shc "$SHM" "feat: both" api/app.py=x web/index.ts=x
shw pr check --body "$SHT/body.md" --repo mono --branch feat/cross > "$SHT/k2.txt" 2>&1; k2=$?
shw pr components --repo mono --record --component api=api/ --component web=web/,api/migrations/web/ > "$SHT/r2.txt" 2>&1; r2=$?; R2=$(shrec mono)
git -C "$SHM" switch -qc feat/deep main; shc "$SHM" "feat(api): an app change with a web migration" api/app.py=d api/migrations/web/003.sql=d
shw pr check --body "$SHT/body.md" --repo mono --branch feat/deep > "$SHT/k3.txt" 2>&1; k3=$?
git -C "$SHM" switch -q main
shw pr components --repo rootc --record --shared db/migrations > "$SHT/r4.txt" 2>&1; r4=$?
git -C "$SHR" switch -qc feat/r main; shc "$SHR" "feat(api): with its migration" api/app.py=r db/migrations/002.sql=r
shw pr check --body "$SHT/body.md" --repo rootc --branch feat/r > "$SHT/k4.txt" 2>&1; k4=$?
shw pr components --repo rootc --record --no-shared > "$SHT/r5.txt" 2>&1; r5=$?
shw pr check --body "$SHT/body.md" --repo rootc --branch feat/r > "$SHT/k5.txt" 2>&1; k5=$?
git -C "$SHR" switch -q main
if [ "$k2" = 1 ] && shr k2 '^repo=mono component_fail=2 components in one branch (api, web)' \
    && [ "$r2" = 0 ] && printf '%s' "$R2" | grep -q '"shared": \["api/migrations/", "api/schema.gen.json"\], "strict": true}$' \
    && [ "$k3" = 1 ] && shl k3 'repo=mono components=2 api, web' && shr k3 '^repo=mono component_fail=' \
    && [ "$r4" = 0 ] && shr r4 '^pr components: recorded -- rootc root=component (' && shl r4 'recorded_shared=db/migrations/' \
    && [ "$k4" = 0 ] && shl k4 'repo=rootc components=1 api' && shn k4 'component_warn' \
    && [ "$r5" = 0 ] && shr r5 '^pr components: shared removed -- rootc root=component, its components and root kept (' \
    && [ "$k5" = 0 ] && shl k5 'repo=rootc components=2 api, root' && shr k5 '^repo=rootc component_warn=2'; then
  ok "api/app.py with web/ still fails under strict; a re-record with --component keeps shared and strict, and a deeper component path (api/migrations/web/) wins back from the shared folder; in a root-component repo a shared path is shared (components=1 api), root again once --no-shared drops it"
else bad "shared (2) wrong (k2=$k2 r2=$r2 k3=$k3 r4=$r4 k4=$k4 r5=$r5 k5=$k5) R2=$R2 -- $(cat "$SHT/k2.txt" "$SHT/r2.txt" "$SHT/k3.txt" "$SHT/r4.txt" "$SHT/k4.txt" "$SHT/r5.txt" "$SHT/k5.txt" | grep -v '^repo=.*\(size\|body\|first_screen\|visible\|whole\|headings\|template\|leak\|diff_base\)')"; fi
# (3) the CLI: toggles keep it, --shared alone replaces it, --no-shared drops it; bad paths are refused writing nothing
shw pr components --repo mono --record --no-strict > "$SHT/t1.txt" 2>&1; t1=$?; T1=$(shrec mono)
shw pr components --repo mono --record --shared api/schema.gen.json > "$SHT/t2.txt" 2>&1; t2=$?; T2=$(shrec mono)
shw pr components --repo mono --record --no-shared > "$SHT/t3.txt" 2>&1; t3=$?; T3=$(shrec mono)
shw pr components --repo mono --shared api/x > "$SHT/t4.txt" 2>&1; t4=$?
m0=$(sha "$SHK"); x_bad=""
for p in /abs/x ../x api/../x 'api/migrations/,api/migrations' web/ web; do
  shw pr components --repo mono --record --shared "$p" > "$SHT/x.txt" 2>&1 && x_bad="$x_bad [$p taken]"
  grep -q 'nothing was written' "$SHT/x.txt" || x_bad="$x_bad [$p: $(cat "$SHT/x.txt")]"
done
[ "$(sha "$SHK")" = "$m0" ] || x_bad="$x_bad [the marker changed]"
python3 -c 'import json,sys; d = json.load(open(sys.argv[1])); d["components"][0]["shared"] = []; json.dump(d, open(sys.argv[1], "w"), indent=2)' "$SHK"
shw check --no-rebuild > "$SHT/v2.txt" 2>&1; v2=$?
if [ "$t1" = 0 ] && shr t1 '^pr components: strict off -- mono root=shared, its components and root kept (' && printf '%s' "$T1" | grep -q '"shared": \["api/migrations/", "api/schema.gen.json"\]}$' \
    && [ "$t2" = 0 ] && shr t2 '^pr components: shared set -- mono root=shared, its components and root kept (' && printf '%s' "$T2" | grep -q '"paths": \["web/", "api/migrations/web/"\]}\], .*"shared": \["api/schema.gen.json"\]}$' \
    && [ "$t3" = 0 ] && ! printf '%s' "$T3" | grep -q '"shared":' && shn t3 'recorded_shared' \
    && [ "$t4" != 0 ] && shr t4 'belong to --record' && [ -z "$x_bad" ] \
    && [ "$v2" != 0 ] && shr v2 'components\[0\].shared must be a non-empty list'; then
  ok "--no-strict keeps the list, --shared alone replaces it keeping the components, --no-shared drops the key; --shared without --record, an absolute, .. or repeated path and one equal to a component's are refused writing nothing; an empty shared list fails check"
else bad "shared (3) wrong (t1=$t1 t2=$t2 t3=$t3 t4=$t4 v2=$v2)$x_bad T1=$T1 T2=$T2 T3=$T3 -- $(cat "$SHT/t1.txt" "$SHT/t2.txt" "$SHT/t3.txt" "$SHT/t4.txt" "$SHT/v2.txt" | tail -20)"; fi
