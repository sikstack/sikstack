# tests/smoke/44-pr-preview.sh: the private PR preview -- nothing reaches GitHub before the operator's word. Tests
# 79 80 81.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 79: a pass pushes nothing -- with a bare origin and a stub gh that logs every call, a waived gate's pass and a required gate's open leave no branch on the origin and no gh pr create; next and the pass say pr_preview=due, never pr_draft=due; the guard denies an unopened branch's push and gh pr create while its gate is required and not cleared (whatever the read says), naming the preview and the word, and lets a waived gate's go after the pass; pr preview with an empty config home writes its local file topics/pr-preview.<tag>.<hash>.md (the body byte for byte, the screenshot beside it), records one previews entry (path, rel_path null, repo null as the branch's), prints how to sign in and exits 0; check validates previews =="
newtmp PVW; PVW=$(cd "$PVW" && pwd -P); PVH="$PVW/h"; PVX="$PVW/xdg"; PVG="$PVW/gh"; mkdir -p "$PVX" "$PVG"
git init -q --bare "$PVW/origin.git"
# the stub gh: every call logged; pr create logs its --body-file's sha256 and prints a URL; pr view answers a plain open PR at
# the head in $PVG/head (a draft when $PVG/draft-<n> exists); pr checks answers green; anything else refused
cat > "$PVG/gh" <<'STUB'
#!/bin/sh
D=$(cd "$(dirname "$0")" && pwd); printf '%s\n' "$*" >> "$D/gh.log"
case "$1 $2" in
  "pr create") f=""; p=""; for a in "$@"; do [ "$p" = "--body-file" ] && f=$a; p=$a; done
    s=$( (sha256sum "$f" 2>/dev/null || shasum -a 256 "$f") | awk '{print $1}'); printf 'body_sha256=%s\n' "$s" >> "$D/gh.log"
    echo "https://github.com/acme/toy/pull/5";;
  "pr view") n=$(basename "$3"); d=false; [ -f "$D/draft-$n" ] && d=true
    printf '{"state":"OPEN","isDraft":%s,"mergedAt":null,"baseRefName":"main","headRefOid":"%s","reviewDecision":null,"updatedAt":"2026-12-15T00:00:00Z","comments":[]}\n' "$d" "$(cat "$D/head-$n" 2>/dev/null || cat "$D/head")";;
  "pr checks") echo '[{"name":"smoke","bucket":"pass"}]';;
  *) echo "stub: refused $*" >&2; exit 9;;
esac
STUB
chmod +x "$PVG/gh"
pv() { ( cd "$PVH" && XDG_CONFIG_HOME="$PVX" PATH="$PVG:$PATH" python3 "$ENG" "$@" 2>&1 ); }
pvg() { git -C "$PVH" "$@"; }
pvk() { python3 -c 'import json,sys; print(json.dumps({"hook_event_name":"PreToolUse","tool_name":"Bash","cwd":sys.argv[1],"tool_input":{"command":sys.argv[2]}}))' "$1" "$2" \
  | python3 "$PLUGIN/hooks/guard.py" | python3 -c 'import json,sys; t=sys.stdin.read(); o=json.loads(t)["hookSpecificOutput"] if t.strip() else None; print(o["permissionDecision"] + " " + o["permissionDecisionReason"] if o else "pass")'; }
pvkd() { pvk "$@" | cut -d" " -f1; }
pvj() { phase_field "$PVH" "$1" "$2"; }
pvbody() { printf '## Summary\n\nThe toy app says %s.\n\n## Review\n\nCheck the line.\n\n## What is changed\n\nOne line.\n\n## Why\n\nIt was asked.\n\n## Related issue\n\nNone. Details and screenshots: the first comment below.\n' "$1" > "$PVH/.sikstack/works/phases/active/$2/topics/pr-body.md"; }
python3 -c 'import base64,sys; open(sys.argv[1],"wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))' "$PVW/shot.png"
pv_bad=""
{ mkhost "$PVH" && echo a > "$PVH/app.txt" && pvg add app.txt && pvg commit -qm base && pvg remote add origin "$PVW/origin.git" && pvg push -q origin main \
  && pv phase new --phase P1 --name "Toy waived" --objective toy && pv gate P1 waive --note toy && pv slice finish P1.DECOMP --outcome cut \
  && pv pr branch P1 --name feat/a && echo b >> "$PVH/app.txt" && pvg commit -qam "feat: b" && mkdir -p "$PVH/.sikstack/works/phases/active/P1/topics" \
  && pvbody b P1 && mkrec "$PVH" P1 && pv slice start P1.REVIEW && : > "$PVH/.sikstack/works/phases/active/P1/slices/P1.REVIEW/result.md"; } > "$PVW/setup.txt" 2>&1 \
  || pv_bad="$pv_bad [setup: $(tail -3 "$PVW/setup.txt")]"
nx1=$(pv next); pass1=$(pv review P1 --verdict pass)
printf '%s\n' "$nx1" | grep -q '^pr_preview=due -- when the review would pass: preview each branch (pr skill: Preview the branches: pr preview <P>)' \
  && printf '%s\n' "$nx1" | grep -q '^pr_preview=due .*whether it will reach the Library, read-only: pr preview <P> --check$' || pv_bad="$pv_bad [next: $nx1]"
printf '%s\n' "$pass1" | grep -q '^phase P1 review: pass' && printf '%s\n' "$pass1" | grep -q '^advice: pr_preview=due -- host:feat/a (base main) has no preview: preview it (pr skill: Preview the branches: sikstack pr preview P1 --branch feat/a)' \
  && printf '%s\n' "$pass1" | grep -q '^advice: pr_preview=due .*whether it will reach the Library, read-only: sikstack pr preview P1 --check; or ' || pv_bad="$pv_bad [pass: $pass1]"
