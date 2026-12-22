#!/usr/bin/env bash
# sikstack local verification stack: doctor | up | signin [other] | seed | workspace <dir> | local <dir> | api [other] | approve [other] | expect | feature <name> | webkit | status | down
#
# Runs the whole product on loopback without touching the checkout: a throwaway
# postgres:17 container, the API on the host (scratch KB_ROOT),
# the design origin (server.design_serve), the web dev server, a local test account,
# and a headless playwright-cli session. The app is reached at sikstack.localhost:<web>
# and each design build on the user-pages domain, <name>.sikstackpage.localhost:<design>
# (a frame of the viewer at s-<sid>.sikstackpage.localhost:<design>): another site, as
# sikstack.page is from sikstack.com; the old hosts' pattern, <build>.design.sikstack.localhost:
# <design>, only redirects there, and only for a build published before the cutover (production's;
# SIKSTACK_VERIFY_LEGACY_CUTOVER at `up` moves it), else 404 (Chromium and WebKit resolve every *.localhost
# name to loopback; Next 16's dev guard allows **.localhost by default). Both test accounts' addresses are
# verified as they are made (verify_account), so they may invite. Every build's host serves the review frame
# under /_review/, its export built at `up` in a scratch copy of web/ into the home (review-frame/, removed by `down`).
# Every process starts from a scrubbed environment: no vendor API keys, no SMTP, no
# operator account, whatever the caller's shell exports.
# Everything it writes (state, logs, screenshots, the saved sign-in) lives under
# $SIKSTACK_VERIFY_HOME (default: one folder per checkout under ${TMPDIR}/sikstack-verify/).
# The container and the browser session are named after that home, so two homes run
# side by side, and `down` stops only what `up` recorded starting: each server leads its own
# process group, recorded at launch, and `down` signals that group while its leader's pid and
# start time still match the record; and the container it created.
set -uo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$SKILL_DIR/../../.." && pwd)"
_tmp="${TMPDIR:-/tmp}"; _tmp="${_tmp%/}"
abs() { # path: absolute and logically normalized (no ., .. or //), so every spelling names one home
  local p="$1" seg out="" IFS=/
  case "$p" in /*) ;; *) p="$PWD/$p" ;; esac
  for seg in $p; do
    case "$seg" in ""|.) ;; ..) out="${out%/*}" ;; *) out="$out/$seg" ;; esac
  done
  printf '%s\n' "${out:-/}"
}
hash8() { printf '%08x' "$(printf '%s' "$1" | cksum | cut -d' ' -f1)"; }
HOME_DIR="$(abs "${SIKSTACK_VERIFY_HOME:-$_tmp/sikstack-verify/$(hash8 "$REPO")}")"
STATE="$HOME_DIR/state.env"
OWNED="$HOME_DIR/owned.tsv" # pid <TAB> start time <TAB> pgid, one line per server group leader and member
CONTAINER="sikstack-verify-pg-$(hash8 "$HOME_DIR")"
SESSION="sikstack-verify-$(hash8 "$HOME_DIR")"
LABEL="sikstack-verify.home"
CLI_VERSION="0.1.25"
APP_HOST="sikstack.localhost"
PAGES_HOST="sikstackpage.localhost" # the user-pages domain on loopback: another site from APP_HOST
# The only variables the servers inherit; everything else (GOOGLE_API_KEY, GEMINI_API_KEY,
# KB_SMTP_*, KB_OPERATOR_*, KB_API_TOKEN, UV_ENV_FILE, ...) is dropped.
BASE_ENV=(PATH="$PATH" HOME="${HOME:-}" USER="${USER:-}" LOGNAME="${LOGNAME:-}" TMPDIR="$_tmp/"
  LANG="${LANG:-C.UTF-8}" TERM="${TERM:-dumb}" NEXT_TELEMETRY_DISABLED=1)

TOKENS="$HOME_DIR/api-tokens.env" # each account's cached API session token (0600), never printed; up and down remove it
# The API session every scripted call shares (exec'd by each python block, with API, ENV_FILE and TOKENS in its env):
# session(who) is the account's cached token, logging in only when none is cached; as_account(who, ...) makes one call
# with it, and a 401 on a cached token logs in once more and retries once. The API allows 20 logins per 15 minutes.
SESSION_PY='
import json, os, urllib.error, urllib.request
def _raw(method, path, data=None, token=None):
    req = urllib.request.Request(os.environ["API"] + path, method=method, data=data,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
def _lines(path):
    out = {}
    if os.path.exists(path):
        for line in open(path):
            k, _, v = line.strip().partition("=")
            out[k] = v.strip("\"")
    return out
def session(who, fresh=False):
    path = os.environ["TOKENS"]
    tokens = _lines(path)
    if not fresh and tokens.get(who):
        return tokens[who]
    env = _lines(os.environ["ENV_FILE"])
    status, body = _raw("POST", "/auth/login", json.dumps({"email": env[f"SIKSTACK_DEV_{who}_EMAIL"],
                                                           "password": env[f"SIKSTACK_DEV_{who}_PASSWORD"]}).encode())
    if status != 200:
        raise SystemExit(f"the {who.lower()} account login answered {status}")
    tokens = _lines(path)
    tokens[who] = json.loads(body)["token"]
    tmp = f"{path}.{os.getpid()}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("".join(f"{k}={v}\n" for k, v in tokens.items()))
    os.replace(tmp, path)
    return tokens[who]
def as_account(who, method, path, data=None):
    cached = bool(_lines(os.environ["TOKENS"]).get(who))
    status, body = _raw(method, path, data, session(who))
    if status == 401 and cached:
        status, body = _raw(method, path, data, session(who, fresh=True))
    return status, body
'

say() { printf '%s\n' "$*"; [ -n "${EV:-}" ] && [ -d "$EV" ] && printf '%s %s\n' "$(date +%H:%M:%S)" "$*" >>"$EV/run.log"; return 0; }
die() { [ -n "${UPPING:-}" ] && own_refresh; say "error: $*"; exit 1; }
listening() { lsof -nP -iTCP:"$1" -sTCP:LISTEN -t 2>/dev/null | head -1; }
who_listens() { lsof -nP -iTCP:"$1" -sTCP:LISTEN 2>/dev/null | awk 'NR==2{print $1" (pid "$2")"}'; }
PICKS="$_tmp/sikstack-verify" # every default home lives here: its state.env names the ports that run holds
held_by_homes() { # the ports other homes' state.env hold (an up picks them before it binds them)
  local f
  for f in "$PICKS"/*/state.env; do
    [ -f "$f" ] && [ "$(abs "$f")" != "$STATE" ] && sed -En "s/^(PG|API|WEB|DESIGN)_PORT='([0-9]+)'$/\2/p" "$f"
  done 2>/dev/null
  return 0
}
free_port() { # first port from $1 nobody listens on and no other home's state.env holds
  local p=$1 held; held=" $(held_by_homes | tr '\n' ' ') "
  while [ -n "$(listening "$p")" ] || case "$held" in *" $p "*) true ;; *) false ;; esac; do p=$((p + 1)); done
  echo "$p"
}
pick_lock() { # one up at a time picks its ports and writes them to its state.env, so two ups never pick the same
  local lock="$PICKS/.pick.lock" i=0; mkdir -p "$PICKS"
  until mkdir "$lock" 2>/dev/null; do
    [ -n "$(find "$lock" -maxdepth 0 -mmin +1 2>/dev/null)" ] && rmdir "$lock" 2>/dev/null && continue # a killed up's lock
    i=$((i + 1)); [ "$i" -gt 300 ] && die "another up holds $lock: wait, or remove it if no up runs"; sleep 0.2
  done
}
pick_unlock() { rmdir "$PICKS/.pick.lock" 2>/dev/null; return 0; }
serves_ours() { # port name: every listener on the port is a process this run started; else die naming the owner
  local p=$1 pid any=""
  for pid in $(lsof -nP -iTCP:"$p" -sTCP:LISTEN -t 2>/dev/null); do
    any=1; is_ours "$pid" && continue
    die "port $p ($2) is answered by $(basename "$(ps -o comm= -p "$pid" 2>/dev/null)") (pid $pid), not by this run: nothing seeded. Run '$0 down', then up again"
  done
  [ -n "$any" ] || die "nothing listens on port $p ($2)"
}
load_state() { # the names always come from the home, never from the file
  [ -f "$STATE" ] && . "$STATE"
  CONTAINER="sikstack-verify-pg-$(hash8 "$HOME_DIR")"; SESSION="sikstack-verify-$(hash8 "$HOME_DIR")"; return 0
}

