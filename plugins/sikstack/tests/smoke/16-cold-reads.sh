# tests/smoke/16-cold-reads.sh: cold reads and `sikstack cold`. Test 35.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 35: the cold reads in cloud mode, against the local fake sikstack -- with every archived phase, doc version and the event log evicted, agenda and agenda-show still count an archived phase's link; section and phase scope of an evicted phase print what they did on disk; the next phase number is never an evicted one's; agenda-delete rewrites an evicted phase.json in sikstack and leaves it off the disk; meter reads the whole log; cold fetch / status / clear / search work, a tampered cached copy is fetched again, and cold search finds the same line in local mode; after unlink --from-disk, agenda and agenda-show print what a full unlink prints =="
cr_t0=$(date +%s)
newtmp CRW; CRX="$CRW/xdg"; CRH="$CRW/h"; CR_OUT="$CRW/out.txt"; : > "$CR_OUT"; CRS_=""
cr() { ( cd "$CRH" && XDG_CONFIG_HOME="$CRX" python3 "$(wf_entry "$1")" "$@" ) 2>&1 | tee -a "$CR_OUT"; return "${PIPESTATUS[0]}"; }
CRA="$CRH/.sikstack"
# Local mode: A1 linked by P1 and A2 by P2, both archived (P2, the highest number, with a slice, its result.md, a
# topic and the meter's events); two versions of a doc, docs/index.json, a docs/reference file and a .gitignore * cache.
{ mkhost "$CRH" && git -C "$CRA" config user.email smoke@example.invalid && git -C "$CRA" config user.name smoke \
  && cr agenda-add --id A1-aa --title "kept item" --author person:smoke && cr agenda-add --id A2-bb --title "item to delete" --author person:smoke \
  && cr phase new --phase P1 --name "Phase one" --objective first --agenda A1-aa && cr phase archive P1 --force \
  && cr phase new --phase P2 --name "Phase two" --objective second --agenda A2-bb \
  && cr slice new --phase P2 --slice P2.S1 --name probe --kind implementation --risk low \
  && mkdir -p "$CRA/works/phases/active/P2/topics" "$CRA/docs/versions/product" "$CRA/docs/reference/cache" \
  && printf '# P2.S1\n\n- status: done\n- summary: probe\n\nThe quick COLD fox jumped over the archived dog.\n' > "$CRA/works/phases/active/P2/slices/P2.S1/result.md" \
  && printf '# a topic\n\n## One\n\nan agent wrote this\n' > "$CRA/works/phases/active/P2/topics/note.md" \
  && python3 - "$CRA" "$CRW/projects/-fixture" <<'PY'
import json, os, sys
root, proj = sys.argv[1], sys.argv[2]
with open(os.path.join(root, "works", "events.jsonl"), "a") as f:
    for ts, old, new in (("2026-01-01T10:00:00+00:00", "todo", "in_progress"), ("2026-01-01T11:00:00+00:00", "in_progress", "done")):
        f.write(json.dumps({"ts": ts, "type": "slice_status_changed", "slice": "P2.S1", "old_status": old, "new_status": new}) + "\n")
os.makedirs(proj)
rows = [{"type": "user", "timestamp": "2026-01-01T10:29:00.000Z", "message": {"role": "user", "content": "go"}},
        {"type": "assistant", "timestamp": "2026-01-01T10:30:00.000Z", "message": {"id": "m1", "model": "claude-opus-5-5", "content": [],
         "stop_reason": "end_turn", "usage": {"input_tokens": 10, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "output_tokens": 50}}}]
open(os.path.join(proj, "sess1.jsonl"), "w").write("".join(json.dumps(r) + "\n" for r in rows))
PY
  } > "$CRW/setup.txt" 2>&1 && cr phase archive P2 --force > "$CRW/setup2.txt" 2>&1 \
  && { printf '# product v0001\n' > "$CRA/docs/versions/product/v0001_first.md"; printf '# product v0002 cold\n' > "$CRA/docs/versions/product/v0002_cold.md"
       printf '{"docs": {"product": {"latest": "v0002_cold", "current_path": "docs/current/product.md", "versions": [{"id": "v0001_first", "path": "docs/versions/product/v0001_first.md"}, {"id": "v0002_cold", "path": "docs/versions/product/v0002_cold.md"}]}}}\n' > "$CRA/docs/index.json"
       printf 'reference one\n' > "$CRA/docs/reference/one.md"; printf '*\n' > "$CRA/docs/reference/cache/.gitignore"; printf 'a local cache\n' > "$CRA/docs/reference/cache/blob.txt"; } \
  || bad "cold reads probe: the setup failed -- $(tail -3 "$CRW/setup.txt") $(cat "$CRW/setup2.txt" 2>/dev/null)"
