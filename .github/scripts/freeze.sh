#!/usr/bin/env bash
# Tag the code on main and publish it as a release. Releases here are immutable, so the tag cannot be
# moved afterwards. Does nothing if the tag exists.
#
# Usage: .github/scripts/freeze.sh TAG    (needs the GitHub CLI with permission to write to the repository)
set -euo pipefail
tag=$1

if gh release view "$tag" > /dev/null 2>&1; then
  echo "$tag already exists and cannot be changed."
  exit 0
fi

title="$tag: rehearsal"
notes="The code at the start of the rehearsals."
if [ "$tag" = v1.0 ]; then
  title="v1.0: frozen for the live run"
  notes="This code makes every official forecast, starting with the one for 11 January 2027."
fi
gh release create "$tag" --target "$(git rev-parse HEAD)" --title "$title" \
  --notes "$notes Each forecast file carries its fingerprint: $(git rev-parse HEAD:src/peakcast)"
