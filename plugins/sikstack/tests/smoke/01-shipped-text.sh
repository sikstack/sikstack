# tests/smoke/01-shipped-text.sh: the shipped text: pins, budget, usage. Tests 0 0b 0u.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 0: the plugin's structural pins -- tests/static_pins*.py (static_pins.py, then every static_pins_*.py in its namespace): sizes, references that resolve, frontmatter, skill names, and the engine lints no run reaches whole; no pin reads a sentence; every failing pin reported =="
t0_out=$(python3 - "$PLUGIN" <<'PY' 2>&1
import ast, pathlib, sys
plugin = sys.argv[1]
# Every tests/static_pins*.py in name order (static_pins.py first), one shared namespace: a later file uses the names
# an earlier one made (root, LIVE, re).
paths = sorted(pathlib.Path(plugin, "tests").glob("static_pins*.py"))
ns = {"__name__": "static_pins"}
fails = total = 0
if not paths or paths[0].name != "static_pins.py":
    fails += 1
    print(f"tests/static_pins.py is missing: {[p.name for p in paths]}")
for path in paths:
    src = path.read_text(encoding="utf-8")
    sys.argv = [str(path), plugin]
    body = ast.parse(src).body
    total += len(body)
    for node in body:
        try:
            exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), ns)
        except Exception as e:  # one line per failing statement: where, what, the first line of the statement
            fails += 1
            first = (ast.get_source_segment(src, node) or "").split("\n")[0][:120]
            print(f"{path.name}:{node.lineno}: {type(e).__name__}: {str(e)[:200]} :: {first}")
print(f"statements={total} failed={fails}")
sys.exit(1 if fails else 0)
PY
); t0_rc=$?
if [ "$t0_rc" = 0 ]; then ok "the plugin's structural pins hold ($(printf '%s\n' "$t0_out" | tail -1)): 15 skills and their frontmatter, the skill cores of 8,192 B or less, every reference resolving, the contract's 60 lines (its size cap is Test 0b's), the engine's stamp guard and stale-order lints"
else printf '%s\n' "$t0_out"; bad "a structural pin failed (lines above)"; fi

# ---------------------------------------------------------------------------
echo "== Test 0b: the size caps -- tests/text_budget.py reads scripts/wf_caps.py (Claude Code's documented limits). One rule for every kind: a near line is advice, never a failure, so the head check reads the exit alone (CHANGELOG.md crosses its near line on a branch, which may not move releases out) and only a hard cap fails it; no per-file budget file. Over a copy, each case is read against the copy's own baseline lines: any file, CHANGELOG.md or another, at the read kind's near line plus one byte (49,153 B) prints its one line naming the split or the cut to the 30,720 B soft cap and passes the head check, and at 61,441 B fails naming file, size and cap (CHANGELOG.md's lines carrying the roll rule); a SKILL.md body past 400 lines warns and past 500 fails; a description plus when_to_use past 1,536 characters fails; a card past the hook's 5,000-character soft cap fails; each reverts to the baseline =="
# tb_head <plugin folder>: the head check -- text_budget.py exits 0 (its near lines are advice) and no per-file budget file.
tb_head() { python3 "$1/tests/text_budget.py" "$1" >/dev/null 2>&1 && [ ! -e "$1/tests/text_budget.json" ]; }
tb_out=$(python3 "$PLUGIN/tests/text_budget.py" "$PLUGIN" 2>&1)
if tb_head "$PLUGIN"; then
  printf '%s\n' "$tb_out" | grep '^warning:'
  ok "the size caps hold at head, no per-file budget file ($(printf '%s\n' "$tb_out" | grep -c '^warning:') near line(s) above, advice; $(printf '%s\n' "$tb_out" | tail -1))"
