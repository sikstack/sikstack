#!/usr/bin/env bash
set -Eeuo pipefail

# Runs on the GitHub Actions runner: SSH to the box and execute the on-box deploy against its checkout
# (/opt/knowledge). TRANSPORT ONLY — no git and no docker here. It ships the on-box gate
# (oracle-production-deploy-remote.sh) AND this commit's deploy/deploy.sh into one fresh /tmp folder on
# the box, then runs the gate with DEPLOY_SCRIPT naming the shipped deploy.sh, so the deploy steps that
# run are the target's even when the box's checkout still holds an older one (the self-upgrade
# hand-off). It installs no edge vhost.
#
# WHAT A READER OF THE RUN SEES. The run's log and artifact are public, so this script is the gate:
#   * of all the box prints, only the scripts' own step lines pass (public_lines); a build's, a
#     migration's or a service's output never does. It stays on the box, in the folder the run names;
#   * ssh and scp name the server and the login in their own errors, so their stderr goes to a
#     temporary file and only the KIND of failure is printed (ssh_failure);
#   * the address and the login come from the environment, have no default here and are never printed.
# GitHub masks the secrets' values too; nothing here relies on it.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
REMOTE_SCRIPT_SOURCE="${SCRIPT_DIR}/oracle-production-deploy-remote.sh"
DEPLOY_SCRIPT_SOURCE="${SCRIPT_DIR}/deploy.sh"

TARGET_SHA="${TARGET_SHA:-${GITHUB_SHA:-}}"
ORACLE_SSH_HOST="${ORACLE_SSH_HOST:-}"
ORACLE_SSH_USER="${ORACLE_SSH_USER:-}"
ORACLE_SSH_PORT="${ORACLE_SSH_PORT:-22}"
ORACLE_REPO_PATH="${ORACLE_REPO_PATH:-/opt/knowledge}"
ORACLE_SSH_PRIVATE_KEY="${ORACLE_SSH_PRIVATE_KEY:-}"
ORACLE_SSH_KNOWN_HOSTS="${ORACLE_SSH_KNOWN_HOSTS:-}"
ORACLE_SSH_PASSPHRASE="${ORACLE_SSH_PASSPHRASE:-}"
ARTIFACT_DIR="${ARTIFACT_DIR:-production-deploy-artifacts}"
RUN_ID="${GITHUB_RUN_ID:-manual}-${GITHUB_RUN_ATTEMPT:-1}"

TMP_DIR=""
SSH_ERR=""
SSH_AGENT_STARTED=0

log() {
  printf '[production-deploy] %s\n' "$*"
}

die() {
  printf '[production-deploy] ERROR: %s\n' "$*" >&2
  exit 1
}

require_env() {
  local name="$1"
  local value="${!name:-}"
  if [ -z "${value}" ]; then
    die "required setting is missing: ${name} (the ORACLE_SSH_* ones are secrets of the production environment). Nothing was deployed."
  fi
}

shell_quote() {
  printf '%q' "$1"
}

# The one way the box's output reaches this run: the step lines, into the log and the artifact.
public_lines() {
  grep --line-buffered -E '^\[(oracle-production-deploy|deploy|reconcile)\] ' \
    | tee -a "${REPO_ROOT}/${ARTIFACT_DIR}/deploy-steps.log" || true
}

# Says why ssh or scp failed without its own words, which name the server and the login.
ssh_failure() {
  case "$(cat "${SSH_ERR}" 2>/dev/null)" in
    *"Host key verification failed"* | *"HOST IDENTIFICATION HAS CHANGED"*)
      echo "the server's host key is not the pinned one (ORACLE_SSH_KNOWN_HOSTS)" ;;
    *"Permission denied"*) echo "the login was refused (ORACLE_SSH_USER, ORACLE_SSH_PRIVATE_KEY)" ;;
    *"Could not resolve"*) echo "the server's name does not resolve (ORACLE_SSH_HOST)" ;;
    *"timed out"* | *"refused"* | *"unreachable"* | *"No route"*)
      echo "the server did not answer (ORACLE_SSH_HOST, or the server is down)" ;;
    *"closed"* | *"reset"* | *"Broken pipe"*) echo "the connection was cut" ;;
    *) echo "ssh gave another reason, withheld because its message can name the server" ;;
  esac
}

cleanup() {
  if [ "${SSH_AGENT_STARTED}" -eq 1 ]; then
    ssh-agent -k >/dev/null 2>&1 || true
  fi
  if [ -n "${TMP_DIR}" ]; then
    rm -rf "${TMP_DIR}"
  fi
}

validate_inputs() {
  require_env TARGET_SHA
  require_env ORACLE_SSH_HOST
  require_env ORACLE_SSH_USER
  require_env ORACLE_REPO_PATH
  require_env ORACLE_SSH_PRIVATE_KEY
  require_env ORACLE_SSH_KNOWN_HOSTS

  [[ "${TARGET_SHA}" =~ ^[0-9a-fA-F]{40}$ ]] || die "TARGET_SHA must be a 40-character git SHA"
  [[ "${ORACLE_SSH_PORT}" =~ ^[0-9]+$ ]] || die "ORACLE_SSH_PORT must be numeric"
  [ -f "${REMOTE_SCRIPT_SOURCE}" ] || die "remote deploy helper not found: ${REMOTE_SCRIPT_SOURCE}"
  [ -f "${DEPLOY_SCRIPT_SOURCE}" ] || die "deploy script not found: ${DEPLOY_SCRIPT_SOURCE}"
}

