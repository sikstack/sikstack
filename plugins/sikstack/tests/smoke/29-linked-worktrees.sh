# tests/smoke/29-linked-worktrees.sh: worktree phases in a linked checkout. Test 43.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 43: worktree phases in a linked multi-repo checkout (0.14.0), two checkouts against one local fake sikstack -- link writes the checkout id; worktree start cuts the set with no workflow commit and leases the phase to <parent id>.<P> in sikstack, whose nested worktree joins as its own linked checkout in one step even when the workflow repo's HEAD tracks an old works/engine.json (0.14.0), its stamp after the join the one sikstack holds and no Migration notes printed; the default checkout lists it elsewhere and the phase checkout's next is scoped to it; design-publish goes through each checkout's own link to the same project; each checkout's slice start lands as its own batch under its own id, the phase checkout's with no works/state.json record; from the default checkout a slice start and a section write on the leased phase are refused in one line naming the holder, nothing written; a state change in the phase checkout re-renders the default checkout's backlog on its disk, with no request under its id (0.17.2); conventions confirmed after the link reach the phase checkout and a fresh second checkout through works/project.json; unlink refuses while a lease is held; teardown refuses a phase checkout holding a journal or a change sikstack lacks (naming sync), then removes the set, deletes the branch and clears the lease in one batch, and releases a stale lease whose folder is gone; gate and merge-finish answer one line; a second taker of a phase meets the 409 and cuts nothing; phase reopen cuts a leased pair; an engine meeting a newer works/engine.json writes nothing =="
pw_t0=$(date +%s)
newtmp PWW; PWW=$(cd "$PWW" && pwd -P); PWX="$PWW/xdg"; PWH="$PWW/host"; PWF="$PWW/fresh"
# pw <host or folder> <args>: one engine command there, with the scratch XDG (the key file); stdin passes through.
pw() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$PWX" python3 "$ENG" "$@" ) 2>&1; }
pw_get() { python3 - "$PWS" "$1" <<'PY'
import base64, http.client, json, sys
from urllib.parse import urlparse, quote
u = urlparse(sys.argv[1])
conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
conn.request("GET", sys.argv[2])
resp = conn.getresponse()
data = json.loads(resp.read() or b"{}")
if sys.argv[2].startswith("/_fake/file"):
    print(base64.b64decode(data.get("content") or "").decode() if resp.status == 200 else "")
else:
    print(json.dumps(data))
PY
}
pw_lease() { pw_get "/_fake/file?path=works/phases/active/$1/phase.json" | python3 -c 'import json, sys
t = sys.stdin.read()
d = json.loads(t) if t.strip() else {}
e = d.get("execution") or {}
print((e.get("lease") or {}).get("checkout") if e else "none")'; }
# pw_commits <mark>: one line per commit request since <mark>: status, checkout, the derived records, the command.
pw_commits() { python3 - "$PWW/fake/requests.jsonl" "$1" <<'PY'
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1]).read().splitlines()[int(sys.argv[2]):]]
for r in rows:
    if r["path"].endswith("/commit"):
        b = r["batch"]
        print(r["status"], r["checkout"], ",".join(b.get("derived") or []) or "-", b.get("command"), "|", " ".join(f"{o['op']}:{o.get('to') or o.get('path')}" for o in b["ops"]))
PY
}
# The truth set's sha list (works/ and docs/), to prove a refusal wrote nothing.
pw_tree() { ( cd "$1" && find works docs -type f 2>/dev/null | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f" | cut -c1-16)"; done ); }
# (setup) a multi-repo host (repo alpha) with three planned phases, committed, then linked by --paste-key.
{ mkdir -p "$PWH/alpha" && git -C "$PWH/alpha" init -q && git -C "$PWH/alpha" commit -q --allow-empty -m start \
  && mkhost "$PWH" && pw "$PWH" repo add alpha && pw "$PWH" init \
  && pw "$PWH" phase new --phase P1 --name Toy --objective toy && pw "$PWH" phase new --phase P2 --name Other --objective other \
  && pw "$PWH" phase new --phase P3 --name Race --objective race \
  && git -C "$PWH/.sikstack" add -A && git -C "$PWH/.sikstack" commit -qm install \
  && mkhost "$PWF" && git -C "$PWF/.sikstack" add -A && git -C "$PWF/.sikstack" commit -q --allow-empty -m install; } > "$PWW/setup.txt" 2>&1 \
  || bad "linked worktree probe: setup failed -- $(tail -3 "$PWW/setup.txt")"
