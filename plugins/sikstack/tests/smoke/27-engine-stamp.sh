# tests/smoke/27-engine-stamp.sh: the engine stamp and the Migration notes. Tests 40 41.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 40: the engine stamp (works/engine.json) -- init commits it; against a stamp of a later release a write refuses in one line (both versions, the update for Claude Code and for Antigravity, the rollback way out, no friction offer) with nothing written, in-process through workflow.run too, and next and check run with one warning line and no rebuild; a newer engine raises it at its first real change (not at a same-bytes rewrite) and records (old, new) once; with no stamp the backlog's version line seeds old by release order (2.1.0 before 0.3.0), never refusing; a worktree's start commit carries it, the gate's exemption counts it, and merge-finish keeps the later release of the two sides; in cloud mode the refusal comes before any effect: unlink --from-disk keeps .hi2vi/ and the link, and a linked next leaves the web inbox pending for a current engine; with work for each effect to do, the commit step (a hand edit on disk), an online unlink, sync --keep local and cloud against a stamp only sikstack holds, link joining it and sign-in each send nothing and keep nothing =="
# es_copy <var> <version>: a copy of this plugin whose plugin.json says <version>, listed atop its CHANGELOG like a release.
es_copy() { local _esd; newtmp _esd; cp -R "$PLUGIN/." "$_esd/"; python3 - "$_esd" "$2" <<'PY'
import json, sys
d, v = sys.argv[1:]
p = f"{d}/.claude-plugin/plugin.json"; j = json.load(open(p)); old = j["version"]; j["version"] = v; open(p, "w").write(json.dumps(j, indent=2) + "\n")
c = f"{d}/CHANGELOG.md"; t = open(c).read(); i = t.index(f"## {old} — ")
newer = [u for u in ("0.98.0", "0.99.0") if u == v or (v == "0.99.0" and u == "0.98.0")]
open(c, "w").write(t[:i] + "".join(f"## {u} — 2099-01-01\n\n- a later release.\n\n" for u in reversed(newer)) + t[i:])
PY
printf -v "$1" '%s' "$_esd/scripts/workflow.py"; }
es_copy ES98 0.98.0; es_copy ES99 0.99.0
ES_RUN=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$PLUGIN/.claude-plugin/plugin.json")
es_stamp() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$1/works/engine.json" 2>/dev/null || echo none; }
es_set() { printf '{\n  "version": "%s"\n}\n' "$2" > "$1/works/engine.json" && git -C "$1" add works/engine.json && git -C "$1" commit -qm "stamp $2"; }
es_tree() { ( cd "$1" && { git status --short; find works docs -type f -exec shasum {} +; } | sha_stdin ); }
newtmp ESH; mkhost "$ESH" >/dev/null 2>&1; ES="$ESH/.sikstack"
[ "$(es_stamp "$ES")" = "$ES_RUN" ] && [ "$(git -C "$ES" show HEAD:works/engine.json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["version"])')" = "$ES_RUN" ] \
  && [ -z "$(git -C "$ES" status --short)" ] \
  && ok "init writes works/engine.json at the plugin's version ($ES_RUN) and commits it with the workspace" || bad "init's stamp is wrong: $(es_stamp "$ES") / $(git -C "$ES" status --short)"
# (a) an older engine than the stamp: each write refuses in one line and writes nothing.
( cd "$ES" && python3 "$ENG" phase new --phase P1 --name probe --objective o >/dev/null && git add -A && git commit -qm p1 )
es_set "$ES" 99.0.0; es_t0=$(es_tree "$ES"); es_bad=""
for es_cmd in "phase new --phase P2 --name x --objective y" "slice status P1.DECOMP in_progress" "section P1 Now --append"; do
  es_o=$( cd "$ES" && printf -- '- a note\n' | env -u SIKSTACK_NO_OFFER python3 "$ENG" $es_cmd 2>&1 ); es_rc=$?  # shellcheck disable=SC2086
  { [ "$es_rc" = 1 ] && [ "$(printf '%s\n' "$es_o" | grep -c .)" = 1 ] \
      && printf '%s\n' "$es_o" | grep -qF "sikstack $ES_RUN is older than sikstack 99.0.0, which last wrote this workspace (.sikstack/works/engine.json), so it writes nothing: restart the app this sikstack runs in to load the updated plugin, after updating it there first if this machine's install is older (Claude Code: \`claude plugin update sikstack@sikstack\`; Antigravity: \`agy plugin install\` its newer sikstack bundle) -- nothing was written (on a deliberate rollback to $ES_RUN: set that file's version to \"$ES_RUN\" and commit it)"; } \
    || es_bad="$es_bad [$es_cmd rc=$es_rc: $es_o]"
done
[ -z "$es_bad" ] && [ "$es_t0" = "$(es_tree "$ES")" ] && [ -z "$(git -C "$ES" status --short)" ] \
  && ok "against a stamp of 99.0.0, phase new, slice status and section --append each refuse in one line naming both versions, each harness's update and the rollback way out, exit 1, no friction offer, nothing written" \
  || bad "a write against a later stamp did not refuse cleanly --$es_bad -- $(git -C "$ES" status --short)"
es_o=$( cd "$ES" && python3 - "$PLUGIN/scripts" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
import workflow
tokens = ["slice", "status", "P1.DECOMP", "in_progress"]
args = workflow.build_parser().parse_args(tokens)
args.cmd = f"{args.cmd} {args.verb}"
print(f"rc={workflow.with_offer(lambda: workflow.run(args, tokens), tokens)}")
PY
)
printf '%s\n' "$es_o" | grep -qx 'rc=1' && printf '%s\n' "$es_o" | grep -q "^sikstack $ES_RUN is older than sikstack 99.0.0, .*Claude Code: .*; Antigravity: " && [ "$es_t0" = "$(es_tree "$ES")" ] \
  && ok "the same write run in-process through workflow.run (the adapter's path) refuses the same way, nothing written" || bad "the in-process write did not refuse: $es_o"
