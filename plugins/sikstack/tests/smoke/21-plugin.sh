# tests/smoke/21-plugin.sh: the plugin: the finder, init, the hooks, the shipped text. Test 29.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 29: the plugin -- the engine roots in the nearest .sikstack/ and nowhere else, init is idempotent and hides .sikstack/, the guard hook's decisions, the SessionStart hook's card on every source (the resume card after it on a compaction), the SubagentStart hook's contract for the executor class, no shipped text or template names an unprefixed agent, a workflow/scripts path or the old layout, and a refusal ends with the one /sikstack:feedback line =="
# (a) The finder (P74 finding 1). A copy of the plugin in a scratch folder outside every workspace: its own folder
# holds templates/ (and once a works/), never a .sikstack/, so from inside it the engine exits 2 with one line and
# writes nothing. Two nested repos each with a .sikstack/ (the inner made first: init refuses inside another workspace): a folder deep in the inner one roots there, a folder in
# the outer one outside the inner roots in the outer; SIKSTACK_ROOT names either; an old workflow/ install gets one
# pointer line.
newtmp FDW; cp -R "$PLUGIN" "$FDW/plugin"; mkdir -p "$FDW/plugin/works/phases"   # the old rule's bait
FE="$FDW/plugin/scripts/workflow.py"
fd_sig() { ( cd "$FDW" && find . -path ./outer -prune -o -type f -print | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done ); }
fd0=$(fd_sig)
fd_out=$( cd "$FDW/plugin" && python3 "$FE" next 2>&1 ); fd_rc=$?
fd_out2=$( cd "$FDW/plugin/scripts" && python3 "$FE" phase new --name x --objective y 2>&1 ); fd_rc2=$?
[ "$fd_rc" -eq 2 ] && [ "$fd_rc2" -eq 2 ] && [ "$(printf '%s\n' "$fd_out" | wc -l | tr -d ' ')" = 1 ] \
  && printf '%s\n' "$fd_out" | grep -q '^no sikstack workspace found from .*: run `sikstack init` in the repo (or set SIKSTACK_ROOT)$' \
  && [ "$(fd_sig)" = "$fd0" ] && [ ! -e "$FDW/plugin/.sikstack" ] && [ -z "$(find "$FDW/plugin" -name __pycache__)" ] \
  && ok "from inside the plugin's own folder (works/ planted there too), next and phase new exit 2 with one line naming sikstack init and write nothing" \
  || bad "the engine rooted in, or wrote into, its own folder (rc=$fd_rc/$fd_rc2) -- $fd_out / $fd_out2"
mkhost "$FDW/outer/a/inner" >/dev/null 2>&1 && mkhost "$FDW/outer" >/dev/null 2>&1 \
  && ( cd "$FDW/outer" && python3 "$FE" phase new --phase P1 --name Outer --objective o >/dev/null 2>&1 ) \
  && ( cd "$FDW/outer/a/inner" && python3 "$FE" phase new --phase P7 --name Inner --objective i >/dev/null 2>&1 ) \
  && mkdir -p "$FDW/outer/a/inner/src/deep" "$FDW/outer/b/c" || bad "finder probe: could not build the nested repos"
fd_in=$( cd "$FDW/outer/a/inner/src/deep" && python3 "$FE" next 2>&1 ); fd_out_=$( cd "$FDW/outer/b/c" && python3 "$FE" next 2>&1 )
fd_mid=$( cd "$FDW/outer/a" && python3 "$FE" next 2>&1 ); fd_st=$( cd "$FDW/outer/a/inner/.sikstack/works" && python3 "$FE" next 2>&1 )
fd_env=$( cd "$FDW" && SIKSTACK_ROOT="$FDW/outer/a/inner" python3 "$FE" next 2>&1 ); fd_env2=$( cd "$FDW" && SIKSTACK_ROOT="$FDW/outer/.sikstack" python3 "$FE" next 2>&1 )
fd_bad=$( cd "$FDW" && SIKSTACK_ROOT="$FDW/plugin" python3 "$FE" next 2>&1 ); fd_bad_rc=$?
printf '%s\n' "$fd_in" | grep -qx 'current_phase=P7' && printf '%s\n' "$fd_out_" | grep -qx 'current_phase=P1' \
  && printf '%s\n' "$fd_mid" | grep -qx 'current_phase=P1' && printf '%s\n' "$fd_st" | grep -qx 'current_phase=P7' \
  && printf '%s\n' "$fd_env" | grep -qx 'current_phase=P7' && printf '%s\n' "$fd_env2" | grep -qx 'current_phase=P1' \
  && [ "$fd_bad_rc" -eq 2 ] && printf '%s\n' "$fd_bad" | grep -q 'names no .sikstack/ folder' \
  && ok "the engine roots in the nearest .sikstack/ above the cwd (inner from deep in the inner repo and from inside its own .sikstack/, outer elsewhere), SIKSTACK_ROOT names either, and one naming no .sikstack/ exits 2" \
  || bad "the finder rooted wrong -- inner: $fd_in / outer: $fd_out_ / mid: $fd_mid / state: $fd_st / env: $fd_env / $fd_env2 / bad: $fd_bad"
mkdir -p "$FDW/old/workflow/works/phases/active" "$FDW/old/repo" && printf '{"schema": 1}\n' > "$FDW/old/workflow/.agentic-nested.json"
fd_old=$( cd "$FDW/old/repo" && python3 "$FE" next 2>&1 ); fd_old_rc=$?
[ "$fd_old_rc" -eq 2 ] && [ "$(printf '%s\n' "$fd_old" | wc -l | tr -d ' ')" = 1 ] && printf '%s\n' "$fd_old" | grep -q 'holds an old workflow/ install.*sikstack migrate' \
  && [ ! -e "$FDW/old/.sikstack" ] && ok "an old workflow/ install above the cwd gets one line pointing at sikstack migrate, exit 2, nothing written" \
  || bad "the old layout was read or not pointed at migrate (rc=$fd_old_rc) -- $fd_old"
