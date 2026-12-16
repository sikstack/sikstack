# tests/smoke/43-guard.sh: the guard hook's decisions, cut off from Test 29 (21-plugin.sh) to keep that file under
# the read cap's near line (scripts/wf_caps.py). Test 29b, after Test 29 (smoke.sh's SMOKE_NEEDS): it reads $FDW/outer, Test 29's nested
# workspaces, as the session's checkout.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 29b: the guard hook -- its PreToolUse decisions: every force push and an rm -rf outside a temp folder denied, playwright-cli allowed; the executor class's state commands in the session's checkout denied, its reads, carve-outs and fixture work passed; the code reader kept out of .sikstack/ =="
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
      'echo ok && sikstack close P1' "python3 $PLUGIN/scripts/workflow.py slice start P1.S2" 'sikstack pr components --record --repo a' \
      'X=1 sikstack pr  carve P1 --stack w=a' "echo && python3 $PLUGIN/scripts/workflow.py pr components --record=x"; do
    [ "$(ga Bash "$who" "$c")" = deny ] || ga_bad="$ga_bad [deny? $who: $c]"
  done
  for c in 'sikstack check' 'sikstack next' 'sikstack section P1 Now --append' 'sikstack section P1 Decisions' 'sikstack phase scope P1' \
      'sikstack phase rounds P1' 'sikstack slice new --phase P1 --slice S2 --name x' 'sikstack slice deps P1.S2 --depends-on none' 'sikstack pr check P1' \
      'sikstack pr team' 'sikstack pr components' 'sikstack pr rules' 'sikstack cold status' 'sikstack agenda' 'sikstack agenda-show A1' 'sikstack agenda-feedback list' \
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
  && python3 -c 'import json,sys; h=json.load(open(sys.argv[1]))["hooks"]["PreToolUse"]; assert [m["matcher"] for m in h] == ["Bash", "Read|Grep|Glob", "EnterWorktree"] and all("guard.py" in e["hooks"][0]["command"] for e in h), h' "$PLUGIN/hooks/hooks.json" \
  && ok "the guard denies the executor class (slice-executor, code-reader, design-drafter, design-critic, with or without sikstack:) every state command in the session's checkout, naming the orchestrator, and the pull-request writes, merges, rebases, forced branch deletes, worktree adds, whole-tree discards, a --git-dir / --work-tree / GIT_DIR naming the session's repo from a temp folder and a push from fixture work to a non-temp remote; passes their reads and carve-outs, fixture work in a temp folder (a mktemp or literal variable too), heredoc bodies, stash list/show, -h/--help, a path-scoped revert, the main session and Explore; and keeps the code reader's Read, Grep, Glob and Bash reads out of .sikstack/ (a grep pattern is not a path)" \
  || bad "the guard's executor class decided wrong --$ga_bad / $ga_reason"

# ---------------------------------------------------------------------------
echo "== Test 29c: the guard's EnterWorktree check -- a path that is a worktree of another repository than the session folder's, and not of one nested in it, is denied naming the folder to cd to; the owner's folder, a subfolder of it, a nested repo's worktree, a relative path, a name-only call, a non-git folder, a path that is no worktree and bad input pass silently =="
# Claude Code (2.1.347) asks a safety question for such a call and then refuses it ("is not a registered worktree of");
# the hook's cwd is the session's folder, which a Bash cd moves. Scratch repos: a host H, a repo n nested in it, an
# unrelated repo O, each with a worktree.
newtmp EWT
ew_git() { git -c user.email=t@example.com -c user.name=t -c init.defaultBranch=main "$@" >/dev/null 2>&1; }
for r in "$EWT/H" "$EWT/H/n" "$EWT/O"; do mkdir -p "$r" && ew_git -C "$r" init -q && ew_git -C "$r" commit -q --allow-empty -m init; done
mkdir -p "$EWT/H/sub" "$EWT/plain"
ew_git -C "$EWT/H" worktree add -q -b w "$EWT/H/.claude/worktrees/w"
ew_git -C "$EWT/H/n" worktree add -q -b nw "$EWT/H/n/.claude/worktrees/nw"
ew_git -C "$EWT/O" worktree add -q -b ow "$EWT/O-wt"
EWH=$(cd "$EWT/H" && pwd -P)
ew() { python3 -c 'import json,sys; print(json.dumps({"hook_event_name":"PreToolUse","tool_name":"EnterWorktree","cwd":sys.argv[1],"tool_input":json.loads(sys.argv[2])}))' "$1" "$2" \
  | python3 "$PLUGIN/hooks/guard.py"; }
ew_bad=""
ew_out=$(ew "$EWT/H/n" "{\"path\": \"$EWT/H/.claude/worktrees/w\"}")
printf '%s\n' "$ew_out" | python3 -c 'import json,sys; o=json.load(sys.stdin)["hookSpecificOutput"]; r=o["permissionDecisionReason"]
assert o["permissionDecision"]=="deny" and r.startswith("sikstack guard: ") and "run `cd %s` in Bash" % sys.argv[1] in r and "\n" not in r, r' "$EWH" 2>/dev/null \
  || ew_bad="$ew_bad [nested cwd, host worktree: $ew_out]"