PWK="wt-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$PWK" > "$PWW/key"; chmod 600 "$PWW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$PWW/fake" --port-file "$PWW/port" --key-file "$PWW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$PWW/fake.txt" 2>&1 &
PW_PID=$!
for _ in $(seq 1 100); do [ -s "$PWW/port" ] && break; sleep 0.1; done
PWS="http://127.0.0.1:$(cat "$PWW/port" 2>/dev/null)"; PWU="$PWS/projects/proj-1"
printf '%s\n' "$PWK" | pw "$PWH" link "$PWU" --paste-key > "$PWW/link.txt"; pw_rc=$?
pw_id=$(sed -n 's/^checkout = "\(.*\)"$/\1/p' "$PWH/.sikstack/config.toml")
pw_hex=$(python3 -c 'import hashlib, os, sys; print(hashlib.sha256(os.path.realpath(sys.argv[1]).encode()).hexdigest()[:4])' "$PWH/.sikstack")
[ "$pw_rc" = 0 ] && case "$pw_id" in *-"$pw_hex") true ;; *) false ;; esac \
  && ok "link writes checkout = \"<short host>-<4 hex of the workflow root's realpath>\" into [cloud] ($pw_id)" \
  || bad "link's checkout id wrong -- rc=$pw_rc id=[$pw_id] hex=$pw_hex $(tail -2 "$PWW/link.txt")"
# The conventions are confirmed after the link, so the workflow repo's tracked marker never holds them: only sikstack does.
pw "$PWH" repo convention --confirm --text "type(scope): summary" --trailers forbidden > "$PWW/conv.txt"
# (C1) worktree start in the linked checkout: the set cut, no workflow commit, the lease in sikstack. The workflow
# repo's HEAD tracks an old stamp (cloud mode never commits it, so a long-linked checkout's goes stale): the phase
# checkout is cut from it, and its join judges and keeps the stamp sikstack holds, never that one.
pw_old=$(printf '{\n  "version": "0.14.0"\n}\n' | git -C "$PWH/.sikstack" hash-object -w --stdin)
git -C "$PWH/.sikstack" update-index --cacheinfo "100644,$pw_old,works/engine.json" && git -C "$PWH/.sikstack" commit -qm "stale stamp"
pw_wh=$(git -C "$PWH/.sikstack" rev-parse HEAD); PWT="$PWH/.claude/worktrees/P1-toy"
pw "$PWH" worktree start P1 --host-branch feat/toy --repo alpha=feat/toy --repo-base alpha=main > "$PWW/start.txt"; pw_rc=$?
pw_cid=$(sed -n 's/^checkout = "\(.*\)"$/\1/p' "$PWT/.sikstack/config.toml" 2>/dev/null)
pw_l1=$(pw_lease P1)
pw_held=$(pw_get "/_fake/file?path=works/engine.json")
[ "$(git -C "$PWT/.sikstack" show HEAD:works/engine.json 2>/dev/null | grep -c '"0.14.0"')" = 1 ] && [ "$(cat "$PWT/.sikstack/works/engine.json" 2>/dev/null)" = "$pw_held" ] \
  && [ -n "$pw_held" ] && ! grep -q '0\.14\.0' "$PWT/.sikstack/works/engine.json" && ! grep -q 'updated from' "$PWW/start.txt" \
  && [ "$(grep -c "^phase checkout $pw_id\.P1 joined sikstack's workspace at r" "$PWW/start.txt")" = 1 ] \
  && ok "the phase checkout, cut from a HEAD tracking a 0.14.0 stamp, joins in one step and its stamp on disk is the one sikstack holds; the join's last line is its joined line, no Migration notes" \
  || bad "the join took the tracked stamp -- rc=$pw_rc disk=[$(cat "$PWT/.sikstack/works/engine.json" 2>/dev/null)] held=[$pw_held] $(tail -3 "$PWW/start.txt")"
[ "$pw_rc" = 0 ] && [ "$(git -C "$PWH/.sikstack" rev-parse HEAD)" = "$pw_wh" ] && [ -d "$PWT/alpha" ] && [ -f "$PWT/.sikstack/.hi2vi/base.json" ] \
  && [ "$(git -C "$PWT/.sikstack" rev-parse --abbrev-ref HEAD)" = phase/P1-toy ] && [ "$(git -C "$PWT/alpha" rev-parse --abbrev-ref HEAD)" = feat/toy ] \
  && [ "$pw_l1" = "$pw_id.P1" ] && [ "$pw_cid" = "$pw_id.P1" ] && [ "$pw_cid" != "$pw_id" ] && grep -q "^lease=$pw_id.P1 " "$PWW/start.txt" \
  && ok "worktree start in a linked multi-repo checkout cuts the host, nested and repo worktrees with no workflow commit, leaves execution.lease.checkout=$pw_id.P1 in sikstack, and the nested worktree joins as its own linked checkout (its own [cloud].checkout, its own .hi2vi/ base)" \
  || bad "worktree start in cloud mode wrong -- rc=$pw_rc lease=[$pw_l1] child=[$pw_cid] head moved=$([ "$(git -C "$PWH/.sikstack" rev-parse HEAD)" = "$pw_wh" ] && echo no || echo yes) $(tail -3 "$PWW/start.txt")"
# (C1b) the join copies from the default checkout what it holds at sikstack's bytes and downloads only the rest: at the
# start, nothing but the stamp it judges; joined again by hand with one file changed and one gone there, those two.
# pw_asked <mark>: the paths the phase checkout's fetches asked for since <mark>, sorted, on one line.
pw_asked() { python3 - "$PWW/fake/requests.jsonl" "$1" "$pw_id.P1" <<'PY'
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1]).read().splitlines()[int(sys.argv[2]):]]
print(" ".join(sorted({p for r in rows if r["path"].endswith("/fetch") and r.get("checkout") == sys.argv[3] for p in r["paths"]})))
PY
}
pw_a1=$(pw_asked 0); pw_n1=$(sed -n 's/.* (\([0-9]*\) file(s) copied from the default checkout, 0 downloaded; .*/\1/p' "$PWW/start.txt")
pw_same=$(diff <(pw_tree "$PWH/.sikstack" | grep '^works/phases/active/') <(pw_tree "$PWT/.sikstack" | grep '^works/phases/active/') > /dev/null && echo same)
[ "$pw_a1" = works/engine.json ] && [ "${pw_n1:-0}" -gt 3 ] && [ "$pw_same" = same ] \
  && ok "worktree start's join copies its $pw_n1 files from the default checkout and asks sikstack for the engine stamp alone; both checkouts hold the same phase files" \
  || bad "the join downloaded what the default checkout holds -- asked=[$pw_a1] copied=[$pw_n1] phases=[$pw_same] $(grep '^phase checkout ' "$PWW/start.txt")"