# --- what this run started -------------------------------------------------------------
# Each server is launched as the leader of its own process group and recorded straight after $!, as
# "pid <TAB> start time <TAB> pgid" (a leader's pgid is its own pid); its group's members are recorded the
# same way. A start time survives exec, a command line does not: nothing here reads a command line to
# decide what is ours.
proc_start() { LC_ALL=C ps -o lstart= -p "$1" 2>/dev/null | sed 's/ *$//'; }
proc_pgid() { ps -o pgid= -p "$1" 2>/dev/null | tr -d ' '; }
proc_cmd() { ps -ww -o command= -p "$1" 2>/dev/null; } # for messages only
group_alive() { kill -0 -- "-$1" 2>/dev/null; }
group_members() { ps -A -o pid=,pgid= 2>/dev/null | awk -v g="$1" '$2==g{print $1}'; }
owned_line() { [ -f "$OWNED" ] && awk -F'\t' -v p="$1" '$1==p' "$OWNED" | tail -1; }
owned_groups() { [ -f "$OWNED" ] && awk -F'\t' '$1==$3{print $1}' "$OWNED" | sort -un; }
recorded() { # pid: alive, with the start time recorded for that pid
  local rec st; rec=$(owned_line "$1"); [ -n "$rec" ] || return 1
  st=$(proc_start "$1"); [ -n "$st" ] && [ "$st" = "$(printf '%s' "$rec" | cut -f2)" ]
}
group_ours() { # pgid: a group up launched, and still that group
  local g=$1 m
  owned_groups | grep -qx "$g" || return 1
  if [ -n "$(proc_start "$g")" ]; then recorded "$g"; return; fi # the leader lives: its start time decides
  # The leader is gone. Its pid (the group's id) is not reused while the group lives (POSIX fork()), but the
  # group may have ended and the id been taken since: only a live member the record names keeps it ours.
  group_alive "$g" || return 1
  for m in $(group_members "$g"); do
    recorded "$m" && [ "$(owned_line "$m" | cut -f3)" = "$g" ] && return 0
  done
  return 1
}
is_ours() { # pid: a process up recorded (pid and start time), or a member of a group that is still ours
  local g; recorded "$1" && return 0
  g=$(proc_pgid "$1"); [ -n "$g" ] && group_ours "$g"
}
launched() { # pid: record a server up has just started as the leader of its own group (called straight after $!)
  local st; st=$(proc_start "$1")
  [ -n "$st" ] && [ "$(proc_pgid "$1")" = "$1" ] || return 1
  printf '%s\t%s\t%s\n' "$1" "$st" "$1" >>"$OWNED"
}
own_refresh() { # record every member of this run's groups (pid, start time, pgid), while the groups are ours
  local g m st
  for g in $(owned_groups); do
    group_ours "$g" || continue
    for m in $(group_members "$g"); do
      recorded "$m" && continue
      st=$(proc_start "$m"); [ -n "$st" ] && printf '%s\t%s\t%s\n' "$m" "$st" "$g" >>"$OWNED"
    done
  done
  return 0
}
dev_lock_holders() { # pids holding this checkout's Next dev lock (Next 16 allows one next dev per web/)
  local lock
  for lock in "$REPO/web/.next/dev/lock" "$REPO/web/.next/lock"; do
    [ -e "$lock" ] && lsof -t -- "$lock" 2>/dev/null
  done | sort -u
}
wait_http() { # url seconds
  local i=0
  while [ "$i" -lt "$2" ]; do
    curl -fsS -o /dev/null "$1" 2>/dev/null && return 0
    sleep 1; i=$((i + 1))
  done
  return 1
}

doctor() {
  local bad=0 who pid
  docker info >/dev/null 2>&1 && say "ok   docker running" || { say "FIX  docker is not running: start Docker Desktop"; bad=1; }
  for t in uv pnpm node curl lsof; do
    command -v "$t" >/dev/null && say "ok   $t" || { say "FIX  $t is missing: install it"; bad=1; }
  done
  if [ ! -d "$REPO/web/node_modules" ]; then
    say "..   web/node_modules missing: pnpm --dir web install --frozen-lockfile"
    pnpm --dir "$REPO/web" install --frozen-lockfile >/dev/null 2>&1 && say "ok   web/node_modules installed" || { say "FIX  pnpm install failed"; bad=1; }
  else say "ok   web/node_modules"; fi
  if [ ! -d "$REPO/.venv" ]; then
    say "..   .venv missing: uv sync"
    (cd "$REPO" && uv sync >/dev/null 2>&1) && say "ok   .venv created" || { say "FIX  uv sync failed"; bad=1; }
  else say "ok   .venv"; fi
  if ! command -v playwright-cli >/dev/null; then
    say "..   playwright-cli missing: npm install -g @playwright/cli@$CLI_VERSION"
    npm install -g "@playwright/cli@$CLI_VERSION" >/dev/null 2>&1 && say "ok   playwright-cli installed" || { say "FIX  npm install -g @playwright/cli@$CLI_VERSION failed"; bad=1; }
  else say "ok   playwright-cli $(playwright-cli --version 2>/dev/null)"; fi
  for pid in $(dev_lock_holders); do
    if is_ours "$pid"; then say "ok   web/.next dev lock held by this run's next dev (pid $pid)"
    else
      say "FIX  a next dev already runs in this checkout's web/: $(proc_cmd "$pid" | cut -c1-80) (pid $pid). Next allows one per web/, on any port: stop it, or run this skill from another worktree"
      bad=1
    fi
  done
  for p in 3030 8766 3061; do
    who=$(who_listens "$p")
    if [ -z "$who" ]; then say "ok   port $p free"
    else say "note port $p is taken by $who (not ours: left alone); up uses port $(free_port "$p")"; fi
  done
  [ "$bad" = 0 ] && say "doctor: ready" || say "doctor: fix the FIX lines above"
  return "$bad"
}

write_state() {
  mkdir -p "$HOME_DIR"
  {
    echo "EV='$EV'"; echo "KB_ROOT_DIR='$KB_ROOT_DIR'"; echo "PG_PORT='$PG_PORT'"
    echo "API_PORT='$API_PORT'"; echo "WEB_PORT='$WEB_PORT'"; echo "API_PID='${API_PID:-}'"
    echo "WEB_PID='${WEB_PID:-}'"; echo "WEB='http://$APP_HOST:$WEB_PORT'"; echo "ENV_FILE='$ENV_FILE'"
    echo "DESIGN_PORT='${DESIGN_PORT:-}'"; echo "DESIGN_PID='${DESIGN_PID:-}'"; echo "DESIGN='${DESIGN:-}'"
    echo "DESIGN_LEGACY='${DESIGN_LEGACY:-}'"
    echo "CONTAINER='$CONTAINER'"; echo "CONTAINER_ID='${CONTAINER_ID:-}'"; echo "SESSION='$SESSION'"
  } >"$STATE"
}

