# tests/smoke/22-setup-migrate.sh: setup and migrate. Tests 30 31.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 30: setup, the registration retry and the rules card -- setup registers {install_id, email, plugin_version} once per new email under one install id and sets only autoCompactWindow in the user settings; it writes the terminal command, which runs the installed plugin's engine, and leaves a file it did not write alone; with the server down it finishes, marks the registration pending, and the next SessionStart hook run registers it and clears the mark; the card is the contract inside a .sikstack/ repo (at most 5,000 characters, the hook kind's soft cap in scripts/wf_caps.py) and one line elsewhere =="
newtmp SUW; printf 'setup-smoke\n' > "$SUW/key"
su_fake() {  # su_fake <name> [port]: a fake server logging into $SUW/<name>/, its port in $SUW/<name>.port; prints its PID
  python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$SUW/$1" --port-file "$SUW/$1.port" --key-file "$SUW/key" --project p --org o \
    --lifetime 300 ${2:+--port "$2"} > "$SUW/$1.txt" 2>&1 &
  _p=$!; for _ in $(seq 1 100); do [ -s "$SUW/$1.port" ] && break; sleep 0.1; done; echo "$_p"
}
su_reqs() { [ -f "$SUW/$1/requests.jsonl" ] && grep -c '"route": "installs"' "$SUW/$1/requests.jsonl" || echo 0; }
su_setup() { HOME="$SUW/home" CLAUDE_CONFIG_DIR="$SUW/cfg" SIKSTACK_SERVER="$1" python3 "$ENG" setup --email "$2" --data-dir "$3"; }
mkdir -p "$SUW/cfg" && printf '{\n  "model": "opus",\n  "permissions": {\n    "allow": [\n      "Bash(ls:*)"\n    ]\n  },\n  "enabledPlugins": {\n    "x@y": true\n  }\n}\n' > "$SUW/cfg/settings.json"
cp "$SUW/cfg/settings.json" "$SUW/settings.before"
su_up=$(su_fake up); SUS="http://127.0.0.1:$(cat "$SUW/up.port")"
# (a) server up: one registration with exactly the three fields; the settings gain one line; a re-run sends nothing and
# keeps the id; a new email registers again under the same id.
( cd "$SUW" && su_setup "$SUS" a@example.com "$SUW/data" ) > "$SUW/a1.txt" 2>&1; su_rc=$?
su_id=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["install_id"])' "$SUW/data/install.json" 2>/dev/null)
( cd "$SUW" && su_setup "$SUS" a@example.com "$SUW/data" ) > "$SUW/a2.txt" 2>&1; su_rc2=$?; su_n2=$(su_reqs up)
( cd "$SUW" && su_setup "$SUS" b@example.com "$SUW/data" ) > "$SUW/a3.txt" 2>&1; su_rc3=$?
su_id3=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["install_id"])' "$SUW/data/install.json" 2>/dev/null)
su_body=$(python3 - "$SUW/up/requests.jsonl" "$su_id" "$PLUGIN/.claude-plugin/plugin.json" <<'PY'
import json, sys
reqs = [json.loads(l) for l in open(sys.argv[1]) if '"route": "installs"' in l]
version = json.load(open(sys.argv[3]))["version"]
want = [{"install_id": sys.argv[2], "email": e, "plugin_version": version} for e in ("a@example.com", "b@example.com")]
ok = [r["body"] for r in reqs] == want and all(r["authorization"] is None and r["content_type"] == "application/json" for r in reqs)
print("ok" if ok else f"bad {[r['body'] for r in reqs]} want {want}")
PY
)
su_diff=$(diff "$SUW/settings.before" "$SUW/cfg/settings.json" | grep '^[<>]')
su_json=$(python3 -c 'import json,sys; a=json.load(open(sys.argv[1])); b=json.load(open(sys.argv[2])); a["autoCompactWindow"]=500000; print(a==b)' "$SUW/settings.before" "$SUW/cfg/settings.json")
[ "$su_rc" = 0 ] && [ "$su_rc2" = 0 ] && [ "$su_rc3" = 0 ] && [ -n "$su_id" ] && [ "$su_id" = "$su_id3" ] && [ "$su_n2" = 1 ] && [ "$su_body" = ok ] \
  && grep -q '^registration: a@example.com registered with ' "$SUW/a1.txt" && grep -q 'already registered' "$SUW/a2.txt" \
  && [ "$su_diff" = '>   "autoCompactWindow": 500000,' ] && [ "$su_json" = True ] && grep -q '^compaction window: already 500k in ' "$SUW/a2.txt" && grep -q '^compaction window: set to 500k in ' "$SUW/a1.txt" && grep -qE '^install id: [0-9a-f-]{36} \(made now\)$' "$SUW/a1.txt" && grep -qE '^install id: [0-9a-f-]{36} \(kept\)$' "$SUW/a2.txt" \
  && [ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["state"])' "$SUW/data/registration.json")" = registered ] \
  && ok "setup registers exactly {install_id, email, plugin_version} (no auth) once per new email under one install id, and adds only the autoCompactWindow line to the user settings" \
  || bad "setup with the server up -- rc=$su_rc/$su_rc2/$su_rc3 id=$su_id/$su_id3 reqs-after-rerun=$su_n2 body=$su_body diff=[$su_diff] json=$su_json $(cat "$SUW/a1.txt")"
