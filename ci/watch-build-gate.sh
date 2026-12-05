#!/usr/bin/env bash
# Run history is durable state and only needs actions:read, unlike variables.
set -euo pipefail
pause() {
  echo 'paused=true' >> "$GITHUB_OUTPUT"
  echo "$*" >> "$GITHUB_STEP_SUMMARY"
}
# A paused watcher must not lie, and it must not become a 12-hourly red X
# either. The failed BUILD is already red on its own run, so this run staying
# green hides nothing — and a scheduled job that fails forever is a job
# nobody reads. So pause (no re-dispatch) and leave a warning annotation and
# a step summary, both of which point at the build to fix.
pause_after_failure() {
  pause "$*"
  echo "::warning title=Watcher paused after a failed build::$*"
}
if ! runs="$(gh run list --repo "$OURS" --workflow build.yml --branch main \
    --limit 1 --json status,conclusion,url)"; then
  pause 'Cannot check build history; no automatic build will be dispatched.'
  echo "::warning::Cannot check build history; no automatic build will be dispatched."
  exit 0
fi
status="$(jq -r '.[0].status // empty' <<< "$runs")"
conclusion="$(jq -r '.[0].conclusion // empty' <<< "$runs")"
url="$(jq -r '.[0].url // empty' <<< "$runs")"
if [ -n "$status" ] && [ "$status" != completed ]; then
  pause "Build still running: $url. Waiting before dispatching another."
elif [ -n "$status" ] && [ "$conclusion" != success ] && [ "${FORCE:-false}" != true ]; then
  pause_after_failure "Automatic builds paused after $conclusion: $url. Run build manually after fixing it, or run this watcher with force=true."
elif [ -n "$status" ] && [ "$conclusion" != success ]; then
  # force=true: deliberately leave paused unset so the dispatch steps run.
  echo "::warning::Last build was $conclusion ($url); dispatching anyway because force=true."
fi