pw_f2=works/phases/active/P2/intent.md; pw_f3=works/phases/active/P3/phase.md; mkdir "$PWW/aside"
cp "$PWH/.sikstack/$pw_f2" "$PWW/aside/f2"; mv "$PWH/.sikstack/$pw_f3" "$PWW/aside/f3"; printf 'not sent\n' >> "$PWH/.sikstack/$pw_f2"
mv "$PWT/.sikstack/.hi2vi" "$PWW/aside/hi2vi"; pw_m=$(fake_mark "$PWW")
( cd "$PWT" && XDG_CONFIG_HOME="$PWX" SIKSTACK_ROOT="$PWT/.sikstack" python3 "$ENG" link --phase-join ) > "$PWW/rejoin.txt" 2>&1; pw_rc=$?
pw_a2=$(pw_asked "$pw_m")
[ "$pw_rc" = 0 ] && [ "$pw_a2" = "works/engine.json $pw_f2 $pw_f3" ] && grep -q ' copied from the default checkout, 2 downloaded; ' "$PWW/rejoin.txt" \
  && cmp -s "$PWT/.sikstack/$pw_f2" "$PWW/aside/f2" && cmp -s "$PWT/.sikstack/$pw_f3" "$PWW/aside/f3" \
  && ok "a join with one file changed and one missing in the default checkout downloads those two alone and holds sikstack's bytes of both, never the unsent edit" \
  || bad "the join took the default checkout's own bytes, or asked for the wrong files -- rc=$pw_rc asked=[$pw_a2] $(tail -1 "$PWW/rejoin.txt")"
cp "$PWW/aside/f2" "$PWH/.sikstack/$pw_f2"; mv "$PWW/aside/f3" "$PWH/.sikstack/$pw_f3"
# (C2) the default checkout lists P1 elsewhere and points at another phase; the phase checkout is scoped to P1.
pw "$PWH" next > "$PWW/next-d.txt"; pw "$PWT" next > "$PWW/next-p.txt"
grep -q '^parallel_phases_elsewhere=P1:phase/P1-toy ' "$PWW/next-d.txt" && grep -qx 'current_phase=P2' "$PWW/next-d.txt" \
  && grep -q '^stream=phase/P1-toy ' "$PWW/next-p.txt" && grep -qx 'current_phase=P1' "$PWW/next-p.txt" \
  && ok "the default checkout's next prints parallel_phases_elsewhere=P1 and points at P2; the phase checkout's prints stream=phase/P1-toy and points at P1" \
  || bad "the two checkouts' next lines wrong -- default: $(grep -E '^(parallel|current_phase)' "$PWW/next-d.txt" | tr '\n' ' ') phase: $(grep -E '^(stream|current_phase)' "$PWW/next-p.txt" | tr '\n' ' ')"