# cr_reads <tag>: the reads C1 and C2 compare, each command's output and exit in <tag>.<n>.txt.
cr_reads() { local i=0 c; for c in "agenda" "agenda-show A1" "agenda-show A2" "section P2" "section P2 Objective" "section P2 --topic note" "section P1 Now" "phase scope P2" "check --no-rebuild"; do
  i=$((i + 1)); # shellcheck disable=SC2086
  cr $c > "$CRW/$1.$i.txt"; echo "exit=$?" >> "$CRW/$1.$i.txt"; done; }
cr_same() { local i bad=""; for i in 1 2 3 4 5 6 7 8 9; do cmp -s "$CRW/$1.$i.txt" "$CRW/$2.$i.txt" || bad="$bad [$i: $(diff "$CRW/$1.$i.txt" "$CRW/$2.$i.txt" | head -4 | tr '\n' ' ')]"; done; printf '%s' "$bad"; }
cr_reads local
cr meter --phase P2 --json --transcripts "$CRW/projects/-fixture" > "$CRW/meter.local.json"; cr_mrc=$?
cr cold search "quick cold fox" > "$CRW/search.local.txt"; cr_src=$?
git -C "$CRA" add -A >/dev/null 2>&1; git -C "$CRA" commit -qm setup >/dev/null 2>&1
[ "$(grep -c '(1 of 1 phase done)' "$CRW/local.1.txt")" = 2 ] || bad "cold reads probe: the local agenda does not count both archived links -- $(head -5 "$CRW/local.1.txt")"
[ "$cr_mrc" = 0 ] && [ "$cr_src" = 0 ] && grep -q 'result.md:6: \[P2\] The quick COLD fox' "$CRW/search.local.txt" \
  && ok "cold search in local mode scans the disk by sikstack's rules: an archived result.md's line, its path, line and phase ($(head -1 "$CRW/search.local.txt" | cut -c1-60)...)" \
  || bad "cold search in local mode wrong -- rc=$cr_mrc/$cr_src $(cat "$CRW/search.local.txt")"
# The link: everything goes up, then the cold set leaves the disk.
CRK="cold-reads-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
printf '%s\n' "$CRK" > "$CRW/key"; chmod 600 "$CRW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$CRW/fake" --port-file "$CRW/port" --key-file "$CRW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$CRW/fake.txt" 2>&1 &
CR_PID=$!
for _ in $(seq 1 100); do [ -s "$CRW/port" ] && break; sleep 0.1; done
CRS_="http://127.0.0.1:$(cat "$CRW/port" 2>/dev/null)"
# cr_unexclude: the exclude a checkout linked before 0.4.0 holds (link wrote /.hi2vi/ only): its /cache/ line removed.
# cr_excl: the exclude's /cache/ and /.hi2vi/ line counts and its sha256.
CR_EXCL="$CRA/.git/info/exclude"
cr_unexclude() { python3 - "$CR_EXCL" <<'PY'
import sys
p = sys.argv[1]
kept = [l for l in open(p).read().splitlines(True) if l.strip() not in ("/cache/", "cache/", "/cache", "cache")]
open(p, "w").write("".join(kept))
PY
}
cr_excl() { printf '%s %s %s' "$(grep -cxF '/cache/' "$CR_EXCL")" "$(grep -cxF '/.hi2vi/' "$CR_EXCL")" "$(sha "$CR_EXCL")"; }
# cr_py <check> [args]: one named assertion over the fake (its records and the requests since a mark) and the checkout.
cr_py() { python3 - "$CRW/fake/requests.jsonl" "$CRS_" "$CRA" "$@" <<'PY'
import base64, hashlib, http.client, json, os, stat, sys
from pathlib import Path
from urllib.parse import urlparse, quote
log, server, root, check, extra = sys.argv[1], sys.argv[2], Path(sys.argv[3]), sys.argv[4], sys.argv[5:]
u = urlparse(server)
def get(path):
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    conn.request("GET", path)
    return json.loads(conn.getresponse().read())
S = get("/_fake/state")
live = {p: f for p, f in S["files"].items() if not f["deleted"]}
def cloud(p):
    return base64.b64decode(get("/_fake/file?path=" + quote(p))["content"])
def need(cond, why):
    if not cond:
        print(why)
        sys.exit(1)
def since(mark):
    lines = Path(log).read_text().splitlines() if Path(log).exists() else []
    return [json.loads(l) for l in lines[int(mark):]]
arch = lambda pid: sorted(p for p in live if p.startswith("works/phases/archived/") and f"_{pid}_" in p)
if check == "thin":  # every archived file, doc version, docs/index.json and docs/reference file is off the disk
    cold = [p for p in live if p.startswith(("works/phases/archived/", "docs/versions/", "docs/reference/")) or p == "docs/index.json"]
    need(len(cold) >= 12, f"too few cold records in sikstack: {len(cold)}")
    need(not [p for p in cold if (root / p).exists()], f"cold files left on disk: {[p for p in cold if (root / p).exists()][:3]}")
    need((root / "docs/reference/cache/blob.txt").is_file(), "the .gitignore * cache left the disk")
    need((root / "works/events.jsonl").read_bytes() == b"", "the event log on disk is not thin")
    print(f"ok {len(cold)}")
    sys.exit(0)
elif check == "rev":  # extra: phase id; the rev of its archived phase.json
    print(live[[p for p in arch(extra[0]) if p.endswith("/phase.json")][0]]["rev"])
    sys.exit(0)
elif check == "folder":  # extra: printed folder, phase id: the cache copy is sikstack's folder, byte for byte, read-only
    folder, pid = Path(extra[0]), extra[1]
    files = arch(pid)
    prefix = files[0].split("/")[3]
    need(str(folder).endswith("/.sikstack/cache/works/phases/archived/" + prefix), f"not the cache folder: {folder}")
    got = sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())
    want = sorted(p.split("/", 4)[4] for p in files)
    need(got == want, f"the cache folder holds {got}, sikstack {want}")
    for p in files:
        here = folder / p.split("/", 4)[4]
        need(here.read_bytes() == cloud(p), f"{p}: the cache copy differs from sikstack's")
        need(not (here.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)), f"{p}: the cache copy is writable")
    print(f"ok {len(files)}")
    sys.exit(0)
