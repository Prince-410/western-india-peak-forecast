#!/usr/bin/env bash
# Runs at the end of every evening run: makes sure a run for tomorrow evening is already in line.
# GitHub holds it for 23 hours (the wait timer of the "overnight" environment), without using a
# machine and without relying on the timer that starts scheduled runs.
set -euo pipefail

waiting=$(gh run list --workflow evening.yml --limit 50 --json databaseId,status,displayTitle --jq "
  [.[] | select(.status != \"completed\" and .databaseId != $GITHUB_RUN_ID and .displayTitle == \"held overnight\")] | length")
if [ "$waiting" -gt 0 ]; then
  echo "A run for tomorrow evening is already in line."
else
  gh workflow run evening.yml -f dry_run=false -f overnight=true
  echo "Put a run in line for tomorrow evening."
fi