# api_start <db url> [VAR=value...]: launch the API as its own process group (set -m for this launch only: bash sets
# the pgid before $! returns, so down stops it and all its children by that group, whatever the server execs into),
# record it and wait for /healthz. KB_PUBLIC_BASE_URL is the web's address (the sikstack connect page's links);
# SIKSTACK_VERIFY_WAITLIST=1 in the caller's environment turns the sign-up waitlist on. The design settings
# (DESIGN_ENV: the builds folder, the user-pages and legacy patterns, the app's origin, the secret) are the design
# origin's own.
api_start() {
  local db=$1; shift
  set -m
  (cd "$REPO" && exec env -i "${BASE_ENV[@]}" DATABASE_URL="$db" KB_ROOT="$KB_ROOT_DIR" \
    KB_STARTUP_REINDEX=false KB_PUBLIC_BASE_URL="http://$APP_HOST:$WEB_PORT" \
    KB_SIGNUP_WAITLIST="${SIKSTACK_VERIFY_WAITLIST:-false}" "${DESIGN_ENV[@]}" "$@" \
    nohup uv run uvicorn server.main:app --host 127.0.0.1 --port "$API_PORT") </dev/null >>"$EV/api.log" 2>&1 &
  API_PID=$!; set +m; launched "$API_PID" || die "the API did not start (see $EV/api.log)"; write_state
  wait_http "http://127.0.0.1:$API_PORT/healthz" 60 || die "API /healthz did not answer (see $EV/api.log)"
  own_refresh; serves_ours "$API_PORT" api
}

up() {
  if [ -f "$STATE" ]; then
    load_state
    if [ -n "${WEB_PID:-}" ] && is_ours "$WEB_PID"; then say "already up: $WEB (session $SESSION, evidence $EV)"; return 0; fi
    die "an earlier run left $STATE: run '$0 down' first (it stops only what that run started)"
  fi
  doctor >/dev/null || die "doctor failed: run '$0 doctor'"
  if [ -n "$(docker ps -aq --filter "name=^/$CONTAINER\$" 2>/dev/null)" ]; then
    die "a container named $CONTAINER exists that this home has no record of: left alone. Remove it yourself if it is yours, or set another SIKSTACK_VERIFY_HOME"
  fi
  EV="${1:-$HOME_DIR/runs/$(date +%Y%m%d-%H%M%S)}"
  mkdir -p "$EV/cli-output" || die "cannot create $EV"
  EV="$(cd "$EV" && pwd)"
  mkdir -p "$HOME_DIR"; rm -f "$OWNED"
  KB_ROOT_DIR="$HOME_DIR/kb-root"; rm -rf "$KB_ROOT_DIR"; mkdir -p "$KB_ROOT_DIR"
  ENV_FILE="$HOME_DIR/web.env"; rm -f "$ENV_FILE" "$TOKENS"; touch "$ENV_FILE"; chmod 600 "$ENV_FILE"
  # The ports are picked and written to state.env under one lock, so an up racing this one skips them (held_by_homes);
  # after each server answers, serves_ours checks the port is this run's before anything is seeded or reported ready.
  pick_lock
  PG_PORT=$(free_port 55471); API_PORT=$(free_port 8766); WEB_PORT=$(free_port 3030); DESIGN_PORT=$(free_port 3061)
  while [ "$DESIGN_PORT" = "$WEB_PORT" ] || [ "$DESIGN_PORT" = "$API_PORT" ]; do DESIGN_PORT=$(free_port $((DESIGN_PORT + 1))); done
  DESIGN="http://{label}.$PAGES_HOST:$DESIGN_PORT"; DESIGN_LEGACY="http://{build}.design.$APP_HOST:$DESIGN_PORT"
  DESIGN_ENV=(KB_DESIGN_BUILDS_DIR="$KB_ROOT_DIR/data/design-builds" KB_DESIGN_PAGES_ORIGIN="$DESIGN"
    KB_DESIGN_LEGACY_ORIGIN="$DESIGN_LEGACY"
    KB_DESIGN_APP_ORIGIN="http://$APP_HOST:$WEB_PORT" KB_DESIGN_SECRET="$(openssl rand -hex 32)")
  # The old hosts redirect only builds published before the cutover (production's, 2026-12-01T03:32:08Z): every
  # build here is newer, so SIKSTACK_VERIFY_LEGACY_CUTOVER (ISO 8601) moves it, e.g. between two builds.
  [ -n "${SIKSTACK_VERIFY_LEGACY_CUTOVER:-}" ] && DESIGN_ENV+=(KB_DESIGN_LEGACY_CUTOVER="$SIKSTACK_VERIFY_LEGACY_CUTOVER")
  API_PID=""; WEB_PID=""; DESIGN_PID=""; CONTAINER_ID=""; write_state; pick_unlock; UPPING=1
  say "up: evidence $EV; ports pg $PG_PORT, api $API_PORT, web $WEB_PORT, design $DESIGN_PORT; container $CONTAINER; session $SESSION"

  docker run -d --name "$CONTAINER" --label "$LABEL=$HOME_DIR" -e POSTGRES_DB=kb -e POSTGRES_USER=kb -e POSTGRES_PASSWORD=kb \
    -p "127.0.0.1:$PG_PORT:5432" postgres:17 >/dev/null 2>>"$EV/run.log"
  local rc=$?
  CONTAINER_ID=$(docker ps -aq --no-trunc --filter "name=^/$CONTAINER\$" --filter "label=$LABEL=$HOME_DIR" 2>/dev/null | head -1)
  write_state
  [ "$rc" = 0 ] || die "docker run failed (see $EV/run.log)"
  local db="postgresql+psycopg://kb:kb@127.0.0.1:$PG_PORT/kb" i=0
  until docker exec "$CONTAINER_ID" pg_isready -U kb -d kb >/dev/null 2>&1; do
    i=$((i + 1)); [ "$i" -gt 60 ] && die "postgres did not become ready"; sleep 1
  done
  sleep 1
  (cd "$REPO" && exec env -i "${BASE_ENV[@]}" DATABASE_URL="$db" uv run alembic upgrade head) >>"$EV/run.log" 2>&1 \
    || die "alembic upgrade failed (see $EV/run.log)"
  say "up: migrated"

  api_start "$db"
  say "up: api http://127.0.0.1:$API_PORT/healthz ok${SIKSTACK_VERIFY_WAITLIST:+ (waitlist on)}"

  (cd "$REPO" && exec env -i "${BASE_ENV[@]}" DATABASE_URL="$db" \
    uv run python scripts/dev_feedback_key.py --env-file "$ENV_FILE" --api "http://127.0.0.1:$API_PORT") >>"$EV/run.log" 2>&1 \
    || die "dev_feedback_key.py failed (see $EV/run.log)"
  say "up: test account ready (credentials in $ENV_FILE, never printed)"
  verify_account TEST || die "the test account's address could not be verified (see $EV/run.log)"

  # The sikstack plugin's install Feedback lands in the test account's project sikstack: the API learns its id only
  # now, so it starts again with KB_INSTALL_FEEDBACK_PROJECT_ID set (the first group stopped by its recorded pgid).
  FEEDBACK_PROJECT=$(docker exec "$CONTAINER_ID" psql -U kb -d kb -tAc \
    "SELECT id FROM projects WHERE name = 'sikstack' ORDER BY created_at LIMIT 1" 2>>"$EV/run.log" | tr -d '[:space:]')
  [ -n "$FEEDBACK_PROJECT" ] || die "no project sikstack for the install Feedback (see $EV/run.log)"
  group_ours "$API_PID" && kill -TERM -- "-$API_PID" 2>/dev/null
  local i=0; while group_alive "$API_PID" && [ "$i" -lt 40 ]; do sleep 0.25; i=$((i + 1)); done
  group_alive "$API_PID" && die "the first API did not stop (pgid $API_PID)"
  api_start "$db" KB_INSTALL_FEEDBACK_PROJECT_ID="$FEEDBACK_PROJECT"
  say "up: api restarted with the install Feedback project (sikstack, $FEEDBACK_PROJECT)"

  # The review frame's static export (web/review), built in a scratch copy of web/ (never in this checkout) into the
  # home, where the design origin serves it under /_review/ on every build's host (KB_DESIGN_FRAME_DIR).
  FRAME_DIR="$HOME_DIR/review-frame"
  (cd "$REPO" && exec env -i "${BASE_ENV[@]}" node web/review/scripts/build.mjs --out "$FRAME_DIR") >>"$EV/review-build.log" 2>&1 \
    || die "the review frame's export did not build (see $EV/review-build.log)"
  say "up: review frame built ($FRAME_DIR)"

  # The design origin: each published build at the root of its own host (server.design_serve), its own group.
  set -m
  (cd "$REPO" && exec env -i "${BASE_ENV[@]}" DATABASE_URL="$db" KB_ROOT="$KB_ROOT_DIR" "${DESIGN_ENV[@]}" \
    KB_DESIGN_FRAME_DIR="$FRAME_DIR" \
    nohup uv run uvicorn server.design_serve:app --host 127.0.0.1 --port "$DESIGN_PORT") </dev/null >>"$EV/design.log" 2>&1 &
  DESIGN_PID=$!; set +m; launched "$DESIGN_PID" || die "the design origin did not start (see $EV/design.log)"; write_state
  wait_http "http://127.0.0.1:$DESIGN_PORT/_healthz" 60 || die "the design origin's /_healthz did not answer (see $EV/design.log)"
  own_refresh; serves_ours "$DESIGN_PORT" design
  say "up: design origin $DESIGN ok (old hosts $DESIGN_LEGACY redirect there)"

  local secret key
  secret=$(openssl rand -hex 32)
  key=$(sed -n 's/^SIKSTACK_FEEDBACK_CAPTURE_KEY=//p' "$ENV_FILE" | tr -d '"')
  set -m
  (cd "$REPO" && exec env -i "${BASE_ENV[@]}" KB_API_BASE_URL="http://127.0.0.1:$API_PORT" SESSION_SECRET="$secret" \
    NEXT_PUBLIC_APP_URL="http://$APP_HOST:$WEB_PORT" SIKSTACK_FEEDBACK_CAPTURE_KEY="$key" KB_DESIGN_PAGES_ORIGIN="$DESIGN" \
    nohup pnpm --dir web exec next dev -H 127.0.0.1 -p "$WEB_PORT") </dev/null >"$EV/web.log" 2>&1 &
  WEB_PID=$!; set +m; launched "$WEB_PID" || die "next dev did not start (see $EV/web.log)"; write_state
  wait_http "http://127.0.0.1:$WEB_PORT/login" 120 || die "web /login did not answer (see $EV/web.log)"
  own_refresh; serves_ours "$WEB_PORT" web; UPPING=""
  say "up: web http://$APP_HOST:$WEB_PORT/login ok"
  say "up: ready. next: $0 signin; drive with playwright-cli -s=$SESSION <command>"
}