elif check == "file":  # extra: printed path, record path: the cache copy equals sikstack's record
    need(extra[0].endswith("/.sikstack/cache/" + extra[1]) and Path(extra[0]).read_bytes() == cloud(extra[1]),
         f"{extra[0]} is not sikstack's {extra[1]}")
elif check == "refetched":  # extra: mark, cache path, record path: fetched again since mark, now sikstack's bytes
    asked = [p for r in since(extra[0]) if r["path"].endswith("/fetch") for p in r.get("paths") or []]
    need(extra[2] in asked, f"{extra[2]} was not fetched again: {asked[:4]}")
    need(Path(extra[1]).read_bytes() == cloud(extra[2]), "the cache copy is not sikstack's bytes")
elif check == "deleted":  # extra: the rev before: P2's phase.json lost its link in sikstack, at a new rev, off the disk
    p = [x for x in arch("P2") if x.endswith("/phase.json")][0]
    data = json.loads(cloud(p))
    need("agenda" not in data and data.get("id") == "P2", f"sikstack's P2 phase.json still links: {data.get('agenda')}")
    need(live[p]["rev"] > int(extra[0]), f"P2's phase.json rev did not move: {live[p]['rev']}")
    need(not (root / p).exists() and not list((root / "works/phases").glob("archived/*_P2_*")), "P2's archived folder is on disk after the command")
    base = json.loads((root / ".hi2vi/base.json").read_text())
    need(base["files"][p]["sha256"] == live[p]["sha256"] and not (root / ".hi2vi/journal.json").exists(), "the base does not hold the new P2 phase.json")
    puts = [op for r in since(extra[1]) if r["path"].endswith("/commit") for op in r["batch"]["ops"] if op.get("path") == p]
    need(puts and puts[0]["op"] == "put" and puts[0]["base_rev"] == int(extra[0]), f"not a put on the base's rev: {puts}")
print("ok")
PY
}
cr_m=$(fake_mark "$CRW"); printf '%s\n' "$CRK" | cr link "$CRS_/projects/proj-1" --paste-key > "$CRW/link.txt"; cr_rc=$?; cr_r=$(cr_py thin)
[ "$cr_rc" = 0 ] && [ "${cr_r%% *}" = ok ] || bad "cold reads probe: the link did not thin the disk -- rc=$cr_rc $cr_r / $(tail -3 "$CRW/link.txt")"
# C8: meter reads sikstack's log and the evicted slice through the cache, and prints what local mode printed.
cr meter --phase P2 --json --transcripts "$CRW/projects/-fixture" > "$CRW/meter.cloud.json"; cr_rc=$?
[ "$cr_rc" = 0 ] && cmp -s "$CRW/meter.local.json" "$CRW/meter.cloud.json" && grep -q '"P2.S1"' "$CRW/meter.cloud.json" \
  && ok "meter --phase in cloud mode, with the event log and the archived phase off the disk, prints exactly what local mode printed (the same slice rows, its main thread attributed by the log's window)" \
  || bad "meter in cloud mode differs from local mode -- rc=$cr_rc $(diff "$CRW/meter.local.json" "$CRW/meter.cloud.json" | head -6 | tr '\n' ' ')"
