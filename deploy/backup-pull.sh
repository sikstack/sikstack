#!/usr/bin/env bash
# Take the box's nightly backups off the box: run on the operator's Mac by a LaunchAgent
# (com.sikstack.backup-pull.plist), over the ssh login the operator already uses for the box.
#
#   SIKSTACK_BOX=<ssh host> deploy/backup-pull.sh    pull now
#
# Settings (environment; all but the first are optional):
#   SIKSTACK_BOX          the ssh host of the box           (required)
#   SIKSTACK_BOX_BACKUPS  the backups folder on the box     (default: /opt/knowledge-backups)
#   SIKSTACK_BACKUP_HOME  where the copies go on this Mac   (default: ~/Backups/sikstack)
#   SIKSTACK_BACKUP_KEEP  how many of each file to keep here (default: 30)
#
# It copies every finished backup (never a `.partial`) the Mac does not have yet, keeps
# the newest SIKSTACK_BACKUP_KEEP of each kind, and fails loudly (exit 1 and a macOS
# notification) when the pull fails or the newest backup is more than two days old, which
# is how a stopped backup service on the box gets noticed.
set -euo pipefail

REMOTE="${SIKSTACK_BOX_BACKUPS:-/opt/knowledge-backups}"
HOME_DIR="${SIKSTACK_BACKUP_HOME:-$HOME/Backups/sikstack}"
KEEP="${SIKSTACK_BACKUP_KEEP:-30}"
MAX_AGE_S=$((2 * 24 * 3600))

say() { printf '[backup-pull] %s %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$*"; }
fail() {
  say "FAILED: $*" >&2
  if command -v osascript >/dev/null 2>&1; then
    osascript -e "display notification \"$*\" with title \"sikstack backup pull failed\"" >/dev/null 2>&1 || true
  fi
  exit 1
}

BOX="${SIKSTACK_BOX:-}"
[ -n "$BOX" ] || fail "SIKSTACK_BOX is not set: the ssh host to pull the backups from"

mkdir -p "$HOME_DIR"
if ! rsync -a --ignore-existing --include='sikstack-*.dump' --include='sikstack-*.tar.gz' --exclude='*' \
  -e "ssh -o BatchMode=yes -o ConnectTimeout=20" "$BOX:$REMOTE/" "$HOME_DIR/"; then
  fail "rsync from $BOX:$REMOTE did not complete"
fi

for suffix in dump tar.gz; do
  files=()
  while IFS= read -r f; do files+=("$f"); done < <(find "$HOME_DIR" -maxdepth 1 -name "sikstack-*.$suffix" | sort)
  n=${#files[@]}
  if (( n > KEEP )); then
    for f in "${files[@]:0:n-KEEP}"; do rm -f -- "$f"; say "pruned $(basename "$f")"; done
  fi
done

newest="$(find "$HOME_DIR" -maxdepth 1 -name 'sikstack-*.dump' | sort | tail -1)"
[ -n "$newest" ] || fail "no backup in $HOME_DIR after the pull"
age=$(( $(date +%s) - $(stat -f %m "$newest" 2>/dev/null || stat -c %Y "$newest") ))
if (( age > MAX_AGE_S )); then
  fail "the newest backup, $(basename "$newest"), is $((age / 3600)) hours old: is the box's backup service running?"
fi
say "ok: newest $(basename "$newest"), $(find "$HOME_DIR" -maxdepth 1 -name 'sikstack-*.dump' | wc -l | tr -d ' ') dumps in $HOME_DIR"
