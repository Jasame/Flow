#!/bin/bash
# Undo a flow-pull.sh deploy: put back the files it replaced, remove the ones it added, restart.
# The database is left as it is (migrations only add tables/columns); a copy from before the deploy
# is in <backup dir>/flow-before.sqlite3 if it is ever needed.
# usage: flow-pull-rollback.sh <backup dir printed by flow-pull.sh>
# The 内测版: FLOW_SERVICE=flow-beta FLOW_URL=http://127.0.0.1:8092 (flow-pull.sh passes them on).
set -euo pipefail
BK=$1; SVC=${FLOW_SERVICE:-flow}; U=${FLOW_URL:-http://127.0.0.1:8090}
[ -d "$BK/files" ] && [ -f "$BK/new-files.txt" ] || { echo "not a flow-pull backup: $BK"; exit 1; }
# A failed restore must never be reported to the caller as a healthy rollback.
(cd "$BK/files" && find . -type f -print0) |
  while IFS= read -r -d '' f; do
    dest=/${f#./}
    cp -p "$BK/files/$f" "$dest"
    cmp -s "$BK/files/$f" "$dest"
  done
while IFS= read -r n; do
  if [ -n "$n" ]; then rm -f -- "$n"; fi
done < "$BK/new-files.txt"
if [ -f "$BK/reload-units" ]; then systemctl daemon-reload; fi
systemctl restart "$SVC"
sleep 5
systemctl is-active --quiet "$SVC"
health=$(curl -s -m 15 -o /dev/null -w '%{http_code}' "$U/api/health")
[ "$health" = 200 ] || { echo "rollback health=$health"; exit 1; }
echo "rolled back: active health=$health"
