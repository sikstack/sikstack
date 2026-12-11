# tests/smoke/15-cold.sh: the cold set. Test 34.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 34: the cold set in cloud mode, against the local fake sikstack -- link uploads every truth path (archived phases, doc versions, docs/index.json, docs/reference, the event log) and then keeps only the working set on disk; an archive's move lands and the archived folder leaves the disk, and sync then sends no delete (run 3); a lost answer on that move evicts nothing until the resend lands; a cold file the base lacks or holds at other bytes, and a folder whose .gitignore is *, stay; sync --keep cloud brings a cold file back and the next command takes it off again; the event log's lines reach sikstack once across a lost answer and a stop mid-eviction; a fresh join writes no cold path; sync never lists an evicted path; unlink restores every cold file byte-equal to sikstack's; unlink --from-disk, offline, writes back what the cache holds at sikstack's bytes, keeps each archived folder (and its phase id) with a marker naming what only sikstack holds, even after cold clear and in a clone, and each line it prints is true when followed, a later local phase included =="
co_t0=$(date +%s)
newtmp COW; COX="$COW/xdg"; COA="$COW/a"; COB="$COW/b"; CO_OUT="$COW/out.txt"; : > "$CO_OUT"
co() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$COX" python3 "$(wf_entry "$1")" "$@" ) 2>&1 | tee -a "$CO_OUT"; return "${PIPESTATUS[0]}"; }
co_install() { { mkhost "$1" \
  && git -C "$1/.sikstack" config user.email smoke@example.invalid && git -C "$1/.sikstack" config user.name smoke \
  && git -C "$1/.sikstack" add -A && git -C "$1/.sikstack" commit -q --allow-empty -m install; } > "$1.setup.txt" 2>&1 || bad "cold probe: the install of $1 failed -- $(tail -3 "$1.setup.txt")"; }
co_install "$COA"; co_install "$COB"
# A: two phases archived in local mode (one with an agent's topic), a live one, a doc version, docs/index.json, two
# docs/reference files and a local cache under docs/reference whose .gitignore is `*` (never in the truth set).
{ for p in P1 P2 P3; do ( cd "$COA" && python3 "$ENG" phase new --phase "$p" --name "Phase $p" --objective toy >/dev/null ) || exit 1; done
  mkdir -p "$COA/.sikstack/works/phases/active/P1/topics" "$COA/.sikstack/docs/versions/product" "$COA/.sikstack/docs/reference/cache"
  printf 'an agent wrote this topic\n' > "$COA/.sikstack/works/phases/active/P1/topics/note.md"
  ( cd "$COA" && python3 "$ENG" phase archive P1 --force >/dev/null ) || exit 1
  printf '# product v0002\n' > "$COA/.sikstack/docs/versions/product/v0002_cold.md"
  printf '{"docs": []}\n' > "$COA/.sikstack/docs/index.json"
  printf 'reference one\n' > "$COA/.sikstack/docs/reference/one.md"
  printf 'reference two\n' > "$COA/.sikstack/docs/reference/two.md"
  printf '*\n' > "$COA/.sikstack/docs/reference/cache/.gitignore"; printf 'a local cache\n' > "$COA/.sikstack/docs/reference/cache/blob.txt"
  git -C "$COA/.sikstack" add -A && git -C "$COA/.sikstack" commit -qm setup; } > "$COW/setup.txt" 2>&1 || bad "cold probe: the setup failed -- $(tail -3 "$COW/setup.txt")"
COK="cold-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
printf '%s\n' "$COK" > "$COW/key"; chmod 600 "$COW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$COW/fake" --port-file "$COW/port" --key-file "$COW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$COW/fake.txt" 2>&1 &
CO_PID=$!
for _ in $(seq 1 100); do [ -s "$COW/port" ] && break; sleep 0.1; done
COS="http://127.0.0.1:$(cat "$COW/port" 2>/dev/null)"; COU="$COS/projects/proj-1"
# co_snap <workflow dir> <out>: {rel: sha256} of every file under works/ and docs/ (the generated ones included).
co_snap() { python3 - "$1" "$2" <<'PY'
import hashlib, json, os, sys
root, out = sys.argv[1], sys.argv[2]
snap = {}
for top in ("works", "docs"):
    for d, _dirs, files in os.walk(os.path.join(root, top)):
        for f in files:
            p = os.path.join(d, f)
            snap[os.path.relpath(p, root)] = hashlib.sha256(open(p, "rb").read()).hexdigest()
json.dump(snap, open(out, "w"), indent=1, sort_keys=True)
PY
}
# co_check <workflow dir> <mark> <check> [args]: one named assertion over the fake's requests since <mark>, its records,
# the checkout's base.json and journal, and its disk.
co_check() { python3 - "$COW/fake/requests.jsonl" "$COS" "$@" <<'PY'
import base64, collections, hashlib, http.client, json, sys
from pathlib import Path
from urllib.parse import urlparse, quote
log, server, root, mark, check, extra = sys.argv[1], sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]), sys.argv[5], sys.argv[6:]
R = [json.loads(l) for l in (Path(log).read_text().splitlines() if Path(log).exists() else [])[mark:]]
C = [r for r in R if r["path"].endswith("/commit")]
ops = [op for c in C for op in c["batch"]["ops"]]
u = urlparse(server)
def get(path):
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    conn.request("GET", path)
    resp = conn.getresponse()
    return resp.status, json.loads(resp.read())
