# tests/smoke/12-cloud-safety.sh: cloud mode's safety half (sources lib-cloud-safety.sh). Tests 22 22c.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 22: cloud mode's safety half, against the local fake sikstack -- offline a command is refused with the one P8 line and the tree unchanged, and compact-resume fails open; a lost commit answer is resent with the same batch_id and lands once; a batch never sent goes at the next command; a command that dies midway leaves the journal running and the next command refuses naming sync; a pull killed at any step of an append-only file's merge (the event log, a local order of its own) leaves each line in sikstack once; a stale write (409) keeps the disk, writes nothing in sikstack and exits 1, then the mismatch refuses with nothing changed; two engine processes in one checkout are serialized by .hi2vi/lock =="
echo "note: Test 22 runs on the clock scaled by $SMOKE_SCALE: each limit is named at its shipped length and checked at the scaled one; an upper limit holds the command's whole cloud time (its boundary's entry to its return, timed in-process) and the whole command under a real 15 s"
. "$SMOKE_DIR/lib-cloud-safety.sh"   # SF (its .sikstack/ linked to a fresh fake at SFS), the sf_* helpers, the first sync
# The test-only clock (the header's SIKSTACK_TEST_TIME_SCALE). Unset, or anything but a number in (0, 1), the engine's
# limits are the shipped ones in value and type, so its lines are too; a valid scale multiplies each wait and keeps the
# floor; and only scripts/wf_net.py reads the variable (no other engine, adapter, hook, bin or skill file names it).
# Each limit is read where it is defined: the transport's three waits and the floor in wf_net, the two lock waits in
# wf_cloud, whose boundary's CLOUD_HOOK_BUDGET (wf_cloud_boundary) is wf_net's own. Imported from the scratch host:
# wf_store (under wf_cloud) looks for a workspace at import, and the suite never reads the caller's.
sf_clock=$(for sf_v in - "" 0 -1 1 2 abc nan inf 0.25; do
  ( cd "$SF" || exit 1
    if [ "$sf_v" = - ]; then unset SIKSTACK_TEST_TIME_SCALE; else export SIKSTACK_TEST_TIME_SCALE="$sf_v"; fi
    python3 - "$PLUGIN/scripts" "$sf_v" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import wf_net as n
import wf_cloud as c, wf_cloud_boundary as b
got = (n.CLOUD_TIMEOUT, n.CLOUD_STEP, n.CLOUD_HOOK_BUDGET, c.CLOUD_LOCK_WAIT, c.CLOUD_HOOK_LOCK_WAIT, n.CLOUD_FLOOR,
       n.CLOUD_UPLOAD_IDLE)
s = 0.25 if sys.argv[2] == "0.25" else None
want = (10, 1.0, 9.0, 120.0, 5.0, 1024, 90) if s is None else (10 * s, 1.0 * s, 9.0 * s, 120.0 * s, 5.0 * s, 1024, 90 * s)
same = b.CLOUD_HOOK_BUDGET is n.CLOUD_HOOK_BUDGET
# A request's own idle limit (the design upload's) holds once it is connected, from sending the body through to the
# answer: the connect (with the TLS handshake) keeps CLOUD_TIMEOUT, as every request without one does throughout.
up, plain = n._CloudWire(idle=n.CLOUD_UPLOAD_IDLE), n._CloudWire()
during = (up.limit(), plain.limit())
up.connected = plain.connected = True
limits = during + (up.limit(), plain.limit()) == (n.CLOUD_TIMEOUT,) * 2 + (n.CLOUD_UPLOAD_IDLE, n.CLOUD_TIMEOUT)
print("ok" if same and limits and all(type(g) is type(w) and g == w for g, w in zip(got, want))
      else f"[{sys.argv[2]}] {got!r} {same} {limits}")
PY
  ) 2>&1; done | sort -u)