cli() { playwright-cli -s="$SESSION" "$@"; }

signin() { # [other]: the test account in $SESSION; `other`, the second account (not a member) in $SESSION-other
  load_state
  [ -n "${WEB_PID:-}" ] || die "not up: run '$0 up' first"
  local s="$SESSION" auth="$EV/auth-state.json" ev=SIKSTACK_DEV_TEST_EMAIL pv=SIKSTACK_DEV_TEST_PASSWORD email pw url
  if [ "${1:-}" = other ]; then
    other_account || die "the second account could not be made (see $EV/run.log)"
    s="$SESSION-other"; auth="$EV/auth-state-other.json"; ev=SIKSTACK_DEV_OTHER_EMAIL; pv=SIKSTACK_DEV_OTHER_PASSWORD
  elif [ -n "${1:-}" ]; then die "usage: $0 signin [other]"; fi
  email=$(sed -n "s/^$ev=//p" "$ENV_FILE" | tr -d '"')
  pw=$(sed -n "s/^$pv=//p" "$ENV_FILE" | tr -d '"')
  [ -n "$email" ] && [ -n "$pw" ] || die "no account $ev in $ENV_FILE"
  printf '{"outputDir": "%s"}\n' "$EV/cli-output" >"$EV/cli.config.json"
  # The password is the session's CLI secret, never a value we hand the CLI: its daemon reads it from a 0600 file
  # (PLAYWRIGHT_MCP_SECRETS_FILE) at `open`, which is removed at once; `fill` names the secret, and the CLI writes
  # `<secret>…</secret>` in its place in everything it prints or saves (the snapshot taken while the form submits
  # shows the disabled Password field's value). So no file under $EV, and nothing the CLI echoes, holds it.
  local secret="$HOME_DIR/signin-secret.env"
  (umask 077 && printf 'SIKSTACK_SIGNIN_PASSWORD=%s\n' "$pw" >"$secret") || die "cannot write $secret"
  playwright-cli -s="$s" close >/dev/null 2>&1 || true # this home's own session only
  PLAYWRIGHT_MCP_SECRETS_FILE="$secret" playwright-cli -s="$s" open "$WEB/login" --config="$EV/cli.config.json" >>"$EV/run.log" 2>&1
  local opened=$?
  rm -f "$secret"
  [ "$opened" -eq 0 ] || die "playwright-cli open failed"
  if [ -f "$auth" ]; then
    playwright-cli -s="$s" state-load "$auth" >>"$EV/run.log" 2>&1
    playwright-cli -s="$s" goto "$WEB/dashboard" >>"$EV/run.log" 2>&1
    url=$(playwright-cli -s="$s" --raw eval "() => location.pathname" 2>/dev/null | tr -d '"')
    if [ "$url" = "/dashboard" ]; then say "signin: reused the saved sign-in ($auth) in $s, no new login"; return 0; fi
    say "signin: saved sign-in no longer valid; signing in again"
    playwright-cli -s="$s" goto "$WEB/login" >>"$EV/run.log" 2>&1
  fi
  playwright-cli -s="$s" fill 'role=textbox[name="Email"]' "$email" >>"$EV/run.log" 2>&1 || die "no Email field on /login"
  playwright-cli -s="$s" fill 'role=textbox[name="Password"]' SIKSTACK_SIGNIN_PASSWORD --submit >>"$EV/run.log" 2>&1 || die "no Password field on /login"
  local i=0
  while [ "$i" -lt 20 ]; do
    url=$(playwright-cli -s="$s" --raw eval "() => location.pathname" 2>/dev/null | tr -d '"')
    [ "$url" = "/dashboard" ] && break
    sleep 1; i=$((i + 1))
  done
  [ "$url" = "/dashboard" ] || die "sign-in did not reach /dashboard (at '$url')"
  playwright-cli -s="$s" state-save "$auth" >>"$EV/run.log" 2>&1
  if grep -rqF -- "$pw" "$EV"; then die "the password reached $EV: delete that run folder"; fi
  say "signin: signed in as the $([ "$s" = "$SESSION" ] && echo "local test" || echo "second") account in $s; saved $auth"
}