S = get("/_fake/state")[1]
live = {p: f for p, f in S["files"].items() if not f["deleted"]}
hi = root / ".hi2vi"
base = json.loads((hi / "base.json").read_text()) if (hi / "base.json").exists() else {}
journal = json.loads((hi / "journal.json").read_text()) if (hi / "journal.json").exists() else None
EV = "works/events.jsonl"
def cold(p):
    return p.startswith(("works/phases/archived/", "docs/versions/", "docs/reference/")) or p in ("docs/index.json", EV)
def cloud(p):
    return base64.b64decode(get("/_fake/file?path=" + quote(p))[1]["content"])
def sha(b):
    return hashlib.sha256(b).hexdigest()
def need(cond, why):
    if not cond:
        print(why)
        sys.exit(1)
def thin():
    """The disk holds the working set only: every cold file sikstack holds is off the disk and in the base at
    sikstack's sha; every working file equals sikstack's; the event log on disk holds nothing sikstack holds."""
    need(journal is None, f"the journal is left: {journal}")
    need(base.get("head") == S["head"], f"base head {base.get('head')} != sikstack head {S['head']}")
    need(set(base["files"]) == set(live), f"base and sikstack hold different paths: {sorted(set(base['files']) ^ set(live))[:4]}")
    for p, f in live.items():
        if p == EV:
            here = (root / p).read_bytes() if (root / p).exists() else b""
            need(here == b"", f"the event log on disk is not thin: {here[:80]!r}")
            need(base["files"][p]["rev"] == f["rev"], "the event log's rev is not the base's")
        elif cold(p):
            need(not (root / p).exists(), f"{p}: a cold file sikstack holds is still on disk")
            need(base["files"][p]["sha256"] == f["sha256"] and base["files"][p]["rev"] == f["rev"], f"{p}: base and sikstack disagree")
        else:
            need((root / p).is_file() and sha((root / p).read_bytes()) == f["sha256"] and base["files"][p]["rev"] == f["rev"],
                 f"{p}: base, disk and sikstack disagree")
if check == "uploaded":  # extra: the snapshot before the link
    before = json.load(open(extra[0]))
    truth_cold = sorted(p for p in before if cold(p) and p != EV and "/cache/" not in p)
    need(len(truth_cold) >= 7, f"the setup made too few cold files: {truth_cold}")
    need(C and all(c["status"] == 200 for c in C) and all(op["op"] in ("put", "append") for op in ops), "the upload did not land as adds")
    for p in truth_cold:
        need(p in live and live[p]["sha256"] == before[p], f"{p}: not uploaded at its bytes")
    need(EV in live and cloud(EV) and sha(cloud(EV)) == before[EV], "the event log was not uploaded whole")
    need("docs/reference/cache/blob.txt" not in live and "docs/reference/cache/.gitignore" not in live, "a .gitignore * cache reached sikstack")
    after = {str(p.relative_to(root)) for top in ("works", "docs") for p in (root / top).rglob("*") if p.is_file()}
    need(after == set(before) - set(truth_cold), f"the disk is not the working set: gone {sorted(set(before) - after - set(truth_cold))[:3]}, left {sorted(after & set(truth_cold))[:3]}")
    need((root / "docs/reference/cache/blob.txt").read_text() == "a local cache\n", "the .gitignore * cache was touched")
    thin()