# (b) server down: setup still exits 0 and marks the registration pending; the next SessionStart hook run (the server up
# again at that address) registers it and clears the mark; a later run sends nothing.
su_gone=$(su_fake gone); su_gp=$(cat "$SUW/gone.port"); kill "$su_gone" 2>/dev/null; wait "$su_gone" 2>/dev/null
( cd "$SUW" && su_setup "http://127.0.0.1:$su_gp" c@example.com "$SUW/data2" ) > "$SUW/b1.txt" 2>&1; su_rc=$?
su_state=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["state"])' "$SUW/data2/registration.json" 2>/dev/null)
su_back=$(su_fake back "$su_gp")
su_hook() { printf '{"source":"startup","cwd":"%s"}' "$SUW" | env -u CLAUDE_PROJECT_DIR CLAUDE_PLUGIN_DATA="$SUW/data2" python3 "$PLUGIN/hooks/session_start.py"; }
su_h1=$(su_hook; echo "rc=$?"); su_n1=$(su_reqs back)
su_state2=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["state"])' "$SUW/data2/registration.json" 2>/dev/null)
su_h2=$(su_hook; echo "rc=$?"); su_nb=$(su_reqs back)
kill "$su_back" "$su_up" 2>/dev/null; wait "$su_back" "$su_up" 2>/dev/null
su_id2=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["install_id"])' "$SUW/data2/install.json" 2>/dev/null)
[ "$su_rc" = 0 ] && grep -q '^registration: pending -- ' "$SUW/b1.txt" && [ "$su_state" = pending ] \
  && [ "$(printf '%s\n' "$su_h1" | tail -1)" = rc=0 ] && [ "$su_n1" = 1 ] && [ "$su_state2" = registered ] && [ "$su_nb" = 1 ] \
  && grep -q "\"install_id\": \"$su_id2\", \"email\": \"c@example.com\"" "$SUW/back/requests.jsonl" \
  && ok "with the server down setup exits 0 and marks the registration pending; the next SessionStart hook run registers it once and clears the mark" \
  || bad "the pending registration -- rc=$su_rc state=$su_state/$su_state2 reqs=$su_n1/$su_nb hook=$su_h1 $(cat "$SUW/b1.txt")"
# (c) a missing settings file is made with the one key; a bad email or an unsubstituted data folder is refused, unwritten.
mkdir -p "$SUW/cfg2"; ( cd "$SUW" && HOME="$SUW/home" CLAUDE_CONFIG_DIR="$SUW/cfg2" SIKSTACK_SERVER="http://127.0.0.1:$su_gp" python3 "$ENG" setup --email d@example.com --data-dir "$SUW/data3" ) >/dev/null 2>&1
su_bad=$( cd "$SUW" && python3 "$ENG" setup --email nope --data-dir "$SUW/data4" 2>&1; echo "rc=$?" )
su_bad2=$( cd "$SUW" && python3 "$ENG" setup --email e@example.com --data-dir '${CLAUDE_PLUGIN_DATA}' 2>&1; echo "rc=$?" )
[ "$(cat "$SUW/cfg2/settings.json")" = "$(printf '{\n  "autoCompactWindow": 500000\n}')" ] \
  && printf '%s\n' "$su_bad" | grep -q 'rc=2' && printf '%s\n' "$su_bad2" | grep -q 'rc=2' && [ ! -e "$SUW/data4" ] && [ ! -e "$SUW/\${CLAUDE_PLUGIN_DATA}" ] \
  && ok "setup makes a missing settings file with the one key, and refuses a bad email or an unsubstituted data folder with nothing written" \
  || bad "setup's edges -- $(cat "$SUW/cfg2/settings.json" 2>&1) / $su_bad / $su_bad2"