sf_reads=$(grep -rn 'SIKSTACK_TEST_TIME_SCALE' "$PLUGIN/scripts" | grep -c 'environ')
sf_names=$(grep -rl 'SIKSTACK_TEST_TIME_SCALE' "$PLUGIN/scripts" "$PLUGIN/adapters" "$PLUGIN/hooks" "$PLUGIN/bin" "$PLUGIN/skills" "$PLUGIN/agents" | sed "s|^$PLUGIN/||")
[ "$sf_clock" = ok ] && [ "$sf_reads" = 1 ] && [ "$sf_names" = scripts/wf_net.py ] \
  && ok "the test-only clock: unset, empty, 0, -1, 1, 2, abc, nan or inf, the engine's cloud limits are the shipped ones in value and type (10, 1.0, 9.0, 120.0, 5.0, 1024, and the design upload's 90, which holds once it is connected); 0.25 scales each wait and keeps the floor; one read of the variable, in scripts/wf_net.py, and no other engine, adapter, hook, bin or skill file names it" \
  || bad "the test-only clock -- $(printf '%s' "$sf_clock" | tr '\n' ' ')/ reads=$sf_reads / $(printf '%s' "$sf_names" | tr '\n' ' ')"
# (a) offline: the begin step's P1 fails, so the command never runs: exit 1, one line, the tree unchanged.
fake_post "$SFS" /_fake/control '{"offline": true}'
sf_t1=$(sf_tree); sf agenda-add --title off --author person:smoke > "$SFW/a.txt"; sf_rc=$?; sf_t2=$(sf_tree)
[ "$sf_rc" = 1 ] && [ "$(grep -c '' "$SFW/a.txt")" = 1 ] && [ "$sf_t1" = "$sf_t2" ] \
  && grep -qE '^sikstack is not reachable at http://127\.0\.0\.1:[0-9]+ \(.+\): in cloud mode nothing runs offline, and nothing was changed\.$' "$SFW/a.txt" \
  && ok "offline: agenda-add is refused before it runs with exit 1 and P8's one line, and the workflow tree's sha list is equal before and after" \
  || bad "offline refusal wrong -- rc=$sf_rc $(head -3 "$SFW/a.txt") $(diff <(echo "$sf_t1") <(echo "$sf_t2") | head -3)"
echo '{}' | sf compact-resume > "$SFW/a2.txt"; sf_rc=$?
[ "$sf_rc" = 0 ] && grep -q '^compaction=done' "$SFW/a2.txt" && grep -qE '^note: sikstack is not reachable at ' "$SFW/a2.txt" \
  && ok "offline: compact-resume (the session hook) fails open: exit 0, the resume card from the disk, P8's line as a note" \
  || bad "compact-resume offline did not fail open -- rc=$sf_rc $(head -3 "$SFW/a2.txt")"
fake_post "$SFS" /_fake/control '{"offline": false}'
# (b) a crash after the push landed and before the base was updated (the answer lost): the next command resends the
# same batch_id first, sikstack answers it once (a replay), and base.json, sikstack and the disk agree.
fake_post "$SFS" /_fake/control '{"commit": "drop-after"}'; sf_v=$(sf_revs revisions); sf_m=$(fake_mark "$SFW")
sf agenda-add --title lost --author person:smoke > "$SFW/b.txt"; sf_rc=$?
sf_r=$(sf_check "$sf_m" lost "$sf_v"); sf_bid=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["batches"][0])' "$SF/.sikstack/.hi2vi/journal.json" 2>/dev/null)
sf_v=$(sf_revs revisions); sf_m=$(fake_mark "$SFW"); sf next > "$SFW/b2.txt"; sf_rc2=$?; sf_r2=$(sf_check "$sf_m" resent "$sf_bid" "$sf_v" replay)
[ "$sf_rc" = 1 ] && tail -1 "$SFW/b.txt" | grep -q '^this change is on disk but not in sikstack (sikstack unreachable: .*): run sync$' \
  && [ "$sf_r" = ok ] && [ "$sf_rc2" = 0 ] && [ "$sf_r2" = ok ] \
  && ok "a lost commit answer: the command exits 1 (on disk but not in sikstack), the journal names the batch, the next command resends the same batch_id, sikstack replays it (the revisions land once) and the base catches up" \
  || bad "the lost-answer row wrong -- rc=$sf_rc/$sf_rc2 $sf_r / $sf_r2 / $(tail -1 "$SFW/b.txt")"