elif check == "run3":  # the archive's move landed, nothing deleted in sikstack, the archived folder off the disk
    need(not [op for op in ops if op["op"] == "delete"], f"a delete was sent: {[op['path'] for op in ops if op['op'] == 'delete']}")
    arch = [p for p in live if p.startswith("works/phases/archived/") and "_P2_" in p]
    need(len(arch) >= 3 and not [p for p in live if p.startswith("works/phases/active/P2/")], f"sikstack does not hold P2 archived: {arch}")
    need(len([p for p in live if p.startswith("works/phases/archived/") and "_P1_" in p and p.endswith("/topics/note.md")]) == 1, "P1's archived topic left sikstack")
    need(not list((root / "works/phases").glob("archived/*_P2_*")), "the archived P2 folder is still on disk")
    thin()
elif check == "held":  # extra: the phase; a lost answer: its archived folder still here, sikstack still holds it active
    need(journal is not None and journal.get("state") == "pushing", f"the journal does not hold the push: {journal}")
    need(list((root / "works/phases").glob(f"archived/*_{extra[0]}_*/phase.json")), f"the archived {extra[0]} left the disk before its push landed")
    need(not [p for p in base["files"] if p.startswith("works/phases/archived/") and f"_{extra[0]}_" in p], "the base names the archive before it landed")
elif check == "landed":  # extra: the phase
    need(not list((root / "works/phases").glob(f"archived/*_{extra[0]}_*")), f"the archived {extra[0]} is still on disk after its push landed")
    need([p for p in live if p.startswith("works/phases/archived/") and f"_{extra[0]}_" in p], f"sikstack lacks the archived {extra[0]}")
    need(not [op for op in ops if op["op"] == "delete"], "a delete was sent")
    thin()
elif check == "once":  # extra: a file of lines that must be in sikstack's log exactly once each
    need(journal is None, f"the journal is left: {journal}")
    log_lines = cloud(EV).decode().splitlines()
    twice = sorted(l for l, n in collections.Counter(log_lines).items() if n > 1)
    need(not twice, f"sikstack holds {len(twice)} line(s) twice, first {twice[:1]}")
    for line in Path(extra[0]).read_text().splitlines():
        need(log_lines.count(line) == 1, f"a line is in sikstack {log_lines.count(line)} time(s): {line[:80]}")
    thin()
elif check == "joined":  # a fresh join: the working set only on disk; its one cold read is the archived phase.json files
    # the agenda's link holders need (the rebuild after the pull), and those land in .sikstack/cache/, never on disk
    import re
    fetched = [p for r in R if r["path"].endswith("/fetch") for p in r.get("paths") or []]
    stray = [p for p in fetched if cold(p) and not re.fullmatch(r"works/phases/archived/[^/]+/phase\.json", p)]
    need(fetched and not stray, f"the join fetched a cold path beyond the link holders: {stray[:3]}")
    need(all((root / "cache" / p).is_file() for p in fetched if cold(p)), "a link holder's read did not land in .sikstack/cache/")
    on_disk = [str(p.relative_to(root)) for top in ("works", "docs") for p in (root / top).rglob("*") if p.is_file()]
    need(not [p for p in on_disk if cold(p) and p != EV], f"a cold path is on the joined disk: {[p for p in on_disk if cold(p)][:3]}")
    need(not C, "the join sent a batch")
    thin()
elif check == "restored":  # every cold file sikstack holds is on disk at its bytes; the event log is sikstack's whole log
    need(not hi.exists(), ".hi2vi/ is left after unlink")
    n = 0
    for p, f in live.items():
        if cold(p):
            need((root / p).is_file() and (root / p).read_bytes() == cloud(p), f"{p}: not restored byte-equal to sikstack's copy")
            n += p != EV
    need(n >= 8, f"too few cold files restored: {n}")
    print(f"ok {n}")
    sys.exit(0)
print("ok")
PY
}
# (a) link uploads everything, then thins the disk to the working set (C4); the .gitignore * cache stays (C3).
co_snap "$COA/.sikstack" "$COW/before.json"
co_m=$(fake_mark "$COW"); printf '%s\n' "$COK" | co "$COA" link "$COU" --paste-key > "$COW/a.txt"; co_rc=$?; co_r=$(co_check "$COA/.sikstack" "$co_m" uploaded "$COW/before.json")
co_nb=$(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))))' "$COW/before.json"); co_snap "$COA/.sikstack" "$COW/after.json"
co_na=$(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))))' "$COW/after.json")
co_dirty=$(git -C "$COA/.sikstack" status --porcelain | awk '{print $2}' | grep -vE '^(works/events\.jsonl|works/phases/archived/|docs/versions/|docs/index\.json|docs/reference/)' | head -3)
[ "$co_rc" = 0 ] && [ "$co_r" = ok ] && grep -q '^cold: [0-9]* file(s) .* are kept in sikstack only' "$COW/a.txt" && [ -z "$co_dirty" ] \
  && ok "link uploads every truth path (an archived phase with its agent topic, a doc version, docs/index.json, docs/reference, the whole event log; never the .gitignore * cache), then keeps only the working set on disk ($co_nb files before, $co_na after; the event log empty), and the workflow repo's only changes are the evicted cold paths" \
  || bad "the link's upload and thinning wrong -- rc=$co_rc $co_r / $(tail -3 "$COW/a.txt") / dirty: $co_dirty"