# (b) reads still run: one warning line on stderr, no rebuild (the backlog keeps its inode).
es_ino=$(ls -i "$ES/works/backlog.md" | awk '{print $1}'); es_rbad=""
for es_cmd in "next" "check --no-rebuild" "check"; do
  es_out=$( cd "$ES" && python3 "$ENG" $es_cmd 2>"$ESH/err.txt" ); es_rc=$?  # shellcheck disable=SC2086
  { [ "$es_rc" = 0 ] && [ -n "$es_out" ] && [ "$(grep -c . "$ESH/err.txt")" = 1 ] \
      && grep -qx "warning: sikstack $ES_RUN is older than sikstack 99.0.0, which last wrote this workspace (.sikstack/works/engine.json): this command ran read-only and rebuilt nothing; restart the app this sikstack runs in to load the updated plugin, after updating it there first if this machine's install is older (Claude Code: \`claude plugin update sikstack@sikstack\`; Antigravity: \`agy plugin install\` its newer sikstack bundle)" "$ESH/err.txt"; } \
    || es_rbad="$es_rbad [$es_cmd rc=$es_rc: $(cat "$ESH/err.txt")]"
done
[ -z "$es_rbad" ] && [ "$es_ino" = "$(ls -i "$ES/works/backlog.md" | awk '{print $1}')" ] && [ "$es_t0" = "$(es_tree "$ES")" ] \
  && ok "against it, next, check --no-rebuild and check exit 0 with their output and one warning line, and rewrite no dashboard" || bad "a read against a later stamp is wrong --$es_rbad"
es_set "$ES" "$ES_RUN"
( cd "$ES" && python3 "$ENG" slice status P1.DECOMP in_progress >/dev/null 2>&1 ) && [ "$(es_stamp "$ES")" = "$ES_RUN" ] \
  && ok "after the rollback edit the refusal names (the stamp set to the running version and committed), the write runs" || bad "the rollback way out did not work"
git -C "$ES" add -A && git -C "$ES" commit -qm work
# (c) a newer engine raises it at its first real change, once; a same-bytes rewrite alone raises nothing.
es_drive() { ( cd "$ES" && python3 - "$1" "${@:2}" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import workflow, wf_stamp
tokens = sys.argv[2:]
args = workflow.build_parser().parse_args(tokens)
if getattr(args, "verb", None):
    args.cmd = f"{args.cmd} {args.verb}"
code = workflow.with_offer(lambda: workflow.run(args, tokens), tokens)
print(f"rc={code} raised={wf_stamp._ENGINE['raised']}")
PY
) 2>&1 | tail -1; }
es_r1=$(es_drive "$(dirname "$ES98")" next); es_s1=$(es_stamp "$ES")
es_r2=$(es_drive "$(dirname "$ES98")" slice status P1.DECOMP ready); git -C "$ES" add -A && git -C "$ES" commit -qm raised
git -C "$ES" show HEAD~1:works/engine.json > "$ES/works/engine.json" && git -C "$ES" commit -qam "stamp back, the dashboards already the newer engine's"
es_r3=$(es_drive "$(dirname "$ES98")" next); es_s3=$(es_stamp "$ES")
[ "$es_r1" = "rc=0 raised=('$ES_RUN', '0.98.0')" ] && [ "$es_s1" = 0.98.0 ] && [ "$es_r2" = "rc=0 raised=None" ] \
  && [ "$es_r3" = "rc=0 raised=None" ] && [ "$es_s3" = "$ES_RUN" ] && [ -z "$(git -C "$ES" status --short)" ] \
  && ok "a newer engine's first next raises the stamp to its version and records (old, new) = ($ES_RUN, 0.98.0); its next command records nothing; a same-bytes rewrite alone raises nothing" \
  || bad "the raise is wrong -- [$es_r1 stamp $es_s1] [$es_r2] [$es_r3 stamp $es_s3 status $(git -C "$ES" status --short)]"