# (b) init: a fresh repo gets .sikstack/ (its own repo, one commit), the exclude line once, and a second run changes
# nothing; the product repo's status stays clean; outside git, or inside another workspace, it refuses unwritten.
newtmp INW; git -C "$INW" init -q && git -C "$INW" commit -q --allow-empty -m start
in1=$( cd "$INW" && python3 "$ENG" init 2>&1 ); in1_rc=$?
in_sig() { ( cd "$INW" && find . -path ./.git -prune -o -type f -print | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done; sha .git/info/exclude ); }
in_s1=$(in_sig); in2=$( cd "$INW" && mkdir -p sub && cd sub && python3 "$ENG" init 2>&1 ); in2_rc=$?; in_s2=$(in_sig)
[ "$in1_rc" -eq 0 ] && [ "$in2_rc" -eq 0 ] && printf '%s\n' "$in1" | grep -q '^initialized: ' && printf '%s\n' "$in2" | grep -q '^already initialized: ' \
  && [ "$in_s1" = "$in_s2" ] && [ "$(grep -cx '/.sikstack/' "$INW/.git/info/exclude")" = 1 ] && [ "$(grep -cx '.playwright-cli/' "$INW/.git/info/exclude")" = 1 ] \
  && [ -z "$(git -C "$INW" status --porcelain)" ] \
  && [ "$(git -C "$INW/.sikstack" log --oneline | wc -l | tr -d ' ')" = 1 ] && [ -z "$(git -C "$INW/.sikstack" status --porcelain)" ] \
  && [ -f "$INW/.sikstack/config.toml" ] && [ -f "$INW/.sikstack/works/backlog.md" ] && [ -f "$INW/.sikstack/docs/current/qa.md" ] \
  && [ ! -e "$INW/.sikstack/works/templates" ] && grep -q '"host_root": ".."' "$INW/.sikstack/.agentic-nested.json" \
  && ok "sikstack init makes .sikstack/ (its own repo, one commit; config.toml, works/backlog.md, the five docs, no templates copy), one /.sikstack/ and one .playwright-cli/ exclude line, a clean product status; run again from a subfolder it changes nothing" \
  || bad "init or its second run went wrong (rc=$in1_rc/$in2_rc) -- $in1 / $in2 / $(git -C "$INW" status --porcelain)"
# P133: the seed holds the commented [feedback] block at its default; an existing config.toml without it (an old one)
# stays byte-identical through another init.
INC="$INW/.sikstack/config.toml"; cp "$INC" "$INW/seed.toml"; sed '/^# \[feedback\]/,$d' "$INW/seed.toml" > "$INC"; inc0=$(sha "$INC")
inc=$( cd "$INW" && python3 "$ENG" init 2>&1 ); inc_rc=$?; inc1=$(sha "$INC")
[ "$(grep -cxF '# [feedback]' "$INW/seed.toml")" = 1 ] && grep -qxF '# at_close = true' "$INW/seed.toml" && grep -q '^# \[feedback\]: at each phase.s close' "$INW/seed.toml" \
  && [ "$inc_rc" -eq 0 ] && [ "$inc0" = "$inc1" ] && ! grep -q 'feedback' "$INC" \
  && ok "init seeds config.toml's commented [feedback] block (at_close = true, one line on what it does); init over an old config.toml without it leaves the file byte-identical" \
  || bad "the [feedback] seed or the old config's re-init wrong (rc=$inc_rc, $inc0 / $inc1) -- $inc"
cp "$INW/seed.toml" "$INC"; rm "$INW/seed.toml"
# 0.28.0: an install made before the .playwright-cli/ line gets it from a re-run of init (the repair), once.
grep -vx '.playwright-cli/' "$INW/.git/info/exclude" > "$INW/.git/info/exclude.old"; mv "$INW/.git/info/exclude.old" "$INW/.git/info/exclude"
in3=$( cd "$INW" && python3 "$ENG" init 2>&1 ); in3_rc=$?; in4=$( cd "$INW" && python3 "$ENG" init 2>&1 ); in4_rc=$?
mkdir -p "$INW/.playwright-cli" && printf 'x\n' > "$INW/.playwright-cli/log.txt"
[ "$in3_rc" -eq 0 ] && [ "$in4_rc" -eq 0 ] && printf '%s\n' "$in3" | grep -q '^repaired: ' && printf '%s\n' "$in3" | grep -qxF -- "- excluded .playwright-cli/ in the repo's .git/info/exclude" \
  && printf '%s\n' "$in4" | grep -q '^already initialized: ' && [ "$(grep -cx '.playwright-cli/' "$INW/.git/info/exclude")" = 1 ] \
  && [ "$(grep -cx '/.sikstack/' "$INW/.git/info/exclude")" = 1 ] && [ -z "$(git -C "$INW" status --porcelain)" ] \
  && ok "init re-run on an install whose exclude lacks .playwright-cli/ adds it once (repaired), a second re-run adds nothing, and a .playwright-cli/ folder stays out of git status" \
  || bad "the .playwright-cli/ exclude repair went wrong (rc=$in3_rc/$in4_rc) -- $in3 / $in4 / $(cat "$INW/.git/info/exclude")"
/bin/rm -r "$INW/.playwright-cli"
# An anchored /.playwright-cli/ hides only the top's folder (git help gitignore), so it does not stand for the line: init
# adds the bare one and a .playwright-cli/ made in a subfolder stays out of git status; a **/ form does stand for it.
cp "$INW/.git/info/exclude" "$INW/exclude.keep"
grep -vxF '.playwright-cli/' "$INW/exclude.keep" > "$INW/.git/info/exclude"; printf '/.playwright-cli/\n' >> "$INW/.git/info/exclude"
in5=$( cd "$INW" && python3 "$ENG" init 2>&1 ); in5_rc=$?
mkdir -p "$INW/web/.playwright-cli" && printf 'x\n' > "$INW/web/.playwright-cli/log.txt"; in5_st=$(git -C "$INW" status --porcelain --untracked-files=all -- web)
grep -vxF '.playwright-cli/' "$INW/exclude.keep" > "$INW/.git/info/exclude"; printf '**/.playwright-cli/\n' >> "$INW/.git/info/exclude"
in6=$( cd "$INW" && python3 "$ENG" init 2>&1 ); in6_rc=$?; in6_st=$(git -C "$INW" status --porcelain --untracked-files=all -- web)
[ "$in5_rc" -eq 0 ] && printf '%s\n' "$in5" | grep -qxF -- "- excluded .playwright-cli/ in the repo's .git/info/exclude" && [ -z "$in5_st" ] \
  && [ "$in6_rc" -eq 0 ] && printf '%s\n' "$in6" | grep -q '^already initialized: ' && [ -z "$in6_st" ] && [ "$(grep -cxF '.playwright-cli/' "$INW/.git/info/exclude")" = 0 ] \
  && ok "an anchored /.playwright-cli/ does not stand for the line: init adds .playwright-cli/ and web/.playwright-cli/ stays out of git status; a **/.playwright-cli/ line does stand for it" \
  || bad "the anchored exclude case (rc=$in5_rc/$in6_rc) -- $in5 / [$in5_st] / $in6 / [$in6_st] / $(cat "$INW/.git/info/exclude")"
