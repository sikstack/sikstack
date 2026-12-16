# tests/smoke/14-link-sync.sh: link and sync. Test 23.
# One area of the smoke suite. tests/smoke.sh assembles tests/smoke/lib.sh and the chosen blocks of every
# tests/smoke/NN-*.sh in name order: a test is the block from its `echo "== Test <id>:` line to the next one;
# what a test needs from an earlier one is smoke.sh's SMOKE_NEEDS.

# ---------------------------------------------------------------------------
echo "== Test 23: link, unlink and sync against the local fake sikstack, with a scratch XDG_CONFIG_HOME -- init hides .hi2vi/ in the workflow repo; link refuses http:// to a non-local host, uncommitted changes, another worktree, a phase in flight on a stream with no worktree of its own here, a key file open to group or others, a wrong key and an already-linked checkout, each with nothing written; link reads the key from stdin, keeps it 0600 in a 0700 folder and uploads the truth set in batches under 8,000,000 B; next prints store=cloud and head sends X-Sikstack-Base; a second checkout joins from an unused install (following fetch's rest) or an equal set, and a used one is refused with the list; a typed brief id is resolved after the pull (it names what another checkout made, on the first try, and a number shared once the pull lands is refused); sync pulls and pushes the clean changes, lists a stale write, shows its diff, refuses --keep with no path, on a folder and on a path on neither side, and resolves only on --keep local|cloud, lists an interrupted command's files and pushes none until --keep; unlink refuses on a mismatch, then leaves a local-mode tree that validates and opens no socket; unlink --from-disk runs offline; the key appears nowhere =="
lk_t0=$(date +%s)
newtmp LKW; LKX="$LKW/xdg"; LK_OUT="$LKW/out.txt"; : > "$LK_OUT"
LKA="$LKW/a"; LKB="$LKW/b"; LKC="$LKW/c"; LKR="$LKW/root"
# lk <host> <args>: one engine command in that host's nested workspace, with the scratch XDG; stdin passes through.
lk() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$LKX" python3 "$(wf_entry "$1")" "$@" ) 2>&1 | tee -a "$LK_OUT"; return "${PIPESTATUS[0]}"; }
# lk_nosock <engine> <args>: the same under a socket guard (any connect or urlopen ends the process with 97).
lk_nosock() { _e=$1; shift; ( cd "$(dirname "$(dirname "$_e")")" && XDG_CONFIG_HOME="$LKX" python3 - "$ENG" "$@" <<'PY'
import os, runpy, socket, sys, urllib.request
def guard(*a, **k):
    sys.stderr.write("SOCKET-OPENED\n")
    os._exit(97)
socket.socket.connect = guard
socket.create_connection = guard
urllib.request.urlopen = guard
urllib.request.OpenerDirector.open = guard
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
PY
) 2>&1 | tee -a "$LK_OUT"; return "${PIPESTATUS[0]}"; }
lk_install() { { mkhost "$@" \
  && git -C "$1/.sikstack" config user.email smoke@example.invalid && git -C "$1/.sikstack" config user.name smoke \
  && git -C "$1/.sikstack" add -A && git -C "$1/.sikstack" commit -q --allow-empty -m install; } > "$1.setup.txt" 2>&1 || bad "link probe: the install of $1 failed -- $(tail -3 "$1.setup.txt")"; }
