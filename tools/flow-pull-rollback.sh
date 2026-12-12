#!/bin/bash
# Undo a flow-pull.sh deploy: put back the files it replaced, remove the ones it added, restart.
# The database is left as it is (migrations only add tables/columns); a copy from before the deploy
# is in <backup dir>/flow-before.sqlite3 if it is ever needed.
# usage: flow-pull-rollback.sh <backup dir printed by flow-pull.sh>
# The 内测版: FLOW_SERVICE=flow-beta FLOW_URL=http://127.0.0.1:8092 (flow-pull.sh passes them on).
set -euo pipefail
BK=$1; SVC=${FLOW_SERVICE:-flow}; U=${FLOW_URL:-http://127.0.0.1:8090}
[ -d "$BK/files" ] && [ -f "$BK/new-files.txt" ] || { echo "not a flow-pull backup: $BK"; exit 1; }
if [ -f "$BK/service" ]; then
  [ "$(cat "$BK/service")" = "$SVC" ] || { echo "rollback service mismatch"; exit 1; }
  [ -f "$BK/deployed-commit.before" ] || [ -f "$BK/deployed-commit.absent" ] ||
    { echo "missing rollback commit metadata"; exit 1; }
fi
# Do not restart a mixed tree. Try every restore and removal even when a previous operation failed.
restore_files() {
  local f dest failed=0
  while IFS= read -r -d '' f; do
    dest=/${f#./}
    if ! cp -p "$BK/files/$f" "$dest" || ! cmp -s "$BK/files/$f" "$dest"; then
      echo "rollback restore failed: $dest" >&2
      failed=1
    fi
  done
  return "$failed"
}
failed=0
(cd "$BK/files" && find . -type f -print0) | restore_files || failed=1
while IFS= read -r n || [ -n "$n" ]; do
  if [ -n "$n" ] && ! rm -f -- "$n"; then
    echo "rollback removal failed: $n" >&2
    failed=1
  fi
done < "$BK/new-files.txt" || failed=1
[ "$failed" = 0 ] || { echo "rollback incomplete: file restoration failed" >&2; exit 1; }
if [ -f "$BK/reload-units" ]; then systemctl daemon-reload; fi
systemctl restart "$SVC"
sleep 5
systemctl is-active --quiet "$SVC"
health=$(curl -s -m 15 -o /dev/null -w '%{http_code}' "$U/api/health")
[ "$health" = 200 ] || { echo "rollback health=$health"; exit 1; }
# Only a verified rollback can advertise the previous commit. Legacy backups have no marker metadata.
marker=$(dirname "$BK")/$SVC-deployed-commit
if [ -f "$BK/deployed-commit.before" ]; then
  tmp=$(mktemp "$marker.rollback.XXXXXX")
  trap 'rm -f -- "$tmp"' EXIT
  cp -p "$BK/deployed-commit.before" "$tmp"
  cmp -s "$BK/deployed-commit.before" "$tmp"
  mv -f "$tmp" "$marker"
  trap - EXIT
elif [ -f "$BK/deployed-commit.absent" ]; then
  rm -f -- "$marker"
else
  echo "legacy backup: previous commit unknown, marker unchanged" >&2
fi
echo "rolled back: active health=$health"