prepare_ssh() {
  TMP_DIR="$(mktemp -d)"
  local key_file="${TMP_DIR}/oracle_deploy_key"
  local known_hosts_file="${TMP_DIR}/known_hosts"

  SSH_ERR="${TMP_DIR}/ssh-stderr"
  umask 077
  printf '%s\n' "${ORACLE_SSH_PRIVATE_KEY}" > "${key_file}"
  printf '%s\n' "${ORACLE_SSH_KNOWN_HOSTS}" > "${known_hosts_file}"

  SSH_COMMON=(
    -o BatchMode=yes
    -o StrictHostKeyChecking=yes
    -o UserKnownHostsFile="${known_hosts_file}"
    -o IdentitiesOnly=yes
  )

  if [ -n "${ORACLE_SSH_PASSPHRASE}" ]; then
    local askpass="${TMP_DIR}/askpass.sh"
    cat > "${askpass}" <<'ASKPASS'
#!/usr/bin/env bash
printf '%s\n' "${ORACLE_SSH_PASSPHRASE}"
ASKPASS
    chmod 700 "${askpass}"
    eval "$(ssh-agent -s)" >/dev/null
    SSH_AGENT_STARTED=1
    DISPLAY=none SSH_ASKPASS="${askpass}" SSH_ASKPASS_REQUIRE=force ssh-add "${key_file}" </dev/null >/dev/null 2>&1 \
      || die "the login key could not be opened with ORACLE_SSH_PASSPHRASE. Nothing was deployed."
  fi

  SSH_COMMON+=(-i "${key_file}")

  SSH_CMD=(ssh "${SSH_COMMON[@]}" -p "${ORACLE_SSH_PORT}")
  SCP_CMD=(scp "${SSH_COMMON[@]}" -P "${ORACLE_SSH_PORT}")
}

main() {
  validate_inputs
  trap cleanup EXIT
  prepare_ssh
  mkdir -p "${REPO_ROOT}/${ARTIFACT_DIR}"

  local remote="${ORACLE_SSH_USER}@${ORACLE_SSH_HOST}"
  local sha_short="${TARGET_SHA:0:12}"
  local remote_dir="/tmp/knowledge-gha-deploy-${RUN_ID}-${sha_short}"
  local remote_script="${remote_dir}/oracle-production-deploy-remote.sh"
  local remote_deploy_script="${remote_dir}/deploy.sh"
  local remote_artifact_dir="/tmp/knowledge-gha-artifacts-${RUN_ID}-${sha_short}"

  log "Deploying ${sha_short} to the server's ${ORACLE_REPO_PATH} (shipping this commit's deploy.sh)"

  "${SSH_CMD[@]}" "${remote}" "rm -rf $(shell_quote "${remote_dir}") $(shell_quote "${remote_artifact_dir}") && mkdir -p -m 700 $(shell_quote "${remote_dir}") $(shell_quote "${remote_artifact_dir}")" \
    >/dev/null 2>"${SSH_ERR}" || die "could not prepare the server's folders: $(ssh_failure). Nothing was deployed."
  "${SCP_CMD[@]}" "${REMOTE_SCRIPT_SOURCE}" "${DEPLOY_SCRIPT_SOURCE}" "${remote}:${remote_dir}/" \
    >/dev/null 2>"${SSH_ERR}" || die "could not copy the deploy scripts to the server: $(ssh_failure). Nothing was deployed."

  local remote_command
  remote_command="TARGET_SHA=$(shell_quote "${TARGET_SHA}") REPO_PATH=$(shell_quote "${ORACLE_REPO_PATH}") REMOTE_ARTIFACT_DIR=$(shell_quote "${remote_artifact_dir}") DEPLOY_SCRIPT=$(shell_quote "${remote_deploy_script}") bash $(shell_quote "${remote_script}") 2>&1"

  set +e
  "${SSH_CMD[@]}" "${remote}" "${remote_command}" 2>"${SSH_ERR}" | public_lines
  local deploy_status="${PIPESTATUS[0]}"
  set -e

  # ssh itself exits 255: the deploy may have been cut half-way, and its records are still there.
  if [ "${deploy_status}" -eq 255 ]; then
    die "the connection to the server failed during the deploy: $(ssh_failure). What the server did until then is in its ${remote_artifact_dir}."
  fi

  # Only the shipped scripts go; the records stay (kept 14 days, then removed by the next deploy).
  "${SSH_CMD[@]}" "${remote}" "rm -rf $(shell_quote "${remote_dir}")" >/dev/null 2>&1 || true

  if [ "${deploy_status}" -ne 0 ]; then
    die "remote deploy failed with status ${deploy_status}"
  fi

  log "Remote deploy completed successfully."
}

main "$@"