# (c) a crash before the push landed (the batch never applied): the next command sends it, and it lands now.
fake_post "$SFS" /_fake/control '{"commit": "drop-before"}'; sf_v=$(sf_revs revisions); sf_m=$(fake_mark "$SFW")
sf agenda-add --title unsent --author person:smoke > "$SFW/c.txt"; sf_rc=$?
sf_r=$(sf_check "$sf_m" unsent "$sf_v"); sf_bid=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["batches"][0])' "$SF/.sikstack/.hi2vi/journal.json" 2>/dev/null)
sf_m=$(fake_mark "$SFW"); sf next > "$SFW/c2.txt"; sf_rc2=$?; sf_r2=$(sf_check "$sf_m" resent "$sf_bid" "$sf_v" first)
[ "$sf_rc" = 1 ] && [ "$sf_r" = ok ] && [ "$sf_rc2" = 0 ] && [ "$sf_r2" = ok ] \
  && ok "a batch that never landed: the journal keeps it, the next command sends that batch_id and it lands once" \
  || bad "the unsent row wrong -- rc=$sf_rc/$sf_rc2 $sf_r / $sf_r2"
# (d) a crash during the command (a hard exit, then a raise): the journal stays running, and the next command refuses
# with one line naming sync and changes nothing. (sync is the way out; here the journal is removed by hand instead.)
sf_m=$(fake_mark "$SFW"); sf_crash kill agenda-add --title killed --author person:smoke; sf_rc=$?
sf_r=$(sf_check "$sf_m" interrupted -)
sf_t1=$(sf_tree); sf next > "$SFW/d.txt"; sf_rc2=$?; sf_t2=$(sf_tree)
[ "$sf_rc" = 9 ] && [ "$sf_r" = ok ] && [ "$sf_rc2" = 1 ] && [ "$(grep -c '' "$SFW/d.txt")" = 1 ] && [ "$sf_t1" = "$sf_t2" ] \
  && grep -qE '^the last command here \(agenda-add --title killed .*\) stopped before it finished: [0-9]+ file\(s\) changed by it are on disk but not in sikstack \(interrupted\): run sync to see them \(nothing was changed\)$' "$SFW/d.txt" \
  && ok "a command killed midway leaves the journal running; the next command is refused with one line naming sync, and the tree is unchanged" \
  || bad "the interrupted row (kill) wrong -- rc=$sf_rc/$sf_rc2 $sf_r / $(head -2 "$SFW/d.txt")"
rm -f "$SF/.sikstack/.hi2vi/journal.json"; sf next >/dev/null
sf_m=$(fake_mark "$SFW"); sf_crash raise agenda-add --title raised --author person:smoke; sf_rc=$?
sf_r=$(sf_check "$sf_m" interrupted RuntimeError); sf next > "$SFW/d2.txt"; sf_rc2=$?
[ "$sf_rc" = 1 ] && [ "$sf_r" = ok ] && [ "$sf_rc2" = 1 ] && grep -qF 'stopped before it finished, RuntimeError: ' "$SFW/d2.txt" \
  && ok "a command that raises (not a refusal) sends nothing, its journal names the crash, and the next command refuses naming it and sync" \
  || bad "the interrupted row (raise) wrong -- rc=$sf_rc/$sf_rc2 $sf_r / $(head -2 "$SFW/d2.txt")"
rm -f "$SF/.sikstack/.hi2vi/journal.json"; sf next >/dev/null
# A read into a closed pipe (`agenda | head -1`): its stdout's reader is gone before the first byte, so the write
# fails on the spot, never by a race. Unbuffered, the print raises BrokenPipeError inside the boundary's `running`
# journal; buffered, the last flush fails as the command ends. Each: exit 141, nothing on stderr, no journal left.
# sf_pipe 0|1 <args>: the real entry with stdout on a pipe whose read end is closed (1: PYTHONUNBUFFERED); prints rc.
sf_pipe() { _u=$1; shift; ( cd "$SF" && XDG_CONFIG_HOME="$SFX" python3 - "$_u" "$ENG" "$SFW/pipe-err.txt" "$@" <<'PY'
import os, subprocess, sys
unbuf, eng, err, argv = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
r, w = os.pipe()
os.close(r)
env = dict(os.environ)
env.pop("PYTHONUNBUFFERED", None)
if unbuf == "1":
    env["PYTHONUNBUFFERED"] = "1"
with open(err, "w") as e:
    print(subprocess.run([sys.executable, eng] + argv, stdout=w, stderr=e, env=env).returncode)
PY
); }
sf_m=$(fake_mark "$SFW"); sf_rc=$(sf_pipe 1 agenda); sf_e=$(cat "$SFW/pipe-err.txt"); sf_r=$(sf_check "$sf_m" synced)
sf next > "$SFW/p1.txt"; sf_rc2=$?
sf_m=$(fake_mark "$SFW"); sf_rc3=$(sf_pipe 0 next); sf_e3=$(cat "$SFW/pipe-err.txt"); sf_r3=$(sf_check "$sf_m" synced)
sf agenda > "$SFW/p2.txt"; sf_rc4=$?
[ "$sf_rc" = 141 ] && [ -z "$sf_e" ] && [ "$sf_r" = ok ] && [ "$sf_rc2" = 0 ] \
  && [ "$sf_rc3" = 141 ] && [ -z "$sf_e3" ] && [ "$sf_r3" = ok ] && [ "$sf_rc4" = 0 ] \
  && ok "a read into a closed pipe (agenda unbuffered: the print raises inside the running journal; next buffered: the last flush fails) exits 141 with nothing on stderr, leaves no journal, and the next command runs with no sync" \
  || bad "the closed-pipe row wrong -- rc=$sf_rc/$sf_rc2/$sf_rc3/$sf_rc4 $sf_r / $sf_r3 / err: $(printf '%s %s' "$sf_e" "$sf_e3" | tail -3) / $(head -2 "$SFW/p1.txt")"