mv "$INW/exclude.keep" "$INW/.git/info/exclude"; /bin/rm -r "$INW/web"
newtmp INX; inx=$( cd "$INX" && python3 "$ENG" init 2>&1 ); inx_rc=$?
mkdir -p "$INW/nested" && git -C "$INW/nested" init -q
iny=$( cd "$INW/nested" && python3 "$ENG" init 2>&1 ); iny_rc=$?
[ "$inx_rc" -eq 2 ] && printf '%s\n' "$inx" | grep -q 'not in a git repo' && [ -z "$(ls -A "$INX")" ] \
  && [ "$iny_rc" -eq 2 ] && printf '%s\n' "$iny" | grep -q 'already inside the workspace at' && [ ! -e "$INW/nested/.sikstack" ] \
  && ok "init refuses outside git, and inside another workspace's tree, with one line and nothing written" \
  || bad "init's refusals wrong (rc=$inx_rc/$iny_rc) -- $inx / $iny"
# (c) the guard hook (R5: a plugin's settings permissions are ignored): its PreToolUse JSON for each form.
# Run as Claude Code would: the hook's cwd is a repo outside any temp folder; HOME and TMPDIR are fixed.
gd() { python3 -c 'import json,sys; print(json.dumps({"hook_event_name":"PreToolUse","tool_name":sys.argv[1],"cwd":"/Users/tester/repo","tool_input":{"command":sys.argv[2]}}))' "$1" "$2" \
  | HOME=/Users/tester TMPDIR=/var/folders/ab/xyz/T/ CLAUDE_CONFIG_DIR= python3 "$PLUGIN/hooks/guard.py" | python3 -c 'import json,sys; t=sys.stdin.read(); print(json.loads(t)["hookSpecificOutput"]["permissionDecision"] if t.strip() else "pass")'; }
gd_bad=""
# deny: every force push; an rm -rf reaching outside a temp folder, or naming a path the guard cannot read, however the
# shell gets to it (a cd, a variable, $(...), backticks, bash -c, eval, xargs, a heredoc a shell reads, after a comment)
for c in 'git push --force origin main' 'git push -f' 'git push -fu origin x' 'git -C repo push --force-with-lease origin x' 'git push --force-with-lease=main:abc origin' \
    'git push origin +main' 'git push origin +HEAD:refs/heads/x' 'echo ok; git push --force' \
    'rm -rf build' 'rm -fr build' 'rm -r -f build' 'sudo rm -rf /' 'rm -rf /tmp' 'rm -rf /tmp/*' 'rm -rf /tmp/x*' 'rm -rf ~' 'rm -rf $HOME' \
    'rm -rf /tmp/../Users/tester' 'rm -rf /tmp/ok /Users/tester/repo' 'rm -rf $UNSET/x' 'rm -rf "$(pwd)/x"' 'cd x && rm -rf y' 'cd /tmp && cd /Users && rm -rf tester' \
    'find /tmp/x | xargs rm -rf' "bash -c 'rm -rf /Users/tester/repo'" 'bash -lc "rm -rf build"' 'eval rm -rf build' 'echo $(rm -rf build)' 'echo "`rm -rf build`"' \
    $'bash <<\'EOF\'\nrm -rf build\nEOF' $'ls # don\'t\nrm -rf build' 'rm -rf /Users/tester/.claude/projects/-Users-tester-repo' 'rm -rf /Users/tester/.claude/projects'; do
  [ "$(gd Bash "$c")" = deny ] || gd_bad="$gd_bad [deny? $c]"
done
for c in 'playwright-cli --version' 'playwright-cli -s=s goto http://127.0.0.1:3030' 'npm install -g @playwright/cli@0.1.25'; do
  [ "$(gd Bash "$c")" = allow ] || gd_bad="$gd_bad [allow? $c]"
done
# pass: an rm -rf inside a temp folder or a temp session's transcripts, and text that only names the command
for c in 'git push origin main' 'git push -u origin feat/x' 'git push origin --delete feat/x' 'rm -r build' 'rm -f x' 'ls -la' 'playwright-cli open && curl x' 'echo --force' \
    'rm -rf /tmp/x' 'rm -Rf /private/tmp/claude-502/s/scratchpad/walk' 'rm -rf /var/folders/ab/xyz/T/tmp.1' 'rm -rf "$TMPDIR/build"' 'rm -rf /tmp/claude/scratch/*' \
    'SP=/private/tmp/c/s; rm -rf "$SP/walk"' 'export SP=/tmp/a && rm -rf ${SP}/b' 'cd /tmp/work && rm -rf out' "bash -c 'rm -rf /tmp/a'" \
    'rm -rf /Users/tester/.claude/projects/-private-tmp-claude-502-s-scratchpad-probe2' \
    "git commit -m 'guard: allow rm -rf in temp folders'" 'grep -n "x\|rm -rf is never\|y" f' "git grep -n -E 'rm -rf|rm -fr' -- plugins" \
    $'cat > notes.md <<\'EOF\'\nthe guard refuses (rm -rf) outside temp\nEOF' $'git commit -m "$(cat <<\'EOF\'\nno rm -rf here\nEOF\n)"'; do
  [ "$(gd Bash "$c")" = pass ] || gd_bad="$gd_bad [pass? $c]"
