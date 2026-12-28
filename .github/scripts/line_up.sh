#!/usr/bin/env bash
# Runs at the end of every evening run: makes sure tomorrow's midday and evening runs are in line.
# GitHub holds them for 18 and 23 hours (the wait timers of the environments "until-midday" and
# "overnight"), without using a machine and without relying on the timer for scheduled runs.
set -euo pipefail

put_in_line() { # workflow [inputs]
  waiting=$(gh run list --workflow "$1" --limit 50 --json databaseId,status,displayTitle --jq "
    [.[] | select(.status != \"completed\" and .databaseId != $GITHUB_RUN_ID and .displayTitle == \"held overnight\")] | length")
  if [ "$waiting" -gt 0 ]; then
    echo "$1 is already in line for tomorrow."
  else
    gh workflow run "$@" -f overnight=true
    echo "$1 is now in line for tomorrow."
  fi
}

put_in_line midday.yml
put_in_line evening.yml -f dry_run=false