# (b) run 3: archive in a linked checkout, then (as the plan's run did by hand) any archived folder still on disk
# moved out, then sync. No delete may reach sikstack, and the archived phase stays live there (C1).
co_m=$(fake_mark "$COW"); co "$COA" phase archive P2 --force > "$COW/b.txt"; co_rc=$?
for d in "$COA"/.sikstack/works/phases/archived/*_P2_*; do [ -d "$d" ] && mv "$d" "$COW/hand-evicted-$(basename "$d")"; done
co "$COA" sync > "$COW/b2.txt"; co_rc2=$?; co "$COA" sync --status > "$COW/b3.txt"; co_r=$(co_check "$COA/.sikstack" "$co_m" run3)
[ "$co_rc" = 0 ] && [ "$co_rc2" = 0 ] && [ "$co_r" = ok ] && grep -q '^in sync: ' "$COW/b2.txt" && grep -qE ' here=0 differ=0 ' "$COW/b3.txt" \
  && ok "run 3: phase archive's move lands as move ops and the archived folder leaves the disk; sync then sends no delete, sikstack still holds every archived file, and sync and sync --status list nothing" \
  || bad "run 3 still loses the archive -- rc=$co_rc/$co_rc2 $co_r / $(head -3 "$COW/b2.txt") / $(cat "$COW/b3.txt")"
# (c) a lost answer on the commit that carries the archive move: nothing is evicted until the resend lands (C2).
fake_post "$COS" /_fake/control '{"commit": "drop-before"}'; co_m=$(fake_mark "$COW"); co "$COA" phase archive P3 --force > "$COW/c.txt"; co_rc=$?
co_r=$(co_check "$COA/.sikstack" "$co_m" held P3)
co_m=$(fake_mark "$COW"); co "$COA" next > "$COW/c2.txt"; co_rc2=$?; co_r2=$(co_check "$COA/.sikstack" "$co_m" landed P3)
[ "$co_rc" = 1 ] && [ "$co_r" = ok ] && [ "$co_rc2" = 0 ] && [ "$co_r2" = ok ] \
  && ok "a lost answer on the archive's commit: the archived folder stays on disk and the base does not name it; the next command resends, it lands, and only then the folder leaves the disk" \
  || bad "eviction ran before the archive's push landed -- rc=$co_rc/$co_rc2 $co_r / $co_r2 / $(tail -1 "$COW/c.txt")"
# (d) sync --keep cloud brings a cold file back; the next command takes it off again. Changed here, or new here, a
# cold file stays through an eviction (the base's sha differs, or the base lacks it); the next command sends both
# and then takes them off (C3).
co_ref=docs/reference/one.md
co "$COA" sync --keep cloud "$co_ref" > "$COW/d.txt"; co_rc=$?; [ -f "$COA/.sikstack/$co_ref" ]; co_back=$?
co "$COA" next >/dev/null; co_rc2=$?; [ -f "$COA/.sikstack/$co_ref" ]; co_gone=$?
co "$COA" sync --keep cloud "$co_ref" >/dev/null; printf 'changed here\n' >> "$COA/.sikstack/$co_ref"
printf 'new here\n' > "$COA/.sikstack/docs/reference/new.md"
co_ev=$( cd "$COA" && XDG_CONFIG_HOME="$COX" python3 - <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("workflow_engine", os.environ["ENG"])
mod = importlib.util.module_from_spec(spec)
sys.modules["workflow_engine"] = mod
spec.loader.exec_module(mod)
cloud = sys.modules["wf_cloud_session"]
session = cloud.CloudSession(["probe"])
session.cloud_head = session.base["head"]  # the base at head, no journal: the eviction's own rules decide
print(session.evict())
PY
)
[ -f "$COA/.sikstack/$co_ref" ] && [ -f "$COA/.sikstack/docs/reference/new.md" ]; co_kept=$?
co_m=$(fake_mark "$COW"); co "$COA" next >/dev/null; co_rc3=$?; co_r=$(co_check "$COA/.sikstack" "$co_m" landed P3)
[ "$co_rc" = 0 ] && [ "$co_back" = 0 ] && [ "$co_rc2" = 0 ] && [ "$co_gone" = 1 ] && [ "$co_ev" = 0 ] && [ "$co_kept" = 0 ] \
  && [ "$co_rc3" = 0 ] && [ "$co_r" = ok ] && [ ! -e "$COA/.sikstack/docs/reference/new.md" ] && [ -f "$COA/.sikstack/docs/reference/cache/blob.txt" ] \
  && ok "sync --keep cloud brings a cold file back and the next command takes it off again; an eviction leaves a cold file changed here and one sikstack lacks (and the .gitignore * cache); the next command sends both, then takes them off" \
  || bad "the eviction took an unsynced cold file or kept a synced one -- rc=$co_rc/$co_rc2/$co_rc3 back=$co_back gone=$co_gone evicted=$co_ev kept=$co_kept $co_r"
# (e) the event log after eviction: lines appended across a lost answer and a stop mid-eviction reach sikstack once (C7).
co "$COA" agenda-add --title first --author person:smoke >/dev/null; co_rc=$?
fake_post "$COS" /_fake/control '{"commit": "drop-after"}'; co "$COA" agenda-add --title lost --author person:smoke > "$COW/e.txt"; co_rc2=$?
cp "$COA/.sikstack/works/events.jsonl" "$COW/pending.txt"; co_np=$(grep -c '' "$COW/pending.txt")
( cd "$COA" && XDG_CONFIG_HOME="$COX" python3 - agenda-add --title killed --author person:smoke <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("workflow_engine", os.environ["ENG"])
mod = importlib.util.module_from_spec(spec)
sys.modules["workflow_engine"] = mod
spec.loader.exec_module(mod)
cloud = sys.modules["wf_cloud"]
real = cloud._cloud_write_bytes
def write(path, data):  # the eviction's rewrite of the log lands, then the process dies before base.json
    real(path, data)
    if str(path).endswith("/works/events.jsonl"):
        os._exit(9)
for part in [m for n, m in list(sys.modules.items()) if n.startswith("wf_cloud")]:
    if "_cloud_write_bytes" in vars(part):  # every cloud part's own binding (each part takes its own at import)
        part._cloud_write_bytes = write
sys.exit(mod.main(sys.argv[1:]))
PY
) >> "$CO_OUT" 2>&1; co_rc3=$?
co_m=$(fake_mark "$COW"); co "$COA" agenda-add --title after --author person:smoke >/dev/null; co_rc4=$?; co_r=$(co_check "$COA/.sikstack" "$co_m" once "$COW/pending.txt")
[ "$co_rc" = 0 ] && [ "$co_rc2" = 1 ] && [ "$co_np" -ge 1 ] && [ "$co_rc3" = 9 ] && [ "$co_rc4" = 0 ] && [ "$co_r" = ok ] \
  && ok "event lines appended after eviction reach sikstack once: a lost answer keeps them on disk until the resend lands, a stop between the log's rewrite and base.json re-sends nothing, and the disk's log is empty after ($co_np pending line(s) checked)" \
  || bad "the event log lost or doubled a line across eviction -- rc=$co_rc/$co_rc2/$co_rc3/$co_rc4 pending=$co_np $co_r"
# (f) a fresh join takes the working set only (C5); sync lists nothing there.
co_m=$(fake_mark "$COW"); printf '%s\n' "$COK" | co "$COB" link "$COU" --paste-key > "$COW/f.txt"; co_rc=$?; co_r=$(co_check "$COB/.sikstack" "$co_m" joined)
co "$COB" sync > "$COW/f2.txt"; co_rc2=$?; co "$COB" sync --status > "$COW/f3.txt"
[ "$co_rc" = 0 ] && [ "$co_r" = ok ] && grep -q "^linked: joined sikstack's workspace" "$COW/f.txt" && [ -f "$COB/.sikstack/docs/current/product.md" ] \
  && [ "$co_rc2" = 0 ] && grep -qE ' here=0 differ=0 ' "$COW/f3.txt" \
  && ok "a fresh join writes no cold path to disk (the working set only; the archived phase.json files the agenda's links need are read into .sikstack/cache/), and sync and sync --status there list nothing" \
  || bad "the fresh join pulled the cold set -- rc=$co_rc/$co_rc2 $co_r / $(tail -2 "$COW/f.txt") / $(cat "$COW/f3.txt")"
# (g) unlink restores every cold file byte-equal to sikstack's (C6). First a change in sikstack after B's join.
co "$COA" agenda-add --title "after the join" --author person:smoke >/dev/null
co "$COA" unlink > "$COW/g.txt"; co_rc=$?; co_r=$(co_check "$COA/.sikstack" 0 restored)
( cd "$COA" && python3 "$ENG" check --no-rebuild ) > "$COW/g2.txt" 2>&1; co_rc2=$?
[ "$co_rc" = 0 ] && [ "${co_r%% *}" = ok ] && grep -q '^restored [0-9]* cold file(s) from sikstack' "$COW/g.txt" && [ "$co_rc2" = 0 ] \
  && ok "unlink restores every cold file byte-equal to sikstack's copy (${co_r#ok } files) and its whole event log, and the tree validates" \
  || bad "unlink did not restore the cold set -- rc=$co_rc/$co_rc2 $co_r / $(head -3 "$COW/g.txt") / $(tail -2 "$COW/g2.txt")"
# co_fromdisk <workflow dir> <its --from-disk output> <mark> <cache|cleared>: what unlink --from-disk left and printed.
# No request since the mark; every cold file sikstack holds is either back on disk at sikstack's bytes (only from the
# checkout's cache: with `cache`, exactly the archived phase.json files, one per archived folder; with `cleared`,
# none) or absent and still live in sikstack; an archived folder with a file absent holds HELD_IN_SIKSTACK.md naming
# exactly those files and its phase id, and no other folder holds one; each line printed states those counts; no
# line names link (a re-link is no way back); the last line's commit command is printed for the caller to follow.
co_fromdisk() { python3 - "$COW/fake/requests.jsonl" "$COS" "$@" <<'PY'
import base64, collections, http.client, json, re, sys
from pathlib import Path
from urllib.parse import urlparse, quote
log, server, root, out, mark, mode = sys.argv[1], sys.argv[2], Path(sys.argv[3]), sys.argv[4], int(sys.argv[5]), sys.argv[6]
u = urlparse(server)
def get(path):
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    conn.request("GET", path)
    return json.loads(conn.getresponse().read())
def need(cond, why):
    if not cond:
        print(why)
        sys.exit(1)
R = (Path(log).read_text().splitlines() if Path(log).exists() else [])[mark:]
need(not R, f"{len(R)} request(s) since the mark, first {R[:1]}")
live = {p: f for p, f in get("/_fake/state")["files"].items() if not f["deleted"]}
ARCH, TOPS = "works/phases/archived/", ("works/phases/archived/", "docs/versions/", "docs/reference/")
cold = sorted(p for p in live if p.startswith(TOPS) or p == "docs/index.json")
back = [p for p in cold if (root / p).is_file()]
miss = [p for p in cold if not (root / p).is_file()]
for p in back:
    need((root / p).read_bytes() == base64.b64decode(get("/_fake/file?path=" + quote(p))["content"]), f"{p}: not sikstack's bytes")
folders = sorted({p[len(ARCH):].split("/", 1)[0] for p in cold if p.startswith(ARCH)})
if mode == "cache":
    need(len(folders) >= 3 and back == [f"{ARCH}{n}/phase.json" for n in folders], f"not every archived phase.json came back from the cache: {back}")
else:
    need(not back, f"a cold file came back with the cache cleared: {back[:3]}")
need(len(miss) >= 5, f"too few cold files left in sikstack only: {miss}")
def counts(ps):
    c = collections.Counter(next((t for t in TOPS if p.startswith(t)), p) for p in ps)
    return ", ".join(f"{t} {n}" for t, n in sorted(c.items()))
lines = Path(out).read_text().splitlines()
marked = 0
for name in folders:
    gone = sorted(p[len(ARCH) + len(name) + 1:] for p in miss if p.startswith(f"{ARCH}{name}/"))
    marker = root / ARCH / name / "HELD_IN_SIKSTACK.md"
    if not gone:
        need(not marker.exists(), f"{name}: a marker in a folder with nothing missing")
        continue
    need(marker.is_file(), f"{name}: no HELD_IN_SIKSTACK.md, {len(gone)} file(s) missing")
    text = marker.read_text()
    listed = sorted(l[2:].strip("`") for l in text.splitlines() if l.startswith("- "))
    pid = re.search(r"_(P[0-9]+(?:-[0-9a-z]{2})?)_", name).group(1)
    need(listed == gone and pid in text, f"{name}: the marker lists {listed[:3]}, missing {gone[:3]}, or lacks {pid}")
    marked += 1
want = [f"cannot restore offline: {len(miss)} cold file(s) held only in sikstack ({counts(miss)}); they stay there",
        f"kept {marked} archived phase folder(s) with HELD_IN_SIKSTACK.md naming the files held only in sikstack, so "
        "their phase ids are never minted again"]
if back:
    want.append(f"restored {len(back)} cold file(s) from this checkout's cache, at sikstack's bytes ({counts(back)})")
for w in want:
    need([l for l in lines if l.startswith(w)], f"no line starting {w!r}: {lines}")
need(not [l for l in lines if l.startswith("restored ")] or back, "a restored line with nothing restored")
need(not [l for l in lines if re.search(r"\blink\b", l)], f"a line names link: {[l for l in lines if re.search(r'link', l)]}")
first = re.fullmatch(r"unlinked from the disk, offline: changes made in sikstack after r([0-9]+) are not on this disk", lines[0])
need(first is not None, f"the first line: {lines[0]}")
later = [p for p, f in live.items() if f["rev"] > int(first.group(1)) and not p.startswith(TOPS) and p != "works/events.jsonl"]
need(mode == "cleared" or later, f"no change in sikstack after r{first.group(1)} to check the first line against")
for p in later:
    need(not (root / p).is_file() or (root / p).read_bytes() != base64.b64decode(get("/_fake/file?path=" + quote(p))["content"]),
         f"{p}: changed in sikstack after r{first.group(1)}, and on this disk at those bytes")
if "cannot restore offline: works/events.jsonl holds only the lines never sent; the sent ones are in sikstack" in lines:
    sent = set(base64.b64decode(get("/_fake/file?path=works/events.jsonl")["content"]).decode().splitlines())
    here = (root / "works/events.jsonl").read_text().splitlines() if (root / "works/events.jsonl").exists() else []
    need(sent and not sent & set(here), "the event log line is not true: a sent line is on disk, or sikstack holds none")
hint = re.fullmatch(r"local mode: the files on disk are the truth again; commit them \((git -C \S+ add -A && git -C \S+ commit)\)", lines[-1])
need(hint is not None, f"the last line is not the commit line: {lines[-1]}")
print(f"ok {len(back)} {len(miss)} {marked} {hint.group(1)}")
PY
}
# co_follow <host> <co_fromdisk's ok line>: follow the commit line exactly as printed (a message added); the
# workflow repo is then clean.
co_follow() { local hint="${2#ok * * * }"; [ "${2%% *}" = ok ] && ( cd "$1" && eval "$hint -qm 'local mode again'" ) >> "$CO_OUT" 2>&1 \
  && [ -z "$(git -C "$1/.sikstack" status --porcelain --untracked-files=all)" ]; }
# (h) unlink --from-disk, offline, with the cache as the join and its reads left it: every cached archived phase.json
# goes back to its own path, so the archived ids stay spent and their links count; each line it prints is true when
# followed; a later local phase leaves every line true.
fake_post "$COS" /_fake/control '{"offline": true}'; co_m=$(fake_mark "$COW"); co "$COB" unlink --from-disk > "$COW/h.txt"; co_rc=$?; fake_post "$COS" /_fake/control '{"offline": false}'
co_r=$(co_fromdisk "$COB/.sikstack" "$COW/h.txt" "$co_m" cache); co_follow "$COB" "$co_r"; co_rc2=$?
( cd "$COB" && python3 "$ENG" check ) > "$COW/h2.txt" 2>&1; co_rc3=$?
( cd "$COB" && python3 "$ENG" phase new --name Four --objective toy ) > "$COW/h3.txt" 2>&1; co_rc4=$?
co_miss=$(cd "$COB/.sikstack" && ls -d works/phases/archived/*_P1_* | head -1)
co_m=$(fake_mark "$COW"); ( cd "$COB" && python3 "$ENG" cold fetch "$co_miss/phase.md" ) > "$COW/h4.txt" 2>&1; co_rc5=$?
co_r2=$(co_fromdisk "$COB/.sikstack" "$COW/h.txt" "$co_m" cache)
[ "$co_rc" = 0 ] && [ "${co_r%% *}" = ok ] && [ "$co_rc2" = 0 ] && [ "$co_rc3" = 0 ] \
  && grep -q '^warning: 3 archived phase folder(s) hold HELD_IN_SIKSTACK.md' "$COW/h2.txt" \
  && [ "$co_rc4" = 0 ] && grep -qE '^created phase P4-[0-9a-z]{2}' "$COW/h3.txt" \
  && [ "$co_rc5" = 1 ] && grep -q 'not on disk (local mode reads only this disk' "$COW/h4.txt" && [ "${co_r2%% *}" = ok ] \
  && ok "unlink --from-disk offline (the cache as the join left it) sends nothing, writes each archived phase.json back from the cache at sikstack's bytes, keeps HELD_IN_SIKSTACK.md in each archived folder naming exactly the files only sikstack holds, and names no re-link; its commit line, followed, leaves the workflow repo clean, check passes with one warning, phase new mints P4 (P1-P3 are archived), and after that the cold files are still in sikstack only and cold fetch asks nothing ($co_r)" \
  || bad "unlink --from-disk left a broken local workspace -- rc=$co_rc/$co_rc2/$co_rc3/$co_rc4/$co_rc5 [$co_r] [$co_r2] / $(tr '\n' '|' < "$COW/h.txt") / $(tail -2 "$COW/h2.txt" | tr '\n' '|') / $(head -1 "$COW/h3.txt") / $(cat "$COW/h4.txt")"
# (i) the same with the cache cleared first: nothing comes back, each archived folder stays by the base's name with
# only its marker, and a clone of the committed workflow repo never mints an archived number either.
COC="$COW/c"; co_install "$COC"
printf '%s\n' "$COK" | co "$COC" link "$COU" --paste-key > "$COW/i.txt"; co_rc=$?; co "$COC" cold clear >> "$COW/i.txt"
fake_post "$COS" /_fake/control '{"offline": true}'; co_m=$(fake_mark "$COW"); co "$COC" unlink --from-disk > "$COW/i2.txt"; co_rc2=$?; fake_post "$COS" /_fake/control '{"offline": false}'
co_r=$(co_fromdisk "$COC/.sikstack" "$COW/i2.txt" "$co_m" cleared); co_follow "$COC" "$co_r"; co_rc3=$?
co_held=$(find "$COC/.sikstack/works/phases/archived" -type f | sed 's|.*/||' | sort | uniq -c | awk '{print $1 " " $2}' | tr '\n' ',')
co_cl="$COW/clone"; { mkdir -p "$co_cl" && git -C "$co_cl" init -q && git -C "$co_cl" commit -q --allow-empty -m start \
  && git clone -q "$COC/.sikstack" "$co_cl/.sikstack"; } >> "$CO_OUT" 2>&1