lk_commit() { git -C "$1/.sikstack" add -A && git -C "$1/.sikstack" commit -qm "$2" >/dev/null; }
# The whole workflow tree's sha list (.git aside) plus the XDG folder's, to prove a refusal wrote nothing.
lk_tree() { python3 - "$1" "$LKX" <<'PY'
import hashlib, os, sys
for root in sys.argv[1:]:
    for d, dirs, files in sorted(os.walk(root)):
        dirs[:] = sorted(x for x in dirs if not (d == root and x == ".git"))
        for f in sorted(files):
            p = os.path.join(d, f)
            print(os.path.relpath(p, root), oct(os.stat(p).st_mode), hashlib.sha256(open(p, "rb").read()).hexdigest())
PY
}
lk_install "$LKA"; lk_install "$LKB"; lk_install "$LKC"
LKK="link-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; LKO="other-secret-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
printf '%s\n' "$LKK" > "$LKW/key"; chmod 600 "$LKW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$LKW/fake" --port-file "$LKW/port" --key-file "$LKW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$LKW/fake.txt" 2>&1 &
LK_PID=$!
for _ in $(seq 1 100); do [ -s "$LKW/port" ] && break; sleep 0.1; done
LKS="http://127.0.0.1:$(cat "$LKW/port" 2>/dev/null)"; LKU="$LKS/projects/proj-1"
lk_put() { python3 - "$LKS" "$1" "$2" <<'PY' || bad "link probe: the fake write failed"
import http.client, json, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
conn.request("POST", "/_fake/write", json.dumps({"path": sys.argv[2], "content": sys.argv[3]}), {"Content-Type": "application/json"})
assert conn.getresponse().status == 200
PY
}
# lk_check <workflow dir> <mark> <check> [args]: one named assertion over the fake's requests since <mark>, its
# records, the checkout's base.json and journal, and its disk.
lk_check() { python3 - "$LKW/fake/requests.jsonl" "$LKS" "$@" <<'PY'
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
live = {p: f for p, f in S["files"].items() if not f["deleted"]}
hi = root / ".hi2vi"
base = json.loads((hi / "base.json").read_text()) if (hi / "base.json").exists() else {}
journal = json.loads((hi / "journal.json").read_text()) if (hi / "journal.json").exists() else None
def sha(p):
    return hashlib.sha256((root / p).read_bytes()).hexdigest()
def cloud(p):
    return base64.b64decode(get("/_fake/file?path=" + quote(p))[1]["content"]).decode()
def need(cond, why):
    if not cond:
        print(why)
        sys.exit(1)
def synced():
    need(journal is None, f"the journal is left: {journal}")
    need(base.get("head") == S["head"], f"base head {base.get('head')} != sikstack head {S['head']}")
    need(set(base["files"]) == set(live), f"base and sikstack hold different paths: {sorted(set(base['files']) ^ set(live))[:4]}")
    for p, f in live.items():
        if p == "works/events.jsonl":  # cold (0.4.0): once a push lands its sent lines leave the disk
            need(base["files"][p]["rev"] == f["rev"] and (not (root / p).exists() or (root / p).read_bytes() == b""),
                 f"{p}: the base's rev is not sikstack's, or the disk still holds sent lines")
            continue
        need(base["files"][p]["rev"] == f["rev"] and (root / p).is_file() and sha(p) == f["sha256"], f"{p}: base, disk and sikstack disagree")
if check == "nothing":  # a refusal: no request reached the fake
    need(not R, f"a refused link reached sikstack: {[r['path'] for r in R]}")
elif check == "upload":
    need(len(C) >= 2 and all(c["status"] == 200 for c in C), f"several landed batches expected: {[(c['status'], c.get('bytes')) for c in C]}")
    need(all(0 < c["bytes"] < 8_000_000 for c in C), f"a batch over 8,000,000 B: {[c.get('bytes') for c in C]}")
    need(all(c["batch"]["command"].startswith("link ") for c in C), "the upload's batches do not name link")
    ops = [op for c in C for op in c["batch"]["ops"]]
    need(all(op["op"] in ("put", "append") and op.get("base_rev") is None for op in ops), "the first upload only adds")
    need(len([p for p in live if "/topics/big-" in p]) == 3 and "works/phases/active/P1/phase.json" in live, "a file is missing in sikstack")
    import re as _re
    table = _re.search(r"(?ms)^\[cloud\]\n(.*?)(?=^\[|\Z)", (root / "config.toml").read_text())
    link = dict(_re.findall(r'(?m)^(\w+) = "?([^"\n]*)"?$', table.group(1))) if table else {}
    need(link.get("server") == server and link.get("org_id") == "org-1" and link.get("project_id") == "proj-1" and "key" not in link
         and not (hi / "link.json").exists(), f"config.toml's [cloud] link: {link}")
    synced()
elif check == "next":  # extra: the line next printed
    heads = [r for r in R if r["path"].endswith("/head")]
    need(heads and all(r.get("base") == str(base.get("head")) for r in heads), f"head did not send X-Sikstack-Base {base.get('head')}: {[r.get('base') for r in heads]}")
    need(extra[0] == f"store=cloud server={server} project=proj-1", f"next's store line: {extra[0]!r}")
elif check == "join":  # extra: page (the fetch followed rest)
    fetches = [r for r in R if r["path"].endswith("/fetch")]
    need(not C or all(c["status"] == 200 for c in C), "a join's batch failed")
    need(len(fetches) >= 2 and any(r.get("rest") for r in fetches), f"the join did not follow rest: {[(len(r['paths']), r.get('rest')) for r in fetches]}")
    synced()
elif check == "synced":
    synced()
elif check == "stale":  # extra: path, the cloud's content, revisions before
    path, content = extra[0], extra[1]
    need(all(op.get("path") != path for c in C for op in c["batch"]["ops"]), "sync sent the stale path")
    need(cloud(path) == content, "sikstack's copy changed")
    need("changed here" in (root / path).read_text(), "the disk lost this checkout's change")
elif check == "clean":  # extra: the pulled path, the pushed path
    need((root / extra[0]).is_file() and extra[0] in live and sha(extra[0]) == live[extra[0]]["sha256"], "the clean cloud change was not pulled")
    need(extra[1] in live and sha(extra[1]) == live[extra[1]]["sha256"], "the clean local change was not pushed")
elif check == "kept-local":  # extra: path
    need(len(C) == 1 and C[0]["status"] == 200 and C[0]["batch"]["command"] == f"sync --keep local {extra[0]}", f"one keep batch expected: {[(c['status'], c['batch'].get('command')) for c in C]}")
    need(cloud(extra[0]) == (root / extra[0]).read_text(), "sikstack does not hold the disk's copy")
elif check == "kept-cloud":  # extra: path, content
    need(not C, "keep cloud sent a batch")
    need((root / extra[0]).read_text() == extra[1] == cloud(extra[0]), "the disk does not hold sikstack's copy")
elif check == "interrupted":  # extra: revisions before
    need(not C and S["revisions"] == int(extra[0]), "sync pushed an interrupted command's changes")
    need(journal is not None and journal.get("state") == "running", f"the journal is not running: {journal}")
elif check == "kept-append":
    ops = [op for c in C for op in c["batch"]["ops"] if op.get("path") == "works/events.jsonl"]
    need(len(C) == 1 and C[0]["status"] == 200 and [op["op"] for op in ops] == ["append"], f"events.jsonl kept as {[op['op'] for op in ops]}")
elif check == "revs":  # extra: revisions before (unchanged)
    need(S["revisions"] == int(extra[0]) and not C, "a refused sync changed sikstack")
elif check == "quiet":  # a refusal or a read after a pull: no batch sent, the pull recorded, no journal left
    need(not C, f"a batch was sent: {[c['batch'].get('command') for c in C]}")
    synced()
print("ok")
PY
}
lk_revs() { python3 - "$LKS" <<'PY'
import http.client, json, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
conn.request("GET", "/_fake/state")
print(json.loads(conn.getresponse().read())["revisions"])
PY
}
# (h) sikstack init hides .hi2vi/ in the workflow repo's own info/exclude, fresh and on a second run (a repair).
lk_ex="$LKB/.sikstack/.git/info/exclude"; grep -qx '/.hi2vi/' "$LKA/.sikstack/.git/info/exclude"; lk_rc=$?
grep -vx '/.hi2vi/' "$lk_ex" > "$LKW/ex"; cat "$LKW/ex" > "$lk_ex"; grep -qx '/.hi2vi/' "$lk_ex"; lk_rc2=$?
( cd "$LKB" && python3 "$ENG" init ) > "$LKW/update.txt" 2>&1; lk_rc3=$?
[ "$lk_rc" = 0 ] && [ "$lk_rc2" = 1 ] && [ "$lk_rc3" = 0 ] && grep -qx '/.hi2vi/' "$lk_ex" \
  && ok "sikstack init hides .hi2vi/ in the workflow repo's own info/exclude, fresh and again on a second run" \
  || bad "the .hi2vi/ exclude is missing -- fresh=$lk_rc stripped=$lk_rc2 update=$lk_rc3 $(tail -2 "$LKW/update.txt")"
