#!/usr/bin/env bash
# Bring an issue that a digest run pushed to its own branch into main.
#   scripts/merge_issue.sh COMMIT      run it on a checkout of main with full history
# The log is append-only, so the branch may only add files under data/. Anything outside data/ and digests/ is refused.
set -euo pipefail

commit=$1

for attempt in 1 2 3; do
  git fetch --quiet origin main
  git checkout --quiet -B main FETCH_HEAD

  changes=$(git diff --no-renames --name-status "main...$commit")
  if ! grep -qP '\tdata/' <<<"$changes"; then
    echo "$commit adds nothing to the log"
    exit 0
  fi
  if refused=$(grep -vP '^(A\tdata/|[AM]\tdigests/)' <<<"$changes"); then
    printf 'Not merged, because these changes are more than a new issue:\n%s\n' "$refused" >&2
    exit 1
  fi

  git merge --quiet --no-edit "$commit"
  if git push --quiet origin main; then
    echo "main is now at $(git rev-parse --short main)"
    exit 0
  fi
  echo "main moved while merging, attempt $attempt" >&2
done
exit 1
