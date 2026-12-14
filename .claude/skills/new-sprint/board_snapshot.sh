#!/usr/bin/env bash
# Print the Sprint value of every item on board #111, archived items included:
# one JSON line per item, {"id":"PVTI_…","n":243,"t":"Sprint 5"}.
# Prints nothing and exits 1 if any page fails or the board returns no items,
# so a partial snapshot is never mistaken for a full one.
# Read-only (one GraphQL query per 100 items). Used by the new-sprint skill.
set -euo pipefail

QUERY='query($c:String){node(id:"PVT_kwDOCx6Z1M4Bm4OL"){... on ProjectV2{items(first:100,after:$c,archivedStates:[ARCHIVED,NOT_ARCHIVED]){pageInfo{hasNextPage endCursor} nodes{id content{... on Issue{number} ... on PullRequest{number}} fieldValueByName(name:"Sprint"){... on ProjectV2ItemFieldIterationValue{iterationId title}}}}}}}'

fail() {
  echo "board_snapshot: $*, snapshot incomplete" >&2
  exit 1
}

snapshot=""
cursor=""
while :; do
  args=(-f query="$QUERY")
  if [ -n "$cursor" ]; then
    args+=(-f c="$cursor")
  fi
  page=$(gh api graphql "${args[@]}") || fail "query failed"
  if [ -z "$page" ]; then
    fail "empty answer"
  fi
  # gh exits non-zero on GraphQL errors today; this also catches it if it ever does not
  if echo "$page" | jq -e 'has("errors")' >/dev/null 2>&1; then
    fail "answer has errors"
  fi
  # jq fails when the answer has no items list (wrong id, no access, error body)
  lines=$(echo "$page" | jq -c '.data.node.items.nodes[] | {id, n:.content.number, t:.fieldValueByName.title}') ||
    fail "unexpected answer"
  if [ -n "$lines" ]; then
    snapshot+="$lines"$'\n'
  fi
  has_next=$(echo "$page" | jq -r '.data.node.items.pageInfo.hasNextPage')
  # anything but true/false (blank page, missing pageInfo) is a broken answer, not the last page
  if [ "$has_next" = false ]; then
    break
  fi
  if [ "$has_next" != true ]; then
    fail "no page information"
  fi
  cursor=$(echo "$page" | jq -r '.data.node.items.pageInfo.endCursor')
done

if [ -z "$snapshot" ]; then
  fail "no items returned"
fi
printf '%s' "$snapshot"
