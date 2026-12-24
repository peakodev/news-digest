#!/usr/bin/env bash
# Commit the new log files and issues straight to main.
#   scripts/push_log.sh MESSAGE
set -euo pipefail

git add -- data digests
if git diff --cached --quiet; then
  echo "nothing new in the log"
  exit 0
fi
if changed=$(git diff --cached --no-renames --name-status -- data | grep -v '^A'); then
  printf 'The log is append-only, refusing to commit:\n%s\n' "$changed" >&2
  exit 1
fi
git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
  commit --quiet -m "$1"
for _ in 1 2 3; do
  if git push --quiet origin HEAD:main; then exit 0; fi
  git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
    pull --quiet --rebase origin main
done
exit 1