done
[ "$(gd Read 'rm -rf /')" = pass ] || gd_bad="$gd_bad [non-Bash]"
gd_reason=$(python3 -c 'import json; print(json.dumps({"tool_name":"Bash","tool_input":{"command":"rm -rf x"}}))' | python3 "$PLUGIN/hooks/guard.py")
gd_junk=$(printf 'not json' | python3 "$PLUGIN/hooks/guard.py"; echo "rc=$?")
[ -z "$gd_bad" ] && printf '%s\n' "$gd_reason" | python3 -c 'import json,sys; o=json.load(sys.stdin)["hookSpecificOutput"]; assert o["hookEventName"]=="PreToolUse" and o["permissionDecisionReason"].startswith("sikstack guard: ") and "\n" not in o["permissionDecisionReason"], o' \
  && [ "$gd_junk" = "rc=0" ] && python3 -c 'import json,sys; h=json.load(open(sys.argv[1]))["hooks"]; assert [m["matcher"] for m in h["PreToolUse"]][0] == "Bash" and len(h["SessionStart"]) == 1, h' "$PLUGIN/hooks/hooks.json" \
  && ok "the guard denies every force-push form (--force, -f, --force-with-lease, a +refspec) and an rm -rf / -fr / -r -f outside a temp folder or unreadable (cd, variables, \$(...), bash -c, eval, xargs, a shell's heredoc), each with a one-line reason; passes one inside a temp folder and text that only names it; allows playwright-cli and its pinned install alone; passes the rest, other tools and bad input through" \
  || bad "the guard hook decided wrong --$gd_bad / $gd_reason / $gd_junk"