rm -f "$SF/.sikstack/.hi2vi/journal.json"; sf next >/dev/null
# The crash table's last row: killed during a pull, after the file was written and before base.json was. The disk's
# sha equals sikstack's, which reads as the same: the next command is not refused and the base is fixed.
printf 'renamed in sikstack\n' > "$SFW/pulled.md"; sf_put works/phases/active/P1/intent.md "$SFW/pulled.md"
sf_crash pull next; sf_rc=$?
cmp -s "$SFW/pulled.md" "$SF/.sikstack/works/phases/active/P1/intent.md"; sf_w=$?
sf_m=$(fake_mark "$SFW"); sf next > "$SFW/d3.txt"; sf_rc2=$?; sf_r=$(sf_check "$sf_m" synced)
[ "$sf_rc" = 9 ] && [ "$sf_w" = 0 ] && [ "$sf_rc2" = 0 ] && [ "$sf_r" = ok ] \
  && ok "a pull killed after its write and before base.json: the next command reads the file as the same (no mismatch) and the base catches up" \
  || bad "the pull-crash row wrong -- rc=$sf_rc/$sf_rc2 written=$sf_w $sf_r / $(tail -1 "$SFW/d3.txt")"
# The crash table's append rows. The event log is cold (0.4.0): a pull never writes another checkout's lines here
# (sikstack keeps them), and once a push lands the log's sent lines leave the disk, so the file holds only the lines
# not yet sent. Killed at any step, the next command sends only this checkout's own lines: sikstack holds each once.
# sf_kill fetch|write|wrote|base <path> <args>: the command, killed (os._exit) once a fetch has returned <path>, just
# before or just after <path> is written (the eviction's rewrite of the log), or once the generated files are rebuilt
# after a pull.
sf_kill() { _s=$1; _f=$2; shift 2; ( cd "$SF" && XDG_CONFIG_HOME="$SFX" python3 - "$_s" "$_f" "$@" <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("workflow_engine", __import__("os").environ["ENG"])
mod = importlib.util.module_from_spec(spec)
sys.modules["workflow_engine"] = mod
spec.loader.exec_module(mod)
cloud, session = sys.modules["wf_cloud"], sys.modules["wf_cloud_session"]  # the cloud parts the engine imported
def patch(name, new):  # every cloud part's own binding of the name (each part takes its own at import)
    for part in [m for n, m in list(sys.modules.items()) if n.startswith("wf_cloud")]:
        if name in vars(part):
            setattr(part, name, new)
step, target = sys.argv[1], sys.argv[2]
real_write, real_fetch = cloud._cloud_write_bytes, session.CloudSession.fetch
def write(path, data):
    hit = str(path).endswith("/" + target)
    if hit and step == "write":
        os._exit(9)
    real_write(path, data)
    if hit and step == "wrote":
        os._exit(9)
def fetch(self, paths):
    got = real_fetch(self, paths)
    if step == "fetch" and target in got:
        os._exit(9)
    return got
patch("_cloud_write_bytes", write)
session.CloudSession.fetch = fetch
if step == "base":
    patch("cloud_rebuild", lambda rels: os._exit(9))
sys.exit(mod.main(sys.argv[3:]))
PY
) >> "$SF_OUT" 2>&1; }
# sf_add <path> <line>...: another checkout appends these lines to <path> in sikstack.
sf_add() { python3 - "$SFS" "$@" <<'PY' || bad "cloud safety probe: the fake append failed"
import http.client, json, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
conn.request("POST", "/_fake/write", json.dumps({"path": sys.argv[2], "lines": sys.argv[3:]}), {"Content-Type": "application/json"})
assert conn.getresponse().status == 200
PY
}
sf_ev=works/events.jsonl
# Another checkout's line and a local one: the pull records the log's rev and fetches nothing of it; only the local
# line is sent, and the disk's log is empty after the push.
printf '{"type": "smoke_local", "mark": "local-pull"}\n' >> "$SF/.sikstack/$sf_ev"
sf_add "$sf_ev" '{"type": "agenda_added", "agenda": "cloud-pull"}'
sf_m=$(fake_mark "$SFW"); sf next >/dev/null; sf_rc=$?; sf_r=$(sf_check "$sf_m" once "$sf_ev" '"local-pull"' '"cloud-pull"')
sf_f=$(sf_check "$sf_m" nofetch "$sf_ev")
[ "$sf_rc" = 0 ] && [ "$sf_r" = ok ] && [ "$sf_f" = ok ] \
  && ok "a pull never takes another checkout's event lines (the log's rev recorded, nothing fetched or written): the local line is sent once, sikstack holds each line once, and the disk's log is empty after" \
  || bad "an append pull wrote sikstack's lines here or sent them back -- rc=$sf_rc $sf_r / $sf_f"