else printf '%s\n' "$tb_out"; bad "the size caps fail at head, or tests/text_budget.json is back (lines above)"; fi
newtmp TB
cp -R "$PLUGIN" "$TB/p" && cp -R "$PLUGIN" "$TB/orig"
tb_skill=$(cd "$TB/orig" && ls skills/*/SKILL.md | LC_ALL=C sort | head -1)
tb_base=$(python3 "$TB/p/tests/text_budget.py" "$TB/p" 2>&1); tb_base_rc=$?
# tb_cmp <output> [<expected line, or re:<ERE>>]: 0 when the output's flagged lines (`warning: <x> is <n>`, `over the
# ... cap: <x> is <n>`) are the baseline's with the expected line in place of any baseline line about the same <x>;
# with no expected line, exactly the baseline's.
tb_cmp() {
  python3 - "$1" "$tb_base" "${2:-}" <<'PY'
import re, sys
out, base, want = sys.argv[1:4]
flag = re.compile(r"^(?:warning: |over the [a-z ]+ cap: )(.*?) is [0-9]")
got, before = ([ln for ln in t.splitlines() if flag.match(ln)] for t in (out, base))
if not want:
    sys.exit(0 if got == before else 1)
hit = [ln for ln in got if (re.fullmatch(want[3:], ln) if want.startswith("re:") else ln == want)]
if len(hit) != 1:
    sys.exit(1)
x = flag.match(hit[0]).group(1)
sys.exit(0 if [ln for ln in got if ln != hit[0]] == [ln for ln in before if flag.match(ln).group(1) != x] else 1)
PY
}
tb_run() {  # tb_run <label> <python that changes the copy p> <want rc> <expected line, or re:<ERE>>: then reverted to the baseline
  python3 - "$TB/p" <<PY
import pathlib, sys
p = pathlib.Path(sys.argv[1])
$2
PY
  local out rc head=ok; out=$(python3 "$TB/p/tests/text_budget.py" "$TB/p" 2>&1); rc=$?
  if [ "$3" = 0 ]; then tb_head "$TB/p" || head=red; fi  # a near line passes the head check, whichever file it names
  if [ "$rc" = "$3" ] && [ "$head" = ok ] && tb_cmp "$out" "$4"; then ok "caps exit $3 on $1, one line beside the copy's baseline: $(printf '%s\n' "$out" | grep -E '^(warning|over the)' | grep -vxF "$(printf '%s\n' "$tb_base" | grep -E '^(warning|over the)')")"
  else bad "caps did not name $1 (want rc=$3, head check $head: $4): rc=$rc $out"; fi
  python3 -c 'import shutil, sys; shutil.rmtree(sys.argv[1]); shutil.copytree(sys.argv[2], sys.argv[1], symlinks=True)' "$TB/p" "$TB/orig"
  out=$(python3 "$TB/p/tests/text_budget.py" "$TB/p" 2>&1); rc=$?
  [ "$rc" = "$tb_base_rc" ] && tb_cmp "$out" && ok "caps back to the copy's baseline after reverting $1" \
    || bad "caps not back to the copy's baseline (rc=$tb_base_rc, its lines) after reverting $1: rc=$rc $out"
}
# tb_pad <file> <size>: python that sets the copy's file to exactly <size> B (cut to <size> - 1 B, else padded with
# '#', then a newline).
tb_pad() { echo "f = p / '$1'; d = f.read_bytes()[:$2 - 1]; f.write_bytes(d + b'#' * ($2 - len(d) - 1) + b'\n')"; }
# tb_body <n>: the first skill's SKILL.md with its frontmatter kept and a body of exactly <n> lines.
tb_body() { echo "f = p / '$tb_skill'; t = f.read_text(); e = t.index('\n---\n', 4) + 5; f.write_text(t[:e] + 'x\n' * $1)"; }
tb_roll="; the landing moves its oldest releases to the next changelog/NN.md (a branch never does)"
tb_run "a file at 49,153 B" "$(tb_pad tests/run_smoke.py 49153)" 0 \
  "warning: tests/run_smoke.py is 49153 B, above the 49152 B near line of the 61440 B hard cap: split it, or cut it to the 30720 B soft cap"
tb_run "a file at 61,441 B" "$(tb_pad tests/run_smoke.py 61441)" 1 \
  "over the hard cap: tests/run_smoke.py is 61441 B, the cap is 61440 B"
tb_run "CHANGELOG.md at 49,153 B" "$(tb_pad CHANGELOG.md 49153)" 0 \
  "warning: CHANGELOG.md is 49153 B, above the 49152 B near line of the 61440 B hard cap: split it, or cut it to the 30720 B soft cap$tb_roll"
tb_run "CHANGELOG.md at 61,441 B" "$(tb_pad CHANGELOG.md 61441)" 1 \
  "over the hard cap: CHANGELOG.md is 61441 B, the cap is 61440 B$tb_roll"
tb_run "a SKILL.md body of 401 lines" "$(tb_body 401)" 0 \
  "warning: $tb_skill body is 401 lines, above the 400 lines near line of the 500 lines hard cap: split it, or cut it to the 250 lines soft cap"
tb_run "a SKILL.md body of 501 lines" "$(tb_body 501)" 1 \
  "over the hard cap: $tb_skill body is 501 lines, the cap is 500 lines"
# 1,000 characters of description and 536 of when_to_use, joined by one space: 1,537.
tb_run "a description plus when_to_use of 1,537 characters" \
  "import re; f = p / '$tb_skill'; t = f.read_text(); f.write_text(re.sub(r'\ndescription:.*?\n(?=[^ \t])', lambda m: '\ndescription: \"' + 'y' * 1000 + '\"\nwhen_to_use: ' + 'z' * 536 + '\n', t, count=1, flags=re.S))" 1 \
  "over the hard cap: description of $tb_skill is 1537 characters, the cap is 1536 characters"
tb_run "a contract card past 5,000 characters" 'f = p / "contract.md"; f.write_text(f.read_text() + "c" * 2000 + "\n")' 1 \
  "re:over the card cap: the session-start card \(contract\.md\) is [0-9]+ characters, the cap is 5000 characters \(half the 10000-character hook output\)"
# ---------------------------------------------------------------------------
echo "== Test 0u: sikstack-adapter usage -- a fixture install's transcripts (a main session and its subagent, a repeated tool_use id, a slash command, a Skill call, Agent and Task dispatches, installed and development reads, a never-opened file) give exact counts and the never-opened list, outside any workspace, writing nothing =="
newtmp UG
python3 - "$UG" <<'PY'
import json, pathlib, sys
ug = pathlib.Path(sys.argv[1])
kit = ug / "kit"  # a plugin not named sikstack: the name comes from its plugin.json
files = {".claude-plugin/plugin.json": '{"name": "kit", "version": "1.2.0"}\n',
         "skills/alpha/SKILL.md": "---\nname: alpha\ndescription: a\n---\nalpha\n",
         "skills/alpha/reference/deep.md": "deep\n", "skills/beta/SKILL.md": "---\nname: beta\ndescription: b\n---\nbeta\n",
         "skills/beta/reference/unused.md": "never read here\n", "agents/runner.md": "runner\n", "agents/idle.md": "idle!\n",
         "contract.md": "the contract\n"}
for rel, text in files.items():
    (kit / rel).parent.mkdir(parents=True, exist_ok=True); (kit / rel).write_text(text)
INST, MKT, DEV = "/home/u/.claude/plugins/cache/mk/kit/1.2.0", "/home/u/.claude/plugins/marketplaces/mk/plugins/kit", "/src/repo/plugins/kit"
def tool(tid, name, inp, ts="2026-12-01T10:00:00.000Z", side=False):
    return {"type": "assistant", "isSidechain": side, "uuid": "a-" + tid, "timestamp": ts,
            "message": {"role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}}
slash = {"type": "user", "uuid": "u1", "timestamp": "2026-12-01T09:00:00.000Z",
         "message": {"role": "user", "content": "<command-message>kit:alpha</command-message>\n<command-name>/kit:alpha</command-name>\n<command-args>go</command-args>"}}
main = [slash, slash,  # the same message twice: one slash command
        {"type": "api-request-shape", "tools": ["Read"]},  # a line with no message
        tool("t1", "Skill", {"skill": "kit:beta"}), tool("t1b", "Skill", {"skill": "beta"}),  # bare: not this plugin's
        tool("t2", "Agent", {"subagent_type": "kit:runner", "prompt": "x"}), tool("t3", "Agent", {"subagent_type": "other:runner"}),
        tool("t4", "Task", {"subagent_type": "kit:runner"}),
        tool("t5", "Read", {"file_path": INST + "/skills/alpha/reference/deep.md"}),
        tool("t6", "Bash", {"command": f"sed -n 1,20p {MKT}/contract.md && cat {DEV}/agents/idle.md"}),
        tool("t7", "Read", {"file_path": INST + "/contract.md"}, ts="2026-10-01T00:00:00.000Z"),  # before --since
        tool("t10", "Read", {"file_path": "/home/u/.claude/plugins/cache/mk/other/1.0/skills/beta/reference/unused.md"}),
        tool("t11", "Bash", {"command": f"ls {INST}/skills/beta/reference/unused.md"}),  # not a read
        tool("t12", "Bash", {"command": f"cat {INST}/skills/beta/reference/"}),  # a folder, not a file
        {"type": "user", "uuid": "u2", "timestamp": "2026-12-01T11:00:00.000Z",
         "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t6", "content": "<command-name>/kit:beta</command-name>"}]}}]
sub = [tool("t5", "Read", {"file_path": INST + "/skills/alpha/reference/deep.md"}, side=True),  # repeated id: counted once
       tool("t8", "Read", {"file_path": DEV + "/skills/alpha/SKILL.md"}, side=True),
       tool("t9", "Read", {"file_path": INST + "/contract.md"}, side=True)]
proj = ug / "projects" / "-src-repo"
(proj / "s1" / "subagents").mkdir(parents=True)
(proj / "s1.jsonl").write_text("".join(json.dumps(x) + "\n" for x in main) + "not json\n")
(proj / "s1" / "subagents" / "agent-a1.jsonl").write_text("".join(json.dumps(x) + "\n" for x in sub))
PY
ug_tree() { (cd "$UG" && find . -type f | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done; find . | LC_ALL=C sort) | sha_stdin; }
ug_before=$(ug_tree)
ug_json=$(cd "$UG" && python3 "$ADP" usage --plugin "$UG/kit" --transcripts "$UG/projects" --since 2026-11-01 --json 2>&1); ug_rc=$?
ug_txt=$(cd "$UG" && CLAUDE_CONFIG_DIR="$UG" "$SKA" usage --plugin "$UG/kit" --since 2026-11-01 2>&1); ug_trc=$?
[ "$ug_rc" = 0 ] && [ "$ug_trc" = 0 ] && ! [ -e "$UG/.sikstack" ] && ok "usage runs outside a workspace (--transcripts, and \${CLAUDE_CONFIG_DIR}/projects by default)" \
  || bad "usage failed outside a workspace: rc=$ug_rc/$ug_trc $ug_json $ug_txt"
printf '%s' "$ug_json" | python3 -c '
import json, sys
d = json.load(sys.stdin)
assert d["plugin"] == "kit" and d["since"] == "2026-11-01" and d["files_scanned"] == 2, d
assert set(d) == {"plugin", "plugin_root", "since", "transcripts", "files_scanned", "tool_uses", "opens", "skills", "agents", "never_opened"}, sorted(d)
assert d["opens"] == {
    "contract.md": {"use": 2, "dev": 0, "bytes": 13, "shipped": True},
    "skills/alpha/reference/deep.md": {"use": 1, "dev": 0, "bytes": 5, "shipped": True},
    "skills/alpha/SKILL.md": {"use": 0, "dev": 1, "bytes": 41, "shipped": True},
    "agents/idle.md": {"use": 0, "dev": 1, "bytes": 6, "shipped": True}}, d["opens"]
assert d["skills"] == {"kit:alpha": {"skill": 0, "slash": 1, "total": 1}, "kit:beta": {"skill": 1, "slash": 0, "total": 1}}, d["skills"]
assert d["agents"] == {"kit:runner": 2}, d["agents"]
assert d["never_opened"] == [{"file": "agents/idle.md", "bytes": 6}, {"file": "skills/beta/reference/unused.md", "bytes": 16}], d["never_opened"]
assert d["tool_uses"] == 12, d["tool_uses"]  # t7 is older than --since: never seen
' && ok "usage counts exactly: the repeated tool_use id once, installed (cache and marketplace) and development reads apart, a slash command once by uuid, a Skill call, Agent + Task dispatches, other plugins, ls, folders, older lines and tool results left out; never-opened lists the dev-only and the unread file" \
  || bad "usage miscounted: $ug_json"
printf '%s\n' "$ug_txt" | grep -qxF '[never opened] files=2 bytes=22 (no installed open, invocation or dispatch)' \
  && printf '%s\n' "$ug_txt" | grep -qE '^ +2 +0 +13  contract\.md$' && printf '%s\n' "$ug_txt" | grep -qE '^ +2  kit:runner$' \
  && ok "usage's text report: the opens table, the dispatches and the never-opened list" || bad "usage text report wrong: $ug_txt"
[ "$(ug_tree)" = "$ug_before" ] && ok "usage wrote nothing: the fixture folder is byte-identical" || bad "usage changed the fixture folder"
# contract.md is loaded by the hooks in every session the plugin ran in: never listed as never opened with no Read of it,
# while some use of the plugin was seen; listed when the transcripts show none.
newtmp UG2
python3 - "$UG2" <<'PY'
import json, pathlib, sys
ug = pathlib.Path(sys.argv[1])
slash = {"type": "user", "uuid": "u1", "timestamp": "2026-12-01T09:00:00.000Z",
         "message": {"role": "user", "content": "<command-name>/kit:alpha</command-name>"}}
other = {"type": "user", "uuid": "u2", "timestamp": "2026-12-01T09:00:00.000Z", "message": {"role": "user", "content": "hello"}}
for name, lines in (("ran", [slash]), ("idle", [other])):
    (ug / name / "p").mkdir(parents=True)
    (ug / name / "p" / "s.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
PY
ug_ran=$(python3 "$ADP" usage --plugin "$UG/kit" --transcripts "$UG2/ran" --since 2026-11-01 --json 2>&1)
ug_idle=$(python3 "$ADP" usage --plugin "$UG/kit" --transcripts "$UG2/idle" --since 2026-11-01 --json 2>&1)
ug_never() { printf '%s' "$1" | python3 -c 'import json, sys; print(" ".join(x["file"] for x in json.load(sys.stdin)["never_opened"]))'; }
ug_r=$(ug_never "$ug_ran"); ug_i=$(ug_never "$ug_idle")
case " $ug_r " in *" contract.md "*) false ;; *" skills/beta/SKILL.md "*) true ;; *) false ;; esac && case " $ug_i " in *" contract.md "*) true ;; *) false ;; esac \
  && ok "usage counts contract.md as loaded wherever the plugin ran (a slash command, no Read of it), and lists it when the plugin saw no use" \
  || bad "usage's contract.md rule is wrong -- ran: $ug_r / idle: $ug_i"
"$SKA" usage --help 2>&1 | grep -q -- '--transcripts DIR' && ok "usage --help names its options" || bad "usage --help is missing"
