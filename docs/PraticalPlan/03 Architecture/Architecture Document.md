---
title: Architecture Document (Module 1)
type: architecture
status: accepted
date: 2026-11-02
updated: 2026-12-10
project: SEA autonomous drone
tags:
  - architecture
  - deliverable
---

# Architecture Document (Module 1)

> [!info] Status: final for Module 1 (due 2026-12-11), checked against merged code and bench, SITL and HIL results up to 2026-12-09 (the HIL run of 2026-12-04, posted on #259 on 2026-12-09; D3 on the drone on 2026-12-09). The time to safe state per fault (§4) comes from the E-stop demo's rehearsal and its follow-ups (#245: drone, SITL and HIL; every fault in the [[E-stop Fault Runbook]] has a result). One figure is not complete yet: the gesture → motors latency (§4), which needs gestures to reach the motors on the drone (through Betaflight Position Hold, ADR-025 F29 note 2026-11-27).
> Module 1 deliverable, REQ-SYS-001, issue #98. This page brings together what is decided elsewhere and links to the sources instead of copying them: [[System Overview]] (target picture), [[Protocol Spec v0]] (wire format), [[ESP Link State Machine]] (ESP behaviour), the ADRs in the [[Decision Register]].
>
> **Owners per section:** §1 layers Dot99 · §2 node graph **BrunoBMFT** (he wrote the nodes) · §3 message contracts follow the Protocol Spec v0 freeze (ptorrao-git, #97) · §4 timing budget Dot99 with ptorrao-git.

---

## 1. Layer diagram (ground, ESP, FC, radio path)

Module 1 reference layering: mission → ROS 2 → hardware abstraction → real-time layer → sensors/actuators.

```mermaid
flowchart TB
  subgraph L1["Mission (ground, ROS 2)"]
    GEST[gesture_node] --> INT[intent_node] --> MIS[mission_node]
  end
  subgraph L2["Hardware abstraction (ground, ROS 2)"]
    FI["flight_interface<br/>lifecycle node, watchdog, E-stop"]
  end
  subgraph L3["Link gateway (drone, ESP8266)"]
    ESP["gateway firmware<br/>allow-list, HMAC, seq window,<br/>250 ms link failsafe"]
  end
  subgraph L4["Real-time layer (drone, FC)"]
    FC["Betaflight 2026.6.2<br/>attitude/rate loops, MSP Override,<br/>RC failsafe, ALTHOLD / Position Hold"]
  end
  subgraph L5["Sensors / actuators"]
    IMU["IMU (gyro + accel)"] --> FC
    BARO["DPS310 baro"] --> FC
    MTF["MicoAir MTF-02P<br/>ToF height + optical flow"] -->|"MSP v2, UART1, 115200"| FC
    FC --> ESC[ESC + motors]
    FC --> VTX[VTX]
  end
  MIS -->|"/mission/velocity_target"| CTL[controller_node]
  CTL -->|"/control/attitude_setpoint"| FI
  FI -->|"/flight/state"| MIS
  FI -->|"/fc/attitude, /fc/battery<br/>from STATE (ESP backend)"| OUT([logs, rosbag])
  FI <-->|"Wi-Fi SoftAP, WPA2<br/>UDP 5759: SETPOINT 50 Hz, STATE 25 Hz, FC_HEALTH 5 Hz<br/>TCP 5759: session + events, HMAC"| ESP
  ESP <-->|"MSP over UART4, 115200"| FC
  PILOT["Safety pilot<br/>RadioMaster Pocket"] -->|"ELRS 2.4 GHz → CRSF, UART2<br/>arm, modes, override switch"| FC
```

Two independent paths reach the FC:

| Path | Carries | Who wins |
|---|---|---|
| Radio: pilot → ELRS → FC (UART2) | arming, flight mode, MSP Override switch, all sticks when override is off | **Always wins** ([[Safety Rules]]) |
| Wi-Fi: ground → ESP → FC (UART4, MSP) | roll, pitch, yaw (and throttle from mask 15) **only while the pilot has override on** | Only inside the override mask ([[ADR-010 MSP Override\|ADR-010]]) |

Authority order (from [[System Overview]] §2): safety pilot (ELRS) > Betaflight failsafe > ESP link failsafe ([[ADR-004 ESP Failsafe|ADR-004]]) > `flight_interface` watchdog > mission / gestures. Gestures never arm.

### Sensors (as fitted on 2026-12-03)

Betaflight reads every sensor itself. Nothing on the ground or the ESP estimates height or position on the real drone ([[ADR-016 Flow Sensor Path|ADR-016]] update 2026-11-24).

| Sensor | Connection | Used for | Status |
|---|---|---|---|
| IMU (on the FC) | on board | attitude and rate loops | in use |
| DPS310 barometer (on the FC) | on board | height fallback when the rangefinder has no reading | in use; reading jumps under prop wash (#134) |
| MicoAir MTF-02P: ToF rangefinder + optical flow | FC **UART1**, MSP v2 (`0x1F01` height, `0x1F02` flow, about 48 Hz each), 115200; both protocol jumpers bridged | height (`altitude_source = RANGEFINDER_PREFER`) and Position Hold (`poshold_position_source = OPTICALFLOW_ONLY`) | read by Betaflight on the bench, props off (#108, PR #271). Height error against a tape: #200. Flight: waits for the cage (#239, #240) |

- **Betaflight settings that make it work** ([`CHANGELOG.md`](../../../drone/config/betaflight/2026.6.2/CHANGELOG.md), 2026-12-03): `feature RANGEFINDER` and `feature OPTICALFLOW` on (without them the tasks never run and the height stays −1), `rangefinder_hardware = MTF02P`, `opticalflow_hardware = MT`, `opticalflow_rotation = 270` and `opticalflow_flip_x = ON` so the flow reads x = right, y = forward as Betaflight's position estimator expects.
- **UART cost:** UART1 was the last free FC UART with solder pads (UART6 is only on the digital-VTX connector). The ESP has no spare port if UART4 fails ([[ADR-011 FC UART Allocation|ADR-011]] update 2026-11-24).
- **Not on the ground link:** the flow fields of the STATE message (`flow_x`, `flow_y`, `flow_quality`, `flow_status`) were defined for the ThoneFlow. The gateway sends `flow_status = no data` (`main.cpp`), so the ground gets no flow or rangefinder height in Module 1.
- **Dropped: the ThoneFlow-3901U** (2026-11-24). Betaflight has no driver for it and the ESP had no free hardware RX. [[ThoneFlow]] is kept as history; its parser `sd_protocol/thoneflow.py` is still in the repo (follow-up with ThiagoTEP, #200).

## 2. ROS 2 node graph (topics and rates)

Checked against the code on 2026-12-04 (`dev` at 1cc1c84, #248; first check by BrunoBMFT, 2026-11-03). Details per node: [[00 Gesture Pipeline]], [[04 Mission Node]].

```mermaid
flowchart LR
  CAM([webcam]) --> GEST[gesture_node]
  GEST -->|"/gesture/raw<br/>or UDP :5005"| INT[intent_node]
  INT -->|"/gesture/intent<br/>20 Hz"| MIS[mission_node]
  MIS -->|"/mission/velocity_target<br/>20 Hz"| CTL["controller_node<br/>(#199)"]
  EST["/estimate/velocity<br/>sim only: px4 backend"] -.-> CTL
  CTL -->|"/control/attitude_setpoint<br/>50 Hz"| FI["flight_interface<br/>lifecycle node (#103)"]
  MIS -->|"/mission/state"| OUT([logs, rosbag])
  FI -->|"/flight/state"| MIS
  FI <-->|"SETPOINT / STATE, FC_HEALTH<br/>UDP + TCP 5759"| ESP([ESP gateway])
  FI <-.->|"sim only, px4 backend:<br/>/fmu/in/* setpoints, /fmu/out/* status"| PX4([PX4 SITL + Gazebo])
  FI -->|"/fc/attitude, /fc/battery<br/>from STATE (ESP backend)"| OUT
  FC([bench only: FC on USB,<br/>or esp_bridge firmware UDP 5760]) -.-> FCT["fc_telemetry<br/>flight_interface package (#96)"]
  FCT -->|"/fc/attitude 20 Hz<br/>/fc/battery 5 Hz"| OUT
  FFS["fake_flight_state<br/>demo mode only"] -.->|"/flight/state 10 Hz"| MIS
```

| Node | Subscribes | Publishes | Rate | State |
|---|---|---|---|---|
| `gesture_node` | webcam | `/gesture/raw` (`String`, JSON), or UDP to `intent_node` | per frame, with keep-alive; MediaPipe Holistic 14.5 FPS measured 2026-10-27 | in `dev`, CI + Docker |
| `intent_node` | `/gesture/raw` or UDP `:5005` (parameter `input_source`) | `/gesture/intent` (`String`) | 20 Hz (`publish_rate_hz`) | in `dev`, CI + Docker |
| `mission_node` | `/gesture/intent`, `/flight/state` | `/mission/velocity_target` (`TwistStamped`, `frame_id: base_link`), `/mission/state` (`String`) | 20 Hz (`publish_rate_hz`) | in `dev`. Demo mode: `fake_flight_state` feeds `/flight/state`. Real mode: `ground_bringup` `real.launch.py` (`make real`) starts `flight_interface` with `backend: esp` and `mask: 8` (`config/real.yaml`), which publishes the real `/flight/state` |
| `controller_node` | `/mission/velocity_target`, `/estimate/velocity` (`TwistStamped`, body FLU); `/flight/state` (its integrators run only while that says the output is applied, ADR-025 F10 note 2026-11-27) | `/control/attitude_setpoint` (`String`, JSON: `roll`, `pitch` deg, `yaw_rate` °/s, `throttle` 0–1, `active`, `reason`) | 50 Hz (`rate_hz`), active or not | in `dev` (#199). Flies only with a measured velocity: in the simulation from the `px4` backend; on the drone none (simulation-only controller, ADR-025 F29 note 2026-11-27), so it sends `active` false. [[07 Controller Node]] |
| `fake_flight_state` (test helper in `mission_node`) | – | `/flight/state` (`String`, JSON: `link_ok`, `esp_state`, `override_active`, `mask`, `airborne`) | 10 Hz (`rate_hz`) | in `dev`, stands in for `flight_interface` in `ground_bringup`'s `demo.launch.py` (`make`) and `mission_node`'s `mission_demo.launch.py` (no ESP needed) |
| `fc_telemetry` (`flight_interface` package) | FC over MSP, read-only: USB (`transport:=usb`) or the ESP transparent bridge (`transport:=udp`, UDP 5760) | `/fc/attitude` (`Vector3Stamped`), `/fc/battery` (`BatteryState`) | 20 Hz (`attitude_hz`), 5 Hz (`battery_hz`) | in `dev` (#96, PR #169), CI `ground-ros2`; bench-tested 2026-11-06. A bench tool now: UDP 5760 needs the `esp_bridge` firmware, and with the gateway `flight_interface` publishes these topics |
| `flight_interface` lifecycle node (`flight_interface` package) | `/control/attitude_setpoint` (`String`, JSON, from `controller_node`) | `/flight/state` (JSON as above, plus the fields below); `/fc/attitude`, `/fc/battery` from `STATE` (ESP backend, `publish_fc`); services `~/estop`, `~/reset_estop`, `~/resume`, `~/arm_control` (`std_srvs/Trigger`) | setpoints 50 Hz (`rate_hz`), state 10 Hz (`state_rate_hz`) | in `dev` (#103, PR #187): `loopback` and `esp` backends; the `esp` backend sends every setpoint as mode 0 (neutral) for now. The `px4` backend (simulation only, #199) flies PX4 SITL and also publishes `/estimate/velocity`. Details below and in [[ADR-025 flight_interface Ground Node\|ADR-025]] |

**QoS:** every topic uses the rclpy default for a depth of 10: reliable, volatile, keep last 10.

**What each rate depends on:**

- `gesture_node`: the camera and MediaPipe frame rate. `intent_node` turns it into a steady 20 Hz.
- `mission_node`: 20 Hz, below the 50 Hz `SETPOINT` stream that `flight_interface` sends to the ESP ([[Protocol Spec v0]]).
- `controller_node`: 50 Hz, the same as `flight_interface`'s stream; a target or measured velocity older than 0.25 s counts as missing.
- `fc_telemetry`: how fast the FC answers MSP. Each poll waits for its reply (100 ms timeout, `request_timeout_sec`) before the next one starts, so attitude and battery requests never interleave.

### `/fc/attitude` and `/fc/battery`

What the two FC telemetry topics carry. Proposed by BrunoBMFT for #96 and merged with PR #169 after review (2026-11-09). Each item is a constant or a parameter in the code.

`attitude_hz` stays at 20 Hz (agreed in the PR #169 review). The 25 Hz set on 2026-11-05 (#142, [[Protocol Spec v0]] §7.3) is a different rate: the `STATE` telemetry the gateway firmware sends, and the ESP's own `MSP_ATTITUDE` poll ([[ADR-009 ESP to FC Link|ADR-009]]). `fc_telemetry` polls the FC itself, through the transparent bridge or USB.

| Item | `/fc/attitude` | `/fc/battery` |
|---|---|---|
| Type | `geometry_msgs/Vector3Stamped`: x roll, y pitch, z yaw, in rad | `sensor_msgs/BatteryState` |
| Source | `MSP_ATTITUDE` | `MSP_ANALOG` (0.01 V field, else the legacy 0.1 V byte) |
| Signs | REP-103: roll + right side down, pitch + nose down, yaw + counter-clockwise seen from above. Measured on the bench (props off, Betaflight 2026.6.2): Betaflight's raw roll and pitch already match REP-103 (2026-11-06), its raw yaw grows clockwise, so the node flips it (2026-11-02) | – |
| Yaw | relative: zero at the first sample after `fc_telemetry` starts or `flight_interface` is configured (its ESP backend publishes `/fc/attitude` from `configure` on), and back to zero after each `activate`, wrapped to (−π, π]. The drone has no magnetometer, so Betaflight's yaw is only the integrated gyro and drifts | – |
| Fields | – | only `voltage` is measured. Every other number is NaN, `cell_voltage` holds 4 NaN (4S pack), technology LIPO. With no battery (FC on USB power, below 1.0 V): `present: false` and voltage NaN |
| `frame_id` | `base_link` | `base_link` |
| `header.stamp` | halfway between MSP request and reply, ROS clock | same |
| No or bad reply | nothing is published; an old value is never sent again with a new stamp. Subscribers judge freshness from the stamp age. Late replies are dropped if they arrived before the next request; MSP v1 has no sequence number, so one that arrives after that can still be taken (rare: ~0.2 % misses on the bench) | same |

Every backend that has FC values (MSP in `fc_telemetry`, `STATE` in `flight_interface`'s ESP backend) must deliver these topics in the same form. The simulation's `px4` backend publishes none (the sim has no Betaflight FC). Code: `drone/ground/src/flight_interface/flight_interface/flight_interface/telemetry.py` (conversions) and `fc_telemetry.py` (node).

### `fc_telemetry` node

Run: `ros2 run flight_interface fc_telemetry --ros-args -p transport:=udp` (or `transport:=usb`). Parameters and their defaults are declared at the top of `FcTelemetry.__init__` in `fc_telemetry.py`: transport, serial device, bridge host and ports, the two rates, `request_timeout_sec` (100 ms), `frame_id` and `cell_count` (4).

| Situation | What the node does |
|---|---|
| Ctrl+C or SIGTERM | stops cleanly, exit code 0 |
| Transport can't be opened (no FC on the serial port, UDP port in use) or unknown `transport` | FATAL log, exit code 1 |
| Transport error while running (USB unplugged, network down) | warning, nothing published, keeps running. It does not reopen the port: restart it after plugging the FC back in |
| Every 5 s | logs the MSP round trip (median, max) and the missed replies since start |

Known limits:

- If the FC reboots while the node runs, the yaw zero is wrong until the node restarts.
- A silent FC makes each poll wait the full `request_timeout_sec`.

**Bench result (2026-11-06, #96):** Betaflight 2026.6.2, props off, battery on, UDP through the ESP bridge.

| Topic | Rate (`ros2 topic hz`) | Delay (receive − `header.stamp`) |
|---|---|---|
| `/fc/attitude` | 19.75 Hz (target 20) | avg 11 ms, max 50 ms |
| `/fc/battery` | 4.98 Hz (target 5) | avg 10 ms, max 45 ms |

MSP round trip median 13.5–14.4 ms (bridge baseline 12–15 ms, #30). Missed replies about 0.2 % over 11.5 min. The rosbag `fc_telemetry_2026-11-06_udp` (MCAP, ~60 s, tilted one axis at a time) is attached to #96. Tests: [[Testing Strategy]] §5.

### `flight_interface` node

The decisions behind it are in [[ADR-025 flight_interface Ground Node|ADR-025]]; the code and its parameters in `drone/ground/src/flight_interface/flight_interface/` (`flight_interface/link_node.py`); how to run it in Docker: [[05 Flight Interface Node]].

Run: `make real`, or `ros2 launch ground_bringup real.launch.py` outside Docker. The container mounts only the PSK (`~/.config/seame-drone/psk.json`, written by `make psk-file`), never the whole `secrets.json`, and only one `/flight/state` publisher may run at a time ([[ADR-025 flight_interface Ground Node|ADR-025]] E3.2). To run the node alone: `ros2 launch flight_interface flight_interface.launch.py backend:=esp`. The node starts unconfigured: `ros2 lifecycle set /flight_interface configure`, then `activate`. Setpoints go out only while active, only from a target that arrives after the activation. The launch file defaults to `ROS_DOMAIN_ID=42` and `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` (ADR-025 E1, E1.4); in Docker (`make real`) the domain and discovery range come from `drone/ground/env/real.env` (E1.3). Every terminal that talks to the node needs the same two variables.

| Service | What it does |
|---|---|
| `~/estop` | Latches the E-stop, sends one neutral setpoint (if setpoints were going out) and `BYE`, then nothing. Kept through deactivate, cleanup and configure. An unexpected error in the node's tick latches the same E-stop, with `BYE` only (ADR-025 A7). |
| `~/reset_estop` | Clears the latch. Control then needs a new target and, after a new session, an operator ARM. |
| `~/arm_control` | ARM with the `mask` parameter (8, 11, 15), only in `SESSION_IDLE` with a fresh link and the FC link alive. Held until 1.5 s of neutral setpoints went out, then sent once; dropped after 3 s or when its conditions go. |
| `~/resume` | RESUME after the ESP's link failsafe (`LINK_FAILSAFE`), with the same conditions and the same 1.5 s hold. |

The node never sends ARM or RESUME by itself (REQ-SAF-023). The services answer when the request is accepted; the ESP's `ARM_CONTROL_ACK` / `RESUME_ACK` appears in the node's log, a refusal with its reason.

`/flight/state` fields added to `mission_node`'s: `active`, `estop`, `estop_reason`, `resume_pending`, `arm_pending`, `failsafe_output` (the ESP sends its ADR-004 output), `fc_link_ok` (from the FC-link events and `FC_HEALTH`; `null` = unknown, which counts as not OK), `armed` (`FC_HEALTH`'s armed flag, `null` when unknown; `airborne` = armed for now) and `esp_rx_rejected` (the ESP's reject count, wraps counted). `link_ok` is true only while the link is fresh, the node is active, not in E-stop and the FC link is alive.

With the ESP backend `/fc/attitude` and `/fc/battery` come from the FC values in `STATE`, through the same conversion as `fc_telemetry`. Each is published only while `FC_HEALTH` says its value is fresh (attitude under 250 ms, battery under 1 s), so a value the ESP never had or that froze is never published. Don't run `fc_telemetry` on the same graph.

## 3. Message contracts

Ground ↔ ESP messages are defined only in [[Protocol Spec v0]]. This document does not repeat them. Summary:

| Contract | Defined in | Transport | Used by |
|---|---|---|---|
| Session: `HELLO` / `HELLO_ACK`, `ARM_CONTROL_REQUEST` / `ARM_CONTROL_ACK`, `RESUME_REQUEST` / `RESUME_ACK`, `BYE` | Protocol Spec v0 §3 | TCP 5759 | `flight_interface` ↔ ESP |
| Configuration: `CONFIG_GET` / `CONFIG_SET` (0x20 / 0x21), keys in spec §7.3. The reply is `CONFIG_ACK` (0x22, spec §3.1, #142) | Protocol Spec v0 §3, §7.3 | TCP 5759 | `flight_interface` ↔ ESP |
| Control: `SETPOINT` (0x60) | Protocol Spec v0 §3, §5 | UDP 5759, 50 Hz | `flight_interface` → ESP |
| Telemetry: `STATE` (0x80) | Protocol Spec v0 §3 | UDP 5759, 25 Hz | ESP → `flight_interface` |
| FC link health: `FC_HEALTH` (0x81) | Protocol Spec v0 §3 (v1.4) | UDP 5759, 5 Hz | ESP → `flight_interface` |
| Events: `EVENT` (0x40) | Protocol Spec v0 §3 | TCP 5759 | ESP → `flight_interface` |
| ESP → FC: `MSP_SET_RAW_RC`, 8 channels AETR | Protocol Spec v0 §5, [[ADR-009 ESP to FC Link\|ADR-009]] | UART4 MSP, 50 Hz | ESP → FC |
| ESP polls `MSP_ATTITUDE` (25 Hz), `MSP_ANALOG` / `MSP_STATUS` (5 Hz), `MSP_API_VERSION` and `MSP_BOXIDS` (1 Hz, #102, #176). One request in flight; RC goes first, except a due `MSP_STATUS` once the last status is 300 ms old and a due `MSP_BOXIDS` once the list is 5 s old, which go before the next RC (#252, PR #254) | [[ADR-009 ESP to FC Link\|ADR-009]], `drone/lib/protocol/include/sd/fc_link.hpp` | UART4 MSP | ESP ↔ FC |
| ROS 2 topics | §2 above | DDS, ground only | ground nodes |

Both implementations (C++ #99, Python #100) must pass the shared golden vectors in `drone/tests/vectors/`. The contracts were accepted at the design review of 2026-11-03 (#97); every change since is a dated entry in the spec's §8 changelog. Ports are in spec §7.1: UDP 5759 for control and telemetry, TCP 5759 for the session; 5760 is the transparent bridge's port; the gateway is the default firmware since 2026-11-13 (#106), and the bridge (`esp_bridge`) is a bench tool.

## 4. Timing budget (ground → ESP → FC)

Measured in #30 on the custom bridge firmware (ESP Bench Test Plan S1-05 / S1-09, 10 min at 50 Hz, MSP 115200, props off). RTT is ground → ESP → FC → ESP → ground.

| Segment | Budget / measured | Source |
|---|---|---|
| Control period, ground → ESP | 20 ms (50 Hz) | [[System Overview]] §3 |
| `MSP_SET_RAW_RC` on UART4 | ≈ 1.9 ms (22 bytes at 115200 baud) | calculated |
| RTT, PC next to the drone | median 12.2–12.5 ms, p99 58–63 ms, 0–0.013 % loss | #30, S1-05 |
| RTT, cage distance | median 17–19 ms, p99 118–230 ms, 0.14–0.76 % loss | #30, S1-09 |
| Longest silence, close / cage | 163–203 ms / 247–343 ms | #30 |
| **Setpoint freshness `T_fresh`** | **150 ms** since the last accepted `SETPOINT` → neutral sticks (roll/pitch/yaw 1500); the next valid `SETPOINT` is used at once. No failsafe, no handshake | Protocol Spec v0 §7.2 |
| **ESP link failsafe `T_loss`** | **250 ms** without an accepted control packet → neutral | [[ADR-004 ESP Failsafe\|ADR-004]] |
| **Late bound** | A control frame (`SETPOINT`, `ARM_CONTROL_REQUEST`, `RESUME_REQUEST`) more than **200 ms** later than the session's `HELLO` lag (plus 200 ppm clock drift) is refused, so frames held back and replayed in order can't keep the link alive. **Confirmed** on the cage runs: no extra failsafe from refusing frames younger than the bound | Protocol Spec v0 §4 rule 3a (v1.6.3), #204, #219 (ESP-S1-09 re-run, 2026-11-25) |
| Link failsafe on the drone (gateway firmware, `ground_link.py` `s`, props off) | 253–274 ms from the last `SETPOINT` to `LINK_FAILSAFE_ENTERED`, in 8 runs (2026-11-26 after the 80 MHz flash change, three runs on 2026-11-27, four on 2026-12-04: 264 ms in the first D1 try, 274 ms in the D1 dry run, 258 ms after the D5/D6 run, all at 100 Hz, and 253 ms in the rehearsal's D1 at 500 Hz) | #218, #252, #258, logs in `results/` |
| E-stop on the drone, SD left at ground control (mask 8, props off, 2026-12-04 dry runs) | **D2, ground app killed:** neutral yaw on the FC 194 ms after the kill; once the ESP stops RC (1 s after the link failsafe), Betaflight gives yaw back to the radio by itself, 1.57 s after the kill. **D1, link loss:** `LINK_FAILSAFE_ENTERED` at 274 ms, radio yaw back about 1.6–2.1 s after the link stopped. No SD flip needed for the radio to get yaw back | [[E-stop Fault Runbook]] §6, #258, PR #277, #236 |
| Time to safe state per fault (E-stop demo) | Before the rehearsal, **drone, ELRS TX off (2026-12-02, #257):** D8 RXLOSS → Betaflight FAILSAFE and disarm 1.35 s from the first RXLOSS flag (`failsafe_delay` 1.5 s from the last valid frame; TX off not timestamped), also with MSP Override on (mask 8, props off). Rehearsal (#259): **drone, props off (2026-12-04, FC at 500 Hz):** D1 link loss 253 ms to `LINK_FAILSAFE_ENTERED`; D2 ground app killed, the radio's yaw back 1.56 s after the kill; D5, D6 frames refused (pass/fail). **PX4 SITL (2026-12-07):** S2 ground app killed → neutral 0.24 s; S1 `flight_interface` killed → Offboard lost 1.04 s, Return 0.01 s later (no Hold in PX4 v1.17.0); S3 values clamped or dropped (pass/fail). **HIL (CI run on `dev`, 2026-12-04):** H1 link loss → `LINK_FAILSAFE_ENTERED` ≤ 250 ms and H6 FC silent → `FC_LINK_LOST` ≤ 500 ms (both asserted by the tests); H7 ESP reset → new HELLO_ACK 4.6 s; H2–H5 pass/fail. After the rehearsal, **drone, `make real` (2026-12-09, #289):** D3 `flight_interface` killed, the radio's yaw back 1.56 s after the kill. | [[E-stop Fault Runbook]] §6, #245, #257, #259, #289 |
| Link loss on the HIL bench (gateway firmware, fake FC, props off) | First neutral RC on the UART at `T_fresh` (150 ms, −5/+90 ms), `LINK_FAILSAFE_ENTERED` at `T_loss` (250 ms, −5/+180 ms for Wi-Fi both ways), RC stops 1 s later. Resume only through `RESUME_REQUEST` | #106, `test_link_loss_failsafe_within_250_ms` in `drone/tests/hil/gateway/wifi/test_session.py`; in CI since PR #180 (2026-11-10), green `dev` run 47330945064 (2026-12-04, used for the rehearsal's H1) |
| FC link lost / back (ESP ↔ FC) | lost after 250 ms without a reply; back only after 250 ms of replies; ARM and RESUME need 1 s of acknowledged RC | #179, #188 (`sd::FcLink`, `drone/lib/protocol/include/sd/fc_link.hpp`) |
| ESP ↔ FC MSP exchange (drone, while streaming) | **The FC runs at 500 Hz since 2026-12-04** ([[ADR-009 ESP to FC Link\|ADR-009]], #278, #279): battery in and the ESP streaming, status at most 109 ms, attitude at most 52 ms, RC 50/s with none replaced, CPU 65 % against 63 % at 100 Hz, GYRO / FILTER / PID 0 late. Betaflight answers MSP once per pass of its SERIAL task (`serial_update_rate_hz`). **History at 100 Hz (the Betaflight default, until 2026-12-04):** ~19 ms per request/reply, 51 requests/s, of which 4.8 polls/s next to 50 Hz RC; with the ESP's status poll first (#254), status at most 328 ms old (limit 500 ms), attitude up to 3.4 s (2026-12-04; 3.2 s on 2026-11-27). First 500 Hz bench test (2026-11-27): 87 requests/s (every poll at its full rate), attitude at most 33 ms, status at most 186 ms, CPU unchanged at 51 % | #252, drone logs `results/drone_252_*_2026-11-27.log`, `drone/config/betaflight/2026.6.2/link_logs/` |
| ESP reset during a session | ESP back and a new session open in 2.0–4.6 s (HIL bench, 5 runs: 2.0–2.2 s in the 4 runs of 2026-11-30, 4.6 s in the 2026-12-04 run used for the rehearsal, before the fake FC fix #283). After the reboot the ESP is in `NO_SESSION`: no ground value reaches the FC until a new `HELLO` and an operator ARM | `test_esp_reset_mid_session_needs_a_new_hello_and_arm` (#258, PR #262) |
| MSP write + read budget (spike #123, 2026-12-03) | **Plan kept:** 3 × 10 min of the gateway's real traffic (50 Hz neutral setpoints, mask 8, the ESP's telemetry polls, props off, FC at `serial_update_rate_hz` 100, before the 500 Hz change): **0 silences ≥ 250 ms**, no `fc=LOST`, 0 timeouts or errors, 51.0 MSP requests/s. About 7.3 % of RC frames are replaced by a newer one before they are sent, so the FC gets about **46 RC frames/s, not 50** (effective override rate about 46 Hz). The oldest reply seen was 23 ms, sampled every 0.5 s, so not the longest gap; the ESP checks the 250 ms limit itself. At 500 Hz (row above) RC reaches 50/s with none replaced. This is the ESP's real traffic, not a stress test of the FC's limit | #123 (ThiagoTEP, closed 2026-12-03), one of the two conditions of Safety Rules #14 (#104 is the other) |
| `flight_interface` held ARM / RESUME | sent after 1.5 s of neutral setpoints, dropped after 3 s | [[ADR-025 flight_interface Ground Node\|ADR-025]] K6 |
| Failsafe trips at cage distance | 0–1 per 10 min normally, 11 in the worst run | #30, accepted: a trip is safe by design |
| `intent_node` neutral / stale timeouts | 0.3 s / 2.0 s | `intent_node` parameters `neutral_timeout_sec`, `stale_timeout_sec` |
| FC attitude → ground topic (`/fc/attitude` delay, `fc_telemetry` over the transparent bridge) | avg 11 ms, max 50 ms; MSP round trip median 13.5–14.4 ms | #96, bench 2026-11-06 |
| Gesture → motors end to end | **not measured yet**: on the drone the controller is not used (Betaflight Position Hold holds position and gestures will nudge it, ADR-025 F29 note 2026-11-27), and the `esp` backend sends mode 0, so a gesture doesn't reach the motors yet | [[System Overview]] §4: telemetry echoes `last_ctrl_seq` + `t_send_us` to measure it |

Still to measure: the end-to-end gesture → motors latency, once the controller sends real setpoints. The measured time to the safe state for each fault of the E-stop demo goes in the results table of the [[E-stop Fault Runbook]] (rehearsal 2026-12-04, #259; live demo 2026-12-11, #245).

On the HIL bench, Wi-Fi power saving on the Pi delayed TCP connects and `EVENT`s in some runs (#106); the `LINK_FAILSAFE_ENTERED` tolerance above covers normal Wi-Fi delay, not those stalls.

### Real-time profile (REQ-SW-005, #146)

Plotted by `drone/tools/bench/rt_profile.py` from two logs, never by hand. Commands and log format are in the script's docstring.

| Log | How it is captured | Plot |
|---|---|---|
| Betaflight `tasks` | `fc_cli.py dump` (FC on USB, props off) writes it into `drone/config/betaflight/<ver>/cli_read_<date>.txt` | `rt-profile/betaflight_tasks.png` |
| ESP gateway `loop()` period | env `esp_loop_timing_ota` on the drone (`esp_loop_timing` over USB on the HIL bench): the gateway + a histogram of every `loop()` period, sent once a second to UDP 5770, recorded with `rt_profile.py listen` during a UDP control stream, props off | `rt-profile/esp_loop_period.png` (median, p99, max) |

![[betaflight_tasks.png]]

- **Betaflight 2026.6.2, 2026-11-25 capture (new FC after #189, USB, props off, no battery; log `drone/config/betaflight/2026.6.2/cli_read_2026-11-25_112409.txt`):** PID loop 8 kHz (7968 Hz), PID max load 46.2 % (avg 31.8 %), FILTER 27.0 % (15.4 %), GYRO 5.5 % (2.4 %), total 50.6 %. No task runs late in the gyro/filter/PID chain (`late` = 0). SERIAL's 2381 µs max is the CLI session itself. The 4.5.1 capture of 2026-10-16 (PID 57.9 %, total 51.5 % excluding SERIAL) stays in `drone/config/betaflight/4.5.1/` for comparison.
![[esp_loop_period.png]]

- **ESP loop jitter, drone, 2026-11-17 capture (`sd-gw 0.2.0T`, 704 s UDP control stream, props off, 40 MHz flash clock; raw log `results/esp_loop_2026-11-17.csv`, not committed):** 18 993 758 loops, median 31 µs, p99 88 µs, p99.9 1.47 ms, p99.99 1.98 ms, max 6.17 ms. 55 526 loops (0.3 %) took 1 ms or more; one took 5 ms or more; none reached the 20 ms RC period (`MSP_SET_RAW_RC` at 50 Hz). The worst stall is under a third of that period, so `loop()` keeps up with the control stream. The 0.4–0.6 ms and 1–2 ms bumps are loops that handle a packet or an MSP exchange (assumption, not measured per path). Percentiles are bucket lower edges (buckets are at most 6.25 % wide): median 31 µs means 31–32 µs, p99 88 µs means 88–92 µs. The max is exact. The time spent sending the 1 Hz report is left out of the histogram on purpose; only this build has that cost. The capture was taken at 40 MHz flash; don't compare it with an 80 MHz capture (the HIL spare ESP runs at 80 MHz since #212, the drone since #218, 2026-11-26).

### Sim-to-real (REQ-SYS-002, #244)

The same command sequence through PX4 SITL, Betaflight SITL and the drone (props off), with the measured differences: [[Sim-to-Real Report]]. The Betaflight SITL run is automated in CI (`betaflight-sitl`); every step reaches the FC with the values sent, command → FC latency median 40.8 ms, max 41.5 ms on 2026-11-30 and median 40.7 ms, max 50.8 ms on `dev` on 2026-12-07, at about 48 Hz (SITL's SERIAL task at 100 Hz, as on the drone during run 3: 100 Hz until 2026-12-04, 500 Hz since). PX4 SITL (run 1) gets each value after median 3–6 ms, max 7.5 ms; the drone (run 3, props off, yaw only, FC at 100 Hz) shows it on the FC after median 73.0 ms, max 93.1 ms, about 30 ms slower than Betaflight SITL at the median. Betaflight maps the stick to an angle or rate through its rate curve, not linearly (report §1.1). The drone run measures ESP → FC only: `flight_interface`'s ESP backend sends neutral (ADR-025 F6), so `flight_interface` itself is measured in PX4 SITL.

## 5. Related pages

[[System Overview]] · [[Protocol Spec v0]] · [[ESP Link State Machine]] · [[Sim-to-Real Report]] · [[E-stop Fault Runbook]] · [[MSP Cheat Sheet]] · [[Wiring and Pinout]] · [[Decision Register]] · [[00 Gesture Pipeline]]

## 6. Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **AETR** | Channel order aileron (roll), elevator (pitch), throttle, rudder (yaw). |
| **ARM / RESUME** | Operator requests (`~/arm_control`, `~/resume`) that let the ESP pass the ground's values to the FC; never sent by the node itself (REQ-SAF-023). |
| **Attitude setpoint** | Roll, pitch, yaw rate and throttle: what the controller asks the drone to hold. |
| **`base_link`** | Standard ROS name for the drone's body frame (REP-105), used as `frame_id` on the ground topics. |
| **BatteryState / Vector3Stamped** | Standard ROS message types for a battery reading and for a stamped 3-value vector (here roll, pitch, yaw). |
| **CRSF** | Crossfire serial protocol between the ELRS receiver and the FC (UART2). |
| **DDS** | Data Distribution Service: the middleware ROS 2 topics run on. |
| **E-stop** | The operator's `~/estop` on `flight_interface`: latched until `~/reset_estop`. |
| **ELRS** | ExpressLRS: the radio-control link from the safety pilot's radio to the drone. |
| **ESC** | Electronic speed controller: drives each motor from the FC's output. |
| **ESP8266** | The Wi-Fi microcontroller on the drone that bridges the ground to the FC over UART4. |
| **FC** | Flight Controller: the OddityRC F7 AIO running Betaflight. |
| **`FC_HEALTH`** | ESP → ground message (0x81, 5 Hz): FC alive, armed flag, value ages, counters. |
| **FLU** | Body frame with x forward, y left, z up (REP-103). |
| **Gateway firmware** | The ESP firmware on the drone since 2026-11-13 (#106): the [[ESP Link State Machine]], HMAC-checked frames, and MSP to the FC only from an allow-list. |
| **Held request** | An operator ARM or RESUME that `flight_interface` keeps until 1.5 s of neutral setpoints went out (ADR-025 K6). |
| **HIL** | Hardware-in-the-loop: the real ESP on a bench, driven by a Raspberry Pi that plays the ground and a fake FC, run from CI (props off, no LiPo). |
| **HMAC** | Hash-based Message Authentication Code: a keyed tag proving the sender holds the key. |
| **Jitter** | Variation of a period around its nominal value; here, how much the ESP `loop()` period varies. |
| **Late bound** | How much later than the session's `HELLO` a control frame may arrive before the ESP refuses it (200 ms, Protocol Spec §4 rule 3a). |
| **Lifecycle node** | A ROS 2 node with explicit states (unconfigured, inactive, active) changed with `ros2 lifecycle set`. |
| **LiPo** | Lithium-polymer battery. Never on the HIL bench. |
| **Mask** | `msp_override_channels_mask`: the RC channels MSP Override may replace (8 = yaw only, 11 = roll, pitch, yaw, 15 = the same plus throttle), sent with the ARM ([[ADR-010 MSP Override\|ADR-010]]). |
| **MCAP** | The default rosbag file format in ROS 2 Jazzy. |
| **Measured velocity** | The velocity the drone really has, on `/estimate/velocity`: from PX4, in the simulation only. On the real drone nothing publishes it: Betaflight's Position Hold holds position itself. |
| **MSP** | MultiWii Serial Protocol, used to talk to Betaflight. |
| **MSP Override** | Betaflight feature that lets MSP replace selected RC channels while the pilot's switch is on. |
| **MSP v2** | The second MSP framing; the MTF-02P sends its height and flow in it. |
| **MTF-02P** | MicoAir module with a ToF rangefinder and an optical-flow camera, on FC UART1; Betaflight reads it over MSP v2. |
| **Optical flow** | How fast the ground texture moves in a downward camera; with the height it gives horizontal speed. |
| **OTA** | Over-the-air firmware update of the ESP over Wi-Fi ([[ADR-024 OTA Firmware Updates\|ADR-024]]). |
| **p99** | 99th percentile: 99 % of samples are at or below this value. |
| **Position Hold** | Betaflight 2026.6.2 flight mode that holds position from the flow and height, with no GPS. |
| **PX4** | An open-source flight-control stack, used here only in simulation (PX4 SITL + Gazebo). |
| **px4 backend** | Sim-only backend of `flight_interface`: attitude setpoints (or, when nothing commands, PX4's own hold of a frozen position) → PX4, PX4 state → `/flight/state`, PX4 velocity → `/estimate/velocity`. |
| **QoS** | Quality of Service: ROS 2 delivery settings of a topic (reliable or best effort, history depth). |
| **REP-103** | ROS convention for units and axes: SI units, x forward, y left, z up. |
| **RTT** | Round-trip time: request sent to reply received. |
| **Safety pilot** | The person at the radio, whose radio always wins over code ([[Safety Rules]]). |
| **SD (takeover switch)** | The radio switch for MSP Override: in the pilot position the radio has full control; ground values reach the FC only in the ground-control position, moved there only once the ESP is `STREAMING` ([[ADR-010 MSP Override\|ADR-010]], #236). |
| **SERIAL task** | Betaflight's scheduler task that reads the serial ports, MSP included, `serial_update_rate_hz` times a second (default 100; 500 on this drone since 2026-12-04, [[ADR-009 ESP to FC Link\|ADR-009]]); the FC answers each MSP request on its next pass. |
| **SITL** | Software In The Loop: the flight code runs on the PC against a simulator. |
| **SoftAP** | The Wi-Fi network the ESP creates itself, which the ground PC joins. |
| **`T_fresh`** | Maximum age of the last accepted setpoint (150 ms). Older → neutral sticks until the next valid setpoint; no failsafe. |
| **`T_loss`** | Time without an accepted control packet after which the ESP enters link failsafe (250 ms). |
| **ToF** | Time of flight: a rangefinder that measures distance from the time light takes to come back. |
| **Transparent bridge** | The first custom ESP firmware (`esp_bridge`): forwards raw MSP between UDP 5760 and the FC unchanged. Replaced by the gateway on the drone (#106); kept as a bench tool. |
| **UART** | Serial port on the FC: UART1 MTF-02P, UART2 ELRS (CRSF), UART3 VTX (Tramp), UART4 ESP ([[ADR-011 FC UART Allocation\|ADR-011]]). |
| **UDP / TCP** | The ground ↔ ESP transports on port 5759: UDP for control and telemetry, TCP for the session and events. |
| **VTX** | Video transmitter on the FC (IRC Tramp on UART3). |
| **Yaw zero** | The FC yaw reading taken as 0 at the first attitude sample after `fc_telemetry` starts or `flight_interface` is configured, and again after each `activate`. Needed because the drone has no magnetometer, so Betaflight's yaw only counts from FC power-up and drifts. |
