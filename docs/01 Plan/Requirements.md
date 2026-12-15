---
title: Requirements
type: plan
status: active
date: 2026-10-21
updated: 2026-12-14
project: SEA autonomous drone
tags:
  - plan
  - requirements
---

# Requirements

Single register of every requirement written in the docs. IDs follow `REQ-<SYS|NAV|SEN|COM|CTL|SAF|PWR|SW|HW>-NNN` ([[Dev Strategy]] §15), numbered per category from 001. IDs are stable: never reuse or renumber one. Issues, PRs and tests reference them (`Implements REQ-COM-001`).

Only requirements already written in a note are registered here. The full wording stays in the **Source** note. Where the text still has a TBD or an open decision, Status is `draft`.

## 1. How to add a requirement

1. Write it in the note where it belongs, with the next free number of its category: `**REQ-COM-024**: The receiver shall ...`.
2. Add a row below with the same ID, a one-line summary, the source note, the verification method and the status.
3. Verification is one or more of `test`, `analysis`, `inspection`, `demo` (§1.1), and Level says where it runs. Status is `draft`, `accepted` or `verified` (link the test or report when verified).
4. Never change an ID. To retire a requirement, set Status to `withdrawn` and keep the row.
5. Reference the ID in the issue, the PR and the test.

### 1.1 Verification methods and levels

| Method | Use it when | Evidence |
|---|---|---|
| **test** | The result can be measured against a pass/fail number. Default for anything in code or on the link. | pytest / GoogleTest run in CI, or a bench / cage log with the numbers |
| **analysis** | Testing every case is impractical: timing budgets, fuzzing results, static analysis, worst-case reasoning. | Short report or notebook linked from the row |
| **inspection** | It is a property of wiring, configuration or code that you can look at. | Photo, `diff all` compared with the baseline, review comment |
| **demo** | It must be shown working, but a precise number adds little (pilot takeover in the cage, E-stop). | Video plus a one-line result in the flight-test report |

Safety requirements (`REQ-SAF`) use **test** wherever a number exists. A demo alone is not enough for them.

