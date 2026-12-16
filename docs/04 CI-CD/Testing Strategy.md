---
title: Testing Strategy
type: test-plan
status: draft
date: 2026-10-21
updated: 2026-12-16
project: SEA autonomous drone
aliases:
  - Communication Test Plan
tags:
  - testing
  - ci
---

# Testing Strategy

> [!danger] Hardware work follows [[Safety Rules]]: props off on the bench, the radio and the safety pilot win over code, no LiPo on the HIL bench.

> [!info] Builds on [[Dev Strategy]] §12–§13 (test levels and pyramid)
> It also covers the test requirements in [[PC_to_ESP]] §9, [[ESP_to_FC]] §11 and [[ThoneFlow]] §9.

---

## 1. Test levels

| Level | What | Where | Example tests |
|---|---|---|---|
| 1 Unit (C++) | framing, MAC, sequence window, failsafe timers, AETR mapping, MSP encode/decode, ThoneFlow parser | GitHub runner, GoogleTest | stale seq rejected; 251 ms without control → failsafe; tag flip → reject; false `0xFE` header resync |
| 1 Unit (Python) | same spec in `sd_protocol_py`, controller, gesture filter | GitHub runner, pytest | |
| 1 Unit + 2 Integration (ROS 2) | `gesture_node`, `intent_node`, `mission_node`, `controller_node`, `perception_node`, `flight_interface`: unit, node, process, launch, contract and pipeline tests | GitHub runner in `ros:jazzy-ros-base` (job `ground-ros2`, one pytest run, two test files at a time, coverage gate 90 %) | gesture → intent → mission over real topics; zero velocity within 0.25 s of losing `/gesture/intent`; `fc_telemetry` replaying a real MSP capture (§5) |
| 2 Docker images | the ground images build; package tests inside each image; gesture container → intent container → mission container; clean stops; node logs | GitHub runner (job `ground-docker`, `drone/ground/tools/smoke_test.sh`) | `L:INDEX_RIGHT+R:NONE` → `MOVE_RIGHT`, mission never engages without `ENGAGE` (stays `WAITING`); gesture container stopped → `NEUTRAL` (`no_packets`), mission stays `WAITING`, no land request (since #81, 2026-10-27); `flight_interface` (loopback) → `/flight/state` → mission stays `IDLE`, configured and activated, never armed |
| 2 Cross-language | golden vectors (`drone/tests/vectors/*.json`) | both | C++ encoder and Python decoder agree byte for byte |
| 2 MSP integration | our MSP code ↔ **the real Betaflight parser** | Betaflight 2026.6.2 SITL, TCP 5761 | API handshake, v2 CRC, malformed frames ignored |
| 2 Impaired link | loss, delay, duplication, reordering, corruption between a simulated sender and receiver | GitHub runner | [[PC_to_ESP]] §9.1 |
| 3 Simulation (ground chain) | gesture → intent → mission → controller → `flight_interface` (backend `px4`) → PX4, scripted gestures | team laptop, `make sim-smoke` ([[PX4 SITL Setup]] §7.4); not in CI | drone moves the commanded way; REQ-CTL-001 speeds; zero within 0.25 s of killing `intent_node` (REQ-SAF-017); no axis outside the mask (REQ-SAF-018); 20 Hz target (REQ-SW-001) |
| 3 Simulation | controller + flight interface: position hold (REQ-NAV-001) | team laptop, `make sim-hold` ([[PX4 SITL Setup]] §7.5), 3 runs, Gazebo ground truth; not in CI | within 0.25 m / ±0.15 m of the start point for 60 s. Later: square path, link-loss injection |
| 3 Simulation | sim-to-real run 1: a fixed attitude sequence to `flight_interface`, no controller | team laptop, `make sim-sequence`; not in CI | what PX4 gets and how the drone answers, for the sim-to-real report |
| 3 Simulation (live gestures) | the ground chain flown live from the webcam, recorded | team laptop, `make sim-record` ([[PX4 SITL Setup]] §7.6); not in CI | each move moves the target and the drone; REQ-CTL-001 speeds; no hand → zero within 0.25 s, then a hover in the air; no arming; the rosbag written |
| 4 HIL | real spare ESP, no FC (FC checks through Betaflight SITL or the flight unit, #61), no battery; Wi-Fi by time-slicing the Pi's radio (ADR-020, 2026-10-26) | Pi runner ([[HIL Runner]]) | passthrough, failsafe timing, latency |
| 4 Bench (manual) | ESP alone, then with the FC on temporary wires | lab | [[ESP Bench Test Plan]] Stages 1–2 |
| 4 Bench (manual) | props off, battery on | lab | [[ESP_to_FC]] §11 Phases 1–6 |
| 5 Flight | cage, safety pilot | lab | staged masks ([[ADR-010 MSP Override\|ADR-010]]) |

The ground suites run from `drone/ground/` through one runner script; each target is one row of the summary:

```bash
# excerpt: Makefile test targets
test: $(NATIVE) test-deps
	@$(RUN_TESTS) test

# The suites that need no ROS (the package tests' ROS cases are skipped)
unit: test-deps
	@$(RUN_TESTS) unit

# colcon test only, one row per package (not in CI, ADR-022 update 2026-12-15)
pkg-test: ws test-deps
	@$(RUN_TESTS) pkg

# drone/tests/ros only: pipeline, contracts, monitor, entrypoint
e2e-test: ws test-deps
	@$(RUN_TESTS) e2e
```
Source: [`drone/ground/Makefile` L250–263](https://github.com/SEAME-pt/SEA-ME_Team1_ROSRangers/blob/ce9e919527866acafd4ae65ef16d7c87b64c7d4e/drone/ground/Makefile#L250-L263) @ `ce9e919`

CI decides per component whether a job runs. The two slow ground jobs run on a PR only when it touches the ground code, the ROS tests or the workflow:

```yaml
# excerpt: check-components, PR path filter
          # The two slow ground jobs run on a PR only when it touches the ground
          # code or this workflow. Pushes to dev/main always run them. Filtering
          # here and not in `on: paths` keeps required checks working: a job
          # skipped by `if:` counts as passed, a workflow never started does not.
          ground_changed=true
          if [[ "$GITHUB_EVENT_NAME" == pull_request ]]; then
            changed=$(git diff --name-only HEAD^1 HEAD)
            if ! grep -qE '^(drone/ground/|drone/tests/ros/|\.github/workflows/ci\.yaml$)' <<<"$changed"; then
              ground_changed=false
            fi
          fi
```
Source: [`.github/workflows/ci.yaml` L102–112](https://github.com/SEAME-pt/SEA-ME_Team1_ROSRangers/blob/ce9e919527866acafd4ae65ef16d7c87b64c7d4e/.github/workflows/ci.yaml#L102-L112) @ `ce9e919`

## 2. Fault-injection list (Module 1 E-stop demo)

Kill `flight_interface` · kill the ground app · Wi-Fi off · ESP reset · bad MAC · replayed packet · out-of-range values · UART unplugged · ELRS TX off. These map onto **F1–F9** in [[ESP_to_FC]] §9.
Each one has an **expected state** and a **measured time-to-safe-state**. The command, expected safe state and time measurement for each fault and test level are in the [[E-stop Fault Runbook]] (#258, 2026-11-30).

## 3. Metrics to publish (the program wants numbers)

UDP RTT (median/p99/max), loss %, ESP loop jitter, ESP CPU cost of the MAC ([[ADR-002 Message Integrity|ADR-002]]), Betaflight task timings, gesture → setpoint latency, ThoneFlow frame-loss rate (threshold agreed **before** testing, TF-10), flow velocity error, coverage %.

## 4. MSP integration tests against Betaflight SITL

Level 2 above. Code in `drone/tests/sitl/`, CI job `betaflight-sitl` ([[ADR-019 Sim Backends|ADR-019]], [[ADR-014 Betaflight Version|ADR-014]]). Added on 2026-10-23 (issue #85).

| File | What |
|---|---|
| `msp_frames.py` | Minimal MSP v1/v2 encoder and decoder. Moves into `sd_protocol` once it has MSP code. |
| `test_msp_frames.py` | Unit tests for the encoder/decoder. No SITL needed. |
| `test_msp_handshake.py` | `MSP_API_VERSION` over v1 and v2. A v2 frame with a bad CRC, a v1 frame with a bad checksum and line noise get no reply, and SITL still answers the next valid frame. |
| `betaflight-sched.patch` | One-line scheduler fix that CI and `make test-sitl` apply to Betaflight before the build (#328, 2026-12-15). See the gotcha below. |
| `conftest.py` | Waits for TCP 5761 (UART1) and an MSP answer instead of a fixed `sleep`. |

Run locally (the same steps as the CI job):

```sh
git clone --depth 1 --branch 2026.6.2 https://github.com/betaflight/betaflight.git bf
git -C bf submodule update --init --recursive --depth 1
git -C bf apply "$PWD/drone/tests/sitl/betaflight-sched.patch"   # scheduler fix, #328
mkdir -p shim
printf '#!/bin/sh\n[ "$1" = "-dumpversion" ] && echo 13.3.1 && exit 0\nexit 1\n' > shim/arm-none-eabi-gcc
chmod +x shim/arm-none-eabi-gcc
PATH="$PWD/shim:$PATH" make -C bf TARGET=SITL -j"$(nproc)"
(cd bf && ./obj/main/betaflight_SITL.elf > ../sitl.log 2>&1 &)
SITL_REQUIRED=1 pytest drone/tests/sitl -v
pkill -f betaflight_SITL.elf
```

| Variable | Default | Effect |
|---|---|---|
| `SITL_REQUIRED` | unset | `1` turns "SITL not reachable" from a skip into a failure. CI sets it. |
| `SITL_TIMEOUT_S` | 60 s with `SITL_REQUIRED=1`, else 5 s | How long to wait for the port and an MSP answer |
| `SITL_HOST`, `SITL_MSP_PORT` | `127.0.0.1`, `5761` | Where SITL listens |

> [!warning] Gotchas
> - Fetch the submodules before `make -j`. Otherwise the parallel jobs race for `bf/.git/config` ("could not lock config file") and the build fails.
> - Outside an MSP frame Betaflight acts on `#` (enters the CLI) and `R` (default `reboot_character`, reboot to bootloader). Test noise must contain neither.
> - **SITL is 2026.6.2 plus one line** (`betaflight-sched.patch`). When the OS pauses SITL for more than one gyro period (1 ms), the stock scheduler keeps computing the same overrun, and its gyro, PID and RX tasks and its failsafe checks stop, with no fixed limit (over 2 s seen locally). MSP still answers, so in the tests it looks like late RC values (#328). A SITL scheduler loop takes about 100 µs, mostly sleep, and so rarely hits the few-µs window that ends the overrun. Not checked on the drone's FC, which has no such sleep. Upstream `master` has the same code (checked 2026-12-15): test again before dropping the patch on a version change.
> - When the job fails, CI uploads `sitl.log` as the `betaflight-sitl-log` artifact and the sim-to-real run's CSV as `sim2real-bf-sitl` (if the sequence ran to its end).

## 5. FC telemetry tests (`flight_interface`)

Level 1 and 2 above, added with #96 (PR #169). They run without the drone: a fake FC replays recorded MSP replies through the real `msp.Client`. Code in `drone/ground/src/flight_interface/flight_interface/test/`, run by `ground-ros2`.

| File | What |
|---|---|
| `data/msp_trace_bench_udp.txt` | Real `msp_check info --trace` capture through the ESP bridge (2026-11-06, Betaflight 2026.6.2, drone level, then tilted) |
| `data/msp_trace_synthetic.txt` | Hand-built trace for the no-reply (timeout) case |
| `fake_fc.py` | Fake FC that answers each request from a trace |
| `test_telemetry.py` | Conversions: radians, REP-103 signs, yaw zero and wrap, battery fields, with a replay of the real trace |
| `test_fc_telemetry_ros.py` | The real node on real topics over the fake FC: stamps between request and reply, nothing published on a missing, bad, short or late reply, transport errors (including an unplugged USB), no battery |
| `test_fc_telemetry_process.py` | Start and stop: Ctrl+C and SIGTERM exit 0; unknown transport, missing serial device and UDP port in use exit 1 |
| `test_msp.py` | MSP v1 parser and `decode()`, moved from `tests/scripts/` (now `drone/tests/tools/`) with `msp.py` |

Run locally: `colcon test --packages-select flight_interface`. The bench tools' own tests (`msp_check`, `esp_at`) stay in `drone/tests/tools/`.

## 6. Perception dataset storage (#307, REQ-SW-009)

Decided 2026-12-14 (Track D, #307) for the road and person datasets ([[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]], [[Study Plan v3]] D2).

- **The full dataset stays local**, on the machine of whoever collects it (Track E), not in Git and not online: follow and record adds images of people ([[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]] §2.1), so the data is kept off shared online storage. Anyone who needs it asks for a copy.
- **A second offline copy** is kept on another machine or disk, also offline. After each new dataset version it is updated and checked with `sha256sum -c manifest.sha256`, so one lost disk does not lose either dataset (REQ-SW-009).
- **Git holds the manifest:** `drone/ground/src/perception/dataset/manifest.sha256`, one line per file, written with `sha256sum` (`find <dataset> -type f | sort | xargs sha256sum > manifest.sha256`). A copy is checked against it with `sha256sum -c manifest.sha256` from the dataset folder. Any added, removed or changed file changes the manifest, so the manifest is the dataset's version.
- **Git holds a small sample** for CI: `drone/ground/src/perception/dataset/sample/`, a few dozen images (a few MB) with their labels, enough for the training script's CI run on a small subset ([[Study Plan v3]] §4.4 D).
- **Each trained model records its dataset version** in its model card: the Git commit of the manifest and the SHA-256 of `manifest.sha256` itself.

Limits: the full dataset exists only where it was copied by hand; losing both offline copies loses it (the manifest still says what it was). Revisit if CI ever needs the full dataset or it outgrows passing copies around (release assets or DVC).

## 7. Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **API** | Application Programming Interface: a defined way for software components to communicate. |
| **CI** | Continuous Integration: automated validation of proposed changes. |
| **Failsafe** | An automatic safe response when control, communication, or a sensor fails. |
| **FC** | Flight Controller: on this project the OddityRC F7 AIO (STM32F722, Betaflight target `ODDITYRCF7AIO`) of the 2.5" drone. It stabilises the aircraft and takes MSP from the ESP on UART4. |
| **HIL** | Hardware-in-the-Loop: testing that connects real or emulated hardware to a simulator. |
| **MSP** | MultiWii Serial Protocol, used for communication with Betaflight flight controllers. |
| **TCP** | Transmission Control Protocol: reliable, ordered, connection-oriented transport. |
| **UDP** | User Datagram Protocol: connectionless transport suited to refreshed, time-sensitive data. |
| **UART** | Universal Asynchronous Receiver/Transmitter: an asynchronous serial interface. |
| **CRC** | Cyclic Redundancy Check: a checksum that detects accidental corruption (not tampering). |
| **ELRS** | ExpressLRS: the open-source radio-control link between the RadioMaster Pocket and the BETAFPV Nano receiver on the drone. |
| **SITL** | Software In The Loop: the flight code runs on the PC against a simulator. |
| **PX4** | An open-source flight-control stack, used here only in simulation (PX4 SITL + Gazebo). |
| **Gazebo** | The 3D physics simulator used with PX4 (Harmonic release). |
| **RTT** | Round-trip time: how long a packet takes to go out and come back. |
| **OD-xx / FC-xx / TF-xx** | Open-decision IDs in PC_to_ESP, ESP_to_FC and ThoneFlow. The Decision Register shows which ADR resolves each one. |
| **ROS 2** | The second-generation Robot Operating System middleware used for robotics integration. |
| **colcon** | The build tool for ROS 2 workspaces; `colcon test` runs each package's tests. |
| **Node** | A single ROS 2 process that does one job and talks to others through topics. |
| **Trace (MSP)** | A text recording of MSP requests and replies (`msp_check --trace`), replayed by the tests instead of a real FC. |
| **Topic** | A named channel on which ROS 2 nodes publish and subscribe to messages. |
| **Docker** | Tool that runs software in containers: isolated environments built from an image (Dockerfile). |
| **Smoke test** | A quick end-to-end check that the built thing starts and does its basic job. |
| **Gyro period** | The time between two runs of Betaflight's gyro task: 1 ms in SITL. The scheduler times every other task around it. |
| **Submodule** | A Git repository nested inside another one at a fixed commit; Betaflight pulls its config and libraries in this way. |
| **Artifact (CI)** | A file a CI job saves so it can be downloaded after the run, such as a log. |
| **CLI (Betaflight)** | Betaflight's text command line on a serial port, entered with `#`. |
| **E-stop** | Emergency stop: when something fails, the drone is brought to a safe stop, in the air or on the ground. The faults it must cover are in [[Testing Strategy]] §2. |
| **Self-hosted runner** | A machine of ours (the Pi 4 `hil-drone`) that runs GitHub Actions jobs, used for the HIL job. |
| **Ground truth** | Gazebo's own position of the model, not PX4's estimate of it; `make sim-hold` judges on it. |
| **REQ ID** | A requirement identifier, `REQ-<area>-NNN`, registered in [[Requirements]]. |
| **Dataset manifest** | The list of every file in a dataset with its SHA-256 hash (`manifest.sha256`); it identifies the dataset's version. |
| **Model card** | A short document with a trained model: its data (dataset version), training settings and measured accuracy. |
| **SHA-256** | A cryptographic hash: any change to a file gives a different 64-hex-digit value. |