# A phase with three 3 MB topics in A (committed): the first upload must split.
( lk "$LKA" phase new --phase P1 --name One --objective toy >/dev/null ) && mkdir -p "$LKA/.sikstack/works/phases/active/P1/topics"
for i in 1 2 3; do python3 -c 'import sys; open(sys.argv[1], "w").write(("line of a big topic %s\n" % sys.argv[2]) * 140000)' \
  "$LKA/.sikstack/works/phases/active/P1/topics/big-$i.md" "$i"; done
lk_commit "$LKA" phase
# (a) the refusals, each one line with nothing written: no request, the tree and the XDG folder unchanged.
lk_ref() {  # lk_ref <label> <expected line ERE> <host> <engine> <args...>: run under the socket guard, key on stdin
  _l=$1; _x=$2; _h=$3; shift 3; _t1=$(lk_tree "$_h"); _m=$(fake_mark "$LKW")
  printf '%s\n' "$LKK" | lk_nosock "$@" > "$LKW/ref.txt"; _rc=$?
  _t2=$(lk_tree "$_h"); _r=$(lk_check "$_h" "$_m" nothing)
  [ "$_rc" = 1 ] && [ "$(grep -v '^Paste a workspace key' "$LKW/ref.txt" | grep -c '')" = 1 ] && grep -qE "$_x" "$LKW/ref.txt" && [ "$_t1" = "$_t2" ] && [ "$_r" = ok ] \
    && [ ! -e "$_h/.hi2vi" ] && ! grep -qF "$LKK" "$LKW/ref.txt" \
    && ok "link refuses $_l with one line, opens no socket and writes nothing" \
    || bad "link did not refuse $_l cleanly -- rc=$_rc $_r $(head -2 "$LKW/ref.txt") $(diff <(echo "$_t1") <(echo "$_t2") | head -3)"
}
lk_ref "http:// to a non-local host" '^sikstack server http://sikstack\.example must be https://' "$LKA/.sikstack" "$LKA/.sikstack/scripts/workflow.py" link http://sikstack.example/projects/proj-1
printf 'not committed\n' > "$LKA/.sikstack/works/phases/active/P1/topics/loose.md"
lk_ref "uncommitted changes in the workflow repo" '^link refuses a workflow repo with uncommitted changes \(1 path\(s\), first works/phases/active/P1/topics/loose\.md\)' "$LKA/.sikstack" "$LKA/.sikstack/scripts/workflow.py" link "$LKU" --paste-key
rm -f "$LKA/.sikstack/works/phases/active/P1/topics/loose.md"
git -C "$LKA/.sikstack" worktree add -q "$LKW/wt" -b side >/dev/null 2>&1
lk_ref "while the workflow repo has another worktree" '^link refuses while the workflow repo has another worktree' "$LKA/.sikstack" "$LKA/.sikstack/scripts/workflow.py" link "$LKU" --paste-key
git -C "$LKA/.sikstack" worktree remove "$LKW/wt" >/dev/null 2>&1; git -C "$LKA/.sikstack" branch -q -D side >/dev/null 2>&1
( lk "$LKC" phase new --phase P1 --name Other --objective toy >/dev/null ) && lk_commit "$LKC" phase
python3 - "$LKC/.sikstack/works/phases/active/P1/phase.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["execution"] = {"mode": "parallel", "branch": "phase/P1-other", "worktree": None}
open(sys.argv[1], "w").write(json.dumps(d, indent=2) + "\n")
PY
lk_commit "$LKC" stamp
# 0.14.0: a phase in flight in its own nested worktree is adopted (Test 44); one with no worktree here still refuses.
lk_ref "a phase in flight on its own stream with no worktree of its own here" '^link refuses to adopt the phases in flight: phase P1 is in flight on its own stream \(phase/P1-other\) with no worktree of its own here \(none stamped\), so there is nothing to adopt' "$LKC/.sikstack" "$LKC/.sikstack/scripts/workflow.py" link "$LKU" --paste-key
git -C "$LKC/.sikstack" reset -q --hard HEAD~1
mkdir -p "$LKX/sikstack" && chmod 700 "$LKX/sikstack" && printf '{"https://elsewhere.example": {"p": {"key": "%s"}}}\n' "$LKO" > "$LKX/sikstack/workspace-keys.json" && chmod 644 "$LKX/sikstack/workspace-keys.json"
lk_ref "a key file open to group or others (with the chmod fix, never the key)" "workspace-keys\.json can be read by group or others \(mode 0644\), and it holds workspace keys: run chmod 600 .*workspace-keys\.json, then run this again" "$LKA/.sikstack" "$LKA/.sikstack/scripts/workflow.py" link "$LKU" --paste-key
grep -qF "$LKO" "$LKW/ref.txt" && bad "the 0644 refusal printed a key"
chmod 600 "$LKX/sikstack/workspace-keys.json"
lk_t1=$(lk_tree "$LKA/.sikstack"); printf 'not-the-key\n' | lk "$LKA" link "$LKU" --paste-key > "$LKW/a6.txt"; lk_rc=$?; lk_t2=$(lk_tree "$LKA/.sikstack")
[ "$lk_rc" = 1 ] && grep -qx "sikstack refused this key (HTTP 401): make a workspace key under Keys on the project's page: nothing was written" "$LKW/a6.txt" && [ "$lk_t1" = "$lk_t2" ] && [ ! -e "$LKA/.sikstack/.hi2vi" ] \
  && ok "link refuses a key sikstack does not take (401) with one line and writes nothing (no .hi2vi/, the key file unchanged)" \
  || bad "a wrong key was not refused cleanly -- rc=$lk_rc $(tail -2 "$LKW/a6.txt")"