# (design, 0.14.0) one link publishes design builds from both checkouts: the default checkout's [cloud] and the leased
# phase checkout's own, naming the same project; each upload carries its own checkout id; no design-link, no note.
dp_build "$PWW/design" design/data/sample/recording.json
pw_dm=$(fake_mark "$PWW")
pw_d1=$(pw "$PWH" design-publish --folder "$PWW/design"); pw_drc=$?
pw_d2=$(pw "$PWT" design-publish --folder "$PWW/design"); pw_drc=$pw_drc$?
pw_d3=$(pw "$PWT" design-builds); pw_drc=$pw_drc$?
pw_dposts=$(tail -n +"$((pw_dm + 1))" "$PWW/fake/requests.jsonl" | grep '"route": "design"' | grep '"method": "POST"' | grep '"/api/design/proj-1/builds"' | grep '"auth": "ok"')
[ "$pw_drc" = 000 ] && [ "$(printf '%s\n' "$pw_d1" "$pw_d2" | grep -c '^published=')" = 2 ] && [ "$(printf '%s\n' "$pw_dposts" | grep -c .)" = 2 ] \
  && printf '%s\n' "$pw_dposts" | grep -q "\"checkout\": \"$pw_id\"" && printf '%s\n' "$pw_dposts" | grep -q "\"checkout\": \"$pw_id.P1\"" \
  && printf '%s\n' "$pw_d3" | grep -qx 'builds=2 project=proj-1' && ! printf '%s\n' "$pw_d1$pw_d2$pw_d3" | grep -q 'retired\|design-link' \
  && ! grep -q '^\[design\]' "$PWH/.sikstack/config.toml" "$PWT/.sikstack/config.toml" \
  && ok "design-publish goes through the link from the default checkout ($pw_id) and from the leased phase checkout ($pw_id.P1), both to the linked project proj-1, each upload under its own checkout id; design-builds in the phase checkout lists both; no note, no [design] table" \
  || bad "publishing through [cloud] from the two checkouts is wrong -- rc=$pw_drc [$pw_d1] [$pw_d2] [$pw_d3] posts=[$pw_dposts]"
# (C5) the conventions confirmed after the link: the phase checkout and a fresh second checkout read them from sikstack.
printf '%s\n' "$PWK" | pw "$PWF" link "$PWU" --paste-key > "$PWW/fresh.txt"; pw_frc=$?; pw "$PWF" next > "$PWW/next-f.txt"
pw_tracked=$(git -C "$PWT/.sikstack" show HEAD:.agentic-nested.json | python3 -c 'import json, sys; print(json.load(sys.stdin)["commit_convention"]["confirmed"])')
[ "$pw_frc" = 0 ] && [ "$pw_tracked" = False ] && grep -q '^host_commit_convention=confirmed ' "$PWW/next-p.txt" && grep -q '^repo_conventions=1 (all confirmed or inherited)' "$PWW/next-p.txt" \
  && grep -q '^host_commit_convention=confirmed ' "$PWW/next-f.txt" && [ -n "$(pw_get /_fake/file?path=works/project.json)" ] \
  && ok "conventions confirmed after the link (the tracked marker still unconfirmed) reach the phase checkout and a fresh second checkout through works/project.json: both print host_commit_convention=confirmed with no repo convention --confirm" \
  || bad "the project facts did not reach a second checkout -- fresh rc=$pw_frc tracked=$pw_tracked phase: $(grep -E '^(host_commit|repo_conv)' "$PWW/next-p.txt" | tr '\n' ' ') fresh: $(grep '^host_commit' "$PWW/next-f.txt") $(tail -2 "$PWW/fresh.txt")"
# (C3, C6) a slice start in each checkout: its own batch under its own id; the phase checkout's sends no works/state.json.
pw_m=$(fake_mark "$PWW")
{ pw "$PWT" slice new --phase P1 --slice P1.S1 --name one --kind implementation --risk low --order 1 --depends-on none && pw "$PWT" slice start P1.S1 \
  && pw "$PWH" slice start P2.DECOMP; } > "$PWW/starts.txt"; pw_rc=$?
