# tests/smoke/31-design-stop-tasks.sh: a design stop links, tasks (runs library_test.py). Tests 46 47.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 46: a design stop links an unlinked workspace mid-slice (0.14.0), against a local fake sikstack -- the stop as design-cowork prints it (the draft commit, the stop's own workflow commit by path, the build, design-publish refused naming /sikstack:link, link --no-browser, the code approved, design-publish again): from an unlinked host's phase worktree whose default checkout holds an uncommitted change the stop did not make, link names the default checkout and refuses in one line naming the change, which stays uncommitted, and nothing is sent; with that change committed by its owner (the generated files the stream rewrote there never count), link runs for the default checkout, adopts the phase, and the worktree publishes through its own leased link (url=); in an unlinked main checkout with a co-work slice started the stop ends in url= and next prints store=cloud =="
ds_t0=$(date +%s)
newtmp DSW; DSW=$(cd "$DSW" && pwd -P); DSX="$DSW/xdg"
DSK="stop-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$DSK" > "$DSW/key"; chmod 600 "$DSW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$DSW/fake" --port-file "$DSW/port" --key-file "$DSW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$DSW/fake.txt" 2>&1 &
DS_PID=$!
for _ in $(seq 1 100); do [ -s "$DSW/port" ] && break; sleep 0.1; done
DSS="http://127.0.0.1:$(cat "$DSW/port" 2>/dev/null)"
# ds <folder> <args>: one engine command there, with the scratch XDG and data folder, the fake as the machine's server.
ds() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$DSX" CLAUDE_PLUGIN_DATA="$DSW/data" SIKSTACK_SERVER="$DSS" python3 "$ENG" "$@" ) 2>&1; }
ds_lease() { curl -s "$DSS/_fake/file?path=works/phases/active/$1/phase.json" | python3 -c 'import base64, json, sys
d = json.loads(sys.stdin.read() or "{}"); t = base64.b64decode(d.get("content") or "").decode()
p = json.loads(t) if t.strip() else {}
print(((p.get("execution") or {}).get("lease") or {}).get("checkout") or "none")'; }
# ds_stop <run from> <its .sikstack> <product repo> <tag>: the stop's sequence as design-cowork prints it; leaves
# <tag>-pub1 (the first publish), <tag>-link (link --no-browser, approved on the fake once its code shows) and <tag>-pub2.
ds_stop() {
  mkdir -p "$3/design" && printf 'out/\n' > "$3/design/.gitignore" && printf 'a draft (%s)\n' "$4" > "$3/design/page.txt" \
    && git -C "$3" add -- design && git -C "$3" commit -qm "feat(design): draft" \
    && git -C "$2" add -- works/phases/active/P1 works/events.jsonl works/state.json works/index.json works/backlog.md works/agenda.md \
    && { git -C "$2" diff --cached --quiet || git -C "$2" commit -qm "chore(sikstack): the draft stop"; } \
    && dp_build "$3/design" design/data/sample/recording.json
  ds "$1" design-publish --folder "$3/design" > "$DSW/$4-pub1"
  ( ds "$1" link --no-browser --wait 30 > "$DSW/$4-link"; echo "rc=$?" >> "$DSW/$4-link" ) &
  _bg=$!
  for _ in $(seq 1 150); do grep -q '^code: \|^rc=' "$DSW/$4-link" 2>/dev/null && break; sleep 0.1; done
  _c=$(sed -n 's/^code: \([A-Z0-9-]*\) .*/\1/p' "$DSW/$4-link" | head -1)
  [ -n "$_c" ] && curl -s -X POST "$DSS/_fake/sign-in" -d "{\"code\":\"$_c\",\"state\":\"approved\"}" >/dev/null
  wait "$_bg"
  : > "$DSW/$4-pub2"; if grep -qx 'rc=0' "$DSW/$4-link"; then ds "$1" design-publish --folder "$3/design" > "$DSW/$4-pub2"; fi
}
# The host: multi-repo (repo alpha), unlinked; P1 in its worktree set with P1.S1, a co-work slice, committed on its
# branch and then started there (uncommitted); P2 on the default stream.
DSH="$DSW/host"
{ mkdir -p "$DSH/alpha" && git -C "$DSH" init -q && git -C "$DSH" commit -q --allow-empty -m start \
  && git -C "$DSH/alpha" init -q && git -C "$DSH/alpha" commit -q --allow-empty -m start \
  && ds "$DSH" init && ds "$DSH" repo add alpha && printf '/alpha/\n' >> "$DSH/.git/info/exclude" \
  && ds "$DSH" phase new --phase P1 --name Design --objective "a co-work round" && ds "$DSH" phase new --phase P2 --name Other --objective other \
  && git -C "$DSH/.sikstack" add -A && git -C "$DSH/.sikstack" commit -qm install \
  && ds "$DSH" worktree start P1 --host-branch feat/design --repo alpha=feat/design --repo-base alpha=main > "$DSW/wt.txt" \
  && DST=$(sed -n 's/^host_worktree=//p' "$DSW/wt.txt") && [ -d "$DST/.sikstack" ] \
  && ds "$DST" slice new --phase P1 --slice P1.S1 --name Mockup --kind co-work --risk low --order 1 --depends-on none \
  && git -C "$DST/.sikstack" add -A && git -C "$DST/.sikstack" commit -qm plan && ds "$DST" slice start P1.S1; } > "$DSW/setup.txt" 2>&1 \
  || bad "design stop probe: the host setup failed -- $(tail -3 "$DSW/setup.txt")"
# (iii) the default checkout holds the operator's own uncommitted note; the stop runs in P1's worktree.
printf 'the operator'"'"'s own note\n' > "$DSH/.sikstack/docs/my-notes.md"
ds_m=$(fake_mark "$DSW"); ds_stop "$DST" "$DST/.sikstack" "$DST/alpha" wt1
ds_sent=$(tail -n +"$((ds_m + 1))" "$DSW/fake/requests.jsonl" 2>/dev/null | grep -c '"/api/workspace/\|"/api/design/\|"route": "sign-in"')
[ "$(grep -c '' "$DSW/wt1-link")" = 3 ] && grep -q "^link: this is a phase's worktree, so it links the default checkout $DSH, " "$DSW/wt1-link" \
  && grep -q '^link refuses a workflow repo with uncommitted changes (1 path(s), first docs/my-notes\.md): commit them first' "$DSW/wt1-link" && grep -qx 'rc=1' "$DSW/wt1-link" \
  && [ "$(git -C "$DSH/.sikstack" status --porcelain -- docs/my-notes.md)" = "?? docs/my-notes.md" ] && [ "$ds_sent" = 0 ] && [ ! -s "$DSW/wt1-pub2" ] \
  && grep -q '/sikstack:link' "$DSW/wt1-pub1" && ! grep -q '^\[cloud\]' "$DSH/.sikstack/config.toml" "$DST/.sikstack/config.toml" \
  && ok "a design stop in an unlinked host's phase worktree whose default checkout holds the operator's own uncommitted note: link names the default checkout, then refuses in one line naming the note, which stays uncommitted; nothing is sent and nothing is linked (the stop's local fallback)" \
  || bad "the design stop's link over another's uncommitted change -- sent=$ds_sent $(cut -c1-300 "$DSW/wt1-link")"
# (ii) the note committed by its owner; the default checkout keeps only the generated files the stream rewrote.
git -C "$DSH/.sikstack" add -- docs/my-notes.md && git -C "$DSH/.sikstack" commit -qm "docs: the operator's note"
ds_gen=$(git -C "$DSH/.sikstack" status --porcelain)
ds_m=$(fake_mark "$DSW"); ds_stop "$DST" "$DST/.sikstack" "$DST/alpha" wt2
ds_id=$(sed -n 's/^checkout = "\(.*\)"$/\1/p' "$DSH/.sikstack/config.toml")
ds_post=$(tail -n +"$((ds_m + 1))" "$DSW/fake/requests.jsonl" | grep '"route": "design"' | grep '"method": "POST"' | grep '/builds"' | sed -n 's/.*"checkout": "\([^"]*\)".*/\1/p' | tail -1)
ds "$DSH" next > "$DSW/next-d.txt"
printf '%s\n' "$ds_gen" | grep -q '^ M works/backlog\.md$' && ! printf '%s\n' "$ds_gen" | grep -qv '^ M works/\(backlog\.md\|agenda\.md\|state\.json\|index\.json\)$' \
  && grep -qx 'rc=0' "$DSW/wt2-link" && grep -q '^adopted: phase P1 from phase/P1-design ' "$DSW/wt2-link" \
  && grep -q '^published=.* url=' "$DSW/wt2-pub2" && [ -n "$ds_id" ] && [ "$(ds_lease P1)" = "$ds_id.P1" ] && [ "$ds_post" = "$ds_id.P1" ] \
  && grep -q '^parallel_phases_elsewhere=P1:phase/P1-design ' "$DSW/next-d.txt" && grep -q '^store=cloud ' "$DSW/next-d.txt" \
  && ok "the same stop in the phase worktree, the default checkout clean but for the generated files the stream rewrote there ($(printf '%s' "$ds_gen" | tr '\n' ' ')): link runs for the default checkout and adopts P1, leased to $ds_id.P1; the worktree's design-publish prints url= through its own link ($ds_post), and the default checkout's next lists P1 elsewhere" \
  || bad "the design stop's link from a phase worktree -- gen=[$ds_gen] lease=$(ds_lease P1) parent=[$ds_id] post=[$ds_post] $(tail -4 "$DSW/wt2-link" | cut -c1-300) [$(head -2 "$DSW/wt2-pub2")]"
# (i) an unlinked single-repo install with P1.S1 (co-work) started, its state uncommitted: the stop ends in url=. Its
# own fake, so the connect page hands it an empty project.
kill "$DS_PID" 2>/dev/null; wait "$DS_PID" 2>/dev/null
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$DSW/fake1" --port-file "$DSW/port1" --key-file "$DSW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$DSW/fake1.txt" 2>&1 &
DS_PID=$!
for _ in $(seq 1 100); do [ -s "$DSW/port1" ] && break; sleep 0.1; done
DSS="http://127.0.0.1:$(cat "$DSW/port1" 2>/dev/null)"
DS1="$DSW/one"
{ mkdir -p "$DS1" && git -C "$DS1" init -q && git -C "$DS1" commit -q --allow-empty -m start && ds "$DS1" init \
  && ds "$DS1" phase new --phase P1 --name Design --objective "a co-work round" \
  && ds "$DS1" slice new --phase P1 --slice P1.S1 --name Mockup --kind co-work --risk low --order 1 --depends-on none \
  && git -C "$DS1/.sikstack" add -A && git -C "$DS1/.sikstack" commit -qm plan && ds "$DS1" slice start P1.S1; } > "$DSW/setup1.txt" 2>&1 \
  || bad "design stop probe: the single install failed -- $(tail -3 "$DSW/setup1.txt")"
ds_dirty=$(git -C "$DS1/.sikstack" status --porcelain | grep -c '')
ds_stop "$DS1" "$DS1/.sikstack" "$DS1" one
ds "$DS1" next > "$DSW/next-1.txt"
[ "$ds_dirty" -ge 3 ] && grep -q '/sikstack:link' "$DSW/one-pub1" && grep -qx 'rc=0' "$DSW/one-link" && grep -q '^published=.* url=' "$DSW/one-pub2" \
  && grep -q '^store=cloud ' "$DSW/next-1.txt" \
  && ok "a design stop in an unlinked main checkout with a co-work slice started ($ds_dirty uncommitted state paths): after its own workflow commit by path, design-publish names /sikstack:link, link --no-browser links on approval, design-publish prints url= and next prints store=cloud" \
  || bad "the design stop's link in a main checkout -- dirty=$ds_dirty $(tail -3 "$DSW/one-link" | cut -c1-300) [$(head -2 "$DSW/one-pub2")]"
if grep -rqF "$DSK" "$DSW"/*-link "$DSW"/*-pub* "$DSW/fake" "$DSW/fake1" "$DSH/.sikstack" "$DST/.sikstack" "$DS1/.sikstack" 2>/dev/null; then bad "the workspace key leaked into a tree, the output or the request log"; fi
kill "$DS_PID" 2>/dev/null; wait "$DS_PID" 2>/dev/null
echo "design stop link test runtime: $(( $(date +%s) - ds_t0 ))s"
# ---------------------------------------------------------------------------
echo "== Test 47: tasks (0.17.0) -- task new stores the operator's words byte for byte (quotes, a newline, Korean; from --words-file <path> or stdin, the form that passes no shell: \$, backticks, edge whitespace kept) in works/tasks/<T>.json, open, with one task_created event; next prints open_task=<T> <title> while it is open, its pointer lines otherwise identical, and the resume card names it; task done (a brief id, --pr repeatable, the GitHub address from origin) and task drop (--phase naming the phase it grew into) each write one event; task done with no --pr (work that changed no code, 0.17.1) records no PRs and the note; every refusal (no or empty --words, an empty title, a malformed --pr, an empty --note, an unknown id, a task not open, a --phase naming no phase) is one line and changes no byte of works/tasks/ or works/events.jsonl; check passes good files (a done task with no PR among them) and fails naming the file for an id not its name, an unknown status and empty words; in a linked checkout the file reaches sikstack, and drop --phase on a phase leased elsewhere runs =="
tk_t0=$(date +%s)
newtmp TKT; TW="$TKT/ws"
mkws TW > "$TKT/install.txt" 2>&1 || bad "tasks: the fresh install failed -- $(tail -3 "$TKT/install.txt")"
git -C "$TKT/ws" remote add origin https://github.com/acme/ws.git
tk() { ( cd "$TW" && python3 "$ENG" "$@" 2>&1 ); }
# The bytes a refusal must leave alone: every file under works/tasks/ (name and content) and works/events.jsonl.
tk_snap() { python3 - "$TW/works" <<'PY'
import hashlib, sys
from pathlib import Path
works = Path(sys.argv[1])
h = hashlib.sha256()
for p in sorted((works / "tasks").rglob("*")) if (works / "tasks").is_dir() else []:
    h.update(str(p.relative_to(works)).encode() + b"\0" + (p.read_bytes() if p.is_file() else b"<dir>") + b"\0")
h.update((works / "events.jsonl").read_bytes() if (works / "events.jsonl").exists() else b"")
print(h.hexdigest())
PY
}
tk_events() { grep -c '' "$TW/works/events.jsonl" 2>/dev/null || echo 0; }
tk_field() { python3 -c 'import json,sys; v=json.load(open(sys.argv[1]))[sys.argv[2]]; print(json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v)' "$TW/works/tasks/$1.json" "$2"; }
tk_last_event() { tail -1 "$TW/works/events.jsonl" | python3 -c 'import json,sys; e=json.load(sys.stdin); print(e["type"], e.get("task"), e.get("phase") or "")'; }
# A phase with a slice in flight, so next has a real pointer to keep.
{ tk phase new --phase P1 --name Core --objective "the pointer" && tk slice finish P1.DECOMP --outcome planned \
  && tk slice new --phase P1 --slice P1.S1 --name probe --risk low --depends-on none && tk slice start P1.S1; } > "$TKT/setup.txt" 2>&1 \
  || bad "tasks: the phase setup failed -- $(tail -3 "$TKT/setup.txt")"
tk_n0=$(tk next)
# (1) task new: the words byte for byte, open, one event; the id printed.
TK_WORDS=$' 리더 칼럼을 넓혀줘: "the reader column" is too narrow,\nand it\'s 50% of the screen\n'  # edge whitespace kept too
tk_e0=$(tk_events)
t1=$(tk task new "Widen the reader column" --words "$TK_WORDS"); t1_rc=$?
T1=$(printf '%s\n' "$t1" | sed -n 's/^created \(T1-[0-9a-z]*\): Widen the reader column$/\1/p')
t1_same=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["words"] == sys.argv[2])' "$TW/works/tasks/$T1.json" "$TK_WORDS" 2>&1)
[ "$t1_rc" = 0 ] && [ -n "$T1" ] && [ "$t1_same" = True ] && [ "$(tk_field "$T1" status)" = open ] && [ "$(tk_field "$T1" id)" = "$T1" ] \
  && [ "$(tk_field "$T1" closed_at)" = null ] && [ "$(tk_field "$T1" prs)" = "[]" ] \
  && [ "$(tk_events)" = $((tk_e0 + 1)) ] && [ "$(tk_last_event)" = "task_created $T1 " ] \
  && ok "task new mints $T1, writes works/tasks/$T1.json (open) whose words equal the argument byte for byte (quotes, a newline, Korean), and appends one task_created event" \
  || bad "task new broke (rc $t1_rc, id [$T1], words same: $t1_same, events $tk_e0 -> $(tk_events)) -- $t1"
echo "  | scratch run: sikstack task new \"Widen the reader column\" --words <Korean, quotes, a newline> -> $t1"
echo "  | works/tasks/$T1.json:"; sed 's/^/  |   /' "$TW/works/tasks/$T1.json"
# (2) next: one open_task= line; every other line as it was without the task; the card names it.
tk_n1=$(tk next); tk_card=$(tk next --card)
echo "  | sikstack next (task open):"; printf '%s\n' "$tk_n1" | sed 's/^/  |   /'
[ "$(printf '%s\n' "$tk_n1" | grep -c '^open_task=')" = 1 ] && printf '%s\n' "$tk_n1" | grep -qx "open_task=$T1 Widen the reader column" \
  && [ "$(printf '%s\n' "$tk_n1" | grep -v '^open_task=')" = "$tk_n0" ] && printf '%s\n' "$tk_n1" | grep -qx 'current_slice=P1.S1' \
  && ! printf '%s\n' "$tk_n1" | grep -q 'WAITING ON OPERATOR' && printf '%s\n' "$tk_card" | grep -q "^open tasks: $T1 Widen the reader column" \
  && ok "next prints open_task=$T1 <title> while it is open, every other line identical to next without it (the pointer stays P1.S1, no WAITING ON OPERATOR), and the resume card names it" \
  || bad "next's open_task line or pointer broke -- $(printf '%s\n' "$tk_n1" | head -8) // card: $(printf '%s\n' "$tk_card" | head -3)"
# (3) refusals: one line each, and no byte of works/tasks/ or works/events.jsonl changes.
tk_bad=""
tk_refuse() {  # tk_refuse <want rc> <args...>
  local want="$1"; shift
  local before after out rc
  before=$(tk_snap); out=$(tk "$@"); rc=$?; after=$(tk_snap)
  if [ "$rc" != "$want" ] || [ "$before" != "$after" ] || [ "$(printf '%s\n' "$out" | grep -c '')" != 1 ]; then
    tk_bad="$tk_bad [task $* -> rc $rc, changed $([ "$before" = "$after" ] && echo no || echo yes): $out]"
  fi
}
tk_refuse 2 task new "a title"
tk_refuse 1 task new "a title" --words ""
tk_refuse 1 task new "a title" --words $'  \n '
tk_refuse 1 task new "" --words "the ask"
tk_refuse 1 task new $'two\nlines' --words "the ask"
tk_refuse 1 task done "$T1" --pr platform49 --note "checked"
tk_refuse 1 task done "$T1" --pr "platform#0" --note "checked"
tk_refuse 1 task done "$T1" --pr "#49" --note "checked"
tk_refuse 1 task done "$T1" --pr "platform#49" --note ""
tk_refuse 2 task done "$T1" --pr "platform#49"
tk_refuse 1 task done T99-zz --pr "platform#49" --note "checked"
tk_refuse 1 task done 99 --pr "platform#49" --note "checked"
tk_refuse 1 task done 7kq2 --pr "platform#49" --note "checked"
tk_refuse 1 task drop "$T1" --note ""
tk_refuse 1 task drop "$T1" --note "grew" --phase P99
[ -z "$tk_bad" ] \
  && ok "each refusal (no --words, empty or blank --words, an empty or two-line title, a --pr not <repo>#<n>, an empty or missing --note, an unknown or malformed id, a --phase naming no phase) is one line and leaves works/tasks/ and works/events.jsonl byte-identical" \
  || bad "a task refusal wrote or was not one line:$tk_bad"
# (4) task done by its brief number: done, the PRs in order (a repeat kept once), the GitHub address from origin, one event.
tk_e0=$(tk_events)
t4=$(tk task done 1 --pr ws#49 --pr other#3 --pr ws#49 --note "checked at 1440 and 375; deployed"); t4_rc=$?
t4_prs=$(tk_field "$T1" prs)
[ "$t4_rc" = 0 ] && [ "$t4" = "done $T1: ws#49, other#3" ] && [ "$(tk_field "$T1" status)" = done ] \
  && [ "$t4_prs" = '[{"repo": "ws", "number": 49, "url": "https://github.com/acme/ws/pull/49"}, {"repo": "other", "number": 3, "url": null}]' ] \
  && [ "$(tk_field "$T1" note)" = "checked at 1440 and 375; deployed" ] && [ "$(tk_field "$T1" closed_at)" != null ] \
  && [ "$(tk_events)" = $((tk_e0 + 1)) ] && [ "$(tk_last_event)" = "task_done $T1 " ] \
  && ok "task done 1 resolves $T1: status done, its PRs in order with a repeat kept once (ws#49 linked from the github.com origin, other#3 with no address), the note and closed_at, one task_done event" \
  || bad "task done broke (rc $t4_rc) -- $t4 / prs $t4_prs"
tk_n2=$(tk next)
echo "  | sikstack task done 1 --pr ws#49 --pr other#3 --note ... -> $t4"
echo "  | sikstack next (task done):"; printf '%s\n' "$tk_n2" | sed 's/^/  |   /'
tk_refuse 1 task done "$T1" --pr "ws#50" --note "again"
tk_refuse 1 task drop "$T1" --note "late"
[ -z "$tk_bad" ] && ! printf '%s\n' "$tk_n2" | grep -q '^open_task=' && [ "$tk_n2" = "$tk_n0" ] \
  && ok "once done, next prints no open_task line (its output is next's without the task), and a second done or a drop of the done task is refused with nothing written" \
  || bad "after done: next or the not-open refusal broke --$tk_bad $(printf '%s\n' "$tk_n2" | grep '^open_task=')"
# (5) task drop: by T<n>, with --phase naming the phase it grew into (brief), and without.
t5a=$(tk task new "Grow it" --words "the second ask"); T2=$(printf '%s\n' "$t5a" | sed -n 's/^created \(T2-[0-9a-z]*\): .*/\1/p')
tk_e0=$(tk_events)
t5=$(tk task drop T2 --note "grew into a phase" --phase 1); t5_rc=$?
t6a=$(tk task new "Abandon it" --words "the third ask"); T3=$(printf '%s\n' "$t6a" | sed -n 's/^created \(T3-[0-9a-z]*\): .*/\1/p')
t6=$(tk task drop "${T3#T}" --note "not needed"); t6_rc=$?
[ "$t5_rc$t6_rc" = 00 ] && [ -n "$T2" ] && [ -n "$T3" ] && [ "$t5" = "dropped $T2 (grew into P1)" ] && [ "$(tk_field "$T2" status)" = dropped ] \
  && [ "$(tk_field "$T2" phase)" = P1 ] && [ "$(tk_field "$T2" note)" = "grew into a phase" ] && [ "$(tk_field "$T2" closed_at)" != null ] \
  && [ "$(tk_field "$T3" phase)" = null ] && [ "$(tk_field "$T3" status)" = dropped ] && [ "$(tk_events)" = $((tk_e0 + 3)) ] \
  && [ "$(tk_last_event)" = "task_dropped $T3 " ] && grep -q "\"type\": \"task_dropped\", \"task\": \"$T2\", \"phase\": \"P1\"" "$TW/works/events.jsonl" \
  && ok "task drop T2 --phase 1 records dropped, the note and phase P1 (the phase it grew into) with one task_dropped event naming it; a drop by its tailed number with no --phase keeps phase null" \
  || bad "task drop broke (rc $t5_rc/$t6_rc) -- $t5 / $t6"
# (5b) task done with no --pr (0.17.1): work that changed no code lands with its note alone.
t5ba=$(tk task new "Deploy it" --words "deploy main"); T4=$(printf '%s\n' "$t5ba" | sed -n 's/^created \(T4-[0-9a-z]*\): .*/\1/p')
tk_e0=$(tk_events)
t5b=$(tk task done 4 --note "deployed d512a1b; health green"); t5b_rc=$?
[ "$t5b_rc" = 0 ] && [ -n "$T4" ] && [ "$t5b" = "done $T4 (no pull request)" ] && [ "$(tk_field "$T4" status)" = done ] \
  && [ "$(tk_field "$T4" prs)" = "[]" ] && [ "$(tk_field "$T4" note)" = "deployed d512a1b; health green" ] \
  && [ "$(tk_field "$T4" closed_at)" != null ] && [ "$(tk_events)" = $((tk_e0 + 1)) ] && [ "$(tk_last_event)" = "task_done $T4 " ] \
  && ok "task done 4 with no --pr (work that changed no code) records $T4 done with no PRs, the note and closed_at, prints (no pull request), one task_done event" \
  || bad "task done with no --pr broke (rc $t5b_rc) -- $t5b / prs $(tk_field "$T4" prs)"
# (6) check: good files pass; each hand-break fails naming the file.
t7=$(tk check --no-rebuild); t7_rc=$?
echo "  | sikstack check --no-rebuild -> $(printf '%s\n' "$t7" | tail -1)"
tk_chk_bad=""
tk_break() {  # tk_break <label> <file name> <python edit of d> <expected text>
  local f="$TW/works/tasks/$2" out rc
  python3 - "$TW/works/tasks/$T1.json" "$f" "$3" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
exec(sys.argv[3])
open(sys.argv[2], "w").write(json.dumps(d, ensure_ascii=False, indent=2) + "\n")
PY
  out=$(tk check --no-rebuild); rc=$?
  if [ "$rc" != 1 ] || ! printf '%s\n' "$out" | grep -q "^- \.sikstack/works/tasks/$2: .*$4"; then tk_chk_bad="$tk_chk_bad [$1: rc $rc $(printf '%s\n' "$out" | tail -2)]"; fi
}
cp "$TW/works/tasks/$T1.json" "$TKT/t1.keep"
tk_break "id not the name" T9-ab.json 'pass' "is not the file's name"; rm -f "$TW/works/tasks/T9-ab.json"
tk_break "unknown status" "$T1.json" 'd["status"] = "closed"' "status 'closed' is not one of"; cp "$TKT/t1.keep" "$TW/works/tasks/$T1.json"
tk_break "empty words" "$T1.json" 'd["words"] = ""' "words is empty"; cp "$TKT/t1.keep" "$TW/works/tasks/$T1.json"
t8=$(tk check --no-rebuild); t8_rc=$?
[ "$t7_rc" = 0 ] && [ -z "$tk_chk_bad" ] && [ "$t8_rc" = 0 ] \
  && ok "check passes the good task files (a done task with no PR among them) and fails, naming works/tasks/<file>, an id that is not its file's name, an unknown status and empty words" \
  || bad "check's task validation broke (rc $t7_rc/$t8_rc)$tk_chk_bad -- $(printf '%s\n' "$t7" | tail -2)"
# (7) the help names the verbs and next's line; sik-mode routes one commit of understood work to a task.
t9=$(tk task --help); t10=$(tk --help)  # a command's help= is printed in the top-level listing
printf '%s\n' "$t9" | grep -q 'new' && printf '%s\n' "$t9" | grep -q 'done' && printf '%s\n' "$t9" | grep -q 'drop' \
  && printf '%s\n' "$t10" | tr -s ' \n' ' ' | grep -q 'open_task=<T> <title>' \
  && ok "task --help lists new, done and drop; next's help in sikstack --help names open_task=<T> <title>" \
  || bad "the task help or sik-mode's rule is missing -- $(printf '%s\n' "$t9" | head -3) / $(printf '%s\n' "$t10" | tr -s ' \n' ' ' | grep -o 'open_task[^ ]*' | head -2)"
# (7b) the instructed form reaches the record through no shell: the agent writes the ask to a file with its file tool
# (here python writes the bytes) and runs task new '<title>' --words-file <path> (or - for stdin), the title and --note
# in single quotes. Each ask is stored byte for byte; an empty, blank, missing, undecodable source, or both sources, is
# refused, writing nothing.
TKA="$TKT/asks"; mkdir -p "$TKA"
python3 - "$TKA" <<'PY'
import pathlib, sys
d = pathlib.Path(sys.argv[1])
asks = {
    "dollar": "make it $5 a month and keep $HOME as is",
    "backtick": "rename the `echo X` line",
    "subst": "drop the $(echo X) call",
    "quotes": "the \"reader\" column, it's 50% of the screen",
    "newline": "first line\nsecond line",
    "crlf": "one\r\ntwo\r\n",
    "korean": "리더 칼럼을 넓혀줘",
    "edges": "  \t padded ask \n\n",
    "dash": "-x --words y: the old flag",
}
for name, ask in asks.items():
    (d / name).write_bytes(ask.encode("utf-8"))
(d / "empty").write_bytes(b"")
(d / "blank").write_bytes(b"  \n\t\n")
(d / "latin1").write_bytes("café".encode("latin-1"))
PY
tk_same() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["words"].encode("utf-8") == open(sys.argv[2], "rb").read())' "$TW/works/tasks/$1.json" "$2" 2>&1; }
tk_wf_bad=""
for k in dollar backtick subst quotes newline crlf korean edges dash; do
  o=$(tk task new 'Ask '"$k" --words-file "$TKA/$k"); T=$(printf '%s\n' "$o" | sed -n 's/^created \(T[0-9]*-[0-9a-z]*\): .*/\1/p')
  [ -n "$T" ] && [ "$(tk_same "$T" "$TKA/$k")" = True ] || tk_wf_bad="$tk_wf_bad [$k: $o]"