# a required gate's open: P2 on feat/b, its review record at the tip, the gate opened for the walk
{ pvg switch -q main && pv phase new --phase P2 --name "Toy gated" --objective toy && pv gate P2 require && pv slice finish P2.DECOMP --outcome cut \
  && pv pr branch P2 --name feat/b && echo c >> "$PVH/app.txt" && pvg commit -qam "feat: c" && mkdir -p "$PVH/.sikstack/works/phases/active/P2/topics" \
  && pvbody c P2 && mkrec "$PVH" P2 && pv slice start P2.REVIEW && : > "$PVH/.sikstack/works/phases/active/P2/slices/P2.REVIEW/result.md" \
  && pv gate P2 open --walkthrough "walk it"; } > "$PVW/setup2.txt" 2>&1 || pv_bad="$pv_bad [setup2: $(tail -3 "$PVW/setup2.txt")]"
nx2=$(pv next)
printf '%s\n' "$nx2" | grep -q '^pr_preview=due ' || pv_bad="$pv_bad [next at the open gate: $nx2]"
printf '%s\n' "$nx1" "$pass1" "$nx2" | grep -q 'pr_draft=' && pv_bad="$pv_bad [pr_draft= printed]"
[ "$(git -C "$PVW/origin.git" for-each-ref --format='%(refname)' refs/heads)" = "refs/heads/main" ] || pv_bad="$pv_bad [the origin holds $(git -C "$PVW/origin.git" for-each-ref --format='%(refname)' refs/heads | tr '\n' ' ')]"
grep -q 'pr create' "$PVG/gh.log" 2>/dev/null && pv_bad="$pv_bad [gh pr create logged: $(cat "$PVG/gh.log")]"
[ -z "$pv_bad" ] && ok "a waived gate's pass and a required gate's open push nothing (the origin holds only main) and open nothing (no gh pr create on the stub); next and the pass print pr_preview=due, naming pr preview --check, never pr_draft=due" \
  || bad "the pass pushed or opened something, or its words are wrong --$pv_bad"
# the guard (D8): P2's gate required and not cleared, feat/b unopened -- denied whatever the read says (P2's record holds at the
# tip); P1 passed on a waived gate: its unopened feat/a goes
g_bad=""; pvg switch -q feat/b
for c in 'git push -u origin feat/b' 'git push origin HEAD:feat/b' 'gh pr create --head feat/b --title t --body-file b.md' 'gh pr create --title t --body-file b.md' 'git push --all origin'; do
  [ "$(pvkd "$PVH" "$c")" = deny ] || g_bad="$g_bad [deny? $c]"
done
[ "$(pvkd "$PVW" "git -C $PVH push -u origin feat/b")" = deny ] || g_bad="$g_bad [deny -C]"
g_r=$(pvk "$PVH" 'git push -u origin feat/b')
printf '%s\n' "$g_r" | grep -q "^deny sikstack guard: git push of feat/b is P2's recorded PR branch, not opened yet, and P2's acceptance gate is required and not cleared: nothing reaches GitHub before the operator's word. Preview it (sikstack pr preview P2 --branch feat/b)" \
  && printf '%s\n' "$g_r" | grep -q 'Open on the word' || g_bad="$g_bad [reason: $g_r]"
for c in 'git push -u origin feat/a' 'gh pr create --head feat/a --title t --body-file b.md' 'git push origin main' 'gh pr create --head feat/other --title t --body-file b.md'; do
  [ "$(pvkd "$PVH" "$c")" = pass ] || g_bad="$g_bad [pass? $c: $(pvk "$PVH" "$c")]"
done
# pr preview is an orchestrator command: an executor is denied it (naming it), its --help passes, the orchestrator runs it
pvx() { python3 -c 'import json,sys; print(json.dumps({"hook_event_name":"PreToolUse","tool_name":"Bash","agent_type":"sikstack:slice-executor","cwd":sys.argv[1],"tool_input":{"command":sys.argv[2]}}))' "$PVH" "$1" \
  | python3 "$PLUGIN/hooks/guard.py"; }
x_r=$(pvx 'sikstack pr preview P2'); x_h=$(pvx 'sikstack pr preview --help')
printf '%s\n' "$x_r" | grep -q '"deny"' && printf '%s\n' "$x_r" | grep -q 'sikstack pr preview' && ! printf '%s\n' "$x_h" | grep -q '"deny"' \
  && [ "$(pvkd "$PVH" 'sikstack pr preview P2')" = pass ] || g_bad="$g_bad [executor pr preview: $x_r / help: $x_h]"
[ -z "$g_bad" ] && ok "the guard denies an unopened branch's git push (every form: -u, HEAD:<b>, --all, -C) and gh pr create (--head or the current branch) while its gate is required and not cleared, though its record holds, naming the preview and the operator's word; a waived gate's unopened branch goes after the pass, and another branch goes; an executor is denied sikstack pr preview (its --help passes), the orchestrator is not" \
  || bad "the guard's hold before the word --$g_bad"
# pr preview with an empty config home: the local file, the screenshot beside it, one entry; how to sign in; exit 0
p_bad=""; PVT="$PVH/.sikstack/works/phases/active/P2/topics"; PVJ2="$PVH/.sikstack/works/phases/active/P2/phase.json"
pr_l=$(pv pr preview P2 --title "Toy change" --asset shot="$PVW/shot.png"); pr_rc=$?
[ "$pr_rc" = 0 ] && printf '%s\n' "$pr_l" | grep -q '^pr_preview=host:feat/b path=.sikstack/works/phases/active/P2/topics/pr-preview\.[0-9a-f]\{8\}\.[0-9a-f]\{16\}\.md (local) head=' \
  && printf '%s\n' "$pr_l" | grep -q 'sikstack library login' && printf '%s\n' "$pr_l" | grep -q 'not linked to sikstack' || p_bad="$p_bad [run rc $pr_rc: $pr_l]"
