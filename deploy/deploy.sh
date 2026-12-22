#!/usr/bin/env bash
#
# deploy.sh — the on-box deploy of https://sikstack.com (deploy/README.md).
#
# Runs ON the box against its checkout (default /opt/knowledge), as the Production Deploy's last
# hop: the runner ships THIS file beside oracle-production-deploy-remote.sh, which runs it with
# APP_DIR=/opt/knowledge, so the deploy steps that run are always the target commit's, never the
# box's older copy (the self-upgrade hand-off). Whoever reads the deploy's run sees only the lines
# that start with [deploy] or [reconcile]: such a line never holds a service's output, the box's
# address or login, or a name from its .env. Everything else stays in the box's own copy of the
# output. Steps:
#
#   0. Check what the box itself must provide (EDGE_NETWORK in .env); a missing piece stops the
#      deploy here, with nothing changed.
#   1. Reconcile the checkout with origin/main, ON `main`, inside a one-shot root container that
#      reuses the api service (its baked safe.directory; no credential: `origin` is a public https
#      address): fetch, fail-closed TARGET_SHA ancestor gate, then fast-forward, or rebase an
#      unpushed local commit.
#      Never detach, reset or force: the checkout is also the api's working tree. This is the only
#      authoritative git of the whole chain. The box deploys origin/main's TIP (TARGET_SHA must be
#      reachable from it), so if the reconciled deploy/deploy.sh differs from the one running, the
#      run hands over to it (exec) and the tip's own steps continue from step 2.
#   2. Build every image (`docker compose build`); no container changes.
#   3. Bring postgres up WITHOUT recreating it (a deploy never restarts the database) and gate it.
#   4. `alembic upgrade head` in a one-shot api container. Old copies keep serving through the
#      switch on the new schema, so a revision only expands; a contract step waits for a later
#      deploy (tests/test_migration_rule.py, deploy/README.md, "The migration rule").
#   5. Roll each app service, the api first, then knowledge-design, knowledge-web and mcp. A new
#      copy takes traffic only once its gate has passed:
#        a. create one more copy WITHOUT starting it (`up --no-start --scale <svc>=<n+1>
#           --no-recreate`); the old copy keeps serving;
#        b. while it is only `created`, disconnect it from every network not named in its
#           org.sikstack.deploy.gate-networks label (compose.prod.yml): the edge's network and,
#           for the api, the one web and mcp call it on. Docker's DNS lists a container under
#           its aliases from the moment it starts, so a copy started on those networks would get
#           requests before any check. It keeps the network it needs to reach its own
#           dependencies (postgres; for web and mcp, the gated api);
#        c. start it and gate THE NEW CONTAINER by id: run its own healthcheck command in it
#           (docker exec) every HEALTH_POLL_S until it passes; Docker's `unhealthy` or an
#           exited/restarting container fails at once. A new copy that fails is removed (it was
#           never reachable) and the old one keeps serving; the deploy stops there and exits
#           non-zero naming the service. So does any failure to create, start or connect it;
#        d. connect it to the held networks with the aliases compose gave it: from now on the
#           alias (knowledge-api, ...) names both copies. Before that, wait EDGE_DNS_TTL_S from
#           the last removal: Docker gives a freed address to the next container that joins
#           the network, and the edge may still send requests there (api and design both
#           listen on 8000);
#        e. wait EDGE_DNS_TTL_S from the connect, so the edge's resolver cache (its vhosts'
#           `valid=`) has learned the new address before the old one goes away;
#        f. stop the old copy (SIGTERM, its stop_grace_period to finish in-flight requests), then
#           remove it, and check the new copy started during this run.
#      The api and knowledge-design run server/ from the bind mount, so rolling them is what makes
#      them run the reconciled code (a plain `up` would keep the old process: the P17 trap).
#   6. Recreate the backup (bind-mounted script, no traffic), then `up -d --no-recreate
#      --remove-orphans`: it starts anything missing and never recreates a rolled service.
#
# No rollback: the app runs server/ from the bind mount, so an image flip cannot revert code, and
# the checkout is never moved backwards under a running container. A failed step captures
# diagnostics (into $REMOTE_ARTIFACT_DIR when set) and exits non-zero; recover by fix-forward
# (merge a corrected commit to main and re-dispatch).
#
# The box's first rolling deploy moves each service off its old pinned container_name
# (knowledge-api, ...): `--no-recreate` keeps that container serving under its name while the
# new copy, once gated and connected, answers to the same name as an alias; then the old one is
# stopped and removed. On that deploy postgres is also connected to the DB_NETWORK it was
# created without (step 3), so the gated copies can reach it.
#
# Usage (on the box, as a user in the docker group):
#   APP_DIR=/opt/knowledge bash deploy.sh [TARGET_SHA]
# TARGET_SHA, when given, must be an ancestor of the fetched origin/main tip (fail closed).

set -euo pipefail

