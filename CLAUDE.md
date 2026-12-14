# SEA-ME Team 1 (ROS Rangers): Code and docs repo

Software and documentation for the SEA:ME 2026/27 autonomous drone: ESP8266 firmware, C++ protocol library, ROS 2 ground nodes, simulation, CI and HIL tests, plus the plan, decisions (ADRs), architecture, hardware notes and team process.

The documentation is an Obsidian vault in `docs/`. It was written in the team's docs repo (`ptorrao-git/SeameDocumentation`, folder `vaultSeame/`) and is copied here under issue #36. Check the relevant ADR before changing a design decision.

## Layout

| Path | What |
|---|---|
| `docs/` | Documentation vault (see "Where to look in the docs") |
| `drone/firmware/esp8266/` | ESP firmware (PlatformIO, env `esp`, `esp_ota`) |
| `drone/lib/protocol/` | C++ protocol library (CMake + GoogleTest, shared with firmware) |
| `drone/ground/src/sd_protocol_py/` | Python implementation of the same protocol |
| `drone/ground/src/<component>/` | One folder per ground component: its ROS 2 package and its Dockerfile (`gesture/`, `intent/`, `mission/`, `controller/`, `flight_interface/`, `echo/`) |
| `drone/ground/src/controller/` | `controller_node`: velocity target + measured velocity → attitude setpoint (`/control/attitude_setpoint`) |
| `drone/ground/src/flight_interface/` | ROS 2 lifecycle node (ground ↔ drone); backends `loopback`, `esp`, `px4` (sim only, Dockerfile stage `sim`) |
| `drone/ground/src/gesture/` | Gesture recognition → flight interface |
| `drone/config/betaflight/` | Betaflight `diff all` / `status` baselines per version |
| `drone/ground/src/simulation/` | PX4 SITL / Gazebo image, `sim_start.sh`, `sim_smoke` (the scenarios and checks of `make sim-smoke`, `make sim-hold`, `make sim-sequence` and `make sim-record`; sim only) |
| `drone/ground/env.example/` | Templates of the per-mode env files (`demo`, `real`, `sim`: compose profile, parameter file, ROS domain, discovery range; ADR-025 E1.3), values empty. The filled-in `env/<mode>.env` and `.env` are git-ignored: the safety pilot gives the values. Never commit them or put the values in a template |
| `drone/ground/docker/base/` | The base image every ground image builds `FROM` (Jazzy, non-root user `ros` with the host's uid) |
| `drone/ground/tools/` | Host helpers: `run_tests.sh` (`make test`'s suites, one summary row each), `smoke_test.sh` (`make smoke`, CI `ground-docker`), `pkg_dirs.sh` (package folders for the Makefile and CI), `env_check.sh` / `real_check.sh` (checks before a mode starts) |
| `drone/ground/src/bringup/ground_bringup/` | The modes (demo, real, sim): launch files and parameter files (`config/<mode>.yaml`), no code. The containers read the same parameter files |
| `drone/tests/{sitl,hil,vectors,ros,tools}/` | SITL tests, HIL bench tests, golden test vectors shared by C++ and Python, ROS integration tests, bench tool unit tests |
| `drone/tools/bench/` | Bench tools (no ROS): `seame.py`, `esp_at.py`, `msp_check.py`, `fc_cli.py`, `ground_link.py` … (`README.md`, `COMMANDS.md`). Root `scripts/` keeps only repo tooling (`sync-labels.sh`) |
| `.claude/agents/` | Claude Code subagents (`docs-reviewer`: read-only docs review; `docs-code-snippets`: adds commit-pinned code excerpts to notes and checks them for drift) |

## Where to look in the docs

Paths are relative to `docs/`. Start at `PraticalPlan/00 Start/Home.md` (map of everything).

| Need | File |
|---|---|
| What we do this week / sprint | `PraticalPlan/01 Plan/Study Plan v3.md` (Module 2, by week and track) |
| Module 1 record (Sprint 0 + Module 1) | `PraticalPlan/01 Plan/Study Plan v2.md` |
| Long-term plan (Modules 2–3) | `PraticalPlan/01 Plan/Roadmap to April 2027.md` |
| Who owns what (tracks A–E) | `PraticalPlan/01 Plan/Team Tracks.md` |
| Rituals (stand-up, demos, weekly checklist) | `PraticalPlan/01 Plan/Weekly Rituals.md`, `Dailys.md` |
| Requirements (REQ IDs) | `PraticalPlan/01 Plan/Requirements.md` |
| Decisions | `PraticalPlan/02 Decisions/Decision Register.md`. `ADR-0NN *.md` are the accepted decisions (index below). |
| Architecture, protocol, wiring | `PraticalPlan/03 Architecture/` |
| Wire format, message fields | `PraticalPlan/03 Architecture/Protocol Spec v0.md`, `Protocol Library Messages.md` |
| CI/CD, repo layout, HIL | `PraticalPlan/04 CI-CD/` (`Testing Strategy.md`, `Repository Layout.md`) |
| Gesture → intent → mission → flight_interface | `PraticalPlan/06 Gestures/00 Gesture Pipeline.md`, then one note per node |
| Checked facts and their sources (hardware, Betaflight) | `PraticalPlan/07 Reference/Verified Facts and Sources.md` |
| Safety rules (read before any hardware task) | `PraticalPlan/05 Hardware/Safety Rules.md` |
| Bench tests (ESP-S1-xx, Stage 2) | `PraticalPlan/05 Hardware/ESP Bench Test Plan.md` |
| Open questions for instructors / physical checks | `PraticalPlan/07 Reference/Open Questions.md` |
| Dev process (Git, PRs, REQ IDs, issues) | `Dev_Strategy.md`, `Git Learning/` |
| Phases 1–6 | `Development_Plan.md` |
| Old material (don't use as a source) | `Outdated/` |

`To Do.md` is legacy. **Tasks live in GitHub Issues and the project board**, not in the docs.

### ADR index (which ADR governs what)

| Area | ADRs |
|---|---|
| Message format, integrity, sequence numbers | 001 categories, 002 truncated HMAC-SHA256, 003 32-bit seq + session ID, 007 portable C++ lib + Python twin |
| Link, session, failsafe | 004 250 ms ESP failsafe, 005 TCP session, 006 SoftAP / WPA2 / static IPs, 008 state over UDP, events over TCP |
| ESP ↔ FC | 009 UART + MSP allow-list, 010 MSP Override with staged masks, 011 ESP on FC UART4, 012 ESP UART0 pins, 013 wiring and power, 021 ESP soldered (no connector), 024 OTA rules |
| FC and radio | 014 Betaflight 2026.6.2, 023 ELRS 4.1.0 |
| Ground and sim | 015 webcam gestures, 016 flow sensor and height, 018 Ubuntu 24.04 + Jazzy, 019 PX4 + Betaflight SITL, 025 `flight_interface` safety rules, 026 Module 2 use case: highway inspection (road-anomaly detector), no gestures in Module 2 |
| Process and CI | 017 branching, 020 HIL runner on a Pi, 022 CI gates and lint rules |

## Build and test

The commands CI runs, from the repo root unless noted:

```bash
# C++ protocol library (CI gate: 80 % line coverage)
cmake -S drone/lib/protocol -B build -G Ninja -DCMAKE_BUILD_TYPE=Debug
cmake --build build && ctest --test-dir build --output-on-failure

pytest drone/ground/src/sd_protocol_py   # Python protocol twin (80 % gate)
pytest drone/tests/tools -q              # bench tool unit tests
python3 drone/tests/vectors/generate.py --check   # golden vectors up to date (pre-commit hook)

# Ground nodes: the Makefile is in drone/ground/, not the repo root
cd drone/ground
make unit       # suites that need no ROS
make test       # everything (venv + colcon workspace), one summary row per suite
make pkg-test   # colcon test only (no coverage gate; make test runs the 90 % gate)
make e2e-test   # drone/tests/ros
make smoke      # Docker smoke test (CI ground-docker)
make test-sitl  # Betaflight SITL; the first run clones and builds Betaflight
make / make down / make sim / make real-dry   # run a mode (needs env/<mode>.env)
```

Golden vectors: once committed, `drone/tests/vectors/*.json` are the source of truth for both the C++ and Python code. `generate.py` is written from the spec alone. Changing an existing vector changes the protocol (`vectors/README.md` §4); adding one is free.

## Docs conventions

- English only. Notes have YAML frontmatter (`title`, `type`, `status`, `date`, `tags`).
- Link with Obsidian wikilinks: `[[Note Name]]`, `[[ADR-011 FC UART Allocation|ADR-011]]`.
- Dates are absolute (`2026-10-14`), never "next week".
- Every page ends with a `Glossary` section.
- Don't commit `.obsidian/` workspace files.
- To change a decision, add a dated entry to its ADR or write a new ADR that supersedes it. Never edit silently.

## Git workflow

- `main` (stable) and `dev` (integration) are protected. Never push to them directly.
- **Reuse before creating.** Before opening a new issue, branch or PR, check what's already open (`gh pr list`, `gh issue list`, `git branch -r`). If an open PR or branch covers the same topic or the same files, push the change there, note it in the PR (description or a comment), and reference the existing issue. Create a new issue + branch + PR only when nothing related is open.
- Branch from `dev`: `feature/<issue>-<topic>` or `bugfix/<issue>-<topic>`. Every branch has an issue, and every feature goes through a PR into `dev`.
- PR into `dev` using `.github/pull_request_template.md`. Put `Closes #N` in the description, or `Refs #N` if the issue must stay open (for example a spike that still needs bench results).
- Feature → `dev`: squash merge. `dev` → `main`: merge commit + tag (`v0.1.0` at Module 1 end).
- Reviewers come from outside the author's track (`PraticalPlan/01 Plan/Team Tracks.md` §2): 1 approving review on PRs into `dev`, 2 on `dev` → `main` (ADR-017, 2026-10-20).
- Requirement IDs: `REQ-<SYS|NAV|SEN|COM|CTL|SAF|PWR|SW|HW>-NNN` (`Dev_Strategy.md` §15).
- Commit messages: short imperative subject (`Add issue templates and label set`).

## Issues and board

- Issue forms in `.github/ISSUE_TEMPLATE/`: Task, Bug, Incident/crash, Test session, Spike. Blank issues are disabled.
- Labels are defined in `.github/labels.yml`. Change them there, then run `scripts/sync-labels.sh` (needs `gh` + `yq` v4).
- Each issue gets one `type:` label (task/bug/incident/test/spike/docs/chore), one `track:` label (A flight-safety, B embedded-link, C ground-ros2, D ci-test, E sim-gestures, shared; a second track for cross-track tasks is an open decision, `Open Questions.md` §2 Process) and one priority label (`P0 🔴`/`P1 🟠`/`P2 🟡`). Flags: `safety-critical`, `deliverable`, `stretch`, `blocked`, `needs-instructor`, `props-off`, `in-cage-flight`.
- Board: GitHub Project #111 "Team1 ROSRangers Board", https://github.com/orgs/SEAME-pt/projects/111 (project node id `PVT_kwDOCx6Z1M4Bm4OL`).
  - Status: Backlog → Todo (this sprint) → In Progress → In Review → Done, plus Blocked.
  - Fields: Sprint (Module 1: 2-week iterations, Sprint 0 = 7–18 Oct 2026, Sprint 1 from 19 Oct, … Sprint 4 ends 13 Dec; Module 2: Sprints 5–9, not all 2 weeks long (Sprint 5 = 14–20 Dec 2026), dates in `Study Plan v3.md` §1.1), Phase (Development Plan 1–6), Requirement (text).
  - Automations: auto-add from the repo, item added → Backlog, PR linked → In Review, closed → Done, auto-archive.
  - New sprint: add the next iterations to the Sprint field (dates from the current Study Plan §1.1), then turn the next Study Plan weeks into issues with the issue forms.
- When you create an issue, also do this in the same step:
  1. Find what it depends on and what depends on it (`gh issue list`, the Study Plan week). Set the GitHub relations with `gh api graphql -f query='mutation{addBlockedBy(input:{issueId:"<blocked node id>",blockingIssueId:"<blocker node id>"}){issue{number}}}'` (node id: `gh issue view N --json id -q .id`). One call per pair; GitHub shows it on both issues.
  2. Add the `blocked` label while any blocker is open (and to an existing issue the new one blocks).
  3. End the description with this block, and add the matching `Blocked by #new` / `Blocks #new` line to each existing issue you linked (`gh issue edit N --body-file`):
     ```
     ### Planning

     - Sprint: Sprint 2 (2–15 Nov 2026)
     - Phase: 2
     - Requirement: REQ-COM-001
     - Blocked by: #102, #104
     - Blocks: #109
     ```
     Write `none` for an empty line.
  4. Set the same Sprint, Phase and Requirement fields on the board item.
- `close-linked-issues.yaml` closes linked issues when a PR merges into `dev`. GitHub only does this by itself for `main`.

## CI

- `ci.yaml`: `lint` (pre-commit) always runs. `check-components` turns each job on only when its component exists:
  `drone/lib/protocol/CMakeLists.txt` → `protocol-cpp`, `drone/ground/src/sd_protocol_py/pyproject.toml` → `ground-python`, `drone/tests/tools/test_*.py` → `scripts-python` (bench tool unit tests), `drone/ground/src/simulation/sim_smoke/setup.py` → `sim-smoke-python` (the pass/fail rules of `make sim-smoke`, `make sim-hold`, `make sim-sequence` and `make sim-record`, the scenario helpers and `sim_lib.sh`, no ROS), `drone/tests/hil/softap_window.sh` → `hil-unit` (HIL tests that need no bench: the Wi-Fi window script against a fake `nmcli`), `drone/firmware/esp8266/platformio.ini` → `esp-firmware`, both + `drone/tests/sitl/*.py` → `betaflight-sitl`, `drone/ground/src` → `ground-ros2` (colcon test + 90 % coverage gate for the packages listed in its `ROS_PKGS`: `gesture_node`, `intent_node`, `mission_node`, `controller_node`, `flight_interface`, `ground_bringup`; `drone/ground/tools/pkg_dirs.sh` finds each one's folder, and a missing or doubled package fails the job instead of skipping it), `drone/ground/docker-compose.yml` → `ground-docker` (smoke test, including the `controller` and `flight_interface` images). The simulation tests (`make sim-smoke`, `make sim-hold`, `make sim-sequence`, `make sim-record`) run on a laptop, not in CI. Skips print a `::notice`.
- `ground-ros2` and `ground-docker` also have a PR path filter: they run only when the PR changes `drone/ground/`, `drone/tests/ros/` or `ci.yaml`; pushes to `dev`/`main` always run them. Keep filters inside `check-components` (`if:`), never in `on: paths`: a workflow that never starts leaves required checks pending.
- Every job has `timeout-minutes`; give new jobs one too.
- **Required checks** (rulesets `Main` and `Dev`, since 2026-12-04, ADR-022): the 12 `ci` jobs (`lint`, `check-components`, `check-sitl`, `protocol-cpp`, `ground-python`, `scripts-python`, `sim-smoke-python`, `hil-unit`, `esp-firmware`, `betaflight-sitl`, `ground-ros2`, `ground-docker`), from GitHub Actions only. A skipped job counts as passed. `hil` is not required: it never runs on PRs, so it would stay pending. A new job gates merges only once it is added to both rulesets (Settings → Rules, admin only); a renamed job leaves its old name pending and blocks every PR until the ruleset is updated.
- `hil.yaml` runs on the self-hosted `hil-drone` runner when firmware and `drone/tests/hil/*.py` exist. No LiPo on the HIL bench, ever.
- Adding a component turns its job on immediately. Ship at least one real test with it: empty pytest and coverage gates fail.
- Run `pre-commit run --all-files` before pushing (end-of-file, whitespace, check-yaml, ruff + ruff-format, clang-format, shellcheck, golden vectors). Ruff rules are in the root `ruff.toml` (`E`, `W`, `F`, `B`, `I`; `E501` off). `ruff check --fix` sorts imports (install `ruff==0.6.9`; the hook itself only reports).

## Code style

- Write code a teammate can read at a glance: `if`/`else` with named intermediate variables, not nested or packed ternaries or chained assignments (`a = b = 0`). Shifts are fine when they read plainly and are commented (byte packing in the protocol library, `16u << octave`); replace a bit trick that needs decoding (`__builtin_clz`, packed shift-and-mask expressions) with a loop or named steps. When math is unavoidable, a comment shows it with a worked example.

## Gotchas

- `Closes #N` does not close issues on PRs into `dev` by itself (see `close-linked-issues.yaml` above).
- The sidebar "Development" links on an issue act like `Closes`. They can only be removed in the browser.
- Use `gh` from cli.github.com, not Ubuntu's apt version (2.4 has no `gh project`/`gh label`, and `gh pr edit` breaks). Board and field changes go through `gh api graphql`. The board's view grouping and workflow targets can only be changed in the UI.
- Granting people access (project collaborators, repo permissions) is blocked in auto mode. Ask the user to do it in the UI.

## Safety

Hardware work follows `docs/PraticalPlan/05 Hardware/Safety Rules.md`: props off on the bench, the radio and the safety pilot always win over code, gestures never arm. Every crash, incident or fault is filed with the Incident form (Safety Rules #12). Never cut `safety-critical` work.
