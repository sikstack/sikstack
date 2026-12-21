# tests/smoke/lib.sh: the smoke suite's environment and shared helpers, sourced once at the top of the script
# tests/smoke.sh assembles (SMOKE_DIR is this folder); smoke_end, the suite's last lines, runs after the chosen tests.

set -u
export PYTHONDONTWRITEBYTECODE=1   # no bytecode anywhere until the suite's own pycache prefix exists (below)

PLUGIN="${SMOKE_PLUGIN_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
REPO_ROOT="$PLUGIN"                       # the old suite's name for the source root
ENG="$PLUGIN/scripts/workflow.py"         # `sikstack`
ADP="$PLUGIN/adapters/claude_code/adapter.py"   # `sikstack-adapter`
SK="$PLUGIN/bin/sikstack"
SKA="$PLUGIN/bin/sikstack-adapter"
export PATH="$PLUGIN/bin:$PATH"   # the bare commands the engine prints (`sikstack ...`) run as printed
export ENG ADP PLUGIN
unset SIKSTACK_ROOT WORKFLOW_CMD
# A refused command's own line is what most tests read, so the friction offer the engine adds after it (one line naming
# /sikstack:feedback) is held off here, the way an engine run inside another holds it off; Test 29(g) lifts it and
# checks the offer itself.
export SIKSTACK_NO_OFFER=1
# A phase stream refreshes the default checkout in a detached refresher (scripts/wf_refresh.py); here it runs in the
# foreground, so a check reads the default checkout right after a stream command. Test 91 unsets it.
export SIKSTACK_REFRESH_SYNC=1
# The cloud tests' clock. SIKSTACK_TEST_TIME_SCALE is test-only: the engine (wf_net.CLOUD_TIME_SCALE) and the fake
# sikstack run every network wait that many times as long and keep every byte count, so a stall, a drip and a slow
# transfer keep their shape against the limits. One value for every entry point (smoke.sh, a named set, the runner,
# CI); set it outside to try another, or to 1 for the shipped clock. SMOKE_SCALE is the scale the engine reads (1 for
# anything not a number in (0, 1)). sc <seconds> prints that wait on this clock as the engine's lines print it (%g);
# sc_ms <seconds> in whole milliseconds; now_ms a wall clock in milliseconds (bash 5's EPOCHREALTIME, else python3:
# bash 3.2 has none); ms_s <ms> as seconds.
export SIKSTACK_TEST_TIME_SCALE="${SIKSTACK_TEST_TIME_SCALE-0.1}"
SMOKE_SCALE=$(python3 -c 'import os
try:
    s = float(os.environ.get("SIKSTACK_TEST_TIME_SCALE", ""))
except ValueError:
    s = 1
print(repr(s) if 0 < s < 1 else 1)')
sc() { awk -v v="$1" -v s="$SMOKE_SCALE" 'BEGIN { printf "%g", v * s }'; }
sc_ms() { awk -v v="$1" -v s="$SMOKE_SCALE" 'BEGIN { printf "%d", v * s * 1000 + 0.5 }'; }
now_ms() {
  if [ -n "${EPOCHREALTIME:-}" ]; then local _t=${EPOCHREALTIME/[.,]/}; echo $(( _t / 1000 ))
  else python3 -c 'import time; print(int(time.time() * 1000))'; fi
}
ms_s() { awk -v m="$1" 'BEGIN { printf "%.2f", m / 1000 }'; }

FAILS=0
TMPDIRS=()
# The suite's exit first kills the suite shell's own running background jobs (`jobs -pr`), for example Test 33's
# fake when Test 33 runs without 33b.
cleanup() {
  local _jobs; _jobs=$(jobs -pr); [ -z "$_jobs" ] || { kill $_jobs 2>/dev/null; wait $_jobs 2>/dev/null; }
  for d in "${TMPDIRS[@]:-}"; do [ -n "${d:-}" ] && rm -rf "$d"; done
}
trap cleanup EXIT

ok()  { printf 'PASS: %s\n' "$1"; }
bad() { printf 'FAIL: %s\n' "$1"; FAILS=$((FAILS + 1)); }
newtmp() { local _d; _d=$(mktemp -d); TMPDIRS+=("$_d"); printf -v "$1" '%s' "$_d"; }
sha_stdin() {
  if command -v shasum >/dev/null 2>&1; then shasum -a 256 | awk '{print $1}'
  else sha256sum | awk '{print $1}'; fi
}
sha() {
  if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}'
  else sha256sum "$1" | awk '{print $1}'; fi
}
engine_src() { cat "$PLUGIN"/scripts/*.py; }
# The adapter owns route, meter and compact-resume; a wrapper that runs both picks the entry by the first word.
wf_entry() { case "$1" in route|meter|compact-resume) printf '%s' "$ADP" ;; *) printf '%s' "$ENG" ;; esac; }
# git reads one scratch global config here: an identity (CI has none), `main` as the first branch, no user hooks.
newtmp GITHOME
# Python's bytecode goes to one scratch pycache prefix, removed with GITHOME: the engine, the adapter and the hooks
# reuse it from their second start on (about half a start) and write nothing beside their sources, and nothing
# reaches the machine's own Python cache. A check that needs another rule sets its own for that call (Test 27).
unset PYTHONDONTWRITEBYTECODE
export PYTHONPYCACHEPREFIX="$GITHOME/pycache"
printf '[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n' > "$GITHOME/gitconfig"
export GIT_CONFIG_GLOBAL="$GITHOME/gitconfig" GIT_CONFIG_NOSYSTEM=1
# link finds the plugin's data folder by itself (0.13.0: --data-dir, else $CLAUDE_PLUGIN_DATA, else
# ${CLAUDE_CONFIG_DIR:-~/.claude}/plugins/data/sikstack-sikstack), so no test may reach the user's own: a scratch
# config folder, and no plugin data variable from the session that runs the suite. Nor the machine's shared engine
# (scripts/wf_shared.py: ~/.local/bin and ~/.local/share/sikstack): $SIKSTACK_LOCAL stands in for ~/.local, here a
# path below a plain file, which no one can make (root included), so no hook or setup here installs a shared engine and
# every engine copy a test makes runs itself, whatever ran before it. Test 111 points it at its own folders.
: > "$GITHOME/no-shared-engine"
export CLAUDE_CONFIG_DIR="$GITHOME/claude-config" SIKSTACK_LOCAL="$GITHOME/no-shared-engine/local"
unset CLAUDE_PLUGIN_DATA PLUGIN_DATA SIKSTACK_HARNESS SIKSTACK_HARNESS_ROOT
# mkhost <dir>: a scratch product repo at <dir> (one empty commit) with its workspace made by `sikstack init`.
mkhost() {
  mkdir -p "$1" && git -C "$1" init -q \
    && { git -C "$1" rev-parse -q --verify HEAD >/dev/null || git -C "$1" commit -q --allow-empty -m "chore: start"; } \
    && ( cd "$1" && python3 "$ENG" init >/dev/null )
}
# mkrec <dir> <P> [--kind read] [--merge '<json>']: write a valid pass record (topics/review-record.json, P125) for P at
# its phase scope tip, run from <dir> (a workspace's repo, host or worktree): what a phase with product files needs
# before its pass, its gate opens or a PR is recorded before the pass (tests/write_record.py).
mkrec() { local _d=$1; shift; ( cd "$_d" && python3 "$PLUGIN/tests/write_record.py" "$@" >/dev/null ); }
# mkws <var>: a workspace for a test that once ran on an at-root install. The variable names a folder to make
# (or an empty one); the repo goes there and the variable is set to its `.sikstack/`, the state folder.
mkws() { local _h="${!1}"; mkhost "$_h" || return 1; printf -v "$1" '%s' "$_h/.sikstack"; }
# set_link <.sikstack> <server>: write the cloud link the way `link` does, as config.toml's [cloud] table (replacing one).
set_link() { python3 - "$1/config.toml" "$2" <<'PY'
import re, sys
path, server = sys.argv[1:]
text = re.sub(r"\n*\[cloud\]\n(?:[^\[\n][^\n]*\n|\n)*", "\n", open(path).read()).rstrip("\n") + "\n"
open(path, "w").write(text + f'\n[cloud]\nschema = 1\nserver = "{server}"\norg_id = "org-1"\nproject_id = "proj-1"\nlinked_at = "2026-11-18T00:00:00Z"\n')
PY
}

# dp_build <folder> <recording file> [no-mark] [commit] [dirty]: a small design build at <folder>/out. Its source
# commit is the folder's repo HEAD when it sits in one (as build.mjs stamps it), else a fixed one; [commit] overrides
# it (none: no source at all), [dirty] marks the tree dirty. Two pages share a route, as the real build's do.
dp_build() { mkdir -p "$1/out/_next/static" "$1/out/system" && printf '<html>%s</html>\n' "$1" > "$1/out/index.html" \
  && printf 'x' > "$1/out/_next/static/a.js" && printf '<html>system</html>\n' > "$1/out/system/index.html" \
  && python3 - "$1/out/manifest.json" "$2" "${3:-}" "${4:-$(git -C "$1" rev-parse HEAD 2>/dev/null || echo 0123456789abcdef0123)}" "${5:-}" <<'PY2'
import json, sys
path, rec, nomark, commit, dirty = sys.argv[1:]
m = {"source": {"repo": "prod", "commit": commit, "branch": "main", "dirty": bool(dirty)},
     "recording": {"file": rec, "name": "x"},
     "pages": [{"name": "All pages", "route": "/", "entry": "/"},
               {"name": "Feedback item", "route": "/f/[id]", "entry": "/f/1/", "states": [{"key": "a", "label": "A"}]},
               {"name": "Feedback item on the agenda", "route": "/f/[id]", "entry": "/f/2/"},
               {"name": "Design", "route": "/d", "entry": "/d/"},
               {"name": "System", "route": "/system", "entry": "/system/"}]}
if commit == "none":
    del m["source"]
if not nomark:
    m = {"$design": "sikstack-design-build", **m}
open(path, "w").write(json.dumps(m))
PY2
}

# The helpers several area files share, each taking what the area once bound (its scratch folder, its fake's address).
# tree_sha <dir>: every file's sha under <dir>, its .git aside. truth_tree <dir>: the truth set's (works/, docs/) short
# shas, less the generated works/backlog.md, index.json and state.json (a rebuild stamps them) and the event log (any
# landed command evicts its sent lines). code_of <file>: the first `code: <CODE> ...` line's code.
tree_sha() { ( cd "$1" && find . -path ./.git -prune -o -type f -print | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f")"; done ); }
truth_tree() { ( cd "$1" && find works docs -type f 2>/dev/null | grep -v -x -e works/backlog.md -e works/index.json -e works/state.json -e works/events.jsonl | LC_ALL=C sort | while read -r f; do printf '%s %s\n' "$f" "$(sha "$f" | cut -c1-16)"; done ); }
code_of() { sed -n 's/^code: \([A-Z0-9-]*\) .*/\1/p' "$1" | head -1; }
# shot_copy <repo or ""> <branch> <file> [ext]: the name of pr preview's copy of that file's bytes for that branch in
# topics (wf_pr_preview.preview_copy: pr-preview.<8 hex of sha256(repo NUL branch)>.<16 hex of the bytes' sha256>.<ext>,
# png by default). pv_md <phase.json> <repo or ""> <branch>: the full path of the local preview its entry names ("" if none).
shot_copy() { python3 -c 'import hashlib,sys; print("pr-preview.%s.%s.%s" % (hashlib.sha256((sys.argv[1] + "\0" + sys.argv[2]).encode()).hexdigest()[:8], hashlib.sha256(open(sys.argv[3], "rb").read()).hexdigest()[:16], sys.argv[4]))' "$1" "$2" "$3" "${4:-png}"; }
pv_md() { python3 -c 'import json,os,sys; p=next((e["path"] for e in json.load(open(sys.argv[1])).get("previews") or [] if e["repo"] == (sys.argv[2] or None) and e["branch"] == sys.argv[3]), None); print(os.path.join(os.path.dirname(sys.argv[1]), p) if p else "")' "$@"; }
# agenda_key <.sikstack> <AID> <key>: one key of the agenda's agenda.json (<absent> when it holds none).
agenda_key() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2], "<absent>"))' "$1/works/agenda/$2/agenda.json" "$3"; }
# phase_field <host> <P> <a.b.0>: the JSON value at that dotted path of P's phase.json (null past its end).
phase_field() { python3 -c 'import json,sys
d = json.load(open(sys.argv[1]))
for k in sys.argv[2].split("."): d = d.get(k) if isinstance(d, dict) else (d[int(k)] if isinstance(d, list) and len(d) > int(k) else None)
print(json.dumps(d, sort_keys=True))' "$1/.sikstack/works/phases/active/$2/phase.json" "$3"; }
# The local fake sikstack (tests/fake_sikstack.py) a cloud test starts. fake_mark <dir>: how many requests its
# <dir>/fake/requests.jsonl holds (0 before the first). fake_ctl <server> <json>: a control post, its answer unread.
# fake_post <server> <path> <json>: a post that must answer 200. fake_get <server> <path>: a GET, a /_fake/file's
# content as stored, else the JSON answer. fake_head <server>: its head. ws_requests <log>: its workspace API requests.
# fake_commits <dir> <mark>: one line per commit request since <mark>: status, checkout, the command, its ops.
fake_mark() { if [ -f "$1/fake/requests.jsonl" ]; then grep -c '' "$1/fake/requests.jsonl"; else echo 0; fi; }
fake_ctl() { curl -s -X POST -H 'Content-Type: application/json' -d "$2" "$1/_fake/control" >/dev/null; }
fake_post() { python3 - "$1" "$2" "$3" <<'PY'
import http.client, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
conn.request("POST", sys.argv[2], sys.argv[3], {"Content-Type": "application/json"})
assert conn.getresponse().status == 200
PY
}
fake_get() { python3 - "$1" "$2" <<'PY'
import base64, http.client, json, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
conn.request("GET", sys.argv[2])
resp = conn.getresponse()
data = json.loads(resp.read() or b"{}")
if sys.argv[2].startswith("/_fake/file"):
    sys.stdout.write(base64.b64decode(data.get("content") or "").decode() if resp.status == 200 else "")
else:
    print(json.dumps(data))
PY
}
fake_head() { fake_get "$1" /_fake/state | python3 -c 'import json, sys; print(json.load(sys.stdin)["head"])'; }
ws_requests() { grep -c '"path": "/api/workspace/' "$1" 2>/dev/null || true; }
fake_commits() { python3 - "$1/fake/requests.jsonl" "$2" <<'PY'
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1]).read().splitlines()[int(sys.argv[2]):]]
for r in rows:
    if r["path"].endswith("/commit"):
        b = r["batch"]
        print(r["status"], r["checkout"], b.get("command"), "|", " ".join(f"{o['op']}:{o.get('to') or o.get('path')}" for o in b["ops"]))
PY
}

command -v git >/dev/null 2>&1 || { echo "git is required to run this smoke test"; exit 2; }

# smoke_end: the suite's end, after the chosen tests: the bytecode check, then the verdict and the exit.
smoke_end() {
# No bytecode beside anything the suite ran in its scratch folders: it all went to the suite's pycache prefix. Silent
# when it holds, so every named set keeps the same PASS lines.
pyc_left=$(for d in "${TMPDIRS[@]:-}"; do [ -n "$d" ] && [ -d "$d" ] && find "$d" -name __pycache__ -prune; done 2>/dev/null | head -3)
[ -z "$pyc_left" ] || bad "bytecode was written beside a source in a scratch folder (the suite's pycache prefix is $PYTHONPYCACHEPREFIX): $(printf '%s\n' "$pyc_left" | tr '\n' ' ')"
echo
if [ "$FAILS" -eq 0 ]; then
  echo "ALL SIKSTACK SMOKE TESTS PASSED"
  exit 0
else
  echo "$FAILS CHECK(S) FAILED"
  exit 1
fi
}