# --- config knobs (override via env) ----------------------------------------
# Repo root = parent of this script's dir unless APP_DIR says otherwise (the runner ships this
# file outside the checkout and passes APP_DIR), so compose.prod.yml + .env resolve.
APP_DIR="${APP_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
COMPOSE_FILE="${COMPOSE_FILE:-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-.env}"                    # api service env_file (operator-created, gitignored)
TARGET_SHA="${1:-${TARGET_SHA:-}}"              # optional: in-container ancestor gate (authoritative); the tip is deployed
HEALTH_TIMEOUT_S="${HEALTH_TIMEOUT_S:-180}"     # how long a new copy (or postgres) may take to pass its check
HEALTH_POLL_S="${HEALTH_POLL_S:-2}"             # seconds between checks
EDGE_DNS_TTL_S="${EDGE_DNS_TTL_S:-35}"          # the edge resolver's longest valid= (30 s in the edge's older vhosts, 5 s in deploy/*.conf) plus margin
GATE_LABEL="org.sikstack.deploy.gate-networks"  # a rolled service's compose label: the networks its new copy keeps while gated
DB_NETWORK="${DB_NETWORK:-data}"                # compose key of the network postgres serves the gated api and design copies on
ROLL_SERVICES="${ROLL_SERVICES:-api knowledge-design knowledge-web mcp}"  # rolled in this order
LOCK_TRIES="${LOCK_TRIES:-6}"                   # .git/index.lock waits before refusing (concurrency)
LOCK_INTERVAL="${LOCK_INTERVAL:-3}"             # seconds between index.lock checks (a write is ~6s)
RECONCILE_CONTAINER="knowledge-reconcile-$$"    # unique one-shot names (never clash with a service's)
MIGRATE_CONTAINER="knowledge-migrate-$$"

# COMPOSE_BAKE=false avoids the `docker compose build` bake-path panic seen on this
# host's Compose version (P8: compose/build_bake.go slice-bounds — a CLI bug).
# Exported so the docker subprocess inherits it.
export COMPOSE_BAKE=false

# Wall-clock start of this deploy run (UTC epoch); a handed-over run keeps its caller's. Every
# rolled copy must have started after it (assert_fresh).
DEPLOY_START_TS="${DEPLOY_START_TS:-$(date -u +%s)}"
export DEPLOY_START_TS

# This script's own checksum, taken before the reconcile can rewrite the file it was read from.
SELF_SUM="$(cksum < "${BASH_SOURCE[0]}")"

log() { printf '[deploy] %s\n' "$*"; }
die() { printf '[deploy] ERROR: %s\n' "$*" >&2; exit 1; }

# `docker compose -f <file>` wrapper (cwd is $APP_DIR, so .env + build context resolve).
dc() { docker compose -f "$COMPOSE_FILE" "$@"; }

# RFC3339 (Docker's StartedAt) -> UTC epoch. GNU date, as on the box; dies rather than guess.
epoch_of() {
    local ts="$1" out
    out="$(date -u -d "$ts" +%s 2>/dev/null || true)"
    [[ -n "$out" ]] || die "could not parse '$ts' to an epoch (GNU 'date -d' expected on the box)"
    printf '%s\n' "$out"
}

cname() { docker inspect --format '{{.Name}}' "$1" 2>/dev/null | sed 's#^/##'; }

# Container ids of a compose service: every one (`-a`) or only the running ones.
service_ids() { dc ps -a -q "$1" 2>/dev/null || true; }

# --- run a container's own healthcheck command in it, once -------------------
# Reads .Config.Healthcheck.Test (["CMD", args...] or ["CMD-SHELL", "cmd"]) and runs it with
# docker exec, so the gate needs neither Docker's health interval nor `start_interval` (Engine 25+,
# the box's version is unknown). Returns 2 when the container declares no healthcheck.
run_healthcheck() {
    local cid="$1" kind
    local -a test=()
    mapfile -t test < <(docker inspect --format '{{if .Config.Healthcheck}}{{range .Config.Healthcheck.Test}}{{println .}}{{end}}{{end}}' "$cid" 2>/dev/null | sed '/^$/d')
    (( ${#test[@]} )) || return 2
    kind="${test[0]}"
    case "$kind" in
        CMD) timeout 15 docker exec "$cid" "${test[@]:1}" >/dev/null 2>&1 ;;
        CMD-SHELL) timeout 15 docker exec "$cid" sh -c "${test[1]}" >/dev/null 2>&1 ;;
        *) return 2 ;;
    esac
}