# (b) the link: the key from stdin, kept owner-only beside the other server's; the truth set uploaded in batches.
lk_m=$(fake_mark "$LKW"); printf '%s\n' "$LKK" | lk "$LKA" link "$LKU" --paste-key > "$LKW/b.txt"; lk_rc=$?; lk_r=$(lk_check "$LKA/.sikstack" "$lk_m" upload)
lk_modes=$(python3 -c 'import os, stat, sys; print("%o %o" % (stat.S_IMODE(os.stat(sys.argv[1]).st_mode), stat.S_IMODE(os.stat(sys.argv[2]).st_mode)))' "$LKX/sikstack" "$LKX/sikstack/workspace-keys.json")
lk_keys=$(python3 -c 'import json, sys; d = json.load(open(sys.argv[1])); print(sorted(d), d[sys.argv[2]]["proj-1"]["key"] == sys.argv[3], d[sys.argv[2]]["proj-1"]["org_id"])' "$LKX/sikstack/workspace-keys.json" "$LKS" "$LKK")
[ "$lk_rc" = 0 ] && [ "$lk_r" = ok ] && [ "$lk_modes" = "700 600" ] && [ "$lk_keys" = "['$LKS', 'https://elsewhere.example'] True org-1" ] \
  && grep -qxE "store=cloud server=$LKS project=proj-1 head=r[0-9]+" "$LKW/b.txt" && [ "$(git -C "$LKA/.sikstack" status --porcelain)" = " M works/events.jsonl" ] \
  && ok "link reads the key from stdin, verifies it by head, keeps it in a 0700 folder's 0600 file beside the other server's key, writes the link as config.toml's [cloud] table without it (committed alone) and uploads the truth set as several batches under 8,000,000 B; the workflow repo's only change is the event log's sent lines leaving the disk (.hi2vi/ excluded)" \
  || bad "the link upload wrong -- rc=$lk_rc $lk_r modes=$lk_modes keys=$lk_keys $(tail -2 "$LKW/b.txt") $(git -C "$LKA/.sikstack" status --porcelain | head -3)"
lk_m=$(fake_mark "$LKW"); lk "$LKA" next > "$LKW/b2.txt"; lk_rc=$?; lk_r=$(lk_check "$LKA/.sikstack" "$lk_m" next "$(grep '^store=' "$LKW/b2.txt")")
[ "$lk_rc" = 0 ] && [ "$lk_r" = ok ] && ok "next prints store=cloud server=<server> project=<id> in a linked checkout, and its head request sends X-Sikstack-Base: <synced head>" \
  || bad "next's store line or X-Sikstack-Base wrong -- rc=$lk_rc $lk_r"
lk_ref "an already-linked checkout" '^this checkout is already linked \(store=cloud server=' "$LKB/.sikstack" "$LKA/.sikstack/scripts/workflow.py" link "$LKU" --paste-key
# (f) 0.14.0: worktree start, teardown and phase reopen run in a linked checkout, and gate and merge-finish answer
# one line: Test 43 proves each against two checkouts of a multi-repo host.
# (c) a second checkout: an unused install joins (the fetch paged, following rest); a used one is refused with the list.
fake_post "$LKS" /_fake/control '{"fetch_page": 4000}'; lk_m=$(fake_mark "$LKW"); printf '%s\n' "$LKK" | lk "$LKB" link "$LKU" --paste-key > "$LKW/c.txt"; lk_rc=$?; lk_r=$(lk_check "$LKB/.sikstack" "$lk_m" join)
fake_post "$LKS" /_fake/control '{"fetch_page": null}'
[ "$lk_rc" = 0 ] && [ "$lk_r" = ok ] && grep -q "^linked: joined sikstack's workspace ([0-9]* file(s) taken from sikstack, this unused install's seed files replaced)" "$LKW/c.txt" \
  && [ -f "$LKB/.sikstack/works/phases/active/P1/topics/big-2.md" ] && grep -qF 'One' "$LKB/.sikstack/works/backlog.md" \
  && ok "a second checkout joins from an unused install: its seed files give way, every file is taken from sikstack (fetch pages followed through rest) and the generated files are rebuilt" \
  || bad "the unused install did not join -- rc=$lk_rc $lk_r $(tail -3 "$LKW/c.txt")"
lk_t1=$(lk_tree "$LKC/.sikstack"); lk_m=$(fake_mark "$LKW"); printf '%s\n' "$LKK" | lk "$LKC" link "$LKU" --paste-key > "$LKW/c2.txt"; lk_rc=$?; lk_t2=$(lk_tree "$LKC/.sikstack")
[ "$lk_rc" = 1 ] && grep -q "^link refuses: sikstack already holds this project's workspace (r[0-9]*), and [0-9]* path(s) here differ from it" "$LKW/c2.txt" \
  && grep -qx 'differs  works/phases/active/P1/phase.json' "$LKW/c2.txt" && [ "$lk_t1" = "$lk_t2" ] && [ ! -e "$LKC/.sikstack/.hi2vi" ] \
  && ok "a used checkout is refused at the join with the list of differing paths, and nothing is written" \
  || bad "a used checkout's join was not refused with the list -- rc=$lk_rc $(head -4 "$LKW/c2.txt")"
lk_nosock "$LKB/.sikstack/scripts/workflow.py" unlink --from-disk > "$LKW/c3.txt"; lk_rc=$?
[ "$lk_rc" = 0 ] && [ ! -e "$LKB/.sikstack/.hi2vi" ] && grep -q '^unlinked from the disk, offline: changes made in sikstack after r[0-9]* are not on this disk' "$LKW/c3.txt" \
  && grep -qx 'local mode: the files on disk are the truth again; commit them (git -C .sikstack add -A && git -C .sikstack commit)' "$LKW/c3.txt" \
  && ok "unlink --from-disk runs offline (no socket), removes .hi2vi/ and says what the disk cannot hold" \
  || bad "unlink --from-disk wrong -- rc=$lk_rc $(head -3 "$LKW/c3.txt")"
lk_commit "$LKB" unlinked; lk_m=$(fake_mark "$LKW"); printf '%s\n' "$LKK" | lk "$LKB" link "$LKU" --paste-key > "$LKW/c4.txt"; lk_rc=$?; lk_r=$(lk_check "$LKB/.sikstack" "$lk_m" synced)
[ "$lk_rc" = 0 ] && [ "$lk_r" = ok ] && grep -q "^linked: joined sikstack's workspace (0 file(s) taken from sikstack)" "$LKW/c4.txt" \
  && ok "a checkout whose files equal sikstack's joins with nothing taken" || bad "an equal set did not join -- rc=$lk_rc $lk_r $(tail -2 "$LKW/c4.txt")"