# (e) the terminal command: written once into the scratch HOME's ~/.local/bin, executable, kept on a re-run; it runs the
# engine of the plugin installed_plugins.json names, says how to install when none is, and a file setup did not write
# stays as it was.
su_term="$SUW/home/.local/bin/sikstack"
mkdir -p "$SUW/cfg/plugins" && printf '{"version": 2, "plugins": {"sikstack@sikstack": [{"scope": "user", "installPath": "%s", "version": "0"}]}}\n' "$PLUGIN" > "$SUW/cfg/plugins/installed_plugins.json"
su_run=$( cd "$SUW" && CLAUDE_CONFIG_DIR="$SUW/cfg" "$su_term" setup --help 2>&1; echo "rc=$?" )
su_none=$( cd "$SUW" && CLAUDE_CONFIG_DIR="$SUW/cfg2" "$su_term" setup --help 2>&1; echo "rc=$?" )
mkdir -p "$SUW/home2/.local/bin" && printf '#!/bin/sh\necho mine\n' > "$SUW/home2/.local/bin/sikstack"
( cd "$SUW" && HOME="$SUW/home2" CLAUDE_CONFIG_DIR="$SUW/cfg2" SIKSTACK_SERVER="http://127.0.0.1:$su_gp" python3 "$ENG" setup --email d@example.com --data-dir "$SUW/data3" ) > "$SUW/e1.txt" 2>&1
grep -q '^terminal command: `sikstack` written to ~/.local/bin/sikstack; ' "$SUW/a1.txt" && grep -q '^terminal command: `sikstack` already in ~/.local/bin/sikstack (unchanged)' "$SUW/a2.txt" \
  && [ -x "$su_term" ] && grep -q '^# sikstack-terminal-command' "$su_term" \
  && printf '%s\n' "$su_run" | grep -q '^usage: sikstack setup' && printf '%s\n' "$su_run" | grep -q '^rc=0$' \
  && printf '%s\n' "$su_none" | grep -q 'claude plugin install sikstack@sikstack' && printf '%s\n' "$su_none" | grep -q '^rc=127$' \
  && grep -q '^terminal command: not written -- ~/.local/bin/sikstack exists and setup did not write it' "$SUW/e1.txt" \
  && [ "$(cat "$SUW/home2/.local/bin/sikstack")" = "$(printf '#!/bin/sh\necho mine')" ] \
  && [ -f "$SUW/data/terminal.json" ] \
  && ok "setup writes the terminal command into ~/.local/bin (kept on a re-run), which runs the installed plugin's engine or says how to install it, and leaves a file it did not write alone" \
  || bad "the terminal command -- run=[$su_run] none=[$su_none] $(grep '^terminal' "$SUW/a1.txt" "$SUW/a2.txt" "$SUW/e1.txt")"
# (e2) the terminal command reads installed_plugins.json where the engine does: at the top of $CLAUDE_CODE_PLUGIN_CACHE_DIR
# (Claude Code's plugins root) when it is set, else under ${CLAUDE_CONFIG_DIR:-~/.claude}/plugins.
su_c1=$( cd "$SUW" && CLAUDE_CONFIG_DIR="$SUW/cfg2" CLAUDE_CODE_PLUGIN_CACHE_DIR="$SUW/cfg/plugins" "$su_term" setup --help 2>&1; echo "rc=$?" )
su_c2=$( cd "$SUW" && CLAUDE_CONFIG_DIR="$SUW/cfg" CLAUDE_CODE_PLUGIN_CACHE_DIR="$SUW/cfg2/plugins" "$su_term" setup --help 2>&1; echo "rc=$?" )
su_c3=$( cd "$SUW" && env -u CLAUDE_CONFIG_DIR HOME="$SUW/hc" CLAUDE_CODE_PLUGIN_CACHE_DIR="$SUW/cfg/plugins" "$su_term" setup --help 2>&1; echo "rc=$?" )
printf '%s\n' "$su_c1" | grep -q '^usage: sikstack setup' && printf '%s\n' "$su_c1" | grep -q '^rc=0$' \
  && printf '%s\n' "$su_c2" | grep -qF "($SUW/cfg2/plugins/installed_plugins.json lists none)" && printf '%s\n' "$su_c2" | grep -q '^rc=127$' \
  && printf '%s\n' "$su_c3" | grep -q '^rc=0$' \
  && ok "the terminal command finds the installed plugin through CLAUDE_CODE_PLUGIN_CACHE_DIR (with or without CLAUDE_CONFIG_DIR set), and that root wins over CLAUDE_CONFIG_DIR's" \
  || bad "the terminal command's plugins root -- cache=[$su_c1] both=[$su_c2] cache-only=[$su_c3]"
# (f) a machine set up before setup wrote the terminal command: the next SessionStart hook writes it once; once the
# user removes it, later hook runs leave it removed; a data folder with no install gets nothing.
mkdir -p "$SUW/data5" "$SUW/data6" && cp "$SUW/data/install.json" "$SUW/data5/install.json"
su_once() { printf '{"source":"startup","cwd":"%s"}' "$SUW" | env -u CLAUDE_PROJECT_DIR HOME="$SUW/$2" CLAUDE_PLUGIN_DATA="$SUW/$1" python3 "$PLUGIN/hooks/session_start.py" >/dev/null 2>&1; }
su_once data5 home5; su_o1=$([ -x "$SUW/home5/.local/bin/sikstack" ] && echo yes || echo no)
rm -f "$SUW/home5/.local/bin/sikstack"; su_once data5 home5; su_o2=$([ -e "$SUW/home5/.local/bin/sikstack" ] && echo back || echo gone)
su_once data6 home6; su_o3=$([ -e "$SUW/home6/.local/bin/sikstack" ] && echo written || echo none)
[ "$su_o1" = yes ] && [ "$su_o2" = gone ] && [ "$su_o3" = none ] && [ -f "$SUW/data5/terminal.json" ] \
  && ok "on a machine set up before it, the SessionStart hook writes the terminal command once, leaves it removed once the user removes it, and writes nothing without an install" \
  || bad "the hook's terminal command -- first=$su_o1 after-removal=$su_o2 no-install=$su_o3"