# The second account: signed up once through the API with its own org, so it is a member of nothing the test
# account owns. Its email and generated password go into the 0600 env file beside the test account's, never printed.
# With the waitlist on (SIKSTACK_VERIFY_WAITLIST=1 at `up`) the sign-up answers 202: the password is kept all the
# same, with a SIKSTACK_DEV_OTHER_WAITLISTED=1 mark, and the account is approved with the box's own command
# (`python -m server.waitlist approve`, on this run's database, no mail); the mark goes once the approve lands, so a
# failed approve is retried by the next `signin other`.
other_account() {
  if ! grep -q '^SIKSTACK_DEV_OTHER_EMAIL=' "$ENV_FILE"; then
    env -i "${BASE_ENV[@]}" API="http://127.0.0.1:$API_PORT" ENV_FILE="$ENV_FILE" python3 - <<'PY' >>"$EV/run.log" 2>&1 || return 1
import json, os, secrets, urllib.error, urllib.request
api, path = os.environ["API"], os.environ["ENV_FILE"]
email, password = "other-verify@example.com", secrets.token_urlsafe(18)
req = urllib.request.Request(api + "/auth/signup", method="POST", headers={"Content-Type": "application/json"},
                             data=json.dumps({"email": email, "password": password}).encode())
try:
    with urllib.request.urlopen(req) as r:
        status = r.status
except urllib.error.HTTPError as e:
    status = e.code
if status not in (201, 202):
    raise SystemExit(f"other account: sign-up of {email} answered {status}")
with open(path, "a") as f:
    f.write(f"SIKSTACK_DEV_OTHER_EMAIL={email}\nSIKSTACK_DEV_OTHER_PASSWORD={password}\n")
    if status == 202:
        f.write("SIKSTACK_DEV_OTHER_WAITLISTED=1\n")
print(f"other account: created {email} (its own org){' on the waitlist' if status == 202 else ''}")
PY
  fi
  if grep -q '^SIKSTACK_DEV_OTHER_WAITLISTED=1' "$ENV_FILE"; then
    local email
    email=$(sed -n 's/^SIKSTACK_DEV_OTHER_EMAIL=//p' "$ENV_FILE" | tr -d '"')
    (cd "$REPO" && exec env -i "${BASE_ENV[@]}" DATABASE_URL="postgresql+psycopg://kb:kb@127.0.0.1:$PG_PORT/kb" \
      uv run python -m server.waitlist approve "$email") >>"$EV/run.log" 2>&1 || return 1
    sed -i.bak '/^SIKSTACK_DEV_OTHER_WAITLISTED=/d' "$ENV_FILE" && rm -f "$ENV_FILE.bak"
    say "other account: approved $email (the waitlist is on)"
  fi
  verify_account OTHER
}

# verify_account TEST|OTHER: verify that account's address as its owner would, so it may invite (an unverified
# account's POST /app/invites is a 403 `unverified`). The stack sends no mail: the API logs each verification link
# to $EV/api.log, and the code in the account's latest link is sent to POST /auth/verify. A waitlisted sign-up got no
# link, so with none logged the account asks for one (a login and POST /auth/verify/resend). Then /auth/me must read
# email_verified; a SIKSTACK_DEV_<WHO>_VERIFIED=1 mark in the env file skips it next time. Never prints the password.
verify_account() {
  local who=$1
  grep -q "^SIKSTACK_DEV_${who}_VERIFIED=1" "$ENV_FILE" && return 0
  env -i "${BASE_ENV[@]}" API="http://127.0.0.1:$API_PORT" ENV_FILE="$ENV_FILE" WHO="$who" LOG="$EV/api.log" \
    TOKENS="$TOKENS" SESSION_PY="$SESSION_PY" python3 - <<'PY' >>"$EV/run.log" 2>&1 || return 1
import json, os, re, time, urllib.error, urllib.request
api, who, env = os.environ["API"], os.environ["WHO"], {}
for line in open(os.environ["ENV_FILE"]):
    k, _, v = line.strip().partition("=")
    env[k] = v.strip('"')
email, password = env[f"SIKSTACK_DEV_{who}_EMAIL"], env[f"SIKSTACK_DEV_{who}_PASSWORD"]
def call(method, path, body=None, token=None):
    req = urllib.request.Request(api + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}
link = re.compile(r"no verification mail to " + re.escape(email) + r"\. The verification link: \S*[?&]code=([A-Za-z0-9_-]+)")
def logged(wait):
    for _ in range(wait * 4):
        found = link.findall(open(os.environ["LOG"], errors="replace").read())
        if found:
            return found[-1]
        time.sleep(0.25)
    return None
exec(os.environ["SESSION_PY"])
token = session(who)
if call("GET", "/auth/me", token=token)[1].get("user", {}).get("email_verified"):
    print(f"verify: {email} is verified already")
else:
    code = logged(5)
    if code is None:
        asked = call("POST", "/auth/verify/resend", {}, token)[0]
        code = logged(10)
        if code is None:
            raise SystemExit(f"verify: no verification link for {email} in api.log (resend answered {asked})")
    status = call("POST", "/auth/verify", {"code": code})[0]
    if not call("GET", "/auth/me", token=token)[1].get("user", {}).get("email_verified"):
        raise SystemExit(f"verify: {email} still unverified (POST /auth/verify answered {status})")
    print(f"verify: verified {email} through its logged link")
with open(os.environ["ENV_FILE"], "a") as f:
    f.write(f"SIKSTACK_DEV_{who}_VERIFIED=1\n")
PY
  say "verify: the $( [ "$who" = TEST ] && echo test || echo second ) account's address is verified (it may invite)"
}

# api [other] <method> <path> [json]: one call to the API as the local test account, or with `other` as the second
# account (made by `signin other`), by the account's cached session token (SESSION_PY), never printed; prints
# `status=<n>` and the answer's body.
api() {
  load_state
  [ -n "${API_PORT:-}" ] || die "not up: run '$0 up' first"
  local who=TEST
  if [ "$1" = other ]; then
    shift; who=OTHER
    grep -q '^SIKSTACK_DEV_OTHER_EMAIL=' "$ENV_FILE" || die "no second account: run '$0 signin other' first"
  fi
  env -i "${BASE_ENV[@]}" API="http://127.0.0.1:$API_PORT" ENV_FILE="$ENV_FILE" WHO="$who" TOKENS="$TOKENS" \
    SESSION_PY="$SESSION_PY" python3 - "$@" <<'PY'
import os, sys
exec(os.environ["SESSION_PY"])
args = sys.argv[1:]
status, body = as_account(os.environ["WHO"], args[0], args[1], args[2].encode() if len(args) > 2 else None)
print(f"status={status}")
print(body.decode())
PY
}

# link_by_key <checkout> <project name> <key name> <engine env...>: the test account's project of that name (made through
# the API when it has none), a workspace key minted for it, and `link <api>/projects/<id> --paste-key` run in <checkout>
# with the key on stdin; the link's output goes to $EV/run.log. Prints the project id; never the key.
link_by_key() {
  local cwd="$1" name="$2" keyname="$3"; shift 3
  "$@" API="http://127.0.0.1:$API_PORT" ENV_FILE="$ENV_FILE" TOKENS="$TOKENS" SESSION_PY="$SESSION_PY" \
    SK="$REPO/plugins/sikstack/bin/sikstack" CWD="$cwd" PNAME="$name" KNAME="$keyname" LOG="$EV/run.log" python3 - <<'PY'
import json, os, subprocess
exec(os.environ["SESSION_PY"])
api = os.environ["API"]
def call(method, path, body=None):  # as the test account, by its cached session
    status, raw = as_account("TEST", method, path, json.dumps(body).encode() if body is not None else None)
    if status >= 400:
        raise SystemExit(f"{method} {path} answered {status}")
    return json.loads(raw or b"{}")
name = os.environ["PNAME"]
pid = next((p["id"] for p in call("GET", "/app/projects")["projects"] if p["name"] == name), None)
if pid is None:
    pid = call("POST", "/app/projects", {"name": name})["project"]["id"]
key = call("POST", f"/app/projects/{pid}/credentials", {"name": os.environ["KNAME"], "scope": "workspace"})["key"]
with open(os.environ["LOG"], "a") as log:
    done = subprocess.run([os.environ["SK"], "link", f"{api}/projects/{pid}", "--paste-key"], cwd=os.environ["CWD"], input=key + "\n",
                          text=True, stdout=log, stderr=log)
if done.returncode != 0:
    raise SystemExit(f"link answered {done.returncode}")
print(pid)
PY
}

