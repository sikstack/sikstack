# tests/smoke/20-close.sh: close against a stub gh. Test 28.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 28: close -- the close's fixed order against a stub gh: an uncleared required gate is refused first, writing nothing; pr record --url stores the draft's head, updatedAt and comment count and pr sync says whether the PR is unchanged since; a PR changed since its draft stops at the re-read; an unchanged one records the pass and stops at Ready, then walks to the landing step; a red check stops at the CI step; a tip with no checks reads none (no run anywhere, or past the 10 min bound) and stops pending while its branch's earlier tips had runs; merged, it stops for the one commit, then reads close=done; zero GitHub writes =="
# A toy workspace (sikstack init) in its own repo (CLH; CLW is its .sikstack/); gh is a stub on PATH that answers canned files, logs every call and refuses the rest.
newtmp CLT; CLW="$CLT/ws"; CLG="$CLT/gh"; mkdir -p "$CLG"
mkws CLW > "$CLT/install.txt" 2>&1 || bad "close: the fresh install failed"
cat > "$CLG/gh" <<'STUB'
#!/bin/sh
D=$(cd "$(dirname "$0")" && pwd); printf '%s\n' "$*" >> "$D/gh.log"
case "$1 $2" in
  "pr view") cat "$D/pr-$(basename "$3").json" 2>/dev/null || { echo "GraphQL: Could not resolve to a PullRequest" >&2; exit 1; };;
  "pr checks") cat "$D/checks.json"; exit "$(cat "$D/checks.rc" 2>/dev/null || echo 0)";;
  "run list") cat "$D/runs.json" 2>/dev/null || echo '[]';;
  *) echo "stub: refused $*" >&2; exit 9;;
esac
STUB
chmod +x "$CLG/gh"
cl() { ( cd "$CLW" && PATH="$CLG:$PATH" python3 "$ENG" "$@" 2>&1 ); }
clg() { git -C "$CLW" "$@"; }; CLH="$CLT/ws"; hg() { git -C "$CLH" "$@"; }
# cpr <state> <isDraft> <head> <updatedAt> <comments>: the one PR's canned gh pr view answer.
cpr() { printf '{"state":"%s","isDraft":%s,"mergedAt":%s,"baseRefName":"main","headRefOid":"%s","reviewDecision":null,"updatedAt":"%s","comments":[%s],"mergeable":"MERGEABLE"}\n' \
  "$1" "$2" "$([ "$1" = MERGED ] && echo '"2026-11-20T10:00:00Z"' || echo null)" "$3" "$4" "$5" > "$CLG/pr-1.json"; }