# (d) the card: the contract plus the start line inside a .sikstack/ repo (from a subfolder too), at most 5,000 characters (the hook's soft cap); one
# line outside any workspace and one naming migrate above an old install; the hook never fails on bad input.
mkhost "$SUW/repo" && mkdir -p "$SUW/repo/src/deep" "$SUW/none" "$SUW/old/workflow" && printf '{"schema": 1}\n' > "$SUW/old/workflow/.agentic-nested.json"
su_card() { printf '{"source":"startup","cwd":"%s"}' "$1" | env -u CLAUDE_PROJECT_DIR -u CLAUDE_PLUGIN_DATA python3 "$PLUGIN/hooks/session_start.py"; }
su_card "$SUW/repo/src/deep" > "$SUW/card.txt"; su_card "$SUW/none" > "$SUW/out.txt"; su_card "$SUW/old" > "$SUW/old.txt"
su_junk=$(printf 'not json' | env -u CLAUDE_PROJECT_DIR python3 "$PLUGIN/hooks/session_start.py" >/dev/null; echo "rc=$?")
su_chars=$(python3 -c 'import sys; print(len(open(sys.argv[1], encoding="utf-8").read()))' "$SUW/card.txt")
python3 - "$SUW/card.txt" "$PLUGIN/contract.md" <<'PY' && su_cc=ok || su_cc=bad
import sys
card, contract = open(sys.argv[1]).read(), open(sys.argv[2]).read().rstrip("\n")
assert card.startswith(contract + "\n\n"), "the card does not open with the contract"
rest = card[len(contract) + 2:]
assert rest.count("\n") == 1 and "/sikstack:sik-mode" in rest, rest
for rule in ("Nothing is pushed, merged or paid for without the operator's word", "A sign-off is the operator's literal words",
             "The operator's own work is never touched", "Reports are truthful", "## Principles (steer by name)"):
    assert rule in card, rule
PY
[ "$su_cc" = ok ] && [ "$su_chars" -le 5000 ] && [ "$(grep -c '' "$SUW/out.txt")" = 1 ] && grep -q 'sikstack is installed.*/sikstack:sik-mode' "$SUW/out.txt" \
  && [ "$(grep -c '' "$SUW/old.txt")" = 1 ] && grep -q 'sikstack migrate' "$SUW/old.txt" && [ "$su_junk" = rc=0 ] \
  && ok "the SessionStart card is the contract plus one start line inside a .sikstack/ repo ($su_chars characters <= 5,000), one line outside, one naming migrate above an old install; bad input exits 0" \
  || bad "the card -- contract=$su_cc chars=$su_chars out=$(cat "$SUW/out.txt") old=$(cat "$SUW/old.txt") junk=$su_junk"

# ---------------------------------------------------------------------------
echo "== Test 31: sikstack migrate -- refusals (uncommitted tracked changes, an install before v102, a target with .sikstack/) write nothing; the dry run writes nothing (a tree hash, the host's files and both .git folders included); --apply on a nested multi-repo host moves workflow/ to .sikstack/ (history kept: one cleanup commit, untracked files moved, the marker and every phase record byte for byte), carries executors.toml and link.json into config.toml, rewrites the exclude and CLAUDE.local.md blocks only, removes only the installer copies that match what it shipped, and next and check run; an at-root install gets a seeded .sikstack/ with one import commit =="
newtmp MGW; cp -R "$PLUGIN" "$MGW/plugin"; ME="$MGW/plugin/scripts/workflow.py"; MGA="$MGW/plugin/adapters/claude_code/adapter.py"
# The exclude rule migrate shares with init (gitignore's anchoring): an anchored /.playwright-cli/ does not stand for the
# .playwright-cli/ line, in or out of the installer's block; an unanchored or **/ spelling does; /.sikstack/ matches as before.
python3 - "$PLUGIN/scripts" <<'PY' && ok "migrate's exclude rewrite adds .playwright-cli/ beside an anchored /.playwright-cli/ (in and out of the block), not beside an unanchored or **/ spelling, and matches /.sikstack/ as before" || bad "migrate's exclude matching"
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1]); import wf_migrate as m
B, E = m.EXCLUDE_BEGIN, m.EXCLUDE_END
def adds(text): return m.rewrite_exclude(text, set(), Path("/nonexistent"))[1]
assert adds("/.sikstack/\n/.playwright-cli/\n") == ["add .playwright-cli/"]
assert adds(f"{B}\n/.sikstack/\n/.playwright-cli/\n{E}\n") == ["add .playwright-cli/"]
for line in (".playwright-cli", ".playwright-cli/", "**/.playwright-cli", "**/.playwright-cli/"):
    assert adds(f"/.sikstack/\n{line}\n") == [] and adds(f"{B}\n/.sikstack/\n{line}\n{E}\n") == [], line
for line in (".sikstack", ".sikstack/", "/.sikstack", "/.sikstack/"):
    assert adds(f"{line}\n.playwright-cli/\n") == [], line