# C1, C2: the reads print what they printed on disk.
cr_reads cloud; cr_d=$(cr_same local cloud)
[ -z "$cr_d" ] \
  && ok "with every archived phase evicted: agenda still counts each item's archived link ($(grep -c '(1 of 1 phase done)' "$CRW/cloud.1.txt") items at 1 of 1 phase done), agenda-show lists them, section (index, a section, a topic) and phase scope of an evicted phase and check print exactly what they printed on disk" \
  || bad "a read of an evicted phase differs from the disk's --$cr_d"
# C6: a tampered cached copy is never read: it is fetched again (a link holder and a section's folder).
cr_p1=$(ls "$CRA"/cache/works/phases/archived/*_P1_*/phase.json 2>/dev/null | head -1); cr_p2=$(ls "$CRA"/cache/works/phases/archived/*_P2_*/phase.md 2>/dev/null | head -1)
chmod u+w "$cr_p1" "$cr_p2" 2>/dev/null; printf '{"id": "P1", "agenda": "A9-zz"}\n' > "$cr_p1"; printf '## Objective\n\ntampered\n' > "$cr_p2"
cr_m=$(fake_mark "$CRW"); cr agenda > "$CRW/t1.txt"; echo "exit=$?" >> "$CRW/t1.txt"; cr section P2 Objective > "$CRW/t2.txt"; echo "exit=$?" >> "$CRW/t2.txt"
cr_r1=$(cr_py refetched "$cr_m" "$cr_p1" "${cr_p1#"$CRA"/cache/}"); cr_r2=$(cr_py refetched "$cr_m" "$cr_p2" "${cr_p2#"$CRA"/cache/}")
[ -n "$cr_p1" ] && [ -n "$cr_p2" ] && cmp -s "$CRW/local.1.txt" "$CRW/t1.txt" && cmp -s "$CRW/local.5.txt" "$CRW/t2.txt" && [ "$cr_r1" = ok ] && [ "$cr_r2" = ok ] \
  && ok "a tampered cached copy (a link holder's phase.json, an evicted phase.md) is never read: the layer fetches it again, checks it against the base, and agenda and section print what the disk printed" \
  || bad "a tampered cache copy was read -- $cr_r1 / $cr_r2 / $(diff "$CRW/local.1.txt" "$CRW/t1.txt" | head -3 | tr '\n' ' ') / $(diff "$CRW/local.5.txt" "$CRW/t2.txt" | head -3 | tr '\n' ' ')"
# C7: cold search finds the same line through sikstack's search route.
cr_m=$(fake_mark "$CRW"); cr cold search "quick cold fox" > "$CRW/search.cloud.txt"; cr_rc=$?
cr_searched=$(tail -n +"$((cr_m + 1))" "$CRW/fake/requests.jsonl" | grep -c '"/api/workspace/proj-1/search"')
[ "$cr_rc" = 0 ] && cmp -s "$CRW/search.local.txt" "$CRW/search.cloud.txt" && [ "$cr_searched" = 1 ] \
  && ok "cold search in cloud mode asks sikstack's search route once and prints the evicted result.md's line exactly as local mode found it on disk (path, line, [P2], snippet)" \
  || bad "cold search in cloud mode wrong -- rc=$cr_rc searched=$cr_searched $(cat "$CRW/search.cloud.txt")"
cr cold search "a" > "$CRW/s2.txt" 2>&1; cr_rc=$?; cr cold search "phase" --limit 1 > "$CRW/s3.txt"; cr_rc2=$?
[ "$cr_rc" = 1 ] && grep -q '2 to 200 characters' "$CRW/s2.txt" && [ "$cr_rc2" = 0 ] && [ "$(grep -c '' "$CRW/s3.txt")" = 2 ] && grep -q '^truncated: the first 1 hit' "$CRW/s3.txt" \
  && ok "cold search refuses a one-character text in one line, and a cut answer ends with its truncated line" \
  || bad "cold search's refusal or truncated line wrong -- rc=$cr_rc/$cr_rc2 $(cat "$CRW/s2.txt" "$CRW/s3.txt")"
