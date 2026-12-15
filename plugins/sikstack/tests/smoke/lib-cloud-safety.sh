# tests/smoke/lib-cloud-safety.sh: Test 22's set-up, sourced by Tests 22 and 22b (tests/smoke/12-, 13-), each a
# workspace and a fake sikstack of its own: SFW/SF/SFX/SF_OUT, the sf_* helpers, the install, the fake (SFS, SF_PID,
# the key SFK), the link, and the first sync. The test that sources it kills SF_PID at its end.
sf_t0=$(date +%s)
newtmp SFW; SF="$SFW/host"; SFX="$SFW/xdg"; SF_OUT="$SFW/out.txt"; : > "$SF_OUT"
sf() { ( cd "$SF" && XDG_CONFIG_HOME="$SFX" python3 "$(wf_entry "$1")" "$@" ) 2>&1 | tee -a "$SF_OUT"; return "${PIPESTATUS[0]}"; }
# sf_crash kill|raise|pull <args>: the command, with agenda-add made to die after it wrote its files (os._exit, or a
# raise), or (pull) the process killed when a pull has written its files but not yet base.json.
sf_crash() { _m=$1; shift; ( cd "$SF" && XDG_CONFIG_HOME="$SFX" python3 - "$_m" "$@" <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("workflow_engine", __import__("os").environ["ENG"])
mod = importlib.util.module_from_spec(spec)
sys.modules["workflow_engine"] = mod
spec.loader.exec_module(mod)
agenda, cloud = sys.modules["wf_agenda_parsers"], sys.modules["wf_cloud_session"]  # the parser's verb, the session
mode, real = sys.argv[1], agenda.agenda_add
def crash(args):
    real(args)
    if mode == "kill":
        os._exit(9)
    raise RuntimeError("a crash in the middle of the command")
agenda.agenda_add = crash
if mode == "pull":
    cloud.CloudSession.save_base = lambda self: os._exit(9)
sys.exit(mod.main(sys.argv[2:]))
PY
) >> "$SF_OUT" 2>&1; }
# The whole workflow tree's sha list (.git aside), to prove a refusal changed nothing.
sf_tree() { python3 - "$SF/.sikstack" <<'PY'
import hashlib, os, sys
root = sys.argv[1]
for d, dirs, files in sorted(os.walk(root)):
    dirs[:] = sorted(x for x in dirs if not (d == root and x == ".git"))
    for f in sorted(files):
        p = os.path.join(d, f)
        print(os.path.relpath(p, root), hashlib.sha256(open(p, "rb").read()).hexdigest())
PY
}
{ mkhost "$SF" \
  && ( cd "$SF" && python3 "$ENG" phase new --phase P1 --name One --objective toy ); } > "$SFW/setup.txt" 2>&1 \
  || bad "cloud safety probe: the install failed -- $(tail -3 "$SFW/setup.txt")"
SFK="cloud-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
printf '%s\n' "$SFK" > "$SFW/key"; chmod 600 "$SFW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$SFW/fake" --port-file "$SFW/port" --key-file "$SFW/key" \
  --project proj-1 --org org-1 --lifetime 600 > "$SFW/fake.txt" 2>&1 &
SF_PID=$!
for _ in $(seq 1 100); do [ -s "$SFW/port" ] && break; sleep 0.1; done
SFS="http://127.0.0.1:$(cat "$SFW/port" 2>/dev/null)"
mkdir -p "$SF/.sikstack/.hi2vi" "$SFX/sikstack" && chmod 700 "$SFX/sikstack" && set_link "$SF/.sikstack" "$SFS"
python3 - "$SFX/sikstack/workspace-keys.json" "$SFS" "$SFW/key" <<'PY' || bad "cloud safety probe: could not write the link"
import json, os, sys
keys, server, keyfile = sys.argv[1:]
with open(keyfile) as f:
    key = f.read().strip()