# Killed when the push has landed and the eviction is about to rewrite the log to its unsent tail (write), or has
# rewritten it but not yet base.json (wrote); then, from that second state, killed again once the next command's
# settle has fetched sikstack's copy (fetch). The next command sends only what sikstack lacks.
sf_bad=""
for sf_step in write wrote fetch; do
  printf '{"type": "smoke_local", "mark": "local-%s"}\n' "$sf_step" >> "$SF/.sikstack/$sf_ev"
  sf_add "$sf_ev" "{\"type\": \"agenda_added\", \"agenda\": \"cloud-$sf_step\"}"
  if [ "$sf_step" = fetch ]; then sf_kill wrote "$sf_ev" next; printf '{"type": "smoke_local", "mark": "local-fetch2"}\n' >> "$SF/.sikstack/$sf_ev"; fi
  sf_kill "$sf_step" "$sf_ev" next; sf_rc=$?
  sf_m=$(fake_mark "$SFW"); sf next >/dev/null; sf_rc2=$?; sf_r=$(sf_check "$sf_m" once "$sf_ev" "\"local-$sf_step\"" "\"cloud-$sf_step\"")
  [ "$sf_step" = fetch ] && [ "$sf_r" = ok ] && sf_r=$(sf_check "$sf_m" once "$sf_ev" '"local-fetch2"')
  { [ "$sf_rc" = 9 ] && [ "$sf_rc2" = 0 ] && [ "$sf_r" = ok ]; } || sf_bad="$sf_bad [$sf_step: rc=$sf_rc/$sf_rc2 $sf_r]"
done
[ -z "$sf_bad" ] \
  && ok "the event log's eviction killed before its rewrite or after it (before base.json), and the settle after that killed once it fetched sikstack's copy: the next command sends only the lines sikstack lacks, sikstack holds each line once, and the disk's log is empty" \
  || bad "an eviction or pull killed midway lost or re-sent an event line --$sf_bad"
# sync --keep cloud brings sikstack's whole log here; the next command takes its lines off the disk again.
sf sync --keep cloud "$sf_ev" >/dev/null; [ -s "$SF/.sikstack/$sf_ev" ]; sf_full=$?
sf_m=$(fake_mark "$SFW"); sf next >/dev/null; sf_rc=$?; sf_r=$(sf_check "$sf_m" synced)
[ "$sf_full" = 0 ] && [ "$sf_rc" = 0 ] && [ "$sf_r" = ok ] \
  || bad "the event log did not come back and leave again around sync --keep cloud -- full=$sf_full rc=$sf_rc $sf_r"
