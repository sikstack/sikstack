# tests/smoke/43-guard.sh: the guard hook's decisions, cut off from Test 29 (21-plugin.sh) to keep that file under
# the read cap's near line (scripts/wf_caps.py). Test 29b, after Test 29 (smoke.sh's SMOKE_NEEDS): it reads $FDW/outer, Test 29's nested
# workspaces, as the session's checkout.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 29b: the guard hook refuses only for an invariant or valid workflow state, and each reason names which -- every session: a force push, an rm -rf outside a temp folder, Ready and merge of a held PR; the executor class: a push to a real remote, pull-request writes, the engine's sign-offs and records, the shared stash, a forced branch delete, a whole-tree discard, a forced remove of a worktree outside temp, each in every form the one reader sees through; commits, merges, worktree adds, reads of .sikstack/, quoted text, redirects, a mktemp variable, fixture work and an unrelated PR pass =="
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
    $'bash <<\'EOF\'\nrm -rf build\nEOF' $'ls # don\'t\nrm -rf build' 'rm -rf /Users/tester/.claude/projects/-Users-tester-repo' 'rm -rf /Users/tester/.claude/projects' \
    'rm -rf build 2>/dev/null' 'rm -rf /tmp/a >f build' '2>/dev/null rm -rf build' $'true && \\\n  git push --force' $'rm -rf \\\n  build' \
    'd=$(mktemp -d ./probe.XXXX); rm -rf "$d"' 'd=$(mktemp -d "$UNSET/x.XXXX"); rm -rf "$d"' 'd=$(mktemp -d); d=build; rm -rf "$d"' 'timeout 9 bash -c "rm -rf build"' \
    'ls | xargs -0 rm -rf' 'timeout 60 rm -rf build' "echo x | xargs -0 sh -c 'rm -rf build'"; do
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
    $'cat > notes.md <<\'EOF\'\nthe guard refuses (rm -rf) outside temp\nEOF' $'git commit -m "$(cat <<\'EOF\'\nno rm -rf here\nEOF\n)"' \
    'rm -rf /tmp/x 2>/dev/null' 'rm -rf /tmp/x >/dev/null 2>&1; ls' 'rm -rf /tmp/x &>/dev/null' $'rm -rf \\\n  /tmp/x' 'd=$(mktemp -d); rm -rf "$d"' \
    'd="$(mktemp -d "$TMPDIR/probe-XXXX")" && rm -rf "$d/a" 2>/dev/null' 'd=$(mktemp -d -t probe) && rm -rf $d' 'rm -rf "$(mktemp -d)"' 'git push origin main 2>&1 | tail -3' \
    'ls | xargs echo rm -rf' 'find . -print0 | xargs -0 echo rm -rf' "ls | xargs -t printf 'rm -rf %s\n'" 'git ls-files -z | xargs -0 /bin/echo git push --force origin'; do
  [ "$(gd Bash "$c")" = pass ] || gd_bad="$gd_bad [pass? $c]"
done
[ "$(gd Read 'rm -rf /')" = pass ] || gd_bad="$gd_bad [non-Bash]"
gd_reason=$(python3 -c 'import json; print(json.dumps({"tool_name":"Bash","tool_input":{"command":"rm -rf x"}}))' | python3 "$PLUGIN/hooks/guard.py")
gd_junk=$(printf 'not json' | python3 "$PLUGIN/hooks/guard.py"; echo "rc=$?")
[ -z "$gd_bad" ] && printf '%s\n' "$gd_reason" | python3 -c 'import json,sys; o=json.load(sys.stdin)["hookSpecificOutput"]; assert o["hookEventName"]=="PreToolUse" and o["permissionDecisionReason"].startswith("sikstack guard: ") and "\n" not in o["permissionDecisionReason"], o' \
  && [ "$gd_junk" = "rc=0" ] && python3 -c 'import json,sys; h=json.load(open(sys.argv[1]))["hooks"]; assert [m["matcher"] for m in h["PreToolUse"]][0] == "Bash" and len(h["SessionStart"]) == 1, h' "$PLUGIN/hooks/hooks.json" \
  && ok "the guard denies every force-push form (--force, -f, --force-with-lease, a +refspec) and an rm -rf / -fr / -r -f outside a temp folder or unreadable (cd, variables, \$(...), bash -c, eval, xargs, a shell's heredoc, a continued line, beside a redirect), each with a one-line reason; passes one inside a temp folder (a redirect after it, a mktemp variable) and text that only names or prints it; allows playwright-cli and its pinned install alone; passes the rest, other tools and bad input through" \
  || bad "the guard hook decided wrong --$gd_bad / $gd_reason / $gd_junk"