cck() { printf '[{"name":"smoke","bucket":"%s"}]\n' "$1" > "$CLG/checks.json"; }
clj() { python3 -c 'import json,sys
d = json.load(open(sys.argv[1]))
for k in sys.argv[2].split("."): d = d.get(k) if isinstance(d, dict) else (d[int(k)] if isinstance(d, list) and len(d) > int(k) else None)
print(json.dumps(d, sort_keys=True))' "$CLW/works/phases/active/P1/phase.json" "$1"; }
clsig() { cat "$CLW/works/phases/active/P1/phase.json" "$CLW/works/events.jsonl" | sha_stdin; }
H1=1111111111111111111111111111111111111111; H2=2222222222222222222222222222222222222222
{ echo a > "$CLH/app.txt" && hg add app.txt && hg commit -qm base \
  && cl phase new --phase P1 --name "Close" --objective toy && cl gate P1 require && cl slice finish P1.DECOMP --outcome cut \
  && clg add -A && clg commit -qm p1 && cl pr branch P1 --name feat/close && echo b >> "$CLH/app.txt" && hg commit -qam "feat: b" \
  && mkrec "$CLH" P1 && cl slice start P1.REVIEW && : > "$CLW/works/phases/active/P1/slices/P1.REVIEW/result.md"; } > "$CLT/setup.txt" 2>&1 \
  || bad "close: the toy phase failed to set up -- $(tail -3 "$CLT/setup.txt")"
# (1) the draft's state: pr record --url reads it; pr sync compares against it.
cpr OPEN true $H1 2026-11-20T01:00:00Z '{"body":"details"}'
c_rec=$(cl pr record P1 --url https://github.com/acme/close/pull/1); c_s1=$(cl pr sync P1)
cpr OPEN true $H2 2026-11-20T01:00:00Z '{"body":"details"}'; c_s2=$(cl pr sync P1); cpr OPEN true $H1 2026-11-20T01:00:00Z '{"body":"details"}'
if printf '%s\n' "$c_rec" | grep -qx 'pr_draft_state=host:feat/close head=1111111 updated_at=2026-11-20T01:00:00Z comments=1' \
    && [ "$(clj pr.branches.0.head)" = "\"$H1\"" ] && [ "$(clj pr.branches.0.updated_at)" = '"2026-11-20T01:00:00Z"' ] && [ "$(clj pr.branches.0.comments)" = 1 ] \
    && printf '%s\n' "$c_s1" | grep -qx 'unchanged_since_draft=yes pr=host:feat/close' && printf '%s\n' "$c_s2" | grep -qx 'unchanged_since_draft=no pr=host:feat/close' \
    && [ "$(clj pr.branches.0.head)" = "\"$H1\"" ]; then
  ok "close: pr record --url stores the draft's head, updatedAt and comment count from gh pr view; pr sync prints unchanged_since_draft=yes on the same answer and no on a moved head, keeping the draft's record"
else bad "close: the draft's state wrong -- $c_rec / $c_s1 / $c_s2 / head $(clj pr.branches.0.head)"; fi
# (2) an uncleared required gate is refused before anything is read or written; gate clear without --words is refused unwritten.
cl gate P1 open --walkthrough "walk it" > /dev/null; c_g0=$(clsig); : > "$CLG/gh.log"
c_gate=$(cl close P1); c_gate_rc=$?; c_nw=$(cl gate P1 clear); c_nw_rc=$?; c_g1=$(clsig)
if [ "$c_gate_rc" = 1 ] && printf '%s\n' "$c_gate" | grep -q "^close P1: refused -- the acceptance gate is required and not cleared with the operator's words" \
    && [ "$c_nw_rc" = 1 ] && printf '%s\n' "$c_nw" | grep -q -- '--words "<the operator.s literal words>" is required' && [ "$c_g0" = "$c_g1" ] && [ ! -s "$CLG/gh.log" ]; then
  ok "close: a required gate not cleared with words is refused first (no gh call, phase.json and events unchanged), and gate clear without --words is refused unwritten"
else bad "close: the uncleared gate was not refused first (rc $c_gate_rc/$c_nw_rc) -- $c_gate / $c_nw / gh: $(cat "$CLG/gh.log")"; fi
# (3) cleared with words; a PR changed since its draft stops at the re-read, with no pass recorded.
cl gate P1 clear --words "accept" > /dev/null
cpr OPEN true $H2 2026-11-20T02:00:00Z '{"body":"details"}'; c_chg=$(cl close P1); c_chg_rc=$?; CLHP=$(cd "$CLH" && pwd -P)
if [ "$c_chg_rc" = 0 ] && [ "$(clj acceptance.words)" = '"accept"' ] && printf '%s\n' "$c_chg" | grep -qx 'step=gate state=done -- cleared with the words '"'accept'" \
    && printf '%s\n' "$c_chg" | grep -qx 'step=reread state=stop' && printf '%s\n' "$c_chg" | grep -q '^stop=reread do=host:feat/close changed since pr record read it: read it (gh pr view https://github.com/acme/close/pull/1 --json title,body,commits,reviews,comments)' \
    && printf '%s\n' "$c_chg" | grep -qF "new commits on it: git -C $CLHP fetch origin; git -C $CLHP merge --ff-only origin/feat/close (a non-fast-forward stops); sikstack pr check P1;" \
    && printf '%s\n' "$c_chg" | grep -qx 'step=pass state=due' && [ "$(clj status)" != '"done"' ]; then
  ok "close: gate clear --words records the words; a PR whose head moved since its draft stops at the re-read (the pass not recorded, the read, pull-new-commits (fetch, merge --ff-only, pr check) and re-record steps printed)"
else bad "close: a changed PR did not stop at the re-read (rc $c_chg_rc) -- $c_chg"; fi
# (4) unchanged: the pass is recorded and the close stops at Ready; Ready (updatedAt moved) and green, it walks to the landing step.
cpr OPEN true $H1 2026-11-20T01:00:00Z '{"body":"details"}'; c_rd=$(cl close P1)
cpr OPEN false $H1 2026-11-20T03:00:00Z '{"body":"details"}'; cck pass; cl pr team --record solo --evidence "one owner" > /dev/null
c_ld=$(cl close P1)
if printf '%s\n' "$c_rd" | grep -qx 'step=pass state=done -- recorded' && printf '%s\n' "$c_rd" | grep -qx 'stop=ready do=gh pr ready https://github.com/acme/close/pull/1; then sikstack close P1' \
    && [ "$(clj status)" = '"done"' ] && [ "$(clj review.status)" = '"pass"' ] \
    && printf '%s\n' "$c_ld" | grep -qx 'step=ci state=done -- host:feat/close green' && printf '%s\n' "$c_ld" | grep -qx 'step=land state=stop' \
    && printf '%s\n' "$c_ld" | grep -q "^stop=land do=the engine cannot read whether feat/close's head holds another PR's merge" \
    && ! printf '%s\n' "$c_ld" | grep -q 'gh pr merge' && [ "$(clj pr.branches.0.ci)" = '"green"' ]; then
  ok "close: a PR unchanged since its draft records the pass and stops at Ready (gh pr ready printed, never run); Ready and green, it walks to the landing step, where a head this clone cannot read (the stub's, with no origin) holds, never the custom's gh pr merge"
else bad "close: the unchanged walk wrong -- $c_rd / $c_ld"; fi
# (4b) two drafts (PRs 2 and 3) beside a held phase (P9): the ready stop prints each gh pr ready on its own line, and each
# line passes the guard, joined too: only P9's own PR waits at the hold; then the drafts and P9 go again.
CLA="$CLW/works/phases/active"; CLU=https://github.com/acme/close/pull
for n in 2 3; do sed 's/"isDraft":false/"isDraft":true/; s/"updatedAt":"[^"]*"/"updatedAt":"2026-11-20T01:00:00Z"/' "$CLG/pr-1.json" > "$CLG/pr-$n.json"; done
clp() { python3 -c 'import json,sys
p=sys.argv[1]; d=json.load(open(p)); b=d["pr"]["branches"]
if sys.argv[2] == "add":
    for n in (2, 3): b.append({k: v for k, v in dict(b[0], branch="feat/close%d" % n, url=sys.argv[3] + "/%d" % n, state="draft", head=sys.argv[4],
                               updated_at="2026-11-20T01:00:00Z", comments=1).items() if k != "ci"})
else: d["pr"]["branches"] = b[:1]
json.dump(d, open(p, "w"), indent=2)' "$CLA/P1/phase.json" "$@"; }
clp add "$CLU" "$H1"; c_two=$(cl close P1)
python3 -c 'import json,os,sys
d=json.load(open(os.path.join(sys.argv[1], "P1", "phase.json"))); d.pop("review", None)
d.update(id="P9", status="active", pr={"branches": [{"branch": "feat/held", "url": "https://github.com/acme/close/pull/9"}]})
os.makedirs(os.path.join(sys.argv[1], "P9")); json.dump(d, open(os.path.join(sys.argv[1], "P9", "phase.json"), "w"))' "$CLA"
clk() { python3 -c 'import json,sys; print(json.dumps({"hook_event_name":"PreToolUse","tool_name":"Bash","cwd":sys.argv[1],"tool_input":{"command":sys.argv[2]}}))' "$CLH" "$1" \
  | python3 "$PLUGIN/hooks/guard.py" | python3 -c 'import json,sys; t=sys.stdin.read(); print(json.loads(t)["hookSpecificOutput"]["permissionDecision"] if t.strip() else "pass")'; }
c_lines=$(printf '%s\n' "$c_two" | grep '^gh pr ready ')
if [ "$(printf '%s\n' "$c_two" | grep -c '^stop=ready do=run the lines below, in order:')" = 1 ] && [ "$c_lines" = "gh pr ready $CLU/2"$'\n'"gh pr ready $CLU/3" ] \
    && [ "$(printf '%s\n' "$c_two" | tail -1)" = 'then sikstack close P1' ] && [ "$(clk "gh pr ready $CLU/2")" = pass ] && [ "$(clk "gh pr ready $CLU/3")" = pass ] \
    && [ "$(clk "gh pr ready $CLU/2; gh pr ready $CLU/3")" = pass ] && [ "$(clk "gh pr ready $CLU/9")" = deny ]; then
  ok "close: two drafts print one gh pr ready per line, then the rerun; beside a held phase each line passes the guard, joined too, and only the held phase's own PR waits"
else bad "close: the two-draft ready stop wrong -- $c_two / guard: $(clk "gh pr ready $CLU/2") $(clk "gh pr ready $CLU/3")"; fi
rm -rf "$CLA/P9" "$CLG/pr-2.json" "$CLG/pr-3.json"; clp cut
# (5) a red check stops at the CI step: the log first, then the rerun of a job that never tested the change, or the reopen.
cck fail; c_red=$(cl close P1)
printf '%s\n' "$c_red" | grep -qx 'step=ci state=stop' && printf '%s\n' "$c_red" | grep -q "^stop=ci do=CI is red on host:feat/close: read the failed job's log first .*Then, on the operator's word, one of two: .*gh run rerun <id> --failed, then sikstack close P1 once it is green; a real failure.*sikstack phase reopen P1 --note" \
  && printf '%s\n' "$c_red" | grep -qx 'step=land state=due' && [ "$(clj pr.branches.0.ci)" = '"red"' ] \
  && ok "close: a red check stops at the CI step (recorded ci=red): the log first, then on the operator's word the rerun or the reopen" || bad "close: a red check did not stop at CI -- $c_red"
# (5b) no checks on the tip (wf_ci): no run anywhere reads none and goes on to land; runs on the branch's earlier tips
# read pending while the Ready flip (4) recorded is fresh (CI on ready_for_review); with the clock (the latest of the
# entry's updated_at and ready_at) long past, none past the 10 min bound, and it goes on; with updated_at fresh (a push
# recorded), pending until the time the stop names.
printf "no checks reported on the 'feat/close' branch\n" > "$CLG/checks.json"; echo 1 > "$CLG/checks.rc"; c_none=$(cl close P1)
printf '[{"databaseId":7,"headSha":"%s","status":"completed","conclusion":"success","event":"pull_request","workflowName":"smoke"}]\n' $H2 > "$CLG/runs.json"
c_ent() { python3 -c 'import json,math,sys,time
from datetime import datetime
p=sys.argv[1]; d=json.load(open(p)); e=d["pr"]["branches"][0]
if sys.argv[2] == "at":
    t=max(datetime.fromisoformat(e[k].replace("Z", "+00:00")).timestamp() for k in ("updated_at", "ready_at") if e.get(k))
    print(datetime.fromtimestamp(math.ceil((t + 600) / 60) * 60).astimezone().isoformat(timespec="minutes")); sys.exit()
e[sys.argv[2]]=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - int(sys.argv[3])))
json.dump(d, open(p, "w"), indent=2)' "$CLW/works/phases/active/P1/phase.json" "$@"; }
c_flip=$(cl close P1); c_ent ready_at 660; c_old=$(cl close P1); c_ent updated_at 30; c_new=$(cl close P1); c_at=$(c_ent at); rm -f "$CLG/runs.json" "$CLG/checks.rc"
if printf '%s\n' "$c_none" | grep -qx 'step=ci state=done -- host:feat/close none' && printf '%s\n' "$c_none" | grep -qx 'step=land state=stop' \
    && printf '%s\n' "$c_flip" | grep -qx 'step=ci state=stop' \
    && printf '%s\n' "$c_old" | grep -qx 'step=ci state=done -- host:feat/close none (no run started in 10 min)' \
    && printf '%s\n' "$c_new" | grep -qx 'step=ci state=stop' && [ "$(clj pr.branches.0.ci)" = '"pending"' ] \
    && printf '%s\n' "$c_new" | grep -qx "stop=ci do=host:feat/close: no run on its tip 1111111 yet (its branch's earlier tips had runs): this stop clears at $c_at (10 min after the latest of its committer date, updated_at as pr record read it and ready_at); a run GitHub lists before then is waited on: gh pr checks https://github.com/acme/close/pull/1 --watch --fail-fast (pending or unread); then sikstack close P1"; then
  ok "close: a tip with no checks reads none and goes on with no run anywhere, pending while its recorded Ready flip is fresh, none past the 10 min bound (its recorded updated_at and ready_at), and pending (the time it clears and the watch named) while its branch's earlier tips had runs"
else bad "close: the no-checks tip wrong -- $c_none / $c_flip / $c_old / $c_new / clears $c_at"; fi
# (6) merged: the close records it, checks, and stops for the one commit; committed, it reads close=done.
cpr MERGED false $H1 2026-11-20T04:00:00Z '{"body":"details"}'; c_mg=$(cl close P1); clg add -A >/dev/null 2>&1; clg commit -qm "chore: close" >/dev/null 2>&1; c_dn=$(cl close P1)
if printf '%s\n' "$c_mg" | grep -qx 'step=land state=done' && printf '%s\n' "$c_mg" | grep -qx 'step=check state=done' && printf '%s\n' "$c_mg" | grep -q '^stop=commit do=' \
    && [ "$(clj pr.branches.0.state)" = '"merged"' ] && [ "$(printf '%s\n' "$c_dn" | tail -1)" = close=done ] && printf '%s\n' "$c_dn" | grep -qx 'step=commit state=done'; then
  ok "close: a merged PR passes the landing step, check runs, the close stops for the one workflow commit, and once committed reads close=done"
else bad "close: the merged walk wrong -- $c_mg / $c_dn"; fi
# (6b) the look-back line (P133): one feedback= line right before a real close=done, by config.toml's [feedback] at_close
# (true, false or "send");
# none at a stop= or on --dry-run; a bad value or table is on with a warning and the close still ends at close=done, exit 0.
CLC="$CLW/config.toml"; cp "$CLC" "$CLT/config.seed"
clfb() { local fc fr; fc=$(cl close P1); fr=$?; [ "$fr" = 0 ] && [ "$(printf '%s\n' "$fc" | tail -1)" = close=done ] && [ "$(printf '%s\n' "$fc" | grep -c '^feedback=')" = 1 ] \
  && printf '%s\n' "$fc" | tail -2 | head -1 | grep -q "^$1" && echo yes || echo "no: rc $fr -- $fc"; }
fb_seed=$(clfb 'feedback=on -- look back over this phase.s run by the pr skill.s close.md (Look back)$')
sed '/^# \[feedback\]/,$d' "$CLT/config.seed" > "$CLC"; fb_old=$(clfb 'feedback=on -- look back')
rm "$CLC"; fb_none=$(clfb 'feedback=on -- look back')
printf '%s\n[feedback]\nat_close = false\n' "$(cat "$CLT/config.seed")" > "$CLC"; fb_off=$(clfb 'feedback=off -- \[feedback\] at_close = false')
printf '%s\n[feedback]\nat_close = true\n' "$(cat "$CLT/config.seed")" > "$CLC"; fb_on=$(clfb 'feedback=on -- look back over this phase.s run by the pr skill.s close.md (Look back)$')
printf '%s\n[feedback]\nat_close = "no"\n' "$(cat "$CLT/config.seed")" > "$CLC"; fb_bad=$(clfb "feedback=on -- look back .*; warning: \[feedback\] at_close = 'no' is not true, false or \"send\", so it reads as on$")
printf '%s\n[feedback]\nat_close = "send"\n' "$(cat "$CLT/config.seed")" > "$CLC"; fb_send=$(clfb 'feedback=send -- look back over this phase.s run by the pr skill.s close.md (Look back) and send the drafts without asking (\[feedback\] at_close = "send" in config.toml)$')
printf '%s\n[feedback]\nat_close maybe\n' "$(cat "$CLT/config.seed")" > "$CLC"; fb_broken=$(clfb "feedback=on -- look back .*; warning: config.toml's \[feedback\] could not be read (.*), so it reads as on$")
cp "$CLT/config.seed" "$CLC"; fb_dry=$(cl close P1 --dry-run)
if [ "$fb_seed $fb_old $fb_none $fb_off $fb_on $fb_bad $fb_broken $fb_send" = "yes yes yes yes yes yes yes yes" ] && ! printf '%s\n' "$c_mg" | grep -q '^feedback=' \
    && ! printf '%s\n' "$fb_dry" | grep -q '^feedback=' && [ "$(printf '%s\n' "$fb_dry" | tail -1)" = close=done ]; then
  ok "close: a real close=done follows one feedback= line -- on with the seed, an old config without the block, no config.toml and at_close = true; off with at_close = false; send with at_close = \"send\"; on with a warning for at_close = \"no\" and an unreadable [feedback] (still close=done, exit 0); none at a stop= or on --dry-run"
else bad "close: the feedback line wrong -- seed $fb_seed / old $fb_old / none $fb_none / off $fb_off / on $fb_on / bad $fb_bad / broken $fb_broken / send $fb_send / stop: $c_mg / dry: $fb_dry"; fi
# (6c) the rework line: one rework= line right before the feedback= line of a real close=done, naming the phase's fix
# slices in the phase's slice order, not by folder name (F2 before F10; F3, given a fractional order, between F1 and
# F2), a dropped one left out (rework=none without
# one), under every [feedback] at_close, whose off line never tells the agent to skip it; none at a stop= or on --dry-run.
rw_none=$(cl close P1 | grep '^rework=')
rw_f1() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["order"] + 0.5)' "$CLW/works/phases/active/P1/slices/P1.F1/slice.json"; }
for f in F1 F2 F10 F3; do cl slice new --phase P1 --slice P1.$f --name "fix $f" --kind fix --risk low $([ $f = F3 ] && echo "--order $(rw_f1)") > /dev/null 2>&1; cl slice start P1.$f > /dev/null 2>&1
  : > "$CLW/works/phases/active/P1/slices/P1.$f/result.md"; cl slice finish P1.$f > /dev/null 2>&1; done
cl slice new --phase P1 --slice P1.F11 --name "fix F11" --kind fix --risk low > /dev/null 2>&1; cl slice status P1.F11 dropped --note "nothing applied" > /dev/null 2>&1
clg add -A >/dev/null 2>&1; clg commit -qm "chore: fixes" >/dev/null 2>&1
rw_want='rework=P1.F1,P1.F3,P1.F2,P1.F10 -- tag each in the notebook.s ## Rework by the pr skill.s close.md (Look back)$'
rw_seed=$(clfb 'feedback=on -- look back'); rw_on=$(cl close P1)
printf '%s\n[feedback]\nat_close = false\n' "$(cat "$CLT/config.seed")" > "$CLC"; rw_off=$(cl close P1)
printf '%s\n[feedback]\nat_close = "send"\n' "$(cat "$CLT/config.seed")" > "$CLC"; rw_send=$(cl close P1); cp "$CLT/config.seed" "$CLC"
rw_dry=$(cl close P1 --dry-run)
rw_ok=yes; for o in "$rw_on" "$rw_off" "$rw_send"; do
  [ "$(printf '%s\n' "$o" | grep -c '^rework=')" = 1 ] && printf '%s\n' "$o" | tail -3 | head -1 | grep -q "^$rw_want" || rw_ok="no: $o"; done
[ "$(printf '%s\n' "$rw_off" | tail -2 | head -1)" = 'feedback=off -- [feedback] at_close = false in config.toml: ## Rework only, no drafts' ] || rw_ok="no off line: $rw_off"
if [ "$rw_none" = rework=none ] && [ "$rw_seed" = yes ] && [ "$rw_ok" = yes ] && ! printf '%s\n' "$c_mg $rw_dry" | grep -q '^rework='; then
  ok "close: a real close=done prints one rework= line before its feedback= line -- rework=none with no fix slice; the fix slices F1, F3 (a fractional order), F2, F10 in the phase's order, the dropped F11 left out, under at_close on, false (its off line keeps the ## Rework tagging) and \"send\"; none at a stop= or on --dry-run"
else bad "close: the rework line wrong -- none: $rw_none / seed $rw_seed / $rw_ok / dry: $rw_dry"; fi
# (7) zero GitHub writes: every call the stub saw is a read.
c_w=$(grep -cvE '^(pr view https://github\.com/[^ ]+ --json [a-zA-Z,]+|pr checks https://github\.com/[^ ]+ --json name,bucket|run list (--branch [^ ]+|--event pull_request --limit 1|--commit [0-9a-f]{40}) --repo [^ ]+ --json databaseId,headSha,status,conclusion,event,workflowName(,createdAt)?|api graphql -f query=query\(.*|api repos/[^ ]+/rules/branches/[^ ]+)$' "$CLG/gh.log")
[ "$c_w" = 0 ] && [ "$(grep -c '' "$CLG/gh.log")" -ge 5 ] && grep -q '^run list --branch feat/close ' "$CLG/gh.log" && ok "close: zero GitHub writes -- every one of the $(grep -c '' "$CLG/gh.log") calls the stub gh saw is a read (pr view --json, pr checks --json, run list --json, a graphql query)" \
  || bad "close: the stub gh saw a call that is not a read -- $(grep -vE '^pr (view|checks) ' "$CLG/gh.log" | head -3)"
# (8) a worktree phase: close in the worktree commits the pass on the branch itself (commit-pass: `--only` the phase folder
# and the generated works/ files; the operator's tracked edit, staged file and untracked file stay as they were), so
# worktree gate opens; merged in the main checkout, close walks merge and teardown to close=done. At root (gate required,
# and waived with the pass recorded earlier), nested and on a multi-repo host. A phase with no worktree prints no commit-pass.
cwt() {  # <root|nested|multi> <required|waived> <dir>: prints one line, "ok" or what went wrong
  ( export GIT_AUTHOR_NAME=smoke GIT_AUTHOR_EMAIL=smoke@example.invalid GIT_COMMITTER_NAME=smoke GIT_COMMITTER_EMAIL=smoke@example.invalid
    H="$3/host"; L="$3/log.txt"; WF=.sikstack; mkdir -p "$3"
    g0() { mkdir -p "$1" && git -C "$1" init -q && git -C "$1" symbolic-ref HEAD refs/heads/main && echo a > "$1/a.txt" && git -C "$1" add -A && git -C "$1" commit -qm base; }
    case $1 in
      nested) g0 "$H" && mkhost "$H" > "$L" 2>&1 ;;
      multi) g0 "$H/alpha" && mkhost "$H" > "$L" 2>&1 && ( cd "$H" && python3 "$ENG" repo add alpha && python3 "$ENG" init ) >> "$L" 2>&1 ;;
    esac || { echo "install failed: $(tail -2 "$L")"; exit; }
    m() { ( cd "$H" && python3 "$ENG" "$@" 2>&1 ); }
    m phase new --phase P1 --name Wt --objective x >> "$L" && if [ "$2" = waived ]; then m gate P1 waive --note "no gate"; else m gate P1 require; fi >> "$L" \
      && git -C "$H/$WF" add -A && git -C "$H/$WF" commit -qm p1 || { echo "setup failed"; exit; }
    case $1 in root) m worktree start P1 ;; nested) m worktree start P1 --host-branch feat/wt ;;
      multi) m worktree start P1 --host-branch hb --repo alpha=feat/a --repo-base alpha=main ;; esac >> "$L" || { echo "worktree start failed"; exit; }
    WT=$(ls -d "$H"/.claude/worktrees/P1-*); BR=$(git -C "$WT/$WF" branch --show-current); w() { ( cd "$WT" && python3 "$ENG" "$@" 2>&1 ); }
    { w slice finish P1.DECOMP --outcome cut && w slice start P1.REVIEW && : > "$WT/$WF/works/phases/active/P1/slices/P1.REVIEW/result.md" \
      && w pr record P1 --waive --note "no product" && echo v1 > "$WT/$WF/op.md" && git -C "$WT/$WF" add -A && git -C "$WT/$WF" commit -qm "branch work" \
      && if [ "$2" = waived ]; then w slice finish P1.REVIEW --outcome done && w review P1 --verdict pass --reviewer smoke; \
         else w gate P1 open --walkthrough walk && w gate P1 clear --words accept; fi; } >> "$L" || { echo "branch work failed"; exit; }
    echo v2 > "$WT/$WF/op.md"; echo s > "$WT/$WF/op-staged.md"; git -C "$WT/$WF" add op-staged.md; echo u > "$WT/$WF/op-new.md"
    h0=$(git -C "$WT/$WF" rev-parse HEAD); dry=$(w close P1 --dry-run)
    [ "$(git -C "$WT/$WF" rev-parse HEAD)" = "$h0" ] && printf '%s\n' "$dry" | grep -q '^step=commit-pass state=due -- would commit ' || { echo "dry run: $dry"; exit; }
    c1=$(w close P1); files=$(git -C "$WT/$WF" show --name-only --format= HEAD | LC_ALL=C sort | tr '\n' ' ')
    want="works/backlog.md works/events.jsonl works/index.json works/phases/active/P1/phase.json works/phases/active/P1/phase.md works/phases/active/P1/slices/P1.REVIEW/slice.json works/state.json "
    printf '%s\n' "$c1" | grep -q "^step=commit-pass state=done -- committed [0-9a-f]\{7\} chore(works): record P1's pass on its branch" \
      && printf '%s\n' "$c1" | grep -q "^stop=merge do=the pass is committed on $BR; ExitWorktree (keep)" \
      && printf '%s\n' "$c1" | grep -qF "in the main checkout: sikstack close P1, which makes the merge of $BR (a GATE CLOSED from worktree gate P1 stops it)" \
      && printf '%s\n' "$c1" | grep -qF "; ExitWorktree (keep), or, when that is a no-op (this session cd'd in, never EnterWorktree), cd $(cd "$H" && pwd -P); in the main checkout: " \
      && ! printf '%s\n' "$c1" | grep -q 'git -C workflow' \
      && [ "$(git -C "$WT/$WF" rev-parse HEAD^)" = "$h0" ] && [ "$files" = "$want" ] \
      && [ "$(git -C "$WT/$WF" status --porcelain | LC_ALL=C sort | tr '\n' '|')" = " M op.md|?? op-new.md|A  op-staged.md|" ] \
      || { echo "close in the worktree: $c1 / files: $files / status: $(git -C "$WT/$WF" status --porcelain | tr '\n' '|')"; exit; }
    w close P1 | grep -q "^step=commit-pass state=done -- nothing to commit: $BR already holds" && [ "$(git -C "$WT/$WF" rev-parse HEAD^)" = "$h0" ] \
      || { echo "a second close made another commit"; exit; }
    w worktree gate P1 | grep -qx 'GATE OPEN' || { echo "gate: $(w worktree gate P1 | grep '^GATE')"; exit; }
    git -C "$WT/$WF" add -A && git -C "$WT/$WF" commit -qm "operator: own files"   # the operator settles their own files
    [ -z "$(git -C "$H/$WF" status --porcelain -- works)" ] || { git -C "$H/$WF" add works && git -C "$H/$WF" commit -qm "chore(works): refresh"; }
    if ! git -C "$H/$WF" merge --no-ff -q "$BR" -m "merge(P1): Wt" >> "$L" 2>&1; then  # a generated file's conflict: take either side
      for f in $(git -C "$H/$WF" diff --name-only --diff-filter=U); do case $f in works/backlog.md|works/agenda.md|works/index.json|works/state.json) git -C "$H/$WF" checkout --theirs -- "$f" && git -C "$H/$WF" add -- "$f" ;; *) echo "merge conflict in $f"; exit ;; esac; done
      git -C "$H/$WF" commit -q --no-edit || { echo "merge commit failed"; exit; }
    fi
    c2=$(m close P1); git -C "$H/$WF" add works && git -C "$H/$WF" commit -qm "chore(works): close P1"; c3=$(m close P1)
    printf '%s\n' "$c2" | grep -qx 'step=merge state=done' && printf '%s\n' "$c2" | grep -qx 'step=teardown state=done' && printf '%s\n' "$c2" | grep -q '^stop=commit do=' \
      && [ "$(printf '%s\n' "$c3" | tail -1)" = close=done ] && [ ! -e "$WT" ] || { echo "main checkout: $c2 / $c3"; exit; }
    echo ok )
}
newtmp CWT
for c in "nested required" "nested waived" "multi required"; do
  set -- $c; r=$(cwt "$1" "$2" "$CWT/$1-$2" | tail -3)
  [ "$r" = ok ] && ok "close, a worktree phase ($1, gate $2): the close in the worktree commits the pass on the branch (only the phase folder and the generated works/ files, the operator's edited, staged and untracked files left as they were; --dry-run commits nothing, a second close nothing more), worktree gate opens, its merge stop names the ExitWorktree fallback with the main checkout's path (P140), and after the merge the main checkout's close walks merge and teardown to close=done" \
    || bad "close, a worktree phase ($1, gate $2): $r"