# C5: cold fetch, status and clear.
cr cold clear > /dev/null; cr_unexclude; cr_x0="$(grep -cxF '/cache/' "$CR_EXCL") $(grep -cxF '/.hi2vi/' "$CR_EXCL")"
cr cold fetch 2 > "$CRW/f1.txt"; cr_rc=$?; cr_r=$(cr_py folder "$(head -1 "$CRW/f1.txt")" P2)
cr_x1=$(cr_excl); cr_st=$(git -C "$CRA" status --porcelain --untracked-files=all | grep 'cache')
[ "$cr_x0" = "0 1" ] && [ "${cr_x1%% *}" = 1 ] && [ "$(echo "$cr_x1" | cut -d' ' -f2)" = 1 ] && [ -z "$cr_st" ] && [ -n "$(find "$CRA/cache" -type f 2>/dev/null)" ] \
  && ok "a checkout linked before the exclude named /cache/ (link wrote /.hi2vi/ only): its first cold fetch writes the cache and the exclude's one /cache/ line with it, so git status --untracked-files=all shows no cache path" \
  || bad "cold fetch left the cache visible to git on a pre-0.4.0 link -- before=$cr_x0 after=[$cr_x1] status=[$(echo "$cr_st" | head -3 | tr '\n' ' ')]"
cr cold fetch 2 > /dev/null; cr_x2=$(cr_excl); cr init > "$CRW/reinit.txt"; cr_rc4=$?; cr_x3=$(cr_excl)
[ "$cr_x2" = "$cr_x1" ] && [ "$cr_x3" = "$cr_x1" ] && [ "$cr_rc4" = 0 ] \
  && ok "idempotent: a second cold fetch and a fresh init leave the exclude byte-equal, one /cache/ and one /.hi2vi/ line" \
  || bad "the exclude changed on a second command or init -- [$cr_x1] [$cr_x2] [$cr_x3] rc=$cr_rc4 $(tail -2 "$CRW/reinit.txt")"
cr cold fetch product@v0001 > "$CRW/f2.txt"; cr_rc2=$?; cr_r2=$(cr_py file "$(head -1 "$CRW/f2.txt")" docs/versions/product/v0001_first.md)
cr cold fetch product > "$CRW/f3.txt"; cr_rc3=$?; cr_r3=$(cr_py file "$(head -1 "$CRW/f3.txt")" docs/versions/product/v0002_cold.md)
[ "$cr_rc" = 0 ] && [ "${cr_r%% *}" = ok ] && grep -q '^cold fetch: [0-9]* file(s) under .sikstack/cache/, read-only' "$CRW/f1.txt" && [ "$cr_rc2" = 0 ] && [ "$cr_r2" = ok ] \
  && [ "$cr_rc3" = 0 ] && [ "$cr_r3" = ok ] && [ -z "$(git -C "$CRA" status --porcelain | grep 'cache')" ] \
  && ok "cold fetch 2 brings P2's whole archived folder into .sikstack/cache/ byte-equal to sikstack's and read-only (${cr_r#ok } files); product@v0001 brings that version and product the latest (through docs/index.json); git never sees the cache" \
  || bad "cold fetch wrong -- rc=$cr_rc/$cr_rc2/$cr_rc3 $cr_r / $cr_r2 / $cr_r3 / $(cat "$CRW/f1.txt" "$CRW/f2.txt" "$CRW/f3.txt" | tr '\n' ' ')"
# C9: every path cold fetch prints stays in the workspace. Another checkout writes docs/index.json in sikstack with
# version paths that leave docs/ (a relative escape, an absolute path): cold fetch of either doc, bare and @version,
# refuses in one line, exit 1, printing no path and caching nothing of it. With the good index back, product@v0001
# still fetches sikstack's bytes.
printf 'outside the workspace\n' > "$CRW/outside.txt"
cr_put() { python3 - "$CRS_" "$1" "$2" <<'PY'
import http.client, json, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
conn.request("POST", "/_fake/write", json.dumps({"path": sys.argv[2], "content": open(sys.argv[3]).read()}), {"Content-Type": "application/json"})
assert conn.getresponse().status == 200
PY
}
python3 - "$CRS_" "$CRW" <<'PY'
import base64, http.client, json, os, sys
from urllib.parse import urlparse
u, w = urlparse(sys.argv[1]), sys.argv[2]
conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
conn.request("GET", "/_fake/file?path=docs/index.json")
good = base64.b64decode(json.loads(conn.getresponse().read())["content"])
open(os.path.join(w, "index.good.json"), "wb").write(good)
evil = json.loads(good)
evil["docs"]["evil"] = {"latest": "v1", "versions": [{"id": "v1", "path": "../../outside.txt"}]}
evil["docs"]["abs"] = {"latest": "v1", "versions": [{"id": "v1", "path": os.path.join(w, "outside.txt")}]}
open(os.path.join(w, "index.evil.json"), "w").write(json.dumps(evil) + "\n")
PY
cr cold clear > /dev/null; cr_put docs/index.json "$CRW/index.evil.json"; cr_d=""; cr_i=0
for t in evil evil@v1 abs abs@v1; do
  cr_i=$((cr_i + 1)); cr cold fetch "$t" > "$CRW/esc.$cr_i.txt" 2>&1; cr_rc=$?
  { [ "$cr_rc" = 1 ] && [ "$(grep -c '' "$CRW/esc.$cr_i.txt")" = 1 ] && grep -q 'refused, nothing was read' "$CRW/esc.$cr_i.txt" \
    && ! grep -q 'outside' "$CRW/esc.$cr_i.txt"; } || cr_d="$cr_d [$t: rc=$cr_rc $(tr '\n' '|' < "$CRW/esc.$cr_i.txt")]"
