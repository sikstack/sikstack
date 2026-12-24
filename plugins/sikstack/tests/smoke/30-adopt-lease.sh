# tests/smoke/30-adopt-lease.sh: link adopts phases, the lease protocol. Tests 44 45.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 44: link adopts the phases in flight (0.14.0), against a local fake sikstack -- an unlinked multi-repo host with a worktree phase started locally (a slice started and a section write committed on its branch) and a second phase on the default stream links with no refusal: sikstack holds the branch's phase.md and slice.json and the worktree's extra event lines appended, the phase is leased to <parent id>.<P> and its worktree joins as that checkout; the default checkout's files equal sikstack's; a write in the worktree lands under the child id while the default checkout's next lists the phase elsewhere and its write is refused naming the holder; unlink refuses while the lease is held; link refuses, each in one line with nothing written, a phase worktree with uncommitted changes, a path both sides changed, a worktree that is no phase's, and joining a project that already holds a workspace while a phase is in flight; link run from the phase's worktree links the default checkout, whose refusals hold =="
ad_t0=$(date +%s)
newtmp ADW; ADW=$(cd "$ADW" && pwd -P); ADX="$ADW/xdg"; ADH="$ADW/host"; ADO="$ADW/other"
ADT="$ADH/.claude/worktrees/P1-toy"
# ad <host or folder> <args>: one engine command there, with the scratch XDG (the key file); stdin passes through.
ad() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$ADX" python3 "$ENG" "$@" ) 2>&1; }
ad_lease() { fake_get "$ADS" "/_fake/file?path=works/phases/active/$1/phase.json" | python3 -c 'import json, sys
t = sys.stdin.read()
d = json.loads(t) if t.strip() else {}
print(((d.get("execution") or {}).get("lease") or {}).get("checkout") or "none")'; }
# ad_commits <mark>: one line per commit request since <mark>: status, checkout, the command.
ad_commits() { python3 - "$ADW/fake/requests.jsonl" "$1" <<'PY'
import json, sys
try:
    rows = [json.loads(l) for l in open(sys.argv[1]).read().splitlines()[int(sys.argv[2]):]]
except FileNotFoundError:
    rows = []
for r in rows:
    if r["path"].endswith("/commit"):
        print(r["status"], r["checkout"], r["batch"].get("command"))
PY
}
# ad_tree <dir>...: every file's sha (each repo's .git aside), to prove a refusal wrote nothing.
ad_tree() { python3 - "$@" <<'PY'
import hashlib, os, sys
for root in sys.argv[1:]:
    for d, dirs, files in sorted(os.walk(root)):
        dirs[:] = sorted(x for x in dirs if x != ".git")
        for f in sorted(files):
            p = os.path.join(d, f)
            print(os.path.relpath(p, root), hashlib.sha256(open(p, "rb").read()).hexdigest()[:16])
PY
}
# (setup) a multi-repo host (repo alpha): P1 started in its own worktree pair locally, a slice started and a section
# written there and committed on its branch; P2 on the default stream with its DECOMP started, committed on main. A
# second host, other, with its own phase in flight, for the join refusal.
{ mkdir -p "$ADH/alpha" && git -C "$ADH/alpha" init -q && git -C "$ADH/alpha" commit -q --allow-empty -m start \
  && mkhost "$ADH" && ad "$ADH" repo add alpha && ad "$ADH" init \
  && ad "$ADH" phase new --phase P1 --name Toy --objective toy && ad "$ADH" phase new --phase P2 --name Other --objective other \
  && git -C "$ADH/.sikstack" add -A && git -C "$ADH/.sikstack" commit -qm install \
  && ad "$ADH" worktree start P1 --host-branch feat/toy --repo alpha=feat/toy --repo-base alpha=main \
  && ad "$ADT" slice new --phase P1 --slice P1.S1 --name one --kind implementation --risk low --order 1 --depends-on none \
  && ad "$ADT" slice start P1.S1 && printf 'a decision made in the worktree\n' | ad "$ADT" section P1 Decisions --append \
  && git -C "$ADT/.sikstack" add -A && git -C "$ADT/.sikstack" commit -qm "P1.S1 started" \
  && ad "$ADH" slice start P2.DECOMP && git -C "$ADH/.sikstack" add -A && git -C "$ADH/.sikstack" commit -qm "P2 started" \
  && mkhost "$ADO" && ad "$ADO" phase new --phase P1 --name Far --objective far \
  && git -C "$ADO/.sikstack" add -A && git -C "$ADO/.sikstack" commit -qm install \
  && ad "$ADO" worktree start P1 --host-branch feat/far; } > "$ADW/setup.txt" 2>&1 \
  || bad "link adopt probe: setup failed -- $(tail -3 "$ADW/setup.txt")"
ADK="adopt-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$ADK" > "$ADW/key"; chmod 600 "$ADW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$ADW/fake" --port-file "$ADW/port" --key-file "$ADW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$ADW/fake.txt" 2>&1 &
AD_PID=$!
for _ in $(seq 1 100); do [ -s "$ADW/port" ] && break; sleep 0.1; done
ADS="http://127.0.0.1:$(cat "$ADW/port" 2>/dev/null)"; ADU="$ADS/projects/proj-1"
# ad_ref <label> <expected line ERE> <host> <run from>: link refuses in one line; the host's workflow tree, its phase
# worktree, the key folder and sikstack are unchanged (no commit request), and no link or .hi2vi/ is left.
ad_ref() {
  _l=$1; _x=$2; _h=$3; _c=$4; _t1=$(ad_tree "$_h/.sikstack" "$_h/.claude" "$ADX" 2>/dev/null); _m=$(fake_mark "$ADW")
  printf '%s\n' "$ADK" | ad "$_c" link "$ADU" --paste-key > "$ADW/ref.txt"; _rc=$?
  _t2=$(ad_tree "$_h/.sikstack" "$_h/.claude" "$ADX" 2>/dev/null)
  [ "$_rc" = 1 ] && [ "$(grep -v '^Paste a workspace key' "$ADW/ref.txt" | grep -c '')" = 1 ] && grep -qE "$_x" "$ADW/ref.txt" && [ "$_t1" = "$_t2" ] \
    && [ -z "$(ad_commits "$_m")" ] && [ ! -e "$_h/.sikstack/.hi2vi" ] && ! grep -q '^\[cloud\]' "$_h/.sikstack/config.toml" \
    && ok "link refuses $_l in one line, and nothing is written (the trees, the key folder and sikstack unchanged, no [cloud] table)" \
    || bad "link did not refuse $_l cleanly -- rc=$_rc $(head -2 "$ADW/ref.txt" | cut -c1-400) $(diff <(echo "$_t1") <(echo "$_t2") | head -3)"
}
# (C5) a phase worktree holding an uncommitted change.
printf 'not committed\n' > "$ADT/.sikstack/works/phases/active/P1/loose.md"
ad_ref "a phase worktree with uncommitted changes, listing them" "^link refuses to adopt the phases in flight: phase P1's worktree .*P1-toy/\.sikstack holds uncommitted changes \(1 path\(s\): works/phases/active/P1/loose\.md\): commit them on phase/P1-toy there first \(nothing was written\)$" "$ADH" "$ADH"
rm -f "$ADT/.sikstack/works/phases/active/P1/loose.md"
# (C6) a path both sides changed since the merge-base: P1's phase.md, also changed on main.
printf 'an edit made on main\n' >> "$ADH/.sikstack/works/phases/active/P1/phase.md"; git -C "$ADH/.sikstack" commit -qam "edit P1 on main"
ad_ref "a path changed on both sides since the merge-base, naming it" "^link refuses to adopt the phases in flight: 1 path\(s\) changed both on phase P1's branch phase/P1-toy and here since their merge-base \(works/phases/active/P1/phase\.md\)" "$ADH" "$ADH"
git -C "$ADH/.sikstack" reset -q --hard HEAD~1
# (C9) a worktree of the workflow repo that is no phase's in flight still refuses.
git -C "$ADH/.sikstack" worktree add -q "$ADW/side" -b side >/dev/null 2>&1
ad_ref "a worktree that is no phase's in flight" "^link refuses while the workflow repo has another worktree \(.*/side\), which is no phase's in flight: tear it down first \(nothing was written\)$" "$ADH" "$ADH"
git -C "$ADH/.sikstack" worktree remove "$ADW/side" >/dev/null 2>&1; git -C "$ADH/.sikstack" branch -q -D side >/dev/null 2>&1
# (C8) link from inside the worktree set links the default checkout (0.14.0, design stops): one line names it, then
# that checkout's refusals hold, here the phase worktree's uncommitted change, and nothing is written.
printf 'not committed\n' > "$ADT/.sikstack/works/phases/active/P1/loose.md"
ad_t1=$(ad_tree "$ADH/.sikstack" "$ADH/.claude" "$ADX" 2>/dev/null); ad_m=$(fake_mark "$ADW")
printf '%s\n' "$ADK" | ad "$ADT" link "$ADU" --paste-key > "$ADW/ref8.txt"; ad_rc=$?
ad_t2=$(ad_tree "$ADH/.sikstack" "$ADH/.claude" "$ADX" 2>/dev/null)
rm -f "$ADT/.sikstack/works/phases/active/P1/loose.md"
[ "$ad_rc" = 1 ] && [ "$(grep -v '^Paste a workspace key' "$ADW/ref8.txt" | grep -c '')" = 2 ] \
  && grep -q "^link: this is a phase's worktree, so it links the default checkout $ADH, " "$ADW/ref8.txt" \
  && grep -q "^link refuses to adopt the phases in flight: phase P1's worktree .*P1-toy/\.sikstack holds uncommitted changes (1 path(s): works/phases/active/P1/loose\.md)" "$ADW/ref8.txt" \
  && [ "$(echo "$ad_t1" | grep -v 'loose\.md')" = "$(echo "$ad_t2" | grep -v 'loose\.md')" ] && [ -z "$(ad_commits "$ad_m")" ] \
  && [ ! -e "$ADH/.sikstack/.hi2vi" ] && ! grep -q '^\[cloud\]' "$ADH/.sikstack/config.toml" "$ADT/.sikstack/config.toml" \
  && ok "link from inside the worktree set links the default checkout, naming it in one line; that checkout's refusal of the phase worktree's uncommitted change holds, and nothing is written" \
  || bad "link from inside the worktree set -- rc=$ad_rc $(head -3 "$ADW/ref8.txt" | cut -c1-300) $(diff <(echo "$ad_t1") <(echo "$ad_t2") | head -3)"
# (C1, C2) the adopt: the branch's copies and event lines go up, the lease names the worktree's own checkout.
ad_m=$(fake_mark "$ADW"); printf '%s\n' "$ADK" | ad "$ADH" link "$ADU" --paste-key > "$ADW/link.txt"; ad_rc=$?
ad_id=$(sed -n 's/^checkout = "\(.*\)"$/\1/p' "$ADH/.sikstack/config.toml")
ad_c1=$(python3 - "$ADH/.sikstack" "$ADS" <<'PY'
import base64, http.client, json, subprocess, sys
from urllib.parse import urlparse
root, server = sys.argv[1:]
u = urlparse(server)
def cloud(rel):
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    conn.request("GET", "/_fake/file?path=" + rel)
    resp = conn.getresponse()
    return base64.b64decode(json.loads(resp.read())["content"]) if resp.status == 200 else None
def git(*a):
    p = subprocess.run(["git", "-C", root, *a], capture_output=True)
    return p.stdout if p.returncode == 0 else b""
bad = []
for rel in ("works/phases/active/P1/phase.md", "works/phases/active/P1/slices/P1.S1/slice.json"):
    if cloud(rel) != git("show", f"phase/P1-toy:{rel}") or not cloud(rel):
        bad.append(f"{rel} is not the branch's copy")
if b"a decision made in the worktree" not in (cloud("works/phases/active/P1/phase.md") or b""):
    bad.append("the worktree's section write is missing")
if json.loads(cloud("works/phases/active/P1/slices/P1.S1/slice.json") or b"{}").get("status") != "in_progress":
    bad.append("P1.S1 is not in_progress in sikstack")
base = git("merge-base", "main", "phase/P1-toy").decode().strip()
mb, br, main = (git("show", f"{ref}:works/events.jsonl") for ref in (base, "phase/P1-toy", "main"))
extra = br[len(mb):]
if not br.startswith(mb) or b'"P1.S1"' not in extra:
    bad.append(f"the branch's extra event lines are not as expected ({len(extra)} B)")
if cloud("works/events.jsonl") != main + extra:
    bad.append("sikstack's event log is not the default checkout's lines then the branch's extra lines")
print("; ".join(bad) or "ok")
PY
)
ad_cid=$(sed -n 's/^checkout = "\(.*\)"$/\1/p' "$ADT/.sikstack/config.toml" 2>/dev/null)
[ "$ad_rc" = 0 ] && [ "$ad_c1" = ok ] && grep -q "^adopted: phase P1 from phase/P1-toy (" "$ADW/link.txt" \
  && ok "link on an unlinked multi-repo host with a worktree phase in flight exits 0: sikstack holds the branch's phase.md and P1.S1's slice.json (not the stamp's copies) and the worktree's extra event lines, appended after the default checkout's" \
  || bad "the adopt upload -- rc=$ad_rc $ad_c1 $(tail -4 "$ADW/link.txt")"
[ -n "$ad_id" ] && [ "$(ad_lease P1)" = "$ad_id.P1" ] && [ "$ad_cid" = "$ad_id.P1" ] && [ -f "$ADT/.sikstack/.hi2vi/base.json" ] && [ "$(ad_lease P2)" = none ] \
  && ok "after the adopt, phase.json in sikstack has execution.lease.checkout=$ad_id.P1, the worktree's [cloud].checkout is that id and it has its own .hi2vi/ base" \
  || bad "the adopt's lease and join -- lease=$(ad_lease P1) parent=[$ad_id] child=[$ad_cid] base=$([ -f "$ADT/.sikstack/.hi2vi/base.json" ] && echo yes || echo no)"
# (C4) the default checkout's truth files equal sikstack's right after the link, and sync --status sees no difference.
ad_c4=$(python3 - "$ADH/.sikstack" "$ADS" <<'PY'
import hashlib, http.client, json, os, sys
from urllib.parse import urlparse
root, server = sys.argv[1:]
u = urlparse(server)
conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
conn.request("GET", "/_fake/state")
files = json.loads(conn.getresponse().read())["files"]
gen = {"works/state.json", "works/index.json", "works/backlog.md", "works/agenda.md", "works/events.jsonl"}
bad, n = [], 0
for top in ("works", "docs"):
    for d, dirs, names in os.walk(os.path.join(root, top)):
        for f in names:
            rel = os.path.relpath(os.path.join(d, f), root)
            if rel in gen or rel.startswith("works/templates/") or rel == "works/.workspace-version.json":
                continue
            n += 1
            sha = hashlib.sha256(open(os.path.join(d, f), "rb").read()).hexdigest()
            rec = files.get(rel)
            if not rec or rec["deleted"] or rec["sha256"] != sha:
                bad.append(rel)
print(f"bad {bad[:3]}" if bad or n < 5 else "ok")
PY
)
ad "$ADH" sync --status > "$ADW/status.txt"
[ "$ad_c4" = ok ] && grep -q ' here=0 differ=0 ' "$ADW/status.txt" \
  && ok "right after the adopt the default checkout's truth files equal sikstack's (its phase folder took the branch's copy), and sync --status shows here=0 differ=0" \
  || bad "the default checkout differs from sikstack after the adopt -- $ad_c4 $(cat "$ADW/status.txt")"
# (C3) the adopted worktree's writes land under the child id; the default checkout skips the phase and is refused on it.
ad_m=$(fake_mark "$ADW")
{ ad "$ADT" slice new --phase P1 --slice P1.S2 --name two --kind implementation --risk low --order 2 --depends-on none \
  && printf 'written after the adopt\n' | ad "$ADT" section P1 Decisions --append; } > "$ADW/c3.txt"; ad_rc=$?
ad_commits "$ad_m" > "$ADW/c3-commits.txt"
ad "$ADH" next > "$ADW/next-d.txt"
printf 'from the default checkout\n' | ad "$ADH" section P1 Decisions --append > "$ADW/c3-ref.txt"; ad_rrc=$?
[ "$ad_rc" = 0 ] && [ "$(grep -c "^200 $ad_id.P1 " "$ADW/c3-commits.txt")" = 2 ] && ! grep -q "^200 $ad_id " "$ADW/c3-commits.txt" \
  && fake_get "$ADS" "/_fake/file?path=works/phases/active/P1/phase.md" | grep -q 'written after the adopt' && [ -n "$(fake_get "$ADS" /_fake/file?path=works/phases/active/P1/slices/P1.S2/slice.json)" ] \
  && grep -q '^parallel_phases_elsewhere=P1:phase/P1-toy ' "$ADW/next-d.txt" && grep -qx 'current_phase=P2' "$ADW/next-d.txt" \
  && [ "$ad_rrc" = 1 ] && grep -q "^section refused: phase P1 is leased to checkout $ad_id.P1" "$ADW/c3-ref.txt" \
  && ok "in the adopted worktree a slice new and a section write land in sikstack under $ad_id.P1; the default checkout's next prints parallel_phases_elsewhere=P1 and points at P2, and its section write on P1 is refused naming the holder" \
  || bad "the adopted phase's checkouts -- rc=$ad_rc/$ad_rrc $(cat "$ADW/c3-commits.txt" | tr '\n' ' ') $(grep -E '^(parallel|current_phase)' "$ADW/next-d.txt" | tr '\n' ' ') $(head -1 "$ADW/c3-ref.txt") $(tail -2 "$ADW/c3.txt")"
# (C10) unlink refuses while the adopted phase's lease is held.
ad "$ADH" unlink > "$ADW/unlink.txt"; ad_rc=$?
[ "$ad_rc" = 1 ] && grep -q "^unlink refused, the checkout is still linked: phase P1 is leased to checkout $ad_id.P1.*run worktree teardown P1" "$ADW/unlink.txt" && grep -q '^\[cloud\]' "$ADH/.sikstack/config.toml" \
  && ok "unlink after the adopt refuses while the lease is held, naming worktree teardown, and the checkout stays linked" \
  || bad "unlink after the adopt -- rc=$ad_rc $(cat "$ADW/unlink.txt")"
# (C7) joining a project that already holds a workspace, with a phase in flight here: refused, nothing written.
ad_ref "joining a project that already holds a workspace while a phase is in flight here" "^link refuses: sikstack already holds this project's workspace \(r[0-9]+\), and 1 phase\(s\) are in flight here on their own stream \(P1\); a link adopts a phase in flight only when it uploads to an empty project" "$ADO" "$ADO"
if grep -rqF "$ADK" "$ADW"/*.txt "$ADW/fake" "$ADH/.sikstack" "$ADT/.sikstack" 2>/dev/null; then bad "the workspace key leaked into a tree, the output or the request log"; fi
kill "$AD_PID" 2>/dev/null; wait "$AD_PID" 2>/dev/null
echo "link adopt test runtime: $(( $(date +%s) - ad_t0 ))s"

# ---------------------------------------------------------------------------
echo "== Test 45: the lease protocol (0.14.0), two checkouts against one local fake sikstack -- what a checkout may do to a phase leased elsewhere: from the default checkout the reads (phase rounds, bare gate, close --dry-run, pr check, section --to-topic --dry-run, phase scope, a section read) exit 0 writing nothing; each checkout's commits_waiting= lists only its own slices and mark-committed refuses another checkout's; phase rotate, phase archive --all (--force too) and a hand delete never move a leased phase in sikstack (the hand delete is put back at the next begin step, 0.23.0); worktree teardown from a checkout that is not the holder's parent is refused naming the holder, nothing sent; a lost phase reopen race (409) sends nothing else and leaves the disk as it was; the close of a leased phase runs in its checkout up to the teardown, then in the default checkout, whose teardown releases the lease, ending close=done =="
lp_t0=$(date +%s)
newtmp LPW; LPW=$(cd "$LPW" && pwd -P); LPX="$LPW/xdg"; LPH="$LPW/host"
lp() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$LPX" python3 "$ENG" "$@" ) 2>&1; }
lp_get() { python3 - "$LPS" "$1" <<'PY'
import base64, http.client, json, sys
from urllib.parse import urlparse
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
# lp_phase <P> <field>: sikstack's copy of P's phase.json -- lease (the holder or none), status, or gone when it holds none.
lp_phase() { lp_get "/_fake/file?path=works/phases/active/$1/phase.json" | python3 -c 'import json, sys
t = sys.stdin.read(); f = sys.argv[1]
if not t.strip():
    print("gone"); raise SystemExit
d = json.loads(t)
print(((d.get("execution") or {}).get("lease") or {}).get("checkout") or "none" if f == "lease" else d.get(f))' "$2"; }
lp_slice() { lp_get "/_fake/file?path=works/phases/active/${1%%.*}/slices/$1/slice.json" | python3 -c 'import json, sys; print(json.loads(sys.stdin.read())["status"])'; }
# lp_race <P> <holder>: sikstack's copy of P's phase.json, leased to <holder> on another machine (its paths absent here).
lp_race() { python3 - "$LPH/.sikstack/works/phases/active/$1/phase.json" "$2" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
d["execution"] = {"mode": "parallel", "branch": f"phase/{d['id']}-elsewhere", "worktree": "/Users/other/host/.claude/worktrees/x/.sikstack",
                  "host_worktree": "/Users/other/host/.claude/worktrees/x", "host_branch": "feat/elsewhere", "host_base": "main",
                  "host_base_sha": "0" * 40, "host_branch_created": True, "base_branch": "main",
                  "lease": {"checkout": sys.argv[2], "at": "now"}}
print(json.dumps({"race": {"path": f"works/phases/active/{d['id']}/phase.json", "content": json.dumps(d, indent=2) + "\n"}}))
PY
}
# (setup) a multi-repo host (repo alpha), phases P1 to P3, committed, linked by --paste-key; P1 started in its worktree.
{ mkdir -p "$LPH/alpha" && git -C "$LPH/alpha" init -q && git -C "$LPH/alpha" commit -q --allow-empty -m start \
  && mkhost "$LPH" && lp "$LPH" repo add alpha && lp "$LPH" init \
  && lp "$LPH" phase new --phase P1 --name Toy --objective toy && lp "$LPH" phase new --phase P2 --name Other --objective other \
  && lp "$LPH" phase new --phase P3 --name Third --objective third \
  && git -C "$LPH/.sikstack" add -A && git -C "$LPH/.sikstack" commit -qm install; } > "$LPW/setup.txt" 2>&1 \
  || bad "lease protocol probe: setup failed -- $(tail -3 "$LPW/setup.txt")"
LPK="lp-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$LPK" > "$LPW/key"; chmod 600 "$LPW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$LPW/fake" --port-file "$LPW/port" --key-file "$LPW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$LPW/fake.txt" 2>&1 &
LP_PID=$!
for _ in $(seq 1 100); do [ -s "$LPW/port" ] && break; sleep 0.1; done
LPS="http://127.0.0.1:$(cat "$LPW/port" 2>/dev/null)"
printf '%s\n' "$LPK" | lp "$LPH" link "$LPS/projects/proj-1" --paste-key > "$LPW/link.txt" || bad "lease protocol probe: link failed -- $(tail -2 "$LPW/link.txt")"
lp_id=$(sed -n 's/^checkout = "\(.*\)"$/\1/p' "$LPH/.sikstack/config.toml")
lp "$LPH" worktree start P1 --host-branch feat/toy --repo alpha=feat/toy --repo-base alpha=main > "$LPW/start.txt" \
  || bad "lease protocol probe: worktree start failed -- $(tail -3 "$LPW/start.txt")"
LPT="$LPH/.claude/worktrees/P1-toy"
# (finding 3) P2.S1 done in the default checkout, P1.S1 done in the phase checkout: each lists only its own. Each
# finishes with an uncommitted file in its alpha, so it waits for a commit (removed once the lists are read).
printf 'x\n' > "$LPH/alpha/wip.txt"; printf 'x\n' > "$LPT/alpha/wip.txt"
{ lp "$LPH" slice new --phase P2 --slice P2.S1 --name right --depends-on none && lp "$LPH" slice start P2.S1 && lp "$LPH" slice finish P2.S1 --outcome right \
  && lp "$LPT" slice new --phase P1 --slice P1.S1 --name left --depends-on none && lp "$LPT" slice start P1.S1 && lp "$LPT" slice finish P1.S1 --outcome left \
  && lp "$LPH" next && lp "$LPT" next; } > "$LPW/cw-setup.txt" 2>&1 || bad "lease protocol probe: the two done slices failed -- $(tail -3 "$LPW/cw-setup.txt")"
lp_scoped() { lp "$LPT" next > "$LPW/pnext.txt" && grep -q '^stream=phase/P1-toy ' "$LPW/pnext.txt" && ! grep -q '^current_phase=' "$LPW/pnext.txt" && lp "$LPT" section P1 Decisions > /dev/null; }
lp_cd=$(lp "$LPH" next | grep '^commits_waiting='); lp_cp=$(lp "$LPT" next | grep '^commits_waiting=')
lp_t1=$(truth_tree "$LPT/.sikstack"); lp_h1=$(fake_head "$LPS")
lp "$LPT" mark-committed P2.S1 > "$LPW/mc1.txt"; lp_r1=$?
lp_t2=$(truth_tree "$LPT/.sikstack"); lp_h2=$(fake_head "$LPS")
lp "$LPT" mark-committed P1.S1 > "$LPW/mc2.txt"; lp_r2=$?
lp "$LPH" mark-committed P2.S1 > "$LPW/mc3.txt"; lp_r3=$?
lp_cd2=$(lp "$LPH" next | grep '^commits_waiting='); lp_cp2=$(lp "$LPT" next | grep '^commits_waiting=')
rm -f "$LPH/alpha/wip.txt" "$LPT/alpha/wip.txt"
[ "$lp_cd" = "commits_waiting=P2.S1" ] && [ "$lp_cp" = "commits_waiting=P1.S1" ] \
  && [ "$lp_r1" = 1 ] && [ "$(grep -c '' "$LPW/mc1.txt")" = 1 ] && grep -q '^mark-committed refused: P2.S1 ' "$LPW/mc1.txt" && [ "$lp_t1" = "$lp_t2" ] && [ "$lp_h1" = "$lp_h2" ] \
  && [ "$lp_r2" = 0 ] && [ "$lp_r3" = 0 ] && [ "$lp_cd2" = "commits_waiting=none" ] && [ "$lp_cp2" = "commits_waiting=none" ] \
  && ok "commits_waiting= per checkout: the default checkout lists P2.S1 only, the phase checkout P1.S1 only; mark-committed P2.S1 from the phase checkout is refused in one line with nothing written, and each list clears by its own checkout's mark-committed" \
  || bad "commits_waiting across checkouts -- default [$lp_cd] phase [$lp_cp] mc rc=$lp_r1/$lp_r2/$lp_r3 [$(head -1 "$LPW/mc1.txt")] after: [$lp_cd2] [$lp_cp2]"
LPR=".sikstack/works/phases/active/P1/slices/P1.REVIEW/result.md"
# P1 to done in its own checkout: the gate waived, the PR waived, DECOMP cut, the REVIEW passed; a Decisions line to move.
{ lp "$LPT" gate P1 waive --note toy && lp "$LPT" pr record P1 --waive --note "toy: no PR" && lp "$LPT" slice start P1.DECOMP \
  && lp "$LPT" slice finish P1.DECOMP --outcome cut && printf -- '- **A decision:** the toy phase keeps its one notebook line here, long enough to move to a topic\n' | lp "$LPT" section P1 Decisions --append \
  && lp "$LPT" slice status P1.REVIEW in_progress && printf -- '- status: done\n\n## Gate sections (written at merge)\n\n- [ ] the owed check\n' > "$LPT/$LPR" \
  && lp "$LPT" review P1 --verdict pass && lp "$LPH" next; } > "$LPW/p1done.txt" 2>&1 || bad "lease protocol probe: P1 to done failed -- $(tail -3 "$LPW/p1done.txt")"
# (finding 2) the reads, from the default checkout: each exits 0, and nothing is written here or in sikstack.
lp_t1=$(truth_tree "$LPH/.sikstack"); lp_h1=$(fake_head "$LPS"); lp_reads=""
for c in "phase rounds P1" "gate P1" "close P1 --dry-run" "pr check P1" "section P1 Decisions --to-topic moved --dry-run" "phase scope P1" "section P1 Decisions"; do
  lp "$LPH" $c > "$LPW/read.txt"; lp_reads="$lp_reads [$c]=$?"
  grep -q 'refused' "$LPW/read.txt" && lp_reads="$lp_reads(refused: $(head -1 "$LPW/read.txt" | cut -c1-80))"
done
lp_t2=$(truth_tree "$LPH/.sikstack"); lp_h2=$(fake_head "$LPS")
[ "$lp_reads" = " [phase rounds P1]=0 [gate P1]=0 [close P1 --dry-run]=0 [pr check P1]=0 [section P1 Decisions --to-topic moved --dry-run]=0 [phase scope P1]=0 [section P1 Decisions]=0" ] \
  && [ "$lp_t1" = "$lp_t2" ] && [ "$lp_h1" = "$lp_h2" ] \
  && ok "from the default checkout the reads of the leased P1 (phase rounds, bare gate, close --dry-run, pr check, section --to-topic --dry-run, phase scope, a section read) each exit 0 and write nothing here or in sikstack" \
  || bad "reads of a leased phase -- $lp_reads head $lp_h1->$lp_h2 $(diff <(echo "$lp_t1") <(echo "$lp_t2") | head -3)"
# (finding 1 b) teardown from a checkout that is not the holder's parent: refused, nothing sent, the lease kept.
fake_post "$LPS" /_fake/control "$(lp_race P3 othermac-9f9f.P3)"
lp "$LPH" slice new --phase P2 --slice P2.S4 --name pull --depends-on none > /dev/null 2>&1; lp "$LPH" next > /dev/null  # the race lands at the first commit; the next pull brings it
lp_m=$(fake_mark "$LPW"); lp_t1=$(truth_tree "$LPH/.sikstack")
lp "$LPH" worktree teardown P3 > "$LPW/td1.txt"; lp_r1=$?
lp "$LPT" worktree teardown P3 > "$LPW/td2.txt"; lp_r2=$?
lp_t2=$(truth_tree "$LPH/.sikstack")
[ "$lp_r1" = 1 ] && [ "$(grep -c '' "$LPW/td1.txt")" = 1 ] && grep -q '^worktree teardown refused: phase P3 is leased to checkout othermac-9f9f.P3' "$LPW/td1.txt" \
  && [ "$lp_r2" = 1 ] && grep -q 'othermac-9f9f.P3' "$LPW/td2.txt" && [ "$(lp_phase P3 lease)" = othermac-9f9f.P3 ] \
  && [ -z "$(fake_commits "$LPW" "$lp_m")" ] && [ "$lp_t1" = "$lp_t2" ] \
  && ok "worktree teardown P3, leased to another machine's checkout, is refused from this default checkout and from a sibling phase checkout, each naming the holder; nothing is sent and the lease stays" \
  || bad "teardown from a non-parent -- rc=$lp_r1/$lp_r2 lease=$(lp_phase P3 lease) [$(head -2 "$LPW/td1.txt" | tr '\n' ' ')] [$(head -1 "$LPW/td2.txt")] $(fake_commits "$LPW" "$lp_m") $(diff <(echo "$lp_t1") <(echo "$lp_t2") | head -4)"
# (finding 1 c) a phase reopen that loses the lease race (409) sends nothing else and leaves the disk as it was.
{ lp "$LPH" phase new --phase P4 --name Shipped --objective shipped && lp "$LPH" gate P4 waive --note toy && lp "$LPH" slice status P4.DECOMP done \
  && lp "$LPH" pr branch P4 --repo alpha --name feat/p4 && echo p4 > "$LPH/alpha/p4.txt" && git -C "$LPH/alpha" add -A && git -C "$LPH/alpha" commit -qm "feat: p4" \
  && git -C "$LPH/alpha" switch -q main && lp "$LPH" pr record P4 --repo alpha --url https://github.com/acme/alpha/pull/4 \
  && lp "$LPH" slice status P4.REVIEW in_progress && : > "$LPH/.sikstack/works/phases/active/P4/slices/P4.REVIEW/result.md" && lp "$LPH" review P4 --verdict pass; } > "$LPW/p4.txt" 2>&1 \
  || bad "lease protocol probe: the done phase P4 failed -- $(tail -3 "$LPW/p4.txt")"
fake_post "$LPS" /_fake/control "$(lp_race P4 elsewhere-0000.P4)"
lp_m=$(fake_mark "$LPW"); lp_t1=$(truth_tree "$LPH/.sikstack"); lp_rs1=$(lp_slice P4.REVIEW)
lp "$LPH" phase reopen P4 --note "team-reported: rename the flag" --host-branch hostfix > "$LPW/reopen.txt"; lp_r1=$?
lp_t2=$(truth_tree "$LPH/.sikstack")
[ "$lp_r1" = 1 ] && grep -q 'nothing was cut and nothing was written' "$LPW/reopen.txt" && [ "$lp_rs1" = done ] && [ "$(lp_slice P4.REVIEW)" = done ] \
  && [ "$(lp_phase P4 lease)" = elsewhere-0000.P4 ] && [ -z "$(fake_commits "$LPW" "$lp_m" | grep '^200 ')" ] && [ "$lp_t1" = "$lp_t2" ] \
  && ok "phase reopen P4 losing the lease race meets the 409 and sends nothing else: sikstack's P4.REVIEW stays done, the other checkout's lease stays, and the disk here is as it was" \
  || bad "a lost reopen race -- rc=$lp_r1 REVIEW $lp_rs1->$(lp_slice P4.REVIEW) lease=$(lp_phase P4 lease) $(fake_commits "$LPW" "$lp_m") $(diff <(echo "$lp_t1") <(echo "$lp_t2") | head -4)"
# (finding 1 a) the moves: rotate and archive leave the leased P1 where it is; a hand delete never reaches sikstack.
lp "$LPH" next > /dev/null; lp_t1=$(truth_tree "$LPH/.sikstack")  # the next pull brings the race the reopen lost
lp "$LPH" phase rotate --archive-only > "$LPW/rot.txt"; lp_r1=$?
lp_t2=$(truth_tree "$LPH/.sikstack")
lp "$LPH" phase archive --all > "$LPW/arc.txt"; lp_r2=$?
lp "$LPH" phase archive --all --force > "$LPW/arcf.txt"; lp_r3=$?
lp_t3=$(truth_tree "$LPH/.sikstack")
lp "$LPH" slice new --phase P2 --slice P2.S2 --name carrier --depends-on none > "$LPW/carrier.txt"; lp_r4=$?
[ "$lp_r1" = 0 ] && grep -q 'P1' "$LPW/rot.txt" && [ "$lp_t1" = "$lp_t2" ] && [ "$lp_r2" = 1 ] && [ "$lp_r3" = 1 ] && grep -q "leased to checkout $lp_id.P1" "$LPW/arcf.txt" \
  && [ "$lp_t2" = "$lp_t3" ] && [ "$lp_r4" = 0 ] && [ "$(lp_phase P1 lease)" = "$lp_id.P1" ] && [ "$(lp_phase P1 status)" = done ] \
  && lp_scoped \
  && ok "phase rotate leaves the done, leased P1 active with a line and phase archive --all (and --force) refuse it, the disk unchanged; the next command sends nothing of P1, sikstack still holds it leased and the phase checkout's next stays scoped to P1 (stream=phase/P1-toy, no other phase) with its notebook readable" \
  || bad "a move of a leased phase -- rc=$lp_r1/$lp_r2/$lp_r3/$lp_r4 sikstack P1: $(lp_phase P1 lease) $(lp_phase P1 status) [$(tail -1 "$LPW/rot.txt")] [$(tail -1 "$LPW/arcf.txt")] $(diff <(echo "$lp_t1") <(echo "$lp_t3") | head -3) phase next: $(lp "$LPT" next | grep -E "^current_(phase|slice)" | tr "\n" " ")"
lp_m=$(fake_mark "$LPW"); /bin/rm -r "$LPH/.sikstack/works/phases/active/P1"
lp "$LPH" slice new --phase P2 --slice P2.S3 --name after-delete --depends-on none > "$LPW/hd1.txt"; lp_r1=$?
lp "$LPH" sync > "$LPW/hd2.txt"; lp_r2=$?
lp_sent=$(fake_commits "$LPW" "$lp_m" | grep '^200 ' | grep -c 'works/phases/active/P1/\|works/phases/archived/')
[ "$lp_r1" = 0 ] && grep -q "^put back [0-9]* file(s) of phase P1 from sikstack's copy (.*): it is leased to checkout $lp_id.P1" "$LPW/hd1.txt" \
  && [ -f "$LPH/.sikstack/works/phases/active/P1/phase.json" ] && [ "$lp_r2" = 0 ] && ! grep -q '^put back' "$LPW/hd2.txt" && [ "$lp_sent" = 0 ] \
  && [ "$(lp_phase P1 lease)" = "$lp_id.P1" ] && lp_scoped \
  && ok "a hand delete of the leased P1's folder in the default checkout never reaches sikstack (0.23.0): the next command's begin step puts the folder back from sikstack's copy with one line naming the holder and runs, a plain sync then finds nothing to put back, sikstack still holds P1 leased and the phase checkout's next stays scoped to P1 (stream=phase/P1-toy, no other phase) with its notebook readable" \
  || bad "a hand delete of a leased phase -- rc=$lp_r1/$lp_r2 sent=$lp_sent sikstack P1: $(lp_phase P1 lease) [$(head -1 "$LPW/hd1.txt" | cut -c1-200)] [$(tail -2 "$LPW/hd2.txt" | tr '\n' ' ' | cut -c1-200)] hd1: $(grep -c "" "$LPW/hd1.txt") $(tail -1 "$LPW/hd1.txt" | cut -c1-200) phase next: $(lp "$LPT" next | grep -E "^current_(phase|slice)" | tr "\n" " ")"
lp "$LPH" sync --keep cloud $(cd "$LPT/.sikstack" && find works/phases/active/P1 -type f | LC_ALL=C sort) > "$LPW/hd3.txt" 2>&1
lp "$LPH" next > /dev/null; [ -f "$LPH/.sikstack/works/phases/active/P1/phase.json" ] || bad "lease protocol probe: sync --keep cloud did not put P1 back -- $(tail -2 "$LPW/hd3.txt")"
# (finding 2, the close) the close of the leased, done P1: its checkout up to the teardown, then the default checkout.
# First the waived PR's unmerged branch: both checkouts stop at land, the default one naming the phase's checkout, where the
# stop's own command (the note opening with `unmerged: feat/toy`) lets the close go on.
{ printf 'x\n' > "$LPT/alpha/toy.txt" && git -C "$LPT/alpha" add toy.txt && git -C "$LPT/alpha" commit -qm "feat: toy"; } || bad "lease protocol probe: alpha's commit failed"
lp "$LPT" close P1 > "$LPW/waived1.txt"; lp "$LPH" close P1 > "$LPW/waived2.txt"
mv "$LPT" "$LPW/aside"; lp "$LPH" close P1 --dry-run > "$LPW/waived4.txt"; mv "$LPW/aside" "$LPT"  # the phase's folder gone: the lease first
lp_wc() { grep '^stop=land ' "$1" | sed -n 's/.*sikstack \(pr record P1 --waive --note "[^"]*"\); then .*/\1/p'; }
eval "lp \"\$LPT\" $(lp_wc "$LPW/waived2.txt")" > "$LPW/waived3.txt"; lp_r3=$?
[ "$(grep -l '^stop=land do=.*alpha:feat/toy has 1 commit main lacks' "$LPW/waived1.txt" "$LPW/waived2.txt" | grep -c '')" = 2 ] \
  && grep '^stop=land ' "$LPW/waived2.txt" | grep -qF "in this phase's worktree, $LPT: sikstack pr record" && ! grep -qF "in this phase's worktree" "$LPW/waived1.txt" \
  && grep '^stop=land ' "$LPW/waived4.txt" | grep -qF "release its lease first (sikstack worktree teardown P1), then: sikstack pr record" \
  && [ "$lp_r3" = 0 ] && [ -d "$LPT" ] \
  && ok "a leased phase whose waived PR leaves alpha:feat/toy unmerged stops at land in both checkouts, before the teardown; the default one's stop names the phase's checkout, where its command runs, or, that folder gone, the teardown that releases the lease first" \
  || bad "a waived PR's unmerged branch of a leased phase -- rc=$lp_r3 [$(grep '^stop=' "$LPW/waived1.txt")] [$(grep '^stop=' "$LPW/waived2.txt")] [$(tail -1 "$LPW/waived3.txt")]"
lp "$LPT" close P1 > "$LPW/close1.txt"; lp_r1=$?
lp_do=$(grep '^stop=' "$LPW/close1.txt")
# P140: the stop names the fallback for a session that only cd'd into the checkout, with the default checkout's path; close runs from there.
lp_home=$(printf '%s\n' "$lp_do" | sed -n 's/.*ExitWorktree (keep), or, when that is a no-op (this session cd.d in, never EnterWorktree), cd \([^;]*\); then in the default checkout .*close P1.*/\1/p')
# The review's gate section is owed to the docs: after the teardown the close stops at check, on a second run too; the text
# moved in the default checkout, now free to write the phase's folder, reaches sikstack and the close ends.
lp "${lp_home:-$LPW/none}" close P1 > "$LPW/owed1.txt"; lp "$LPH" close P1 > "$LPW/owed2.txt"
printf -- '- [ ] the owed check\n' >> "$LPH/.sikstack/docs/current/qa.md"; printf -- '- status: done\n' > "$LPH/$LPR"
lp "$LPH" close P1 > "$LPW/close2.txt"; lp_r2=$?
[ "$(grep -l "^stop=check do=.*$LPR.*docs/current/" "$LPW/owed1.txt" "$LPW/owed2.txt" | grep -c '')" = 2 ] && ! grep -q '^close=done' "$LPW/owed1.txt" "$LPW/owed2.txt" \
  && grep -q '^step=teardown state=done' "$LPW/owed1.txt" && ! grep -q '^put back' "$LPW/close2.txt" && [ "$(cat "$LPH/$LPR")" = '- status: done' ] \
  && [ "$(lp_get "/_fake/file?path=${LPR#.sikstack/}")" = '- status: done' ] && lp_get '/_fake/file?path=docs/current/qa.md' | grep -q 'the owed check' \
  && ok "a leased phase's owed gate section stops the close at check on each run after the teardown, never close=done; moved into docs/current/qa.md in the default checkout, both files reach sikstack and nothing is put back" \
  || bad "an owed gate section of a leased phase -- [$(grep '^stop=' "$LPW/owed1.txt")] [$(grep '^stop=' "$LPW/owed2.txt")] [$(grep -E '^(put back|stop=|close=)' "$LPW/close2.txt" | tr '\n' ' ')]"
[ "$lp_r1" = 0 ] && case "$lp_do" in "stop=teardown do="*"close P1"*) true ;; *) false ;; esac && ! grep -q '^step=commit-pass state=done' "$LPW/close1.txt" \
  && [ "$lp_home" = "$LPH" ] \
  && [ "$lp_r2" = 0 ] && grep -qx 'close=done' "$LPW/close2.txt" && grep -q "^step=land .*left unmerged on the waive's note: alpha:feat/toy" "$LPW/close2.txt" && grep -q '^step=teardown state=done' "$LPW/owed1.txt" \
  && [ "$(lp_phase P1 lease)" = none ] && [ "$(lp_phase P1 status)" = done ] && [ ! -e "$LPT" ] \
  && ok "the close of the leased P1 runs in its checkout up to the teardown step ($lp_do), whose ExitWorktree fallback names the default checkout's path; close P1 run from that path releases the lease as its parent and ends close=done: the lease cleared, P1 done in sikstack, the worktrees gone (P140)" \
  || bad "the close of a leased phase -- rc=$lp_r1/$lp_r2 [$lp_do] home=[$lp_home] lease=$(lp_phase P1 lease) status=$(lp_phase P1 status) phase checkout: $(grep -E '^(step=(commit-pass|merge|teardown)|stop=|close=)' "$LPW/close1.txt" | tr '\n' ' ' | cut -c1-300) default: $(tail -3 "$LPW/close2.txt" | tr '\n' ' ' | cut -c1-300)"
if grep -rqF "$LPK" "$LPW"/*.txt "$LPW/fake" "$LPH/.sikstack" 2>/dev/null; then bad "the workspace key leaked into a tree, the output or the request log"; fi
kill "$LP_PID" 2>/dev/null; wait "$LP_PID" 2>/dev/null
echo "lease protocol test runtime: $(( $(date +%s) - lp_t0 ))s"
