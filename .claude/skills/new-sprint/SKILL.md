---
name: new-sprint
description: Start a sprint or module on the board (Project #111) - add Sprint iterations without losing existing assignments, move carry-over issues, and turn the plan's weeks into issues. Use when asked to set up the next sprint(s), add iterations, or plan a new module on the board.
---

# New sprint

Board: Project #111, node `PVT_kwDOCx6Z1M4Bm4OL`, Sprint field `PVTIF_lADOCx6Z1M4Bm4OLzhlfY7M` (iteration field). Sprints start on a Monday and are usually 2 weeks (Sprint 5 is 7 days, Sprint 9 is 12). Module 2: Sprint 5–9, 2026-12-14 → 2027-02-26, Christmas break 2026-12-21 → 2027-01-03 (Sprint 6 starts 2027-01-04). Carnival break 2027-02-08 → 2027-02-12 falls inside Sprint 8 (no gap in the field; plan less work). Plan: `docs/01 Plan/Study Plan v3.md`.

## 1. Snapshot every item first

`updateProjectV2Field` replaces the whole iteration list. An old iteration you do not pass back (with its `id`) is deleted, and every item in it loses its Sprint value. Save a snapshot, archived items included:

Run from the repo root. The snapshots go to `/tmp/sprint-snapshot/`, outside the repo, so they are never committed:

```bash
rm -rf /tmp/sprint-snapshot && mkdir -p /tmp/sprint-snapshot && .claude/skills/new-sprint/board_snapshot.sh > /tmp/sprint-snapshot/before.jsonl || echo 'STOP: snapshot incomplete'
```

If it prints STOP, do not go on to step 2: run it again, and tell the user if it keeps failing. The script prints nothing and exits 1 when any page fails, an answer is empty, has errors, has no items list or no page information, or the board returns no items.

## 2. Add the iterations

Read the current list (`iterations` and `completedIterations`), then send all of them back with their `id`, `title`, `startDate`, `duration`, plus the new ones (no `id`):

```bash
gh api graphql -f query='{node(id:"PVTIF_lADOCx6Z1M4Bm4OLzhlfY7M"){...on ProjectV2IterationField{configuration{iterations{id title startDate duration} completedIterations{id title startDate duration}}}}}'
# mutation{updateProjectV2Field(input:{fieldId:"PVTIF_...",iterationConfiguration:{startDate:"<first>",duration:14,iterations:[{id:"...",title:"Sprint 4",startDate:"2026-11-30",duration:14}, ..., {title:"Sprint 10",startDate:"...",duration:14}]}}){projectV2Field{...on ProjectV2IterationField{id}}}}
```

A gap between iterations (a break) is fine: give each iteration its own `startDate`.

## 3. Verify

```bash
S=/tmp/sprint-snapshot
# the diff only runs on two full snapshots: a failed or old one would show changes that are not real
if [ ! -s "$S/before.jsonl" ]; then
  echo 'STOP: no snapshot from step 1, nothing to compare'
elif .claude/skills/new-sprint/board_snapshot.sh > "$S/after.jsonl"; then
  diff <(jq -r '"\(.id) \(.t)"' "$S/before.jsonl" | sort) <(jq -r '"\(.id) \(.t)"' "$S/after.jsonl" | sort) && echo 'No Sprint value changed'
else
  echo 'STOP: snapshot incomplete'
fi
```

If it printed STOP, run it again and do not restore anything from this diff. Otherwise no line may change. If one did, put the old values back (`updateProjectV2ItemFieldValue`) and tell the user.

## 4. Carry-over and new issues

- Open issues of the last sprint whose Planning block does not say otherwise: set Sprint to the new sprint on the board and update the `- Sprint:` line in the body. Issues waiting on something (Planning says `none`, e.g. cage flights) stay without a Sprint. Never change closed items.
- Turn the plan's weeks for the new sprint into issues with the `new-issue` skill.
- Update the Board line in `CLAUDE.md` (sprint dates) if the module changed.