# A typed id is resolved after the begin step's pull: a brief id names what another checkout made since this one
# last pulled, on the first try (A makes each record, then B's very next command names it by its brief form).
lk_bad=""
lk_brief() {  # lk_brief <A's command> <B's command> <B's expected line ERE>
  _a=$1; _b=$2; _x=$3
  # shellcheck disable=SC2086
  lk "$LKA" $_a > "$LKW/br-a.txt" || lk_bad="$lk_bad [A: $_a: $(tail -1 "$LKW/br-a.txt")]"
  # shellcheck disable=SC2086
  lk "$LKB" $_b > "$LKW/br-b.txt"; _rc=$?
  { [ "$_rc" = 0 ] && grep -qE "$_x" "$LKW/br-b.txt"; } || lk_bad="$lk_bad [B: $_b: rc=$_rc $(head -1 "$LKW/br-b.txt")]"
}
lk_brief "phase new --phase 7-ab --name Brief --objective toy" "section 7" '^ +[0-9]+  Objective$'
lk_brief "slice new --phase P7-ab --slice P7-ab.S1 --name s" "route 7.S1" '^slice=P7-ab\.S1$'
lk_brief "agenda-add --id 7-ef --title brief --author person:smoke" "agenda-solve 7 --outcome done" '^solved A7-ef'
[ -z "$lk_bad" ] \
  && ok "in a linked checkout a brief id names what another checkout made since the last pull, on the first try: a phase number (section 7), a slice's brief phase part (route 7.S1) and an agenda item's (agenda-solve 7)" \
  || bad "a brief id was resolved against the stale disk, before the pull --$lk_bad"
# A number unique on B's stale disk but shared once the pull lands is refused with the list, one line; the
# refusal still runs the commit step (no journal left, the pull recorded, nothing sent), and the full id runs.
( lk "$LKA" phase new --phase 7-zz --name Twin --objective toy >/dev/null )
lk_m=$(fake_mark "$LKW"); lk "$LKB" section 7 > "$LKW/br-c.txt"; lk_rc=$?; lk_r=$(lk_check "$LKB/.sikstack" "$lk_m" quiet)
lk_m=$(fake_mark "$LKW"); lk "$LKB" section 7-zz > "$LKW/br-d.txt"; lk_rc2=$?; lk_r2=$(lk_check "$LKB/.sikstack" "$lk_m" quiet)
lk "$LKA" route 7-ab.S1 > "$LKW/br-e.txt"; lk_rc3=$?
[ "$lk_rc" = 1 ] && [ "$(grep -c '' "$LKW/br-c.txt")" = 1 ] && grep -qx "'7' names 2 phases numbered 7: P7-ab, P7-zz -- type the tail (e.g. P7-ab or 7-ab)" "$LKW/br-c.txt" \
  && [ "$lk_r" = ok ] && [ "$lk_rc2" = 0 ] && grep -qE '^ +[0-9]+  Objective$' "$LKW/br-d.txt" && [ "$lk_r2" = ok ] \
  && [ "$lk_rc3" = 0 ] && grep -qx 'slice=P7-ab.S1' "$LKW/br-e.txt" \
  && ok "a brief id unique on the stale disk but shared after the pull is refused with the list in one line, exit 1; the commit step still runs (no journal left, the pull recorded, nothing sent); the full id then runs, and a tailed brief id of a record on the disk still resolves" \
  || bad "a number shared after the pull was not refused cleanly -- rc=$lk_rc/$lk_rc2/$lk_rc3 $lk_r / $lk_r2 $(head -2 "$LKW/br-c.txt")"
# (d) sync in A: a stale write (409) beside a clean change on each side.
lk_p=works/phases/active/P1/intent.md; printf 'changed here\n' >> "$LKA/.sikstack/$lk_p"
fake_post "$LKS" /_fake/control "{\"race\": {\"path\": \"$lk_p\", \"content\": \"changed in sikstack by another checkout\\n\"}}"
lk "$LKA" next > "$LKW/d0.txt"; lk_rc0=$?
lk_put works/phases/active/P1/topics/cloud.md 'written in sikstack
'; printf 'written here\n' > "$LKA/.sikstack/works/phases/active/P1/topics/local.md"
lk_v=$(lk_revs); lk_m=$(fake_mark "$LKW"); lk "$LKA" sync > "$LKW/d.txt"; lk_rc=$?
lk_r=$(lk_check "$LKA/.sikstack" "$lk_m" clean works/phases/active/P1/topics/cloud.md works/phases/active/P1/topics/local.md)
lk_r2=$(lk_check "$LKA/.sikstack" "$lk_m" stale "$lk_p" 'changed in sikstack by another checkout
' "$lk_v")
[ "$lk_rc0" = 1 ] && [ "$lk_rc" = 1 ] && [ "$lk_r" = ok ] && [ "$lk_r2" = ok ] \
  && grep -qE "^differs  $lk_p  here: changed since r[0-9]+ \(.+\)  sikstack: r[0-9]+$" "$LKW/d.txt" && [ "$(grep -cE '^(differs|here only|cloud only|deleted|interrupted)' "$LKW/d.txt")" = 1 ] \
  && ok "sync pulls the clean sikstack change, pushes the clean local one, and lists the stale write (differs, both sides' facts), resolving nothing: exit 1" \
  || bad "sync's list wrong -- rc=$lk_rc0/$lk_rc $lk_r / $lk_r2 / $(head -4 "$LKW/d.txt")"
lk "$LKA" sync --diff "$lk_p" > "$LKW/d2.txt"; lk_rc=$?
[ "$lk_rc" = 0 ] && grep -qx -- '-changed in sikstack by another checkout' "$LKW/d2.txt" && grep -qx -- '+changed here' "$LKW/d2.txt" && grep -q "^--- sikstack/$lk_p (r[0-9]*)" "$LKW/d2.txt" \
  && ok "sync --diff shows sikstack's copy against the disk as a unified diff" || bad "sync --diff wrong -- rc=$lk_rc $(head -5 "$LKW/d2.txt")"
lk_v=$(lk_revs); lk_m=$(fake_mark "$LKW"); lk "$LKA" sync --keep local > "$LKW/d3.txt"; lk_rc=$?; lk_r=$(lk_check "$LKA/.sikstack" "$lk_m" revs "$lk_v")
lk "$LKA" next > "$LKW/d4.txt"; lk_rc2=$?
[ "$lk_rc" != 0 ] && [ "$(grep -c '' "$LKW/d3.txt")" = 1 ] && grep -q '^sync --keep needs at least one path' "$LKW/d3.txt" && [ "$lk_r" = ok ] \
  && [ "$lk_rc2" = 1 ] && grep -q '^1 files differ between this checkout and sikstack: run sync' "$LKW/d4.txt" \
  && ok "sync --keep with no path is refused with one line and nothing sent; the stale write still stops the next command" \
  || bad "sync --keep without a path was not refused -- rc=$lk_rc/$lk_rc2 $lk_r $(head -2 "$LKW/d3.txt") / $(head -1 "$LKW/d4.txt")"
# --keep takes only a file on one side or the other: a folder, or a path on neither side, is refused with one line,
# nothing sent and nothing written (never "sikstack holds it now", never a traceback); so is --diff on a folder.
lk_bad=""
for lk_args in "--keep local works/agenda" "--keep local works/no-such-file.md" "--keep cloud works/agenda" "--keep cloud works/no-such-file.md" "--diff works/agenda"; do
  lk_v=$(lk_revs); lk_m=$(fake_mark "$LKW"); lk_t1=$(lk_tree "$LKA/.sikstack")
  # shellcheck disable=SC2086
  lk "$LKA" sync $lk_args > "$LKW/d9.txt"; lk_rc=$?; lk_t2=$(lk_tree "$LKA/.sikstack"); lk_r=$(lk_check "$LKA/.sikstack" "$lk_m" revs "$lk_v")
  case "$lk_args" in *agenda) lk_want='^works/agenda is a folder: sync takes file paths, one by one as sync lists them \(nothing was changed\)$' ;;
    *) lk_want='^sync --keep refused: works/no-such-file\.md names no file here or in sikstack; it takes the file paths sync lists \(nothing was changed\)$' ;; esac
  { [ "$lk_rc" = 1 ] && [ "$(grep -c '' "$LKW/d9.txt")" = 1 ] && grep -qE "$lk_want" "$LKW/d9.txt" && [ "$lk_r" = ok ] && [ "$lk_t1" = "$lk_t2" ]; } \
    || lk_bad="$lk_bad [sync $lk_args: rc=$lk_rc $lk_r $(head -1 "$LKW/d9.txt")]"