# (e) a stale write: another checkout changes the same file between this command's begin and its commit. sikstack refuses
# the whole batch (409), the disk keeps this checkout's change, exit 1 though next succeeded; then the begin step's
# mismatch refuses with nothing changed, until the two sides agree.
sf_p=works/phases/active/P1/intent.md; printf 'changed here\n' >> "$SF/.sikstack/$sf_p"
fake_post "$SFS" /_fake/control "{\"race\": {\"path\": \"$sf_p\", \"content\": \"changed in sikstack by another checkout\\n\"}}"
sf_v=$(sf_revs revisions); sf_h=$(sf_revs head); sf_m=$(fake_mark "$SFW")
sf next > "$SFW/e.txt"; sf_rc=$?; sf_r=$(sf_check "$sf_m" stale "$sf_p" "$sf_v" "$sf_h" "changed in sikstack by another checkout
")
[ "$sf_rc" = 1 ] && [ "$(tail -1 "$SFW/e.txt")" = "this change is on disk but not in sikstack (1 conflict(s)): run sync" ] && [ "$sf_r" = ok ] \
  && ok "a stale write is refused: 409, nothing of the batch written in sikstack, the disk keeps the change, base.json still names it, no journal left, and exit 1 though next itself succeeded" \
  || bad "the stale write wrong -- rc=$sf_rc $sf_r / $(tail -1 "$SFW/e.txt")"
sf_t1=$(sf_tree); sf next > "$SFW/e2.txt"; sf_rc=$?; sf_t2=$(sf_tree)
[ "$sf_rc" = 1 ] && [ "$(cat "$SFW/e2.txt")" = "1 files differ between this checkout and sikstack: run sync to see them (nothing was changed)" ] && [ "$sf_t1" = "$sf_t2" ] \
  && ok "then the begin step's mismatch: the next command is refused with one line naming sync, and the tree is unchanged" \
  || bad "the mismatch refusal wrong -- rc=$sf_rc $(head -2 "$SFW/e2.txt")"
sf_put "$sf_p" "$SF/.sikstack/$sf_p"
sf_m=$(fake_mark "$SFW"); sf next >/dev/null; sf_rc=$?; sf_r=$(sf_check "$sf_m" synced)
[ "$sf_rc" = 0 ] && [ "$sf_r" = ok ] || bad "equal content on both sides did not clear the mismatch -- rc=$sf_rc $sf_r"
# (e2) base.json's head lags its own upload: sikstack's manifest since that head lists this checkout's own revision of
# a file (sikstack's bytes = the base's). A later edit here is only a change here: the next command sends it, never
# a mismatch refusal.
printf 'own upload\n' >> "$SF/.sikstack/$sf_p"; sf next >/dev/null
python3 - "$SF/.sikstack/.hi2vi/base.json" <<'PY'
import json, sys
p = sys.argv[1]; b = json.load(open(p)); b["head"] = b["head"] - 1; open(p, "w").write(json.dumps(b))
PY
printf 'edited again here\n' >> "$SF/.sikstack/$sf_p"
sf_m=$(fake_mark "$SFW"); sf next > "$SFW/e3.txt"; sf_rc=$?; sf_r=$(sf_check "$sf_m" synced)
[ "$sf_rc" = 0 ] && [ "$sf_r" = ok ] && ! grep -q 'files differ' "$SFW/e3.txt" \
  && ok "a head that lags this checkout's own upload: a later edit here is sent by the next command, not refused as a mismatch" \
  || bad "a lagging head refused this checkout's own change -- rc=$sf_rc $sf_r / $(head -2 "$SFW/e3.txt")"
# (f) two engine processes in one checkout at once. The fake holds the first two head requests until both arrive (or
# 3 s pass), so without the lock both would begin at the same head and base and race (a double push of the event
# lines, a lost base). The lock serializes them: each batch lands once and base.json, sikstack and the disk agree.
fake_post "$SFS" /_fake/control '{"gate": {"route": "head", "count": 2, "timeout": 3}}'; sf_m=$(fake_mark "$SFW")
sf agenda-add --title one --author person:smoke > "$SFW/f1.txt" & sf_p1=$!
sf agenda-add --title two --author person:smoke > "$SFW/f2.txt" & sf_p2=$!
wait "$sf_p1"; sf_rc=$?; wait "$sf_p2"; sf_rc2=$?
fake_post "$SFS" /_fake/control '{"gate": null}'; sf_r=$(sf_check "$sf_m" serialized)
[ "$sf_rc" = 0 ] && [ "$sf_rc2" = 0 ] && [ "$sf_r" = ok ] \
  && ok "two agenda-add processes at once in one checkout are serialized by .hi2vi/lock: two batches, none resent, both items in sikstack, and the event log, every rev and base.json's head agree" \
  || bad "two engine processes were not serialized -- rc=$sf_rc/$sf_rc2 $sf_r / $(tail -1 "$SFW/f1.txt") / $(tail -1 "$SFW/f2.txt")"
# compact-resume while another process holds the lock: it waits a bounded time, then fails open with the line as a note.
# Its cloud time (sf_timed: the lock wait is 5 s of it) is held to the hook's 9 s and 2 s, as Test 22b's hook rows.
python3 -c 'import fcntl, os, sys, time
fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT); fcntl.flock(fd, fcntl.LOCK_EX); open(sys.argv[2], "w").close(); time.sleep(20)' \
  "$SF/.sikstack/.hi2vi/lock" "$SFW/held" & sf_hp=$!