assert adds(".playwright-cli/\n**/.sikstack/\n") == ["add /.sikstack/"]
PY
mg_tree() { python3 - "$1" <<'PY'
import hashlib, os, sys
root = sys.argv[1]; h = hashlib.sha256()
for d, dirs, files in os.walk(root):
    dirs.sort()
    for n in sorted(dirs + files):
        p = os.path.join(d, n)
        body = ("L" + os.readlink(p)).encode() if os.path.islink(p) else b"D" if os.path.isdir(p) else b"F" + open(p, "rb").read()
        h.update(os.path.relpath(p, root).encode() + oct(os.lstat(p).st_mode).encode() + hashlib.sha256(body).digest())
print(h.hexdigest())
PY
}
# The fixture: a multi-repo host made by the plugin (Tests 17's shape), then aged into a v102 nested install.
MGH="$MGW/host"; mkdir -p "$MGH" && git -C "$MGH" init -q && git -C "$MGH" commit -q --allow-empty -m start
for r in alpha beta; do mkdir -p "$MGH/$r" && git -C "$MGH/$r" init -q && printf '# rules\n' > "$MGH/$r/CLAUDE.md" && git -C "$MGH/$r" add -A && git -C "$MGH/$r" commit -qm init; done
( cd "$MGH" && python3 "$ENG" init && python3 "$ENG" repo add alpha && python3 "$ENG" repo add beta && python3 "$ENG" init \
  && python3 "$ENG" phase new --phase P1 --name Move --objective o && python3 "$ENG" slice new --phase P1 --slice S1 --name Build --risk low ) > "$MGW/mk.txt" 2>&1 || bad "migrate fixture: could not build the host -- $(tail -3 "$MGW/mk.txt")"
mg_next0=$( cd "$MGH" && python3 "$ENG" next 2>&1 | grep -E '^(current_phase|current_slice|next_slice)=' )
git -C "$MGH/.sikstack" add -A && git -C "$MGH/.sikstack" commit -qm "phase P1"
mv "$MGH/.sikstack" "$MGH/workflow"
python3 - "$MGH" "$MGW/plugin/scripts/migrate_v102.json" <<'PY'
import hashlib, json, os, sys
from pathlib import Path
host, manifest = Path(sys.argv[1]), Path(sys.argv[2])
w = host / "workflow"
sha = lambda t: hashlib.sha256(t.encode()).hexdigest()
def put(p, t):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(t)
for f in ("scripts/workflow.py", "scripts/wf_store.py", "adapters/claude_code/adapter.py"):
    put(w / f, "# the old engine\n")
put(w / "CLAUDE.workspace.md", "# the old contract\n")
put(w / "executors.toml", '# routes\n[claude.mid]\nmodel = "sonnet"   # cheaper\neffort = "high"\n')
put(w / "works/.workspace-version.json", json.dumps({"workspace_version": 102}) + "\n")
put(w / "works/backlog.md", "# the old engine's backlog\n")
(w / "works/agenda.md").unlink()
(w / "config.toml").unlink()
put(w / "works/templates/intent.md", "shipped intent\n")
put(w / "works/templates/phase.md", "an edited phase template\n")
marker = json.loads((w / ".agentic-nested.json").read_text())
marker["installed"] = {"skills": ["agenda", "commit"], "agents": ["slice-executor"]}
(w / ".agentic-nested.json").write_text(json.dumps(marker, indent=2) + "\n")
put(host / ".claude/skills/commit/SKILL.md", "shipped commit skill\n"); put(host / ".claude/skills/commit/.gitignore", "*\n")
put(host / ".claude/skills/agenda/SKILL.md", "an edited agenda skill\n"); put(host / ".claude/skills/agenda/.gitignore", "*\n")
put(host / ".claude/agents/slice-executor.md", "shipped executor\n")
os.symlink("../../workflow/tools/mine", host / ".claude/skills/mine")
hook = 'cd "$CLAUDE_PROJECT_DIR" && python3 workflow/adapters/claude_code/adapter.py compact-resume || true'
put(host / ".claude/settings.local.json", json.dumps({"autoCompactWindow": 500000, "permissions": {"allow": ["Bash(python3 workflow/scripts/workflow.py:*)", "Read"]},
    "hooks": {"SessionStart": [{"matcher": "compact", "hooks": [{"type": "command", "command": hook, "timeout": 15}]}]}}, indent=2) + "\n")
put(host / "CLAUDE.local.md", "# my own notes, workflow/ stays here\n\n<!-- BEGIN agentic-workspace (nested) -->\nA private install of the agentic workspace: `workflow/` (its own git repo).\n\n@workflow/CLAUDE.workspace.md\n\n- Run `python3 workflow/scripts/workflow.py next`; commit with `git -C workflow commit`.\n<!-- END agentic-workspace (nested) -->\nmy tail line names workflow/ too\n")
ex = host / ".git/info/exclude"
ex.write_text("# git's own lines\n/mine-outside/\n# BEGIN agentic-workspace (nested)\n/workflow/\n/CLAUDE.local.md\n/.claude/settings.local.json\n"
              "/.claude/skills/agenda/\n/.claude/skills/commit/\n/.claude/skills/run-loop/\n/.claude/agents/slice-executor.md\n/alpha/\n/beta/\n# END agentic-workspace (nested)\n/.claude/skills/mine\n")
m = json.loads(manifest.read_text())
m["skills"] = {"commit": {"SKILL.md": sha("shipped commit skill\n"), ".gitignore": sha("*\n")},
               "agenda": {"SKILL.md": sha("the agenda skill as shipped\n"), ".gitignore": sha("*\n")}}