# workspace <dir> [--project <name>] [--repo <name>]: a scratch product repo at <dir> with a `sikstack init` workspace (the
# branch's engine), linked to the test account's project `sikstack` (or --project's, made through the API when it is
# missing) by a workspace key minted through the API and handed to `link <address> --paste-key` on stdin. --repo makes it a
# multi-repo host: a product repo <dir>/<name> (branch main, its registry default_branch; kept out of the host by
# .git/info/exclude, as `worktree start --repo` asks) registered by `repo add` before the link. The key lives only in
# this home's XDG folder (0700; its key file 0600), which `down` removes. Prints shell assignments (WS, XDG, SK, PROJECT,
# API, DESIGN: the user-pages pattern, `{label}` where a build's name goes; LEGACY) for `eval`; never a key.
workspace() {
  load_state
  [ -n "${API_PORT:-}" ] || die "not up: run '$0 up' first"
  local dir xdg="$HOME_DIR/xdg" project pname=sikstack repo="" sk="$REPO/plugins/sikstack/bin/sikstack"
  dir=$(abs "${1:?usage: $0 workspace <dir> [--project <name>] [--repo <name>]}"); shift
  while [ $# -gt 0 ]; do
    case "$1" in --project) pname=${2:?} ;; --repo) repo=${2:?} ;; *) die "workspace: unknown $1" ;; esac
    shift 2
  done
  [ -e "$dir" ] && die "$dir exists: name a new folder"
  mkdir -p "$dir" "$xdg" && chmod 700 "$xdg" || die "cannot make $dir or $xdg"
  local run=(env -i "${BASE_ENV[@]}" GIT_AUTHOR_NAME=verify GIT_AUTHOR_EMAIL=verify@example.invalid GIT_COMMITTER_NAME=verify
    GIT_COMMITTER_EMAIL=verify@example.invalid XDG_CONFIG_HOME="$xdg" SIKSTACK_NO_OFFER=1 SIKSTACK_SERVER="http://127.0.0.1:$API_PORT"
    CLAUDE_PLUGIN_DATA="$HOME_DIR/plugin-data" CLAUDE_CONFIG_DIR="$HOME_DIR/claude-config")
  (cd "$dir" && "${run[@]}" git init -q -b main && "${run[@]}" git commit -q --allow-empty -m "chore: start" \
    && { [ -z "$repo" ] || { mkdir "$repo" && "${run[@]}" git -C "$repo" init -q -b main \
      && "${run[@]}" git -C "$repo" commit -q --allow-empty -m "chore: start" && printf '/%s/\n' "$repo" >>.git/info/exclude; }; } \
    && "${run[@]}" "$sk" init \
    && { [ -z "$repo" ] || { "${run[@]}" "$sk" repo add "$repo" --default-branch main && "${run[@]}" git -C .sikstack add -A \
      && "${run[@]}" git -C .sikstack commit -q --allow-empty -m install; }; }) >>"$EV/run.log" 2>&1 \
    || die "sikstack init in $dir failed (see $EV/run.log)"
  project=$(link_by_key "$dir" "$pname" "verify workspace" "${run[@]}") || die "linking $dir failed (see $EV/run.log)"
  [ -n "$project" ] || die "linking $dir gave no project"
  say "workspace: $dir${repo:+ (a multi-repo host with $repo)} linked to project $pname ($project); its workspace key is in $xdg only" >&2
  printf "WS='%s'\nXDG='%s'\nSK='%s'\nPROJECT='%s'\nAPI='%s'\nDESIGN='%s'\nLEGACY='%s'\n" "$dir" "$xdg" "$sk" \
    "$project" "http://127.0.0.1:$API_PORT" "$DESIGN" "${DESIGN_LEGACY:-}"
}

# local <dir> [--page]: a scratch install at <dir> (a product repo holding a `sikstack init` workspace, the branch's engine)
# that runs phase P1 in its own worktree pair, cut while the install is still local (no link); then the one link, `link`
# from the default checkout, to a new empty project of the test account (`verify-local-<time>`): it uploads the workspace,
# adopts P1 in flight (its worktree becomes the phase's leased checkout, joined to the same project) and turns on cloud mode,
# so both checkouts publish designs through their `[cloud]` table. Without --page the project is made through the API and a
# workspace key minted for it is handed to `link <address> --paste-key` on stdin; with --page, `link --no-browser` with no
# address goes through the connect page, answered in $SESSION (`approve`, New project with that name; the ready page shot
# as link-page-ready.png, the engine's output in $EV/link-page.log). The key lives only in this home's XDG folder (0700;
# its key file 0600), which `down` removes. Prints shell assignments (WS, WT, XDG, SK, PROJECT, PNAME, API, DESIGN, LEGACY) for
# `eval`; never a key. The engine's own output goes to `$EV/run.log`.
local_install() {
  load_state
  [ -n "${API_PORT:-}" ] || die "not up: run '$0 up' first"
  local dir xdg="$HOME_DIR/xdg" project wt sk="$REPO/plugins/sikstack/bin/sikstack" page="" pname
  dir=$(abs "${1:?usage: $0 local <dir> [--page]}")
  [ "${2:-}" = --page ] && page=1
  [ -e "$dir" ] && die "$dir exists: name a new folder"
  pname="verify-local-$(date +%H%M%S)"
  mkdir -p "$dir" "$xdg" && chmod 700 "$xdg" || die "cannot make $dir or $xdg"
  local run=(env -i "${BASE_ENV[@]}" GIT_AUTHOR_NAME=verify GIT_AUTHOR_EMAIL=verify@example.invalid GIT_COMMITTER_NAME=verify
    GIT_COMMITTER_EMAIL=verify@example.invalid XDG_CONFIG_HOME="$xdg" SIKSTACK_NO_OFFER=1 SIKSTACK_SERVER="http://127.0.0.1:$API_PORT"
    CLAUDE_PLUGIN_DATA="$HOME_DIR/plugin-data" CLAUDE_CONFIG_DIR="$HOME_DIR/claude-config")
  wt=$(cd "$dir" && { "${run[@]}" git init -q -b main && "${run[@]}" git commit -q --allow-empty -m "chore: start" && "${run[@]}" "$sk" init \
    && "${run[@]}" git -C .sikstack add -A && "${run[@]}" git -C .sikstack commit -q --allow-empty -m install \
    && "${run[@]}" "$sk" phase new --phase P1 --name "Probe" --objective "publish a design from a phase's worktree" \
    && "${run[@]}" git -C .sikstack add -A && "${run[@]}" git -C .sikstack commit -q -m p1 \
    && "${run[@]}" "$sk" worktree start P1 --host-branch feat/p1; } 2>>"$EV/run.log" | tee -a "$EV/run.log" | sed -n 's/^host_worktree=//p')
  [ -n "$wt" ] && [ -d "$wt/.sikstack" ] || die "the install or its P1 worktree in $dir failed (see $EV/run.log)"
  if [ -n "$page" ]; then # link with no address: the connect page, answered in $SESSION with a New project
    local log="$EV/link-page.log" pid url="" i=0
    (cd "$dir" && "${run[@]}" "$sk" link --no-browser --wait 120) </dev/null >"$log" 2>&1 &
    pid=$!
    while [ -z "$url" ] && [ "$i" -lt 30 ]; do
      url=$(sed -n 's/^connect page: \(http[^ ]*\) .*/\1/p' "$log"); [ -n "$url" ] || { sleep 1; i=$((i + 1)); }
    done
    [ -n "$url" ] || { kill "$pid" 2>/dev/null; cat "$log" >>"$EV/run.log"; die "link printed no connect page (see $EV/run.log)"; }
    approve "$url" --new "$pname" --shot link-page-ready >&2 || { kill "$pid" 2>/dev/null; die "the connect page did not connect the link"; }
    wait "$pid"; i=$?
    cat "$log" >>"$EV/run.log"
    [ "$i" = 0 ] || die "link answered $i after the connect page (see $log)"
    project=$(sed -n 's/^store=cloud server=[^ ]* project=\([^ ]*\).*/\1/p' "$log" | head -1)
  else
    project=$(link_by_key "$dir" "$pname" "verify local link" "${run[@]}") || die "the link from $dir failed (see $EV/run.log)"
  fi
  [ -n "$project" ] || die "the link from $dir gave no project"
  say "local: $dir (phase P1 in $wt, cut before the link) linked to the new project $pname ($project)${page:+ through the connect page}; its workspace key is in $xdg only" >&2
  printf "WS='%s'\nWT='%s'\nXDG='%s'\nSK='%s'\nPROJECT='%s'\nPNAME='%s'\nAPI='%s'\nDESIGN='%s'\nLEGACY='%s'\n" "$dir" "$wt" "$xdg" "$sk" \
    "$project" "$pname" "http://127.0.0.1:$API_PORT" "$DESIGN" "${DESIGN_LEGACY:-}"
}