Levels, from cheapest to most expensive: **unit** (C++ / Python, golden vectors) → **SITL** (Betaflight SITL or PX4 Gazebo in CI) → **HIL** (bench, props off) → **bench** (props off, battery allowed per [[Safety Rules]] #13) → **cage** (flight). Verify at the cheapest level that can show the requirement, and repeat in the cage only what needs real flight.

### 1.2 Categories

`REQ-COM` covers what makes a message correct: validation, sequence, freshness, TCP, reconnection. `REQ-SAF` covers what keeps the drone and people safe when something goes wrong: pilot takeover, loss detection, failsafe action, start-up state. Loss detection is in SAF, not COM, because it triggers the failsafe. `REQ-NAV` covers position and estimation, `REQ-CTL` the limits on commands, `REQ-SW` software timing and structure, and `REQ-PWR` power and batteries.

## 2. Register

### Communication (`REQ-COM`)

| ID | Requirement | Source | Verification | Level | Status |
|---|---|---|---|---|---|
| REQ-COM-001 | Receiver checks every datagram for structural validity (length vs type, version, message type) before interpreting it. | [[PC_to_ESP]] §5 (validation) | test | unit (C++ + Python, golden vectors) | accepted |
| REQ-COM-002 | Receiver checks field-level validity (allowed range) before any value goes toward the FC. Range limits (2026-11-05, #142): the [[Protocol Spec v0]] §4 clamps; `mode` other than 0 or 1 rejected (`bad_mode`) before the sequence check, so it changes no state; max tilt stays in Betaflight (`angle_limit`). | [[PC_to_ESP]] §5 (validation) | test | unit (C++ + Python, golden vectors) | accepted |
| REQ-COM-003 | Receiver verifies an integrity check on each datagram. Mechanism: truncated HMAC-SHA256 with one key per direction ([[ADR-002 Message Integrity\|ADR-002]], #150). | [[PC_to_ESP]] §5 (validation) | test | unit (C++ + Python, golden vectors) | accepted |
| REQ-COM-004 | Datagrams failing any check are discarded without side effects on control state and counted in a diagnostic counter. How the counters reach the ground is open (#149). | [[PC_to_ESP]] §5 (validation) | test | unit (C++ + Python, golden vectors) | accepted |
| REQ-COM-005 | Malformed input never causes a crash, hang, buffer overrun or undefined behaviour on the ESP8266. | [[PC_to_ESP]] §5 (validation) | test + analysis | unit + fuzz; static analysis | accepted |
| REQ-COM-006 | Each control setpoint carries a sender-assigned sequence number that advances per new setpoint. | [[PC_to_ESP]] §6 (sequence) · [[ADR-003 Sequence Acceptance\|ADR-003]] | test | unit (C++ + Python, golden vectors) | accepted |
| REQ-COM-007 | Receiver tracks, per transport, the sequence number of the most recently accepted message ([[ADR-003 Sequence Acceptance\|ADR-003]] entry of 2026-11-05). | [[PC_to_ESP]] §6 (sequence) · [[ADR-003 Sequence Acceptance\|ADR-003]] | test | unit (C++ + Python, golden vectors) | accepted |
| REQ-COM-008 | Sequence-number width and wrap-around are defined (32-bit; `seq >= 2^31` forces a new session). | [[PC_to_ESP]] §6 (sequence) · [[ADR-003 Sequence Acceptance\|ADR-003]] | inspection + test | spec review; unit (wrap-around) | accepted |
| REQ-COM-009 | Sequence state is tied to a session so a restarted sender is not confused with replayed traffic. | [[PC_to_ESP]] §6 (sequence) · [[ADR-003 Sequence Acceptance\|ADR-003]] | test | unit (C++ + Python, golden vectors) | accepted |
| REQ-COM-010 | Receiver accepts a message only if its seq is newer than the latest accepted one on the same transport (ADR-003 entry of 2026-11-05). | [[PC_to_ESP]] §6 (sequence) · [[ADR-003 Sequence Acceptance\|ADR-003]] | test | unit (C++ + Python, golden vectors) | accepted |
| REQ-COM-011 | A duplicate control message is discarded and counted. | [[PC_to_ESP]] §6 (sequence) · [[ADR-003 Sequence Acceptance\|ADR-003]] | test | unit (C++ + Python, golden vectors) | accepted |
| REQ-COM-012 | A reordered (older) message after a newer one is discarded and counted; old values are not replayed. | [[PC_to_ESP]] §6 (sequence) · [[ADR-003 Sequence Acceptance\|ADR-003]] | test | unit (C++ + Python, golden vectors) | accepted |
| REQ-COM-013 | Gaps in sequence numbers are detected and counted; a gap alone is not an error. | [[PC_to_ESP]] §6 (sequence) · [[ADR-003 Sequence Acceptance\|ADR-003]] | test | unit (C++ + Python, golden vectors) | accepted |
| REQ-COM-014 | A setpoint is usable only while fresh: stale after `T_fresh` = 150 ms since accepted ([[Protocol Spec v0]] §7.2, 2026-11-03), never forwarded indefinitely. | [[PC_to_ESP]] (Freshness) | test | unit + HIL | accepted |
| REQ-COM-015 | Freshness uses a time source the ESP8266 controls (own receive-time clock). Sender timestamps (`t_send_us`) are for latency logging only (OD-10). | [[PC_to_ESP]] (Freshness) | test | unit + HIL | accepted |
| REQ-COM-016 | Timing evaluation does not depend on the TCP connection being alive. | [[PC_to_ESP]] (Freshness) | test | unit + HIL | accepted |
| REQ-COM-017 | TCP messages use explicit framing and are validated for structure, version and type before use. | [[PC_to_ESP]] (TCP) | test | unit | accepted |
| REQ-COM-018 | Configuration requests are acknowledged, with success or failure reported to the ground side (`CONFIG_ACK` 0x22, [[Protocol Spec v0]] §3.1, 2026-11-05). | [[PC_to_ESP]] (TCP) | test | unit | accepted |
| REQ-COM-019 | Malformed TCP input is rejected without corrupting state; repeated malformed input (2026-11-05, #142): bad tag dropped and counted; bad magic, version or length closes the TCP connection; never triggers the failsafe on its own ([[Protocol Spec v0]] §4 rule 5). | [[PC_to_ESP]] (TCP) | test | unit | accepted |
| REQ-COM-020 | After loss, control does not resume just because packets arrive again; a defined, validated handshake is required: `RESUME_REQUEST` after loss; a new session only through `HELLO` and its first valid frame, then `ARM_CONTROL_REQUEST` ([[ADR-005 TCP Session\|ADR-005]] entry of 2026-11-06, #156). | [[PC_to_ESP]] (Reconnection) | test | HIL (Wi-Fi / TCP drop on the bench) | draft |
| REQ-COM-021 | On reconnection the receiver is not fooled by replayed or old traffic. | [[PC_to_ESP]] (Reconnection) | test | unit + HIL | accepted |
| REQ-COM-022 | Ground side can re-establish the TCP session and re-synchronise state after a Wi-Fi or TCP interruption. | [[PC_to_ESP]] (Reconnection) | test | HIL (Wi-Fi / TCP drop on the bench) | accepted |
| REQ-COM-023 | Wi-Fi re-association behaviour (retry, backoff) is defined and does not block loss detection. Deferred on #142 (2026-11-05): to be settled with the gateway firmware (#101). | [[PC_to_ESP]] (Reconnection) | test | HIL (Wi-Fi / TCP drop on the bench) | draft |

### Safety (`REQ-SAF`)

| ID | Requirement | Source | Verification | Level | Status |
|---|---|---|---|---|---|
| REQ-SAF-001 | Independent receiver path: ELRS receiver to FC stays independent of the ESP8266; the pilot never needs the ESP8266 link. | [[ESP_to_FC]] §8 | inspection | bench: wiring + `diff all` | accepted |
| REQ-SAF-002 | Pilot retains takeover: switching MSP override off with an ELRS switch (the takeover switch, [[ADR-010 MSP Override\|ADR-010]] updates 2026-10-23 and 2026-12-09: SD on AUX4, LED on = pilot) takes over at any time. | [[ESP_to_FC]] §8 | test + demo | bench props off (`MSP_RC` readback, passed 2026-12-09), then cage | accepted |
| REQ-SAF-003 | Independent ARM: ARM is a receiver-originated channel; the ESP8266/MSP path cannot arm the FC (to be confirmed by test). | [[ESP_to_FC]] §8 | test | bench props off. **2026-12-10 (#104):** confirmed by CI `test_arm_and_override_switch_cannot_be_set_over_msp` (Betaflight 2026.6.2 SITL: an ESP sending ARM high does not arm the FC); no arming through the ESP in any bench session | accepted |
| REQ-SAF-004 | Takeover channel not overridable: ARM and override-switch channels are not among those overridable via MSP (enforcement TBD). | [[ESP_to_FC]] §8 | inspection + test | `diff all` + bench props off | draft |
| REQ-SAF-005 | Takeover works when the ESP8266 misbehaves (still sending, crashed or flooding the UART); to be demonstrated. | [[ESP_to_FC]] §8 | test | bench props off: fault injection F1–F9 ([[ESP_to_FC]] §11), in #104 before Phase 4 (moved from #236, 2026-12-09). **2026-12-10 (#104, team decision by BrunoBMFT):** still sending: CI `test_takeover_returns_every_channel_to_the_pilot` (Betaflight SITL); crashed: accepted as "MSP frames stop", after which the FC gives the masked channels back to the radio (D1, D2, D3, ESP-S2-08); flooding: accepted, the gateway's RC timer is fixed at 20 ms and does not send missed frames in a burst ([[ESP_to_FC]] §9). Mask 8 only | accepted |
| REQ-SAF-006 | Takeover works across link events (ESP8266 reboot, UART disconnect, receiver loss); behaviour must be known. | [[ESP_to_FC]] §8 | test | bench props off | accepted |
| REQ-SAF-007 | Pilot awareness: pilot or safety observer can tell whether override is active (mechanism TBD). | [[ESP_to_FC]] §8 | inspection + demo | OSD / LED config, then cage | draft |
| REQ-SAF-008 | Unchanged ELRS configuration: the ESP8266 link requires no disabled or weakened receiver failsafe or arming safeguard. | [[ESP_to_FC]] §8 | inspection | `diff all` compared with the baseline | accepted |
| REQ-SAF-009 | ESP8266 detects when valid control updates stop, using `T_loss` from the last accepted message (initial 250 ms, [[ADR-004 ESP Failsafe\|ADR-004]]; to be confirmed by measurement, #30). | [[PC_to_ESP]] (loss and failsafe) | test | unit + HIL | accepted |
| REQ-SAF-010 | Loss detection does not rely only on Wi-Fi association or TCP state. | [[PC_to_ESP]] (loss and failsafe) | test | unit + HIL | accepted |
| REQ-SAF-011 | Invalid, stale, duplicate or out-of-order packets do not reset the loss timer. | [[PC_to_ESP]] (loss and failsafe) | test | unit + HIL | accepted |
| REQ-SAF-012 | Ground side independently detects link loss and informs mission logic. | [[PC_to_ESP]] (loss and failsafe) | test | unit (ground) + SITL | accepted |
| REQ-SAF-013 | On loss the ESP8266 enters a defined failsafe state and stops forwarding the last setpoint as current. | [[PC_to_ESP]] (loss and failsafe) | test | unit + HIL | accepted |
| REQ-SAF-014 | Failsafe action toward the FC follows [[ADR-004 ESP Failsafe\|ADR-004]] (2026-10-20 entry): neutral sticks on the overridden axes, throttle stays with the pilot, no automatic landing or return; the drone levels in Angle mode (it can drift, there is no position hold, 2026-10-23 entry) and the pilot takes over with the radio. | [[PC_to_ESP]] (loss and failsafe) · [[ADR-004 ESP Failsafe\|ADR-004]] | test | HIL, then cage | accepted |
| REQ-SAF-015 | Failsafe state is observable by the ground side when the link allows. | [[PC_to_ESP]] (loss and failsafe) | test | HIL | accepted |
| REQ-SAF-016 | ESP8266 is safe and deterministic at power-up, reset and watchdog; no control forwarding until the start-up conditions are met. | [[PC_to_ESP]] (loss and failsafe) | test | HIL (power cycle, reset, watchdog) | accepted |
| REQ-SAF-017 | Mission node outputs zero velocity within 0.25 s of losing `/gesture/intent`. | [[04 Mission Node]] §11 | test | unit + ROS node (#93), then SITL | draft |
| REQ-SAF-018 | Mission node never commands an axis outside the active override mask. | [[04 Mission Node]] §11 | test | unit + ROS node (#93), then SITL | draft |
| REQ-SAF-019 | `intent_node` never relays a stale gesture: hand gone > 0.3 s, hand or packets gone > 2 s, or no packet yet, all give `NEUTRAL`; no replay after a gap. Reworded 2026-10-27 (#81): it said `HOVER_LAND_REQUEST` after 2 s, removed with the land request ([[04 Mission Node]] §10). | [[03 Intent Node]] §9 | test | unit + ROS node | draft |
| REQ-SAF-020 | `intent_node` changes the intent only for a known gesture seen in 5 consecutive packets; no gesture maps to arm, disarm or the override switch. Since 2026-10-27 (#81, two-hand gestures): the hand left when one hand of a two-hand gesture drops never maps to a command. | [[03 Intent Node]] §9 | test + inspection | unit + ROS node | draft |
| REQ-SAF-021 | E-stop: when a fault is detected (the list in [[Testing Strategy]] §2), the system brings the drone to a safe stop, in the air or on the ground. Time to the safe state is measured per fault. | [[Safety Rules]] §3 · [[Study Plan v2]] §11 | test + demo | SITL + HIL, then cage | draft |
| REQ-SAF-022 | Kill switch: releasing SA on the radio disarms the FC and stops the motors, whatever the ESP and the ground send. | [[ADR-010 MSP Override\|ADR-010]] (update 2026-10-23) · [[Radio Link Tests]] RL-12 | test | bench props off (done 2026-10-22, #22), then cage | verified (bench, #22) |
| REQ-SAF-023 | The ground never sends `ARM_CONTROL_REQUEST` on its own, also not after a reconnect or a session switch: ARM is always an operator action. Added 2026-11-09 (safety pilot's condition, review of PR #170). One dated exception for the HIL bench only: see *HIL bench exception to REQ-SAF-023* below the table. | [[ESP Link State Machine]] §1.1 | test | unit + ROS node (#103) | accepted |
| REQ-SAF-024 | **Every ground client** accepts a `HELLO_ACK` only if it arrives within 100 ms of its `HELLO`; a later one is dropped and the client starts a new handshake (new nonce). The ESP does not protect itself from a slow `HELLO`. The ESP seeds its late-check offset from the `HELLO` ([[Protocol Spec v0]] §4 rule 3a), so this bound keeps an attacker who delays the handshake from moving that offset. Added 2026-11-16 (safety pilot's condition on spike #171, #204). | [[Protocol Spec v0]] §1, §4 | test | unit + HIL | accepted |
| REQ-SAF-025 | Perception output never arms, disarms or touches the override switch; a target older than a set time (value TBD) or a lost detection gives no target, and the mission holds. Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D8 | test | unit + ROS node, then SITL | draft |
| REQ-SAF-026 | The inspection sweep never sends a waypoint outside the configured flight-area bounds; a waypoint outside them stops the sweep and holds. The radio (SA, SD) wins at any time. Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D9 | test + demo | unit + SITL, then cage | draft |
| REQ-SAF-027 | The follow flight (follow and record, [[ADR-026 Module 2 Use Case Highway Inspection\|ADR-026]] §2.1) clamps its velocity target to the configured flight-area bounds; at a bound the drone holds and never flies on towards the person outside the cage net. The radio (SA, SD) wins at any time. Module 2 draft (2026-12-14, #312). | [[ADR-026 Module 2 Use Case Highway Inspection\|ADR-026]] §2.1 · [[Study Plan v3]] §2.1 D10 | test + demo | unit + SITL, then cage | draft |

> [!warning] HIL bench exception to REQ-SAF-023 (2026-11-10, approved by the safety pilot, #106)
> The automated HIL tests may send `ARM_CONTROL_REQUEST` on their own, under these conditions only (BrunoBMFT on #106, 2026-11-10):
> 1. **Scope:** only the tests under `drone/tests/hil/gateway/`, running on the `hil-drone` runner. Nothing else in the repo gets the exception.
> 2. **The bench stays as it is:** the Pi plays the FC, and there is no real FC, no props and no battery ([[HIL Runner]]). If a real FC is ever connected to that bench, the exception lapses: the three ARM tests (passthrough, failsafe timing, resume) go back to skipped until the safety pilot reviews again.
> 3. **Production stays operator-only:** the ground node (#103) and `drone/tools/bench/ground_link.py` never send ARM on their own; REQ-SAF-023 is unchanged for them, and #103 keeps its own test that ARM only goes out after an operator action.
>
> Each line in those tests that sends ARM carries a comment pointing here.

### Navigation (`REQ-NAV`)

Values proposed 2026-10-20 ([[ADR-016 Flow Sensor Path|ADR-016]] update). The team confirms them after the week-5 baro and flow measurements.

| ID | Requirement | Source | Verification | Level | Status |
|---|---|---|---|---|---|
| REQ-NAV-001 | Position hold in PX4 SITL: at 1.0 m, with zero velocity setpoints from the flight interface, the drone stays within **0.25 m** horizontally and **±0.15 m** vertically of the start point for **60 s**. | [[Study Plan v2]] §11 · [[ADR-016 Flow Sensor Path\|ADR-016]] | test | SITL (PX4 + Gazebo ground truth, on a laptop; CI job later, [[CI-CD Overview]] §1) | verified: `make sim-hold`, 3 of 3 runs (max 0.19 m, ±0.08 m), 2026-11-24, #199 ([[PX4 SITL Setup]] §7.5) |
| REQ-NAV-002 | Position hold in the cage: at about 1.0 m, with Betaflight Position Hold using the MTF-02P (flow + ToF height) and the pilot hands-off on roll/pitch, the drone stays inside a **0.5 m radius** for **30 s**, in **3 of 3** runs. When height is automatic (ALTHOLD), height stays within **±0.3 m**. If the pilot has the throttle, height is not judged. *Changed 2026-11-24: was "the ground controller holding position from the flow estimate"; Betaflight Position Hold with the MTF-02P holds position instead ([[ADR-016 Flow Sensor Path\|ADR-016]] update).* | [[Study Plan v2]] §11 · [[ADR-016 Flow Sensor Path\|ADR-016]] | test | cage (floor tape grid + overhead video) | draft |
| REQ-NAV-003 | VIO in PX4 SITL + Gazebo: the drift of the VIO position against ground truth over a closed path is reported as end-point error per path length (limit TBD at the Sprint 6 demo). Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D7 | test + analysis | SITL | draft |
| REQ-NAV-004 | VIO on the real drone's video and FC IMU: drift reported over a measured path (props off along a taped path, or in the cage). Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D7 | test + analysis | bench props off, then cage | draft |
| REQ-NAV-005 | Waypoint inspection sweep in PX4 SITL: the drone visits every waypoint along the road mock-up and holds at each (tolerance TBD), in 3 of 3 runs, judged on ground truth. Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D9 | test | SITL | draft |
| REQ-NAV-006 | The same sweep in the cage, at low speed limits, with the safety pilot on SA and SD. Needs the cage (#239) and a measured velocity on the drone ([[Study Plan v3]] §5). Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D9, §5 | test + demo | cage | draft |
| REQ-NAV-007 | Follow flight in PX4 SITL: the drone keeps a moving person (sim actor or stand-in) in view at the set follow distance (tolerance TBD), and holds when the person is lost, in 3 of 3 runs, judged on ground truth. Module 2 draft (2026-12-14, #312). | [[Study Plan v3]] §2.1 D10 | test | SITL | draft |

### Control (`REQ-CTL`)

| ID | Requirement | Source | Verification | Level | Status |
|---|---|---|---|---|---|
| REQ-CTL-001 | Gesture speeds limited to 0.3 m/s lateral, 0.2 m/s vertical, 20 °/s yaw (parameters, with a hard ceiling). | [[04 Mission Node]] §11 | test | unit + ROS node (#93), then SITL | draft |

### Software (`REQ-SW`)

| ID | Requirement | Source | Verification | Level | Status |
|---|---|---|---|---|---|
| REQ-SW-001 | `/mission/velocity_target` is published at 20 Hz in every mode. | [[04 Mission Node]] §11 | test | ROS node (#93), then SITL | draft |
| REQ-SW-002 | `/gesture/intent` is published at 20 Hz as a JSON string, whatever the input. | [[03 Intent Node]] §9 | test | ROS node | draft |
| REQ-SW-003 | CI enforces line coverage of at least 80 % on the C++ protocol library and `sd_protocol_py`, and at least 90 % on the ROS 2 nodes. | [[ADR-022 CI Gates and Lint Rules\|ADR-022]] · [[Study Plan v2]] §11 | test | CI | accepted |
| REQ-SW-004 | A HIL job on the self-hosted runner flashes the spare ESP and runs the bench tests on every push to `dev` and `main`. | [[ADR-020 HIL Runner\|ADR-020]] · [[HIL Runner]] | test | HIL (CI) | draft |
| REQ-SW-005 | A real-time profile (Betaflight `tasks` output and ESP loop jitter) is plotted automatically from logs. | [[Study Plan v2]] §7, §11 | analysis | bench | draft |
| REQ-SW-006 | A perception node publishes the road anomalies found in the drone video ([[ADR-026 Module 2 Use Case Highway Inspection\|ADR-026]]) with their coordinates, the frame's timestamp and a named frame. Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D8 | test | unit + recorded video | draft |
| REQ-SW-007 | Every pipeline stage from camera to FC adds a timestamp; the per-stage and end-to-end latency are plotted from logs. Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D4 | analysis | SITL + bench | draft |
| REQ-SW-008 | The quantized model's accuracy before and after INT8, its size and its frame rate on the target accelerator (the ground laptop GPU, #303) are reported (accuracy-drop limit TBD). Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D3 | test + analysis | bench | draft |
| REQ-SW-009 | The dataset is versioned and the training is reproducible from a script (fixed seed, dataset version), with a model card. Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D2 | inspection + test | CI | draft |
| REQ-SW-010 | The perception pipeline drives a second hardware class through an adapter, with the differences documented. Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D5 | demo | partner platform or its simulation | draft |
| REQ-SW-011 | A perception node publishes the persons found in the drone video for follow and record ([[ADR-026 Module 2 Use Case Highway Inspection\|ADR-026]] §2.1) with their image coordinates, the frame's timestamp and a named frame; the ground PC records the video. Module 2 draft (2026-12-14, #312). | [[Study Plan v3]] §2.1 D8, D10 | test | unit + recorded video | draft |

### Power (`REQ-PWR`)

| ID | Requirement | Source | Verification | Level | Status |
|---|---|---|---|---|---|
| REQ-PWR-001 | Before any bench or cage session the flight battery is inspected, XT30/XT60 polarity checked, cell voltages logged; damage or a cell outside 3.5-4.20 V means no use. | [[Battery Log]] §1 | inspection | every session (Battery Log) | accepted |
| REQ-PWR-002 | The power draw of the ground perception compute is measured and published with the latency budget. Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D4 | test | bench | draft |

### System (`REQ-SYS`)

| ID | Requirement | Source | Verification | Level | Status |
|---|---|---|---|---|---|
| REQ-SYS-001 | An architecture document gives the layer diagram, the ROS 2 node graph, the message contracts and the timing budget (Module 1 deliverable). | [[Study Plan v2]] §5, §11.1 | inspection | review | draft |
| REQ-SYS-002 | A sim-to-real report compares the same commanded motion in PX4 SITL and in the cage and states the measured differences (Module 1 deliverable). 2026-12-07: the SITL and props-off bench parts are done in the [[Sim-to-Real Report]] (#244); the cage part is pending #240. | [[Study Plan v2]] §8, §11.1 | analysis | SITL + cage | draft |
| REQ-SYS-003 | A calibration report gives the drone camera intrinsics, the camera → body extrinsics, the IMU parameters and the time offsets, with the procedure in the repo (Module 2 deliverable). Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D1 | inspection | review | draft |
| REQ-SYS-004 | A latency and power budget gives the sensor-to-actuation latency per stage and the power draw against the platform budget (Module 2 deliverable). Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D4 | analysis | SITL + bench | draft |

### Hardware (`REQ-HW`)

| ID | Requirement | Source | Verification | Level | Status |
|---|---|---|---|---|---|
| REQ-HW-001 | The flight battery is a 4S pack of at most **850 mAh**, the maximum for this drone (team, 2026-10-23). | [[Hardware Inventory]] · [[Battery Log]] | inspection | every session (Battery Log) | accepted |

### Sensors (`REQ-SEN`)

| ID | Requirement | Source | Verification | Level | Status |
|---|---|---|---|---|---|
| REQ-SEN-001 | The MTF-02P gives the height and the flow that Betaflight's ALTHOLD and Position Hold rely on: with the drone level and still, the rangefinder reads within **±5 cm** of the true height from **0.5 m to 1.5 m**; over the cage floor at 0.3–0.7 m the flow quality stays at or above **30** (`poshold_opticalflow_quality_min`) and its scale (\|flow sum\| × height ÷ distance) is the same at both heights within **±20 %**. Bench on 2026-12-09: height within 2 cm from 0.5 to 1.5 m (6 cm low at 0.2 m), flow quality 91–122, scale 172–222 (#200). These are on the lab floor; the cage floor is to be repeated before #240. | [[MTF-02P Bench Results]] · [[ADR-016 Flow Sensor Path\|ADR-016]] | test | bench props off (#200); the cage floor before #240 | draft |
| REQ-SEN-002 | The drone camera is calibrated through the MS210x grabber; the reprojection error is reported (limit TBD). Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D1 | test | bench props off | draft |
| REQ-SEN-003 | The time offset between a video frame and the FC data of the same moment is measured on the bench and reported. Module 2 draft (2026-12-14, #243). | [[Study Plan v3]] §2.1 D1 | test | bench props off | draft |

The IDs in [[Dev Strategy]] §15 (`REQ-NAV-001` and similar) are illustrative examples, not entries.

## 3. Legacy ID mapping

Old IDs came from [[PC_to_ESP]], [[ESP_to_FC]] and [[04 Mission Node]], and from the notes that cite them. Those notes keep the old ID in brackets on first use. `REQ-PWR-001` in [[Battery Log]] already fits the scheme and is unchanged.

| Old ID | New ID |
|---|---|
| REQ-VAL-01 | REQ-COM-001 |
| REQ-VAL-02 | REQ-COM-002 |
| REQ-VAL-03 | REQ-COM-003 |
| REQ-VAL-04 | REQ-COM-004 |
| REQ-VAL-05 | REQ-COM-005 |
| REQ-SEQ-01 | REQ-COM-006 |
| REQ-SEQ-02 | REQ-COM-007 |
| REQ-SEQ-03 | REQ-COM-008 |
| REQ-SEQ-04 | REQ-COM-009 |
| REQ-ORD-01 | REQ-COM-010 |
| REQ-ORD-02 | REQ-COM-011 |
| REQ-ORD-03 | REQ-COM-012 |
| REQ-ORD-04 | REQ-COM-013 |
| REQ-FRESH-01 | REQ-COM-014 |
| REQ-FRESH-02 | REQ-COM-015 |
| REQ-FRESH-03 | REQ-COM-016 |
| REQ-TCP-01 | REQ-COM-017 |
| REQ-TCP-02 | REQ-COM-018 |
| REQ-TCP-03 | REQ-COM-019 |
| REQ-RECON-01 | REQ-COM-020 |
| REQ-RECON-02 | REQ-COM-021 |
| REQ-RECON-03 | REQ-COM-022 |
| REQ-RECON-04 | REQ-COM-023 |
| SAF-01 | REQ-SAF-001 |
| SAF-02 | REQ-SAF-002 |
| SAF-03 | REQ-SAF-003 |
| SAF-04 | REQ-SAF-004 |
| SAF-05 | REQ-SAF-005 |
| SAF-06 | REQ-SAF-006 |
| SAF-07 | REQ-SAF-007 |
| SAF-08 | REQ-SAF-008 |
| REQ-LOSS-01 | REQ-SAF-009 |
| REQ-LOSS-02 | REQ-SAF-010 |
| REQ-LOSS-03 | REQ-SAF-011 |
| REQ-LOSS-04 | REQ-SAF-012 |
| REQ-FS-01 | REQ-SAF-013 |
| REQ-FS-02 | REQ-SAF-014 |
| REQ-FS-03 | REQ-SAF-015 |
| REQ-FS-04 | REQ-SAF-016 |
| REQ-SAF-0xx (placeholder) | REQ-SAF-017 |
| REQ-SAF-0xx (placeholder) | REQ-SAF-018 |
| REQ-CTL-0xx (placeholder) | REQ-CTL-001 |
| REQ-SW-0xx (placeholder) | REQ-SW-001 |

## 4. Glossary

| Term | Meaning |
|---|---|
| **REQ** | Requirement ID of the form `REQ-<SYS, NAV, SEN, COM, CTL, SAF, PWR, SW or HW>-NNN`, used for traceability. |
| **Verification** | How a requirement is shown to hold: test, analysis, inspection or demo. |
| **Level** | Where a requirement is verified: unit, SITL, HIL, bench or cage. |
| **SITL** | Software-in-the-loop: the flight software runs in simulation (Betaflight SITL or PX4 + Gazebo). |
| **Position hold** | The drone stays over one point with no stick input, measured as the drift radius over a fixed time. |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **ELRS** | ExpressLRS: the open-source radio-control link between the RadioMaster Pocket and the BETAFPV Nano receiver on the drone. |
| **MSP** | MultiWii Serial Protocol, used for communication with Betaflight flight controllers. |
| **FC** | Flight Controller: on this project the OddityRC F7 AIO (STM32F722, Betaflight target `ODDITYRCF7AIO`) of the 2.5" drone. It stabilises the aircraft and takes MSP from the ESP on UART4. |
| **E-stop** | Emergency stop: when something fails, the drone is brought to a safe stop, in the air or on the ground. The faults it must cover are in [[Testing Strategy]] §2. |
| **Kill switch** | SA on the RadioMaster, which is also the ARM switch: releasing it disarms and stops the motors ([[Radio Link Tests]] RL-12). |
| **Takeover switch** | The MSP Override switch on the radio: turning it off ends ground control, and from then on the drone takes commands only from the radio (ADR-010). It is **SD**, a 2-position switch on CH8 (AUX4): **LED on = pilot**, radio only; LED off = ground control may run (ADR-010 update 2026-12-09, #236). The radio warns at power-on unless SD is in the pilot position. |
| **Ground truth** | Gazebo's own position of the model, not PX4's estimate of it; `make sim-hold` judges on it. |
| **MTF-02P** | MicoAir module with a ToF rangefinder and an optical-flow sensor in one, on FC UART1 ([[ADR-016 Flow Sensor Path\|ADR-016]], [[MTF-02P Bench Results]]). |
| **Flow quality** | The optical-flow sensor's confidence in each value, from 0 to 255. Betaflight ignores flow below `poshold_opticalflow_quality_min` (30). |