done
cr_left=$(find "$CRA/cache" -type f ! -path "$CRA/cache/docs/index.json" 2>/dev/null | head -3)
cr_put docs/index.json "$CRW/index.good.json"; cr cold fetch product@v0001 > "$CRW/f4.txt"; cr_rc=$?
cr_r=$(cr_py file "$(head -1 "$CRW/f4.txt")" docs/versions/product/v0001_first.md)
[ -z "$cr_d" ] && [ -z "$cr_left" ] && [ "$cr_rc" = 0 ] && [ "$cr_r" = ok ] \
  && ok "with docs/index.json in sikstack naming a version path that leaves the workspace (../../outside.txt, an absolute path), cold fetch of that doc, bare or @version, refuses in one line, exit 1, prints no path and caches nothing of it; with the good index back, product@v0001 fetches sikstack's bytes" \
  || bad "cold fetch followed an index path out of the workspace --$cr_d left=[$cr_left] good: rc=$cr_rc $cr_r $(tr '\n' '|' < "$CRW/f4.txt")"
printf 'new here\n' > "$CRA/docs/reference/new.md"
cr cold status > "$CRW/st.txt"; cr_rc=$?; cr cold clear > "$CRW/cl.txt"; cr_rc2=$?
[ "$cr_rc" = 0 ] && grep -qE '^works/phases/archived/ [0-9]+ in sikstack: [0-9]+ evicted, 0 on disk' "$CRW/st.txt" \
  && grep -qF '  docs/reference/cache/ 2 file(s), 16 B (.gitignore *: never synced)' "$CRW/st.txt" \
  && grep -qF '  docs/reference/new.md 1 file(s), 9 B (not in sikstack)' "$CRW/st.txt" && grep -qE '^cache: [1-9][0-9]* file' "$CRW/st.txt" \
  && [ "$cr_rc2" = 0 ] && grep -q '^cold clear: removed [1-9]' "$CRW/cl.txt" && [ -z "$(find "$CRA/cache" -type f 2>/dev/null)" ] \
  && ok "cold status lists the cold paths by prefix (evicted, on disk), the cache, a .gitignore * cache and a file sikstack lacks under docs/reference/; cold clear empties the cache" \
  || bad "cold status or clear wrong -- rc=$cr_rc/$cr_rc2 $(cat "$CRW/st.txt" "$CRW/cl.txt" | tr '\n' '|')"
# C3: the highest number was P2's, archived and evicted: the next phase is P3.
cr phase new --name Three --objective third > "$CRW/n.txt"; cr_rc=$?
[ "$cr_rc" = 0 ] && grep -qE 'P3-[0-9a-z]{2}' "$CRW/n.txt" \
  && ok "with P2 (the highest number) archived and evicted, phase new mints P3, never an evicted phase's number ($(grep -oE 'P[0-9]+-[0-9a-z]{2}' "$CRW/n.txt" | head -1))" \
  || bad "phase new reused an evicted number -- rc=$cr_rc $(cat "$CRW/n.txt")"
# The eviction's cache copy, alone: on a pre-0.4.0 link with an empty cache, archiving P3 moves it in sikstack and the
# eviction keeps its phase.json in the cache; git never sees it, and the exclude gains its one /cache/ line.
cr cold clear > /dev/null; cr_unexclude
cr phase archive P3 --force > "$CRW/a3.txt"; cr_rc=$?; cr_x=$(cr_excl); cr_st=$(git -C "$CRA" status --porcelain --untracked-files=all | grep 'cache')
cr_kept=$(ls "$CRA"/cache/works/phases/archived/*_P3-*/phase.json 2>/dev/null | head -1)
[ "$cr_rc" = 0 ] && [ -n "$cr_kept" ] && [ -z "$(ls -d "$CRA"/works/phases/archived/*_P3-* 2>/dev/null)" ] && [ "${cr_x%% *}" = 1 ] && [ -z "$cr_st" ] \
  && ok "a pre-0.4.0 link's first eviction: archiving P3 takes it off the disk, keeps its phase.json in the cache, and writes the exclude's one /cache/ line, so git status shows no cache path" \
  || bad "the eviction's cache copy is visible to git on a pre-0.4.0 link -- rc=$cr_rc kept=[$cr_kept] exclude=[$cr_x] status=[$(echo "$cr_st" | head -3 | tr '\n' ' ')] $(tail -2 "$CRW/a3.txt")"