for _ in $(seq 1 100); do [ -e "$SFW/held" ] && break; sleep 0.1; done
read -r sf_rc sf_s sf_w sf_wn < <(sf_timed "$SFW/f3.txt" compact-resume)
kill "$sf_hp" 2>/dev/null; wait "$sf_hp" 2>/dev/null
[ "$sf_rc" = 0 ] && sf_within "$sf_s" "$sf_w" 11 && grep -q '^compaction=done' "$SFW/f3.txt" && grep -qF "note: another engine command has held this checkout's lock" "$SFW/f3.txt" \
  && ok "compact-resume with the lock held elsewhere waits a bounded time ($(ms_s "$sf_w")s, $(ms_s "$sf_s")s in all), then fails open: exit 0, the card, the lock line as a note" \
  || bad "compact-resume did not fail open on a held lock -- rc=$sf_rc cloud ${sf_w}ms, ${sf_s}ms in all $(head -3 "$SFW/f3.txt")"
# (h) the key never reaches the tree (journal and outbox included), the output or the fake's request log.
if grep -rqF "$SFK" "$SF" "$SF_OUT" "$SFW/fake" 2>/dev/null; then bad "the workspace key leaked into the tree, the output or the request log"
else ok "the workspace key appears nowhere in the checkout (journal and outbox included), the output or the fake's request log"; fi
kill "$SF_PID" 2>/dev/null; wait "$SF_PID" 2>/dev/null
echo "cloud safety test runtime: $(( $(date +%s) - sf_t0 ))s"

# ---------------------------------------------------------------------------
echo "== Test 22c: the session hook never waits on the default checkout -- in a linked parallel-phase checkout whose head moved (the default checkout wrote), with the default checkout's lock held, compact-resume pulls the files and prints the card without starting the default checkout's refresh (no check child), inside the default checkout's 5 s lock wait on the shipped clock; the stream's next ordinary command (next) still refreshes it =="
newtmp HFW; HFW=$(cd "$HFW" && pwd -P); HFX="$HFW/xdg"; HFA="$HFW/a"; HFT="$HFA/.claude/worktrees/P2-stream"
hf() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$HFX" python3 "$ENG" "$@" ) 2>&1; }
# The marker: a sitecustomize on PYTHONPATH logs every Python start that carries the refresh's env guard, so a refresh
# child is seen whether or not it gets the default checkout's lock (wf_section.refresh_default_checkout).
mkdir -p "$HFW/site" && printf 'import os\nif os.environ.get("AGENTIC_WORKSPACE_REFRESHING_DEFAULT"):\n    open(%s, "a").write("refresh\\n")\n' "'$HFW/refresh.log'" > "$HFW/site/sitecustomize.py"
{ mkhost "$HFA" && hf "$HFA" phase new --phase P1 --name Default --objective default && hf "$HFA" phase new --phase P2 --name Stream --objective stream \
  && git -C "$HFA/.sikstack" add -A && git -C "$HFA/.sikstack" commit -qm install; } > "$HFW/setup.txt" 2>&1 || bad "hook refresh probe: setup failed -- $(tail -3 "$HFW/setup.txt")"