done
lk "$LKA" next > "$LKW/d4.txt"; lk_rc2=$?
[ -z "$lk_bad" ] && [ "$lk_rc2" = 1 ] && grep -q '^1 files differ between this checkout and sikstack: run sync' "$LKW/d4.txt" \
  && ok "sync --keep local|cloud on a folder or on a path on neither side, and sync --diff on a folder, are refused with one line each, nothing sent, the tree unchanged; the stale write still waits" \
  || bad "sync --keep on a folder or an unknown path was not refused --$lk_bad rc=$lk_rc2 $(head -1 "$LKW/d4.txt")"
lk_m=$(fake_mark "$LKW"); lk "$LKA" sync --keep local "$lk_p" > "$LKW/d5.txt"; lk_rc=$?; lk_r=$(lk_check "$LKA/.sikstack" "$lk_m" kept-local "$lk_p")
lk_m=$(fake_mark "$LKW"); lk "$LKA" sync > "$LKW/d6.txt"; lk_rc2=$?; lk_r2=$(lk_check "$LKA/.sikstack" "$lk_m" synced)
lk "$LKA" sync --status > "$LKW/d7.txt"; lk_rc3=$?
[ "$lk_rc" = 0 ] && [ "$lk_r" = ok ] && [ "$lk_rc2" = 0 ] && [ "$lk_r2" = ok ] && grep -q '^in sync: ' "$LKW/d6.txt" && grep -qE '^in sync: head=r([0-9]+) base=r\1$' "$LKW/d5.txt" && [ "$lk_rc3" = 0 ] \
  && grep -qxE "store=cloud server=$LKS project=proj-1 head=r([0-9]+) base=r\1 here=0 differ=0 inbox=0" "$LKW/d7.txt" \
  && ok "sync --keep local <path> pushes the disk's copy over sikstack's revision (recorded as that command); then sync is clean and sync --status reads head=base, here=0 differ=0" \
  || bad "sync --keep local wrong -- rc=$lk_rc/$lk_rc2/$lk_rc3 $lk_r / $lk_r2 / $(cat "$LKW/d7.txt")"