( cd "$co_cl" && python3 "$ENG" phase new --name Four --objective toy ) > "$COW/i3.txt" 2>&1; co_rc4=$?
( cd "$COC" && python3 "$ENG" phase new --name Four --objective toy ) > "$COW/i4.txt" 2>&1; co_rc5=$?
co_m=$(fake_mark "$COW"); ( cd "$COC" && python3 "$ENG" cold fetch 1 ) > "$COW/i5.txt" 2>&1; co_rc6=$?; co_m2=$(fake_mark "$COW")
[ "$co_rc" = 0 ] && [ "$co_rc2" = 0 ] && [ "${co_r%% *}" = ok ] && [ "$co_rc3" = 0 ] && [ "$co_held" = "3 HELD_IN_SIKSTACK.md," ] \
  && [ "$co_rc4" = 0 ] && grep -qE '^created phase P4-[0-9a-z]{2}' "$COW/i3.txt" && [ "$co_rc5" = 0 ] && grep -qE '^created phase P4-[0-9a-z]{2}' "$COW/i4.txt" \
  && [ "$co_rc6" = 0 ] && [ "$co_m" = "$co_m2" ] && grep -qE '/works/phases/archived/[^/]+_P1_[^/]+$' "$COW/i5.txt" \
  && grep -q '^cold fetch: on disk with only HELD_IN_SIKSTACK.md: unlink --from-disk left the files it names in sikstack only' "$COW/i5.txt" \
  && ok "unlink --from-disk offline after cold clear writes no record it does not hold, keeps each archived folder by the base's name with only HELD_IN_SIKSTACK.md in it, and phase new mints P4 there and in a clone of the committed workflow repo; cold fetch 1 there prints the kept folder and says only its note is on disk, asking nothing ($co_r)" \
  || bad "an archived id is not spent after cold clear and unlink --from-disk -- rc=$co_rc/$co_rc2/$co_rc3/$co_rc4/$co_rc5/$co_rc6 held=$co_held $(tr '\n' '|' < "$COW/i5.txt") [$co_r] / $(tr '\n' '|' < "$COW/i2.txt") / $(head -2 "$COW/i3.txt") / $(head -2 "$COW/i4.txt")"
if grep -rqF "$COK" "$COA" "$COB" "$COC" "$CO_OUT" "$COW/fake" 2>/dev/null; then bad "the workspace key leaked into a tree, the output or the request log"; fi
kill "$CO_PID" 2>/dev/null; wait "$CO_PID" 2>/dev/null
echo "cold test runtime: $(( $(date +%s) - co_t0 ))s"