pw_commits "$pw_m" > "$PWW/commits.txt"
pw_ps=$(grep -c "^200 $pw_id.P1 works/index.json slice start P1.S1 " "$PWW/commits.txt"); pw_ds=$(grep -c "^200 $pw_id works/index.json,works/state.json slice start P2.DECOMP " "$PWW/commits.txt")
[ "$pw_rc" = 0 ] && [ "$pw_ps" = 1 ] && [ "$pw_ds" = 1 ] && ! grep "^200 $pw_id.P1 " "$PWW/commits.txt" | grep -q 'state.json' \
  && ok "a slice start in each checkout lands as its own batch, the revisions naming two checkout ids ($pw_id, $pw_id.P1); the phase checkout's batches carry no works/state.json record while the default's do" \
  || bad "the two checkouts' batches wrong -- rc=$pw_rc $(cat "$PWW/commits.txt" | cut -c1-160)"
# (C4) from the default checkout, the leased phase is refused in one line naming the holder; nothing written anywhere.
pw_t1=$(pw_tree "$PWH/.sikstack"); pw_h1=$(fake_head "$PWS")
pw "$PWH" slice start P1.S1 > "$PWW/r1.txt"; pw_r1=$?
printf 'a decision\n' | pw "$PWH" section P1 Decisions --append > "$PWW/r2.txt"; pw_r2=$?
pw_t2=$(pw_tree "$PWH/.sikstack"); pw_h2=$(fake_head "$PWS")
[ "$pw_r1" = 1 ] && [ "$pw_r2" = 1 ] && [ "$(grep -c '' "$PWW/r1.txt")" = 1 ] && [ "$(grep -c '' "$PWW/r2.txt")" = 1 ] \
  && grep -q "^slice start refused: phase P1 is leased to checkout $pw_id.P1" "$PWW/r1.txt" && grep -q "^section refused: phase P1 is leased to checkout $pw_id.P1" "$PWW/r2.txt" \
  && [ "$pw_t1" = "$pw_t2" ] && [ "$pw_h1" = "$pw_h2" ] && pw "$PWH" section P1 Decisions >/dev/null \
  && ok "from the default checkout, slice start P1.S1 and a section write on the leased P1 are each refused in one line naming the holder; the disk and sikstack's head are unchanged (a section read still runs)" \
  || bad "the lease did not hold -- rc=$pw_r1/$pw_r2 head $pw_h1->$pw_h2 $(cat "$PWW/r1.txt" "$PWW/r2.txt" | head -3) $(diff <(echo "$pw_t1") <(echo "$pw_t2") | head -3)"
# (C4b, 0.17.2) a state change in the phase checkout re-renders the default checkout's backlog, read from the phase
# checkout's files, on that disk only: nothing runs in the default checkout and no request goes out under its id.
pw_m=$(fake_mark "$PWW")
pw "$PWT" slice new --phase P1 --slice P1.S2 --name two --kind implementation --risk low --order 2 --depends-on none > "$PWW/s2.txt"; pw_rc=$?
pw_dreq=$(tail -n +"$((pw_m + 1))" "$PWW/fake/requests.jsonl" | grep -c "\"checkout\": \"$pw_id\"")
[ "$pw_rc" = 0 ] && grep -F '`P1.S2`' "$PWH/.sikstack/works/backlog.md" | grep -qF '`todo`' && grep -qF '_Read live from its worktree `' "$PWH/.sikstack/works/backlog.md" \
  && [ "$pw_dreq" = 0 ] \
  && ok "a slice made in the leased phase's checkout shows in the default checkout's backlog with nothing run there, re-rendered on its disk with no request under $pw_id" \
  || bad "the linked default backlog did not follow the phase checkout -- rc=$pw_rc requests=$pw_dreq $(grep -F 'P1.' "$PWH/.sikstack/works/backlog.md" | head -5)"
# (0.28.0) linked: the leased phase's slice in_progress in its checkout reads waits=agent, source=worktree (its branch
# holds no workflow commit in cloud mode), in the default checkout's next and Streams row.
pw "$PWH" next > "$PWW/next-w.txt"
grep -q '^parallel_phases_elsewhere=P1:phase/P1-toy (waits=agent source=worktree) ' "$PWW/next-w.txt" \
  && grep -A8 '^## Streams' "$PWH/.sikstack/works/backlog.md" | grep -F '`P1`' | grep -F '| agent |' | grep -qF '| worktree |' \
  && ok "a linked default checkout's next and Streams row say the leased phase waits on an agent and was read from its worktree" \
  || bad "the linked parallel fields -- $(grep '^parallel_' "$PWW/next-w.txt") -- $(grep -A8 '^## Streams' "$PWH/.sikstack/works/backlog.md" | grep -F '`P1`')"
