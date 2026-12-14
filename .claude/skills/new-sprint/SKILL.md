---
name: new-sprint
description: Start a sprint or module on the board (Project #111) - add Sprint iterations without losing existing assignments, move carry-over issues, and turn the plan's weeks into issues. Use when asked to set up the next sprint(s), add iterations, or plan a new module on the board.
---

# New sprint

Board: Project #111, node `PVT_kwDOCx6Z1M4Bm4OL`, Sprint field `PVTIF_lADOCx6Z1M4Bm4OLzhlfY7M` (iteration field). Sprints start on a Monday and are usually 2 weeks (Sprint 5 is 7 days, Sprint 9 is 12). Module 2: Sprint 5–9, 2026-12-14 → 2027-02-26, Christmas break 2026-12-21 → 2027-01-03 (Sprint 6 starts 2027-01-04). Carnival break 2027-02-08 → 2027-02-12 falls inside Sprint 8 (no gap in the field; plan less work). Plan: `docs/01 Plan/Study Plan v3.md`.

## 1. Snapshot every item first

`updateProjectV2Field` replaces the whole iteration list. An old iteration you do not pass back (with its `id`) is deleted, and every item in it loses its Sprint value. Save a snapshot, archived items included:

```bash
snap() { cursor=""; while :; do  # prints one JSON line per item
  args=(-f query='query($c:String){node(id:"PVT_kwDOCx6Z1M4Bm4OL"){... on ProjectV2{items(first:100,after:$c,archivedStates:[ARCHIVED,NOT_ARCHIVED]){pageInfo{hasNextPage endCursor} nodes{id content{... on Issue{number} ... on PullRequest{number}} fieldValueByName(name:"Sprint"){... on ProjectV2ItemFieldIterationValue{iterationId title}}}}}}}')
  [ -n "$cursor" ] && args+=(-f c="$cursor")
  r=$(gh api graphql "${args[@]}") || { echo "snap: query failed, snapshot incomplete" >&2; return 1; }
  echo "$r" | jq -c '.data.node.items.nodes[] | {id, n:.content.number, t:.fieldValueByName.title}'
  [ "$(echo "$r" | jq -r .data.node.items.pageInfo.hasNextPage)" = true ] || break
  cursor=$(echo "$r" | jq -r .data.node.items.pageInfo.endCursor); done; }
# exit ends the shell on purpose: step 2 must never run on a partial snapshot
snap > before.jsonl || { echo 'STOP: snapshot incomplete, rerun snap before changing the Sprint field' >&2; exit 1; }
```

## 2. Add the iterations

Read the current list (`iterations` and `completedIterations`), then send all of them back with their `id`, `title`, `startDate`, `duration`, plus the new ones (no `id`):

```bash
gh api graphql -f query='{node(id:"PVTIF_lADOCx6Z1M4Bm4OLzhlfY7M"){...on ProjectV2IterationField{configuration{iterations{id title startDate duration} completedIterations{id title startDate duration}}}}}'
# mutation{updateProjectV2Field(input:{fieldId:"PVTIF_...",iterationConfiguration:{startDate:"<first>",duration:14,iterations:[{id:"...",title:"Sprint 4",startDate:"2026-11-30",duration:14}, ..., {title:"Sprint 10",startDate:"...",duration:14}]}}){projectV2Field{...on ProjectV2IterationField{id}}}}
```

A gap between iterations (a break) is fine: give each iteration its own `startDate`.

## 3. Verify

```bash
snap > after.jsonl || { echo 'STOP: verify snapshot incomplete, rerun snap; do not restore anything yet' >&2; exit 1; }
diff <(jq -r '"\(.id) \(.t)"' before.jsonl | sort) <(jq -r '"\(.id) \(.t)"' after.jsonl | sort)
```

No line may change. If one did, put the old values back (`updateProjectV2ItemFieldValue`) and tell the user.

## 4. Carry-over and new issues

- Open issues of the last sprint whose Planning block does not say otherwise: set Sprint to the new sprint on the board and update the `- Sprint:` line in the body. Issues waiting on something (Planning says `none`, e.g. cage flights) stay without a Sprint. Never change closed items.
- Turn the plan's weeks for the new sprint into issues with the `new-issue` skill.
- Update the Board line in `CLAUDE.md` (sprint dates) if the module changed.