# (c2) the executor class (0.24.0): Claude Code puts the subagent's `agent_type` in a PreToolUse hook's input (a plugin
# agent as `sikstack:<name>`, seen in a run of 2.1.336). For slice-executor, code-reader, design-drafter and
# design-critic, in either form, the guard refuses what an invariant or valid workflow state covers; everything else
# passes, and with no agent_type (the main session, the operator's own commands) all of it does.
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
  for c in 'sikstack review P1 --verdict pass' 'git -C . push origin feat/x' 'git stash push -u -m t' 'sikstack gate P1 waive --note x' \
      'sikstack gate P1 clear --words ok' 'sikstack gate --walkthrough w P1 open' 'sikstack slice finish P1.S1 --outcome x' 'sikstack phase status P1 done' \
      'sikstack pr team --record solo --evidence x' 'sikstack worktree start P1' 'sikstack repo convention --confirm --text t --trailers allowed' \
      'sikstack agenda-accept A1' 'sikstack agenda-feedback dismiss x' 'sikstack mark-committed P1.S1' 'sikstack design-publish' 'sikstack link' \
      'sikstack task new --title t' 'echo ok && sikstack close P1' "python3 $PLUGIN/scripts/workflow.py slice start P1.S2" \
      'X=1 sikstack pr  land https://github.com/acme/toy/pull/1' "echo && python3 $PLUGIN/scripts/workflow.py pr team --record=solo"; do
    [ "$(ga Bash "$who" "$c")" = deny ] || ga_bad="$ga_bad [deny? $who: $c]"
  done
  for c in 'sikstack check' 'sikstack next' 'sikstack section P1 Now --append' 'sikstack section P1 Decisions' 'sikstack phase scope P1' \
      'sikstack phase rounds P1' 'sikstack slice new --phase P1 --slice S2 --name x' 'sikstack slice deps P1.S2 --depends-on none' 'sikstack pr check P1' \
      'sikstack pr team' 'sikstack cold status' 'sikstack agenda' 'sikstack agenda-show A1' 'sikstack agenda-feedback list' \
      'sikstack library search x' 'sikstack review --help' 'git status' 'git log --oneline' 'git diff HEAD' \
      'sikstack gate P1' 'sikstack gate P1 require' 'sikstack pr branch P1 --name feat/x' 'sikstack pr base-in P1' 'sikstack pr sync P1' 'sikstack sync --status' \
      'sikstack agenda-list' 'sikstack agenda-item add A1 --text t' 'git commit -m x' 'git merge origin/main' 'git rebase main' 'git cherry-pick abc' 'git pull' \
      "git worktree add $GAX/wt2 -b x" "git -C $FDW/outer worktree add $GAX/wt HEAD" 'git worktree remove ../wt' 'git stash create' 'grep -rn "gh pr edit" .' \
      $'sikstack section P1 Now --append "then: git push; sikstack close P1"' \
      "cd $GAX/ws && sikstack review P1 --verdict pass" "git -C $GAX/ws commit -m fixture" "SIKSTACK_ROOT=$GAX/ws sikstack slice finish P1.S1"; do
    [ "$(ga Bash "$who" "$c")" = pass ] || ga_bad="$ga_bad [pass? $who: $c]"
  done
  # pull-request writes, whole-tree discards, a forced delete or remove, a repository named by --git-dir / --work-tree /
  # GIT_DIR (inline or exported in the same call) from a temp folder, and a push to a remote that is not a temp path
  for c in 'gh pr create --draft' 'gh pr new --draft' 'gh pr merge 1 --merge' 'gh pr ready 1' 'gh pr edit 1 --body x' 'gh pr comment 1 --body x' 'gh -R a/b pr comment 1' \
      'git branch -D x' 'git branch --delete --force x' 'git worktree remove --force wt' 'git push' \
      'git reset --hard' 'git checkout -- .' 'git checkout .' 'git clean -fdx' 'git clean -f' 'git restore --staged .' 'git restore .' 'git restore' \
      "cd $GAX && git --git-dir=$FDW/outer/.git stash" "cd $GAX && git --work-tree $FDW/outer reset --hard" \
      "cd $GAX && GIT_DIR=$FDW/outer/.git git stash" "export GIT_DIR=$FDW/outer/.git; cd $GAX && git stash" \
      "export SIKSTACK_ROOT=$FDW/outer/.sikstack; cd $GAX && sikstack review P1 --verdict pass" \
      "cd $GAX/clone && git push https://github.com/x/y HEAD:main" "cd $GAX/clone && git push git@github.com:x/y.git HEAD" \
      "cd $GAX/clone && git push --repo https://github.com/x/y" "cd $GAX/clone && git push $FDW/outer HEAD"; do
    [ "$(ga Bash "$who" "$c")" = deny ] || ga_bad="$ga_bad [deny 2a? $who: $c]"
  done
  # (2b) fixture work in a folder held in a variable, a heredoc body (data), read-only stash, help, a path-scoped revert
  for c in 'T=$(mktemp -d); cd "$T" && git init -q && git commit --allow-empty -m x' 'd=$(mktemp -d) && git -C "$d" init -q && git -C $d commit -m x' \
      "T=$GAX/fx; git -C \$T commit -m x" $'cat > notes.md <<\'EOF\'\ngit push origin main\nEOF' \
      $'sikstack section P1 Decisions --append <<\'EOF\'\ngit stash drop\nsikstack gate P1 waive\nEOF' \
      'git stash list' 'git stash show -p' 'git push -h' 'git commit --help' 'gh pr create --help' 'git checkout -- path/to/file.py' \
      'git restore path/to/file.py' 'git restore --staged path/to/file.py' 'git checkout main' 'git clean -nd' 'git branch -d x' 'gh pr view 1' 'gh pr list' \
      'T=$(mktemp -d); git init -q --bare "$T/b.git" && git clone -q "$T/b.git" "$T/c" && git -C "$T/c" push "$T/b.git" HEAD' \
      "cd $GAX/clone && git push $GAX/bare.git HEAD" "git push $GAX/bare.git HEAD" "cd $GAX && git reset --hard" "git -C $GAX/fx stash"; do
    [ "$(ga Bash "$who" "$c")" = pass ] || ga_bad="$ga_bad [pass 2b? $who: $c]"
  done