# C4: agenda-delete of an item an evicted phase links: that phase.json is rewritten in sikstack, then off the disk.
cr_rev=$(cr_py rev P2); cr_m=$(fake_mark "$CRW"); cr agenda-delete A2 > "$CRW/del.txt"; cr_rc=$?; cr_r=$(cr_py deleted "$cr_rev" "$cr_m")
[ "$cr_rc" = 0 ] && grep -q '^deleted A2-bb: 1 link cleared' "$CRW/del.txt" && [ "$cr_r" = ok ] \
  && ok "agenda-delete of an item an evicted phase links rewrites that phase.json in sikstack (a put on the base's rev r$cr_rev, the agenda key gone) and the file is off the disk again after the command" \
  || bad "agenda-delete did not reach the evicted phase.json -- rc=$cr_rc $cr_r / $(cat "$CRW/del.txt")"
# An offline unlink keeps the evicted archive's agenda links: agenda and agenda-show print, byte for byte, what a full
# unlink of the same checkout prints (a twin copied before either ran).
cp -R "$CRH" "$CRW/twin"
tw() { ( cd "$CRW/twin" && XDG_CONFIG_HOME="$CRX" python3 "$ENG" "$@" ) 2>&1; }
tw unlink > "$CRW/u.full.txt"; cr_rc=$?
fake_post "$CRS_" /_fake/control '{"offline": true}'; cr unlink --from-disk > "$CRW/u.disk.txt"; cr_rc2=$?; fake_post "$CRS_" /_fake/control '{"offline": false}'
cr_d=""; cr_i=0
for c in "agenda" "agenda-show A1" "agenda-show A2"; do
  cr_i=$((cr_i + 1)); # shellcheck disable=SC2086
  tw $c > "$CRW/u.full.$cr_i.txt"; echo "exit=$?" >> "$CRW/u.full.$cr_i.txt"
  cr $c > "$CRW/u.disk.$cr_i.txt"; echo "exit=$?" >> "$CRW/u.disk.$cr_i.txt"
  cmp -s "$CRW/u.full.$cr_i.txt" "$CRW/u.disk.$cr_i.txt" || cr_d="$cr_d [$c: $(diff "$CRW/u.full.$cr_i.txt" "$CRW/u.disk.$cr_i.txt" | head -4 | tr '\n' ' ')]"
done
[ "$cr_rc" = 0 ] && [ "$cr_rc2" = 0 ] && [ -z "$cr_d" ] && grep -q '(1 of 1 phase done)' "$CRW/u.disk.1.txt" \
  && ok "after unlink --from-disk offline, agenda and agenda-show still count the evicted archived phase's link, byte-equal to a full unlink of the same checkout" \
  || bad "unlink --from-disk lost an archived agenda link -- rc=$cr_rc/$cr_rc2$cr_d / $(tr '\n' '|' < "$CRW/u.disk.txt")"