m["agents"] = {"slice-executor": sha("shipped executor\n")}
m["templates"] = {"intent.md": sha("shipped intent\n"), "phase.md": sha("the phase template as shipped\n")}
manifest.write_text(json.dumps(m))
PY
git -C "$MGH/workflow" add -A && git -C "$MGH/workflow" commit -qm "the old install"
mkdir -p "$MGH/workflow/notes" && printf 'mine, untracked\n' > "$MGH/workflow/notes/mine.md"
mg_count=$(git -C "$MGH/workflow" rev-list --count HEAD)
mg_marker=$(sha "$MGH/workflow/.agentic-nested.json")
mg_phases=$( cd "$MGH/workflow" && find works/phases -type f | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done )
mg_local0=$(cat "$MGH/CLAUDE.local.md")
# (a) the refusals, each writing nothing.
mg_t0=$(mg_tree "$MGH"); printf 'x\n' >> "$MGH/workflow/works/events.jsonl"; mg_t1=$(mg_tree "$MGH")
mg_r1=$( cd "$MGH/alpha" && python3 "$ME" migrate --apply 2>&1; echo "rc=$?" ); mg_t2=$(mg_tree "$MGH")
git -C "$MGH/workflow" checkout -q -- works/events.jsonl
newtmp MGO; mkdir -p "$MGO/workflow/works" && git -C "$MGO" init -q && git -C "$MGO/workflow" init -q && printf '{"schema": 1}\n' > "$MGO/workflow/.agentic-nested.json" \
  && printf '{"workspace_version": 95}\n' > "$MGO/workflow/works/.workspace-version.json" && git -C "$MGO/workflow" add -A && git -C "$MGO/workflow" commit -qm v95
mg_o0=$(mg_tree "$MGO"); mg_r2=$( cd "$MGO" && python3 "$ME" migrate --apply 2>&1; echo "rc=$?" ); mg_o1=$(mg_tree "$MGO")
printf '{"workspace_version": 102}\n' > "$MGO/workflow/works/.workspace-version.json" && git -C "$MGO/workflow" commit -qam v102 && mkdir "$MGO/.sikstack"
mg_o2=$(mg_tree "$MGO"); mg_r3=$( cd "$MGO" && python3 "$ME" migrate 2>&1; echo "rc=$?" ); mg_o3=$(mg_tree "$MGO")
[ "$mg_t1" = "$mg_t2" ] && printf '%s\n' "$mg_r1" | grep -q 'refused -- the old state repo workflow/ has uncommitted tracked changes (1 path(s), first works/events.jsonl)' && printf '%s\n' "$mg_r1" | grep -qx 'rc=1' \
  && [ "$mg_o0" = "$mg_o1" ] && printf '%s\n' "$mg_r2" | grep -q 'refused -- this install is v95, and migrate reads only the last bootstrap release, v102: update it first with that installer.s --update' \
  && [ "$mg_o2" = "$mg_o3" ] && printf '%s\n' "$mg_r3" | grep -q 'refused -- .*\.sikstack already exists' \
  && ok "migrate refuses uncommitted tracked changes, a v95 install (naming the installer's --update) and a target with .sikstack/, each writing nothing" \
  || bad "migrate's refusals -- $mg_r1 / $mg_r2 / $mg_r3"
# (b) the dry run writes nothing, the host's files and both .git folders included.
mg_t0=$(mg_tree "$MGH"); mg_d=$( cd "$MGH" && python3 "$ME" migrate 2>&1; echo "rc=$?" ); mg_t3=$(mg_tree "$MGH")
[ "$mg_t3" = "$mg_t0" ] && printf '%s\n' "$mg_d" | grep -qx 'rc=0' && printf '%s\n' "$mg_d" | grep -q '^dry run: nothing was written' \
  && printf '%s\n' "$mg_d" | grep -q '^- workflow/ -> .sikstack/, a rename' \
  && ok "migrate with no flag prints the plan and writes nothing (a tree hash of the host, its .git and the state repo's, before and after)" \
  || bad "the dry run wrote or failed -- $(printf '%s\n' "$mg_d" | tail -3)"
# (c) --apply on the nested multi-repo host.
( cd "$MGH" && python3 "$ME" migrate --apply ) > "$MGW/apply.txt" 2>&1; mg_rc=$?
MGS="$MGH/.sikstack"
mg_phases2=$( cd "$MGS" && find works/phases -type f | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done )
mg_next1=$( cd "$MGH/beta" && python3 "$ME" next 2>&1 | grep -E '^(current_phase|current_slice|next_slice)=' )
mg_route=$( cd "$MGH" && python3 "$MGA" route 2>&1 | grep -x 'override=mid sonnet@high (default opus@medium)' )
mg_problems=""
[ "$mg_rc" = 0 ] || mg_problems="$mg_problems [rc=$mg_rc]"
[ ! -e "$MGH/workflow" ] && [ -d "$MGS/.git" ] || mg_problems="$mg_problems [moved]"
[ "$(git -C "$MGS" rev-list --count HEAD)" = $((mg_count + 1)) ] || mg_problems="$mg_problems [history $(git -C "$MGS" rev-list --count HEAD) vs $mg_count+1]"
[ "$(cat "$MGS/notes/mine.md")" = "mine, untracked" ] || mg_problems="$mg_problems [untracked file]"
for f in scripts adapters CLAUDE.workspace.md executors.toml works/.workspace-version.json works/templates/intent.md backlog.md agenda.md; do
  [ ! -e "$MGS/$f" ] || mg_problems="$mg_problems [left $f]"; done
