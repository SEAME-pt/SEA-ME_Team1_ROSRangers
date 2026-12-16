---
title: ROS 2 Nodes Installation (Docker, run and test each node)
type: guide
status: draft
date: 2026-10-16
project: SEA autonomous drone
tags:
  - ros2
  - docker
  - guide
aliases:
  - ROS 2 Nodes Installation
  - ROS 2 Nodes - Install and Test
---

# 🤖 ROS 2 and nodes: run and test them in Docker

How to run (§4), inspect (§5) and test (§6) the ground nodes. Everything runs in Docker: ROS 2 is not installed on the PC. What the nodes are and how they fit: [[00 Node Overview]].

---

## 📚 1. What ROS is

**ROS 2** builds a robot program out of small programs (**nodes**) that exchange **messages** on named **topics**. A node **publishes** to a topic without knowing who **subscribes**; any number of nodes, or the `ros2` command, can read it. Nodes come in **packages**.

```mermaid
flowchart LR
  A["node A"] -->|"/some/topic"| B["node B"]
  A -->|same topic| D["ros2 topic echo"]
```

---

## 🐢 2. Why ROS 2 Jazzy

Jazzy is the long-term-support ROS 2 release for Ubuntu 24.04, chosen in [[ADR-018 Ground OS and ROS 2|ADR-018]]. The images and CI use `ros:jazzy-ros-base`, so everyone runs the same ROS 2 whatever the host.

---

## 🧩 3. Why several nodes

- A crash stays in one node; the next one notices the silence and falls back safely (zero velocity, or neutral).
- Each node can be tested alone: fake its input, read its output.
- Every topic can be watched live with `ros2`.

---

## 🐳 4. Run the nodes: Docker and `make`

### 4.1 What you need

Docker with the Compose plugin (usable without `sudo`), `make`, a webcam at `/dev/video0` and an X11 or XWayland display for the "Gestures" window.

### 4.2 The services and modes

`drone/ground/docker-compose.yml` has one service per piece. Every image builds `FROM` the shared base, `docker/base/Dockerfile` (ROS 2 Jazzy and a non-root user `ros` with your uid, so the files in `logs/` are yours).

| Service | Runs |
| :--- | :--- |
| `gesture`, `intent`, `mission`, `controller` | the nodes of the same name ([[02 Gesture Node\|02]]–[[05 Controller Node\|05]]) |
| `fake_flight_state` | a **pretend** `/flight/state`, demo mode only. Never with a real drone |
| `echo` | the live table (§4.6) and the `ros2` CLI (§5) |
| `flight_interface` | the link to the drone, real mode only ([[06 Flight Interface Node\|06]]) |
| `px4`, `flight_interface_sim` | the simulator and `flight_interface` on its `px4` backend ([[PX4 SITL Setup]] §7) |
| `sim_smoke`, `sim_hold`, `sim_sequence`, `sim_record` | the simulation tests (§6.1) |