# (d) no stamp: the backlog's sikstack version line seeds old (release order), never refusing.
es_cbad=""
for es_case in "0.8.0:('0.8.0', '$ES_RUN')" "2.1.0:('2.1.0', '$ES_RUN')" "unknown:(None, '$ES_RUN')" "none:(None, '$ES_RUN')" "99.0.0:(None, '$ES_RUN')" "$ES_RUN:None"; do
  es_line=${es_case%%:*}; es_want=${es_case#*:}
  newtmp ESN; mkhost "$ESN" >/dev/null 2>&1; ES="$ESN/.sikstack"
  git -C "$ES" rm -q works/engine.json
  if [ "$es_line" = none ]; then sed -i.bak '/^- sikstack version:/d' "$ES/works/backlog.md"
  else sed -i.bak "s/^- sikstack version: .*/- sikstack version: \`$es_line\`/" "$ES/works/backlog.md"; fi
  rm -f "$ES/works/backlog.md.bak"; git -C "$ES" add -A && git -C "$ES" commit -qm "line $es_line"
  es_r=$(es_drive "$PLUGIN/scripts" phase new --phase P1 --name x --objective y)
  [ "$es_r" = "rc=0 raised=$es_want" ] && [ "$(es_stamp "$ES")" = "$ES_RUN" ] || es_cbad="$es_cbad [$es_line: $es_r]"
done
es_order=$( cd "$ES" && python3 - "$PLUGIN/scripts" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import wf_stamp
print(all(wf_stamp.release_cmp("2.1.0", v) < 0 for v in ("0.3.0", "0.4.0", "0.5.0", "0.5.1", "0.6.0", "0.7.0", "0.8.0", "0.8.1")))
PY
)
[ -z "$es_cbad" ] && [ "$es_order" = True ] \
  && ok "with no stamp a backlog line of 0.8.0 or 2.1.0 seeds old, unknown, no line or an unlisted 99.0.0 give None, a line of $ES_RUN records nothing raised, none refuses, the stamp is written; 2.1.0 reads older than every 0.x release from 0.3.0 up" \
  || bad "the pre-stamp fallback is wrong --$es_cbad (2.1.0 older than 0.3.0 up: $es_order)"
# (e) a worktree phase: the start commit carries the stamp, the gate counts it, merge-finish keeps the later release.
newtmp ESW; mkhost "$ESW" >/dev/null 2>&1; ES="$ESW/.sikstack"; printf '/.claude/\n' >> "$ESW/.git/info/exclude"
git -C "$ES" rm -q works/engine.json && git -C "$ES" commit -qm "an older workspace, no stamp"
( cd "$ES" && python3 "$ENG" phase new --phase P1 --name Side --objective o && python3 "$ENG" phase new --phase P2 --name Busy --objective o \
  && python3 "$ENG" slice status P2.DECOMP in_progress && rm works/engine.json && git add -A && git commit -qm phases ) >/dev/null 2>&1
es_ws=$( cd "$ESW" && python3 "$ENG" worktree start P1 --host-branch feat/side 2>&1 ); ESWT=$(printf '%s\n' "$es_ws" | sed -n 's/^host_worktree=//p'); ES_BR=$(printf '%s\n' "$es_ws" | sed -n 's/^branch=//p')
git -C "$ES" show --name-only --format= HEAD | grep -qx works/engine.json && [ -z "$(git -C "$ES" status --short)" ] \
  && ok "worktree start on a workspace with no stamp raises it and its stamp commit carries works/engine.json (the tree left clean)" \
  || bad "the start commit lacks the stamp -- $(git -C "$ES" show --name-only --format= HEAD | tr '\n' ' ') / $(git -C "$ES" status --short)"
( cd "$ESWT" && python3 "$ES98" slice status P1.DECOMP in_progress && git -C .sikstack add -A && git -C .sikstack commit -qm "P1 at 0.98.0" ) >/dev/null 2>&1
es_g=$( cd "$ESW" && python3 "$ENG" worktree gate P1 2>&1 | grep '^exemption=' )
git -C "$ES" diff --name-only main..."$ES_BR" | grep -qx works/engine.json && printf '%s\n' "$es_g" | grep -q '^exemption=phase-folder-only (' \
  && ok "a branch changing only its phase folder, the generated files and works/engine.json reads exemption=phase-folder-only" || bad "the gate's exemption did not count the stamp: $es_g"
( cd "$ES" && python3 "$ES99" agenda-add --title "main work" --author person:smoke && git add -A && git commit -qm "main at 0.99.0" ) >/dev/null 2>&1
git -C "$ES" merge -q --no-ff -m "merge P1" "$ES_BR" >/dev/null 2>&1
git -C "$ES" checkout -q --theirs -- works/engine.json
for es_f in $(git -C "$ES" diff --name-only --diff-filter=U | grep -v '^works/engine.json$'); do git -C "$ES" checkout -q --ours -- "$es_f"; done
git -C "$ES" add -A && git -C "$ES" commit -qm "merge P1 (the branch's stamp taken)"
es_m0=$(es_stamp "$ES"); es_mf98=$( cd "$ESW" && python3 "$ES98" worktree merge-finish 2>&1 ); es_mrc98=$?; es_m1=$(es_stamp "$ES")
es_mf99=$( cd "$ESW" && python3 "$ES99" worktree merge-finish 2>&1 ); es_mrc99=$?; es_m2=$(es_stamp "$ES")
[ "$es_m0" = 0.98.0 ] && [ "$es_mrc98" = 1 ] && printf '%s\n' "$es_mf98" | grep -q '^sikstack 0.98.0 is older than sikstack 0.99.0, which last wrote this workspace (.sikstack/works/engine.json, on one side of the merge)' \
  && [ "$es_m1" = 0.98.0 ] && [ "$es_mrc99" = 0 ] && [ "$es_m2" = 0.99.0 ] \
  && ok "two sides raised differently (0.98.0 taken over 0.99.0): merge-finish by 0.98.0 refuses naming 0.99.0, and by 0.99.0 leaves 0.99.0" \
  || bad "merge-finish did not keep the later release -- taken $es_m0; 0.98.0 rc=$es_mrc98 ($es_mf98) -> $es_m1; 0.99.0 rc=$es_mrc99 -> $es_m2"
# (f) cloud mode: in a stale process the refusal comes before any of the command's effects. unlink --from-disk, offline,
# refuses in one line with .hi2vi/ and the [cloud] table as they were (and runs after the rollback edit); against the
# fake, a linked next whose pull brings a later stamp leaves a pending web add pending (never refused) and sends
# nothing, and a current engine's next then applies it.
newtmp ESC; mkhost "$ESC" >/dev/null 2>&1; ES="$ESC/.sikstack"
set_link "$ES" "http://127.0.0.1:9"; mkdir -p "$ES/.hi2vi"; printf '{"head": 3, "files": {}}\n' > "$ES/.hi2vi/base.json"
git -C "$ES" add -A && git -C "$ES" commit -qm "linked, offline"; es_set "$ES" 0.99.0
es_u=$( cd "$ES" && python3 "$ENG" unlink --from-disk 2>&1 ); es_urc=$?
es_kept=no; [ -f "$ES/.hi2vi/base.json" ] && grep -q '^\[cloud\]' "$ES/config.toml" && es_kept=yes
es_set "$ES" "$ES_RUN"
es_u2=$( cd "$ES" && python3 "$ENG" unlink --from-disk 2>&1 ); es_u2rc=$?
( cd "$ES" && python3 "$ENG" next >/dev/null 2>&1 ); es_n3rc=$?
[ "$es_urc" = 1 ] && [ "$(printf '%s\n' "$es_u" | grep -c .)" = 1 ] && printf '%s\n' "$es_u" | grep -q "^sikstack $ES_RUN is older than sikstack 0.99.0, " \
  && [ "$es_kept" = yes ] && [ "$es_u2rc" = 0 ] && ! grep -q '^\[cloud\]' "$ES/config.toml" && [ "$es_n3rc" = 0 ] \
  && ok "unlink --from-disk offline against a stamp of 0.99.0 refuses in one line with .hi2vi/ and the [cloud] table untouched; after the rollback edit it runs and next exits 0" \
  || bad "a stale unlink --from-disk landed halfway -- rc=$es_urc ($es_u) kept=$es_kept; after the rollback rc=$es_u2rc ($es_u2), next rc=$es_n3rc"
newtmp ESF; mkhost "$ESF/a" >/dev/null 2>&1; ES="$ESF/a/.sikstack"
printf 'stamp-smoke-key\n' > "$ESF/key"; chmod 600 "$ESF/key"
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$ESF/fake" --port-file "$ESF/port" --key-file "$ESF/key" \
  --project proj-1 --org org-1 --lifetime 300 > "$ESF/fake.txt" 2>&1 &
ES_PID=$!
for _ in $(seq 1 100); do [ -s "$ESF/port" ] && break; sleep 0.1; done
ESS="http://127.0.0.1:$(cat "$ESF/port" 2>/dev/null)"
# es_fake <method> <path> [json]: a test-only request to the fake; prints the answer's JSON.
es_fake() { python3 - "$ESS" "$@" <<'PY'
import http.client, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
conn.request(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None, {"Content-Type": "application/json"})
print(conn.getresponse().read().decode())
PY
}
es_state() { es_fake GET /_fake/inbox | python3 -c 'import json, sys; print({e["id"]: e["state"] for e in json.load(sys.stdin)["entries"]}.get(sys.argv[1]))' "$1"; }
printf 'stamp-smoke-key\n' | ( cd "$ES" && XDG_CONFIG_HOME="$ESF/xdg" python3 "$ENG" link "$ESS/projects/proj-1" --paste-key ) > "$ESF/link.txt" 2>&1
es_fake POST /_fake/write '{"path": "works/engine.json", "content": "{\n  \"version\": \"0.99.0\"\n}\n"}' >/dev/null
es_id=$(es_fake POST /_fake/inbox '{"kind": "add", "minted_id": "A3-x2", "items": ["A3-x2"], "fields": {"title": "from the web"}}' | python3 -c 'import json, sys; print(json.load(sys.stdin)["id"])')
es_m=$(grep -c '' "$ESF/fake/requests.jsonl")
( cd "$ES" && XDG_CONFIG_HOME="$ESF/xdg" python3 "$ENG" next ) > "$ESF/n1.txt" 2>&1; es_n1rc=$?
es_s1=$(es_state "$es_id"); es_c1=$(tail -n +"$((es_m + 1))" "$ESF/fake/requests.jsonl" | grep -c '/commit"')
( cd "$ES" && XDG_CONFIG_HOME="$ESF/xdg" python3 "$ES99" next ) > "$ESF/n2.txt" 2>&1; es_n2rc=$?
es_s2=$(es_state "$es_id")
kill "$ES_PID" 2>/dev/null; wait "$ES_PID" 2>/dev/null
[ "$es_n1rc" = 0 ] && [ "$es_s1" = pending ] && [ "$es_c1" = 0 ] && [ "$(es_stamp "$ES")" = 0.99.0 ] && grep -q "^warning: sikstack $ES_RUN is older than sikstack 0.99.0" "$ESF/n1.txt" \
  && [ "$es_n2rc" = 0 ] && [ "$es_s2" = applied ] && [ -f "$ES/works/agenda/A3-x2/agenda.json" ] \
  && ok "linked, the pull brings a stamp of 0.99.0: next exits 0 with the warning, sends no commit and leaves the web's pending add pending; a 0.99.0 engine's next then applies it" \
  || bad "a stale linked next answered the inbox -- rc=$es_n1rc state=$es_s1 commits=$es_c1 stamp=$(es_stamp "$ES") ($(tail -2 "$ESF/n1.txt" | tr '\n' ' ')); current rc=$es_n2rc state=$es_s2 ($(tail -2 "$ESF/n2.txt" | tr '\n' ' '))"
# (g) every stale guard in cloud mode, each run against the fake with work for its effect to do, so that removing the
# guard, or reducing it to a verdict whose answer is ignored, turns a line here red. One project in sikstack: checkout A
# links, B joins it, then another checkout raises sikstack's stamp to 0.99.0. A (stamp pulled by its next) checks the
# commit step with a hand edit on disk, after a refused write and after a read, the inbox and an online unlink; B (stamp
# only in sikstack, never pulled) checks sync --keep local and cloud, then an online unlink whose own pull brings it;
# C, a fresh install, links to join it; D, unlinked with a local stamp of 0.99.0, runs link (and its old name sign-in).
newtmp ESG; printf 'stamp-guard-key\n' > "$ESG/key"; chmod 600 "$ESG/key"
python3 "$PLUGIN/tests/fake_sikstack.py" --dir "$ESG/fake" --port-file "$ESG/port" --key-file "$ESG/key" \
  --project proj-1 --org org-1 --lifetime 600 > "$ESG/fake.txt" 2>&1 &
EG_PID=$!
for _ in $(seq 1 100); do [ -s "$ESG/port" ] && break; sleep 0.1; done
ESS="http://127.0.0.1:$(cat "$ESG/port" 2>/dev/null)"   # es_fake and es_state speak to this fake from here on
eg_mark() { if [ -f "$ESG/fake/requests.jsonl" ]; then wc -l < "$ESG/fake/requests.jsonl" | tr -d ' '; else echo 0; fi; }
# eg_since <mark>: the requests after <mark>, one "METHOD route" each; eg_sent <mark>: how many of them change sikstack
# (anything but a read: head, manifest, fetch, the inbox's list).
eg_since() { tail -n +"$(( $1 + 1 ))" "$ESG/fake/requests.jsonl" 2>/dev/null | python3 -c 'import json, sys
for l in sys.stdin:
    if l.strip():
        e = json.loads(l); print(e.get("method"), e.get("route") or str(e.get("path") or "").rsplit("/", 1)[-1])'; }
eg_sent() { eg_since "$1" | grep -cvE '^(GET head|GET manifest|POST fetch|GET inbox)$'; }
eg_eng() { local _c=$1 _x=$2; shift 2; ( cd "$ESG/$_c/.sikstack" && XDG_CONFIG_HOME="$ESG/x$_x" python3 "$ENG" "$@" ); }
eg_linked() { [ -f "$ESG/$1/.sikstack/.hi2vi/base.json" ] && grep -q '^\[cloud\]' "$ESG/$1/.sikstack/config.toml"; }
mkhost "$ESG/a" >/dev/null 2>&1; mkhost "$ESG/b" >/dev/null 2>&1; mkhost "$ESG/c" >/dev/null 2>&1; mkhost "$ESG/d" >/dev/null 2>&1
printf 'stamp-guard-key\n' | eg_eng a a link "$ESS/projects/proj-1" --paste-key > "$ESG/link-a.txt" 2>&1; eg_la=$?
printf 'stamp-guard-key\n' | eg_eng b b link "$ESS/projects/proj-1" --paste-key > "$ESG/link-b.txt" 2>&1; eg_lb=$?
( cd "$ESG/d" && HOME="$ESG/home" CLAUDE_CONFIG_DIR="$ESG/cfg" SIKSTACK_SERVER="$ESS" XDG_CONFIG_HOME="$ESG/xd" python3 "$ENG" setup --email s@example.com --data-dir "$ESG/data" ) > "$ESG/setup.txt" 2>&1; eg_su=$?
es_set "$ESG/d/.sikstack" 0.99.0
es_fake POST /_fake/write '{"path": "docs/current/product.md", "content": "# Product\n\nfrom another checkout\n"}' >/dev/null
es_fake POST /_fake/write '{"path": "works/engine.json", "content": "{\n  \"version\": \"0.99.0\"\n}\n"}' >/dev/null
eg_id=$(es_fake POST /_fake/inbox '{"kind": "add", "minted_id": "A5-g7", "items": ["A5-g7"], "fields": {"title": "from the web"}}' | python3 -c 'import json, sys; print(json.load(sys.stdin)["id"])')
[ "$eg_la" = 0 ] && [ "$eg_lb" = 0 ] && [ "$eg_su" = 0 ] && eg_linked a && eg_linked b \
  || bad "Test 40 (g)'s setup failed -- link a rc=$eg_la ($(tail -1 "$ESG/link-a.txt")) b rc=$eg_lb ($(tail -1 "$ESG/link-b.txt")) setup rc=$eg_su ($(tail -1 "$ESG/setup.txt"))"
# A: the commit step, with a hand edit on disk the stale command must not send (a refused write, then a read).
printf '\na hand edit a stale command must not send\n' >> "$ESG/a/.sikstack/docs/current/operations.md"
eg_m=$(eg_mark); eg_eng a a phase new --phase P1 --name One --objective o > "$ESG/a1.txt" 2>&1; eg_a1rc=$?; eg_a1=$(eg_sent "$eg_m")
eg_m=$(eg_mark); eg_eng a a next > "$ESG/a2.txt" 2>&1; eg_a2rc=$?; eg_a2=$(eg_sent "$eg_m")
eg_aj=no; [ -e "$ESG/a/.sikstack/.hi2vi/journal.json" ] && eg_aj=yes
[ "$eg_a1rc" = 1 ] && [ "$eg_a1" = 0 ] && [ "$eg_a2rc" = 0 ] && [ "$eg_a2" = 0 ] && [ "$eg_aj" = no ] \
  && [ "$(es_stamp "$ESG/a/.sikstack")" = 0.99.0 ] && grep -q 'a hand edit a stale command must not send' "$ESG/a/.sikstack/docs/current/operations.md" \
  && ok "a hand edit on disk: the commit step after a stale refused write (rc 1) and after a stale next (rc 0, the stamp pulled) sends nothing and leaves no journal" \
  || bad "a stale commit step sent the hand edit -- write rc=$eg_a1rc sent=$eg_a1 [$(eg_since 0 | tail -3 | tr '\n' ',')]; next rc=$eg_a2rc sent=$eg_a2 journal=$eg_aj stamp=$(es_stamp "$ESG/a/.sikstack") ($(tail -1 "$ESG/a2.txt"))"
[ "$(es_state "$eg_id")" = pending ] && [ ! -e "$ESG/a/.sikstack/works/agenda/A5-g7" ] \
  && ok "the stale next leaves the web's pending add pending (never answered refused) and applies nothing" \
  || bad "a stale next answered the inbox -- state=$(es_state "$eg_id")"
eg_ev0=$(cat "$ESG/a/.sikstack/works/events.jsonl" 2>/dev/null | sha_stdin)
eg_m=$(eg_mark); eg_eng a a unlink > "$ESG/a3.txt" 2>&1; eg_a3rc=$?; eg_a3=$(eg_sent "$eg_m")
eg_ev1=$(cat "$ESG/a/.sikstack/works/events.jsonl" 2>/dev/null | sha_stdin)
[ "$eg_a3rc" = 1 ] && grep -q "older than sikstack 0.99.0" "$ESG/a3.txt" && [ "$eg_a3" = 0 ] && eg_linked a && [ "$eg_ev0" = "$eg_ev1" ] \
  && ok "an online unlink against the pulled stamp refuses: nothing sent, no cold restore (the event log as it was), .hi2vi/ and the [cloud] table kept" \
  || bad "a stale online unlink landed -- rc=$eg_a3rc sent=$eg_a3 linked=$(eg_linked a && echo yes || echo no) events_same=$([ "$eg_ev0" = "$eg_ev1" ] && echo yes || echo no) ($(tail -1 "$ESG/a3.txt"))"
# B: sikstack holds 0.99.0 and a changed product.md; B's disk has neither (its own edit of product.md is the mismatch).
cp "$ESG/b/.sikstack/docs/current/product.md" "$ESG/b-product.md"
printf '\nthis disk'"'"'s edit\n' >> "$ESG/b/.sikstack/docs/current/product.md"; eg_mine=$(sha "$ESG/b/.sikstack/docs/current/product.md")
eg_kbad=""
for eg_side in local cloud; do
  eg_m=$(eg_mark); eg_k=$(eg_eng b b sync --keep "$eg_side" docs/current/product.md 2>&1); eg_krc=$?; eg_ks=$(eg_sent "$eg_m")
  [ "$eg_krc" = 1 ] && [ "$(printf '%s\n' "$eg_k" | grep -c .)" = 1 ] && printf '%s\n' "$eg_k" | grep -q "older than sikstack 0.99.0" \
    && [ "$eg_ks" = 0 ] && [ "$(sha "$ESG/b/.sikstack/docs/current/product.md")" = "$eg_mine" ] && [ "$(es_stamp "$ESG/b/.sikstack")" = "$ES_RUN" ] \
    || eg_kbad="$eg_kbad [$eg_side: rc=$eg_krc sent=$eg_ks stamp=$(es_stamp "$ESG/b/.sikstack") $(printf '%s' "$eg_k" | tail -1 | head -c 200)]"
done
[ -z "$eg_kbad" ] \
  && ok "sync --keep local and --keep cloud against a stamp only sikstack holds: one refusal line each, nothing sent, the disk's copy and stamp kept" \
  || bad "a stale sync --keep went ahead --$eg_kbad"
cp "$ESG/b-product.md" "$ESG/b/.sikstack/docs/current/product.md"
eg_m=$(eg_mark); eg_eng b b unlink > "$ESG/b3.txt" 2>&1; eg_b3rc=$?; eg_b3=$(eg_sent "$eg_m")
[ "$eg_b3rc" = 1 ] && grep -q "older than sikstack 0.99.0" "$ESG/b3.txt" && [ "$eg_b3" = 0 ] && eg_linked b \
  && ok "an online unlink whose own pull brings the stamp refuses after the pull: nothing sent, .hi2vi/ and the [cloud] table kept" \
  || bad "a stale online unlink went past its pull -- rc=$eg_b3rc sent=$eg_b3 linked=$(eg_linked b && echo yes || echo no) ($(tail -1 "$ESG/b3.txt"))"
# C: a fresh install joins the project whose stamp sikstack holds at 0.99.0.
eg_m=$(eg_mark); printf 'stamp-guard-key\n' | eg_eng c c link "$ESS/projects/proj-1" --paste-key > "$ESG/c1.txt" 2>&1; eg_c1rc=$?; eg_c1=$(eg_sent "$eg_m")
[ "$eg_c1rc" = 1 ] && grep -q "older than sikstack 0.99.0" "$ESG/c1.txt" && [ "$eg_c1" = 0 ] && [ ! -e "$ESG/c/.sikstack/.hi2vi" ] \
  && [ ! -e "$ESG/xc/sikstack/workspace-keys.json" ] && ! grep -q '^\[cloud\]' "$ESG/c/.sikstack/config.toml" \
  && ok "link joining a workspace sikstack holds at 0.99.0 refuses after its reads: nothing sent, no key kept, no .hi2vi/, no [cloud] table" \
  || bad "a stale link joined -- rc=$eg_c1rc sent=$eg_c1 hi2vi=$([ -e "$ESG/c/.sikstack/.hi2vi" ] && echo made || echo none) key=$([ -e "$ESG/xc/sikstack/workspace-keys.json" ] && echo kept || echo none) ($(tail -1 "$ESG/c1.txt"))"
# D: link through the page and sign-in (its old name), unlinked, against a local stamp of 0.99.0: refused
# before any request.
eg_m=$(eg_mark); ( cd "$ESG/d" && SIKSTACK_SERVER="$ESS" XDG_CONFIG_HOME="$ESG/xd" python3 "$ENG" link --data-dir "$ESG/data" --no-browser --wait 1 ) > "$ESG/d1.txt" 2>&1; eg_d1rc=$?
( cd "$ESG/d" && SIKSTACK_SERVER="$ESS" XDG_CONFIG_HOME="$ESG/xd" python3 "$ENG" sign-in --data-dir "$ESG/data" --no-browser --wait 1 ) >> "$ESG/d1.txt" 2>&1; eg_d1rc=$eg_d1rc$?
eg_d1=$(eg_since "$eg_m" | grep -c .)
[ "$eg_d1rc" = 11 ] && [ "$(grep -c "older than sikstack 0.99.0" "$ESG/d1.txt")" = 2 ] && [ "$eg_d1" = 0 ] && ! grep -q '^\[cloud\]' "$ESG/d/.sikstack/config.toml" \
  && ok "link and sign-in against a local stamp of 0.99.0 refuse before any request: no code started, no install claimed" \
  || bad "a stale link reached the server -- rc=$eg_d1rc requests=[$(eg_since "$eg_m" | tr '\n' ',')] ($(tail -1 "$ESG/d1.txt"))"
# design-link has no row here since 0.14.0: it is a stub that reads, writes and sends nothing (Test 39 (b)).
kill "$EG_PID" 2>/dev/null; wait "$EG_PID" 2>/dev/null

# ---------------------------------------------------------------------------
echo "== Test 41: the Migration notes after an update -- against a stamp of 0.8.0 the session-start hook prints, after the card, one block of the notes of each release after 0.8.0 (newest first, within HOOK_CAP); an equal stamp leaves the card byte-identical; a later stamp gets the update line; on compact the block shows once, before the resume card, and fit() keeps card and notes whole; the first command that raises the stamp prints the same block on stderr once (a --json stdout stays valid), the next none; with no stamp a backlog line of the running release owes nothing (card alone, a silent first write), and the default-checkout refresh keeps an unstamped checkout's older line (0.9.0), whose notes its hook and first write then show =="
mn_hook() { printf '{"source":"%s","cwd":"%s"}' "$2" "$1" | env -u CLAUDE_PROJECT_DIR -u CLAUDE_PLUGIN_DATA python3 "$PLUGIN/hooks/session_start.py"; }
mn_set() { printf '{\n  "version": "%s"\n}\n' "$2" > "$1/.sikstack/works/engine.json" && git -C "$1/.sikstack" add -A && git -C "$1/.sikstack" commit -qm "stamp $2"; }
mn_card=$(python3 -c 'import sys; print(open(sys.argv[1]).read().rstrip("\n") + "\n\nThis repo has a sikstack workspace: start or continue with `/sikstack:sik-mode` (it reads `sikstack next`).")' "$PLUGIN/contract.md")
newtmp MNH; mkhost "$MNH" >/dev/null 2>&1
mn_eq=$(mn_hook "$MNH" startup; echo x); mn_eq=${mn_eq%x}
[ "$mn_eq" = "$mn_card"$'\n' ] && ok "a stamp equal to the running version ($ES_RUN): the hook's output is the card alone, byte for byte" \
  || bad "an equal stamp changed the hook's output: $(printf '%s' "$mn_eq" | tail -3)"
mn_set "$MNH" 0.8.0 >/dev/null 2>&1
mn_out=$(mn_hook "$MNH" startup; echo x); mn_out=${mn_out%x}
mn_check() { python3 - "$1" "$2" "$ES_RUN" "$3" "$PLUGIN" <<'PY'
import ast, re, sys
from pathlib import Path
text, card, running, want_resume = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "resume"
# The block starts at the newest release that carries a Migration notes line: a release with no manual step has none.
# Read through the engine's one changelog reader (changelog_text: CHANGELOG.md, then its archive changelog/NN.md).
src, reader = Path(sys.argv[5], "scripts", "wf_stamp.py").read_text(encoding="utf-8"), {}
exec(compile(ast.Module(body=[n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "changelog_text"],
                        type_ignores=[]), "wf_stamp.py", "exec"), reader)
newest = release = None
for line in reader["changelog_text"](Path(sys.argv[5])).splitlines():
    heading = re.match(r"## (\d+\.\d+\.\d+) ", line)
    if heading:
        release = heading.group(1)
    elif release and "**Migration notes" in line:
        newest = release
        break
head = f"sikstack updated from 0.8.0 to {running} in this workspace: the Migration notes below may need manual steps. Tell the operator, and run a step only on their word.\n"
assert text.startswith(card + "\n\n" + head), text[len(card):len(card) + 300]
block = text[len(card) + 2:].split("\ncompaction=done", 1)[0] if want_resume else text[len(card) + 2:]
items = [line for line in block.splitlines()[1:] if line.startswith("- ")]
# The oldest owed note (0.9.0's) is in the block, or the block was cut at whole lines to its cap with the pointer.
assert newest and items and items[0].startswith(f"- {newest}: ") and (any(i.startswith("- 0.9.0: ") for i in items)
                                                                       or "(cut to fit: the rest is under" in block), (newest, items)
assert not any(i.startswith(("- 0.8.0: ", "- 0.7.0: ")) for i in items), items
assert text.count("sikstack updated from") == 1 and len(text) <= 10000, len(text)
if want_resume:
    assert "\ncompaction=done source=compact\n" in text and text.index("compaction=done") > text.index(head)
PY
}
mn_check "$mn_out" "$mn_card" startup && ok "a stamp of 0.8.0: after the card, one block naming both versions lists the notes of the releases after 0.8.0 up to $ES_RUN, newest first, within HOOK_CAP" \
  || bad "the startup notes block is wrong: $(printf '%s' "$mn_out" | tail -5)"
mn_cmp=$(mn_hook "$MNH" compact; echo x); mn_cmp=${mn_cmp%x}
mn_fit=$(python3 - "$PLUGIN" "$MNH/.sikstack" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1] + "/hooks")
import session_start as ss
state = Path(sys.argv[2]); head = ss.card(state) + "\n" + ss.notes(state)
out = ss.fit(head, "".join(f"line {i} " + "x" * 90 + "\n" for i in range(200)))
print(len(out) <= ss.HOOK_CAP and out.startswith(head) and "sikstack updated from 0.8.0" in head and out.rstrip("\n").endswith(ss.CUT_LINE))
PY
)
mn_check "$mn_cmp" "$mn_card" resume && [ "$mn_fit" = True ] \
  && ok "on compact the block shows once, after the card and before the resume card, within HOOK_CAP; an oversized resume card is cut by fit() with the card and the notes whole" \
  || bad "the compact notes are wrong (fit: $mn_fit): $(printf '%s' "$mn_cmp" | grep -n 'updated from\|compaction=done')"