fd = os.open(keys, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump({server: {"proj-1": {"key": key}}}, f)
PY
# sf_put <path> <file>: another checkout writes <file>'s text to <path> in sikstack.
sf_put() { python3 - "$SFS" "$1" "$2" <<'PY' || bad "cloud safety probe: the fake write failed"
import http.client, json, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
conn.request("POST", "/_fake/write", json.dumps({"path": sys.argv[2], "content": open(sys.argv[3]).read()}), {"Content-Type": "application/json"})
assert conn.getresponse().status == 200
PY
}
# sf_check <mark> <check> [args]: one named assertion over the fake's requests since <mark>, its records, base.json,
# the journal and the disk.
sf_check() { python3 - "$SFW/fake/requests.jsonl" "$SFS" "$SF/.sikstack" "$@" <<'PY'
import base64, hashlib, http.client, json, sys
from pathlib import Path
from urllib.parse import urlparse, quote
log, server, root, mark, check, extra = sys.argv[1], sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]), sys.argv[5], sys.argv[6:]
R = [json.loads(l) for l in (Path(log).read_text().splitlines() if Path(log).exists() else [])[mark:]]
C = [r for r in R if r["path"].endswith("/commit")]
u = urlparse(server)
def get(path):
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    conn.request("GET", path)
    resp = conn.getresponse()
    return resp.status, json.loads(resp.read())
S = get("/_fake/state")[1]
base = json.loads((root / ".hi2vi/base.json").read_text()) if (root / ".hi2vi/base.json").exists() else {}
journal = json.loads((root / ".hi2vi/journal.json").read_text()) if (root / ".hi2vi/journal.json").exists() else None
live = {p: f for p, f in S["files"].items() if not f["deleted"]}
def sha(p):
    return hashlib.sha256((root / p).read_bytes()).hexdigest()
def need(cond, why):
    if not cond:
        print(why)
        sys.exit(1)
def synced():
    """base.json, sikstack and the disk agree: the head, every record's rev, every file's sha; the event log is cold
    (0.4.0): once a push lands its sent lines leave the disk, so the file there is empty."""
    outbox = root / ".hi2vi/outbox"
    need(journal is None and (not outbox.exists() or not any(outbox.iterdir())), f"the journal or the outbox is left: {journal}")
    need(base.get("head") == S["head"], f"base head {base.get('head')} != sikstack head {S['head']}")
    need(set(base["files"]) == set(live), f"base and sikstack hold different paths: {sorted(set(base['files']) ^ set(live))[:4]}")
    for p, f in live.items():
        need(base["files"][p]["rev"] == f["rev"], f"{p}: base rev {base['files'][p]['rev']} != sikstack rev {f['rev']}")
        if p == "works/events.jsonl":
            need(not (root / p).exists() or (root / p).read_bytes() == b"", f"{p}: the disk still holds sent lines")
        else:
            need((root / p).is_file() and sha(p) == f["sha256"], f"{p}: the disk differs from sikstack")
if check == "first":
    need(len(C) == 1 and C[0]["status"] == 200, f"one first batch expected: {[c['status'] for c in C]}")
    synced()
elif check == "lost":  # extra: revisions before the command
    need(len(C) == 1 and str(C[0]["status"]).startswith("drop-after"), f"the commit's answer was not lost: {[c['status'] for c in C]}")
    need(journal is not None and journal.get("state") == "pushing" and journal.get("batches") == [C[0]["batch"]["batch_id"]],
         f"the journal does not name the lost batch: {journal}")
    need(S["revisions"] > int(extra[0]), "the batch did not land in sikstack")
elif check == "unsent":  # extra: revisions before the command
    need(len(C) == 1 and C[0]["status"] == "drop-before", f"the commit was not dropped: {[c['status'] for c in C]}")
    need(journal is not None and journal.get("state") == "pushing" and journal.get("batches") == [C[0]["batch"]["batch_id"]],
         f"the journal does not name the unsent batch: {journal}")
    need(S["revisions"] == int(extra[0]), "a dropped batch landed")