Each **mode** is a compose profile with its env file, `drone/ground/env/<mode>.env`, which sets the profile, the parameter file (`ground_bringup`'s `config/<mode>.yaml`), the ROS domain and the discovery range:

| Mode | Started by | `/flight/state` from |
| :--- | :--- | :--- |
| `demo` | `make` | `fake_flight_state` (pretend) |
| `sim` | `make sim` | `flight_interface_sim` (PX4) |
| `real` | `make real` | `flight_interface` (the drone) |

`make real-dry` is the `real` mode with `flight_interface` on its loopback backend: no drone, nothing leaves the PC.

**Before the first run, the env files.** Git never holds their values ([[ADR-025 flight_interface Ground Node|ADR-025]] E1.3). Copy the templates and fill in the values the safety pilot gives you:

```bash
cd drone/ground
mkdir -p env
cp env.example/demo.env.example env/demo.env   # and sim, real when you need them
cp .env.example .env                           # only for a plain `docker compose ...`
```

Until they are filled in, `make` and `docker compose` refuse to start, and say which value is missing. Each node logs to `logs/<service>/latest.log`.

### 4.3 The `make` targets

From `drone/ground/` (the full list with comments is at the top of the `Makefile`):

| Target | Does |
| :--- | :--- |
| `make` / `make down` | start / stop the demo |
| `make sim` / `make sim-down` | fly the simulated drone with the webcam ([[PX4 SITL Setup]] §7) |
| `make real` / `make real-dry` / `make real-down` | the real mode with / without the drone; `real-down` asks first because it cuts the drone's link ([[06 Flight Interface Node\|06]] §7) |
| `make test`, `make unit`, `make smoke`, `make test-sitl` | the tests (§6) |
| `make sim-smoke`, `make sim-hold`, `make sim-sequence`, `make sim-record` | the simulation tests (§6.1) |
| `make clean` / `make fclean` / `make re` | remove the images / also the venv, workspace and logs / `fclean`, then `make` |

`q` in the "Gestures" window stops `gesture_node`; Ctrl+C stops the rest. One service alone: `docker compose up --build <service>` (run `xhost +local:` once per login before `gesture`).

### 4.4 Changing the code

The code is copied into the images, so run `make` again after an edit: it rebuilds the changed image.

### 4.5 `ROS_DOMAIN_ID`

Each mode has its own ROS domain, set by its env file (`GROUND_DOMAIN_ID`), so two modes never see each other ([[ADR-025 flight_interface Ground Node|ADR-025]] E1.3). `make` refuses a domain that another mode or the tests use (`tools/env_check.sh`). A host terminal that talks to the nodes needs the mode's values: `export ROS_DOMAIN_ID=<GROUND_DOMAIN_ID> ROS_AUTOMATIC_DISCOVERY_RANGE=<GROUND_DISCOVERY_RANGE>`.

### 4.6 The live table

The `echo` service (`drone/ground/src/echo/monitor.py`) shows the mode in its title, then one row per topic: the drone's state from `/flight/state`, attitude and battery, the gesture, the intent, the mission mode, the velocity target in words and the controller's setpoint. Each row says `live`, `STALE N s` or `waiting`. It only reads topics: it never commands the drone.

Alerts appear under the title, marked `!!`: red is a fault, yellow is "not OK yet". The radio and the safety pilot always win over what the table says ([[Safety Rules]]).

| Alert | Means | Do |
| :--- | :--- | :--- |
| `MONITOR ERROR: …` | the table itself failed: rows may be missing data | don't trust the table; restart it and file a bug |
| `<topic> PUBLISHERS: …` | more than one node publishes a topic that must have one | stop the extra node it names (a restarted node stays listed a few seconds) |
| `E-STOP: <reason>` | `flight_interface` is in E-stop: nothing goes to the drone | find the cause in its log, then `~/reset_estop` ([[06 Flight Interface Node\|06]] §5) |
| `FAILSAFE` | the ESP sends its own failsafe output | the safety pilot flies; check the Wi-Fi and the ground |
| `FC LINK LOST` | the ESP gets no answer from the FC | the safety pilot flies; check the FC wiring and power |
| `NO LINK` | no recent state from the ESP (Wi-Fi lost, ESP off) | check the ESP and the Wi-Fi |
| `NO /flight/state` / `BAD /flight/state` | its publisher stopped / sent something unreadable | check that publisher's log |
| `LOW BATTERY: <V>/cell` | the pack at or below 3.5 V per cell for 2 s | land ([[Safety Rules]] #8) |
| `FC LINK UNKNOWN` (yellow) | the ESP answers, no FC health report yet | wait a second; if it stays, as `FC LINK LOST` |
| `NOT ACTIVE` (yellow) | `flight_interface` is configured, not activated | `activate` ([[06 Flight Interface Node\|06]] §7) |

---

## ⌨️ 5. The `ros2` command line

The `echo` image has the `ros2` CLI. From `drone/ground/`, put `docker compose run --rm echo` in front of any `ros2` command:

```bash
docker compose run --rm echo ros2 topic echo /gesture/raw std_msgs/msg/String --field data
```

That uses `.env`, the demo's domain. In the sim and real modes add the mode's env file, or `echo` never sees the nodes: `docker compose --env-file env/<mode>.env run --rm echo ros2 …` (§4.5).

| Command | Use |
| :--- | :--- |
| `ros2 topic list` / `ros2 node list` | what is running |
| `ros2 topic echo <topic> <type> --field data` | print messages (give the type) |
| `ros2 topic hz <topic>` | message rate |
| `ros2 topic info <topic>` | publishers and subscribers |
| `ros2 topic pub <topic> <type> <data>` | publish by hand |
| `ros2 param get` / `set <node> <name>` | read or change a parameter |

Most safety parameters are read only at start-up: agree changes with the team. Manual tests per node: [[02 Gesture Node|02]] §8, [[03 Intent Node|03]] §8, [[04 Mission Node|04]] §9.

---

## 🧪 6. Automated tests and CI

From `drone/ground/`:

| Command | Needs | Runs |
| :--- | :--- | :--- |
| `make test` | Python 3.12, ROS 2 Jazzy, `cmake`, `pre-commit` | every suite, with the 90 % coverage gate and `pre-commit` |
| `make unit` | Python 3.12 | the suites that need no ROS 2 |
| `make pkg-test` / `make e2e-test` | ROS 2 Jazzy | `colcon test` only / `drone/tests/ros` only |
| `make test-sitl` | `git`, `gcc` | Betaflight SITL; the first run clones and builds Betaflight. `BF_DIR=<checkout>` uses another one and applies `drone/tests/sitl/betaflight-sched.patch` to it (#328) |
| `make smoke` | Docker | builds the images, runs each package's tests inside its image, and sends a gesture through the chain |

The test targets run every suite even if one fails and end with one summary row per suite (`PASS`, `FAIL`, `SKIP`, `TIMEOUT`); full output in `logs/test/`. The suites are listed in `tools/run_tests.sh`. Package tests live in each package's `test/`, tests of nodes together in `drone/tests/ros/`.

With `REQUIRE_ROS_TESTS=1` (CI, the smoke test, `make test`) a test skipped for missing ROS 2 is a failure.

### 6.1 Simulation tests

Against PX4 SITL, on a laptop, not in CI ([[PX4 SITL Setup]] §7):

| Command | Checks |
| :--- | :--- |
| `make sim-smoke` | the chain with scripted gestures, headless |
| `make sim-hold` | position hold for 60 s (REQ-NAV-001), 3 runs |
| `make sim-sequence` | the sim-to-real sequence sent straight to `flight_interface` (no mission, no controller), and how PX4 answers |
| `make sim-record` | `make sim` flown live from the webcam, recorded and judged: each move, the speed limits, hand loss → zero velocity, no arming |

### 6.2 In CI

`ground-ros2` builds and tests the ground packages (`gesture_node`, `intent_node`, `mission_node`, `controller_node`, `perception_node`, `flight_interface`, `ground_bringup`) and `drone/tests/ros` (90 % coverage gate); `ground-docker` runs the smoke test. Both run on PRs that touch `drone/ground/`, `drone/tests/ros/` or `ci.yaml` ([[Testing Strategy]], [[ADR-022 CI Gates and Lint Rules|ADR-022]]).

---

## 🧯 7. Troubleshooting

| Symptom | Fix |
| :--- | :--- |
| `permission denied ... docker.sock` | `sudo usermod -aG docker $USER`, log out and in |
| `gesture`: `cannot open display` | `xhost +local:`, check `echo $DISPLAY` |
| `/dev/video0: no such file or directory` | plug in a webcam, or start the other services only |
| nothing in the live table or `ros2 topic echo` | same `ROS_DOMAIN_ID` everywhere (§4.5) |
| live table title says `MODE ?` | start it through `make`, or with `docker compose --env-file env/<mode>.env` |
| `Could not determine the type` | give the type to `ros2 topic echo` (§5) |

Per-node problems: [[02 Gesture Node|02]] §8, [[04 Mission Node|04]] §9.

---

## Glossary

| Term | Meaning |
| --- | --- |
| **CI** | Continuous Integration: GitHub Actions runs the tests on every PR. |
| **CLI** | Command-line interface: here the `ros2` command. |
| **Compose profile** | A named group of services in `docker-compose.yml`, started together (one per mode). |
| **Docker / image / container** | An image packages Ubuntu, ROS 2 and one node; a container is a running copy. |
| **Jazzy** | ROS 2 Jazzy Jalisco, the ROS 2 release we use. |
| **Live table** | What the `echo` service shows: the mode, the drone's state, the nodes' outputs and the alerts. |
| **Loopback** | A `flight_interface` backend with no drone, used by `make real-dry`. |
| **Makefile** | The `make` targets in `drone/ground/` that build, start and test the nodes. |
| **Mode** | demo, sim or real: which services run and where `/flight/state` comes from. |
| **Node** | A ROS 2 program with one job, talking to others through topics. |
| **Package** | A folder of ROS 2 code that builds into nodes. |
| **PX4 SITL** | The PX4 flight stack running on the PC against a simulator; used only in simulation. |
| **ROS_DOMAIN_ID** | A number that separates ROS 2 networks. |
| **Smoke test** | A short end-to-end check of the built images (`make smoke`). |
| **Topic** | A named channel nodes publish and subscribe to. |
