#!/usr/bin/env bash
# The nightly backup (compose.prod.yml's `backup` service; deploy/README.md).
#
#   backup.sh once    one backup now, then prune
#   backup.sh loop    one backup every night at BACKUP_AT (the container's TZ), forever
#
# One backup is two files in BACKUP_DIR, both named by one stamp in the container's local time:
#   sikstack-<stamp>.dump     pg_dump -Fc of the accounts plane (PG* env names the server)
#   sikstack-<stamp>.tar.gz   the content root's library folders (docs/, tenants/) and the
#                             data volumes (feedback-attachments/, design-builds/)
# Both are written under `.partial` names and renamed only once both are whole, so a
# half-written file never counts as a backup. A run whose dump, tarball or rename fails
# removes what it wrote, logs FAILED and prunes nothing, so a failed night never pushes a
# good backup out; `once` then exits 1 and `loop` tries again the next night. The newest
# BACKUP_KEEP of each are kept; older ones go (a prune that cannot remove one logs FAILED).
# data/kb.sqlite3 is not backed up: the start-up reindex rebuilds it from the files.
#
# `once` checks every step's status itself rather than leaning on `set -e`: the loop calls
# it on the left of `||`, and there bash ignores `set -e` for the whole function body
# (bash manual, "The Set Builtin", -e). Both modes call it that way, so they fail alike.
set -euo pipefail

OUT="${BACKUP_DIR:-/backups}"
KEEP="${BACKUP_KEEP:-7}"
CONTENT="${BACKUP_CONTENT_ROOT:-/repo}"
DATA="${BACKUP_DATA_ROOT:-/data}"
AT="${BACKUP_AT:-03:30}"

log() { printf '[backup] %s %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$*"; }

# Logs why this run failed and removes the files it wrote (the paths after the reason).
fail_run() {
  local why="$1"
  shift
  log "FAILED: $why; this run kept no backup and pruned nothing" >&2
  rm -f -- "$@"
}

# Removes all but the newest KEEP backups ending in $1; returns 1 if one could not go.
prune() {
  local suffix="$1" files=() n f rc=0
  shopt -s nullglob
  files=("$OUT"/sikstack-*."$suffix")
  shopt -u nullglob
  n=${#files[@]}
  if (( n > KEEP )); then
    # The stamp sorts by time, and the glob is sorted: the first n-KEEP are the oldest.
    for f in "${files[@]:0:n-KEEP}"; do
      if rm -f -- "$f"; then
        log "pruned $(basename "$f")"
      else
        rc=1
      fi
    done
  fi
  return "$rc"
}

once() {
  local stamp dump tarball dump_part tar_part d members=() tar_args=() pruned=0
  stamp="$(date '+%Y%m%d-%H%M%S')"
  dump="$OUT/sikstack-$stamp.dump"
  tarball="$OUT/sikstack-$stamp.tar.gz"
  dump_part="$OUT/.sikstack-$stamp.dump.partial"
  tar_part="$OUT/.sikstack-$stamp.tar.gz.partial"

  for d in docs tenants; do
    if [ -d "$CONTENT/$d" ]; then members+=("$d"); tar_args+=(-C "$CONTENT" "$d"); fi
  done
  for d in feedback-attachments design-builds; do
    if [ -d "$DATA/$d" ]; then members+=("$d"); tar_args+=(-C "$DATA" "$d"); fi
  done
  if (( ${#tar_args[@]} == 0 )); then
    fail_run "no content folders under $CONTENT or $DATA"
    return 1
  fi

  mkdir -p "$OUT" || { fail_run "cannot create $OUT"; return 1; }
  # A killed run's leftovers; a failure here shows again in the writes below.
  rm -f "$OUT"/.*.partial || true

  pg_dump -Fc --no-password -f "$dump_part" \
    || { fail_run "pg_dump exited $?" "$dump_part"; return 1; }
  # Any non-zero tar status fails the night, 1 too ("file changed as we read it").
  tar -czf "$tar_part" "${tar_args[@]}" \
    || { fail_run "tar exited $?" "$dump_part" "$tar_part"; return 1; }
  # -T: a folder already at the final name fails the rename instead of taking the file in.
  mv -T -- "$dump_part" "$dump" \
    || { fail_run "could not rename the dump into place" "$dump_part" "$tar_part"; return 1; }
  mv -T -- "$tar_part" "$tarball" \
    || { fail_run "could not rename the tarball into place" "$dump" "$tar_part"; return 1; }

  log "wrote $(basename "$dump") ($(du -h "$dump" | cut -f1)) and $(basename "$tarball") ($(du -h "$tarball" | cut -f1)): ${members[*]}"
  prune dump || pruned=1
  prune tar.gz || pruned=1
  if (( pruned )); then
    log "FAILED: the backup was written, but an old one could not be pruned" >&2
    return 1
  fi
}

seconds_until_next() {
  local now next
  now="$(date +%s)"
  next="$(date -d "today $AT" +%s)"
  if (( next <= now )); then
    next="$(date -d "tomorrow $AT" +%s)"
  fi
  echo $(( next - now ))
}

case "${1:-}" in
  once)
    once || exit 1
    ;;
  loop)
    log "nightly at $AT ($(date +%Z)), keeping $KEEP, into $OUT"
    while true; do
      wait_s="$(seconds_until_next)"
      log "next backup in ${wait_s}s"
      sleep "$wait_s"
      # A failed night is logged and the loop goes on: `docker compose logs backup` shows it.
      once || log "FAILED: the backup did not complete" >&2
    done
    ;;
  *)
    echo "usage: $0 once|loop" >&2
    exit 2
    ;;
esac