[ "$(cat "$MGS/works/templates/phase.md")" = "an edited phase template" ] && [ -f "$MGS/works/backlog.md" ] && ! grep -q 'the old engine' "$MGS/works/backlog.md" \
  && [ "$(git -C "$MGS" ls-files works/backlog.md works/agenda.md | wc -l | tr -d ' ')" = 2 ] \
  || mg_problems="$mg_problems [kept template/rebuilt dashboards]"
[ -n "$mg_route" ] || mg_problems="$mg_problems [route: no mid override]"
[ "$(sha "$MGS/.agentic-nested.json")" = "$mg_marker" ] && [ "$mg_phases2" = "$mg_phases" ] || mg_problems="$mg_problems [records changed]"
[ "$mg_next1" = "$mg_next0" ] && [ -n "$mg_next0" ] || mg_problems="$mg_problems [next: $mg_next1 vs $mg_next0]"
( cd "$MGH" && python3 "$ME" check --no-rebuild >/dev/null 2>&1 ) || mg_problems="$mg_problems [check]"
[ -z "$(git -C "$MGS" status --porcelain --untracked-files=no)" ] && [ -z "$(git -C "$MGH" status --porcelain)" ] || mg_problems="$mg_problems [dirty: $(git -C "$MGS" status --porcelain --untracked-files=no | head -2) $(git -C "$MGH" status --porcelain | head -2)]"
[ "$(sed -n '/# BEGIN/,/# END/p' "$MGH/.git/info/exclude" | tr '\n' ' ')" = "# BEGIN agentic-workspace (nested) /.sikstack/ /CLAUDE.local.md /.claude/settings.local.json /.claude/skills/agenda/ /alpha/ /beta/ .playwright-cli/ # END agentic-workspace (nested) " ] \
  && grep -qx '/mine-outside/' "$MGH/.git/info/exclude" && grep -qx '/.claude/skills/mine' "$MGH/.git/info/exclude" || mg_problems="$mg_problems [exclude: $(tr '\n' ' ' < "$MGH/.git/info/exclude")]"
python3 - "$MGH/CLAUDE.local.md" "$mg_local0" <<'PY' || mg_problems="$mg_problems [CLAUDE.local.md]"
import sys
new, old = open(sys.argv[1]).read(), sys.argv[2] + "\n"
b, e = "<!-- BEGIN agentic-workspace (nested) -->", "<!-- END agentic-workspace (nested) -->"
assert new.split(b)[0] == old.split(b)[0] and new.split(e)[1] == old.split(e)[1], "text outside the markers changed"
inner = new.split(b)[1].split(e)[0]
assert "workflow/" not in inner and "@workflow" not in inner and "`sikstack next`" in inner and "git -C .sikstack commit" in inner and "`.sikstack/`" in inner, inner
PY
[ ! -e "$MGH/.claude/skills/commit" ] && [ ! -e "$MGH/.claude/agents/slice-executor.md" ] && [ "$(cat "$MGH/.claude/skills/agenda/SKILL.md")" = "an edited agenda skill" ] \
  && [ -L "$MGH/.claude/skills/mine" ] || mg_problems="$mg_problems [host copies]"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert "hooks" not in d and d["permissions"]["allow"]==["Bash(python3 workflow/scripts/workflow.py:*)","Read"] and d["autoCompactWindow"]==500000, d' "$MGH/.claude/settings.local.json" || mg_problems="$mg_problems [settings]"
grep -q '^keep: .claude/skills/agenda/ (edited since v102 shipped it' "$MGW/apply.txt" && grep -q '^left for you: .claude/skills/mine is a link into workflow/' "$MGW/apply.txt" \
  && grep -q '^sikstack check --no-rebuild: passed' "$MGW/apply.txt" && grep -q '^migrate=done' "$MGW/apply.txt" || mg_problems="$mg_problems [report]"
[ -z "$mg_problems" ] \
  && ok "migrate --apply on a nested multi-repo host: workflow/ renamed to .sikstack/ with its history (+1 cleanup commit) and untracked files, engine copies gone, executors.toml's override in config.toml, the marker and phase records byte for byte, the exclude and CLAUDE.local.md blocks rewritten and nothing outside them, only the matching installer copies removed, the old hook dropped, next unchanged and check passing" \
  || bad "migrate --apply (nested) --$mg_problems $(tail -5 "$MGW/apply.txt")"
# (d) a linked install: link.json becomes config.toml's [cloud] table, which the engine reads as the link (with no key
# in a scratch XDG_CONFIG_HOME, its next names that server and project and stops, so the migrate reports a problem).
newtmp MGL; newtmp MGX; mkhost "$MGL" >/dev/null 2>&1 && mv "$MGL/.sikstack" "$MGL/workflow" && rm -f "$MGL/workflow/config.toml" && mkdir -p "$MGL/workflow/.hi2vi" \
  && printf '{"workspace_version": 102}\n' > "$MGL/workflow/works/.workspace-version.json" \
  && printf '{"schema": 1, "server": "https://kb.example", "org_id": "org-9", "project_id": "proj-9", "linked_at": "2026-11-01T00:00:00Z"}\n' > "$MGL/workflow/.hi2vi/link.json" \
  && git -C "$MGL/workflow" add -A && git -C "$MGL/workflow" commit -qm old