# Read from sikstack (the phase checkout's folder away from this disk): P1.S1, first started 6 h ago and resumed now in
# its checkout (the resume lands in sikstack), is not stale -- the stamp every status change writes says so.
python3 -c 'import json,sys
from datetime import datetime, timedelta, timezone
d = json.load(open(sys.argv[1])); d["started_at"] = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat(timespec="seconds")
open(sys.argv[1], "w").write(json.dumps(d, indent=2) + "\n")' "$PWT/.sikstack/works/phases/active/P1/slices/P1.S1/slice.json"
pw "$PWT" slice status P1.S1 in_progress > "$PWW/resume.txt"; pw_rc=$?
mv "$PWT/.sikstack/works/phases/active/P1" "$PWW/P1-away"; pw "$PWH" next > "$PWW/next-s.txt"; mv "$PWW/P1-away" "$PWT/.sikstack/works/phases/active/P1"
[ "$pw_rc" = 0 ] && grep -q '^parallel_phases_elsewhere=P1:phase/P1-toy (waits=agent source=sikstack) ' "$PWW/next-s.txt" \
  && ok "read from sikstack, a slice resumed now after a 6 h old start reads waits=agent with no stale" \
  || bad "the sikstack-read stale -- rc=$pw_rc $(cat "$PWW/resume.txt") / $(grep '^parallel_' "$PWW/next-s.txt")"
# (C9) unlink refuses while a lease is held.
pw "$PWH" unlink > "$PWW/unlink.txt"; pw_rc=$?
[ "$pw_rc" = 1 ] && grep -q "^unlink refused, the checkout is still linked: phase P1 is leased to checkout $pw_id.P1.*run worktree teardown P1" "$PWW/unlink.txt" && grep -q '^\[cloud\]' "$PWH/.sikstack/config.toml" \
  && ok "unlink refuses while a lease is held, naming worktree teardown, and the checkout stays linked" \
  || bad "unlink with a lease held -- rc=$pw_rc $(cat "$PWW/unlink.txt")"
# (C8) teardown refuses a phase checkout holding a change sikstack lacks, then a journal, each naming sync there.
printf 'loose line\n' >> "$PWT/.sikstack/works/phases/active/P1/phase.md"
pw "$PWH" worktree teardown P1 > "$PWW/td1.txt"; pw_t1rc=$?
pw "$PWT" sync > "$PWW/sync.txt"; pw_src=$?
printf '{"schema": 1, "state": "running", "command": "slice start P1.S1", "at": "now"}\n' > "$PWT/.sikstack/.hi2vi/journal.json"
pw "$PWH" worktree teardown P1 > "$PWW/td2.txt"; pw_t2rc=$?
unlink "$PWT/.sikstack/.hi2vi/journal.json"
[ "$pw_t1rc" = 1 ] && grep -q "holds 1 change(s) sikstack lacks (works/phases/active/P1/phase.md); run sync there first" "$PWW/td1.txt" && [ "$pw_src" = 0 ] \
  && [ "$pw_t2rc" = 1 ] && grep -q "holds a journal (running: .*run sync there first" "$PWW/td2.txt" && [ -d "$PWT/alpha" ] && [ "$(pw_lease P1)" = "$pw_id.P1" ] \
  && ok "teardown refuses while the phase checkout holds a change sikstack lacks or a journal, naming sync there, and removes nothing" \
  || bad "teardown's checks of the phase checkout -- rc=$pw_t1rc/$pw_src/$pw_t2rc $(head -1 "$PWW/td1.txt") / $(head -1 "$PWW/td2.txt")"
