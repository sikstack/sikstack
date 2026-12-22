# Workspace tasks (the Backlog's Tasks list)

**Reach it:** the project's Workspace page, `/projects/<id>/workspace/backlog`: its **Tasks** panel, under Phases and above Archived phases, lists every `works/tasks/<T>.json` the last sync carried (open ones first, newest first), and is not drawn at all while there is none. A task has no page: its row is its title, with its id first on the quiet line under it (then its dates), its state in words (Open, Done, Dropped), its note, its pull requests (a link when the engine stored the PR's GitHub address, `repo#number` as text when it did not), the phase a dropped task became, and the operator's words in a native disclosure, **The ask**. `run.sh workspace <dir> --project verify-tasks-<time> --repo platform` makes the checkout: a multi-repo host with a product repo `platform` (its `origin` set to a made-up GitHub address here, so `task done --pr platform#49` stores a link), with the branch's engine, linked to a new project of its own, so its tasks are only these.

**Drive it:** a `sync` before any task and the Backlog drawn with no Tasks panel; then three tasks made with the branch's engine (`task new`, one with a Korean title and words of two lines), the first landed with `task done --pr platform#49 --pr vocky#7` (one PR linked, one plain), the third dropped into a phase `P1` made for it; `sync`; the page shows each title and state, `platform#49` as a link to its GitHub address, `vocky#7` as text, "Became P1", and the Korean words as written once their disclosure is opened; shot at 1440 and 375 with no sideways overflow.