# --- gate one container (by id) until its own check passes ------------------
# Fails at once when the container is no longer running (exited, restarting = crash loop) or Docker
# already calls it unhealthy; else polls run_healthcheck until HEALTH_TIMEOUT_S.
gate_container() {
    local cid="$1" label="$2" deadline state health rc tries=0
    deadline=$(( $(date -u +%s) + HEALTH_TIMEOUT_S ))
    while :; do
        tries=$((tries + 1))
        state="$(docker inspect --format '{{.State.Status}}' "$cid" 2>/dev/null || echo missing)"
        health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$cid" 2>/dev/null || echo none)"
        if [[ "$state" != running ]]; then
            log "$label: container is '$state' (check $tries)"
            return 1
        fi
        if [[ "$health" == unhealthy ]]; then
            log "$label: Docker reports UNHEALTHY (check $tries)"
            return 1
        fi
        rc=0
        run_healthcheck "$cid" || rc=$?
        if (( rc == 0 )); then
            log "$label: healthy (its own check passed, try $tries)"
            return 0
        fi
        if (( rc == 2 )); then
            log "$label: no healthcheck declared — cannot gate (check compose/Dockerfile)"
            return 1
        fi
        if (( $(date -u +%s) >= deadline )); then
            log "$label: health gate TIMED OUT after ${HEALTH_TIMEOUT_S}s"
            return 1
        fi
        sleep "$HEALTH_POLL_S"
    done
}

# --- a rolled copy must have started during this run (the P17 stale-process trap) ---
assert_fresh() {
    local cid="$1" label="$2" started_at started_ts
    started_at="$(docker inspect --format '{{.State.StartedAt}}' "$cid" 2>/dev/null || true)"
    [[ -n "$started_at" ]] || die "$label: cannot read StartedAt of $cid (container missing?)"
    started_ts="$(epoch_of "$started_at")"
    if (( started_ts < DEPLOY_START_TS )); then
        die "$label: $(cname "$cid") predates this deploy (StartedAt=$started_at < deploy start ${DEPLOY_START_TS}) — the stale-process trap; see P17.F1"
    fi
    log "$label: $(cname "$cid") is fresh (StartedAt=$started_at)"
}

# --- diagnostics on failure (no rollback) -----------------------------------
# Dumps compose ps + per-service logs into $REMOTE_ARTIFACT_DIR when set (a folder that stays on
# the box: the logs hold users' data), else prints status inline. Never fails the deploy.
capture_artifacts() {
    log "capturing diagnostics"
    if [[ -n "${REMOTE_ARTIFACT_DIR:-}" ]]; then
        mkdir -p "$REMOTE_ARTIFACT_DIR" 2>/dev/null || true
        dc ps -a                           > "$REMOTE_ARTIFACT_DIR/deploy-compose-ps.txt"   2>&1 || true
        dc logs --no-color --tail 300 api  > "$REMOTE_ARTIFACT_DIR/deploy-api-logs.txt"     2>&1 || true
        dc logs --no-color --tail 300 knowledge-web  > "$REMOTE_ARTIFACT_DIR/deploy-web-logs.txt"     2>&1 || true
        dc logs --no-color --tail 300 mcp  > "$REMOTE_ARTIFACT_DIR/deploy-mcp-logs.txt"     2>&1 || true
        dc logs --no-color --tail 300 knowledge-design > "$REMOTE_ARTIFACT_DIR/deploy-design-logs.txt" 2>&1 || true
        log "service logs and diagnostics are on the box, in $REMOTE_ARTIFACT_DIR"
    else
        log "REMOTE_ARTIFACT_DIR unset — printing compose ps inline"
        dc ps -a || true
    fi
}

# --- before a copy joins the edge's network: let the edge forget the last removed address ---
# Docker hands a freed address to the next container that joins the network (seen in the rig: the
# api's old address went to the new knowledge-design copy, which also listens on 8000, so for the
# edge's cache lifetime /healthz got design's 404 and a publish its 405). So after a removal, no
# copy is connected until EDGE_DNS_TTL_S has passed and the edge has re-resolved every name.
LAST_REMOVAL_TS=0
wait_for_freed_address() {
    local left
    (( LAST_REMOVAL_TS > 0 )) || return 0
    left=$(( LAST_REMOVAL_TS + EDGE_DNS_TTL_S - $(date -u +%s) ))
    if (( left > 0 )); then
        log "waiting ${left}s before $1: the edge may still hold the address just freed, and Docker gives it to the next container that joins"
        sleep "$left"
    fi
}

