# tests/smoke/41-pr-carve.sh: the carve -- one working branch into one branch per component, with no checkout (P144). Test 78.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 78: pr carve (P144) -- a multi-repo host (mono: api/ and web/ recorded, a six-line README, docs/, deploy/; rootc: a root component beside api/): a six-commit working branch carved with no stack writes two independent branches whose merged tops equal the working tree, the README both touched at the working head's state on each; stacked web on api it writes feat/p1-api and feat/p1-web (web on api), routes the shared-only commits by scope else to the lowest, the top's tree equals the working tree, the checkout's branch, HEAD and dirty status are unchanged and next prints two pr_branch= lines, and a second carve is up-to-date with nothing written; non-adjacent edits carve independent and tree-equal, a commit crossing api/ and web/ splits by path; a fix rebuilds the branches (carved_from advances); a commit made on a carved branch makes the re-carve stop naming it; a working branch behind its base is refused naming base-in on it; before a carved PR a carved branch's base-in is refused naming the working branch, the working branch takes the base and the rebuild starts each branch at the base's tip (a conflicting merge with its resolution), base-in --branch on an unrelated branch is refused, and a carved PR makes the carve refuse and base-in on the working branch name the carved ones, while remote state changes nothing (a stale origin/<b>: the fix rebuilds; carved branches pushed with no PR, from a single-branch or a full clone, then a base taken in: the carve rebuilds the local branches and each plain push is refused non-fast-forward, the remote unchanged); git's output is read by NUL (no per-path argument, a leading-space path, a U+2028 subject); a root component's files go to its root branch; a --stack naming no component, a cycle, a bad name and an existing branch are refused with nothing written; git older than 2.40 is refused naming its version; a hand-written empty record is refused with one line; each carved branch reads its own body (body=missing (topics/pr-body-mono--feat-p1-api.md), then pr_check=pass) and its own title scope, a one-branch repo keeps today's name; the guard reads a carved tip the carve wrote as its working head (its push goes before the pass when the record names that head), holds a commit past it by R0, and nothing after a faked pass =="
newtmp PCV; PCV=$(cd "$PCV" && pwd -P); CV="$PCV/host"; M="$CV/mono"
cvw() { ( cd "$CV" && python3 "$ENG" "$@" ); }
mg() { git -C "$M" "$@"; }
# cvc <dir> <message> <file>=<line>...: append <line> to each file (a README=<sed script> rewrites README instead), commit
cvc() { local d=$1 m=$2; shift 2; local a
  for a in "$@"; do local f=${a%%=*} v=${a#*=}
    if [ "$f" = README.md ]; then sed -i.bak "$v" "$d/README.md" && rm -f "$d/README.md.bak"; else mkdir -p "$(dirname "$d/$f")" && echo "$v" >> "$d/$f"; fi
    git -C "$d" add -- "$f"; done
  git -C "$d" commit -qm "$m" >/dev/null 2>&1 || bad "carve: commit '$m' in $d failed"; }
cvl() { grep -qxF -- "$2" "$PCV/$1.txt"; }
cvr() { grep -q -- "$2" "$PCV/$1.txt"; }
refs() { git -C "$1" for-each-ref --format='%(refname) %(objectname)' refs/heads | sha_stdin; }
PJ1="$CV/.sikstack/works/phases/active/P1/phase.json"
ent() { python3 -c 'import json,sys
d = json.load(open(sys.argv[1]))
print(" ".join("%s:%s@%s" % (e["repo"], e["branch"], e["base"]) + ("/" + e["carved_from"]["component"] if "carved_from" in e else "") for e in (d.get("pr") or {}).get("branches", [])))' "$1"; }
cfw() { python3 -c 'import json,sys; d = json.load(open(sys.argv[1])); print(" ".join(e["carved_from"]["work"] + ":" + e["carved_from"]["tip"] for e in d["pr"]["branches"] if "carved_from" in e))' "$1"; }
for r in mono rootc plain; do mkdir -p "$CV/$r" && git -C "$CV/$r" init -q -b main && git -C "$CV/$r" config user.email smoke@example.invalid && git -C "$CV/$r" config user.name smoke; done
mkdir -p "$M/api" "$M/web" "$M/docs" "$M/deploy/api" "$CV/rootc/api" "$CV/rootc/src"
printf '[project]\nname = "api"\n' > "$M/api/pyproject.toml"; printf '{}\n' > "$M/web/package.json"; printf 'a\nb\nc\nd\ne\nf\n' > "$M/README.md"
for f in api/main.py web/app.ts docs/guide.md deploy/api/app.yaml deploy/common.yaml; do echo base > "$M/$f"; done
printf '{}\n' > "$CV/rootc/package.json"; printf '[project]\nname = "api"\n' > "$CV/rootc/api/pyproject.toml"
for f in api/main.py src/index.ts README.md; do echo base > "$CV/rootc/$f"; done; echo base > "$CV/plain/plain.txt"
for r in mono rootc plain; do { git -C "$CV/$r" add -A && git -C "$CV/$r" commit -qm "chore: base"; } >/dev/null 2>&1 || bad "carve: the $r base commit failed"; done
{ git -C "$CV" init -q && git -C "$CV" commit -q --allow-empty -m "chore: start the host history" && mkhost "$CV" \
  && git -C "$CV/.sikstack" config user.email smoke@example.invalid && git -C "$CV/.sikstack" config user.name smoke \
  && cvw repo add mono && cvw repo add rootc && cvw repo add plain && cvw init \
  && cvw pr components --repo mono --record --component api=api/ --component web=web/ && cvw pr components --repo rootc --record \
  && for p in P1 P2 P3 P4; do cvw phase new --phase $p --name "carve $p" --objective toy || exit 1; done; } > "$PCV/setup.txt" 2>&1 \
  || bad "carve: the host was not made -- $(tail -3 "$PCV/setup.txt")"
# S1's six commits (spike section 3): README b and c are adjacent lines, so web alone conflicts onto main
mg switch -qc feat/p1
cvc "$M" "feat(api): add g" api/main.py=g deploy/api/app.yaml=g
cvc "$M" "feat(web): call g" web/app.ts=g
cvc "$M" "feat(api): add h and note it" api/main.py=h 'README.md=s/^b$/b h/'
cvc "$M" "feat(web): use h and note it" web/app.ts=h 'README.md=s/^c$/c h/'
cvc "$M" "docs: extend the guide" docs/guide.md=more
cvc "$M" "docs(web): add the web guide" docs/web.md=web
W1=$(mg rev-parse HEAD); echo dirty >> "$M/api/main.py"; echo junk > "$M/untracked.txt"
st0="$(mg symbolic-ref HEAD) $(mg rev-parse HEAD) $(mg status --porcelain | sha_stdin)"
# (4b) no stack (carved into P2's record, then undone): two independent branches; the README both touched is the
# working head's on each, so their tops merge back into the working tree (the rebuild by path has no conflict stop)
r0=$(refs "$M"); PJ2="$CV/.sikstack/works/phases/active/P2/phase.json"; cp "$PJ2" "$PCV/pj2.bak"
cvw pr carve P2 --repo mono > "$PCV/c4b.txt" 2>&1; c4b=$?
tops4b=$(mg merge-tree --write-tree --merge-base main feat/p1-api feat/p1-web)
if [ "$c4b" = 0 ] && cvl c4b 'carved=feat/p1-api base=main commits=3' && cvl c4b 'carved=feat/p1-web base=main commits=3' && cvr c4b '^tree_equal=yes' \
    && [ "$tops4b" = "$(mg rev-parse feat/p1^{tree})" ] && [ "$(mg rev-parse feat/p1-api:README.md)" = "$(mg rev-parse feat/p1:README.md)" ] \
    && [ "$(mg rev-parse feat/p1-web:README.md)" = "$(mg rev-parse feat/p1:README.md)" ]; then
  ok "carve with no stack: two independent branches, the README both touched at the working head's state on each, merged tops = working tree"
else bad "carve 4b wrong (rc=$c4b) -- $(cat "$PCV/c4b.txt")"; fi
mg branch -qD feat/p1-api feat/p1-web; cp "$PCV/pj2.bak" "$PJ2"
[ "$(refs "$M")" = "$r0" ] || bad "carve 4b: the undo left refs behind"
# (4c) web stacked on api: carved clean and tree-equal, the checkout unmoved, two pr_branch= lines
cvw pr carve P1 --repo mono --stack web=api > "$PCV/c4c.txt" 2>&1; c4c=$?
cvw next > "$PCV/n4c.txt" 2>&1; cvw check --no-rebuild > "$PCV/k4c.txt" 2>&1; k4c=$?
st1="$(mg symbolic-ref HEAD) $(mg rev-parse HEAD) $(mg status --porcelain | sha_stdin)"
api_d=$(mg diff main feat/p1-api -- api/ | sha_stdin); api_w=$(mg diff main feat/p1 -- api/ | sha_stdin)
web_d=$(mg diff feat/p1-api feat/p1-web -- web/ | sha_stdin); web_w=$(mg diff main feat/p1 -- web/ | sha_stdin)
web_a=$(mg diff feat/p1-api feat/p1-web -- api/ | wc -l | tr -d ' ')
if [ "$c4c" = 0 ] && cvr c4c "^route=[0-9a-f]\{7\} docs: extend the guide -> api (shared, lowest)$" && cvr c4c "^route=[0-9a-f]\{7\} docs(web): add the web guide -> web (shared, scope)$" \
    && cvl c4c 'carved=feat/p1-api base=main commits=3' && cvl c4c 'carved=feat/p1-web base=feat/p1-api commits=3' \
    && cvr c4c "^tree_equal=yes work=\([0-9a-f]\{7\}\) carved=\1$" && cvl c4c 'series=mono:feat/p1-web merges after feat/p1-api: its body opens with the series line (pr skill: body.md)' \
    && [ "$(mg rev-parse feat/p1-web^{tree})" = "$(mg rev-parse feat/p1^{tree})" ] && [ "$api_d" = "$api_w" ] && [ "$web_d" = "$web_w" ] && [ "$web_a" = 0 ] \
    && [ "$(mg log -1 --format='%an %ad %s' --date=raw feat/p1-api)" = "$(mg log -1 --format='%an %ad %s' --date=raw feat/p1~1)" ] \
    && [ "$st1" = "$st0" ] && cvl n4c 'pr_branch=mono:feat/p1-api base=main url=none' && cvl n4c 'pr_branch=mono:feat/p1-web base=feat/p1-api url=none' \
    && [ "$(ent "$PJ1")" = "mono:feat/p1-api@main/api mono:feat/p1-web@feat/p1-api/web" ] && [ "$k4c" = 0 ]; then
  ok "carve --stack web=api: feat/p1-api and feat/p1-web (on api), shared-only commits by scope else the lowest, each branch's diff = the working diff on its component, authors and dates kept, top tree = working tree, the checkout's branch/HEAD/status unchanged, next prints two pr_branch= lines, check passes"
else bad "carve 4c wrong (rc=$c4c k=$k4c st0=$st0 st1=$st1 ent=$(ent "$PJ1")) -- $(cat "$PCV/c4c.txt") $(grep pr_branch "$PCV/n4c.txt") $(tail -3 "$PCV/k4c.txt")"; fi
# (g) the same working head rebuilds the same tips: a second carve is up-to-date and writes nothing
rg0=$(refs "$M"); pg0=$(sha "$PJ1")
cvw pr carve P1 --repo mono > "$PCV/cg.txt" 2>&1; cg=$?
if [ "$cg" = 0 ] && cvr cg '^carve=up-to-date mono:feat/p1 at [0-9a-f]\{7\}: every carved branch is already at its rebuilt tip$' \
    && [ "$(refs "$M")" = "$rg0" ] && [ "$(sha "$PJ1")" = "$pg0" ]; then
  ok "a re-carve with nothing new rebuilds the same tips: up-to-date, no ref or pr entry written"
else bad "idempotent carve wrong (rc=$cg) -- $(cat "$PCV/cg.txt")"; fi
mg checkout -q -- api/main.py; rm -f "$M/untracked.txt"
# (6b) a fix on the working branch rebuilds the carved branches; (C5) a commit made on a carved branch makes it stop
A0=$(mg rev-parse feat/p1-api); B0=$(mg rev-parse feat/p1-web)
cvc "$M" "fix(api): guard g" api/main.py=fix; W2=$(mg rev-parse HEAD)
cvw pr carve P1 --repo mono > "$PCV/c6b.txt" 2>&1; c6b=$?
A1=$(mg rev-parse feat/p1-api); B1=$(mg rev-parse feat/p1-web)
if [ "$c6b" = 0 ] && cvl c6b 'carved=feat/p1-api base=main commits=4 rebuilt' && cvl c6b 'carved=feat/p1-web base=feat/p1-api commits=3 rebuilt' \
    && [ "$(mg log -1 --format=%s "$A1")" = "fix(api): guard g" ] && [ "$(mg rev-parse "$A1:api/main.py")" = "$(mg rev-parse feat/p1:api/main.py)" ] \
    && [ "$B1" != "$B0" ] && mg merge-base --is-ancestor "$A1" "$B1" && cvr c6b '^tree_equal=yes' \
    && [ "$(mg rev-parse feat/p1-web^{tree})" = "$(mg rev-parse feat/p1^{tree})" ] && [ "$(cfw "$PJ1")" = "$W2:$A1 $W2:$B1" ]; then
  ok "a fix rebuilds the carved branches: api gains the fix commit, web is rebuilt on api's new tip, the top equals the working tree, carved_from advances to the working head"
else bad "re-carve 6b wrong (rc=$c6b cf=$(cfw "$PJ1")) -- $(cat "$PCV/c6b.txt")"; fi
mg switch -q feat/p1-web; cvc "$M" "fix(web): on the carved branch" web/app.ts=oops; F=$(mg rev-parse --short=7 HEAD); mg switch -q feat/p1
cvc "$M" "fix(web): the right place" web/app.ts=right
r1=$(refs "$M"); p1=$(sha "$PJ1")
cvw pr carve P1 --repo mono > "$PCV/c5.txt" 2>&1; c5=$?
if [ "$c5" = 1 ] && cvr c5 "^carve=stop branch=feat/p1-web holds $F fix(web): on the carved branch, a commit the carve did not write" && cvr c5 'fixes go on the working branch feat/p1' \
    && [ "$(refs "$M")" = "$r1" ] && [ "$(sha "$PJ1")" = "$p1" ]; then
  ok "a commit made on a carved branch makes the re-carve stop, naming it, with nothing written"
else bad "foreign commit not refused (rc=$c5) -- $(cat "$PCV/c5.txt")"; fi
mg branch -qf feat/p1-web "$B1"; mg reset -q --hard HEAD~1
# (F1, F3) the carve is a pre-PR step: a working branch behind its base is refused naming base-in on it, a carved
# branch's base-in is refused naming the working branch, and the rebuild starts each branch at the base's tip (a
# conflicting base merged by hand: its resolution); a carved PR ends the carve, and base-in names the carved branches
mg switch -q main; cvc "$M" "chore: main moves" deploy/common.yaml=moved; mg switch -q feat/p1
r5=$(refs "$M"); p5=$(sha "$PJ1")
cvw pr carve P1 --repo mono > "$PCV/cn.txt" 2>&1; cn=$?
cvw pr base-in P1 --repo mono --branch feat/p1-api > "$PCV/bi1.txt" 2>&1; bi1=$?
bi1r=$(refs "$M"); bi1p=$(sha "$PJ1")
cvw pr base-in P1 --repo mono --branch feat/p1 > "$PCV/bi2.txt" 2>&1; bi2=$?
cvw pr carve P1 --repo mono > "$PCV/cb.txt" 2>&1; cb=$?
A2=$(mg rev-parse feat/p1-api); A2f=$(mg rev-list --reverse feat/p1-api ^main | head -1)
if [ "$cn" = 1 ] && cvr cn "^pr carve: refused -- feat/p1 does not hold main's tip [0-9a-f]\{7\}, and the carve rebuilds from a working branch that holds its base: take it in first (sikstack pr base-in P1 --repo mono --branch feat/p1), then pr carve again -- nothing was written$" \
    && [ "$bi1" = 1 ] && cvr bi1 'feat/p1-api is a branch pr carve wrote, and no carved branch of mono has a PR yet: the carve runs before the branches open' \
    && cvr bi1 'pr base-in P1 --repo mono --branch feat/p1, then sikstack pr carve P1 --repo mono rebuilds them on it -- nothing was changed' \
    && [ "$bi1r" = "$r5" ] && [ "$bi1p" = "$p5" ] && [ "$bi2" = 0 ] && cvr bi2 '^base_in=mono:feat/p1 base=main$' && cvr bi2 '^result=merged' \
    && cvl bi2 'next: sikstack pr carve P1 --repo mono rebuilds the carved branches on it (the carve runs before the branches open)' \
    && [ "$cb" = 0 ] && cvr cb "^route=[0-9a-f]\{7\} Merge branch 'main' into feat/p1 -> skipped (a merge of main: every branch starts at its tip)$" \
    && cvl cb 'carved=feat/p1-api base=main commits=4 rebuilt' && cvl cb 'carved=feat/p1-web base=feat/p1-api commits=3 rebuilt' \
    && cvr cb '^tree_equal=yes' && [ "$(mg rev-parse "$A2f^")" = "$(mg rev-parse main)" ] && [ "$(mg rev-list --merges main..feat/p1-web | wc -l | tr -d ' ')" = 0 ] \
    && [ "$(mg rev-parse feat/p1-web^{tree})" = "$(mg rev-parse feat/p1^{tree})" ]; then
  ok "before a carved PR: a working branch behind its base is refused naming base-in on it, which runs; base-in on a carved branch is refused naming the working branch, nothing changed; the rebuild starts api at main's tip with no merge commit, web on api, tree-equal"
else bad "pre-PR base-in wrong (cn=$cn bi1=$bi1 bi2=$bi2 cb=$cb) -- $(cat "$PCV/cn.txt" "$PCV/bi1.txt" "$PCV/bi2.txt" "$PCV/cb.txt")"; fi
# (C06) base-in --branch takes only the branch the carve reads: an unrelated branch is refused, nothing merged
mg branch -q other-wip main~1; mg switch -q other-wip; cvc "$M" "wip: other" other.txt=o; mg switch -q feat/p1
ro=$(refs "$M"); cvw pr base-in P1 --repo mono --branch other-wip --no-fetch > "$PCV/bo.txt" 2>&1; bo=$?
if [ "$bo" = 1 ] && cvr bo "other-wip is neither checked out in .* (where pr carve reads) nor holds [0-9a-f]\{7\}, the head last carved" \
    && cvr bo -- '--branch feat/p1, then sikstack pr carve P1 --repo mono rebuilds them on it -- nothing was changed' && [ "$(refs "$M")" = "$ro" ]; then
  ok "before the branches open, base-in --branch on an unrelated branch is refused naming the working branch, nothing merged"
else bad "base-in on an unrelated branch not refused (rc=$bo) -- $(cat "$PCV/bo.txt")"; fi
mg branch -qD other-wip
mg switch -q main; cvc "$M" "fix(api): main's line" api/main.py=main-line; mg switch -q feat/p1
mg merge -q --no-edit main > /dev/null 2>&1; mc=$(mg diff --name-only --diff-filter=U | tr '\n' ' ')
printf 'base\ng\nh\nfix\nmain-line\n' > "$M/api/main.py"; mg add api/main.py; mg commit -q --no-edit > /dev/null 2>&1
cvw pr carve P1 --repo mono > "$PCV/cr.txt" 2>&1; cr=$?
if [ "$mc" = "api/main.py " ] && [ "$cr" = 0 ] && cvl cr 'carved=feat/p1-api base=main commits=4 rebuilt' && cvr cr '^tree_equal=yes' \
    && [ "$(mg rev-parse feat/p1-api:api/main.py)" = "$(mg rev-parse feat/p1:api/main.py)" ] \
    && [ "$(mg rev-parse feat/p1-web^{tree})" = "$(mg rev-parse feat/p1^{tree})" ]; then
  ok "a conflicting base merged by hand on the working branch: the rebuild gives api that merge's resolution, tree-equal"
else bad "rebuilt resolution wrong (conflicts=$mc cr=$cr) -- $(cat "$PCV/cr.txt")"; fi
cp "$PJ1" "$PCV/pj1.bak"
python3 -c 'import json,sys; d = json.load(open(sys.argv[1])); e = [x for x in d["pr"]["branches"] if x["branch"] == "feat/p1-api"][0]; e["url"] = "https://github.invalid/o/mono/pull/1"; e["opened_at"] = e["recorded_at"]; json.dump(d, open(sys.argv[1], "w"), indent=2)' "$PJ1"
cvc "$M" "fix(web): after the PR" web/app.ts=late
r6=$(refs "$M"); p6=$(sha "$PJ1")
cvw pr carve P1 --repo mono > "$PCV/cu.txt" 2>&1; cu=$?
cvw pr base-in P1 --repo mono --branch feat/p1 > "$PCV/bw.txt" 2>&1; bw=$?
if [ "$cu" = 1 ] && cvr cu 'pr carve: refused -- mono:feat/p1-api has a PR (https://github.invalid/o/mono/pull/1): the carve runs before the branches open' \
    && cvr cu 'its carved branches are ordinary PR branches now: open the ones still unopened on the operator.s word after their preview, and fixes, pr base-in and phase reopen go on them' && [ "$(refs "$M")" = "$r6" ] && [ "$(sha "$PJ1")" = "$p6" ] \
    && [ "$bw" = 1 ] && cvl bw 'pr base-in P1: no recorded PR branch feat/p1 in mono (its carved branches are its PR branches now: --branch feat/p1-api | feat/p1-web) -- nothing was changed'; then
  ok "once a carved branch has a PR the carve is refused, naming it, with nothing written; base-in on the working branch names the carved branches"
else bad "carve after a carved PR not refused (rc=$cu bw=$bw) -- $(cat "$PCV/cu.txt" "$PCV/bw.txt")"; fi
cp "$PCV/pj1.bak" "$PJ1"
# (F5) the carve reads no remote state, only a recorded PR: (a) a stale origin/<b> (its remote branch gone, never
# pruned) changes nothing, the fix rebuilds; (c) a push from a single-branch clone and (e) a full-clone push, no PR
# recorded, then a base taken in: a carve run after them anyway rebuilds the local branches only, and the plain push is
# refused non-fast-forward, each remote branch unchanged
P7=$(mg rev-parse HEAD~1); M7=$(mg rev-parse main); A7=$(mg rev-parse feat/p1-api); B7=$(mg rev-parse feat/p1-web)
git init -q --bare "$PCV/origin.git"; mg remote add origin "$PCV/origin.git"; mg update-ref refs/remotes/origin/feat/p1-api main
cvw pr carve P1 --repo mono > "$PCV/cs.txt" 2>&1; cs=$?
if [ "$cs" = 0 ] && cvl cs 'carved=feat/p1-web base=feat/p1-api commits=4 rebuilt' && cvr cs '^tree_equal=yes' \
    && [ "$(mg log -1 --format=%s feat/p1-web)" = "fix(web): after the PR" ]; then
  ok "a stale origin/feat/p1-api (no such remote branch) leaves the carve open: the fix rebuilds feat/p1-web"
else bad "carve with a stale tracking ref not rebuilt (rc=$cs) -- $(cat "$PCV/cs.txt")"; fi
mg update-ref -d refs/remotes/origin/feat/p1-api
mg push -q -u origin feat/p1-web > /dev/null 2>&1; mg config remote.origin.fetch '+refs/heads/main:refs/remotes/origin/main'
mg push -q -u origin feat/p1-api > /dev/null 2>&1; RA=$(git --git-dir="$PCV/origin.git" rev-parse feat/p1-api); RB=$(git --git-dir="$PCV/origin.git" rev-parse feat/p1-web)
trk=$(mg for-each-ref --format='%(refname:short)' refs/remotes | tr '\n' ' ')
mg switch -q main; cvc "$M" "chore: main moves again" deploy/common.yaml=again; mg switch -q feat/p1
cvw pr base-in P1 --repo mono --branch feat/p1 --no-fetch > "$PCV/bp.txt" 2>&1; bp=$?
cvw pr carve P1 --repo mono > "$PCV/cp.txt" 2>&1; cp_=$?
mg push origin feat/p1-api > "$PCV/pa.txt" 2>&1; pa=$?; mg push origin feat/p1-web > "$PCV/pb.txt" 2>&1; pb=$?
if [ "$trk" = "origin/feat/p1-web " ] && [ "$bp" = 0 ] && cvr bp '^result=merged' && [ "$cp_" = 0 ] \
    && cvl cp 'carved=feat/p1-api base=main commits=4 rebuilt' && cvl cp 'carved=feat/p1-web base=feat/p1-api commits=4 rebuilt' && cvr cp '^tree_equal=yes' \
    && ! mg merge-base --is-ancestor "$RA" feat/p1-api && ! mg merge-base --is-ancestor "$RB" feat/p1-web \
    && [ "$pa" = 1 ] && cvr pa 'feat/p1-api -> feat/p1-api (non-fast-forward)' && [ "$pb" = 1 ] && cvr pb 'feat/p1-web -> feat/p1-web (non-fast-forward)' \
    && [ "$(git --git-dir="$PCV/origin.git" rev-parse feat/p1-api feat/p1-web | tr '\n' ' ')" = "$RA $RB " ]; then
  ok "carved branches pushed with no PR recorded (one with no tracking ref, as from a single-branch clone; one with it): base-in and the carve still run and rebuild the local branches, and each plain push is refused non-fast-forward with the remote branch unchanged"
else bad "carve after a push wrong (trk=$trk bp=$bp cp=$cp_ pa=$pa pb=$pb) -- $(cat "$PCV/bp.txt" "$PCV/cp.txt" "$PCV/pa.txt" "$PCV/pb.txt")"; fi
mg remote remove origin; mg reset -q --hard "$P7"; mg branch -qf main "$M7"; mg branch -qf feat/p1-api "$A7"; mg branch -qf feat/p1-web "$B7"; cp "$PCV/pj1.bak" "$PJ1"
# (4d) non-adjacent edits carve independent and tree-equal; (4e) a crossing commit splits by path
mg switch -q main && mg switch -qc feat/p2
cvc "$M" "feat(api): note a" api/main.py=a2 'README.md=s/^a$/a api/'
cvc "$M" "feat(web): note f" web/app.ts=f2 'README.md=s/^f$/f web/'
mg branch -q feat/p2-api main; r2=$(refs "$M"); p2=$(sha "$CV/.sikstack/works/phases/active/P2/phase.json")
cvw pr carve P2 --repo mono > "$PCV/ex.txt" 2>&1; ex=$?
mg branch -qD feat/p2-api
cvw pr carve P2 --repo mono > "$PCV/c4d.txt" 2>&1; c4d=$?
mg switch -q main && mg switch -qc feat/p3; cvc "$M" "feat: both" api/main.py=x web/app.ts=x
PJ3="$CV/.sikstack/works/phases/active/P3/phase.json"; cp "$PJ3" "$PCV/pj3.bak"
cvw pr carve P3 --repo mono > "$PCV/c4e.txt" 2>&1; c4e=$?
tops=$(mg merge-tree --write-tree feat/p2-api feat/p2-web)
if [ "$c4d" = 0 ] && cvl c4d 'carved=feat/p2-api base=main commits=1' && cvl c4d 'carved=feat/p2-web base=main commits=1' && cvr c4d '^tree_equal=yes' \
    && [ "$tops" = "$(mg rev-parse feat/p2^{tree})" ] && [ "$ex" = 1 ] && cvr ex 'branch feat/p2-api (for api) already exists and the carve did not write it' \
    && [ "$c4e" = 0 ] && cvr c4e "^route=[0-9a-f]\{7\} feat: both -> api, web (split by path)$" && cvl c4e 'carved=feat/p3-api base=main commits=1' \
    && cvl c4e 'carved=feat/p3-web base=main commits=1' && [ "$(mg diff --name-only main feat/p3-api)" = api/main.py ] \
    && [ "$(mg diff --name-only main feat/p3-web)" = web/app.ts ] && [ "$(mg log -1 --format=%s feat/p3-web)" = "feat: both" ] && cvr c4e '^tree_equal=yes'; then
  ok "non-adjacent edits carve as two independent branches whose merged tops equal the working tree; an existing branch the carve did not write is refused; a commit crossing api/ and web/ splits by path, its message on both"
else bad "carve 4d/4e wrong (ex=$ex 4d=$c4d 4e=$c4e) -- $(cat "$PCV/ex.txt" "$PCV/c4d.txt" "$PCV/c4e.txt")"; fi
mg branch -qD feat/p3-api feat/p3-web; cp "$PCV/pj3.bak" "$PJ3"
# the threat model and the git version gate: refused, nothing written
mkdir -p "$PCV/oldgit"; printf '#!/bin/sh\nif [ "$1" = --version ]; then echo "git version 2.39.5"; exit 0; fi\nexec %s "$@"\n' "$(command -v git)" > "$PCV/oldgit/git"; chmod +x "$PCV/oldgit/git"
mg switch -q main && mg switch -qc feat/p4; cvc "$M" "feat(api): x" api/main.py=y; r4=$(refs "$M"); tm=""
for a in "--stack web=nope" "--stack api=web --stack web=api" "--stack web=web" "--name api=bad..name" "--stack web"; do
  out=$(cvw pr carve P4 --repo mono $a 2>&1); rc=$?
  { [ "$rc" = 1 ] && printf '%s\n' "$out" | grep -q 'pr carve: refused -- .* -- nothing was written'; } || tm="$tm [$a: rc=$rc $out]"
done
out=$( cd "$CV" && PATH="$PCV/oldgit:$PATH" python3 "$ENG" pr carve P4 --repo mono 2>&1 ); og=$?
if [ -z "$tm" ] && [ "$og" = 1 ] && printf '%s\n' "$out" | grep -q 'git version 2.39.5 has no merge-tree --write-tree --merge-base; the carve needs git 2.40 or later' \
    && [ "$(refs "$M")" = "$r4" ] && [ -z "$(ent "$CV/.sikstack/works/phases/active/P4/phase.json")" ]; then
  ok "a --stack naming no component, a cycle, a self-stack, a bad branch name and a malformed pair are refused; git 2.39 is refused naming its version; nothing is written"
else bad "carve refusals wrong (git rc=$og) -- $tm -- $out"; fi
# (h) a hand-written empty component record reads as none: the carve refuses with one line, no traceback, nothing written
MK="$CV/.sikstack/.agentic-nested.json"; cp "$MK" "$PCV/marker.bak"; PJ3="$CV/.sikstack/works/phases/active/P3/phase.json"
python3 -c 'import json,sys; d = json.load(open(sys.argv[1])); d["components"].append({"repo": "plain", "root": "shared", "components": [], "evidence": "by hand", "at": "2026-12-14T00:00:00+09:00"}); json.dump(d, open(sys.argv[1], "w"), indent=2)' "$MK"
rh=$(refs "$CV/plain"); ph=$(sha "$PJ3")
out=$(cvw pr carve P3 --repo plain 2>&1); eh=$?
cp "$PCV/marker.bak" "$MK"
if [ "$eh" = 1 ] && printf '%s\n' "$out" | grep -q "^pr carve: refused -- .*plain has no confirmed components record" && ! printf '%s\n' "$out" | grep -q Traceback \
    && [ "$(refs "$CV/plain")" = "$rh" ] && [ "$(sha "$PJ3")" = "$ph" ]; then
  ok "a hand-written empty component record: pr carve refuses with one line (no traceback), nothing written"
else bad "carve on an empty record wrong (rc=$eh) -- $out"; fi
mg switch -q feat/p1; mg branch -qD feat/p4
# (C01-C03) git's output read by NUL: no path is an argument (a git refusing more than 40 arguments, as E2BIG would), a
# root file named with a leading space keeps it, a subject holding U+2028 is one subject
mkdir -p "$PCV/argmax"; printf '#!/bin/sh\nif [ $# -gt 40 ]; then echo "Argument list too long" >&2; exit 126; fi\nexec %s "$@"\n' "$(command -v git)" > "$PCV/argmax/git"; chmod +x "$PCV/argmax/git"
mg switch -q main && mg switch -qc feat/p5; mkdir -p "$M/api/gen"
for i in $(seq 1 60); do echo "$i" > "$M/api/gen/m$i.py"; done; echo n > "$M/ notes.md"; mg add -A; mg commit -qm "feat(api): generated" > /dev/null
echo u >> "$M/web/app.ts"; mg commit -qam "$(printf 'feat(web): a\342\200\250b')" > /dev/null
out=$( cd "$CV" && PATH="$PCV/argmax:$PATH" python3 "$ENG" pr carve P4 --repo mono 2>&1 ); nz=$?
if [ "$nz" = 0 ] && printf '%s\n' "$out" | grep -q '^tree_equal=yes' && printf '%s\n' "$out" | grep -qxF 'carved=feat/p5-api base=main commits=1' \
    && printf '%s\n' "$out" | grep -qxF 'carved=feat/p5-web base=main commits=1' && [ "$(mg rev-parse "feat/p5-api: notes.md")" = "$(mg rev-parse "feat/p5: notes.md")" ] \
    && [ "$(mg log -1 --format=%B feat/p5-web)" = "$(mg log -1 --format=%B feat/p5)" ] && ! printf '%s\n' "$out" | grep -q Traceback; then
  ok "git output read by NUL: 60 paths with no per-path argument, a root file ' notes.md' and a subject holding U+2028 carve tree-equal"
else bad "NUL-safe carve wrong (rc=$nz) -- $out"; fi
mg switch -q feat/p1; mg branch -qD feat/p5 feat/p5-api feat/p5-web
# (C6) a root component: root files go to the root branch
R="$CV/rootc"; git -C "$R" switch -qc feat/r
cvc "$R" "chore: root files" README.md=s/base/root/ src/index.ts=r
cvc "$R" "feat(api): a" api/main.py=a
cvw pr carve P4 --repo rootc > "$PCV/c6.txt" 2>&1; c6=$?
if [ "$c6" = 0 ] && cvl c6 'carved=feat/r-api base=main commits=1' && cvl c6 'carved=feat/r-root base=main commits=1' \
    && [ "$(git -C "$R" diff --name-only main feat/r-root | tr '\n' ' ')" = "README.md src/index.ts " ] && cvr c6 '^tree_equal=yes'; then
  ok "a root-component repo routes root files to the root component's branch (feat/r-root)"
else bad "root component carve wrong (rc=$c6) -- $(cat "$PCV/c6.txt")"; fi
# (6a) one body per branch: each branch reads its own and its own title's scope; a one-branch repo keeps today's
T1="$CV/.sikstack/works/phases/active/P1/topics"; mkdir -p "$T1"
mkrec "$CV" P1 --merge '{"claims": [{"body": "topics/pr-body-mono--feat-p1-api.md", "none": "a toy"}, {"body": "topics/pr-body-mono--feat-p1-web.md", "none": "a toy"}]}'
cvw pr check P1 --repo mono --branch feat/p1-api > "$PCV/k1.txt" 2>&1
cvw pr check P1 --repo mono --branch feat/p1-web > "$PCV/k2.txt" 2>&1
for b in api web; do printf '## Summary\n\nThe %s part.\n\n## Review\n\nRead it.\n\n## What is changed\n\nOne part.\n\n## Why\n\nA test.\n\n## Related issue\n\nNone.\n' "$b" > "$T1/pr-body-mono--feat-p1-$b.md"; done
cvw pr check P1 --repo mono --branch feat/p1-api > "$PCV/k3.txt" 2>&1; k3=$?
cvw pr check P1 --repo mono --branch feat/p1-web > "$PCV/k4.txt" 2>&1; k4=$?
cvw pr check P1 --repo mono --branch feat/p1-api --title "feat(api): add g and h" > "$PCV/v1.txt" 2>&1; v1=$?
cvw pr check P1 --repo mono --branch feat/p1-web --title "feat(web): call g and h" > "$PCV/v2.txt" 2>&1; v2=$?
cvw pr branch P3 --repo plain --name feat/x > /dev/null 2>&1
cvw pr check P3 --repo plain > "$PCV/k5.txt" 2>&1
if cvl k1 'repo=mono body=missing (topics/pr-body-mono--feat-p1-api.md)' && cvl k2 'repo=mono body=missing (topics/pr-body-mono--feat-p1-web.md)' \
    && [ "$k3" = 0 ] && cvl k3 'repo=mono body=topics/pr-body-mono--feat-p1-api.md' && cvl k3 'repo=mono components=1 api' && cvl k3 'pr_check=pass' \
    && [ "$k4" = 0 ] && cvl k4 'repo=mono body=topics/pr-body-mono--feat-p1-web.md' && cvl k4 'repo=mono components=1 web' && cvl k4 'pr_check=pass' \
    && [ "$v1" = 0 ] && cvl v1 'repo=mono scope=ok (the title from --title)' && cvl v1 'pr_check=pass' \
    && [ "$v2" = 0 ] && cvl v2 'repo=mono scope=ok (the title from --title)' && cvl v2 'pr_check=pass' && cvl k5 'repo=plain body=missing (topics/pr-body-plain.md)'; then
  ok "one body per branch: body=missing names topics/pr-body-mono--<branch>.md, each ends pr_check=pass with its own body and its own title's scope; a one-branch repo keeps topics/pr-body-plain.md"
else bad "one body per branch wrong (k3=$k3 k4=$k4 v1=$v1 v2=$v2) -- $(cat "$PCV/k1.txt" "$PCV/k3.txt" "$PCV/k4.txt" "$PCV/v1.txt" "$PCV/v2.txt" "$PCV/k5.txt" | grep -v '^repo=mono \(size\|diff_base\|first_screen\|visible\|whole\|template\|headings\|leaks\|commit\)')"; fi
# (C8) the guard: before the pass, a carved branch at the tip the carve wrote is read as the working head it was carved
# from (the record names it), so its push and create go; a commit on it past the carve's tip is held by R0; after a faked
# pass nothing is held
gkc() { python3 -c 'import json,sys; print(json.dumps({"hook_event_name":"PreToolUse","tool_name":"Bash","cwd":sys.argv[1],"tool_input":{"command":sys.argv[2]}}))' "$M" "$1" \
  | python3 "$PLUGIN/hooks/guard.py" | python3 -c 'import json,sys; t=sys.stdin.read(); o=json.loads(t)["hookSpecificOutput"] if t.strip() else None; print(o["permissionDecision"] + " " + o["permissionDecisionReason"] if o else "pass")'; }
g1=$(gkc 'git push -u origin feat/p1-api'); g1c=$(gkc 'gh pr create --base main --head feat/p1-api --title t --body-file b.md')
ga=$(mg rev-parse feat/p1-api); gx=$(mg commit-tree "$ga^{tree}" -p "$ga" -m "fix(api): past the carve") && mg update-ref refs/heads/feat/p1-api "$gx" "$ga"
g3=$(gkc 'git push -u origin feat/p1-api'); g3c=$(gkc 'gh pr create --base main --head feat/p1-api --title t --body-file b.md'); mg update-ref refs/heads/feat/p1-api "$ga" "$gx"
python3 -c 'import json,sys; d = json.load(open(sys.argv[1])); d["review"] = dict(d.get("review") or {}, status="pass"); json.dump(d, open(sys.argv[1], "w"), indent=2)' "$PJ1"
g2=$(gkc 'git push -u origin feat/p1-api')
if [ "$g1" = pass ] && [ "$g1c" = pass ] && [ "$g2" = pass ] \
    && printf '%s\n' "$g3" | grep -q "^deny sikstack guard: git push of feat/p1-api is P1's recorded PR branch and P1's review has not passed: .*R0" \
    && printf '%s\n' "$g3c" | grep -q "^deny sikstack guard: gh pr create of feat/p1-api .*R0"; then
  ok "the guard reads a carved tip the carve wrote as its working head (the record's): its push and create go before the pass; a commit past the carve's tip is held by R0 (push and create); after a faked pass it goes"
else bad "guard on a carved tip: at the carve's tip=$g1 / $g1c, past it=$g3 / $g3c, after the pass=$g2"; fi