ew_out=$(ew "$EWT/O" "{\"path\": \"$EWT/H/.claude/worktrees/w\"}")
printf '%s\n' "$ew_out" | grep -qF "run \`cd $EWH\` in Bash" || ew_bad="$ew_bad [unrelated repo: $ew_out]"
ew_out=$(ew "$EWT/H/.claude/worktrees/w" "{\"path\": \"$EWT/O-wt\"}")
printf '%s\n' "$ew_out" | grep -qF "run \`cd $(cd "$EWT/O" && pwd -P)\` in Bash" || ew_bad="$ew_bad [host worktree to O's: $ew_out]"
for c in "$EWT/H|{\"path\": \"$EWT/H/.claude/worktrees/w\"}" "$EWT/H/sub|{\"path\": \"$EWT/H/.claude/worktrees/w\"}" \
    "$EWT/H/.claude/worktrees/w|{\"path\": \"$EWT/H/.claude/worktrees/w\"}" "$EWT/H|{\"path\": \"$EWT/H/n/.claude/worktrees/nw\"}" \
    "$EWT/H/n|{\"path\": \"$EWT/H/n/.claude/worktrees/nw\"}" "$EWT/H|{\"path\": \".claude/worktrees/w\"}" "$EWT/H/n|{\"name\": \"x\"}" "$EWT/H/n|{}" \
    "$EWT/plain|{\"path\": \"$EWT/H/.claude/worktrees/w\"}" "$EWT/H/n|{\"path\": \"$EWT/H/sub\"}" "$EWT/H/n|{\"path\": \"$EWT/gone\"}" \
    "$EWT/H/n|{\"path\": 7}" "$EWT/H/n|{\"path\": \"\"}" "relative/n|{\"path\": \"$EWT/H/.claude/worktrees/w\"}"; do
  ew_out=$(ew "${c%%|*}" "${c#*|}"; echo "rc=$?")
  [ "$ew_out" = "rc=0" ] || ew_bad="$ew_bad [silent? $c: $ew_out]"
done
for j in 'not json' '[]' '{"tool_name":"EnterWorktree"}' '{"tool_name":"EnterWorktree","tool_input":"x","cwd":"/"}' \
    "{\"tool_name\":\"EnterWorktree\",\"tool_input\":{\"path\":\"$EWT/H/.claude/worktrees/w\"}}" \
    "{\"tool_name\":\"EnterWorktree\",\"cwd\":7,\"tool_input\":{\"path\":\"$EWT/H/.claude/worktrees/w\"}}"; do
  ew_out=$(printf '%s' "$j" | python3 "$PLUGIN/hooks/guard.py"; echo "rc=$?")
  [ "$ew_out" = "rc=0" ] || ew_bad="$ew_bad [bad input? $j: $ew_out]"
done
[ -z "$ew_bad" ] && python3 -c 'import json,sys; h=json.load(open(sys.argv[1]))["hooks"]["PreToolUse"]; e=[m for m in h if m["matcher"]=="EnterWorktree"]; assert len(e)==1 and "guard.py" in e[0]["hooks"][0]["command"], h' "$PLUGIN/hooks/hooks.json" \
  && ok "the guard denies EnterWorktree on a worktree of another repository than the session folder's (a nested repo's folder, an unrelated repo, another repo's worktree), naming the owner's folder to cd to in one line; passes silently the owner's folder, a subfolder, its worktree, a nested repo's worktree, a relative path, a name-only call, a non-git folder, a path that is no worktree, and bad input" \
  || bad "the guard's EnterWorktree check decided wrong --$ew_bad"

# ---------------------------------------------------------------------------
echo "== Test 106b: orchestrator-only commands (P157) -- every command the decompose playbook's orchestrator-only line names, as written (the engine's name before it), is denied for sikstack:slice-executor by hooks/guard.py, repo check --fast among them; plain repo check and repo list stay allowed for the executor, and the main thread stays allowed on repo check --fast =="
gx() { python3 -c 'import json,sys
h = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": "/Users/tester/repo", "tool_input": {"command": sys.argv[2]}}
if sys.argv[1]:
    h["agent_type"] = sys.argv[1]
print(json.dumps(h))' "$1" "$2" \
  | HOME=/Users/tester CLAUDE_PROJECT_DIR=/Users/tester/repo python3 "$PLUGIN/hooks/guard.py" | python3 -c 'import json,sys; t=sys.stdin.read(); print(json.loads(t)["hookSpecificOutput"]["permissionDecision"] if t.strip() else "pass")'; }
gx_line=$(grep '^- \*\*Orchestrator-only commands:\*\*' "$PLUGIN/skills/do-whole-phase/playbooks/decompose.md")
gx_bad=""; gx_n=0
while IFS= read -r gx_c; do
  [ -n "$gx_c" ] || continue
  gx_n=$((gx_n + 1))
  [ "$(gx sikstack:slice-executor "sikstack $gx_c")" = deny ] || gx_bad="$gx_bad [deny? $gx_c]"
done <<GXEOF
$(printf '%s\n' "$gx_line" | grep -o '`[^`]*`' | tr -d '`')
GXEOF
for gx_c in 'sikstack repo check' 'sikstack repo check --repo platform' 'sikstack repo list'; do
  [ "$(gx sikstack:slice-executor "$gx_c")" = pass ] || gx_bad="$gx_bad [executor pass? $gx_c]"
done
[ "$(gx "" "sikstack repo check --fast 'make test' --repo platform")" = pass ] || gx_bad="$gx_bad [main thread pass? repo check --fast]"
[ "$(gx sikstack:slice-executor "sikstack repo check --fast='make test'")" = deny ] || gx_bad="$gx_bad [deny? --fast=]"
[ -z "$gx_bad" ] && [ "$gx_n" -ge 10 ] && printf '%s\n' "$gx_line" | grep -qF '`repo check --fast`' \
  && ok "every one of the $gx_n commands the playbook names as the orchestrator's is denied for the slice executor (repo check --fast among them); repo check, repo list and the main thread's repo check --fast pass" \
  || bad "Test 106b: the playbook's orchestrator-only line and the guard disagree (n=$gx_n) --$gx_bad"