mn_set "$MNH" 99.0.0 >/dev/null 2>&1
mn_new=$(mn_hook "$MNH" startup; echo x); mn_new=${mn_new%x}
[ "$mn_new" = "$mn_card"$'\n'$'\n'"this workspace was last written by sikstack 99.0.0, newer than this install's $ES_RUN: update the plugin, then restart the app this sikstack runs in (Claude Code: \`claude plugin update sikstack@sikstack\`; Antigravity: \`agy plugin install\` its newer sikstack bundle)"$'\n' ] \
  && ok "a stamp of a later release: one line after the card, update the plugin, then restart, naming Claude Code's and Antigravity's update" || bad "the newer-stamp line is wrong: $(printf '%s' "$mn_new" | tail -2)"
# the first command that raises the stamp: the same block on stderr, once; the next prints none.
mn_set "$MNH" 0.8.0 >/dev/null 2>&1
mn_w1=$( cd "$MNH" && python3 "$ENG" phase new --phase P1 --name probe --objective o 2>"$MNH/err1.txt" ); mn_rc1=$?
mn_w2=$( cd "$MNH" && python3 "$ENG" slice status P1.DECOMP in_progress 2>"$MNH/err2.txt" ); mn_rc2=$?
mn_blk=$(printf '%s' "$mn_out" | python3 -c 'import sys; t = sys.stdin.read(); print(t[t.index("sikstack updated from"):], end="")')
case "$mn_blk" in "sikstack updated from 0.8.0 to $ES_RUN in this workspace"*) ;; *) mn_blk="(no block: $mn_blk)" ;; esac
[ "$mn_rc1" = 0 ] && [ "$mn_rc2" = 0 ] && printf '%s\n' "$mn_w1" | grep -q '^created phase P1' && [ "$(cat "$MNH/err1.txt")" = "$mn_blk" ] \
  && [ ! -s "$MNH/err2.txt" ] && [ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$MNH/.sikstack/works/engine.json")" = "$ES_RUN" ] \
  && ok "the first command that raises the stamp prints the hook's block on stderr once, after its own output; the stamp is $ES_RUN and the next command prints none" \
  || bad "the first write's notes are wrong (rc $mn_rc1/$mn_rc2) -- [$(cat "$MNH/err1.txt")] [$(cat "$MNH/err2.txt")]"
{ git -C "$MNH/.sikstack" add -A && git -C "$MNH/.sikstack" commit -qm work && mn_set "$MNH" 0.8.0; } >/dev/null 2>&1
( cd "$MNH" && python3 - "$PLUGIN/scripts" >"$MNH/j_out.txt" 2>"$MNH/j_err.txt" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import workflow, wf_store, wf_stamp
wf_stamp.engine_verdict()
wf_stamp.engine_mutation(wf_store.ROOT / "works" / "x")  # a write inside the boundary (a linked checkout's pull) raises it
tokens = ["agenda", "--json"]
args = workflow.build_parser().parse_args(tokens)
sys.exit(workflow.with_offer(lambda: workflow.run(args, tokens), tokens))
PY
)
python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$MNH/j_out.txt" 2>/dev/null && [ "$(cat "$MNH/j_err.txt")" = "$mn_blk" ] \
  && ok "agenda --json in the process that raised: stdout is valid JSON, the block went to stderr" || bad "agenda --json after a raise: [$(head -c 300 "$MNH/j_out.txt")] [$(cat "$MNH/j_err.txt")]"