done
# (9) P105: close re-run mid-merge. Two worktree phases in a nested install; P1 is merged and closed, then P2's merge
# conflicts on the generated works/ files (and, with `topic`, also on a topics/*.md both sides edited). `plain`: close
# takes a side, regenerates, commits the merge with the message it prints and reaches close=done. `topic`: close stops
# naming only that file and touches nothing (the merge, its generated files, HEAD); resolved by hand and staged, the
# next close finishes the merge the same way. `phasejson`: the main side wrote P2's own phase.json where the branch did,
# so it is in conflict too; close stops before it reads the phase (no traceback), the same way, touching nothing.
cmg() {  # <plain|topic|phasejson> <dir>: prints one line, "ok" or what went wrong
  ( H="$2/host"; L="$2/log.txt"; WF=.sikstack; mkdir -p "$2"
    m() { ( cd "$H" && python3 "$ENG" "$@" 2>&1 ); }
    { mkdir -p "$H" && git -C "$H" init -q && echo a > "$H/a.txt" && git -C "$H" add -A && git -C "$H" commit -qm base && mkhost "$H"; } > "$L" 2>&1 || { echo "install failed"; exit; }
    for P in P1 P2; do m phase new --phase $P --name "Ph $P" --objective x && m gate $P waive --note "no gate"; done >> "$L" || { echo "phase new failed"; exit; }
    N=works/phases/active/P2/topics/note.md; mkdir -p "$H/$WF/works/phases/active/P2/topics" && printf 'line one\n' > "$H/$WF/$N"
    { git -C "$H/$WF" add -A && git -C "$H/$WF" commit -qm setup && m worktree start P1 --host-branch feat/p1 && m worktree start P2 --host-branch feat/p2; } >> "$L" 2>&1 || { echo "worktree start failed"; exit; }
    for P in P1 P2; do
      WT=$(ls -d "$H"/.claude/worktrees/$P-*); w() { ( cd "$WT" && python3 "$ENG" "$@" 2>&1 ); }
      { w slice finish $P.DECOMP --outcome cut && w slice start $P.REVIEW && : > "$WT/$WF/works/phases/active/$P/slices/$P.REVIEW/result.md" \
        && w pr record $P --waive --note "no product" && w slice finish $P.REVIEW --outcome done && w review $P --verdict pass --reviewer smoke; } >> "$L" || { echo "branch work $P failed"; exit; }
      [ $P = P2 ] && { printf 'line two from the branch\n' > "$WT/$WF/$N" && git -C "$WT/$WF" add -A && git -C "$WT/$WF" commit -qm "topic on the branch"; } >> "$L" 2>&1
      w close $P >> "$L"
    done
    B1=$(git -C "$(ls -d "$H"/.claude/worktrees/P1-*)/$WF" branch --show-current); B2=$(git -C "$(ls -d "$H"/.claude/worktrees/P2-*)/$WF" branch --show-current)
    [ -z "$(git -C "$H/$WF" status --porcelain -- works)" ] || { git -C "$H/$WF" add works && git -C "$H/$WF" commit -qm "chore(works): refresh"; }
    if ! git -C "$H/$WF" merge --no-ff -q "$B1" -m "merge(P1): Ph P1" >> "$L" 2>&1; then
      for f in $(git -C "$H/$WF" diff --name-only --diff-filter=U); do git -C "$H/$WF" checkout --theirs -- "$f" && git -C "$H/$WF" add -- "$f"; done
      git -C "$H/$WF" commit -q --no-edit || { echo "P1's merge commit failed"; exit; }
    fi
    m close P1 >> "$L"; git -C "$H/$WF" add works && git -C "$H/$WF" commit -qm "chore(works): close P1"
    [ "$(m close P1 | tail -1)" = close=done ] || { echo "P1 did not close"; exit; }
    [ "$1" = topic ] && { printf 'line two from main\n' > "$H/$WF/$N" && git -C "$H/$WF" add -A && git -C "$H/$WF" commit -qm "topic on main"; } >> "$L" 2>&1
    J=works/phases/active/P2/phase.json   # `phasejson`: the main side writes the phase's own phase.json where the branch did
    [ "$1" = phasejson ] && { python3 -c 'import json, sys; p = sys.argv[1]; d = json.load(open(p)); d["review"]["reviewer"] = "main"; open(p, "w").write(json.dumps(d, ensure_ascii=False, indent=2) + "\n")' "$H/$WF/$J" \
      && git -C "$H/$WF" add -A && git -C "$H/$WF" commit -qm "phase.json on main"; } >> "$L" 2>&1
    h0=$(git -C "$H/$WF" rev-parse HEAD); t2=$(git -C "$H/$WF" rev-parse "$B2")
    git -C "$H/$WF" merge --no-ff -q "$B2" -m "merge(P2): Ph P2" >> "$L" 2>&1 && { echo "P2's merge did not conflict"; exit; }
    u=$(git -C "$H/$WF" diff --name-only --diff-filter=U | LC_ALL=C sort | tr '\n' ' ')
    gen=$(printf '%s\n' $u | grep -cvxE 'works/(backlog\.md|agenda\.md|index\.json|state\.json)')
    if [ "$1" != plain ]; then
      H1=$N; [ "$1" = phasejson ] && H1=$J
      [ "$gen" = 1 ] && [ "$u" != "$H1 " ] && printf '%s\n' $u | grep -qx "$H1" || { echo "P2's merge should conflict on generated files and $H1: $u"; exit; }
      sig() { { git -C "$H/$WF" rev-parse HEAD MERGE_HEAD; git -C "$H/$WF" status --porcelain; git -C "$H/$WF" ls-files -u; for f in $u; do cat "$H/$WF/$f"; done; } | sha_stdin; }
      s0=$(sig); c=$(m close P2)
      printf '%s\n' "$c" | grep -qx 'step=merge state=stop' && ! printf '%s\n' "$c" | grep -q 'Traceback' \
        && [ "$(printf '%s\n' "$c" | tail -1 | sed 's/ -- .*//')" = "stop=merge do=the merge of $B2 conflicts outside the generated files: $H1" ] \
        && [ "$(sig)" = "$s0" ] || { echo "close with $H1 in conflict: $(printf '%s\n' "$c" | tail -1) / unchanged: $([ "$(sig)" = "$s0" ] && echo yes || echo no)"; exit; }
      if [ "$1" = topic ]; then printf 'line two from main\nline two from the branch\n' > "$H/$WF/$N" && git -C "$H/$WF" add -- "$N"
      else git -C "$H/$WF" checkout -q --theirs -- "$J" && git -C "$H/$WF" add -- "$J"; fi
    else
      [ "$gen" = 0 ] && [ -n "$u" ] || { echo "P2's merge should conflict on the generated files only: $u"; exit; }
    fi
    c=$(m close P2)
    printf '%s\n' "$c" | grep -q "^step=merge state=done -- took a side on works/.*committed the merge [0-9a-f]\{7\} merge(P2): Ph P2$" \
      && [ "$(git -C "$H/$WF" log -1 --format='%P %s')" = "$h0 $t2 merge(P2): Ph P2" ] && ! git -C "$H/$WF" rev-parse -q --verify MERGE_HEAD >/dev/null \
      && [ -z "$(git -C "$H/$WF" diff --name-only --diff-filter=U)" ] && printf '%s\n' "$c" | grep -qx 'step=teardown state=done' \
      || { echo "close mid-merge did not finish the merge: $(printf '%s\n' "$c" | grep -E '^(step=merge|stop)') / $(git -C "$H/$WF" log -1 --format='%P %s')"; exit; }
    [ "$1" != topic ] || [ "$(git -C "$H/$WF" show HEAD:"$N")" = "$(printf 'line two from main\nline two from the branch')" ] || { echo "the hand resolution of $N is not in the merge"; exit; }
    [ "$1" != phasejson ] || git -C "$H/$WF" show HEAD:"$J" | grep -q '"reviewer": "smoke"' || { echo "the hand resolution of $J is not in the merge"; exit; }
    git -C "$H/$WF" add works && git -C "$H/$WF" commit -qm "chore(works): close P2"
    [ "$(m close P2 | tail -1)" = close=done ] && m check >/dev/null || { echo "P2 did not reach close=done: $(m close P2 | tail -1)"; exit; }
    echo ok )
}
for c in plain topic phasejson; do
  r=$(cmg "$c" "$CWT/merge-$c" | tail -3)
  case $c in
    phasejson) [ "$r" = ok ] && ok "close re-run mid-merge with the phase's own phase.json in conflict: close stops before it reads the phase, naming only that file, and touches nothing (HEAD, MERGE_HEAD, status, every conflicted file); resolved by hand and staged, the next close finishes the merge and reaches close=done (P105)" \
             || bad "close re-run mid-merge with the phase's own phase.json in conflict: $r" ;;
    plain) [ "$r" = ok ] && ok "close re-run mid-merge, the second phase's merge conflicting only on the generated works/ files: close takes a side, regenerates them, commits the merge as merge(P2): <name> (both parents) and reaches close=done (P105)" \
             || bad "close re-run mid-merge on the generated files: $r" ;;
    topic) [ "$r" = ok ] && ok "close re-run mid-merge with a topics/*.md in conflict too: close stops naming only that file and touches nothing (HEAD, MERGE_HEAD, status, every conflicted file); resolved by hand and staged, the next close finishes the merge with it and reaches close=done (P105)" \
             || bad "close re-run mid-merge with a hand conflict: $r" ;;
  esac
done
! printf '%s\n' "$c_dn" | grep -q '^step=commit-pass' && [ "$(printf '%s\n' "$c_dn" | grep -c '^step=')" = 11 ] \
  && ok "close: a phase with no worktree prints the 11 steps, no commit-pass" || bad "close: a phase with no worktree printed a commit-pass step -- $c_dn"