# approve [other] <connect page url> [--org <name>] [--project <name> | --new <name>] [--shot <name>]: answer the
# connect page a `link` run printed (`connect page: <url>`, run with --no-browser), as the test
# account ($SESSION) or with `other` the second one ($SESSION-other): pick the org and the project (or New project, its
# name filled) when the page offers the pick, press Connect, and wait for the outcome's title. --shot saves the ready
# page before Connect as <evidence>/<name>.png. Prints `approve: <title>`; fails unless it is "Connected" (a `library`
# code, `sikstack library login`: "Signed in", the org picked with --org and never a project).
approve() {
  load_state
  [ -n "${WEB_PID:-}" ] || die "not up: run '$0 up' first"
  local s="$SESSION" url org="" project="" new="" shot="" i t
  [ "${1:-}" = other ] && { s="$SESSION-other"; shift; }
  url="${1:?usage: $0 approve [other] <url> [--org <name>] [--project <name> | --new <name>] [--shot <name>]}"; shift
  while [ $# -gt 0 ]; do
    case "$1" in --org) org=$2 ;; --project) project=$2 ;; --new) new=$2 ;; --shot) shot=$2 ;; *) die "approve: unknown $1" ;; esac
    shift 2
  done
  local p=(playwright-cli -s="$s")
  "${p[@]}" goto "$url" >>"$EV/run.log" 2>&1 || die "approve: cannot open $url"
  i=0
  until [ "$("${p[@]}" --raw eval '() => !!document.querySelector(".sk-actions button.btn-primary:not([disabled])")' 2>/dev/null)" = "true" ]; do
    i=$((i + 1)); [ "$i" -gt 20 ] && die "approve: no Connect button on $url ($("${p[@]}" --raw eval '() => document.querySelector("h1")?.innerText' 2>/dev/null))"; sleep 1
  done
  if [ -n "$org" ]; then
    "${p[@]}" click "fieldset.sk-pick:has(legend:text-is(\"Org\")) label.check:has(span:text-is(\"$org\")) input" >>"$EV/run.log" 2>&1 || die "approve: no org $org"
  fi
  if [ -n "$project" ]; then
    "${p[@]}" click "label.check:has(.sk-pick-name:text-is(\"$project\")) input" >>"$EV/run.log" 2>&1 || die "approve: no project $project"
  elif [ -n "$new" ]; then
    "${p[@]}" click "label.check:has(.sk-pick-name:text-is(\"New project\")) input" >>"$EV/run.log" 2>&1 || die "approve: no New project"
    "${p[@]}" fill 'role=textbox[name="New project’s name"]' "$new" >>"$EV/run.log" 2>&1 || die "approve: no name field"
  fi
  [ -n "$shot" ] && "${p[@]}" screenshot --filename="$EV/$shot.png" >>"$EV/run.log" 2>&1
  "${p[@]}" click '.sk-actions button.btn-primary' >>"$EV/run.log" 2>&1 || die "approve: Connect did not click"
  i=0; t=""
  while [ "$i" -lt 20 ]; do
    t=$("${p[@]}" --raw eval '() => document.querySelector("h1")?.innerText || ""' 2>/dev/null | tr -d '"')
    case "$t" in Connect*\?|Publish*\?|Sign*\?|"") ;; *) break ;; esac
    sleep 1; i=$((i + 1))
  done
  say "approve: $t"
  [ "$t" = "Connected" ] || [ "$t" = "Signed in" ]
}

seed() { # publish one sample document into the scratch library through the API
  load_state
  [ -n "${API_PORT:-}" ] || die "not up: run '$0 up' first"
  serves_ours "$API_PORT" api
  env -i "${BASE_ENV[@]}" API="http://127.0.0.1:$API_PORT" ENV_FILE="$ENV_FILE" TOKENS="$TOKENS" SESSION_PY="$SESSION_PY" \
    python3 - <<'PY' >>"$EV/run.log" 2>&1 || die "seed failed (see $EV/run.log)"
import json, os
exec(os.environ["SESSION_PY"])
def call(method, path, body=None, token=None):  # by the key when given, else as the test account by its cached session
    data = json.dumps(body).encode() if body is not None else None
    status, raw = _raw(method, path, data, token) if token else as_account("TEST", method, path, data)
    if status >= 400:
        raise SystemExit(f"{method} {path} answered {status}: {raw.decode(errors='replace')[:400]}")
    return json.loads(raw or b"{}")
pid = next(p["id"] for p in call("GET", "/app/projects")["projects"] if p["name"] == "sikstack")
key = call("POST", f"/app/projects/{pid}/credentials", {"name": "verify seed", "scope": "full"})["key"]
doc = call("POST", "/api/documents", {"title": "Verify sample document", "markdown": "# Verify sample document\n\nSeeded by the verify skill.\n",
           "project": "sikstack", "tags": ["verify", "sample"], "source_repo": "local", "commit": False}, token=key)
print("seed: published", doc.get("rel_path") or doc.get("id"))
PY
  say "seed: published 'Verify sample document' to project sikstack (scratch KB_ROOT, no git commit)"
}

expect() { # text...: wait up to 15 s for the page to show every text
  local t i
  for t in "$@"; do
    i=0
    until [ "$(cli --raw eval "() => document.body.innerText.includes($(printf '%s' "$t" | python3 -c 'import json,sys;print(json.dumps(sys.stdin.read()))'))" 2>/dev/null)" = "true" ]; do
      i=$((i + 1)); [ "$i" -gt 15 ] && { say "expect: '$t' not on $(cli --raw eval '() => location.href' 2>/dev/null)"; return 1; }
      sleep 1
    done
    say "expect: '$t' shown"
  done
}

WEBKIT_CORE="1.49.1" # its WebKit build v2104 (Safari 18.2): old enough to show what iOS 18 Safari draws
webkit() { # phone|tablet <path> [name] [measure.js]: one page in WebKit 18.2, signed in, shot into the evidence
  load_state
  local device="${1:-}" path="${2:-}" name="${3:-}" measure="${4:-}" pin="$_tmp/sikstack-verify/webkit-$WEBKIT_CORE"
  case "$device" in phone|tablet) ;; *) die "usage: $0 webkit phone|tablet <path> [name] [measure.js]" ;; esac
  [ -n "$path" ] || die "usage: $0 webkit phone|tablet <path> [name] [measure.js]"
  [ -n "${WEB_PID:-}" ] || die "not up: run '$0 up' first"
  if [ ! -f "$pin/node_modules/playwright-core/package.json" ]; then # one pinned copy for every home, outside the checkout
    say "webkit: installing playwright-core@$WEBKIT_CORE in $pin"
    mkdir -p "$pin" && npm install --prefix "$pin" --no-save --no-audit --no-fund "playwright-core@$WEBKIT_CORE" >/dev/null 2>&1 \
      || die "npm install playwright-core@$WEBKIT_CORE failed"
  fi
  node "$pin/node_modules/playwright-core/cli.js" install webkit >/dev/null 2>&1 || die "WebKit for playwright-core@$WEBKIT_CORE failed to install"
  [ -n "$name" ] || name="webkit-$device-$(printf '%s' "$path" | tr -c 'A-Za-z0-9' '-' | sed 's/^-*//; s/-*$//')"
  local auth="$EV/auth-state.json"; [ -f "$auth" ] || { say "webkit: no saved sign-in ($auth): the page opens signed out"; auth=""; }
  local out
  local url="$WEB$path"; case "$path" in http://*|https://*) url="$path" ;; esac # a design build's address as it is
  out=$(APP_ORIGIN="$WEB" PWCORE="$pin/node_modules/playwright-core" node "$SKILL_DIR/webkit.mjs" "$device" "$url" "$EV/$name.png" "$auth" ${measure:+"$measure"}) \
    || die "webkit: the page did not open"
  say "webkit: $out"
}