HFK="hf-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$HFK" > "$HFW/key"; chmod 600 "$HFW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$HFW/fake" --port-file "$HFW/port" --key-file "$HFW/key" \
  --project proj-1 --org org-1 --lifetime 600 > "$HFW/fake.txt" 2>&1 &
HF_PID=$!
for _ in $(seq 1 100); do [ -s "$HFW/port" ] && break; sleep 0.1; done
HFS="http://127.0.0.1:$(cat "$HFW/port" 2>/dev/null)"
{ printf '%s\n' "$HFK" | hf "$HFA" link "$HFS/projects/proj-1" --paste-key && hf "$HFA" worktree start P2 --host-branch feat/p2 \
  && hf "$HFT" slice start P2.DECOMP && hf "$HFA" phase new --phase P3 --name Moved --objective "the head moves"; } > "$HFW/flight.txt" 2>&1 \
  || bad "hook refresh probe: link, worktree start or the default checkout's write failed -- $(tail -3 "$HFW/flight.txt")"
rm -f "$HFA/.sikstack/works/backlog.md" "$HFW/refresh.log"
python3 -c 'import fcntl, os, sys, time
fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT); fcntl.flock(fd, fcntl.LOCK_EX); open(sys.argv[2], "w").close(); time.sleep(30)' \
  "$HFA/.sikstack/.hi2vi/lock" "$HFW/held" & hf_hp=$!
for _ in $(seq 1 100); do [ -e "$HFW/held" ] && break; sleep 0.1; done
hf_t0=$(now_ms)
printf '{"source": "compact"}' | ( cd "$HFT" && PYTHONPATH="$HFW/site" SIKSTACK_TEST_TIME_SCALE=1 XDG_CONFIG_HOME="$HFX" SIKSTACK_ROOT="$HFT/.sikstack" python3 "$ADP" compact-resume ) > "$HFW/resume.txt" 2>&1; hf_rc=$?
hf_ms=$(( $(now_ms) - hf_t0 ))
kill "$hf_hp" 2>/dev/null; wait "$hf_hp" 2>/dev/null
[ "$hf_rc" = 0 ] && grep -qx 'compaction=done source=compact' "$HFW/resume.txt" && grep -q 'P2' "$HFW/resume.txt" && ! grep -q '^note: ' "$HFW/resume.txt" \
  && [ -f "$HFT/.sikstack/works/phases/active/P3/phase.json" ] && [ ! -e "$HFW/refresh.log" ] && [ ! -e "$HFA/.sikstack/works/backlog.md" ] && [ "$hf_ms" -lt 5000 ] \
  && ok "compact-resume in a parallel-phase checkout whose head moved pulls the default checkout's write (P3 arrived), prints the card with no note, and starts no default-checkout refresh while that checkout's lock is held: $(ms_s "$hf_ms")s on the shipped clock, under its 5 s lock wait" \
  || bad "the hook waited on the default checkout -- rc=$hf_rc $(ms_s "$hf_ms")s P3 pulled=$([ -f "$HFT/.sikstack/works/phases/active/P3/phase.json" ] && echo yes || echo no) refresh children=$(grep -c '' "$HFW/refresh.log" 2>/dev/null || echo 0) backlog=$([ -e "$HFA/.sikstack/works/backlog.md" ] && echo rewritten || echo absent) [$(head -3 "$HFW/resume.txt" | tr '\n' ' ')]"
( cd "$HFT" && PYTHONPATH="$HFW/site" XDG_CONFIG_HOME="$HFX" python3 "$ENG" next ) > "$HFW/next.txt" 2>&1; hf_rc=$?
[ "$hf_rc" = 0 ] && [ "$(grep -c '' "$HFW/refresh.log" 2>/dev/null || echo 0)" -ge 1 ] && grep -q 'P2' "$HFA/.sikstack/works/backlog.md" 2>/dev/null \
  && ok "the stream's next ordinary command (next) still refreshes the default checkout: one refresh child, its backlog.md rewritten" \
  || bad "next in the stream did not refresh the default checkout -- rc=$hf_rc refresh children=$(grep -c '' "$HFW/refresh.log" 2>/dev/null || echo 0) backlog=$([ -e "$HFA/.sikstack/works/backlog.md" ] && echo present || echo absent) [$(tail -2 "$HFW/next.txt" | tr '\n' ' ')]"
kill "$HF_PID" 2>/dev/null; wait "$HF_PID" 2>/dev/null
