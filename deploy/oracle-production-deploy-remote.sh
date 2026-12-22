#!/usr/bin/env bash
set -Eeuo pipefail

# Runs ON the box (shipped + invoked by github-actions-production-deploy.sh) as the deploy's login
# user. It is the orchestration layer, not the git gate: it asserts its inputs, hands off to
# deploy.sh — which owns ALL authoritative git inside its one-shot root container (on-`main` check,
# dirty-worktree refusal, fetch, fail-closed TARGET_SHA ancestor gate, ff/rebase), then the build,
# the migration and the rolling switch — and keeps the run's records on the box.
#
# Why no git gate here: the checkout's .git objects are root-owned (deploy.sh's container writes
# them), so this user cannot fetch into it. The git below is a best-effort `git status` record.
#
# WHICH deploy.sh (the self-upgrade hand-off): the runner ships the TARGET commit's deploy.sh beside
# this script and names it in DEPLOY_SCRIPT, and this script runs that one with APP_DIR=REPO_PATH. The
# box's own deploy/deploy.sh is still the old commit's until the reconcile moves the checkout, so
# running it would deploy the new code with the old steps. Without DEPLOY_SCRIPT (a hand run on the
# box) it falls back to the checkout's deploy/deploy.sh.
#
# WHAT STAYS HERE: the whole output, the service logs and `compose ps` go into REMOTE_ARTIFACT_DIR,
# one folder per run. These scripts remove it on no schedule: each deploy starts by removing this
# login's folders of that name, beside its own, that are 14 days old or older, so the last ones can
# stay until someone deploys again (the box's own cleaning of /tmp may come sooner). A deploy's run
# is public, and those hold users' data; the runner shows only the step lines
# ([oracle-production-deploy], [deploy], [reconcile]), so nothing private may go into a log or die
# line of these scripts.
#
# It never touches the edge: no vhost is installed and nothing of the edge's is run.

TARGET_SHA="${TARGET_SHA:-}"
REPO_PATH="${REPO_PATH:-/opt/knowledge}"
REMOTE_ARTIFACT_DIR="${REMOTE_ARTIFACT_DIR:-/tmp/knowledge-gha-artifacts-hand-$(date -u +%Y%m%dT%H%M%SZ)}"
COMPOSE_FILE="${DEPLOY_COMPOSE_FILE:-compose.prod.yml}"
DEPLOY_SCRIPT="${DEPLOY_SCRIPT:-}"

# This user does not own the checkout's .git objects, so a bare `git` can trip "detected dubious
# ownership"; `-c safe.directory` quiets that check and never mutates config.
GIT=(git -c "safe.directory=${REPO_PATH}")

log() {
  printf '[oracle-production-deploy] %s\n' "$*"
}

die() {
  printf '[oracle-production-deploy] ERROR: %s\n' "$*" >&2
  exit 1
}

# Records a command's output in the folder; never fails the deploy.
record() {
  local label="$1"
  shift
  "$@" > "${REMOTE_ARTIFACT_DIR}/${label}.txt" 2>&1 || true
}

main() {
  [ -n "${TARGET_SHA}" ] || die "TARGET_SHA is required"
  [[ "${TARGET_SHA}" =~ ^[0-9a-fA-F]{40}$ ]] || die "TARGET_SHA must be a 40-character git SHA"
  [ -d "${REPO_PATH}/.git" ] || die "REPO_PATH is not a git checkout: ${REPO_PATH}"

  # Before the mkdir, so an old folder named again starts empty. The name without a suffix is a hand
  # run's of an older script. find counts whole days: +13 is 14 days or more.
  find "$(dirname "${REMOTE_ARTIFACT_DIR}")" -maxdepth 1 -type d \
    \( -name 'knowledge-gha-artifacts' -o -name 'knowledge-gha-artifacts-*' \) \
    -user "$(id -un)" -mtime +13 -exec rm -rf {} + 2>/dev/null || true
  mkdir -p "${REMOTE_ARTIFACT_DIR}"
  chmod 700 "${REMOTE_ARTIFACT_DIR}"   # the box has other users, and the logs are not theirs
  local kept="kept 14 days, then removed by the next deploy"
  case "$(basename "${REMOTE_ARTIFACT_DIR}")" in
    knowledge-gha-artifacts | knowledge-gha-artifacts-*) ;;
    *) kept="kept until you remove it" ;;   # a folder the caller named otherwise
  esac

  cd "${REPO_PATH}"
  record git-before "${GIT[@]}" status --short --branch

  local script="deploy/deploy.sh" which="the checkout's deploy/deploy.sh (no DEPLOY_SCRIPT shipped)"
  if [ -n "${DEPLOY_SCRIPT}" ]; then
    [ -r "${DEPLOY_SCRIPT}" ] || die "DEPLOY_SCRIPT is not readable: ${DEPLOY_SCRIPT}"
    script="${DEPLOY_SCRIPT}"
    which="the target's deploy.sh, shipped by the runner"
  fi
  log "deploying ${TARGET_SHA} with ${which}"

  set +e
  APP_DIR="${REPO_PATH}" COMPOSE_FILE="${COMPOSE_FILE}" REMOTE_ARTIFACT_DIR="${REMOTE_ARTIFACT_DIR}" \
    bash "${script}" "${TARGET_SHA}" 2>&1 | tee "${REMOTE_ARTIFACT_DIR}/deploy-output.txt"
  local deploy_status="${PIPESTATUS[0]}"
  set -e

  record compose-ps docker compose -f "${COMPOSE_FILE}" ps -a
  record git-after "${GIT[@]}" status --short --branch

  if [ "${deploy_status}" -ne 0 ]; then
    log "FAILED with status ${deploy_status}. The whole output and the service logs are on the box, in ${REMOTE_ARTIFACT_DIR} (${kept})."
    exit "${deploy_status}"
  fi
  log "all four services rolled. The whole output is on the box, in ${REMOTE_ARTIFACT_DIR} (${kept})."
}

main "$@"