```bash drive
pw() { playwright-cli -s="$SESSION" "$@" >>"$EV/drive.log" 2>&1; }
js() { playwright-cli -s="$SESSION" --raw eval "$1"; }
q() { printf '%s' "$1" | python3 -c 'import json,sys;print(json.dumps(sys.stdin.read()))'; }
see() { # JS expressions: wait up to 15 s for each to be true
  local e i
  for e in "$@"; do
    i=0
    until [ "$(js "() => ($e)")" = "true" ]; do
      i=$((i + 1)); [ "$i" -gt 15 ] && { echo "not seen: $e (at $(js '() => location.href'))"; return 1; }; sleep 1
    done
    echo "seen: $e"
  done
}
fail() { echo "FAIL $*"; exit 1; }
# A task row's id: the first item of the quiet line under its title (the row has no `.ws-id` cell).
ID='.ws-sub > .backlog-task-date:first-child'
# row(id, text): the Tasks panel holds a row whose id is id and whose text holds text
row() {
  printf '[...document.querySelectorAll(".backlog-tasks .ws-row")].some(r => r.querySelector("%s")?.textContent.trim() === %s && r.innerText.includes(%s))' "$ID" "$(q "$1")" "$(q "$2")"
}
HEAD='[...document.querySelectorAll("h2")].some(h => h.textContent.trim() === "Tasks")'

# 0. The member's session; a linked multi-repo host on its own project, its product repo with a GitHub origin.
"$RUN" signin
T=$(date +%H%M%S); LOG="$EV/tasks-$T.log"
eval "$("$RUN" workspace "$EV/tasks-$T" --project "verify-tasks-$T" --repo platform)"
sk() { (cd "$WS" && env -u SIKSTACK_ROOT XDG_CONFIG_HOME="$XDG" SIKSTACK_NO_OFFER=1 "$SK" "$@"); }
git -C "$WS/platform" remote add origin https://github.com/verify-owner/platform.git

# 1. No task yet: after a sync the Backlog draws Phases and no Tasks panel.
out=$(sk sync 2>&1); printf '%s\n' "$out" >>"$LOG"
printf '%s\n' "$out" | grep -q '^in sync' || fail "first sync: $out"
pw resize 1440 900
pw goto "$WEB/projects/$PROJECT/workspace/backlog"
see '[...document.querySelectorAll("h2")].some(h => h.textContent.trim() === "Phases")'
[ "$(js "() => $HEAD")" = false ] || fail "a Tasks panel is drawn with no task"
pw screenshot --filename="$EV/workspace-tasks-empty.png"
echo "ok   no task: no Tasks panel"

# 2. Three tasks through the branch's engine: one done with two PRs, one open (Korean), one dropped into P1.
KO_WORDS=$'할 일 목록을 정리해 줘.\n완료된 항목은 아래로 내려 줘.'
sk task new "Fix the footer typo" --words "fix the footer typo on the landing page" >>"$LOG" 2>&1 || fail "task new 1"
sk task new "할 일 목록 정리" --words "$KO_WORDS" >>"$LOG" 2>&1 || fail "task new 2"
sk task new "Rework the whole export" --words "make export stream big projects" >>"$LOG" 2>&1 || fail "task new 3"
sk task done 1 --pr platform#49 --pr vocky#7 --note "checked on the page; not deployed" >>"$LOG" 2>&1 || fail "task done 1"
sk phase new --phase P1 --name "Streamed export" --objective "export big projects as a stream" >>"$LOG" 2>&1 || fail "phase new P1"
sk task drop 3 --note "grew into a phase" --phase P1 >>"$LOG" 2>&1 || fail "task drop 3"
T1=$(sed -n 's/^created \(T1-[^:]*\):.*/\1/p' "$LOG"); T2=$(sed -n 's/^created \(T2-[^:]*\):.*/\1/p' "$LOG")
T3=$(sed -n 's/^created \(T3-[^:]*\):.*/\1/p' "$LOG")
[ -n "$T1" ] && [ -n "$T2" ] && [ -n "$T3" ] || { cat "$LOG"; fail "task new printed no ids"; }
cp "$WS/.sikstack/works/tasks/$T1.json" "$EV/task-done.json"
out=$(sk sync 2>&1); printf '%s\n' "$out" >>"$LOG"
printf '%s\n' "$out" | grep -q '^in sync' || fail "sync after the tasks: $out"
echo "ok   $T1 done (platform#49, vocky#7), $T2 open, $T3 dropped into P1; synced"

# 3. The Backlog: the Tasks panel, each title and state, the PRs, the phase; the Korean words in their disclosure.
pw goto "$WEB/projects/$PROJECT/workspace/backlog"
see "$HEAD" "$(row "$T1" 'Fix the footer typo')" "$(row "$T1" Done)" "$(row "$T2" '할 일 목록 정리')" "$(row "$T2" Open)" \
  "$(row "$T3" 'Rework the whole export')" "$(row "$T3" Dropped)" "$(row "$T3" 'Became P1')" "$(row "$T1" 'checked on the page; not deployed')"
"$RUN" expect "Tasks" "3 tasks" "platform#49" "vocky#7"
# the three were made in one second: the newer number leads among the closed (T3 before T1)
[ "$(js "() => [...document.querySelectorAll('.backlog-tasks $ID')].map(e => e.textContent.trim()).join(' ') === $(q "$T2 $T3 $T1")")" = true ] \
  || fail "the rows are not open first, then newest first"
[ "$(js '() => document.querySelector(".backlog-tasks a[href=\"https://github.com/verify-owner/platform/pull/49\"]")?.textContent.trim() === "platform#49"')" = true ] \
  || fail "platform#49 is not a link to its GitHub address"
[ "$(js '() => [...document.querySelectorAll(".backlog-tasks a")].some(a => a.textContent.includes("vocky#7"))')" = false ] \
  || fail "vocky#7 (no stored address) is drawn as a link"
js "() => { const d = [...document.querySelectorAll('.backlog-tasks .ws-row')].find(r => r.querySelector('$ID')?.textContent.trim() === $(q "$T2")).querySelector('details'); d.open = true; return d.open; }" >/dev/null
[ "$(js "() => [...document.querySelectorAll('.backlog-tasks details[open] p')].some(p => p.innerText === $(q "$KO_WORDS"))")" = true ] \
  || fail "the Korean words are not shown as written"
js '() => document.querySelector(".backlog-tasks").closest("section").innerText' >"$EV/workspace-tasks-panel.txt"
echo "ok   the Tasks panel lists $T2 Open, then $T3 Dropped into P1 and $T1 Done (newest first)"
echo "ok   $T1 Done with platform#49 linked and vocky#7 as text, $T3 Dropped into P1; the words as written"
for w in 1440 375; do
  pw resize "$w" 900; sleep 1
  [ "$(js '() => document.documentElement.scrollWidth <= document.documentElement.clientWidth')" = true ] || fail "the page at $w scrolls sideways"
  pw screenshot --filename="$EV/workspace-tasks-$w.png" --full-page
done
pw resize 1440 900
pw screenshot --filename="$EV/workspace-tasks.png"
echo "workspace-tasks: PASS"
```

**Proof:** the block ends `workspace-tasks: PASS`, each `ok` line above it in `feature-workspace-tasks.log`. In `$EV`: `tasks-<time>.log` (the engine's lines: `created T1-..`, `done T1-..: platform#49, vocky#7`, `dropped T3-..`, both syncs), `task-done.json` (the record the engine wrote, `prs[0].url` the GitHub address and `prs[1].url` null), `workspace-tasks-empty.png` (the Backlog with no Tasks panel), `workspace-tasks-panel.txt` (the panel's text), `workspace-tasks-1440.png` and `workspace-tasks-375.png` (the three rows, the Korean task's words open, full page), `workspace-tasks.png`.
