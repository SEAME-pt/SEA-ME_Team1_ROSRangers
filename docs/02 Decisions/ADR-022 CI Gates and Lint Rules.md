---
title: ADR-022 — CI Gates and Lint Rules
type: adr
status: accepted
date: 2026-10-21
updated: 2026-12-16
project: SEA autonomous drone
aliases:
  - D22
  - D22 CI Gates and Lint Rules
tags:
  - adr
  - ci
  - ros2
---

# ADR-022 — CI Gates and Lint Rules

> [!success] Status: ACCEPTED (2026-10-21, PR #74 merged into `dev`). Proposed on 2026-10-21 in GitHub #73
> Taken while preparing `ci.yaml` for the ROS 2 ground nodes (`gesture_node`, `intent_node`), from the review of `drone/ground` on 2026-10-21. Amends the CI consequence of [[ADR-017 Branching Model|ADR-017]] (see its update of 2026-10-21).

## 1. Context

- The ground nodes come with 108 tests at 98 % line coverage (measured on 2026-10-21 in the `ros:jazzy-ros-base` container on `feature/ros2nodes`). CI had no coverage gate, no time limit and no test report for them.
- `ground-ros2` and `ground-docker` are the slowest jobs. `ground-docker` builds the images with MediaPipe from scratch on every run, so docs-only PRs paid for it too.
- GitHub ends a hung job only after **6 h**.
- ruff ran with its default rules only (`E4`, `E7`, `E9`, `F`).

## 2. Options considered

| Topic | Options | Chosen |
|---|---|---|
| Skipping the slow jobs | `on: paths` filter on the workflow · filter inside `check-components` (`if:` on the job) | **Inside `check-components`.** A job skipped through `if:` counts as passed for a required check. A workflow that never starts leaves the check pending, and that blocks the merge. |
| How to run the ROS 2 tests | Only `colcon test` · only pytest with coverage · both | **Both.** `colcon test` runs the tests the way ROS does. A pytest step adds the gate and the pipeline tests (about 40 s more). Changed on 2026-12-15: only pytest with coverage, see the update in §3. |
| ruff rules | Defaults · `E, W, F, B, I` · `E, W, F, B, I` without `E501` | **`E, W, F, B, I` without `E501`.** `ruff-format` already wraps code at 88 columns. `E501` would only flag long comments and strings (74 lines on 2026-10-21, 73 of them in `scripts/`). |

## 3. Decision

1. **Time limits.** Every job in `ci.yaml` has `timeout-minutes`, from 5 to 30 min. New jobs get one too.
2. **Coverage gates.** Line coverage of at least **90 %** for `gesture_node` + `intent_node`, measured over the package and pipeline tests (`drone/tests/ros`). The 80 % gates for the C++ library and `sd_protocol_py` stay as they are. `ground-ros2` uploads its JUnit report (artifact `ground-ros2-report`), even when a test fails.
3. **Path filters live inside the jobs.** On a PR, `ground-ros2` and `ground-docker` run only when it changes `drone/ground/`, `drone/tests/ros/` or `.github/workflows/ci.yaml`. On pushes to `dev` and `main` the path filter never skips a job; a job is skipped only when its component is missing. Never use `on: paths`.
4. **Lint.**
   - Ruff rules are set repo-wide in `ruff.toml`: `select = ["E", "W", "F", "B", "I"]`, with `E501` ignored.
   - `gesture_node`, `intent_node` and `sd_protocol` sort as first-party imports.
   - Shell scripts are checked by `shellcheck` (`--severity=warning`).
   - Both run in pre-commit, so in the `lint` job.

### Update 2026-11-24: the 90 % gate covers every package in `ROS_PKGS`

The gate in §3.2 grew with the packages. `ci.yaml` (`ground-ros2`, `ROS_PKGS`) now gates `gesture_node`, `intent_node`, `mission_node`, `flight_interface` and `ground_bringup` at 90 %. A new ROS package joins the gate by being added to `ROS_PKGS` with its tests. Recorded from the code, no new decision.

### Update 2026-12-15: `ground-ros2` runs the tests once, without `colcon test` (BrunoBMFT, #334)

§2 chose to run **both** `colcon test` and pytest with coverage. `ground-ros2` now runs only the pytest step: the package tests plus `drone/tests/ros`, with the 90 % gate and `REQUIRE_ROS_TESTS=1` unchanged.

- **Why it changed.** On 2026-10-21 there were 108 tests and the second run cost about 40 s. On 2026-12-09 the pytest step ran about 930 tests, most of them also run by `colcon test`, and the `colcon test` step took 95 to 104 s of a job of about 8 min. All gated packages are `ament_python`, so `colcon test` runs pytest on the same `test/` folders that the pytest step runs again.
- **What CI no longer checks.** Each package's tests in their own process and through colcon, and several packages' ROS tests at the same time, which could show two test files sharing a `TEST_DOMAIN_ID` ([[ADR-025 flight_interface Ground Node|ADR-025]] E1.4; all are different on 2026-12-15). `ground-docker` runs two packages at a time since #334, so only some pairs meet there. (Changed on 2026-12-16: two test files run at a time again, and a test checks the domains, see the update below.) `ground-docker` still runs five packages separately, each in its own image (without the 3 cross-package tests, which the pytest step runs); `perception_node` and `ground_bringup` have no such run. `make pkg-test` and `make test` keep `colcon test` on a laptop.
- **Artifact.** `ground-ros2-report` holds only `ground-ros2-report.xml`, which lists every test.

### Update 2026-12-15: no Docker layer cache for `ground-docker` (BrunoBMFT, #334)

Tried on PR #335 and removed, because it was expected to save less than the 20 s set in #334. The `gesture` and `flight_interface` images read their apt and pip layers from the GitHub Actions cache (`type=gha`). Only pushes to `dev` would have saved it; for the test, a temporary commit saved it from the PR. Docker's default builder supports that cache only with its containerd image store, so the job turned that on.

| Part of `ground-docker` | Without the cache (3 runs) | With it, cache saved but not used (1 run) |
|---|---|---|
| Checkout to the start of the in-image tests | about 50 s and 57 s, 108 s with a slow apt download | 90 s |
| In-image tests | 104 s | 113 s |
| Remaining steps | 37 to 40 s | 47 s |
| Whole job | 3 min 21 s, 3 min 32 s, 4 min 21 s | 4 min 17 s |

Runs: 49615864412 (three attempts, without), 49623145856 (saved the cache), 49624680817 (read it).

- **The cache was not used.** Docker found it, but installed every package again. Probable cause, not proven: the images share `base`, which did not read the cache.
- **Why it was not fixed.** A working cache was estimated to save at most about 25 s before the tests. From the start of the tests on, the two runs with the containerd image store were about 11 and 17 s slower than the three without it. That leaves about 8 to 14 s. A PR that changes the installs would miss the cache and be about 50 s slower than today, as in the table. Pushes to `dev` would also save it: about 60 s of uploads when it was empty, which made that job about 30 s longer.
- **What stays.** A slow apt mirror can still add about a minute to the job.
- **Look at it again** if the installs grow well past today's 30 s, or if the runner's Docker uses the containerd image store by default.

### Update 2026-12-16: `ground-ros2` runs two test files at a time (BrunoBMFT, #334)

Since the update of 2026-12-15 the pytest step ran one test at a time, and most of that time was nodes waiting on timers. It now runs two test files at a time with `pytest-xdist` (`-n 2 --dist loadfile`). The tests, the 90 % gate and the time limits inside the tests are unchanged.

| Setting | Commit | Runs | Failed | Pytest step |
|---|---|---|---|---|
| One at a time (run 49787750517) | c0f5dff (PR #337) | 1 | 0 | 4 min 27 s |
| Three files at a time (run 49632640739) | a4ffd67 | 5 | 1 | 1 min 41 s (the failed run) |
| Two files at a time (run 49637507610) | 0ff49a3 | 10 | 1 | 2 min 15 s to 2 min 28 s |
| Two files at a time, with the #336 fix (run 49792994859) | bc15d7c | 20 | 0 | 2 min 14 s to 2 min 29 s |

Each of the last 20 runs passed all 944 tests, none skipped, with 93.63 % coverage. The whole job typically took 3 min 21 s.

- **Why whole files.** The tests in a file share its ROS domain, so `loadfile` keeps each file in one worker. Two files on one domain would hear each other's topics and fail only now and then. `drone/tests/ros/test_domain_ids.py` therefore fails when two test files share a `TEST_DOMAIN_ID`, or when one is outside the test block 60-101 ([[ADR-025 flight_interface Ground Node|ADR-025]] E1.4).
- **Why not three.** In the fifth run a `mission_node` test stalled for about 0.5 s and failed. Three was not tried again after the #336 fix, which is for another test.
- **The failure with two.** `mission_node`'s final zero target was lost when the node stopped. The same check had failed twice in CI before this change, and it also failed on a laptop under CPU load with one test at a time. The node now waits for the delivery (#336, PR #337).
- **What stays.** A slow apt download before the tests can still add minutes: it took 2 of the 20 jobs to 8 min 17 s and 9 min 23 s, while their tests ran at normal speed.
- **Look at it again** if tests that wait on timers start to fail only in CI. Go back to one file at a time before loosening a test.

## 4. Consequences

- A docs-only PR no longer builds the Docker images. After the merge, the push to `dev` runs every job whose component exists.
- A branch that adds Python code must pass the stricter ruff. `ruff check --fix` sorts imports. `feature/ros2nodes` needs it once, for one import-order finding.
- The 90 % gate applies once the ground nodes are on `dev`. Until then, `check-components` skips both jobs with a `::notice`.
- **Deferred** (see [[CI-CD Overview]] §4):
  - Run `ground-ros2` inside the gesture image.
  - Pin `ros:jazzy-ros-base` by digest, with Dependabot.
  - ~~Docker layer cache.~~ Tried and not kept, see the update of 2026-12-15 in §3.
  - hadolint.
  - Required checks on `dev`.

  Each needs its own entry here when it is decided.

> Update 2026-10-23: accepted. PR #74 was merged into `dev` on 2026-10-21, and the gates above are in `.github/workflows/ci.yaml`.

> Update 2026-11-23 (#232, PR #233): a local pre-commit hook `golden-vectors` runs `python3 drone/tests/vectors/generate.py --check` when a file in `drone/tests/vectors/` changes, and always in the `lint` job (`--all-files`). Until now nothing in CI checked that the committed vectors still match their independent generator, so a hand-edited vector (a protocol change, vectors `README.md` §4) or a generator change without a regenerate went unnoticed. Standard library only, under a second.

> Update 2026-11-30 (#246): the `esp-firmware` job now runs **cppcheck** on `drone/firmware/esp8266/src` with `pio check`, for every env it builds, and fails on any finding (`--fail-on-defect` low, medium and high: one value alone fails only on that severity). The checks are the protocol library's (`--enable=warning,style,performance --inline-suppr`, `check_*` in `platformio.ini`). `unusedFunction` stays off as in the library: cppcheck can't see the library calling the `LinkIo` overrides nor the core calling `setup()`/`loop()`, so its 9 findings were all false. No other finding on the day, so no firmware change. **clang-tidy does not run on the firmware.** It can't parse the sources: without the Arduino core headers (`check_skip_packages`) it stops at `ArduinoOTA.h`, and with them PlatformIO's clang-tidy 15 (x86_64) fails on the xtensa GCC 10 headers (`size_t` and `uintptr_t` widths, `operator new`); `--target=i686` still fails in libstdc++. `pio check` hides these `clang-diagnostic-error`s and reports PASSED, so a clang-tidy step would be green without analysing anything. The protocol library, which holds the link, failsafe and MSP logic, keeps clang-tidy in `protocol-cpp`.

> Update 2026-12-04 (#275): **required checks on `main` and `dev`**, the deferred item above. Both rulesets already had "Require status checks to pass" switched on, but with an empty list, so red CI did not block a merge. They now require the 12 `ci` jobs: `lint`, `check-components`, `check-sitl`, `protocol-cpp`, `ground-python`, `scripts-python`, `sim-smoke-python`, `hil-unit`, `esp-firmware`, `betaflight-sitl`, `ground-ros2`, `ground-docker`, accepted from GitHub Actions only. A job skipped through its `if:` counts as passed, which is why path filters stay inside `check-components` (§3). `hil` is not required: it runs on pushes, never on PRs, so it would stay pending; HIL green before `dev` → `main` stays a manual check ([[ADR-020 HIL Runner|ADR-020]]). `dev` also requires the branch to be up to date (unchanged). A new or renamed job must be added to both rulesets by an admin, or it does not gate (new) or blocks every PR (renamed).

## 5. Related pages

- [[CI-CD Overview]] · [[GitHub Actions Starter]] · [[Testing Strategy]] · [[ADR-017 Branching Model|ADR-017]] · [[ADR-018 Ground OS and ROS 2|ADR-018]] · [[Decision Register]]

## 6. Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **CI** | Continuous Integration: automated validation of proposed changes. |
| **colcon** | The build tool for ROS 2 workspaces; `colcon test` runs each package's tests. |
| **Dependabot** | GitHub bot that opens PRs to update pinned versions (actions, images, packages). |
| **Digest** | A content hash (`sha256:…`) that pins one exact Docker image, unlike a tag such as `jazzy-ros-base`. |
| **Docker** | Tool that runs software in containers: isolated environments built from an image (Dockerfile). |
| **hadolint** | Linter for Dockerfiles. |
| **MediaPipe** | A framework used here for detecting and interpreting hand landmarks and gestures. |
| **pre-commit** | Tool that runs lint and format hooks on the repo; the same checks run in CI as `lint`. |
| **pytest** | Python test runner; with `pytest-cov` it measures coverage and enforces the gate. |
| **clang-tidy** | Clang-based C++ linter and static analyser; needs to parse the code with the right headers. |
| **cppcheck** | Static analyser for C/C++ that works without a full compile; `pio check` runs it on the firmware. |
| **Coverage gate** | A CI step that fails when tests run less than a set share of the code (80 % C++/Python, 90 % ROS 2 nodes). |
| **JUnit report** | An XML file listing each test and its result, which CI tools can display. |
| **Path filter** | A rule that runs a CI job only when a PR changes certain files. |
| **PR** | Pull Request: a proposed change submitted for review before merging. |
| **Required check** | A CI job that must pass before a PR can be merged (set in the repo's rulesets `Main` and `Dev`, Settings → Rules). |
| **pytest-xdist** | pytest plugin that runs tests in several worker processes; `--dist loadfile` gives each worker whole test files. |
| **ROS 2** | The second-generation Robot Operating System middleware used for robotics integration. |
| **ruff** | Python linter and formatter (`ruff` and `ruff-format` hooks). |
| **shellcheck** | Linter for shell scripts (`.sh`), run as a pre-commit hook. |