# (C7) gate and merge-finish answer one line with no request; teardown removes the set and clears the lease in one batch.
pw_m=$(fake_mark "$PWW"); pw_t1=$(pw_tree "$PWH/.sikstack")
pw "$PWH" worktree gate P1 > "$PWW/gate.txt"; pw_grc=$?; pw "$PWH" worktree merge-finish > "$PWW/mf.txt"; pw_mrc=$?
[ "$pw_grc" = 0 ] && [ "$pw_mrc" = 0 ] && [ "$(cat "$PWW/gate.txt" "$PWW/mf.txt" | grep -c '')" = 2 ] && grep -q '^worktree gate: nothing to merge in cloud mode' "$PWW/gate.txt" \
  && grep -q '^worktree merge-finish: nothing to merge in cloud mode.*worktree teardown <P>' "$PWW/mf.txt" && [ "$(fake_mark "$PWW")" = "$pw_m" ] && [ "$pw_t1" = "$(pw_tree "$PWH/.sikstack")" ] \
  && ok "worktree gate and merge-finish answer one line in cloud mode (nothing to merge; teardown releases the lease), exit 0, with no request and nothing written" \
  || bad "gate / merge-finish in cloud mode -- rc=$pw_grc/$pw_mrc $(cat "$PWW/gate.txt" "$PWW/mf.txt")"
pw_m=$(fake_mark "$PWW"); pw "$PWH" worktree teardown P1 > "$PWW/td.txt"; pw_rc=$?; pw_commits "$pw_m" > "$PWW/td-commits.txt"
[ "$pw_rc" = 0 ] && [ ! -e "$PWT" ] && [ -z "$(git -C "$PWH/.sikstack" branch --list 'phase/*')" ] && [ "$(pw_lease P1)" = none ] \
  && [ "$(grep -c '' "$PWW/td-commits.txt")" = 1 ] && grep -q "^200 $pw_id .*worktree teardown P1 | .*put:works/phases/active/P1/phase.json" "$PWW/td-commits.txt" \
  && grep -q "^lease released: $pw_id.P1 held it" "$PWW/td.txt" \
  && ok "worktree teardown P1 removes the worktrees and the phase branch (nothing merged) and clears the lease and execution.worktree in one batch" \
  || bad "teardown in cloud mode -- rc=$pw_rc lease=$(pw_lease P1) $(cat "$PWW/td-commits.txt") $(tail -3 "$PWW/td.txt")"
# (C8) a stale lease: the phase checkout's folder is gone, and teardown from the default checkout releases it. A phase of
# its own, P5: P2's slice started above, so (0.20.0) P2 is in flight and worktree start refuses it.
pw "$PWH" phase new --phase P5 --name Stale --objective stale > "$PWW/start2.txt" 2>&1 \
  && pw "$PWH" worktree start P5 --host-branch feat/five --repo alpha=feat/five --repo-base alpha=main >> "$PWW/start2.txt"; pw_rc=$?
pw_l2=$(pw_lease P5); /bin/rm -r "$PWH/.claude/worktrees/P5-stale"
pw "$PWH" worktree teardown P5 > "$PWW/td-stale.txt"; pw_trc=$?
[ "$pw_rc" = 0 ] && [ "$pw_l2" = "$pw_id.P5" ] && [ "$pw_trc" = 0 ] && grep -q "^lease released: the phase checkout's folder .*P5-stale/.sikstack is gone, so its lease ($pw_id.P5) is released here" "$PWW/td-stale.txt" \
  && [ "$(pw_lease P5)" = none ] \
  && ok "with the phase checkout's folder deleted, teardown from the default checkout releases the stale lease and says so" \
  || bad "the stale lease -- start rc=$pw_rc lease=$pw_l2 teardown rc=$pw_trc $(grep -v '^removed' "$PWW/td-stale.txt" | tail -3)"
# (C13) a second taker: another checkout's lease lands first (a stale base_rev), so this start meets the 409 and cuts nothing.
pw_race=$(python3 - "$PWH/.sikstack/works/phases/active/P3/phase.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
d["execution"] = {"mode": "parallel", "branch": "phase/P3-race-elsewhere", "worktree": "/elsewhere/.sikstack", "lease": {"checkout": "elsewhere-0000.P3", "at": "now"}}
print(json.dumps({"race": {"path": "works/phases/active/P3/phase.json", "content": json.dumps(d, indent=2) + "\n"}}))
PY
)
fake_post "$PWS" /_fake/control "$pw_race"
pw "$PWH" worktree start P3 --host-branch feat/three --repo alpha=feat/three --repo-base alpha=main > "$PWW/race.txt"; pw_rc=$?
[ "$pw_rc" = 1 ] && [ "$(grep -c '' "$PWW/race.txt")" = 1 ] && grep -q '^worktree start P3 refused: another checkout changed it first (sikstack answered 409 on works/phases/active/P3/phase.json' "$PWW/race.txt" \
  && [ "$(pw_lease P3)" = elsewhere-0000.P3 ] && [ ! -e "$PWH/.claude/worktrees/P3-race" ] && [ -z "$(git -C "$PWH/.sikstack" branch --list 'phase/P3*')" ] \
  && [ -z "$(git -C "$PWH/alpha" branch --list feat/three)" ] && pw "$PWH" next | grep -q '^parallel_phases_elsewhere=.*P3:phase/P3-race-elsewhere' \
  && ok "two takers of P3: the second's stamp carries a stale base_rev, meets sikstack's 409 and says so in one line; exactly one lease is left (the first taker's) and nothing was cut" \
  || bad "the race on a lease -- rc=$pw_rc lease=$(pw_lease P3) $(cat "$PWW/race.txt") $(ls "$PWH/.claude/worktrees" 2>/dev/null)"