printf 'changed here again\n' >> "$LKA/.sikstack/$lk_p"
fake_post "$LKS" /_fake/control "{\"race\": {\"path\": \"$lk_p\", \"content\": \"sikstack wins this one\\n\"}}"; lk "$LKA" next >/dev/null
lk_m=$(fake_mark "$LKW"); lk "$LKA" sync --keep cloud "$lk_p" > "$LKW/d8.txt"; lk_rc=$?; lk_r=$(lk_check "$LKA/.sikstack" "$lk_m" kept-cloud "$lk_p" 'sikstack wins this one
')
lk_m=$(fake_mark "$LKW"); lk "$LKA" next >/dev/null; lk_rc2=$?; lk_r2=$(lk_check "$LKA/.sikstack" "$lk_m" synced)
[ "$lk_rc" = 0 ] && [ "$lk_r" = ok ] && [ "$lk_rc2" = 0 ] && [ "$lk_r2" = ok ] \
  && ok "sync --keep cloud <path> writes sikstack's copy over the disk, and the next command runs synced" \
  || bad "sync --keep cloud wrong -- rc=$lk_rc/$lk_rc2 $lk_r / $lk_r2 $(tail -2 "$LKW/d8.txt")"
# An interrupted command: sync lists its files as interrupted and pushes none of them until --keep.
( cd "$LKA" && XDG_CONFIG_HOME="$LKX" python3 - agenda-add --title killed --author person:smoke <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("workflow_engine", __import__("os").environ["ENG"])
mod = importlib.util.module_from_spec(spec)
sys.modules["workflow_engine"] = mod
spec.loader.exec_module(mod)
agenda = sys.modules["wf_agenda_parsers"]  # the agenda part whose parser runs the verb
real = agenda.agenda_add
def crash(args):
    real(args)
    os._exit(9)
agenda.agenda_add = crash
sys.exit(mod.main(sys.argv[1:]))
PY
) >> "$LK_OUT" 2>&1
lk_v=$(lk_revs); lk_m=$(fake_mark "$LKW"); lk "$LKA" sync > "$LKW/e.txt"; lk_rc=$?; lk_r=$(lk_check "$LKA/.sikstack" "$lk_m" interrupted "$lk_v")
lk_ip=$(grep '^interrupted  ' "$LKW/e.txt" | awk '{print $2}' | tr '\n' ' ')
[ "$lk_rc" = 1 ] && [ "$lk_r" = ok ] && echo "$lk_ip" | grep -q 'works/agenda/.*/agenda.json' \
  && ok "after a command killed midway, sync lists its files as interrupted and pushes none of them (the journal stays running)" \
  || bad "sync did not hold the interrupted files -- rc=$lk_rc $lk_r $(head -3 "$LKW/e.txt")"
# shellcheck disable=SC2086
lk_m=$(fake_mark "$LKW"); lk "$LKA" sync --keep local $lk_ip > "$LKW/e2.txt"; lk_rc=$?; lk_r0=$(lk_check "$LKA/.sikstack" "$lk_m" kept-append)
lk_m=$(fake_mark "$LKW"); lk "$LKA" next >/dev/null; lk_rc2=$?; lk_r=$(lk_check "$LKA/.sikstack" "$lk_m" synced)
[ "$lk_rc" = 0 ] && [ "$lk_rc2" = 0 ] && [ "$lk_r0" = ok ] && [ "$lk_r" = ok ] && grep -q '^the interrupted command (agenda-add --title killed' "$LKW/e2.txt" \
  && ok "sync --keep local on the interrupted files pushes them (works/events.jsonl as its new lines, never a put), clears the journal, and the next command runs synced" \
  || bad "resolving the interrupted state wrong -- rc=$lk_rc/$lk_rc2 $lk_r0 / $lk_r $(head -3 "$LKW/e2.txt")"
# (e) unlink: refused on a mismatch (still linked), then the way back to local mode.
printf 'one more\n' >> "$LKA/.sikstack/$lk_p"
fake_post "$LKS" /_fake/control "{\"race\": {\"path\": \"$lk_p\", \"content\": \"and another\\n\"}}"; lk "$LKA" next >/dev/null
lk "$LKA" unlink > "$LKW/g.txt"; lk_rc=$?
[ "$lk_rc" = 1 ] && grep -qx '\[cloud\]' "$LKA/.sikstack/config.toml" && grep -q '^unlink refused, the checkout is still linked: 1 files differ between this checkout and sikstack' "$LKW/g.txt" \
  && ok "unlink refuses on a mismatch with one line, and the checkout stays linked" || bad "unlink did not refuse on a mismatch -- rc=$lk_rc $(head -2 "$LKW/g.txt")"
lk "$LKA" sync --keep local "$lk_p" >/dev/null
lk_m=$(fake_mark "$LKW"); lk "$LKA" unlink > "$LKW/g2.txt"; lk_rc=$?
lk "$LKA" check --no-rebuild > "$LKW/g3.txt"; lk_rc2=$?
lk_in=""; for c in "next" "phase new --phase P2 --name Two --objective toy" "agenda-add --title local --author person:smoke" "check"; do
  # shellcheck disable=SC2086
  lk_nosock "$LKA/.sikstack/scripts/workflow.py" $c > "$LKW/g4.txt"; [ "$?" = 97 ] && lk_in="$lk_in [$c]"
done
[ "$lk_rc" = 0 ] && [ ! -e "$LKA/.sikstack/.hi2vi" ] && ! grep -qx '\[cloud\]' "$LKA/.sikstack/config.toml" && grep -qx 'local mode: the files on disk are the truth again; commit them (git -C .sikstack add -A && git -C .sikstack commit)' "$LKW/g2.txt" \
  && [ "$lk_rc2" = 0 ] && [ -z "$lk_in" ] && [ -d "$LKA/.sikstack/works/phases/active/P2" ] && grep -qF "$LKS" "$LKX/sikstack/workspace-keys.json" \
  && ok "unlink pulls and pushes, removes .hi2vi/ and the [cloud] table and prints the one-commit line; the tree validates, local commands open no socket, and the key stays in user config" \
  || bad "unlink wrong -- rc=$lk_rc/$lk_rc2 nosock:$lk_in $(head -3 "$LKW/g2.txt") / $(tail -2 "$LKW/g3.txt")"
# The key file's mode is checked at every linked command too (B is linked): 0644 refuses before any request.
chmod 644 "$LKX/sikstack/workspace-keys.json"; lk_m=$(fake_mark "$LKW"); lk "$LKB" next > "$LKW/k.txt"; lk_rc=$?; chmod 600 "$LKX/sikstack/workspace-keys.json"
[ "$lk_rc" = 1 ] && grep -q 'workspace-keys.json can be read by group or others (mode 0644)' "$LKW/k.txt" && [ "$(lk_check "$LKB/.sikstack" "$lk_m" nothing)" = ok ] \
  && ok "a linked command with the key file at 0644 is refused with the chmod fix, before any request" \
  || bad "a 0644 key file was used by a linked command -- rc=$lk_rc $(head -2 "$LKW/k.txt")"
# (g) the key never reaches a tree (.hi2vi/ included), the output, the events or the fake's request log.
if grep -rqF "$LKK" "$LKA" "$LKB" "$LKC" "$LKR" "$LK_OUT" "$LKW/fake" "$LKW"/*.txt 2>/dev/null; then bad "the workspace key leaked into a tree, the output or the request log"
else ok "the workspace key appears nowhere in the checkouts (.hi2vi/ and events included), the commands' output or the fake's request log"; fi
kill "$LK_PID" 2>/dev/null; wait "$LK_PID" 2>/dev/null
echo "link test runtime: $(( $(date +%s) - lk_t0 ))s"

echo "== Test 104b: no commit waits without a product change, against the local fake sikstack -- in a linked multi-repo checkout (workflow_commits=none) a slice finished while no product file is uncommitted in the registered repo or the host (an untracked file in .sikstack/ and an excluded CLAUDE.local.md do not count) gets committed_at from its finish with one line and is absent from commits_waiting= with no mark-committed; a slice finished with an uncommitted file in the repo waits until mark-committed; local mode prints no line and writes no field =="
newtmp NCW; NCX="$NCW/xdg"; NCA="$NCW/a"; NCL="$NCW/local"
nc() { _h=$1; shift; ( cd "$_h" && XDG_CONFIG_HOME="$NCX" python3 "$ENG" "$@" ) 2>&1; }
# nc_install <host>: a multi-repo host with repo alpha, its workspace committed, P1 with two declared slices.
nc_install() { { mkdir -p "$1/alpha" && git -C "$1/alpha" init -q && git -C "$1/alpha" commit -q --allow-empty -m start \
  && mkhost "$1" && nc "$1" repo add alpha && nc "$1" phase new --phase P1 --name One --objective toy \
  && nc "$1" slice new --phase P1 --slice P1.S1 --name clean --depends-on none && nc "$1" slice new --phase P1 --slice P1.S2 --name dirty --depends-on none \
  && git -C "$1/.sikstack" add -A && git -C "$1/.sikstack" commit -qm install; } > "$1.setup.txt" 2>&1 || bad "no-change commit probe: the install of $1 failed -- $(tail -3 "$1.setup.txt")"; }
nc_install "$NCA"; nc_install "$NCL"
NCK="nochange-smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"; printf '%s\n' "$NCK" > "$NCW/key"; chmod 600 "$NCW/key"
python3 "$REPO_ROOT/tests/fake_sikstack.py" --dir "$NCW/fake" --port-file "$NCW/port" --key-file "$NCW/key" \
  --project proj-1 --org org-1 --lifetime 900 > "$NCW/fake.txt" 2>&1 &
NC_PID=$!
for _ in $(seq 1 100); do [ -s "$NCW/port" ] && break; sleep 0.1; done
NCS="http://127.0.0.1:$(cat "$NCW/port" 2>/dev/null)"
printf '%s\n' "$NCK" | nc "$NCA" link "$NCS/projects/proj-1" --paste-key > "$NCW/link.txt" || bad "no-change commit probe: the link failed -- $(tail -2 "$NCW/link.txt")"
nc_has() { python3 -c 'import json, sys; print("yes" if "committed_at" in json.load(open(sys.argv[1])) else "no")' "$1/.sikstack/works/phases/active/P1/slices/$2/slice.json"; }
# Workspace files that are no product: an untracked file in the workspace folder, and CLAUDE.local.md hidden by the
# host's info/exclude (as a nested install's own files are).
for h in "$NCA" "$NCL"; do
  printf 'scratch\n' > "$h/.sikstack/scratch.txt"; printf 'CLAUDE.local.md\n' >> "$h/.git/info/exclude"; printf '# local\n' > "$h/CLAUDE.local.md"
done
# (a) linked, nothing uncommitted in alpha or the host: the finish records the commit itself.
nc "$NCA" slice start P1.S1 >/dev/null; nc_f1=$(nc "$NCA" slice finish P1.S1 --outcome clean); nc_w1=$(nc "$NCA" next | grep '^commits_waiting=')
# (b) linked, an uncommitted file in alpha: the slice waits until mark-committed.
printf 'x\n' > "$NCA/alpha/app.py"
nc "$NCA" slice start P1.S2 >/dev/null; nc_f2=$(nc "$NCA" slice finish P1.S2 --outcome dirty); nc_w2=$(nc "$NCA" next | grep '^commits_waiting=')
nc_h2=$(nc_has "$NCA" P1.S2); nc "$NCA" mark-committed P1.S2 >/dev/null; nc_w3=$(nc "$NCA" next | grep '^commits_waiting=')
printf '%s\n' "$nc_f1" | grep -qx 'P1.S1: committed_at=.* -- no product file is uncommitted in the phase.s repos, so nothing waits for a commit (no mark-committed needed)' \
  && [ "$(nc_has "$NCA" P1.S1)" = yes ] && [ "$nc_w1" = "commits_waiting=none" ] \
  && ok "a linked finish with nothing uncommitted in the registered repo or the host (a .sikstack/ file and an excluded CLAUDE.local.md aside) records committed_at with one line; commits_waiting=none with no mark-committed" \
  || bad "the clean finish waits -- has=$(nc_has "$NCA" P1.S1) [$nc_w1] -- $nc_f1"
! printf '%s\n' "$nc_f2" | grep -q 'committed_at=' && [ "$nc_h2" = no ] && [ "$nc_w2" = "commits_waiting=P1.S2" ] && [ "$nc_w3" = "commits_waiting=none" ] \
  && ok "a linked finish with an uncommitted file in the registered repo records nothing and waits in commits_waiting= until mark-committed" \
  || bad "the dirty finish was recorded or never cleared -- has=$nc_h2 [$nc_w2] [$nc_w3] -- $nc_f2"
# (b2) linked, alpha's git status fails (a truncated index): the unknown answer, so the slice waits.
nc "$NCA" slice new --phase P1 --slice P1.S3 --name unreadable --depends-on none >/dev/null; printf 'x' > "$NCA/alpha/.git/index"
nc "$NCA" slice start P1.S3 >/dev/null; nc_f5=$(nc "$NCA" slice finish P1.S3 --outcome unreadable); nc_w5=$(nc "$NCA" next | grep '^commits_waiting=')
! git -C "$NCA/alpha" status --porcelain >/dev/null 2>&1 && ! printf '%s\n' "$nc_f5" | grep -q 'committed_at=' && [ "$(nc_has "$NCA" P1.S3)" = no ] && [ "$nc_w5" = "commits_waiting=P1.S3" ] \
  && ok "a linked finish where the registered repo's git status fails records nothing and waits in commits_waiting=" \
  || bad "a finish over an unreadable repo was recorded as clean -- has=$(nc_has "$NCA" P1.S3) [$nc_w5] -- $nc_f5"
# (c) local mode, the same clean tree: no line, no field.
nc "$NCL" slice start P1.S1 >/dev/null; nc_f4=$(nc "$NCL" slice finish P1.S1 --outcome clean)
! printf '%s\n' "$nc_f4" | grep -q 'committed_at' && ! grep -rq committed_at "$NCL/.sikstack/works" && ! nc "$NCL" next | grep -q 'commits_waiting' \
  && ok "local mode: the clean finish prints no commit line and writes no committed_at" \
  || bad "local mode wrote the linked record -- $nc_f4"
kill "$NC_PID" 2>/dev/null; wait "$NC_PID" 2>/dev/null
unset -f nc
