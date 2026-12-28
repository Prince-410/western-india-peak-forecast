#!/usr/bin/env bash
# Is there work for the midday job? Only while yesterday's official report or today's weather run is
# missing. The answer goes to GITHUB_OUTPUT as due=true/false.
set -euo pipefail
export TZ=Asia/Kolkata
yesterday=$(date -d yesterday +%F)
today=$(date +%F)
now=$(date +%H%M)

if [ "$GITHUB_EVENT_NAME" = workflow_dispatch ] && [ "${HELD:-false}" != true ]; then
  due=true why="Started by hand."
elif [ "$now" -lt 0900 ]; then
  due=false why="Too early for the report on $yesterday."
elif [ "$now" -ge 1920 ] && [ "$now" -lt 2000 ]; then
  due=false why="The evening run is doing the same work now."
elif grep -qs "^$yesterday,.*,grid-india$" "data/reports/${yesterday:0:7}.csv" &&
  grep -qs "^$today," "data/weather/${today:0:7}.csv"; then
  due=false why="The report for $yesterday and the weather run of $today are both here."
else
  due=true why="Something is missing."
fi
echo "$why"
echo "due=$due" >> "$GITHUB_OUTPUT"
