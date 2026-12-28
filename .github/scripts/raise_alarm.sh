#!/usr/bin/env bash
# Tell the owner that something needs a look: put the text in ALARM into an issue assigned to them,
# which GitHub emails. A failed run would not be enough, because GitHub sends no email about runs that
# were started by another run. There is one issue a day, and nothing is reported twice.
set -euo pipefail
title="Needs a look: $(TZ=Asia/Kolkata date '+%-d %B %Y')"
number=$(gh issue list --state all --limit 100 --json number,title \
  --jq "map(select(.title == \"$title\"))[0].number // \"\"")

reported=""
if [ -n "$number" ]; then
  reported=$(gh issue view "$number" --json body,comments --jq '.body, .comments[].body')
fi
new=$(while IFS= read -r line; do
  grep -qF -- "$line" <<< "$reported" || echo "    $line" # indented, so that it is shown as it is
done <<< "$ALARM")
if [ -z "$new" ]; then
  echo "Already reported in issue $number."
  exit 0
fi

text="The $GITHUB_WORKFLOW job says:

$new

[What the run did]($GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID)"
if [ -n "$number" ]; then
  gh issue comment "$number" --body "$text"
else
  gh issue create --title "$title" --body "$text" --assignee "$GITHUB_REPOSITORY_OWNER"
fi
