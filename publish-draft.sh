#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
day=${1:?usage: ./publish-draft.sh 2026-12-22}
new=$(mktemp -d)
trap 'rm -rf "$new"' EXIT
uv run rw --date "$day" export "$new/site"
test -s "$new/site/index.html"
tree=$(GIT_INDEX_FILE="$new/index" git --work-tree="$new/site" add -A . && GIT_INDEX_FILE="$new/index" git write-tree)
git fetch -q origin site 2>/dev/null && parent=(-p FETCH_HEAD) || parent=()
commit=$(git commit-tree "$tree" "${parent[@]}" -m "Draft site for $day")
git push -q origin "$commit:refs/heads/site"
echo "Uploaded. Vercel updates the draft in about a minute."
