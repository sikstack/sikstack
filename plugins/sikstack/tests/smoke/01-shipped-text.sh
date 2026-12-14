# tests/smoke/01-shipped-text.sh: the shipped text: pins, budget, usage. Tests 0 0b 0u.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 0: the shipped text pins -- tests/static_pins*.py (static_pins.py, then static_pins_engine.py in its namespace) over the plugin's skills, agents, contract, templates and engine source, every failing pin reported =="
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
if [ "$t0_rc" = 0 ]; then ok "the plugin's text pins hold ($(printf '%s\n' "$t0_out" | tail -1)): 16 skills and their invocation metadata, the skill directories (cores of 8,192 B or less, every named reference shipped), the playbooks, agents and contract wording, the contract's 4,096 B cap"
else printf '%s\n' "$t0_out"; bad "a shipped text pin failed (lines above)"; fi

# ---------------------------------------------------------------------------
echo "== Test 0b: the shipped text budget -- tests/text_budget.py: every shipped text file and description under its cap and every plugin file under the 61,440 B file cap (bytes only; above 40,960 B a warning line, still green) at head; a copy red on growth, a new uncapped file, a stale cap and a file grown past 61,440 B, each naming file, size and cap, and green again when reverted; green with a warning at 41,000 B and silent on a 1,500-line file under 40,960 B =="
tb_out=$(python3 "$PLUGIN/tests/text_budget.py" "$PLUGIN" 2>&1); tb_rc=$?
[ "$tb_rc" = 0 ] && ok "the text budget holds at head ($(printf '%s\n' "$tb_out" | tail -1))" \
  || { printf '%s\n' "$tb_out"; bad "the text budget fails at head (lines above)"; }