# no stamp, the backlog line already the running release: nothing is owed (no block in the hook or on the first write).
newtmp MNA; mkhost "$MNA" >/dev/null 2>&1; git -C "$MNA/.sikstack" rm -q works/engine.json && git -C "$MNA/.sikstack" commit -qm "no stamp"
mn_a=$(mn_hook "$MNA" startup; echo x); mn_a=${mn_a%x}
( cd "$MNA" && python3 "$ENG" phase new --phase P1 --name probe --objective o >/dev/null 2>"$MNA/err.txt" ); mn_arc=$?
[ "$(grep -c "^- sikstack version: \`$ES_RUN\`$" "$MNA/.sikstack/works/backlog.md")" = 1 ] && [ "$mn_a" = "$mn_card"$'\n' ] && [ "$mn_arc" = 0 ] && [ ! -s "$MNA/err.txt" ] \
  && [ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$MNA/.sikstack/works/engine.json")" = "$ES_RUN" ] \
  && ok "no stamp and a backlog line of $ES_RUN: the hook prints the card alone, byte for byte; the first write prints nothing and stamps $ES_RUN" \
  || bad "an equal pre-stamp line raised an alarm -- hook [$(printf '%s' "${mn_a#"$mn_card"}" | head -c 200)] write rc=$mn_arc [$(cat "$MNA/err.txt")]"
# a worktree write refreshes an unstamped default checkout whose line is 0.9.0: the refresh keeps 0.9.0 and writes no
# stamp, so the default checkout's hook shows the notes from 0.9.0 and its first write prints them once.
newtmp MNW; mkhost "$MNW" >/dev/null 2>&1; MNS="$MNW/.sikstack"; printf '/.claude/\n' >> "$MNW/.git/info/exclude"
( cd "$MNS" && python3 "$ENG" phase new --phase P1 --name Side --objective o && git add -A && git commit -qm p1 ) >/dev/null 2>&1
MNWT=$( cd "$MNW" && python3 "$ENG" worktree start P1 --host-branch feat/side 2>&1 | sed -n 's/^host_worktree=//p' )
git -C "$MNS" rm -q works/engine.json && sed -i.bak "s/^- sikstack version: .*/- sikstack version: \`0.9.0\`/" "$MNS/works/backlog.md" \
  && rm -f "$MNS/works/backlog.md.bak" && git -C "$MNS" add -A && git -C "$MNS" commit -qm "as 0.9.0 left it"
( cd "$MNWT" && python3 "$ENG" slice status P1.DECOMP in_progress >/dev/null 2>&1 ); mn_wrc=$?
mn_wl=$(grep -c "^- sikstack version: \`0.9.0\`$" "$MNS/works/backlog.md"); mn_wr=$(grep -c '`P1.DECOMP` | `in_progress`' "$MNS/works/backlog.md")
mn_ws=no; [ -e "$MNS/works/engine.json" ] && mn_ws=yes
mn_9=$( cd "$MNS" && python3 - "$PLUGIN/scripts" "$ES_RUN" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import wf_stamp
sys.stdout.write(wf_stamp.migration_notes("0.9.0", sys.argv[2]))
PY
)
mn_wh=$(mn_hook "$MNW" startup; echo x); mn_wh=${mn_wh%x}
( cd "$MNW" && python3 "$ENG" agenda-add --title one --author person:smoke >/dev/null 2>"$MNW/err1.txt" ); mn_w1=$?
( cd "$MNW" && python3 "$ENG" agenda-add --title two --author person:smoke >/dev/null 2>"$MNW/err2.txt" )
[ -n "$MNWT" ] && [ "$mn_wrc" = 0 ] && [ "$mn_wr" = 1 ] && [ "$mn_wl" = 1 ] && [ "$mn_ws" = no ] \
  && case "$mn_9" in "sikstack updated from 0.9.0 to $ES_RUN"*) true ;; *) false ;; esac \
  && [ "$mn_wh" = "$mn_card"$'\n\n'"$mn_9"$'\n' ] && [ "$mn_w1" = 0 ] && [ "$(cat "$MNW/err1.txt")" = "$mn_9" ] && [ ! -s "$MNW/err2.txt" ] \
  && [ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$MNS/works/engine.json")" = "$ES_RUN" ] \
  && ok "a worktree write refreshes the unstamped default checkout (line 0.9.0): its line stays 0.9.0, unstamped; its hook shows the notes from 0.9.0; its first write prints them once and stamps $ES_RUN" \
  || bad "the refresh erased the notes' start -- wt=$MNWT rc=$mn_wrc refreshed=$mn_wr line09=$mn_wl stamped=$mn_ws hook [$(printf '%s' "${mn_wh#"$mn_card"}" | head -c 200)] write rc=$mn_w1 [$(head -c 200 "$MNW/err1.txt")] [$(cat "$MNW/err2.txt")]"
# The changelog is CHANGELOG.md and its archive changelog/NN.md: the pointer lines name both, and a copy with no
# changelog/, or with a gap in its numbering, reads as unreadable (each copy's engine is imported in $MNH: it needs a
# workspace).
newtmp MNP; mn_p=$(python3 - "$PLUGIN" "$MNP" "$ES_RUN" "$MNH" <<'PY'
import shutil, subprocess, sys
from pathlib import Path
plugin, tmp, running, host = sys.argv[1:]
probe = ("import sys; sys.path.insert(0, sys.argv[1] + '/scripts'); import wf_stamp as m; r = sys.argv[2]; "
         "print(m.changelog_versions() is None, m.release_cmp('0.20.0', r) > 0); "
         "print(m.migration_notes('v20', r).splitlines()[-1]); print(m.migration_notes(None, r), end='')")
for name, drop in (("whole", None), ("no-archive", "changelog"), ("gap", "changelog/05.md")):
    root = Path(tmp).resolve() / name
    shutil.copytree(plugin, root, ignore=shutil.ignore_patterns("__pycache__"))
    if drop:
        (shutil.rmtree if drop == "changelog" else Path.unlink)(root / drop)
    lines = subprocess.run([sys.executable, "-B", "-c", probe, root, running], cwd=host, capture_output=True, text=True).stdout.splitlines()
    print(name, *lines[:1], all(f"{root}/CHANGELOG.md and {root}/changelog/" in line for line in lines[1:3]) and len(lines) == 3)
PY
)
[ "$mn_p" = $'whole False False True\nno-archive True False True\ngap True False True' ] \
  && ok "the pointer lines name CHANGELOG.md and changelog/; a copy without changelog/ or with a gap in it reads as unreadable (semver order), never as a shorter release order" \
  || bad "a partial changelog read as whole, or a pointer misses the archive: [$mn_p]"
[ -n "$MNWT" ] && git -C "$MNW" worktree remove --force "$MNWT" >/dev/null 2>&1