if grep -rqF "$CRK" "$CRH" "$CRW/twin" "$CR_OUT" "$CRW/fake" 2>/dev/null; then bad "the workspace key leaked into the tree, the output or the request log"; fi
kill "$CR_PID" 2>/dev/null; wait "$CR_PID" 2>/dev/null
# C10: local mode, the same rule on the disk. docs/index.json names version paths that leave docs/ (../../, a
# docs/versions/../../../../ walk, an absolute path) or name a file outside docs/versions/ (docs/current/x.md: a
# doc version is a docs/versions/ file); a version file, a doc folder and a docs/reference folder are symlinks out
# of the workspace, and docs/reference/ holds one. Every such cold fetch refuses in one line, exit 1, printing no
# path and writing nothing. A good version, a symlink that stays inside docs/ and the path form of docs/current/x.md
# still print their disk path.
CLH="$CRW/l"; CLA="$CLH/.sikstack"
cl() { ( cd "$CLH" && XDG_CONFIG_HOME="$CRX" python3 "$ENG" "$@" ) 2>&1; }
mkdir -p "$CRW/outdir"; printf 'outside dir\n' > "$CRW/outdir/v0001_far.md"
{ mkhost "$CLH" && mkdir -p "$CLA/docs/versions/product" "$CLA/docs/versions/link" "$CLA/docs/reference" \
  && printf '# product v0001\n' > "$CLA/docs/versions/product/v0001_one.md" && ln -s v0001_one.md "$CLA/docs/versions/product/v0002_alias.md" \
  && printf 'current x\n' > "$CLA/docs/current/x.md" && ln -s "$CRW/outside.txt" "$CLA/docs/versions/link/v0001_out.md" \
  && ln -s "$CRW/outdir" "$CLA/docs/versions/far" && ln -s "$CRW/outdir" "$CLA/docs/reference/out" \
  && python3 - "$CLA/docs/index.json" "$CRW/outside.txt" <<'PY'
import json, sys
v = lambda p: {"latest": "v1", "versions": [{"id": "v1", "path": p}]}
docs = {"product": {"latest": "v0001_one", "versions": [{"id": "v0001_one", "path": "docs/versions/product/v0001_one.md"},
                                                        {"id": "v0002_alias", "path": "docs/versions/product/v0002_alias.md"}]},
        "evil": v("../../outside.txt"), "walk": v("docs/versions/../../../../outside.txt"), "abs": v(sys.argv[2]),
        "cur": v("docs/current/x.md"), "lnk": v("docs/versions/link/v0001_out.md")}
open(sys.argv[1], "w").write(json.dumps({"docs": docs}) + "\n")
PY
  git -C "$CLA" add -A && git -C "$CLA" commit -qm setup; } > "$CRW/l.setup.txt" 2>&1 || bad "cold fetch containment probe: the setup failed -- $(tail -3 "$CRW/l.setup.txt")"
cl_x0=$(sha "$CLA/.git/info/exclude"); cl_d=""; cl_i=0
for t in evil evil@v1 walk abs abs@v1 cur cur@v1 lnk link far docs/versions/link/v0001_out.md docs/reference/out docs/reference docs/versions/far/v0001_far.md; do
  cl_i=$((cl_i + 1)); cl cold fetch "$t" > "$CRW/lesc.$cl_i.txt"; cl_rc=$?
  { [ "$cl_rc" = 1 ] && [ "$(grep -c '' "$CRW/lesc.$cl_i.txt")" = 1 ] && grep -q 'refused, nothing was read' "$CRW/lesc.$cl_i.txt" \
    && ! grep -q 'outside\|outdir' "$CRW/lesc.$cl_i.txt"; } || cl_d="$cl_d [$t: rc=$cl_rc $(tr '\n' '|' < "$CRW/lesc.$cl_i.txt")]"
done
cl_ok=""
for t in "product@v0001:docs/versions/product/v0001_one.md" "product:docs/versions/product/v0001_one.md" \
         "product@v0002:docs/versions/product/v0001_one.md" "docs/current/x.md:docs/current/x.md" "docs/versions/product:"; do
  cl cold fetch "${t%%:*}" > "$CRW/lok.txt"; cl_rc=$?; cl_p=$(head -1 "$CRW/lok.txt"); cl_want="${t#*:}"
  { [ "$cl_rc" = 0 ] && grep -q '^cold fetch: on disk' "$CRW/lok.txt" && case "$cl_p" in "$(cd "$CLA" && pwd -P)"/docs/*) true ;; *) false ;; esac \
    && { [ -z "$cl_want" ] || cmp -s "$cl_p" "$CLA/$cl_want"; }; } || cl_ok="$cl_ok [${t%%:*}: rc=$cl_rc $(tr '\n' '|' < "$CRW/lok.txt")]"
done
[ -z "$cl_d" ] && [ -z "$cl_ok" ] && [ ! -e "$CLA/cache" ] && [ -z "$(git -C "$CLA" status --porcelain)" ] && [ "$(sha "$CLA/.git/info/exclude")" = "$cl_x0" ] \
  && ok "local mode: cold fetch refuses, in one line with exit 1 and no path, every docs/index.json version path that leaves the workspace (../../, a docs/versions/../ walk, an absolute path) or docs/versions/ (docs/current/x.md), and every version file, doc folder or docs/ folder that is or holds a symlink out of the workspace; a good version, a symlink inside docs/ and docs/current/x.md by path still print their disk path, byte-equal; nothing was written, the exclude included" \
  || bad "cold fetch in local mode led out of the workspace --$cl_d$cl_ok cache=$([ -e "$CLA/cache" ] && echo yes) $(git -C "$CLA" status --porcelain | head -3 | tr '\n' ' ')"
echo "cold reads test runtime: $(( $(date +%s) - cr_t0 ))s"
