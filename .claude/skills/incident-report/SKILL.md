---
name: incident-report
description: File a crash, incident, hardware fault or bench/test session as a GitHub issue (Safety Rules #12). Use when the user reports a crash, damage, a fault, something unsafe, or the results of a bench or flight test session.
---

# Incident or test session report

Safety Rules (`docs/PraticalPlan/05 Hardware/Safety Rules.md`) #12: every crash, incident or fault goes in GitHub Issues with cause and fix. Spares are limited, so file it even when nothing broke.

## Incident / crash / fault

Form `.github/ISSUE_TEMPLATE/3-incident.yml`; labels `type: incident`, `safety-critical`, `P0 🔴` plus one `track:`. Body headings, in order:

- `### Date and time` (absolute, `2026-12-14 15:30`)
- `### Context` (what was being done, firmware/Betaflight version, mode, props on/off)
- `### Drone unit and people present` (who was the safety pilot)
- `### What happened` (facts in order; logs, blackbox, video links)
- `### Damage and parts affected`
- `### Cause` (write "unknown" until found; do not guess)
- `### Fix and prevention`
- `### Safety follow-up` with the three checkboxes: battery disconnected and inspected; failsafe re-tested before the next flight; Safety Rules updated if a rule was missing

Ask the user for facts you do not have; never invent them. If a rule was missing, propose the Safety Rules change (dated, with the issue number) and, if it changes a decision, use the `new-adr` skill.

## Test session (bench, HIL, cage flight)

Form `.github/ISSUE_TEMPLATE/4-test-session.yml`, label `type: test` (+ `props-off` or `in-cage-flight`). Headings: Test plan reference (e.g. `ESP-S1-xx` in `docs/PraticalPlan/05 Hardware/ESP Bench Test Plan.md`), Test level, Objective and pass criteria, Safety checklist (the form's checkboxes), Configuration, Results. Results that change a doc go in that note with the issue number.

Then finish with the `new-issue` skill steps (dependencies, Planning block, board fields). Any hardware step follows the Safety Rules: props off on the bench, the radio and the safety pilot win over code, no LiPo on the HIL bench.