done
# a heredoc fed to a shell runs its body: still judged
[ "$(ga Bash slice-executor $'bash <<\'EOF\'\ngit stash\nEOF')" = deny ] || ga_bad="$ga_bad [heredoc into a shell]"
for c in 'gh pr merge 1' 'git reset --hard' 'git checkout -- .' 'git merge x' "cat $FDW/outer/.sikstack/works/x" \
    "cd $GAX && GIT_DIR=$FDW/outer/.git git stash"; do
  [ "$(ga Bash "" "$c")" = pass ] || ga_bad="$ga_bad [main session 2a? $c]"
  [ "$(ga Bash Explore "$c")" = pass ] || ga_bad="$ga_bad [Explore 2a? $c]"
done
# the code reader's reads are its page's to keep (agents/code-reader.md): the hook refuses none, from inside .sikstack/ too
for c in "cat $FDW/outer/.sikstack/config.toml | tail -5" "ls $GAX" "cd $FDW/outer/.sikstack && cat config.toml | head -3"; do
  [ "$(ga Bash sikstack:code-reader "$c")" = pass ] || ga_bad="$ga_bad [reader? $c]"
done
for c in 'sikstack review P1 --verdict pass' 'git commit -m x' 'git push origin feat/x' 'sikstack slice finish P1.S1'; do
  [ "$(ga Bash "" "$c")" = pass ] || ga_bad="$ga_bad [main session? $c]"
  [ "$(ga Bash Explore "$c")" = pass ] || ga_bad="$ga_bad [Explore? $c]"
