#!/usr/bin/env bash
# Same page as `servan status`, for machines where servan is not installed.
set -euo pipefail

section() {
  printf '\n## %s\n\n```\n' "$1"
  shift
  bd "$@" --limit 20
  printf '```\n'
}

page=$(
  printf -- '---\ntype: status\ntitle: Status\ntimestamp: %s\nstatus: current\n---\n\n' "$(date -u '+%Y-%m-%d')"
  printf '# Status\n\n_generated %s from `bd`, do not edit_\n' "$(date -u '+%Y-%m-%d %H:%M UTC')"
  section 'Backlog (p4)'    list --flat --priority 4
  section 'Ready'           ready
  section 'In flight'       list --flat --status in_progress
  section 'Recently closed' list --flat --status closed --sort closed
)
printf '%s\n' "$page" > wiki/status.md