cmp -s "$PVW/shot.png" "$PVT/$(shot_copy "" feat/b "$PVW/shot.png")" || p_bad="$p_bad [the screenshot is not beside it]"
python3 - "$(pv_md "$PVJ2" "" feat/b)" "$PVT/pr-body.md" <<'PY' || p_bad="$p_bad [the local file's frame or body]"
import sys
doc, body = open(sys.argv[1]).read(), open(sys.argv[2]).read()
head = 'title: "PR preview: Toy change"\nformat: native\n'
assert doc.startswith("---\n" + head), doc[:120]
assert 'summary: "h, feat/b into main. Not pushed; nothing is on GitHub yet."' in doc
assert "## Pull request {#pull-request}\n\n- Title: **Toy change**\n- Branch: `feat/b` into `main`, in h\n- 1 commit, 1 file, +1 −0\n\nFrom Summary to Related issue is the body, posted as written.\n\n" + body + "\n## Files changed {#files}\n" in doc
assert "| `app.txt` | 1 | 0 |" in doc and "## Screenshots {#screenshots}" in doc and "src: shot" in doc
PY
pvj P2 previews.0.path | grep -qx '"topics/pr-preview\.[0-9a-f]\{8\}\.[0-9a-f]\{16\}\.md"' && [ "$(pvj P2 previews.0.rel_path)" = null ] && [ "$(pvj P2 previews.0.repo)" = null ] \
  && [ "$(pvj P2 pr.branches.0.repo)" = null ] && [ "$(pvj P2 previews.0.branch)" = '"feat/b"' ] && [ "$(pvj P2 previews.0.head)" = "\"$(pvg rev-parse feat/b)\"" ] \
  && [ "$(pvj P2 previews.0.body_sha256)" = "\"$(sha "$PVT/pr-body.md")\"" ] && [ "$(pvj P2 previews.1)" = null ] || p_bad="$p_bad [entry: $(pvj P2 previews)]"
nx3=$(pv next); printf '%s\n' "$nx3" | grep -q '^pr_preview=' && p_bad="$p_bad [still due: $nx3]"
pv check > "$PVW/check.txt" 2>&1 || p_bad="$p_bad [check: $(tail -3 "$PVW/check.txt")]"
pv pr preview P2 --title "Toy change" --asset shot="$PVW/shot.png" > /dev/null; [ "$(pvj P2 previews.1)" = null ] || p_bad="$p_bad [a second preview added an entry]"
[ -z "$p_bad" ] && ok "pr preview with an empty config home writes its local file topics/pr-preview.<tag>.<hash>.md (the signed frame, the body byte for byte, the screenshot beside it), records one previews entry (path, rel_path null, repo null as the branch's, the body's sha256 and the tip) replaced in place by a re-preview, prints how to sign in, exits 0; next stops printing pr_preview=due; check passes" \
  || bad "pr preview's local fallback --$p_bad"
# check validates previews: a non-list, an unknown key, a branch the pr block does not record, a rel_path not in the Library's form
v_bad=""; cp "$PVH/.sikstack/works/phases/active/P2/phase.json" "$PVW/p2.json"
pvv() { python3 - "$PVH/.sikstack/works/phases/active/P2/phase.json" "$1" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); e = d["previews"][0]; kind = sys.argv[2]
if kind == "list": d["previews"] = {"feat/b": e}
elif kind == "key": e["url"] = "https://example.test/x"
elif kind == "branch": e["branch"] = "feat/nope"
elif kind == "rel": e.update(rel_path="https://example.test/x.md", path=None)
elif kind == "version": e.update(rel_path="toy-project/2026-12-15-x.md", path=None, version=True)
elif kind == "localv": e["version"] = 1
json.dump(d, open(sys.argv[1], "w"), indent=2)
PY
pv check --no-rebuild > "$PVW/v-$1.txt" 2>&1; v=$?; cp "$PVW/p2.json" "$PVH/.sikstack/works/phases/active/P2/phase.json"; printf '%s' "$v"; }
[ "$(pvv list)" != 0 ] && grep -q 'phase P2 previews must be a list' "$PVW/v-list.txt" || v_bad="$v_bad [list: $(cat "$PVW/v-list.txt")]"
[ "$(pvv key)" != 0 ] && grep -q 'phase P2 previews\[0\]: unknown field(s) url' "$PVW/v-key.txt" || v_bad="$v_bad [key: $(cat "$PVW/v-key.txt")]"
[ "$(pvv branch)" != 0 ] && grep -q 'phase P2 previews\[0\]: host:feat/nope names no recorded PR branch' "$PVW/v-branch.txt" || v_bad="$v_bad [branch: $(cat "$PVW/v-branch.txt")]"
[ "$(pvv rel)" != 0 ] && grep -q "phase P2 previews\[0\].rel_path 'https://example.test/x.md' must be null or a Library path" "$PVW/v-rel.txt" || v_bad="$v_bad [rel: $(cat "$PVW/v-rel.txt")]"
for k in version localv; do
  [ "$(pvv $k)" != 0 ] && grep -q "phase P2 previews\[0\].version must be the Library version its save made" "$PVW/v-$k.txt" || v_bad="$v_bad [$k: $(cat "$PVW/v-$k.txt")]"
done
pv check --no-rebuild > /dev/null 2>&1 || v_bad="$v_bad [not restored]"
[ -z "$v_bad" ] && ok "check fails on a previews that is not a list, an entry with an unknown key, one naming a branch the pr block does not record, a rel_path not in the Library's form and a version that is not the save's (a Library entry's not a whole number, a local one's not null), each named; and passes once restored" \
  || bad "check's previews validation --$v_bad"