elif check == "resent":  # extra: the batch id, revisions after it landed (or before, for a batch never applied), replay
    bid, revs, replay = extra[0], int(extra[1]), extra[2] == "replay"
    need(C and C[0]["batch"]["batch_id"] == bid and C[0]["status"] == 200 and C[0]["batch"]["replay"] == replay,
         f"the next command did not resend batch {bid} first: {[(c['batch']['batch_id'], c['status'], c['batch']['replay']) for c in C]}")
    need((S["revisions"] == revs) if replay else (S["revisions"] > revs), f"the batch landed twice or never: {S['revisions']} vs {revs}")
    synced()
elif check == "interrupted":  # extra: the crash's class or -
    need(journal is not None and journal.get("state") == "running" and journal.get("command", "").startswith("agenda-add"),
         f"the journal is not running agenda-add: {journal}")
    need((journal.get("crashed") == extra[0]) if extra[0] != "-" else "crashed" not in journal, f"crashed: {journal.get('crashed')}")
    need(not C, "a crashed command sent a batch")
elif check == "stale":  # extra: the path, revisions and head before, the cloud's content
    path, revs, head, cloud = extra[0], int(extra[1]), int(extra[2]), extra[3]
    need(len(C) == 1 and C[0]["status"] == 409, f"one refused batch expected: {[c['status'] for c in C]}")
    need(S["head"] == head + 1 and S["revisions"] == revs + 1, f"sikstack wrote more than the other checkout's change: {S['head']} {S['revisions']}")
    content = base64.b64decode(get("/_fake/file?path=" + quote(path))[1]["content"]).decode()
    need(content == cloud, "sikstack's copy is not the other checkout's")
    need("changed here" in (root / path).read_text(), "the disk lost this checkout's change")
    need(base["files"][path]["sha256"] != sha(path), "base.json no longer names the unsent change")
    need(journal is None, f"a refused batch left the journal: {journal}")
elif check == "serialized":
    need(len(C) == 2 and all(c["status"] == 200 and not c["batch"]["replay"] for c in C), f"two landed batches expected: {[(c['status'], c['batch']['replay']) for c in C]}")
    heads = [r for r in R if r["path"].endswith("/head")]
    need(len(heads) == 2, f"each process asks head once: {len(heads)}")
    dj = sorted(p for p in live if p.endswith("/agenda.json"))
    need(dj == sorted(str(p.relative_to(root)) for p in (root / "works/agenda").glob("*/agenda.json")), "sikstack lacks an agenda item")
    synced()
elif check == "split":  # extra: the number of big files
    need(len(C) >= 2 and all(c["status"] == 200 for c in C), f"several landed batches expected: {[(c['status'], c.get('bytes')) for c in C]}")
    need(all(0 < c["bytes"] < 8_000_000 for c in C), f"a batch over 8,000,000 B: {[c.get('bytes') for c in C]}")
    need(len({c["batch"]["batch_id"] for c in C}) == len(C), "two batches shared a batch_id")
    need(len([p for p in live if "/topics/big-" in p]) == int(extra[0]), "a big file is missing in sikstack")
    synced()
elif check == "toobig":
    need(not C, f"a batch was sent: {[(c['status'], c.get('bytes')) for c in C]}")
    need(journal is None, f"the journal is left: {journal}")
elif check == "synced":
    synced()
elif check == "nofetch":  # extra: a path no fetch since the mark asked for
    need(not [r for r in R if r["path"].endswith("/fetch") and extra[0] in (r.get("paths") or [])], f"{extra[0]} was fetched")
elif check == "once":  # extra: the append-only paths (comma-separated), then marks each once in sikstack
    import collections
    need(journal is None and base.get("head") == S["head"], f"not settled: journal {journal}, base head {base.get('head')} vs {S['head']}")
    cloud_lines = []
    for p in extra[0].split(","):
        c = base64.b64decode(get("/_fake/file?path=" + quote(p))[1]["content"]).decode().splitlines()
        d = (root / p).read_text().splitlines()
        twice = sorted(l for l, n in collections.Counter(c).items() if n > 1)
        need(not twice, f"{p}: sikstack holds {len(twice)} line(s) twice, first {twice[:1]}")
        need(not d, f"{p}: the disk's log still holds {len(d)} line(s) once the push landed (sent lines leave the disk)")
        cloud_lines += c
    for mark in extra[1:]:
        n = sum(mark in l for l in cloud_lines)
        need(n == 1, f"{mark}: {n} line(s) in sikstack, not 1")
