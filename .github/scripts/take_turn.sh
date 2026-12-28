#!/usr/bin/env bash
# Runs at the start of every evening run. Decides whether this run should make tonight's forecast,
# and if it is early, waits for the 19:30 cut-off. The answer goes to GITHUB_OUTPUT as go=true/false.
#
# Several things start evening runs, so that a late or skipped timer cannot cost a day:
#   - the run of the evening before (its successor is held for 23 hours, see next_evening.sh)
#   - GitHub's timer, every hour
#   - a laptop, if nothing else has (see scripts/laptop-backup.ps1)
set -euo pipefail
export TZ=Asia/Kolkata

answer() {
  echo "$2"
  echo "go=$1" >> "$GITHUB_OUTPUT"
  exit 0
}

if [ "${DRY_RUN:-false}" = true ]; then answer true "Dry run: no waiting."; fi

now=$(date +%H%M)
if [ "$now" -lt 1400 ]; then answer false "It is $(date +%H:%M) in India, too early to wait for tonight."; fi
if [ "$now" -ge 1930 ]; then answer true "It is $(date +%H:%M) in India, past the cut-off."; fi

# Early. One run is enough to wait, so leave it to an older one if there is one.
older=$(gh run list --workflow evening.yml --limit 50 --json databaseId,status,displayTitle --jq "
  [.[] | select(.status != \"completed\" and .databaseId < $GITHUB_RUN_ID and .displayTitle != \"dry run\")][0].databaseId // \"\"" || true)
if [ -n "$older" ]; then answer false "Run $older is already waiting for tonight."; fi

seconds=$(($(date -d "19:31" +%s) - $(date +%s)))
echo "Waiting $((seconds / 60)) minutes for the cut-off at 19:30."
sleep "$seconds"
answer true "It is $(date +%H:%M) in India."
