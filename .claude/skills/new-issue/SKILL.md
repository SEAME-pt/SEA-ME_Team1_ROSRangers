---
name: new-issue
description: Create a GitHub issue for this repo the team's way (issue form, labels, blocked-by relations, Planning block, board fields). Use whenever you are about to run `gh issue create`, turn a plan week into issues, or split work into a new issue.
---

# New issue

Repo `SEAME-pt/SEA-ME_Team1_ROSRangers`, board Project #111 (node `PVT_kwDOCx6Z1M4Bm4OL`).

## 0. Reuse first

`gh issue list`, `gh pr list`, `git branch -r`. If an open issue or PR covers the topic, add to it instead of creating a new one.

## 1. Form and labels

- Body follows the matching form in `.github/ISSUE_TEMPLATE/`: `1-task.yml`, `2-bug.yml`, `3-incident.yml` (use the `incident-report` skill), `4-test-session.yml`, `5-spike.yml`. Use its headings (`### Goal`, `### Acceptance criteria` …) in a body file and pass `--body-file`.
- Labels (names in `.github/labels.yml`): exactly one `type:` (task/bug/incident/test/spike/docs/chore), one `track:` (`A flight-safety`, `B embedded-link`, `C ground-ros2`, `D ci-test`, `E sim-gestures`, `shared`; a second track for cross-track tasks is an open decision, `docs/07 Reference/Open Questions.md` §2 Process), one priority (`P0 🔴`/`P1 🟠`/`P2 🟡`). Flags as needed: `safety-critical`, `deliverable`, `stretch`, `blocked`, `needs-instructor`, `props-off`, `in-cage-flight`.
- Requirement IDs: `REQ-<SYS|NAV|SEN|COM|CTL|SAF|PWR|SW|HW>-NNN` (`docs/01 Plan/Requirements.md`).
- Self-assign; no reviewer or rotation planning in the issue.

## 2. Dependencies

Find what it depends on and what depends on it (`gh issue list`, the plan week in `docs/01 Plan/Study Plan v3.md`). For each pair:

```bash
BLOCKED=$(gh issue view <blocked-issue> --json id -q .id)   # the issue that waits
BLOCKER=$(gh issue view <blocker-issue> --json id -q .id)   # the issue it waits for
gh api graphql -f query="mutation{addBlockedBy(input:{issueId:\"$BLOCKED\",blockingIssueId:\"$BLOCKER\"}){issue{number}}}"
```

- Add the `blocked` label while any blocker is open, also on an existing issue the new one blocks.
- A partial dependency (work can start) is not a blocker: say it in Notes, no relation, no label.
- Add the matching `Blocked by #new` / `Blocks #new` line to each linked issue's Planning block (`gh issue view N --json body -q .body > b.md`, edit, `gh issue edit N --body-file b.md`).

## 3. Planning block

End the description with (write `none` for an empty line):

```
### Planning

- Sprint: Sprint 6 (11–22 Jan 2027)
- Phase: 2
- Requirement: REQ-COM-001
- Blocked by: #102, #104
- Blocks: #109
```

## 4. Board fields

The item is auto-added (Status Backlog). Set the same Sprint, Phase and Requirement on it:

```bash
P=PVT_kwDOCx6Z1M4Bm4OL
ISSUE=$(gh issue view <new-issue> --json id -q .id)   # the new issue
ITEM=$(gh api graphql -f query="mutation{addProjectV2ItemById(input:{projectId:\"$P\",contentId:\"$ISSUE\"}){item{id}}}" -q .data.addProjectV2ItemById.item.id)
# field ids, iteration ids and Phase option ids:
gh api graphql -f query="{node(id:\"$P\"){...on ProjectV2{fields(first:30){nodes{...on ProjectV2FieldCommon{id name} ...on ProjectV2IterationField{configuration{iterations{id title startDate}}} ...on ProjectV2SingleSelectField{options{id name}}}}}}}"
# Sprint: value:{iterationId:"..."}  Phase: value:{singleSelectOptionId:"..."}  Requirement: value:{text:"REQ-..."}
gh api graphql -f query="mutation{updateProjectV2ItemFieldValue(input:{projectId:\"$P\",itemId:\"$ITEM\",fieldId:\"FIELD\",value:{iterationId:\"ITER\"}}){projectV2Item{id}}}"
```

Sprint field id: `PVTIF_lADOCx6Z1M4Bm4OLzhlfY7M`. Phase `none` = leave the field empty; Requirement `none` = text `none`.

Use `gh` from cli.github.com (the apt 2.4 build lacks project commands).