# ---------------------------------------------------------------------------
echo "== Test 80: close's reread opens only on a match -- after the word, the reread says: no preview; a match (Open on the word: the push without --force, gh pr create as a plain PR with the previewed --body-file, pr record --url) while the body file's sha256 and the tip equal the entry's; preview again when either changed; the match once restored. Its commands run on the stub: the posted --body-file's sha256 is the entry's, pr record writes state ready with no --undo warning, and the close goes on (reread, pass, ready, ci); a legacy draft still closes and flips at ready =="
r_bad=""; pv gate P2 clear --words accept > /dev/null || r_bad="$r_bad [clear]"
# after the word the guard lets the push and the create go (the record holds at the tip)
for c in 'git push -u origin feat/b' 'gh pr create --head feat/b --title t --body-file b.md'; do [ "$(pvkd "$PVH" "$c")" = pass ] || r_bad="$r_bad [after clear? $c: $(pvk "$PVH" "$c")]"; done
P2J="$PVH/.sikstack/works/phases/active/P2/phase.json"; cp "$P2J" "$PVW/p2.keep"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d.pop("previews"); json.dump(d, open(sys.argv[1], "w"), indent=2)' "$P2J"
c0=$(pv close P2); cp "$PVW/p2.keep" "$P2J"; c1=$(pv close P2)
cp "$PVT/pr-body.md" "$PVW/body.keep"; printf 'An edit after the preview.\n' >> "$PVT/pr-body.md"; c2=$(pv close P2); cp "$PVW/body.keep" "$PVT/pr-body.md"
echo d >> "$PVH/app.txt"; pvg commit -qam "feat: d"; c3=$(pv close P2); pvg reset -q --hard HEAD~1
printf 'Another edit.\n' >> "$PVT/pr-body.md"; echo e >> "$PVH/app.txt"; pvg commit -qam "feat: e"; c4=$(pv close P2); pvg reset -q --hard HEAD~1; cp "$PVW/body.keep" "$PVT/pr-body.md"
c5=$(pv close P2)
BF="$(cd "$PVT" && pwd -P)/pr-body.md"
printf '%s\n' "$c0" | grep -qx 'stop=reread do=host:feat/b has no preview: preview it (pr skill: Preview the branches: sikstack pr preview P2 --branch feat/b) and show the operator before anything is pushed (a phase that needs no PR: sikstack pr record P2 --waive --note "why"); then sikstack close P2' \
  || r_bad="$r_bad [no preview: $c0]"
MATCH="stop=reread do=host:feat/b matches its preview: on the operator's word (pr skill: Open on the word), push it (git push -u origin feat/b, never --force), open it (gh pr create --base main --head feat/b --title 'Toy change' --body-file $BF: a plain PR, never a draft), then sikstack pr record P2 --branch feat/b --url <url>; then sikstack close P2"
printf '%s\n' "$c1" | grep -qxF "$MATCH" && printf '%s\n' "$c5" | grep -qxF "$MATCH" || r_bad="$r_bad [match: $c1 / again: $c5]"
printf '%s\n' "$c2" | grep -qx 'stop=reread do=host:feat/b: its body file changed since its preview: preview it again (sikstack pr preview P2 --branch feat/b) and show the operator; their word on the new preview opens it; then sikstack close P2' || r_bad="$r_bad [body: $c2]"
printf '%s\n' "$c3" | grep -qx 'stop=reread do=host:feat/b: its tip changed since its preview: .*' || r_bad="$r_bad [tip: $c3]"
printf '%s\n' "$c4" | grep -q '^stop=reread do=host:feat/b: its body file and its tip changed since its preview: ' || r_bad="$r_bad [both: $c4]"
# a hand-edited entry naming the edited body's sha256 opens nothing the local preview did not show
printf 'A third edit.\n' >> "$PVT/pr-body.md"
python3 -c 'import hashlib,json,sys; d=json.load(open(sys.argv[1])); d["previews"][0]["body_sha256"]=hashlib.sha256(open(sys.argv[2],"rb").read()).hexdigest(); json.dump(d, open(sys.argv[1], "w"), indent=2)' "$P2J" "$PVT/pr-body.md"
c6=$(pv close P2); cp "$PVW/p2.keep" "$P2J"; cp "$PVW/body.keep" "$PVT/pr-body.md"
printf '%s\n' "$c6" | grep -q '^stop=reread do=host:feat/b: its body file changed since its preview' || r_bad="$r_bad [forged entry: $c6]"
[ -z "$r_bad" ] && ok "after gate clear the guard lets the push and the create go; close's reread prints the no-preview text with no entry, the match text (Open on the word: push never --force, a plain gh pr create with the previewed --body-file, pr record --url) while the body file and tip match, preview again when the body, the tip or both changed, the match once restored; a hand-edited entry naming an edited body's sha256 still reads changed against the local preview" \
  || bad "close's reread --$r_bad"
# the open, as the match says, on the stub: the push, the plain create, pr record; then the close goes on
o_bad=""; pvg rev-parse feat/b > "$PVG/head"
o_push=$(printf '%s\n' "$c5" | sed -n 's/.*push it (\(git push -u origin feat\/b\), never --force).*/\1/p')
o_create=$(printf '%s\n' "$c5" | sed -n 's/.*open it (\(gh pr create [^:]*\): a plain PR.*/\1/p')
( cd "$PVH" && eval "$o_push" ) > /dev/null 2>&1 || o_bad="$o_bad [push: $o_push]"
( cd "$PVH" && PATH="$PVG:$PATH" && eval "$o_create" ) > "$PVW/create.txt" 2>&1 || o_bad="$o_bad [create: $o_create $(cat "$PVW/create.txt")]"
grep -qx "pr create --base main --head feat/b --title Toy change --body-file $BF" "$PVG/gh.log" && ! grep -q -- '--draft' "$PVG/gh.log" \
  && [ "\"$(sed -n 's/^body_sha256=//p' "$PVG/gh.log" | tail -1)\"" = "$(pvj P2 previews.0.body_sha256)" ] || o_bad="$o_bad [posted: $(cat "$PVG/gh.log")]"