# --- hold a created copy off the networks it serves on, until it is gated ---
# Docker's DNS lists a container under its aliases from the moment it starts, so a new copy started
# on the edge's network would get requests before its check ran. While the copy is only `created`,
# disconnect it from every network whose compose key its GATE_LABEL does not name (the edge's
# external network has no key of this project, so it is always held), remembering each one's
# aliases. Sets HELD_NETS, HELD_SHOWN (what the log calls each: the edge network's real name is the
# box's own) and HELD_ALIASES; returns 1 when the label is missing or nothing is held.
HELD_NETS=()
HELD_SHOWN=()
HELD_ALIASES=()
hold_serving_networks() {
    local cid="$1" label="$2" keep project net key owner aliases shown
    local -a nets=()
    HELD_NETS=(); HELD_SHOWN=(); HELD_ALIASES=()
    keep="$(docker inspect --format "{{index .Config.Labels \"$GATE_LABEL\"}}" "$cid" 2>/dev/null || true)"
    if [[ -z "$keep" ]]; then
        log "$label: the new copy carries no $GATE_LABEL label (compose.prod.yml) — refusing to start it where the edge could reach it"
        return 1
    fi
    project="$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$cid")" || return 1
    mapfile -t nets < <(docker inspect --format '{{range $k, $v := .NetworkSettings.Networks}}{{println $k}}{{end}}' "$cid" | sed '/^$/d')
    for net in "${nets[@]}"; do
        key="$(docker network inspect --format '{{index .Labels "com.docker.compose.network"}}' "$net" 2>/dev/null || true)"
        owner="$(docker network inspect --format '{{index .Labels "com.docker.compose.project"}}' "$net" 2>/dev/null || true)"
        if [[ -n "$key" && "$owner" == "$project" && " $keep " == *" $key "* ]]; then
            continue
        fi
        # Compose lists the service name and a declared alias that equals it both: keep one of each.
        aliases="$(docker inspect --format "{{with index .NetworkSettings.Networks \"$net\"}}{{range .Aliases}}{{println .}}{{end}}{{end}}" "$cid" \
            | awk 'NF && !seen[$0]++' | paste -sd ' ' -)" || return 1
        docker network disconnect "$net" "$cid" || return 1
        shown="the edge's network"
        [[ "$owner" == "$project" ]] && shown="$net"
        HELD_NETS+=("$net")
        HELD_SHOWN+=("$shown")
        HELD_ALIASES+=("$aliases")
        log "$label: new copy held off $shown until it is gated (aliases there: $aliases)"
    done
    if (( ${#HELD_NETS[@]} == 0 )); then
        log "$label: $GATE_LABEL ('$keep') keeps every network of the new copy — refusing to start it where the edge could reach it"
        return 1
    fi
}

# --- connect a gated copy to the networks it was held off, with its aliases ---
release_held_networks() {
    local cid="$1" label="$2" i a
    local -a args
    for i in "${!HELD_NETS[@]}"; do
        args=()
        for a in ${HELD_ALIASES[$i]}; do args+=(--alias "$a"); done
        docker network connect "${args[@]}" "${HELD_NETS[$i]}" "$cid" || return 1
        log "$label: new copy connected to ${HELD_SHOWN[$i]} (aliases: ${HELD_ALIASES[$i]})"
    done
}

# --- a roll step failed: remove the new copy, keep the old, say so, stop the deploy ---
# Removes every copy of the service that is not one of the old ones (a `created` one included),
# captures diagnostics and exits non-zero. $3 = what happened, e.g. "the new copy failed its health
# check"; $4.. = the old copies' ids.
abandon_new_copy() {
    local svc="$1" label="$2" what="$3" id known
    shift 3
    known=" $* "
    while read -r id; do
        [[ -n "$id" && "$known" != *" $id "* ]] || continue
        log "$label: removing the new copy $(cname "$id") ($(docker inspect --format '{{.State.Status}}' "$id" 2>/dev/null || echo gone))"
        docker rm -f "$id" >/dev/null 2>&1 || true
    done < <(service_ids "$svc")
    capture_artifacts
    if (( $# )); then
        die "$label: $what. The new copy was removed (none is left); the old copy kept serving. Not touched this run: ${ROLL_AFTER:-none}. NO rollback needed; fix forward and re-dispatch."
    fi
    die "$label: $what. The new copy was removed; there was no old copy, so $label is DOWN. Fix forward and re-dispatch."
}

# --- roll one service: new copy held back, gated, connected, the edge told, the old retired ---
roll_service() {
    local svc="$1" label="knowledge-${1#knowledge-}" id state grace connected_ts wait_s cid
    local -a old=() stale=() new=()
    # Old copies: the running ones serve until the new copy is gated; one that is not running
    # (exited, created, or crash-looping in `restarting`) serves nothing and is removed first.
    while read -r id; do
        [[ -n "$id" ]] || continue
        state="$(docker inspect --format '{{.State.Status}}' "$id" 2>/dev/null || echo missing)"
        if [[ "$state" == running ]]; then old+=("$id"); else stale+=("$id"); fi
    done < <(service_ids "$svc")
    for id in "${stale[@]}"; do
        log "$label: removing a copy that is not running ($(cname "$id"), $(docker inspect --format '{{.State.Status}}' "$id" 2>/dev/null || echo gone))"
        docker rm -f "$id" >/dev/null 2>&1 || true
    done

    if (( ${#old[@]} == 0 )); then
        log "$label: no running copy — creating the first one"
    else
        local names=() o
        for o in "${old[@]}"; do names+=("$(cname "$o")"); done
        log "$label: rolling — old copy ${names[*]} keeps serving; creating a new one"
    fi
    # a. Created, not started: nothing can reach it yet.
    if ! dc up --no-start --no-deps --no-build --no-recreate --scale "$svc=$(( ${#old[@]} + 1 ))" "$svc"; then
        abandon_new_copy "$svc" "$label" "docker compose could not create the new copy" "${old[@]}"
    fi
    local known=" ${old[*]} "
    while read -r id; do
        [[ -n "$id" && "$known" != *" $id "* ]] && new+=("$id")
    done < <(service_ids "$svc")
    if (( ${#new[@]} != 1 )); then
        abandon_new_copy "$svc" "$label" "docker compose made ${#new[@]} new copies, not one" "${old[@]}"
    fi
    cid="${new[0]}"
    log "$label: new copy $(cname "$cid") ($(printf '%.12s' "$cid")) created"

    # b. Held off the networks it serves on; c. started and gated where nothing routes to it.
    if ! hold_serving_networks "$cid" "$label"; then
        abandon_new_copy "$svc" "$label" "the new copy could not be held off its serving networks" "${old[@]}"
    fi
    if ! docker start "$cid" >/dev/null; then
        abandon_new_copy "$svc" "$label" "the new copy could not start" "${old[@]}"
    fi
    log "$label: new copy $(cname "$cid") started; no alias names it yet"
    if ! gate_container "$cid" "$label new copy $(cname "$cid")"; then
        if [[ -n "${REMOTE_ARTIFACT_DIR:-}" ]]; then
            mkdir -p "$REMOTE_ARTIFACT_DIR" 2>/dev/null || true
            docker logs --tail 300 "$cid" > "$REMOTE_ARTIFACT_DIR/deploy-$svc-new-copy-logs.txt" 2>&1 || true
        else
            docker logs --tail 50 "$cid" 2>&1 | sed 's/^/[new copy] /' || true
        fi
        abandon_new_copy "$svc" "$label" "the new copy failed its health check; it never took a request" "${old[@]}"
    fi

    # d. Connected: from here the alias names both copies.
    wait_for_freed_address "connecting $label's new copy"
    if ! release_held_networks "$cid" "$label"; then
        abandon_new_copy "$svc" "$label" "the new copy could not be connected to its serving networks" "${old[@]}"
    fi
    connected_ts="$(date -u +%s)"

    if (( ${#old[@]} )); then
        # e. The edge learns the new address before the old one goes away.
        wait_s=$(( connected_ts + EDGE_DNS_TTL_S - $(date -u +%s) ))
        if (( wait_s > 0 )); then
            log "$label: both copies serving; waiting ${wait_s}s so the edge's resolver learns the new one (EDGE_DNS_TTL_S=${EDGE_DNS_TTL_S} from its connect)"
            sleep "$wait_s"
        fi
        # f. The new copy's grace period (stop_grace_period) also bounds the old copy's stop: an
        # old copy created before this compose file carries Docker's default 10 s.
        grace="$(docker inspect --format '{{if .Config.StopTimeout}}{{.Config.StopTimeout}}{{end}}' "$cid" 2>/dev/null || true)"
        for id in "${old[@]}"; do
            log "$label: stopping the old copy $(cname "$id") (graceful, up to ${grace:-10}s), then removing it"
            if ! docker stop -t "${grace:-10}" "$id" >/dev/null || ! docker rm "$id" >/dev/null; then
                capture_artifacts
                die "$label: could not stop and remove the old copy $(cname "$id"); the new copy $(cname "$cid") is gated and serving beside it. Not touched this run: ${ROLL_AFTER:-none}. Remove the old copy by hand (docker rm -f) and re-dispatch."
            fi
        done
        LAST_REMOVAL_TS="$(date -u +%s)"
    fi
    assert_fresh "$cid" "$label"
    log "$label: rolled — $(cname "$cid") is the one copy serving"
}

# Postgres config drift: a deploy never recreates the database, so a changed postgres service
# (image, env, logging) waits for the operator; say so once per run.
note_postgres_drift() {
    local want have id
    id="$(dc ps -q postgres 2>/dev/null | head -n 1)"
    [[ -n "$id" ]] || return 0
    want="$(dc config --hash postgres 2>/dev/null | awk '{print $2}')"
    have="$(docker inspect --format '{{index .Config.Labels "com.docker.compose.config-hash"}}' "$id" 2>/dev/null || true)"
    if [[ -n "$want" && -n "$have" && "$want" != "$have" ]]; then
        log "NOTE: the postgres service's config changed; the deploy does not restart the database. Apply it at a quiet moment: docker compose -f $COMPOSE_FILE up -d --no-deps postgres"
    fi
}

# The gated api and design copies reach postgres on DB_NETWORK, being held off the edge's network
# until their check passes. A postgres created before that network was in compose.prod.yml is not
# on it (`--no-recreate` keeps the container as it was; compose only creates the network), so it is
# connected here, in place: joining a network restarts nothing.
connect_postgres_to_db_network() {
    local pg="$1" project net
    project="$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$pg")" || return 1
    net="$(docker network ls --filter "label=com.docker.compose.project=$project" \
        --filter "label=com.docker.compose.network=$DB_NETWORK" --format '{{.Name}}' | head -n 1)"
    if [[ -z "$net" ]]; then
        log "no '$DB_NETWORK' network of project '$project' (compose.prod.yml declares it on postgres)"
        return 1
    fi
    if docker inspect --format '{{range $k, $v := .NetworkSettings.Networks}}{{println $k}}{{end}}' "$pg" | grep -qx "$net"; then
        return 0
    fi
    log "connecting postgres to $net, the network the gated api and design copies reach it on"
    docker network connect "$net" "$pg"
}

# --- reconcile script (runs INSIDE the one-shot api container as root, POSIX sh) ---
# Kept strictly POSIX (the entrypoint override is `sh` = dash in the slim image): no
# bashisms. Fetch, then fast-forward or rebase the LOCAL branch; never push, never force.
# Reads TARGET_SHA / LOCK_TRIES / LOCK_INTERVAL from the environment injected via `-e` below.
#
# Assigned via `read -r -d ''` (not `$(cat <<…)`): a heredoc inside command
# substitution whose body contains an apostrophe trips bash 3.2's parser (macOS
# static-check toolchain), while this idiom parses cleanly there AND on the box's
# modern bash. `read -d ''` returns non-zero at EOF (no NUL), hence the `|| true`.
IFS='' read -r -d '' RECONCILE_SCRIPT <<'RECONCILE' || true
set -eu
cd /repo

echo "[reconcile] pwd=$(pwd)  head=$(git rev-parse --short HEAD 2>/dev/null || echo UNKNOWN)"

# Never operate off `main`. If somehow detached or on another branch, refuse rather than
# risk stranding a local commit.
branch="$(git symbolic-ref --short -q HEAD || true)"
if [ "$branch" != "main" ]; then
  echo "[reconcile] ERROR: box clone is not on 'main' (on: ${branch:-DETACHED HEAD}); refusing (never detach/reset/force)"
  exit 1
fi

# Refuse a dirty TRACKED tree (nothing in the app writes this checkout, so it is a hand edit);
# an ahead CLEAN tree passes.
if ! git diff --quiet || ! git diff --cached --quiet; then
  echo "[reconcile] ERROR: dirty tracked worktree — nothing in the app writes this checkout, so this is a hand edit; refusing"
  git status --short || true
  exit 1
fi

# Wait out another git process holding .git/index.lock. Accept the small residual race (one
# could grab the lock right after this check); a git op that then hits the lock fails loudly
# under `set -e` — manual dispatch is rare.
i=0
while [ -f .git/index.lock ]; do
  i=$((i + 1))
  if [ "$i" -gt "${LOCK_TRIES:-6}" ]; then
    echo "[reconcile] ERROR: .git/index.lock persisted after ${LOCK_TRIES:-6} checks (stale lock or a long git process); refusing"
    exit 1
  fi
  echo "[reconcile] .git/index.lock present (another git process running?) — waiting ${LOCK_INTERVAL:-3}s [$i/${LOCK_TRIES:-6}]"
  sleep "${LOCK_INTERVAL:-3}"
done

# Fetch origin/main. This container holds no git credential, so `origin` must be an address anyone
# can read. The configured value is never printed: an address can carry a token.
case "$(git config --get remote.origin.url || true)" in
  https://*) ;;
  *)
    echo "[reconcile] ERROR: the checkout's 'origin' is not an https address, and the deploy holds no key to fetch with: point it at the public repository (git remote set-url origin https://github.com/<owner>/<repository>.git); refusing"
    exit 1
    ;;
esac
if ! git fetch --prune origin main; then
  echo "[reconcile] ERROR: could not fetch origin/main (git's own message is in the output kept on the box)"
  exit 1
fi
fetched="$(git rev-parse --verify 'FETCH_HEAD^{commit}')"
echo "[reconcile] fetched origin/main tip: $fetched"

# Fail-closed ancestor gate vs the runner-provided TARGET_SHA. THIS in-container check is the
# authoritative one: the remote script runs as a user who cannot write the root-owned .git, so it
# delegates all authoritative git here. It always passes a 40-hex SHA, so this branch always fires
# on a real deploy.
# NB: we deploy the fetched TIP, not this SHA (deliberate divergence — see deploy.sh header).
if [ -n "${TARGET_SHA:-}" ]; then
  if ! git cat-file -e "${TARGET_SHA}^{commit}" 2>/dev/null; then
    echo "[reconcile] ERROR: TARGET_SHA ${TARGET_SHA} not present after fetch"
    exit 1
  fi
  if ! git merge-base --is-ancestor "${TARGET_SHA}" "$fetched"; then
    echo "[reconcile] ERROR: TARGET_SHA ${TARGET_SHA} is not an ancestor of fetched origin/main"
    exit 1
  fi
  echo "[reconcile] TARGET_SHA ${TARGET_SHA} confirmed reachable from the fetched tip (deploying the TIP)"
fi

head="$(git rev-parse HEAD)"
if [ "$head" = "$fetched" ]; then
  echo "[reconcile] already at origin/main tip — nothing to reconcile"
elif git merge-base --is-ancestor "$head" "$fetched"; then
  # Box strictly behind → fast-forward only (never a merge commit, never force).
  echo "[reconcile] box behind tip — fast-forward (ff-only)"
  if ! git merge --ff-only "$fetched"; then
    echo "[reconcile] ERROR: the fast-forward failed and moved nothing (git's own message is in the output kept on the box)"
    exit 1
  fi
elif ! git merge-base "$head" "$fetched" >/dev/null; then
  # Two histories with no commit in common: a rebase would replay the whole old one and conflict.
  echo "[reconcile] ERROR: the checkout's HEAD ${head} shares no history with origin/main (the repository was replaced): join the two once with 'git replace --graft', then re-dispatch; refusing"
  exit 1
else
  # Box ahead/diverged (a commit made on the box) → rebase onto the tip.
  echo "[reconcile] box ahead/diverged — rebasing local commit(s) onto the tip"
  if git rebase "$fetched"; then
    echo "[reconcile] rebase clean"
  else
    echo "[reconcile] ERROR: rebase conflict — aborting (never leave a half-rebased clone)"
    git rebase --abort || true
    exit 1
  fi
fi

echo "[reconcile] done — HEAD now $(git rev-parse HEAD) on main"
RECONCILE


# --- preflight ---------------------------------------------------------------
command -v git >/dev/null || die "git not found"
command -v docker >/dev/null || die "docker not found"
docker compose version >/dev/null 2>&1 || die "'docker compose' (v2 plugin) not found"

cd "$APP_DIR"
[[ -f "$COMPOSE_FILE" ]] || die "compose file not found: $APP_DIR/$COMPOSE_FILE"
[[ -d .git ]] || die "not a git checkout: $APP_DIR (clone the repo here first)"
[[ -f "$ENV_FILE" ]] || die "env file not found: $APP_DIR/$ENV_FILE (create it: compose.prod.yml names every setting it reads)"
[[ -r "$ENV_FILE" ]] || die "env file is not readable by the deploy's user: $APP_DIR/$ENV_FILE"

if [[ -n "$TARGET_SHA" && ! "$TARGET_SHA" =~ ^[0-9a-fA-F]{7,40}$ ]]; then
    log "WARNING: TARGET_SHA='$TARGET_SHA' is not a git SHA — the in-container assert will validate it"
fi

log "repo: $APP_DIR   compose: $COMPOSE_FILE   target-sha: ${TARGET_SHA:-<none, deploy tip>}   script: ${BASH_SOURCE[0]}"
# Not a [deploy] line, so it stays on the box: a public run need not name the server's versions.
echo "docker: engine $(docker version --format '{{.Server.Version}} (API {{.Server.APIVersion}})' 2>/dev/null || echo unknown), client $(docker version --format '{{.Client.Version}}' 2>/dev/null || echo unknown); $(docker compose version 2>/dev/null || echo 'compose unknown')"

# --- 0. what the box itself must provide -------------------------------------
# compose.prod.yml joins the edge's network, which belongs to the box and not to this project: its
# name is EDGE_NETWORK in the box's .env. Checked before the reconcile, because the compose file that
# needs it may only arrive with the reconcile, and Compose would then refuse half-way.
# Compose reads the value here too, so every form of the line it accepts passes: it prints the one
# "image" of a file on standard input ("=" and the value, so an unset one is no error). Its own
# messages can quote the .env, so they are dropped.
edge_network="$(printf 'services: {edge: {image: "=${EDGE_NETWORK-}"}}\n' | docker compose --env-file "$ENV_FILE" -f - config --images 2>/dev/null | sed 's/^=//')" || die "Docker Compose cannot read $APP_DIR/$ENV_FILE ('docker compose -f $COMPOSE_FILE config -q', run there, says why). Nothing was changed."
[[ -n "$edge_network" ]] || die "EDGE_NETWORK is missing from $APP_DIR/$ENV_FILE: add the name of the Docker network the edge serves on. Nothing was changed."
docker network inspect "$edge_network" >/dev/null 2>&1 \
    || die "EDGE_NETWORK in $APP_DIR/$ENV_FILE names no Docker network of this box. Nothing was changed."

if [[ "${DEPLOY_RECONCILED:-}" == 1 ]]; then
    log "the checkout was reconciled by the run that handed over to this script; continuing at the build"
else
    # --- 1. reconcile the checkout on `main` (one-shot api-service container) ---
    # A separate one-shot container reusing the api service (mounts, network, baked
    # safe.directory + identity); the serving api is untouched. `--no-deps` never
    # starts another service; `-T` disables the TTY; `--name` is unique per run.
    log "reconciling the checkout (one-shot container '$RECONCILE_CONTAINER' reusing the api service)"
    if ! dc run --rm -T --no-deps \
            --name "$RECONCILE_CONTAINER" \
            -e "TARGET_SHA=${TARGET_SHA}" \
            -e "LOCK_TRIES=${LOCK_TRIES}" \
            -e "LOCK_INTERVAL=${LOCK_INTERVAL}" \
            --entrypoint sh \
            api -c "$RECONCILE_SCRIPT"; then
        die "reconcile failed (see [reconcile] output above). The checkout was NOT moved backwards and nothing was rebuilt or restarted. Fix forward: merge a corrected commit to origin/main and re-dispatch."
    fi

    # The tip may carry newer deploy steps than the script running now (main moved after the
    # dispatch): hand over to the reconciled script so the code and its steps always match.
    reconciled="$APP_DIR/deploy/deploy.sh"
    if [[ -f "$reconciled" && "$(cksum < "$reconciled")" != "$SELF_SUM" ]]; then
        log "the reconciled deploy/deploy.sh differs from this script — handing over to it"
        DEPLOY_RECONCILED=1 exec bash "$reconciled" "$TARGET_SHA"
    fi
fi

# --- 2. build the images (no container changes) -------------------------------
log "building images (COMPOSE_BAKE=false docker compose build)"
dc build || die "docker compose build FAILED — no container was touched, so the running copies still serve. Fix forward and re-dispatch."

# --- 3. postgres up, never recreated, and gated -------------------------------
# On a steady box a no-op; on a first deploy it creates the service. `--no-recreate`: a deploy
# never restarts the database under the serving api (a changed postgres service is noted).
log "ensuring postgres is up (up -d --no-recreate postgres)"
dc up -d --no-deps --no-recreate postgres || { capture_artifacts; die "docker compose up postgres FAILED — no app container was touched."; }
pg_id="$(dc ps -q postgres | head -n 1)"
[[ -n "$pg_id" ]] || die "postgres is not running — cannot migrate; no app container was touched."
gate_container "$pg_id" knowledge-postgres || die "postgres did not become healthy — cannot migrate; no app container was touched."
connect_postgres_to_db_network "$pg_id" || { capture_artifacts; die "could not connect postgres to its '$DB_NETWORK' network — no app container was touched."; }
note_postgres_drift

# --- 4. migrations (one-shot api-service container) ---------------------------
# After the reconcile (alembic/ carries the new revisions through the bind mount) and before any
# new copy starts (the P25 incident: new code SELECTing unmigrated columns). Old copies keep
# serving on the new schema through the switch: revisions expand only (the migration rule).
log "applying alembic migrations (one-shot container '$MIGRATE_CONTAINER' reusing the api service)"
if ! dc run --rm -T --no-deps \
        --name "$MIGRATE_CONTAINER" \
        --entrypoint sh \
        api -c 'cd /repo && alembic upgrade head'; then
    die "alembic upgrade head FAILED — no app container was touched, so the running copies still serve. Inspect the alembic output above, fix forward (a corrected migration on origin/main), and re-dispatch."
fi

# --- 5. roll each app service ---------------------------------------------------
ROLL_AFTER="$ROLL_SERVICES"   # the services still to roll, named if one fails
for svc in $ROLL_SERVICES; do
    ROLL_AFTER="${ROLL_AFTER#*"$svc"}"
    ROLL_AFTER="${ROLL_AFTER# }"
    roll_service "$svc"
done

# --- 6. the backup, then anything missing -------------------------------------------
# The nightly backup runs deploy/backup.sh from the bind mount and reads it once, at start:
# recreate it so a changed script takes effect (it serves nothing; it sleeps outside 03:30).
# No wait for a freed address: it listens on no port the edge uses, so a request the edge
# still sends to mcp's old address is refused there and retried on the new copy.
log "recreating the nightly backup (knowledge-backup: bind-mounted script)"
dc up -d --no-deps --no-build --force-recreate backup \
    || { capture_artifacts; die "recreating the backup FAILED — every service rolled and serves; the nightly backup may not be running. Fix forward and re-dispatch."; }
# Starts any service with no container yet and removes orphans; `--no-recreate` leaves every
# rolled service (and postgres) exactly as it is.
log "starting anything missing (up -d --no-recreate --remove-orphans)"
dc up -d --no-build --no-recreate --remove-orphans \
    || { capture_artifacts; die "the closing 'up -d --no-recreate --remove-orphans' FAILED — every service rolled and serves. Fix forward and re-dispatch."; }

log "DONE — origin/main's tip is live: every service in ($ROLL_SERVICES) rolled, each new copy reachable only once it passed its check and the old copy serving until then (api at knowledge-api:8000, web at knowledge-web:3000, mcp at knowledge-mcp:9000, design at knowledge-design:8000)."
