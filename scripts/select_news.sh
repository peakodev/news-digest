#!/usr/bin/env bash
# Let Claude choose the news: run/candidates.json -> run/selection.json.
# Claude can read this repository and the web. It has no shell and cannot write files.
# Needs the claude CLI and CLAUDE_CODE_OAUTH_TOKEN. DIGEST_MODEL picks another model.
set -euo pipefail
cd "$(dirname "$0")/.."

tools="Read,Grep,Glob,WebFetch,WebSearch"
# An issue is a long answer, and the candidates are a long file.
export CLAUDE_CODE_MAX_OUTPUT_TOKENS=64000
export CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS=100000

claude -p "$(cat config/editor.md)" \
  --model "${DIGEST_MODEL:-claude-sonnet-5-6}" \
  --restricted --strict-mcp-config --tools "$tools" --allowedTools "$tools" --permission-prompts none \
  --no-session-persistence --output-format json --json-schema "$(cat config/selection.schema.json)" \
  < /dev/null > run/claude.json || true

if ! jq -e '.structured_output' run/claude.json > /dev/null; then
  echo "Claude returned no selection:" >&2
  jq -r '.result // .subtype // "no answer"' run/claude.json >&2
  exit 1
fi
jq --slurpfile c run/candidates.json '{run_id: $c[0].run_id} + .structured_output' run/claude.json > run/selection.json
jq -r '"\(.num_turns) turns, \(.duration_ms / 60000 * 10 | round / 10) min, API price $\(.total_cost_usd * 100 | round / 100)"' run/claude.json
jq -r '"\(.items | length) items, \([.items[] | select(.include_in_digest)] | length) in the issue, \(.skipped | length) skipped"' run/selection.json