o_rec=$(pv pr record P2 --branch feat/b --url https://github.com/acme/toy/pull/5)
printf '%s\n' "$o_rec" | grep -q 'warning:\|--undo' && o_bad="$o_bad [record warned: $o_rec]"
[ "$(pvj P2 pr.branches.0.state)" = '"ready"' ] || o_bad="$o_bad [state $(pvj P2 pr.branches.0.state)]"
o_cl=$(pv close P2)
for s in 'step=reread state=done -- unchanged since pr record read it' 'step=pass state=done' 'step=ready state=done' 'step=ci state=done -- host:feat/b green' 'step=land state=stop'; do
  printf '%s\n' "$o_cl" | grep -q "^$s" || o_bad="$o_bad [missing $s]"
done
[ "$(git -C "$PVW/origin.git" rev-parse -q --verify refs/heads/feat/b)" = "$(pvg rev-parse feat/b)" ] || o_bad="$o_bad [origin]"
[ -z "$o_bad" ] && ok "the match's own commands on the stub: the push lands feat/b on the origin, gh pr create posts a plain PR (no --draft) whose --body-file sha256 is the preview's; pr record --url records state ready with no gh pr ready --undo warning; the close goes on: reread, pass, ready, ci done, then land" \
  || bad "the open on the word --$o_bad -- $o_cl"
# a legacy phase recorded under the old rule (a draft URL, no preview) still closes and flips its draft at ready
l_bad=""
{ pvg switch -q main && pv phase new --phase P3 --name "Toy legacy" --objective toy && pv gate P3 require && pv slice finish P3.DECOMP --outcome cut \
  && pv pr branch P3 --name feat/c && echo f >> "$PVH/app.txt" && pvg commit -qam "feat: f" && mkrec "$PVH" P3 && pv slice start P3.REVIEW \
  && : > "$PVH/.sikstack/works/phases/active/P3/slices/P3.REVIEW/result.md" && pvg rev-parse feat/c > "$PVG/head-6" && : > "$PVG/draft-6" \
  && pv pr record P3 --url https://github.com/acme/toy/pull/6 && pv gate P3 open --walkthrough walk; } > "$PVW/legacy.txt" 2>&1 \
  || l_bad="$l_bad [setup: $(tail -3 "$PVW/legacy.txt")]"
# as the old engine recorded it: the draft's head, updatedAt and comments, no state
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); e=d["pr"]["branches"][0]; [e.pop(k, None) for k in ("state", "synced_at", "ready_at", "merged_at")]; json.dump(d, open(sys.argv[1], "w"), indent=2)' \
  "$PVH/.sikstack/works/phases/active/P3/phase.json"
[ "$(pvkd "$PVH" 'git push -u origin feat/c')" = pass ] || l_bad="$l_bad [a recorded URL held: $(pvk "$PVH" 'git push -u origin feat/c')]"
pv gate P3 clear --words accept > /dev/null || l_bad="$l_bad [clear]"
l_cl=$(pv close P3)
printf '%s\n' "$l_cl" | grep -qx 'step=reread state=done -- unchanged since pr record read it' && printf '%s\n' "$l_cl" | grep -q '^step=pass state=done' \
  && printf '%s\n' "$l_cl" | grep -qx 'stop=ready do=gh pr ready https://github.com/acme/toy/pull/6; then sikstack close P3' || l_bad="$l_bad [close: $l_cl]"
[ -z "$l_bad" ] && ok "a phase recorded under the old rule (a draft URL, no preview) closes as before: reread done, the pass, then the ready stop flips its draft; its recorded branch is never held by the new hold" \
  || bad "a legacy draft's close --$l_bad"

# ---------------------------------------------------------------------------
echo "== Test 81: pr preview saves privately in the workspace's own Library project, against the fake sikstack -- linked through the connect page, with the linked org's key saved beside a newer key of another org: GET /api/usage and POST /api/documents carry the linked org's key, the save is native, Members-only, into the project /api/usage names for the link's project_id, with the body byte for byte; the url printed opening the version saved (?v=<n>, the entry's version), the entry's repo copied verbatim; a re-preview is v2 at the same Library path with the entry replaced in place; only another org's key, or a project the key does not list, falls back to the local file =="
newtmp LPW; LPW=$(cd "$LPW" && pwd -P); LPX="$LPW/xdg"; LPH="$LPW/h"
python3 -c 'import base64,sys; open(sys.argv[1],"wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))' "$LPW/shot.png"
LPK="lp-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$LPK" > "$LPW/key"; chmod 600 "$LPW/key"
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$LPW/fake" --port-file "$LPW/port" --key-file "$LPW/key" --project proj-1 --org org-1 --lifetime 900 > "$LPW/fake.txt" 2>&1 &
LP_PID=$!
for _ in $(seq 1 100); do [ -s "$LPW/port" ] && break; sleep 0.1; done
LPS="http://127.0.0.1:$(cat "$LPW/port" 2>/dev/null)"
lp() { ( cd "$LPH" && XDG_CONFIG_HOME="$LPX" CLAUDE_PLUGIN_DATA="$LPW/data" SIKSTACK_SERVER="$LPS" python3 "$ENG" "$@" ) 2>&1; }
# lpkeys <org id>=<key>...: the machine's Library keys for the fake, the last one the newest saved
lpkeys() { python3 - "$LPX/sikstack/library-keys.json" "$LPS" "$@" <<'PY'
import json, os, sys
path, server, pairs = sys.argv[1], sys.argv[2], sys.argv[3:]
os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
orgs = {}
for i, pair in enumerate(pairs):
    org, key = pair.split("=", 1)
    orgs[org] = {"key": key, "org_id": org, "org_name": org, "email": "me@example.invalid", "saved_at": f"2026-12-1{i}T00:00:00Z"}
newest = list(orgs.values())[-1]
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.write(fd, json.dumps({server: {**newest, "orgs": orgs}}).encode()); os.close(fd)
PY
}
fake_ctl "$LPS" '{"library_keys": {"vk_org1key0001": "org-1", "vk_org2key0002": "org-2"}, "library_projects": {"org-1": [{"id": "proj-0", "name": "elsewhere"}, {"id": "proj-1", "name": "toy-project"}], "org-2": [{"id": "proj-9", "name": "other"}]}}'
l_bad=""
{ mkhost "$LPH" && echo a > "$LPH/app.txt" && git -C "$LPH" add app.txt && git -C "$LPH" commit -qm base \
  && lp phase new --phase P1 --name "Toy linked" --objective toy && lp gate P1 require && lp slice finish P1.DECOMP --outcome cut \
  && lp pr branch P1 --name feat/l && echo b >> "$LPH/app.txt" && git -C "$LPH" commit -qam "feat: b" \
  && git -C "$LPH/.sikstack" add -A && git -C "$LPH/.sikstack" commit -qm plan; } > "$LPW/setup.txt" 2>&1 || l_bad="$l_bad [setup: $(tail -3 "$LPW/setup.txt")]"
( lp link --no-browser --wait 30 > "$LPW/link.txt"; echo "rc=$?" >> "$LPW/link.txt" ) &
lp_bg=$!
for _ in $(seq 1 150); do grep -q '^code: \|^rc=' "$LPW/link.txt" 2>/dev/null && break; sleep 0.1; done
lp_code=$(code_of "$LPW/link.txt"); [ -n "$lp_code" ] && curl -s -X POST "$LPS/_fake/sign-in" -d "{\"code\":\"$lp_code\",\"state\":\"approved\"}" >/dev/null
wait "$lp_bg"; grep -qx 'rc=0' "$LPW/link.txt" || l_bad="$l_bad [link: $(cat "$LPW/link.txt")]"
LPT="$LPH/.sikstack/works/phases/active/P1/topics"; mkdir -p "$LPT"
printf '## Summary\n\nThe toy app says b.\n\n## Review\n\nCheck it.\n\n## What is changed\n\nOne line.\n\n## Why\n\nAsked.\n\n## Related issue\n\nNone.\n' > "$LPT/pr-body.md"
lpkeys org-1=vk_org1key0001 org-2=vk_org2key0002
lpdocs() { fake_get "$LPS" /_fake/documents; }
lm=$(fake_mark "$LPW"); s1=$(lp pr preview P1 --title "Toy change" --asset shot="$LPW/shot.png"); s1_rc=$?
lib1=$(tail -n +"$((lm + 1))" "$LPW/fake/requests.jsonl" | grep '"route": "library"')
REL1=$(phase_field "$LPH" P1 previews.0.rel_path)
[ "$s1_rc" = 0 ] && printf '%s\n' "$s1" | grep -q "^pr_preview=host:feat/l url=$LPS/documents/41?v=1 rel_path=toy-project/[0-9-]*-pr-preview-p1-h-feat-l-[0-9a-f]\{8\}.md version=1 share=members head=" \
  && [ "$(phase_field "$LPH" P1 previews.0.version)" = 1 ] || l_bad="$l_bad [save: rc $s1_rc $s1]"
[ "$(printf '%s\n' "$lib1" | grep -c '"org": "org-1"')" = "$(printf '%s\n' "$lib1" | grep -c '')" ] && printf '%s\n' "$lib1" | grep -q '"path": "/api/usage"' \
  && printf '%s\n' "$lib1" | grep -q '"path": "/api/documents".*"project": "toy-project".*"share": "members", "format": "native", "new_version": true' || l_bad="$l_bad [requests: $lib1]"
[ "$REL1" = "\"$(printf '%s\n' "$s1" | sed -n 's/.* rel_path=\([^ ]*\) .*/\1/p')\"" ] && [ "$(phase_field "$LPH" P1 previews.0.path)" = null ] \
  && [ "$(phase_field "$LPH" P1 previews.0.repo)" = null ] && [ "$(phase_field "$LPH" P1 pr.branches.0.repo)" = null ] || l_bad="$l_bad [entry: $(phase_field "$LPH" P1 previews)]"
lpdocs | python3 -c 'import json,sys
d = json.load(sys.stdin)["documents"]; body = open(sys.argv[1]).read()
assert len(d) == 1 and len(d[0]["versions"]) == 1, d
v = d[0]["versions"][0]
assert v["format"] == "native" and v["share"] == "members" and v["title"] == "PR preview: Toy change" and v["assets"] == ["shot"], v
assert v["summary"] == "h, feat/l into main. Not pushed; nothing is on GitHub yet.", v["summary"]
md = v["markdown"]; start = md.index("is the body, posted as written.\n\n") + len("is the body, posted as written.\n\n")
assert md[start:md.rindex("\n## Files changed {#files}\n")] == body' "$LPT/pr-body.md" || l_bad="$l_bad [the saved document: $(lpdocs | head -c 600)]"
# a re-preview: the next version at the same Library path, the entry replaced in place
printf 'One more line.\n' >> "$LPT/pr-body.md"; lm=$(fake_mark "$LPW"); s2=$(lp pr preview P1 --title "Toy change")
printf '%s\n' "$s2" | grep -q "url=$LPS/documents/41?v=2 rel_path=${REL1//\"/} version=2 share=members" && [ "$(phase_field "$LPH" P1 previews.0.rel_path)" = "$REL1" ] \
  && [ "$(phase_field "$LPH" P1 previews.0.version)" = 2 ] \
  && [ "$(phase_field "$LPH" P1 previews.1)" = null ] && [ "$(phase_field "$LPH" P1 previews.0.body_sha256)" = "\"$(sha "$LPT/pr-body.md")\"" ] \
  && tail -n +"$((lm + 1))" "$LPW/fake/requests.jsonl" | grep '"path": "/api/documents"' | grep -q "\"rel_path\": $REL1" || l_bad="$l_bad [v2: $s2 / $(phase_field "$LPH" P1 previews)]"
fake_get "$LPS" '/_fake/file?path=works/phases/active/P1/phase.json' | python3 -c 'import json,sys; d=json.loads(sys.stdin.read()); assert len(d["previews"]) == 1 and d["previews"][0]["rel_path"], d' \
  || l_bad="$l_bad [the cloud store's phase.json holds no previews entry]"
[ -z "$l_bad" ] && ok "in a linked checkout pr preview reads GET /api/usage and saves POST /api/documents with the linked org's key only (beside a newer key of another org), native and Members-only, into the project /api/usage names for the link's project_id, the body byte for byte and the screenshot as an asset; it prints the url; the entry (repo null, as the branch's) reaches the cloud store; a re-preview is v2 at the same Library path, the entry replaced in place" \
  || bad "pr preview's Library save --$l_bad"
# only another org's key saved, or the linked org's key not listing the project: the local file, with how to sign in
f_bad=""; lpkeys org-2=vk_org2key0002; lm=$(fake_mark "$LPW"); s3=$(lp pr preview P1 --title "Toy change"); s3_rc=$?
[ "$s3_rc" = 0 ] && printf '%s\n' "$s3" | grep -q '^pr_preview=host:feat/l path=.*topics/pr-preview\.[0-9a-f.]*\.md (local)' && printf '%s\n' "$s3" | grep -q "no Library key for this workspace's org (org-1)" \
  && printf '%s\n' "$s3" | grep -q 'sikstack library login' && ! tail -n +"$((lm + 1))" "$LPW/fake/requests.jsonl" | grep -q '"route": "library"' \
  && [ "$(phase_field "$LPH" P1 previews.0.rel_path)" = null ] && [ "$(phase_field "$LPH" P1 previews.1)" = null ] || f_bad="$f_bad [another org: rc $s3_rc $s3]"
lpkeys org-1=vk_org1key0001; fake_ctl "$LPS" '{"library_projects": {"org-1": [{"id": "proj-0", "name": "elsewhere"}]}}'; lm=$(fake_mark "$LPW"); s4=$(lp pr preview P1 --title "Toy change"); s4_rc=$?
[ "$s4_rc" = 0 ] && printf '%s\n' "$s4" | grep -q '(local)' && printf '%s\n' "$s4" | grep -q "does not list this workspace's project (proj-1)" \
  && ! tail -n +"$((lm + 1))" "$LPW/fake/requests.jsonl" | grep -q '"path": "/api/documents"' || f_bad="$f_bad [not listed: rc $s4_rc $s4]"
[ "$(lpdocs | python3 -c 'import json,sys; print(sum(len(d["versions"]) for d in json.load(sys.stdin)["documents"]))')" = 2 ] || f_bad="$f_bad [a save landed]"
[ -z "$f_bad" ] && ok "only another org's Library key saved, or the linked org's key whose /api/usage does not list the link's project: no save (the other org's key never sent), the local file instead, with how to sign in, exit 0" \
  || bad "pr preview's fallback in a linked checkout --$f_bad"
kill "$LP_PID" 2>/dev/null; wait "$LP_PID" 2>/dev/null

# ---------------------------------------------------------------------------
echo "== Test 103b: will the preview reach the Library? (P157) -- pr preview <P> --check prints one preview_target= line from the resolution pr preview's save uses, exit 0, against the fake sikstack: not linked (local, why: not linked); linked with the linked org's key and its project listed (library server= org= project=); only another org's key (local, why: no key for org-1); the linked org's key refused (local, why: refused); a project the key does not list (local, why: not listed) -- each run reads no branch or body, sends only GET /api/usage to the Library (no POST, no document saved), and leaves the phase folder and the product tree as they were =="
newtmp PCK; PCK=$(cd "$PCK" && pwd -P); PCX="$PCK/xdg"; PCH="$PCK/h"
PCKEY="pc-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$PCKEY" > "$PCK/key"; chmod 600 "$PCK/key"
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$PCK/fake" --port-file "$PCK/port" --key-file "$PCK/key" --project proj-1 --org org-1 --lifetime 900 > "$PCK/fake.txt" 2>&1 &
PC_PID=$!
for _ in $(seq 1 100); do [ -s "$PCK/port" ] && break; sleep 0.1; done
PCS="http://127.0.0.1:$(cat "$PCK/port" 2>/dev/null)"
pc() { ( cd "$PCH" && XDG_CONFIG_HOME="$PCX" CLAUDE_PLUGIN_DATA="$PCK/data" SIKSTACK_SERVER="$PCS" python3 "$ENG" "$@" ) 2>&1; }
# pckeys <org id>=<key>...: the machine's Library keys for the fake, the last one the newest saved
pckeys() { python3 - "$PCX/sikstack/library-keys.json" "$PCS" "$@" <<'PY'
import json, os, sys
path, server, pairs = sys.argv[1], sys.argv[2], sys.argv[3:]
os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
orgs = {}
for i, pair in enumerate(pairs):
    org, key = pair.split("=", 1)
    orgs[org] = {"key": key, "org_id": org, "org_name": org, "email": "me@example.invalid", "saved_at": f"2026-12-1{i}T00:00:00Z"}
newest = list(orgs.values())[-1]
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.write(fd, json.dumps({server: {**newest, "orgs": orgs}}).encode()); os.close(fd)
PY
}
pcstate() { printf '%s|%s' "$(tree_sha "$PCH/.sikstack/works/phases/active/P1")" "$(git -C "$PCH" status --porcelain | sha_stdin)"; }
# pcrun <name>: pr preview P1 --check into <name>.txt; then <name>.req (the requests it sent) and the bad list if the tree moved
c_bad=""
pcrun() { local m s0; m=$(fake_mark "$PCK"); s0=$(pcstate); pc pr preview P1 --check > "$PCK/$1.txt"; echo "rc=$?" >> "$PCK/$1.txt"
  if [ -f "$PCK/fake/requests.jsonl" ]; then tail -n +"$((m + 1))" "$PCK/fake/requests.jsonl" > "$PCK/$1.req"; else : > "$PCK/$1.req"; fi
  [ "$(pcstate)" = "$s0" ] || c_bad="$c_bad [$1 changed the phase folder or the product tree]"
  [ "$(grep -c '^preview_target=' "$PCK/$1.txt")" = 1 ] && grep -qx 'rc=0' "$PCK/$1.txt" || c_bad="$c_bad [$1: $(cat "$PCK/$1.txt")]"
  ! grep -q '"method": "\(POST\|PUT\|PATCH\|DELETE\)"' "$PCK/$1.req" || c_bad="$c_bad [$1 sent a write: $(grep '"method": "\(POST\|PUT\|PATCH\|DELETE\)"' "$PCK/$1.req")]"
  ! grep '"route": "library"' "$PCK/$1.req" | grep -v '"method": "GET", "path": "/api/usage"' | grep -q . || c_bad="$c_bad [$1's Library requests: $(grep '"route": "library"' "$PCK/$1.req")]"; }
pcl() { grep -qxF -- "$2" "$PCK/$1.txt" || c_bad="$c_bad [$1 is not: $2 -- $(cat "$PCK/$1.txt")]"; }
fake_ctl "$PCS" '{"library_keys": {"vk_org1key0001": "org-1", "vk_org2key0002": "org-2"}, "library_projects": {"org-1": [{"id": "proj-0", "name": "elsewhere"}, {"id": "proj-1", "name": "toy-project"}], "org-2": [{"id": "proj-9", "name": "other"}]}}'
{ mkhost "$PCH" && echo a > "$PCH/app.txt" && git -C "$PCH" add app.txt && git -C "$PCH" commit -qm base \
  && pc phase new --phase P1 --name "Toy check" --objective toy && pc slice finish P1.DECOMP --outcome cut \
  && pc pr branch P1 --name feat/c && echo b >> "$PCH/app.txt" && git -C "$PCH" commit -qam "feat: b" \
  && git -C "$PCH/.sikstack" add -A && git -C "$PCH/.sikstack" commit -qm plan; } > "$PCK/setup.txt" 2>&1 || c_bad="$c_bad [setup: $(tail -3 "$PCK/setup.txt")]"
pckeys org-1=vk_org1key0001
pcrun unlinked; pcl unlinked "preview_target=local why=this workspace is not linked to sikstack (sikstack link), so it has no Library project"
( pc link --no-browser --wait 30 > "$PCK/link.txt"; echo "rc=$?" >> "$PCK/link.txt" ) &
pc_bg=$!
for _ in $(seq 1 150); do grep -q '^code: \|^rc=' "$PCK/link.txt" 2>/dev/null && break; sleep 0.1; done
pc_code=$(code_of "$PCK/link.txt"); [ -n "$pc_code" ] && curl -s -X POST "$PCS/_fake/sign-in" -d "{\"code\":\"$pc_code\",\"state\":\"approved\"}" >/dev/null
wait "$pc_bg"; grep -qx 'rc=0' "$PCK/link.txt" || c_bad="$c_bad [link: $(cat "$PCK/link.txt")]"
pckeys org-1=vk_org1key0001 org-2=vk_org2key0002
pcrun library; pcl library "preview_target=library server=$PCS org=org-1 project=toy-project"
grep -q '"path": "/api/usage".*"org": "org-1"' "$PCK/library.req" || c_bad="$c_bad [library sent no GET /api/usage with org-1's key: $(cat "$PCK/library.req")]"
pckeys org-2=vk_org2key0002
pcrun otherorg; grep -q "^preview_target=local why=no Library key for this workspace's org (org-1)" "$PCK/otherorg.txt" || c_bad="$c_bad [otherorg: $(cat "$PCK/otherorg.txt")]"
grep -q '"route": "library"' "$PCK/otherorg.req" && c_bad="$c_bad [otherorg sent another org's key: $(cat "$PCK/otherorg.req")]"
pckeys org-1=vk_org1stale0003
pcrun refused; grep -q "^preview_target=local why=the Library key for this workspace's org was refused (" "$PCK/refused.txt" || c_bad="$c_bad [refused: $(cat "$PCK/refused.txt")]"
pckeys org-1=vk_org1key0001; fake_ctl "$PCS" '{"library_projects": {"org-1": [{"id": "proj-0", "name": "elsewhere"}]}}'
pcrun unlisted; pcl unlisted "preview_target=local why=the Library key here does not list this workspace's project (proj-1): it is another org's, or the project is gone"
[ "$(fake_get "$PCS" /_fake/documents | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["documents"]))')" = 0 ] || c_bad="$c_bad [a document was saved]"
[ "$(phase_field "$PCH" P1 previews)" = null ] || c_bad="$c_bad [a previews entry: $(phase_field "$PCH" P1 previews)]"
[ -z "$c_bad" ] && ok "pr preview --check prints one preview_target= line, exit 0, for each case (not linked; library with the linked org's key and its listed project; only another org's key, never sent; the key refused; the project not listed), sends the Library only GET /api/usage and nothing that writes, saves no document, records no previews entry, and leaves the phase folder and the product tree unchanged" \
  || bad "pr preview --check --$c_bad"
kill "$PC_PID" 2>/dev/null; wait "$PC_PID" 2>/dev/null