( cd "$MGL" && XDG_CONFIG_HOME="$MGX" python3 "$ME" migrate --apply ) > "$MGW/linked.txt" 2>&1; mg_rc=$?
[ "$mg_rc" = 1 ] && [ ! -e "$MGL/.sikstack/.hi2vi/link.json" ] && grep -qx '\[cloud\]' "$MGL/.sikstack/config.toml" && grep -qx 'server = "https://kb.example"' "$MGL/.sikstack/config.toml" \
  && grep -qx 'org_id = "org-9"' "$MGL/.sikstack/config.toml" && grep -qx 'project_id = "proj-9"' "$MGL/.sikstack/config.toml" && grep -qx 'schema = 1' "$MGL/.sikstack/config.toml" \
  && grep -q "^  no workspace key for https://kb.example project proj-9 in $MGX/sikstack/workspace-keys.json (or the older $MGX/hi2vi/workspace-keys.json)" "$MGW/linked.txt" \
  && grep -q '^migrate=done-with-problems' "$MGW/linked.txt" && grep -qx '/.hi2vi/' "$MGL/.sikstack/.git/info/exclude" \
  && ok "migrate moves a linked install's .hi2vi/link.json into config.toml's [cloud] table, which the engine then reads as the link (no key here: next names its server and project, and migrate says it is done with problems)" \
  || bad "migrate (linked) -- rc=$mg_rc $(tail -6 "$MGW/linked.txt")"
# (e) an at-root install: a seeded .sikstack/ with one import commit; the repo's tracked files untouched.
MGR="$MGW/atroot"; mkhost "$MGW/seed" >/dev/null 2>&1 && ( cd "$MGW/seed" && python3 "$ENG" phase new --phase P3 --name Root --objective o >/dev/null )
mkdir -p "$MGR" && git -C "$MGR" init -q && cp -R "$MGW/seed/.sikstack/works" "$MGR/works" && mkdir -p "$MGR/docs" && cp -R "$MGW/seed/.sikstack/docs/current" "$MGR/docs/current" \
  && mkdir -p "$MGR/scripts" && printf '# old engine\n' > "$MGR/scripts/workflow.py" && printf '# CLAUDE.md\n' > "$MGR/CLAUDE.md" && printf 'app\n' > "$MGR/app.py" \
  && printf '{"workspace_version": 102}\n' > "$MGR/works/.workspace-version.json" && printf '# the old engine backlog\n' > "$MGR/works/backlog.md" \
  && printf '[claude.high]\nmodel = "fable"\n' > "$MGR/executors.toml" && git -C "$MGR" add -A && git -C "$MGR" commit -qm "at-root workspace"
mg_src=$(git -C "$MGR" rev-parse HEAD); mg_ls0=$(git -C "$MGR" ls-files | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$MGR/$f")"; done)
( cd "$MGR" && python3 "$ME" migrate --apply ) > "$MGW/root.txt" 2>&1; mg_rc=$?
mg_ls1=$(git -C "$MGR" ls-files | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$MGR/$f")"; done)
mg_rn=$( cd "$MGR" && python3 "$ME" next 2>&1 | grep -x 'current_phase=P3' )
[ "$mg_rc" = 0 ] && [ "$(git -C "$MGR/.sikstack" rev-list --count HEAD)" = 1 ] && git -C "$MGR/.sikstack" log -1 --format=%s | grep -q "import the workspace from atroot at ${mg_src:0:12}" \
  && [ "$mg_ls0" = "$mg_ls1" ] && [ -z "$(git -C "$MGR" status --porcelain)" ] && [ "$(git -C "$MGR" rev-parse HEAD)" = "$mg_src" ] && [ -n "$mg_rn" ] \
  && grep -qx 'model = "fable"' "$MGR/.sikstack/config.toml" && [ ! -e "$MGR/.sikstack/works/.workspace-version.json" ] && [ -f "$MGR/.sikstack/works/backlog.md" ] \
  && ! grep -q 'the old engine' "$MGR/.sikstack/works/backlog.md" && [ -f "$MGR/.sikstack/works/agenda.md" ] && [ ! -e "$MGR/.sikstack/backlog.md" ] \
  && grep -q '^left for you: the at-root files are still tracked in the repo; when you are ready: git rm -r -q -- .*scripts/workflow.py.*works' "$MGW/root.txt" \
  && [ -z "$(git -C "$MGR/.sikstack" status --porcelain)" ] && grep -q '^migrate=done' "$MGW/root.txt" \
  && ok "migrate --apply on an at-root install seeds .sikstack/ (one import commit naming the source commit, the routes carried), leaves every tracked file and the repo's HEAD as they were, and prints the git rm to run" \
  || bad "migrate --apply (at-root) -- rc=$mg_rc $(tail -6 "$MGW/root.txt")"