done
# fixture work in a temp folder that IS the session's directory (an ablation run's own cwd) is the session's own state
[ "$(ga Bash slice-executor "cd $GAX/ws && sikstack review P1 --verdict pass" "$GAX/ws")" = deny ] || ga_bad="$ga_bad [session in temp]"
[ "$(ga Bash slice-executor "cd $FDW/outer/b && sikstack review P1 --verdict pass")" = deny ] || ga_bad="$ga_bad [cd inside the project]"
ga_reason=$(python3 -c 'import json; print(json.dumps({"tool_name":"Bash","agent_type":"sikstack:slice-executor","cwd":"/r","tool_input":{"command":"sikstack review P1 --verdict pass"}}))' | CLAUDE_PROJECT_DIR=/r python3 "$PLUGIN/hooks/guard.py")
[ -z "$ga_bad" ] && printf '%s\n' "$ga_reason" | python3 -c 'import json,sys; o=json.load(sys.stdin)["hookSpecificOutput"]; r=o["permissionDecisionReason"]; assert r.startswith("sikstack guard: ") and "orchestrator" in r and "(invariant 2: " in r and "\n" not in r, r' \
  && python3 -c 'import json,sys; h=json.load(open(sys.argv[1]))["hooks"]["PreToolUse"]; assert [m["matcher"] for m in h] == ["Bash", "EnterWorktree"] and all("guard.py" in e["hooks"][0]["command"] for e in h), h' "$PLUGIN/hooks/hooks.json" \
  && ok "the guard refuses the executor class (slice-executor, code-reader, design-drafter, design-critic, with or without sikstack:) the engine's sign-offs and records in the session's checkout, the pull-request writes, a push to a non-temp remote, the stash, forced branch deletes and worktree removes, whole-tree discards, and a --git-dir / --work-tree / GIT_DIR naming the session's repo from a temp folder; passes commits, merges, worktree adds, gate require, pr branch and base-in, sync, agenda writes, reads (the code reader's too), fixture work in a temp folder (a mktemp or literal variable), a push to a temp remote from anywhere, heredoc bodies and quoted text, stash list/show/create, -h/--help, a path-scoped revert, the main session and Explore" \
  || bad "the guard's executor class decided wrong --$ga_bad / $ga_reason"