# (C10) phase reopen in cloud mode: a done phase whose PR is open on alpha gets a leased pair.
{ pw "$PWH" phase new --phase P4 --name Shipped --objective shipped && pw "$PWH" gate P4 waive --note toy && pw "$PWH" slice status P4.DECOMP done \
  && pw "$PWH" pr branch P4 --repo alpha --name feat/p4 && echo p4 > "$PWH/alpha/p4.txt" && git -C "$PWH/alpha" add -A && git -C "$PWH/alpha" commit -qm "feat: p4" \
  && git -C "$PWH/alpha" switch -q main && pw "$PWH" pr record P4 --repo alpha --url https://github.com/acme/alpha/pull/4 \
  && pw "$PWH" slice status P4.REVIEW in_progress && : > "$PWH/.sikstack/works/phases/active/P4/slices/P4.REVIEW/result.md" && pw "$PWH" review P4 --verdict pass; } > "$PWW/p4.txt" 2>&1 \
  || bad "linked worktree probe: the done phase P4 failed -- $(tail -3 "$PWW/p4.txt")"
pw "$PWH" phase reopen P4 --note "team-reported: rename the flag" --host-branch hostfix > "$PWW/reopen.txt"; pw_rc=$?
PWR="$PWH/.claude/worktrees/P4-shipped"
[ "$pw_rc" = 0 ] && [ "$(pw_lease P4)" = "$pw_id.P4" ] && [ "$(git -C "$PWR/alpha" rev-parse --abbrev-ref HEAD 2>/dev/null)" = feat/p4 ] \
  && [ "$(sed -n 's/^checkout = "\(.*\)"$/\1/p' "$PWR/.sikstack/config.toml")" = "$pw_id.P4" ] && pw "$PWR" next | grep -qx 'current_phase=P4' \
  && [ "$(git -C "$PWH/.sikstack" rev-parse HEAD)" = "$pw_wh" ] \
  && ok "phase reopen in cloud mode cuts a leased pair: alpha's worktree on the PR branch feat/p4, the lease $pw_id.P4 in sikstack, its own linked checkout scoped to P4, no workflow commit" \
  || bad "phase reopen in cloud mode -- rc=$pw_rc lease=$(pw_lease P4) $(tail -3 "$PWW/reopen.txt")"
# (C11) an engine meeting a later release's works/engine.json in sikstack writes nothing in this leased workspace.
fake_post "$PWS" /_fake/write '{"path": "works/engine.json", "content": "{\n  \"version\": \"99.0.0\"\n}\n"}'
pw_h1=$(fake_head "$PWS"); pw "$PWH" phase new --phase P9 --name late --objective late > "$PWW/stale.txt"; pw_rc=$?
[ "$pw_rc" = 1 ] && grep -q 'is older than sikstack 99.0.0, which last wrote this workspace' "$PWW/stale.txt" && [ "$(fake_head "$PWS")" = "$pw_h1" ] \
  && [ ! -e "$PWH/.sikstack/works/phases/active/P9" ] \
  && ok "with a lease held, an engine meeting a later release's works/engine.json (pulled from sikstack) refuses to write: P85's line, nothing on disk or in sikstack" \
  || bad "the engine stamp in a leased workspace -- rc=$pw_rc head $pw_h1->$(fake_head "$PWS") $(tail -2 "$PWW/stale.txt")"
if grep -rqF "$PWK" "$PWW"/*.txt "$PWW/fake" "$PWH/.sikstack" "$PWF/.sikstack" 2>/dev/null; then bad "the workspace key leaked into a tree, the output or the request log"; fi
kill "$PW_PID" 2>/dev/null; wait "$PW_PID" 2>/dev/null
echo "linked worktree test runtime: $(( $(date +%s) - pw_t0 ))s"