# (c2) the executor class (0.24.0): Claude Code puts the subagent's `agent_type` in a PreToolUse hook's input (a plugin
# agent as `sikstack:<name>`, seen in a run of 2.1.336). For slice-executor, code-reader, design-drafter and
# design-critic, in either form, the guard denies the state commands (commits, pushes, stashes, and every engine
# command that records or moves state) in the session's own checkout; reads and the carve-outs pass, fixture work in
# a temp folder outside the session's directory passes, and with no agent_type (the main session, the operator's own
# commands) everything passes. The code reader is blind: its Read, Grep and Glob under .sikstack/ are denied.
ga() { python3 -c 'import json,sys
tool, agent, arg, cwd = sys.argv[1:5]
h = {"hook_event_name": "PreToolUse", "tool_name": tool, "cwd": cwd,
     "tool_input": {"command": arg} if tool == "Bash" else json.loads(arg)}
if agent:
    h["agent_type"] = agent
print(json.dumps(h))' "$1" "$2" "$3" "${4:-$FDW/outer}" \
  | CLAUDE_PROJECT_DIR="${4:-$FDW/outer}" python3 "$PLUGIN/hooks/guard.py" | python3 -c 'import json,sys; t=sys.stdin.read(); print(json.loads(t)["hookSpecificOutput"]["permissionDecision"] if t.strip() else "pass")'; }
newtmp GAX
ga_bad=""
for who in sikstack:slice-executor slice-executor sikstack:code-reader design-drafter sikstack:design-critic; do
  for c in 'sikstack review P1 --verdict pass' 'git commit -m x' 'git -C . push origin feat/x' 'git stash push -u -m t' 'sikstack gate P1 require' \
      'sikstack slice finish P1.S1 --outcome x' 'sikstack phase status P1 done' 'sikstack pr branch P1 --name feat/x' 'sikstack pr team --record solo --evidence x' \
      'sikstack pr rules --rule r --choice ours' 'sikstack worktree start P1' 'sikstack repo convention --confirm --text t --trailers allowed' \
      'sikstack agenda-item add A1 --text t' 'sikstack mark-committed P1.S1' 'sikstack design-publish' 'sikstack link' 'sikstack task new --title t' \
      'echo ok && sikstack close P1' "python3 $PLUGIN/scripts/workflow.py slice start P1.S2"; do
    [ "$(ga Bash "$who" "$c")" = deny ] || ga_bad="$ga_bad [deny? $who: $c]"
  done
  for c in 'sikstack check' 'sikstack next' 'sikstack section P1 Now --append' 'sikstack section P1 Decisions' 'sikstack phase scope P1' \
      'sikstack phase rounds P1' 'sikstack slice new --phase P1 --slice S2 --name x' 'sikstack slice deps P1.S2 --depends-on none' 'sikstack pr check P1' \
      'sikstack pr team' 'sikstack pr rules' 'sikstack cold status' 'sikstack agenda' 'sikstack agenda-show A1' 'sikstack agenda-feedback list' \
      'sikstack library search x' 'sikstack review --help' 'git status' 'git log --oneline' 'git diff HEAD' \
      "cd $GAX/ws && sikstack review P1 --verdict pass" "git -C $GAX/ws commit -m fixture" "SIKSTACK_ROOT=$GAX/ws sikstack slice finish P1.S1"; do
    [ "$(ga Bash "$who" "$c")" = pass ] || ga_bad="$ga_bad [pass? $who: $c]"
  done
  # 0.24.0 (P115 review 2a): pull-request writes, history, worktrees and whole-tree discards in the session's repos,
  # a repository named by --git-dir / --work-tree / GIT_DIR (inline or exported in the same call) from a temp folder,
  # and a push from fixture work to a remote that is not a temp path
  for c in 'gh pr create --draft' 'gh pr merge 1 --merge' 'gh pr ready 1' 'gh pr edit 1 --body x' 'gh pr comment 1 --body x' \
      'git merge x' 'git rebase main' 'git branch -D x' 'git branch --delete --force x' 'git cherry-pick abc' 'git pull' \
      'git reset --hard' 'git checkout -- .' 'git checkout .' 'git clean -fdx' 'git clean -f' 'git restore --staged .' 'git restore .' 'git restore' \
      "git -C $FDW/outer worktree add $GAX/wt HEAD" "git worktree add $GAX/wt2 -b x" \
      "cd $GAX && git --git-dir=$FDW/outer/.git commit -m x" "cd $GAX && git --work-tree $FDW/outer reset --hard" \
      "cd $GAX && GIT_DIR=$FDW/outer/.git git commit -m x" "export GIT_DIR=$FDW/outer/.git; cd $GAX && git commit -m x" \
      "export SIKSTACK_ROOT=$FDW/outer/.sikstack; cd $GAX && sikstack review P1 --verdict pass" \
      "cd $GAX/clone && git push https://github.com/x/y HEAD:main" "cd $GAX/clone && git push git@github.com:x/y.git HEAD" \
      "cd $GAX/clone && git push $FDW/outer HEAD"; do
    [ "$(ga Bash "$who" "$c")" = deny ] || ga_bad="$ga_bad [deny 2a? $who: $c]"
  done
  # (2b) fixture work in a folder held in a variable, a heredoc body (data), read-only stash, help, a path-scoped revert
  for c in 'T=$(mktemp -d); cd "$T" && git init -q && git commit --allow-empty -m x' 'd=$(mktemp -d) && git -C "$d" init -q && git -C $d commit -m x' \
      "T=$GAX/fx; git -C \$T commit -m x" $'cat > notes.md <<\'EOF\'\ngit push origin main\nEOF' \
      $'sikstack section P1 Decisions --append <<\'EOF\'\ngit stash drop\nsikstack gate P1 waive\nEOF' \
      'git stash list' 'git stash show -p' 'git push -h' 'git commit --help' 'gh pr create --help' 'git checkout -- path/to/file.py' \
      'git restore path/to/file.py' 'git restore --staged path/to/file.py' 'git checkout main' 'git clean -nd' 'git branch -d x' 'gh pr view 1' 'gh pr list' \
      'T=$(mktemp -d); git init -q --bare "$T/b.git" && git clone -q "$T/b.git" "$T/c" && git -C "$T/c" push "$T/b.git" HEAD' \
      "cd $GAX/clone && git push $GAX/bare.git HEAD" "cd $GAX && git reset --hard" "git -C $GAX/fx merge x"; do
    [ "$(ga Bash "$who" "$c")" = pass ] || ga_bad="$ga_bad [pass 2b? $who: $c]"
  done
done
# a heredoc fed to a shell runs its body: still judged
[ "$(ga Bash slice-executor $'bash <<\'EOF\'\ngit commit -m x\nEOF')" = deny ] || ga_bad="$ga_bad [heredoc into a shell]"
for c in 'gh pr merge 1' 'git reset --hard' 'git checkout -- .' 'git merge x' "cat $FDW/outer/.sikstack/works/x" \
    "cd $GAX && GIT_DIR=$FDW/outer/.git git commit -m x"; do
  [ "$(ga Bash "" "$c")" = pass ] || ga_bad="$ga_bad [main session 2a? $c]"
  [ "$(ga Bash Explore "$c")" = pass ] || ga_bad="$ga_bad [Explore 2a? $c]"
done
# the blind reader's Bash reads of .sikstack/ (a grep's pattern is not a path); the slice executor may read there
for c in "cat $FDW/outer/.sikstack/works/x" "sed -n 1,5p $FDW/outer/.sikstack/works/x" 'head .sikstack/config.toml' \
    "tail -5 $FDW/outer/.sikstack/works/x" "less $FDW/outer/.sikstack/works/x" "grep -rn foo $FDW/outer/.sikstack/works" \
    "rg foo $FDW/outer/.sikstack" "cd $FDW/outer/.sikstack && cat config.toml" "git -C $FDW/outer/.sikstack log -p"; do
  [ "$(ga Bash sikstack:code-reader "$c")" = deny ] || ga_bad="$ga_bad [blind Bash? $c]"
  [ "$(ga Bash sikstack:slice-executor "$c")" = pass ] || ga_bad="$ga_bad [executor Bash read? $c]"
done
for c in "grep -rn '.sikstack/' $FDW/outer/src" "cat $FDW/outer/README.md"; do
  [ "$(ga Bash sikstack:code-reader "$c")" = pass ] || ga_bad="$ga_bad [blind reads code? $c]"
done
for c in 'sikstack review P1 --verdict pass' 'git commit -m x' 'git push origin feat/x' 'sikstack slice finish P1.S1'; do
  [ "$(ga Bash "" "$c")" = pass ] || ga_bad="$ga_bad [main session? $c]"
  [ "$(ga Bash Explore "$c")" = pass ] || ga_bad="$ga_bad [Explore? $c]"
done
# fixture work in a temp folder that IS the session's directory (an ablation run's own cwd) is the session's own state
[ "$(ga Bash slice-executor "cd $GAX/ws && sikstack review P1 --verdict pass" "$GAX/ws")" = deny ] || ga_bad="$ga_bad [session in temp]"
[ "$(ga Bash slice-executor "cd $FDW/outer/b && sikstack review P1 --verdict pass")" = deny ] || ga_bad="$ga_bad [cd inside the project]"
for t in 'Read:{"file_path": "/r/.sikstack/works/phases/active/P1/phase.json"}' 'Grep:{"pattern": "x", "path": "/r/.sikstack"}' \
    'Glob:{"pattern": "**/*.md", "path": "/r/.sikstack/works"}' 'Glob:{"pattern": ".sikstack/**/result.md"}' 'Read:{"file_path": ".sikstack/config.toml"}'; do
  [ "$(ga "${t%%:*}" sikstack:code-reader "${t#*:}")" = deny ] || ga_bad="$ga_bad [blind? $t]"
  [ "$(ga "${t%%:*}" code-reader "${t#*:}")" = deny ] || ga_bad="$ga_bad [blind bare? $t]"
  [ "$(ga "${t%%:*}" sikstack:slice-executor "${t#*:}")" = pass ] || ga_bad="$ga_bad [executor reads? $t]"
  [ "$(ga "${t%%:*}" "" "${t#*:}")" = pass ] || ga_bad="$ga_bad [main reads? $t]"
done
for t in 'Read:{"file_path": "/r/src/app.py"}' 'Grep:{"pattern": "sikstack", "path": "/r/src"}' 'Glob:{"pattern": "**/*.py"}' 'Read:{"file_path": "/r/.sikstackrc"}' \
    'Grep:{"pattern": "STATE_DIR|/.sikstack/", "path": "/r/src"}'; do
  [ "$(ga "${t%%:*}" sikstack:code-reader "${t#*:}")" = pass ] || ga_bad="$ga_bad [reader reads code? $t]"
done
ga_reason=$(python3 -c 'import json; print(json.dumps({"tool_name":"Bash","agent_type":"sikstack:slice-executor","cwd":"/r","tool_input":{"command":"sikstack review P1 --verdict pass"}}))' | CLAUDE_PROJECT_DIR=/r python3 "$PLUGIN/hooks/guard.py")
[ -z "$ga_bad" ] && printf '%s\n' "$ga_reason" | python3 -c 'import json,sys; o=json.load(sys.stdin)["hookSpecificOutput"]; r=o["permissionDecisionReason"]; assert r.startswith("sikstack guard: ") and "orchestrator" in r and "\n" not in r, r' \
  && python3 -c 'import json,sys; h=json.load(open(sys.argv[1]))["hooks"]["PreToolUse"]; assert [m["matcher"] for m in h] == ["Bash", "Read|Grep|Glob"] and all("guard.py" in e["hooks"][0]["command"] for e in h), h' "$PLUGIN/hooks/hooks.json" \
  && ok "the guard denies the executor class (slice-executor, code-reader, design-drafter, design-critic, with or without sikstack:) every state command in the session's checkout, naming the orchestrator, and the pull-request writes, merges, rebases, forced branch deletes, worktree adds, whole-tree discards, a --git-dir / --work-tree / GIT_DIR naming the session's repo from a temp folder and a push from fixture work to a non-temp remote; passes their reads and carve-outs, fixture work in a temp folder (a mktemp or literal variable too), heredoc bodies, stash list/show, -h/--help, a path-scoped revert, the main session and Explore; and keeps the code reader's Read, Grep, Glob and Bash reads out of .sikstack/ (a grep pattern is not a path)" \
  || bad "the guard's executor class decided wrong --$ga_bad / $ga_reason"
# (c2, 0.40.0) sikstack:Explore's Bash: a whole `sikstack find` or `sikstack cold fetch` passes; anything else, a chain, a
# redirect or a substitution on one is denied. The bare Explore (Claude Code's own) is judged as before (above).
ge_bad=""
for c in 'sikstack find libra runner' 'sikstack find "calm reader" --limit 3 --versions' 'sikstack cold fetch P117'; do
  [ "$(ga Bash sikstack:Explore "$c")" = pass ] || ge_bad="$ge_bad [pass? $c]"
done
for c in 'cat README.md' 'git log' 'sikstack next' 'sikstack review P1 --verdict pass' 'sikstack find x; rm -f y' 'sikstack find x > o.txt' \
    'sikstack find $(whoami)' 'sikstack find x && git commit -m y' 'sikstack cold search x'; do
  [ "$(ga Bash sikstack:Explore "$c")" = deny ] || ge_bad="$ge_bad [deny? $c]"
done
[ -z "$ge_bad" ] && ok "the guard lets sikstack:Explore's Bash run only a whole sikstack find or sikstack cold fetch call: any other command, a chain, a redirect or a substitution is denied" \
  || bad "sikstack:Explore's Bash guard wrong --$ge_bad"
# (d) the SessionStart hook on every source: a fresh, resumed, cleared, compacted or forked session gets the card
# (the contract, at most 4,096 B) inside a workspace; a compaction gets the card and then the resume card in one hook,
# within Claude Code's 10,000-character cap on a hook's stdout (an oversized resume card is cut, never the card);
# outside any workspace one line, never a resume card. hooks.json's one SessionStart entry names all five sources,
# so dropping one fails here. Each source runs as Claude Code would: every entry whose matcher matches it.
if python3 - "$PLUGIN" "$FDW/outer/a/inner/src/deep" "$FDW/plugin" <<'PY'
import json, os, re, subprocess, sys
from pathlib import Path
plugin, inside, outside = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
contract = (plugin / "contract.md").read_text(encoding="utf-8").rstrip("\n")
entries = json.loads((plugin / "hooks/hooks.json").read_text())["hooks"]["SessionStart"]
env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_DATA")}
def session(source, cwd):
    out = []
    for e in entries:
        m = e.get("matcher", "")
        if m in ("", "*") or re.fullmatch(m, source):
            for h in e["hooks"]:
                p = subprocess.run(h["command"].replace("${CLAUDE_PLUGIN_ROOT}", str(plugin)), shell=True, env=env,
                                   input=json.dumps({"session_id": "t", "source": source, "cwd": cwd}), capture_output=True, text=True)
                assert p.returncode == 0, (source, p.returncode, p.stderr)
                out.append(p.stdout)
    return out
for source in ("startup", "resume", "clear", "compact", "fork"):
    out = session(source, inside)
    assert len(out) == 1, (source, len(out))  # one hook per source: the order inside it is the order the session sees
    text = out[0]
    assert text.startswith(contract + "\n\n"), (source, text[:200])
    card = text.split("\ncompaction=done source=compact\n")[0]
    assert len(card.encode("utf-8")) <= 4096 and card.count("\n") == contract.count("\n") + 3, (source, len(card.encode()))
    assert "Nothing is pushed, merged or paid for without the operator's word" in card, source
    if source == "compact":
        assert "\ncompaction=done source=compact\n" in text and re.search(r"^pointer: phase P7 ", text, re.M), text[-600:]
        assert text.index("compaction=done") > text.index("Reports are truthful"), "the resume card came before the card"
    else:
        assert "compaction=done" not in text and "pointer:" not in text, (source, text[-300:])
    assert len(text) <= 10000, (source, len(text))
for source in ("startup", "compact", "clear"):
    out = "".join(session(source, outside))
    assert out.count("\n") == 1 and "no .sikstack/ workspace is here" in out and "compaction=done" not in out, (source, out)
# the cap: an oversized resume card is cut to fit, the card kept whole
sys.path.insert(0, str(plugin / "hooks")); import session_start as ss
big = ss.fit("C" * 4000 + "\n", "".join(f"line {i} " + "x" * 90 + "\n" for i in range(200)))
assert len(big) <= ss.HOOK_CAP and big.startswith("C" * 4000 + "\n") and big.rstrip("\n").endswith(ss.CUT_LINE), len(big)
small = ss.fit("C\n", "r\n"); assert small == "C\n\nr\n", repr(small)
PY
then ok "the SessionStart hook prints the card (the contract, at most 4,096 B) on startup, resume, clear, compact and fork inside a workspace; on compact the card comes first and the resume card after it, within the 10,000-character cap (an oversized resume card is cut); outside a workspace one line and no resume card"
else bad "the SessionStart hook missed a source, an order or a cap (above)"; fi
# (d2) the SubagentStart hook (0.24.0): a subagent never gets the SessionStart card, so the executor class gets the
# contract as additionalContext. Each agent_type runs as Claude Code would (every entry whose matcher, a regex for a
# plugin-scoped name, matches it), and the script alone is asked too, so a drifted matcher still gives nothing to
# others: the four (sikstack:<name> and bare) get contract.md exactly; Explore, sikstack:Explore, general-purpose,
# a lookalike name and the main session (no agent_type) get nothing; bad input exits 0 silent.
if python3 - "$PLUGIN" "$FDW/outer" <<'PY'
import json, os, re, subprocess, sys
from pathlib import Path
plugin, cwd = Path(sys.argv[1]), sys.argv[2]
contract = (plugin / "contract.md").read_text(encoding="utf-8").rstrip("\n")
entries = json.loads((plugin / "hooks/hooks.json").read_text())["hooks"]["SubagentStart"]
script = plugin / "hooks/subagent_start.py"
def run(cmd, agent, at=None):
    hook = {"session_id": "t", "hook_event_name": "SubagentStart", "cwd": at or cwd, "agent_id": "a1"}
    if agent is not None:
        hook["agent_type"] = agent
    p = subprocess.run(cmd, shell=True, input=json.dumps(hook), capture_output=True, text=True)
    assert p.returncode == 0 and not p.stderr, (agent, p.returncode, p.stderr)
    return p.stdout
def dispatched(agent):
    out = []
    for e in entries:
        m = e.get("matcher", "")
        if m in ("", "*") or (agent is not None and re.fullmatch(m, agent)):
            out += [run(h["command"].replace("${CLAUDE_PLUGIN_ROOT}", str(plugin)), agent) for h in e["hooks"]]
    return [o for o in out if o.strip()]
for name in ("slice-executor", "code-reader", "design-drafter", "design-critic"):
    for agent in (f"sikstack:{name}", name):
        outs = dispatched(agent)
        assert len(outs) == 1, (agent, outs)
        o = json.loads(outs[0])["hookSpecificOutput"]
        assert o == {"hookEventName": "SubagentStart", "additionalContext": contract}, (agent, o)
for agent in ("Explore", "sikstack:Explore", "general-purpose", "sikstack:pr-reader", "other:slice-executor", "sikstack:slice-executor2", None):
    assert dispatched(agent) == [], agent
    assert run(f'python3 "{script}"', agent) == "", agent
p = subprocess.run(["python3", str(script)], input="not json", capture_output=True, text=True)
assert p.returncode == 0 and p.stdout == "", p
# outside a worktree the output is 0.27.0's, byte for byte (one JSON line of the contract alone)
old = json.dumps({"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": contract}}) + "\n"
for at in (cwd, "/tmp/claude/worktreesish/x", "/r/.claude/worktree/P1-x", "/r/claude/worktrees/P1-x"):
    assert run(f'python3 "{script}"', "sikstack:slice-executor", at) == old, at
# in a phase worktree (the host's, or a repo inside it): the contract, then the four worktree rules
brief = ("One plain command per Bash call: no `&&`, `;`, pipes, heredocs or `cd`.", "File changes by Edit/Write.",
         "(`playwright-cli run-code --filename <file>`), never an inline eval string.", "read by its absolute path.")
for at in ("/h/.claude/worktrees/P1-toy", "/h/.claude/worktrees/P1-toy/platform"):
    for agent in ("sikstack:slice-executor", "code-reader"):
        text = json.loads(run(f'python3 "{script}"', agent, at))["hookSpecificOutput"]["additionalContext"]
        assert text.startswith(contract + "\n\n## In this phase worktree\n") and all(b in text for b in brief), (at, agent, text[len(contract):])
    for agent in ("Explore", "general-purpose", None):
        assert run(f'python3 "{script}"', agent, at) == "", (at, agent)
PY
then ok "the SubagentStart hook gives slice-executor, code-reader, design-drafter and design-critic (sikstack: or bare) contract.md as additionalContext (0.27.0's bytes outside a worktree; under .claude/worktrees/ the four worktree rules after it), and nothing to Explore, other agents or the main session"
else bad "the SubagentStart hook gave the wrong agents the contract, or none to the executor class (above)"; fi
# (e) the shipped text (C3): no skill, agent, contract or template line names the engine by a workflow/scripts path or a
# script path, a sync-agents step, or a plugin agent without its sikstack: prefix (a bare Explore reaches the
# built-in one); the bin/ commands exist and run.
# The templates `init` seeds (docs, works, config.toml, gitattributes) get the engine-path and old-layout checks too: a
# planted `python3 scripts/workflow.py` line in a copy's templates fails the scan.
shipped_scan() { python3 - "$1" <<'PY'
import re, sys
from pathlib import Path
root = Path(sys.argv[1])
texts = sorted(list((root / "skills").rglob("*.md")) + list((root / "agents").glob("*.md")) + [root / "contract.md"])
templates = sorted(f for f in (root / "templates").rglob("*") if f.is_file())
agents = sorted(p.stem for p in (root / "agents").glob("*.md"))
assert agents == ["Explore", "code-reader", "design-critic", "design-drafter", "slice-executor"], agents
assert len(templates) >= 9, [str(t) for t in templates]
hyph = "|".join(a for a in agents if "-" in a)
problems = []
for f in texts + templates:
    for n, line in enumerate(f.read_text(encoding="utf-8").split("\n"), 1):
        where = f"{f.relative_to(root)}:{n}"
        if re.match(r"^name:\s", line):
            continue
        if re.search(r"workflow/scripts|scripts/workflow\.py|adapters/claude_code/adapter\.py|(?<![\w-])adapter\.py\b|sync-agents|executors\.toml", line):
            problems.append(f"{where}: engine path: {line.strip()[:120]}")
        # the old layout: the old state folder (named only as "an old workflow/ install"); works/backlog.md, the old
        # engine's dashboard path, is the plugin's own again since 0.8.0
        if re.search(r"(?<!old )(?<![\w./-])workflow/", line):
            problems.append(f"{where}: old layout: {line.strip()[:120]}")
        if f in templates:
            continue
        if re.search(r"(?<![\w:/.-])(" + hyph + r")(?![\w-]|\.md)", line):
            problems.append(f"{where}: unprefixed agent: {line.strip()[:120]}")
        if re.search(r"`Explore`|subagent_type[:=]\s*`?(Explore|" + hyph + r")\b", line):
            problems.append(f"{where}: unprefixed Explore or subagent_type: {line.strip()[:120]}")
assert not problems, "\n".join(problems)
PY
}
newtmp SCW; cp -R "$PLUGIN" "$SCW/plugin"; printf 'Run `python3 scripts/workflow.py next` first.\n' >> "$SCW/plugin/templates/docs/qa.md"
sc_plant=$(shipped_scan "$SCW/plugin" 2>&1); sc_plant_rc=$?
if shipped_scan "$PLUGIN" && [ "$sc_plant_rc" -ne 0 ] && printf '%s\n' "$sc_plant" | grep -q 'templates/docs/qa.md:[0-9]*: engine path: Run `python3 scripts/workflow.py next`'; then
  ok "no shipped skill, agent, contract or template line names workflow/scripts, a script path, sync-agents, executors.toml or the old workflow/ layout, nor (outside templates) a plugin agent without its sikstack: prefix; a planted template line fails the scan"
else bad "a shipped line names an engine path, the old layout or an unprefixed plugin agent, or the planted template line passed (rc=$sc_plant_rc) -- $sc_plant"; fi
bin_out=$( cd "$FDW/outer/b/c" && "$SK" next 2>&1 | grep -x 'current_phase=P1'; cd "$FDW/outer/b/c" && "$SKA" route --explore 2>&1 | grep -x 'subagent_type=sikstack:Explore' )
[ -x "$SK" ] && [ -x "$SKA" ] && [ "$(printf '%s\n' "$bin_out" | wc -l | tr -d ' ')" = 2 ] \
  && ok "bin/sikstack and bin/sikstack-adapter run the engine and the adapter as bare commands" || bad "the bin/ commands did not run -- $bin_out"
# (g) the friction offer: a refused or failed command (exit 1 or 2) ends with one line naming /sikstack:feedback, once,
# on stderr; never on a success, an advice exit, a dry run, a check's verdict, feedback itself, the finder's
# no-workspace line, a run nested in another engine run, or the SessionStart hook; the contract and sik-mode say to
# relay it once and send only on a yes.
unset SIKSTACK_NO_OFFER   # the offer as a user's session sees it; set again after (g)
OFFER="If this looks like sikstack's fault, \`/sikstack:feedback\` drafts a short report and sends it only on a yes."
of() { ( cd "$FDW/outer/b/c" && "$@" ) 2>&1 >/dev/null; }
ofn() { printf '%s\n' "$1" | grep -cxF "$OFFER"; }  # the offer line itself (the hook's card names the skill in the contract)
of_ref=$(of "$SK" slice status P9.S1 done); of_use=$(of "$SK" no-such-command); of_crash=$(of "$SKA" route NOPE.S9)
of_ok=$(of "$SK" next); of_adv=$(of "$SK" gate P1); of_help=$(of "$SK" slice --help)
of_dry=$(of "$SK" section P1 Nope --to-topic x --dry-run); of_mig=$(of "$SK" migrate)
printf '## Summary\n\nSee P51.\n' > "$FDW/leaky.md"; of_pr=$(of "$SK" pr check --body "$FDW/leaky.md")
of_fb=$(of "$SK" feedback --data-dir "$FDW/nodata" --message hi); of_none=$(cd "$FDW" && "$SK" next 2>&1)
of_nest=$(cd "$FDW/outer/b/c" && SIKSTACK_NO_OFFER=1 "$SK" slice status P9.S1 done 2>&1)
of_hook=$(cd "$FDW" && printf '{"source":"compact","cwd":"%s"}' "$FDW/outer/b/c" | env -u CLAUDE_PROJECT_DIR python3 "$PLUGIN/hooks/session_start.py" 2>&1)
if [ "$(ofn "$of_ref")" = 1 ] && [ "$(printf '%s\n' "$of_ref" | tail -1)" = "$OFFER" ] && printf '%s\n' "$of_ref" | head -1 | grep -q '^slice not found: P9.S1$' \
    && [ "$(ofn "$of_use")" = 1 ] && [ "$(printf '%s\n' "$of_use" | tail -1)" = "$OFFER" ] && [ "$(ofn "$of_crash")" = 1 ] \
    && [ "$(ofn "$of_ok$of_adv$of_help$of_dry$of_mig$of_pr$of_fb$of_none$of_nest$of_hook")" = 0 ] && ( cd "$FDW/outer/b/c" && "$SK" pr check --body "$FDW/leaky.md" 2>/dev/null ) | grep -q '^leak=phase_id:P51 ' \
    && ! grep -q 'sikstack:feedback' "$PLUGIN"/hooks/guard*.py; then
  ok "a refused command, a usage error and an adapter refusal each end with the one /sikstack:feedback line; a success, gate's advice, --help, a dry run, migrate's dry run, pr check's verdict, feedback, the no-workspace line, a nested run and the SessionStart hook print none"
export SIKSTACK_NO_OFFER=1
else export SIKSTACK_NO_OFFER=1; bad "the friction offer -- refused=[$of_ref] usage=[$(printf '%s' "$of_use" | tail -1)] adapter=[$of_crash] ok=[$of_ok] advice=[$of_adv] dry=[$of_dry] migrate=[$of_mig] pr=[$(printf '%s' "$of_pr" | tail -2)] fb=[$of_fb] none=[$of_none] nested=[$of_nest]"; fi
# (f) the plugin's manifest: valid JSON naming sikstack with a semver version; `claude plugin validate` where the CLI is installed (CI has none).
if python3 -c 'import json,re,sys; m=json.load(open(sys.argv[1])); assert m["name"]=="sikstack" and re.fullmatch(r"\d+\.\d+\.\d+", m["version"]), m' "$PLUGIN/.claude-plugin/plugin.json"; then
  ok "plugin.json names sikstack with a semver version"
else bad "plugin.json is not a sikstack manifest with a semver version"; fi
if command -v claude >/dev/null 2>&1; then
  pv=$(claude plugin validate "$PLUGIN" 2>&1); pv_rc=$?
  [ "$pv_rc" = 0 ] && ok "claude plugin validate passes on the plugin folder" || bad "claude plugin validate failed (rc $pv_rc) -- $(printf '%s\n' "$pv" | tail -3)"
else echo "note: claude CLI not installed; plugin validate skipped"; fi