# (c3) one reading of a command: each kept refusal, in its plain form and behind every form the reader sees through, names
# what it protects; the same words as text pass. And the hold (guard_hold.py): beside held P1 (PR 7, feat/h, checked out
# in the workspace), only a call that names PR 7 or may mean it waits; every other Ready and merge passes.
newtmp GAF; GAF=$(cd "$GAF" && pwd -P)
gf_out=$(python3 - "$PLUGIN/hooks" "$GAF" "$FDW/outer" <<'PY' 2>&1
import json, os, subprocess, sys
hooks, tmp, repo = sys.argv[1:]
sys.dont_write_bytecode = True
sys.path.insert(0, hooks)
os.environ["TMPDIR"] = "/tmp"
from guard import decide, decide_agent
from guard_hold import decide_hold
repo = os.path.realpath(repo)
bad = []
denied = lambda v: v is not None and v[0] == "deny"
FORMS = {"plain": "{}", "chain": "true && {}; ls", "pipe": "{} 2>&1 | tail -2", "subshell": "(cd . && {})", "substitution": "x=$({})",
         "quoted substitution": 'echo "$({})"', "backticks": "echo `{}`", "bash -c": "bash -c '{}'", "bash -lc in a chain": "ls; timeout 9 bash -lc 'cd . && {}'",
         "a shell's heredoc": "bash <<'EOF'\n{}\nEOF", "after an ANSI-C quote": "echo $'it\\'s'; {}", "after a heredoc": "cat > f <<'EOF'\ntext\nEOF\n{}", "continued": "true && \\\n  {}",
         "assignment": "A=1 {}", "eval": "eval {}", "xargs sh": "ls | xargs -I% sh -c 'cd .; {}'",
         "a wrapper's options": "sudo -n env -u X nice -n 10 timeout -k 5 60 {}", "xargs -0": "ls | xargs -0 {}", "stdbuf": "caffeinate -i stdbuf -oL time -p {}",
         "if": "if ! {}; then ls; fi", "then": "if ls; then {}; fi", "else in a loop": "for i in 1 2; do if ls; then ls; else {}; fi; done", "braces": "{ {}; } | cat",
         "a heredoc behind a keyword": "if timeout 9 bash <<'EOF'\n{}\nEOF\nthen ls; fi"}
# a cd the shell has dropped, or may have, by then: what follows is judged in the session's folder, or in an unknown one
GONE = ["(cd /tmp && ls); ", "pushd /tmp; ls; popd; ", "cd /tmp | cat; ", "{ cd /tmp && ls; } | cat; ", "cd /tmp && ls & ", "f() { cd /tmp; }; ", "if ls; then cd /tmp; fi; ",
        "if ls; then cd /tmp; else ", "case x in a) cd /tmp;; *) ", "ls | while read d\ndo\ncd /tmp\ndone\n", "sudo cd /tmp; "]
STAYS = ["cd /tmp; ", "(cd /tmp; (cd /; ls); ls | cat; ", "{ cd /tmp; }; ", "cd /tmp; pushd /; popd; ", "cd /tmp && ls |\n cat; ", "cd /tmp; if ls; then ls; fi; ", "if cd /tmp; then "]
TEXT = {"single quotes": "grep -n '{}' f", "double quotes": 'git log --grep "x; {} | y"', "heredoc": "cat > n.md <<'EOF'\n{}\nEOF", "comment": "ls # {}",
        "a keyword in quotes": "git commit -m 'timeout 60 {}; then {}'", "words": "echo then {}"}
KEPT = {"git push origin x": "invariant 1", "gh pr comment 5 --body x": "invariant 1", "gh pr create --draft": "invariant 1", "sikstack pr land u": "invariant 1",
        "sikstack close P1": "invariant 1", "sikstack gate P1 clear --words ok": "invariant 2", "sikstack review P1 --verdict pass": "invariant 2",
        "git stash": "invariant 3", "git reset --hard": "invariant 3", "git clean -fd": "invariant 3", "git branch -D x": "invariant 3",
        "git worktree remove --force w": "invariant 3", "git checkout -- .": "invariant 3", "sikstack slice finish P1.S1": "valid workflow state",
        "sikstack mark-committed P1.S1": "valid workflow state"}
EVERY = {"git push --force origin x": "invariant 1", "git push origin +x": "invariant 3", "rm -rf build": "invariant 3"}
for rules, judge in ((KEPT, lambda c, at=repo: decide_agent("slice-executor", c, at, repo)), (EVERY, lambda c, at="/Users/tester/repo": decide(c, at))):
    for cmd, protects in rules.items():
        for name, form in FORMS.items():
            v = judge(form.replace("{}", cmd))
            if not denied(v) or protects not in v[1] or "\n" in v[1]:
                bad.append(f"[deny, naming {protects}? {name}: {cmd} -> {v}]")
        bad += [f"[text passes? {name}: {cmd} -> {v}]" for name, form in TEXT.items() for v in [judge(form.replace("{}", cmd))] if v is not None]
        if cmd.startswith("git"):  # from a temp folder, by -C
            v = judge(cmd.replace("git", f"git -C {repo}", 1), tmp)
            bad += [] if denied(v) else [f"[deny by -C? {cmd}]"]
        if cmd.startswith(("git", "rm")) and "--force o" not in cmd and "+" not in cmd:
            bad += [f"[deny after a cd that is gone? {cd}{cmd}]" for cd in GONE if not denied(judge(cd + cmd))]
            bad += [f"[pass after a cd that stays? {cd}{cmd} -> {v}]" for cd in STAYS if "push" not in cmd for v in [judge(cd + cmd)] if v is not None]
for c in ("for d in a build; do rm -rf /tmp/$d; done", 'S=/tmp/s; for d in a b; do for e in 1 2; do rm -rf "$S/$d/$e"; done; done', "for d in /tmp/a /tmp/b/*; do rm -rf $d; done",
          'rm -rf "/tmp/a b"', 'for d in "/tmp/a b" /tmp/c; do ls "$d"; done; rm -rf /tmp/c', "M='two words'; D=/tmp/a; rm -rf \"$D\"; echo $M"):
    bad += [f"[a loop's words in temp? {c} -> {v}]" for v in [decide(c, "/Users/tester/repo")] if v is not None]
for c in ("for d in /tmp/a build; do rm -rf $d; done", "for d in /tmp/a; do d=$(ls); rm -rf $d; done", "d=/tmp/a; for d in $(ls); do rm -rf $d; done", "D=/tmp/a; if ls; then D=build; fi; rm -rf $D",
          # a value with whitespace in it: bash splits it into several paths
          "D='/tmp/x build'; for d in $D; do rm -rf \"$d\"; done", "D='/tmp/x build'; rm -rf $D", "for d in '/tmp/x build'; do rm -rf $d; done", "A='x build'; D=/tmp/$A; rm -rf ${D:-/tmp/y}",
          "D='/tmp/x\nbuild'; rm -rf $D", "D=$'/tmp/x\\nbuild'; rm -rf $D", "D='/tmp/x build'; rm -rf \"$D\"", "D='/tmp/x y'; cd \"$D\" && rm -rf out"):
    bad += [] if denied(decide(c, "/Users/tester/repo")) else [f"[a name that may be outside? {c}]"]
# the hold
ws = f"{tmp}/ws"
git = lambda *a: subprocess.run(["git", "-C", ws, "-c", "user.email=t@example.invalid", "-c", "user.name=t", *a], capture_output=True, check=True)
os.makedirs(f"{ws}/.sikstack/works/phases/active/P1")
git("init", "-q"); git("commit", "-q", "--allow-empty", "-m", "x"); git("branch", "feat/other"); git("switch", "-q", "-c", "feat/h")
created = subprocess.run(["git", "-C", ws, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
open(f"{ws}/app.txt", "w").close(); git("add", "app.txt"); git("commit", "-q", "-m", "work")
U = "https://github.com/acme/toy/pull"
with open(f"{ws}/.sikstack/works/phases/active/P1/phase.json", "w") as fh:
    json.dump({"id": "P1", "pass_record": True, "host_anchors": {"created": created}, "pr": {"branches": [{"branch": "feat/h", "url": f"{U}/7"}]}}, fh)
for name, remote in (("other", None), ("clone", "git@github.com:acme/toy.git")):  # another repo on a branch of the same name; a clone
    subprocess.run(["git", "init", "-q", "-b", "feat/h", f"{tmp}/{name}"], check=True)
    remote and subprocess.run(["git", "-C", f"{tmp}/{name}", "remote", "add", "origin", remote], check=True)
NAMES = ["7", "'#7'", "007", f"{U}/7", f"{U}/7/", f"{U}/7/files", "https://github.com/ACME/Toy/pull/7", "http://github.com/acme/toy/pull/7#x", "feat/h", "acme:feat/h",
         "-R acme/toy 7", "--squash 7", "8 7", "", "--squash --subject 8", '"$PR"', "$(gh pr view --json url -q .url)"]
waits = [f"gh pr merge {n}" for n in NAMES] + [f"gh pr ready {n}" for n in NAMES if "--" not in n] + [
    "gh pr merge 7 --subject --disable-auto", "gh pr merge 7 --disable-auto=false", "gh pr ready 7 --undo=false", "gh -R acme/toy pr merge 7",
    "cd /tmp && gh pr merge 7", "PR=7; gh pr merge $PR", "echo 7 | xargs gh pr merge", f"cd {tmp}/not-yet && gh pr merge",
    f"gh pr merge {U}/8 && gh pr merge 7"] + [
    # the held repo, by -R, GH_REPO or a clone's remote, or a repo not known; a word unread may be the PR's URL
    "gh pr merge 7 -R git@github.com:acme/toy.git", "gh pr merge 7 -sR ACME/toy", "gh pr merge 7 --repo=github.com/acme/toy", "gh pr merge 7 -Racme/toy", 'gh pr merge 7 -R "$REPO"',
    f"gh pr merge {U}/7 -R acme/other", 'gh pr merge "$PR" -R acme/other', "gh pr merge 7 -t -R -b acme/other", 'gh pr merge 7 -R ""', "gh pr merge -t -b 7",
    f"cd {tmp}/clone && gh pr merge 7", f"cd {tmp}/other && GH_REPO=acme/toy gh pr merge 7", f"cd {tmp}/other; export GH_REPO=$X; gh pr merge 7", f"cd {tmp}/other && gh pr merge 7 -R acme/toy"]
for c in waits:
    for name, form in FORMS.items():
        text = form.replace("{}", c)
        if name in ("eval", "bash -c", "bash -lc in a chain", "xargs sh") and ("'" in c or "$" in c):
            continue
        v = decide_hold(text, ws)
        if not denied(v) or "P1's review has not passed" not in v[1] or "(invariant 1: " not in v[1] or "\n" in v[1]:
            bad.append(f"[held? {name}: {c} -> {v}]")
free = [f"gh pr ready {U.replace('toy', 'other')}/3 2>&1 | tail -2", "gh pr merge 8 -R acme/other --merge", f"gh pr merge {U.replace('toy', 'other')}/7 --squash",
        f"gh pr ready {U}/8; gh pr ready {U}/9", f"cd /tmp && gh pr merge {U}/8 --squash > f", "PR=8; gh pr merge $PR --squash", "T='two words'; gh pr merge 9 --subject \"$T\"", "gh pr merge --squash 8 | cat",
        "gh pr merge 7 -R acme/other --merge", "gh -R acme/other pr merge 7", "gh pr merge 7 -sRacme/toy-2", "gh pr ready feat/h --repo=https://github.com/acme/other.git", "GH_REPO=acme/other gh pr merge 7",
        f"cd {tmp}/other && gh pr merge 7 --squash", f"cd {tmp}/other && gh pr merge feat/h", f"cd {tmp}/other && gh pr merge", "gh pr merge 9 --subject x --body 7", "gh pr merge -db feat/h 9",
        "gh pr merge feat/other", "gh pr merge 77", "gh pr merge 8 --body \"$(cat notes.md)\"", "gh pr merge 8 --body 'after 7, see feat/h'",
        "gh pr ready 7 --undo", "gh pr merge 7 --disable-auto=true", "gh pr merge 7 --help", "gh pr view 7", "grep -n 'gh pr merge 7' f", "echo 'x; gh pr merge 7'"]
bad += [f"[free? {c} -> {v}]" for c in free for v in [decide_hold(c, ws)] if v is not None]
# a push or a draft after a cd the shell dropped is judged in the session's folder; from a folder the guard cannot read, by the
# branch it names, else in the session's folder
for cd in ("", "(cd /tmp && ls); ", "pushd /tmp; popd; ", 'cd "$NOWHERE_SET"; ', "if ls; then cd /tmp; fi; "):
    bad += [f"[held push or draft? {cd}{c}]" for c in ("git push origin feat/h", "git push", "gh pr create --draft") if not denied(decide_hold(cd + c, ws))]
bad += [f"[free push? {c} -> {v}]" for c in ("cd /tmp; git push origin feat/h", 'cd "$NOWHERE_SET"; git push origin feat/other') for v in [decide_hold(c, ws)] if v is not None]
git("switch", "-q", "feat/other")
bad += [f"[no selector, another branch? {v}]" for v in [decide_hold("gh pr merge --squash", ws)] if v is not None]
bad += [f"[switched to it? {c}]" for c in ("git switch feat/h && gh pr merge --squash", "gh pr checkout 7; gh pr ready") if not denied(decide_hold(c, ws))]
print(" ".join(bad[:12]) + (f" (+{len(bad) - 12} more)" if len(bad) > 12 else ""))
PY
) || gf_out="crashed: $gf_out"
[ -z "$gf_out" ] && ok "one reading: every kept refusal holds in its plain form and in a chain, a pipe, a subshell, a substitution, backticks, bash -c, eval, a shell's heredoc, a continued line, a wrapper's options, a shell keyword and by -C, and after a cd the shell has dropped, each naming its invariant or valid workflow state, and passes as quoted text, a heredoc body or a comment; a cd that still counts and a loop's words are read; a variable whose value holds whitespace is not, so its delete is refused; a push or a draft from an unreadable folder is judged by the branch it names, else in the session's; Ready and merge wait only for a call that names the held PR (URL in any spelling; number or branch, in its repo) or may mean it (no selector from its branch, a word unread), whatever else is on the line; another PR's pass, piped, chained or beside a redirect" \
  || bad "the guard's one reading --$gf_out"

# ---------------------------------------------------------------------------
echo "== Test 29c: the guard's EnterWorktree check -- a path that is a worktree of another repository than the session folder's, and not of one nested in it, gets one line of advice (additionalContext, no decision) naming the folder to cd to; the owner's folder, a subfolder of it, a nested repo's worktree, a relative path, a name-only call, a non-git folder, a path that is no worktree and bad input pass silently =="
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
printf '%s\n' "$ew_out" | python3 -c 'import json,sys; o=json.load(sys.stdin)["hookSpecificOutput"]; r=o["additionalContext"]
assert set(o)=={"hookEventName","additionalContext"} and r.startswith("sikstack guard: ") and "run `cd %s` in Bash" % sys.argv[1] in r and "\n" not in r, r' "$EWH" 2>/dev/null \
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
  && ok "the guard advises on EnterWorktree into a worktree of another repository than the session folder's (a nested repo's folder, an unrelated repo, another repo's worktree), refusing and approving nothing, naming the owner's folder to cd to in one line; passes silently the owner's folder, a subfolder, its worktree, a nested repo's worktree, a relative path, a name-only call, a non-git folder, a path that is no worktree, and bad input" \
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