feature() { # name: run the Drive block of features/<name>.md
  load_state
  local f="$SKILL_DIR/features/$1.md"
  [ -f "$f" ] || die "no feature file $f"
  [ -n "${WEB_PID:-}" ] || die "not up: run '$0 up' first"
  say "feature $1: running the Drive block of $f"
  awk '/^```bash drive$/{on=1;next} /^```$/{on=0} on' "$f" >"$EV/feature-$1.sh"
  # The engine a feature runs talks to this stack only, and keeps its install in this home: SIKSTACK_SERVER (a run with
  # no address), CLAUDE_PLUGIN_DATA and CLAUDE_CONFIG_DIR (never the user's ~/.claude/plugins/data/sikstack-sikstack).
  if (export WEB EV SESSION RUN="$SKILL_DIR/run.sh" SIKSTACK_SERVER="http://127.0.0.1:$API_PORT" \
      CLAUDE_PLUGIN_DATA="$HOME_DIR/plugin-data" CLAUDE_CONFIG_DIR="$HOME_DIR/claude-config"
    cd "$EV" && bash -euo pipefail "$EV/feature-$1.sh") >>"$EV/feature-$1.log" 2>&1; then
    say "feature $1: PASS (log $EV/feature-$1.log, screenshot $EV/$1.png)"
  else
    say "feature $1: FAIL (log $EV/feature-$1.log)"; return 1
  fi
}

status() {
  load_state
  if [ ! -f "$STATE" ]; then say "status: nothing up in $HOME_DIR (no state.env)"; fi
  [ -n "${WEB:-}" ] && say "web      $WEB ($( [ -n "${WEB_PID:-}" ] && is_ours "$WEB_PID" && echo running || echo stopped))"
  [ -n "${API_PORT:-}" ] && say "api      http://127.0.0.1:$API_PORT ($( [ -n "${API_PID:-}" ] && is_ours "$API_PID" && echo running || echo stopped))"
  [ -n "${DESIGN:-}" ] && say "design   $DESIGN, old hosts ${DESIGN_LEGACY:-} ($( [ -n "${DESIGN_PID:-}" ] && is_ours "$DESIGN_PID" && echo running || echo stopped))"
  say "postgres $(docker ps --filter "name=^/$CONTAINER\$" --format '{{.Names}} {{.Status}}' 2>/dev/null | grep . || echo "no $CONTAINER")"
  say "browser  $(playwright-cli list 2>/dev/null | grep -F "$SESSION" || echo "no $SESSION session") (drive: playwright-cli -s=$SESSION <command>)"
  [ -n "${EV:-}" ] && say "evidence $EV"
  say "repo     $(git -C "$REPO" status --porcelain | wc -l | tr -d ' ') changed path(s) in $REPO"
}

down() {
  if [ ! -f "$STATE" ]; then say "down: nothing recorded in $HOME_DIR (no state.env): nothing stopped"; return 0; fi
  load_state
  local pw g p s who mine="" left="" still i
  for p in SIKSTACK_DEV_TEST_PASSWORD SIKSTACK_DEV_OTHER_PASSWORD; do
    pw=$(sed -n "s/^$p=//p" "${ENV_FILE:-/dev/null}" 2>/dev/null | tr -d '"')
    if [ -n "$pw" ] && [ -d "${EV:-}" ]; then
      grep -rqF -- "$pw" "$EV" && say "down: WARNING $p appears under $EV" || say "down: password check ($p): not found under $EV"
    fi
  done
  for s in "$SESSION" "$SESSION-other" "$SESSION-guest"; do # named after this home: no other run's session
    playwright-cli -s="$s" close >/dev/null 2>&1 || true
  done
  for g in $(owned_groups); do
    if group_ours "$g"; then mine="$mine $g"
    elif [ -n "$(proc_start "$g")" ] || group_alive "$g"; then say "down: process group $g is no longer the one up started: left alone"; fi
  done
  for g in $mine; do kill -TERM -- "-$g" 2>/dev/null; done
  # A group alive at every check since the TERM is still the same group: its id is not reused while it lives.
  left="$mine"; i=0
  while [ -n "$left" ] && [ "$i" -lt 20 ]; do
    sleep 0.5; i=$((i + 1))
    still=""; for g in $left; do group_alive "$g" && still="$still $g"; done; left="$still"
  done
  for g in $left; do kill -KILL -- "-$g" 2>/dev/null; done
  i=0; while [ -n "$left" ] && [ "$i" -lt 10 ]; do
    still=""; for g in $left; do group_alive "$g" && still="$still $g"; done; left="$still"
    [ -n "$left" ] && sleep 0.2; i=$((i + 1))
  done
  for p in ${WEB_PORT:-} ${API_PORT:-} ${DESIGN_PORT:-}; do
    who=$(who_listens "$p")
    [ -n "$who" ] && say "down: port $p is held by $who, not started by this run: left alone"
  done
  if [ -n "${CONTAINER_ID:-}" ]; then
    if [ "$(docker inspect -f "{{.Name}}|{{index .Config.Labels \"$LABEL\"}}" "$CONTAINER_ID" 2>/dev/null)" = "/$CONTAINER|$HOME_DIR" ]; then
      docker rm -fv "$CONTAINER_ID" >/dev/null 2>&1 && say "down: removed container $CONTAINER and its volume"
    else say "down: container $CONTAINER_ID is gone or not this home's: left alone"; fi
  fi
  rm -rf "$HOME_DIR/kb-root" "$HOME_DIR/xdg" "$HOME_DIR/plugin-data" "$HOME_DIR/claude-config" "$HOME_DIR/review-frame"; rm -f "$HOME_DIR/web.env" "$TOKENS" "$OWNED" "$STATE"
  say "down: stopped what this run started (process groups:${mine:- none}${left:+; still alive after KILL:$left}); browser session $SESSION closed${EV:+; evidence kept in $EV}"
}

case "${1:-}" in
  doctor) doctor ;;
  up) shift; up "$@" ;;
  signin) shift; signin "$@" ;;
  workspace) shift; workspace "$@" ;;
  local) shift; local_install "$@" ;;
  api) shift; [ $# -ge 2 ] || die "usage: $0 api [other] <method> <path> [json]"; api "$@" ;;
  seed) seed ;;
  approve) shift; approve "$@" ;;
  expect) shift; load_state; expect "$@" ;;
  feature) shift; [ $# -ge 1 ] || die "usage: $0 feature <name>"; for n in "$@"; do feature "$n" || exit 1; done ;;
  webkit) shift; webkit "$@" ;;
  status) status ;;
  down) down ;;
  *) echo "usage: $0 doctor | up [evidence-dir] | signin [other] | seed | workspace <dir> [--project P] [--repo R] | local <dir> [--page] | api [other] <method> <path> [json] | approve [other] <url> [--org O] [--project P | --new N] [--shot S] | expect <text>... | feature <name>... | webkit phone|tablet <path> [name] [measure.js] | status | down"; exit 2 ;;
esac