print("ok")
PY
}
sf_revs() { python3 - "$SFS" "$1" <<'PY'
import http.client, json, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
conn.request("GET", "/_fake/state")
print(json.loads(conn.getresponse().read())[sys.argv[2]])
PY
}
# A timed command's upper bound is judged by its cloud time as the engine spent it, timed in-process
# (tests/cloud_timed_run.py): the whole time from the cloud boundary's entry to its return (wf_cloud_boundary.cloud_run:
# the lock wait, every request, the command's own run, and every wait, backoff or write around them). The process's
# start-up, which a busy machine lengthens, is outside it (a wall clock less a start measured once crossed its limit
# under a parallel run); the whole command is held under a real 15 s.
# sf_timed <out> <command> [args]: one engine command (compact-resume: the adapter's, stdin {}); its output in <out>
# (and SF_OUT); prints "<rc> <wall ms> <cloud ms|none> <requests>". sf_within <wall ms> <cloud ms> <seconds>: the cloud
# time within <seconds> on the suite's clock (a lower bound is sf_moved's, below), the whole under 15,000 ms.
sf_timed() { local _o=$1 _t _rc; shift; _t=$(now_ms); rm -f "$SFW/net.txt"
  { if [ "$1" = compact-resume ]; then echo '{}'; fi; } | ( cd "$SF" && XDG_CONFIG_HOME="$SFX" python3 "$PLUGIN/tests/cloud_timed_run.py" "$SFW/net.txt" "$@" ) > "$_o" 2>&1; _rc=$?
  cat "$_o" >> "$SF_OUT"; echo "$_rc $(( $(now_ms) - _t )) $(cat "$SFW/net.txt" 2>/dev/null || echo none 0)"; }
sf_within() { [ "$2" != none ] && [ "$2" -le "$(sc_ms "$3")" ] && [ "$1" -lt 15000 ]; }
# A slow link's floor (a request outlived the old whole-request limit and still finished) is judged by the fake's own
# pacing, never by a wall clock less a start measured once: a load spike in that start pushed the net under the floor
# though every byte moved at the rate. The pacing never runs ahead of its rate, so load can only lengthen its span.
# sf_pmark: the fake's paced transfers so far (fake/paced.jsonl's lines), a mark for sf_moved. sf_moved <mark>
# <seconds>: "ok <ms>" when one request since <mark> kept its paced bytes moving for over <seconds> on the suite's
# clock, from its first paced byte to its last; else "too fast: ..." (the longest one, or none paced at all).
sf_pmark() { if [ -f "$SFW/fake/paced.jsonl" ]; then grep -c '' "$SFW/fake/paced.jsonl"; else echo 0; fi; }
sf_moved() { python3 - "$SFW/fake/paced.jsonl" "$1" "$(sc_ms "$2")" <<'PY'
import json, sys
from pathlib import Path
log, mark, floor = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
rows = [json.loads(l) for l in (log.read_text().splitlines() if log.exists() else [])[mark:]]
top = max(rows, key=lambda r: r["ms"], default=None)
if top is None:
    print(f"too fast: no request was paced, under the {floor} ms floor")
elif top["ms"] > floor:
    print(f"ok {top['ms']}")
else:
    print(f"too fast: the longest paced request ({top['way']} of {top['bytes']} B on {top['path']}) moved for {top['ms']} ms, not over the {floor} ms floor")
PY
}
sf_m=$(fake_mark "$SFW"); sf next >/dev/null; sf_r=$(sf_check "$sf_m" first)
[ "$sf_r" = ok ] || bad "cloud safety probe: the first sync failed -- $sf_r"