done
o=$(tk task new 'Ask relative' --words-file ../../asks/korean); T=$(printf '%s\n' "$o" | sed -n 's/^created \(T[0-9]*-[0-9a-z]*\): .*/\1/p')
[ -n "$T" ] && [ "$(tk_same "$T" "$TKA/korean")" = True ] || tk_wf_bad="$tk_wf_bad [relative path: $o]"
o=$(tk task new 'Ask stdin' --words-file - < "$TKA/dash"); T=$(printf '%s\n' "$o" | sed -n 's/^created \(T[0-9]*-[0-9a-z]*\): .*/\1/p')
[ -n "$T" ] && [ "$(tk_same "$T" "$TKA/dash")" = True ] || tk_wf_bad="$tk_wf_bad [stdin: $o]"
# The title and the note, in single quotes (an apostrophe written '\''), are not rewritten either.
o=$(tk task new 'Rename the `echo X` line for $5, $(echo X) and "$HOME", it'\''s' --words-file "$TKA/backtick")
T=$(printf '%s\n' "$o" | sed -n 's/^created \(T[0-9]*-[0-9a-z]*\): .*/\1/p')
o2=$(tk task drop "$T" --note 'kept `echo X`, $5, $(echo X) and "$HOME"; it'\''s fine')
tk_tn=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1], encoding="utf-8")); print(d["title"] == "Rename the `echo X` line for $5, $(echo X) and \"$HOME\", it'"'"'s" and d["note"] == "kept `echo X`, $5, $(echo X) and \"$HOME\"; it'"'"'s fine")' "$TW/works/tasks/$T.json" 2>&1)
[ "$tk_tn" = True ] || tk_wf_bad="$tk_wf_bad [title/note: $o / $o2 / $tk_tn]"
tk_bad=""
tk_refuse 1 task new 'a title' --words-file "$TKA/empty"
tk_refuse 1 task new 'a title' --words-file "$TKA/blank"
tk_refuse 1 task new 'a title' --words-file - < /dev/null
tk_refuse 1 task new 'a title' --words-file "$TKA/nowhere"
tk_refuse 1 task new 'a title' --words-file "$TKA"
tk_refuse 1 task new 'a title' --words-file "$TKA/latin1"
tk_refuse 2 task new 'a title' --words "the ask" --words-file "$TKA/dollar"
tk_refuse 2 task new 'a title' --words-file
tk_wf_skill=$(cat "$PLUGIN/skills/sik-mode/SKILL.md" "$PLUGIN/skills/create-phase/SKILL.md")
[ -z "$tk_wf_bad" ] && [ -z "$tk_bad" ] && printf '%s\n' "$tk_wf_skill" | grep -q -- "--words-file <path>" \
  && ! printf '%s\n' "$tk_wf_skill" | grep -qE -- 'task (new|done|drop)[^`]*"' \
  && ok "the file form stores each ask byte for byte (\$5 and \$HOME, a backticked span not run, \$(...), both quotes, a newline, CRLF, Korean, edge whitespace, a dash-led ask; a relative path and - for stdin), the single-quoted title and --note keep their \$, backticks and apostrophe, and an empty, blank, missing, directory or non-UTF-8 source, or --words with --words-file, is refused in one line writing nothing; sik-mode and create-phase name the file form and no task command with a double-quoted title, --words or --note" \
  || bad "the words file form broke:$tk_wf_bad$tk_bad"
# (8) a linked checkout: task new sends works/tasks/<T>.json in its batch at its bytes; drop --phase on a phase leased to
# another checkout runs, where a write to that phase is refused.
TKC="$TKT/cloud"; TKX="$TKT/xdg"
tkc() { ( cd "$TKC" && XDG_CONFIG_HOME="$TKX" python3 "$ENG" "$@" 2>&1 ); }
{ mkhost "$TKC" && tkc phase new --phase P1 --name Core --objective "leased elsewhere" \
  && git -C "$TKC/.sikstack" add -A && git -C "$TKC/.sikstack" commit -qm plan; } > "$TKT/csetup.txt" 2>&1 \
  || bad "tasks: the linked probe's install failed -- $(tail -3 "$TKT/csetup.txt")"
printf 'task-smoke-%s\n' "$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')" > "$TKT/key"; chmod 600 "$TKT/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$TKT/fake" --port-file "$TKT/port" --key-file "$TKT/key" \
  --project proj-1 --org org-1 --lifetime 600 > "$TKT/fake.txt" 2>&1 &
TK_PID=$!
for _ in $(seq 1 100); do [ -s "$TKT/port" ] && break; sleep 0.1; done
TKS="http://127.0.0.1:$(cat "$TKT/port" 2>/dev/null)"
mkdir -p "$TKC/.sikstack/.hi2vi" "$TKX/sikstack" && chmod 700 "$TKX/sikstack" && set_link "$TKC/.sikstack" "$TKS"
python3 - "$TKX/sikstack/workspace-keys.json" "$TKS" "$TKT/key" <<'PY' || bad "tasks: could not write the link"
import json, os, sys
keys, server, keyfile = sys.argv[1:]
fd = os.open(keys, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump({server: {"proj-1": {"key": open(keyfile).read().strip(), "org_id": "org-1", "saved_at": "2026-12-02T00:00:00Z"}}}, f)
PY
tkc next > "$TKT/cnext.txt"
tc1=$(tkc task new "Linked work" --words "$TK_WORDS"); tc1_rc=$?
TC=$(printf '%s\n' "$tc1" | sed -n 's/^created \(T1-[0-9a-z]*\): .*/\1/p')
tk_cloud() { python3 - "$TKS" "$@" <<'PY'
import hashlib, http.client, json, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
def call(method, path, body=None):
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    conn.request(method, path, json.dumps(body) if body is not None else None, {"Content-Type": "application/json"})
    r = conn.getresponse()
    return r.status, r.read()
if sys.argv[2] == "sha":
    files = json.loads(call("GET", "/_fake/state")[1])["files"]
    f = files.get(sys.argv[3])
    print(f["sha256"] if f and not f["deleted"] else "absent")
elif sys.argv[2] == "lease":
    data = json.load(open(sys.argv[3]))
    data["execution"] = {"mode": "parallel", "branch": "phase/P1-core", "worktree": None,
                         "lease": {"checkout": "elsewhere.P1", "at": "2026-12-02T00:00:00Z"}}
    status, _ = call("POST", "/_fake/write", {"path": "works/phases/active/P1/phase.json",
                     "content": json.dumps(data, ensure_ascii=False, indent=2) + "\n"})
    print(status)
PY
}
tc_sha_cloud=$(tk_cloud sha "works/tasks/$TC.json"); tc_sha_disk=$(sha "$TKC/.sikstack/works/tasks/$TC.json")
tc_lease=$(tk_cloud lease "$TKC/.sikstack/works/phases/active/P1/phase.json")
tc2=$(printf -- '- a note\n' | tkc section P1 Now --append --file /dev/stdin); tc2_rc=$?
tc3=$(tkc task drop "$TC" --note "grew into P1" --phase P1); tc3_rc=$?
tc_sha3_cloud=$(tk_cloud sha "works/tasks/$TC.json"); tc_sha3_disk=$(sha "$TKC/.sikstack/works/tasks/$TC.json")
kill "$TK_PID" 2>/dev/null; wait "$TK_PID" 2>/dev/null
[ "$tc1_rc" = 0 ] && [ -n "$TC" ] && [ "$tc_sha_cloud" = "$tc_sha_disk" ] && [ "$tc_lease" = 200 ] \
  && [ "$tc2_rc" = 1 ] && printf '%s\n' "$tc2" | grep -q 'is leased to checkout elsewhere.P1' \
  && [ "$tc3_rc" = 0 ] && [ "$tc_sha3_cloud" = "$tc_sha3_disk" ] && [ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["phase"])' "$TKC/.sikstack/works/tasks/$TC.json")" = P1 ] \
  && ok "linked: task new's batch puts works/tasks/$TC.json in sikstack at its disk bytes; with P1 leased to another checkout a section write to P1 is refused naming the holder, while task drop --phase P1 runs and its file lands too" \
  || bad "the linked task probe broke (rc $tc1_rc/$tc2_rc/$tc3_rc, sha $tc_sha_cloud vs $tc_sha_disk, then $tc_sha3_cloud vs $tc_sha3_disk, lease $tc_lease) -- $tc1 / $tc2 / $tc3"
echo "tasks test runtime: $(( $(date +%s) - tk_t0 ))s"
python3 "$PLUGIN/tests/library_test.py" "$PLUGIN" && ok "sikstack library: its sign-in, key file, env names, import and guide (tests/library_test.py, its lines above)" || bad "sikstack library: tests/library_test.py failed (its FAIL lines above)"