newtmp TB
cp -R "$PLUGIN" "$TB/p" && cp -R "$PLUGIN" "$TB/orig"
tb_case() {  # tb_case <label> <python that changes the copy p> <expected line>: red naming it, then reverted and green
  python3 - "$TB/p" <<PY
import json, pathlib, sys
p = pathlib.Path(sys.argv[1])
$2
PY
  local out rc; out=$(python3 "$TB/p/tests/text_budget.py" "$TB/p" 2>&1); rc=$?
  if [ "$rc" = 1 ] && printf '%s\n' "$out" | grep -qxF "$3"; then ok "budget red on $1: $3"
  else bad "budget did not name $1 (want: $3): rc=$rc $out"; fi
  python3 -c 'import shutil, sys; shutil.rmtree(sys.argv[1]); shutil.copytree(sys.argv[2], sys.argv[1], symlinks=True)' "$TB/p" "$TB/orig"
  out=$(python3 "$TB/p/tests/text_budget.py" "$TB/p" 2>&1) && ok "budget green again after reverting $1" || bad "budget still red after reverting $1: $out"
}
tb_cap() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]][sys.argv[3]])' "$TB/orig/tests/text_budget.json" "$1" "$2"; }
tb_csize=$(( $(wc -c < "$TB/orig/contract.md") + 1024 ))
tb_dsize() { echo $(( $(python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import text_budget, pathlib; print(len(text_budget.description(pathlib.Path(sys.argv[2])).encode()))' "$TB/orig/tests" "$TB/orig/$1") + 200 )); }
tb_case "1 KB appended to contract.md" 'open(p / "contract.md", "a").write("x" * 1024)' \
  "over budget: file contract.md is $tb_csize B, its cap is $(tb_cap files contract.md) B"
# The 200 B go inside the value, after an opening quote: the first description, and the first quoted one.
tb_desc=$(python3 -c 'import json,sys; print(sorted(json.load(open(sys.argv[1]))["descriptions"])[0])' "$TB/orig/tests/text_budget.json")
tb_qdesc=$(cd "$TB/orig" && grep -l '^description: ["'"'"']' agents/*.md skills/*/SKILL.md | LC_ALL=C sort | head -1)
[ -n "$tb_qdesc" ] || bad "budget: no quoted description to grow"
for tb_d in "$tb_desc" "$tb_qdesc"; do
  tb_case "200 B added to $tb_d's description" "import re; f = p / '$tb_d'; t = f.read_text(); f.write_text(re.sub(r'\ndescription: ([\"\x27]?)', lambda m: m.group(0) + 'y' * 200, t, count=1))" \
    "over budget: description of $tb_d is $(tb_dsize "$tb_d") B, its cap is $(tb_cap descriptions "$tb_d") B"
done
# --write leaves every cap at least a set slack over its file (64 B) and its description (16 B): a one-word fix fits.
tb_tight=$(python3 "$TB/p/tests/text_budget.py" "$TB/p" --write >/dev/null && python3 - "$TB/p" <<'PY' 2>&1
import json, pathlib, sys
root = pathlib.Path(sys.argv[1]); sys.path.insert(0, str(root / "tests")); import text_budget
b = json.loads((root / "tests/text_budget.json").read_text())
sizes = dict(zip(("files", "descriptions"), text_budget.measure(root)))
print(" ".join(f"{k}={n}/{b[g][k]}" for g, need in (("files", 64), ("descriptions", 16)) for k, n in sorted(sizes[g].items()) if b[g][k] < n + need))
PY
)
[ -z "$tb_tight" ] && ok "budget --write leaves every cap at least 64 B over its file and 16 B over its description" || bad "budget --write left a cap with too little slack: $tb_tight"
tb_case "an uncapped new file" '(p / "skills/new-skill").mkdir(); (p / "skills/new-skill/notes.md").write_text("new\n")' \
  "uncapped file skills/new-skill/notes.md: 4 B, no cap in tests/text_budget.json (files)"
tb_case "a stale cap" 'b = json.loads((p / "tests/text_budget.json").read_text()); b["files"]["skills/gone/SKILL.md"] = 512; (p / "tests/text_budget.json").write_text(json.dumps(b))' \
  "stale cap: files skills/gone/SKILL.md (cap 512 B) names no shipped file"
# The file cap, bytes only, over the copy's walk (it is outside git): above 40,960 B a warning line and still green,
# above 61,440 B red; no line cap. tb_pad <file> <size>: python that sets the copy's file to exactly <size> B (cut to
# <size> - 1 B when longer, else padded with '#', then a newline), so a file already past <size> B is set, not skipped.
tb_pad() { echo "f = p / '$1'; d = f.read_bytes()[:$2 - 1]; f.write_bytes(d + b'#' * ($2 - len(d) - 1) + b'\n')"; }
tb_roll="; the landing moves its oldest releases to the next changelog/NN.md (a branch never does)"
tb_warn() {  # tb_warn <label> <python that changes the copy p> <expected warning line|''>: green, the line printed or (empty) no line naming tests/run_smoke.py
  python3 - "$TB/p" <<PY
import json, pathlib, sys
p = pathlib.Path(sys.argv[1])
$2
PY
  local out rc; out=$(python3 "$TB/p/tests/text_budget.py" "$TB/p" 2>&1); rc=$?
  if [ "$rc" = 0 ] && { if [ -n "$3" ]; then printf '%s\n' "$out" | grep -qxF "$3"; else ! printf '%s\n' "$out" | grep -qF "tests/run_smoke.py"; fi; }
  then ok "budget green on $1${3:+, warning: $3}"
  else bad "budget not green as wanted on $1 (want: ${3:-no line}): rc=$rc $out"; fi
  python3 -c 'import shutil, sys; shutil.rmtree(sys.argv[1]); shutil.copytree(sys.argv[2], sys.argv[1], symlinks=True)' "$TB/p" "$TB/orig"
}
tb_warn "a file grown to 41,000 B" "$(tb_pad tests/run_smoke.py 41000)" \
  "warning: tests/run_smoke.py is 41000 B, above the 40960 B warning line (the cap is 61440 B)"
tb_case "a file grown past 61,440 B" "$(tb_pad tests/run_smoke.py 62000)" \
  "over the file cap: tests/run_smoke.py is 62000 B, the cap is 61440 B"
tb_warn "a 1,500-line file under 40,960 B (no line cap)" "f = p / 'tests/run_smoke.py'; f.write_bytes(f.read_bytes() + b'#\n' * 1500)" ""
# CHANGELOG.md's warning and red lines say the roll rule: the landing moves its oldest releases to the next
# changelog/NN.md. At 41,000 B it warns (green) whatever its size at head: a real CHANGELOG.md above 40,960 B is a warning.
tb_warn "CHANGELOG.md grown to 41,000 B" "$(tb_pad CHANGELOG.md 41000)" \
  "warning: CHANGELOG.md is 41000 B, above the 40960 B warning line (the cap is 61440 B)$tb_roll"
tb_case "CHANGELOG.md grown past 61,440 B" "$(tb_pad CHANGELOG.md 62000)" \
  "over the file cap: CHANGELOG.md is 62000 B, the cap is 61440 B$tb_roll"
# scripts/wf_record.py at its size: green at head, with its warning line while it is above 40,960 B.
tb_wr=$(wc -c < "$PLUGIN/scripts/wf_record.py" | tr -d ' ')
if [ "$tb_wr" -gt 40960 ]; then
  [ "$tb_rc" = 0 ] && printf '%s\n' "$tb_out" | grep -qxF "warning: scripts/wf_record.py is $tb_wr B, above the 40960 B warning line (the cap is 61440 B)" \
    && ok "scripts/wf_record.py at $tb_wr B passes with its warning line" || bad "scripts/wf_record.py at $tb_wr B: no green head with its warning line: $tb_out"
else
  [ "$tb_rc" = 0 ] && ! printf '%s\n' "$tb_out" | grep -qF "scripts/wf_record.py" \
    && ok "scripts/wf_record.py at $tb_wr B passes, silent" || bad "scripts/wf_record.py at $tb_wr B is not silent: $tb_out"
fi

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
