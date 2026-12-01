#!/bin/sh
# Flow MSI runners: ACTIONS_RUNNER_HOOK_JOB_STARTED. Refuses, before any step runs, a job that must not run on the
# owner's PC: a pull request whose code comes from another repository (a fork), and the events that run with a fork's
# code or a stronger token (pull_request_target, workflow_run). Kept outside the runner folders, owned by root.
OWN=Jasame/Flow
refuse() { echo "::error::refused on the MSI: $1"; exit 1; }
case "${GITHUB_EVENT_NAME:-}" in
  pull_request_target|workflow_run) refuse "$GITHUB_EVENT_NAME runs are never taken here" ;;
  pull_request|pull_request_review|pull_request_review_comment)
    head=$(python3 -c 'import json, os
e = json.load(open(os.environ["GITHUB_EVENT_PATH"]))
print(((e.get("pull_request") or {}).get("head") or {}).get("repo", {}).get("full_name") or "")' 2>/dev/null)
    [ "$head" = "$OWN" ] || refuse "pull request from ${head:-an unknown repository}" ;;
esac
[ "${GITHUB_REPOSITORY:-}" = "$OWN" ] || refuse "repository ${GITHUB_REPOSITORY:-not set}"
exit 0
